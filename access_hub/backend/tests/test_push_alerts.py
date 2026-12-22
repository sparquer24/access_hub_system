"""
Security alerts reach org admins and super admins as browser pushes (app closed
or logged out), and the super admin's bell follows the organization they have open.
"""
import json

import pytest
from flask import g

from app import db
from app.extensions import bcrypt
from app.models import Notification, Organization, PushSubscription, Role, User
from app.services import push_service
from app.services.auth_service import AuthService
from app.services.notification_service import NotificationService


def _auth(user):
    return {'Authorization': f"Bearer {AuthService.refresh_token(user.id)['access_token']}"}


def _sub(n):
    return {'endpoint': f'https://push.example.test/send/{n}', 'keys': {'p256dh': f'p256-{n}', 'auth': f'auth-{n}'}}


@pytest.fixture
def world(app, monkeypatch):
    # The test app keeps one app context open, so g (where the current user is cached)
    # would outlive a request; each real request starts with a fresh one.
    def forget_user():
        g.pop('current_user', None)  # returns nothing: a value here would become the response

    app.before_request_funcs.setdefault(None, []).insert(0, forget_user)
    monkeypatch.setenv('VAPID_PUBLIC_KEY', 'test-public-key')
    monkeypatch.setenv('VAPID_PRIVATE_KEY', 'test-private-key')
    sent = []

    def fake_webpush(subscription_info, data, **kwargs):
        sent.append({'endpoint': subscription_info['endpoint'], 'data': json.loads(data), **kwargs})

    monkeypatch.setattr(push_service, 'webpush', fake_webpush)
    monkeypatch.setattr(push_service, '_dispatch', lambda fn: fn())  # send inline in tests

    roles = {}
    for name in ('super_admin', 'org_admin', 'security', 'employee'):
        roles[name] = Role(name=name, description=name, permissions={})
        db.session.add(roles[name])
    org_a = Organization(name='Org A', code='ORGA', organization_type='office', is_active=True)
    org_b = Organization(name='Org B', code='ORGB', organization_type='office', is_active=True)
    db.session.add_all([org_a, org_b])
    db.session.commit()

    def make_user(username, role, org=None, active=True):
        u = User(username=username, email=f'{username}@example.com',
                 password_hash=bcrypt.generate_password_hash('Password!1').decode('utf-8'),
                 role_id=roles[role].id, organization_id=org.id if org else None, is_active=active)
        db.session.add(u)
        db.session.commit()
        return u

    return {
        'sent': sent, 'org_a': org_a, 'org_b': org_b,
        'sa': make_user('root', 'super_admin'),
        'admin_a': make_user('admin_a', 'org_admin', org_a),
        'admin_b': make_user('admin_b', 'org_admin', org_b),
        'guard_a': make_user('guard_a', 'security', org_a),
        'make_user': make_user,
    }


def _subscribe(client, user, n, org_id=None):
    body = {'subscription': _sub(n)}
    if org_id:
        body['organization_id'] = org_id
    return client.post('/api/v2/notifications/push/subscribe', json=body, headers=_auth(user))


def _alert(org, type_='unknown_visitor'):
    return NotificationService.create_notification(
        organization_id=org.id, type=type_, title='Alert: Unknown person on Gate 1',
        message='Unknown person — Floor 2, 10:00:00.')


def test_config_reports_key_to_admins_only(client, world):
    res = client.get('/api/v2/notifications/push/config', headers=_auth(world['admin_a']))
    assert res.get_json()['data'] == {'enabled': True, 'public_key': 'test-public-key'}
    res = client.get('/api/v2/notifications/push/config', headers=_auth(world['guard_a']))
    assert res.get_json()['data'] == {'enabled': False, 'public_key': None}


def test_config_off_without_vapid_keys(client, world, monkeypatch):
    monkeypatch.delenv('VAPID_PRIVATE_KEY')
    res = client.get('/api/v2/notifications/push/config', headers=_auth(world['admin_a']))
    assert res.get_json()['data']['enabled'] is False
    assert _subscribe(client, world['admin_a'], 1).status_code == 503


def test_only_admins_can_subscribe(client, world):
    assert _subscribe(client, world['guard_a'], 1).status_code == 400
    assert _subscribe(client, world['admin_a'], 2).status_code == 200
    bad = client.post('/api/v2/notifications/push/subscribe', headers=_auth(world['admin_a']),
                      json={'subscription': {'endpoint': 'http://insecure', 'keys': {}}})
    assert bad.status_code == 400


def test_org_admin_gets_own_org_alerts_only(client, world):
    _subscribe(client, world['admin_a'], 'a')
    _subscribe(client, world['admin_b'], 'b')

    _alert(world['org_a'])
    assert [s['endpoint'] for s in world['sent']] == [_sub('a')['endpoint']]
    push = world['sent'][0]
    assert push['data']['title'] == 'Unknown person on Gate 1'
    assert push['data']['body'] == 'Unknown person — Floor 2, 10:00:00.\nOrg A'
    assert push['data']['timestamp'] > 0
    assert push['data']['url'] == f"/admin-panel/organizations/{world['org_a'].id}?alerts=open"
    assert push['data']['tag']  # the notification id: the browser shows one pop-up per alert
    assert push['headers'] == {'Urgency': 'high'}


def test_super_admin_gets_alerts_for_the_org_they_opened(client, world):
    sa = world['sa']
    # Subscribed before opening any organization: nothing yet
    _subscribe(client, sa, 's')
    _alert(world['org_a'])
    assert world['sent'] == []

    # Opens Org A
    res = _subscribe(client, sa, 's', world['org_a'].id)
    assert res.get_json()['data']['organization_id'] == world['org_a'].id
    _alert(world['org_a'])
    _alert(world['org_b'])
    assert len(world['sent']) == 1
    push = world['sent'][0]
    assert push['data']['title'] == 'Unknown person on Gate 1'
    assert push['data']['body'].endswith('\nOrg A')   # which organization it is
    assert push['data']['url'] == f"/super-admin/organizations/{world['org_a'].id}?alerts=open"

    # A page outside any organization keeps the last opened one
    _subscribe(client, sa, 's')
    assert PushSubscription.query.one().organization_id == world['org_a'].id

    # Switches to Org B: only Org B from now on
    world['sent'].clear()
    _subscribe(client, sa, 's', world['org_b'].id)
    _alert(world['org_a'])
    _alert(world['org_b'])
    assert [s['data']['organization_id'] for s in world['sent']] == [world['org_b'].id]


def test_admin_and_super_admin_both_get_the_alert(client, world):
    _subscribe(client, world['admin_a'], 'a')
    _subscribe(client, world['sa'], 's', world['org_a'].id)
    _alert(world['org_a'], 'security_alert')
    assert sorted(s['endpoint'] for s in world['sent']) == sorted([_sub('a')['endpoint'], _sub('s')['endpoint']])


def test_non_alert_notifications_are_not_pushed(client, world):
    _subscribe(client, world['admin_a'], 'a')
    _alert(world['org_a'], 'late_arrival')
    _alert(world['org_a'], 'camera_online')
    assert world['sent'] == []


def test_inactive_admin_gets_nothing(client, world):
    _subscribe(client, world['admin_a'], 'a')
    world['admin_a'].is_active = False
    db.session.commit()
    _alert(world['org_a'])
    assert world['sent'] == []


def test_browser_moves_to_whoever_subscribes_last(client, world):
    _subscribe(client, world['admin_a'], 'shared')
    _subscribe(client, world['admin_b'], 'shared')
    assert PushSubscription.query.count() == 1
    _alert(world['org_a'])
    assert world['sent'] == []
    _alert(world['org_b'])
    assert len(world['sent']) == 1


def test_expired_subscription_is_removed(client, world, monkeypatch):
    _subscribe(client, world['admin_a'], 'a')

    class Gone(Exception):
        response = type('R', (), {'status_code': 410})()

    def gone_webpush(**kwargs):
        raise Gone('gone')

    monkeypatch.setattr(push_service, 'WebPushException', Gone)
    monkeypatch.setattr(push_service, 'webpush', gone_webpush)
    _alert(world['org_a'])
    assert PushSubscription.query.count() == 0


def test_push_failure_never_breaks_the_notification(client, world, monkeypatch):
    _subscribe(client, world['admin_a'], 'a')
    monkeypatch.setattr(push_service, 'webpush', lambda **kw: (_ for _ in ()).throw(RuntimeError('down')))
    notif = _alert(world['org_a'])
    assert db.session.get(Notification, notif.id) is not None


def test_unsubscribe(client, world):
    _subscribe(client, world['admin_a'], 'a')
    # Someone else can't remove it
    client.post('/api/v2/notifications/push/unsubscribe', json={'endpoint': _sub('a')['endpoint']},
                headers=_auth(world['admin_b']))
    assert PushSubscription.query.count() == 1
    res = client.post('/api/v2/notifications/push/unsubscribe', json={'endpoint': _sub('a')['endpoint']},
                      headers=_auth(world['admin_a']))
    assert res.get_json()['data']['removed'] == 1
    assert PushSubscription.query.count() == 0


def test_super_admin_bell_follows_open_org(client, world):
    _alert(world['org_a'])
    _alert(world['org_b'])
    _alert(world['org_b'])
    sa = world['sa']

    def unread(org=None):
        q = f"?organization_id={org.id}" if org else ''
        return client.get(f'/api/v2/notifications/unread-count{q}', headers=_auth(sa)).get_json()['data']['unread_count']

    assert unread() == 0          # no organization open
    assert unread(world['org_a']) == 1
    assert unread(world['org_b']) == 2
    items = client.get(f"/api/v2/notifications?organization_id={world['org_b'].id}",
                       headers=_auth(sa)).get_json()['data']['items']
    assert {n['organization_id'] for n in items} == {world['org_b'].id}

    # An org admin can't peek at another organization this way
    res = client.get(f"/api/v2/notifications/unread-count?organization_id={world['org_b'].id}",
                     headers=_auth(world['admin_a']))
    assert res.get_json()['data']['unread_count'] == 1   # still their own Org A

    # Mark all read only touches the open organization
    client.put('/api/v2/notifications/mark-all-read', json={'organization_id': world['org_b'].id},
               headers=_auth(sa))
    assert unread(world['org_b']) == 0
    assert unread(world['org_a']) == 1


# ── alerts and notifications stay in step ───────────────────────────────────

def _real_alert(org):
    from app.models import Alert
    alert = Alert(organization_id=org.id, alert_type='unknown_visitor', alert_status='yet_to_handle')
    db.session.add(alert)
    db.session.commit()
    notif = NotificationService.create_notification(
        organization_id=org.id, type='unknown_visitor', title='Alert: Unknown person on Gate 1',
        message='Unknown person — Floor 2.', data={'alert_id': alert.id})
    return alert, notif


def test_push_links_to_the_alert(client, world):
    _subscribe(client, world['admin_a'], 'a')
    alert, _ = _real_alert(world['org_a'])
    assert world['sent'][0]['data']['url'] == \
        f"/admin-panel/organizations/{world['org_a'].id}?alerts=open&alert={alert.id}"


def test_reviewing_an_alert_clears_its_notification(client, world, monkeypatch):
    from app.services.notification_service import socketio as notif_socketio
    from app.services.visitor_service import VisitorService
    emitted = []
    monkeypatch.setattr(notif_socketio, 'emit', lambda event, payload, room=None: emitted.append((event, payload, room)))

    alert, notif = _real_alert(world['org_a'])
    other_alert, other_notif = _real_alert(world['org_a'])
    VisitorService.acknowledge_alert(world['org_a'].id, alert.id, world['admin_a'].id)

    assert db.session.get(Notification, notif.id).is_read is True
    assert db.session.get(Notification, other_notif.id).is_read is False   # a different alert
    cleared = [(p, room) for e, p, room in emitted if e == 'notifications_read']
    assert cleared and cleared[0][0]['ids'] == [notif.id]
    assert cleared[0][1] == f"org_{world['org_a'].id}"


def test_bell_list_shows_alert_status(client, world):
    from app.services.visitor_service import VisitorService
    reviewed, _ = _real_alert(world['org_a'])
    open_alert, _ = _real_alert(world['org_a'])
    NotificationService.create_notification(organization_id=world['org_a'].id, type='late_arrival',
                                            title='Late', message='Late')
    VisitorService.acknowledge_alert(world['org_a'].id, reviewed.id)

    items = client.get('/api/v2/notifications', headers=_auth(world['admin_a'])).get_json()['data']['items']
    by_alert = {i['data'].get('alert_id'): i for i in items}
    assert by_alert[reviewed.id]['alert_status'] == 'handled'
    assert by_alert[open_alert.id]['alert_status'] == 'yet_to_handle'
    assert 'alert_status' not in by_alert[None]   # not an alert


def test_review_reaches_every_bell_even_after_read(client, world, monkeypatch):
    from app.services.notification_service import socketio
    from app.services.visitor_service import VisitorService
    org = world['org_a']
    alert, notif = _real_alert(org)
    admin = _auth(world['admin_a'])
    assert client.put(f'/api/v2/notifications/{notif.id}/read', headers=admin).status_code == 200
    emitted = []
    monkeypatch.setattr(socketio, 'emit', lambda event, payload, room=None: emitted.append((event, payload, room)))
    VisitorService.acknowledge_alert(org.id, alert.id, world['admin_a'].id)
    assert any(e == 'alert_handled' and p['id'] == alert.id and r == f'org_{org.id}' for e, p, r in emitted)
    assert any(e == 'notifications_read' and notif.id in p['ids'] for e, p, r in emitted)
    items = client.get('/api/v2/notifications', headers=_auth(world['guard_a'])).get_json()['data']['items']
    assert items[0]['alert_status'] == 'handled' and items[0]['is_read']


def test_direct_admin_notification_is_private(client, world, monkeypatch):
    from app.services.notification_service import socketio
    rooms = []
    monkeypatch.setattr(socketio, 'emit', lambda event, payload, room=None: rooms.append(room))
    admin = world['admin_a']
    notif = NotificationService.create_notification(world['org_a'].id, 'late_arrival', 'Late', 'Late', user_id=admin.id)
    assert rooms == [f'user_{admin.id}']
    for other in ['guard_a', 'admin_b']:
        assert client.put(f'/api/v2/notifications/{notif.id}/read', headers=_auth(world[other])).status_code == 404
    assert client.put(f'/api/v2/notifications/{notif.id}/read', headers=_auth(admin)).status_code == 200


def test_inactive_organization_rejects_login_and_new_notifications(client, world):
    org = world['org_a']
    admin = world['admin_a']
    auth = _auth(admin)
    org.is_active = False
    db.session.commit()
    from app.utils.exceptions import AuthenticationError
    with pytest.raises(AuthenticationError):
        AuthService.login(admin.username, 'Password!1')
    assert client.get('/api/v2/notifications', headers=auth).status_code == 403
    assert NotificationService.create_notification(org.id, 'security_alert', 'Test', 'Test') is None
    assert Notification.query.count() == 0


def test_alerts_list_open_reviewed_all(client, world):
    from app.services.visitor_service import VisitorService
    reviewed, _ = _real_alert(world['org_a'])
    open_alert, _ = _real_alert(world['org_a'])
    VisitorService.acknowledge_alert(world['org_a'].id, reviewed.id, world['admin_a'].id)

    def ids(query):
        res = client.get(f"/api/v2/organizations/{world['org_a'].id}/visitors/alerts?{query}",
                         headers=_auth(world['sa']))
        assert res.status_code == 200, res.get_json()
        return {a['id']: a for a in res.get_json()['data']['alerts']}

    assert set(ids('status=open')) == {open_alert.id}
    assert set(ids('unacknowledged_only=true')) == {open_alert.id}   # older callers
    got = ids('status=reviewed')
    assert set(got) == {reviewed.id}
    assert got[reviewed.id]['handled_by_name'] == 'admin_a'
    assert set(ids('status=all')) == {reviewed.id, open_alert.id}
    open_alert.alert_type = 'person_unverified'
    db.session.commit()
    assert set(ids('status=all&alert_types=unknown,person_unverified')) == {open_alert.id}
    assert not ids('status=reviewed&alert_types=person_unverified')
    assert not ids('status=open&org_to=2000-01-01')


def test_person_search_and_reviewed_photo_cleanup(client, world, monkeypatch):
    from datetime import datetime
    from app.models import OrganizationVisitor
    from app.models.audit_log import AuditLog
    org = world['org_a']
    alert, _ = _real_alert(org)
    other, _ = _real_alert(world['org_b'])
    pending, _ = _real_alert(org)
    visitor = OrganizationVisitor(organization_id=org.id, name='Ravi Roy', phone='9876543210')
    db.session.add(visitor)
    db.session.flush()
    alert.visitor_id = visitor.id
    from app.models import FloorLog
    from app.services.floor_log_service import FloorLogService
    from app.utils import modules as mod
    monkeypatch.setattr(mod, 'modules_for_org_id', lambda _: {mod.VISITOR_MANAGEMENT: True})
    org.timezone = 'Asia/Kolkata'
    db.session.add(FloorLog(organization_id=org.id, person_type='visitor', visitor_id=visitor.id,
                            alert_id=alert.id, first_seen_at=datetime(2026, 12, 20, 19)))
    alert.alert_time = datetime(2026, 12, 20, 19)
    alert.alert_status = other.alert_status = 'handled'
    alert.annotated_image_base64 = other.annotated_image_base64 = pending.annotated_image_base64 = 'abc'
    db.session.commit()
    url = f'/api/v2/organizations/{org.id}/visitors/alerts'
    day = datetime(2026, 12, 21).date()
    logs, count, summary = FloorLogService.list_logs(org.id, {
        'q': 'Ravi', 'date_from': day, 'date_to': day, 'person_types': ['visitor']})
    assert count == summary['visitor'] == 1
    assert FloorLogService.serialize_many(logs)[0]['has_snapshot']
    auth = _auth(world['admin_a'])
    for term, total in [('ravi', 1), ('65432', 1), ('missing', 0), ('_', 0)]:
        res = client.get(url, headers=auth, query_string={
            'q': term, 'org_from': '2026-12-21', 'org_to': '2026-12-21', 'status': 'all'})
        assert res.get_json()['data']['total'] == total
    assert client.get(url + '?org_from=2026-12-22&org_to=2026-12-21', headers=auth).status_code == 400
    cleanup = url + '/cleanup'
    assert client.post(cleanup, headers=_auth(world['guard_a']), json={'ids': [alert.id]}).status_code == 403
    for invalid in (pending, other):
        assert client.post(cleanup, headers=auth, json={'ids': [alert.id, invalid.id]}).status_code == 409
        assert alert.annotated_image_base64 == invalid.annotated_image_base64 == 'abc'
    res = client.post(cleanup, headers=auth, json={'ids': [alert.id]})
    assert res.status_code == 200, res.get_json()
    db.session.refresh(alert)
    assert alert.annotated_image_base64 is None and alert.visitor_id == visitor.id
    assert not FloorLogService.serialize_many(logs)[0]['has_snapshot']
    audit = AuditLog.query.filter_by(action='delete_alert_photos', organization_id=org.id).one()
    assert audit.user_id == world['admin_a'].id and audit.new_values['alert_ids'] == [alert.id]


def test_push_title_names_person_and_camera(client, world):
    _subscribe(client, world['admin_a'], 'a')
    NotificationService.create_notification(
        organization_id=world['org_a'].id, type='security_alert', title='Alert: Ravi on Server Room',
        message='Not allowed on this floor — Floor 3, 09:12:00.',
        data={'visitor_name': 'Ravi', 'camera_name': 'Server Room'})
    data = world['sent'][0]['data']
    assert data['title'] == 'Ravi seen at Server Room'
    assert data['body'] == 'Not allowed on this floor — Floor 3, 09:12:00.\nOrg A'
