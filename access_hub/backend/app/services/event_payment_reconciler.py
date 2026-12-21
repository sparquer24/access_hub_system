"""
Background backup check for online (Razorpay) event payments.

The pass page asks Razorpay while it is open, and Razorpay's webhook tells us
when a payment is made, but neither is guaranteed: the attendee may close the
browser straight after paying, and a webhook may be missing, misconfigured or
late. Every EVENT_PAYMENT_SYNC_SECONDS (default 120; 0 = off) this sweep asks
Razorpay about every registration with an open or recently released online
payment (event_payment_service.reconcile_pending_payments): payments found are
settled, captured, refunded or recorded as failed exactly as if the webhook
had come, and unpaid holds that ran out are released.
"""
import logging
import os
import time

from flask import current_app

from ..extensions import db, socketio
from ..utils.scaling import Leader

logger = logging.getLogger(__name__)

_started = False


def _interval():
    try:
        return max(0, int(os.getenv('EVENT_PAYMENT_SYNC_SECONDS', '120')))
    except ValueError:
        return 120


def _sweep_forever(app):
    interval = _interval()
    socketio.sleep(min(interval, 30))  # let the app finish starting first
    leader = Leader('event_payments', ttl_seconds=interval * 2 + 30)
    while True:
        started = time.time()
        # One worker checks: settling is exactly-once under a row lock, but N workers would ask Razorpay N times
        if leader.held():
            with app.app_context():
                try:
                    from .event_payment_service import reconcile_pending_payments
                    result = reconcile_pending_payments()
                    if result.get('settled'):
                        current_app.logger.info('[EVENT_PAYMENTS] background check confirmed %s payment(s)',
                                                result['settled'])
                except Exception:
                    db.session.rollback()
                    current_app.logger.exception('[EVENT_PAYMENTS] background payment check failed')
                finally:
                    db.session.remove()
        socketio.sleep(max(15, interval - (time.time() - started)))


def start_event_payment_reconciler(app):
    """Start the sweep once per process (the backend runs one gunicorn worker); 0 seconds = off."""
    global _started
    if _started or not _interval():
        return
    _started = True
    socketio.start_background_task(_sweep_forever, app)
