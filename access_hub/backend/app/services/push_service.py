"""
Browser push (Web Push / VAPID) for security alerts.

Who gets a push for an alert in organization X:
  - org admins of X (any of their subscribed browsers)
  - super admins whose subscription is scoped to X, i.e. X is the organization
    they last opened in the app

Pushes reach the browser through its push service (Google, Mozilla, Apple), so
they arrive while the app is closed or the admin is logged out, as long as the
browser itself runs. Needs VAPID_PUBLIC_KEY / VAPID_PRIVATE_KEY in the backend
environment (scripts/generate_vapid_keys.py makes a pair); without them push is
switched off and everything else keeps working.
"""
import json
import logging
import os
import threading
from datetime import datetime

from ..extensions import db
from ..models import Organization, PushSubscription, Role, User

log = logging.getLogger(__name__)

# Notification types that are security alerts (the same set the bell pops up for)
ALERT_PUSH_TYPES = frozenset({'unknown_visitor', 'security_alert'})
ADMIN_ROLES = ('org_admin', 'admin')
SUPER_ADMIN = 'super_admin'
PUSH_ROLES = ADMIN_ROLES + (SUPER_ADMIN,)

DEFAULT_SUBJECT = 'https://accesshub.sparquer.ai'
# How long the push service keeps an alert for a browser that is offline
DEFAULT_TTL_SECONDS = 4 * 3600

try:  # optional at import time: tests and older images may not have it
    from pywebpush import webpush, WebPushException
except Exception:  # pragma: no cover - exercised only when the package is missing
    webpush = None
    WebPushException = Exception


class PushError(ValueError):
    """A subscription request that can't be accepted (bad data or role)."""


def _config():
    return {
        'public_key': (os.getenv('VAPID_PUBLIC_KEY') or '').strip(),
        'private_key': (os.getenv('VAPID_PRIVATE_KEY') or '').strip(),
        'subject': (os.getenv('VAPID_SUBJECT') or DEFAULT_SUBJECT).strip(),
    }


def enabled():
    cfg = _config()
    return bool(webpush and cfg['public_key'] and cfg['private_key'])


def public_key():
    return _config()['public_key'] if enabled() else None


def _ttl():
    try:
        return max(60, int(os.getenv('PUSH_TTL_SECONDS', DEFAULT_TTL_SECONDS)))
    except ValueError:
        return DEFAULT_TTL_SECONDS


# ── subscriptions ───────────────────────────────────────────────────────────

def _clean_subscription(sub):
    if not isinstance(sub, dict):
        raise PushError('subscription is required')
    endpoint = (sub.get('endpoint') or '').strip()
    keys = sub.get('keys') or {}
    p256dh = (keys.get('p256dh') or '').strip()
    auth = (keys.get('auth') or '').strip()
    if not endpoint.startswith('https://') or len(endpoint) > 2000:
        raise PushError('subscription.endpoint must be an https URL')
    if not p256dh or not auth or len(p256dh) > 255 or len(auth) > 255:
        raise PushError('subscription.keys.p256dh and subscription.keys.auth are required')
    return endpoint, p256dh, auth


def save_subscription(user, sub, organization_id=None, user_agent=None):
    """
    Store (or move) this browser's subscription for `user` (a User row).

    Org admins always receive their own organization's alerts. For a super admin,
    organization_id is the organization they have open; None keeps the one they
    opened last, so loading a page outside any organization doesn't silence them.
    """
    role = (user.role.name if user.role else '').lower()
    if role not in PUSH_ROLES:
        raise PushError('Desktop alerts are for organization admins and super admins')
    endpoint, p256dh, auth = _clean_subscription(sub)

    # The same browser can sign in under a different tenant. Only the exact
    # endpoint is rebound, and no prior subscriber details go to the browser.
    row = PushSubscription.query.execution_options(rebind_browser=True).filter_by(endpoint=endpoint).first()
    if role == SUPER_ADMIN:
        if organization_id:
            if not db.session.get(Organization, str(organization_id)):
                raise PushError('Organization not found')
            org_id = str(organization_id)
        else:
            # Keep the last opened organization, but only if this browser was already theirs
            org_id = row.organization_id if (row and row.user_id == user.id) else None
    else:
        org_id = user.organization_id

    if row is None:
        row = PushSubscription(endpoint=endpoint)
        db.session.add(row)
    row.user_id = user.id
    row.organization_id = org_id
    row.p256dh = p256dh
    row.auth = auth
    row.user_agent = (user_agent or '')[:255] or None
    row.updated_at = datetime.utcnow()
    db.session.commit()
    return row


def remove_subscription(endpoint, user_id):
    count = PushSubscription.query.filter_by(endpoint=(endpoint or '').strip(), user_id=user_id).delete()
    db.session.commit()
    return count


def recipients(organization_id):
    """Active admins' subscriptions that should get organization_id's alerts."""
    return (
        PushSubscription.query
        .join(User, User.id == PushSubscription.user_id)
        .join(Role, Role.id == User.role_id)
        .filter(User.is_active.is_(True))
        .filter(db.or_(
            db.and_(Role.name.in_(ADMIN_ROLES), User.organization_id == organization_id),
            db.and_(Role.name == SUPER_ADMIN, PushSubscription.organization_id == organization_id),
        ))
        .all()
    )


# ── sending ─────────────────────────────────────────────────────────────────

def _dispatch(fn):
    """Send off the request thread: a slow push service must never hold up alert recording."""
    threading.Thread(target=fn, name='web-push', daemon=True).start()


def _alert_url(role, organization_id, alert_id=None):
    """The organization page with its Alerts panel open on this alert."""
    base = '/super-admin/organizations' if role == SUPER_ADMIN else '/admin-panel/organizations'
    return f'{base}/{organization_id}?alerts=open' + (f'&alert={alert_id}' if alert_id else '')


def _alert_text(notification, org_name):
    """
    Desktop pop-up wording: who and where in the title, the reason, place and time
    below, then the organization (admins of several sites see which one it is).
      Unknown person seen at Gate 1
      Unknown person — Floor 2, 10:00:00.
      Sutradhara
    """
    data = notification.data or {}
    who, camera = data.get('visitor_name'), data.get('camera_name')
    if who and camera:
        title = f'{who} seen at {camera}'
    else:
        title = (notification.title or 'Security alert').removeprefix('Alert: ')
    lines = [notification.message or '']
    if org_name:
        lines.append(org_name)
    return title[:120], '\n'.join(line for line in lines if line)


def send_alert(notification):
    """Push a security-alert notification (a Notification row) to the admins' browsers."""
    if notification.type not in ALERT_PUSH_TYPES or not enabled():
        return 0
    org_id = notification.organization_id
    subs = recipients(org_id)
    if not subs:
        return 0

    org = db.session.get(Organization, org_id)
    org_name = org.name if org else None
    title, body = _alert_text(notification, org_name)
    created = notification.created_at or datetime.utcnow()
    messages = []
    for sub in subs:
        if notification.user_id and sub.user_id != notification.user_id:
            continue
        role = (sub.user.role.name if sub.user and sub.user.role else '').lower()
        payload = {
            'title': title,
            'body': body,
            'tag': notification.id,
            'url': _alert_url(role, org_id, (notification.data or {}).get('alert_id')),
            'organization_id': org_id,
            'type': notification.type,
            'timestamp': int(created.timestamp() * 1000) if created.tzinfo else
                         int((created - datetime(1970, 1, 1)).total_seconds() * 1000),
        }
        messages.append((sub.id, sub.subscription_info(), json.dumps(payload)))

    try:
        from flask import current_app
        app = current_app._get_current_object()
    except Exception:
        app = None
    cfg = _config()
    _dispatch(lambda: _send_all(app, messages, cfg))
    return len(messages)


def _send_all(app, messages, cfg):
    gone, sent = [], []
    for sub_id, info, data in messages:
        try:
            webpush(
                subscription_info=info,
                data=data,
                vapid_private_key=cfg['private_key'],
                vapid_claims={'sub': cfg['subject']},
                ttl=_ttl(),
                headers={'Urgency': 'high'},
                timeout=10,
            )
            sent.append(sub_id)
        except WebPushException as exc:
            status = getattr(getattr(exc, 'response', None), 'status_code', None)
            if status in (404, 410):  # the browser unsubscribed or the subscription expired
                gone.append(sub_id)
            else:
                log.warning('[PUSH] send failed (status %s): %s', status, exc)
        except Exception:
            log.exception('[PUSH] send failed')

    if app is None or not (gone or sent):
        return
    try:
        with app.app_context():
            if gone:
                PushSubscription.query.filter(PushSubscription.id.in_(gone)).delete(synchronize_session=False)
            if sent:
                PushSubscription.query.filter(PushSubscription.id.in_(sent)).update(
                    {'last_sent_at': datetime.utcnow()}, synchronize_session=False)
            db.session.commit()
    except Exception:
        log.exception('[PUSH] bookkeeping failed')
