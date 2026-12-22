from datetime import datetime, time, timedelta, timezone

from sqlalchemy.exc import IntegrityError

from ..extensions import db
from ..models import Employee, Organization, TaskSession
from ..utils.exceptions import ConflictError, ForbiddenError, ValidationError
from ..utils.org_time import org_today, org_zone


def stop_organization_tasks(org_id):
    # Flush the disabled flag first, taking the row lock before closing timers.
    db.session.flush()
    TaskSession.query.filter_by(organization_id=org_id, stopped_at=None).update(
        {'stopped_at': datetime.utcnow()})


def employee_timer(user_id, org_id, action=None, body=None):
    employee = Employee.query.filter_by(user_id=user_id, organization_id=org_id,
                                        deleted_at=None, is_active=True).first()
    if not employee:
        raise ForbiddenError('An active employee profile is required')
    sessions = TaskSession.query.filter_by(employee_id=employee.id, organization_id=org_id)
    body = body if isinstance(body, dict) else {}
    if action == 'start':
        task = body.get('task')
        if not isinstance(task, str) or not 1 <= len(task.strip()) <= 160:
            raise ValidationError('Enter a task name of up to 160 characters')
        # Serialize with organization deactivation. The unique index covers competing tabs.
        if not Organization.query.filter_by(id=org_id, is_active=True).with_for_update(read=True).first():
            raise ForbiddenError('Organization is inactive')
        db.session.add(TaskSession(employee_id=employee.id, organization_id=org_id,
                                   task=task.strip(), started_at=datetime.utcnow()))
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            if sessions.filter_by(stopped_at=None).first():
                raise ConflictError('A timer is already running')
            raise
    elif action == 'stop':
        session_id = body.get('id')
        if not isinstance(session_id, str) or not sessions.filter_by(id=session_id, stopped_at=None).update(
                {'stopped_at': datetime.utcnow()}):
            raise ConflictError('This timer is no longer running')
        db.session.commit()

    running = sessions.filter_by(stopped_at=None).first()
    recent = sessions.filter(TaskSession.stopped_at.isnot(None)).order_by(TaskSession.stopped_at.desc()).limit(5)
    return {
        'running': {'id': running.id, 'task': running.task,
                    'elapsed': int((datetime.utcnow() - running.started_at).total_seconds())} if running else None,
        'recent': [{'id': row.id, 'task': row.task, 'started_at': row.started_at.isoformat() + 'Z',
                    'seconds': int((row.stopped_at - row.started_at).total_seconds())} for row in recent],
    }


def task_report(org_id, department_id, period):
    today = org_today(org_id)
    month = today.replace(day=1)
    previous_end = month - timedelta(days=1)
    starts = {
        'this_week': today - timedelta(days=(today.weekday() + 1) % 7),
        'this_month': month,
        'last_month': previous_end.replace(day=1),
        'last_3_months': (previous_end.replace(day=1) - timedelta(days=1)).replace(day=1),
        'this_year': month.replace(month=1),
    }
    if period not in starts:
        raise ValidationError('Invalid report period')
    first = starts[period]
    last = previous_end if period == 'last_month' else today
    zone = org_zone(org_id)

    def midnight(day):
        return datetime.combine(day, time.min, zone).astimezone(timezone.utc).replace(tzinfo=None)

    start, end = midnight(first), midnight(last + timedelta(days=1))
    query = (db.session.query(TaskSession, Employee.full_name, Employee.employee_code)
             .join(Employee, Employee.id == TaskSession.employee_id)
             .filter(TaskSession.organization_id == org_id, Employee.organization_id == org_id,
                     TaskSession.started_at < end,
                     db.or_(TaskSession.stopped_at.is_(None), TaskSession.stopped_at > start)))
    if department_id:
        query = query.filter(Employee.department_id == department_id)

    rows = {}
    for session, name, code in query.order_by(Employee.full_name, TaskSession.task):
        row = rows.setdefault((session.employee_id, session.task), {
            'employee': name, 'code': code, 'task': session.task,
            'sessions': 0, 'seconds': 0, 'running': False,
        })
        if session.stopped_at is None:
            row['running'] = True
            continue
        row['sessions'] += 1
        row['seconds'] += (min(end, session.stopped_at) - max(start, session.started_at)).total_seconds()
    for row in rows.values():
        row['seconds'] = int(row['seconds'])
    return {'start_date': first.isoformat(), 'end_date': last.isoformat(), 'timezone': str(zone),
            'rows': list(rows.values()), 'seconds': sum(row['seconds'] for row in rows.values())}
