"""
Access rules (see services/access_rules_service.py):
zones with a policy and open hours, grants (who may enter a zone, optionally only
for a while), the zones a visit allows, and the watchlist / blocklist.
"""
import uuid
from datetime import datetime

from ..extensions import db

ZONE_POLICIES = ('public', 'staff_only', 'restricted', 'no_entry')
ZONE_SCHEDULES = ('always', 'working_hours', 'custom')
GRANT_SUBJECTS = ('all_employees', 'department', 'role', 'designation', 'employment_type',
                  'employee', 'visitor_type', 'visitor')
WATCH_LEVELS = ('blocked', 'watch')
SEVERITIES = ('critical', 'warning', 'info')


def _uuid():
    return str(uuid.uuid4())


def _time(value):
    return value.strftime('%H:%M') if value else None


def _iso(value):
    return value.isoformat() + 'Z' if value else None


class AccessZone(db.Model):
    """A named area (lobby, office floors, server room, roof) whose cameras share one policy."""
    __tablename__ = 'access_zones'

    id = db.Column(db.String(36), primary_key=True, default=_uuid)
    organization_id = db.Column(db.String(36), db.ForeignKey('organizations.id', ondelete='CASCADE'),
                                nullable=False, index=True)
    name = db.Column(db.String(120), nullable=False)
    description = db.Column(db.String(500))
    policy = db.Column(db.String(20), nullable=False, default='staff_only')
    # When the zone is open: always, the organization's working hours, or custom hours
    schedule = db.Column(db.String(20), nullable=False, default='always')
    custom_start = db.Column(db.Time)
    custom_end = db.Column(db.Time)
    custom_days = db.Column(db.JSON)  # ISO weekdays, 1 = Monday ... 7 = Sunday
    alert_unknown = db.Column(db.Boolean, nullable=False, default=True)
    # Override the policy's default alert severity
    severity = db.Column(db.String(20))
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_by = db.Column(db.String(36))
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    grants = db.relationship('AccessGrant', backref='zone', cascade='all, delete-orphan', lazy='dynamic')

    __table_args__ = (db.UniqueConstraint('organization_id', 'name', name='uq_access_zones_org_name'),)

    def to_dict(self, camera_ids=None):
        out = {
            'id': self.id, 'organization_id': self.organization_id, 'name': self.name,
            'description': self.description, 'policy': self.policy, 'schedule': self.schedule,
            'custom_start': _time(self.custom_start), 'custom_end': _time(self.custom_end),
            'custom_days': self.custom_days or [], 'alert_unknown': self.alert_unknown,
            'severity': self.severity, 'is_active': self.is_active,
            'created_at': _iso(self.created_at), 'updated_at': _iso(self.updated_at),
        }
        if camera_ids is not None:
            out['camera_ids'] = camera_ids
        return out


class AccessGrant(db.Model):
    """Who may enter a zone: a group (department, role, ...) or one person, optionally for a while."""
    __tablename__ = 'access_grants'

    id = db.Column(db.String(36), primary_key=True, default=_uuid)
    organization_id = db.Column(db.String(36), db.ForeignKey('organizations.id', ondelete='CASCADE'),
                                nullable=False, index=True)
    zone_id = db.Column(db.String(36), db.ForeignKey('access_zones.id', ondelete='CASCADE'),
                        nullable=False, index=True)
    subject_type = db.Column(db.String(30), nullable=False)
    # department / employee / visitor id, or a role name / designation / employment or visitor type
    subject_id = db.Column(db.String(36))
    subject_value = db.Column(db.String(128))
    any_time = db.Column(db.Boolean, nullable=False, default=False)  # also outside the zone's open hours
    valid_from = db.Column(db.DateTime)   # UTC; None = no start
    valid_until = db.Column(db.DateTime)  # UTC; None = no end
    note = db.Column(db.String(255))
    created_by = db.Column(db.String(36))
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id, 'zone_id': self.zone_id, 'subject_type': self.subject_type,
            'subject_id': self.subject_id, 'subject_value': self.subject_value, 'any_time': self.any_time,
            'valid_from': _iso(self.valid_from), 'valid_until': _iso(self.valid_until), 'note': self.note,
            'created_at': _iso(self.created_at),
        }


visit_allowed_zones = db.Table(
    'visit_allowed_zones',
    db.Column('visit_id', db.String(36), db.ForeignKey('visitor_history_details.id', ondelete='CASCADE'),
              primary_key=True),
    db.Column('zone_id', db.String(36), db.ForeignKey('access_zones.id', ondelete='CASCADE'), primary_key=True),
)


class AccessWatchlist(db.Model):
    """Blocked (always a critical alert) or watched (a warning alert) employees and visitors."""
    __tablename__ = 'access_watchlist'

    id = db.Column(db.String(36), primary_key=True, default=_uuid)
    organization_id = db.Column(db.String(36), db.ForeignKey('organizations.id', ondelete='CASCADE'),
                                nullable=False, index=True)
    person_type = db.Column(db.String(20), nullable=False)  # employee | visitor
    employee_id = db.Column(db.String(36), db.ForeignKey('employees.id', ondelete='CASCADE'), index=True)
    visitor_id = db.Column(db.String(36), db.ForeignKey('visitors.id', ondelete='CASCADE'), index=True)
    level = db.Column(db.String(20), nullable=False, default='blocked')
    reason = db.Column(db.String(500))
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    expires_at = db.Column(db.DateTime)  # UTC; None = until removed
    created_by = db.Column(db.String(36))
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    employee = db.relationship('Employee')
    visitor = db.relationship('OrganizationVisitor')

    def to_dict(self):
        return {
            'id': self.id, 'person_type': self.person_type, 'employee_id': self.employee_id,
            'visitor_id': self.visitor_id,
            'name': (self.employee.full_name if self.employee else self.visitor.name if self.visitor else None),
            'level': self.level, 'reason': self.reason, 'is_active': self.is_active,
            'expires_at': _iso(self.expires_at), 'created_at': _iso(self.created_at),
        }
