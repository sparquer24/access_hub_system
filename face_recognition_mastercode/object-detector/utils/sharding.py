"""
Which recognizer gets a camera's frames.

The recognizer tracks people in memory, per camera, so one camera's frames must always reach the
same recognizer process; spread over several they would each see a fraction of a person's track.
With RECOGNIZER_SHARDS=N the detector sends each camera to one of N queues (object_detection_0 ..
object_detection_{N-1}), chosen by a hash that is the same in every process and on every restart.
N=1 keeps the single `object_detection` queue.
"""
import zlib


def shard_of(camera_key, shards):
    """0..shards-1, stable for a given camera."""
    if shards <= 1 or not camera_key:
        return 0
    return zlib.crc32(str(camera_key).encode("utf-8")) % shards


def output_queue(base, camera_key, shards):
    """The queue this camera's detected frames go to."""
    return base if shards <= 1 else f"{base}_{shard_of(camera_key, shards)}"


def output_queues(base, shards):
    """Every queue the detector may publish to (each must exist: publishing to a missing one loses the frame)."""
    return [base] if shards <= 1 else [f"{base}_{i}" for i in range(shards)]
