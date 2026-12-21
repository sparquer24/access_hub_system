"""
Live camera view over Socket.IO: frames are pushed to viewers as the face recognizer
publishes them, instead of each viewer polling GET /api/v2/cameras/<id>/live.

Client -> server
    live_view_subscribe   {camera_id, token}  ack: {ok, error?}
    live_view_unsubscribe {camera_id}
Server -> client
    live_view_frame       {camera_id, settings, server_enabled, available,
                           ts, age_seconds, width, height, faces, image (JPEG bytes)}

One background loop serves every watched camera: it keeps the camera's watch key alive
(so the recognizer keeps publishing) and emits each new frame once to the camera's room,
whatever the number of viewers.

With several backend workers (BACKEND_WORKERS > 1) every worker runs this loop for the viewers
connected to it, and emits to those socket ids instead of the room: a room spans all workers
through the message queue, so two workers watching the same camera would each send it a frame.
"""
import threading
import time
from types import SimpleNamespace

import redis
from flask import current_app, request
from flask_socketio import emit, join_room, leave_room

from ..extensions import socketio, db
from ..services.camera_service import CameraService
from .socket_auth import user_from_token, is_super_admin, assert_socket_org_access
from ..services.live_view_service import LiveViewService
from ..utils.exceptions import NotFoundError
from ..utils.scaling import multi_worker

# How often the loop looks for a new frame (the pipeline publishes at most ~5 fps)
POLL_SECONDS = 0.05
IDLE_SECONDS = 0.5
# Camera settings are reloaded this often, so overlay edits reach open viewers
SETTINGS_REFRESH_SECONDS = 10
# A failing Redis is logged at most this often
ERROR_LOG_SECONDS = 30

_lock = threading.Lock()
_viewers = {}  # camera_id -> set of socket ids
_loop_started = False


def _room(camera_id):
    return f'live_{camera_id}'


def _deliver(camera_id, payload):
    """Send a frame to this worker's viewers of the camera."""
    if not multi_worker():
        socketio.emit('live_view_frame', payload, to=_room(camera_id))
        return
    with _lock:
        sids = list(_viewers.get(camera_id, ()))
    for sid in sids:
        socketio.emit('live_view_frame', payload, to=sid)


def _settings_of(camera):
    """The camera fields the live view needs, detached from the database session."""
    return SimpleNamespace(
        id=camera.id,
        organization_id=camera.organization_id,
        # A disabled camera shows no frames, like the REST endpoint
        live_view_enabled=camera.live_view_enabled and camera.is_active and camera.organization.is_active,
        face_overlay_enabled=camera.face_overlay_enabled,
        overlay_show_names=camera.overlay_show_names,
        overlay_show_confidence=camera.overlay_show_confidence,
    )


def _payload(camera, meta=None, jpeg=None):
    payload = {
        'camera_id': camera.id,
        'server_enabled': LiveViewService.is_configured(),
        'available': False,
        'settings': {
            'live_view_enabled': camera.live_view_enabled,
            'face_overlay_enabled': camera.face_overlay_enabled,
            'overlay_show_names': camera.overlay_show_names,
            'overlay_show_confidence': camera.overlay_show_confidence,
        },
    }
    if meta is not None:
        # Bytes go out as a binary attachment, a third smaller than base64
        payload.update(LiveViewService.describe(camera, meta), image=jpeg)
    return payload


def _current_frame(camera):
    if not (LiveViewService.is_configured() and camera.live_view_enabled):
        return None, None
    return LiveViewService.read(camera.id, camera.organization_id)


def _authorize(token, camera_id):
    """The camera, if the token's user may watch it; same rules as GET .../live."""
    user = user_from_token(token)
    camera = CameraService.get_camera(camera_id)
    if not is_super_admin(user) and not user.role.has_permission('cameras', 'read'):
        raise PermissionError('forbidden')
    assert_socket_org_access(user, camera.organization_id)
    return camera


@socketio.on('live_view_subscribe')
def handle_live_view_subscribe(data):
    data = data or {}
    camera_id = data.get('camera_id')
    if not camera_id:
        return {'ok': False, 'error': 'camera_id is required'}
    try:
        camera = _authorize(data.get('token') or '', camera_id)
    except PermissionError as e:
        return {'ok': False, 'error': str(e)}
    except Exception:
        # Invalid/expired token or unknown camera
        return {'ok': False, 'error': 'unauthorized'}

    join_room(_room(camera.id))
    with _lock:
        _viewers.setdefault(camera.id, set()).add(request.sid)
    _ensure_loop(current_app._get_current_object())

    # The loop only sends new frames, so a new viewer gets the current one now
    try:
        meta, jpeg = _current_frame(camera)
    except redis.RedisError:
        meta, jpeg = None, None
    emit('live_view_frame', _payload(camera, meta, jpeg))
    return {'ok': True}


@socketio.on('live_view_unsubscribe')
def handle_live_view_unsubscribe(data):
    camera_id = (data or {}).get('camera_id')
    if camera_id:
        leave_room(_room(camera_id))
        _drop(request.sid, camera_id)


def drop_viewer(sid):
    """Forget a disconnected socket (called from the shared disconnect handler)."""
    _drop(sid)


def _drop(sid, camera_id=None):
    with _lock:
        for cid in [camera_id] if camera_id else list(_viewers):
            sids = _viewers.get(cid)
            if sids is not None:
                sids.discard(sid)
                if not sids:
                    del _viewers[cid]


def _ensure_loop(app):
    global _loop_started
    with _lock:
        if _loop_started:
            return
        _loop_started = True
    socketio.start_background_task(_run, app)


def _run(app):
    with app.app_context():
        cameras = {}   # camera_id -> (settings, loaded_at)
        sent = {}      # camera_id -> what was last emitted, to send only changes
        last_error_log = 0.0
        while True:
            with _lock:
                watched = list(_viewers)
            for gone in set(sent) - set(watched):
                sent.pop(gone, None)
                cameras.pop(gone, None)
            if not watched:
                socketio.sleep(IDLE_SECONDS)
                continue

            now = time.monotonic()
            for camera_id in watched:
                try:
                    cached = cameras.get(camera_id)
                    if not cached or now - cached[1] > SETTINGS_REFRESH_SECONDS:
                        cached = (_settings_of(CameraService.get_camera(camera_id)), now)
                        cameras[camera_id] = cached
                    camera = cached[0]

                    meta, jpeg = _current_frame(camera)
                    state = (meta['ts'] if meta else None, tuple(vars(camera).values()))
                    if sent.get(camera_id) != state:
                        sent[camera_id] = state
                        _deliver(camera_id, _payload(camera, meta, jpeg))
                except NotFoundError:
                    # Camera deleted while open: viewers keep the last frame, the loop lets go
                    with _lock:
                        _viewers.pop(camera_id, None)
                except redis.RedisError as e:
                    if now - last_error_log > ERROR_LOG_SECONDS:
                        last_error_log = now
                        current_app.logger.warning(f"Live view Redis unavailable: {e}")
                except Exception:
                    current_app.logger.exception(f"Live view push failed for camera {camera_id}")
            # End the read transaction of any name/settings lookup made this round
            db.session.remove()
            socketio.sleep(POLL_SECONDS)
