# AccessHub audit: office presence, movement and attendance

| | |
|---|---|
| **Date** | 2026-12-23 |
| **Code audited** | branch `feature/cctv-night-vectors`, commit `67ad7a5` (PR #4), the version running on the live server |
| **Type** | Audit only: no application code, database records, camera settings or running services were changed |

## Executive summary

**The question:** can AccessHub tell who is in the office, when they arrived and left, how often they went out and came back, and how long they were inside?

**Answer: not yet.** It knows when someone first arrived. It does not count entries and exits, does not add up time inside, and from the first lunch break its "Who's Here Now" list is wrong. Today's "hours worked" is simply last exit minus first entry. In the audit's reference day (in 09:00, out 11:00, in 11:30, out 13:00, in 14:00, out 18:00), AccessHub reports **9 h worked**, where 7 h 30 min inside is correct. It also shows the person as **not on site** after their first return.

**The good news is that the hard part is in place.** The system already stores every individual entry, exit and sighting with a photo. Its door-line feature turns camera views into reliable, de-duplicated entry/exit crossings, with validation and a review queue. Organization admins are isolated, camera health alerts work, and face enrollment has proper quality checks. What's missing is a calculation layer: presence sessions built from those events, and daily totals derived from them. Section [09](09-recommendations-roadmap.md) proposes it as about 3-4 weeks of work, without a rewrite.

**On the live server today, no attendance can be produced from cameras for operational reasons:**

- only 1 of 24 employees has an enrolled face;
- only 4% of detected faces are clear enough to be matched.

Neither needs code to fix, but administrators currently have no screen that shows them. (The same two cameras are also registered in both organizations; that is intentional: the owner registered them twice to test load balancing (confirmed 2026-12-23), so it is recorded as information, not a fault. See REC-03.)

## Findings at a glance

| Priority | Count | Most important |
|---|---|---|
| **P0, Critical** | 9 | Time inside wrong (ATT-01); present-now wrong after a return (ATT-02); check-out cameras log passers-by as leaving (ATT-03); out-of-order events give 0 h (ATT-04); night shifts broken (ATT-05); web check-in pretends to verify faces (ATT-06); any logged-in user can read another organization's attendance analytics (SEC-01); weak secrets on the running server (SEC-04); almost no faces enrolled (REC-01, operational) |
| **P1, High** | 17 | Policies stored but not applied (breaks, night shift, holidays, auto check-out); no audit of attendance edits; biometric data kept forever; unknown-person alert flood (≈ 80 an hour); detection on CPU ≈ 12× short of the 10-camera target; flat office model (one timezone per organization) |
| **P2, Medium** | 13 | Door-line editor guidance, three overlapping "direction" settings, no per-camera recognition health, legacy placeholder screens, missing movement and break reports |
| **P3, Low** | 6 | Duplicate middleware packages, unused legacy services, a debug endpoint; the deliberate double camera registration (REC-03, SEC-09, PERF-02: load test, not a fault) |

The full list, with sources and evidence, is in [03-findings.md](03-findings.md).

## What works well

- **Door lines:** direction-based crossings, with a dead band so standing at the door doesn't count. Views from several cameras of one door are merged; conflicting or stale crossings go to review; a configuration must be validated before it's activated. There are 39 backend and 22 pipeline tests for it.
- **Isolation for org admins:** enforced on every database query and write.
- **Pipeline API:** limited to the camera's own organization.
- **Camera health:** down and recovery alerts, grouped per organization and safe across restarts.
- **Face enrollment:** several angles, pose and sharpness checks, outlier removal, duplicate-identity check.
- **Pipeline robustness:** stall watchdogs, bounded frame queues (no stale backlog), automatic container restarts.
- **Restricted-area / red-zone rules:** a working engine with tests. Its settings screens were added in PR #4.

## Reading order

| # | Section | Covers brief items |
|---|---|---|
| 1 | [Architecture and data flow](01-architecture.md) | 2. Complete system architecture; 13. Backend, database and API architecture |
| 2 | [Feature inventory](02-feature-inventory.md) | 3. Existing feature inventory; 4. Working; 5. Partially implemented; 6. Missing functionality |
| 3 | [Findings register](03-findings.md) | 7. Critical bugs; 8. Database and backend findings; 9. Frontend and UI/UX findings; alerts; reports |
| 4 | [Attendance accuracy](04-attendance-accuracy.md) | 10. Attendance accuracy assessment |
| 5 | [Face recognition and tracking](05-recognition-tracking.md) | 11. Face recognition and tracking assessment |
| 6 | [Security and privacy](06-security-privacy.md) | 12. Security and privacy assessment |
| 7 | [Performance](07-performance.md) | 13. Performance assessment |
| 8 | [End-to-end test matrix](08-test-matrix.md) | 14. End-to-end test matrix (20 scenarios) |
| 9 | [Recommendations and roadmap](09-recommendations-roadmap.md) | 15. Prioritized recommendations; 16. Roadmap; 17. Dependencies; 18. Regression testing requirements |
| — | [evidence/audit_evidence.py](evidence/audit_evidence.py) | Reproducible evidence: 13 tests on the real code |

## Method

1. **Code reading** of the backend (`access_hub/backend/app`), the frontend (`access_hub/frontend/src`), the camera pipeline (`face_recognition_mastercode`), qdrant-api and `docker-compose.yml`.
2. **Evidence tests** ([evidence/audit_evidence.py](evidence/audit_evidence.py)): 13 scenarios run through the real services and HTTP routes, on the backend's own test fixtures (in-memory SQLite). They assert today's behaviour, so a passing test confirms a finding. Run them with:
   ```
   cd access_hub/backend
   python -m pytest ../../docs/accesshub-audit/evidence/audit_evidence.py -q -s -p no:cacheprovider
   ```
3. **Read-only observation of the live server** (Kiri Docker engine) on 2026-12-23 between 09:30 and 12:25 UTC:
   - `SELECT` queries through the backend container;
   - container logs, `docker stats` and RabbitMQ queue listings.
4. **The existing automated tests**, run in isolation.

## Test baseline

| Suite | Result (2026-12-23) | Notes |
|---|---|---|
| Backend `access_hub/backend/tests` | **408 passed, 13 skipped, 1 failed** (5 min 30 s) | The failure, `test_onboarding.py::test_pdf_normalization`, comes from the local test environment, which lacks `pypdfium2`. It's listed in `requirements.txt` and isn't a code fault. |
| Audit evidence | **13 passed**, three consecutive runs | |
| Pipeline `face_recognition_mastercode/tests/unit` | **672 passed, 5 skipped** (43 s), with `test_face_align.py` left out | Run as-is, the suite stops at collection: `test_face_align.py` loads `face-recognizer/services/face_align.py` by file path, and that module imports `config`, which only resolves when another test has already put `face-recognizer/` on `sys.path`. The fault dates back to the initial commit (217130e). It is a test-isolation fault, not an app fault; see the gaps in [08-test-matrix.md](08-test-matrix.md). |

## Limits of this audit (unverified assumptions)

- **No real-person end-to-end runs.** Nobody was recognized on the live cameras during the audit (REC-01, REC-02), so the scenarios were verified by feeding events into the real code, not by people walking through doors.
- **No load test.** The audit rules forbid stressing the running system. CPU figures are passive samples; the detector's cost may include idle thread spin.
- **Frontend:** reviewed in the code, plus the browser walk-through of the Cameras tab done for PR #4. Other screens were not clicked through.
- **Live data:** the 1,056 attendance records on 2026-12-18 look like an import or seed; their origin wasn't checked. The alert counts cover only 09:31-12:22 UTC.
- **Not examined:** TLS, certificate renewal, backup encryption and off-site copies, token expiry and revocation, LPR, events and visitor flows (outside the attendance brief).
- **Earlier measurement:** the face-size measurement of the lobby camera (eyes 10-15 px apart) is from 2026-12-22, not repeated here.
