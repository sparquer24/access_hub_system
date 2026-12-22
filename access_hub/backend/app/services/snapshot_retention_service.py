"""
Event snapshots (the person photos kept with floor logs, presence events and alerts) are the
fastest-growing data in the database: roughly 25-65 KB each, one per recorded event, and
nothing else ever removes them. SNAPSHOT_RETENTION_DAYS deletes the pictures after that many
days. The records themselves (who, when, where, the decision) are kept. 0, the default, keeps
everything.
"""
import os
import time
from datetime import datetime, timedelta

from ..extensions import db
from ..models import Alert, Image

SNAPSHOT_ENTITIES = ('floor_log', 'presence_event')
BATCH = 500           # rows per statement, so one pass never holds a long lock
MAX_BATCHES = 40      # per hourly pass; the rest waits for the next one
_last_purge = 0.0


def retention_days():
    try:
        return max(0.0, float(os.getenv('SNAPSHOT_RETENTION_DAYS', 0)))
    except ValueError:
        return 0.0


class SnapshotRetentionService:
    @staticmethod
    def purge_old(force=False, now=None):
        """Delete snapshots past the retention period; at most once an hour per process. Returns the number removed."""
        global _last_purge
        days = retention_days()
        if not days or (not force and time.time() - _last_purge < 3600):
            return 0
        _last_purge = time.time()
        cutoff = (now or datetime.utcnow()) - timedelta(days=days)
        removed = 0
        try:
            for _ in range(MAX_BATCHES):
                ids = [r[0] for r in db.session.query(Image.id).filter(
                    Image.entity_type.in_(SNAPSHOT_ENTITIES), Image.image_type == 'snapshot',
                    Image.created_at < cutoff).limit(BATCH).all()]
                if not ids:
                    break
                removed += Image.query.filter(Image.id.in_(ids)).delete(synchronize_session=False)
                db.session.commit()
            for _ in range(MAX_BATCHES):
                ids = [r[0] for r in db.session.query(Alert.id).filter(
                    Alert.annotated_image_base64.isnot(None), Alert.created_at < cutoff).limit(BATCH).all()]
                if not ids:
                    break
                removed += Alert.query.filter(Alert.id.in_(ids)).update(
                    {Alert.annotated_image_base64: None}, synchronize_session=False)
                db.session.commit()
        except Exception:
            db.session.rollback()
        return removed
