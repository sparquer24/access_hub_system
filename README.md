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

**Database tables** come only from the Alembic migrations in `access_hub/backend/migrations`.
The backend runs them every time it starts (`flask db upgrade`). To create or update the tables
without starting the app, run `migrate.bat` / `./migrate.sh`; `check_db.bat` / `./check_db.sh`
reports the migration version, any missing table or column, and whether the seed has run.
Inside the backend container, `python manage.py init-db` runs the same migrations and
`python manage.py reset-db` deletes everything and rebuilds it. Don't use `db.create_all()`:
it can't build this schema, and Alembic can't upgrade the tables it makes.

**Linux (Ubuntu):** every `.bat` has a `.sh` twin: `./start.sh`, `./stop.sh`, `./rebuild.sh`,
`./seed.sh`, `./migrate.sh`, `./check_db.sh`, `./webcam.sh` (already executable; on an older
copy run `chmod +x *.sh` once, or call them with `bash start.sh`).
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
   if ufw is on). Check what already uses them: `sudo ss -ltnp | grep -E ':(80|443) '`. If the
   host's own nginx serves other sites there, keep it and follow "Shared server" below instead
   of step 5's `issue_cert.sh`.
4. `.env` on the server: `SERVER_NAME=<domain>`, `API_SERVER_NAME=api.<domain>`,
   `DOCS_SERVER_NAME=docs.<domain>`, `REACT_APP_API_BASE_URL=https://api.<domain>`,
   `ENVIRONMENT=prod`, `PLAIN_HTTP_PORT=127.0.0.1:3000`,
   `CORS_ORIGINS=` (empty; SERVER_NAME is always allowed), and fresh secrets. `prod` refuses to
   start with secrets shorter than 32 characters (database password: 16).
5. `./migrate.sh` (creates the tables and checks them), `./start.sh`, `./seed.sh` (first time),
   then `bash tools/issue_cert.sh you@example.com`.

`start.sh`, `rebuild.sh` and `migrate.sh` first check that every host port the stack publishes
is free, and name the `.env` variable to change for each one that is taken (`HTTP_PORT`,
`HTTPS_PORT`, `PLAIN_HTTP_PORT`, `POSTGRES_HOST_PORT`, `REDIS_HOST_PORT`, `RABBITMQ_HOST_PORT`,
`RABBITMQ_UI_HOST_PORT`, `QDRANT_HOST_PORT`, `MEDIAMTX_HOST_PORT`, `QDRANT_API_HOST_PORT`, `BACKEND_HOST_PORT`).

### Shared server (the host's nginx already uses 80/443)

The host nginx keeps 80/443 and forwards the Access Hub names to the container's plain-HTTP
port; HTTPS and the certificate live in the host nginx. Other sites on it are not touched.

1. In `.env`, move the container off 80/443 (published on localhost only):
   `HTTP_PORT=127.0.0.1:8081`, `HTTPS_PORT=127.0.0.1:8444`, `PLAIN_HTTP_PORT=127.0.0.1:3000`
   (any free ports), then `./start.sh`.
2. `sudo apt install certbot` if the host has no certbot, then
   `sudo bash tools/host_nginx.sh you@example.com`. It writes `/etc/nginx/sites-available/accesshub`
   (enabled as `zz-accesshub`, so the host's existing default site stays the default)
   for `SERVER_NAME`, `API_SERVER_NAME` and `DOCS_SERVER_NAME`, checks it with `nginx -t`
   (rolling back if it fails), and issues one Let's Encrypt certificate with the host's certbot;
   certbot's timer renews it and reloads nginx. Run it again after changing a host name or
   `PLAIN_HTTP_PORT`.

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
| 3000 | Same as 443 over plain HTTP for all three hosts (LAN, dev tunnels, a host nginx in front) |

Postgres (5432), Redis (6379), RabbitMQ (5672 / 15672), Qdrant (6333), qdrant-api (8000)
and the backend (5001) are published only on `BIND_ADDRESS`, which defaults to `127.0.0.1`;
each host port can be changed in `.env` (`*_HOST_PORT`, see `.env.example`).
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

## Backups

The `db_backup` service writes `backups/<db>_<Weekday>.dump` and `backups/<db>_month_<MM>.dump`.
To restore one:

```bash
docker compose exec -T accesshub-db pg_restore -U <user> -d <db> --clean --if-exists < backups/<file>.dump
```

Face vectors can be rebuilt from stored photos with `access_hub/backend/scripts/reenroll_faces.py`.

## Tests

```bash
cd face_recognition_mastercode && python -m pytest tests/unit
cd access_hub/backend && python -m pytest tests
```

API documentation is served by the backend at `/api/docs/`.
