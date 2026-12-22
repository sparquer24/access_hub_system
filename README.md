# Access Hub

Visitor and attendance management with live face recognition from IP cameras.

| Folder | What it is |
|---|---|
| `access_hub/backend` | Flask API (Socket.IO, migrations, seed) |
| `access_hub/frontend` | React app, served by nginx, which is also the reverse proxy |
| `access_hub/qdrant-api` | FastAPI service for face embeddings / vector search |
| `face_recognition_mastercode` | Camera pipeline: `camera_manager` → `object_detector` → `face_recognizer` |
| `tools/` | Docker helpers, load and performance scripts |

Everything runs from the root `docker-compose.yml`.

## Setup

1. Copy `.env.example` to `.env` and fill in every required secret. Generate each with
   `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
2. Run `start.bat` (or `docker compose up -d`). On engines without a GPU (Kiri), `start.bat`
   adds `docker-compose.cpu.yml` automatically.
3. Seed roles, organizations and logins once with `seed.bat`. The passwords come from
   `SEED_SUPERADMIN_PASSWORD` / `SEED_USER_PASSWORD`; when those are empty, the seed prints
   random ones.
4. Open `https://<SERVER_NAME>`, or `http://<host>:3000` for plain HTTP.

After code changes, run `rebuild.bat`. It rebuilds every application image and restarts the stack.

**Linux (Ubuntu):** every `.bat` has a `.sh` twin: `./start.sh`, `./stop.sh`, `./rebuild.sh`,
`./seed.sh`, `./webcam.sh` (run `chmod +x *.sh` once, or call them with `bash start.sh`).
They add `docker-compose.cpu.yml` automatically when Docker has no NVIDIA runtime; set
`COMPOSE_CPU=true` or `false` in `.env` to force a mode. `webcam.sh` streams `/dev/video0`
(or the `/dev/...` path in `WEBCAM_DEVICE`) and needs `ffmpeg`.

### Linux server with a domain

1. Install Docker from Docker's apt repository (<https://docs.docker.com/engine/install/ubuntu/>);
   it includes Compose 2.24.4+ and buildx, which Ubuntu's own `docker.io` packages may lack.
   Then `sudo usermod -aG docker $USER` and log in again. With an NVIDIA GPU, also install the
   NVIDIA driver and the NVIDIA Container Toolkit (`sudo nvidia-ctk runtime configure --runtime=docker`).
2. DNS: `A` records pointing at the server's public IP for the app, API and docs hosts
   (`SERVER_NAME`, `API_SERVER_NAME`, `DOCS_SERVER_NAME`; e.g. `accesshub.sparquer.ai`,
   `api.accesshub.sparquer.ai`, `docs.accesshub.sparquer.ai`).
3. Open ports 80 and 443 in the cloud firewall / security group (and `sudo ufw allow 80,443/tcp`
   if ufw is on). Nothing else on the host may use them: `sudo ss -ltnp | grep -E ':(80|443) '`
   (stop a host nginx or apache with `sudo systemctl disable --now nginx apache2`).
4. `.env` on the server: `SERVER_NAME=<domain>`, `API_SERVER_NAME=api.<domain>`,
   `DOCS_SERVER_NAME=docs.<domain>`, `REACT_APP_API_BASE_URL=https://api.<domain>`,
   `ENVIRONMENT=prod`, `PLAIN_HTTP_PORT=127.0.0.1:3000`,
   `CORS_ORIGINS=` (empty; SERVER_NAME is always allowed), and fresh secrets. `prod` refuses to
   start with secrets shorter than 32 characters (database password: 16).
5. `./start.sh`, `./seed.sh` (first time), then `bash tools/issue_cert.sh you@example.com`.

## Network layout

nginx (`frontend` service) is the only public entry point. It can serve three hosts:

| Host | Serves |
|---|---|
| `SERVER_NAME` | the web app only |
| `API_SERVER_NAME` | the backend: `/api`, `/socket.io`, `/uploads` |
| `DOCS_SERVER_NAME` | Swagger UI (`/` redirects to `/api/docs/`) |

With `API_SERVER_NAME` / `DOCS_SERVER_NAME` empty, `SERVER_NAME` serves all of it (localhost,
LAN). `/api/internal/*` is never served publicly, except `/api/internal/lpr/event`.

| Port | Purpose |
|---|---|
| 80 | Let's Encrypt challenges; everything else redirects to HTTPS |
| 443 | HTTPS: React app, plus `/api`, `/socket.io`, `/uploads` proxied to the backend |
| 3000 | Same as 443 over plain HTTP (LAN, dev tunnels) |

Postgres (5432), Redis (6379), RabbitMQ (5672 / 15672), Qdrant (6333), qdrant-api (8000)
and the backend (5001) are published only on `BIND_ADDRESS`, which defaults to `127.0.0.1`.
Set `BIND_ADDRESS=0.0.0.0` only if another machine must reach them directly.

The nginx config is a template, `access_hub/frontend/nginx/templates/default.conf.template`,
filled in at container start from `SERVER_NAME`, `CLIENT_MAX_BODY_SIZE` and the backend
address. Changing those needs only `docker compose up -d frontend`, not a rebuild.

## HTTPS certificate

Until a certificate is issued, nginx serves a self-signed one for `SERVER_NAME`. To issue a
Let's Encrypt certificate, `SERVER_NAME` must be a public DNS name pointing at this server
(for example `203-0-113-10.sslip.io` for IP 203.0.113.10), and port 80 must be reachable:

```bash
bash tools/issue_cert.sh you@example.com     # Linux; reads SERVER_NAME from .env
```

On Windows, run the same certbot command by hand:

```bash
docker compose run --rm --entrypoint certbot certbot certonly --webroot -w /var/www/certbot \
  -d <SERVER_NAME> --cert-name <SERVER_NAME> --email you@example.com --agree-tos --no-eff-email
docker compose restart frontend
```

The `certbot` service renews certificates every 12 hours, and nginx reloads them on its own.
Certificates are kept in `access_hub/certbot/conf`, which git ignores.

## Cameras

Register cameras per organization in the web app (Organization > Cameras). `camera_manager`
runs every enabled camera; no compose change is needed per camera. For a local webcam, run
`webcam.bat` and register `rtsp://mediamtx:8554/webcam`.

Performance profiles:

- `docker-compose.cpu.yml`: CPU-only engines.
- `docker-compose.lowres.yml`: small machines.
- `.env`: individual values such as `MAX_FPS`, `DETECTOR_REPLICAS` and `MOTION_GATE_ENABLED`.

### Person tracking and alerts

Every person a camera sees gets a tracking ID (for example `CAM1a2b3c4d-MJ0K9Q-P000124`). The
ID lasts from entry to a confirmed exit, and it is unique across cameras and restarts. When
the person leaves, the face recognizer decides the visit's outcome:

| Outcome | Meaning | Alert |
|---|---|---|
| `recognized` | a registered face matched | the usual access-rule alerts only |
| `unknown` | a clear face, no match | one "Unknown person" alert per tracking ID |
| `spoof` | a face on a photo or screen | one spoof alert per tracking ID |
| `no_face` | a moving person, exit confirmed, the face never usable | one "Left without face seen" alert (warning) |
| `uncertain` | too short, not moving, recognition down, or the camera stopped | none |

Alerts appear in the web app only (alerts panel, bell, browser push for admins). Each alert is
stored once per camera, tracking ID and type: the database enforces this, so retries, restarts
and several recognizer workers never duplicate it. Finished visits are kept in
`person_tracking_sessions` for `PERSON_SESSION_RETENTION_DAYS` (default 90).

"Left without face seen" needs the person detector: set `PERSON_DETECTOR_ENABLED=true` on CPU
machines (the default `auto` turns it off there, and the recognizer logs a warning). A person
hidden for a moment keeps their tracking ID only if their shirt, pants, hair and skin colours
still match.

Settings (`.env`, face recognizer): `PERSON_SESSIONS_ENABLED`, `NO_FACE_ALERTS_ENABLED`,
`PERSON_MIN_FRAMES` / `PERSON_MIN_SECONDS` (to count as a person), `PERSON_EXIT_SECONDS` (how
long someone may be hidden), `PERSON_MIN_MOVE`, `PERSON_REJOIN_MAX_SHIFT`,
`PERSON_REJOIN_CLOTHES_SIMILARITY` / `PERSON_REJOIN_HEAD_SIMILARITY` (colour match on reconnect),
`PERSON_SESSION_RECORDS` (`all`, `no_face` or `off`), `SESSION_UNKNOWN_ALERTS`,
`SESSION_ALERTS_PER_CAMERA_MINUTE`. Each is described in `face-recognizer/config.py`.

## Backups

The `db_backup` service writes `backups/<db>_<Weekday>.dump` and `backups/<db>_month_<MM>.dump`.
To restore one:

```bash
docker compose exec -T postgres pg_restore -U <user> -d <db> --clean --if-exists < backups/<file>.dump
```

Face vectors can be rebuilt from stored photos with `access_hub/backend/scripts/reenroll_faces.py`.

## Tests

```bash
cd face_recognition_mastercode && python -m pytest tests/unit
cd access_hub/backend && python -m pytest tests
```

API documentation is served by the backend at `/api/docs/`.
