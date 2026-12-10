"""
Helpers for Event Management: time-zone conversion, slugs, codes, pass tokens,
signed QR payloads, contact normalisation and a small per-IP rate limiter for
the public endpoints.
"""
import base64
import hashlib
import hmac
import os
import re
import secrets
import threading
import time
import unicodedata
from datetime import datetime, timezone
from functools import wraps
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from flask import current_app, jsonify, request

from .exceptions import ValidationError

LOCAL_FORMAT = '%Y-%m-%dT%H:%M'
CODE_ALPHABET = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789'  # no 0/O, 1/I/L
SLUG_ALPHABET = 'abcdefghijkmnpqrstuvwxyz23456789'
QR_PREFIX = 'AHEV1'
# One attendee of a registration (group passes print one of these per person).
# Like the registration QR it carries only an id, a version and a signature.
PERSON_QR_PREFIX = 'AHEV1P'


# --- Time ------------------------------------------------------------------

def zone(name):
    try:
        return ZoneInfo(name or 'UTC')
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo('UTC')


def is_valid_timezone(name):
    try:
        ZoneInfo(name)
        return True
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        return False


def utc_now():
    return datetime.utcnow()


def to_utc(local_naive, tz_name):
    """Naive wall-clock time in `tz_name` -> naive UTC."""
    if local_naive is None:
        return None
    return local_naive.replace(tzinfo=zone(tz_name)).astimezone(timezone.utc).replace(tzinfo=None)


def to_local(utc_naive, tz_name):
    """Naive UTC -> naive wall-clock time in `tz_name`."""
    if utc_naive is None:
        return None
    return utc_naive.replace(tzinfo=timezone.utc).astimezone(zone(tz_name)).replace(tzinfo=None)


def fmt_local(utc_naive, tz_name):
    local = to_local(utc_naive, tz_name)
    return local.strftime(LOCAL_FORMAT) if local else None


def fmt_utc(utc_naive):
    return utc_naive.replace(microsecond=0).isoformat() + 'Z' if utc_naive else None


def parse_local(value, field, required=False):
    """'YYYY-MM-DDTHH:MM[:SS]' (event-local wall clock) -> naive datetime."""
    if value in (None, ''):
        if required:
            raise ValidationError('Please fix the highlighted fields', payload={'errors': {field: 'Required'}})
        return None
    text = str(value).strip().replace(' ', 'T')
    for fmt in ('%Y-%m-%dT%H:%M', '%Y-%m-%dT%H:%M:%S'):
        try:
            return datetime.strptime(text[:19] if fmt.endswith('%S') else text[:16], fmt)
        except ValueError:
            continue
    raise ValidationError('Please fix the highlighted fields', payload={'errors': {field: 'Use a date and time like 2027-01-10T09:00'}})


# --- Slugs and codes ---------------------------------------------------------

def slugify(text, max_len=80):
    text = unicodedata.normalize('NFKD', text or '').encode('ascii', 'ignore').decode('ascii')
    text = re.sub(r'[^a-zA-Z0-9]+', '-', text).strip('-').lower()
    return text[:max_len].strip('-') or 'event'


def random_string(length, alphabet):
    return ''.join(secrets.choice(alphabet) for _ in range(length))


def new_registration_number():
    raw = random_string(7, CODE_ALPHABET)
    return f'{raw[:3]}-{raw[3:]}'


def normalize_registration_number(value):
    raw = re.sub(r'[^A-Za-z0-9]', '', value or '').upper()
    return f'{raw[:3]}-{raw[3:]}' if len(raw) == 7 else raw


# --- Pass tokens and QR ------------------------------------------------------

def hash_token(token):
    return hashlib.sha256((token or '').encode('utf-8')).hexdigest()


def new_access_token():
    """(token for the pass link, hash to store)."""
    token = secrets.token_urlsafe(32)
    return token, hash_token(token)


def _qr_secret():
    secret = os.environ.get('EVENT_QR_SECRET') or current_app.config.get('SECRET_KEY') or current_app.config.get('JWT_SECRET_KEY') or ''
    # Domain-separate from other uses of the app secret
    return hmac.new(secret.encode('utf-8'), b'accesshub-event-qr', hashlib.sha256).digest()


def _qr_signature(registration_id, version):
    mac = hmac.new(_qr_secret(), f'{registration_id}.{version}'.encode('utf-8'), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac[:16]).decode('ascii').rstrip('=')


def qr_payload(registration):
    return f'{QR_PREFIX}.{registration.id}.{registration.qr_version}.{_qr_signature(registration.id, registration.qr_version)}'


def is_qr_text(text):
    upper = (text or '').strip().upper()
    return upper.startswith(QR_PREFIX + '.') or upper.startswith(PERSON_QR_PREFIX + '.')


def _person_signature(participant_id, version):
    # 'p.' keeps a person signature from ever matching a registration signature
    mac = hmac.new(_qr_secret(), f'p.{participant_id}.{version}'.encode('utf-8'), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac[:16]).decode('ascii').rstrip('=')


def person_qr_payload(participant, registration):
    """QR for one attendee. Tied to the registration's QR version, so issuing a
    new registration QR also retires every personal QR printed before it."""
    version = registration.qr_version
    return f'{PERSON_QR_PREFIX}.{participant.id}.{version}.{_person_signature(participant.id, version)}'


def parse_person_qr(text):
    """(participant_id, version) for a genuine personal QR, else None."""
    parts = (text or '').strip().split('.')
    if len(parts) != 4 or parts[0].upper() != PERSON_QR_PREFIX:
        return None
    _, participant_id, version, signature = parts
    if not version.isdigit():
        return None
    if not hmac.compare_digest(signature, _person_signature(participant_id, int(version))):
        return None
    return participant_id, int(version)


def parse_qr(text):
    """(registration_id, version) for a genuine QR, else None."""
    parts = (text or '').strip().split('.')
    if len(parts) != 4 or parts[0].upper() != QR_PREFIX:
        return None
    _, registration_id, version, signature = parts
    if not version.isdigit():
        return None
    if not hmac.compare_digest(signature, _qr_signature(registration_id, int(version))):
        return None
    return registration_id, int(version)


# --- Contact normalisation ---------------------------------------------------

EMAIL_RE = re.compile(r'^[^\s@]+@[^\s@]+\.[^\s@]+$')
PHONE_CHARS_RE = re.compile(r'^[\d\s+()\-.]+$')


def normalize_email(value):
    v = (value or '').strip().lower()
    return v or None


def normalize_phone(value):
    digits = re.sub(r'\D', '', value or '')
    if len(digits) < 6:
        return None
    return digits[-10:]


# --- Rate limiting (public endpoints) ----------------------------------------

_memory_hits = {}
_memory_lock = threading.Lock()
_redis_client = None
_redis_failed_at = 0.0


def client_ip():
    forwarded = request.headers.get('X-Forwarded-For', '')
    if forwarded:
        return forwarded.split(',')[0].strip()
    return request.headers.get('X-Real-IP') or request.remote_addr or 'unknown'


def _redis():
    global _redis_client, _redis_failed_at
    if _redis_client is not None:
        return _redis_client
    if time.time() - _redis_failed_at < 60:
        return None
    url = current_app.config.get('REDIS_URL')
    if not url:
        return None
    try:
        import redis
        client = redis.Redis.from_url(url, socket_connect_timeout=0.5, socket_timeout=0.5)
        client.ping()
        _redis_client = client
    except Exception:
        _redis_failed_at = time.time()
        return None
    return _redis_client


def _hit(key, window):
    global _redis_client, _redis_failed_at
    client = _redis()
    if client is not None:
        try:
            pipe = client.pipeline()
            pipe.incr(key)
            pipe.expire(key, window)
            return int(pipe.execute()[0])
        except Exception:
            _redis_client, _redis_failed_at = None, time.time()
    now = time.time()
    with _memory_lock:
        if len(_memory_hits) > 10000:
            for k in [k for k, (_, exp) in _memory_hits.items() if exp < now]:
                _memory_hits.pop(k, None)
        count, expires = _memory_hits.get(key, (0, now + window))
        if expires < now:
            count, expires = 0, now + window
        count += 1
        _memory_hits[key] = (count, expires)
        return count


def rate_limit(name, limit, window_seconds):
    """Allow `limit` requests per IP per `window_seconds` window (429 beyond)."""
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if current_app.config.get('TESTING') and not current_app.config.get('RATE_LIMIT_IN_TESTS'):
                return fn(*args, **kwargs)
            bucket = int(time.time() // window_seconds)
            key = f'ah:rl:{name}:{client_ip()}:{bucket}'
            if _hit(key, window_seconds) > limit:
                return jsonify({
                    'success': False,
                    'message': 'Too many requests. Please wait a few minutes and try again.',
                    'error_code': 'RATE_LIMITED',
                }), 429
            return fn(*args, **kwargs)
        return wrapper
    return decorator
