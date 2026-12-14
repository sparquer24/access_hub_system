"""
Razorpay gateway edge cases (SQLite), played against a fake Razorpay through the
real HTTP routes: failed attempts and their reasons, authorized payments that
must be captured, Razorpay unreachable at the moment of payment, QR payments
without a webhook, paying twice, the wrong amount, paying after the hold ran
out, refunds that fail, changed keys, and the background backup check.
"""
import hashlib
import hmac
import json
from datetime import timedelta

from app import db
from app.models.event import EventGatewayPayment
from app.services import event_payment_service as pay_svc
from app.services import razorpay_service as rzp
from app.utils.event_helpers import utc_now
from test_event_management import h, make_event, person, world  # noqa: F401 (fixture)
from test_event_payments import (  # noqa: F401 (autouse fixture)
    PAID_TYPES, UPI, no_razorpay_network, reg_by_number, register, set_up_razorpay, settings_url,
)

CHECKOUT_SECRET = 'secret_test_5678'
WEBHOOK_SECRET = 'whsec_test_9012'
CORPORATE_TOTAL = 590000   # ₹5,000 + 18% GST, in paise
STUDENT_TOTAL = 118000     # ₹1,000 + 18% GST


class FakeRazorpay:
    """Stands in for Razorpay: the orders, QR codes, payments, captures and refunds a test sets up."""

    def __init__(self, monkeypatch):
        self.orders, self.order_payments, self.qr_payments, self.payments = {}, {}, {}, {}
        self.captured, self.refunds, self.closed_qrs = [], [], []
        self.down = False              # Razorpay unreachable
        self.capture_error = None
        self.refund_error = None
        self.refund_status = 'processed'
        self.qr_close_by = None
        self.n = 0
        for name in ('create_order', 'fetch_order', 'create_upi_qr', 'close_qr', 'fetch_order_payments',
                     'fetch_qr_payments', 'fetch_payment', 'capture_payment', 'refund_payment'):
            monkeypatch.setattr(rzp, name, getattr(self, name))

    def _next(self, prefix):
        self.n += 1
        return f'{prefix}_{self.n}'

    def _check(self):
        if self.down:
            raise rzp.RazorpayError('Unable to reach Razorpay', retryable=True)

    # --- Razorpay API ---
    def create_order(self, key_id, key_secret, amount_paise, receipt, notes=None):
        self._check()
        oid = self._next('order')
        self.orders[oid] = {'id': oid, 'amount': amount_paise, 'amount_paid': 0, 'status': 'created',
                            'notes': dict(notes or {})}
        self.order_payments[oid] = []
        return dict(self.orders[oid])

    def fetch_order(self, key_id, key_secret, order_id):
        self._check()
        if order_id not in self.orders:
            raise rzp.RazorpayError('The id provided does not exist', status_code=400, code='BAD_REQUEST_ERROR')
        return dict(self.orders[order_id])

    def create_upi_qr(self, key_id, key_secret, amount_paise, name, description, notes=None, close_by=None):
        if self.down:
            return None
        qid = self._next('qr')
        self.qr_payments[qid] = []
        self.qr_close_by = close_by
        return {'id': qid, 'image_url': f'https://rzp.io/i/{qid}.png'}

    def close_qr(self, key_id, key_secret, qr_id):
        self.closed_qrs.append(qr_id)
        return True

    def fetch_order_payments(self, key_id, key_secret, order_id):
        self._check()
        return [dict(p) for p in self.order_payments.get(order_id, [])]

    def fetch_qr_payments(self, key_id, key_secret, qr_id):
        self._check()
        return [dict(p) for p in self.qr_payments.get(qr_id, [])]

    def fetch_payment(self, key_id, key_secret, payment_id):
        self._check()
        if payment_id not in self.payments:
            raise rzp.RazorpayError('The id provided does not exist', status_code=400)
        return dict(self.payments[payment_id])

    def capture_payment(self, key_id, key_secret, payment_id, amount_paise, currency='INR'):
        self._check()
        if self.capture_error:
            raise rzp.RazorpayError(self.capture_error, status_code=400)
        payment = self.payments[payment_id]
        assert amount_paise == payment['amount']
        payment['status'] = 'captured'
        self.captured.append(payment_id)
        return dict(payment)

    def refund_payment(self, key_id, key_secret, payment_id, amount_paise, notes=None):
        self._check()
        if self.refund_error:
            raise rzp.RazorpayError(self.refund_error, status_code=400)
        self.refunds.append((payment_id, amount_paise, dict(notes or {})))
        payment = self.payments.get(payment_id)
        if payment and self.refund_status == 'processed':
            payment.update(status='refunded', amount_refunded=amount_paise)
        return {'id': self._next('rfnd'), 'payment_id': payment_id, 'amount': amount_paise,
                'status': self.refund_status}

    # --- What the attendee does ---
    def pay(self, order_id=None, qr_id=None, amount=None, status='captured', **extra):
        if amount is None:
            amount = self.orders[order_id]['amount'] if order_id else extra.pop('qr_amount')
        pid = self._next('pay')
        payment = {'id': pid, 'entity': 'payment', 'amount': amount, 'currency': 'INR', 'status': status,
                   'order_id': order_id, 'method': 'upi', 'created_at': 1_800_000_000 + self.n,
                   'acquirer_data': {'rrn': f'41{self.n:010d}'}, **extra}
        self.payments[pid] = payment
        if order_id:
            self.order_payments[order_id].append(payment)
            if status == 'captured':
                self.orders[order_id].update(status='paid', amount_paid=amount)
        if qr_id:
            self.qr_payments[qr_id].append(payment)
        return dict(payment)


# --- Helpers -------------------------------------------------------------------

def pass_url(token, path=''):
    return f'/api/v2/public/event-passes/{token}{path}'


def checkout_signature(order_id, payment_id, secret=CHECKOUT_SECRET):
    return hmac.new(secret.encode(), f'{order_id}|{payment_id}'.encode(), hashlib.sha256).hexdigest()


def verify(client, token, order_id, payment_id):
    return client.post(pass_url(token, '/gateway/verify'), json={
        'razorpay_order_id': order_id, 'razorpay_payment_id': payment_id,
        'razorpay_signature': checkout_signature(order_id, payment_id),
    })


def webhook(client, event_name, secret=WEBHOOK_SECRET, **entities):
    body = json.dumps({'event': event_name,
                       'payload': {name: {'entity': entity} for name, entity in entities.items()}}).encode()
    signature = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return client.post('/api/v2/public/webhooks/razorpay', data=body,
                       headers={'X-Razorpay-Signature': signature, 'Content-Type': 'application/json'})


def sync(client, token):
    res = client.post(pass_url(token, '/gateway/sync'))
    assert res.status_code == 200, res.get_json()
    return res.get_json()['data']


def view(client, token):
    res = client.get(pass_url(token))
    assert res.status_code == 200, res.get_json()
    return res.get_json()['data']


def start_payment(client, world, fake, type_name='Corporate', types=None, event=None):
    """A registration on the Razorpay organisation that has opened Checkout once."""
    if event is None:
        set_up_razorpay(client, world)
        event = make_event(client, world, registration_types=types or PAID_TYPES)
    reg = register(client, event, type_name).get_json()['data']
    token = reg['pass_token']
    res = client.post(pass_url(token, '/gateway/order'))
    assert res.status_code == 200, res.get_json()
    registration = reg_by_number(reg['registration_number'])
    return event, token, registration


def admin_detail(client, world, event, registration):
    res = client.get(f'/api/v2/organizations/{world["org_a"]}/events/{event["id"]}/registrations/{registration.id}',
                     headers=h(world, 'admin_a'))
    assert res.status_code == 200, res.get_json()
    return res.get_json()['data']


def rows_for(registration):
    return EventGatewayPayment.query.filter_by(registration_id=registration.id).order_by(
        EventGatewayPayment.created_at).all()


# --- Failed attempts ---------------------------------------------------------

def test_failed_attempt_is_recorded_with_razorpay_reason_then_retry_succeeds(client, world, monkeypatch):
    fake = FakeRazorpay(monkeypatch)
    event, token, registration = start_payment(client, world, fake)
    order_id = registration.gateway_order_id

    fake.pay(order_id, status='failed', error_code='BAD_REQUEST_ERROR',
             error_description='Payment was declined by the bank', error_reason='payment_declined',
             error_source='bank', error_step='payment_authorization')
    data = sync(client, token)
    assert data['status'] == 'PENDING' and data['payment']['status'] == 'DUE'
    failure = data['payment']['gateway']['last_failure']
    assert 'declined by the bank' in failure['error'] and '5–7 working days' in failure['error']

    # The organiser sees every detail Razorpay gave
    attempt = admin_detail(client, world, event, registration)['payment']['gateway_payments'][0]
    assert attempt['outcome'] == 'FAILED' and attempt['error_code'] == 'BAD_REQUEST_ERROR'
    assert attempt['error_reason'] == 'payment_declined' and attempt['error_step'] == 'payment_authorization'
    assert attempt['bank_reference']

    # The attendee tries again on the same order and it works
    retry = fake.pay(order_id)
    res = verify(client, token, order_id, retry['id'])
    assert res.status_code == 200, res.get_json()
    data = res.get_json()['data']
    assert data['status'] == 'CONFIRMED' and data['qr'] and data['payment']['reference'] == retry['id']


def test_failed_payment_webhook_is_recorded(client, world, monkeypatch):
    fake = FakeRazorpay(monkeypatch)
    _, token, registration = start_payment(client, world, fake)
    failed = fake.pay(registration.gateway_order_id, status='failed', error_description='UPI PIN entered was wrong',
                      error_source='customer', error_reason='incorrect_pin')
    res = webhook(client, 'payment.failed', payment=failed)
    assert res.status_code == 200 and res.get_json()['data']['outcome'] == 'FAILED'
    failure = view(client, token)['payment']['gateway']['last_failure']
    # The customer's own mistake: no "money returned" line
    assert failure['error'] == 'UPI PIN entered was wrong'


def test_checkout_failure_reported_by_verify_returns_reason(client, world, monkeypatch):
    fake = FakeRazorpay(monkeypatch)
    _, token, registration = start_payment(client, world, fake)
    failed = fake.pay(registration.gateway_order_id, status='failed', error_description='Card declined')
    res = verify(client, token, registration.gateway_order_id, failed['id'])
    assert res.status_code == 402
    assert res.get_json()['error_code'] == 'PAYMENT_FAILED' and 'Card declined' in res.get_json()['message']


# --- Authorized, not captured --------------------------------------------------

def test_authorized_payment_is_captured_before_it_counts(client, world, monkeypatch):
    fake = FakeRazorpay(monkeypatch)
    _, token, registration = start_payment(client, world, fake)
    payment = fake.pay(registration.gateway_order_id, status='authorized')
    data = sync(client, token)
    assert fake.captured == [payment['id']]
    assert data['status'] == 'CONFIRMED' and data['payment']['status'] == 'PAID'


def test_payment_being_confirmed_keeps_the_place_and_blocks_paying_again(client, world, monkeypatch):
    fake = FakeRazorpay(monkeypatch)
    _, token, registration = start_payment(client, world, fake)
    fake.capture_error = 'Capture failed, please try again'
    payment = fake.pay(registration.gateway_order_id, status='authorized')
    data = sync(client, token)
    assert data['status'] == 'PENDING' and data['payment']['gateway']['processing'] is True

    again = client.post(pass_url(token, '/gateway/order'))
    assert again.status_code == 409 and again.get_json()['error_code'] == 'PAYMENT_PROCESSING'

    # Even long after the hold ran out the place stays while the money is being confirmed
    registration.payment_due_at = utc_now() - timedelta(hours=2)
    db.session.commit()
    fake.down = True
    assert view(client, token)['status'] == 'PENDING'

    # Razorpay captures it (auto-capture) and the next check confirms the registration
    fake.down = False
    fake.payments[payment['id']]['status'] = 'captured'
    fake.order_payments[registration.gateway_order_id][0]['status'] = 'captured'
    assert sync(client, token)['status'] == 'CONFIRMED'


# --- Razorpay unreachable at the moment of payment ---------------------------

def test_verify_when_razorpay_unreachable_holds_payment_then_backup_check_settles(client, world, monkeypatch):
    fake = FakeRazorpay(monkeypatch)
    _, token, registration = start_payment(client, world, fake)
    payment = fake.pay(registration.gateway_order_id)

    fake.down = True
    res = verify(client, token, registration.gateway_order_id, payment['id'])
    assert res.status_code == 200, res.get_json()
    body = res.get_json()
    assert body['data']['gateway_outcome'] == 'PENDING' and 'don’t pay again' in body['message']
    assert body['data']['status'] == 'PENDING' and body['data']['payment']['gateway']['processing'] is True

    fake.down = False
    data = sync(client, token)
    assert data['status'] == 'CONFIRMED' and data['payment']['reference'] == payment['id']
    assert [r.outcome for r in rows_for(registration)] == ['SETTLED']


def test_order_creation_when_razorpay_is_down_says_try_again(client, world, monkeypatch):
    fake = FakeRazorpay(monkeypatch)
    set_up_razorpay(client, world)
    event = make_event(client, world, registration_types=PAID_TYPES)
    token = register(client, event, 'Corporate').get_json()['data']['pass_token']
    fake.down = True
    res = client.post(pass_url(token, '/gateway/order'))
    assert res.status_code == 503 and res.get_json()['error_code'] == 'GATEWAY_UNAVAILABLE'
    fake.down = False
    assert client.post(pass_url(token, '/gateway/order')).status_code == 200


# --- QR payments ---------------------------------------------------------------

def test_qr_payment_is_found_by_the_backup_check_without_any_webhook(client, world, monkeypatch):
    fake = FakeRazorpay(monkeypatch)
    _, token, registration = start_payment(client, world, fake)
    assert registration.gateway_qr_id and fake.qr_close_by  # the QR closes when the hold ends
    fake.pay(qr_id=registration.gateway_qr_id, qr_amount=CORPORATE_TOTAL)
    data = view(client, token)  # the pass page polling
    assert data['status'] == 'CONFIRMED' and data['payment']['method'] == 'RAZORPAY'


# --- Money that can't be used is refunded ---------------------------------------

def test_paying_twice_refunds_the_second_payment(client, world, monkeypatch):
    fake = FakeRazorpay(monkeypatch)
    _, token, registration = start_payment(client, world, fake)
    qr_id = registration.gateway_qr_id
    first = fake.pay(registration.gateway_order_id)
    assert verify(client, token, registration.gateway_order_id, first['id']).status_code == 200
    assert qr_id in fake.closed_qrs  # paid by checkout: its QR is closed

    second = fake.pay(qr_id=qr_id, qr_amount=CORPORATE_TOTAL)
    res = webhook(client, 'qr_code.credited', payment=second, qr_code={'id': qr_id})
    assert res.status_code == 200 and res.get_json()['data']['outcome'] == 'REFUNDED'
    assert [(pid, amount) for pid, amount, _ in fake.refunds] == [(second['id'], CORPORATE_TOTAL)]

    data = view(client, token)
    assert data['status'] == 'CONFIRMED' and data['payment']['reference'] == first['id']
    assert len(data['payment']['refunds']) == 1 and 'Paid twice' in data['payment']['refunds'][0]['note']

    # Replaying the webhook refunds nothing more
    webhook(client, 'qr_code.credited', payment=second, qr_code={'id': qr_id})
    assert len(fake.refunds) == 1


def test_wrong_amount_is_refunded_and_acknowledged(client, world, monkeypatch):
    fake = FakeRazorpay(monkeypatch)
    _, token, registration = start_payment(client, world, fake)
    wrong = fake.pay(registration.gateway_order_id, amount=100)
    res = webhook(client, 'payment.captured', payment=wrong)
    assert res.status_code == 200  # acknowledged, so Razorpay doesn't keep retrying
    assert res.get_json()['data']['outcome'] == 'REFUNDED'
    data = view(client, token)
    assert data['status'] == 'PENDING' and data['payment']['status'] == 'DUE'
    assert data['payment']['refunds'][0]['note'] == 'Paid ₹1 but ₹5,900 was due'


def test_refund_failure_is_recorded_and_retried(client, world, monkeypatch):
    fake = FakeRazorpay(monkeypatch)
    event, token, registration = start_payment(client, world, fake)
    first = fake.pay(registration.gateway_order_id)
    verify(client, token, registration.gateway_order_id, first['id'])

    fake.refund_error = 'Your account does not have enough balance to carry out the refund operation.'
    second = fake.pay(qr_id=registration.gateway_qr_id, qr_amount=CORPORATE_TOTAL)
    webhook(client, 'qr_code.credited', payment=second, qr_code={'id': registration.gateway_qr_id})
    attempt = next(p for p in admin_detail(client, world, event, registration)['payment']['gateway_payments']
                   if p['payment_id'] == second['id'])
    assert attempt['outcome'] == 'REFUND_FAILED' and 'enough balance' in attempt['refund_error']

    # The organiser's "check with Razorpay" retries the refund
    fake.refund_error = None
    res = client.post(f'/api/v2/organizations/{world["org_a"]}/events/{event["id"]}/registrations/'
                      f'{registration.id}/sync-payment', headers=h(world, 'admin_a'))
    assert res.status_code == 200, res.get_json()
    attempt = next(p for p in res.get_json()['data']['payment']['gateway_payments'] if p['payment_id'] == second['id'])
    assert attempt['outcome'] == 'REFUNDED' and attempt['refund_id']


def test_refund_webhooks_update_the_refund(client, world, monkeypatch):
    fake = FakeRazorpay(monkeypatch)
    _, token, registration = start_payment(client, world, fake)
    fake.refund_status = 'pending'
    wrong = fake.pay(registration.gateway_order_id, amount=500)
    webhook(client, 'payment.captured', payment=wrong)
    row = EventGatewayPayment.query.filter_by(payment_id=wrong['id']).one()
    assert row.outcome == 'REFUND_PENDING'
    res = webhook(client, 'refund.processed', refund={'id': row.refund_id, 'payment_id': wrong['id'],
                                                      'status': 'processed'})
    assert res.status_code == 200 and res.get_json()['data']['outcome'] == 'REFUNDED'


# --- Paying after the hold ran out --------------------------------------------

def test_online_payment_gets_a_short_grace_then_a_late_payment_gives_the_place_back(client, world, monkeypatch):
    fake = FakeRazorpay(monkeypatch)
    _, token, registration = start_payment(client, world, fake)

    registration.payment_due_at = utc_now() - timedelta(minutes=5)
    db.session.commit()
    assert view(client, token)['status'] == 'PENDING'  # still in the last-check grace

    registration.payment_due_at = utc_now() - timedelta(minutes=11)
    db.session.commit()
    released = view(client, token)
    assert released['status'] == 'CANCELLED' and released['cancel_reason'] == 'Payment not received in time'

    payment = fake.pay(registration.gateway_order_id)
    res = webhook(client, 'order.paid', payment=payment,
                  order={'id': registration.gateway_order_id, 'amount_paid': CORPORATE_TOTAL})
    assert res.status_code == 200 and res.get_json()['data']['settled'] is True
    data = view(client, token)
    assert data['status'] == 'CONFIRMED' and data['qr'] and data['cancel_reason'] is None
    assert rows_for(registration)[0].outcome_note == 'Paid after the hold ran out: place given back'


def test_late_payment_when_the_place_is_gone_is_refunded(client, world, monkeypatch):
    fake = FakeRazorpay(monkeypatch)
    event, token, registration = start_payment(client, world, fake, type_name='Student')  # 2 places
    registration.payment_due_at = utc_now() - timedelta(minutes=30)
    db.session.commit()
    assert view(client, token)['status'] == 'CANCELLED'
    for i in (2, 3):  # both places taken by others meanwhile
        assert register(client, event, 'Student', [person(i)]).status_code == 201

    payment = fake.pay(registration.gateway_order_id)
    data = sync(client, token)
    assert data['status'] == 'CANCELLED'
    assert [pid for pid, _, _ in fake.refunds] == [payment['id']]
    assert 'no place was left' in data['payment']['refunds'][0]['note']


def test_payment_for_a_cancelled_registration_is_refunded_and_its_qr_closed(client, world, monkeypatch):
    fake = FakeRazorpay(monkeypatch)
    _, token, registration = start_payment(client, world, fake)
    qr_id = registration.gateway_qr_id
    assert client.post(pass_url(token, '/cancel')).status_code == 200
    assert qr_id in fake.closed_qrs

    payment = fake.pay(registration.gateway_order_id)  # an old Checkout tab still open
    webhook(client, 'payment.captured', payment=payment)
    data = view(client, token)
    assert data['status'] == 'CANCELLED'
    assert data['payment']['refunds'][0]['note'] == 'Paid for a cancelled registration'


def test_opening_checkout_extends_a_hold_about_to_run_out(client, world, monkeypatch):
    fake = FakeRazorpay(monkeypatch)
    set_up_razorpay(client, world)
    event = make_event(client, world, registration_types=PAID_TYPES)
    reg = register(client, event, 'Corporate').get_json()['data']
    registration = reg_by_number(reg['registration_number'])
    registration.payment_due_at = utc_now() + timedelta(minutes=2)
    db.session.commit()
    assert client.post(pass_url(reg['pass_token'], '/gateway/order')).status_code == 200
    assert registration.payment_due_at >= utc_now() + timedelta(minutes=14)
    assert fake.orders


# --- Orders that can't be reused ------------------------------------------------

def test_order_unknown_to_the_current_keys_is_replaced(client, world, monkeypatch):
    fake = FakeRazorpay(monkeypatch)
    _, token, registration = start_payment(client, world, fake)
    old_order, old_qr = registration.gateway_order_id, registration.gateway_qr_id
    del fake.orders[old_order]  # e.g. the organisation switched from test keys to live keys
    res = client.post(pass_url(token, '/gateway/order'))
    assert res.status_code == 200
    new_order = res.get_json()['data']['payment']['gateway']['order_id']
    assert new_order and new_order != old_order and old_qr in fake.closed_qrs


def test_order_already_paid_settles_instead_of_charging_again(client, world, monkeypatch):
    fake = FakeRazorpay(monkeypatch)
    _, token, registration = start_payment(client, world, fake)
    orders_before = len(fake.orders)
    fake.pay(registration.gateway_order_id)  # paid, but the browser never came back
    res = client.post(pass_url(token, '/gateway/order'))
    assert res.status_code == 200
    data = res.get_json()['data']
    assert data['status'] == 'CONFIRMED' and len(fake.orders) == orders_before


def test_bad_signature_is_refused_and_payment_still_found_by_backup_check(client, world, monkeypatch):
    fake = FakeRazorpay(monkeypatch)
    _, token, registration = start_payment(client, world, fake)
    payment = fake.pay(registration.gateway_order_id)
    res = client.post(pass_url(token, '/gateway/verify'), json={
        'razorpay_order_id': registration.gateway_order_id, 'razorpay_payment_id': payment['id'],
        'razorpay_signature': 'forged'})
    assert res.status_code == 400 and res.get_json()['error_code'] == 'BAD_SIGNATURE'
    assert sync(client, token)['status'] == 'CONFIRMED'


def test_switching_back_to_upi_still_settles_an_open_razorpay_payment(client, world, monkeypatch):
    fake = FakeRazorpay(monkeypatch)
    _, token, registration = start_payment(client, world, fake)
    res = client.put(settings_url(world), json={**UPI, 'payment_provider': 'UPI'}, headers=h(world, 'admin_a'))
    assert res.status_code == 200, res.get_json()
    fake.pay(registration.gateway_order_id)
    assert view(client, token)['status'] == 'CONFIRMED'


# --- The background backup check and the organiser's check ---------------------------

def test_background_check_settles_payments_with_no_page_open_and_no_webhook(client, world, monkeypatch):
    fake = FakeRazorpay(monkeypatch)
    event, token_a, reg_a = start_payment(client, world, fake)
    _, token_b, reg_b = start_payment(client, world, fake, event=event)
    fake.pay(reg_a.gateway_order_id)
    fake.pay(qr_id=reg_b.gateway_qr_id, qr_amount=CORPORATE_TOTAL)

    result = pay_svc.reconcile_pending_payments()
    assert result['settled'] == 2
    assert reg_a.status == 'CONFIRMED' and reg_b.status == 'CONFIRMED'


def test_background_check_releases_expired_holds(client, world, monkeypatch):
    fake = FakeRazorpay(monkeypatch)
    _, token, registration = start_payment(client, world, fake)
    registration.payment_due_at = utc_now() - timedelta(minutes=20)
    db.session.commit()
    pay_svc.reconcile_pending_payments()
    db.session.refresh(registration)
    assert registration.status == 'CANCELLED'


def test_organiser_checks_all_online_payments_of_an_event(client, world, monkeypatch):
    fake = FakeRazorpay(monkeypatch)
    event, _, reg_a = start_payment(client, world, fake)
    _, _, reg_b = start_payment(client, world, fake, event=event)
    fake.pay(reg_b.gateway_order_id)
    res = client.post(f'/api/v2/organizations/{world["org_a"]}/events/{event["id"]}/payments/sync',
                      headers=h(world, 'admin_a'))
    assert res.status_code == 200, res.get_json()
    assert res.get_json()['data'] == {'checked': 2, 'settled': 1}
    assert reg_b.status == 'CONFIRMED' and reg_a.status == 'PENDING'


def test_automatic_checks_are_rate_limited_per_registration(client, world, monkeypatch):
    fake = FakeRazorpay(monkeypatch)
    _, token, registration = start_payment(client, world, fake)
    monkeypatch.setattr(pay_svc, 'SYNC_MIN_INTERVAL', 60)
    calls = []
    original = fake.fetch_order_payments
    monkeypatch.setattr(rzp, 'fetch_order_payments', lambda *a: calls.append(1) or original(*a))
    for _ in range(3):
        view(client, token)
    assert len(calls) == 1
    sync(client, token)  # the attendee's own "check status" always asks
    assert len(calls) == 2
