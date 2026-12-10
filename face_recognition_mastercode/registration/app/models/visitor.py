from app import db
import uuid
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func


class RegistrationDetails(db.Model):
    __tablename__ = 'registration_details'

    aadharcard = db.Column(db.String, primary_key=True)
    name = db.Column(db.String, nullable=False)
    phonenumber = db.Column(db.String, nullable=False)
    location = db.Column(db.String, nullable=False)
    initial_entry_timestamp = db.Column(db.DateTime, default=func.now())
    latest_entry_timestamp = db.Column(db.DateTime, default=func.now(), onupdate=func.now())
    restricted = db.Column(db.Boolean, default=False)

    # Relationships
    access_logs = db.relationship('AccessLog', backref='registration', lazy=True)
    movement_logs = db.relationship('MovementLog', backref='registration', lazy=True)


class AccessLog(db.Model):
    __tablename__ = 'access_logs'

    id = db.Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    aadharcard = db.Column(db.String, db.ForeignKey('registration_details.aadharcard'), nullable=False)
    phonenumber = db.Column(db.String, nullable=False)
    location = db.Column(db.String, nullable=False)
    access_date = db.Column(db.Date, nullable=False)
    tower = db.Column(db.String, nullable=False)
    floor = db.Column(db.Integer, nullable=False)
    purpose = db.Column(db.String)
    whom = db.Column(db.String)
    timestamp = db.Column(db.Time, nullable=False)

    # Relationships
    movement_logs = db.relationship('MovementLog', backref='access_log', lazy=True)


class MovementLog(db.Model):
    __tablename__ = 'movement_logs'

    id = db.Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    aadharcard = db.Column(db.String, db.ForeignKey('registration_details.aadharcard'), nullable=False)
    access_log_id = db.Column(UUID(as_uuid=True), db.ForeignKey('access_logs.id'), nullable=True)

    name = db.Column(db.String)
    phonenumber = db.Column(db.String)
    entry_time = db.Column(db.DateTime, nullable=False)
    tower = db.Column(db.String)
    floor = db.Column(db.Integer, nullable=False)
    camera_id = db.Column(db.String)
