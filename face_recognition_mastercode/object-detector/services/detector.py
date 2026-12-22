import os
import time
import numpy as np
from ultralytics import YOLO  # type: ignore
from config import (MODEL_PATH, FACE_DETECT_CONF, TORCH_THREADS, DETECT_IMGSZ, USE_GPU, GPU_PROBE_TIMEOUT_SECONDS,
                    GPU_PROBE_MAX_COMPUTE_SECONDS, PERSON_DETECTOR_ENABLED, PERSON_MODEL_PATH,
                    PERSON_MODEL_NAME, PERSON_DETECT_IMGSZ, PERSON_DETECT_CONF)
from utils.gpu_probe import gpu_responds
from utils.logger import setup_logger
import torch  # type: ignore

logger = setup_logger("Detector")

# Run in a child process by the GPU probe: the real model, the real call. The first predict
# starts CUDA and cuDNN; the next 3 are timed. Plain matrix multiplies are not enough: on a
# power-capped laptop GPU (10 W of 55 W, stuck at 210 MHz) they passed in milliseconds while
# the YOLO convolutions hung for minutes.
_YOLO_PROBE = """
import time, numpy as np
from ultralytics import YOLO
m = YOLO({model!r})
f = np.zeros(({imgsz}, {imgsz}, 3), dtype=np.uint8)
args = dict(device="cuda", half=True, imgsz={imgsz}, conf=0.4, verbose=False)
m.predict(f, **args)
t = time.perf_counter()
for _ in range(3): m.predict(f, **args)
dt = time.perf_counter() - t
assert dt < {limit}, f"GPU too slow: 3 detections took {{dt:.2f}}s (limit {limit}s)"
"""


def _probe_code():
    return _YOLO_PROBE.format(model=os.path.abspath(MODEL_PATH), imgsz=DETECT_IMGSZ,
                              limit=GPU_PROBE_MAX_COMPUTE_SECONDS)


def pick_device():
    """("cuda" | "cpu", reason the GPU isn't used or None)."""
    if not USE_GPU:
        return "cpu", "USE_GPU=false"
    if not torch.cuda.is_available():
        return "cpu", "no CUDA device"
    if GPU_PROBE_TIMEOUT_SECONDS > 0 and not gpu_responds(_probe_code(), GPU_PROBE_TIMEOUT_SECONDS, logger):
        return "cpu", "the GPU failed a speed test (hung or power-capped)"
    return "cuda", None


class ObjectDetector:
    def __init__(self):
        if not os.path.exists(MODEL_PATH):
            logger.error(f"Model not found at: {MODEL_PATH}")
            raise FileNotFoundError(f"Model not found: {MODEL_PATH}")
        if USE_GPU and GPU_PROBE_TIMEOUT_SECONDS > 0:
            logger.info(f"Testing the GPU with the model (up to {GPU_PROBE_TIMEOUT_SECONDS:.0f}s)...")
        self.device, why_not_gpu = pick_device()
        if self.device == "cpu" and TORCH_THREADS:
            # Without a cap one CPU inference spreads over every core (measured 784 % CPU)
            torch.set_num_threads(TORCH_THREADS)
        if self.device == "cuda":
            device = "GPU"
        else:
            device = f"CPU, {TORCH_THREADS or 'default'} threads ({why_not_gpu})"
        logger.info(f"Loading model from {MODEL_PATH} (imgsz {DETECT_IMGSZ}, {device})")
        self.model = YOLO(MODEL_PATH)
        self.person_model = None
        person_enabled = (
            self.uses_gpu if PERSON_DETECTOR_ENABLED == "auto"
            else str(PERSON_DETECTOR_ENABLED).lower() == "true"
        )
        if person_enabled:
            person_src = PERSON_MODEL_PATH if os.path.exists(PERSON_MODEL_PATH) else PERSON_MODEL_NAME
            try:
                logger.info(f"Loading person detector from {person_src} (imgsz {PERSON_DETECT_IMGSZ}, {device})")
                self.person_model = YOLO(person_src)
            except Exception as e:
                logger.warning(f"Person detector unavailable ({e}); continuing with face-only detection")
                self.person_model = None
        if self.person_model is None:
            # Said loudly: without person boxes the recognizer can't follow people whose face is
            # never seen, so there are no "person left without face" alerts.
            why = (f"PERSON_DETECTOR_ENABLED=auto skips it on CPU ({device})" if PERSON_DETECTOR_ENABLED == "auto"
                   and not person_enabled else f"PERSON_DETECTOR_ENABLED={PERSON_DETECTOR_ENABLED}"
                   if not person_enabled else "it failed to load")
            logger.warning(f"Person detector OFF: {why}. Faces only: people whose face is never seen are not "
                           f"tracked and raise no 'left without face' alert. Set PERSON_DETECTOR_ENABLED=true "
                           f"to turn it on (a second model: measure the FPS first).")
        else:
            logger.info(f"Person detector ON (conf {PERSON_DETECT_CONF}, imgsz {PERSON_DETECT_IMGSZ})")

    @property
    def uses_gpu(self):
        return self.device == "cuda"

    def warmup(self):
        """
        One inference on a blank frame before consuming. The first call sets up the predictor
        (measured 20 s on a throttled CPU vs 3.5 s after); done while holding prefetched frames,
        RabbitMQ gives up writing to the silent connection (~15 s) and drops it.
        """
        started = time.perf_counter()
        try:
            self.detect_batch([np.zeros((DETECT_IMGSZ, DETECT_IMGSZ, 3), dtype=np.uint8)])
            if self.person_model is not None:
                self.detect_persons_batch([np.zeros((PERSON_DETECT_IMGSZ, PERSON_DETECT_IMGSZ, 3), dtype=np.uint8)])
        except Exception as e:
            logger.warning(f"Warm-up inference failed: {e}")
            return
        logger.info(f"Model warmed up in {time.perf_counter() - started:.1f}s")

    def detect(self, frame):
        """
        Detects objects in the given frame and returns a list of bounding boxes
        in (x_center, y_center, width, height) format. Filters out detections
        with confidence < 0.4 and invalid crops.

        Parameters:
            frame (np.ndarray): Input image.

        Returns:
            List[List[float]]: List of bounding boxes in xywh format.
        """
        return self.detect_batch([frame])[0]

    def detect_batch(self, frames):
        """
        Runs the model once over several frames (one GPU pass instead of one per frame).
        Returns one bounding-box list per frame, in the same order, as detect() does.
        """
        use_cuda = self.uses_gpu
        if TORCH_THREADS and not use_cuda and torch.get_num_threads() != TORCH_THREADS:
            # Ultralytics' select_device() resets torch to min(8, cores - 1) threads when the
            # predictor is set up (measured live: 770 % CPU despite the cap set in __init__).
            torch.set_num_threads(TORCH_THREADS)
        # conf filters inside the model instead of building low-confidence boxes;
        # half precision is ~2x faster on GPU; verbose=False stops per-frame log spam.
        results = self.model.predict(
            frames[0] if len(frames) == 1 else list(frames),
            device="cuda" if use_cuda else "cpu",
            conf=FACE_DETECT_CONF,
            imgsz=DETECT_IMGSZ,
            half=use_cuda,
            verbose=False,
        ) or []

        return [
            self._boxes(frame, results[i] if i < len(results) else None)
            for i, frame in enumerate(frames)
        ]

    def detect_persons_batch(self, frames):
        """
        Runs the person detector (COCO class 0) over a batch of frames.
        Returns one list of [x1, y1, x2, y2] boxes per frame.
        """
        if self.person_model is None or not frames:
            return [[] for _ in frames]
        use_cuda = self.uses_gpu
        if TORCH_THREADS and not use_cuda and torch.get_num_threads() != TORCH_THREADS:
            torch.set_num_threads(TORCH_THREADS)
        results = self.person_model.predict(
            frames[0] if len(frames) == 1 else list(frames),
            device="cuda" if use_cuda else "cpu",
            classes=[0],
            conf=PERSON_DETECT_CONF,
            imgsz=PERSON_DETECT_IMGSZ,
            half=use_cuda,
            verbose=False,
        ) or []
        return [
            self._person_boxes(frame, results[i] if i < len(results) else None)
            for i, frame in enumerate(frames)
        ]

    @staticmethod
    def _person_boxes(frame, result):
        if result is None or not hasattr(result, "boxes") or result.boxes is None:
            return []
        boxes_xyxy = []
        for row in result.boxes.data:
            x1, y1, x2, y2 = map(int, row[:4])
            conf = float(row[4])
            if conf < PERSON_DETECT_CONF:
                continue
            if frame[max(0, y1):y2, max(0, x1):x2].size == 0:
                continue
            boxes_xyxy.append([x1, y1, x2, y2])
        return boxes_xyxy

    @staticmethod
    def _boxes(frame, result):
        if result is None or not hasattr(result, "boxes") or result.boxes is None:
            return []

        boxes_xywh = []
        for row in result.boxes.data:
            x1, y1, x2, y2 = map(int, row[:4])
            conf = float(row[4])

            if conf < FACE_DETECT_CONF:
                continue

            # Crop to verify it's a valid face region
            face_image = frame[y1:y2, x1:x2]
            if face_image.size == 0:
                continue

            # Convert to (x_center, y_center, width, height)
            width = x2 - x1
            height = y2 - y1
            x_center = x1 + width / 2
            y_center = y1 + height / 2

            boxes_xywh.append([x_center, y_center, width, height])

        return boxes_xywh
