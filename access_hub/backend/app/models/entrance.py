"""
Physical entrances and direction-based attendance.

  Entrance                  a physical gate / door / reception area of one organization
  CameraEntranceConfig      one camera's role at an entrance and the boundaries drawn on its
                            view (lines, inside / outside zones, direction, sensitivity). The
                            draft is what the administrator edits; active_config is the
                            validated copy the pipeline runs. Editing never changes the active
                            copy until the new version is validated and activated.
  CameraEntranceConfigHistory  every save / validation / activation, with a full snapshot
  EntranceCrossing          one physical crossing of one person at one entrance: the views of
                            every camera that saw it are merged into it (observations), so two
                            cameras watching the same door from opposite sides record ONE event

Everything carries organization_id and is only ever read through it (tenant isolation).
"""
import uuid
from datetime import datetime

from ..extensions import db

ROLES = ('ENTRY', 'EXIT', 'BOTH', 'MONITOR')

# Configuration status (the stored part; "camera unavailable" is derived from live camera status)
STATUS_NOT_CONFIGURED = 'not_configured'
STATUS_VALIDATION_REQUIRED = 'validation_required'   # saved, not (yet) validated in this version
STATUS_CONFIGURED = 'configured'                     # this version passed validation: ready to activate
STATUS_ACTIVE = 'active'                             # this version is the one running

# Crossing status
CROSSING_PENDING = 'pending'        # waiting for the other cameras' views (correlation window)
CROSSING_RECORDED = 'recorded'      # applied to attendance
CROSSING_UNCERTAIN = 'uncertain'    # conflicting views or stale footage: an administrator decides
CROSSING_DISMISSED = 'dismissed'    # an administrator rejected it
CROSSING_IGNORED = 'ignored'        # nothing to record (attendance off for the camera / organization)
CROSSING_TEST = 'test'              # from a draft configuration being validated: never attendance


def _uuid():
    return str(uuid.uuid4())


def _iso(dt):
    return dt.isoformat() if dt else None


class Entrance(db.Model):
    __tablename__ = 'entrances'

    id = db.Column(db.String(36), primary_key=True, default=_uuid)
    organization_id = db.Column(db.String(36), db.ForeignKey('organizations.id', ondelete='CASCADE'),
                                nullable=False, index=True)
    location_id = db.Column(db.String(36), db.ForeignKey('locations.id', ondelete='SET NULL'), nullable=True)
    name = db.Column(db.String(120), nullable=False)
    description = db.Column(db.Text, nullable=True)
    # Views of one crossing from different cameras are merged when their capture times are
    # at most this far apart
    correlation_window_seconds = db.Column(db.Float, nullable=False, default=10.0)
    # A crossing waits this long after its first view for the other cameras before it is recorded
    hold_seconds = db.Column(db.Float, nullable=False, default=4.0)
    # Footage older than this when processed is "delayed": recorded at its capture time and marked
    realtime_delay_seconds = db.Column(db.Float, nullable=False, default=15.0)
    # Footage older than this is never recorded automatically: the crossing is uncertain
    max_delay_seconds = db.Column(db.Float, nullable=False, default=300.0)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
    deleted_at = db.Column(db.DateTime, nullable=True)

    location = db.relationship('Location')

    __table_args__ = (
        db.Index('uq_org_entrance_name_active', 'organization_id', 'name', unique=True,
                 postgresql_where=db.text('deleted_at IS NULL')),
    )

    def to_dict(self):
        return {
            'id': self.id,
            'organization_id': self.organization_id,
            'location_id': self.location_id,
            'location_name': self.location.name if self.location else None,
            'name': self.name,
            'description': self.description,
            'correlation_window_seconds': self.correlation_window_seconds,
            'hold_seconds': self.hold_seconds,
            'realtime_delay_seconds': self.realtime_delay_seconds,
            'max_delay_seconds': self.max_delay_seconds,
            'is_active': self.is_active,
            'created_at': _iso(self.created_at),
            'updated_at': _iso(self.updated_at),
        }


class CameraEntranceConfig(db.Model):
    __tablename__ = 'camera_entrance_configs'

    id = db.Column(db.String(36), primary_key=True, default=_uuid)
    organization_id = db.Column(db.String(36), db.ForeignKey('organizations.id', ondelete='CASCADE'),
                                nullable=False, index=True)
    camera_id = db.Column(db.String(36), db.ForeignKey('cameras.id', ondelete='CASCADE'),
                          nullable=False, unique=True)
    entrance_id = db.Column(db.String(36), db.ForeignKey('entrances.id', ondelete='CASCADE'),
                            nullable=False, index=True)

    # Draft (what the administrator edits)
    config = db.Column(db.JSON, nullable=False)       # crossing_geometry configuration
    version = db.Column(db.Integer, nullable=False, default=1)
    status = db.Column(db.String(30), nullable=False, default=STATUS_VALIDATION_REQUIRED)
    validated_version = db.Column(db.Integer, nullable=True)
    validation_result = db.Column(db.JSON, nullable=True)
    validated_at = db.Column(db.DateTime, nullable=True)
    validated_by = db.Column(db.String(120), nullable=True)

    # What the pipeline runs
    active_config = db.Column(db.JSON, nullable=True)
    active_version = db.Column(db.Integer, nullable=True)
    activated_at = db.Column(db.DateTime, nullable=True)
    activated_by = db.Column(db.String(120), nullable=True)

    updated_by = db.Column(db.String(120), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    camera = db.relationship('Camera')
    entrance = db.relationship('Entrance')

    def to_dict(self):
        return {
            'id': self.id,
            'organization_id': self.organization_id,
            'camera_id': self.camera_id,
            'camera_name': self.camera.name if self.camera else None,
            'camera_type': self.camera.camera_type if self.camera else None,
            'entrance_id': self.entrance_id,
            'config': self.config,
            'version': self.version,
            'status': self.status,
            'validated_version': self.validated_version,
            'validation_result': self.validation_result,
            'validated_at': _iso(self.validated_at),
            'validated_by': self.validated_by,
            'active_config': self.active_config,
            'active_version': self.active_version,
            'activated_at': _iso(self.activated_at),
            'activated_by': self.activated_by,
            'updated_by': self.updated_by,
            'updated_at': _iso(self.updated_at),
        }


class CameraEntranceConfigHistory(db.Model):
    __tablename__ = 'camera_entrance_config_history'

    id = db.Column(db.String(36), primary_key=True, default=_uuid)
    organization_id = db.Column(db.String(36), db.ForeignKey('organizations.id', ondelete='CASCADE'),
                                nullable=False, index=True)
    camera_id = db.Column(db.String(36), db.ForeignKey('cameras.id', ondelete='CASCADE'), nullable=False, index=True)
    entrance_id = db.Column(db.String(36), db.ForeignKey('entrances.id', ondelete='CASCADE'), nullable=True)
    version = db.Column(db.Integer, nullable=True)
    # saved | validated | validation_failed | activated | deactivated | removed
    action = db.Column(db.String(30), nullable=False)
    snapshot = db.Column(db.JSON, nullable=True)
    note = db.Column(db.Text, nullable=True)
    actor = db.Column(db.String(120), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, index=True)

    def to_dict(self):
        return {
            'id': self.id,
            'camera_id': self.camera_id,
            'entrance_id': self.entrance_id,
            'version': self.version,
            'action': self.action,
            'snapshot': self.snapshot,
            'note': self.note,
            'actor': self.actor,
            'created_at': _iso(self.created_at),
        }


class EntranceCrossing(db.Model):
    __tablename__ = 'entrance_crossings'

    id = db.Column(db.String(36), primary_key=True, default=_uuid)
    organization_id = db.Column(db.String(36), db.ForeignKey('organizations.id', ondelete='CASCADE'),
                                nullable=False, index=True)
    entrance_id = db.Column(db.String(36), db.ForeignKey('entrances.id', ondelete='CASCADE'),
                            nullable=False, index=True)
    employee_id = db.Column(db.String(36), db.ForeignKey('employees.id', ondelete='SET NULL'),
                            nullable=True, index=True)
    direction = db.Column(db.String(10), nullable=False)          # ENTRY | EXIT
    status = db.Column(db.String(20), nullable=False, default=CROSSING_PENDING, index=True)
    # When the person crossed (capture time of the first view, naive UTC), never when it was processed
    capture_time = db.Column(db.DateTime, nullable=False, index=True)
    first_received_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    finalize_after = db.Column(db.DateTime, nullable=True, index=True)
    finalized_at = db.Column(db.DateTime, nullable=True)
    # Largest frame delay of its views (seconds between capture and processing)
    delay_seconds = db.Column(db.Float, nullable=True)
    delayed = db.Column(db.Boolean, nullable=False, default=False)
    confidence = db.Column(db.Float, nullable=True)
    camera_id = db.Column(db.String(36), db.ForeignKey('cameras.id', ondelete='SET NULL'), nullable=True)
    config_version = db.Column(db.Integer, nullable=True)
    # [{camera_id, direction, capture_time, received_at, delay_seconds, track_id, confidence,
    #   config_version, boundary_id}]
    observations = db.Column(db.JSON, nullable=False, default=list)
    uncertain_reason = db.Column(db.String(60), nullable=True)
    review_note = db.Column(db.Text, nullable=True)
    reviewed_by = db.Column(db.String(120), nullable=True)
    reviewed_at = db.Column(db.DateTime, nullable=True)
    attendance_record_id = db.Column(db.String(36), db.ForeignKey('attendance_records.id', ondelete='SET NULL'),
                                     nullable=True)
    presence_event_id = db.Column(db.String(36), nullable=True)
    snapshot_b64 = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    entrance = db.relationship('Entrance')
    employee = db.relationship('Employee')
    camera = db.relationship('Camera')

    __table_args__ = (
        db.Index('ix_entrance_crossings_lookup', 'entrance_id', 'employee_id', 'capture_time'),
    )

    def to_dict(self, include_snapshot=False):
        data = {
            'id': self.id,
            'organization_id': self.organization_id,
            'entrance_id': self.entrance_id,
            'entrance_name': self.entrance.name if self.entrance else None,
            'employee_id': self.employee_id,
            'employee_name': self.employee.full_name if self.employee else None,
            'direction': self.direction,
            'status': self.status,
            'capture_time': _iso(self.capture_time),
            'first_received_at': _iso(self.first_received_at),
            'finalized_at': _iso(self.finalized_at),
            'delay_seconds': self.delay_seconds,
            'delayed': self.delayed,
            'confidence': self.confidence,
            'camera_id': self.camera_id,
            'camera_name': self.camera.name if self.camera else None,
            'config_version': self.config_version,
            'observations': self.observations or [],
            'camera_count': len({o.get('camera_id') for o in (self.observations or [])}),
            'uncertain_reason': self.uncertain_reason,
            'review_note': self.review_note,
            'reviewed_by': self.reviewed_by,
            'reviewed_at': _iso(self.reviewed_at),
            'attendance_record_id': self.attendance_record_id,
            'has_snapshot': bool(self.snapshot_b64),
        }
        if include_snapshot and self.snapshot_b64:
            data['snapshot'] = f"data:image/jpeg;base64,{self.snapshot_b64}"
        return data
