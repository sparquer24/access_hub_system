# 4. Attendance and working-time accuracy

**Verdict: AccessHub records first arrival correctly, but it cannot answer the main business question.** It does not count entries or exits, does not add up time inside, and shows people as gone after their first return. The raw timeline it would need (one row per entry and exit) is already stored, so these are calculation gaps, not data-capture gaps.

All numbers below come from running the real backend code. The evidence tests are in [evidence/audit_evidence.py](evidence/audit_evidence.py): 13 tests, all passing, on an in-memory database. The test names appear in brackets.

## 4.1 How attendance is stored

`app/models/attendance.py` `AttendanceRecord` holds **one row per employee per date** (`uq_employee_date`), with:

- `check_in_time`: the **first** check-in of the day.
- `check_out_time`: the **latest** check-out of the day.
- `work_hours`: `check_out_time − check_in_time`, recalculated only when a check-out arrives (`services/attendance_event_service.py apply_camera_event`, lines 63-75).
- `status`: defaults to `present`. Nothing sets `absent`, `half_day` or `holiday` automatically.

Every individual event is also kept as a `PresenceEvent` (`app/models/presence_event.py`), with a snapshot, linked to the day's record. Door-line crossings are also kept in `entrance_crossings`.

Three paths write attendance:

| Path | Code | Direction comes from |
|---|---|---|
| Camera labelled CHECK_IN / CHECK_OUT (no door line) | `api/internal/routes.py _employee_event` → `apply_camera_event` | The camera's label: every recognized sighting is an IN (or an OUT) |
| Door line (entrance crossing) | `services/entrance_service.py _apply_attendance` → `apply_camera_event` | The direction the person crossed the line |
| Manual / self-service | `services/attendance_service.py check_in` / `check_out` (`POST /api/v2/attendance/check-in`, `/check-out`) | The button pressed; **one** in and **one** out per day at most |

## 4.2 The reference scenario

| Event | Time |
|---|---|
| Entry | 09:00 |
| Exit | 11:00 |
| Re-entry | 11:30 |
| Exit | 13:00 |
| Re-entry | 14:00 |
| Final exit | 18:00 |

| Measure | Expected | AccessHub today | Evidence |
|---|---|---|---|
| First arrival | 09:00 | 09:00 ✅ | `test_example_day_counts_breaks_as_office_time` |
| Last departure | 18:00 | 18:00 ✅ | same |
| Total entries | 3 | **not computed** (3 presence events stored) | same |
| Total exits | 3 | **not computed** (3 presence events stored) | same |
| Time inside | 7 h 30 min | **9.0 h** stored as `work_hours`, shown as "Worked 9.00 h" | same; `AttendanceLogDetail.jsx` line 142 |
| Time outside | 1 h 30 min | **not computed** | same |
| Present now (at 11:45, after returning) | Yes | **No** | `test_onsite_roster_drops_person_after_first_return` |

## 4.3 Findings

### ATT-01 (P0): Time inside is "first in to last out"; entries, exits and time outside are never computed

- **Where:** `services/attendance_event_service.py` lines 71-75, `services/attendance_service.py` lines 117-119 and 268-271, `services/attendance_change_request_service.py` line 206, `utils/export.py`, `services/reports_service.py` lines 436-452 (payroll sums `work_hours`).
- **Effect:** breaks and time outside count as worked time. In the reference day, 1 h 30 min outside is paid as work, so payroll and overtime are overstated.
- **Evidence:** `test_example_day_counts_breaks_as_office_time` gives 9.0 h, where 7.5 h is expected. `test_shift_break_minutes_not_subtracted`: the shift's `break_duration_minutes` = 60 is ignored.

### ATT-02 (P0): "Who's Here Now" drops anyone who has left once and come back

- **Where:** `services/onsite_service.py _employees_from_attendance` (lines 41-51) treats "check-in today and no check-out" as inside. After the first exit, `check_out_time` stays set, and a re-entry doesn't clear it.
- **Effect:** the on-site roster, the evacuation roll call and the dashboard count of people inside are wrong from the first lunch break onwards. In an evacuation, people really inside are missing from the list.
- **Evidence:** `test_onsite_roster_drops_person_after_first_return`: 1 on site after arriving, 0 after going out and coming back.

### ATT-03 (P0): Check-out cameras without a door line record anyone walking past as leaving

- **Where:** `face-recognizer/core/face_processor.py _event_sender` (lines 1276-1300) turns every recognized track on a CHECK_OUT camera into a CHECK_OUT, limited only by one per track and `EVENT_COOLDOWN_SECONDS` = 30.
- **Effect:** someone working near a check-out camera, or walking past it to the reception desk, gets a "departure" each time. The last sighting becomes the day's departure.
- **Evidence:** `test_checkout_camera_sighting_moves_departure`: sightings at 12:00 and 13:00 without leaving give check-out 13:00 and 4.0 h. A return at 13:05 is ignored.
- **Note:** door lines (`entrance_crossings`) fix the *direction* problem, but feed the same daily record, so ATT-01 and ATT-02 still apply.

### ATT-04 (P0): Events processed out of order give 0 hours

- **Where:** `apply_camera_event` only recalculates `work_hours` on a check-out.
- **Effect:** after a pipeline backlog or restart, a check-out processed before its check-in leaves `work_hours` = 0, even though both times are stored.
- **Evidence:** `test_late_arriving_checkout_leaves_work_hours_zero`.

### ATT-05 (P0 for sites with night shifts): Overnight shifts are split into two days with 0 hours each

- **Where:** `apply_camera_event` uses `event_time_local.date()` as the attendance date. `Shift.is_night_shift` is never read (`grep`: models and schemas only).
- **Effect:** a 22:00-06:00 shift becomes two records, one with only a check-in and one with only a check-out, each with 0 hours. Lateness for a night-shift arrival after midnight is measured against the *next* night's start, so 2.5 h late shows as on time.
- **Evidence:** `test_overnight_shift_split_into_two_days`, `test_night_shift_arrival_after_midnight_not_late`.

### ATT-06 (P0): Self-service check-in claims a face check that never happens

- **Where:** `frontend/src/pages/AttendanceMarking.jsx` lines 103-108 send `face_match_confidence: 0.98` and `liveness_verified: true` as fixed values; the code comment reads "the browser does no face matching". The webcam frame is captured but never sent. Location is optional, and the backend has no geofence (`services/attendance_service.py check_in` stores the client's values, lines 51-61).
- **Effect:** any employee with a login can check in from anywhere, and the record looks face-verified with 98% confidence and liveness. It's also limited to one check-in and one check-out per day (`ConflictError` "already checked in today").

### ATT-07 (P1): Lateness is defined two different ways

- `AttendanceRecord.late_minutes` subtracts the grace period: 09:20 with 15 min grace gives 5 min. The late-arrival notification (`attendance_service.py` lines 74-82) counts from the shift start: 20 min.
- **Evidence:** `test_late_minutes_exclude_grace_but_notification_includes_it`.

### ATT-08 (P1): Policies are stored but not applied
| Setting | Stored in | Used in calculations? |
|---|---|---|
| Break duration | `Shift.break_duration_minutes` | No |
| Night shift | `Shift.is_night_shift` | No |
| Overtime threshold | `Shift.overtime_threshold_hours` | Payroll report only (`reports_service.py` line 452), on the inflated `work_hours` |
| Working days | `Shift.working_days` | Absence notifications only |
| Holidays | `Holiday` | Access rules only. Not in attendance status or reports |
| Grace period | `Shift.grace_period_minutes` | Lateness only |
| Early departure | none | No |
| Half day / absent | `AttendanceRecord.status` values | Never set automatically; absence is computed on the fly in `api/manager/routes.py` (lines 152, 1689) |
| Camera "Check people out automatically after N h" | `Camera.auto_check_out_hours` (UI: `OrganizationCameras.jsx` line 1192) | **No:** no code reads it |
| Department-specific rules | none | No |

### ATT-09 (P1): Multiple cameras don't inflate totals, because there are no totals

- **Label cameras:** two check-in cameras recognizing the same person give two `PresenceEvent` rows and two floor-log rows (merged only per camera, `FloorLogService.record` lines 352-392). The daily record keeps the first check-in, so `work_hours` isn't inflated.
- **Door lines:** views of the same crossing from several cameras of one door are merged into one crossing (`entrance_service.py EntranceService.ingest` lines 582-627; `correlation_window_seconds`, default 10 s). Opposite directions become "needs review". Covered by `tests/test_entrance_crossings.py`.
- **Risk:** any future "count of entries" built naively on `PresenceEvent` or `FloorLog` *would* double-count. The interval calculation must use de-duplicated crossings.

### ATT-10 (P1): Correction and recalculation

- **Corrections:** the attendance change-request workflow exists (`services/attendance_change_request_service.py`) and recalculates `work_hours` with the same out − in rule.
- **Recalculation:** no job recalculates past days from the stored events. There's also no "close the day" job, so an employee who never leaves stays "inside" until midnight, then has a record with no check-out.

## 4.4 What is reliable today

- **First arrival** time per day, from a check-in camera or a door line, in the organization's timezone (`utils/org_time.py`).
- **Lateness** for day shifts, with the caveat in ATT-07.
- **The raw event timeline:** `PresenceEvent` rows with snapshots, door crossings with their review states, and floor logs. Reports and the UI don't use it yet.

## 4.5 Live data observed (read-only, 2026-12-23)

| Item | Value |
|---|---|
| Attendance records per day | 1056 on 12-18 (looks like a bulk import or seed), 25 on 12-21, 1 on 12-22, 0 on 12-23 |
| Employees with an enrolled face | "nikki": 1 of 12. "India IT Park": 0 of 12 |
| Employee sightings since 2026-12-22 08:54 UTC | none recognized, against 797 unknown-person sightings |

With almost nobody enrolled, no attendance can be produced from cameras on the live server. See [05](05-recognition-tracking.md).
