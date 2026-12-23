# 2. Feature inventory

Each feature was checked in the code, not only in the UI. Legend:

| Mark | Meaning |
|---|---|
| ✅ Working | Implemented end to end and verified (test, code path or live data) |
| ⚠️ Partial | Implemented with significant gaps, or only under some configurations |
| ❌ Missing | Not implemented, or present only as a stored setting nothing reads |

## 2.1 Organizations and workplaces

| Feature | Status | Where / notes |
|---|---|---|
| Multiple organizations, isolated | ⚠️ | Strong for org admins (`middleware/org_admin.py`); statistics endpoints leak to other roles (SEC-01, SEC-02) |
| Modules per organization (attendance, visitors, access control, LPR, events) | ✅ | `utils/modules.py`, module guards in `app/__init__.py` |
| Multiple offices per organization | ❌ | Locations are flat; one timezone and one working-hours setting per organization (ORG-01) |
| Buildings, floors, rooms, areas | ⚠️ | Free-text fields on `Location` (`building`, `floor`, `area`); not entities |
| Departments | ✅ | `models/department.py`, `api/departments` |
| Organization operating hours | ⚠️ | `Organization.working_hours` JSON; used by access zones ("working hours" schedule), not by attendance |
| Organization-specific attendance policy | ⚠️ | Shifts per employee (start, end, grace); break, night, overtime only partly applied (ATT-08) |
| Organization-specific reporting | ✅ | Reports filtered by organization |

## 2.2 Cameras

| Feature | Status | Where / notes |
|---|---|---|
| Register and edit cameras (RTSP / IP / USB) | ✅ | `api/cameras/routes.py`, Cameras tab |
| Stream URL safety (SSRF) and masked URLs | ✅ | `services/camera_service.py _check_stream_url`, `source_url_masked` |
| Camera discovery (ONVIF / network scan) | ❌ | Not implemented |
| Health: online / offline / error, last frame | ✅ | Heartbeats from the camera manager, `camera_runtime_service.py` |
| Down alert and recovery notice | ✅ | `services/camera_health_service.py`; B `tests/test_camera_health.py` |
| Live view | ✅ | Redis frames + Socket.IO (`live_view_frame`), `CameraLiveView.jsx` |
| Camera to location / floor | ⚠️ | Through `Location` text fields |
| Camera to security zone | ✅ | `Camera.zone_id`; zone UI added in PR #4 |
| Several cameras on one door | ✅ | Views merged per door (`entrance_service.py`) |
| Same stream registered twice | ❌ (no check) | ORG-02 |
| Per-camera processing switches (detection, recognition, live view, overlays) | ✅ | `camera_runtime_service.py`, Redis |
| Per-camera match threshold, liveness, auto check-out, manual approval | ❌ | Shown in the form, not used (UX-01) |
| Per-camera throughput / recognition health shown | ❌ | UX-06, PERF-03 |

## 2.3 Office layout and movement

| Feature | Status | Where / notes |
|---|---|---|
| Doors (entrances) with several cameras | ✅ | `models/entrance.py`, Cameras tab "Door & zone" |
| Crossing lines with direction, up to 8 per camera | ✅ | `core/crossing_geometry.py` |
| Inside / outside areas | ✅ | Same file; editor UX needs care (UX-03) |
| Validate before activating (test walks, live test) | ✅ | B `test_save_validate_activate_and_history`, `test_failed_validation_blocks_activation` |
| Crossings needing review (conflicting, stale) | ✅ | `CrossingsPanel.jsx`; B `test_conflicting_directions_from_two_cameras_are_uncertain` |
| Entry-only / exit-only / two-way doors | ✅ | Camera role and line kind |
| Restricted areas, red zones, staff-only, open areas | ✅ | `services/access_rules_service.py`; UI added in PR #4 |
| Rooms, corridors and meeting rooms as places | ❌ | No room entity; only camera locations and zones |
| Internal movement never creates attendance | ⚠️ | True for CCTV-typed cameras and door lines; not for an internal camera typed CHECK_IN / CHECK_OUT |
| Parking / external areas | ⚠️ | LPR module for vehicles; no person zones outside |

## 2.4 Identity

| Feature | Status | Where / notes |
|---|---|---|
| Employee registration | ✅ | `api/employees`, onboarding links |
| Face enrollment with several angles and quality checks | ✅ | `utils/face_prototype.py`, `utils/face_enrollment_background.py` |
| Duplicate identity check | ✅ | qdrant-api duplicate check |
| Unknown / unverified / spoof distinction | ✅ | `face_processor.py`, floor logs and alerts |
| Recognition across cameras | ⚠️ | Per camera; no cross-camera tracking |
| Enrollment coverage shown to administrators | ❌ | UX-05 |
| Night (IR) handling | ⚠️ | Experimental, off by default, unevaluated |

## 2.5 Attendance and time

| Feature | Status | Where / notes |
|---|---|---|
| First arrival | ✅ | `apply_camera_event` |
| Last departure | ⚠️ | Correct with door lines; label check-out cameras record any sighting (ATT-03) |
| Present now | ❌ | Wrong after the first return (ATT-02) |
| Entries / exits per day | ❌ | Not computed (ATT-01) |
| Time inside / time outside | ❌ | Not computed; `work_hours` is the first-in to last-out span |
| Daily, weekly, monthly attendance | ⚠️ | Records per day; summaries count days and lateness; hours inherit ATT-01 |
| Late arrival | ⚠️ | Day shifts; two definitions (ATT-07); wrong for night shifts (ATT-05) |
| Early departure | ❌ | |
| Overtime | ⚠️ | Payroll report only, on the inflated hours |
| Breaks (fixed or measured) | ❌ | |
| Multiple shifts / night shifts | ⚠️ | Shifts exist; night shifts split across days (ATT-05) |
| Holidays, weekly offs | ⚠️ | Stored; used for access rules and absence notices, not attendance status |
| Leave integration | ⚠️ | Leave workflow exists; "on leave" computed on the fly for manager views |
| Department-specific rules | ❌ | |
| Manual / self-service attendance | ⚠️ | One in and one out per day; unverified but labelled face-verified (ATT-06) |
| Corrections (change requests) | ✅ | `services/attendance_change_request_service.py` (no tests) |
| Recalculation of history | ❌ | ATT-10 |

## 2.6 Dashboard

| Feature | Status | Where / notes |
|---|---|---|
| People inside now (staff, visitors, vehicles) | ⚠️ | "Who's Here Now", live; staff count wrong after a return (ATT-02) |
| People outside now | ❌ | |
| Not arrived yet | ❌ | |
| Recently entered / exited | ✅ | Entry Log (`FloorLogs.jsx`), live |
| Unknown persons | ✅ | Alerts and Entry Log |
| Camera status | ✅ | Cameras tab |
| Department-wise presence | ✅ | `OnsiteService` department breakdown |
| Floor-wise staff presence | ❌ | Visitors only |
| Occupancy | ⚠️ | Counts inside, subject to ATT-02 |

## 2.7 Reports and alerts

| Feature | Status | Where / notes |
|---|---|---|
| Attendance, leave, performance, payroll reports | ⚠️ | Exist; hours inherit ATT-01 |
| CSV / Excel / PDF / JSON export | ✅ | `utils/export.py` |
| Movement / entry-exit history report | ❌ | RPT-01 |
| Break, early-departure, camera-activity, floor reports | ❌ | RPT-01 |
| Unknown-person alerts | ⚠️ | Work, but far too frequent (ALR-01) |
| Camera offline / recovery alerts | ✅ | |
| Restricted-area alerts | ✅ | |
| Recognition-failure / silent camera alerts | ❌ | ALR-02 |
| Attendance-anomaly / unusual-movement alerts | ❌ | ALR-03 |
| Alert de-duplication | ⚠️ | Per camera and track, 120 s window |
| Browser push and bell notifications | ✅ | `services/push_service.py`, `notification_service.py` |
