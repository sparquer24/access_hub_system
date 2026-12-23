# 3. Findings register

Priority classes:

- **P0, Critical:** incorrect attendance, security or data integrity.
- **P1, High:** major missing functionality or reliability issue.
- **P2, Medium:** workflow and usability.
- **P3, Low:** optimization and minor improvements.

**Evidence types:**

- **Test:** reproduced by [evidence/audit_evidence.py](evidence/audit_evidence.py) (13 tests, all passing).
- **Code:** read in the source at commit `67ad7a5`.
- **Live:** read-only query or log on the running server, 2026-12-23.

Findings marked "(detail)" are described in full in the linked section. The others are described here.

## 3.1 Summary table

| ID | P | Area | Finding | Evidence | Detail |
|---|---|---|---|---|---|
| ATT-01 | P0 | Attendance | Time inside = first in to last out; entries, exits and time outside never computed | Test | [04](04-attendance-accuracy.md) |
| ATT-02 | P0 | Attendance | "Who's Here Now" drops anyone who left once and came back | Test | [04](04-attendance-accuracy.md) |
| ATT-03 | P0 | Attendance | Check-out cameras without a door line record anyone seen as leaving | Test, Code | [04](04-attendance-accuracy.md) |
| ATT-04 | P0 | Attendance | Events processed out of order leave work hours at 0 | Test | [04](04-attendance-accuracy.md) |
| ATT-05 | P0 | Attendance | Overnight shifts split into two days with 0 hours; late night arrivals look on time | Test | [04](04-attendance-accuracy.md) |
| ATT-06 | P0 | Attendance / Security | Self-service check-in sends a fixed 98% face match and "liveness verified" | Code | [04](04-attendance-accuracy.md) |
| SEC-01 | P0 | Security | Any logged-in user reads another organization's attendance analytics | Test | [06](06-security-privacy.md) |
| SEC-04 | P0 | Security | Running server uses weak or missing secrets | Live | [06](06-security-privacy.md) |
| REC-01 | P0 (ops) | Recognition | 1 of 24 employees enrolled; no camera attendance possible | Live | [05](05-recognition-tracking.md) |
| ATT-07 | P1 | Attendance | Lateness defined two ways (5 vs 20 minutes) | Test | [04](04-attendance-accuracy.md) |
| ATT-08 | P1 | Policies | Break, night shift, holidays, early departure, half day, auto check-out not applied | Code | [04](04-attendance-accuracy.md) |
| ATT-09 | P1 | Attendance | No de-duplicated entry/exit count exists; naive counts would double-count | Code | [04](04-attendance-accuracy.md) |
| ATT-10 | P1 | Attendance | No day closing, absence marking or recalculation job | Code | [04](04-attendance-accuracy.md) |
| SEC-02 | P1 | Security | Platform-wide statistics open to non-admin roles | Test | [06](06-security-privacy.md) |
| SEC-03 | P1 | Privacy | Employees read every colleague's attendance | Test | [06](06-security-privacy.md) |
| SEC-05 | P1 | Security | No login rate limit or lockout | Code | [06](06-security-privacy.md) |
| SEC-07 | P1 | Integrity | Attendance edits and deletions not audited | Code | [06](06-security-privacy.md) |
| SEC-08 | P1 | Privacy | Biometric photos and snapshots kept indefinitely; orphaned after hard delete | Code, Live | [06](06-security-privacy.md) |
| REC-02 | P1 | Recognition | 4% of detected faces reach matching; 0 confirmations in 98 min | Live | [05](05-recognition-tracking.md) |
| TRK-01 | P1 | Doors | Unidentified door crossings dropped silently after 8 s | Code | [05](05-recognition-tracking.md) |
| PERF-01 | P1 | Performance | CPU detection ≈ 12× short of 10 cameras × 5 fps | Live | [07](07-performance.md) |
| ORG-01 | P1 | Organization model | Flat locations; one timezone and one working-hours setting per organization | Code | below |
| ALR-01 | P1 | Alerts | One alert per unknown track per camera: ≈ 80 alerts an hour, 244 notifications a day | Live, Code | below |
| UX-01 | P1 | UI | Camera form offers four settings that do nothing | Code | below |
| UX-02 | P1 | UI | "Worked X h" shows first-in to last-out | Code | below |
| UX-05 | P1 | UI | No warning when most employees have no enrolled face | Live, Code | below |
| SEC-10 | P2 | Security | Camera passwords stored in plain text | Code | [06](06-security-privacy.md) |
| SEC-11 | P2 | Security | Redis, Qdrant and qdrant-api unauthenticated on the Docker network | Code | [06](06-security-privacy.md) |
| TRK-02 | P2 | Doors | Motion gate may thin frames below what a door crossing needs | Code | [05](05-recognition-tracking.md) |
| PERF-03 | P2 | Performance | No detector timing or per-camera throughput shown | Code | [07](07-performance.md) |
| ORG-02 | P2 | Organization model | No uniqueness check on a camera's stream URL | Code | below |
| ALR-02 | P2 | Alerts | No alert when a camera stops recognizing anyone | Code | below |
| ALR-03 | P2 | Alerts | No attendance-anomaly alerts (missing check-out, long absence, unusual hours) | Code | below |
| UX-03 | P2 | UI | Door-line editor doesn't say "face height"; inside area may cover both sides | Code | below |
| UX-04 | P2 | UI | Three overlapping "direction" settings | Code | below |
| UX-06 | P2 | UI | No per-camera recognition health | Code | below |
| UX-07 | P2 | UI | Legacy org-admin pages, two "Under Development" placeholders, legacy routes | Code | below |
| UX-08 | P2 | UI | Attendance views not live; no "not arrived yet" list; no floor-wise staff presence | Code | below |
| RPT-01 | P2 | Reports | No movement, break, early-departure, camera-activity or floor-wise reports | Code | below |
| BE-01 | P3 | Backend | Two parallel middleware packages (`middleware/` and `middlewares/`) | Code | below |
| BE-02 | P3 | Backend | Legacy blueprints and unused services (`celery` worker, `alert-handler`, unconsumed `alert_queue`) | Code, Live | below |
| SEC-12 | P3 | Security | Debug token endpoint | Code | [06](06-security-privacy.md) |
| SEC-09 | P3 | Privacy | Shared camera streams would expose people to another tenant; today intentional: the owner registered them twice to test load balancing (confirmed 2026-12-23) | Live | [06](06-security-privacy.md) |
| REC-03 | P3 | Cameras | Same RTSP streams registered in two organizations; intentional: the owner registered them twice to test load balancing (confirmed 2026-12-23) | Live | [05](05-recognition-tracking.md) |
| PERF-02 | P3 | Performance | Shared cameras processed twice (the intended load-test setup) | Live | [07](07-performance.md) |

## 3.2 Findings described here

### ORG-01 (P1): The office model is flat

- **Where:** `app/models/location.py`. A `Location` has a `name`, a `location_type` (ENTRY/EXIT/BOTH), and free-text `building`, `floor` and `area`. Cameras belong to one location (`Camera.location_id`, required).
- **Missing:**
  - **Offices (sites) as entities.** An organization with offices in two cities can't give them different timezones (`Organization.timezone` is one value), working hours (`Organization.working_hours`), holidays or attendance policy.
  - **Building, floor and room as entities.** Floors and rooms are text, so "who is on floor 3", or a floor-wise occupancy report, depends on consistent typing.
  - **Room-to-room movement.** A sighting records the camera's location only; there is no notion of "this camera looks at room A, that door connects A and B".
- **Working:** organization isolation of all these tables (see [06](06-security-privacy.md)); per-organization cameras, shifts, departments, holidays and access zones.

### ORG-02 (P2): A camera stream can be registered twice
`services/camera_service.py` checks a stream URL for safety (SSRF) but not for reuse, within or across organizations. On the live server two streams are registered in both organizations on purpose (REC-03, a load test), so the check should warn and ask for confirmation rather than refuse.

### ALR-01 (P1): Unknown-person alerts are too frequent to be useful

- **Live, 24 h to 2026-12-23 12:22 UTC, all since 09:31 UTC:**
  - 137 `person_unverified` (info);
  - 101 `unknown_visitor` (warning) and 4 (critical);
  - 2 `spoof` (critical);
  - 244 notifications.
- **Cause:** `FloorLogService.raise_alert` (`services/floor_log_service.py` lines 436-512) de-duplicates by camera and track, or within 120 s per camera. A person whose face track breaks (turning, occlusion) produces a new alert each time. Unenrolled staff (REC-01) look like strangers.
- **Fix:**
  - Group unknown sightings into one incident per person-likeness per period (body / re-ID continuity already exists in the recognizer).
  - Don't notify on `info` alerts.
  - Add a per-organization notification rate cap and a daily digest.
  - Mute stranger alerts while enrollment coverage is below a threshold, with a visible warning instead.

### ALR-02 (P2): Silent recognition failure is not alerted
A camera that is online but has recognized nobody for days (the live situation) raises no warning. The camera health sweep checks stream status only (`services/camera_health_service.py`).

### ALR-03 (P2): No attendance-anomaly alerts
Nothing alerts on: a missing check-out at day end, an employee inside long after their shift, entry outside working hours (other than zone rules), repeated exit/entry patterns, or unusual movement. `NotificationService` covers late arrival and absence only.

### UX-01 (P1): The camera form offers settings that do nothing

- **Where:** `frontend/src/components/organizations/tabs/OrganizationCameras.jsx`:
  - line 1150, `confidence_threshold`;
  - line 1157, `liveness_check_enabled`;
  - line 1192, "Check people out automatically after" (`auto_check_out_hours`, default 12);
  - line 1206, "Ask a person to approve each match" (`require_manual_approval`).
- **Unused:** nothing in the backend or pipeline reads them (`grep` over `access_hub/backend/app` and `face_recognition_mastercode`). The pipeline uses the global `MATCH_THRESHOLD` and always runs anti-spoofing.
- **Effect:** an administrator relies on automatic check-out or manual approval that never happens.
- **Fix:** remove them or implement them. Auto check-out is worth implementing as part of the day-closing job (ATT-10).

### UX-02 (P1): Time is presented as "worked"

- **Where:** `AttendanceLogDetail.jsx` line 142 ("Worked {work_hours} h"); `EmployeeAttendanceCalendar.jsx` lines 75-76, 188-209 (sums and "Hours:"); `pages/EmployeeAttendance.jsx` line 73; `pages/ManagerReports.jsx` line 563 (`total_work_hours`).
- **Effect:** all show the first-in to last-out span (ATT-01) as work.
- **Fix:** until intervals exist, label it "Span (first in to last out)". Afterwards, show "Time inside" and "Paid hours" as separate figures.

### UX-03 (P2): The door-line editor invites wrong lines

- **Where:** `frontend/src/components/organizations/entrances/EntranceCameraEditor.jsx`.
- **Hint text:** says "Click the two ends of the line people cross", but the line is tested against the *centre of the face box* (`core/entrance_monitor.py` lines 122-127). Users naturally draw it on the floor, where faces never cross it. This was seen on 2026-12-23 on "Main Gate Check-Out Cam".
- **Inside area:** the editor accepts an inside area that covers both sides of the line, which makes it ineffective, and shows no warning.
- **Fix:** say "draw it where people's faces pass, across the whole doorway". Warn when an area contains both sides of a line. Preview the dead band.

### UX-04 (P2): Three overlapping ways to say "direction"
Direction is set in three places, each with its own vocabulary:

1. **Camera type:** `CHECK_IN` / `CHECK_OUT` / `CCTV` (`Camera.camera_type`, `direction_for_camera` in `services/floor_log_service.py` line 159).
2. **Location type:** `ENTRY` / `EXIT` / `BOTH` (`Location.location_type`, used for visitor gates, `floor_log_service.py` line 183).
3. **Door line:** a role (`ENTRY` / `EXIT` / `BOTH` / `MONITOR`) plus a line kind and an inside side (`core/crossing_geometry.py`).

On the live server a door was named after its direction ("exit"), and the check-in camera's door was named "first floor Cam".

**Fix:** make the door (entrance) the only place direction is configured. Show the camera type as derived ("records entries at Main Gate"), and name doors after physical doorways.

### UX-05 (P1): No enrollment coverage warning
The organization page shows no "11 of 12 employees have no face enrolled" warning, and the camera page shows no "recognizing 0% of faces". REC-01 was only found by querying the database.

### UX-06 (P2): No per-camera recognition health
The recognizer computes per-minute counts (faces, judged, embedded, confirmed) but only logs them (`[STATS]` lines). Showing them per camera would let administrators fix placement themselves.

### UX-07 (P2): Legacy and placeholder screens

- `frontend/src/components/dashboards/OrgAdminCameras.jsx` and `OrgAdminLocations.jsx` render "Under Development". They're linked from `OrgAdminDashboard.jsx` (lines 184, 194).
- That dashboard is reached through `/org-admin/dashboard` (`contexts/AuthContext.js` line 211; `utils/dashboardRoute.js` line 40 when an admin has no organization id).
- Org admins normally land on `/admin-panel/organizations/:id` (the full organization page).
- Legacy routes `/visitor_registration`, `/user_dashboard`, `/admin_dashboard`, `/admin/existing-users` and `/visitor_preview/:aadhaar` remain in `routes/RoutesV2.jsx`.

### UX-08 (P2): Presence views

- **Live updates:** "Who's Here Now" (`OnSiteRoster.jsx`, Socket.IO plus 30 s poll), the Entry Log and Alerts update live. Attendance logs, statistics and the old org-admin dashboard don't, and the backend emits no attendance event.
- **No "not arrived yet" list:** no screen lists employees who are expected today but haven't arrived.
- **No floor-wise staff presence:** "Who's Here Now" breaks staff down by department and *visitors* by floor (`services/onsite_service.py` lines 182-191). Staff aren't broken down by floor.

### RPT-01 (P2): Reports

- **Available:** attendance, leaves, performance and payroll (`services/reports_service.py`, `api/reports/routes.py`), exported as CSV, JSON, Excel and PDF (`utils/export.py`); manager team reports (`api/manager/routes.py`).
- **Missing:** entry/exit history and movement report (the Entry Log has filters but no export), break durations, early departures, overtime by day, camera activity, floor-wise occupancy, and recognition coverage.
- **Accuracy:** every report that uses `work_hours` (payroll, performance, manager reports) inherits ATT-01.

### BE-01 (P3): Duplicate middleware packages
`app/middleware/` and `app/middlewares/` both contain `auth_middleware.py`, `rbac_middleware.py` and `tenant_middleware.py`. Routes import from both (e.g. `api/attendance/routes.py` uses `middlewares.rbac_middleware.require_permission`, while `app/__init__.py` uses `middleware.org_admin`). Two RBAC implementations can drift apart.

### BE-02 (P3): Legacy and unused parts

- Legacy blueprints (`auth_legacy`, `users_legacy`, `manager_legacy`, legacy visitor routes) are still registered (`app/__init__.py` lines 343-409).
- The `celery` service (`face_recognition_mastercode/registration`) isn't running on the live server, and enrollment works without it.
- `face_recognition_mastercode/alert-handler` isn't in compose. The recognizer declares `alert_queue`, which has no consumer (0 messages).
