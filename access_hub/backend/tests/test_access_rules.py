"""
Access rules engine: zones, grants, visit zones and hours,
watchlist, former employees, emergency override, and the admin API.
Camera events go through /api/internal/presence/event like the recognizer's.
"""
from datetime import date, datetime, time, timedelta

import pytest
from flask_jwt_extended import create_access_token

from app import db
from app.models import (
    AccessGrant, AccessWatchlist, AccessZone, Alert, Camera, Department, Employee, FloorLog, Location,
    Organization, OrganizationVisitor, Role, User,
)
from app.models.visitor import VisitorHistoryDetails

KEY = "test-service-key"
MODULES = {'employee_attendance': True, 'visitor_management': True, 'access_control': True,
           'lpr_integration': False, 'event_management': False}
# A Wednesday, 06:00 UTC; the test organization runs on UTC with 09:00-18:00 Mon-Fri hours
DAY = date(2026, 12, 9)
T_WORK = datetime(2026, 12, 9, 11, 0)
T_NIGHT = datetime(2026, 12, 9, 23, 0)


@pytest.fixture
def w(app, monkeypatch):
    monkeypatch.setenv("INTERNAL_SERVICE_KEY", KEY)
    monkeypatch.delenv("REQUIRE_EVENT_ORGANIZATION", raising=False)
    monkeypatch.delenv("UNKNOWN_ALERTS_ALL_CAMERAS", raising=False)

    roles = {
        'org_admin': Role(name='org_admin', permissions={'cameras': ['create', 'read', 'update', 'delete']}),
        'security': Role(name='security', permissions={'cameras': ['read']}),
        'reception': Role(name='receptionist', permissions={'visitors': ['create', 'read', 'update']}),
        'employee': Role(name='employee', permissions={}),
    }
    db.session.add_all(roles.values())
    org = Organization(name='Org', code='ORG_AR', organization_type='office', timezone='UTC', is_active=True,
                       enabled_features=dict(MODULES), working_hours={'start': '09:00', 'end': '18:00',
                                                                      'days': [1, 2, 3, 4, 5]})
    other = Organization(name='Other', code='ORG_AR2', organization_type='office', timezone='UTC',
                         is_active=True, enabled_features=dict(MODULES))
    no_mod = Organization(name='NoMod', code='ORG_AR3', organization_type='office', timezone='UTC',
                          is_active=True, enabled_features={**MODULES, 'visitor_management': False,
                                                            'access_control': False})
    db.session.add_all([org, other, no_mod])
    db.session.flush()

    it = Department(organization_id=org.id, name='IT', code='IT', is_active=True)
    sales = Department(organization_id=org.id, name='Sales', code='SAL', is_active=True)
    lobby_loc = Location(organization_id=org.id, name='Lobby', location_type='BOTH', floor='Ground Floor')
    floor3 = Location(organization_id=org.id, name='Floor 3', location_type='BOTH', floor='3rd Floor')
    other_loc = Location(organization_id=other.id, name='X', location_type='BOTH', floor='1')
    db.session.add_all([it, sales, lobby_loc, floor3, other_loc])
    db.session.flush()

    def user(name, role, o):
        u = User(username=name, email=f'{name}@x.test', password_hash='x', role_id=roles[role].id,
                 organization_id=o.id, is_active=True)
        db.session.add(u)
        db.session.flush()
        return u

    def employee(name, dept, **kw):
        u = user(name, 'employee', org)
        e = Employee(user_id=u.id, organization_id=org.id, department_id=dept.id, employee_code=name,
                     full_name=name.title(), is_active=True, **kw)
        db.session.add(e)
        db.session.flush()
        return e

    def camera(name, loc, o=org, **kw):
        c = Camera(organization_id=o.id, location_id=loc.id, name=name, camera_type='CCTV',
                   source_type='IP_CAMERA', source_url=f'rtsp://{name}', is_active=True,
                   visitor_tracking_enabled=False, **kw)
        db.session.add(c)
        db.session.flush()
        return c

    zones = {
        'lobby': AccessZone(organization_id=org.id, name='Lobby', policy='public', alert_unknown=False),
        'office': AccessZone(organization_id=org.id, name='Office floors', policy='staff_only',
                             schedule='working_hours'),
        'server': AccessZone(organization_id=org.id, name='Server room', policy='restricted'),
        'roof': AccessZone(organization_id=org.id, name='Roof', policy='no_entry'),
    }
    db.session.add_all(zones.values())
    db.session.flush()
    cams = {
        'lobby': camera('lobby-cam', lobby_loc, zone_id=zones['lobby'].id),
        'office': camera('office-cam', floor3, zone_id=zones['office'].id),
        'server': camera('server-cam', floor3, zone_id=zones['server'].id),
        'roof': camera('roof-cam', floor3, zone_id=zones['roof'].id),
        'plain': camera('plain-cam', floor3),  # no zone: old rules
        'other': camera('other-cam', other_loc, o=other),
    }
    emps = {
        'dev': employee('dev', it, designation='Engineer'),
        'rep': employee('rep', sales, designation='Sales Executive', employment_type='intern'),
    }
    visitor = OrganizationVisitor(organization_id=org.id, name='Guest', phone='+910000000002')
    db.session.add(visitor)
    db.session.flush()
    visit = VisitorHistoryDetails(visitor_id=visitor.id, organization_id=org.id, purpose_of_visit='Meeting',
                                  allowed_location_id=floor3.id, allowed_floor='3rd Floor', from_date=DAY,
                                  to_date=DAY, check_in_time=T_WORK - timedelta(hours=1), is_checked_in=True)
    db.session.add(visit)
    users = {'admin': user('admin', 'org_admin', org), 'security': user('sec', 'security', org),
             'reception': user('rec', 'reception', org), 'staff': emps['dev'].user,
             'other_admin': user('oadmin', 'org_admin', other), 'nomod_admin': user('nadmin', 'org_admin', no_mod)}
    db.session.commit()
    return {
        'org': org.id, 'other': other.id, 'no_mod': no_mod.id,
        'it': it.id, 'zones': {k: z.id for k, z in zones.items()}, 'cams': {k: c.id for k, c in cams.items()},
        'emps': {k: e.id for k, e in emps.items()}, 'visitor': visitor.id, 'visit': visit.id,
        'tokens': {k: create_access_token(identity=u.id) for k, u in users.items()},
    }


def seen(client, w, cam, at, **person):
    body = {'camera_id': w['cams'][cam], 'timestamp': at.isoformat(), **person}
    resp = client.post('/api/internal/presence/event', json=body, headers={'X-Service-Key': KEY})
    assert resp.status_code == 200, resp.get_json()
    return resp.get_json()


def emp(client, w, who, cam, at=T_WORK):
    return seen(client, w, cam, at, person_type='employee', employee_id=w['emps'][who])


def vis(client, w, cam, at=T_WORK):
    return seen(client, w, cam, at, person_type='visitor', visitor_id=w['visitor'])


def alert_of(result):
    return db.session.get(Alert, result['alert_id']) if result.get('alert_id') else None


def grant(w, zone, **kw):
    g = AccessGrant(organization_id=w['org'], zone_id=w['zones'][zone], **kw)
    db.session.add(g)
    db.session.commit()
    return g


class TestEmployeeRules:
    def test_camera_without_zone_never_alerts_on_employees(self, client, w):
        r = emp(client, w, 'dev', 'plain', T_NIGHT)
        assert r['access_status'] == 'authorized' and r['alert_id'] is None

    def test_restricted_zone_without_permission_is_critical(self, client, w):
        r = emp(client, w, 'dev', 'server')
        a = alert_of(r)
        assert r['access_status'] == 'unauthorized' and r['reason'] == 'zone_restricted'
        assert a.alert_type == 'restricted_zone' and a.severity == 'critical' and a.employee_id == w['emps']['dev']

    def test_department_grant_allows_the_zone(self, client, w):
        grant(w, 'server', subject_type='department', subject_id=w['it'])
        assert emp(client, w, 'dev', 'server')['access_status'] == 'authorized'
        assert emp(client, w, 'rep', 'server')['access_status'] == 'unauthorized'

    @pytest.mark.parametrize('kw', [
        {'subject_type': 'designation', 'subject_value': 'engineer'},
        {'subject_type': 'role', 'subject_value': 'employee'},
        {'subject_type': 'all_employees'},
    ])
    def test_group_grants(self, client, w, kw):
        grant(w, 'server', **kw)
        assert emp(client, w, 'dev', 'server')['access_status'] == 'authorized'

    def test_employment_type_grant(self, client, w):
        grant(w, 'server', subject_type='employment_type', subject_value='intern')
        assert emp(client, w, 'rep', 'server')['access_status'] == 'authorized'
        assert emp(client, w, 'dev', 'server')['access_status'] == 'unauthorized'

    def test_temporary_grant_only_while_valid(self, client, w):
        grant(w, 'server', subject_type='employee', subject_id=w['emps']['dev'],
              valid_from=T_WORK - timedelta(hours=1), valid_until=T_WORK + timedelta(hours=1))
        assert emp(client, w, 'dev', 'server', T_WORK)['access_status'] == 'authorized'
        assert emp(client, w, 'dev', 'server', T_WORK + timedelta(hours=3))['reason'] == 'zone_restricted'

    def test_no_entry_zone_needs_an_explicit_grant(self, client, w):
        assert alert_of(emp(client, w, 'dev', 'roof')).severity == 'critical'
        grant(w, 'roof', subject_type='employee', subject_id=w['emps']['rep'], note='maintenance')
        assert emp(client, w, 'rep', 'roof')['access_status'] == 'authorized'

    def test_after_hours_in_a_working_hours_zone(self, client, w):
        assert emp(client, w, 'dev', 'office', T_WORK)['access_status'] == 'authorized'
        r = emp(client, w, 'dev', 'office', T_NIGHT)
        assert r['reason'] == 'after_hours' and alert_of(r).alert_type == 'after_hours'
        assert alert_of(r).severity == 'warning'

    def test_weekend_and_holiday_are_after_hours(self, client, w):
        assert emp(client, w, 'dev', 'office', datetime(2026, 12, 12, 11, 0))['reason'] == 'after_hours'  # Saturday
        from app.models import Holiday
        db.session.add(Holiday(organization_id=w['org'], name='Festival', date=DAY))
        db.session.commit()
        assert emp(client, w, 'dev', 'office', T_WORK)['reason'] == 'after_hours'

    def test_any_time_grant_ignores_open_hours(self, client, w):
        grant(w, 'office', subject_type='employee', subject_id=w['emps']['dev'], any_time=True)
        assert emp(client, w, 'dev', 'office', T_NIGHT)['access_status'] == 'authorized'

    def test_custom_overnight_hours(self, client, w):
        zone = db.session.get(AccessZone, w['zones']['office'])
        zone.schedule, zone.custom_start, zone.custom_end = 'custom', time(22, 0), time(6, 0)
        db.session.commit()
        assert emp(client, w, 'dev', 'office', T_NIGHT)['access_status'] == 'authorized'
        assert emp(client, w, 'dev', 'office', T_WORK)['reason'] == 'after_hours'

    def test_zone_severity_override(self, client, w):
        db.session.get(AccessZone, w['zones']['server']).severity = 'warning'
        db.session.commit()
        assert alert_of(emp(client, w, 'dev', 'server')).severity == 'warning'

    def test_inactive_zone_is_ignored(self, client, w):
        db.session.get(AccessZone, w['zones']['server']).is_active = False
        db.session.commit()
        assert emp(client, w, 'dev', 'server')['access_status'] == 'authorized'

    def test_violation_alerts_are_merged(self, client, w):
        first = emp(client, w, 'dev', 'server', T_WORK)
        again = emp(client, w, 'dev', 'server', T_WORK + timedelta(seconds=30))
        assert again['alert_id'] == first['alert_id'] and again['alert_created'] is False


class TestWatchlistAndFormer:
    def test_blocked_employee_is_critical_everywhere(self, client, w):
        db.session.add(AccessWatchlist(organization_id=w['org'], person_type='employee',
                                       employee_id=w['emps']['dev'], level='blocked'))
        db.session.commit()
        r = emp(client, w, 'dev', 'plain')
        assert r['reason'] == 'blocklisted' and alert_of(r).alert_type == 'blocklist'
        assert alert_of(r).severity == 'critical'

    def test_watched_employee_is_allowed_with_a_warning(self, client, w):
        db.session.add(AccessWatchlist(organization_id=w['org'], person_type='employee',
                                       employee_id=w['emps']['dev'], level='watch'))
        db.session.commit()
        r = emp(client, w, 'dev', 'plain')
        assert r['access_status'] == 'authorized' and alert_of(r).alert_type == 'watchlist'

    def test_expired_watchlist_entry_is_ignored(self, client, w):
        db.session.add(AccessWatchlist(organization_id=w['org'], person_type='employee', level='blocked',
                                       employee_id=w['emps']['dev'], expires_at=T_WORK - timedelta(days=1)))
        db.session.commit()
        assert emp(client, w, 'dev', 'plain')['alert_id'] is None

    def test_blocked_visitor_with_open_visit(self, client, w):
        db.session.add(AccessWatchlist(organization_id=w['org'], person_type='visitor',
                                       visitor_id=w['visitor'], level='blocked'))
        db.session.commit()
        r = vis(client, w, 'plain')
        assert r['reason'] == 'blocklisted' and alert_of(r).severity == 'critical'

    def test_former_employee_is_alerted_not_rejected(self, client, w):
        db.session.get(Employee, w['emps']['rep']).is_active = False
        db.session.commit()
        r = emp(client, w, 'rep', 'plain')
        assert r['access_status'] == 'unauthorized' and r['reason'] == 'former_employee'
        assert r['attendance_recorded'] is False
        a = alert_of(r)
        assert a.alert_type == 'former_employee' and a.severity == 'critical'


class TestVisitorRules:
    def _zones(self, w, *names):
        visit = db.session.get(VisitorHistoryDetails, w['visit'])
        visit.allowed_zones = [db.session.get(AccessZone, w['zones'][n]) for n in names]
        db.session.commit()

    def test_restricted_zone_allowed_when_in_the_visit(self, client, w):
        assert alert_of(vis(client, w, 'server')).severity == 'critical'
        self._zones(w, 'server')
        assert vis(client, w, 'server', T_WORK + timedelta(minutes=5))['access_status'] == 'authorized'

    def test_staff_only_zone_falls_back_to_the_floor_rule(self, client, w):
        # visit lists no zones: allowed floor 3 = the office camera's floor
        assert vis(client, w, 'office')['access_status'] == 'authorized'

    def test_staff_only_zone_not_in_the_visit_zones(self, client, w):
        self._zones(w, 'server')
        r = vis(client, w, 'office')
        assert r['reason'] == 'zone_not_allowed' and alert_of(r).severity == 'warning'

    def test_no_entry_zone_for_visitors(self, client, w):
        r = vis(client, w, 'roof')
        assert r['reason'] == 'zone_no_entry' and alert_of(r).severity == 'critical'

    def test_visitor_type_grant(self, client, w):
        db.session.get(VisitorHistoryDetails, w['visit']).visitor_type = 'vendor'
        db.session.commit()
        grant(w, 'server', subject_type='visitor_type', subject_value='vendor')
        assert vis(client, w, 'server')['access_status'] == 'authorized'

    def test_public_zone_needs_no_visit(self, client, w):
        visit = db.session.get(VisitorHistoryDetails, w['visit'])
        visit.is_checked_in, visit.check_out_time = False, T_WORK - timedelta(days=2)
        db.session.commit()
        r = vis(client, w, 'lobby')
        assert r['access_status'] == 'authorized' and r['reason'] == 'public_zone' and r['alert_id'] is None

    def test_visit_hours(self, client, w):
        visit = db.session.get(VisitorHistoryDetails, w['visit'])
        visit.access_start_time, visit.access_end_time = time(10, 0), time(12, 0)
        db.session.commit()
        assert vis(client, w, 'office', T_WORK)['access_status'] == 'authorized'
        r = vis(client, w, 'office', datetime(2026, 12, 9, 15, 0))
        assert r['reason'] == 'outside_visit_hours' and alert_of(r) is not None

    def test_camera_without_zone_or_tracking_keeps_old_behaviour(self, client, w):
        self._zones(w, 'server')
        r = vis(client, w, 'plain')  # plain camera: no zone, visitor tracking off
        assert r['access_status'] == 'authorized' and r['alert_id'] is None


class TestUnknownAndEmergency:
    def test_unknown_in_public_zone_without_unknown_alerts_is_only_logged(self, client, w):
        r = seen(client, w, 'lobby', T_WORK, person_type='unknown')
        assert r['alert_id'] is None
        assert db.session.get(FloorLog, r['floor_log_id']).access_status == 'unauthorized'

    def test_unknown_in_restricted_zone_is_critical(self, client, w):
        r = seen(client, w, 'server', T_WORK, person_type='unknown')
        assert alert_of(r).severity == 'critical'
        r = seen(client, w, 'plain', T_WORK, person_type='unknown')
        assert alert_of(r).severity == 'warning'

    def test_emergency_suspends_zone_rules_but_not_the_blocklist(self, client, w):
        from app.services.access_rules_service import AccessRulesService
        AccessRulesService.set_emergency(w['org'], 30)
        db.session.commit()
        now = datetime.utcnow()
        # The fixture visit is dated DAY; move it to today so the test doesn't expire with the calendar.
        visit = db.session.get(VisitorHistoryDetails, w['visit'])
        visit.from_date = visit.to_date = now.date()
        visit.check_in_time = now - timedelta(hours=1)
        db.session.commit()
        assert emp(client, w, 'dev', 'roof', now)['access_status'] == 'authorized'
        assert vis(client, w, 'roof', now)['reason'] == 'emergency_override'
        db.session.add(AccessWatchlist(organization_id=w['org'], person_type='employee',
                                       employee_id=w['emps']['rep'], level='blocked'))
        db.session.commit()
        assert emp(client, w, 'rep', 'roof', now)['reason'] == 'blocklisted'


# ── admin API ──────────────────────────────────────────────────────────────

def h(w, who):
    return {'Authorization': f"Bearer {w['tokens'][who]}"}


def url(w, path, org='org'):
    return f"/api/v2/organizations/{w[org]}/access{path}"


class TestAdminApi:
    def test_zone_crud_and_cameras(self, client, w):
        r = client.post(url(w, '/zones'), json={'name': 'Lab', 'policy': 'restricted', 'schedule': 'custom',
                                                 'custom_start': '08:00', 'custom_end': '20:00',
                                                 'custom_days': [1, 2, 3]}, headers=h(w, 'admin'))
        assert r.status_code == 201, r.get_json()
        zone_id = r.get_json()['data']['id']
        from app.models import AuditLog
        audit = AuditLog.query.filter_by(entity_type='access_zone', entity_id=zone_id, action='create').one()
        assert audit.organization_id == w['org'] and audit.user_id
        assert client.post(url(w, '/zones'), json={'name': 'Lab'}, headers=h(w, 'admin')).status_code == 409

        cam = w['cams']['plain']
        r = client.put(url(w, f'/zones/{zone_id}/cameras'), json={'camera_ids': [cam]}, headers=h(w, 'admin'))
        assert r.status_code == 200 and db.session.get(Camera, cam).zone_id == zone_id
        r = client.put(url(w, f'/zones/{zone_id}/cameras'), json={'camera_ids': [w['cams']['other']]},
                       headers=h(w, 'admin'))
        assert r.status_code == 400  # another organization's camera

        listed = client.get(url(w, '/zones'), headers=h(w, 'security')).get_json()['data']['zones']
        assert next(z for z in listed if z['id'] == zone_id)['camera_ids'] == [cam]

        assert client.put(url(w, f'/zones/{zone_id}'), json={'policy': 'nope'},
                          headers=h(w, 'admin')).status_code == 400
        assert client.delete(url(w, f'/zones/{zone_id}'), headers=h(w, 'admin')).status_code == 200
        db.session.expire_all()
        assert db.session.get(Camera, cam).zone_id is None

    def test_custom_hours_need_start_and_end(self, client, w):
        r = client.post(url(w, '/zones'), json={'name': 'Gym', 'schedule': 'custom'}, headers=h(w, 'admin'))
        assert r.status_code == 400

    def test_grants(self, client, w):
        zone = w['zones']['server']
        ok = client.post(url(w, f'/zones/{zone}/grants'), json={
            'subject_type': 'department', 'subject_id': w['it'], 'any_time': True,
            'valid_until': '2027-01-01T00:00:00Z'}, headers=h(w, 'admin'))
        assert ok.status_code == 201, ok.get_json()
        assert ok.get_json()['data']['subject_name'] == 'IT'
        person = client.post(url(w, f'/zones/{zone}/grants'), json={
            'subject_type': 'employee', 'subject_id': w['emps']['rep']}, headers=h(w, 'admin'))
        assert person.status_code == 201 and person.get_json()['data']['subject_name'] == 'Rep'
        everyone = client.post(url(w, f'/zones/{zone}/grants'), json={'subject_type': 'all_employees'},
                               headers=h(w, 'admin'))
        assert everyone.get_json()['data']['subject_name'] is None
        # The zone list carries each zone's grants, named, in the order they were added
        listed = client.get(url(w, '/zones'), headers=h(w, 'security')).get_json()['data']['zones']
        server = next(z for z in listed if z['id'] == zone)
        assert [(g['subject_type'], g['subject_name']) for g in server['grants']] == [
            ('department', 'IT'), ('employee', 'Rep'), ('all_employees', None)]
        assert next(z for z in listed if z['id'] == w['zones']['roof'])['grants'] == []
        one = client.get(url(w, f'/zones/{zone}'), headers=h(w, 'security')).get_json()['data']
        assert [g['subject_name'] for g in one['grants']] == ['IT', 'Rep', None]
        bad = client.post(url(w, f'/zones/{zone}/grants'), json={'subject_type': 'role'}, headers=h(w, 'admin'))
        assert bad.status_code == 400
        wrong_org = client.post(url(w, f'/zones/{zone}/grants'),
                                json={'subject_type': 'employee', 'subject_id': 'nope'}, headers=h(w, 'admin'))
        assert wrong_org.status_code == 400
        gid = ok.get_json()['data']['id']
        assert client.delete(url(w, f'/grants/{gid}'), headers=h(w, 'admin')).status_code == 200

    def test_watchlist(self, client, w):
        body = {'person_type': 'employee', 'employee_id': w['emps']['dev'], 'level': 'blocked', 'reason': 'Terminated'}
        r = client.post(url(w, '/watchlist'), json=body, headers=h(w, 'admin'))
        assert r.status_code == 201
        assert client.post(url(w, '/watchlist'), json=body, headers=h(w, 'admin')).status_code == 409
        eid = r.get_json()['data']['id']
        r = client.put(url(w, f'/watchlist/{eid}'), json={'level': 'watch'}, headers=h(w, 'admin'))
        assert r.get_json()['data']['level'] == 'watch'
        assert client.delete(url(w, f'/watchlist/{eid}'), headers=h(w, 'admin')).status_code == 200

    def test_visit_access_by_reception(self, client, w):
        zone = w['zones']['server']
        r = client.put(url(w, f"/visits/{w['visit']}"),
                       json={'zone_ids': [zone], 'start_time': '10:00', 'end_time': '12:00'},
                       headers=h(w, 'reception'))
        assert r.status_code == 200, r.get_json()
        assert r.get_json()['data'] == {'visit_id': w['visit'], 'zone_ids': [zone],
                                        'start_time': '10:00', 'end_time': '12:00'}
        bad = client.put(url(w, f"/visits/{w['visit']}"), json={'start_time': '12:00', 'end_time': '10:00'},
                         headers=h(w, 'admin'))
        assert bad.status_code == 400

    def test_emergency(self, client, w):
        assert client.post(url(w, '/emergency'), json={'minutes': 0}, headers=h(w, 'security')).status_code == 400
        r = client.post(url(w, '/emergency'), json={'minutes': 30}, headers=h(w, 'security'))
        assert r.status_code == 200 and r.get_json()['data']['active'] is True
        r = client.delete(url(w, '/emergency'), headers=h(w, 'security'))
        assert r.get_json()['data']['active'] is False

    def test_permissions_and_tenancy(self, client, w):
        assert client.post(url(w, '/zones'), json={'name': 'X'}, headers=h(w, 'security')).status_code == 403
        assert client.get(url(w, '/zones'), headers=h(w, 'staff')).status_code == 403
        assert client.get(url(w, '/zones'), headers=h(w, 'other_admin')).status_code == 403
        zone = w['zones']['server']
        assert client.get(f"/api/v2/organizations/{w['other']}/access/zones/{zone}",
                          headers=h(w, 'other_admin')).status_code == 404
        assert client.get(url(w, '/zones', org='no_mod'), headers=h(w, 'nomod_admin')).status_code == 403
