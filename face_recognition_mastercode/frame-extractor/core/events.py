"""
Structured camera events from an extractor to the camera manager.

The manager runs each extractor as a child process and reads its stdout. A line
starting with EVENT_PREFIX followed by JSON is a camera event (stream connected,
stream lost, ...); the manager uses it for the camera's status and forwards it to
the camera logs. Everything else on stdout is ordinary log output.
"""
import json
import sys
import time

from utils.redaction import redact

EVENT_PREFIX = "@@CAMERA_EVENT@@ "


def emit(event_type: str, status: str, message: str, **details):
    """status: success | warning | error. Never raises (an event must not break streaming)."""
    try:
        payload = {
            "event_type": event_type,
            "status": status,
            "message": redact(message),
            "details": {k: (redact(v) if isinstance(v, str) else v) for k, v in details.items()},
            "ts": time.time(),
        }
        sys.stdout.write(EVENT_PREFIX + json.dumps(payload, default=str) + "\n")
        sys.stdout.flush()
    except Exception:
        pass


def parse(line: str):
    """The event dict of an EVENT_PREFIX line, else None."""
    if not line.startswith(EVENT_PREFIX):
        return None
    try:
        event = json.loads(line[len(EVENT_PREFIX):])
    except ValueError:
        return None
    return event if isinstance(event, dict) and event.get("event_type") else None
