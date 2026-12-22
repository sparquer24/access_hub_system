"""
Smaller event snapshots in the database.

The recognizer sends each event photo as a base64 JPEG (about 40-50 KB at 640 px). With
SNAPSHOT_FORMAT=webp the backend stores it as WebP instead: about 45% smaller at the same visual
quality (measured on real event photos: PSNR 40.4 vs 40.9 dB). The row's mime_type says which
format it holds, and every reader builds its data URL from that, so browsers show both.

Anything that goes wrong (no WebP support, a corrupt image, a result that isn't clearly smaller)
keeps the original JPEG. Default is jpeg: nothing changes until the setting is turned on.
"""
import base64
import io
import logging
import os

logger = logging.getLogger(__name__)

# WebP must be at least this much smaller than the JPEG, else the JPEG is kept (no re-encode loss for nothing)
MIN_SAVING = 0.10


def _format():
    return (os.getenv('SNAPSHOT_FORMAT') or 'jpeg').strip().lower()


def _quality():
    try:
        return min(100, max(30, int(os.getenv('SNAPSHOT_WEBP_QUALITY', '80'))))
    except ValueError:
        return 80


def compact_snapshot(snapshot_b64, size):
    """
    (base64, mime_type, byte size) to store for a validated base64 JPEG snapshot of `size` bytes.
    """
    keep = (snapshot_b64, 'image/jpeg', size)
    if _format() != 'webp':
        return keep
    try:
        from PIL import Image
        with Image.open(io.BytesIO(base64.b64decode(snapshot_b64))) as image:
            out = io.BytesIO()
            image.convert('RGB').save(out, 'WEBP', quality=_quality(), method=4)
        webp = out.getvalue()
    except Exception as e:
        logger.warning('Snapshot kept as JPEG: WebP conversion failed (%s)', e)
        return keep
    if len(webp) > size * (1 - MIN_SAVING):
        return keep
    return base64.b64encode(webp).decode('ascii'), 'image/webp', len(webp)
