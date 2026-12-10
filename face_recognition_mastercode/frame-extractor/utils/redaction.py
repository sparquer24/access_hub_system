import re

# rtsp://user:password@host/... -> rtsp://***@host/...
_CREDENTIALS = re.compile(r"([a-z][a-z0-9+.-]*://)[^/@\s\"']+@", re.IGNORECASE)


def redact(text) -> str:
    """Camera credentials live in the stream URL; keep them out of logs, events and errors."""
    if text is None:
        return ""
    return _CREDENTIALS.sub(r"\1***@", str(text))
