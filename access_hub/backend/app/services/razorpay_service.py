"""
Minimal Razorpay REST + HMAC-SHA256 helper using the standard library + requests.
Zero new pip dependencies.

Reads (GET) are retried on network errors, 429 and 5xx, so one dropped
connection doesn't hide a payment. Writes are not retried blindly: creating an
order twice is harmless but a refund must never be sent twice, so callers
decide (capture and refund report "already done" as a normal answer).
"""
import hashlib
import hmac
import logging
import time

import requests

BASE_URL = 'https://api.razorpay.com/v1'
TIMEOUT_SECONDS = (5, 15)          # connect, read
GET_RETRIES = 2                    # a GET is tried up to 3 times
RETRY_BACKOFF_SECONDS = (0.5, 1.5)

logger = logging.getLogger(__name__)


class RazorpayError(Exception):
    """Raised when Razorpay rejects a request or cannot be reached.

    status_code: HTTP status (None when Razorpay could not be reached at all).
    code: Razorpay's error code, e.g. BAD_REQUEST_ERROR.
    retryable: True for network errors, 429 and 5xx: asking again later may work.
    """

    def __init__(self, message, status_code=None, code=None, retryable=False):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code
        self.retryable = retryable

    @property
    def not_found(self):
        """Razorpay doesn't know the object (wrong id, or it belongs to other API keys)."""
        return self.status_code in (400, 404) and not self.retryable


def _extract_error(resp):
    try:
        payload = resp.json() or {}
        err = payload.get('error') or {}
        return (err.get('description') or err.get('reason') or f'Razorpay HTTP {resp.status_code}'), err.get('code')
    except ValueError:
        return f'Razorpay HTTP {resp.status_code}', None


def _request(method, path, key_id, key_secret, json_body=None, retries=None):
    if not (key_id and key_secret):
        raise RazorpayError('Razorpay API keys are not configured.')
    attempts = 1 + (GET_RETRIES if retries is None and method == 'GET' else (retries or 0))
    last_error = None
    for attempt in range(attempts):
        if attempt:
            time.sleep(RETRY_BACKOFF_SECONDS[min(attempt - 1, len(RETRY_BACKOFF_SECONDS) - 1)])
        try:
            resp = requests.request(
                method,
                f'{BASE_URL}{path}',
                auth=(key_id, key_secret),
                json=json_body,
                timeout=TIMEOUT_SECONDS,
            )
        except requests.RequestException as exc:
            last_error = RazorpayError(f'Unable to reach Razorpay: {exc}', retryable=True)
            continue

        if resp.status_code == 429 or resp.status_code >= 500:
            message, code = _extract_error(resp)
            last_error = RazorpayError(message, status_code=resp.status_code, code=code, retryable=True)
            continue
        if resp.status_code >= 400:
            message, code = _extract_error(resp)
            raise RazorpayError(message, status_code=resp.status_code, code=code)
        try:
            return resp.json()
        except ValueError as exc:
            raise RazorpayError('Invalid JSON response from Razorpay', status_code=resp.status_code,
                                retryable=True) from exc
    logger.info('Razorpay %s %s failed after %d attempt(s): %s', method, path, attempts, last_error.message)
    raise last_error


def _items(data):
    if isinstance(data, dict):
        return data.get('items') or []
    return data or []


# --- Orders & QR codes ---------------------------------------------------------

def create_order(key_id, key_secret, amount_paise, receipt, notes=None):
    """Create a Razorpay Order for the exact amount in paise."""
    payload = {
        'amount': int(amount_paise),
        'currency': 'INR',
        'receipt': str(receipt or '')[:40],
        'notes': notes or {},
    }
    return _request('POST', '/orders', key_id, key_secret, json_body=payload)


def fetch_order(key_id, key_secret, order_id):
    """The order (status created / attempted / paid, amount, amount_paid, notes)."""
    return _request('GET', f'/orders/{order_id}', key_id, key_secret)


def create_upi_qr(key_id, key_secret, amount_paise, name, description, notes=None, close_by=None):
    """Optionally create a single-use dynamic UPI QR via the Razorpay QR Codes API.

    close_by (unix seconds) closes the QR when the registration's hold ends, so it
    can't be paid after the place is released. Returns None if the merchant
    account doesn't have QR Codes enabled, or on any other error: the checkout
    still works without it.
    """
    payload = {
        'type': 'upi_qr',
        'name': str(name or 'Event Pass')[:50],
        'usage': 'single_use',
        'fixed_amount': True,
        'payment_amount': int(amount_paise),
        'description': str(description or '')[:100],
        'notes': notes or {},
    }
    if close_by:
        payload['close_by'] = int(close_by)
    try:
        return _request('POST', '/payments/qr_codes', key_id, key_secret, json_body=payload)
    except RazorpayError as exc:
        if close_by and exc.status_code == 400:
            # An unacceptable close time must not cost the attendee the QR: we close it ourselves
            logger.info('Razorpay QR close_by refused (%s); creating it without', exc.message)
            payload.pop('close_by', None)
            try:
                return _request('POST', '/payments/qr_codes', key_id, key_secret, json_body=payload)
            except RazorpayError as retry_exc:
                exc = retry_exc
        logger.info('Razorpay QR code creation skipped (%s)', exc.message)
        return None
    except Exception as exc:
        logger.warning('Unexpected error creating Razorpay QR code: %s', exc)
        return None


def close_qr(key_id, key_secret, qr_id):
    """Close a QR code so it can't take any more money. Best effort: never raises."""
    try:
        _request('POST', f'/payments/qr_codes/{qr_id}/close', key_id, key_secret)
        return True
    except Exception as exc:  # already closed, or Razorpay unreachable
        logger.info('Razorpay QR %s not closed (%s)', qr_id, getattr(exc, 'message', exc))
        return False


# --- Payments --------------------------------------------------------------------

def fetch_order_payments(key_id, key_secret, order_id):
    """Every payment attempt on an order (failed ones too)."""
    return _items(_request('GET', f'/orders/{order_id}/payments', key_id, key_secret))


def fetch_qr_payments(key_id, key_secret, qr_id):
    """Payments made by scanning a QR code: these are not linked to the order."""
    return _items(_request('GET', f'/payments/qr_codes/{qr_id}/payments', key_id, key_secret))


def fetch_payment(key_id, key_secret, payment_id):
    """Fetch a single payment resource from Razorpay."""
    return _request('GET', f'/payments/{payment_id}', key_id, key_secret)


def capture_payment(key_id, key_secret, payment_id, amount_paise, currency='INR'):
    """Capture an authorized payment (accounts without automatic capture). An
    authorized payment that is never captured is refunded by Razorpay after a few
    days, so it must not count as paid until this succeeds."""
    return _request('POST', f'/payments/{payment_id}/capture', key_id, key_secret,
                    json_body={'amount': int(amount_paise), 'currency': currency})


def refund_payment(key_id, key_secret, payment_id, amount_paise, notes=None):
    """Refund a captured payment in full. Not retried: the caller records the
    answer, and a refund that is already done comes back as an error we read."""
    payload = {'amount': int(amount_paise), 'speed': 'normal', 'notes': notes or {}}
    return _request('POST', f'/payments/{payment_id}/refund', key_id, key_secret, json_body=payload, retries=0)


# --- Signatures ------------------------------------------------------------------

def verify_checkout_signature(order_id, payment_id, signature, key_secret):
    """Verify HMAC-SHA256 signature returned by Razorpay Standard Checkout."""
    if not (order_id and payment_id and signature and key_secret):
        return False
    msg = f'{order_id}|{payment_id}'.encode('utf-8')
    expected = hmac.new(key_secret.encode('utf-8'), msg, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, str(signature).strip())


def verify_webhook_signature(raw_body, signature, webhook_secret):
    """Verify X-Razorpay-Signature header against raw request body."""
    if not (raw_body is not None and signature and webhook_secret):
        return False
    body_bytes = raw_body.encode('utf-8') if isinstance(raw_body, str) else bytes(raw_body)
    expected = hmac.new(webhook_secret.encode('utf-8'), body_bytes, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, str(signature).strip())
