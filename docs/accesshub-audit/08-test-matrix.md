# 8. End-to-end test matrix

**Status key:**

- ✅ works as expected.
- ⚠️ partly works, or works only with the right configuration.
- ❌ wrong or missing.
- 🔍 not verifiable in this audit (needs real camera footage or a controlled load test).

**Evidence sources:**

- **E:** [evidence/audit_evidence.py](evidence/audit_evidence.py) (this audit).
- **B:** backend tests (`access_hub/backend/tests/`).
- **P:** pipeline tests (`face_recognition_mastercode/tests/unit/`).
- **L:** live server observation (read-only).
- **C:** code reading.

"Label camera" means a camera typed CHECK_IN or CHECK_OUT without an active door line. "Door line" means an active entrance configuration.

No scenario could be run end to end on real people. On the live server only 1 of 24 employees has an enrolled face, and none was recognized during the audit (REC-01, REC-02). Scenarios 1-8 and 11 are therefore verified at the logic level, by feeding events into the real code, not through cameras.

| # | Scenario | Expected | Actual | Status | Evidence |
|---|---|---|---|---|---|
| 1 | Employee enters | One entry at the time of entry; first arrival set | Door line: one ENTRY at capture time. Label camera: check-in at first sighting. | ✅ | B `test_crossing_into_the_inside_side_is_one_entry`, `test_attendance_uses_capture_time_not_processing_time`; P `test_entry_is_sent_once_with_the_capture_time_of_the_crossing`; E `test_example_day_...` |
| 2 | Employee exits | One exit; last departure set | Door line: correct. Label check-out camera: any sighting counts as an exit (ATT-03). | ⚠️ | B `test_crossing_out_is_one_exit`; E `test_checkout_camera_sighting_moves_departure` |
| 3 | Leaves and returns several times | 3 entries, 3 exits, 7 h 30 inside, 1 h 30 outside; present after each return | Events stored. Counts and time inside not computed; `work_hours` 9.0. Shown as not present after the first return. | ❌ | E `test_example_day_counts_breaks_as_office_time`, `test_onsite_roster_drops_person_after_first_return` |
| 4 | Employee stands near a door | No event | Door line: nothing (dead band, frames needed on each side). Label camera: recorded as an entry or exit. | ⚠️ | B `test_standing_at_the_entrance_gives_nothing`; P `test_standing_near_the_entrance_sends_nothing`; C `face_processor._event_sender` |
| 5 | Several employees enter together | One entry each | Door line: separate events per tracked face. Real crowded footage not measured. | ⚠️ 🔍 | B `test_two_employees_crossing_together_get_separate_events`; P `test_two_people_crossing_together_are_two_events` |
| 6 | Two cameras recognize the same employee | One entry; totals not inflated | Door line: views merged into one crossing; opposite directions go to review. Label cameras: first check-in kept, but two presence events and two floor-log rows. | ✅ door / ⚠️ label | B `test_two_opposite_cameras_one_crossing_one_attendance_event`, `test_late_second_view_after_recording_merges_instead_of_duplicating`, `test_conflicting_directions_from_two_cameras_are_uncertain` |
| 7 | Moves between rooms | Movement logged; no attendance event | CCTV-typed cameras log sightings only. A room camera typed CHECK_IN creates attendance. No room model or room-to-room transitions. | ⚠️ | C `direction_for_camera`, `_event_sender`; B `test_walking_around_inside_gives_nothing` |
| 8 | Moves between floors | Floor change visible; no attendance event | Sightings carry the camera location's floor text. No floor transitions or floor-wise staff presence. | ⚠️ | C `services/floor_log_service.py _camera_place`, `services/onsite_service.py` |
| 9 | Enters an unauthorized area | Alert at the zone's severity; no alert for permitted people | Works when the organization has Visitor Management or Access Control and the camera is in a zone. Zone settings UI added in PR #4. | ✅ | B `tests/test_access_rules.py` (39 tests); browser walk-through 2026-12-23 (PR #4) |
| 10 | Unknown person enters | One alert per incident | Alert raised. One per track and camera; repeated tracks give repeated alerts (≈ 80 an hour live). | ⚠️ | B `test_repeat_unknown_sightings_share_one_alert`, `test_new_alert_on_another_camera`; L ALR-01 |
| 11 | Face recognition temporarily fails | Crossing kept, identified later or reviewed | Identified within 8 s: recorded. Otherwise dropped silently; no review item. | ⚠️ | P `test_crossing_before_identification_is_sent_once_identified`, `test_crossing_never_identified_in_time_is_dropped` |
| 12 | Camera disconnects | Logged; administrator alerted after a threshold | Down alert once, after `CAMERA_DOWN_ALERT_MINUTES`; short outages not alerted | ✅ | B `test_camera_down_past_threshold_is_alerted_once`, `test_short_outage_is_not_alerted`; L 54 `stream_lost` in 24 h |
| 13 | Camera reconnects | Recovery notice once | Yes | ✅ | B `test_recovery_is_notified_once` |
| 14 | Server restarts | No lost or duplicated attendance; no stale footage counted | Services restart and watchdogs work. Frames older than 1.5 s dropped. Door crossings over 300 s late go to review. Label events processed out of order can zero `work_hours`. | ⚠️ | B `test_stale_footage_is_never_recorded_as_attendance`; E `test_late_arriving_checkout_leaves_work_hours_zero`; C compose `restart: unless-stopped` |
| 15 | Overnight shift | One shift record, 22:00-06:00, 8 h; lateness against that night's start | Two records with 0 h each; a 00:30 arrival counted as on time | ❌ | E `test_overnight_shift_split_into_two_days`, `test_night_shift_arrival_after_midnight_not_late` |
| 16 | Several breaks | Breaks subtracted; break durations reported | Not subtracted (even the shift's fixed break); no break report | ❌ | E `test_example_day_...`, `test_shift_break_minutes_not_subtracted` |
| 17 | Flexible hours | Core hours / minimum daily duration | No flexible-hours policy. Without a shift, no lateness is computed and time is the first-in to last-out span. | ❌ | C `models/shift.py`, `models/attendance.py late_minutes` |
| 18 | Two organizations with different layouts | Independent configuration, full isolation | Cameras, doors, zones, shifts per organization; door configs isolated. Statistics endpoints leak across organizations (SEC-01). | ⚠️ | B `test_two_orgs_with_opposite_roles_work_independently`, `test_org_b_cannot_read_or_change_org_a`; E `test_employee_reads_other_org_attendance_analytics` |
| 19 | Several offices under one organization | Per-office timezone, hours, policy, reporting | One timezone and one working-hours setting per organization; locations are flat text | ❌ | C `models/organization.py`, `models/location.py` (ORG-01) |
| 20 | Historical attendance corrected or recalculated | Audited corrections; recalculation from events after a rule change | Change-request workflow exists (no tests found). Direct edits not audited. No recalculation job. | ⚠️ | C `services/attendance_change_request_service.py`; SEC-07, ATT-10 |

## 8.1 Existing automated test coverage (baseline)

| Suite | Command | Result (2026-12-23) |
|---|---|---|
| Backend (`access_hub/backend/tests`, 25 files) | `python -m pytest tests -q` | See [09 §9.4](09-recommendations-roadmap.md#94-regression-testing-requirements) |
| Audit evidence (13 tests) | `python -m pytest ../../docs/accesshub-audit/evidence/audit_evidence.py -q` | 13 passed (3 consecutive runs) |
| Pipeline (`face_recognition_mastercode/tests/unit`) | `python -m pytest tests/unit -q --ignore=tests/unit/test_face_align.py` | 672 passed, 5 skipped. Without the `--ignore` it stops at collection (see below). |

**Gaps in automated coverage:**

- Attendance calculation (`attendance_event_service.py`, `attendance_service.py`): no backend test file covers it.
- The on-site roster (`onsite_service.py`).
- Shift rules (break, night, overtime) and reports (`reports_service.py`, `api/reports/routes.py`).
- The statistics endpoints (`api/stats/routes.py`) for non-admin roles. Only the org-admin refusal is touched, in `test_org_accounts.py` / `test_demo_onboarding.py`.
- The attendance change-request workflow.
- Pipeline test isolation: `tests/unit/test_face_align.py` loads `face_align.py` by file path, and that module's `from config import ...` only resolves if another test has already put `face-recognizer/` on `sys.path`. Run alone or first, the whole suite stops at collection, so CI can't run it as-is.
- Frontend: 12 test files covering payments, onboarding, alerts, notifications, the private route and utilities. None for attendance, cameras, door lines or zones.
