import faulthandler
faulthandler.enable()

import os
import sys
import gi  # type: ignore

gi.require_version("Gst", "1.0")  # type: ignore
from gi.repository import Gst, GLib  # type: ignore

from core.gstreamer_callbacks import GStreamerCallbacks, _default_state_reporter
from core import events

from core.motion_gate import MotionGate
from config import (RTSP_STREAM, CAMERA_ID, USE_GPU, FRAME_STALL_TIMEOUT, TARGET_FPS, RTSP_PROTOCOLS, DECODE_THREADS,
                    DETECTION_ENABLED, MOTION_GATE_ENABLED, MOTION_MIN_CHANGED_PERCENT, MOTION_PIXEL_THRESHOLD,
                    MOTION_KEEPALIVE_SECONDS, MOTION_HOLD_SECONDS)
from utils.logger import setup_logger
from utils.redaction import redact as without_credentials

logger = setup_logger("Main")


def rtsp_source(rtsp_url: str) -> str:
    protocols = f" protocols={RTSP_PROTOCOLS}" if RTSP_PROTOCOLS else ""
    latency_ms = int(os.getenv("RTSP_LATENCY_MS", 100))
    # The URL is user input; a quote would break out of the pipeline description
    safe_url = rtsp_url.replace('"', '%22')
    return f'rtspsrc location="{safe_url}" latency={latency_ms}{protocols} !'


def rate_limit_element(target_fps: int) -> str:
    """
    Drop frames above target_fps right after decoding, before the BGR conversion and the
    Python callback. A 25 fps camera sampled at 5 fps then costs 5 conversions/s, not 25.
    """
    if target_fps <= 0:
        return ""
    return f"videorate drop-only=true max-rate={target_fps} !"


def cpu_decoder(threads: int) -> str:
    """avdec_h264 with at most `threads` worker threads (0 = one per CPU, libav's default)."""
    return f"avdec_h264 max-threads={threads} !" if threads > 0 else "avdec_h264 !"


def build_gpu_pipeline(rtsp_url: str) -> Gst.Pipeline:
    """
    Build a GStreamer pipeline that uses NVIDIA NVDEC (nvh264dec) for GPU decoding.

    Assumes:
    - H.264 RTSP stream
    - nvcodec plugin installed (nvh264dec element available)
    """

    pipeline_str = f"""
        {rtsp_source(rtsp_url)}
        rtph264depay !
        h264parse !
        nvh264dec !                             \
        {rate_limit_element(TARGET_FPS)}        \
        videoconvert !                          \
        video/x-raw,format=BGR !                \
        appsink name=sink
    """

    logger.info("Attempting GPU-enabled GStreamer pipeline (nvh264dec)...")
    return Gst.parse_launch(pipeline_str)


def build_cpu_pipeline(rtsp_url: str) -> Gst.Pipeline:
    pipeline_str = f"""
        {rtsp_source(rtsp_url)}
        rtph264depay !
        h264parse !
        {cpu_decoder(DECODE_THREADS)}
        {rate_limit_element(TARGET_FPS)}
        videoconvert !
        video/x-raw,format=BGR !
        appsink name=sink
    """

    logger.info("Using CPU GStreamer pipeline (avdec_h264):")
    logger.info(without_credentials(pipeline_str))

    try:
        pipeline = Gst.parse_launch(pipeline_str)
    except Exception as e:
        logger.error(f"Failed to create CPU GStreamer pipeline: {without_credentials(e)}")
        events.emit("stream_error", "error", f"Could not build the stream pipeline: {e}")
        sys.exit(1)

    return pipeline


def main():
    # Initialize GStreamer
    Gst.init(sys.argv)

    pipeline = None
    if USE_GPU:
        try:
            pipeline = build_gpu_pipeline(RTSP_STREAM)
        except Exception as e:
            logger.warning(f"GPU pipeline initialization failed ({e}). Falling back to CPU decoding.")
            pipeline = build_cpu_pipeline(RTSP_STREAM)
    else:
        pipeline = build_cpu_pipeline(RTSP_STREAM)

    # Set up callbacks. videorate in the pipeline already caps the rate at TARGET_FPS;
    # throttling again here rejects frames that arrive a few ms early and halves the rate.
    gate = MotionGate(enabled=MOTION_GATE_ENABLED, min_changed_percent=MOTION_MIN_CHANGED_PERCENT,
                      pixel_threshold=MOTION_PIXEL_THRESHOLD, keepalive_seconds=MOTION_KEEPALIVE_SECONDS,
                      hold_seconds=MOTION_HOLD_SECONDS)
    if gate.enabled:
        logger.info(f"Motion gate on: >= {gate.min_changed_percent}% of pixels changed, hold {gate.hold_seconds}s, "
                    f"keepalive {gate.keepalive_seconds}s")
    callbacks = GStreamerCallbacks(stream_id=CAMERA_ID, target_fps=0, detection_enabled=DETECTION_ENABLED,
                                   state_reporter=_default_state_reporter(),
                                   motion_gate=gate if gate.enabled else None)
    if not DETECTION_ENABLED:
        logger.info("Face detection is disabled for this camera: frames are read for the preview only")

    bus = pipeline.get_bus()
    bus.add_signal_watch()
    bus.connect("message::error", callbacks.on_error)
    bus.connect("message::eos", callbacks.on_eos)

    # Configure appsink
    appsink = pipeline.get_by_name("sink")
    if not appsink:
        logger.error("Failed to retrieve appsink element 'sink'")
        sys.exit(1)

    appsink.set_property("emit-signals", True)
    appsink.set_property("sync", False)
    # Avoid buffer backlog if consumer is slower
    appsink.set_property("max-buffers", 1)
    appsink.set_property("drop", True)
    appsink.connect("new-sample", callbacks.on_new_sample)

    # Start playing
    pipeline.set_state(Gst.State.PLAYING)

    # Run main loop
    loop = GLib.MainLoop()
    # Give callbacks a reference so on_error can quit the loop cleanly
    # instead of calling sys.exit(1) and bypassing pipeline teardown.
    callbacks.loop = loop
    # Watchdog: exit (and get restarted) if frames stop without EOS or an error
    GLib.timeout_add_seconds(5, callbacks.check_stall, FRAME_STALL_TIMEOUT)
    try:
        loop.run()
    except KeyboardInterrupt:
        logger.info("Interrupted by user, shutting down...")
    finally:
        pipeline.set_state(Gst.State.NULL)

    # Non-zero after a stream failure so the restart shows up as a failure
    sys.exit(callbacks.exit_code)


if __name__ == "__main__":
    main()


