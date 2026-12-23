import time
from datetime import datetime, timezone
from functools import partial
import numpy as np
from services.arcface import FaceEmbedder  # type: ignore
from services.face_align import FaceAligner  # type: ignore
from services.qdrant_client import search_qdrant_batch, search_qdrant_batch_AMS  # type: ignore
from services import qdrant_client  # type: ignore
from services.db_client import record_attendance_event, record_visitor_alert, record_presence_event  # type: ignore
from services.anti_spoof import load_anti_spoof  # type: ignore
from core.event_gate import EventGate, RedisEventGate  # type: ignore
from core.snapshot import snapshot_crop, encode_snapshot, boxed_person_snapshot  # type: ignore
from core.face_quality import assess  # type: ignore
from core.face_tracker import FaceTracker, UNKNOWN, head_fit, _iou as _box_iou  # type: ignore
from core.face_budget import FaceBudget  # type: ignore
from core.recent_faces import RecentFaces  # type: ignore
from core.recent_bodies import (  # type: ignore
    RecentBodies, body_view_blocked, describe_body_colors, estimate_body_box, extract_body_signature,
)
from core.recognition_stats import RecognitionStats  # type: ignore
from core.night import is_ir, to_gray3  # type: ignore
from core.camera_learning import CameraLearner  # type: ignore
from core.entrance_monitor import EntranceMonitor  # type: ignore
from config import (  # type: ignore
    MIN_FACE_SIZE, EVENT_COOLDOWN_SECONDS, UNKNOWN_COOLDOWN_SECONDS, EVENT_MIN_HITS, EVENT_WINDOW_SECONDS,
    EVENT_GATE_REDIS_URL, ONNX_PROVIDERS, SEARCH_ALL_PEOPLE,
    MATCH_THRESHOLD, MATCH_MARGIN,
    MAX_YAW_RATIO, MIN_PITCH_RATIO, MAX_PITCH_RATIO, MIN_EYE_DISTANCE, MIN_SHARPNESS,
    TRACK_IOU_THRESHOLD, TRACK_MAX_CENTER_SHIFT, TRACK_MAX_AGE_SECONDS, TRACK_SIZE_RATIO, RECOGNIZED_SKIP_SECONDS,
    TRACK_MIN_VOTES, TRACK_MIN_AGREEMENT, TRACK_MIN_UNKNOWN_VOTES, TRACK_STRONG_VOTES, TRACK_STRONG_SCORE,
    TRACK_VERIFY_TIMEOUT_SECONDS, TRACK_HANDOVER_FACES, EVENT_FACE_MATCH_SECONDS, STATIC_TRACK_SECONDS, STATIC_MIN_SHIFT, STATIC_MIN_GROWTH,
    REID_MEMORY_SECONDS, REID_MAX_FACES_PER_PERSON, REID_MATCH_THRESHOLD, REID_MATCH_MARGIN,
    BODY_REID_ENABLED, BODY_REID_TTL_SECONDS, BODY_REID_MAX_PER_PERSON, BODY_REID_THRESHOLD, BODY_REID_MARGIN,
    SNAPSHOT_HOLD_SECONDS,
    ANTI_SPOOF_ENABLED, ANTI_SPOOF_MODEL, ANTI_SPOOF_SCALE, ANTI_SPOOF_THRESHOLD, ANTI_SPOOF_MIN_FRAMES,
    ANTI_SPOOF_MIN_EYE_DISTANCE, ANTI_SPOOF_MAX_YAW, ANTI_SPOOF_MIN_PITCH, ANTI_SPOOF_MAX_PITCH,
    ANTI_SPOOF_MIN_SHARPNESS, ANTI_SPOOF_ALERT,
    UNKNOWN_RECHECK_SECONDS, RECHECK_GROWTH, RECHECK_HOPELESS_EYE_RATIO, FUSION_ENABLED, FUSION_MIN_FACES, FUSION_MAX_FACES, FUSION_MIN_VOTES,
    TRACK_EVENT_ONCE, RECOGNITION_STATS_SECONDS, UNKNOWN_SWAP_SIMILARITY,
    CROWD_FACE_DISTANCE, CROWD_RECHECK_SECONDS, FACE_BUDGET_MS, MIN_FACES_PER_FRAME,
    NIGHT_GRAY_FACES, NIGHT_MAX_SATURATION,
    CAMERA_LEARN_ENABLED, CAMERA_LEARN_MIN_FACES, CAMERA_LEARN_COOLDOWN_SECONDS, CAMERA_LEARN_URL,
)
from utils.logger import setup_logger  # type: ignore

# A held (face lost) box follows the person's last motion for at most this long, then stays put
HOLD_MOTION_SECONDS = 1.0
# Check order under the face budget: a face never checked counts as having waited this long
NEW_FACE_WAIT_SECONDS = 1.0
# A held box is not shown where it overlaps a face seen this frame this much (IoU): in a crowd,
# the person is hidden behind that face, and their name would be drawn on someone else
HELD_BOX_HIDDEN_IOU = 0.3

logger = setup_logger("FaceProcessor")


def _to_datetime(ts):
    try:
        return datetime.fromtimestamp(ts, tz=timezone.utc).replace(tzinfo=None)
    except Exception:
        return datetime.utcnow()


def _make_event_gate():
    """Redis-backed gate when EVENT_GATE_REDIS_URL is set (needed for several replicas), else in-memory."""
    if EVENT_GATE_REDIS_URL:
        import redis  # type: ignore
        logger.info("Event gate: Redis (shared across recognizer replicas)")
        return RedisEventGate(
            redis.Redis.from_url(EVENT_GATE_REDIS_URL, socket_timeout=1, socket_connect_timeout=1),
            min_hits=EVENT_MIN_HITS, window=EVENT_WINDOW_SECONDS, cooldown=EVENT_COOLDOWN_SECONDS, logger=logger,
        )
    return EventGate(min_hits=EVENT_MIN_HITS, window=EVENT_WINDOW_SECONDS, cooldown=EVENT_COOLDOWN_SECONDS)


def _xyxy(bbox):
    """[x_center, y_center, w, h] -> (x1, y1, x2, y2) in integer frame pixels."""
    x_center, y_center, w, h = map(int, bbox)
    x1 = max(0, int(x_center - w / 2))
    y1 = max(0, int(y_center - h / 2))
    return x1, y1, int(x_center + w / 2), int(y_center + h / 2)


class FaceProcessor:
    """
    Per frame: track every face, align it, check its quality and liveness, and match
    the good ones. Who a face *is* is decided per track (core.face_tracker), not per
    frame, so results don't flicker while a person moves and one bad frame can't
    identify anyone.
    """

    def __init__(self):
        self.embedder = FaceEmbedder()
        self.aligner = FaceAligner(providers=ONNX_PROVIDERS)
        self.events = _make_event_gate()
        self.tracker = FaceTracker(TRACK_IOU_THRESHOLD, TRACK_MAX_CENTER_SHIFT, TRACK_MAX_AGE_SECONDS,
                                   max_size_ratio=TRACK_SIZE_RATIO, fusion_max=FUSION_MAX_FACES)
        self.anti_spoof = load_anti_spoof(ANTI_SPOOF_ENABLED, ANTI_SPOOF_MODEL, ANTI_SPOOF_SCALE)
        self.match_threshold = MATCH_THRESHOLD
        self.match_margin = MATCH_MARGIN
        self.quality_limits = dict(max_yaw=MAX_YAW_RATIO, min_pitch=MIN_PITCH_RATIO, max_pitch=MAX_PITCH_RATIO,
                                   min_eye_distance=MIN_EYE_DISTANCE, min_sharpness=MIN_SHARPNESS)
        self.min_votes = TRACK_MIN_VOTES
        self.min_agreement = TRACK_MIN_AGREEMENT
        self.strong_votes = TRACK_STRONG_VOTES
        self.strong_score = TRACK_STRONG_SCORE
        self.min_unknown_votes = TRACK_MIN_UNKNOWN_VOTES
        self.verify_timeout = TRACK_VERIFY_TIMEOUT_SECONDS
        self.handover_faces = TRACK_HANDOVER_FACES
        self.event_face_window = EVENT_FACE_MATCH_SECONDS
        self.static_after = STATIC_TRACK_SECONDS
        self.static_min_shift = STATIC_MIN_SHIFT
        self.static_min_growth = STATIC_MIN_GROWTH
        self.unknown_cooldown = UNKNOWN_COOLDOWN_SECONDS
        self.spoof_threshold = ANTI_SPOOF_THRESHOLD
        self.spoof_min_frames = ANTI_SPOOF_MIN_FRAMES
        self.anti_spoof_min_eye_distance = ANTI_SPOOF_MIN_EYE_DISTANCE
        self.anti_spoof_max_yaw = ANTI_SPOOF_MAX_YAW
        self.anti_spoof_min_pitch = ANTI_SPOOF_MIN_PITCH
        self.anti_spoof_max_pitch = ANTI_SPOOF_MAX_PITCH
        self.anti_spoof_min_sharpness = ANTI_SPOOF_MIN_SHARPNESS
        self.recognized_skip_seconds = RECOGNIZED_SKIP_SECONDS
        # Track-based recognition: re-check pacing, embedding fusion, one event per track
        self.unknown_recheck = UNKNOWN_RECHECK_SECONDS
        self.recheck_growth = RECHECK_GROWTH
        self.hopeless_eye_ratio = RECHECK_HOPELESS_EYE_RATIO
        self.fusion_enabled = FUSION_ENABLED
        self.fusion_min_faces = FUSION_MIN_FACES
        self.fusion_min_votes = FUSION_MIN_VOTES
        self.event_once = TRACK_EVENT_ONCE
        self.unknown_swap_similarity = UNKNOWN_SWAP_SIMILARITY
        # Crowds: shorter re-check pacing next to other faces, bounded face work per frame
        self.crowd_distance = CROWD_FACE_DISTANCE
        self.crowd_recheck = CROWD_RECHECK_SECONDS
        self.budget = FaceBudget(FACE_BUDGET_MS, MIN_FACES_PER_FRAME)
        self.stats = RecognitionStats(RECOGNITION_STATS_SECONDS, logger)
        # People confirmed in the last few minutes, to re-identify them on their next track
        self.recent = RecentFaces(REID_MEMORY_SECONDS, REID_MAX_FACES_PER_PERSON,
                                  REID_MATCH_THRESHOLD, REID_MATCH_MARGIN)
        self.recent_bodies = RecentBodies(
            BODY_REID_TTL_SECONDS if BODY_REID_ENABLED else 0,
            BODY_REID_MAX_PER_PERSON,
            BODY_REID_THRESHOLD,
            BODY_REID_MARGIN,
        )
        # IR faces turned grey before embedding; confirmed tracks taught to qdrant-api
        self.night_gray = NIGHT_GRAY_FACES
        self.night_max_saturation = NIGHT_MAX_SATURATION
        self.learner = CameraLearner(CAMERA_LEARN_ENABLED, CAMERA_LEARN_URL, CAMERA_LEARN_COOLDOWN_SECONDS)
        self.learn_min_faces = CAMERA_LEARN_MIN_FACES
        # Events wait this long for a better snapshot before they are sent (flush_events)
        self.snapshot_hold = SNAPSHOT_HOLD_SECONDS
        # Attendance from boundary crossings for cameras with an active entrance configuration
        self.entrance = EntranceMonitor()
        self.clock = time.monotonic
        self._held = []
        self._pending_evidence = []
        # Why the last frame's recognition failed (embedding / search error), None when it worked
        self.last_error = None

    def process_faces(self, image_id, image, bboxes, meta):
        """
        Returns one result per bbox, in order. Statuses: recognized (employee),
        authorised (visitor), unknown, spoof (face on a photo / screen), verifying
        (tracked, not decided yet), no_face (nothing known about it).
        A result carries "event_recorded": True when this frame produced an attendance
        event / visitor alert for that person.
        meta is the frame's camera info (core.utils.image_id_utils.frame_meta); when it has an
        organization_id, only that organization's people can match.
        """
        # Every frame, faces or not: DEBUG (at INFO it was half of all container log lines)
        logger.debug("[FACE RECOGNITION] Detected bounding boxes: %s", bboxes)
        self.last_error = None
        self.flush_events()
        results = [self._create_no_face_result() for _ in bboxes]

        project_name = meta["project_name"]
        if project_name not in ("VMS", "AMS"):
            return results

        frame_started = time.perf_counter()
        self.stats.add("frames")
        self.stats.add("faces", sum(1 for b in bboxes if b))
        boxes = [_xyxy(b) if b else None for b in bboxes]
        tracks = self.tracker.update(meta["camera_key"], meta["timestamp"], boxes)

        has_person_bboxes = "person_bboxes" in meta
        person_bboxes = meta.get("person_bboxes") or []
        pairs = self._pair_faces_to_persons(boxes, person_bboxes)  # face index -> person box index
        used_person_indices = set(pairs.values())
        paired_persons = {i: person_bboxes[j] for i, j in pairs.items()}
        crowded = self._crowded(boxes)
        if crowded:
            self.stats.add("crowded", len(crowded))
            for i in crowded:
                if tracks[i] is not None:
                    tracks[i].ever_crowded = True

        aligned_faces = []  # (index, aligned, quality)
        snapshot_offers = {}  # index -> quality score; offered once we know whom the face matched
        body_vecs = {}
        ts_now = meta["timestamp"]
        to_check = []  # faces to align and judge this frame
        for i, bbox in enumerate(bboxes):
            box, track = boxes[i], tracks[i]
            if not bbox or box is None or track is None:
                results[i] = {**self._create_no_face_result(), "not_a_face": True}
                continue
            p_box = paired_persons.get(i)
            est_box = p_box if p_box is not None else estimate_body_box(image.shape, bbox)
            if est_box is not None and (p_box is not None or not has_person_bboxes):
                track.body_box = tuple(est_box)
            if p_box is not None:
                track.person_seen = True  # the person detector found a body around this face
            if self._can_skip_recognition(track, box, ts_now, crowded=i in crowded):
                skip_id = track.identity(self.min_votes, self.min_agreement, self.strong_votes, self.strong_score)
                logger.info("[TRACK %s] Skipping face recognition for %s=%s (confirmed %.1fs ago < %.1fs)",
                            track.id, skip_id[0], skip_id[1], abs(ts_now - track.last_verified_at),
                            self._skip_window(self.recognized_skip_seconds, i in crowded))
                self.stats.add("skip_confirmed")
                continue
            recheck_skip = self._recheck_skip(track, box, ts_now, crowded=i in crowded)
            if recheck_skip is not None:
                logger.debug("[TRACK %s] Not checked again yet: %s track, last checked %.1fs ago",
                             track.id, recheck_skip, abs(ts_now - track.last_checked_at))
                self.stats.add("skip_" + recheck_skip)
                continue
            x1, y1, x2, y2 = box
            face = image[y1:y2, x1:x2]
            if face.shape[0] < MIN_FACE_SIZE or face.shape[1] < MIN_FACE_SIZE:
                # Too small to judge; its track keeps whatever it already knows
                # (Not dropped: dropping it made a new track id every frame for a distant person,
                # who then never got a box. Objects are filtered by not moving, see _is_static.)
                logger.debug("[TRACK %s] Face %sx%s below MIN_FACE_SIZE=%s",
                             track.id, face.shape[1], face.shape[0], MIN_FACE_SIZE)
                continue
            to_check.append(i)

        if not meta.get("crowd_mode"):
            to_check = self._within_budget(to_check, tracks, boxes, ts_now)
        work_started = time.perf_counter()
        for i in to_check:
            bbox, box, track, p_box = bboxes[i], boxes[i], tracks[i], paired_persons.get(i)
            align_started = time.perf_counter()
            aligned, landmarks = self.aligner.align_with_landmarks(image, box)
            self.stats.time("align", time.perf_counter() - align_started)
            self.stats.add("aligned")
            track.mark_checked(ts_now, box)
            track.last_check_hopeless = aligned is None
            if aligned is None:
                # No confident landmarks: side profile, heavy blur or a false detection.
                logger.debug("No landmarks for bbox %s in image_id=%s", bbox, image_id)
                if has_person_bboxes and p_box is None:
                    # Person detector ran and found no person at this box: discard false detection.
                    if track.frames == 1 and not track.votes and not track.liveness:
                        self.tracker.drop_track(meta["camera_key"], track)
                        tracks[i] = None
                    results[i] = {**self._create_no_face_result(), "not_a_face": True}
                    continue
                if self.recent_bodies.enabled:
                    body_vecs[i] = self._body_signature(image, i, boxes, person_bboxes, pairs)
                    if body_vecs[i] is not None:
                        track.last_body_summary = describe_body_colors(image, bbox, person_bbox=p_box)
                continue
            track.judged_faces += 1
            if is_ir(aligned, self.night_max_saturation):
                track.ir_faces += 1
                if self.night_gray:
                    aligned = to_gray3(aligned)
            quality = assess(landmarks, aligned, **self.quality_limits)
            track.last_check_hopeless = (
                quality.eye_distance < self.quality_limits["min_eye_distance"] * self.hopeless_eye_ratio)
            if quality.ok:
                snapshot_offers[i] = quality.score
            else:
                log_fn = logger.info if quality.eye_distance >= 12 else logger.debug
                log_fn("Face %s not used for matching: %s (yaw=%.2f pitch=%.2f eyes=%.0fpx sharp=%.0f)",
                       bbox, quality.reason, quality.yaw, quality.pitch, quality.eye_distance, quality.sharpness)
            aligned_faces.append((i, aligned, quality))
            if self.recent_bodies.enabled:
                body_vecs[i] = self._body_signature(image, i, boxes, person_bboxes, pairs)
                if body_vecs[i] is not None:
                    track.last_body_summary = describe_body_colors(image, bbox, person_bbox=p_box)
                    if track.frames == 1:
                        logger.info("[TRACK %s] New face=%s (%s)", track.id, bbox, track.last_body_summary)

        self._check_liveness(image, boxes, tracks, aligned_faces)
        voted = self._match(project_name, meta, tracks, [f for f in aligned_faces if f[2].ok], body_vecs=body_vecs)
        if to_check:
            self.budget.record(len(to_check), time.perf_counter() - work_started)
        self._offer_snapshots(image, bboxes, tracks, snapshot_offers, voted)
        self._match_turned_bodies(project_name, meta, tracks, aligned_faces, body_vecs)
        self._remember(meta, tracks)
        self._learn_camera_faces(meta, tracks)
        self._mark_verified(meta, tracks)
        for track in {t.id: t for t in tracks if t is not None}.values():
            if self._is_static(track) and not self._face_confirmed(track):
                self.tracker.mark_static(meta["camera_key"], track.box, ts_now)

        for i, bbox in enumerate(bboxes):
            box, track = boxes[i], tracks[i]
            if bbox and box is not None and track is not None:
                x1, y1, x2, y2 = box
                results[i] = self._track_result(project_name, track, bbox, image[y1:y2, x1:x2])
                if i in paired_persons:
                    results[i]["body_box"] = paired_persons[i]
                    result = results[i]
                    if meta.get("person_evidence") and (result.get("pending") or result.get("body_only") or
                            result.get("not_a_face") or (result.get("no_event") and result["status"] == "unknown")):
                        result.pop("not_a_face", None)
                        result["evidence"] = self._person_evidence(meta, image, track, paired_persons[i])
                        result["status"] = "unverified"
                self._note_confirmation(project_name, meta, track, results[i])

        # A camera with an active entrance configuration records attendance from crossings
        # only; its label-based events become sightings (_event_sender)
        meta["entrance_active"] = self.entrance.is_active(meta)
        try:
            self.entrance.process(meta, image, bboxes, tracks, results)
        except Exception as e:
            logger.exception(f"Entrance crossing check failed: {e}")
        self._record_events(project_name, meta, results, image, tracks)
        body_ids = self._process_unmatched_bodies(project_name, meta, image, person_bboxes, used_person_indices, tracks,
                                                  face_boxes=boxes)
        self._hold_lost_people(meta, image, tracks, body_ids, face_boxes=boxes)
        self.stats.time("frame", time.perf_counter() - frame_started)
        self.stats.maybe_log()
        return results

    def _note_confirmation(self, project_name, meta, track, result):
        """Log (once per track) when its face first shows as an identified person, and how long it took."""
        if track.confirmed_at is not None or result.get("status") not in ("recognized", "authorised"):
            return
        if result.get("body_only"):
            return
        track.confirmed_at = meta["timestamp"]
        identity = track.identity(self.min_votes, self.min_agreement, self.strong_votes, self.strong_score)
        by_fusion = track.by_fusion(self.min_votes, self.min_agreement, self.strong_votes, self.strong_score)
        took = track.confirmed_at - track.first_seen
        self.stats.confirmed(took, track.frames, by_fusion=by_fusion)
        logger.info("[TRACK %s] Confirmed %s=%s after %.2fs / %d frames (%s, single-face matches=%d, liveness=%s)",
                    track.id, identity[0] if identity else "?", identity[1] if identity else "?", took, track.frames,
                    "fused face %.3f from %d faces" % (track.fused[1], track.fused[2]) if by_fusion else "votes",
                    track.known_counts().get(identity, 0) if identity else 0,
                    None if track.liveness_mean() is None else round(track.liveness_mean(), 2))

    @staticmethod
    def _offer_snapshots(image, bboxes, tracks, offers, voted):
        """
        Good-quality views become snapshot candidates of the person (or UNKNOWN) their face
        voted for, so an event's photo always shows a face that matched that person.
        """
        for i, quality in offers.items():
            track = tracks[i]
            if track is None:
                continue
            identity = voted.get(i)
            if track.wants_snapshot(quality, identity):
                track.offer_snapshot(quality, snapshot_crop(image, bboxes[i]), identity=identity)

    @staticmethod
    def _pair_faces_to_persons(boxes, person_bboxes):
        """
        {face index: person box index}: each face (xyxy boxes, None = empty slot) to the person
        box whose head spot it fills, one to one, best fits first (core.face_tracker.head_fit).
        In a crowd the person boxes overlap and a face lies inside several of them; taking each
        face's smallest box in turn gave faces the body of the person behind or beside them.
        """
        if not person_bboxes:
            return {}
        fits = []
        for i, box in enumerate(boxes):
            if box is None:
                continue
            for j, pbox in enumerate(person_bboxes):
                if not pbox or len(pbox) != 4:
                    continue
                cost = head_fit(box, pbox)
                if cost is not None:
                    fits.append((cost, i, j))
        fits.sort()
        pairs, used = {}, set()
        for _, i, j in fits:
            if i in pairs or j in used:
                continue
            pairs[i] = j
            used.add(j)
        return pairs

    def _body_signature(self, image, i, boxes, person_bboxes, pairs):
        """
        Clothing signature of face i's person (their paired person box, else the region below the
        face), or None when someone stands in front of that body (its clothes would be partly
        theirs: remembered under this person's name, or matched to the person in front).
        """
        p_idx = pairs.get(i)
        p_box = person_bboxes[p_idx] if p_idx is not None else None
        xc, yc = (boxes[i][0] + boxes[i][2]) / 2, (boxes[i][1] + boxes[i][3]) / 2
        bbox = [xc, yc, boxes[i][2] - boxes[i][0], boxes[i][3] - boxes[i][1]]
        region = estimate_body_box(image.shape, bbox, person_bbox=p_box)
        if region is None:
            return None
        others = [b for j, b in enumerate(boxes) if j != i and b is not None]
        other_bodies = [b for j, b in enumerate(person_bboxes) if j != p_idx]
        if body_view_blocked(region, boxes[i], others, other_bodies):
            self.stats.add("body_blocked")
            return None
        return extract_body_signature(image, bbox, person_bbox=p_box)

    def _crowded(self, boxes):
        """Indices of faces (xyxy) with another face within crowd_distance face widths, centre to centre."""
        if self.crowd_distance <= 0:
            return set()
        faces = [(i, (b[0] + b[2]) / 2, (b[1] + b[3]) / 2, max(b[2] - b[0], 1.0))
                 for i, b in enumerate(boxes) if b is not None]
        crowded = set()
        for a in range(len(faces)):
            ia, ax, ay, aw = faces[a]
            for ib, bx, by, bw in faces[a + 1:]:
                if ((ax - bx) ** 2 + (ay - by) ** 2) ** 0.5 <= self.crowd_distance * max(aw, bw):
                    crowded.update((ia, ib))
        return crowded

    def _skip_window(self, seconds, crowded):
        """A skip / re-check window, shortened for a face next to other faces."""
        if crowded and self.crowd_recheck > 0:
            return min(seconds, self.crowd_recheck)
        return seconds

    def _within_budget(self, to_check, tracks, boxes, ts):
        """
        The faces to check this frame: all of them, or with a crowd in view as many as the face
        budget allows. Undecided tracks first, then re-checks of decided ones (a known person or
        stranger); within each, the one waiting longest since its last check (a new face counts
        as waiting NEW_FACE_WAIT_SECONDS), then the larger face. Faces left over keep what their
        track knows, and having waited longer, come first next frame.
        """
        limit = self.budget.limit()
        if limit is None or len(to_check) <= limit:
            return to_check

        def order(i):
            track, box = tracks[i], boxes[i]
            decided = (track.identity(self.min_votes, self.min_agreement, self.strong_votes, self.strong_score) is not None
                       or track.is_unknown(self.min_unknown_votes, self.min_votes))
            since = track.last_checked_at if track.last_checked_at is not None else track.first_seen - NEW_FACE_WAIT_SECONDS
            return (decided, since, -(box[2] - box[0]))

        chosen = sorted(to_check, key=order)[:limit]
        self.stats.add("deferred", len(to_check) - len(chosen))
        logger.debug("Face budget: checking %d of %d faces (%.0f ms per face)", len(chosen), len(to_check),
                     self.budget.cost_ms)
        return sorted(chosen)

    @staticmethod
    def _anonymous_key(track):
        return f"{track.first_seen:.6f}-{track.id}"

    def _person_evidence(self, meta, image, track, box):
        """Keep one anonymous observation per persistent track, never an attendance event."""
        track.person_frames += 1
        if not track.has_face_evidence and not track.body_moved:
            return False
        if (track.evidence_sent or track.recorded or not meta.get("camera_id")
                or track.person_frames < 2 or meta["timestamp"] - track.first_seen < 1.0):
            return False
        try:
            photo = boxed_person_snapshot(image, box)
            if not photo:
                return False
            send = partial(record_visitor_alert,
                visitor_id="unknown", event_type="person_unverified", camera_floor=meta["camera_floor"],
                ts=_to_datetime(track.first_seen), camera_id=meta["camera_id"],
                organization_id=meta["organization_id"], snapshot=photo, track_key=self._anonymous_key(track))
            # Allow a face decision and its best-photo hold to finish first.
            # Keep only the encoded crop, never the original camera frame.
            self._pending_evidence.append((self.clock() + self.snapshot_hold + 3, track, send))
            track.evidence_sent = True
            return False
        except Exception:
            logger.exception("Failed to capture person evidence for track %s", track.id)
            return False

    def _process_unmatched_bodies(self, project_name, meta, image, person_bboxes, used_indices, face_tracks,
                                  face_boxes=None):
        """Follow person-detector boxes with no face; returns the ids of the tracks they updated."""
        unmatched_idx = [idx for idx, p in enumerate(person_bboxes) if idx not in used_indices and p and len(p) == 4]
        unmatched = [person_bboxes[idx] for idx in unmatched_idx]
        if not unmatched:
            return set()
        exclude_ids = {t.id for t in face_tracks if t is not None}
        body_tracks = self.tracker.update_bodies(meta["camera_key"], meta["timestamp"], unmatched, exclude_track_ids=exclude_ids)
        faces = [b for b in (face_boxes or []) if b is not None]
        live_bodies = []
        for idx, pbox, track in zip(unmatched_idx, unmatched, body_tracks):
            if track is None:
                continue
            if meta.get("person_evidence") and not (track.has_face_evidence or track.body_moved):
                track.person_frames += 1
                continue
            body_vec = None
            if self.recent_bodies.enabled:
                others = [p for j, p in enumerate(person_bboxes) if j != idx]
                if body_view_blocked(pbox, None, faces, others):
                    self.stats.add("body_blocked")
                else:
                    body_vec = extract_body_signature(image, None, person_bbox=pbox)
            summary = describe_body_colors(image, None, person_bbox=pbox)
            if summary:
                track.last_body_summary = summary
            logger.info("[BODY TRACK %s] Person detected without face (%s)", track.id, summary or f"body_box={tuple(pbox)}")
            identity = track.identity(self.min_votes, self.min_agreement, self.strong_votes, self.strong_score)
            if identity is None and self._liveness(track) != "spoof" and body_vec is not None:
                self._vote_recent_body(project_name, meta, track, body_vec)
                identity = track.identity(self.min_votes, self.min_agreement, self.strong_votes, self.strong_score)
            px1, py1, px2, py2 = [int(v) for v in pbox]
            if identity is not None and (not meta.get("person_evidence") or self._face_confirmed(track)):
                kind, person_id = identity
                score = track.mean_score(identity)
                live_bodies.append({
                    "box": [px1, py1, px2, py2],
                    "body_box": [px1, py1, px2, py2],
                    "status": "known",
                    "person_type": kind,
                    "person_id": person_id,
                    "score": round(float(score), 3) if score is not None else None,
                    "event": False,
                    "track_id": track.id,
                })
            elif meta.get("person_evidence"):
                live_bodies.append({
                    "box": [px1, py1, px2, py2], "status": "unverified", "track_id": track.id,
                    "person_type": None, "person_id": None, "score": None,
                    "event": self._person_evidence(meta, image, track, pbox),
                })
        if live_bodies:
            meta["_live_body_results"] = live_bodies
        return {t.id for t in body_tracks if t is not None}

    def _hold_lost_people(self, meta, image, face_tracks, body_ids, face_boxes=None):
        """
        A person their face confirmed, whose face the detector lost this frame (turned 180 degrees
        away, looked down, walked behind someone), keeps their named box in the live view for as
        long as their track lives (TRACK_MAX_AGE_SECONDS), moved along their last motion. Display
        only: a held box never records an event. Without a person detector (CPU mode) this is
        the only thing that keeps them on screen while their back is to the camera.
        """
        ts = meta["timestamp"]
        seen = {t.id for t in face_tracks if t is not None} | set(body_ids or ())
        faces_now = [b for b in (face_boxes or []) if b is not None]
        frame_h, frame_w = image.shape[:2]
        held = []
        for track in self.tracker.tracks(meta["camera_key"]):
            if track.id in seen or track.box is None or not ts > track.last_seen:
                continue
            if ts - track.last_seen > self.tracker.max_age:
                continue
            if not self._face_confirmed(track) or self._liveness(track) != "live":
                continue
            identity = track.identity(self.min_votes, self.min_agreement, self.strong_votes, self.strong_score)
            x1, y1, x2, y2 = track.box
            if track.velocity is not None:
                dt = min(ts - track.last_seen, HOLD_MOTION_SECONDS)
                x1, y1, x2, y2 = (x1 + track.velocity[0] * dt, y1 + track.velocity[1] * dt,
                                  x2 + track.velocity[0] * dt, y2 + track.velocity[1] * dt)
            w, h = x2 - x1, y2 - y1
            inside = max(0.0, min(x2, frame_w) - max(x1, 0.0)) * max(0.0, min(y2, frame_h) - max(y1, 0.0))
            if inside < 0.5 * max(w * h, 1.0):
                continue  # walked out of the frame: a box pinned to the border would sit on the next people
            x1, y1 = min(max(0.0, x1), frame_w - w), min(max(0.0, y1), frame_h - h)
            x2, y2 = x1 + w, y1 + h
            if any(_box_iou((x1, y1, x2, y2), face) >= HELD_BOX_HIDDEN_IOU for face in faces_now):
                continue  # another face is seen there: this person is behind them (crowd)
            item = {
                "box": [int(x1), int(y1), int(x2), int(y2)],
                "status": "known",
                "person_type": identity[0],
                "person_id": identity[1],
                "score": None,
                "event": False,
                "track_id": track.id,
                "held": True,
            }
            body_box = estimate_body_box(image.shape, [(x1 + x2) / 2, (y1 + y2) / 2, w, h])
            if body_box is not None:
                item["body_box"] = [int(v) for v in body_box]
            score = track.mean_score(identity)
            if score is not None:
                item["score"] = round(float(score), 3)
            held.append(item)
        if held:
            meta["_live_body_results"] = meta.get("_live_body_results", []) + held

    # ── evidence ─────────────────────────────────────────────────────────────

    def _can_skip_recognition(self, track, box, ts, crowded=False):
        """
        Skip redundant SCRFD/ArcFace/Qdrant work on a track already confirmed & live
        within recognized_skip_seconds (crowd_recheck next to other faces), unless the face grew
        notably closer during snapshot_hold.
        Requires at least 2 agreeing votes (and event_gate min_hits) before caching.
        """
        if self.recognized_skip_seconds <= 0 or track.last_verified_at is None:
            return False
        if not track.linked_by_overlap:
            return False  # joined by proximity / body box: may be someone else, check the face
        if abs(ts - track.last_verified_at) >= self._skip_window(self.recognized_skip_seconds, crowded):
            return False
        identity = track.identity(self.min_votes, self.min_agreement, self.strong_votes, self.strong_score)
        if identity is None or identity != self._face_identity(track):
            return False  # a clothing-only match keeps being checked against the face
        if track.known_counts().get(identity, 0) < max(2, getattr(self.events, "min_hits", 1)):
            return False
        if self._liveness(track) != "live":
            return False
        box_area = max(1.0, float((box[2] - box[0]) * (box[3] - box[1])))
        if self.snapshot_hold > 0 and abs(ts - track.first_seen) <= self.snapshot_hold and box_area > track._verified_box_area * 1.15:
            return False
        return True

    def _recheck_skip(self, track, box, ts, crowded=False):
        """
        'unknown' or 'unjudgeable' when this face needn't be aligned and embedded again yet,
        else None. A decided stranger ('unknown'), or a face that has stayed too small / turned
        to judge since it appeared ('unjudgeable'), can only change its track's result when the
        view changes: it is checked every unknown_recheck seconds (crowd_recheck next to other
        faces, where someone else steps into the box more easily), or at once when the face got
        recheck_growth times wider (came closer). Never while liveness is being decided, nor
        for a box that didn't overlap its track's last one (someone else may have stepped in).
        """
        if self.unknown_recheck <= 0 or track.last_checked_at is None or not track.linked_by_overlap:
            return None
        if abs(ts - track.last_checked_at) >= self._skip_window(self.unknown_recheck, crowded):
            return None
        width = max(float(box[2] - box[0]), 1.0)
        if self.recheck_growth > 0 and width >= track.last_checked_width * self.recheck_growth:
            return None
        if track.identity(self.min_votes, self.min_agreement, self.strong_votes, self.strong_score) is not None:
            return None
        if track.liveness and self._liveness(track) != "live":
            return None  # liveness still pending (or spoof): keep collecting evidence
        if track.is_unknown(self.min_unknown_votes, self.min_votes):
            return "unknown"
        if (not track.votes and not track.liveness and track.last_check_hopeless
                and self._timed_out(track, track.first_seen)):
            # Only a face that can't pass without coming closer (growth re-checks it at once). A
            # borderline face (eyes just under MIN_EYE_DISTANCE, sharpness just under the limit)
            # is checked every frame: now and then one frame is good enough.
            return "unjudgeable"
        return None

    def _mark_verified(self, meta, tracks):
        ts = meta["timestamp"]
        required_hits = max(2, getattr(self.events, "min_hits", 1))
        for track in tracks:
            if track is None:
                continue
            identity = self._face_identity(track)
            if identity is None:
                continue
            if not track.face_matched_recently(identity, ts, 0):
                continue  # only a face that matched them in this frame re-arms the skip window
            if track.known_counts().get(identity, 0) < required_hits:
                continue
            if self._liveness(track) != "live":
                continue
            if track.last_verified_at is None or abs(ts - track.last_verified_at) >= self.recognized_skip_seconds:
                track.last_verified_at = ts
                track._verified_box_area = max(1.0, float((track.box[2] - track.box[0]) * (track.box[3] - track.box[1])))

    def _check_liveness(self, image, boxes, tracks, aligned_faces):
        """Anti-spoof score only for clear, near-frontal faces (turned/blurry faces trigger false spoofs)."""
        if self.anti_spoof is None or not aligned_faces:
            return
        eligible = []
        for i, aligned, quality in aligned_faces:
            if not quality.ok or quality.eye_distance < self.anti_spoof_min_eye_distance:
                continue
            if not (abs(quality.yaw) <= self.anti_spoof_max_yaw
                    and self.anti_spoof_min_pitch <= quality.pitch <= self.anti_spoof_max_pitch
                    and quality.sharpness >= self.anti_spoof_min_sharpness):
                continue
            track = tracks[i]
            if track is not None:
                # Never downgrade an already-confirmed live person to spoof if they turn away later.
                confirmed = track.identity(self.min_votes, self.min_agreement, self.strong_votes, self.strong_score)
                if confirmed is not None and self._liveness(track) == "live":
                    continue
            eligible.append((i, aligned, quality))
        if not eligible:
            return
        started = time.perf_counter()
        scores = self.anti_spoof.real_scores(image, [boxes[i] for i, _, _ in eligible])
        self.stats.time("liveness", time.perf_counter() - started)
        if scores is None:
            self.last_error = "liveness check failed"
            return
        for (i, _, _), score in zip(eligible, scores):
            track = tracks[i]
            if track is not None:
                if track.first_verify_at is None:
                    track.first_verify_at = track.last_seen
                track.add_liveness(score)

    def _match(self, project_name, meta, tracks, good_faces, body_vecs=None):
        """Embed and look up the good-quality faces; each adds at most one vote to its track.
        Returns {face index: identity (or UNKNOWN) it voted for}."""
        if not good_faces:
            return {}
        body_vecs = body_vecs or {}
        started = time.perf_counter()
        embeddings = self.embedder.get_embeddings([aligned for _, aligned, _ in good_faces])
        self.stats.time("embed", time.perf_counter() - started)
        self.stats.add("embedded", len(good_faces))
        if embeddings is None:
            logger.warning("Embedding failed; skipping %d face(s)", len(good_faces))
            self.last_error = "face embedding failed"
            return {}

        # Fused embeddings of undecided tracks ride along in the same search request
        fused_tracks, fused_vecs, similarity = self._fusion_queries(tracks, good_faces, embeddings)
        queries = embeddings
        if fused_vecs:
            queries = np.vstack([np.asarray(embeddings, dtype=np.float32), np.stack(fused_vecs)])

        started = time.perf_counter()
        if SEARCH_ALL_PEOPLE:
            people, search_failed = self._search_everyone(queries, meta["organization_id"])
        else:
            search = search_qdrant_batch if project_name == "VMS" else search_qdrant_batch_AMS
            matches = search(queries, meta["organization_id"])
            error = qdrant_client.last_error()
            self.last_error = error if isinstance(error, str) else None
            search_failed = self.last_error is not None
            kind = "visitor" if project_name == "VMS" else "employee"
            people = [(kind if m else None, m) for m in matches]
        self.stats.time("search", time.perf_counter() - started)
        self.stats.add("searched", len(queries))
        fused_people = people[len(good_faces):]
        people = people[:len(good_faces)]

        voted = {}
        for (i, _, quality), (kind, match), embedding in zip(good_faces, people, embeddings):
            if tracks[i] is None:  # only faces that were given a track reach this point
                continue
            weak_person = None
            outcome = None  # (identity, score, anchored) once this face counts for someone
            if match:
                payload = match["payload"]
                person_id = payload.get("person_id") or payload.get("employee_id" if kind == "employee" else "visitor_id")
                if not person_id:
                    continue
                if payload.get("person_type") in ("employee", "visitor"):
                    kind = payload["person_type"]
                score = float(match["score"])
                second = match.get("second_score")
                if score >= self.match_threshold:
                    if self.match_margin > 0 and second is not None and score - float(second) < self.match_margin:
                        # Two people score almost the same: this face can't tell them apart
                        logger.info("[%s] Ambiguous match %s=%s score=%.3f, other person %.3f: not counted",
                                    project_name, kind, person_id, score, float(second))
                        continue
                    logger.info("[%s] Match %s=%s score=%.3f (track %s)", project_name, kind, person_id, score, tracks[i].id)
                    outcome = ((kind, person_id), score, True)
                else:
                    logger.info("[%s] Weak match %s=%s score=%.3f < %.2f: counted as no match",
                                project_name, kind, person_id, score, self.match_threshold)
                    weak_person = (kind, person_id)
            if outcome is None:
                # No confident match among the enrolled photos: maybe someone identified minutes ago
                found = self._recent_match(project_name, meta, embedding)
                if found is not None:
                    outcome = (found[0], found[1], False)
                elif weak_person is not None or not search_failed:
                    outcome = (UNKNOWN, None, False)
                else:
                    continue  # a lookup failed, so "no match" may be wrong: never count it as unknown

            identity, score, anchored = outcome
            self._check_face_swap(project_name, meta, tracks, i, similarity.get(i), embedding, quality, identity)
            track = self._check_handover(project_name, meta, tracks, i, identity, weak_person)
            if track.first_verify_at is None:
                track.first_verify_at = meta["timestamp"]
            track.vote(identity, score)
            voted[i] = identity
            if identity != UNKNOWN:
                track.note_face_match(identity, score, meta["timestamp"])
            if anchored:
                track.anchored.append((identity, embedding.copy()))
                if body_vecs.get(i) is not None:
                    track.anchored_bodies.append((identity, body_vecs[i]))
        self._apply_fused(project_name, meta, fused_tracks, fused_people, search_failed)
        return voted

    def _check_face_swap(self, project_name, meta, tracks, i, similarity, embedding, quality, identity=None):
        """
        A clear face on a track not confirmed as anyone (a stranger's, or one still being verified)
        that hardly resembles the track's earlier faces is someone else who stepped into the spot:
        the track follows the box, not the person, and in a crowd two people's boxes swap easily.
        The face gets a new track (tracks updated), so the two people's matches don't mix and a
        stranger is reported with their own photo. A confirmed person's track: _check_handover.
        A face that matched the person the track's earlier faces matched (`identity`, this face's
        result) is a poor view of them, never someone else.
        """
        track = tracks[i]
        if self.unknown_swap_similarity <= 0 or similarity is None or similarity >= self.unknown_swap_similarity:
            return
        if track.identity(self.min_votes, self.min_agreement, self.strong_votes, self.strong_score) is not None:
            return  # a confirmed person's track: _check_handover decides
        if identity not in (None, UNKNOWN) and track.known_counts(face_only=True).get(identity):
            return
        new = self.tracker.hand_over(meta["camera_key"], track, meta["timestamp"])
        new.add_fusion_face(np.asarray(embedding, dtype=np.float32).copy(), quality.score)
        self.stats.add("stranger_swaps")
        logger.info("[TRACK %s] Face no longer resembles this track's earlier faces (similarity %.2f < %.2f): "
                    "someone else, new track %s", track.id, similarity, self.unknown_swap_similarity, new.id)
        for j, t in enumerate(tracks):
            if t is track:
                tracks[j] = new

    def _fusion_queries(self, tracks, good_faces, embeddings):
        """
        Keep this frame's good faces on their tracks. Returns ([track], [fused embedding], {face
        index: similarity}): the fused embeddings of the undecided tracks that got a new face and
        have at least fusion_min_faces of them, and how much each face resembles its track's
        earlier faces (cosine to their weighted mean; for _check_face_swap).
        """
        updated = {}
        similarity = {}
        for (i, _, quality), embedding in zip(good_faces, embeddings):
            track = tracks[i]
            if track is None:
                continue
            e = np.asarray(embedding, dtype=np.float32).copy()
            earlier = track.fused_embedding(2)
            norm = float(np.linalg.norm(e))
            if earlier is not None and norm > 1e-9:
                similarity[i] = float(earlier @ e) / norm
            track.add_fusion_face(e, quality.score)
            updated[track.id] = track
        if not self.fusion_enabled:
            return [], [], similarity
        out_tracks, out_vecs = [], []
        for track in updated.values():
            if track.identity(self.min_votes, self.min_agreement, self.strong_votes, self.strong_score) is not None:
                continue  # already decided: a fused lookup can't add anything
            vec = track.fused_embedding(self.fusion_min_faces)
            if vec is not None:
                out_tracks.append(track)
                out_vecs.append(vec)
        return out_tracks, out_vecs, similarity

    def _apply_fused(self, project_name, meta, fused_tracks, fused_people, search_failed):
        """
        Store each fused lookup's result on its track (Track.fused). The same MATCH_THRESHOLD
        and MATCH_MARGIN as single faces apply; whether it confirms the person is Track.identity's
        decision (it also needs single-face support or a strong score).
        """
        for track, (kind, match) in zip(fused_tracks, fused_people):
            self.stats.add("fused")
            faces = len(track.fusion)
            if not match:
                if not search_failed:
                    track.fused = None
                logger.debug("[%s] Fused face of track %s (%d faces): no match", project_name, track.id, faces)
                continue
            payload = match.get("payload") or {}
            person_id = payload.get("person_id") or payload.get("employee_id" if kind == "employee" else "visitor_id")
            if not person_id:
                continue
            if payload.get("person_type") in ("employee", "visitor"):
                kind = payload["person_type"]
            score = float(match["score"])
            second = match.get("second_score")
            if score < self.match_threshold or (
                    self.match_margin > 0 and second is not None and score - float(second) < self.match_margin):
                track.fused = None
                logger.info("[%s] Fused face of track %s (%d faces) not counted: %s=%s score=%.3f, other person %s",
                            project_name, track.id, faces, kind, person_id, score,
                            "n/a" if second is None else "%.3f" % float(second))
                continue
            identity = (kind, person_id)
            track.fused = (identity, score, faces, self.fusion_min_votes)
            self.stats.add("fused_hits")
            decided = track.identity(self.min_votes, self.min_agreement, self.strong_votes, self.strong_score)
            if decided == identity:
                track.note_face_match(identity, score, meta["timestamp"])
            logger.info("[%s] Fused match %s=%s score=%.3f from %d faces (track %s, single-face matches=%d)%s",
                        project_name, kind, person_id, score, faces, track.id, track.known_counts().get(identity, 0),
                        ": confirmed" if decided == identity else "")

    def _check_handover(self, project_name, meta, tracks, i, identity, weak_person):
        """
        The track of face i, after weighing this face's result against the person the track is
        confirmed as. A face that matched them clears earlier doubts; a weak match to them
        (a poor view of the same person) changes nothing; a face that matched nobody or
        someone else is a contradiction, and handover_faces of them in a row mean someone
        else stepped into the spot: the face gets a new, unnamed track (tracks updated).
        """
        track = tracks[i]
        confirmed = track.identity(self.min_votes, self.min_agreement, self.strong_votes, self.strong_score)
        if confirmed is None or self.handover_faces <= 0:
            return track
        if identity == confirmed:
            track.contradictions = 0
            return track
        if identity == UNKNOWN and weak_person == confirmed:
            return track
        track.contradictions += 1
        track.ever_contradicted = True
        track.last_face_match = None  # the carried name no longer records events
        track.last_verified_at = None  # and every face is checked again, no skipping
        if track.contradictions < self.handover_faces:
            return track
        new = self.tracker.hand_over(meta["camera_key"], track, meta["timestamp"])
        logger.info("[TRACK %s] Face no longer matches %s=%s (%d clear faces: %s): someone else, new track %s",
                    track.id, confirmed[0], confirmed[1], track.contradictions,
                    "nobody" if identity == UNKNOWN else "%s=%s" % identity, new.id)
        for j, t in enumerate(tracks):
            if t is track:
                tracks[j] = new
        return new

    def _recent_match(self, project_name, meta, embedding):
        """((kind, id), similarity) of a recently confirmed person this face matches (core.recent_faces), or None."""
        kinds = None if SEARCH_ALL_PEOPLE else {"visitor" if project_name == "VMS" else "employee"}
        found = self.recent.match(meta["organization_id"], embedding, meta["timestamp"], kinds=kinds)
        if found is not None:
            logger.info("[%s] Re-identified %s=%s from a recent sighting, similarity=%.3f",
                        project_name, found[0][0], found[0][1], found[1])
        return found

    def _vote_recent_body(self, project_name, meta, track, body_vec):
        """
        Fallback vote from short-term body appearance when face matching failed. Never on a
        track whose clear face already matched nobody (a stranger in the same shirt stays
        unknown when they turn away), nor on an object that has not moved (a green plant is
        not the employee in the green shirt).
        """
        if body_vec is None or not self.recent_bodies.enabled:
            return False
        if track.has_unknown_face() or self._is_static(track):
            return False
        if track.box is not None and not track.person_seen and not self._moved(track):
            return False  # not yet shown to be a person: a still box may be a plant
        kinds = None if SEARCH_ALL_PEOPLE else {"visitor" if project_name == "VMS" else "employee"}
        found = self.recent_bodies.match(meta["organization_id"], body_vec, meta["timestamp"], kinds=kinds)
        if found is None:
            return False
        (kind, person_id), similarity = found
        logger.info("[%s] Re-identified %s=%s by body continuity, similarity=%.3f (track %s, %s)",
                    project_name, kind, person_id, similarity, track.id, track.last_body_summary or "body=n/a")
        track.vote((kind, person_id), similarity, from_face=False)
        return True

    def _match_turned_bodies(self, project_name, meta, tracks, aligned_faces, body_vecs):
        """
        For faces that failed quality or had no landmarks (e.g. side profile/blurred) on an
        undecided track, check short-term body appearance so recently confirmed people stay identified.
        """
        if not self.recent_bodies.enabled or not body_vecs:
            return
        good_indices = {i for i, _, quality in aligned_faces if quality.ok}
        for i, body_vec in body_vecs.items():
            if i in good_indices:
                continue
            track = tracks[i]
            if track is None or self._liveness(track) == "spoof":
                continue
            if track.identity(self.min_votes, self.min_agreement, self.strong_votes, self.strong_score) is not None:
                continue
            self._vote_recent_body(project_name, meta, track, body_vec)

    def _remember(self, meta, tracks):
        """
        Faces of a track confirmed (and live) as a person, that matched that person's
        enrolled photo on their own, go into the short-term memory used by _recent_match.
        """
        if not self.recent.enabled and not self.recent_bodies.enabled:
            return
        done = set()
        for track in tracks:
            if track is None or track.id in done or (not track.anchored and not track.anchored_bodies):
                continue
            done.add(track.id)
            identity = track.identity(self.min_votes, self.min_agreement, self.strong_votes, self.strong_score)
            if identity is None or self._liveness(track) != "live":
                continue  # not decided yet: the faces wait on the track
            if self.recent.enabled:
                for embedding in track.take_anchored(identity):
                    self.recent.add(meta["organization_id"], identity, embedding, meta["timestamp"])
            if self.recent_bodies.enabled:
                saved_bodies = track.take_anchored_bodies(identity)
                for body_vec in saved_bodies:
                    self.recent_bodies.add(meta["organization_id"], identity, body_vec, meta["timestamp"])
                if saved_bodies:
                    logger.info("[REMEMBER] %s=%s face + body saved (track %s, %s)",
                                identity[0], identity[1], track.id, track.last_body_summary or "body=n/a")

    def _learn_camera_faces(self, meta, tracks):
        """
        Offer the average face of each track that is clearly one person to qdrant-api as an
        extra vector of theirs for this camera (core/camera_learning.py), once per track: confirmed
        by its own faces and live, never next to another face (boxes swap there), no face on it
        matched anyone else nor (once confirmed) nobody, and at least learn_min_faces good faces.
        """
        if not self.learner.enabled:
            return
        for track in {t.id: t for t in tracks if t is not None}.values():
            if track.camera_learned or track.ever_crowded or track.ever_contradicted:
                continue
            identity = self._face_identity(track)
            if identity is None or self._liveness(track) != "live":
                continue
            if set(track.known_counts(face_only=True)) - {identity}:
                continue  # a face on this track matched someone else: maybe two people's faces
            vector = track.fused_embedding(self.learn_min_faces)
            if vector is None:
                continue  # wait for more faces
            track.camera_learned = True
            lighting = "night" if track.judged_faces and track.ir_faces * 2 > track.judged_faces else "day"
            if self.learner.offer(meta.get("organization_id"), meta.get("camera_id"), identity, vector, lighting):
                logger.info("[TRACK %s] Offered %d faces of %s=%s to camera learning (%s)",
                            track.id, len(track.fusion), identity[0], identity[1], lighting)

    def _search_everyone(self, embeddings, organization_id):
        """
        Look every face up among the organization's employees and visitors (one
        batch request each). Returns ([(kind, match)], search_failed) aligned with
        embeddings, kind 'employee' | 'visitor' | None; the better score wins when
        someone matches both.
        """
        employees = search_qdrant_batch_AMS(embeddings, organization_id)
        employee_error = qdrant_client.last_error()
        visitors = search_qdrant_batch(embeddings, organization_id)
        visitor_error = qdrant_client.last_error()
        error = employee_error if isinstance(employee_error, str) else visitor_error
        self.last_error = error if isinstance(error, str) else None

        people = []
        for employee, visitor in zip(employees, visitors):
            if employee and (not visitor or employee["score"] >= visitor["score"]):
                if visitor:
                    second = employee.get("second_score")
                    cross = float(visitor["score"])
                    employee = {**employee, "second_score": cross if second is None else max(float(second), cross)}
                people.append(("employee", employee))
            elif visitor:
                if employee:
                    second = visitor.get("second_score")
                    cross = float(employee["score"])
                    visitor = {**visitor, "second_score": cross if second is None else max(float(second), cross)}
                people.append(("visitor", visitor))
            else:
                people.append((None, None))
        return people, self.last_error is not None

    # ── per-face results, from the track's decision ──────────────────────────

    def _liveness(self, track):
        if self.anti_spoof is None:
            return "live"
        return track.liveness_state(self.spoof_threshold, self.spoof_min_frames)

    def _is_static(self, track):
        """
        A face box that never moved: a plant, statue or poster, not a person. A face that
        anti-spoofing scored as live is a person standing still, never an object.
        """
        if self.static_after <= 0 or self._live_checked(track):
            return False
        return track.is_static(self.static_min_shift, self.static_min_growth, self.static_after)

    def _live_checked(self, track):
        """Anti-spoofing looked at this face and found it live (not just "not checked yet")."""
        mean = track.liveness_mean()
        return self.anti_spoof is not None and mean is not None and mean >= self.spoof_threshold

    def _moved(self, track):
        return self.static_after <= 0 or track.moved(self.static_min_shift, self.static_min_growth)

    def _face_identity(self, track):
        """The person the track's own faces confirm, clothing matches left out (Track.identity), or None."""
        return track.identity(self.min_votes, self.min_agreement, self.strong_votes, self.strong_score, face_only=True)

    def _face_confirmed(self, track):
        """The track's person is confirmed by their own face, not (partly) by their clothes."""
        return self._face_identity(track) is not None

    def _timed_out(self, track, since):
        return self.verify_timeout > 0 and abs(track.last_seen - since) >= self.verify_timeout

    def _track_result(self, project_name, track, bbox, face):
        liveness = self._liveness(track)
        verify_since = getattr(track, "first_verify_at", None)
        if verify_since is None:
            verify_since = track.first_seen
        # Liveness started but can't finish: the face turned or shrank before enough clear
        # frames. Decide instead of showing "verifying" for as long as the person stays.
        liveness_unfinished = False
        if liveness == "pending" and track.liveness:
            stalled_liveness = (
                abs(track.last_seen - verify_since) >= 1.2
                or (track.frames - len(track.liveness)) >= 3
            )
            if stalled_liveness:
                mean_live = track.liveness_mean()
                if mean_live is not None and mean_live >= self.spoof_threshold:
                    liveness = "live"
                elif len(track.liveness) == 1 and track.is_unknown(self.min_unknown_votes, self.min_votes):
                    liveness = "live"
                elif self._timed_out(track, verify_since):
                    liveness_unfinished = True

        base = {"bbox": bbox, "face_npy": face, "track_id": track.id, "liveness": track.liveness_mean(),
                "aadhar": None, "visitor": None}
        not_a_face = {**self._create_no_face_result(), "not_a_face": True}

        if liveness == "spoof":
            return {**base, "status": "spoof"}

        static = self._is_static(track)
        identity = track.identity(self.min_votes, self.min_agreement, self.strong_votes, self.strong_score)
        if identity is not None:
            by_face = identity == self._face_identity(track)
            if static and not by_face:
                return not_a_face  # an object that resembles someone's clothes
            if liveness == "pending" and track.liveness:
                if liveness_unfinished:
                    # Matched, but never proven to be a live face: show it as unknown, log nothing
                    return {**base, "status": "unknown", "no_event": True}
                return {**base, "status": "verifying"}
            kind, person_id = identity
            # This face's own score, not the track's average (which outlives the face)
            score = track.display_score(identity) if by_face else track.mean_score(identity)
            if kind == "employee":
                result = {**base, "status": "recognized", "employee_id": person_id, "score": score}
                del result["aadhar"], result["visitor"]
            else:
                result = {**base, "status": "authorised", "aadhar": person_id, "score": score}
            if not by_face:
                # Identified only by clothing: keep the name on screen, but clothing alone never
                # records attendance or opens an access event
                result["body_only"] = True
                result["no_event"] = True
            elif not track.face_matched_recently(identity, track.last_seen, self.event_face_window):
                # The track carries the name, but no face has matched them lately: it may be
                # someone else in their spot. Shown, never recorded.
                result["no_event"] = True
            return result

        if static:
            return not_a_face
        # Until it has moved, a new box may still be an object: it shows as "verifying" (no
        # event) and is either followed as a person or dropped as static within seconds. A face
        # that anti-spoofing has fully checked as live counts as a person even if they stand still.
        moved = self._moved(track) or self.anti_spoof is None or self._live_checked(track)

        if track.is_unknown(self.min_unknown_votes, self.min_votes):
            if project_name == "AMS" and not SEARCH_ALL_PEOPLE:
                return self._create_no_face_result()  # old behaviour: strangers at AMS cameras ignored
            if (liveness == "pending" and track.liveness and not liveness_unfinished) or not moved:
                return {**base, "status": "verifying"}
            return {**base, "status": "unknown"}

        if track.votes or track.liveness:
            if self._timed_out(track, verify_since) and moved:
                if project_name == "AMS" and not SEARCH_ALL_PEOPLE:
                    return self._create_no_face_result()
                return {**base, "status": "unknown"}
            return {**base, "status": "verifying"}

        # Nothing judged yet: the face is too small, blurred or turned to match. A moving face is
        # a person: show them ("verifying", then "unknown" once it is clear the face never got
        # good enough), but never raise an alert for a face that was never actually checked.
        if self._moved(track) and self._timed_out(track, track.first_seen):
            return {**base, "status": "unknown", "no_event": True}
        return {**self._create_no_face_result(), "track_id": track.id, "pending": True}

    # ── events ───────────────────────────────────────────────────────────────

    @staticmethod
    def _identity(project_name, result):
        """(kind, id) of this result for event purposes, or None if it creates no event."""
        if result.get("no_event"):
            return None
        status = result["status"]
        if status == "recognized" and result.get("employee_id"):
            return ("employee", result["employee_id"])
        if status == "authorised" and result.get("aadhar"):
            return ("visitor", result["aadhar"])
        if status == "unknown":
            return ("unknown", "unknown")
        if status == "spoof":
            return ("spoof", "spoof")
        return None

    def _record_events(self, project_name, meta, results, image, tracks=None):
        """
        Feed decided identities to the event gate. Distinct anonymous tracks must
        neither confirm one another nor suppress one another during cooldown.
        and record the events it lets through (sent after SNAPSHOT_HOLD_SECONDS, see _hold).
        """
        tracks = tracks or [None] * len(results)
        camera_key = meta["camera_key"]
        by_identity = {}
        for idx, result in enumerate(results):
            identity = self._identity(project_name, result)
            if identity is not None:
                if identity[0] in ("unknown", "spoof") and tracks[idx] is not None:
                    identity = (identity[0], self._anonymous_key(tracks[idx]))
                by_identity.setdefault(identity, []).append(idx)

        for (kind, identity), indices in by_identity.items():
            if kind == "spoof" and not ANTI_SPOOF_ALERT:
                continue
            unknown_like = kind in ("unknown", "spoof")
            key = (kind, identity, camera_key)
            visit = None
            if self.event_once and not unknown_like and self.events.cooldown > 0:
                key = (kind, identity, meta.get("organization_id"), camera_key)
                visit = (key, meta["timestamp"])
                if self.events.present(*visit):
                    for i in indices:
                        if tracks[i] is not None:
                            tracks[i].evidence_sent = True
                            tracks[i].visit_confirmed = True
                    self._count_blocked_repeat(meta, tracks, indices, (kind, identity), False)
                    continue
            if self.event_once:
                # A track that already recorded this identity never records it again: the repeat
                # would carry the same arrival time (track.first_seen) and say nothing new.
                fresh = [i for i in indices if tracks[i] is None or (kind, identity) not in tracks[i].recorded]
                if not fresh:
                    self._count_blocked_repeat(meta, tracks, indices, (kind, identity), unknown_like)
                    continue
                indices = fresh
            if unknown_like:
                first_seen = self.events.observe(key, meta["timestamp"], cooldown=self.unknown_cooldown)
            else:
                first_seen = self.events.observe(key, meta["timestamp"])
            if first_seen is None:
                continue
            best = max(indices, key=lambda i: results[i].get("score") or 0.0)
            track = tracks[best]
            if track is not None:
                first_seen = min(first_seen, track.first_seen)  # when the person actually arrived
            send = self._event_sender(project_name, meta, kind, identity, _to_datetime(first_seen),
                                      results[best], track)
            if send is None:
                continue
            results[best]["event_recorded"] = True
            self.stats.add("events")
            if track is not None:
                track.recorded[(kind, identity)] = meta["timestamp"]
            logger.info("[EVENT] %s=%s on camera %s (track %s, arrived %.2fs before)", kind, identity, camera_key,
                        None if track is None else track.id, meta["timestamp"] - first_seen)
            self._hold(send, image, results[best], track,
                       UNKNOWN if kind == "unknown" else (None if kind == "spoof" else (kind, identity)),
                       record_key=(kind, identity), visit=visit)

    def _count_blocked_repeat(self, meta, tracks, indices, key, unknown_like):
        """
        Count a repeat event the old behaviour would have recorded (one per cooldown), for the stats.
        """
        cooldown = self.unknown_cooldown if unknown_like else float(getattr(self.events, "cooldown", 0.0))
        for i in indices:
            track = tracks[i]
            last = track.recorded.get(key) if track is not None else None
            if last is not None and meta["timestamp"] - last >= cooldown:
                track.recorded[key] = meta["timestamp"]
                self.stats.add("dup_blocked")
                logger.info("[EVENT] Repeat of %s=%s by track %s not recorded (already recorded for this track)",
                            key[0], key[1], track.id)

    @staticmethod
    def _event_sender(project_name, meta, kind, identity, event_time, result, track):
        """
        The call that records this event, waiting only for its snapshot
        (send(snapshot=...)), or None when the event is not recorded at all.
        """
        scope = dict(ts=event_time, camera_id=meta["camera_id"], organization_id=meta["organization_id"])
        if kind == "employee":
            if meta.get("entrance_active"):
                # The camera's attendance comes from boundary crossings (core/entrance_monitor.py):
                # seeing someone in front of it is only a sighting, whatever its label says
                return partial(record_presence_event, person_type="employee", person_id=identity,
                               confidence=float(result["score"]), bbox=result["bbox"], **scope)
            # Only attendance (AMS) cameras record attendance; a visitor camera's
            # direction is about visitors, so employees there are just logged.
            if project_name == "AMS" and meta["direction"] in ("CHECK_IN", "CHECK_OUT"):
                return partial(record_attendance_event, employee_id=identity, event_type=meta["direction"],
                               confidence=float(result["score"]), bbox=result["bbox"], **scope)
            if SEARCH_ALL_PEOPLE:
                # e.g. a floor / CCTV camera: no attendance, but the floor log shows them
                return partial(record_presence_event, person_type="employee", person_id=identity,
                               confidence=float(result["score"]), bbox=result["bbox"], **scope)
            return None  # old behaviour: recognize, record nothing

        alert = partial(record_visitor_alert, camera_floor=meta["camera_floor"], **scope)
        if kind == "spoof":
            counts = track.known_counts() if track is not None else None
            looks_like = counts.most_common(1)[0][0] if counts else None
            logger.warning("[SPOOF] Face on a photo/screen at camera %s (liveness %.2f, resembles %s)",
                           meta["camera_key"], result.get("liveness") or 0.0, looks_like)
            return partial(alert, visitor_id="unknown", event_type="spoof", track_key=identity)
        if kind == "unknown":
            # The snapshot is the alert's preview in the web app
            return partial(alert, visitor_id="unknown", event_type="unauthorized", track_key=identity)
        return partial(alert, visitor_id=identity, event_type="authorised")

    # ── held events: wait a moment for a better snapshot ─────────────────────

    def _hold(self, send, image, result, track, identity=None, record_key=None, visit=None):
        """
        Send the event after snapshot_hold seconds, with the best view its track has by
        then of `identity` (a face that matched them; any view for a spoof): people are
        confirmed while still far away, and come closer meanwhile.
        """
        fallback = None
        if self._snapshot(track, identity) is None:
            # No good-quality view yet: this frame's, unless the track gets one in time
            try:
                crop = snapshot_crop(image, result["bbox"])
                fallback = crop.copy() if crop is not None else None
            except Exception as e:
                logger.warning(f"Could not cut snapshot: {e}")
        held = {"due": self.clock() + self.snapshot_hold, "send": send, "track": track, "fallback": fallback,
                "identity": identity, "record_key": record_key, "visit": visit}
        if self.snapshot_hold > 0:
            self._held.append(held)
        else:
            self._send(held)

    def flush_events(self, force=False):
        """Send the held events whose wait is over (all of them with force, e.g. on shutdown)."""
        now = self.clock()
        due = [h for h in self._held if force or h["due"] <= now]
        self._held = [h for h in self._held if not (force or h["due"] <= now)]
        for held in due:
            self._send(held)
        pending, self._pending_evidence = self._pending_evidence, []
        for deadline, track, send in pending:
            if not force and now < deadline:
                self._pending_evidence.append((deadline, track, send))
            elif not track.recorded and not getattr(track, 'visit_confirmed', False):
                try:
                    track.evidence_sent = send() is not False
                except Exception:
                    track.evidence_sent = False
                    logger.exception("Could not send person evidence for track %s", track.id)

    @staticmethod
    def _snapshot(track, identity):
        if track is None:
            return None
        return track.best_crop if identity is None else track.snapshot_for(identity)

    def _send(self, held):
        crop = FaceProcessor._snapshot(held["track"], held.get("identity"))
        if crop is None:
            crop = held["fallback"]
        try:
            if held["send"](snapshot=encode_snapshot(crop)) is False:
                raise RuntimeError("Event was not accepted by Access Hub")
            if held.get("visit"):
                self.events.present(*held["visit"], accepted=True)
        except Exception as e:
            # One failed event must not drop the others
            logger.error(f"Could not record event: {e}")
            # ... and the track may record it again (TRACK_EVENT_ONCE must not lose it)
            track, key = held.get("track"), held.get("record_key")
            if track is not None and key is not None:
                track.recorded.pop(key, None)

    def _create_no_face_result(self):
        return {"bbox": None, "status": "no_face", "aadhar": None, "visitor": None, "face_npy": None}
