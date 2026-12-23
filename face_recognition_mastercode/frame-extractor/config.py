import os
import sys
import json
import time
import urllib.request
import urllib.parse
import urllib.error
from utils.logger import setup_logger  # type: ignore
from utils.redaction import redact  # type: ignore

logger = setup_logger("Config")

RABBITMQ_HOST = os.getenv('RABBITMQ_HOST', 'rabbitmq')
RABBITMQ_PORT = int(os.getenv('RABBITMQ_PORT', 5672))
QUEUE_NAME    = os.getenv('QUEUE_NAME', 'frames_queue')
USE_GPU       = os.getenv('USE_GPU', 'false').lower() == 'true'
# Seconds without a frame before the extractor exits so Docker restarts it
# and it reconnects (an RTSP teardown ends the stream without an error).
FRAME_STALL_TIMEOUT = int(os.getenv('FRAME_STALL_TIMEOUT', 15))
# RTSP transport. UDP packets from the cameras don't reach the containers, so with UDP
# every (re)connect waits 5 s before falling back to TCP. Empty = GStreamer's default.
RTSP_PROTOCOLS = os.getenv('RTSP_PROTOCOLS', 'tcp')
# Threads of the CPU H.264 decoder per camera. 0 = libav's default, one per CPU (20 on a
# 20-thread machine, for a stream that needs a fraction of one core). Measured on a 1080p25
# stream: 2 threads used 15-27 % less CPU than the default, about half under a CPU quota,
# with the same memory. A 4K camera may want 4.
DECODE_THREADS = max(0, int(os.getenv('CAMERA_DECODE_THREADS') or 2))
# Frames are sent as JPEG (~30-50x smaller than raw arrays). 90 keeps face detail intact.
JPEG_QUALITY  = int(os.getenv('JPEG_QUALITY', 90))

_ACCESS_HUB_URL  = os.getenv('ACCESS_HUB_URL', '')
_SERVICE_KEY     = os.getenv('INTERNAL_SERVICE_KEY', '')
_CAMERA_NAME     = os.getenv('CAMERA_NAME', '')
_ORGANIZATION_ID = os.getenv('ORGANIZATION_ID', '')
# Alternative to ORGANIZATION_ID for registered cameras: codes survive a reseed, ids don't
_ORGANIZATION_CODE = os.getenv('ORGANIZATION_CODE', '')


def _fetch_camera_by_name(name: str, org_id: str, org_code: str = '', retries: int = 5, delay: float = 2.0):
    """
    Fetch camera metadata from the access_hub backend with retry logic.
    The organization is given by id, or by code when no id is set.
    Returns metadata dict or None if backend is unreachable.
    """
    org = {'organization_id': org_id} if org_id else {'organization_code': org_code}
    params = urllib.parse.urlencode({'name': name, **org})
    url    = f"{_ACCESS_HUB_URL}/api/internal/cameras/by-name?{params}"
    req    = urllib.request.Request(url, headers={'X-Service-Key': _SERVICE_KEY})

    for attempt in range(1, retries + 1):
        try:
            logger.info(f"Fetching camera '{name}' from access_hub (attempt {attempt}/{retries})...")
            with urllib.request.urlopen(req, timeout=5) as resp:
                data = json.loads(resp.read())['data']
                logger.info(f"Camera '{name}' resolved: id={data.get('id')}")
                return data
        except (urllib.error.URLError, OSError) as e:
            logger.warning(f"Could not reach access_hub (attempt {attempt}/{retries}): {e}")
            if attempt < retries:
                time.sleep(delay)
    return None


is_valid_org = bool(_ORGANIZATION_ID and not _ORGANIZATION_ID.startswith("<"))

# Upper bound on frames sent per camera; a registered camera's own fps is capped to this.
MAX_FPS = int(os.getenv('MAX_FPS', 5))

# Motion gate (core/motion_gate.py): don't send frames of a static scene to the detector.
# Off by default. A camera can override it with source_config.motion_gate = true / false.
MOTION_GATE_ENABLED     = os.getenv('MOTION_GATE_ENABLED', 'false').lower() == 'true'
MOTION_MIN_CHANGED_PERCENT = float(os.getenv('MOTION_MIN_CHANGED_PERCENT', 0.5))
MOTION_PIXEL_THRESHOLD  = int(os.getenv('MOTION_PIXEL_THRESHOLD', 25))
# A frame is still sent this often when nothing moves, and for this long after the last motion
MOTION_KEEPALIVE_SECONDS = float(os.getenv('MOTION_KEEPALIVE_SECONDS', 1.0))
MOTION_HOLD_SECONDS     = float(os.getenv('MOTION_HOLD_SECONDS', 2.0))

# Live camera state and preview thumbnails for the web app (empty = off)
CAMERA_STATE_REDIS_URL   = os.getenv('CAMERA_STATE_REDIS_URL', '')
STATE_INTERVAL_SECONDS   = float(os.getenv('CAMERA_STATE_INTERVAL_SECONDS', 2))
PREVIEW_INTERVAL_SECONDS = float(os.getenv('PREVIEW_INTERVAL_SECONDS', 5))
PREVIEW_WIDTH            = int(os.getenv('PREVIEW_WIDTH', 640))
PREVIEW_JPEG_QUALITY     = int(os.getenv('PREVIEW_JPEG_QUALITY', 80))

# The camera manager passes the camera's full config (from the cameras table) directly,
# so a managed extractor needs no lookup and can't pick up another camera's settings.
_CONFIG_JSON = os.getenv('CAMERA_CONFIG_JSON', '')

_cam = None
if _CONFIG_JSON:
    try:
        _cam = json.loads(_CONFIG_JSON)
        if not (_cam.get('id') and _cam.get('source_url') and _cam.get('organization_id')):
            raise ValueError("id, source_url and organization_id are required")
    except ValueError as e:
        logger.error(f"Invalid CAMERA_CONFIG_JSON: {e}")
        sys.exit(2)
elif _ACCESS_HUB_URL and _CAMERA_NAME and (is_valid_org or _ORGANIZATION_CODE):
    _cam = _fetch_camera_by_name(_CAMERA_NAME, _ORGANIZATION_ID if is_valid_org else '', _ORGANIZATION_CODE)
    if not _cam:
        # Falling back to env defaults would stream the wrong camera under the wrong identity.
        logger.error(f"Camera '{_CAMERA_NAME}' could not be resolved; exiting so Docker retries")
        sys.exit(1)

HIGH_MOUNT = bool(_cam and (_cam.get('source_config') or {}).get('high_mount') is True)
if _cam:
    # Registered camera: identity, organization, direction and rate come from the cameras table.
    CAMERA_ID       = _cam['id']
    # A low-resolution substream (cameras.source_config.substream_url) is much cheaper to decode
    substream = (_cam.get('source_config') or {}).get('substream_url')
    RTSP_STREAM = _cam['source_url'] if HIGH_MOUNT else (substream or _cam['source_url'])
    ORGANIZATION_ID = _cam['organization_id']
    PROJECT         = 'VMS' if _cam.get('management_type') == 'VISITORS' else 'AMS'
    DIRECTION       = _cam['camera_type'] if _cam.get('camera_type') in ('CHECK_IN', 'CHECK_OUT') else 'NONE'
    FLOOR           = _cam.get('floor') or ''
    TARGET_FPS      = min(_cam.get('fps') or MAX_FPS, MAX_FPS)
    # Processing switches: with detection off the stream is still read (preview + health)
    # but no frame is sent to the detector; with recognition off faces are detected only.
    DETECTION_ENABLED   = _cam.get('detection_enabled', True) is not False
    RECOGNITION_ENABLED = DETECTION_ENABLED and _cam.get('recognition_enabled', True) is not False
    # Per-camera override of the motion gate (only a real true/false counts)
    _gate = (_cam.get('source_config') or {}).get('motion_gate')
    if isinstance(_gate, bool):
        MOTION_GATE_ENABLED = _gate
else:
    # Legacy camera: CAMERA_ID encodes PROJECT_TOWER_FLOOR_POSITION, e.g. AMS_A_01_entry.
    CAMERA_ID       = os.getenv('CAMERA_ID', 'VMS_A_06_01')
    RTSP_STREAM     = os.getenv('RTSP_STREAM', 'rtsp://localhost:8554/live')
    ORGANIZATION_ID = _ORGANIZATION_ID if is_valid_org else ''
    _parts          = CAMERA_ID.split('_')
    PROJECT         = _parts[0]
    DIRECTION       = 'CHECK_IN' if _parts[-1].lower() == 'entry' else 'CHECK_OUT'
    FLOOR           = _parts[2] if len(_parts) == 4 else ''
    TARGET_FPS      = MAX_FPS
    DETECTION_ENABLED   = True
    RECOGNITION_ENABLED = True
    logger.info(f"Using camera config: CAMERA_ID={CAMERA_ID}, RTSP_STREAM={redact(RTSP_STREAM)}")
    if not ORGANIZATION_ID:
        logger.warning("No ORGANIZATION_ID set: faces from this camera are matched against every organization")

# Sent with every frame (message schema 2) so later stages never parse the camera id.
# camera_id is the cameras-table id, empty for legacy cameras; camera_key is always set.
FRAME_HEADERS = {
    "schema":          2,
    "camera_key":      CAMERA_ID,
    "camera_id":       CAMERA_ID if _cam else "",
    "organization_id": ORGANIZATION_ID,
    "project":         PROJECT,
    "direction":       DIRECTION,
    "floor":           FLOOR,
    # Read by the recognizer: 0 = detect faces only, never match them or record events
    "recognition":     1 if RECOGNITION_ENABLED else 0,
}
if HIGH_MOUNT:
    FRAME_HEADERS['high_mount'] = 1
if _cam:
    source = _cam.get('source_config') or {}
    if source.get('person_evidence', _cam.get('visitor_tracking_enabled')) is True:
        FRAME_HEADERS['person_evidence'] = 1
    if source.get('crowd_mode') is True:
        FRAME_HEADERS['crowd_mode'] = 1
logger.info(f"Frame headers: {FRAME_HEADERS}, target fps: {TARGET_FPS}, detection: {DETECTION_ENABLED}")

# Local webcam: the host pushes it to the mediamtx relay (see webcam.bat),
# since Docker on Windows cannot access USB cameras directly.
USE_WEBCAM = os.getenv('USE_WEBCAM', 'false').lower() == 'true'
if USE_WEBCAM:
    RTSP_STREAM = os.getenv('WEBCAM_STREAM', 'rtsp://mediamtx:8554/webcam')
    logger.info(f"USE_WEBCAM=true, overriding stream: CAMERA_ID={CAMERA_ID}, RTSP_STREAM={redact(RTSP_STREAM)}")
