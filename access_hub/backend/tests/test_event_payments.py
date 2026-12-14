"""
UPI payments for paid registration types (SQLite): prices and GST, the
attendee sending their UPI reference, the organiser confirming it, holds that
run out, and organiser-added registrations paid offline or free.
"""
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import pytest

from app import db
from app.models.event import EventPaymentSettings, EventRegistration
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


@pytest.fixture(autouse=True)
def no_razorpay_network(monkeypatch):
    """No test talks to the real Razorpay: anything not faked fails loudly."""
    from app.services import event_payment_service as pay_svc
    from app.services import razorpay_service as rzp

    def blocked(*args, **kwargs):
        raise AssertionError('Tests must not call the real Razorpay API')

    monkeypatch.setattr(rzp.requests, 'request', blocked)
    monkeypatch.setattr(rzp, 'RETRY_BACKOFF_SECONDS', (0, 0))
    monkeypatch.setattr(pay_svc, 'SYNC_MIN_INTERVAL', 0)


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


def test_paid_type_needs_upi_on_create_update_and_publish(client, world):
    events_url = f'/api/v2/organizations/{world["org_a"]}/events'
    # POST with an active paid type is blocked until UPI is configured
    res = client.post(events_url, json=event_payload(registration_types=PAID_TYPES), headers=h(world, 'admin_a'))
    assert res.status_code == 400
    assert 'UPI' in res.get_json()['errors']['registration_types']

    # Creating a free draft works, then PUT adding an active paid type is also blocked
    draft = make_event(client, world, publish=False)
    res = client.put(f'{events_url}/{draft["id"]}', json={'registration_types': PAID_TYPES}, headers=h(world, 'admin_a'))
    assert res.status_code == 400
    assert 'UPI' in res.get_json()['errors']['registration_types']

    # An inactive paid type is allowed until it is opened or UPI is set up
    inactive_paid = [dict(t, is_active=False) if t.get('price') else t for t in PAID_TYPES]
    res = client.put(f'{events_url}/{draft["id"]}', json={'registration_types': inactive_paid}, headers=h(world, 'admin_a'))
    assert res.status_code == 200

    # Once UPI is configured, POST, PUT and publish all succeed
    set_up_upi(client, world)
    res = client.put(f'{events_url}/{draft["id"]}', json={'registration_types': PAID_TYPES}, headers=h(world, 'admin_a'))
    assert res.status_code == 200
    res = client.post(f'{events_url}/{draft["id"]}/publish', headers=h(world, 'admin_a'))
    assert res.status_code == 200

    created = make_event(client, world, publish=False, registration_types=PAID_TYPES)
    # Switching UPI off is blocked while draft is published, allowed once unpublished,
    # and then blocks publishing the new paid draft
    res = client.put(settings_url(world), json={**UPI, 'upi_id': ''}, headers=h(world, 'admin_a'))
    assert res.status_code == 400 and 'upi_id' in res.get_json()['errors']
    assert client.post(f'{events_url}/{draft["id"]}/unpublish', headers=h(world, 'admin_a')).status_code == 200
    set_up_upi(client, world, upi_id='')
    res = client.post(f'{events_url}/{created["id"]}/publish', headers=h(world, 'admin_a'))
    assert res.status_code == 400
    assert 'UPI' in res.get_json()['errors']['registration_types']


def test_cannot_disable_upi_while_published_event_has_active_paid_types(client, world):
    event = paid_event(client, world)
    events_url = f'/api/v2/organizations/{world["org_a"]}/events'

    res = client.put(settings_url(world), json={**UPI, 'upi_id': ''}, headers=h(world, 'admin_a'))
    assert res.status_code == 400 and 'upi_id' in res.get_json()['errors']

    # Closing all active paid types lets the organiser disable UPI
    closed_paid = [dict(t, is_active=False) if t.get('price') else t for t in event['registration_types']]
    assert client.put(f'{events_url}/{event["id"]}', json={'registration_types': closed_paid},
                      headers=h(world, 'admin_a')).status_code == 200
    disabled = set_up_upi(client, world, upi_id='')
    assert disabled['ready'] is False


def test_prices_are_shown_in_rupees_and_validated(client, world):
    event = paid_event(client, world)
    prices = {t['name']: t['price'] for t in event['registration_types']}
    assert prices == {'Panelist': 0, 'Student': 1000, 'Corporate': 5000, 'Defence team': 10000}
    public = client.get(f'/api/v2/public/events/{event["slug"]}').get_json()['data']
    assert public['payment'] == {'currency': 'INR', 'gst_rate': 18, 'ready': True, 'provider': 'UPI'}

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
    EventPaymentSettings.query.filter_by(organization_id=world['org_a']).update({'upi_id': None})
    db.session.commit()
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
    ev = db.session.get(Event, event['id'])
    for level in ('registrations', 'participants'):
        rows = export_rows(ev, level)
        row = next(r for r in rows if r['Registration no.'] == data['registration_number'])
        assert row['Payment'] == 'Paid' and row['Fee (INR)'] == 5000 and row['GST (INR)'] == 900
        assert row['GST rate %'] == 18 and row['Total (INR)'] == 5900
        assert row['Payment method'] == 'Offline' and row['Payment reference'] == 'NEFT 1'
        assert row['Payment confirmed at']


def test_search_registrations_by_utr_and_reference(client, world):
    event = paid_event(client, world)
    upi_reg = register(client, event, 'Corporate', [person(1)]).get_json()['data']
    send_reference(client, upi_reg['pass_token'], '412345678901')
    offline_reg = organiser_add(client, world, event, 'Corporate', payment_mode='paid',
                                payment_reference='NEFT 778812').get_json()['data']
    register(client, event, 'Panelist', [person(2)])

    base = f'/api/v2/organizations/{world["org_a"]}/events/{event["id"]}/registrations'
    for q in ('412345678901', '456789', '4123 4567 8901'):
        rows = client.get(f'{base}?search={q}', headers=h(world, 'admin_a')).get_json()['data']
        assert [r['registration_number'] for r in rows] == [upi_reg['registration_number']]

    rows = client.get(f'{base}?search=NEFT 778812', headers=h(world, 'admin_a')).get_json()['data']
    assert [r['registration_number'] for r in rows] == [offline_reg['registration_number']]


def test_verify_blocks_duplicate_utr(client, world):
    event = paid_event(client, world)
    first = register(client, event, 'Corporate', [person(1)]).get_json()['data']
    second = register(client, event, 'Corporate', [person(2)]).get_json()['data']
    assert send_reference(client, first['pass_token'], '412345678901').status_code == 200

    second_id = reg_by_number(second['registration_number']).id
    # Verifying straight from DUE with an already-used UTR is refused
    res = action(client, world, event, second_id, 'verify-payment', reference='4123 4567 8901')
    assert res.status_code == 400 and 'already used' in res.get_json()['errors']['reference']

    # Overwriting a submitted UTR during verify with another active registration's UTR is refused
    assert send_reference(client, second['pass_token'], '412345678902').status_code == 200
    res = action(client, world, event, second_id, 'verify-payment', reference='412345678901')
    assert res.status_code == 400 and 'already used' in res.get_json()['errors']['reference']

    # Once the first registration is cancelled, its UTR can be used again
    first_id = reg_by_number(first['registration_number']).id
    assert action(client, world, event, first_id, 'cancel').status_code == 200
    ok = action(client, world, event, second_id, 'verify-payment', reference='412345678901')
    assert ok.status_code == 200 and ok.get_json()['data']['payment']['reference'] == '412345678901'


def test_paid_type_with_requires_approval_waits_for_approval_after_payment(client, world):
    set_up_upi(client, world)
    event = make_event(client, world, registration_types=[
        {'name': 'VIP Paid', 'kind': 'INDIVIDUAL', 'price': 2000, 'requires_approval': True},
    ])
    reg = register(client, event, 'VIP Paid', [person(1)]).get_json()['data']
    reg_id = reg_by_number(reg['registration_number']).id
    assert reg['status'] == 'PENDING' and reg['awaiting_payment'] is True and reg['awaiting_approval'] is False

    assert action(client, world, event, reg_id, 'approve').status_code == 409
    assert send_reference(client, reg['pass_token'], '412345678909').status_code == 200

    verified = action(client, world, event, reg_id, 'verify-payment').get_json()['data']
    assert verified['payment']['status'] == 'PAID'
    assert verified['status'] == 'PENDING' and verified['qr'] is None
    assert verified['pass']['awaiting_payment'] is False and verified['pass']['awaiting_approval'] is True

    approved = action(client, world, event, reg_id, 'approve').get_json()['data']
    assert approved['status'] == 'CONFIRMED' and approved['qr']
    assert approved['pass']['awaiting_approval'] is False


# --- Razorpay Gateway (dual-provider) ----------------------------------------

RAZORPAY_CFG = {
    'payment_provider': 'RAZORPAY',
    'gateway_key_id': 'rzp_test_org12345',
    'gateway_key_secret': 'secret_test_5678',
    'gateway_webhook_secret': 'whsec_test_9012',
    'gst_rate': 18,
    'gstin': '36AABCS1429B1ZB',
}


def set_up_razorpay(client, world, **overrides):
    res = client.put(settings_url(world), json={**RAZORPAY_CFG, **overrides}, headers=h(world, 'admin_a'))
    assert res.status_code == 200, res.get_json()
    return res.get_json()['data']


def test_razorpay_settings_validation_masking_and_env_fallback(client, world, monkeypatch):
    from app.services import event_payment_service as pay_svc

    res = client.put(settings_url(world), json={'payment_provider': 'STRIPE'}, headers=h(world, 'admin_a'))
    assert res.status_code == 400 and 'payment_provider' in res.get_json()['errors']

    # Switching to RAZORPAY without org keys or .env fallback fails validation
    res = client.put(settings_url(world), json={'payment_provider': 'RAZORPAY', 'gateway_key_id': 'bad_key'},
                     headers=h(world, 'admin_a'))
    errors = res.get_json()['errors']
    assert res.status_code == 400 and 'gateway_key_id' in errors and 'gateway_key_secret' in errors

    saved = set_up_razorpay(client, world)
    assert saved['payment_provider'] == 'RAZORPAY'
    assert saved['ready'] is True
    assert saved['gateway_key_id'] == 'rzp_test_org12345'
    assert saved['gateway_key_secret_set'] is True
    assert saved['gateway_key_secret_mask'] == '••••5678'
    assert saved['gateway_webhook_secret_set'] is True
    assert saved['gateway_webhook_secret_mask'] == '••••9012'
    assert 'gateway_key_secret' not in saved
    assert 'gateway_webhook_secret' not in saved

    # Omitting secret keeps existing secret
    kept = set_up_razorpay(client, world, gateway_key_secret='', gateway_webhook_secret='')
    assert kept['gateway_key_secret_set'] is True and kept['gateway_key_secret_mask'] == '••••5678'

    # Clearing secret is blocked while a published event has active paid types and no .env fallback
    ev = make_event(client, world, registration_types=PAID_TYPES)
    blocked = client.put(settings_url(world), json={**RAZORPAY_CFG, 'clear_gateway_secret': True},
                         headers=h(world, 'admin_a'))
    assert blocked.status_code == 400

    # With .env fallback configured, clearing gateway_key_id also clears stale org secret
    # and resolves (.env key_id, .env key_secret) as a clean pair
    monkeypatch.setattr(pay_svc.app_settings, 'razorpay_key_id', 'rzp_test_env999')
    monkeypatch.setattr(pay_svc.app_settings, 'razorpay_key_secret', 'env_secret_1234')
    cleared = client.put(
        settings_url(world),
        json={'payment_provider': 'RAZORPAY', 'gateway_key_id': '',
              'gst_rate': 18, 'gstin': '36AABCS1429B1ZB'},
        headers=h(world, 'admin_a'),
    )
    assert cleared.status_code == 200, cleared.get_json()
    cdata = cleared.get_json()['data']
    assert cdata['ready'] is True and cdata['env_gateway_ready'] is True
    assert cdata['gateway_key_id'] is None
    assert cdata['gateway_key_secret_set'] is False and cdata['gateway_key_secret_mask'] is None
    resolved_id, resolved_secret, _ = pay_svc.resolve_gateway_credentials(pay_svc.get_settings(world['org_a']))
    assert (resolved_id, resolved_secret) == ('rzp_test_env999', 'env_secret_1234')
    assert ev['id']


def test_razorpay_order_creation_and_checkout_signature_verification(client, world, monkeypatch):
    import hashlib
    import hmac
    from app.services import razorpay_service as rzp

    set_up_razorpay(client, world)
    event = make_event(client, world, registration_types=PAID_TYPES)
    public = client.get(f'/api/v2/public/events/{event["slug"]}').get_json()['data']
    assert public['payment'] == {'currency': 'INR', 'gst_rate': 18, 'ready': True, 'provider': 'RAZORPAY'}

    reg = register(client, event, 'Corporate').get_json()['data']
    token = reg['pass_token']
    assert reg['payment']['provider'] == 'RAZORPAY'
    assert reg['payment']['gateway']['order_id'] is None
    assert reg['payment']['gateway']['key_id'] == 'rzp_test_org12345'
    assert reg['payment']['gateway']['amount_paise'] == 590000
    assert reg['payment']['gateway']['test_mode'] is True
    assert 'upi' not in reg['payment']

    calls = {'orders': 0}

    def fake_create_order(key_id, key_secret, amount_paise, receipt, notes=None):
        calls['orders'] += 1
        assert key_id == 'rzp_test_org12345' and key_secret == 'secret_test_5678'
        assert amount_paise == 590000
        return {'id': 'order_rzp_001', 'amount': amount_paise, 'currency': 'INR'}

    def fake_create_qr(key_id, key_secret, amount_paise, name, description, notes=None, close_by=None):
        return {'id': 'qr_rzp_001', 'image_url': 'https://rzp.io/i/qr_rzp_001.png'}

    def fake_fetch_order(key_id, key_secret, order_id):
        return {'id': order_id, 'amount': 590000, 'amount_paid': 0, 'status': 'created'}

    def fake_fetch_payment(key_id, key_secret, payment_id):
        return {'id': payment_id, 'order_id': 'order_rzp_001', 'amount': 590000, 'status': 'captured'}

    monkeypatch.setattr(rzp, 'create_order', fake_create_order)
    monkeypatch.setattr(rzp, 'create_upi_qr', fake_create_qr)
    monkeypatch.setattr(rzp, 'fetch_order', fake_fetch_order)
    monkeypatch.setattr(rzp, 'fetch_payment', fake_fetch_payment)

    res1 = client.post(f'/api/v2/public/event-passes/{token}/gateway/order')
    assert res1.status_code == 200, res1.get_json()
    gw = res1.get_json()['data']['payment']['gateway']
    assert gw['order_id'] == 'order_rzp_001'
    assert gw['qr_image_url'] == 'https://rzp.io/i/qr_rzp_001.png'

    # Calling again reuses the existing order_id without hitting Razorpay again
    res2 = client.post(f'/api/v2/public/event-passes/{token}/gateway/order')
    assert res2.status_code == 200
    assert res2.get_json()['data']['payment']['gateway']['order_id'] == 'order_rzp_001'
    assert calls['orders'] == 1

    # Tampered signature is rejected
    bad = client.post(f'/api/v2/public/event-passes/{token}/gateway/verify', json={
        'razorpay_order_id': 'order_rzp_001',
        'razorpay_payment_id': 'pay_rzp_001',
        'razorpay_signature': 'bad_sig',
    })
    assert bad.status_code == 400

    # Valid signature confirms registration and issues QR pass immediately
    sig = hmac.new(b'secret_test_5678', b'order_rzp_001|pay_rzp_001', hashlib.sha256).hexdigest()
    ok = client.post(f'/api/v2/public/event-passes/{token}/gateway/verify', json={
        'razorpay_order_id': 'order_rzp_001',
        'razorpay_payment_id': 'pay_rzp_001',
        'razorpay_signature': sig,
    })
    assert ok.status_code == 200, ok.get_json()
    confirmed = ok.get_json()['data']
    assert confirmed['status'] == 'CONFIRMED' and confirmed['qr'] and confirmed['pdf_available'] is True
    assert confirmed['payment']['status'] == 'PAID'
    assert confirmed['payment']['method'] == 'RAZORPAY'
    assert confirmed['payment']['reference'] == 'pay_rzp_001'
    assert 'gateway' not in confirmed['payment']
    assert client.get(f'/api/v2/public/event-passes/{token}/pdf').status_code == 200


def test_razorpay_sync_and_view_pass_auto_confirms(client, world, monkeypatch):
    from app.services import razorpay_service as rzp

    set_up_razorpay(client, world)
    event = make_event(client, world, registration_types=PAID_TYPES)
    reg = register(client, event, 'Student').get_json()['data']
    token = reg['pass_token']

    monkeypatch.setattr(rzp, 'create_order', lambda *a, **kw: {'id': 'order_sync_1', 'amount': 118000})
    monkeypatch.setattr(rzp, 'create_upi_qr', lambda *a, **kw: None)
    assert client.post(f'/api/v2/public/event-passes/{token}/gateway/order').status_code == 200

    # Network error during polling fails softly
    def fail_fetch(*a, **kw):
        raise rzp.RazorpayError('timeout')

    monkeypatch.setattr(rzp, 'fetch_order_payments', fail_fetch)
    view = client.get(f'/api/v2/public/event-passes/{token}')
    assert view.status_code == 200 and view.get_json()['data']['status'] == 'PENDING'

    # Captured payment returned by Razorpay auto-confirms on sync (and on GET pass polling)
    monkeypatch.setattr(
        rzp, 'fetch_order_payments',
        lambda *a, **kw: [{'id': 'pay_sync_99', 'status': 'captured', 'amount': 118000}],
    )
    synced = client.post(f'/api/v2/public/event-passes/{token}/gateway/sync')
    assert synced.status_code == 200
    sdata = synced.get_json()['data']
    assert sdata['status'] == 'CONFIRMED' and sdata['qr']
    assert sdata['payment']['status'] == 'PAID' and sdata['payment']['method'] == 'RAZORPAY'


def test_razorpay_webhook_hmac_and_idempotency(client, world, monkeypatch):
    import hashlib
    import hmac
    import json
    from app.services import razorpay_service as rzp

    set_up_razorpay(client, world)
    event = make_event(client, world, registration_types=PAID_TYPES)
    reg = register(client, event, 'Corporate').get_json()['data']
    token = reg['pass_token']

    monkeypatch.setattr(rzp, 'create_order', lambda *a, **kw: {'id': 'order_wh_1', 'amount': 590000})
    monkeypatch.setattr(rzp, 'create_upi_qr', lambda *a, **kw: None)
    assert client.post(f'/api/v2/public/event-passes/{token}/gateway/order').status_code == 200

    payload = json.dumps({
        'event': 'payment.captured',
        'payload': {
            'payment': {
                'entity': {
                    'id': 'pay_wh_1',
                    'order_id': 'order_wh_1',
                    'amount': 590000,
                    'status': 'captured',
                }
            }
        }
    }).encode('utf-8')

    bad = client.post('/api/v2/public/webhooks/razorpay', data=payload,
                      headers={'X-Razorpay-Signature': 'wrong', 'Content-Type': 'application/json'})
    assert bad.status_code == 400

    sig = hmac.new(b'whsec_test_9012', payload, hashlib.sha256).hexdigest()
    ok = client.post('/api/v2/public/webhooks/razorpay', data=payload,
                     headers={'X-Razorpay-Signature': sig, 'Content-Type': 'application/json'})
    assert ok.status_code == 200 and ok.get_json()['data']['settled'] is True

    # Idempotent replay
    replay = client.post('/api/v2/public/webhooks/razorpay', data=payload,
                         headers={'X-Razorpay-Signature': sig, 'Content-Type': 'application/json'})
    assert replay.status_code == 200 and replay.get_json()['data']['settled'] is False

    passed = client.get(f'/api/v2/public/event-passes/{token}').get_json()['data']
    assert passed['status'] == 'CONFIRMED' and passed['payment']['status'] == 'PAID'
    assert passed['payment']['reference'] == 'pay_wh_1'


def test_razorpay_requires_approval_waits_for_approval_after_payment(client, world, monkeypatch):
    import hashlib
    import hmac
    from app.services import razorpay_service as rzp

    set_up_razorpay(client, world)
    event = make_event(client, world, registration_types=[
        {'name': 'VIP Paid', 'kind': 'INDIVIDUAL', 'price': 2000, 'requires_approval': True},
    ])
    reg = register(client, event, 'VIP Paid', [person(1)]).get_json()['data']
    token = reg['pass_token']
    reg_id = reg_by_number(reg['registration_number']).id

    monkeypatch.setattr(rzp, 'create_order', lambda *a, **kw: {'id': 'order_vip_1', 'amount': 236000})
    monkeypatch.setattr(rzp, 'create_upi_qr', lambda *a, **kw: None)
    monkeypatch.setattr(rzp, 'fetch_payment',
                        lambda *a, **kw: {'id': 'pay_vip_1', 'order_id': 'order_vip_1', 'amount': 236000, 'status': 'captured'})
    assert client.post(f'/api/v2/public/event-passes/{token}/gateway/order').status_code == 200

    sig = hmac.new(b'secret_test_5678', b'order_vip_1|pay_vip_1', hashlib.sha256).hexdigest()
    res = client.post(f'/api/v2/public/event-passes/{token}/gateway/verify', json={
        'razorpay_order_id': 'order_vip_1',
        'razorpay_payment_id': 'pay_vip_1',
        'razorpay_signature': sig,
    })
    assert res.status_code == 200
    after = res.get_json()['data']
    assert after['payment']['status'] == 'PAID' and after['payment']['method'] == 'RAZORPAY'
    assert after['status'] == 'PENDING' and after['awaiting_approval'] is True and after['qr'] is None

    approved = action(client, world, event, reg_id, 'approve').get_json()['data']
    assert approved['status'] == 'CONFIRMED' and approved['qr']
