"""
Deleting onboarding data that is no longer needed.

An application holds identity documents, the employee's answers and (with consent) the face
photos used for attendance. None of it should outlive its purpose:

  * ONBOARDING_ABANDONED_DAYS (default 30): an invitation that was never finished is wiped this
    long after its link expired and set to revoked, which also frees the email for a new invitation;
  * ONBOARDING_DOCUMENT_DAYS (default 90): after approval the profile photo and identity documents
    (the employee record keeps its own portrait) and the copy of the answers are wiped;
  * ONBOARDING_FACE_DAYS (default 90): after approval the attendance photos are wiped. Until then
    a failed face enrollment can be retried from them (utils/face_index.stored_face_photos).

0 turns a rule off. A sweep runs every ONBOARDING_RETENTION_SWEEP_SECONDS (default 3600; 0 = off),
in one worker only. Windows are measured from the application's last change, and a sweep never
changes that time, so a rule cannot postpone another.
"""
import logging
import os
import time
from datetime import datetime, timedelta

from flask import current_app

from ..extensions import db, socketio
from ..models import Onboarding
from ..utils.scaling import Leader
from . import onboarding as flow
from .onboarding_files import DOCUMENTS, POSES, discard

logger = logging.getLogger(__name__)

BATCH = 200
_started = False


def _days(name, default):
    try:
        return max(0, int(os.getenv(name, str(default))))
    except ValueError:
        return default


def _interval():
    try:
        return max(0, int(os.getenv('ONBOARDING_RETENTION_SWEEP_SECONDS', '3600')))
    except ValueError:
        return 3600


class OnboardingRetentionService:
    @staticmethod
    def purge(now=None):
        """Apply the three rules once; returns how many applications each one changed."""
        now = now or datetime.utcnow()
        done = {'abandoned': 0, 'documents': 0, 'faces': 0}

        days = _days('ONBOARDING_ABANDONED_DAYS', 30)
        if days:
            rows = (Onboarding.query
                    .filter(Onboarding.state.in_(flow.OPEN), Onboarding.expires_at < now - timedelta(days=days))
                    .limit(BATCH).all())
            for row in rows:
                discard(row, [*row.checks])
                flow.invalidate(row)
                row.draft, row.correction, row.checks = None, None, {}
                row.state = 'revoked'
                flow.log(row, 'expired_and_deleted')
            done['abandoned'] = len(rows)

        days = _days('ONBOARDING_DOCUMENT_DAYS', 90)
        if days:
            rows = (Onboarding.query
                    .filter(Onboarding.state == 'approved', Onboarding.updated_at < now - timedelta(days=days))
                    .limit(BATCH * 5).all())
            kept = ('portrait', *DOCUMENTS)
            todo = [r for r in rows if r.draft is not None or any(k in r.checks for k in kept)][:BATCH]
            for row in todo:
                discard(row, [*kept])
                row.draft = None
            done['documents'] = len(todo)

        days = _days('ONBOARDING_FACE_DAYS', 90)
        if days:
            rows = (Onboarding.query
                    .filter(Onboarding.state == 'approved', Onboarding.updated_at < now - timedelta(days=days))
                    .limit(BATCH * 5).all())
            todo = [r for r in rows if any(k in r.checks for k in POSES)][:BATCH]
            for row in todo:
                discard(row, [*POSES])
            done['faces'] = len(todo)

        if any(done.values()):
            db.session.commit()
            logger.info('[ONBOARDING] retention removed data of %s', done)
        return done


def _sweep_forever(app):
    interval = _interval()
    socketio.sleep(min(interval, 300))
    leader = Leader('onboarding_retention', ttl_seconds=interval * 2 + 30)
    while True:
        started = time.time()
        if leader.held():
            with app.app_context():
                try:
                    OnboardingRetentionService.purge()
                except Exception:
                    db.session.rollback()
                    current_app.logger.exception('[ONBOARDING] retention sweep failed')
                finally:
                    db.session.remove()
        socketio.sleep(max(60, interval - (time.time() - started)))


def start_onboarding_retention(app):
    """Start the sweep once per process; ONBOARDING_RETENTION_SWEEP_SECONDS=0 turns it off."""
    global _started
    if _started or not _interval():
        return
    _started = True
    socketio.start_background_task(_sweep_forever, app)
