"""Self-service applications remain separate from the active directory."""
from sqlalchemy.orm import deferred
from ..extensions import db


class Onboarding(db.Model):
    __tablename__ = 'employee_onboarding'
    id = db.Column(db.String(36), primary_key=True)
    organization_id = db.Column(db.String(36), db.ForeignKey('organizations.id'), nullable=False)
    department_id = db.Column(db.String(36), db.ForeignKey('departments.id'), nullable=False)
    created_by = db.Column(db.String(36), db.ForeignKey('users.id'), nullable=False)
    email = db.Column(db.String(120), nullable=False)
    name = db.Column(db.String(255), nullable=False)
    job = db.Column(db.JSON(), nullable=False)
    state = db.Column(db.String(20), nullable=False)
    step = db.Column(db.Integer(), nullable=False)
    version = db.Column(db.Integer(), nullable=False)
    draft = deferred(db.Column(db.LargeBinary()))
    checks = db.Column(db.JSON(), nullable=False)
    correction = db.Column(db.JSON())
    history = db.Column(db.JSON(), nullable=False)
    token_hash = db.Column(db.String(64), unique=True)
    code_hash = db.Column(db.String(64))
    attempts = db.Column(db.Integer(), nullable=False)
    session_hash = db.Column(db.String(64), unique=True)
    session_until = db.Column(db.DateTime())
    expires_at = db.Column(db.DateTime(), nullable=False)
    created_at = db.Column(db.DateTime(), nullable=False)
    updated_at = db.Column(db.DateTime(), nullable=False)
    employee_id = db.Column(db.String(36), db.ForeignKey('employees.id'), unique=True)
    __mapper_args__ = {'version_id_col': version}
    __table_args__ = (
        db.Index('ix_onboard_queue', 'organization_id', 'department_id', 'updated_at'),
        db.Index('uq_onboard_email', 'organization_id', 'email', unique=True,
                 postgresql_where=state != 'revoked', sqlite_where=state != 'revoked'),
    )


class OnboardingFile(db.Model):
    __tablename__ = 'onboarding_files'
    application_id = db.Column(db.String(36), db.ForeignKey('employee_onboarding.id', ondelete='CASCADE'), primary_key=True)
    kind = db.Column(db.String(32), primary_key=True)
    content = deferred(db.Column(db.LargeBinary(), nullable=False))
