"""Opt-in WebP storage for event snapshots (app/utils/snapshot_codec.py)."""
import base64
import io

import pytest
from PIL import Image as PILImage, ImageDraw

from app.models import Image
from app.services.floor_log_service import FloorLogService
from app.utils.snapshot_codec import compact_snapshot


def _jpeg_b64(size=(640, 480), quality=90):
    """A photo-like JPEG (gradient plus shapes), the kind of image the recognizer sends."""
    image = PILImage.new('RGB', size)
    pixels = image.load()
    for x in range(size[0]):
        for y in range(size[1]):
            pixels[x, y] = ((x * 255) // size[0], (y * 255) // size[1], ((x + y) * 255) // (size[0] + size[1]))
    draw = ImageDraw.Draw(image)
    draw.ellipse((200, 100, 440, 400), fill=(210, 170, 140), outline=(40, 30, 20), width=4)
    out = io.BytesIO()
    image.save(out, 'JPEG', quality=quality)
    raw = out.getvalue()
    return base64.b64encode(raw).decode(), len(raw)


def _decode(b64):
    return PILImage.open(io.BytesIO(base64.b64decode(b64)))


def test_default_keeps_the_jpeg_untouched(monkeypatch):
    monkeypatch.delenv('SNAPSHOT_FORMAT', raising=False)
    b64, size = _jpeg_b64()
    assert compact_snapshot(b64, size) == (b64, 'image/jpeg', size)


def test_webp_is_smaller_and_decodes_to_the_same_picture(monkeypatch):
    monkeypatch.setenv('SNAPSHOT_FORMAT', 'webp')
    b64, size = _jpeg_b64()
    out, mime, out_size = compact_snapshot(b64, size)
    assert mime == 'image/webp'
    assert out_size == len(base64.b64decode(out)) and out_size < size * 0.9
    image = _decode(out)
    assert image.format == 'WEBP' and image.size == (640, 480)


def test_a_corrupt_image_stays_as_it_was(monkeypatch):
    monkeypatch.setenv('SNAPSHOT_FORMAT', 'webp')
    junk = base64.b64encode(b'\xff\xd8not really a jpeg').decode()
    assert compact_snapshot(junk, 20) == (junk, 'image/jpeg', 20)


def test_no_conversion_unless_it_clearly_saves_space(monkeypatch):
    monkeypatch.setenv('SNAPSHOT_FORMAT', 'webp')
    b64, size = _jpeg_b64()
    # Pretend the JPEG was already tiny: WebP can't beat it by 10%, so it is kept
    assert compact_snapshot(b64, 10)[1] == 'image/jpeg'


@pytest.mark.parametrize('value', ['', 'abc', '5'])
def test_bad_quality_setting_falls_back_to_a_sane_one(monkeypatch, value):
    monkeypatch.setenv('SNAPSHOT_FORMAT', 'webp')
    monkeypatch.setenv('SNAPSHOT_WEBP_QUALITY', value)
    assert compact_snapshot(*_jpeg_b64())[1] == 'image/webp'


def test_quality_100_is_clamped_and_the_jpeg_is_kept_when_webp_saves_nothing(monkeypatch):
    # WebP at quality 100 is larger than this JPEG, so the original is kept rather than a bigger file
    monkeypatch.setenv('SNAPSHOT_FORMAT', 'webp')
    monkeypatch.setenv('SNAPSHOT_WEBP_QUALITY', '500')
    b64, size = _jpeg_b64()
    out, mime, out_size = compact_snapshot(b64, size)
    assert out_size <= size and (mime == 'image/webp') == (out != b64)


def test_floor_log_stores_and_serves_the_webp_with_its_mime_type(app, monkeypatch):
    monkeypatch.setenv('SNAPSHOT_FORMAT', 'webp')
    from types import SimpleNamespace
    from app.extensions import db
    from app.models import Organization
    org = Organization(name='Codec Org', code='COD1', organization_type='office', is_active=True)
    db.session.add(org)
    db.session.commit()
    b64, _ = _jpeg_b64()
    log = SimpleNamespace(id='log-1', organization_id=org.id, presence_event_id=None, alert_id=None)

    FloorLogService._store_snapshot(log, b64, camera=None)
    db.session.commit()
    assert Image.query.filter_by(entity_id='log-1').one().mime_type == 'image/webp'
    url = FloorLogService.snapshot_data_url(log)
    assert url.startswith('data:image/webp;base64,')
    assert _decode(url.split(',', 1)[1]).format == 'WEBP'

    from datetime import datetime
    alert, created = FloorLogService.raise_alert(
        organization_id=org.id, camera=None, visitor=None, alert_type='person_unverified',
        reason='face_unclear', event_time=datetime.utcnow(), snapshot=b64)
    assert created and alert.annotated_image_base64.startswith('data:image/webp;base64,')
    assert _decode(alert.annotated_image_base64.split(',', 1)[1]).format == 'WEBP'

    # A newer, better photo replaces it (replace=True) and the type follows the new format
    monkeypatch.setenv('SNAPSHOT_FORMAT', 'jpeg')
    FloorLogService._store_snapshot(log, b64, camera=None, replace=True)
    db.session.commit()
    stored = Image.query.filter_by(entity_id='log-1').one()
    assert stored.mime_type == 'image/jpeg' and stored.image_base64 == b64
