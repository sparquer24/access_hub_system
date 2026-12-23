# 1. System architecture and data flow

Audited code: branch `feature/cctv-night-vectors` at commit `67ad7a5` (open as PR #4). This is the code running on the live server ("Kiri" Docker engine) on 2026-12-23.

## 1.1 Services

| Service (compose name) | Folder | What it does |
|---|---|---|
| `camera_manager` | `face_recognition_mastercode/frame-extractor` | Reads each camera's RTSP stream (GStreamer), samples frames (`MAX_FPS`, motion gate), JPEG-encodes them and publishes them to RabbitMQ `frames_queue`. Reports stream health to the backend (`/api/internal/cameras/<id>/heartbeat`, `/api/internal/cameras/logs`). |
| `object_detector` (2 replicas) | `face_recognition_mastercode/object-detector` | Face and person detection (PyTorch YOLO, `DETECT_IMGSZ` 640, CPU here) on frames from `frames_queue`, published to `object_detection`. |
| `face_recognizer` | `face_recognition_mastercode/face-recognizer` | Face alignment, quality gates, anti-spoofing, ArcFace embedding (ONNX), per-camera face tracking with identity voting, search via qdrant-api, then events to the backend over HTTP. Door-line crossings come from `core/entrance_monitor.py`. |
| `qdrant_api` | `access_hub/qdrant-api` | FastAPI wrapper around Qdrant: enrollment, duplicate check, batch search. |
| `qdrant` | image `qdrant/qdrant:v1.20.0` | Vector database of face embeddings (collections `vector-embeddings`, `vector-embeddings-v2`, `vector-embeddings_AMS-v2`). |
| `backend` | `access_hub/backend` | Flask + SQLAlchemy + Socket.IO (gunicorn). REST API `/api/v2/...`, the internal pipeline API `/api/internal/...`, background threads (door-crossing finalizer, camera health sweep, snapshot retention, face enrollment). |
| `frontend` | `access_hub/frontend` | React 19 single-page app (antd, Tailwind) served by nginx, which also proxies `/api`. |
| `accesshub-db` | `postgres:15` | Main database. |
| `redis` | `redis:7` | Live-view frames, camera state, processing switches, door-line configurations (`cam:entrance:<camera_id>`), event dedup gate. |
| `rabbitmq` | `rabbitmq:3-management` | Frame queues. Policy `live-frames`: max 30 messages, 1.5 s TTL, drop oldest. |
| `mediamtx`, `db_backup`, `certbot` | images | Streaming relay, nightly DB backup, TLS certificates. |
| `celery` | `face_recognition_mastercode/registration` | Legacy enrollment worker. **Not running** on the live server; enrollment now runs in the backend (`app/utils/face_enrollment_background.py`). `face_recognition_mastercode/alert-handler` is not in compose at all. |

## 1.2 Data flow: camera to report

```
Organization ──< Location (flat: name, building, floor, area as text)
     │                 │
     │                 └──< Camera (camera_type CHECK_IN | CHECK_OUT | CCTV, zone_id → AccessZone)
     │                            │
     │                            ├── Entrance (door) ──< CameraEntranceConfig (door line, inside side, role)
     │
RTSP ─► camera_manager ─► frames_queue ─► object_detector ─► object_detection ─► face_recognizer
                                                                                     │
             ┌───────────────────────────────────────────────────────────────────────┤
             │ recognized employee on a camera WITHOUT an active door line           │ camera WITH an active door line
             │   CHECK_IN / CHECK_OUT camera → POST /api/internal/attendance/event    │   core/entrance_monitor.py → POST /api/internal/entrance/crossing
             │   CCTV camera → presence / floor-log sighting only                     │   (sightings at that camera are floor-log only)
             ▼                                                                       ▼
   api/internal/routes.py _employee_event                         services/entrance_service.py EntranceService.ingest → finalize_due
             │                                                                       │
             └──────────────► AttendanceEventService.apply_camera_event ◄────────────┘
                                         │
                       AttendanceRecord (ONE row per employee per day:
                       first check-in, latest check-out, work_hours = out − in)
                       PresenceEvent (one row per event, with snapshot)
                       FloorLog (every sighting, merged per camera within 120 s)
                       AccessRulesService → Alert (+ Notification, Socket.IO, browser push)
                                         │
             OnsiteService ("Who's Here Now"), stats/analytics, ReportsService (CSV/XLSX/PDF)

```

Unknown faces become floor-log rows and `unknown_visitor` / `person_unverified` alerts (`FloorLogService.unknown_sighting`, `raise_alert`).

## 1.3 Where each business question is answered today

| Question | Source of truth in the code | Notes |
|---|---|---|
| Who is the person? | Qdrant search (MATCH_THRESHOLD 0.45, MATCH_MARGIN 0.06) plus per-track voting in `core/face_processor.py` / `core/face_tracker.py` | See [05](05-recognition-tracking.md). |
| When did they arrive? | `AttendanceRecord.check_in_time` (first check-in of the day) | Correct for a single arrival. |
| When did they leave? | `AttendanceRecord.check_out_time` (latest check-out of the day) | With label cameras: the last time they were *seen* by a check-out camera. |
| How many times did they go out and come back? | Not computed. Raw `PresenceEvent` / `EntranceCrossing` rows exist. | See finding ATT-01. |
| How long were they inside? | Not computed. `work_hours` = last out − first in. | See ATT-01. |
| Are they inside now? | `OnsiteService`: check-in today and no check-out | Wrong after the first return. See ATT-02. |

## 1.4 Organization isolation mechanisms

Three layers exist, and they cover roles unevenly:

1. **Org admins** (`org_admin` / `admin`): `middleware/org_admin.py bind_admin_scope` adds a filter on `organization_id` to *every* ORM query (`with_loader_criteria`), and refuses writes outside the organization (`_scope_writes`). It is strong and global.
2. **Other roles** (`employee`, `manager`, `team_lead`, `security`): depend on each route calling `scoped_organization_id()` / `assert_org_access()` / `_check_organization()`. Most routes do; some don't (see SEC-01, SEC-02).
3. **Pipeline API** (`/api/internal/*`): `X-Service-Key`, and every event is checked against the camera's organization (`api/internal/routes.py _employee_event` lines 250-259; tests in `tests/test_internal_events.py`).

## 1.5 Background work

| Task | Where | Notes |
|---|---|---|
| Door-crossing finalizer (1 s) | `services/entrance_service.py start_crossing_finalizer` | Holds crossings `hold_seconds`, merges views from several cameras. |
| Camera health sweep (60 s) | `services/camera_health_service.py` | Down alerts and recovery notices, grouped per organization, restart-safe. |
| Snapshot retention (hourly) | `services/snapshot_retention_service.py` | Off unless `SNAPSHOT_RETENTION_DAYS` is set (it isn't). |
| Face enrollment | `utils/face_enrollment_background.py` | Background thread in the backend process. |
| Absence notifications | `services/notification_service.py` | Uses shift `working_days` and approved leaves. |

There is no job that closes open attendance days, marks absences, or recalculates past attendance.
