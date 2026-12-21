"""Onboarding domain rules shared by staff and invite-only endpoints."""
import base64
from datetime import date, datetime, timedelta
from email.message import EmailMessage
import hashlib
import hmac
import os
import re
import secrets
import smtplib
import ssl
import uuid

from flask import current_app
from werkzeug.security import generate_password_hash

from ..extensions import db
from ..models import Department, Employee, Image, Onboarding, Organization, Role, Shift, User
from ..utils.exceptions import ValidationError, ConflictError, APIException
from .onboarding_files import (DOCUMENTS, POSES, answers, discard, enrollment_photos,
                               read_file, save_answers)

OPEN = ('invited', 'progress', 'changes')
FIELDS = (
    ('full_name', 'date_of_birth', 'gender'),
    ('phone_number', 'address'),
    (),
    ('attendance',),
    ('contact_name', 'relation', 'contact_phone'),
    ('job_note',),
)
LIMITS = {'full_name': 255, 'date_of_birth': 10, 'gender': 10, 'phone_number': 32,
          'address': 500, 'attendance': 12, 'contact_name': 120, 'relation': 60,
          'contact_phone': 32, 'job_note': 500}
EMPLOYMENT = ('full_time', 'part_time', 'contract', 'intern')


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def code_hash(row, code):
    return hmac.digest(current_app.secret_key.encode(), f'{row.id}:{code}'.encode(), 'sha256').hex()


def text(value, label, limit, required=True):
    if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
        raise ValidationError(f'Check {label.replace("_", " ")} (up to {limit} characters).')
    return value.strip()


def as_date(value, label):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        raise ValidationError(f'Enter a valid {label}.')


def active_departments(org, department=None):
    query = Department.query.filter_by(organization_id=org, is_active=True, deleted_at=None)
    return query.filter_by(id=department) if department else query


def active_shifts(org):
    return Shift.query.filter_by(organization_id=org, is_active=True)


def job_details(org, dept, data):
    department = active_departments(org, dept).first() if dept else None
    if not department:
        raise ValidationError('Select an active department.')
    shift_id = text(data.get('shift_id', ''), 'shift', 36, False)
    shift = active_shifts(org).filter_by(id=shift_id).first() if shift_id else None
    if shift_id and not shift:
        raise ValidationError('Select an active shift.')
    if data.get('employment_type') not in EMPLOYMENT:
        raise ValidationError('Choose an employment type.')
    documents = data.get('documents')
    if (not isinstance(documents, list) or 'identity' not in documents or
            any(kind not in DOCUMENTS for kind in documents) or len(documents) > len(DOCUMENTS)):
        raise ValidationError('Choose the required documents.')
    return dict(department=department.name, shift_id=shift_id, shift=shift.name if shift else '',
                designation=text(data.get('designation'), 'designation', 128),
                joining_date=as_date(data.get('joining_date'), 'joining date').isoformat(),
                employment_type=data['employment_type'], documents=list(dict.fromkeys(documents)))


def log(row, event, actor=None):
    row.updated_at = datetime.utcnow()
    row.history = [*row.history, dict(event=event, actor=actor, at=row.updated_at.isoformat()+'Z')]


def invalidate(row):
    row.token_hash = row.code_hash = row.session_hash = row.session_until = None


def mail_enabled():
    return bool(os.getenv('ONBOARDING_SMTP_HOST') and os.getenv('ONBOARDING_SMTP_FROM'))


def send_code(row, code):
    if not mail_enabled():
        raise ValidationError('Email delivery is not configured.')
    msg = EmailMessage()
    msg['Subject'] = 'Your AccessHub onboarding code'
    msg['From'] = os.environ['ONBOARDING_SMTP_FROM']
    msg['To'] = row.email
    msg.set_content(f'Your private onboarding code is {code}. Use it with the link from your hiring contact. '
                    'Keep it private. If you did not expect this invitation, ignore this message.')
    try:
        with smtplib.SMTP(os.environ['ONBOARDING_SMTP_HOST'],
                          int(os.getenv('ONBOARDING_SMTP_PORT', '587')), timeout=10) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            if os.getenv('ONBOARDING_SMTP_USER'):
                smtp.login(os.environ['ONBOARDING_SMTP_USER'], os.environ.get('ONBOARDING_SMTP_PASSWORD', ''))
            smtp.send_message(msg)
    except (OSError, ValueError, smtplib.SMTPException):
        raise APIException('Code delivery failed. Check the mail settings or share the code separately.', 503)


def issue(row, actor, by_email):
    invalidate(row)
    token = secrets.token_urlsafe(32)
    code = f'{secrets.randbelow(100000000):08d}'
    row.token_hash, row.code_hash = digest(token), code_hash(row, code)
    row.attempts = 0
    row.expires_at = datetime.utcnow() + timedelta(days=7)
    log(row, 'link_issued', actor)
    db.session.flush()
    if by_email:
        send_code(row, code)
    return {'token': token, 'code': None if by_email else code}


def invite(org, dept, data, actor):
    email = text(data.get('email'), 'email', 120).lower()
    if not re.fullmatch(r"[a-z0-9._+%-]+@[a-z0-9.-]+[.][a-z]{2,63}", email):
        raise ValidationError('Enter a valid email address.')
    if (User.query.filter_by(organization_id=org, email=email).first() or
            Onboarding.query.filter_by(organization_id=org, email=email).filter(
                Onboarding.state != 'revoked').first()):
        raise ConflictError('An employee or invitation already exists. Check the queue to reissue a link.')
    row = Onboarding(id=str(uuid.uuid4()), organization_id=org, department_id=dept,
                     email=email, name=text(data.get('name'), 'name', 255),
                     created_by=actor, created_at=datetime.utcnow(), step=0, state='invited',
                     job=job_details(org, dept, data), checks={}, history=[])
    save_answers(row, {'full_name': row.name})
    db.session.add(row)
    return row


def missing(row, data):
    result = {}
    for i, keys in enumerate(FIELDS):
        for key in keys:
            if key != 'job_note' and not data.get(key):
                result[key] = i
    for key in ('portrait', *row.job['documents']):
        if key not in row.checks:
            result[key] = 2
    if data.get('attendance') == 'capture' and not all(k in row.checks for k in POSES):
        result['face'] = 3
    return result


def validate_step(step, data):
    if step == 0:
        if as_date(data.get('date_of_birth'), 'birth date') >= date.today():
            raise ValidationError('Birth date must be in the past.')
        if data.get('gender') not in ('male', 'female', 'other'):
            raise ValidationError('Choose a gender.')
    if step in (1, 4):
        number = data.get('phone_number' if step == 1 else 'contact_phone', '')
        if not re.fullmatch(r'\+?[0-9 ()-]+', number) or not 7 <= len(re.sub(r'\D', '', number)) <= 15:
            raise ValidationError('Enter a phone number with 7 to 15 digits.')
    if step == 3 and data.get('attendance') not in ('capture', 'assistance'):
        raise ValidationError('Choose face capture or request assistance.')


def save_step(row, body):
    step, values = body.get('step'), body.get('values')
    if type(step) is not int or not 0 <= step < len(FIELDS) or not isinstance(values, dict):
        raise ValidationError('Invalid step.')
    if row.correction and row.correction['step'] != step:
        raise ValidationError('Only the returned section can be edited.')
    if set(values).difference(FIELDS[step]):
        raise ValidationError('Unexpected fields for this step.')
    data = answers(row)
    for key, value in values.items():
        data[key] = text(value, key, LIMITS[key], False)
    if step == 3:
        validate_step(step, data)
        if data.get('attendance') == 'assistance' or body.get('reset') is True:
            discard(row, POSES)
        if data.get('attendance') == 'capture' and 'consented_at' not in data:
            if body.get('consent') is not True:
                raise ValidationError('Confirm your attendance photo choice.')
            data['consented_at'] = datetime.utcnow().isoformat() + 'Z'
        if data.get('attendance') != 'capture':
            data.pop('consented_at', None)
    if body.get('advance') is True:
        if step in missing(row, data).values():
            raise ValidationError('Complete the required items before continuing.')
        validate_step(step, data)
        row.step = 6 if row.correction or body.get('review') is True else step+1
    else:
        row.step = step
    save_answers(row, data)
    row.updated_at = datetime.utcnow()


def submit(row, confirmed):
    data = answers(row)
    if confirmed is not True or missing(row, data):
        raise ValidationError('Complete the required items and confirm your details.')
    for i in range(len(FIELDS)):
        validate_step(i, data)
    row.state, row.step = 'submitted', 6
    invalidate(row)
    log(row, 'submitted')


def request_changes(row, body, actor):
    if row.state != 'submitted':
        raise ConflictError('Only a submitted application can be returned.')
    step, kind = body.get('step'), body.get('kind')
    if type(step) is not int or not 0 <= step <= 5:
        raise ValidationError('Choose a section to correct.')
    if step == 2:
        if kind not in ('portrait', *row.job['documents']):
            raise ValidationError('Select the file to replace.')
        discard(row, [kind])
    elif step == 3:
        discard(row, POSES)
        data = answers(row)
        data.pop('attendance', None)
        data.pop('consented_at', None)
        save_answers(row, data)
    row.correction = dict(step=step, kind=kind if step == 2 else None,
                          note=text(body.get('note'), 'correction reason', 500))
    row.state, row.step = 'changes', step
    log(row, 'changes_requested', actor)


def approve(row, actor, body):
    if row.state != 'submitted':
        raise ConflictError('This submission has already been handled.')
    data = answers(row)
    if body.get('confirmed') is not True or missing(row, data):
        raise ValidationError('Check all documents and the job assignment first.')
    job = job_details(row.organization_id, row.department_id, row.job)
    if data.get('job_note') and body.get('resolved') is not True:
        raise ValidationError('Resolve the employee’s job note before approval.')
    role = Role.query.filter(db.func.lower(Role.name) == 'employee').first()
    if not role:
        raise ConflictError('Set up the employee role first.')
    employee_id = str(uuid.uuid4())
    user_id = str(uuid.uuid4())
    # No password is delivered. Staff can explicitly grant sign-in via Employee Access.
    user = User(id=user_id, organization_id=row.organization_id, role_id=role.id, is_active=False,
                email=row.email, username='emp.' + user_id.replace('-', ''),
                password_hash=generate_password_hash(secrets.token_urlsafe(32)))
    photos = enrollment_photos(row) if data['attendance'] == 'capture' else []
    employee = Employee(
        id=employee_id, organization_id=row.organization_id, department_id=row.department_id,
        user=user, employee_code='EMP-' + employee_id.replace('-', '')[:12].upper(),
        full_name=data['full_name'], date_of_birth=date.fromisoformat(data['date_of_birth']),
        gender=data['gender'], address=data['address'], phone_number=data['phone_number'],
        emergency_contact=dict(name=data['contact_name'], phone=data['contact_phone'], relation=data['relation']),
        shift_id=job['shift_id'] or None, joining_date=date.fromisoformat(job['joining_date']),
        employment_type=job['employment_type'], designation=job['designation'],
        face_enrollment_status='processing' if photos else 'none', face_enrollment_updated_at=datetime.utcnow())
    portrait = Image(entity_type='employee', entity_id=employee_id, organization_id=row.organization_id,
                     image_type='portrait', primary=True,
                     image_base64=base64.b64encode(read_file(row, 'portrait')).decode())
    db.session.add_all([user, employee, portrait])
    db.session.flush()
    row.employee_id, row.name, row.state = employee_id, employee.full_name, 'approved'
    row.correction = None
    log(row, 'approved', actor)
    # Commit the entire assignment once, before any worker can see it.
    db.session.commit()
    if photos:
        from ..api.embedding_gen.routes import _start
        from ..utils.face_enrollment_background import FASTAPI_EMBEDDING_URL
        try:
            _start(Employee, 'employee_id', FASTAPI_EMBEDDING_URL, '[ONBOARD]', employee_id,
                   photos, row.organization_id)
        except Exception:
            db.session.rollback()
            employee.face_enrollment_status = 'failed'
            employee.face_enrollment_error = 'Could not start enrollment. Retry from Employees.'
            db.session.commit()


def status(row):
    if row.state in OPEN and row.expires_at <= datetime.utcnow():
        return 'expired'
    if row.state in OPEN and row.attempts >= 5:
        return 'locked'
    return row.state


def view(row, staff=False, detail=False):
    result = dict(id=row.id, version=row.version, email=row.email, name=row.name,
                  status=status(row), step=row.step, job=row.job,
                  updated_at=row.updated_at.isoformat()+'Z', expires_at=row.expires_at.isoformat()+'Z',
                  files=list(row.checks), correction=row.correction)
    if row.employee_id:
        emp = db.session.get(Employee, row.employee_id)
        result['employee_id'] = row.employee_id
        result['enrollment'] = emp.enrollment_state if emp else 'unavailable'
    if detail:
        if staff:
            result['history'] = row.history
        if not staff or row.state in ('submitted', 'approved'):
            result['values'] = answers(row)
            result['missing'] = missing(row, result['values'])
            result['organization'] = db.session.get(Organization, row.organization_id).name
    return result
