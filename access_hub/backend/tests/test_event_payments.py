"""
UPI payments for paid registration types (SQLite): prices and GST, the
attendee sending their UPI reference, the organiser confirming it, holds that
run out, and organiser-added registrations paid offline or free.
"""
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

from app import db
from app.models.event import EventRegistration
from app.utils.event_helpers import utc_now
from test_event_management import event_payload, h, make_event, person, type_id, world  # noqa: F401 (fixture)

UPI = {'upi_id': 'aiconf@okaxis', 'payee_name': 'AI Conference Trust', 'gst_rate': 18, 'gstin': '36AABCS1429B1ZB'}

PAID_TYPES = [
    {'name': 'Panelist', 'kind': 'INDIVIDUAL', 'capacity': None, 'requires_approval': True, 'pass_category': 'SPEAKER'},
    {'name': 'Student', 'kind': 'INDIVIDUAL', 'capacity': 2, 'price': 1000},
    {'name': 'Corporate', 'kind': 'INDIVIDUAL', 'capacity': None, 'price': 5000},
    {'name': 'Defence team', 'kind': 'GROUP', 'capacity': None, 'price': '10000', 'min_participants': 2,
     'max_participants_per_registration': 20},
]


def settings_url(world, org='org_a'):
    return f'/api/v2/organizations/{world[org]}/event-payment-settings'


def set_up_upi(client, world, **overrides):
    res = client.put(settings_url(world), json={**UPI, **overrides}, headers=h(world, 'admin_a'))
    assert res.status_code == 200, res.get_json()
    return res.get_json()['data']


def paid_event(client, world, **overrides):
    set_up_upi(client, world)
    return make_event(client, world, registration_types=PAID_TYPES, **overrides)


def register(client, event, type_name, people=None, **extra):
    body = {'registration_type_id': type_id(event, type_name), 'participants': people or [person(1)], **extra}
    return client.post(f'/api/v2/public/events/{event["slug"]}/registrations', json=body)


def send_reference(client, token, reference):
    return client.post(f'/api/v2/public/event-passes/{token}/payment', json={'reference': reference})


def action(client, world, event, reg_id, name, **body):
    return client.post(f'/api/v2/organizations/{world["org_a"]}/events/{event["id"]}/registrations/{reg_id}/{name}',
                       json=body, headers=h(world, 'admin_a'))


def reg_by_number(number):
    return EventRegistration.query.filter_by(registration_number=number).one()


# --- Settings ----------------------------------------------------------------

def test_payment_settings_validate_upi_id_and_gstin(client, world):
    res = client.put(settings_url(world), json={'upi_id': 'not a upi id', 'payee_name': 'X', 'gst_rate': 40},
                     headers=h(world, 'admin_a'))
    errors = res.get_json()['errors']
    assert res.status_code == 400
    assert {'upi_id', 'payee_name', 'gst_rate'} <= set(errors)

    res = client.put(settings_url(world), json={**UPI, 'gstin': ''}, headers=h(world, 'admin_a'))
    assert res.get_json()['errors']['gstin'].startswith('Enter your GSTIN')

    data = set_up_upi(client, world)
    assert data['ready'] and data['gst_rate'] == 18 and data['gstin'] == '36AABCS1429B1ZB'
    # Defaults: 18% GST, not ready until a UPI ID is saved
    fresh = client.get(settings_url(world, 'org_b'), headers=h(world, 'admin_b')).get_json()['data']
    assert fresh['gst_rate'] == 18 and fresh['ready'] is False


def test_payment_settings_are_per_organisation(client, world):
    assert client.get(settings_url(world), headers=h(world, 'admin_b')).status_code == 403
    assert client.put(settings_url(world), json=UPI, headers=h(world, 'security_a')).status_code == 403


def test_paid_type_needs_upi_before_publishing(client, world):
    event = make_event(client, world, publish=False, registration_types=PAID_TYPES)
    res = client.post(f'/api/v2/organizations/{world["org_a"]}/events/{event["id"]}/publish', headers=h(world, 'admin_a'))
    assert res.status_code == 400
    assert 'UPI' in res.get_json()['errors']['registration_types']
    set_up_upi(client, world)
    res = client.post(f'/api/v2/organizations/{world["org_a"]}/events/{event["id"]}/publish', headers=h(world, 'admin_a'))
    assert res.status_code == 200


def test_prices_are_shown_in_rupees_and_validated(client, world):
    event = paid_event(client, world)
    prices = {t['name']: t['price'] for t in event['registration_types']}
    assert prices == {'Panelist': 0, 'Student': 1000, 'Corporate': 5000, 'Defence team': 10000}
    public = client.get(f'/api/v2/public/events/{event["slug"]}').get_json()['data']
    assert public['payment'] == {'currency': 'INR', 'gst_rate': 18, 'ready': True}

    bad = event_payload(registration_types=[{'name': 'X', 'kind': 'INDIVIDUAL', 'price': '12.345'}])
    res = client.post(f'/api/v2/organizations/{world["org_a"]}/events', json=bad, headers=h(world, 'admin_a'))
    assert 'registration_types.0.price' in res.get_json()['errors']


# --- Public registration and payment -----------------------------------------

def test_free_type_needs_no_payment(client, world):
    event = paid_event(client, world)
    data = register(client, event, 'Panelist').get_json()['data']
    assert data['status'] == 'PENDING' and data['payment'] is None  # approval, not payment
    assert data['pdf_available'] is True


def test_paid_registration_waits_for_payment_with_gst_and_upi_link(client, world):
    event = paid_event(client, world)
    res = register(client, event, 'Student')
    assert res.status_code == 201
    data = res.get_json()['data']
    assert data['status'] == 'PENDING' and data['qr'] is None and data['pdf_available'] is False
    pay = data['payment']
    assert pay['status'] == 'DUE'
    assert (pay['fee'], pay['tax'], pay['total'], pay['tax_rate']) == (1000, 180, 1180, 18)
    assert pay['due_at'] and pay['gstin'] == '36AABCS1429B1ZB'
    assert 'payment' in ' '.join(data['instructions']).lower()

    link = urlparse(pay['upi']['link'])
    query = parse_qs(link.query)
    assert link.scheme == 'upi' and query['pa'] == ['aiconf@okaxis'] and query['am'] == ['1180.00']
    assert query['pn'] == ['AI Conference Trust'] and query['cu'] == ['INR']
    assert query['tn'][0].startswith(data['registration_number'])

    # No pass PDF and no cancellation trouble before paying
    token = data['pass_token']
    assert client.get(f'/api/v2/public/event-passes/{token}/pdf').status_code == 409


def test_group_price_is_per_person(client, world):
    event = paid_event(client, world)
    people = [person(1), person(2), person(3)]
    data = register(client, event, 'Defence team', people, company_name='Shield Pvt Ltd', contact_name='Lead',
                    contact_phone='9999999999').get_json()['data']
    assert (data['payment']['fee'], data['payment']['tax'], data['payment']['total']) == (30000, 5400, 35400)


def test_full_flow_reference_then_organiser_confirms_and_pass_is_issued(client, world):
    event = paid_event(client, world)
    data = register(client, event, 'Corporate').get_json()['data']
    token, number = data['pass_token'], data['registration_number']

    assert send_reference(client, token, '12345').status_code == 400
    res = send_reference(client, token, '4123 4567 8901')
    assert res.status_code == 200, res.get_json()
    after = res.get_json()['data']
    assert after['payment']['status'] == 'SUBMITTED' and after['payment']['reference'] == '412345678901'
    assert after['status'] == 'PENDING' and after['qr'] is None
    assert after['can_cancel'] is False  # money has moved

    # The organiser sees it in "to verify"
    base = f'/api/v2/organizations/{world["org_a"]}/events/{event["id"]}/registrations'
    rows = client.get(f'{base}?payment=to_verify', headers=h(world, 'admin_a')).get_json()['data']
    assert [r['registration_number'] for r in rows] == [number]
    assert rows[0]['amount_total'] == 5900 and rows[0]['payment_reference'] == '412345678901'

    # Approve is refused while unpaid; confirming the payment confirms the registration
    reg_id = rows[0]['id']
    assert action(client, world, event, reg_id, 'approve').status_code == 409
    res = action(client, world, event, reg_id, 'verify-payment')
    assert res.status_code == 200
    detail = res.get_json()['data']
    assert detail['status'] == 'CONFIRMED' and detail['payment']['status'] == 'PAID'
    assert detail['payment']['verified_by'] == 'admin_a'

    passed = client.get(f'/api/v2/public/event-passes/{token}').get_json()['data']
    assert passed['status'] == 'CONFIRMED' and passed['qr'] and passed['pdf_available'] is True
    assert passed['payment']['status'] == 'PAID' and 'upi' not in passed['payment']
    assert client.get(f'/api/v2/public/event-passes/{token}/pdf').status_code == 200

    summary = client.get(f'/api/v2/organizations/{world["org_a"]}/events/{event["id"]}/summary',
                         headers=h(world, 'admin_a')).get_json()['data']
    assert summary['payments']['paid'] == 1 and summary['payments']['collected'] == 5900
    assert summary['payments']['gst_collected'] == 900


def test_payment_not_found_goes_back_to_due_with_note(client, world):
    event = paid_event(client, world)
    data = register(client, event, 'Corporate').get_json()['data']
    send_reference(client, data['pass_token'], '412345678901')
    reg = reg_by_number(data['registration_number'])
    res = action(client, world, event, reg.id, 'reject-payment', reason='No such UTR in our statement')
    assert res.status_code == 200
    passed = client.get(f'/api/v2/public/event-passes/{data["pass_token"]}').get_json()['data']
    assert passed['payment']['status'] == 'DUE' and passed['payment']['reference'] is None
    assert passed['payment']['note'] == 'No such UTR in our statement'
    # They can send it again
    assert send_reference(client, data['pass_token'], '412345678902').status_code == 200


def test_same_utr_cannot_pay_for_two_registrations(client, world):
    event = paid_event(client, world)
    first = register(client, event, 'Corporate', [person(1)]).get_json()['data']
    second = register(client, event, 'Corporate', [person(2)]).get_json()['data']
    assert send_reference(client, first['pass_token'], '412345678901').status_code == 200
    res = send_reference(client, second['pass_token'], '412345678901')
    assert res.status_code == 400 and 'already used' in res.get_json()['errors']['reference']


def test_unpaid_hold_runs_out_and_frees_the_place(client, world):
    event = paid_event(client, world)
    first = register(client, event, 'Student', [person(1)]).get_json()['data']
    register(client, event, 'Student', [person(2)])
    assert register(client, event, 'Student', [person(3)]).status_code == 409  # 2 places, both held

    reg = reg_by_number(first['registration_number'])
    reg.payment_due_at = utc_now() - timedelta(minutes=1)
    db.session.commit()

    passed = client.get(f'/api/v2/public/event-passes/{first["pass_token"]}').get_json()['data']
    assert passed['status'] == 'CANCELLED' and passed['cancel_reason'] == 'Payment not received in time'
    assert register(client, event, 'Student', [person(3)]).status_code == 201


def test_sent_reference_keeps_the_place(client, world):
    event = paid_event(client, world)
    first = register(client, event, 'Student', [person(1)]).get_json()['data']
    send_reference(client, first['pass_token'], '412345678901')
    reg = reg_by_number(first['registration_number'])
    reg.payment_due_at = utc_now() - timedelta(minutes=1)
    db.session.commit()
    passed = client.get(f'/api/v2/public/event-passes/{first["pass_token"]}').get_json()['data']
    assert passed['status'] == 'PENDING' and passed['payment']['status'] == 'SUBMITTED'


def test_unpaid_registration_cannot_check_in(client, world):
    event = paid_event(client, world)
    data = register(client, event, 'Corporate').get_json()['data']
    res = client.post(f'/api/v2/organizations/{world["org_a"]}/events/{event["id"]}/check-in/lookup',
                      json={'code': data['registration_number']}, headers=h(world, 'security_a'))
    body = res.get_json()['data']
    assert body['valid'] is False and 'payment' in body['message'].lower()


def test_payments_switched_off_blocks_paid_registration(client, world):
    event = paid_event(client, world)
    set_up_upi(client, world, upi_id='')
    res = register(client, event, 'Corporate')
    assert res.status_code == 409 and res.get_json()['error_code'] == 'PAYMENTS_NOT_SET_UP'
    assert register(client, event, 'Panelist').status_code == 201  # free types still work


# --- Organiser-added registrations -------------------------------------------

def organiser_add(client, world, event, type_name, **extra):
    body = {'registration_type_id': type_id(event, type_name), 'participants': [person(7)], 'confirm_duplicates': True,
            **extra}
    return client.post(f'/api/v2/organizations/{world["org_a"]}/events/{event["id"]}/registrations',
                       json=body, headers=h(world, 'admin_a'))


def test_organiser_must_say_how_a_paid_registration_is_paid(client, world):
    event = paid_event(client, world)
    res = organiser_add(client, world, event, 'Corporate')
    assert res.status_code == 400 and 'payment_mode' in res.get_json()['errors']
    assert organiser_add(client, world, event, 'Panelist').status_code == 201  # free: no question


def test_organiser_paid_offline_waived_or_upi(client, world):
    event = paid_event(client, world)
    paid = organiser_add(client, world, event, 'Corporate', payment_mode='paid', payment_reference='NEFT 778812')
    data = paid.get_json()['data']
    assert data['status'] == 'CONFIRMED' and data['payment']['status'] == 'PAID'
    assert data['payment']['method'] == 'OFFLINE' and data['payment']['reference'] == 'NEFT 778812'

    waived = organiser_add(client, world, event, 'Corporate', payment_mode='waived').get_json()['data']
    assert waived['status'] == 'CONFIRMED' and waived['payment']['status'] == 'WAIVED'

    upi = organiser_add(client, world, event, 'Corporate', payment_mode='upi').get_json()['data']
    assert upi['status'] == 'PENDING' and upi['payment']['status'] == 'DUE' and upi['pass_token']
    # Paid another way after all: the organiser confirms straight from DUE with their reference
    res = action(client, world, event, upi['id'], 'verify-payment', reference='Cash receipt 15')
    detail = res.get_json()['data']
    assert detail['status'] == 'CONFIRMED' and detail['payment']['method'] == 'OFFLINE'


def test_people_count_locked_after_payment_but_repriced_before(client, world):
    event = paid_event(client, world)
    base = dict(company_name='Shield Pvt Ltd', contact_name='Lead', contact_phone='9999999999')
    data = register(client, event, 'Defence team', [person(1), person(2)], **base).get_json()['data']
    reg = reg_by_number(data['registration_number'])
    url = f'/api/v2/organizations/{world["org_a"]}/events/{event["id"]}/registrations/{reg.id}'
    body = {**base, 'participants': [person(1), person(2), person(3)], 'confirm_duplicates': True}

    res = client.put(url, json=body, headers=h(world, 'admin_a'))
    assert res.status_code == 200
    assert res.get_json()['data']['payment']['total'] == 35400  # 3 x 10,000 + 18%

    send_reference(client, data['pass_token'], '412345678901')
    body['participants'] = [person(1), person(2)]
    res = client.put(url, json=body, headers=h(world, 'admin_a'))
    assert res.status_code == 400 and 'after payment' in res.get_json()['errors']['participants']


def test_export_has_payment_columns(client, world):
    event = paid_event(client, world)
    data = organiser_add(client, world, event, 'Corporate', payment_mode='paid', payment_reference='NEFT 1').get_json()['data']
    from app.services.event_checkin_service import export_rows
    from app.models.event import Event
    rows = export_rows(db.session.get(Event, event['id']), 'registrations')
    row = next(r for r in rows if r['Registration no.'] == data['registration_number'])
    assert row['Payment'] == 'Paid' and row['Total (INR)'] == 5900 and row['GST (INR)'] == 900
    assert row['Payment reference'] == 'NEFT 1'
