"""
Physical entrances, per-camera direction configuration and direction-based attendance.

Configuration lifecycle (per camera, per organization):

  save draft        -> version + 1, status validation_required (what runs does not change)
  validate          -> sample walks drawn on the preview (crossing_geometry.classify_path),
                       or a confirmed live walk-through (test crossings from the pipeline);
                       passing makes the version "configured"
  activate          -> the validated version becomes active_config, published to the pipeline
  deactivate        -> the camera goes back to its old label-based behaviour
  every step        -> a CameraEntranceConfigHistory row with a full snapshot

The pipeline reads cam:entrance:<camera_id> (see face-recognizer core/entrance_monitor.py):
{"organization_id", "entrance_id", "active": {"version", "config"} | null,
 "test": {"version", "config"} | null}. "test" is the draft while it differs from the
active version, so it can be walked through without touching attendance.

Crossings (one physical crossing = one EntranceCrossing, whatever number of cameras saw it):

  * A view from a camera is merged into the crossing of the same employee at the same
    entrance whose capture time is within the entrance's correlation window: same
    direction -> the same crossing seen again (no second event); opposite direction from
    another camera -> conflicting evidence: the crossing becomes uncertain (verification),
    never an automatic, possibly wrong, attendance transition. Opposite direction from the
    same camera is a new crossing (the person really went back).
  * A new crossing waits hold_seconds for the other cameras, then is finalized: recorded at
    its CAPTURE time (never the processing time), marked delayed when its footage was older
    than realtime_delay_seconds, made uncertain when older than max_delay_seconds.
  * Times are compared by capture time, so two cameras with different processing delays
    still correlate, and delayed footage processed later merges instead of duplicating.
  * Past attendance is never rewritten by configuration changes; crossings keep the
    configuration version that produced them.
"""
import json
import os
import time
from datetime import datetime, timedelta, timezone

import redis
from flask import current_app
from sqlalchemy import text

from ..extensions import db, socketio
from ..models import Camera, Employee, Location
from ..models.entrance import (
    Entrance, CameraEntranceConfig, CameraEntranceConfigHistory, EntranceCrossing, ROLES,
    STATUS_NOT_CONFIGURED, STATUS_VALIDATION_REQUIRED, STATUS_CONFIGURED, STATUS_ACTIVE,
    CROSSING_PENDING, CROSSING_RECORDED, CROSSING_UNCERTAIN, CROSSING_DISMISSED, CROSSING_IGNORED,
    CROSSING_TEST,
)
from ..utils import crossing_geometry as geo
from ..utils.exceptions import ValidationError, NotFoundError, ConflictError
from .camera_runtime_service import CameraRuntimeService

ENTRANCE_KEY = "cam:entrance:{}"
MAX_SNAPSHOT_CHARS = 2 * 1024 * 1024
MAX_OBSERVATIONS = 20
OPEN_STATUSES = (CROSSING_PENDING, CROSSING_RECORDED, CROSSING_UNCERTAIN)

_finalizer_started = False


def _env_float(name, default):
    try:
        return max(0.0, float(os.getenv(name, str(default))))
    except ValueError:
        return default


def _utc(ts):
    """Unix seconds -> naive UTC datetime (None if invalid)."""
    try:
        return datetime.fromtimestamp(float(ts), tz=timezone.utc).replace(tzinfo=None)
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _iso(dt):
    return dt.isoformat() if dt else None


def _postgres():
    return db.engine.dialect.name == 'postgresql'


def _bounded(value, low, high, what):
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise ValidationError(f"{what} must be a number")
    if not low <= v <= high:
        raise ValidationError(f"{what} must be between {low:g} and {high:g}")
    return v


class EntranceService:

    # ── entrances ────────────────────────────────────────────────────────────

    @staticmethod
    def list_entrances(organization_id):
        return (Entrance.query.filter_by(organization_id=organization_id, deleted_at=None)
                .order_by(Entrance.name.asc()).all())

    @staticmethod
    def get_entrance(entrance_id, organization_id=None):
        query = Entrance.query.filter_by(id=entrance_id, deleted_at=None)
        entrance = query.first()
        if entrance is None or (organization_id and entrance.organization_id != organization_id):
            raise NotFoundError('Entrance')
        return entrance

    @staticmethod
    def _apply_entrance_fields(entrance, data):
        if 'name' in data:
            name = (data.get('name') or '').strip()
            if not name:
                raise ValidationError('name is required')
            if len(name) > 120:
                raise ValidationError('name is too long')
            clash = Entrance.query.filter(Entrance.organization_id == entrance.organization_id,
                                          Entrance.deleted_at.is_(None), db.func.lower(Entrance.name) == name.lower(),
                                          Entrance.id != entrance.id).first()
            if clash:
                raise ConflictError(f"An entrance named '{name}' already exists")
            entrance.name = name
        if 'description' in data:
            entrance.description = (data.get('description') or '').strip() or None
        if 'location_id' in data:
            location_id = data.get('location_id') or None
            if location_id:
                location = Location.query.filter_by(id=location_id).first()
                if location is None or location.organization_id != entrance.organization_id:
                    raise ValidationError('location must belong to the same organization')
            entrance.location_id = location_id
        limits = {'correlation_window_seconds': (1, 120), 'hold_seconds': (0, 60),
                  'realtime_delay_seconds': (1, 600), 'max_delay_seconds': (5, 86400)}
        for field, (low, high) in limits.items():
            if data.get(field) is not None:
                setattr(entrance, field, _bounded(data[field], low, high, field.replace('_', ' ')))
        if entrance.max_delay_seconds is not None and entrance.realtime_delay_seconds is not None \
                and entrance.max_delay_seconds < entrance.realtime_delay_seconds:
            raise ValidationError('max delay must not be shorter than the real-time delay')
        if 'is_active' in data:
            entrance.is_active = bool(data['is_active'])

    @staticmethod
    def create_entrance(organization_id, data):
        entrance = Entrance(organization_id=organization_id, correlation_window_seconds=10.0, hold_seconds=4.0,
                            realtime_delay_seconds=15.0, max_delay_seconds=300.0, is_active=True)
        if not (data.get('name') or '').strip():
            raise ValidationError('name is required')
        EntranceService._apply_entrance_fields(entrance, data)
        db.session.add(entrance)
        db.session.commit()
        return entrance

    @staticmethod
    def update_entrance(entrance, data):
        EntranceService._apply_entrance_fields(entrance, data)
        db.session.commit()
        EntranceService.publish_entrance(entrance)
        return entrance

    @staticmethod
    def delete_entrance(entrance, actor=None):
        configs = CameraEntranceConfig.query.filter_by(entrance_id=entrance.id).all()
        if any(c.active_config for c in configs):
            raise ConflictError('Deactivate the cameras of this entrance first')
        for config in configs:
            EntranceService._history(config, 'removed', actor, note='entrance deleted')
            db.session.delete(config)
        entrance.deleted_at = datetime.utcnow()
        db.session.commit()
        for config in configs:
            EntranceService._unpublish(config.camera_id)

    # ── camera configuration ─────────────────────────────────────────────────

    @staticmethod
    def get_config(camera):
        return CameraEntranceConfig.query.filter_by(camera_id=camera.id,
                                                    organization_id=camera.organization_id).first()

    @staticmethod
    def _history(config, action, actor, note=None, snapshot=None):
        db.session.add(CameraEntranceConfigHistory(
            organization_id=config.organization_id, camera_id=config.camera_id, entrance_id=config.entrance_id,
            version=config.version, action=action, actor=actor, note=note,
            snapshot=snapshot if snapshot is not None else {
                'config': config.config, 'entrance_id': config.entrance_id, 'status': config.status,
                'active_version': config.active_version,
            },
        ))

    @staticmethod
    def save_config(camera, data, actor=None):
        """Save the draft. A changed configuration gets a new version that must be validated again."""
        entrance_id = data.get('entrance_id')
        if not entrance_id:
            raise ValidationError('entrance_id is required')
        entrance = EntranceService.get_entrance(entrance_id, camera.organization_id)
        try:
            normalized = geo.normalize_config(data.get('config'))
        except geo.ConfigError as e:
            raise ValidationError(str(e))
        stored = json.loads(json.dumps(normalized))  # tuples -> lists, as stored JSON

        config = EntranceService.get_config(camera)
        if config is None:
            config = CameraEntranceConfig(organization_id=camera.organization_id, camera_id=camera.id,
                                          entrance_id=entrance.id, config=stored, version=1,
                                          status=STATUS_VALIDATION_REQUIRED, updated_by=actor)
            db.session.add(config)
            db.session.flush()
            EntranceService._history(config, 'saved', actor)
        elif config.config != stored or config.entrance_id != entrance.id:
            if config.active_config and config.entrance_id != entrance.id:
                raise ConflictError('Deactivate this camera before moving it to another entrance')
            config.config = stored
            config.entrance_id = entrance.id
            config.version = (config.version or 0) + 1
            config.status = STATUS_VALIDATION_REQUIRED
            config.updated_by = actor
            EntranceService._history(config, 'saved', actor)
        db.session.commit()
        EntranceService.publish(config)
        return config

    @staticmethod
    def validate_samples(camera, samples, actor=None):
        """
        Check the draft against sample walks: [{expected: ENTRY|EXIT|NONE, points: [[x, y], ...], label?}].
        Passes when every walk gives exactly its expected result and the walks cover every
        direction the camera's role allows (a BOTH camera needs an ENTRY and an EXIT walk).
        """
        config = EntranceService.get_config(camera)
        if config is None:
            raise NotFoundError('Entrance configuration')
        if not isinstance(samples, list) or not samples or len(samples) > 20:
            raise ValidationError('samples must be a list of 1 to 20 walks')
        cfg = geo.normalize_config(config.config)
        results = []
        for n, sample in enumerate(samples, start=1):
            if not isinstance(sample, dict):
                raise ValidationError(f'sample {n} must be an object')
            expected = str(sample.get('expected') or '').upper()
            if expected not in ('ENTRY', 'EXIT', 'NONE'):
                raise ValidationError(f'sample {n}: expected must be ENTRY, EXIT or NONE')
            points = sample.get('points')
            if not isinstance(points, list) or not 2 <= len(points) <= 400:
                raise ValidationError(f'sample {n} needs 2 to 400 points')
            try:
                found = geo.classify_path(cfg, points)
            except geo.ConfigError as e:
                raise ValidationError(f'sample {n}: {e}')
            got = [c['direction'] for c in found if c['allowed']]
            ok = (not got) if expected == 'NONE' else (got == [expected])
            results.append({'label': (sample.get('label') or f'Walk {n}')[:60], 'expected': expected,
                            'detected': got or ['NONE'], 'ignored_by_role': [c['direction'] for c in found
                                                                           if not c['allowed']],
                            'passed': ok, 'points': points})
        covered = {r['expected'] for r in results}
        needed = {d for d in geo.DIRECTIONS if geo.role_allows(cfg['role'], d)}
        missing = sorted(needed - covered)
        passed = all(r['passed'] for r in results) and not missing
        EntranceService._set_validation(config, passed, {
            'method': 'samples', 'passed': passed, 'samples': results, 'missing_directions': missing,
        }, actor)
        return config

    @staticmethod
    def test_crossings(camera, since=None, limit=50):
        """Crossings the pipeline reported for the camera's draft (test mode), newest first."""
        config = EntranceService.get_config(camera)
        if config is None:
            return []
        query = EntranceCrossing.query.filter(EntranceCrossing.organization_id == camera.organization_id,
                                              EntranceCrossing.camera_id == camera.id,
                                              EntranceCrossing.status == CROSSING_TEST,
                                              EntranceCrossing.config_version == config.version)
        if since is not None:
            query = query.filter(EntranceCrossing.capture_time >= since)
        return query.order_by(EntranceCrossing.capture_time.desc()).limit(limit).all()

    @staticmethod
    def confirm_live_test(camera, crossing_ids, actor=None):
        """
        The administrator confirms that these live test crossings (of the current draft)
        were classified correctly. They must cover every direction the role allows.
        """
        config = EntranceService.get_config(camera)
        if config is None:
            raise NotFoundError('Entrance configuration')
        if not isinstance(crossing_ids, list) or not crossing_ids:
            raise ValidationError('choose the test crossings that were classified correctly')
        crossings = EntranceCrossing.query.filter(EntranceCrossing.id.in_([str(i) for i in crossing_ids]),
                                                  EntranceCrossing.organization_id == camera.organization_id,
                                                  EntranceCrossing.camera_id == camera.id,
                                                  EntranceCrossing.status == CROSSING_TEST).all()
        if len(crossings) != len(set(crossing_ids)):
            raise ValidationError('some test crossings were not found for this camera')
        if any(c.config_version != config.version for c in crossings):
            raise ValidationError('these test crossings were made with an older version of the configuration')
        role = (config.config or {}).get('role')
        needed = {d for d in geo.DIRECTIONS if geo.role_allows(role, d)}
        missing = sorted(needed - {c.direction for c in crossings})
        passed = not missing
        EntranceService._set_validation(config, passed, {
            'method': 'live', 'passed': passed, 'missing_directions': missing,
            'crossings': [{'id': c.id, 'direction': c.direction, 'capture_time': _iso(c.capture_time),
                           'employee_name': c.employee.full_name if c.employee else None} for c in crossings],
        }, actor)
        return config

    @staticmethod
    def _set_validation(config, passed, result, actor):
        config.validation_result = {**result, 'version': config.version}
        config.validated_at = datetime.utcnow()
        config.validated_by = actor
        if passed:
            config.validated_version = config.version
            if config.status != STATUS_ACTIVE:
                config.status = STATUS_CONFIGURED
        elif config.status != STATUS_ACTIVE:
            config.status = STATUS_VALIDATION_REQUIRED
        EntranceService._history(config, 'validated' if passed else 'validation_failed', actor,
                                 snapshot={'config': config.config, 'validation': config.validation_result})
        db.session.commit()

    @staticmethod
    def activate(camera, actor=None):
        config = EntranceService.get_config(camera)
        if config is None:
            raise NotFoundError('Entrance configuration')
        if config.validated_version != config.version:
            raise ConflictError(f'Version {config.version} has not passed validation yet')
        config.active_config = config.config
        config.active_version = config.version
        config.activated_at = datetime.utcnow()
        config.activated_by = actor
        config.status = STATUS_ACTIVE
        EntranceService._history(config, 'activated', actor)
        db.session.commit()
        EntranceService.publish(config)
        return config

    @staticmethod
    def deactivate(camera, actor=None):
        config = EntranceService.get_config(camera)
        if config is None or not config.active_config:
            raise ConflictError('This camera has no active entrance configuration')
        config.active_config = None
        config.active_version = None
        config.status = STATUS_CONFIGURED if config.validated_version == config.version else STATUS_VALIDATION_REQUIRED
        EntranceService._history(config, 'deactivated', actor)
        db.session.commit()
        EntranceService.publish(config)
        return config

    @staticmethod
    def remove_config(camera, actor=None):
        config = EntranceService.get_config(camera)
        if config is None:
            return
        if config.active_config:
            raise ConflictError('Deactivate the configuration before removing it')
        EntranceService._history(config, 'removed', actor)
        db.session.delete(config)
        db.session.commit()
        EntranceService._unpublish(camera.id)

    @staticmethod
    def history(camera, limit=100):
        return (CameraEntranceConfigHistory.query
                .filter_by(camera_id=camera.id, organization_id=camera.organization_id)
                .order_by(CameraEntranceConfigHistory.created_at.desc()).limit(limit).all())

    @staticmethod
    def is_active_camera(camera):
        """True when the camera's attendance must come from crossings, never from its label."""
        if camera is None:
            return False
        config = EntranceService.get_config(camera)
        return bool(config and config.active_config and config.entrance and config.entrance.deleted_at is None
                    and config.entrance.is_active)

    # ── pipeline configuration (Redis) ───────────────────────────────────────

    @staticmethod
    def _payload(config):
        entrance = config.entrance
        running = entrance is not None and entrance.deleted_at is None and entrance.is_active
        payload = {'organization_id': config.organization_id, 'entrance_id': config.entrance_id,
                   'active': None, 'test': None}
        if running and config.active_config:
            payload['active'] = {'version': config.active_version, 'config': config.active_config}
        if running and config.version != config.active_version:
            payload['test'] = {'version': config.version, 'config': config.config}
        return payload

    @staticmethod
    def publish(config):
        """Push one camera's configuration to the pipeline. Never raises (the pipeline re-reads within seconds)."""
        if not CameraRuntimeService.is_configured():
            return False
        try:
            CameraRuntimeService.client().set(ENTRANCE_KEY.format(config.camera_id),
                                              json.dumps(EntranceService._payload(config)))
            return True
        except redis.RedisError:
            return False

    @staticmethod
    def publish_entrance(entrance):
        for config in CameraEntranceConfig.query.filter_by(entrance_id=entrance.id).all():
            EntranceService.publish(config)

    @staticmethod
    def _unpublish(camera_id):
        if not CameraRuntimeService.is_configured():
            return
        try:
            CameraRuntimeService.client().delete(ENTRANCE_KEY.format(camera_id))
        except redis.RedisError:
            pass

    @staticmethod
    def publish_all(organization_id=None):
        """Periodic re-sync (the camera manager's poll), in case Redis lost the keys."""
        query = CameraEntranceConfig.query
        if organization_id:
            query = query.filter_by(organization_id=organization_id)
        for config in query.all():
            EntranceService.publish(config)

    # ── overview ─────────────────────────────────────────────────────────────

    @staticmethod
    def display_status(config, runtime):
        if config is None:
            return STATUS_NOT_CONFIGURED
        if runtime is not None and runtime.get('connection_status') not in ('online', None):
            return 'camera_unavailable'
        return config.status

    @staticmethod
    def overview(organization_id):
        """Entrances with their cameras, configuration status and live camera health."""
        entrances = EntranceService.list_entrances(organization_id)
        configs = CameraEntranceConfig.query.filter_by(organization_id=organization_id).all()
        cameras = Camera.query.filter_by(organization_id=organization_id, deleted_at=None).all()
        runtime = CameraRuntimeService.describe_many(cameras)
        by_entrance = {}
        for config in configs:
            by_entrance.setdefault(config.entrance_id, []).append(config)
        configured_ids = {c.camera_id for c in configs}
        delay_limit = {e.id: e.realtime_delay_seconds for e in entrances}

        def camera_item(camera, config):
            rt = runtime.get(camera.id) or {}
            proc = rt.get('processing') or {}
            delay = proc.get('frame_delay_seconds')
            limit = delay_limit.get(config.entrance_id) if config else None
            return {
                'camera': {'id': camera.id, 'name': camera.name, 'camera_type': camera.camera_type,
                           'is_active': camera.is_active},
                'config': config.to_dict() if config else None,
                'display_status': EntranceService.display_status(config, rt),
                'health': {
                    'connection_status': rt.get('connection_status'),
                    'processing_status': rt.get('processing_status'),
                    'last_frame_at': rt.get('last_frame_at'),
                    'last_frame_age_seconds': rt.get('last_frame_age_seconds'),
                    'processed_fps': proc.get('processed_fps'),
                    'frame_delay_seconds': delay,
                    'last_processed_at': proc.get('last_processed_at'),
                    'delayed': bool(delay is not None and limit is not None and delay > limit),
                    'preview_ts': rt.get('preview_ts'),
                },
            }

        camera_by_id = {c.id: c for c in cameras}
        out = []
        for entrance in entrances:
            items = [camera_item(camera_by_id[c.camera_id], c) for c in by_entrance.get(entrance.id, [])
                     if c.camera_id in camera_by_id]
            out.append({**entrance.to_dict(), 'cameras': items})
        unassigned = [camera_item(c, None) for c in cameras if c.id not in configured_ids]
        return {'entrances': out, 'unassigned_cameras': unassigned}

    # ── crossings from the pipeline ──────────────────────────────────────────

    @staticmethod
    def _lock(entrance_id, employee_id):
        """Serialize views of one person at one entrance (several recognizer workers / cameras)."""
        if _postgres():
            db.session.execute(text('SELECT pg_advisory_xact_lock(hashtext(:k))'),
                               {'k': f'entrance:{entrance_id}:{employee_id}'})

    @staticmethod
    def ingest(camera, data, now=None):
        """
        One camera's view of a crossing. Returns (http_status, body). The caller has checked
        the camera, its organization and the service key.
        """
        now = now or datetime.utcnow()
        config = EntranceService.get_config(camera)
        if config is None:
            return 409, {'success': False, 'message': 'This camera has no entrance configuration'}
        entrance = config.entrance
        if entrance is None or entrance.deleted_at is not None or not entrance.is_active:
            return 409, {'success': False, 'message': 'The entrance of this camera is not active'}
        direction = str(data.get('direction') or '').upper()
        if direction not in geo.DIRECTIONS:
            return 400, {'success': False, 'message': 'direction must be ENTRY or EXIT'}
        capture = _utc(data.get('capture_ts'))
        if capture is None:
            return 400, {'success': False, 'message': 'capture_ts (unix seconds) required'}
        if capture > now + timedelta(seconds=30):
            return 400, {'success': False, 'message': 'capture_ts is in the future'}
        try:
            reported_age = max(0.0, float(data.get('frame_age_seconds') or 0.0))
        except (TypeError, ValueError):
            reported_age = 0.0
        # Capture -> processing as the pipeline measured it, or capture -> arrival, whichever is longer
        delay = round(max(reported_age, (now - capture).total_seconds()), 2)
        try:
            version = int(data['config_version']) if data.get('config_version') is not None else None
        except (TypeError, ValueError):
            version = None
        confidence = data.get('confidence')
        try:
            confidence = float(confidence) if confidence is not None else None
        except (TypeError, ValueError):
            confidence = None
        snapshot = data.get('snapshot') if isinstance(data.get('snapshot'), str) \
            and len(data.get('snapshot')) <= MAX_SNAPSHOT_CHARS else None

        employee = None
        employee_id = data.get('employee_id') or None
        if employee_id:
            employee = Employee.query.filter_by(id=employee_id, deleted_at=None, is_active=True).first()
            if employee is None:
                return 404, {'success': False, 'message': 'Employee not found or inactive'}
            if employee.organization_id != camera.organization_id:
                return 403, {'success': False, 'message': "Employee does not belong to the camera's organization"}

        observation = {
            'camera_id': camera.id, 'camera_name': camera.name, 'direction': direction,
            'capture_time': _iso(capture), 'received_at': _iso(now), 'delay_seconds': delay,
            'track_id': (str(data.get('track_id'))[:40] if data.get('track_id') is not None else None),
            'confidence': confidence, 'config_version': version,
            'boundary_id': (str(data.get('boundary_id'))[:40] if data.get('boundary_id') else None),
        }

        if data.get('test'):
            crossing = EntranceCrossing(
                organization_id=camera.organization_id, entrance_id=entrance.id,
                employee_id=employee.id if employee else None, direction=direction, status=CROSSING_TEST,
                capture_time=capture, first_received_at=now, finalized_at=now, delay_seconds=delay,
                delayed=delay > entrance.realtime_delay_seconds, confidence=confidence, camera_id=camera.id,
                config_version=version, observations=[observation], snapshot_b64=snapshot,
            )
            db.session.add(crossing)
            db.session.commit()
            EntranceService._emit_update(crossing)
            return 200, {'success': True, 'test': True, 'crossing_id': crossing.id}

        if not config.active_config:
            return 409, {'success': False, 'message': 'This camera has no active entrance configuration'}
        if version is not None and version != config.active_version:
            # The pipeline still ran an older version for a few seconds after a change
            return 409, {'success': False, 'message': f'Configuration version {version} is no longer active'}
        if not geo.role_allows((config.active_config or {}).get('role'), direction):
            return 200, {'success': True, 'ignored': True,
                         'message': f"{direction} is not part of this camera's role"}
        if employee is None:
            return 400, {'success': False, 'message': 'employee_id required'}

        EntranceService._lock(entrance.id, employee.id)
        window = timedelta(seconds=entrance.correlation_window_seconds or 10.0)
        candidates = (EntranceCrossing.query
                      .filter(EntranceCrossing.entrance_id == entrance.id,
                              EntranceCrossing.employee_id == employee.id,
                              EntranceCrossing.status.in_(OPEN_STATUSES),
                              EntranceCrossing.capture_time >= capture - window,
                              EntranceCrossing.capture_time <= capture + window)
                      .order_by(EntranceCrossing.capture_time.asc()))
        if _postgres():
            # A finalizer working on one of them finishes first (then it is seen as recorded)
            candidates = candidates.with_for_update()
        candidates = candidates.all()

        def nearest(items):
            return min(items, key=lambda c: abs((c.capture_time - capture).total_seconds()))

        same = [c for c in candidates if c.direction == direction]
        conflicting = [c for c in candidates if c.direction != direction
                       and any(o.get('camera_id') != camera.id for o in (c.observations or []))]
        outcome = 'new'
        if same:
            crossing = nearest(same)
            EntranceService._merge(crossing, observation, delay, confidence, camera, snapshot)
            outcome = 'merged'
        elif conflicting:
            crossing = nearest(conflicting)
            EntranceService._merge(crossing, observation, delay, None, None, None)
            if crossing.status == CROSSING_PENDING:
                crossing.status = CROSSING_UNCERTAIN
                crossing.uncertain_reason = 'conflicting_directions'
            elif crossing.status == CROSSING_RECORDED:
                # Already recorded before the other camera's view arrived (it was delayed):
                # attendance stays as it is, an administrator checks it
                crossing.status = CROSSING_UNCERTAIN
                crossing.uncertain_reason = 'conflicting_directions_after_record'
            outcome = 'conflict'
        else:
            crossing = EntranceCrossing(
                organization_id=camera.organization_id, entrance_id=entrance.id, employee_id=employee.id,
                direction=direction, status=CROSSING_PENDING, capture_time=capture, first_received_at=now,
                finalize_after=now + timedelta(seconds=entrance.hold_seconds or 0.0), delay_seconds=delay,
                delayed=False, confidence=confidence, camera_id=camera.id, config_version=config.active_version,
                observations=[observation], snapshot_b64=snapshot,
            )
            db.session.add(crossing)
        db.session.commit()
        if outcome != 'merged':
            EntranceService._emit_update(crossing)
        EntranceService.finalize_due(now)
        return 200, {'success': True, 'outcome': outcome, 'crossing_id': crossing.id, 'status': crossing.status}

    @staticmethod
    def _merge(crossing, observation, delay, confidence, camera, snapshot):
        observations = list(crossing.observations or [])
        if len(observations) < MAX_OBSERVATIONS:
            observations.append(observation)
        crossing.observations = observations
        crossing.delay_seconds = max(crossing.delay_seconds or 0.0, delay)
        if confidence is not None and (crossing.confidence is None or confidence > crossing.confidence):
            crossing.confidence = confidence
            if camera is not None:
                crossing.camera_id = camera.id
            if snapshot:
                crossing.snapshot_b64 = snapshot

    @staticmethod
    def finalize_due(now=None):
        """Finalize the pending crossings whose wait for other cameras is over. Returns how many."""
        now = now or datetime.utcnow()
        due_ids = [row[0] for row in db.session.query(EntranceCrossing.id)
                   .filter(EntranceCrossing.status == CROSSING_PENDING, EntranceCrossing.finalize_after <= now)
                   .order_by(EntranceCrossing.capture_time.asc()).limit(200).all()]
        done = []
        for crossing_id in due_ids:
            # Each one re-read under a row lock: another worker (or a view being merged into it)
            # may have taken it meanwhile
            query = EntranceCrossing.query.filter_by(id=crossing_id, status=CROSSING_PENDING)
            if _postgres():
                query = query.with_for_update(skip_locked=True)
            crossing = query.first()
            if crossing is None:
                db.session.rollback()
                continue
            try:
                EntranceService._finalize(crossing, now)
                db.session.commit()
                done.append(crossing)
            except Exception:
                db.session.rollback()
                current_app.logger.exception(f'[ENTRANCE] Could not finalize crossing {crossing.id}')
        for crossing in done:
            EntranceService._emit_update(crossing)
            log = getattr(crossing, '_floor_log', None)
            if log is not None:
                from .floor_log_service import FloorLogService
                FloorLogService.publish(log)
        return len(done)

    @staticmethod
    def _finalize(crossing, now):
        entrance = crossing.entrance
        crossing.finalized_at = now
        delay = crossing.delay_seconds or 0.0
        if delay > (entrance.max_delay_seconds or 300.0):
            # Old footage processed late: never turned into attendance automatically
            crossing.status = CROSSING_UNCERTAIN
            crossing.uncertain_reason = 'stale_footage'
            crossing.delayed = True
            return
        crossing.delayed = delay > (entrance.realtime_delay_seconds or 15.0)
        EntranceService._apply_attendance(crossing, crossing.direction)

    @staticmethod
    def _apply_attendance(crossing, direction):
        """Attendance for a crossing, at its capture time (organization-local). The caller commits."""
        from ..utils.modules import has_module, EMPLOYEE_ATTENDANCE
        from ..utils.org_time import utc_to_org_local
        from .attendance_event_service import AttendanceEventService
        from .access_rules_service import AccessRulesService
        from .floor_log_service import FloorLogService

        employee = crossing.employee
        camera = crossing.camera
        if employee is None or employee.deleted_at is not None or not employee.is_active:
            crossing.status = CROSSING_IGNORED
            crossing.uncertain_reason = 'employee_inactive'
            return
        if camera is not None and not camera.attendance_enabled:
            crossing.status = CROSSING_IGNORED
            crossing.uncertain_reason = 'attendance_disabled_for_camera'
            return
        if not has_module(employee.organization_id, EMPLOYEE_ATTENDANCE):
            crossing.status = CROSSING_IGNORED
            crossing.uncertain_reason = 'attendance_module_off'
            return
        event_type = 'CHECK_IN' if direction == 'ENTRY' else 'CHECK_OUT'
        local_time = utc_to_org_local(crossing.capture_time, employee.organization_id)
        record, presence_event = AttendanceEventService.apply_camera_event(
            employee, camera, event_type, local_time, confidence=crossing.confidence,
            snapshot=crossing.snapshot_b64,
        )
        crossing.attendance_record_id = record.id
        crossing.presence_event_id = presence_event.id if presence_event is not None else None
        crossing.status = CROSSING_RECORDED
        if camera is not None:
            # The Entry Log shows the movement; the access decision (and any alert) was already
            # made for the camera's sighting of this person
            decision = AccessRulesService.decide_employee(employee, camera, crossing.capture_time)
            log, _ = FloorLogService.record(
                organization_id=employee.organization_id, person_type='employee', event_time=crossing.capture_time,
                camera=camera, employee=employee, access_status=decision.access_status, reason=decision.reason,
                direction=direction, confidence=crossing.confidence, snapshot=crossing.snapshot_b64,
                alert=None, alert_created=False, presence_event=presence_event, attendance_record=record,
            )
            crossing._floor_log = log

    # ── review ───────────────────────────────────────────────────────────────

    @staticmethod
    def list_crossings(organization_id, entrance_id=None, status=None, employee_id=None, limit=100):
        EntranceService.finalize_due()
        query = EntranceCrossing.query.filter(EntranceCrossing.organization_id == organization_id)
        if entrance_id:
            query = query.filter(EntranceCrossing.entrance_id == entrance_id)
        if status:
            query = query.filter(EntranceCrossing.status.in_([s for s in status.split(',') if s]))
        else:
            query = query.filter(EntranceCrossing.status != CROSSING_TEST)
        if employee_id:
            query = query.filter(EntranceCrossing.employee_id == employee_id)
        return query.order_by(EntranceCrossing.capture_time.desc()).limit(min(max(int(limit), 1), 500)).all()

    @staticmethod
    def get_crossing(crossing_id, organization_id):
        crossing = EntranceCrossing.query.filter_by(id=crossing_id, organization_id=organization_id).first()
        if crossing is None:
            raise NotFoundError('Crossing')
        return crossing

    @staticmethod
    def review(crossing, action, direction=None, note=None, actor=None):
        """approve (record attendance, optionally with the corrected direction) or dismiss an uncertain crossing."""
        if crossing.status != CROSSING_UNCERTAIN:
            raise ConflictError('Only uncertain crossings can be reviewed')
        if action == 'dismiss':
            crossing.status = CROSSING_DISMISSED
        elif action == 'approve':
            direction = str(direction or crossing.direction).upper()
            if direction not in geo.DIRECTIONS:
                raise ValidationError('direction must be ENTRY or EXIT')
            if crossing.attendance_record_id:
                # Attendance was already applied before the conflict appeared: confirm only
                crossing.status = CROSSING_RECORDED
            else:
                crossing.direction = direction
                EntranceService._apply_attendance(crossing, direction)
        else:
            raise ValidationError('action must be approve or dismiss')
        crossing.review_note = (note or '').strip()[:1000] or None
        crossing.reviewed_by = actor
        crossing.reviewed_at = datetime.utcnow()
        db.session.commit()
        log = getattr(crossing, '_floor_log', None)
        if log is not None:
            from .floor_log_service import FloorLogService
            FloorLogService.publish(log)
        EntranceService._emit_update(crossing)
        return crossing

    @staticmethod
    def _emit_update(crossing):
        try:
            socketio.emit('entrance_crossing', crossing.to_dict(), room=f'org_{crossing.organization_id}')
        except Exception:
            pass


def _finalize_forever(app):
    interval = _env_float('ENTRANCE_FINALIZE_SECONDS', 1.0)
    while True:
        started = time.time()
        with app.app_context():
            try:
                EntranceService.finalize_due()
            except Exception:
                db.session.rollback()
                current_app.logger.exception('[ENTRANCE] finalize failed')
            finally:
                db.session.remove()
        socketio.sleep(max(0.2, interval - (time.time() - started)))


def start_crossing_finalizer(app):
    """Finalize held crossings on time even when no new view arrives; ENTRANCE_FINALIZE_SECONDS=0 turns it off."""
    global _finalizer_started
    if _finalizer_started or not _env_float('ENTRANCE_FINALIZE_SECONDS', 1.0):
        return
    _finalizer_started = True
    socketio.start_background_task(_finalize_forever, app)
