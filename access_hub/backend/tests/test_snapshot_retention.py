from datetime import datetime, timedelta

from app.extensions import db
from app.models import Alert, Image, Organization
from app.services import snapshot_retention_service as svc
from app.services.snapshot_retention_service import SnapshotRetentionService

NOW = datetime(2026, 12, 21, 12, 0)


def _org():
    org = Organization(name="Retention Org", code="RET1", organization_type="office", is_active=True)
    db.session.add(org)
    db.session.flush()
    return org


def _image(org, entity_type, age_days, image_type='snapshot'):
    img = Image(entity_type=entity_type, entity_id="e", organization_id=org.id, image_base64="AAAA",
                image_type=image_type, created_at=NOW - timedelta(days=age_days))
    db.session.add(img)
    return img


def _alert(org, age_days):
    a = Alert(organization_id=org.id, alert_type='unknown_visitor', alert_status='yet_to_handle',
              annotated_image_base64="AAAA", created_at=NOW - timedelta(days=age_days), alert_time=NOW)
    db.session.add(a)
    return a


def test_old_snapshots_are_deleted_and_recent_ones_kept(app, monkeypatch):
    monkeypatch.setenv('SNAPSHOT_RETENTION_DAYS', '30')
    org = _org()
    old_log, new_log = _image(org, 'floor_log', 40), _image(org, 'floor_log', 5)
    old_presence = _image(org, 'presence_event', 31)
    enrollment_photo = _image(org, 'employee', 400, image_type='photo')   # a registered face: never touched
    old_alert, new_alert = _alert(org, 45), _alert(org, 2)
    db.session.commit()
    gone = {old_log.id, old_presence.id}
    kept = {new_log.id, enrollment_photo.id}
    old_alert_id, new_alert_id = old_alert.id, new_alert.id

    assert SnapshotRetentionService.purge_old(force=True, now=NOW) == 3   # two images and one alert picture
    ids = {i.id for i in Image.query.all()}
    assert not gone & ids
    assert kept <= ids
    assert db.session.get(Alert, old_alert_id).annotated_image_base64 is None   # the alert record stays
    assert db.session.get(Alert, new_alert_id).annotated_image_base64 == "AAAA"


def test_retention_is_off_by_default(app, monkeypatch):
    monkeypatch.delenv('SNAPSHOT_RETENTION_DAYS', raising=False)
    org = _org()
    _image(org, 'floor_log', 4000)
    db.session.commit()
    assert SnapshotRetentionService.purge_old(force=True, now=NOW) == 0
    assert Image.query.count() == 1


def test_runs_at_most_once_an_hour(app, monkeypatch):
    monkeypatch.setenv('SNAPSHOT_RETENTION_DAYS', '30')
    org = _org()
    _image(org, 'floor_log', 40)
    db.session.commit()
    monkeypatch.setattr(svc.time, 'time', lambda: 10_000.0)
    monkeypatch.setattr(svc, '_last_purge', 9_000.0)   # 1000 s ago
    assert SnapshotRetentionService.purge_old(now=NOW) == 0
    assert Image.query.count() == 1
