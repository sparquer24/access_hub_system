"""JWT staff routes and a separate restricted applicant session."""
from datetime import datetime, timedelta
import hmac
import secrets

from flask import Blueprint, Response, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from ..extensions import db
from ..models import AuditLog, Onboarding, OnboardingFile, User
from ..services import onboarding as flow
from ..services.onboarding_files import MAX_BYTES, POSES, answers, read_file, upload
from ..utils.exceptions import (ValidationError, ForbiddenError, NotFoundError,
                                ConflictError, UnauthorizedError)
from ..utils.modules import EMPLOYEE_ATTENDANCE, assert_module

bp = Blueprint('onboarding', __name__, url_prefix='/api/v2/onboarding')
STAFF = '/organizations/<org_id>'


@bp.after_request
def private(response):
    response.headers['Cache-Control'] = 'private, no-store'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return response


@bp.errorhandler(IntegrityError)
@bp.errorhandler(StaleDataError)
def conflict(error):
    db.session.rollback()
    return jsonify(message='Record changed or account already exists. Refresh and check the invitation.'), 409


def payload():
    if (request.content_length or 0) > 16384:
        raise ValidationError('Form is too large.')
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise ValidationError('Expected a form.')
    return body


def scope(org_id):
    user = db.session.get(User, get_jwt_identity())
    if not user or not user.is_active or user.deleted_at or not user.role:
        raise ForbiddenError()
    role = user.role.name.lower()
    if role != 'super_admin' and user.organization_id != org_id:
        raise ForbiddenError()
    assert_module(org_id, EMPLOYEE_ATTENDANCE)
    if role in ('admin', 'org_admin', 'super_admin'):
        return None
    if role == 'manager':
        employee = user.employee
        if (employee and employee.is_active and employee.deleted_at is None
                and employee.organization_id == org_id and employee.department_id
                and flow.active_departments(org_id, employee.department_id).first()):
            return employee.department_id
    raise ForbiddenError('An active manager assignment or administrator role is required.')


def scoped(org_id, dept):
    query = Onboarding.query.filter_by(organization_id=org_id)
    return query.filter_by(department_id=dept) if dept else query


def version(row, supplied):
    if str(row.version) != str(supplied):
        raise ConflictError('This application changed. Refresh before continuing.')


@bp.route(STAFF, methods=['GET', 'POST'])
@jwt_required()
def queue(org_id):
    dept = scope(org_id)
    if request.method == 'GET':
        rows = scoped(org_id, dept).order_by(Onboarding.updated_at.desc()).all()
        return jsonify(items=[flow.view(r, staff=True) for r in rows],
                       departments=[dict(id=d.id, name=d.name) for d in flow.active_departments(org_id, dept)],
                       shifts=[dict(id=s.id, name=s.name) for s in flow.active_shifts(org_id)],
                       email_enabled=flow.mail_enabled())
    body = payload()
    target = flow.text(body.get('department_id'), 'department', 36)
    if dept and dept != target:
        raise ForbiddenError()
    actor = get_jwt_identity()
    row = flow.invite(org_id, target, body, actor)
    credentials = flow.issue(row, actor, body.get('email_code') is True)
    db.session.commit()
    return jsonify(application=flow.view(row, True, True), **credentials), 201


@bp.route(STAFF + '/<application_id>', methods=['GET', 'POST'])
@jwt_required()
def manage(org_id, application_id):
    query = scoped(org_id, scope(org_id)).filter_by(id=application_id)
    row = (query.with_for_update() if request.method == 'POST' else query).first()
    if not row:
        raise NotFoundError('Application')
    credentials = {}
    if request.method == 'POST':
        body = payload()
        version(row, body.get('version'))
        action = body.get('action')
        actor = get_jwt_identity()
        if action == 'approve':
            flow.approve(row, actor, body)
        elif action in ('changes', 'reissue'):
            if action == 'changes':
                flow.request_changes(row, body, actor)
            elif row.state not in flow.OPEN:
                raise ConflictError('Only open invitations can be reissued.')
            credentials = flow.issue(row, actor, body.get('email_code') is True)
        elif action == 'revoke' and row.state in flow.OPEN:
            flow.invalidate(row)
            row.state, row.draft, row.correction, row.checks = 'revoked', None, None, {}
            OnboardingFile.query.filter_by(application_id=row.id).delete()
            flow.log(row, 'revoked', actor)
        else:
            raise ValidationError('Action not available.')
        db.session.commit()
    return jsonify(application=flow.view(row, True, True), **credentials)


def image_response(row, kind):
    if kind not in row.checks:
        raise NotFoundError('Upload')
    return Response(read_file(row, kind), mimetype='image/jpeg')


@bp.get(STAFF + '/<application_id>/files/<kind>')
@jwt_required()
def review_file(org_id, application_id, kind):
    row = scoped(org_id, scope(org_id)).filter_by(id=application_id).first()
    if not row or row.state not in ('submitted', 'approved') or kind in POSES:
        raise NotFoundError('Document')
    response = image_response(row, kind)
    db.session.add(AuditLog(user_id=get_jwt_identity(), organization_id=org_id,
                            action='viewed_' + kind, entity_type='onboarding', entity_id=row.id))
    db.session.commit()
    return response


@bp.post('/verify')
def verify():
    body = payload()
    token = flow.text(body.get('token'), 'link', 100)
    code = flow.text(body.get('code'), 'code', 16)
    row = Onboarding.query.filter_by(token_hash=flow.digest(token)).with_for_update().first()
    if not row or flow.status(row) not in flow.OPEN:
        raise UnauthorizedError('Link unavailable. Ask your hiring contact for a new invitation.')
    assert_module(row.organization_id, EMPLOYEE_ATTENDANCE)
    if not hmac.compare_digest(row.code_hash, flow.code_hash(row, code)):
        row.attempts += 1
        db.session.commit()
        raise UnauthorizedError('Invalid code. After five failed attempts a new link is required.')
    session = secrets.token_urlsafe(32)
    row.session_hash = flow.digest(session)
    row.session_until = datetime.utcnow() + timedelta(hours=2)
    row.attempts = 0
    if row.state == 'invited':
        row.state = 'progress'
    flow.log(row, 'verified')
    db.session.commit()
    return jsonify(session=session, application=flow.view(row, detail=True))


def applicant():
    token = request.headers.get('X-Onboarding-Session', '')
    if not 32 <= len(token) <= 100:
        raise UnauthorizedError()
    row = Onboarding.query.filter_by(session_hash=flow.digest(token)).with_for_update().first()
    if (not row or flow.status(row) not in ('progress', 'changes')
            or row.session_until <= datetime.utcnow()):
        raise UnauthorizedError('Session ended. Reopen your invitation and verify again.')
    assert_module(row.organization_id, EMPLOYEE_ATTENDANCE)
    return row


@bp.post('/draft')
def draft():
    row = applicant()
    body = payload()
    version(row, body.get('version'))
    if body.get('action') == 'submit':
        flow.submit(row, body.get('confirmed'))
        db.session.commit()
        return jsonify(status='submitted')
    if body.get('action') == 'exit':
        row.session_hash = row.session_until = None
        db.session.commit()
        return jsonify(status='saved')
    flow.save_step(row, body)
    db.session.commit()
    return jsonify(application=flow.view(row, detail=True))


@bp.route('/files/<kind>', methods=['GET', 'PUT'])
def file(kind):
    row = applicant()
    if request.method == 'GET':
        return image_response(row, kind)
    version(row, request.headers.get('X-Draft-Version'))
    if row.correction:
        correction = row.correction
        if not ((correction['step'] == 2 and kind == correction['kind']) or
                (correction['step'] == 3 and kind in POSES)):
            raise ForbiddenError('Only the returned item can be replaced.')
    if kind in POSES and answers(row).get('attendance') != 'capture':
        raise ValidationError('Confirm the attendance photo choice first.')
    if not request.content_length or request.content_length > MAX_BYTES:
        raise ValidationError('Choose a file up to 5 MB.')
    upload(row, kind, request.stream.read(MAX_BYTES + 1))
    row.updated_at = datetime.utcnow()
    db.session.commit()
    return jsonify(application=flow.view(row, detail=True))
