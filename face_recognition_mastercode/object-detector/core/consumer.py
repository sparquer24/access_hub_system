import json
import time
from collections import namedtuple
from contextlib import nullcontext
from pika import BasicProperties  # type: ignore
from config import (RABBITMQ_HOST, RABBITMQ_PORT, INPUT_QUEUE, OUTPUT_QUEUE, PREFETCH_COUNT, RECOGNIZER_SHARDS,
                    BATCH_SIZE, BATCH_WAIT_SECONDS, MAX_FRAME_AGE_SECONDS, LATEST_FRAME_WINS, CPU_MODEL_BATCH,
                    FILTER_FACES_BY_PERSON, CLOSEUP_FACE_FRACTION)
from services.detector import ObjectDetector
from utils.frame_codec import decode_frame
from utils.logger import setup_logger
from utils.rabbitmq_utils import connect_to_rabbitmq
from utils.sharding import output_queue, output_queues
from utils.stage_metrics import StageMetrics, frame_age_seconds

logger = setup_logger("ObjectDetector")

# One frame waiting to be detected. `camera` is the camera's stable key, `ts` its capture time
# (None for legacy frames), `picked_at` when this process took the frame off the queue.
_Job = namedtuple("_Job", "method headers image_id body camera ts picked_at")
# Size above which the camera -> last-served map is pruned
MAX_TRACKED_CAMERAS = 1000
# The "detection slower than the frame age limit" warning is repeated at most this often
SLOW_WARNING_INTERVAL_SECONDS = 60


class FrameConsumer:
    def __init__(self, watchdog=None):
        # utils/stall_watchdog.StallWatchdog: exits the process if one batch never finishes
        self.watchdog = watchdog
        self.detector = ObjectDetector()
        self.detector.warmup()  # before connecting: no frames are held while it runs
        self.connection, self.channel = connect_to_rabbitmq(
            RABBITMQ_HOST, RABBITMQ_PORT, [INPUT_QUEUE, *output_queues(OUTPUT_QUEUE, RECOGNIZER_SHARDS)])
        self.metrics = StageMetrics("detector")
        self._last_served = {}   # camera -> monotonic time it last got a model call (round-robin)
        self._slow_warned_at = float("-inf")

    def parse_imageid(self, image_id):
        """
        Parses the image_id to extract useful information if needed.
        Currently a placeholder function.
        """
        parts = image_id.rsplit("_", 4)
        if len(parts) != 5:
            raise ValueError(f"Unexpected image_id format: {image_id}")

        project_name, camera_tower, camera_floor, camera_position, ts_str = parts
        timestamp = float(ts_str)

        return {
            "project_name": project_name,
            "camera_tower": camera_tower,
            "camera_floor": camera_floor,
            "camera_position": camera_position,
            "timestamp": timestamp,
        }

    def process_message(self, ch, method, properties, body):
        """
        Processes one frame and publishes the result to the output rabbitmq
        """
        self.process_batch([(method, properties, body)])

    def process_batch(self, messages):
        """
        Takes the frames RabbitMQ handed us (start() drains everything waiting, up to the
        prefetch) and detects the ones worth detecting:

          1. malformed frames are dropped, other projects acked (as before);
          2. frames older than MAX_FRAME_AGE_SECONDS are dropped (a late result is useless);
          3. per camera only the NEWEST waiting frame is kept (latest-frame-wins);
          4. of those, the cameras that were served least recently get this model call
             (`model_batch` of them: 1 on a CPU, the batch size on a GPU). The other cameras'
             frames are dropped as "unscheduled": each of them has a newer frame arriving within
             one frame interval, and that one is picked up next cycle with top priority.
             So the detector never works through frames that aged while waiting for their turn,
             and with N cameras each gets 1/N of the detector (round-robin, no starvation).

        With LATEST_FRAME_WINS=false every fresh frame is detected in arrival order instead,
        in model calls of `model_batch`, re-checking the age before each call.
        Every message is acked or nacked on its own, so one bad frame doesn't affect the others.
        """
        picked_at = time.time()
        jobs = []
        for method, properties, body in messages:
            headers = properties.headers or {}
            image_id = headers.get("filenames", "unknown")
            try:
                # Schema-2 frames carry camera info in headers; older ones encode it in the id.
                if headers.get("schema") == 2:
                    project_name = headers.get("project")
                    camera = headers.get("camera_key") or image_id
                else:
                    project_name = self.parse_imageid(image_id)["project_name"]
                    camera = image_id.rsplit("_", 1)[0]
            except Exception as e:
                # Malformed message: retrying cannot fix it, so drop it.
                logger.error(f"Dropping malformed message: {e}")
                self.channel.basic_nack(delivery_tag=method.delivery_tag, requeue=False)
                continue

            if project_name not in ("VMS", "AMS"):
                # ANPR and other projects have no handler yet. Ack so the frames
                # don't sit unacknowledged and get redelivered forever.
                self.channel.basic_ack(delivery_tag=method.delivery_tag)
                continue

            age = frame_age_seconds(headers, picked_at)
            ts = None if age is None else picked_at - age
            jobs.append(_Job(method, headers, image_id, body, camera, ts, picked_at))

        jobs = self._drop_stale(jobs, picked_at)
        if LATEST_FRAME_WINS:
            jobs = self._schedule(self._keep_latest_per_camera(jobs))
            if jobs:
                self._decode_and_detect(jobs)
            return

        step = self.model_batch
        for i in range(0, len(jobs), step):
            # The first call starts right away; later ones may have waited behind slower frames
            chunk = jobs[i:i + step] if i == 0 else self._drop_stale(jobs[i:i + step], time.time())
            if chunk:
                self._decode_and_detect(chunk)

    @property
    def model_batch(self):
        """Frames per model call: the configured batch on a GPU, CPU_MODEL_BATCH on a CPU."""
        return max(1, BATCH_SIZE if self.detector.uses_gpu else CPU_MODEL_BATCH)

    def _drop_stale(self, jobs, now):
        """Ack and discard frames older than MAX_FRAME_AGE_SECONDS; returns the fresh ones."""
        if MAX_FRAME_AGE_SECONDS <= 0:
            return jobs
        fresh = []
        for job in jobs:
            if job.ts is not None and now - job.ts > MAX_FRAME_AGE_SECONDS:
                logger.debug(f"Dropping stale frame {job.image_id} ({now - job.ts:.1f}s old)")
                self.channel.basic_ack(delivery_tag=job.method.delivery_tag)
                self.metrics.dropped(job.camera, "stale")
            else:
                fresh.append(job)
        return fresh

    def _schedule(self, jobs):
        """
        Least-recently-served first: sort the cameras (one newest frame each) by when this
        detector last served them and take `model_batch` of them; never-served cameras first,
        ties keep arrival order. The rest are acked and counted as "unscheduled".
        O(n log n) for n cameras waiting (n is at most the number of cameras).
        """
        if len(jobs) <= self.model_batch:
            chosen = jobs
        else:
            ranked = sorted(jobs, key=lambda job: self._last_served.get(job.camera, float("-inf")))
            chosen = ranked[:self.model_batch]
            for job in ranked[self.model_batch:]:
                self.channel.basic_ack(delivery_tag=job.method.delivery_tag)
                self.metrics.dropped(job.camera, "unscheduled")
        now = time.monotonic()
        for job in chosen:
            self._last_served[job.camera] = now
        if len(self._last_served) > MAX_TRACKED_CAMERAS:
            # Forget cameras not seen for an hour (deleted / disabled); keeps the map bounded
            self._last_served = {c: t for c, t in self._last_served.items() if now - t < 3600}
        return chosen

    def _keep_latest_per_camera(self, jobs):
        """
        Latest-frame-wins. One pass over the frames with a dict camera -> newest frame, O(n).
        "Newest" is the later capture time, or the later arrival when a capture time is unknown
        (the queue is FIFO). Older frames of the same camera are acked and counted as superseded.
        The result keeps arrival order.
        """
        newest = {}
        for job in jobs:
            current = newest.get(job.camera)
            if current is None:
                newest[job.camera] = job
                continue
            newer = job.ts >= current.ts if job.ts is not None and current.ts is not None else True
            loser = current if newer else job
            if newer:
                newest[job.camera] = job
            self.channel.basic_ack(delivery_tag=loser.method.delivery_tag)
            self.metrics.dropped(loser.camera, "superseded")
        return [job for job in jobs if newest[job.camera] is job]

    def _decode_and_detect(self, jobs):
        """Decode the chosen frames (dropped ones are never decoded) and run detection on them."""
        ready = []
        for job in jobs:
            encoding = job.headers.get("encoding", "npy")
            try:
                frame = decode_frame(job.body, encoding)
            except Exception as e:
                self._fail(job.method, job.image_id, e)
                continue
            ready.append((job.method, job.headers, job.image_id, encoding, job.body, frame, job))
        if ready:
            self._detect_and_publish(ready)

    @staticmethod
    def _filter_faces_by_persons(frame, bboxes, person_bboxes):
        """Drop small/medium face detections outside all detected person boxes."""
        if not FILTER_FACES_BY_PERSON or not bboxes:
            return bboxes
        frame_h, frame_w = frame.shape[:2]
        kept = []
        for bbox in bboxes:
            xc, yc, w, h = map(float, bbox)
            if w >= frame_w * CLOSEUP_FACE_FRACTION or h >= frame_h * CLOSEUP_FACE_FRACTION:
                kept.append(bbox)
                continue
            inside = False
            for px1, py1, px2, py2 in person_bboxes:
                pw = max(1.0, float(px2 - px1))
                ph = max(1.0, float(py2 - py1))
                if (px1 - 0.20 * pw <= xc <= px2 + 0.20 * pw
                        and py1 - 0.15 * ph <= yc <= py2 + 0.15 * ph):
                    inside = True
                    break
            if inside:
                kept.append(bbox)
        return kept

    def _detect_and_publish(self, jobs):
        # Group by processing settings, keeping each frame with its own camera metadata.
        groups = {}
        for job in jobs:
            settings = (job[1].get('high_mount') == 1 or job[1].get('crowd_mode') == 1,
                        job[1].get('person_evidence') == 1)
            groups.setdefault(settings, []).append(job)
        if len(groups) != 1:
            for group in groups.values():
                self._detect_and_publish(group)
            return
        high, evidence = next(iter(groups))
        options = {'high_mount': True} if high else {}
        started = time.perf_counter()
        if evidence:
            self.detector.ensure_person_model()
        person_detector_active = (getattr(self.detector, "person_model", None) is not None
                                  and (evidence or getattr(self.detector, "person_default", True)))
        try:
            frames = [job[5] for job in jobs]
            all_bboxes = self.detector.detect_batch(frames, **options)
            try:
                all_person_bboxes = (
                    self.detector.detect_persons_batch(frames, **options)
                    if person_detector_active and hasattr(self.detector, "detect_persons_batch")
                    else None
                )
            except Exception as error:
                # Preserve every detected face if the independent body model fails.
                logger.warning(f"Person detection failed, forwarding face detections: {error}")
                all_person_bboxes = None
            if not isinstance(all_person_bboxes, list) or len(all_person_bboxes) != len(jobs):
                person_detector_active = False
                all_person_bboxes = [[] for _ in jobs]
        except Exception as e:
            if len(jobs) == 1:
                self._fail(jobs[0][0], jobs[0][2], e)
                return
            # Find the frame that broke the batch instead of failing all of them
            logger.warning(f"Detection failed for a batch of {len(jobs)} ({e}); retrying frames one by one")
            for job in jobs:
                self._detect_and_publish([job])
            return
        infer_ms = (time.perf_counter() - started) * 1000 / len(jobs)
        self._warn_if_too_slow(infer_ms)

        for (method, headers, image_id, encoding, body, frame, job), bboxes, person_bboxes in zip(
            jobs, all_bboxes, all_person_bboxes
        ):
            try:
                if person_detector_active and not high:
                    bboxes = self._filter_faces_by_persons(frame, bboxes, person_bboxes)
                out_headers = {
                    **{k: v for k, v in headers.items() if k != "filenames"},
                    "image_id": image_id,
                    "bboxes": json.dumps(bboxes),
                    "encoding": encoding,
                    # The recognizer's freshness check starts here, so slow detection
                    # isn't counted against a frame the detector already worked on.
                    "detected_ts": repr(time.time()),
                }
                if person_detector_active:
                    out_headers["person_bboxes"] = json.dumps(person_bboxes)
                # Publish to the output rabbitmq; the encoded body is forwarded unchanged
                self.channel.basic_publish(
                    exchange='',
                    # One camera always goes to the same recognizer (see utils/sharding.py)
                    routing_key=output_queue(OUTPUT_QUEUE, job.camera, RECOGNIZER_SHARDS),
                    body=body,
                    properties=BasicProperties(
                        delivery_mode=1,  # transient: live frames needn't be written to disk
                        # Camera/organization headers are passed through for the recognizer
                        headers=out_headers,
                    )
                )
                # Send acknowledgement only after the message has been processed by the consumer.
                # The queue removes the message from the queue after receving the acknowledgement.
                self.channel.basic_ack(delivery_tag=method.delivery_tag)
                self._record(job, infer_ms)
            except Exception as e:
                self._fail(method, image_id, e)

    def _warn_if_too_slow(self, infer_ms, now=None):
        """
        A detection slower than MAX_FRAME_AGE_SECONDS means the live view lags by more than that
        and most frames go stale in the queue before they are detected, with nothing saying why.
        Warn about it, at most once a minute.
        """
        if MAX_FRAME_AGE_SECONDS <= 0 or infer_ms < MAX_FRAME_AGE_SECONDS * 1000:
            return False
        now = time.monotonic() if now is None else now
        if now - self._slow_warned_at < SLOW_WARNING_INTERVAL_SECONDS:
            return False
        self._slow_warned_at = now
        logger.warning(
            f"Detection takes {infer_ms / 1000:.1f}s per frame on {'GPU' if self.detector.uses_gpu else 'CPU'}, "
            f"longer than MAX_FRAME_AGE_SECONDS ({MAX_FRAME_AGE_SECONDS:g}s): the live view lags and most frames "
            f"go stale before detection. Use the GPU (USE_GPU), lower DETECT_IMGSZ / MAX_FPS, use a smaller "
            f"model, or check that the machine isn't power-throttled.")
        return True

    def _record(self, job, infer_ms):
        wait_ms = None if job.ts is None else (job.picked_at - job.ts) * 1000
        age_ms = None if job.ts is None else (time.time() - job.ts) * 1000
        self.metrics.processed(job.camera, wait_ms=wait_ms, infer_ms=infer_ms, age_ms=age_ms)

    def _fail(self, method, image_id, error):
        logger.error(f"Error processing message {image_id}: {error}")
        # Retry once; a message that keeps failing is dropped instead of looping.
        self.channel.basic_nack(delivery_tag=method.delivery_tag, requeue=not method.redelivered)

    @property
    def collect_limit(self):
        """Frames one cycle collects: everything waiting (up to the prefetch) in latest-frame-wins
        mode, so the newest frame of every camera is seen; otherwise one model batch."""
        return max(PREFETCH_COUNT, BATCH_SIZE) if LATEST_FRAME_WINS else BATCH_SIZE

    def start(self):
        """
        Polls the input RabbitMQ queue continuously. Each cycle collects the frames waiting
        (up to collect_limit, or whatever arrived within BATCH_WAIT_SECONDS of the first one;
        frames already prefetched arrive at once), then process_batch picks what to detect.
        A single frame waits at most BATCH_WAIT_SECONDS.
        """
        self.channel.basic_qos(prefetch_count=max(PREFETCH_COUNT, BATCH_SIZE))
        wait_seconds = 0.002 if self.model_batch == 1 else BATCH_WAIT_SECONDS
        logger.info(f"Consuming {INPUT_QUEUE} (collect up to {self.collect_limit}, wait {wait_seconds * 1000:.0f} ms, "
                    f"model batch {self.model_batch}, max frame age {MAX_FRAME_AGE_SECONDS}s, "
                    f"latest-frame-wins + least-recently-served {LATEST_FRAME_WINS})")
        batch, deadline = [], None
        for method, properties, body in self.channel.consume(
            INPUT_QUEUE, auto_ack=False, inactivity_timeout=wait_seconds
        ):
            if method is not None:
                batch.append((method, properties, body))
                if deadline is None:
                    deadline = time.monotonic() + wait_seconds
            if batch and (len(batch) >= self.collect_limit or method is None or time.monotonic() >= deadline):
                with self.watchdog.watch() if self.watchdog else nullcontext():
                    self.process_batch(batch)
                batch, deadline = [], None
