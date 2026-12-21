"""Camera module security: socket room auth, internal API key, camera read permission,
and stream URL checks (no SSRF into the server, no script URLs in the browser link)."""
import pytest

from app import db
from app.extensions import socketio
from app.models import Camera, Location, Organization, Role, User
from app.services.auth_service import AuthService
from app.utils.url_safety import (INTERNAL_TARGET_ERROR, is_internal_target, validate_browser_url,
                                  validate_stream_url)

ORG_ADMIN_PERMS = {"cameras": ["create", "read", "update", "delete"], "locations": ["read"]}


@pytest.fixture
def world(app):
    roles = {
        "super_admin": Role(name="super_admin", permissions={}),
        "org_admin": Role(name="org_admin", permissions=ORG_ADMIN_PERMS),
        "security": Role(name="security", permissions={"cameras": ["read"]}),
        "employee": Role(name="employee", permissions={"attendance": ["read"]}),
    }
    db.session.add_all(roles.values())
    orgs = [Organization(name=f"Org {i}", code=f"SEC{i}", organization_type="office",
                         subscription_tier="basic", is_active=True) for i in (1, 2)]
    db.session.add_all(orgs)
    db.session.flush()
    loc = Location(organization_id=orgs[0].id, name="Gate", location_type="BOTH")
    db.session.add(loc)
    db.session.flush()

    def user(name, role, org=None):
        u = User(username=name, email=f"{name}@example.com", password_hash="x",
                 role_id=roles[role].id, organization_id=org.id if org else None, is_active=True)
        db.session.add(u)
        db.session.flush()
        return u

    users = {
        "super": user("super", "super_admin"),
        "admin1": user("admin1", "org_admin", orgs[0]),
        "admin2": user("admin2", "org_admin", orgs[1]),
        "guard1": user("guard1", "security", orgs[0]),
        "emp1": user("emp1", "employee", orgs[0]),
    }
    cam = Camera(organization_id=orgs[0].id, location_id=loc.id, name="Main Gate", camera_type="CCTV",
                 source_type="RTSP_STREAM", source_url="rtsp://admin:secret@192.168.1.20/stream")
    db.session.add(cam)
    db.session.commit()
    tokens = {k: AuthService.refresh_token(u.id)["access_token"] for k, u in users.items()}
    return {"org1": orgs[0].id, "org2": orgs[1].id, "loc": loc.id, "cam": cam.id, "tokens": tokens}


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


# ── stream URL checks ───────────────────────────────────────────────────────

@pytest.mark.parametrize("url", [
    "rtsp://redis:6379/x", "rtsp://postgres:5432/x", "rtsp://accesshub-db:5432/x", "rtsp://backend:5001/x", "rtsp://localhost/x",
    "rtsp://127.0.0.1:554/x", "rtsp://169.254.169.254/latest", "rtsp://[::1]/x", "rtsp://0.0.0.0/x",
    "rtsp://2130706433/x", "rtsp://host.docker.internal/x", "rtsp://user:pw@REDIS./x",
])
def test_internal_stream_targets_are_refused(url):
    assert validate_stream_url(url) == INTERNAL_TARGET_ERROR


@pytest.mark.parametrize("url", [
    "rtsp://admin:pw@192.168.1.64:554/Streaming/Channels/101", "rtsp://10.0.0.5/live",
    "rtsps://cam.example.com/stream", "rtsp://mediamtx:8554/webcam",
])
def test_camera_stream_targets_are_allowed(url):
    assert validate_stream_url(url) is None


def test_allowed_internal_hosts_can_be_configured(monkeypatch):
    monkeypatch.setenv("CAMERA_ALLOWED_INTERNAL_HOSTS", "mediamtx,127.0.0.1")
    assert not is_internal_target("127.0.0.1")
    monkeypatch.setenv("CAMERA_ALLOWED_INTERNAL_HOSTS", "")
    assert is_internal_target("127.0.0.1")
    assert validate_stream_url("rtsp://redis/x") == INTERNAL_TARGET_ERROR


@pytest.mark.parametrize("url", ["javascript:alert(1)", "data:text/html,<script>x</script>",
                                 "rtsp://cam/x", "file:///etc/passwd", "http://"])
def test_browser_link_must_be_http(url):
    assert validate_browser_url(url) is not None


def test_browser_link_http_is_fine():
    assert validate_browser_url("https://cam.example.com/player") is None
    assert validate_browser_url("http://192.168.1.64/mjpeg") is None


# ── camera API ──────────────────────────────────────────────────────────────

def _create(client, world, **overrides):
    body = {"organization_id": world["org1"], "location_id": world["loc"], "name": "Cam X",
            "camera_type": "CCTV", "source_type": "RTSP_STREAM", "source_url": "rtsp://192.168.1.30/s"}
    body.update(overrides)
    return client.post("/api/v2/cameras", json=body, headers=_auth(world["tokens"]["admin1"]))


def test_create_refuses_internal_stream_url(client, world):
    res = _create(client, world, source_url="rtsp://redis:6379/x")
    assert res.status_code == 400
    assert Camera.query.filter_by(name="Cam X").count() == 0


def test_create_refuses_internal_substream_url(client, world):
    res = _create(client, world, source_config={"substream_url": "rtsp://127.0.0.1/sub"})
    assert res.status_code == 400


def test_create_refuses_script_browser_link(client, world):
    res = _create(client, world, stream_url="javascript:alert(document.cookie)")
    assert res.status_code == 400


def test_create_accepts_lan_camera(client, world):
    res = _create(client, world, stream_url="https://cam.example.com/player")
    assert res.status_code == 201, res.get_json()
    data = res.get_json()["data"]
    assert "source_url" not in data and data["source_url_masked"] == "rtsp://192.168.1.30/s"


def test_update_refuses_internal_stream_url(client, world):
    res = client.put(f"/api/v2/cameras/{world['cam']}", json={"source_url": "rtsp://qdrant:6333/"},
                     headers=_auth(world["tokens"]["admin1"]))
    assert res.status_code == 400
    assert db.session.get(Camera, world["cam"]).source_url.startswith("rtsp://admin:secret@192.168.1.20")


def test_employee_cannot_list_or_read_cameras(client, world):
    headers = _auth(world["tokens"]["emp1"])
    assert client.get("/api/v2/cameras", headers=headers).status_code == 403
    assert client.get(f"/api/v2/cameras/{world['cam']}", headers=headers).status_code == 403


def test_camera_readers_see_masked_urls_only(client, world):
    res = client.get("/api/v2/cameras", headers=_auth(world["tokens"]["guard1"]))
    assert res.status_code == 200
    body = res.get_data(as_text=True)
    assert "secret" not in body and "rtsp://***@192.168.1.20/stream" in body


def test_other_organization_cannot_read_camera(client, world):
    res = client.get(f"/api/v2/cameras/{world['cam']}", headers=_auth(world["tokens"]["admin2"]))
    assert res.status_code == 403


# ── internal API key ────────────────────────────────────────────────────────

@pytest.mark.parametrize("key", [None, "", "wrong", "test-service-ke", "test-service-key "])
def test_internal_api_refuses_bad_service_key(client, world, key):
    headers = {"X-Service-Key": key} if key is not None else {}
    assert client.get("/api/internal/cameras/active", headers=headers).status_code == 401


def test_internal_api_accepts_service_key(client, world):
    res = client.get("/api/internal/cameras/active", headers={"X-Service-Key": "test-service-key"})
    assert res.status_code == 200
    assert res.get_json()["data"][0]["source_url"].startswith("rtsp://admin:secret@")


def test_internal_camera_list_can_be_limited_to_some_organizations(client, world):
    loc2 = Location(organization_id=world["org2"], name="Gate 2", location_type="BOTH")
    db.session.add(loc2)
    db.session.flush()
    db.session.add(Camera(organization_id=world["org2"], location_id=loc2.id, name="Second Org Gate",
                          camera_type="CCTV", source_type="RTSP_STREAM", source_url="rtsp://10.0.0.9/live"))
    db.session.commit()
    headers = {"X-Service-Key": "test-service-key"}

    def ids(query):
        res = client.get(f"/api/internal/cameras/active{query}", headers=headers)
        assert res.status_code == 200
        return {c["organization_id"] for c in res.get_json()["data"]}

    assert ids("") == {world["org1"], world["org2"]}
    assert ids(f"?organization_ids={world['org2']}") == {world["org2"]}
    assert ids(f"?organization_ids={world['org1']},{world['org2']}") == {world["org1"], world["org2"]}
    assert ids("?organization_ids=nobody") == set()


# ── Socket.IO organization rooms ────────────────────────────────────────────

def _socket(app, client):
    return socketio.test_client(app, flask_test_client=client)


def _received(sc, name):
    return [m for m in sc.get_received() if m["name"] == name]


@pytest.mark.parametrize("event", ["join_organization", "subscribe_alerts"])
def test_room_join_needs_a_token(app, client, world, event):
    sc = _socket(app, client)
    ack = sc.emit(event, {"organization_id": world["org1"]}, callback=True)
    assert ack == {"ok": False, "error": "unauthorized"}
    ack = sc.emit(event, {"organization_id": world["org1"], "token": "not-a-jwt"}, callback=True)
    assert ack["ok"] is False


@pytest.mark.parametrize("event", ["join_organization", "subscribe_alerts"])
def test_room_join_refuses_another_organization(app, client, world, event):
    sc = _socket(app, client)
    ack = sc.emit(event, {"organization_id": world["org2"], "token": world["tokens"]["admin1"]}, callback=True)
    assert ack == {"ok": False, "error": "forbidden"}


def test_unauthorized_client_gets_no_room_events(app, client, world):
    stranger = _socket(app, client)
    stranger.emit("join_organization", {"organization_id": world["org1"]}, callback=True)
    member = _socket(app, client)
    ack = member.emit("join_organization", {"organization_id": world["org1"],
                                            "token": world["tokens"]["guard1"]}, callback=True)
    assert ack == {"ok": True}
    stranger.get_received()  # drop the connect / error messages
    member.get_received()

    socketio.emit("floor_log", {"person": "x"}, room=f"org_{world['org1']}")
    assert len(_received(member, "floor_log")) == 1
    assert _received(stranger, "floor_log") == []


def test_super_admin_may_join_any_organization(app, client, world):
    sc = _socket(app, client)
    for org in ("org1", "org2"):
        ack = sc.emit("subscribe_alerts", {"organization_id": world[org], "token": world["tokens"]["super"]},
                      callback=True)
        assert ack == {"ok": True}


def test_refresh_token_is_not_accepted(app, client, world):
    from flask_jwt_extended import create_refresh_token
    refresh = create_refresh_token(identity=User.query.filter_by(username="admin1").first().id)
    sc = _socket(app, client)
    ack = sc.emit("join_organization", {"organization_id": world["org1"], "token": refresh}, callback=True)
    assert ack == {"ok": False, "error": "unauthorized"}
