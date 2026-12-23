"""
Notification service for late check-in alerts, absent staff scanning,
and leave/attendance request decision notifications.
"""
from sqlalchemy import or_, and_
from datetime import datetime, date, timedelta
import uuid

from ..extensions import db, socketio
from ..models import (
    Notification,
    Employee,
    AttendanceRecord,
    LeaveRequest,
    User,
    Department,
    Shift,
)
from ..utils.org_time import org_now
from ..utils.modules import active_org_id


class NotificationService:
    """Service for managing and dispatching system notifications."""

    @staticmethod
    def create_notification(organization_id, type, title, message, user_id=None, employee_id=None, data=None):
        """
        Create a notification record in DB and broadcast via SocketIO.
        """
        if not active_org_id(organization_id):
            return None
        notif = Notification(
            id=str(uuid.uuid4()),
            organization_id=organization_id,
            user_id=user_id,
            employee_id=employee_id,
            type=type,
            title=title,
            message=message,
            data=data or {},
            is_read=False,
            created_at=datetime.utcnow(),
        )
        db.session.add(notif)
        db.session.commit()

        # Emit realtime event via SocketIO
        try:
            payload = notif.to_dict()
            if user_id:
                socketio.emit('new_notification', payload, room=f'user_{user_id}')
            else:
                socketio.emit('new_notification', payload, room=f'org_{organization_id}')
        except Exception:
            pass

        # Security alerts also go to the admins' browsers as a push, so they arrive
        # while the app is closed or nobody is logged in
        try:
            from . import push_service
            push_service.send_alert(notif)
        except Exception:
            import logging
            logging.getLogger(__name__).exception('[PUSH] alert push failed')

        return notif

    @staticmethod
    def mark_alert_notifications_read(organization_id, alert_id, commit=True, emit=True):
        """
        An alert was reviewed: its bell notifications are done too, so the bell and
        the Alerts panel agree. Tells open bells (and desktop pop-ups) to clear them.
        Returns the ids marked read.
        """
        if not alert_id:
            return []
        rows = Notification.query.filter(
            Notification.organization_id == organization_id,
            Notification.data['alert_id'].as_string() == str(alert_id),
        ).all()
        now = datetime.utcnow()
        for n in rows:
            if not n.is_read:
                n.is_read = True
                n.read_at = now
        # Commit the review and its bell state together, even for already-read alerts.
        if commit:
            db.session.commit()
        ids = [n.id for n in rows]
        if emit:
            try:
                payload = {'organization_id': organization_id, 'ids': ids, 'alert_id': str(alert_id)}
                socketio.emit('notifications_read', payload, room=f'org_{organization_id}')
                socketio.emit('notifications_read', payload, room=f'alerts_{organization_id}')
            except Exception:
                pass
        return ids

    @staticmethod
    def alert_statuses(alert_ids):
        """{alert_id: alert_status} for the alerts behind bell notifications."""
        from ..models import Alert
        ids = {str(a) for a in alert_ids if a}
        if not ids:
            return {}
        return dict(db.session.query(Alert.id, Alert.alert_status).filter(Alert.id.in_(ids)).all())

    @staticmethod
    def notify_late_arrival(employee, attendance, minutes_late):
        """
        Notify organization admins and department managers about an employee's late check-in.
        """
        time_str = attendance.check_in_time.strftime('%I:%M %p') if attendance.check_in_time else 'Unknown'
        title = f"Late Arrival: {employee.full_name}"
        message = (
            f"{employee.full_name} ({employee.employee_code or 'EMP'}) "
            f"checked in {minutes_late} min late at {time_str}."
        )
        data = {
            "employee_id": employee.id,
            "employee_name": employee.full_name,
            "attendance_id": attendance.id,
            "minutes_late": minutes_late,
            "check_in_time": attendance.check_in_time.isoformat() if attendance.check_in_time else None,
        }

        # Find manager user IDs for employee's department and org admins
        recipient_user_ids = []
        if employee.department_id:
            dept = Department.query.filter_by(id=employee.department_id).first()
            if dept and getattr(dept, 'manager_id', None):
                # Manager might be an employee or user; check if manager employee has a user
                mgr_user = User.query.filter(
                    or_(
                        User.id == dept.manager_id,
                        User.email == getattr(dept, 'manager_email', None)
                    )
                ).first()
                if mgr_user:
                    recipient_user_ids.append(mgr_user.id)

        # Also find org admins
        admin_users = User.query.filter(
            and_(
                User.organization_id == employee.organization_id,
                User.is_active == True
            )
        ).all()
        for u in admin_users:
            if u.role and (getattr(u.role, 'name', '') in ('org_admin', 'manager', 'admin')):
                if u.id not in recipient_user_ids:
                    recipient_user_ids.append(u.id)

        # If specific recipients found, notify them individually; otherwise create org-level notification
        created = []
        if recipient_user_ids:
            for uid in recipient_user_ids:
                notif = NotificationService.create_notification(
                    organization_id=employee.organization_id,
                    type='late_arrival',
                    title=title,
                    message=message,
                    user_id=uid,
                    employee_id=employee.id,
                    data=data
                )
                created.append(notif)
        else:
            notif = NotificationService.create_notification(
                organization_id=employee.organization_id,
                type='late_arrival',
                title=title,
                message=message,
                user_id=None,
                employee_id=employee.id,
                data=data
            )
            created.append(notif)

        return created

    @staticmethod
    def notify_absent_employees(organization_id, target_date=None):
        """
        Scan for employees who are absent on target_date (default today)
        and create notifications for managers/admins.
        """
        if not target_date:
            now = org_now(organization_id)
            target_date = now.date()
        elif isinstance(target_date, str):
            target_date = datetime.strptime(target_date, '%Y-%m-%d').date()

        # Day of week: 0=Mon, 1=Tue, ..., 6=Sun
        weekday = target_date.weekday()

        # 1. Fetch active employees
        active_employees = Employee.query.filter_by(
            organization_id=organization_id,
            is_active=True,
            deleted_at=None
        ).all()

        # 2. Fetch existing attendances on target_date
        attendances = AttendanceRecord.query.filter(
            AttendanceRecord.organization_id == organization_id,
            AttendanceRecord.date == target_date
        ).all()
        attended_emp_ids = {a.employee_id for a in attendances if a.status in ('present', 'half_day')}

        # 3. Fetch approved leaves covering target_date
        approved_leaves = LeaveRequest.query.filter(
            LeaveRequest.organization_id == organization_id,
            LeaveRequest.status == 'approved',
            LeaveRequest.start_date <= target_date,
            LeaveRequest.end_date >= target_date
        ).all()
        on_leave_emp_ids = {lv.employee_id for lv in approved_leaves}

        notified = []
        for emp in active_employees:
            # Check if scheduled to work today
            if emp.shift and emp.shift.working_days:
                if weekday not in emp.shift.working_days:
                    continue  # Weekend / scheduled off day

            if emp.id in attended_emp_ids or emp.id in on_leave_emp_ids:
                continue  # Present or approved leave

            # Check if we already created an absent notification for this employee today
            existing_notif = Notification.query.filter(
                Notification.organization_id == organization_id,
                Notification.employee_id == emp.id,
                Notification.type == 'absent',
                db.func.date(Notification.created_at) == target_date
            ).first()

            if existing_notif:
                continue  # Already notified today

            title = f"Absent: {emp.full_name}"
            dept_name = emp.department.name if emp.department else 'General'
            message = f"{emp.full_name} ({emp.employee_code or 'EMP'}) from {dept_name} is absent today ({target_date})."
            data = {
                "employee_id": emp.id,
                "employee_name": emp.full_name,
                "date": target_date.isoformat(),
                "department": dept_name,
            }

            notif = NotificationService.create_notification(
                organization_id=organization_id,
                type='absent',
                title=title,
                message=message,
                user_id=None,  # Broadcast to org managers/admins
                employee_id=emp.id,
                data=data
            )
            notified.append(notif)

        return {
            "scanned": len(active_employees),
            "absent_count": len(notified),
            "date": target_date.isoformat(),
        }

    @staticmethod
    def notify_leave_decision(leave_request, status, decided_by_user=None):
        """
        Notify employee when their leave request is approved or rejected.
        """
        emp = leave_request.employee
        if not emp:
            emp = Employee.query.filter_by(id=leave_request.employee_id).first()

        user = emp.user if (emp and getattr(emp, 'user', None)) else None
        if not user and emp and getattr(emp, 'email', None):
            user = User.query.filter_by(email=emp.email).first()

        decider_name = "Manager"
        if decided_by_user:
            decider_name = f"{getattr(decided_by_user, 'first_name', '')} {getattr(decided_by_user, 'last_name', '')}".strip() or "Manager"

        title = f"Leave Request {status.capitalize()}"
        message = (
            f"Your {leave_request.leave_type} leave request for "
            f"{leave_request.start_date} to {leave_request.end_date} has been {status} by {decider_name}."
        )
        if leave_request.approval_notes:
            message += f" Note: {leave_request.approval_notes}"

        data = {
            "leave_id": leave_request.id,
            "status": status,
            "start_date": str(leave_request.start_date),
            "end_date": str(leave_request.end_date),
            "leave_type": leave_request.leave_type,
            "notes": leave_request.approval_notes,
        }

        return NotificationService.create_notification(
            organization_id=leave_request.organization_id,
            type='leave_decision',
            title=title,
            message=message,
            user_id=user.id if user else None,
            employee_id=emp.id if emp else None,
            data=data
        )

    @staticmethod
    def notify_correction_decision(change_request, status, decided_by_user=None):
        """
        Notify employee when their attendance correction request is approved or rejected.
        """
        emp = change_request.employee
        if not emp:
            emp = Employee.query.filter_by(id=change_request.employee_id).first()

        user = emp.user if (emp and getattr(emp, 'user', None)) else None
        if not user and emp and getattr(emp, 'email', None):
            user = User.query.filter_by(email=emp.email).first()

        decider_name = "Manager"
        if decided_by_user:
            decider_name = f"{getattr(decided_by_user, 'first_name', '')} {getattr(decided_by_user, 'last_name', '')}".strip() or "Manager"

        title = f"Attendance Correction {status.capitalize()}"
        message = (
            f"Your attendance correction request for {change_request.target_date} "
            f"has been {status} by {decider_name}."
        )
        if change_request.reviewer_notes:
            message += f" Note: {change_request.reviewer_notes}"

        data = {
            "request_id": change_request.id,
            "status": status,
            "target_date": str(change_request.target_date),
            "notes": change_request.reviewer_notes,
        }

        return NotificationService.create_notification(
            organization_id=change_request.organization_id,
            type='correction_decision',
            title=title,
            message=message,
            user_id=user.id if user else None,
            employee_id=emp.id if emp else None,
            data=data
        )

    @staticmethod
    def list_notifications(user_id, organization_id, is_read=None, page=1, per_page=20):
        """
        List notifications targeted at a user or organization.
        """
        query = Notification.query.filter(Notification.organization_id == organization_id)

        # Match either targeted to this user or general org broadcast (user_id is None)
        if user_id:
            query = query.filter(
                or_(
                    Notification.user_id == user_id,
                    Notification.user_id.is_(None)
                )
            )

        if is_read is not None:
            query = query.filter(Notification.is_read == is_read)

        query = query.order_by(Notification.created_at.desc())
        return query

    @staticmethod
    def mark_as_read(notification_id, user_id, organization_id):
        """Mark single notification as read."""
        notif = NotificationService.list_notifications(user_id, organization_id).filter_by(id=notification_id).first()
        if notif:
            notif.is_read = True
            notif.read_at = datetime.utcnow()
            db.session.commit()
        return notif

    @staticmethod
    def mark_all_as_read(user_id, organization_id):
        """Mark all notifications for this user/org as read."""
        query = Notification.query.filter(
            Notification.organization_id == organization_id,
            Notification.is_read == False
        )
        if user_id:
            query = query.filter(
                or_(
                    Notification.user_id == user_id,
                    Notification.user_id.is_(None)
                )
            )
        now = datetime.utcnow()
        count = query.update({"is_read": True, "read_at": now}, synchronize_session=False)
        db.session.commit()
        return count

    @staticmethod
    def get_unread_count(user_id, organization_id):
        """Count unread notifications."""
        query = Notification.query.filter(
            Notification.organization_id == organization_id,
            Notification.is_read == False
        )
        if user_id:
            query = query.filter(
                or_(
                    Notification.user_id == user_id,
                    Notification.user_id.is_(None)
                )
            )
        return query.count()
