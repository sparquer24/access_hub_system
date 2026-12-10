"""
Event Management API tests (SQLite). SQLite ignores row locks, so concurrent
registrations against the capacity limit are not covered here.
"""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from flask_jwt_extended import create_access_token

from app import db
from app.models import Organization, Role, User
from app.models.event import Event, EventCheckin, EventRegistration

ALL_MODULES = {
    'employee_attendance': True, 'visitor_management': False, 'access_control': False,
    'lpr_integration': False, 'event_management': True,
}


def _local(dt):
    return dt.strftime('%Y-%m-%dT%H:%M')


def ist_now():
    """Wall-clock now in the test events' time zone."""
    return datetime.now(ZoneInfo('Asia/Kolkata')).replace(tzinfo=None)


@pytest.fixture
def world(app):
    roles = {
        'super_admin': Role(name='super_admin', permissions={'*': ['*']}),
        'org_admin': Role(name='org_admin', permissions={'events': ['manage', 'checkin']}),
        'security': Role(name='security', permissions={'events': ['checkin']}),
        'manager': Role(name='manager', permissions={'employees': ['read']}),
    }
    db.session.add_all(roles.values())
    org_a = Organization(name='Org A', code='ORGA', organization_type='office', timezone='Asia/Kolkata',
                         is_active=True, enabled_features=dict(ALL_MODULES))
    org_b = Organization(name='Org B', code='ORGB', organization_type='office', timezone='UTC',
                         is_active=True, enabled_features=dict(ALL_MODULES))
    org_off = Organization(name='Org Off', code='ORGOFF', organization_type='office', timezone='UTC',
                           is_active=True, enabled_features={**ALL_MODULES, 'event_management': False})
    db.session.add_all([org_a, org_b, org_off])
    db.session.commit()

    def user(name, role, org):
        u = User(username=name, email=f'{name}@x.test', password_hash='x', role_id=roles[role].id,
                 organization_id=org.id if org else None, is_active=True)
        db.session.add(u)
        db.session.commit()
        return u

    users = {
        'admin_a': user('admin_a', 'org_admin', org_a),
        'admin_b': user('admin_b', 'org_admin', org_b),
        'admin_off': user('admin_off', 'org_admin', org_off),
        'security_a': user('security_a', 'security', org_a),
        'manager_a': user('manager_a', 'manager', org_a),
        'super': user('super', 'super_admin', None),
    }
    tokens = {k: create_access_token(identity=u.id) for k, u in users.items()}
    return {'org_a': org_a.id, 'org_b': org_b.id, 'org_off': org_off.id, 'tokens': tokens, 'users': users}


def h(world, who):
    return {'Authorization': f'Bearer {world["tokens"][who]}'}


def event_payload(**overrides):
    now = ist_now()
    payload = {
        'title': 'Tech Conference 2027',
        'venue': 'Hall 1',
        'timezone': 'Asia/Kolkata',
        'start_at': _local(now + timedelta(hours=1)),
        'end_at': _local(now + timedelta(days=2)),
        'visibility': 'PUBLIC',
        'form_fields': {'email': {'enabled': True, 'required': False}, 'phone': {'enabled': True, 'required': True},
                        'designation': {'enabled': True, 'required': False}, 'id_number': {'enabled': True, 'required': False}},
        'registration_types': [
            {'name': 'Individual', 'kind': 'INDIVIDUAL', 'capacity': 3},
            {'name': 'Company', 'kind': 'COMPANY', 'capacity': 12, 'min_participants': 1,
             'max_participants_per_registration': 10, 'requires_approval': True},
            {'name': 'Group', 'kind': 'GROUP', 'capacity': None, 'min_participants': 2,
             'max_participants_per_registration': 5},
        ],
    }
    payload.update(overrides)
    return payload


def make_event(client, world, org='org_a', who='admin_a', publish=True, **overrides):
    res = client.post(f'/api/v2/organizations/{world[org]}/events', json=event_payload(**overrides), headers=h(world, who))
    assert res.status_code == 201, res.get_json()
    event = res.get_json()['data']
    if publish:
        res = client.post(f'/api/v2/organizations/{world[org]}/events/{event["id"]}/publish', headers=h(world, who))
        assert res.status_code == 200, res.get_json()
        event = res.get_json()['data']
    return event


def type_id(event, name):
    return next(t['id'] for t in event['registration_types'] if t['name'] == name)


def person(i, **extra):
    return {'full_name': f'Person {i}', 'phone': f'98765{i:05d}', 'email': f'p{i}@x.test', **extra}


def public_register(client, event, type_name, people, **extra):
    body = {'registration_type_id': type_id(event, type_name), 'participants': people, **extra}
    return client.post(f'/api/v2/public/events/{event["slug"]}/registrations', json=body)


# --- Events ------------------------------------------------------------------

def test_org_can_create_multiple_events_and_list_them(client, world):
    make_event(client, world, title='Event One')
    make_event(client, world, title='Event Two', publish=False)
    res = client.get(f'/api/v2/organizations/{world["org_a"]}/events', headers=h(world, 'admin_a'))
    titles = {e['title'] for e in res.get_json()['data']}
    assert titles == {'Event One', 'Event Two'}


def test_times_round_trip_in_event_timezone(client, world):
    event = make_event(client, world, start_at='2030-01-10T09:00', end_at='2030-01-12T18:00')
    assert event['start_at'] == '2030-01-10T09:00' and event['end_at'] == '2030-01-12T18:00'
    stored = db.session.get(Event, event['id'])
    assert stored.start_at == datetime(2030, 1, 10, 3, 30)  # IST -> UTC


def test_validation_errors_are_per_field(client, world):
    res = client.post(f'/api/v2/organizations/{world["org_a"]}/events',
                      json=event_payload(title='', end_at='2000-01-01T00:00'), headers=h(world, 'admin_a'))
    assert res.status_code == 400
    errors = res.get_json()['errors']
    assert 'title' in errors


def test_organisations_are_isolated(client, world):
    event = make_event(client, world)
    url = f'/api/v2/organizations/{world["org_a"]}/events/{event["id"]}'
    assert client.get(url, headers=h(world, 'admin_b')).status_code == 403
    # Using your own org id with someone else's event id finds nothing
    assert client.get(f'/api/v2/organizations/{world["org_b"]}/events/{event["id"]}', headers=h(world, 'admin_b')).status_code == 404
    assert client.get(f'{url}/registrations', headers=h(world, 'admin_b')).status_code == 403
    assert client.post(f'{url}/check-in/lookup', json={'code': 'x'}, headers=h(world, 'admin_b')).status_code == 403
    assert client.get(url, headers=h(world, 'super')).status_code == 200


def test_role_permissions(client, world):
    event = make_event(client, world)
    base = f'/api/v2/organizations/{world["org_a"]}'
    assert client.get(f'{base}/events', headers=h(world, 'security_a')).status_code == 403
    assert client.get(f'{base}/event-check-in/events', headers=h(world, 'security_a')).status_code == 200
    assert client.get(f'{base}/events/{event["id"]}/check-in', headers=h(world, 'security_a')).status_code == 200
    assert client.get(f'{base}/event-check-in/events', headers=h(world, 'manager_a')).status_code == 403
    assert client.get(f'{base}/events', headers=h(world, 'manager_a')).status_code == 403


def test_module_off_refuses_admin_api(client, world):
    res = client.get(f'/api/v2/organizations/{world["org_off"]}/events', headers=h(world, 'admin_off'))
    assert res.status_code == 403
    assert res.get_json()['error_code'] == 'MODULE_DISABLED'


def test_unlisted_event_not_discoverable_but_opens_by_link(client, world):
    public = make_event(client, world, title='Open Day')
    unlisted = make_event(client, world, title='Private Briefing', visibility='UNLISTED')
    assert unlisted['slug'].startswith('private-briefing-') and len(unlisted['slug']) > len('private-briefing-')
    listed = client.get('/api/v2/public/events').get_json()['data']
    slugs = {e['slug'] for e in listed}
    assert public['slug'] in slugs and unlisted['slug'] not in slugs
    assert client.get(f'/api/v2/public/events/{unlisted["slug"]}').status_code == 200


def test_switching_to_unlisted_changes_the_link(client, world):
    event = make_event(client, world, title='Moving Event')
    old_slug = event['slug']
    res = client.put(f'/api/v2/organizations/{world["org_a"]}/events/{event["id"]}',
                     json={'visibility': 'UNLISTED'}, headers=h(world, 'admin_a'))
    assert res.status_code == 200
    assert res.get_json()['data']['slug'] != old_slug
    assert client.get(f'/api/v2/public/events/{old_slug}').status_code == 404


def test_draft_and_module_off_events_are_not_public(client, world):
    draft = make_event(client, world, publish=False)
    assert client.get(f'/api/v2/public/events/{draft["slug"]}').status_code == 404
    live = make_event(client, world, title='Switched Off Later')
    data = public_register(client, live, 'Individual', [person(1)]).get_json()['data']
    org = db.session.get(Organization, world['org_a'])
    org.enabled_features = {**ALL_MODULES, 'event_management': False}
    db.session.commit()
    assert client.get(f'/api/v2/public/events/{live["slug"]}').status_code == 404
    assert client.get(f'/api/v2/public/event-passes/{data["pass_token"]}').status_code == 404
    assert live['slug'] not in {e['slug'] for e in client.get('/api/v2/public/events').get_json()['data']}


# --- Registration ------------------------------------------------------------

def test_public_individual_registration_and_pass(client, world):
    event = make_event(client, world)
    res = public_register(client, event, 'Individual', [person(1, id_type='Aadhaar', id_last4='1234 5678 9012')])
    assert res.status_code == 201, res.get_json()
    data = res.get_json()['data']
    assert data['status'] == 'CONFIRMED' and data['qr'].startswith('AHEV1.') and data['pass_token']
    reg = EventRegistration.query.filter_by(registration_number=data['registration_number']).one()
    assert reg.participants[0].extra['id_last4'] == '9012'  # never the full ID number
    view = client.get(f'/api/v2/public/event-passes/{data["pass_token"]}')
    assert view.status_code == 200 and view.get_json()['data']['qr'] == data['qr']


def test_required_fields_follow_form_settings(client, world):
    event = make_event(client, world)
    res = public_register(client, event, 'Individual', [{'full_name': 'No Phone'}])
    assert res.status_code == 400
    assert 'participants.0.phone' in res.get_json()['errors']


def test_company_registration_counts_participants_and_needs_approval(client, world):
    event = make_event(client, world)
    people = [person(i) for i in range(10)]
    res = public_register(client, event, 'Company', people, company_name='ABC Technologies',
                          contact_name='Coordinator', contact_phone='9000000000')
    assert res.status_code == 201, res.get_json()
    data = res.get_json()['data']
    assert data['status'] == 'PENDING' and data['qr'] is None and data['participant_count'] == 10
    page = client.get(f'/api/v2/public/events/{event["slug"]}').get_json()['data']
    company = next(t for t in page['registration_types'] if t['name'] == 'Company')
    assert company['available'] == 2  # pending holds places


def test_capacity_is_per_type_and_refuses_when_full(client, world):
    event = make_event(client, world)
    for i in range(3):
        assert public_register(client, event, 'Individual', [person(i)]).status_code == 201
    full = public_register(client, event, 'Individual', [person(99)])
    assert full.status_code == 409 and full.get_json()['error_code'] == 'CAPACITY_FULL'
    # Other types are unaffected
    ok = public_register(client, event, 'Company', [person(50)], company_name='Solo Co', contact_name='Boss',
                         contact_phone='9111111111')
    assert ok.status_code == 201


def test_group_size_limits(client, world):
    event = make_event(client, world)
    res = public_register(client, event, 'Group', [person(1)], company_name='Friends', contact_name='Lead',
                          contact_phone='9222222222')
    assert res.status_code == 400 and 'participants' in res.get_json()['errors']


def test_organiser_override_and_cancellation_frees_places(client, world):
    event = make_event(client, world)
    base = f'/api/v2/organizations/{world["org_a"]}/events/{event["id"]}'
    tokens = []
    for i in range(3):
        tokens.append(public_register(client, event, 'Individual', [person(i)]).get_json()['data']['pass_token'])
    body = {'registration_type_id': type_id(event, 'Individual'), 'participants': [person(7)]}
    refused = client.post(f'{base}/registrations', json=body, headers=h(world, 'admin_a'))
    assert refused.status_code == 409 and refused.get_json()['error_code'] == 'CAPACITY_FULL'
    forced = client.post(f'{base}/registrations', json={**body, 'allow_over_capacity': True}, headers=h(world, 'admin_a'))
    assert forced.status_code == 201
    forced_data = forced.get_json()['data']
    assert forced_data['over_capacity'] and forced_data['status'] == 'CONFIRMED' and forced_data['pass_token']

    # Attendee cancels from the pass link: places come back for the public
    assert client.post(f'/api/v2/public/event-passes/{tokens[0]}/cancel').status_code == 200
    assert client.post(f'{base}/registrations/{forced_data["id"]}/cancel', headers=h(world, 'admin_a')).status_code == 200
    assert public_register(client, event, 'Individual', [person(8)]).status_code == 201


def test_rejected_registration_frees_places(client, world):
    event = make_event(client, world)
    base = f'/api/v2/organizations/{world["org_a"]}/events/{event["id"]}'
    pending = public_register(client, event, 'Company', [person(i) for i in range(10)], company_name='Big Co',
                              contact_name='Boss', contact_phone='9333333333').get_json()['data']
    reg = EventRegistration.query.filter_by(registration_number=pending['registration_number']).one()
    too_many = public_register(client, event, 'Company', [person(20 + i) for i in range(5)], company_name='Next Co',
                               contact_name='Boss2', contact_phone='9444444444')
    assert too_many.status_code == 409
    assert client.post(f'{base}/registrations/{reg.id}/reject', json={'reason': 'Duplicate company'},
                       headers=h(world, 'admin_a')).status_code == 200
    assert public_register(client, event, 'Company', [person(20 + i) for i in range(5)], company_name='Next Co',
                           contact_name='Boss2', contact_phone='9444444444').status_code == 201


def test_approval_turns_pending_into_a_working_pass(client, world):
    event = make_event(client, world)
    data = public_register(client, event, 'Company', [person(1)], company_name='Solo', contact_name='Boss',
                           contact_phone='9555555555').get_json()['data']
    reg = EventRegistration.query.filter_by(registration_number=data['registration_number']).one()
    res = client.post(f'/api/v2/organizations/{world["org_a"]}/events/{event["id"]}/registrations/{reg.id}/approve',
                      headers=h(world, 'admin_a'))
    assert res.status_code == 200
    view = client.get(f'/api/v2/public/event-passes/{data["pass_token"]}').get_json()['data']
    assert view['status'] == 'CONFIRMED' and view['qr']


def test_duplicates_warn_organiser_and_flag_public(client, world):
    event = make_event(client, world)
    base = f'/api/v2/organizations/{world["org_a"]}/events/{event["id"]}'
    assert public_register(client, event, 'Individual', [person(1)]).status_code == 201
    # Public: accepted, flagged
    again = public_register(client, event, 'Individual', [person(1, full_name='Same Phone')])
    assert again.status_code == 201
    flagged = EventRegistration.query.filter_by(registration_number=again.get_json()['data']['registration_number']).one()
    assert flagged.possible_duplicate
    # Organiser: warned until confirmed
    body = {'registration_type_id': type_id(event, 'Group'), 'company_name': 'Team', 'contact_name': 'Lead',
            'contact_phone': '9666666666', 'participants': [person(1), person(2)]}
    warn = client.post(f'{base}/registrations', json=body, headers=h(world, 'admin_a'))
    assert warn.status_code == 409 and warn.get_json()['error_code'] == 'DUPLICATE_WARNING'
    assert warn.get_json()['duplicates'][0]['matched_on'] in ('email', 'phone')
    ok = client.post(f'{base}/registrations', json={**body, 'confirm_duplicates': True}, headers=h(world, 'admin_a'))
    assert ok.status_code == 201 and ok.get_json()['data']['possible_duplicate']
    listed = client.get(f'{base}/registrations?duplicate=1', headers=h(world, 'admin_a')).get_json()
    assert listed['pagination']['total'] == 2


def test_registration_closed_outside_window(client, world):
    now = ist_now()
    event = make_event(client, world, registration_start=_local(now + timedelta(minutes=30)))
    res = public_register(client, event, 'Individual', [person(1)])
    assert res.status_code == 409 and res.get_json()['error_code'] == 'REGISTRATION_CLOSED'


def test_honeypot_blocks_bots(client, world):
    event = make_event(client, world)
    res = public_register(client, event, 'Individual', [person(1)], website='http://spam.example')
    assert res.status_code == 400


# --- Check-in ----------------------------------------------------------------

def _company(client, world, event, n=10):
    base = f'/api/v2/organizations/{world["org_a"]}/events/{event["id"]}'
    body = {'registration_type_id': type_id(event, 'Company'), 'company_name': 'ABC Technologies',
            'contact_name': 'Coordinator', 'contact_phone': '9777777777', 'participants': [person(i) for i in range(n)]}
    res = client.post(f'{base}/registrations', json=body, headers=h(world, 'admin_a'))
    assert res.status_code == 201, res.get_json()
    return base, res.get_json()['data']


def test_one_qr_partial_and_repeat_check_in(client, world):
    event = make_event(client, world)
    base, reg = _company(client, world, event)
    assert reg['status'] == 'CONFIRMED'  # organiser registrations are confirmed

    look = client.post(f'{base}/check-in/lookup', json={'code': reg['qr']}, headers=h(world, 'security_a')).get_json()['data']
    assert look['valid'] and len(look['registration']['participants']) == 10
    six = [p['id'] for p in look['registration']['participants'][:6]]
    res = client.post(f'{base}/check-in', json={'registration_id': reg['id'], 'participant_ids': six},
                      headers=h(world, 'security_a')).get_json()['data']
    assert len(res['checked_in_now']) == 6 and res['registration']['checked_in_today'] == 6

    # Repeat scan: who is in, and when; the other 4 can still come
    again = client.post(f'{base}/check-in/lookup', json={'code': reg['qr']}, headers=h(world, 'security_a')).get_json()['data']
    states = {p['id']: p for p in again['registration']['participants']}
    assert all(states[pid]['checked_in_today'] and states[pid]['checked_in_at'] for pid in six)
    dup = client.post(f'{base}/check-in', json={'registration_id': reg['id'], 'participant_ids': six[:2]},
                      headers=h(world, 'security_a')).get_json()['data']
    assert dup['checked_in_now'] == [] and len(dup['already_checked_in']) == 2
    assert EventCheckin.query.count() == 6

    rest = [p['id'] for p in again['registration']['participants'][6:]]
    client.post(f'{base}/check-in', json={'registration_id': reg['id'], 'participant_ids': rest}, headers=h(world, 'security_a'))
    final = client.post(f'{base}/check-in/lookup', json={'code': reg['registration_number']},
                        headers=h(world, 'security_a')).get_json()['data']
    assert final['reason'] == 'ALREADY_CHECKED_IN' and final['registration']['checked_in_today'] == 10


def test_bad_qr_codes_are_refused(client, world):
    event = make_event(client, world)
    other = make_event(client, world, title='Other Event')
    base, reg = _company(client, world, event, n=2)
    _, other_reg = _company(client, world, other, n=1)

    def lookup(code):
        return client.post(f'{base}/check-in/lookup', json={'code': code}, headers=h(world, 'admin_a')).get_json()['data']

    tampered = reg['qr'][:-3] + ('AAA' if not reg['qr'].endswith('AAA') else 'BBB')
    assert lookup(tampered)['reason'] == 'INVALID_QR'
    forged_id = reg['qr'].replace(reg['id'], other_reg['id'])
    assert lookup(forged_id)['reason'] == 'INVALID_QR'
    assert lookup(other_reg['qr'])['reason'] == 'WRONG_EVENT'

    reissued = client.post(f'{base}/registrations/{reg["id"]}/reissue-qr', headers=h(world, 'admin_a')).get_json()['data']
    assert lookup(reg['qr'])['reason'] == 'QR_REPLACED'
    assert lookup(reissued['qr'])['valid']

    client.post(f'{base}/registrations/{reg["id"]}/cancel', headers=h(world, 'admin_a'))
    cancelled = lookup(reissued['qr'])
    assert not cancelled['valid'] and cancelled['reason'] == 'CANCELLED'
    res = client.post(f'{base}/check-in', json={'registration_id': reg['id'], 'participant_ids': [reg['participants'][0]['id']]},
                      headers=h(world, 'admin_a'))
    assert res.status_code == 409


def test_pending_registration_cannot_check_in(client, world):
    event = make_event(client, world)
    data = public_register(client, event, 'Company', [person(1)], company_name='Solo', contact_name='Boss',
                           contact_phone='9888888888').get_json()['data']
    base = f'/api/v2/organizations/{world["org_a"]}/events/{event["id"]}'
    res = client.post(f'{base}/check-in/lookup', json={'code': data['registration_number']}, headers=h(world, 'admin_a'))
    assert res.get_json()['data']['reason'] == 'PENDING'


def test_check_in_not_open_until_two_hours_before(client, world):
    now = ist_now()
    event = make_event(client, world, start_at=_local(now + timedelta(days=3)), end_at=_local(now + timedelta(days=4)))
    base, reg = _company(client, world, event, n=1)
    look = client.post(f'{base}/check-in/lookup', json={'code': reg['qr']}, headers=h(world, 'admin_a')).get_json()['data']
    assert look['reason'] == 'WINDOW_CLOSED'


def test_new_pass_link_replaces_old_and_qr_photo_cannot_cancel(client, world):
    event = make_event(client, world)
    data = public_register(client, event, 'Individual', [person(1)]).get_json()['data']
    reg = EventRegistration.query.filter_by(registration_number=data['registration_number']).one()
    base = f'/api/v2/organizations/{world["org_a"]}/events/{event["id"]}'
    new = client.post(f'{base}/registrations/{reg.id}/new-pass-link', headers=h(world, 'admin_a')).get_json()['data']
    assert client.get(f'/api/v2/public/event-passes/{data["pass_token"]}').status_code == 404
    assert client.get(f'/api/v2/public/event-passes/{new["pass_token"]}').status_code == 200
    # The QR text is not a pass link
    assert client.post(f'/api/v2/public/event-passes/{data["qr"]}/cancel').status_code == 404


def test_attendee_cannot_cancel_after_check_in(client, world):
    event = make_event(client, world)
    data = public_register(client, event, 'Individual', [person(1)]).get_json()['data']
    reg = EventRegistration.query.filter_by(registration_number=data['registration_number']).one()
    base = f'/api/v2/organizations/{world["org_a"]}/events/{event["id"]}'
    client.post(f'{base}/check-in', json={'registration_id': reg.id, 'participant_ids': [reg.participants[0].id]},
                headers=h(world, 'admin_a'))
    assert client.get(f'/api/v2/public/event-passes/{data["pass_token"]}').get_json()['data']['can_cancel'] is False
    assert client.post(f'/api/v2/public/event-passes/{data["pass_token"]}/cancel').status_code == 409


# --- Reports, editing rules --------------------------------------------------

def test_summary_and_export(client, world):
    event = make_event(client, world)
    base, reg = _company(client, world, event, n=4)
    public_register(client, event, 'Individual', [person(90)])
    client.post(f'{base}/check-in', json={'registration_id': reg['id'], 'participant_ids': [p['id'] for p in reg['participants'][:3]]},
                headers=h(world, 'admin_a'))
    s = client.get(f'{base}/summary', headers=h(world, 'admin_a')).get_json()['data']
    assert s['totals']['participants'] == 5 and s['totals']['checked_in'] == 3 and s['totals']['not_arrived'] == 2
    assert s['by_kind']['COMPANY']['participants'] == 4 and s['by_kind']['INDIVIDUAL']['registrations'] == 1
    xlsx = client.get(f'{base}/export?level=participants', headers=h(world, 'admin_a'))
    assert xlsx.status_code == 200 and 'spreadsheetml' in xlsx.headers['Content-Type'] and len(xlsx.data) > 1000


def test_capacity_cannot_drop_below_taken_and_types_with_registrations_stay(client, world):
    event = make_event(client, world)
    _company(client, world, event, n=5)
    url = f'/api/v2/organizations/{world["org_a"]}/events/{event["id"]}'
    types = event['registration_types']
    shrink = [dict(t, capacity=3) if t['name'] == 'Company' else t for t in types]
    res = client.put(url, json={'registration_types': shrink}, headers=h(world, 'admin_a'))
    assert res.status_code == 400
    removed = [t for t in types if t['name'] != 'Company']
    res = client.put(url, json={'registration_types': removed}, headers=h(world, 'admin_a'))
    assert res.status_code == 400
    assert client.delete(url, headers=h(world, 'admin_a')).status_code == 409


def test_cancelled_event_blocks_registration_and_check_in(client, world):
    event = make_event(client, world)
    base, reg = _company(client, world, event, n=1)
    client.post(f'{base}/cancel', headers=h(world, 'admin_a'))
    assert public_register(client, event, 'Individual', [person(1)]).status_code == 409
    look = client.post(f'{base}/check-in/lookup', json={'code': reg['qr']}, headers=h(world, 'admin_a')).get_json()['data']
    assert not look['valid']
    page = client.get(f'/api/v2/public/events/{event["slug"]}').get_json()['data']
    assert page['registration_state'] == 'cancelled'


def test_categories_seeded_and_editable(client, world):
    base = f'/api/v2/organizations/{world["org_a"]}/event-categories'
    cats = client.get(base, headers=h(world, 'admin_a')).get_json()['data']
    assert 'Conference' in {c['name'] for c in cats}
    assert client.post(base, json={'name': 'Hackathon'}, headers=h(world, 'admin_a')).status_code == 201
    assert client.post(base, json={'name': 'hackathon'}, headers=h(world, 'admin_a')).status_code == 400


def test_public_rate_limit(app, client, world):
    app.config['RATE_LIMIT_IN_TESTS'] = True
    event = make_event(client, world)
    codes = [public_register(client, event, 'Group', [person(1), person(2)], company_name='G', contact_name='L',
                             contact_phone='9999999999').status_code for _ in range(11)]
    assert codes[-1] == 429
