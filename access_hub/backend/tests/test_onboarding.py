from datetime import datetime, timedelta
from io import BytesIO

import pytest
from PIL import Image
from reportlab.pdfgen.canvas import Canvas

from app.extensions import db
from app.models import Employee, Onboarding, OnboardingFile, Role, User
from app.services.auth_service import AuthService
from app.services.onboarding_files import POSES, normalize
from app.utils.exceptions import ValidationError
from app.utils.face_index import stored_face_photos

BASE = '/api/v2/onboarding'


@pytest.fixture
def env(client, setup_test_data):
    data = setup_test_data
    org = data['org1'].id
    db.session.add(Role(name='employee'))
    db.session.commit()
    data.update(url=f'{BASE}/organizations/{org}', auth={'Authorization': 'Bearer '+data['token']},
                form=dict(name='Adi Rao', email='adi@example.com', department_id=data['departments']['dept1'].id,
                          employment_type='full_time', designation='Analyst', joining_date='2027-02-02',
                          documents=['identity']))
    return data


def invite(client, env):
    res = client.post(env['url'], headers=env['auth'], json=env['form'])
    assert res.status_code == 201, res.data
    return res.json


def verify(client, credentials):
    res = client.post(BASE+'/verify', json={'token': credentials['token'], 'code': credentials['code']})
    assert res.status_code == 200, res.data
    return {'X-Onboarding-Session':res.json['session']}, res.json['application']


def jpg():
    out = BytesIO()
    Image.new('RGB', (150, 150), 'green').save(out, 'JPEG')
    return out.getvalue()


def put(client, headers, row, key, data=None, expected=200):
    res = client.put(BASE+'/files/'+key, headers={**headers, 'X-Draft-Version':str(row['version'])},
                     data=data or jpg(), content_type='application/octet-stream')
    assert res.status_code == expected, res.data
    return res.json.get('application')


def save(client, headers, row, **body):
    res = client.post(BASE+'/draft', json=dict(body, version=row['version']), headers=headers)
    assert res.status_code == 200, res.data
    return res.json.get('application')


def complete(client, env, capture=False):
    headers, row = verify(client, invite(client, env))
    for step, values in enumerate([
        dict(full_name='Adi Rao', date_of_birth='1995-04-12', gender='other'),
        dict(phone_number='1234567890', address='Private street'), {},
        dict(attendance='capture' if capture else 'assistance'),
        dict(contact_name='Ash', relation='Sibling', contact_phone='1234567899'), {}
    ]):
        if step == 2:
            for key in ('portrait', 'identity'):
                row = put(client, headers, row, key)
        if step == 3 and capture:
            row = save(client, headers, row, step=3, consent=True, values=values)
            for key in POSES:
                row = put(client, headers, row, key)
        row = save(client, headers, row, step=step, values=values, advance=True)
    save(client, headers, row, action='submit', confirmed=True)
    assert client.get(BASE+'/files/portrait', headers=headers).status_code == 401
    url = env['url']+'/'+row['id']
    return url, client.get(url, headers=env['auth']).json['application']


def test_return_document_and_approve_once(client, env):
    url, row = complete(client, env)
    assert Employee.query.count() == 0
    assert row['status'] == 'submitted'
    preview = client.get(url+'/files/identity', headers=env['auth'])
    assert preview.mimetype == 'image/jpeg' and 'no-store' in preview.headers['Cache-Control']
    result = client.post(url, headers=env['auth'], json=dict(version=row['version'], action='changes',
                         note='Replace blurry ID', step=2, kind='identity'))
    headers, row = verify(client, result.json)
    assert row['files'] == ['portrait']
    put(client, headers, row, 'portrait', expected=403)
    row = put(client, headers, row, 'identity')
    save(client, headers, row, action='submit', confirmed=True)
    row = client.get(url, headers=env['auth']).json['application']
    payload = dict(action='approve', confirmed=True, version=row['version'])
    result = client.post(url, headers=env['auth'], json=payload)
    assert result.status_code == 200, result.data
    assert client.post(url, headers=env['auth'], json=payload).status_code == 409
    employee = Employee.query.one()
    assert not employee.user.is_active and employee.emergency_contact['name'] == 'Ash'
    assert employee.get_primary_image().image_type == 'portrait'
    assert stored_face_photos('employee', employee.id) == []


def test_face_storage_and_consent(client, env, monkeypatch):
    from app.services import onboarding_files
    from app.api.embedding_gen import routes
    calls = []
    monkeypatch.setattr(onboarding_files, 'check_pose', lambda *args: {'yaw':0,'pitch':.5})
    monkeypatch.setattr(routes, '_start', lambda *args: calls.append(args))
    url, row = complete(client, env, capture=True)
    assert not calls
    assert client.get(url+'/files/front', headers=env['auth']).status_code == 404
    result = client.post(url, headers=env['auth'], json=dict(action='approve', confirmed=True, version=row['version']))
    assert result.status_code == 200, result.data
    assert len(calls) == 1 and len(calls[0][5]) == 5
    assert stored_face_photos('employee', Employee.query.one().id) == calls[0][5]


def test_invalid_expiry_lock_reissue_and_revoke(client, env):
    cred = invite(client, env)
    assert client.post(env['url'], headers=env['auth'], json=env['form']).status_code == 409
    for _ in range(5):
        assert client.post(BASE+'/verify', json=dict(token=cred['token'], code='bad')).status_code == 401
    assert client.post(BASE+'/verify', json=cred).status_code == 401
    row = Onboarding.query.one()
    url = env['url']+'/'+row.id
    def act(action):
        return client.post(url, headers=env['auth'], json=dict(action=action, version=row.version)).json
    cred = act('reissue')
    headers, data = verify(client, cred)
    put(client, headers, data, 'portrait')
    row.expires_at = datetime.utcnow()-timedelta(seconds=1)
    db.session.commit()
    assert client.get(BASE+'/files/portrait', headers=headers).status_code == 401
    new = act('reissue')
    assert client.post(BASE+'/verify', json=cred).status_code == 401
    verify(client, new)
    act('revoke')
    assert OnboardingFile.query.count() == 0
    assert client.post(BASE+'/verify', json=new).status_code == 401


def test_scope(client, env):
    cred = invite(client, env)
    org = env['org1'].id
    def auth(role):
        user = User(role=Role(name=role), email=role+'@example.com', username=role,
                    password_hash='test', organization_id=org)
        db.session.add(user)
        db.session.commit()
        return user, {'Authorization':'Bearer '+AuthService.refresh_token(user.id)['access_token']}
    _, admin = auth('org_admin')
    assert client.get(env['url'], headers=admin).status_code == 200
    assert client.get(f"{BASE}/organizations/{env['org2'].id}", headers=admin).status_code == 403
    manager, headers = auth('manager')
    assert client.get(env['url'], headers=headers).status_code == 403
    employee = Employee(user=manager, organization_id=org, department_id=env['departments']['dept2'].id,
                        full_name='Manager', employee_code='M')
    db.session.add(employee)
    db.session.commit()
    assert not client.get(env['url'], headers=headers).json['items']
    assert client.get(env['url']+'/'+cred['application']['id'], headers=headers).status_code == 404
    assert client.post(env['url'], headers=headers, json=env['form']).status_code == 403
    employee.department_id = env['departments']['dept1'].id
    db.session.commit()
    assert len(client.get(env['url'], headers=headers).json['items']) == 1
    env['org1'].enabled_features = {'employee_attendance':False}
    db.session.commit()
    assert client.get(env['url'], headers=headers).status_code == 403
    assert client.post(BASE+'/verify', json=cred).status_code == 403


def test_private_draft_and_invalid_requests(client, env):
    cred = invite(client, env)
    headers, row = verify(client, cred)
    put(client, headers, row, 'identity', b'not an image', 400)
    put(client, headers, row, 'front', expected=400)
    for body in [dict(action='submit', confirmed=True), dict(step=0,values={'role':'admin'}),
                 dict(step=1, values={'phone_number':'123','address':'Main'}, advance=True)]:
        assert client.post(BASE+'/draft', json=dict(body, version=row['version']), headers=headers).status_code == 400
    save(client, headers, row, step=1, values={'address':'Private street'})
    assert client.post(BASE+'/draft', json=dict(step=1,values={},version=row['version']), headers=headers).status_code == 409
    assert b'Private street' not in Onboarding.query.one().draft
    assert b'Private street' not in client.get(env['url']+'/'+row['id'], headers=env['auth']).data
    assert verify(client, cred)[1]['values']['address'] == 'Private street'
    assert client.get(BASE+'/files/portrait', headers=headers).status_code == 401


def test_pdf_normalization():
    buf = BytesIO()
    canvas = Canvas(buf)
    canvas.drawString(100,100,'Proof')
    canvas.save()
    assert normalize(buf.getvalue(), 'identity').startswith(b'\xff\xd8')
    with pytest.raises(ValidationError):
        normalize(buf.getvalue(), 'portrait')


def _approved_with_faces(client, env, monkeypatch):
    from app.services import onboarding_files
    from app.api.embedding_gen import routes
    monkeypatch.setattr(onboarding_files, 'check_pose', lambda *args: {'yaw': 0, 'pitch': .5})
    monkeypatch.setattr(routes, '_start', lambda *args: None)
    url, row = complete(client, env, capture=True)
    result = client.post(url, headers=env['auth'], json=dict(action='approve', confirmed=True, version=row['version']))
    assert result.status_code == 200, result.data
    return Employee.query.one()


def _age(days):
    from datetime import datetime, timedelta
    db.session.query(Onboarding).update({Onboarding.updated_at: datetime.utcnow() - timedelta(days=days)})
    db.session.commit()


def test_retention_wipes_documents_drafts_and_faces_after_approval(client, env, monkeypatch):
    from app.services.onboarding_retention import OnboardingRetentionService as retention
    employee = _approved_with_faces(client, env, monkeypatch)
    assert retention.purge() == {'abandoned': 0, 'documents': 0, 'faces': 0}   # too recent
    assert OnboardingFile.query.count() == 7 and Onboarding.query.one().draft

    _age(100)
    assert retention.purge() == {'abandoned': 0, 'documents': 1, 'faces': 1}
    row = Onboarding.query.one()
    assert OnboardingFile.query.count() == 0 and row.draft is None and row.checks == {}
    assert row.state == 'approved' and row.employee_id == employee.id          # the record stays
    assert employee.get_primary_image().image_type == 'portrait'               # the employee keeps their portrait
    assert stored_face_photos('employee', employee.id) == []
    assert retention.purge() == {'abandoned': 0, 'documents': 0, 'faces': 0}   # nothing left to do


def test_each_retention_rule_can_be_turned_off(client, env, monkeypatch):
    from app.services.onboarding_retention import OnboardingRetentionService as retention
    _approved_with_faces(client, env, monkeypatch)
    _age(100)
    monkeypatch.setenv('ONBOARDING_FACE_DAYS', '0')
    assert retention.purge() == {'abandoned': 0, 'documents': 1, 'faces': 0}
    assert sorted(f.kind for f in OnboardingFile.query.all()) == sorted(POSES)  # faces kept for enrollment retries
    monkeypatch.setenv('ONBOARDING_DOCUMENT_DAYS', '0')
    assert retention.purge() == {'abandoned': 0, 'documents': 0, 'faces': 0}


def test_retention_wipes_abandoned_invitations_and_frees_the_email(client, env):
    from datetime import datetime, timedelta
    from app.services.onboarding_retention import OnboardingRetentionService as retention
    cred = invite(client, env)
    headers, row = verify(client, cred)
    put(client, headers, row, 'portrait')
    row = Onboarding.query.one()
    row.expires_at = datetime.utcnow() - timedelta(days=10)
    db.session.commit()
    assert retention.purge()['abandoned'] == 0                                 # expired, but not for 30 days yet
    row.expires_at = datetime.utcnow() - timedelta(days=31)
    db.session.commit()
    assert retention.purge()['abandoned'] == 1
    row = Onboarding.query.one()
    assert row.state == 'revoked' and row.draft is None and OnboardingFile.query.count() == 0
    assert client.post(BASE+'/verify', json=cred).status_code == 401
    assert client.post(env['url'], headers=env['auth'], json=env['form']).status_code == 201   # may be invited again
