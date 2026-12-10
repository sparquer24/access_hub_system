import sys
import numpy as np
import gi  # type: ignore
gi.require_version('Gst', '1.0')  # type: ignore
from gi.repository import Gst  # type: ignore
import time

from core import events
from core.camera_state import CameraStateReporter
from core.frame_publisher import publish_frame
from utils.logger import setup_logger
from utils.redaction import redact

logger = setup_logger("GStreamerUtils")


def _default_state_reporter():
    import config  # type: ignore
    return CameraStateReporter(
        camera_id=config.FRAME_HEADERS.get("camera_id"),
        organization_id=config.ORGANIZATION_ID,
        redis_url=config.CAMERA_STATE_REDIS_URL,
        state_interval=config.STATE_INTERVAL_SECONDS,
        preview_interval=config.PREVIEW_INTERVAL_SECONDS,
        preview_width=config.PREVIEW_WIDTH,
        preview_quality=config.PREVIEW_JPEG_QUALITY,
        detection_enabled=config.DETECTION_ENABLED,
    )


class GStreamerCallbacks:
    def __init__(self, stream_id: str, target_fps: int = 1, detection_enabled: bool = True, state_reporter=None,
                 motion_gate=None):
        self.stream_id = stream_id
        # Optional core.motion_gate.MotionGate: frames of a static scene aren't sent to detection
        self.motion_gate = motion_gate
        # False: frames are read for the preview and health check, never sent to detection
        self.detection_enabled = detection_enabled
        self.state = state_reporter
        self.target_fps = target_fps
        self.last_processed_time = 0
        # Any frame from the stream, including ones skipped by the FPS throttle.
        # Starts at construction so connection time counts toward the stall timeout.
        self.last_frame_time = time.time()
        # Set by main() after creating GLib.MainLoop so on_error can quit
        # the loop gracefully instead of calling sys.exit(1).
        self.loop = None
        # Process exit code main() returns; non-zero once the stream fails.
        self.exit_code = 0

    def _stop(self):
        """Quit the main loop with a failure exit code so Docker restarts us."""
        self.exit_code = 1
        if self.loop is not None:
            self.loop.quit()
        else:
            # Fallback: loop reference not set — exit is the only option.
            logger.error("No GLib loop reference set on GStreamerCallbacks; forcing exit.")
            sys.exit(1)

    def on_error(self, bus, message):
        """
        Called on GStreamer pipeline errors (e.g. RTSP stream dropped, codec failure).
        Quits the main loop cleanly so the pipeline shutdown path in main() runs,
        rather than force-killing the process with sys.exit.
        """
        err, debug = message.parse_error()
        logger.error(f"{self.stream_id} GStreamer error: {redact(err.message)}")
        logger.error(f"{self.stream_id} Debug info: {redact(debug)}")
        events.emit("stream_error", "error", f"Stream error: {err.message}", debug=str(debug)[:500])
        self._stop()

    def on_eos(self, bus, message):
        """
        Called when the stream ends. An RTSP server tearing the session down
        (e.g. mediamtx replacing its publisher) arrives as EOS, not an error,
        so without this the pipeline would sit idle forever.
        """
        logger.warning(f"{self.stream_id} Stream ended (EOS); exiting so the extractor reconnects")
        events.emit("stream_lost", "warning", "Stream ended by the camera (EOS)", reason="eos")
        self._stop()

    def check_stall(self, timeout_seconds: int) -> bool:
        """
        Periodic watchdog (GLib timeout). Stops the extractor when no frame has
        arrived for `timeout_seconds` — covers a stream that hangs without
        sending EOS or an error. Returns False to cancel the timer once stopped.
        """
        idle = time.time() - self.last_frame_time
        if idle > timeout_seconds:
            logger.error(f"{self.stream_id} No frames for {idle:.0f}s; exiting so the extractor reconnects")
            events.emit("stream_lost", "error", f"No frames received for {idle:.0f}s",
                        reason="stall", idle_seconds=round(idle))
            self._stop()
            return False
        return True

    def on_new_sample(self, sink):
        """
        This function is called whenever appsink has a new frame.
        """
        current_time = time.time()
        self.last_frame_time = current_time

        # Minimum time gap between processed frames
        if self.target_fps > 0:
            min_interval = 1.0 / self.target_fps
            if (current_time - self.last_processed_time) < min_interval:
                logger.debug(f"{self.stream_id} Skipping frame to maintain target FPS")
                return Gst.FlowReturn.OK  # Skip frame

        # Pull the sample
        sample = sink.emit("pull-sample")
        if not sample:
            return Gst.FlowReturn.ERROR

        buf = sample.get_buffer()
        caps = sample.get_caps()
        structure = caps.get_structure(0)
        width = structure.get_value("width")
        height = structure.get_value("height")

        # To access the contents of a GST buffer
        result, mapinfo = buf.map(Gst.MapFlags.READ)
        if result:
            try:
                frame = np.frombuffer(
                    mapinfo.data, dtype=np.uint8
                ).reshape((height, width, 3)).copy()
            finally:
                buf.unmap(mapinfo)

            # We successfully processed a frame, update timestamp *after* work
            self.last_processed_time = time.time()
            send = self.detection_enabled and (self.motion_gate is None or self.motion_gate.should_send(frame))
            published = bool(publish_frame(frame)) if send else False
            if self.state is not None:
                if self.motion_gate is not None:
                    self.state.motion_skipped = self.motion_gate.skipped
                self.state.on_frame(frame, published)

        return Gst.FlowReturn.OK
