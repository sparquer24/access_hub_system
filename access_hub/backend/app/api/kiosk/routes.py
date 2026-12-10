"""
Tablet Self Check-In Kiosk API routes (v2).
Supports fast-pass check-in via QR / Pass Code (VP-XXXXXX) and walk-in self registration.
"""
from flask import request, jsonify, current_app
from datetime import datetime
import uuid
import random
import string
import json

from . import bp
from ...extensions import db, socketio
from ...models import (
    Organization,
    Employee,
    Department,
    OrganizationVisitor,
    VisitorHistoryDetails,
    User
)
from ...services.notification_service import NotificationService
from ...utils.org_time import org_now, org_today
from ...utils.modules import has_module, VISITOR_MANAGEMENT, module_disabled_message
from ...services.floor_log_service import FloorLogService


def _kiosk_disabled(org_id):
    """403 response when the organization doesn't use Visitor Management, else None."""
    if has_module(org_id, VISITOR_MANAGEMENT):
        return None
    return jsonify({'success': False, 'error_code': 'MODULE_DISABLED',
                    'message': module_disabled_message((VISITOR_MANAGEMENT,))}), 403


def _generate_pass_code():
    code_digits = ''.join(random.choices(string.digits, k=6))
    return f"VP-{code_digits}"


@bp.route('/org/<identifier>', methods=['GET'])
def get_kiosk_org_info(identifier):
    """
    Public kiosk endpoint to get organization metadata and active host employees.
    Identifier can be organization UUID or organization code (e.g., 'IIT', 'NIKKI_HYD').
    """
    org = Organization.query.filter(
        db.or_(
            Organization.id == identifier,
            db.func.lower(Organization.code) == identifier.lower()
        )
    ).first()

    if not org:
        return jsonify({'success': False, 'message': f"Organization '{identifier}' not found"}), 404
    disabled = _kiosk_disabled(org.id)
    if disabled:
        return disabled

    # Fetch active employees for host selection
    employees = Employee.query.filter(
        Employee.organization_id == org.id,
        Employee.is_active == True,
        Employee.deleted_at == None
    ).order_by(Employee.full_name.asc()).all()

    hosts = []
    for emp in employees:
        hosts.append({
            'id': emp.id,
            'name': emp.full_name,
            'department': emp.department.name if emp.department else 'General',
            'designation': emp.designation or 'Staff',
            'email': emp.user.email if emp.user else None
        })

    return jsonify({
        'success': True,
        'data': {
            'organization': {
                'id': org.id,
                'name': org.name,
                'code': org.code,
                'address': org.address
            },
            'hosts': hosts
        }
    }), 200


@bp.route('/verify-pass', methods=['POST'])
def verify_kiosk_pass():
    """
    Verify a pre-registration pass code or QR code data on the tablet kiosk.
    """
    data = request.get_json(silent=True) or {}
    pass_code = (data.get('pass_code') or '').strip().upper()
    org_id = data.get('organization_id')

    if not pass_code:
        return jsonify({'success': False, 'message': 'Pass code is required'}), 400

    query = VisitorHistoryDetails.query.filter(
        db.func.upper(VisitorHistoryDetails.pass_code) == pass_code
    )
    if org_id:
        query = query.filter(VisitorHistoryDetails.organization_id == org_id)

    record = query.first()
    if not record:
        # Check if pass_code was supplied as full QR json string
        try:
            parsed = json.loads(pass_code)
            actual_code = parsed.get('pass_code')
            if actual_code:
                record = VisitorHistoryDetails.query.filter(
                    db.func.upper(VisitorHistoryDetails.pass_code) == actual_code.upper()
                ).first()
        except Exception:
            pass

    if not record:
        return jsonify({'success': False, 'message': 'Invalid pass code. Please check or register as a walk-in.'}), 404
    disabled = _kiosk_disabled(record.organization_id)
    if disabled:
        return disabled

    vis = record.visitor
    return jsonify({
        'success': True,
        'data': {
            'record_id': record.id,
            'pass_code': record.pass_code,
            'visitor_name': vis.name if vis else 'Visitor',
            'visitor_phone': vis.phone if vis else None,
            'host_name': record.host_name,
            'purpose_of_visit': record.purpose_of_visit,
            'allowed_floor': record.allowed_floor or 'Ground Floor',
            'is_checked_in': bool(record.is_checked_in),
            'check_in_time': record.check_in_time.isoformat() if record.check_in_time else None,
            'expected_arrival_time': record.expected_arrival_time.isoformat() if record.expected_arrival_time else None
        }
    }), 200


@bp.route('/check-in-pass', methods=['POST'])
def check_in_kiosk_pass():
    """
    Check-in a verified pass code, set check_in_time, and notify host employee.
    """
    data = request.get_json(silent=True) or {}
    pass_code = (data.get('pass_code') or '').strip().upper()
    org_id = data.get('organization_id')

    if not pass_code:
        return jsonify({'success': False, 'message': 'Pass code is required'}), 400

    record = VisitorHistoryDetails.query.filter(
        db.func.upper(VisitorHistoryDetails.pass_code) == pass_code
    ).first()

    if not record:
        return jsonify({'success': False, 'message': 'Pass not found'}), 404

    if org_id and record.organization_id != org_id:
        return jsonify({'success': False, 'message': 'Pass does not belong to this organization'}), 403
    disabled = _kiosk_disabled(record.organization_id)
    if disabled:
        return disabled

    if record.is_checked_in and not record.check_out_time:
        return jsonify({
            'success': True,
            'message': f"Already checked in at {record.check_in_time.strftime('%H:%M') if record.check_in_time else 'today'}.",
            'data': record.to_dict()
        }), 200

    now = datetime.utcnow()
    record.is_checked_in = True
    record.check_in_time = now
    record.check_out_time = None
    log = FloorLogService.visit_movement(record, 'ENTRY', source='kiosk', reason='pass_check_in', event_time=now)
    db.session.commit()
    FloorLogService.publish(log)

    vis_name = record.visitor.name if record.visitor else (record.host_name or 'Visitor')

    # Emit socket notification
    try:
        socketio.emit('visitor_movement_logged', {
            'event': 'visitor_check_in',
            'visitor_name': vis_name,
            'pass_code': record.pass_code,
            'organization_id': record.organization_id
        }, room=f"org_{record.organization_id}")
    except Exception:
        pass

    # Notify host employee
    try:
        host_user_id = None
        if record.host_employee_id:
            emp = Employee.query.get(record.host_employee_id)
            if emp:
                u = emp.user
                if u:
                    host_user_id = u.id

        NotificationService.create_notification(
            organization_id=record.organization_id,
            user_id=host_user_id,
            employee_id=record.host_employee_id,
            type='visitor_arrival',
            title=f"Visitor Arrived: {vis_name}",
            message=f"{vis_name} has checked in via the Tablet Kiosk to meet you.",
            data={
                'pass_code': record.pass_code,
                'visitor_name': vis_name,
                'purpose': record.purpose_of_visit,
                'check_in_time': now.isoformat()
            }
        )
    except Exception as notif_err:
        current_app.logger.warning(f"[KIOSK] Host notification failed: {notif_err}")

    return jsonify({
        'success': True,
        'message': f"Welcome, {vis_name}! You have checked in. Your host has been notified.",
        'data': record.to_dict()
    }), 200


@bp.route('/walk-in', methods=['POST'])
def walk_in_kiosk_registration():
    """
    Self-register a walk-in visitor from the tablet kiosk and check them in immediately.
    """
    data = request.get_json(silent=True) or {}
    org_id = data.get('organization_id')
    name = (data.get('name') or '').strip()
    phone = (data.get('phone') or '').strip()
    email = (data.get('email') or '').strip() or None
    purpose = (data.get('purpose_of_visit') or data.get('purpose') or 'Official Meeting').strip()
    host_employee_id = data.get('host_employee_id')
    host_name = (data.get('host_name') or '').strip()
    allowed_floor = (data.get('allowed_floor') or 'Ground Floor').strip()
    visitor_type = (data.get('visitor_type') or 'Guest').strip()

    if not org_id:
        return jsonify({'success': False, 'message': 'organization_id is required'}), 400
    if not name or not phone:
        return jsonify({'success': False, 'message': 'Full name and phone number are required'}), 400

    org = Organization.query.get(org_id)
    if not org:
        return jsonify({'success': False, 'message': 'Organization not found'}), 404
    disabled = _kiosk_disabled(org.id)
    if disabled:
        return disabled

    # If host_employee_id provided, look up employee name if not provided
    if host_employee_id and not host_name:
        host_emp = Employee.query.get(host_employee_id)
        if host_emp:
            host_name = host_emp.full_name

    now = datetime.utcnow()

    # Find or create OrganizationVisitor
    visitor = OrganizationVisitor.query.filter(
        OrganizationVisitor.organization_id == org_id,
        OrganizationVisitor.phone == phone
    ).first()

    if not visitor:
        visitor = OrganizationVisitor(
            id=str(uuid.uuid4()),
            organization_id=org_id,
            name=name,
            phone=phone,
            email=email,
            created_at=now,
            updated_at=now
        )
        db.session.add(visitor)
        db.session.flush()
    else:
        # Update name or email if supplied
        visitor.name = name
        if email:
            visitor.email = email
        visitor.updated_at = now

    pass_code = _generate_pass_code()
    qr_data = json.dumps({
        'pass_code': pass_code,
        'visitor_id': visitor.id,
        'visitor_name': visitor.name,
        'org_id': org_id,
        'valid_date': now.strftime('%Y-%m-%d')
    })

    history = VisitorHistoryDetails(
        id=str(uuid.uuid4()),
        organization_id=org_id,
        visitor_id=visitor.id,
        visitor_type=visitor_type,
        purpose_of_visit=purpose,
        host_employee_id=host_employee_id,
        host_name=host_name or 'General Reception',
        host_number=None,
        allowed_floor=allowed_floor,
        allowed_tower='Main Tower',
        from_date=now.date(),
        to_date=now.date(),
        check_in_time=now,
        is_checked_in=True,
        is_pre_registered=False,
        pass_code=pass_code,
        qr_code_data=qr_data,
        expected_arrival_time=now,
        created_at=now,
        updated_at=now
    )
    db.session.add(history)
    db.session.flush()
    log = FloorLogService.visit_movement(history, 'ENTRY', source='kiosk', reason='kiosk_check_in', event_time=now)
    db.session.commit()
    FloorLogService.publish(log)

    # Emit socket notification
    try:
        socketio.emit('visitor_movement_logged', {
            'event': 'visitor_check_in',
            'visitor_name': name,
            'pass_code': pass_code,
            'organization_id': org_id
        }, room=f"org_{org_id}")
    except Exception:
        pass

    # Notify host employee
    try:
        host_user_id = None
        if host_employee_id:
            emp = Employee.query.get(host_employee_id)
            if emp:
                u = emp.user
                if u:
                    host_user_id = u.id

        NotificationService.create_notification(
            organization_id=org_id,
            user_id=host_user_id,
            employee_id=host_employee_id,
            type='visitor_arrival',
            title=f"New Visitor Arrived: {name}",
            message=f"{name} has registered at the Front Desk Kiosk to meet you.",
            data={
                'pass_code': pass_code,
                'visitor_name': name,
                'purpose': purpose,
                'phone': phone,
                'check_in_time': now.isoformat()
            }
        )
    except Exception as notif_err:
        current_app.logger.warning(f"[KIOSK] Host notification failed: {notif_err}")

    return jsonify({
        'success': True,
        'message': f"Welcome, {name}! Your check-in is complete. Pass code: {pass_code}",
        'data': {
            'visitor': {
                'id': visitor.id,
                'name': visitor.name,
                'phone': visitor.phone,
                'email': visitor.email
            },
            'pass_code': pass_code,
            'qr_code_data': qr_data,
            'host_name': host_name,
            'purpose': purpose,
            'allowed_floor': allowed_floor,
            'check_in_time': now.isoformat()
        }
    }), 201
