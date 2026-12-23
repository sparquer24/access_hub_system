# 9. Recommendations, roadmap, dependencies and regression testing

**Status (2026-12-23):** Phase 0 code items were approved and implemented on branch `fix/audit-phase-0` (not deployed, not yet committed). Everything else in this section is still a proposal.

| # | Status | Where |
|---|---|---|
| R1 | Done: `analytics:read` + own organization on `/api/analytics/attendance` and `/api/stats/organization-analytics`; `/api/stats/overview` and `/api/stats/visitors/count` super admin only | `api/stats/routes.py` |
| R2 | Not done: operations (new secrets need a restart) | `.env` on the server |
| R3 | Partly done: browser face-match / liveness values are ignored and web check-ins are stored unverified, with `device_info.source = 'web'`. The per-organization switch and the geofence are still open. | `services/attendance_service.py`, `pages/AttendanceMarking.jsx` |
| ATT-04 | Done (pulled forward from R9): earliest check-in wins, and work hours are recomputed whichever event arrives second | `services/attendance_event_service.py` |
| R4 | Done: the `employee` (and `visitor`) role reads only its own attendance; the organization summary is refused. Team leads and managers keep organization-wide access (a policy choice). | `api/attendance/routes.py` |
| R5 | Done: 10 wrong passwords lock an account for 15 minutes (`LOGIN_MAX_FAILURES`, `LOGIN_LOCKOUT_SECONDS`), plus 60 attempts per IP per 5 minutes; no new dependency | `utils/login_guard.py`, `api/auth/routes.py`, `api/legacy/auth.py` |
| R6 | Not done: left alone because it changes the camera form (owner asked that camera configuration be left untouched) | — |
| R7 | Done: "Worked" relabelled "First in to last out" | attendance detail, calendar, analytics, manager dashboard |
| R8 | Partly done: non-critical notifications capped at `ALERT_NOTIFY_MAX_PER_HOUR` (30) per organization per hour, with one "paused" notice; critical alerts always notify. `info` alerts still notify, because crowd mode raises person-only sightings as `info` on purpose (`test_demo_onboarding`, `test_internal_events`). | `services/floor_log_service.py` |
| R9-ops | Not done: operations | — |

Regression tests: `access_hub/backend/tests/test_audit_phase0.py` (19 tests).

Sizes are rough estimates for one developer who knows the codebase:

- **S:** up to 1 day.
- **M:** 2-5 days.
- **L:** 1-2 weeks.

The existing design should be kept and extended; no rewrite is needed. The event capture (door crossings, presence events with snapshots, floor logs) is sound. What's missing is the layer that turns those events into presence sessions and daily totals.

## 9.1 Prioritized recommendations

### Phase 0: Stop the damage (independent quick fixes, about 1 week in total)

| # | Fixes | Recommendation | Size |
|---|---|---|---|
| R1 | SEC-01, SEC-02 | Scope every `api/stats/*` route with `scoped_organization_id()` and a permission (`analytics:read`); platform totals for super admins only | S |
| R2 | SEC-04 | Production secrets: long random `SECRET_KEY`, `JWT_SECRET_KEY`, `INTERNAL_SERVICE_KEY`, `POSTGRES_PASSWORD` (operations, no code) | S |
| R3 | ATT-06, SEC-06 | Ignore `face_match_confidence` / `liveness_verified` from browsers. Store the source (`web`). Add a per-organization switch to allow or forbid web check-in. Optional geofence radius per site. | S-M |
| R4 | SEC-03 | Employees list only their own attendance | S |
| R5 | SEC-05 | Login rate limit and temporary lockout (`flask-limiter`, free) | S |
| R6 | UX-01 | Remove the four no-op camera settings from the form (auto check-out returns properly in R12) | S |
| R7 | UX-02 | Relabel "Worked X h" as "First in to last out" until R9 ships | S |
| R8 | ALR-01 (part) | Don't notify `info` alerts; cap notifications per organization per hour | S |
| R9-ops | REC-01, UX-03 | **Operations, no code:** enroll every employee; redraw door lines at face height across the doorway and validate them with the Test tab | — |

### Phase 1: Correct attendance (the core business objective, about 3-4 weeks)

| # | Fixes | Recommendation | Size |
|---|---|---|---|
| R9 | ATT-01, ATT-02, ATT-04, ATT-09 | **Presence sessions** (details below). New table `presence_sessions(employee_id, organization_id, entered_at, exited_at, entry_ref, exit_ref, closed_reason)`, built from de-duplicated door crossings. A single, order-independent `recompute_day(employee, business_day)` rebuilds the sessions and the daily totals from the stored events after every event. New columns on `AttendanceRecord`: `entries`, `exits`, `inside_minutes`, `outside_minutes`, `last_state`. "Present now" = an open session. | L |
| R10 | ATT-05, ATT-07 | **Business day from the shift.** An event belongs to the shift window it falls in (night shift: 22:00 one day to 06:00 the next = one day). One lateness definition: minutes after shift start, with the grace period deciding only whether it counts as late. | M |
| R11 | ATT-03 | **Door lines as the only source of exits.** Without a door line, check-out cameras record sightings only, or "last seen near exit" which a later sighting inside cancels. Migration path: keep label behaviour per camera until its door line is active (already how `entrance_active` works). | M |
| R12 | ATT-08, ATT-10, UX-01 | **Day-close job.** At shift end + N hours: close open sessions (flagged "auto check-out"); mark absent / half day / holiday / on leave using `working_days`, `Holiday` and approved leave. | M |
| R13 | ATT-08 | **Paid time separate from presence.** Paid = time inside − unpaid breaks per policy (fixed break or measured outside time); overtime over threshold; early departure before shift end − grace. | M |
| R14 | SEC-07, ATT-10 | Audit every attendance write (old and new values). Add a recalculation action (one employee, one day range, or an organization after a policy change) that reruns `recompute_day` and records an audit entry. | M |
| R15 | RPT-01, UX-02, UX-08 | Reports and UI: time inside / outside, entries / exits, breaks, early departure, an entry-exit history export, a "not arrived yet" list, staff by floor, and live updates of the attendance views (Socket.IO event on recompute). | L |

**Presence-session rules (R9) to agree before building:**

- **Entry and exit:** an entry opens a session and an exit closes it.
- **Two entries in a row:** keep the first, and flag the day for review (missed exit).
- **Two exits in a row:** keep the last, and flag it (missed entry).
- **Sessions:** a session never spans business days; the day-close job (R12) closes it.
- **Several cameras on one door:** their views are already one crossing (existing merge).
- **Short gaps:** gaps shorter than N minutes (e.g. 2) between an exit and the next entry are ignored, because a door camera can see someone step out and back.
- **Label cameras** (until R11): treat an IN after an IN as "still inside", and never infer an exit from a sighting.

### Phase 2: Make recognition visible and dependable (in parallel with Phase 1, about 2-3 weeks)

| # | Fixes | Recommendation | Size |
|---|---|---|---|
| R16 | UX-05, REC-01 | Enrollment coverage on the organization page and the employee list ("11 of 12 without a face"), with a one-click link to enrollment | S |
| R17 | UX-06, ALR-02, PERF-03 | Per-camera recognition health: the recognizer publishes its per-minute counts (faces, judged, embedded, confirmed) per camera to Redis. The camera page shows them, and an alert fires when an online camera confirms nobody for N hours during working hours. | M |
| R18 | TRK-01 | Keep unidentified door crossings as their own status, counted per door and reviewable with the snapshot, instead of dropping them after 8 s | M |
| R19 | UX-03, UX-04 | Door-line editor: face-height guidance, warn when an area covers both sides of a line, show the dead band. Make the door the only place direction is set, and show the camera type as derived. | M |
| R20 | ALR-01 | Group unknown sightings into incidents (person-likeness plus time window, using the recognizer's re-ID); one notification per incident; daily digest | M |
| R21 | ORG-02 | Warn and ask for confirmation when a stream URL is already used, within or across organizations (deliberate shared registrations, like today's load test, stay possible) | S |

### Phase 3: Scale, structure and privacy (about 4-6 weeks)

| # | Fixes | Recommendation | Size |
|---|---|---|---|
| R22 | PERF-01, PERF-02 | **Offline** detector benchmark on recorded site clips: CPU seconds per frame and recognition rate for the current model, the substream, SCRFD / YuNet ONNX, and fewer frames per second for non-door cameras. Adopt the cheapest option that keeps the recognition rate. | M-L |
| R23 | ORG-01 | Sites (offices) as entities with their own timezone, working hours, holidays and policy; buildings / floors / rooms as structured entities; cameras and doors belong to a site | L |
| R24 | SEC-08 | Retention per organization (snapshots, photos of former employees, annotated frames); "forget this person" removing vectors, photos and snapshots; delete images on hard delete | M |
| R25 | SEC-10, SEC-11 | Encrypt camera credentials at rest; passwords for Redis and Qdrant; a service key on qdrant-api | M |
| R26 | ALR-03 | Attendance-anomaly alerts: missing check-out, inside long after shift, entry outside hours, unusual repeated exits | M |
| R27 | UX-07, BE-01, BE-02, SEC-12 | Remove legacy pages, routes, blueprints, the duplicate middleware package, the unused celery / alert-handler parts and the debug endpoint | M |

## 9.2 Roadmap

```
Week   1     2     3     4     5     6     7     8     9     10
P0    [R1-R8 + ops R9-ops]
P1          [R10 business day][R9 presence sessions ......][R11][R12][R13][R14][R15 ......]
P2          [R16][R17 ......][R18][R19 ....][R20 ....][R21]
P3                                        [R22 benchmark ..][R23 sites .........][R24][R25][R26][R27]
```

**Release gates:**

- **After Phase 0:** no known cross-tenant leak; web check-ins honest; all staff enrolled; door lines validated on site.
- **After Phase 1:** the reference day computes 3 entries / 3 exits / 7 h 30 inside, and the on-site list is correct after returns. **Minimum for production attendance.**
- **After Phase 2:** administrators can see and fix recognition problems themselves.
- **After Phase 3:** multi-site customers and the 10-camera target.

## 9.3 Dependencies

| Task | Depends on | Why |
|---|---|---|
| R9 presence sessions | R10 business day | Sessions are grouped by business day; building them on calendar days first would mean redoing them |
| R12 day-close job | R9, R10 | Closes sessions per business day |
| R13 paid time | R9, R10 | Needs time inside and the shift window |
| R14 recalculation | R9, R10, audit part of R14 | Recompute must be the same function the live path uses, and must be audited |
| R15 reports / UI | R9, R13 | Shows the new figures |
| R11 door-line-only exits | R18, plus door lines configured and validated on each site | Otherwise exits disappear silently |
| R17 health alert (ALR-02) | R17 metrics | The alert reads them |
| R20 alert incidents | R16 (coverage) | Unenrolled staff must not be treated as strangers |
| R26 anomaly alerts | R9, R12 | Anomalies are defined on sessions |
| R23 sites | none, but R10 / R12 should take the timezone from a function, so sites can provide it later | Avoid reworking the business-day code |
| R22 benchmark | recorded clips from the site | No load tests on the live server |
| Phase 0 security items | none | Can ship immediately, independently |

## 9.4 Regression testing requirements

**Baseline (2026-12-23):**

- **Backend suite:** `access_hub/backend/tests`, run with `python -m pytest tests -q`. Result: see the note at the end of this file.
- **Audit evidence:** `docs/accesshub-audit/evidence/audit_evidence.py`, 13 passed. The tests assert *today's* behaviour.
- **Pipeline:** `face_recognition_mastercode/tests/unit` (including 22 door-line tests in `test_entrance_monitor.py`) gave 672 passed and 5 skipped on 2026-12-23, with `test_face_align.py` left out. Run as-is, it stops at collection, because that file loads `face_align.py` by path and the module's `from config import ...` only resolves when another test has put `face-recognizer/` on `sys.path`. Fix that test's path setup first so the suite runs whole in CI.

**Required for every change in this roadmap:**

1. **All existing suites stay green:** backend, pipeline, frontend (`npm test`), and the production build (`react-scripts build`).
2. **Flip the evidence tests.** Move them into `access_hub/backend/tests/` with the *correct* expectations as each fix lands:

   | Evidence test | Expected after the fix |
   |---|---|
   | `test_example_day_counts_breaks_as_office_time` | 3 entries, 3 exits, 450 min inside, 90 min outside |
   | `test_onsite_roster_drops_person_after_first_return` | 1 on site |
   | `test_late_arriving_checkout_leaves_work_hours_zero` | 540 min |
   | `test_overnight_shift_split_into_two_days` | 1 business day, 480 min |
   | `test_night_shift_arrival_after_midnight_not_late` | late 150 min |
   | `test_checkout_camera_sighting_moves_departure` | no exit from a sighting |
   | `test_employee_reads_other_org_*` | 403 |
   | `test_employee_reads_platform_wide_stats` | 403 |
   | `test_employee_lists_colleagues_attendance` | own records only |

3. **New tests for presence sessions:**
   - two cameras on one door (one crossing);
   - conflicting directions (review, no session change);
   - stale footage (review);
   - entry then entry (flag);
   - exit then exit (flag);
   - short step-out below the gap threshold;
   - a session crossing the business-day boundary;
   - day-close auto check-out;
   - holiday, leave and weekly-off status;
   - out-of-order event arrival (any order of the same events gives the same totals);
   - recalculation idempotence (running twice changes nothing).
4. **Time-zone tests:** an organization at UTC+05:30 and one at a negative offset; events around local midnight.
5. **Isolation tests:** every new endpoint is called as each role (super admin, org admin, manager, team lead, security, employee) against its own and another organization.
6. **Pipeline:** the unidentified crossing is stored (R18), the health metrics are published (R17), and replay tests on recorded clips compare the recognition rate before and after any detector or threshold change (R22).
7. **On-site acceptance per door before activating:**
   - enter and leave alone;
   - two people together;
   - stand in the doorway for 10 s;
   - step out and back;
   - walk past without crossing;
   - repeat in low light.
   Record the results in the door's Test tab.

> **Backend suite result for this audit:** see [README](README.md#test-baseline). It was run on 2026-12-23 in an isolated virtual environment against SQLite in memory.
