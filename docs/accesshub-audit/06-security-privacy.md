# 6. Security and privacy

**Verdict:** the foundations are good. Org admins are confined to their organization on every query, the pipeline API needs a service key and is blocked at nginx, camera URLs are masked in API responses, and services listen on localhost only. Five gaps need fixing before production: two cross-organization data leaks through statistics endpoints, weak secrets on the running server, no brute-force protection on login, no audit trail for attendance edits, and indefinite retention of biometric data.

## 6.1 Findings

### SEC-01 (P0): Any logged-in user can read another organization's attendance analytics

- **Where:** `app/api/stats/routes.py`:
  - `analytics_attendance` (`GET /api/analytics/attendance`, line 257);
  - `organization_analytics` (`GET /api/stats/organization-analytics`, line 295).
- **Cause:** both take `organization_id` from the query string and only require a login. There's no permission check and no `scoped_organization_id()`. The global org scope (`middleware/org_admin.py`) applies only to `org_admin` / `admin`, so an employee, manager, team lead or security user is not limited.
- **Evidence:**
  - `test_employee_reads_other_org_attendance_analytics`: an *employee* of org A gets org B's summary, daily series and department and employment-type distributions (HTTP 200).
  - `test_employee_reads_other_org_organization_analytics`: HTTP 200.
  - Control: `test_employee_cannot_read_other_org_attendance_list` shows the attendance list route itself correctly refuses (403).
- **Fix:** call `scoped_organization_id(request.args.get('organization_id'))` and require `analytics:read`. Apply the same check to every route under `app/api/stats/`.

### SEC-02 (P1): Platform-wide statistics are open to non-admin roles

- `GET /api/stats/overview` and `/api/stats/visitors/count` are refused to org admins (`bind_admin_scope`, line 30) but not to employees, managers, team leads or security.
- They return totals across *all* organizations: organizations, employees, face embeddings, cameras online, presence events.
- **Evidence:** `test_employee_reads_platform_wide_stats`: HTTP 200 with `organizations.total = 2`.
- **Fix:** super admin only.

### SEC-03 (P1): Employees can read every colleague's attendance

- `GET /api/v2/attendance` (`app/api/attendance/routes.py list_attendance`) is scoped to the organization but not to the caller. The live `employee` role has `attendance: [create, read]`.
- **Evidence:** `test_employee_lists_colleagues_attendance`.
- **Fix:** for the `employee` role, force `employee_id` to the caller's own. Limit `team_lead` / `manager` to their team if that's the policy.

### SEC-04 (P0 for production): The running server uses weak secrets

- **Evidence:** the backend log at start-up (2026-12-23 12:07 UTC) reports `Weak or missing secrets: SECRET_KEY, JWT_SECRET_KEY, INTERNAL_SERVICE_KEY, POSTGRES_PASSWORD` (`app/utils/security_config.py`).
- **Effect:** with a weak `JWT_SECRET_KEY`, tokens can be forged. With a weak `INTERNAL_SERVICE_KEY`, anyone who reaches the backend directly (not through nginx) can post attendance events.
- **Fix:** generate long random values for production. The project keeps one root `.env`; the template `.env.example` currently holds real values and must never be committed.

### SEC-05 (P1): No protection against password guessing

- **Where:** `app/api/auth/routes.py login`. No rate limit, no lockout and no delay after failed attempts. Rate limiting exists only for public event routes (`api/event_management/public_routes.py`).
- **Fix:** per-IP and per-account limits (e.g. `flask-limiter`, which is free) plus a temporary lockout.

### SEC-06 (P0): Self-service attendance is unverified but recorded as face-verified
See ATT-06 in [04](04-attendance-accuracy.md). This is both an integrity and a security issue: `face_match_confidence` and `liveness_verified` come from the client and are stored as given.

- **Fix:** ignore both fields from browsers. Store `source = 'web'`. Optionally require a server-side face match of the captured frame and a geofence radius per site.

### SEC-07 (P1): Attendance edits and deletions are not audited

- `PUT` and `DELETE /api/v2/attendance/<id>` (`attendance:update` / `attendance:delete`) change or remove records without an `AuditLog` entry. The live `manager` and `team_lead` roles both have `attendance:update`, for every employee of the organization.
- **What is audited today:** access-rule changes (`api/access_rules/routes.py` line 51), sign-in accounts (`api/users/routes.py`, `api/legacy/users.py`), and event registrations and payments.
- The attendance change-request workflow does keep a history, but direct edits bypass it.
- **Fix:** audit old and new values for every attendance write. Consider requiring a change request for edits by non-admins.

### SEC-08 (P1): Biometric data is kept indefinitely
| Data | Kept until | Where |
|---|---|---|
| Event snapshots (floor logs, presence events, alerts) | Forever: `SNAPSHOT_RETENTION_DAYS` is not set (default 0 = keep) | `services/snapshot_retention_service.py` line 23 |
| Enrollment photos of a deleted (soft-deleted) employee | Forever, kept for reactivation | `utils/face_index.py on_employee_reactivated`, `services/employee_service.py delete_employee` |
| Enrollment photos after a *hard* delete | Orphaned: `images` rows are polymorphic (`entity_type`, `entity_id`) and are not deleted with the employee | `services/employee_service.py` lines 233-236 |
| Face vectors of a deleted employee | Removed (background) | `utils/face_index.py on_employee_removed` |
| Annotated frames on disk | 5,000 files (`ANNOTATED_MAX_FILES`); no age limit (`ANNOTATED_MAX_AGE_DAYS` 0) | `face-recognizer/config.py` |
| Camera logs | 30 days | `.env CAMERA_LOG_RETENTION_DAYS=30` |

- **Fix:** set a retention period per organization, add a "forget this person" action that removes photos, snapshots and vectors, and document the lawful basis and retention in the product (DPDP Act 2023 in India, GDPR where applicable).

### SEC-09 (P3 today): Cross-organization camera sharing would expose people to another tenant
See REC-03; today the sharing is intentional: the owner registered them twice to test load balancing (confirmed 2026-12-23). With the same stream in two organizations, each one stores face snapshots of the other's staff and visitors.

### SEC-10 (P2): Camera passwords are stored in plain text

- `cameras.source_url` holds `rtsp://user:password@host`. API responses mask it (`models/camera.py` line 120, `source_url_masked`), and the internal API returns it only with the service key.
- The database and its backups hold the passwords in clear.
- **Fix:** encrypt the credentials at rest (e.g. Fernet with a key from `.env`).

### SEC-11 (P2): Internal services trust the Docker network

- Redis has no password (`redis-server --appendonly yes`). Qdrant has no API key. qdrant-api has no authentication on enrollment or deletion (`access_hub/qdrant-api/app/api/endpoints.py`).
- All are bound to `127.0.0.1` (`BIND_ADDRESS=127.0.0.1`), so the exposure is limited to the host and its containers.
- **Fix:** add a Redis password and a Qdrant API key before running on a shared host.

### SEC-12 (P3): Debug endpoint

- `GET /api/debug/token` (`app/api/stats/routes.py` line 483) echoes the caller's own JWT claims and returns exception text on failure.
- Low risk, but it should not exist in production.

## 6.2 What was verified as working
| Control | Evidence |
|---|---|
| Org admins confined to their organization on every query and write | `middleware/org_admin.py`; `tests/test_org_accounts.py` |
| Attendance list refuses another organization | `test_employee_cannot_read_other_org_attendance_list` (403) |
| Manual check-in limited to oneself (staff) or own organization (admins) | `api/attendance/routes.py _guard_employee` |
| Pipeline events limited to the camera's organization | `api/internal/routes.py` lines 250-259; `tests/test_internal_events.py` |
| `/api/internal/*` not reachable through the public web server | `frontend/nginx/snippets/internal-api.conf` |
| Stream URLs write-only in the API; SSRF checks on stream URLs | `api/cameras/routes.py`; `services/camera_service.py _check_stream_url`; `tests/test_camera_security.py` |
| Database, Redis, RabbitMQ, Qdrant and backend ports bound to localhost | `docker-compose.yml` port mappings; `.env BIND_ADDRESS=127.0.0.1` |
| Passwords hashed (bcrypt) | `app/extensions.py`, `services/auth_service.py` |

## 6.3 Not verified

- TLS configuration and certificate renewal on the public deployment (the live server here is a local Windows/Kiri machine).
- Backup encryption and off-site storage (`db_backup` container).
- Session expiry and refresh-token revocation behaviour.
