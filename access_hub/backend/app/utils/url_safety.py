"""
Camera URLs carry credentials (rtsp://user:password@host/...). These helpers keep them
out of API responses and logs.
"""
import functools
import ipaddress
import os
import re
import socket
from urllib.parse import urlsplit

_CREDENTIALS = re.compile(r"([a-z][a-z0-9+.-]*://)[^/@\s]+@", re.IGNORECASE)
MASK = "***"


def mask_url(url):
    """rtsp://admin:secret@10.0.0.5:554/stream -> rtsp://***@10.0.0.5:554/stream"""
    if not url:
        return url
    return _CREDENTIALS.sub(rf"\1{MASK}@", str(url))


def redact(text):
    """Mask every URL credential inside free text (error messages, GStreamer debug output)."""
    if text is None:
        return None
    return _CREDENTIALS.sub(rf"\1{MASK}@", str(text))


def is_masked(url):
    """True for a URL the API handed out masked; saving it back would destroy the real one."""
    return bool(url) and f"://{MASK}@" in url


def safe_source_config(config):
    """source_config without credentials (substream_url has the same ones as source_url)."""
    if not isinstance(config, dict):
        return config or {}
    return {k: (mask_url(v) if isinstance(v, str) and "://" in v else v) for k, v in config.items()}


# The camera manager opens whatever address a camera has, from inside the server's Docker
# network. Cameras live on customer LANs (private IPs are fine), but an organization admin
# must not be able to aim one at this server or its services (SSRF). These are this stack's
# container names (docker-compose.yml); mediamtx, the webcam relay, is allowed by default.
_INTERNAL_HOSTS = frozenset({
    "localhost", "postgres", "accesshub-db", "db_backup", "accesshub-db-backup", "redis",
    "accesshub-redis", "rabbitmq", "accesshub-rabbitmq", "rabbitmq_policies",
    "accesshub-rabbitmq-policies", "qdrant", "accesshub-qdrant", "qdrant_api",
    "access_hub-qdrant_api-1", "backend", "fullstack-backend", "accesshub-backend", "frontend",
    "fullstack-frontend", "accesshub-frontend", "certbot", "accesshub-certbot", "celery",
    "registration_celery", "accesshub-celery", "camera_manager", "accesshub-camera-manager",
    "object_detector", "face_recognizer",
})
_INTERNAL_SUFFIXES = (".localhost", ".internal")  # host.docker.internal, metadata.google.internal
INTERNAL_TARGET_ERROR = "Stream URL may not point at this server or its internal services"


def _allowed_internal_hosts():
    """Hosts exempt from the internal-address check (CAMERA_ALLOWED_INTERNAL_HOSTS, comma-separated)."""
    raw = os.getenv("CAMERA_ALLOWED_INTERNAL_HOSTS", "mediamtx")
    return {h.strip().lower().rstrip(".") for h in raw.split(",") if h.strip()}


@functools.lru_cache(maxsize=1)
def _attached_networks():
    """Subnets this container is directly attached to (its Docker networks), from the
    Linux routing table; empty elsewhere."""
    networks = []
    try:
        with open("/proc/net/route") as f:
            next(f)
            for line in f:
                fields = line.split()
                destination, gateway, mask = fields[1], fields[2], fields[7]
                if gateway != "00000000" or destination == "00000000":
                    continue
                dest = ipaddress.IPv4Address(bytes.fromhex(destination)[::-1])
                netmask = ipaddress.IPv4Address(bytes.fromhex(mask)[::-1])
                networks.append(ipaddress.IPv4Network(f"{dest}/{netmask}", strict=False))
    except (OSError, ValueError, IndexError, StopIteration):
        pass
    return tuple(networks)


def _is_internal_ip(ip):
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    if ip.is_loopback or ip.is_link_local or ip.is_unspecified or ip.is_multicast or ip.is_reserved:
        return True
    return ip.version == 4 and any(ip in net for net in _attached_networks())


def _legacy_ipv4(host):
    """IPv4 written the old inet_aton way (one to four numbers, decimal/octal/hex), or None.
    Parsed here so the check doesn't depend on whether this OS's resolver accepts them."""
    parts = host.split(".")
    if not 1 <= len(parts) <= 4:
        return None
    numbers = []
    for part in parts:
        if re.fullmatch(r"0[xX][0-9a-fA-F]+", part):
            numbers.append(int(part, 16))
        elif re.fullmatch(r"0[0-7]*", part):
            numbers.append(int(part, 8))
        elif re.fullmatch(r"[1-9][0-9]*", part):
            numbers.append(int(part))
        else:
            return None
    value = 0
    for n in numbers[:-1]:
        if not 0 <= n <= 255:
            return None
        value = (value << 8) | n
    last_bits = 8 * (5 - len(numbers))
    if not 0 <= numbers[-1] < (1 << last_bits):
        return None
    value = (value << last_bits) | numbers[-1]
    return ipaddress.IPv4Address(value)


def is_internal_target(host):
    """True when host is (or resolves to) this server or the stack's internal network."""
    host = (host or "").strip().lower().rstrip(".")
    if not host or host in _allowed_internal_hosts():
        return False
    if host in _INTERNAL_HOSTS or host.endswith(_INTERNAL_SUFFIXES):
        return True
    try:
        return _is_internal_ip(ipaddress.ip_address(host))
    except ValueError:
        pass
    legacy = _legacy_ipv4(host)
    if legacy is not None:  # 2130706433, 0x7f.1, 017700000001: the resolver would read these as IPv4
        return _is_internal_ip(legacy)
    # a name: check what it resolves to
    try:
        infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    except (OSError, UnicodeError):
        return False  # unresolvable here; the camera manager can't reach it either
    for info in infos:
        try:
            if _is_internal_ip(ipaddress.ip_address(info[4][0].split("%")[0])):
                return True
        except ValueError:
            continue
    return False


def validate_stream_url(url):
    """Error message for an unusable camera stream URL, or None when it's fine."""
    if not url:
        return None
    parts = urlsplit(url.strip())
    if parts.scheme.lower() not in ("rtsp", "rtsps"):
        return "Stream URL must start with rtsp:// or rtsps://"
    if not parts.hostname:
        return "Stream URL has no host"
    try:
        parts.port  # raises on a non-numeric port
    except ValueError:
        return "Stream URL has an invalid port"
    if is_internal_target(parts.hostname):
        return INTERNAL_TARGET_ERROR
    return None


def validate_browser_url(url):
    """Error message for a camera's browser preview link (stream_url), or None when fine.
    The web app puts it in <video>/<img>/<iframe> and a link, so only http(s) is allowed:
    a javascript: or data: URL would run in the app's page."""
    if not url:
        return None
    parts = urlsplit(url.strip())
    if parts.scheme.lower() not in ("http", "https"):
        return "Browser preview link must start with http:// or https://"
    if not parts.hostname:
        return "Browser preview link has no host"
    return None
