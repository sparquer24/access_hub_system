"""
Synthetic crowd scenes for the face recognizer (used by test_face_recognizer_crowd.py).

People are boxes that move through a 1280x720 frame. Each frame the face detector reports
the faces that are not hidden behind someone closer (or randomly missed), the person
detector reports their bodies, and the fake models give every face a noisy embedding of
its own person. The real FaceProcessor (tracker, voting, events) runs on top, and the
result is scored against the ground truth: wrong names, wrong events, tracks that carried
two people, and who was recognised at all.
"""
from dataclasses import dataclass, field
from unittest.mock import MagicMock, patch

import numpy as np

IMAGE_SHAPE = (720, 1280, 3)
EMBED_DIM = 512
FRONTAL = np.array([[85, 140], [115, 140], [100, 155], [88, 170], [112, 170]], dtype=np.float32)


@dataclass
class Person:
    pid: int
    enrolled: bool
    x: float              # face centre at t=0
    y: float
    size: float           # face width at t=0 (px)
    vx: float = 0.0       # px/s
    vy: float = 0.0
    growth: float = 0.0   # face width change per second (px/s): walking toward the camera
    start: float = 0.0    # visible from / until (s)
    end: float = 1e9
    turned: tuple = ()    # (from, until) windows when the face is turned away (no face, body only)
    jitter: float = 0.0   # random sideways sway (px per frame)

    def face(self, t, rng=None):
        """[xc, yc, w, h] of the face at time t."""
        w = max(20.0, self.size + self.growth * t)
        x, y = self.x + self.vx * t, self.y + self.vy * t
        if self.jitter and rng is not None:
            x += rng.normal(0, self.jitter)
        return [x, y, w, w * 1.1]

    def body(self, face):
        """[x1, y1, x2, y2] person box around a face: head at the top, shoulders ~2.6 face widths."""
        x, y, w, h = face
        return [x - 1.3 * w, y - 0.75 * h, x + 1.3 * w, y + 6.5 * h]

    def visible(self, t):
        return self.start <= t <= self.end

    def is_turned(self, t):
        return any(a <= t <= b for a, b in self.turned)


def _xyxy(b):
    x, y, w, h = b
    return (x - w / 2, y - h / 2, x + w / 2, y + h / 2)


def _iou(a, b):
    xx1, yy1, xx2, yy2 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, xx2 - xx1) * max(0.0, yy2 - yy1)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def _inside(box, frame_w=IMAGE_SHAPE[1], frame_h=IMAGE_SHAPE[0]):
    x, y, w, h = box
    return w / 2 <= x <= frame_w - w / 2 and h / 2 <= y <= frame_h - h / 2


@dataclass
class Metrics:
    frames: int = 0
    faces: int = 0
    wrong_name_frames: int = 0          # a face shown with someone else's name
    wrong_events: list = field(default_factory=list)       # (true pid, recorded id)
    events: list = field(default_factory=list)             # employee ids recorded
    recognised: set = field(default_factory=set)           # enrolled pids shown with their own name
    first_recognised: dict = field(default_factory=dict)   # pid -> seconds after first visible
    track_people: dict = field(default_factory=dict)       # track id -> {pids seen on it}
    wrong_body_names: int = 0           # a body (turned away) shown with someone else's name
    body_names: int = 0                 # bodies shown with their own name
    wrong_held_names: int = 0           # ... of them, held face boxes (face lost, box kept on screen)
    wrong_body_detail: list = field(default_factory=list)  # (t, true pid, shown id, track id, held)
    max_aligned_per_frame: int = 0
    unknown_alerts: int = 0

    @property
    def mixed_tracks(self):
        return sum(1 for pids in self.track_people.values() if len(pids) > 1)


def person_vectors(people, seed=7):
    rng = np.random.default_rng(seed)
    vecs = {}
    for p in people:
        v = rng.normal(size=EMBED_DIM).astype(np.float32)
        vecs[p.pid] = v / np.linalg.norm(v)
    return vecs


def landmarks_for(box_xyxy):
    x1, y1, x2, y2 = box_xyxy
    s = (x2 - x1) / 80.0
    return (FRONTAL - [100, 150]) * s + [(x1 + x2) / 2, (y1 + y2) / 2]


def simulate(proc, fp_module, frame_meta, people, *, fps=5.0, seconds=8.0, miss_rate=0.0, person_boxes=True,
             person_miss_rate=0.0, seed=3, ts0=1717000000.0, noise=(0.035, 0.07), camera="cam-1",
             crowd_mode=False, visitors=False):
    """
    Run `people` through `proc` (a FaceProcessor with mocked models) and score the outcome.
    Faces hidden more than 30% behind a closer face (larger / lower in the frame) are not
    detected, like a real detector; miss_rate drops further faces at random.
    """
    rng = np.random.default_rng(seed)
    vecs = person_vectors(people)
    enrolled = {p.pid: vecs[p.pid] for p in people if p.enrolled}
    by_pid = {p.pid: p for p in people}
    image = np.random.default_rng(0).integers(0, 255, IMAGE_SHAPE, dtype=np.uint8)
    m = Metrics()
    frame_gt = {}   # current frame: list of (pid, face xyxy)

    def align(img, box):
        cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        best, best_d = None, None
        for pid, fb in frame_gt["faces"]:
            d = ((cx - (fb[0] + fb[2]) / 2) ** 2 + (cy - (fb[1] + fb[3]) / 2) ** 2) ** 0.5
            if best_d is None or d < best_d:
                best, best_d = pid, d
        if best is None:
            return None, None
        face = np.random.default_rng(best).integers(0, 255, (112, 112, 3), dtype=np.uint8)
        face[0, 0, :] = best
        frame_gt["aligned"] += 1
        return face, landmarks_for(box)

    def embed(faces):
        out = []
        for f in faces:
            pid = int(f[0, 0, 0])
            sigma = rng.uniform(*noise)
            v = vecs[pid] + rng.normal(0, sigma, EMBED_DIM).astype(np.float32)
            out.append(v / np.linalg.norm(v))
        return np.asarray(out, dtype=np.float32).reshape(len(faces), EMBED_DIM)

    def search(embeddings, org=None):
        results = []
        for e in np.asarray(embeddings, dtype=np.float32):
            scored = sorted(((float(e @ v), pid) for pid, v in enrolled.items()), reverse=True)
            if not scored or scored[0][0] < 0.3:
                results.append(None)
                continue
            score, pid = scored[0]
            second = scored[1][0] if len(scored) > 1 else None
            results.append({"match_found": True, "score": score, "second_score": second,
                            "payload": {"visitor_id" if visitors else "employee_id": f"p{pid}"}})
        return results

    proc.aligner = MagicMock()
    proc.aligner.align_with_landmarks.side_effect = align
    proc.embedder = MagicMock()
    proc.embedder.get_embeddings.side_effect = embed
    first_visible = {}

    def empty(e, org=None):
        return [None] * len(e)

    with patch.object(fp_module, "search_qdrant_batch_AMS", side_effect=empty if visitors else search), \
         patch.object(fp_module, "search_qdrant_batch", side_effect=search if visitors else empty), \
         patch.object(fp_module.qdrant_client, "last_error", return_value=None), \
         patch.object(fp_module, "record_visitor_alert") as rva, \
         patch.object(fp_module, "record_attendance_event") as rae, \
         patch.object(fp_module, "record_presence_event"):
        n_frames = int(seconds * fps)
        for k in range(n_frames):
            t = k / fps
            faces, bodies = [], []
            for p in people:
                if not p.visible(t):
                    continue
                f = p.face(t, rng)
                if not _inside(f):
                    continue
                first_visible.setdefault(p.pid, t)
                bodies.append((p.pid, p.body(f)))
                if not p.is_turned(t):
                    faces.append((p.pid, f))
            # Occlusion: a face more than 30% covered by a closer person's face (lower in the frame) is not seen
            seen = []
            for pid, f in faces:
                fb = _xyxy(f)
                hidden = any(_iou(fb, _xyxy(g)) > 0.3 and g[1] > f[1] for qid, g in faces if qid != pid)
                if not hidden and rng.random() >= miss_rate:
                    seen.append((pid, f))
            frame_gt["faces"] = [(pid, _xyxy(f)) for pid, f in seen]
            frame_gt["aligned"] = 0
            meta = {**frame_meta({}, f"AMS_A_01_entry_{ts0 + t}"), "camera_key": camera, "camera_id": camera,
                    "organization_id": "org-1", "direction": "CHECK_IN", "crowd_mode": crowd_mode}
            if person_boxes:
                meta["person_bboxes"] = [[int(v) for v in b] for _, b in bodies if rng.random() >= person_miss_rate]
            if visitors:
                meta["project_name"] = "VMS"
            sender = rva if visitors else rae
            calls_before = len(sender.call_args_list)
            results = proc.process_faces("img", image, [list(f) for _, f in seen], meta)
            m.frames += 1
            m.faces += len(seen)
            m.max_aligned_per_frame = max(m.max_aligned_per_frame, frame_gt["aligned"])

            for (pid, _), r in zip(seen, results):
                tid = r.get("track_id")
                if tid is not None:
                    m.track_people.setdefault(tid, set()).add(pid)
                if r.get("status") in ("recognized", "authorised"):
                    shown = r.get("aadhar" if visitors else "employee_id")
                    if shown == f"p{pid}":
                        if pid not in m.recognised:
                            m.recognised.add(pid)
                            m.first_recognised[pid] = t - first_visible[pid]
                    else:
                        m.wrong_name_frames += 1
                    if r.get("event_recorded") and shown != f"p{pid}":
                        m.wrong_events.append((pid, shown))
            for call in sender.call_args_list[calls_before:]:
                m.events.append(call.kwargs["visitor_id" if visitors else "employee_id"])

            # Named boxes of people whose face is not seen (turned away, hidden): right person?
            for item in meta.get("_live_body_results", []):
                if item.get("status") != "known":
                    continue
                if item.get("held"):
                    # A held box is the face box, moved along the person's last motion
                    candidates = [(pid, _xyxy(by_pid[pid].face(t))) for pid, _ in bodies]
                    box = item["box"]
                else:
                    candidates, box = bodies, item.get("body_box") or item["box"]
                best = max(candidates, key=lambda pb: _iou(pb[1], box), default=None)
                if best is None or _iou(best[1], box) < 0.2:
                    continue
                if item.get("person_id") == f"p{best[0]}":
                    m.body_names += 1
                else:
                    m.wrong_body_names += 1
                    m.wrong_held_names += 1 if item.get("held") else 0
                    m.wrong_body_detail.append((round(t, 2), best[0], item.get("person_id"), item.get("track_id"),
                                                bool(item.get("held"))))
        proc.flush_events(force=True)
        m.unknown_alerts = sum(c.kwargs.get('visitor_id') == 'unknown' for c in rva.call_args_list)
    m.enrolled = {p.pid for p in people if p.enrolled}
    m.by_pid = by_pid
    return m
