import os

RABBITMQ_HOST = os.getenv('RABBITMQ_HOST', 'rabbitmq')
RABBITMQ_PORT = int(os.getenv('RABBITMQ_PORT', 5672))
INPUT_QUEUE = os.getenv('INPUT_QUEUE', 'object_detection')
STREAM_QUEUE = os.getenv("STREAM_QUEUE", 'live_stream')
ALERT_QUEUE = os.getenv("ALERT_QUEUE", 'alert_queue')

QDRANT_API_URL=os.getenv("QDRANT_API_URL", "http://qdrant_api:8000/retrieval/single")
QDRANT_API_URL_AMS=os.getenv("QDRANT_API_URL_AMS", "http://qdrant_api:8000/retrieval/single_AMS")
# Batch endpoints (all faces of a frame in one request); default to the same host as the single URLs.
QDRANT_API_BATCH_URL = os.getenv("QDRANT_API_BATCH_URL", QDRANT_API_URL.rsplit("/", 1)[0] + "/batch")
QDRANT_API_BATCH_URL_AMS = os.getenv("QDRANT_API_BATCH_URL_AMS", QDRANT_API_URL_AMS.rsplit("/", 1)[0] + "/batch_AMS")

# Max unacknowledged messages RabbitMQ pushes to this consumer at once.
# 1 keeps newer frames in the bounded/TTL queue instead of aging inside prefetch.
PREFETCH_COUNT = int(os.getenv("PREFETCH_COUNT", 1))
LATEST_FRAME_WINS = os.getenv("LATEST_FRAME_WINS", "true").lower() == "true"
# Frames that waited longer than this many seconds after detection (`detected_ts` header; since
# capture, `ts`, for frames without it) are dropped before any work is done on them: a late match
# can't help the live view, and the next frame of the camera is on its way. The detector applies the
# same limit to the capture age when it picks a frame up. 0 turns the check off; frames without
# either header are never dropped by age.
MAX_FRAME_AGE_SECONDS = float(os.getenv("MAX_FRAME_AGE_SECONDS", 2.0))
# Faces smaller than this (px, either side) are skipped: too little detail to identify reliably.
MIN_FACE_SIZE = int(os.getenv("MIN_FACE_SIZE", 32))
# The same person on the same camera is recorded at most once per this many seconds.
EVENT_COOLDOWN_SECONDS = float(os.getenv("EVENT_COOLDOWN_SECONDS", 30))
# Separate cooldown for unknown / spoof alerts so a stationary unknown person doesn't block
# alerts for subsequent unknown visitors on the same camera for a full 30s.
UNKNOWN_COOLDOWN_SECONDS = float(os.getenv("UNKNOWN_COOLDOWN_SECONDS", 10))
# An event is recorded only after the same identity is matched in at least
# EVENT_MIN_HITS frames within EVENT_WINDOW_SECONDS. 1 by default: a confirmed track has
# already needed several agreeing matches (TRACK_MIN_VOTES), and waiting for another frame
# loses people who leave right after being confirmed.
EVENT_MIN_HITS = int(os.getenv("EVENT_MIN_HITS", 1))
EVENT_WINDOW_SECONDS = float(os.getenv("EVENT_WINDOW_SECONDS", 3))
# Redis shared by all recognizer replicas for the event gate; empty = in-memory (single replica only).
EVENT_GATE_REDIS_URL = os.getenv("EVENT_GATE_REDIS_URL", "")

# Search both employees and visitors for every camera (default). A camera's
# project (AMS / VMS) then no longer decides who can be recognised: an employee
# walking past a visitor camera is an employee (no "unknown visitor" alert), and
# a stranger at an attendance gate is reported. The backend decides attendance,
# floor log and alerts from the camera and the organization's modules.
# false = the old behaviour (VMS cameras: visitors only, AMS cameras: employees only).
SEARCH_ALL_PEOPLE = os.getenv("SEARCH_ALL_PEOPLE", "true").lower() == "true"
# Live view in the web app: while a camera's live view is open, its latest frame and
# face results go to this Redis (shared with the backend). Empty URL or
# LIVE_VIEW_ENABLED=false turns the feature off.
LIVE_VIEW_ENABLED = os.getenv("LIVE_VIEW_ENABLED", "true").lower() == "true"
LIVE_VIEW_REDIS_URL = os.getenv("LIVE_VIEW_REDIS_URL", "")
# Per-camera processing switches (set in the web app) and processing counters shown there.
# Defaults to the live view Redis; empty = switches enforced only by the extractor and backend.
CAMERA_STATE_REDIS_URL = os.getenv("CAMERA_STATE_REDIS_URL", LIVE_VIEW_REDIS_URL)
ACCESS_HUB_URL = os.getenv("ACCESS_HUB_URL", "http://fullstack-backend:5001")
# Seconds a published frame stays readable; after that the camera shows as "no signal".
LIVE_VIEW_FRAME_TTL = int(os.getenv("LIVE_VIEW_FRAME_TTL", 10))
# CPU threads per ONNX model (used when there is no GPU, and for GPU pre/post-processing).
# Idle threads sleep instead of spinning, which otherwise keeps every core busy.
ORT_THREADS = int(os.getenv("ORT_THREADS", 4))
# USE_GPU=false skips the CUDA provider entirely. onnxruntime-gpu lists CUDA as available
# even on a host with no GPU, and creating a CUDA session there segfaults (exit 139)
# instead of raising, so the try/except fallback to CPU never runs.
USE_GPU = os.getenv("USE_GPU", "true").lower() == "true"
ONNX_PROVIDERS = (["CUDAExecutionProvider"] if USE_GPU else []) + ["CPUExecutionProvider"]
# GPU memory: onnxruntime's default CUDA arena grows in powers of two and never shrinks, and
# measured 4.4 GB of an 8 GB laptop GPU held while idle. The cap applies per model session
# (3 sessions: ArcFace, SCRFD, anti-spoof); the models need well under 1 GB together.
# 0 = no cap. HEURISTIC conv search skips the exhaustive cuDNN benchmark, which allocates
# large workspaces at startup.
GPU_MEM_LIMIT_MB = int(os.getenv("GPU_MEM_LIMIT_MB", 1024))
CUDA_PROVIDER_OPTIONS = {
    "arena_extend_strategy": "kSameAsRequested",
    "cudnn_conv_algo_search": os.getenv("CUDNN_CONV_ALGO_SEARCH", "HEURISTIC"),
    **({"gpu_mem_limit": str(GPU_MEM_LIMIT_MB * 1024 * 1024)} if GPU_MEM_LIMIT_MB > 0 else {}),
}
# On startup a small CUDA inference must finish within this many seconds, otherwise the
# recognizer runs on the CPU (a power-capped or hung GPU never answers). 0 = no probe.
GPU_PROBE_TIMEOUT_SECONDS = float(os.getenv("GPU_PROBE_TIMEOUT_SECONDS", 60))
# ... and after CUDA has started, 5 test ArcFace runs together must take less than this many
# seconds (a few milliseconds each on a working GPU).
GPU_PROBE_MAX_COMPUTE_SECONDS = float(os.getenv("GPU_PROBE_MAX_COMPUTE_SECONDS", 2))
# Exit (and get restarted by Docker) when one frame takes longer than this. 0 = off.
RECOGNIZE_STALL_SECONDS = float(os.getenv("RECOGNIZE_STALL_SECONDS", 90))

_gpu_disabled_reason = None


def disable_gpu(reason):
    """Use the CPU for every ONNX session created from now on (GPU probe failed)."""
    global _gpu_disabled_reason
    _gpu_disabled_reason = reason


def gpu_disabled_reason():
    return _gpu_disabled_reason


def session_providers(names, available):
    """
    Providers for ort.InferenceSession: `names` (normally ONNX_PROVIDERS) that onnxruntime
    has, with CUDA_PROVIDER_OPTIONS attached to CUDA; CPU only once disable_gpu() was called.
    """
    out = []
    for name in names or []:
        if name not in available:
            continue
        if name == "CUDAExecutionProvider":
            if _gpu_disabled_reason:
                continue
            out.append((name, dict(CUDA_PROVIDER_OPTIONS)))
        else:
            out.append(name)
    return out or ["CPUExecutionProvider"]


# Each attendance event is sent with a head-and-shoulders snapshot of the person,
# shown in the web app's attendance logs. Longest side in pixels, and JPEG quality.
# The snapshot is cut from the camera frame at full resolution and only shrunk if larger
# than this, so its sharpness is limited by the stream: use the camera's main stream (not
# source_config.substream_url) on entrances where the photo matters.
SNAPSHOT_MAX_SIDE = int(os.getenv("SNAPSHOT_MAX_SIDE", 640))
SNAPSHOT_JPEG_QUALITY = int(os.getenv("SNAPSHOT_JPEG_QUALITY", 85))
# A person is usually confirmed while still far from the camera, when their face is small.
# The event (attendance, floor log, alert) is held this many seconds before it is sent, so
# its snapshot is the best view of the whole approach. The event's time doesn't change: it
# is always when the person first appeared. 0 = send at once with the best view so far.
SNAPSHOT_HOLD_SECONDS = float(os.getenv("SNAPSHOT_HOLD_SECONDS", 3))
# Annotated frames are saved only for recorded events; keep at most this many files.
ANNOTATED_MAX_FILES = int(os.getenv("ANNOTATED_MAX_FILES", 5000))

# ── Matching strictness ──────────────────────────────────────────────────────
# Minimum cosine similarity for a face to count as a match (applied on top of the
# qdrant-api's own QDRANT_SCORE_THRESHOLD, so the stricter of the two wins).
MATCH_THRESHOLD = float(os.getenv("MATCH_THRESHOLD", 0.45))
# A match is ignored when another person scores within this margin of it
# (look-alikes, or a poor face that resembles several people). 0 = off.
MATCH_MARGIN = float(os.getenv("MATCH_MARGIN", 0.06))

# ── Face quality gate: aligned with the enrollment angle bounds ──────────────
# (access_hub/backend/app/utils/face_pose.py)
# Head turned sideways: nose offset from the eye midpoint, as a fraction of the eye
# distance (0 = frontal, ~0.35 = 30 degrees, 0.60 = turned angle enrollment bound).
MAX_YAW_RATIO = float(os.getenv("MAX_YAW_RATIO", 0.60))
# Head tilted up/down: nose position between eye line (0) and mouth (1); enrolled
# up/down views and overhead gate cameras commonly span 0.15..0.85.
MIN_PITCH_RATIO = float(os.getenv("MIN_PITCH_RATIO", 0.15))
MAX_PITCH_RATIO = float(os.getenv("MAX_PITCH_RATIO", 0.85))
# Minimum distance between the eyes in camera pixels (turned corridor faces foreshorten).
MIN_EYE_DISTANCE = float(os.getenv("MIN_EYE_DISTANCE", 15))
# Laplacian variance of the aligned face; below this it is too blurred (motion, focus).
# Kept low: faces of people walking fast score about 4..20 and ArcFace still matches them;
# the track's vote agreement and MATCH_MARGIN keep a blurred face from confirming the wrong person.
MIN_SHARPNESS = float(os.getenv("MIN_SHARPNESS", 12))

# ── Tracking: each face is followed across frames, decisions are per track ───
# A detection continues a track when the boxes overlap this much (IoU) ...
TRACK_IOU_THRESHOLD = float(os.getenv("TRACK_IOU_THRESHOLD", 0.25))
# ... or its centre moved less than this many face-widths between frames 0.2 s apart (the
# allowance grows with longer gaps, and later frames also follow the face's predicted
# motion). 1.75, not 1.0: a person running past moves ~1.5 face-widths per frame at 5 fps
# and split into short tracks that never collected enough matches.
TRACK_MAX_CENTER_SHIFT = float(os.getenv("TRACK_MAX_CENTER_SHIFT", 1.75))
# A track not seen for this long is closed (3s bridges brief occlusions / CPU gaps).
TRACK_MAX_AGE_SECONDS = float(os.getenv("TRACK_MAX_AGE_SECONDS", 3.0))
# Once a track is confirmed & live, skip re-running face recognition on its subsequent frames for this long.
RECOGNIZED_SKIP_SECONDS = float(os.getenv("RECOGNIZED_SKIP_SECONDS", 3.0))
# Max width ratio between consecutive detections on the same track (bridges fast far->close approach).
TRACK_SIZE_RATIO = float(os.getenv("TRACK_SIZE_RATIO", 2.8))
# A track is identified as a person only after this many good-quality matches to them ...
TRACK_MIN_VOTES = int(os.getenv("TRACK_MIN_VOTES", 3))
# ... and when that person has at least this share of the track's matches.
TRACK_MIN_AGREEMENT = float(os.getenv("TRACK_MIN_AGREEMENT", 0.7))
# Fast path for people passing quickly: this many matches are enough when their average
# similarity is at least TRACK_STRONG_SCORE (clearly above MATCH_THRESHOLD). 0 = off.
TRACK_STRONG_VOTES = int(os.getenv("TRACK_STRONG_VOTES", 2))
TRACK_STRONG_SCORE = float(os.getenv("TRACK_STRONG_SCORE", 0.55))
# A track is called unknown after this many good-quality faces that matched nobody.
TRACK_MIN_UNKNOWN_VOTES = int(os.getenv("TRACK_MIN_UNKNOWN_VOTES", 2))
# A track follows a box, so someone stepping into the spot a recognised person just left can be
# linked to that person's track. This many clear faces in a row that match nobody (or someone
# else) end the track: that face starts a new, unnamed one. 2, not 1: one poor frame of the
# real person (a face that matches nobody now and then) must not split their track.
TRACK_HANDOVER_FACES = int(os.getenv("TRACK_HANDOVER_FACES", 2))
# An event (attendance, alert, floor log) is recorded only if a face on the track matched that
# person within this many seconds; a name the track merely carries never records one.
EVENT_FACE_MATCH_SECONDS = float(os.getenv("EVENT_FACE_MATCH_SECONDS", 2.0))
# Maximum seconds a track stays in 'verifying' with inconclusive/stalled votes before resolving.
TRACK_VERIFY_TIMEOUT_SECONDS = float(os.getenv("TRACK_VERIFY_TIMEOUT_SECONDS", 2.0))
# ── Track-based recognition: embed a face only when it can change the track's decision ──
# A track decided as unknown (a stranger standing at the gate) is checked again at most every
# UNKNOWN_RECHECK_SECONDS instead of on every frame; so is a track whose face has been too
# small / turned to judge for TRACK_VERIFY_TIMEOUT_SECONDS. A face RECHECK_GROWTH times wider
# than at its last check (the person came closer) is checked at once. 0 = check every frame.
UNKNOWN_RECHECK_SECONDS = float(os.getenv("UNKNOWN_RECHECK_SECONDS", 2.0))
RECHECK_GROWTH = float(os.getenv("RECHECK_GROWTH", 1.25))
# ... the too-small/turned case only when the last check found no landmarks or eyes below this
# share of MIN_EYE_DISTANCE: borderline faces stay checked every frame (now and then one passes).
RECHECK_HOPELESS_EYE_RATIO = float(os.getenv("RECHECK_HOPELESS_EYE_RATIO", 0.75))
# Track embedding fusion: the good-quality faces of an undecided track are averaged (weighted by
# face quality) into one embedding, looked up in the same Qdrant request as the frame's faces.
# Noise of single blurred / dark / small faces averages out, so the fused face scores higher for
# the right person and stays low for everyone else. MATCH_THRESHOLD and MATCH_MARGIN apply to it
# unchanged. It confirms the person when at least FUSION_MIN_VOTES single faces also matched them
# (instead of TRACK_MIN_VOTES), or with no single match when it scores TRACK_STRONG_SCORE.
FUSION_ENABLED = os.getenv("FUSION_ENABLED", "true").lower() == "true"
FUSION_MIN_FACES = int(os.getenv("FUSION_MIN_FACES", 3))
FUSION_MAX_FACES = int(os.getenv("FUSION_MAX_FACES", 8))
FUSION_MIN_VOTES = int(os.getenv("FUSION_MIN_VOTES", 2))
# A track records each identity's event (attendance, alert, floor log) once: a repeat would carry
# the same first_seen time and only re-send the same event. A failed send is retried.
# false = one event per EVENT_COOLDOWN_SECONDS while the person stays in view.
TRACK_EVENT_ONCE = os.getenv("TRACK_EVENT_ONCE", "true").lower() == "true"
# A track follows a box: a stranger stepping into the spot another stranger just left continues
# that stranger's track, which has already recorded its alert. A clear face of a decided-unknown
# track whose embedding resembles the track's earlier faces less than this (cosine; two views of
# one person typically score 0.4..0.8, two different people about 0..0.2) starts a new track,
# with its own alert and snapshot. 0 = off.
UNKNOWN_SWAP_SIMILARITY = float(os.getenv("UNKNOWN_SWAP_SIMILARITY", 0.2))
# Recognition counters and stage timings are logged ("[STATS]") this often. 0 = never.
RECOGNITION_STATS_SECONDS = float(os.getenv("RECOGNITION_STATS_SECONDS", 60))

# Objects the face detector fires on (plants, statues, posters) never move; people do.
# A face box that hasn't moved STATIC_MIN_SHIFT face-widths, nor changed size by
# STATIC_MIN_GROWTH, within STATIC_TRACK_SECONDS of appearing is treated as an object: no
# box in the live view, no "unknown", no clothing match, no event. Its spot is remembered
# (core/face_tracker.py) so the next detection there is ignored at once. A face matched to
# an enrolled person (someone seated) is still shown and logged.
STATIC_TRACK_SECONDS = float(os.getenv("STATIC_TRACK_SECONDS", 3.0))
STATIC_MIN_SHIFT = float(os.getenv("STATIC_MIN_SHIFT", 0.6))
STATIC_MIN_GROWTH = float(os.getenv("STATIC_MIN_GROWTH", 1.35))

# ── Re-identification: remember people identified in the last few minutes ───
# (core/recent_faces.py) When a track ends (person turned away, was hidden, left the frame)
# their next appearance is a new track. Its faces are first matched against the enrolled
# photos; a face that matches nobody there is compared with the faces of people confirmed
# recently, which come from the same cameras and day and resemble them much more.
# How long a confirmed person is remembered. 0 turns re-identification off.
REID_MEMORY_SECONDS = float(os.getenv("REID_MEMORY_SECONDS", 900))
# Faces kept per person (newest win).
REID_MAX_FACES_PER_PERSON = int(os.getenv("REID_MAX_FACES_PER_PERSON", 20))
# Minimum cosine similarity to a remembered face; stricter than MATCH_THRESHOLD on purpose.
REID_MATCH_THRESHOLD = float(os.getenv("REID_MATCH_THRESHOLD", 0.5))
# Another remembered person within this similarity margin makes the face ambiguous.
REID_MATCH_MARGIN = float(os.getenv("REID_MATCH_MARGIN", 0.06))

# ── Short-term body appearance continuity (core/recent_bodies.py) ──────────
BODY_REID_ENABLED = os.getenv("BODY_REID_ENABLED", "true").lower() == "true"
BODY_REID_TTL_SECONDS = float(os.getenv("BODY_REID_TTL_SECONDS", 900))
BODY_REID_MAX_PER_PERSON = int(os.getenv("BODY_REID_MAX_PER_PERSON", 15))
BODY_REID_THRESHOLD = float(os.getenv("BODY_REID_THRESHOLD", 0.92))
BODY_REID_MARGIN = float(os.getenv("BODY_REID_MARGIN", 0.06))

# ── Anti-spoofing (liveness): reject faces shown on a phone, screen or photo ─
ANTI_SPOOF_ENABLED = os.getenv("ANTI_SPOOF_ENABLED", "true").lower() == "true"
ANTI_SPOOF_MODEL = os.getenv("ANTI_SPOOF_MODEL", os.path.join(os.path.dirname(__file__), "services", "anti_spoof.onnx"))
# Crop size around the face the model was trained with (2.7 for MiniFASNetV2).
ANTI_SPOOF_SCALE = float(os.getenv("ANTI_SPOOF_SCALE", 2.7))
# Average P(real) over the track must reach this for the person to be accepted.
ANTI_SPOOF_THRESHOLD = float(os.getenv("ANTI_SPOOF_THRESHOLD", 0.6))
# Frames of liveness evidence needed before deciding real / spoof.
# 2, not 3: liveness is averaged over the whole track and a photo/phone scores low on
# every frame, while 3 frames was more than a fast walker often gives.
ANTI_SPOOF_MIN_FRAMES = int(os.getenv("ANTI_SPOOF_MIN_FRAMES", 2))
# Minimum eye distance (px) and frontal/sharpness gates before running anti-spoof so
# distant, blurry, or turned-away faces don't trigger false spoof alerts.
ANTI_SPOOF_MIN_EYE_DISTANCE = float(os.getenv("ANTI_SPOOF_MIN_EYE_DISTANCE", 22))
ANTI_SPOOF_MAX_YAW = float(os.getenv("ANTI_SPOOF_MAX_YAW", 0.35))
ANTI_SPOOF_MIN_PITCH = float(os.getenv("ANTI_SPOOF_MIN_PITCH", 0.25))
ANTI_SPOOF_MAX_PITCH = float(os.getenv("ANTI_SPOOF_MAX_PITCH", 0.75))
ANTI_SPOOF_MIN_SHARPNESS = float(os.getenv("ANTI_SPOOF_MIN_SHARPNESS", 20))
# Raise an "unauthorized" alert (with the snapshot) when a spoof attempt is detected.
ANTI_SPOOF_ALERT = os.getenv("ANTI_SPOOF_ALERT", "true").lower() == "true"


def _float(name, default):
    try:
        return float(os.getenv(name, default))
    except (TypeError, ValueError):
        return float(default)


# ── Person tracking sessions (core/person_sessions.py) ───────────────────────
# One session per person per camera visit, entry to confirmed exit, with a session id unique
# across cameras and restarts. Needs the person detector (object-detector PERSON_DETECTOR_ENABLED)
# for people whose face is never seen; without it only face tracks get sessions.
PERSON_SESSIONS_ENABLED = os.getenv("PERSON_SESSIONS_ENABLED", "true").lower() == "true"
# A person is confirmed after the person detector found them in this many frames over this many
# seconds (the detector's own confidence threshold is PERSON_DETECT_CONF). At 4-5 fps, 3 frames /
# 1 s drops single-frame false boxes and people only glimpsed at the frame edge.
PERSON_MIN_FRAMES = int(os.getenv("PERSON_MIN_FRAMES", 3))
PERSON_MIN_SECONDS = _float("PERSON_MIN_SECONDS", 1.0)
# A session ends (exit confirmed) this many seconds after the person was last seen. Between
# TRACK_MAX_AGE_SECONDS and this, they may reappear (behind a pillar, a door, another person)
# and continue the same session. Never less than TRACK_MAX_AGE_SECONDS + 1.
PERSON_EXIT_SECONDS = _float("PERSON_EXIT_SECONDS", 8.0)
# Reappearing within that grace period continues the session only near the spot they were lost
# (centre shift in box widths) and with the same look: shirt and pants colours at least
# PERSON_REJOIN_CLOTHES_SIMILARITY alike, hair (and skin, if the face shows both times) at least
# PERSON_REJOIN_HEAD_SIMILARITY (core/appearance.py). A new track may still be joined to the
# session during its first PERSON_REJOIN_MAX_FRAMES frames (the person stepping out of cover).
PERSON_REJOIN_MAX_SHIFT = _float("PERSON_REJOIN_MAX_SHIFT", 2.0)
PERSON_REJOIN_CLOTHES_SIMILARITY = _float("PERSON_REJOIN_CLOTHES_SIMILARITY", 0.80)
PERSON_REJOIN_HEAD_SIMILARITY = _float("PERSON_REJOIN_HEAD_SIMILARITY", 0.60)
PERSON_REJOIN_MAX_FRAMES = int(os.getenv("PERSON_REJOIN_MAX_FRAMES", 3))
# A person must move at least this many body widths (or change size by this factor, walking
# toward / away from the camera) to count as a person and not an object.
PERSON_MIN_MOVE = _float("PERSON_MIN_MOVE", 0.5)
PERSON_MIN_GROWTH = _float("PERSON_MIN_GROWTH", 1.25)
# Bound on sessions followed per camera (crowds); the oldest is dropped beyond it.
PERSON_MAX_SESSIONS_PER_CAMERA = int(os.getenv("PERSON_MAX_SESSIONS_PER_CAMERA", 200))
# "Person left without face" alert: a confirmed, moving person whose face was never usable in the
# whole visit, after their exit was confirmed. Exactly one per session (unique in the database).
NO_FACE_ALERTS_ENABLED = os.getenv("NO_FACE_ALERTS_ENABLED", "true").lower() == "true"
# Sessions reported to the backend when they end: all (every confirmed person, the tracking record),
# no_face (only those that raise the alert), off (none, so no no-face alerts either).
PERSON_SESSION_RECORDS = os.getenv("PERSON_SESSION_RECORDS", "all").strip().lower()
# Unknown / spoof alerts per session (each stranger their own alert, once), instead of one per
# camera per UNKNOWN_COOLDOWN_SECONDS. false = the old per-camera cooldown.
SESSION_UNKNOWN_ALERTS = os.getenv("SESSION_UNKNOWN_ALERTS", "true").lower() == "true"
# ... at most this many per camera per minute (a crowd of strangers); beyond it they are sent
# without a session and merge into the camera's open alert as extra sightings. 0 = no cap.
SESSION_ALERTS_PER_CAMERA_MINUTE = int(os.getenv("SESSION_ALERTS_PER_CAMERA_MINUTE", 10))
# A session alert / report the backend did not take is sent again this many times (2, 4, 8 s
# apart). Safe: the backend keeps one alert per session and type.
SESSION_SEND_RETRIES = int(os.getenv("SESSION_SEND_RETRIES", 3))
