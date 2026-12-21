import os

RABBITMQ_HOST = os.getenv('RABBITMQ_HOST', 'rabbitmq')
RABBITMQ_PORT = int(os.getenv('RABBITMQ_PORT', 5672))
INPUT_QUEUE = os.getenv('INPUT_QUEUE', 'frames_queue')
OUTPUT_QUEUE = os.getenv('OUTPUT_QUEUE', 'object_detection')
# Number of recognizer shards. Each camera's frames always go to the same one (utils/sharding.py).
# Must equal the recognizers' RECOGNIZER_SHARDS. 1 = a single `object_detection` queue.
RECOGNIZER_SHARDS = max(1, int(os.getenv('RECOGNIZER_SHARDS', 1)))
# Max unacknowledged messages RabbitMQ pushes to this consumer at once. It is also how many waiting
# frames one cycle looks at: big enough to see every camera's newest frame (not just the oldest
# few at the head of the queue), so latest-frame-wins can pick the freshest one per camera.
# Matches the queue's max-length (60). Frames held here are acked or dropped within one cycle.
PREFETCH_COUNT = int(os.getenv('PREFETCH_COUNT', 64))
# Frames detected in one model call (one GPU pass), and how long to wait for a batch to fill.
BATCH_SIZE = max(1, int(os.getenv('DETECT_BATCH_SIZE', 8)))
BATCH_WAIT_SECONDS = float(os.getenv('DETECT_BATCH_WAIT_MS', 20)) / 1000

# Frames older than this (seconds since capture, from the frame's `ts` header) are dropped instead of
# detected: a late detection can't help a live view or an attendance event. 0 turns the check off.
# Frames without a `ts` header (legacy extractors) are never dropped by age.
MAX_FRAME_AGE_SECONDS = float(os.getenv('MAX_FRAME_AGE_SECONDS', 2.0))
# When several frames of the same camera are waiting, detect only the newest (latest-frame-wins).
LATEST_FRAME_WINS = os.getenv('LATEST_FRAME_WINS', 'true').lower() == 'true'
# Frames per model call when running on CPU. A CPU gains nothing from batching, and a big
# batch only makes every frame in it wait for the slowest. On a GPU, DETECT_BATCH_SIZE applies.
CPU_MODEL_BATCH = max(1, int(os.getenv('CPU_MODEL_BATCH', 1)))
# CPU threads PyTorch may use for one inference (CPU mode). Unset torch uses every core, which
# measured 784 % CPU for under 5 frames/s. 0 = leave torch's default.
TORCH_THREADS = max(0, int(os.getenv('TORCH_THREADS', 4)))
# Model input size. 640 is Ultralytics' default (current behaviour); smaller is faster but can miss
# small faces, so lower it only after checking recognition on real footage.
DETECT_IMGSZ = int(os.getenv('DETECT_IMGSZ', 640))

# ── Device ───────────────────────────────────────────────────────────────────
# USE_GPU=false runs on the CPU even when a GPU is present (e.g. a laptop GPU that is
# power-capped, or to leave the GPU to the face recognizer).
USE_GPU = os.getenv('USE_GPU', 'true').lower() == 'true'
# On startup a small CUDA computation must finish within this many seconds, otherwise the
# detector runs on the CPU. CUDA being "available" doesn't mean the GPU answers. 0 = no probe.
GPU_PROBE_TIMEOUT_SECONDS = float(os.getenv('GPU_PROBE_TIMEOUT_SECONDS', 60))
# ... and after the first (warm-up) detection, 3 timed detections on the GPU must take less
# than this. A working GPU needs ~10-30 ms each; slower than this the CPU is the better choice.
GPU_PROBE_MAX_COMPUTE_SECONDS = float(os.getenv('GPU_PROBE_MAX_COMPUTE_SECONDS', 2))
# Exit (and get restarted by Docker) when one batch takes longer than this: a hung GPU
# call never raises, so without this the detector freezes silently. 0 = off.
DETECT_STALL_SECONDS = float(os.getenv('DETECT_STALL_SECONDS', 90))

# Object detector model
MODEL_NAME = os.getenv('MODEL_PATH', 'face_detector.pt')
MODEL_PATH = os.path.join("models", MODEL_NAME)
FACE_DETECT_CONF = float(os.getenv('FACE_DETECT_CONF', 0.4))

# Optional YOLO person/body detector (keeps tracking when a person turns 180 degrees away
# and filters background false-positive face detections). "auto" enables it on GPU and skips
# it on CPU so a second YOLO model does not halve CPU throughput.
PERSON_DETECTOR_ENABLED = os.getenv('PERSON_DETECTOR_ENABLED', 'auto').strip().lower()
PERSON_MODEL_NAME = os.getenv('PERSON_MODEL_PATH', 'yolov8n.pt')
PERSON_MODEL_PATH = os.path.join("models", PERSON_MODEL_NAME)
PERSON_DETECT_IMGSZ = int(os.getenv('PERSON_DETECT_IMGSZ', 320))
PERSON_DETECT_CONF = float(os.getenv('PERSON_DETECT_CONF', 0.55))
# Drop candidate face boxes that fall outside all detected person boxes when person detection
# ran (off by default so seated/occluded people missed by YOLO-person are never dropped).
FILTER_FACES_BY_PERSON = os.getenv('FILTER_FACES_BY_PERSON', 'false').lower() == 'true'
CLOSEUP_FACE_FRACTION = float(os.getenv('CLOSEUP_FACE_FRACTION', 0.25))
