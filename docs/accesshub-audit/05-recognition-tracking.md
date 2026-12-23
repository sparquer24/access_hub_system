# 5. Face recognition and tracking

**Verdict:** the recognition pipeline is carefully built. It has quality gates, anti-spoofing, per-track identity voting, re-identification, crowd handling and fused embeddings. But on the live server it currently recognizes almost nobody, for two operational reasons: hardly any employee faces are enrolled, and most camera faces are too small or angled to pass the quality gates.

## 5.1 Pipeline stages

| Stage | Where | Key settings (defaults) |
|---|---|---|
| Frame sampling | `frame-extractor/core/gstreamer_callbacks.py`, `core/motion_gate.py` | `MAX_FPS` (live 8); motion gate on in the live `.env` (`MOTION_GATE_ENABLED=true`), one frame per second when nothing moves |
| Face and person detection | `object-detector/services/detector.py` | `DETECT_IMGSZ` 640, `FACE_DETECT_CONF` 0.4 |
| Quality gates | `face-recognizer/core/face_processor.py`, `config.py` | `MIN_FACE_SIZE` 32 px, `MIN_EYE_DISTANCE` 15 px, `MAX_YAW_RATIO` 0.60, pitch 0.15-0.85, `MIN_SHARPNESS` 12 |
| Anti-spoofing | `anti_spoof.onnx` | per face |
| Embedding | ArcFace ONNX on CPU | about 311 ms per face (live) |
| Search | qdrant-api `/retrieval/batch` | `MATCH_THRESHOLD` 0.45, `MATCH_MARGIN` 0.06; about 25 ms |
| Track identity | `core/face_tracker.py` | `TRACK_MIN_VOTES` 3, `TRACK_MIN_AGREEMENT` 0.7, strong 2 votes at 0.55; fusion of 3-8 faces |
| Re-identification | `core/recent_faces.py`, `core/recent_bodies.py` | faces confirmed in the last 900 s, same cameras; body continuity 900 s |
| Events | `_event_sender` (`face_processor.py` lines 1276-1300) | one per track (`TRACK_EVENT_ONCE`), 30 s cooldown per person and camera, shared across replicas (Redis gate) |

## 5.2 What is working

- **Enrollment quality:** `app/utils/face_prototype.py`. Each enrollment photo is checked for no face, several faces, pose and sharpness (`face_pose` issue messages). Outlier embeddings are dropped and the rest averaged with quality weights. Several angles per person are supported.
- **Duplicates:** qdrant-api refuses a new enrollment that matches an existing person (`DUPLICATE_THRESHOLD` 0.45).
- **No identity from one frame:** a track is named only after several agreeing faces, and a face that matches nobody counts against a name. This guards against wrong-person attendance.
- **Unclear faces become "unverified person" (info), not "unknown"**, so a face that can't be judged doesn't raise a stranger alarm.
- **Former employees:** a deactivated employee's face raises a "former employee" alert and gives no attendance (`api/internal/routes.py _former_employee_event`).
- **Organization scoping:** a camera can only record its own organization's people (tested in `tests/test_internal_events.py`).

## 5.3 Live observation (read-only, 98 minutes of recognizer statistics, 2026-12-23 09:30-12:10 UTC)

| Counter | Value |
|---|---|
| Frames processed | 22,144 (3.8 per second across 4 camera feeds) |
| Faces detected | 12,925 |
| Faces aligned | 6,968 |
| Faces "unjudgeable" (skipped) | 2,717 |
| **Faces embedded** | **512 (4% of detected faces)** |
| Searches | 786 |
| **Tracks confirmed as a known person** | **0** |
| Results by status (last 3 h, all cameras) | no_face 9,174 · unknown 4,412 · unverified 459 · verifying 159 · spoof 6 · recognized 0 |

### REC-01 (P0, operational): Almost no one is enrolled

- In "nikki", 1 of 12 employees has an enrolled face (`face_enrollment_status`, 5 photos on 2026-12-21). In "India IT Park", 0 of 12 do. Qdrant holds 5 vectors in `vector-embeddings`, matching the database.
- **Effect:** every other employee is an "unknown person". There is no attendance, and every walk past a camera raises an alert: 244 alerts and notifications in about 3 hours (see [06](06-security-privacy.md) and ALR-01).
- **Not a software bug.** The UI should warn about it, though (see UX-05).

### REC-02 (P1): Most camera faces never reach the matching step

- Only 4% of detected faces were embedded. Faces fail the quality gates for size, eye distance, angle or sharpness, or are skipped as unjudgeable.
- **Why:** both live cameras are wide views. A measurement on 2026-12-22 found lobby faces about 40 px tall with eyes 10-15 px apart, below `MIN_EYE_DISTANCE` 15. The camera's `resolution` field says 640x480, but the streams are the main 1080p stream (`subtype=0`); the field is only a label.
- **Fix:** the fix is on the camera side (placement, a narrower lens or zoom at doors, faces at least 80-100 px tall), not the thresholds. Lowering `MIN_EYE_DISTANCE` would raise wrong-person matches.

### REC-03 (P3, intentional): The same physical cameras are registered in two organizations

- **Status:** intentional: the owner registered them twice to test load balancing (confirmed 2026-12-23). Not a fault of this deployment. The points below apply only if it were left in place for production.

- "India IT Park" and "nikki" each have "Main Gate Check-In Cam" and "Main Gate Check-Out Cam" pointing at the same two RTSP streams.
- **Effect:** every frame is decoded, detected and recognized twice. Each organization stores snapshots and alerts of the other's people as "unknown". Nothing in `services/camera_service.py` warns when a stream is already used by another organization.
- **Fix:** warn or refuse when a `source_url` is already used. If sharing is intentional, process the stream once and route results by enrolled organization.

## 5.4 Tracking capabilities and limits

| Requirement | Status | Notes |
|---|---|---|
| Track across consecutive frames | ✅ | Face tracks matched by box overlap and centre shift (`TRACK_IOU_THRESHOLD` 0.25, `TRACK_MAX_CENTER_SHIFT` 1.75) |
| Keep identity through short occlusion | ⚠️ Partial | A track ends after `TRACK_MAX_AGE_SECONDS` 3 s. The next track is re-identified from recent faces or body appearance (900 s), so the name returns but the track ID does not. |
| People walking close together | ⚠️ Partial | Crowd logic (`CROWD_FACE_DISTANCE`, body pairing, clothing never confirms) exists. It has been simulation-tested only, not measured on real crowded footage. |
| Multiple people crossing at once | ⚠️ Partial | Each face track is judged separately. Door crossings are per track. |
| Standing near a door is not a crossing | ✅ | Door lines have a dead band and need several frames on each side (`core/crossing_geometry.py`). Label cameras record anyone standing in view (ATT-03). |
| Changing direction / back and forth | ✅ on door lines | Each completed side change is one crossing; leaving past the line's ends resets it |
| Moving between camera views | ❌ | No cross-camera tracking. A person is re-recognized per camera from their face. |
| What is tracked | Face boxes (centre point) plus a paired person box | The door line is tested against the **face centre**, not the feet (`core/entrance_monitor.py` lines 122-127). The editor's hint doesn't say this (see UX-03). |

### TRK-01 (P1): Door lines depend on the face being recognized within 8 s

- `core/entrance_monitor.py _emit`: a crossing is sent only if the track is recognized as an employee, at the line's minimum confidence, within `CROSSING_IDENTIFY_SECONDS` (8 s). Otherwise it is dropped with only a log line. No unidentified crossing is kept for review.
- **Effect:** a camera that sees people from behind (an "exit" camera looking at backs) records no exits, silently. Unidentified crossings are not counted in the UI, so an administrator can't tell "nobody crossed" from "crossings not identified".
- **Fix:** store unidentified crossings as their own status (counted, reviewable). Show "crossings seen / identified" per door.

### TRK-02 (P2): Motion gate and crossing frame counts

- With the motion gate on, a still scene sends one frame per second until motion is detected; then frames go up to `MAX_FPS`.
- A door crossing needs 2-3 consecutive frames on each side (`min_frames()`, sensitivity 50% gives 2).
- A small or distant person may change fewer pixels than `MOTION_MIN_CHANGED_PERCENT` (0.5%), and a crossing at one frame per second could then be missed.
- **Fix:** turn the motion gate off for door-line cameras, or test crossings with it on. Not measured in this audit.

## 5.5 Why a person may be detected but not recognized
In order of likelihood on this site:

1. Not enrolled (REC-01).
2. Face below the size or eye-distance gate, or turned more than the yaw limit (REC-02).
3. Blurred (motion, low light) below `MIN_SHARPNESS`.
4. Matches two enrolled people within `MATCH_MARGIN` (ambiguous, so no name).
5. Fewer than `TRACK_MIN_VOTES` agreeing faces before the person leaves the view.
6. Night/IR picture against daylight-only enrollment photos. The experimental "night" vectors are off (`ENROLL_VARIANTS` empty) and unevaluated.

Each of these is visible only in the recognizer log (`[STATS]` lines, per-face status). Nothing in the UI shows per-camera recognition health such as "faces seen / judged / recognized". See UX-06.
