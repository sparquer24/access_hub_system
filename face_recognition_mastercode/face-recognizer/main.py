import os
import signal
import time
import pika  # type: ignore
import config  # type: ignore
from core.consumer import FrameProcessor
from core.shard_lease import LeaseLost, ShardLease
from utils.gpu_probe import gpu_responds
from utils.logger import setup_logger
from utils.stall_watchdog import StallWatchdog

logger = setup_logger("Main")

_RECONNECT_DELAY = 5  # seconds to wait before reconnecting after a mid-run disconnect

# Run in a child process by the GPU probe: ArcFace on the CUDA provider only. The first run
# starts CUDA; the next ones are timed. A healthy GPU needs milliseconds per run; one that is
# power-capped answers only after seconds and is slower than the CPU.
_ORT_PROBE = """
import time, numpy as np, onnxruntime as ort
s = ort.InferenceSession({model!r}, providers=[("CUDAExecutionProvider", {options!r})])
assert "CUDAExecutionProvider" in s.get_providers(), "CUDA provider not active"
i = s.get_inputs()[0]
shape = [d if isinstance(d, int) and d > 0 else 1 for d in i.shape]
feed = {{i.name: np.zeros(shape, dtype=np.float32)}}
s.run(None, feed)
t = time.perf_counter()
for _ in range(5): s.run(None, feed)
dt = time.perf_counter() - t
assert dt < {limit}, f"GPU too slow: 5 inferences took {{dt:.2f}}s (limit {limit}s)"
"""


def check_gpu():
    """Moves every model to the CPU when the GPU doesn't answer a test inference."""
    if not config.USE_GPU or config.GPU_PROBE_TIMEOUT_SECONDS <= 0:
        return
    model = os.path.join(os.path.dirname(os.path.abspath(__file__)), "services", "arc.onnx")
    code = _ORT_PROBE.format(model=model, options=config.CUDA_PROVIDER_OPTIONS,
                             limit=config.GPU_PROBE_MAX_COMPUTE_SECONDS)
    if not gpu_responds(code, config.GPU_PROBE_TIMEOUT_SECONDS, logger):
        config.disable_gpu("the GPU failed a speed test")
        logger.warning("Running face recognition on the CPU: the GPU failed a speed test (hung or power-capped)")


def _stop_on_sigterm(signum, frame):
    """
    `docker stop` sends SIGTERM. Without a handler Python dies on the spot (or, as PID 1, ignores
    it until the SIGKILL), so the consumer's `finally` never sends the attendance events still held
    for a better snapshot (SNAPSHOT_HOLD_SECONDS). Leaving through SystemExit runs that `finally`.
    """
    logger.info("Stop requested (signal %s): sending held events, then exiting", signum)
    raise SystemExit(0)


def make_lease():
    """A shard lease when cameras are split over several recognizers, else None."""
    if config.RECOGNIZER_SHARDS <= 1:
        return None
    if not config.EVENT_GATE_REDIS_URL:
        raise RuntimeError("RECOGNIZER_SHARDS > 1 needs EVENT_GATE_REDIS_URL (the shard leases live in Redis)")
    import redis  # type: ignore
    client = redis.Redis.from_url(config.EVENT_GATE_REDIS_URL, socket_timeout=2, socket_connect_timeout=2)
    return ShardLease(client, config.RECOGNIZER_SHARDS, config.SHARD_LEASE_SECONDS)


def wait_for_shard(lease):
    """Block until a shard is free (extra replicas stay on standby); returns its input queue."""
    warned = False
    while True:
        try:
            shard = lease.claim()
        except Exception as e:
            shard = None
            logger.warning(f"Could not reach Redis to claim a shard: {e}")
        if shard is not None:
            logger.info(f"Serving recognizer shard {shard} of {config.RECOGNIZER_SHARDS}")
            return f"{config.INPUT_QUEUE}_{shard}"
        if not warned:
            logger.info("Every shard has a recognizer; waiting as a standby")
            warned = True
        time.sleep(_RECONNECT_DELAY)


if __name__ == "__main__":
    logger.info("Starting Face Recognition consumer...")
    signal.signal(signal.SIGTERM, _stop_on_sigterm)
    check_gpu()
    # One watchdog for the process, shared by every reconnect's consumer
    watchdog = StallWatchdog("face_recognizer", config.RECOGNIZE_STALL_SECONDS, logger).start()
    lease = make_lease()
    input_queue = config.INPUT_QUEUE
    try:
        while True:
            try:
                if lease is not None and lease.shard is None:
                    input_queue = wait_for_shard(lease)
                consumer = FrameProcessor(watchdog=watchdog, input_queue=input_queue, lease=lease)
                consumer.start()
            except LeaseLost as e:
                logger.warning(f"Lost the recognizer shard ({e}); claiming one again")
            except (pika.exceptions.AMQPConnectionError, OSError) as e:
                logger.warning(f"Lost RabbitMQ connection: {e}. Reconnecting in {_RECONNECT_DELAY}s...")
                time.sleep(_RECONNECT_DELAY)
            except Exception as e:
                logger.exception(f"Unexpected fatal error: {e}. Restarting in {_RECONNECT_DELAY}s...")
                time.sleep(_RECONNECT_DELAY)
    finally:
        # SIGTERM (docker stop) arrives as SystemExit: hand the shard to a standby right away
        if lease is not None:
            lease.release()
