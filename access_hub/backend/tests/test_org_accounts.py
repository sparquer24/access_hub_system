"""
Organization sign-in accounts: a super admin creates and manages logins
(admins and other roles) for any organization; an org admin only for their own.
"""
import pytest

from app import db
from app.extensions import bcrypt
from app.models import User, Role, Organization, AuditLog
from app.services.auth_service import AuthService


def _token(user):
    return AuthService.refresh_token(user.id)['access_token']


def _auth(token):
    return {'Authorization': f'Bearer {token}'}


@pytest.fixture
def world(app):
    roles = {}
    for name in ('super_admin', 'org_admin', 'manager', 'team_lead', 'security', 'employee'):
        perms = {'organizations': ['create', 'read', 'update', 'delete'], '*': ['*']} if name == 'super_admin' else {}
        roles[name] = Role(name=name, description=name, permissions=perms)
        db.session.add(roles[name])
    db.session.commit()

    org_a = Organization(name='Org A', code='ORGA', organization_type='office', is_active=True)
    org_b = Organization(name='Org B', code='ORGB', organization_type='office', is_active=True)
    db.session.add_all([org_a, org_b])
    db.session.commit()

    def make_user(username, role, org=None):
        u = User(
            username=username, email=f'{username}@example.com',
            password_hash=bcrypt.generate_password_hash('Password!1').decode('utf-8'),
            role_id=roles[role].id, organization_id=org.id if org else None, is_active=True,
        )
        db.session.add(u)
        db.session.commit()
        return u

    sa = make_user('root', 'super_admin')
    admin_a = make_user('admin_a', 'org_admin', org_a)
    return {
        'roles': roles, 'org_a': org_a, 'org_b': org_b, 'sa': sa, 'admin_a': admin_a,
        'sa_token': _token(sa), 'admin_a_token': _token(admin_a), 'make_user': make_user,
    }


def _login(client, username, password):
    return client.post('/api/v2/auth/login', json={'username': username, 'password': password})


def test_admin_only_sees_own_organization_even_with_broad_permissions(client, world):
    world['roles']['org_admin'].permissions = {'organizations': ['read', 'update', 'delete', 'create']}
    db.session.commit()
    auth = _auth(world['admin_a_token'])
    base = '/api/v2/organizations'
    own, other = world['org_a'].id, world['org_b'].id
    assert client.get(f'{base}/{own}', headers=auth).status_code == 200
    assert client.get(f'{base}/{other}', headers=auth).status_code == 403
    assert client.get(f'{base}/{other}/stats', headers=auth).status_code == 403
    listing = client.get(base, headers=auth).get_json()['data']['items']
    assert [row['id'] for row in listing] == [own]
    assert client.put(f'{base}/{other}', headers=auth, json={'is_active': False}).status_code == 403
    assert client.put(f'{base}/{own}', headers=auth, json={'is_active': False}).status_code == 403
    assert client.get('/api/stats/overview', headers=auth).status_code == 403
    assert client.get(f'{base}/{other}', headers=_auth(world['sa_token'])).status_code == 200


def test_super_admin_can_restore_an_inactive_organization(client, world):
    org = world['org_a']
    path = f'/api/v2/organizations/{org.id}'
    auth = _auth(world['sa_token'])
    assert client.put(path, headers=auth, json={'is_active': False}).status_code == 200
    assert client.get(path, headers=auth).status_code == 200
    assert client.get(path + '/stats', headers=auth).status_code == 403
    assert client.put(path, headers=auth, json={'is_active': True}).status_code == 200
    assert org.is_active


def test_super_admin_creates_org_admin_with_generated_password(client, world):
    org = world['org_b']
    res = client.post(f'/api/v2/organizations/{org.id}/accounts', headers=_auth(world['sa_token']),
                      json={'username': 'Org.B-Admin', 'email': 'admin@orgb.com', 'role': 'org_admin'})
    assert res.status_code == 201, res.get_json()
    data = res.get_json()['data']
    assert data['username'] == 'org.b-admin'
    assert data['role'] == 'org_admin'
    assert data['employee'] is None
    temp = data['temporary_password']
    assert len(temp) >= 8

    # The new admin can sign in and lands in Org B
    login = _login(client, 'org.b-admin', temp)
    assert login.status_code == 200, login.get_json()
    body = login.get_json()
    user = (body.get('data') or body)['user']
    assert user['organization_id'] == org.id

    # Who did it is recorded, password never stored in the log
    entry = AuditLog.query.filter_by(entity_id=data['id'], action='create').one()
    assert entry.user_id == world['sa'].id
    assert 'password' not in (entry.new_values or {})


def test_super_admin_sets_chosen_password_and_lists(client, world):
    org = world['org_b']
    res = client.post(f'/api/v2/organizations/{org.id}/accounts', headers=_auth(world['sa_token']),
                      json={'username': 'gate1', 'email': 'gate1@orgb.com', 'role': 'security',
                            'password': 'GateKeeper9'})
    assert res.status_code == 201
    assert 'temporary_password' not in res.get_json()['data']
    assert _login(client, 'gate1', 'GateKeeper9').status_code == 200

    listing = client.get(f'/api/v2/organizations/{org.id}/accounts', headers=_auth(world['sa_token']))
    assert listing.status_code == 200
    names = [a['username'] for a in listing.get_json()['data']['items']]
    assert names == ['gate1']
    assert all('password' not in k for a in listing.get_json()['data']['items'] for k in a)


def test_super_admin_changes_role_resets_password_and_blocks(client, world):
    org = world['org_a']
    target = world['make_user']('staff1', 'employee', org)
    url = f'/api/v2/organizations/{org.id}/accounts/{target.id}'

    res = client.put(url, headers=_auth(world['sa_token']), json={'role': 'manager', 'generate_password': True})
    assert res.status_code == 200, res.get_json()
    data = res.get_json()['data']
    assert data['role'] == 'manager'
    assert _login(client, 'staff1', data['temporary_password']).status_code == 200
    assert _login(client, 'staff1', 'Password!1').status_code != 200

    res = client.put(url, headers=_auth(world['sa_token']), json={'login_enabled': False})
    assert res.status_code == 200
    assert _login(client, 'staff1', data['temporary_password']).status_code != 200


@pytest.mark.parametrize('body, status', [
    ({'username': 'ab', 'email': 'x@y.com', 'role': 'org_admin'}, 400),             # too short
    ({'username': 'okname', 'email': 'not-an-email', 'role': 'org_admin'}, 400),
    ({'username': 'okname', 'email': 'x@y.com', 'role': 'super_admin'}, 400),       # never from here
    ({'username': 'okname', 'email': 'x@y.com', 'role': 'org_admin', 'password': 'short'}, 400),
    ({'username': 'ADMIN_A', 'email': 'x@y.com', 'role': 'org_admin'}, 409),        # taken, any case
    ({'username': 'okname', 'email': 'Admin_A@Example.com', 'role': 'org_admin'}, 409),
])
def test_create_rejects_bad_input(client, world, body, status):
    res = client.post(f"/api/v2/organizations/{world['org_b'].id}/accounts",
                      headers=_auth(world['sa_token']), json=body)
    assert res.status_code == status, res.get_json()
    assert User.query.filter_by(username='okname').first() is None


def test_org_admin_manages_own_org_only(client, world):
    token = world['admin_a_token']
    own = client.post(f"/api/v2/organizations/{world['org_a'].id}/accounts", headers=_auth(token),
                      json={'username': 'mgr_a', 'email': 'mgr@orga.com', 'role': 'manager'})
    assert own.status_code == 201

    other = client.post(f"/api/v2/organizations/{world['org_b'].id}/accounts", headers=_auth(token),
                        json={'username': 'sneaky', 'email': 'sneaky@orgb.com', 'role': 'org_admin'})
    assert other.status_code == 403
    assert client.get(f"/api/v2/organizations/{world['org_b'].id}/accounts", headers=_auth(token)).status_code == 403

    # An account of Org B cannot be edited through Org A's URL
    b_user = world['make_user']('b_staff', 'employee', world['org_b'])
    res = client.put(f"/api/v2/organizations/{world['org_a'].id}/accounts/{b_user.id}", headers=_auth(token),
                     json={'generate_password': True})
    assert res.status_code == 404


def test_cannot_lock_yourself_out(client, world):
    me = world['admin_a']
    url = f"/api/v2/organizations/{world['org_a'].id}/accounts/{me.id}"
    assert client.put(url, headers=_auth(world['admin_a_token']), json={'role': 'employee'}).status_code == 400
    assert client.put(url, headers=_auth(world['admin_a_token']), json={'login_enabled': False}).status_code == 400
    db.session.expire_all()
    assert User.query.get(me.id).is_active is True


def test_rejected_edit_changes_nothing(client, world):
    target = world['make_user']('staff2', 'employee', world['org_a'])
    url = f"/api/v2/organizations/{world['org_a'].id}/accounts/{target.id}"
    res = client.put(url, headers=_auth(world['sa_token']),
                     json={'username': 'renamed', 'email': 'bad-email'})
    assert res.status_code == 400
    db.session.expire_all()
    assert User.query.get(target.id).username == 'staff2'


def test_super_admin_account_not_reachable_through_org(client, world):
    # Even if a super admin row were linked to an organization, it is not editable here
    world['sa'].organization_id = world['org_a'].id
    db.session.commit()
    res = client.put(f"/api/v2/organizations/{world['org_a'].id}/accounts/{world['sa'].id}",
                     headers=_auth(world['admin_a_token']), json={'generate_password': True})
    assert res.status_code == 404


def test_employees_and_other_roles_are_refused(client, world):
    staff = world['make_user']('plain', 'employee', world['org_a'])
    res = client.get(f"/api/v2/organizations/{world['org_a'].id}/accounts", headers=_auth(_token(staff)))
    assert res.status_code == 403


# --- New organization together with its admin login ------------------------------

def _new_org(client, token, **extra):
    body = {'name': 'Acme Ltd', 'code': 'ACME', 'organization_type': 'office', **extra}
    return client.post('/api/v2/organizations', headers=_auth(token), json=body)


def test_create_organization_with_admin_login(client, world):
    res = _new_org(client, world['sa_token'], admin={'username': 'acme.admin', 'email': 'admin@acme.com'})
    assert res.status_code == 201, res.get_json()
    data = res.get_json()['data']
    admin = data['admin_account']
    assert admin['role'] == 'org_admin' and admin['username'] == 'acme.admin'

    login = _login(client, 'acme.admin', admin['temporary_password'])
    assert login.status_code == 200, login.get_json()
    body = login.get_json()
    assert (body.get('data') or body)['user']['organization_id'] == data['id']


def test_admin_role_cannot_be_overridden_and_password_can_be_chosen(client, world):
    res = _new_org(client, world['sa_token'],
                   admin={'username': 'acme.boss', 'email': 'boss@acme.com', 'role': 'employee', 'password': 'AcmeAdmin42'})
    assert res.status_code == 201, res.get_json()
    admin = res.get_json()['data']['admin_account']
    assert admin['role'] == 'org_admin'
    assert 'temporary_password' not in admin
    assert _login(client, 'acme.boss', 'AcmeAdmin42').status_code == 200


@pytest.mark.parametrize('admin, status, field', [
    ({'username': 'admin_a', 'email': 'new@acme.com'}, 409, 'admin_username'),   # taken
    ({'username': 'acme.admin', 'email': 'admin_a@example.com'}, 409, 'admin_email'),
    ({'username': 'x', 'email': 'new@acme.com'}, 400, 'admin_username'),
    ({'username': 'acme.admin', 'email': 'nope'}, 400, 'admin_email'),
    ({'username': 'acme.admin', 'email': 'new@acme.com', 'password': 'short'}, 400, 'admin_password'),
])
def test_bad_admin_creates_nothing(client, world, admin, status, field):
    res = _new_org(client, world['sa_token'], admin=admin)
    assert res.status_code == status, res.get_json()
    assert field in res.get_json()['errors']
    db.session.expire_all()
    assert Organization.query.filter_by(code='ACME').first() is None
    assert User.query.filter_by(username='acme.admin').first() is None


def test_create_without_admin_still_works(client, world):
    res = _new_org(client, world['sa_token'])
    assert res.status_code == 201, res.get_json()
    assert 'admin_account' not in res.get_json()['data']


# --- Editing an organization: its admin login ------------------------------------

def _edit_org(client, token, org, **body):
    return client.put(f'/api/v2/organizations/{org.id}', headers=_auth(token), json=body)


def test_edit_changes_existing_admin_login(client, world):
    org, admin = world['org_a'], world['admin_a']
    res = _edit_org(client, world['sa_token'], org, name='Org A Renamed',
                    admin={'id': admin.id, 'username': 'org.a.boss', 'email': 'boss@orga.com', 'generate_password': True})
    assert res.status_code == 200, res.get_json()
    data = res.get_json()['data']
    assert data['name'] == 'Org A Renamed'
    acct = data['admin_account']
    assert acct['id'] == admin.id and acct['username'] == 'org.a.boss' and acct['role'] == 'org_admin'
    assert _login(client, 'org.a.boss', acct['temporary_password']).status_code == 200
    assert _login(client, 'admin_a', 'Password!1').status_code != 200


def test_edit_adds_admin_when_none(client, world):
    org = world['org_b']
    res = _edit_org(client, world['sa_token'], org,
                    admin={'username': 'orgb.admin', 'email': 'admin@orgb.com', 'password': 'OrgBAdmin77'})
    assert res.status_code == 200, res.get_json()
    acct = res.get_json()['data']['admin_account']
    assert acct['role'] == 'org_admin' and 'temporary_password' not in acct
    assert _login(client, 'orgb.admin', 'OrgBAdmin77').status_code == 200


def test_edit_with_bad_admin_saves_nothing(client, world):
    org = world['org_a']
    res = _edit_org(client, world['sa_token'], org, name='Should Not Stick',
                    admin={'id': world['admin_a'].id, 'email': 'not-an-email'})
    assert res.status_code == 400
    assert 'admin_email' in res.get_json()['errors']
    db.session.expire_all()
    assert Organization.query.get(org.id).name == 'Org A'
    assert User.query.get(world['admin_a'].id).email == 'admin_a@example.com'


def test_edit_refuses_non_admin_or_other_org_account(client, world):
    staff = world['make_user']('staff9', 'employee', world['org_a'])
    res = _edit_org(client, world['sa_token'], world['org_a'], admin={'id': staff.id, 'generate_password': True})
    assert res.status_code == 400 and 'admin_id' in res.get_json()['errors']

    # Org A's admin id through Org B's URL
    res = _edit_org(client, world['sa_token'], world['org_b'], admin={'id': world['admin_a'].id, 'generate_password': True})
    assert res.status_code == 404


def test_edit_without_admin_unchanged(client, world):
    res = _edit_org(client, world['sa_token'], world['org_a'], name='Plain Edit')
    assert res.status_code == 200
    assert 'admin_account' not in res.get_json()['data']
