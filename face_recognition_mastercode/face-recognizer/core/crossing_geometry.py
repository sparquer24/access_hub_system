"""
Entrance crossing geometry: when does a tracked person cross a camera's configured
boundary, and in which direction?

SHARED FILE: an identical copy lives in access_hub/backend/app/utils/crossing_geometry.py
(the backend uses it to validate sample crossings drawn by an administrator; the face
recognizer uses it on live tracks). A unit test checks that both copies are identical:
change both or neither.

Coordinates are normalized to the frame (0..1 on each axis, origin top-left), so a
configuration drawn on the 640 px preview applies to any stream resolution.

A camera's configuration (one organization, one camera):

    {
      "role": "ENTRY" | "EXIT" | "BOTH" | "MONITOR",
      "lines": [{"id": "l1", "p1": [x, y], "p2": [x, y], "inside": 1 | -1,
                 "kind": "BOTH" | "ENTRY" | "EXIT"}],
      "inside_zone":  [[x, y], ...] or null,     # polygon of the inside region
      "outside_zone": [[x, y], ...] or null,     # polygon of the outside region
      "sensitivity": 0..1,                       # higher = smaller dead band, fewer frames
      "min_track_confidence": 0..1               # face-match score a crossing needs
    }

`inside` says which side of the line p1 -> p2 is inside: +1 = the side where the cross
product (p2 - p1) x (point - p1) is positive (in image coordinates, with y pointing down,
that is the right-hand side when walking from p1 to p2), -1 = the other side.

How a crossing is decided (per boundary, per track):
  * Each observed point is classified as "in", "out" or undecided. A point within the
    dead band around a line (half-width band()) is undecided, so somebody standing on or
    near the line never flips sides. With zones configured, "in" also requires the point
    to be inside the inside zone and "out" inside the outside zone; a configuration with
    zones and no lines uses the zones alone.
  * A side only counts once it has been seen min_frames() times in a row (undecided
    points don't break the run); one jittery frame can't cross anyone.
  * Out -> in is an ENTRY, in -> out is an EXIT. A track that was never seen on one side
    first (it appeared inside and stays inside) never crosses: walking around inside the
    room, or standing at the entrance, gives no event.
  * Leaving a line's extent (past its ends) forgets the side, so walking around the end
    of a line is not a crossing.
"""

ROLES = ("ENTRY", "EXIT", "BOTH", "MONITOR")
DIRECTIONS = ("ENTRY", "EXIT")
LINE_KINDS = ("BOTH", "ENTRY", "EXIT")

DEFAULT_SENSITIVITY = 0.5
DEFAULT_MIN_TRACK_CONFIDENCE = 0.5
# Fraction of a line's length a point may lie beyond its ends and still be judged by it
LINE_EXTENT_MARGIN = 0.10
MAX_POINTS = 64


class ConfigError(ValueError):
    pass


def _point(value, what):
    try:
        x, y = float(value[0]), float(value[1])
    except (TypeError, ValueError, IndexError, KeyError):
        raise ConfigError(f"{what} must be [x, y]")
    if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0):
        raise ConfigError(f"{what} must lie within the frame (0..1)")
    return (x, y)


def _polygon(value, what):
    if value in (None, [], ""):
        return None
    if not isinstance(value, (list, tuple)) or not 3 <= len(value) <= MAX_POINTS:
        raise ConfigError(f"{what} needs 3 to {MAX_POINTS} points")
    poly = [_point(p, f"{what} point") for p in value]
    if abs(_area(poly)) < 1e-4:
        raise ConfigError(f"{what} is too small")
    return poly


def _area(poly):
    return 0.5 * sum(poly[i][0] * poly[(i + 1) % len(poly)][1] - poly[(i + 1) % len(poly)][0] * poly[i][1]
                     for i in range(len(poly)))


def _unit(value, default, what):
    if value is None or value == "":
        return default
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise ConfigError(f"{what} must be a number between 0 and 1")
    if not 0.0 <= v <= 1.0:
        raise ConfigError(f"{what} must be between 0 and 1")
    return v


def normalize_config(cfg):
    """A validated copy of a camera configuration (raises ConfigError with a readable message)."""
    if not isinstance(cfg, dict):
        raise ConfigError("configuration must be an object")
    role = str(cfg.get("role") or "").upper()
    if role not in ROLES:
        raise ConfigError(f"role must be one of {', '.join(ROLES)}")
    lines = []
    raw_lines = cfg.get("lines") or []
    if not isinstance(raw_lines, list) or len(raw_lines) > 8:
        raise ConfigError("lines must be a list of at most 8 lines")
    for n, line in enumerate(raw_lines, start=1):
        if not isinstance(line, dict):
            raise ConfigError(f"line {n} must be an object")
        p1, p2 = _point(line.get("p1"), f"line {n} start"), _point(line.get("p2"), f"line {n} end")
        if ((p2[0] - p1[0]) ** 2 + (p2[1] - p1[1]) ** 2) ** 0.5 < 0.03:
            raise ConfigError(f"line {n} is too short")
        inside = line.get("inside", 1)
        if inside not in (1, -1, "1", "-1"):
            raise ConfigError(f"line {n}: inside must be 1 or -1")
        kind = str(line.get("kind") or "BOTH").upper()
        if kind not in LINE_KINDS:
            raise ConfigError(f"line {n}: kind must be one of {', '.join(LINE_KINDS)}")
        lines.append({"id": str(line.get("id") or f"line{n}")[:40], "p1": p1, "p2": p2,
                      "inside": int(inside), "kind": kind})
    inside_zone = _polygon(cfg.get("inside_zone"), "inside zone")
    outside_zone = _polygon(cfg.get("outside_zone"), "outside zone")
    if role != "MONITOR" and not lines and not (inside_zone and outside_zone):
        raise ConfigError("draw at least one crossing line, or both an inside and an outside zone")
    return {
        "role": role,
        "lines": lines,
        "inside_zone": inside_zone,
        "outside_zone": outside_zone,
        "sensitivity": _unit(cfg.get("sensitivity"), DEFAULT_SENSITIVITY, "sensitivity"),
        "min_track_confidence": _unit(cfg.get("min_track_confidence"), DEFAULT_MIN_TRACK_CONFIDENCE,
                                      "minimum tracking confidence"),
    }


def band(cfg):
    """Half-width of the dead band around a line (normalized units): 0.05 at sensitivity 0, 0.005 at 1."""
    return 0.005 + (1.0 - cfg["sensitivity"]) * 0.045


def min_frames(cfg):
    """Consecutive frames a side must be seen before it counts."""
    s = cfg["sensitivity"]
    return 1 if s >= 0.8 else (2 if s >= 0.3 else 3)


def role_allows(role, direction):
    return role == "BOTH" or role == direction


def _inside_polygon(poly, point):
    x, y = point
    inside = False
    j = len(poly) - 1
    for i in range(len(poly)):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi:
            inside = not inside
        j = i
    return inside


def boundaries(cfg):
    """The boundaries a track can cross: each line, or the zone pair when there are no lines."""
    if cfg["role"] == "MONITOR":
        return []
    if cfg["lines"]:
        return [{"kind": "line", **line} for line in cfg["lines"]]
    return [{"kind": "zones", "id": "zones", "kind_allows": "BOTH"}]


def classify_point(cfg, boundary, point):
    """'in', 'out', None (undecided: dead band, no zone), or 'off' (beyond the line's ends)."""
    in_zone, out_zone = cfg["inside_zone"], cfg["outside_zone"]
    if boundary["kind"] == "zones":
        if in_zone and _inside_polygon(in_zone, point):
            return "in"
        if out_zone and _inside_polygon(out_zone, point):
            return "out"
        return None
    (x1, y1), (x2, y2) = boundary["p1"], boundary["p2"]
    dx, dy = x2 - x1, y2 - y1
    length = (dx * dx + dy * dy) ** 0.5
    px, py = point[0] - x1, point[1] - y1
    t = (px * dx + py * dy) / (length * length)
    if t < -LINE_EXTENT_MARGIN or t > 1.0 + LINE_EXTENT_MARGIN:
        return "off"
    signed = (dx * py - dy * px) / length * boundary["inside"]
    width = band(cfg)
    if signed > width:
        side = "in"
    elif signed < -width:
        side = "out"
    else:
        return None
    if side == "in" and in_zone and not _inside_polygon(in_zone, point):
        return None
    if side == "out" and out_zone and not _inside_polygon(out_zone, point):
        return None
    return side


def _allowed_by_boundary(boundary, direction):
    kind = boundary.get("kind_allows") if boundary["kind"] == "zones" else boundary["kind"]
    return kind == "BOTH" or kind == direction


class CrossingState:
    """One track's position relative to every boundary of one configuration."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.need = min_frames(cfg)
        self._bounds = boundaries(cfg)
        # per boundary: [committed side, candidate side, candidate count, candidate first ts]
        self._sides = [[None, None, 0, None] for _ in self._bounds]

    def feed(self, ts, point):
        """Add one observation; returns the crossings it completes: [{direction, boundary_id, ts}]."""
        out = []
        for b, state in zip(self._bounds, self._sides):
            side = classify_point(self.cfg, b, point)
            if side == "off":
                state[:] = [None, None, 0, None]
                continue
            if side is None:
                continue  # undecided: neither confirms nor breaks a run
            committed = state[0]
            if side == committed:
                state[1], state[2], state[3] = None, 0, None
                continue
            if side != state[1]:
                state[1], state[2], state[3] = side, 0, ts
            state[2] += 1
            if state[2] < self.need:
                continue
            crossed_at = state[3]
            state[:] = [side, None, 0, None]
            if committed is None:
                continue  # first side this track was seen on: nothing crossed yet
            direction = "ENTRY" if side == "in" else "EXIT"
            if _allowed_by_boundary(b, direction):
                out.append({"direction": direction, "boundary_id": b["id"], "ts": crossed_at})
        return out


def classify_path(cfg, points, step=0.25):
    """
    Crossings a path of normalized points makes (one point per `step` seconds), with the
    camera role applied. For validating a configuration against sample walks.
    Returns [{direction, boundary_id, ts, allowed}].
    """
    state = CrossingState(cfg)
    found = []
    for n, p in enumerate(points):
        for c in state.feed(n * step, _point(p, "path point")):
            found.append({**c, "allowed": role_allows(cfg["role"], c["direction"])})
    return found
