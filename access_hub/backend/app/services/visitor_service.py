from datetime import datetime, timedelta, date
from dateutil.relativedelta import relativedelta
from sqlalchemy import func, and_, or_, distinct, case, desc, text
from ..extensions import db
from ..models import OrganizationVisitor, AttendanceRecord, Employee, Shift, VisitorHistoryDetails, Image, VisitorMovementLog, Location
from ..events import emit_alert_handled
from .person_search import person_match
from ..utils.exceptions import NotFoundError, ConflictError
import uuid
from flask import current_app

class VisitorService:
    """
    Service class for visitor management operations
    """

    @staticmethod
    def get_dashboard_stats(organization_id):
        """
        Get visitor statistics for the dashboard
        """
        today = datetime.utcnow().date()
        
        # Get today's visitors count (from VisitorHistoryDetails)
        entries_today = db.session.query(func.count(VisitorHistoryDetails.id)).filter(
            VisitorHistoryDetails.organization_id == organization_id,
            func.date(VisitorHistoryDetails.created_at) == today
        ).scalar() or 0
        
        # Get currently active visitors (checked in but not checked out)
        active_visitors = db.session.query(func.count(VisitorHistoryDetails.id)).filter(
            VisitorHistoryDetails.organization_id == organization_id,
            VisitorHistoryDetails.is_checked_in == True,
            VisitorHistoryDetails.check_out_time.is_(None)
        ).scalar() or 0
        
        return {
            'entries_today': entries_today,
            'active_visitors': active_visitors
        }
    @staticmethod
    def check_in_visitor(org_id, visitor_data):
        """
        Check-in a visitor. Creates visitor record if new, and creates history record.
        
        Args:
            org_id: Organization ID
            visitor_data: Dict with visitor info {
                name, phone, email, gender, 
                visitor_type, host_name, host_phone, 
                purpose_of_visit, allowed_location_id,
                from_date, to_date
            }
        
        Returns:
            Tuple of (visitor, history_record) or raises exception
        """
        try:
            # Check if visitor already exists (by phone and org)
            visitor = OrganizationVisitor.query.filter_by(
                organization_id=org_id,
                phone=visitor_data['phone']
            ).first()
            
            # Create new visitor if doesn't exist; otherwise keep profile info up to date
            if not visitor:
                visitor = OrganizationVisitor(
                    organization_id=org_id,
                    name=visitor_data['name'],
                    phone=visitor_data['phone'],
                    email=visitor_data.get('email'),
                    gender=visitor_data.get('gender')
                )
                db.session.add(visitor)
                db.session.flush()  # Get the visitor ID
            else:
                if visitor_data.get('name'):
                    visitor.name = visitor_data['name']
                if visitor_data.get('email') is not None:
                    visitor.email = visitor_data.get('email')
                if visitor_data.get('gender') is not None:
                    visitor.gender = visitor_data.get('gender')
            
            # Create history record for this visit
            # Get valid location_id (either from new system or derive from legacy fields)
            location_id = visitor_data.get('allowed_location_id')
            
            if not location_id and (visitor_data.get('allowed_floor') or visitor_data.get('allowed_tower')):
                # Try to find location by floor/tower from legacy data
                location = Location.query.filter_by(
                    organization_id=org_id,
                    floor=visitor_data.get('allowed_floor'),
                    building=visitor_data.get('allowed_tower'),
                    is_active=True,
                    deleted_at=None
                ).first()
                
                if location:
                    location_id = location.id
                else:
                    # Create a placeholder location from legacy data if allowed_tower/floor are provided
                    # This is a fallback for backward compatibility
                    placeholder_name = f"{visitor_data.get('allowed_tower', 'Building')} - {visitor_data.get('allowed_floor', 'Floor')}"
                    location = Location(
                        organization_id=org_id,
                        name=placeholder_name,
                        building=visitor_data.get('allowed_tower'),
                        floor=visitor_data.get('allowed_floor'),
                        location_type='BOTH',
                        is_active=True
                    )
                    db.session.add(location)
                    db.session.flush()
                    location_id = location.id
            
            if not location_id:
                raise Exception("No valid location_id provided and cannot derive from legacy fields")
            
            history = VisitorHistoryDetails(
                visitor_id=visitor.id,
                organization_id=org_id,
                visitor_type=visitor_data.get('visitor_type', 'guest'),
                host_name=visitor_data.get('host_name'),
                host_number=visitor_data.get('host_number') or visitor_data.get('host_phone'),
                purpose_of_visit=visitor_data['purpose_of_visit'],
                allowed_location_id=location_id,
                # Store floor information for active logs and tracking
                current_floor=visitor_data.get('floor'),
                allowed_floor=visitor_data.get('floor') or visitor_data.get('allowed_floor'),
                # Keep legacy fields for backward compatibility during migration
                allowed_tower=visitor_data.get('allowed_tower'),
                from_date=visitor_data['from_date'],
                to_date=visitor_data.get('to_date'),
                check_in_time=datetime.utcnow(),
                is_checked_in=True
            )
            db.session.add(history)
            db.session.flush()
            # Reception check-in is an entry in the unified floor log
            from .floor_log_service import FloorLogService
            log = FloorLogService.visit_movement(history, 'ENTRY', source='reception',
                                                 event_time=history.check_in_time)
            db.session.commit()
            FloorLogService.publish(log)

            photo_b64 = visitor_data.get('image_base64') or visitor_data.get('photo_base64')
            if photo_b64:
                try:
                    from ..utils.face_index import save_primary_face_photo
                    save_primary_face_photo('visitor', visitor.id, org_id, photo_b64)
                except Exception as img_err:
                    current_app.logger.warning(f"Failed to save visitor check-in photo: {img_err}")

            return visitor, history
            
        except Exception as e:
            db.session.rollback()
            raise Exception(f"Check-in failed: {str(e)}")

    @staticmethod
    def check_out_visitor(org_id, visit_history_id):
        """
        Check-out a visitor.
        
        Args:
            org_id: Organization ID
            visit_history_id: History record ID
        
        Returns:
            Updated history record or raises exception
        """
        try:
            history = VisitorHistoryDetails.query.filter_by(
                id=visit_history_id,
                organization_id=org_id
            ).first()
            
            if not history:
                raise Exception("Visit history not found")
            
            if history.check_out_time:
                raise Exception("Visitor already checked out")
            
            history.check_out_time = datetime.utcnow()
            history.is_checked_in = False
            from .floor_log_service import FloorLogService
            log = FloorLogService.visit_movement(history, 'EXIT', source='reception',
                                                 event_time=history.check_out_time)
            db.session.commit()
            FloorLogService.publish(log)
            
            return history
            
        except Exception as e:
            db.session.rollback()
            raise Exception(f"Check-out failed: {str(e)}")

    @staticmethod
    def get_visitor_trends(organization_id):
        """
        Get visitor trends (weekly and monthly)
        """
        today = datetime.utcnow().date()
        
        # Weekly Activity (Last 7 days)
        weekly_activity = []
        for i in range(6, -1, -1):
            day = today - timedelta(days=i)
            day_name = day.strftime('%a')
            
            count = db.session.query(func.count(VisitorHistoryDetails.id)).filter(
                VisitorHistoryDetails.organization_id == organization_id,
                func.date(VisitorHistoryDetails.created_at) == day
            ).scalar() or 0
            
            weekly_activity.append({
                'name': day_name,
                'value': count
            })
            
        # Monthly Trend (Last 6 months)
        monthly_trend = []
        for i in range(5, -1, -1):
            # Calculate the first day of the month i months ago
            target_date = today - relativedelta(months=i)
            month_str = target_date.strftime('%b')
            month_num = target_date.month
            year_num = target_date.year
            
            count = db.session.query(func.count(VisitorHistoryDetails.id)).filter(
                VisitorHistoryDetails.organization_id == organization_id,
                func.extract('month', VisitorHistoryDetails.created_at) == month_num,
                func.extract('year', VisitorHistoryDetails.created_at) == year_num
            ).scalar() or 0
            
            monthly_trend.append({
                'name': month_str,
                'value': count
            })
            
        return {
            'weekly_activity': weekly_activity,
            'monthly_trend': monthly_trend
        }

    @staticmethod
    def get_visitors_by_organization(organization_id, page=1, limit=10, from_date=None, to_date=None, search=None):
        """
        Return (total, visitors) for an organization with optional check-in date / search filtering and pagination.
        `from_date` and `to_date` are expected as 'YYYY-MM-DD' strings (or None).
        """
        # Pagination validation
        try:
            page = int(page) if page else 1
            limit = int(limit) if limit else 10
        except Exception:
            raise ValueError('Invalid pagination parameters')

        if page < 1 or limit < 1:
            raise ValueError('Page and limit must be positive integers')

        latest_expr = func.coalesce(func.max(VisitorHistoryDetails.created_at), OrganizationVisitor.created_at)

        # Build query to get visitor IDs grouped by visitor_id with latest visit timestamp
        visitor_ids_query = db.session.query(
            OrganizationVisitor.id,
            latest_expr.label('latest_visit')
        ).outerjoin(
            VisitorHistoryDetails,
            VisitorHistoryDetails.visitor_id == OrganizationVisitor.id
        ).filter(
            OrganizationVisitor.organization_id == organization_id
        )

        if search and search.strip():
            term = f"%{search.strip()}%"
            visitor_ids_query = visitor_ids_query.filter(
                or_(
                    OrganizationVisitor.name.ilike(term),
                    OrganizationVisitor.phone.ilike(term),
                    OrganizationVisitor.email.ilike(term),
                )
            )

        # Apply optional date filters on visit history
        if from_date:
            try:
                from_dt = datetime.strptime(from_date, '%Y-%m-%d').date()
                visitor_ids_query = visitor_ids_query.filter(func.date(VisitorHistoryDetails.created_at) >= from_dt)
            except Exception:
                raise ValueError('Invalid from_date format. Use YYYY-MM-DD')

        if to_date:
            try:
                to_dt = datetime.strptime(to_date, '%Y-%m-%d').date()
                visitor_ids_query = visitor_ids_query.filter(func.date(VisitorHistoryDetails.created_at) <= to_dt)
            except Exception:
                raise ValueError('Invalid to_date format. Use YYYY-MM-DD')

        # Group by visitor ID and get total count
        visitor_ids_query = visitor_ids_query.group_by(OrganizationVisitor.id)
        total = visitor_ids_query.count()

        # Order by latest visit/created and apply pagination
        visitor_ids_list = visitor_ids_query.order_by(
            latest_expr.desc()
        ).offset(
            (page - 1) * limit
        ).limit(limit).all()

        # Extract visitor IDs preserving order
        visitor_id_list = [vid[0] for vid in visitor_ids_list]

        if visitor_id_list:
            by_id = {
                v.id: v
                for v in db.session.query(OrganizationVisitor).filter(
                    OrganizationVisitor.id.in_(visitor_id_list)
                ).all()
            }
            visitors = [by_id[vid] for vid in visitor_id_list if vid in by_id]
        else:
            visitors = []

        return total, visitors
    
    @staticmethod
    def get_visitors_overview(org_id):
        today = date.today()

        # 1️ Active Visitors (currently checked in)
        active_visitors = db.session.query(func.count(VisitorHistoryDetails.id)) \
            .filter(
                VisitorHistoryDetails.organization_id == org_id,
                VisitorHistoryDetails.check_out_time.is_(None)
            ).scalar() or 0
        # 2️ Total Entries Today
        total_entries_today = db.session.query(func.count(VisitorHistoryDetails.id)) \
            .filter(
                VisitorHistoryDetails.organization_id == org_id,
                func.date(VisitorHistoryDetails.created_at) == today
            ).scalar() or 0
 
        # 4️ Total Visitors (master count)
        total_visitors = db.session.query(func.count(OrganizationVisitor.id)) \
            .filter(
                OrganizationVisitor.organization_id == org_id
            ).scalar() or 0
        # 6️ Visitor Type Breakdown (active visitors only)
        visitor_type_rows = db.session.query(
            VisitorHistoryDetails.visitor_type,
            func.count(VisitorHistoryDetails.id)
        ).filter(
            VisitorHistoryDetails.organization_id == org_id,
            VisitorHistoryDetails.check_out_time.is_(None)
        ).group_by(
            VisitorHistoryDetails.visitor_type
        ).all()

        visitor_types_breakdown = {
            row[0]: row[1] for row in visitor_type_rows
        }

        return {
            "active_visitors": active_visitors,
            "total_entries_today": total_entries_today,
            "total_visitors": total_visitors,
            "visitor_types_breakdown": visitor_types_breakdown
        }
    

    @staticmethod
    def create_visitor(organization_id, data):
        """
        Create and persist a new OrganizationVisitor record.

        Expected `data` keys:
          - name or name
          - mobile_number or phone or phone_number
          - email (optional)
          - gender (optional)
        """
        if not data or not isinstance(data, dict):
            raise ValueError('Missing visitor data')

        name = data.get('name') or data.get('name')
        mobile = data.get('mobile_number') or data.get('phone') or data.get('phone_number')
        email = data.get('email')
        gender = data.get('gender')

        if not name or not mobile:
            raise ValueError('Missing required visitor fields: name and mobile_number')

        visitor = OrganizationVisitor(
            organization_id=organization_id,
            name=name,
            phone=mobile,
            email=email,
            gender=gender
        )

        # Persist
        db.session.add(visitor)
        db.session.commit()

        return visitor

    @staticmethod
    def get_visitor_alerts(organization_id, filters=None):
        """
        Alerts of an organization, newest first (unified platform alerts table).

        filters: visitor_id, unacknowledged_only, alert_type, date_from, date_to,
        limit, offset, include_images (default True; False leaves the snapshot
        column unloaded), exclude_types (default: sightings of authorized
        visitors that older code stored as 'authorized' alert rows — not alerts).
        """
        try:
            from ..models.alerts import Alert as AlertModel
            from sqlalchemy.orm import defer

            filters = filters or {}
            query = VisitorService._alerts_query(organization_id, filters)
            if not filters.get('include_images', True):
                query = query.options(defer(AlertModel.annotated_image_base64))
            query = query.order_by(AlertModel.alert_time.desc(), AlertModel.id.desc())
            return query.offset(filters.get('offset', 0)).limit(filters.get('limit', 50)).all()
        except Exception:
            current_app.logger.exception('Failed to get visitor alerts')
            return []

    @staticmethod
    def count_visitor_alerts(organization_id, filters=None):
        """Number of alerts matching the same filters as get_visitor_alerts (no rows loaded)."""
        try:
            return VisitorService._alerts_query(organization_id, filters or {}).count()
        except Exception:
            current_app.logger.exception('Failed to count visitor alerts')
            return 0

    @staticmethod
    def _alerts_query(organization_id, filters):
        from ..models.alerts import Alert as AlertModel

        query = db.session.query(AlertModel).filter(AlertModel.organization_id == organization_id)
        if filters.get('q'):
            query = query.filter(person_match(AlertModel, organization_id, filters['q']))

        exclude = filters.get('exclude_types', ('authorized', 'authorised'))
        if exclude:
            query = query.filter(AlertModel.alert_type.notin_(list(exclude)))
        if filters.get('visitor_id'):
            query = query.filter(AlertModel.visitor_id == filters['visitor_id'])
        if filters.get('unacknowledged_only'):
            # Rows inserted outside the ORM may have a NULL/empty status: still active
            query = query.filter(or_(
                AlertModel.alert_status.is_(None),
                AlertModel.alert_status == '',
                AlertModel.alert_status != 'handled',
            ))
        if filters.get('reviewed_only'):
            query = query.filter(AlertModel.alert_status == 'handled')
        if filters.get('alert_type'):
            query = query.filter(AlertModel.alert_type == filters['alert_type'])
        if filters.get('alert_types'):
            query = query.filter(AlertModel.alert_type.in_(filters['alert_types']))
        if filters.get('person_type'):
            ptype = filters['person_type']
            if ptype == 'unknown':
                query = query.filter(AlertModel.visitor_id.is_(None), AlertModel.employee_id.is_(None))
            elif ptype == 'visitor':
                query = query.filter(AlertModel.visitor_id.isnot(None))
            elif ptype == 'employee':
                query = query.filter(AlertModel.employee_id.isnot(None))
        if filters.get('severity'):
            query = query.filter(AlertModel.severity == filters['severity'])
        if filters.get('start_utc'):
            query = query.filter(AlertModel.alert_time >= filters['start_utc'])
        if filters.get('end_utc'):
            query = query.filter(AlertModel.alert_time < filters['end_utc'])
        if filters.get('camera_id'):
            query = query.filter(AlertModel.camera_id == filters['camera_id'])
        if filters.get('date_from'):
            query = query.filter(AlertModel.alert_time >= filters['date_from'])
        if filters.get('date_to'):
            date_to = filters['date_to']
            if isinstance(date_to, datetime) and date_to.time() == datetime.min.time():
                date_to = date_to + timedelta(days=1)  # YYYY-MM-DD: include the whole day
                query = query.filter(AlertModel.alert_time < date_to)
            else:
                query = query.filter(AlertModel.alert_time <= date_to)
        return query

    @staticmethod
    def acknowledge_alert(organization_id, alert_id, user_id=None):
        """
        Mark an alert as handled.

        Args:
            organization_id: Organization ID
            alert_id: Alert ID to acknowledge
            user_id: User ID who acknowledged the alert (optional)

        Returns:
            Updated Alert object
        """
        try:
            from ..models.alerts import Alert as AlertModel

            alert = db.session.query(AlertModel).filter(
                AlertModel.id == alert_id,
                AlertModel.organization_id == organization_id
            ).first()

            if not alert:
                raise ValueError("Alert not found")

            alert.alert_status = "handled"
            alert.handled_by = str(user_id) if user_id is not None else None
            alert.handled_at = datetime.utcnow()
            from .notification_service import NotificationService
            NotificationService.mark_alert_notifications_read(organization_id, alert.id)

            # Best-effort realtime update to connected clients
            try:
                emit_alert_handled(alert)
            except Exception:
                current_app.logger.exception("Failed to emit alert_handled websocket event")

            return alert
        except ValueError:
            raise
        except Exception as e:
            db.session.rollback()
            raise Exception(f"Failed to acknowledge alert: {str(e)}")

    @staticmethod
    def create_visitor_history_record(organization_id, visitor_id, data):
        """
        Create a record in visitor_history_details.
        
        Expected `data` keys (required):
          - purpose_of_visit (required)
          - allowed_floor (required)
        
        Expected `data` keys (optional):
          - visitor_type
          - host_name
          - host_number
          - allowed_tower
          - duration_date_from
          - duration_date_to
          - special_instructions
          - company_name
          - company_address
          - is_recurring
          - expected_duration_hours
          - work_description
          - delivery_package_count
          - delivery_recipient_name

        Returns the created VisitorHistoryDetails instance.
        Raises ValueError for invalid input or Exception on DB errors.
        """
        if not organization_id:
            raise ValueError('organization_id is required')
        if not visitor_id:
            raise ValueError('visitor_id is required')
        if not data.get('purpose_of_visit'):
            raise ValueError('purpose_of_visit is required')
        if not data.get('allowed_floor'):
            raise ValueError('allowed_floor is required')

        try:
            # Parse duration dates if provided
            duration_from = None
            duration_to = None
            
            if data.get('duration_date_from'):
                try:
                    if isinstance(data.get('duration_date_from'), str):
                        duration_from = datetime.fromisoformat(data.get('duration_date_from').replace('Z', '+00:00'))
                    else:
                        duration_from = data.get('duration_date_from')
                except Exception:
                    pass
                    
            if data.get('duration_date_to'):
                try:
                    if isinstance(data.get('duration_date_to'), str):
                        duration_to = datetime.fromisoformat(data.get('duration_date_to').replace('Z', '+00:00'))
                    else:
                        duration_to = data.get('duration_date_to')
                except Exception:
                    pass
            
            # Prepare metadata for optional fields
            metadata = {
                'special_instructions': data.get('special_instructions'),
                'company_name': data.get('company_name'),
                'company_address': data.get('company_address'),
                'is_recurring': data.get('is_recurring', False),
                'expected_duration_hours': data.get('expected_duration_hours'),
                'work_description': data.get('work_description'),
                'delivery_package_count': data.get('delivery_package_count'),
                'delivery_recipient_name': data.get('delivery_recipient_name')
            }
            
            # Remove None values to keep metadata clean
            metadata = {k: v for k, v in metadata.items() if v is not None}
            
            rec = VisitorHistoryDetails(
                id=str(uuid.uuid4()),
                organization_id=organization_id,
                visitor_id=str(visitor_id),
                visitor_type=data.get('visitor_type'),
                host_name=data.get('host_name'),
                host_number=data.get('host_number'),
                purpose_of_visit=data.get('purpose_of_visit'),
                allowed_floor=data.get('allowed_floor'),
                allowed_tower=data.get('allowed_tower'),
                duration_date_from=duration_from,
                duration_date_to=duration_to,
                visit_metadata=metadata if metadata else None,
                created_at=datetime.utcnow()
            )
            db.session.add(rec)
            db.session.commit()
            return rec
        except Exception as e:
            current_app.logger.exception('Failed to create visitor history record')
            db.session.rollback()
            raise
    @staticmethod
    def get_visitor_logs(org_id, filters=None):
        """
        Get visitor movement logs (visitor_logs).
        
        Args:
            org_id: Organization ID (for visitor filtering)
            filters: Optional dict with filter criteria {
                visitor_id: str,
                floor: str,
                date_from: date,
                date_to: date,
                limit: int,
                offset: int
            }
        
        Returns:
            List of movement log records
        """
        VisitorService._ensure_visitor_movement_status_column()

        # Get all visitor IDs for this organization
        visitors = db.session.query(OrganizationVisitor.id).filter_by(
            organization_id=org_id
        ).all()
        visitor_ids = [v[0] for v in visitors]
        
        query = VisitorMovementLog.query.filter(
            VisitorMovementLog.visitor_id.in_(visitor_ids)
        )
        
        if filters:
            if filters.get('visitor_id'):
                query = query.filter_by(visitor_id=filters['visitor_id'])
            
            if filters.get('floor'):
                query = query.filter_by(floor=filters['floor'])
            
            if filters.get('date_from'):
                date_from = filters['date_from']
                if isinstance(date_from, date) and not isinstance(date_from, datetime):
                    date_from = datetime.combine(date_from, datetime.min.time())
                query = query.filter(VisitorMovementLog.entry_time >= date_from) # type: ignore
            
            if filters.get('date_to'):
                date_to = filters['date_to']
                if isinstance(date_to, date) and not isinstance(date_to, datetime):
                    date_to = datetime.combine(date_to, datetime.max.time())
                elif isinstance(date_to, datetime) and date_to.time() == datetime.min.time():
                    # Make YYYY-MM-DD filters inclusive for the full day.
                    date_to = date_to + timedelta(days=1) - timedelta(microseconds=1)
                query = query.filter(VisitorMovementLog.entry_time <= date_to)
        
        # Order by most recent first
        query = query.order_by(desc(VisitorMovementLog.entry_time))
        
        # Apply pagination
        offset = filters.get('offset', 0) if filters else 0
        limit = filters.get('limit', 50) if filters else 50
        
        return {
                'total': query.count(),
                'logs': query.offset(offset).limit(limit).all()
            
        }    
    @staticmethod
    def get_active_visitors(org_id):
        """
        Get list of currently checked-in visitors for an organization.
        
        Args:
            org_id: Organization ID
            
        Returns:
            List of active visitor history records with visitor details.
        """
        try:
            return VisitorHistoryDetails.query.filter_by(
                organization_id=org_id,
                is_checked_in=True
            ).order_by(desc(VisitorHistoryDetails.check_in_time)).all()
        except Exception as e:
            raise Exception(f"Failed to get active visitors: {str(e)}")

    @staticmethod
    def get_visitor(organization_id, visitor_id):
        """
        Get a specific visitor by ID.
        Raises ValueError if visitor not found.
        """
        visitor = db.session.query(OrganizationVisitor).filter(
            OrganizationVisitor.id == visitor_id,
            OrganizationVisitor.organization_id == organization_id
        ).first()
        
        if not visitor:
            raise ValueError(f'Visitor {visitor_id} not found in organization {organization_id}')
        
        return visitor

    @staticmethod
    def update_visitor(organization_id, visitor_id, data):
        """
        Update visitor profile and (optionally) latest visit details + primary photo.
        """
        from ..utils.face_index import save_primary_face_photo

        visitor = VisitorService.get_visitor(organization_id, visitor_id)

        if not visitor:
            raise ValueError(f'Visitor not found: {visitor_id}')

        data = data or {}
        if data.get('name'):
            visitor.name = data['name']
        if data.get('email') is not None:
            visitor.email = data.get('email') or None
        if data.get('gender') is not None:
            visitor.gender = data.get('gender') or None
        phone = data.get('phone') or data.get('mobile_number') or data.get('phone_number')
        if phone:
            visitor.phone = phone

        # Optionally update the latest visit history fields if sent from edit modal
        visit_keys = (
            'visitor_type', 'purpose_of_visit', 'host_name', 'host_number',
            'allowed_location_id', 'allowed_floor', 'allowed_tower',
            'from_date', 'to_date', 'current_floor',
        )
        if any(k in data for k in visit_keys):
            latest = VisitorHistoryDetails.query.filter_by(
                visitor_id=visitor.id,
                organization_id=organization_id,
            ).order_by(VisitorHistoryDetails.created_at.desc()).first()
            if latest:
                for field in ('visitor_type', 'purpose_of_visit', 'host_name', 'host_number', 'current_floor'):
                    if field in data and data[field] is not None:
                        setattr(latest, field, data[field])
                if 'allowed_location_id' in data and data['allowed_location_id']:
                    loc = Location.query.filter_by(
                        id=data['allowed_location_id'],
                        organization_id=organization_id,
                        is_active=True,
                        deleted_at=None,
                    ).first()
                    if loc:
                        latest.allowed_location_id = loc.id
                        latest.allowed_floor = loc.floor or data.get('allowed_floor') or latest.allowed_floor
                        latest.allowed_tower = loc.building or data.get('allowed_tower') or latest.allowed_tower
                else:
                    if data.get('allowed_floor') is not None:
                        latest.allowed_floor = data.get('allowed_floor')
                    if data.get('allowed_tower') is not None:
                        latest.allowed_tower = data.get('allowed_tower')
                for dkey in ('from_date', 'to_date'):
                    if dkey in data:
                        val = data[dkey]
                        if isinstance(val, str) and val.strip():
                            setattr(latest, dkey, datetime.strptime(val.strip(), '%Y-%m-%d').date())
                        elif val is None or val == '':
                            if dkey == 'to_date':
                                latest.to_date = None
                        else:
                            setattr(latest, dkey, val)

        visitor.updated_at = datetime.utcnow()
        db.session.commit()

        photo_b64 = data.get('photo_base64') or data.get('image_base64')
        if photo_b64:
            save_primary_face_photo('visitor', visitor.id, organization_id, photo_b64)

        return visitor

    @staticmethod
    def delete_visitor(organization_id, visitor_id):
        """
        Delete a visitor record.
        Raises ValueError if visitor not found.
        """
        from app.utils import face_index

        visitor = VisitorService.get_visitor(organization_id, visitor_id)

        if not visitor:
            raise ValueError(f'Visitor not found: {visitor_id}')

        db.session.delete(visitor)
        db.session.commit()

        # Stop the cameras recognizing this person
        face_index.on_visitor_removed(visitor_id, organization_id)

    @staticmethod
    def save_visitor_profile_picture(organization_id, visitor_id, image_base64, file_name=None, mime_type='image/jpeg', captured_by=None):
        """
        Save or update visitor profile picture via Images table.
        
        Args:
            organization_id: Organization ID
            visitor_id: Visitor ID
            image_base64: Base64 encoded image data
            file_name: Optional file name
            mime_type: Image MIME type (default: 'image/jpeg')
            captured_by: Optional user ID who captured the image
        
        Returns:
            Image object
        """
        # Verify visitor exists
        visitor = VisitorService.get_visitor(organization_id, visitor_id)
        if not visitor:
            raise ValueError(f'Visitor not found: {visitor_id}')
        
        # Set any existing profile pictures to non-primary
        existing_images = db.session.query(Image).filter(
            Image.entity_type == 'visitor',
            Image.entity_id == visitor_id,
            Image.primary == True
        ).all()
        
        for img in existing_images:
            img.primary = False
        
        # Create new image record
        image = Image(
            entity_type='visitor',
            entity_id=visitor_id,
            organization_id=organization_id,
            image_base64=image_base64,
            image_type='profile',
            file_name=file_name,
            mime_type=mime_type,
            primary=True,
            is_active=True,
            captured_by=captured_by
        )
        
        db.session.add(image)
        db.session.commit()
        
        return image

    @staticmethod
    def get_visitor_profile_picture(organization_id, visitor_id):
        """
        Get visitor profile picture from Images table.
        
        Returns:
            Image object or None if not found
        """
        image = db.session.query(Image).filter(
            Image.entity_type == 'visitor',
            Image.entity_id == visitor_id,
            Image.organization_id == organization_id,
            Image.primary == True,
            Image.is_active == True,
            Image.deleted == False,
            Image.image_type.in_(('photo', 'profile'))
        ).order_by(Image.created_at.desc()).first()
        
        return image

    @staticmethod
    def delete_visitor_profile_picture(organization_id, visitor_id):
        """
        Delete visitor profile picture.
        
        Args:
            organization_id: Organization ID
            visitor_id: Visitor ID
        """
        image = VisitorService.get_visitor_profile_picture(organization_id, visitor_id)
        
        if not image:
            raise ValueError(f'Profile picture not found for visitor {visitor_id}')
        
        # Soft delete
        image.deleted = True
        image.is_active = False
        db.session.commit()

    @staticmethod
    def get_all_visitor_images(organization_id, visitor_id):
        """
        Get all images (profile and other) for a visitor.
        
        Returns:
            List of Image objects
        """
        images = db.session.query(Image).filter(
            Image.entity_type == 'visitor',
            Image.entity_id == visitor_id,
            Image.organization_id == organization_id,
            Image.is_active == True
        ).order_by(Image.primary.desc(), Image.created_at.desc()).all()
        
        return images

    @staticmethod
    def get_visitor_by_phone(organization_id, phone_number):
        """
        Get visitor profile by phone number.
        Used for quick lookup when visitor enters at entry point.
        
        Args:
            organization_id: Organization ID
            phone_number: Visitor phone number
        
        Returns:
            Visitor object with organization_id and all basic details
            None if not found
        """
        visitor = db.session.query(OrganizationVisitor).filter(
            OrganizationVisitor.organization_id == organization_id,
            OrganizationVisitor.phone == phone_number
        ).first()
        
        return visitor

    @staticmethod
    def get_visitor_history(organization_id, visitor_id, limit=50):
        """Fetch visit history records for a specific visitor ID."""
        return db.session.query(VisitorHistoryDetails).filter(
            VisitorHistoryDetails.organization_id == organization_id,
            VisitorHistoryDetails.visitor_id == visitor_id,
        ).order_by(VisitorHistoryDetails.created_at.desc()).limit(limit).all()

    @staticmethod
    def get_visitor_with_history(organization_id, phone_number):
        """
        Get visitor profile along with their complete visit history.
        Used for auto-filling form with previous visit details.
        
        Args:
            organization_id: Organization ID
            phone_number: Visitor phone number
        
        Returns:
            Dict with visitor details and history records
            Returns None if visitor not found
        """
        visitor = VisitorService.get_visitor_by_phone(organization_id, phone_number)
        
        if not visitor:
            return None
        
        # Get latest visit history records
        history_records = db.session.query(VisitorHistoryDetails).filter(
            VisitorHistoryDetails.organization_id == organization_id,
            VisitorHistoryDetails.visitor_id == visitor.id
        ).order_by(VisitorHistoryDetails.created_at.desc()).all()
        
        return {
            'visitor': visitor,
            'history_records': history_records
        }

    @staticmethod
    def get_visitor_history_by_phone(organization_id, phone_number, limit=10):
        """
        Fetch all visitor history records by phone number.
        
        Args:
            organization_id: Organization ID
            phone_number: Visitor phone number
            limit: Maximum records to return
        
        Returns:
            List of history records or empty list if visitor not found
        """
        visitor = VisitorService.get_visitor_by_phone(organization_id, phone_number)
        
        if not visitor:
            return []
        
        records = db.session.query(VisitorHistoryDetails).filter(
            VisitorHistoryDetails.organization_id == organization_id,
            VisitorHistoryDetails.visitor_id == visitor.id
        ).order_by(VisitorHistoryDetails.created_at.desc()).limit(limit).all()
        
        return records

    @staticmethod
    def search_visitors(organization_id, query, limit=10, offset=0):
        """
        Search visitors by name, phone, or email.
        
        Args:
            organization_id: Organization ID
            query: Search query string (searches in name, phone, email)
            limit: Maximum number of results (default: 10)
            offset: Number of results to skip (default: 0)
        
        Returns:
            List of OrganizationVisitor objects matching the query
        """
        if not query or not query.strip():
            return []
        
        search_term = f"%{query.strip()}%"
        
        visitors = db.session.query(OrganizationVisitor).filter(
            OrganizationVisitor.organization_id == organization_id,
            or_(
                OrganizationVisitor.name.ilike(search_term),
                OrganizationVisitor.phone.ilike(search_term),
                OrganizationVisitor.email.ilike(search_term)
            )
        ).order_by(OrganizationVisitor.name).offset(offset).limit(limit).all()
        
        return visitors

    @staticmethod
    def get_visitor_history_search(organization_id, phone_number=None, limit=10):
        """
        Search visitor history by phone number.
        
        Args:
            organization_id: Organization ID
            phone_number: Phone number to search
            limit: Maximum records to return
        
        Returns:
            List of history records with visitor details
        """
        if not phone_number:
            return []
        
        # Join visitor and history records
        records = db.session.query(VisitorHistoryDetails, OrganizationVisitor).filter(
            VisitorHistoryDetails.organization_id == organization_id,
            VisitorHistoryDetails.visitor_id == OrganizationVisitor.id,
            OrganizationVisitor.phone == phone_number
        ).order_by(VisitorHistoryDetails.created_at.desc()).limit(limit).all()
        
        return records

    @staticmethod
    def save_visitor_history(organization_id, visitor_id, data):
        """
        Save or update visitor history record.
        
        Expected data keys:
          - visitor_type
          - host_name
          - host_number
          - purpose_of_visit
          - allowed_floor
          - allowed_tower (optional)
          - duration_date_from (optional)
          - duration_date_to (optional)
        
        Returns:
            VisitorHistoryDetails object
        """
        # This is essentially same as create_visitor_history_record
        # Provided as an alias for consistency
        return VisitorService.create_visitor_history_record(
            organization_id, 
            visitor_id, 
            data
        )
    @staticmethod
    def get_visitor_analytics(organization_id, period='monthly'):  # monthly|weekly|hourly
        """
        Get visitor analytics for dashboard charts.
        
        Args:
            organization_id: Organization ID
            period: 'monthly' | 'weekly' | 'hourly'
        
        Returns:
            Dictionary with analytics data based on period
        """
        if period == 'monthly':
            return VisitorService._get_monthly_analytics(organization_id)
        elif period == 'weekly':
            return VisitorService._get_weekly_analytics(organization_id)
        elif period == 'hourly':
            return VisitorService._get_hourly_analytics(organization_id)
        else:
            raise ValueError(f"Invalid period: {period}. Must be 'monthly', 'weekly', or 'hourly'")

    @staticmethod
    def _get_monthly_analytics(organization_id):
        """
        Get monthly visitor analytics for the last 12 months.
        
        Returns:
            {
                "monthly_gender": [
                    { "label": "Jan", "male": 40, "female": 30 },
                    { "label": "Feb", "male": 35, "female": 32 },
                    ...
                ]
            }
        """
        today = datetime.utcnow()
        months_data = []
        
        # Get data for last 12 months
        for i in range(11, -1, -1):
            month_start = today.replace(day=1) - relativedelta(months=i)
            if i == 0:
                month_end = today
            else:
                month_end = (today.replace(day=1) - relativedelta(months=i-1)).replace(day=1) - timedelta(days=1)
            
            month_label = month_start.strftime('%b')
            
            # Gender analytics
            gender_data = db.session.query(
                OrganizationVisitor.gender,
                func.count(OrganizationVisitor.id).label('count')
            ).join(
                VisitorHistoryDetails,
                OrganizationVisitor.id == VisitorHistoryDetails.visitor_id
            ).filter(
                OrganizationVisitor.organization_id == organization_id,
                VisitorHistoryDetails.check_in_time >= month_start,
                VisitorHistoryDetails.check_in_time <= month_end
            ).group_by(OrganizationVisitor.gender).all()
            
            gender_dict = {row[0] or 'unknown': row[1] for row in gender_data}
            
            months_data.append({
                'label': month_label,
                'gender': gender_dict
            })
        
        # Transform data for front-end
        monthly_gender = []
        
        for data in months_data:
            monthly_gender.append({
                'label': data['label'],
                'male': data['gender'].get('male', 0),
                'female': data['gender'].get('female', 0)
            })
        
        return {
            'monthly_gender': monthly_gender
        }

    @staticmethod
    def _get_weekly_analytics(organization_id):
        """
        Get weekly visitor analytics by day of week (last 7 days).
        
        Returns:
            {
                "weekly_gender": [
                    { "label": "Mon", "male": 10, "female": 8 },
                    { "label": "Tue", "male": 12, "female": 11 },
                    ...
                ]
            }
        """
        today = datetime.utcnow()
        days_data = []
        day_names = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
        
        # Get data for last 7 days
        for i in range(6, -1, -1):
            day = today - timedelta(days=i)
            day_start = day.replace(hour=0, minute=0, second=0, microsecond=0)
            day_end = day.replace(hour=23, minute=59, second=59, microsecond=999999)
            
            day_label = day_names[day.weekday()]
            
            # Gender analytics
            gender_data = db.session.query(
                OrganizationVisitor.gender,
                func.count(OrganizationVisitor.id).label('count')
            ).join(
                VisitorHistoryDetails,
                OrganizationVisitor.id == VisitorHistoryDetails.visitor_id
            ).filter(
                OrganizationVisitor.organization_id == organization_id,
                VisitorHistoryDetails.check_in_time >= day_start,
                VisitorHistoryDetails.check_in_time <= day_end
            ).group_by(OrganizationVisitor.gender).all()
            
            gender_dict = {row[0] or 'unknown': row[1] for row in gender_data}
            
            days_data.append({
                'label': day_label,
                'gender': gender_dict
            })
        
        # Transform data for front-end
        weekly_gender = []
        
        for data in days_data:
            weekly_gender.append({
                'label': data['label'],
                'male': data['gender'].get('male', 0),
                'female': data['gender'].get('female', 0)
            })
        
        return {
            'weekly_gender': weekly_gender
        }

    @staticmethod
    def _get_hourly_analytics(organization_id):
        """
        Get hourly visitor analytics for the last 24 hours.
        
        Returns:
            {
                "hourly_gender": [
                    { "label": "00:00", "male": 2, "female": 1 },
                    { "label": "01:00", "male": 3, "female": 2 },
                    ...
                ]
            }
        """
        today = datetime.utcnow()
        hours_data = []
        
        # Get data for last 24 hours
        for i in range(23, -1, -1):
            hour_start = today.replace(minute=0, second=0, microsecond=0) - timedelta(hours=i)
            hour_end = hour_start + timedelta(hours=1) - timedelta(seconds=1)
            
            hour_label = hour_start.strftime('%H:%M')
            
            # Gender analytics
            gender_data = db.session.query(
                OrganizationVisitor.gender,
                func.count(OrganizationVisitor.id).label('count')
            ).join(
                VisitorHistoryDetails,
                OrganizationVisitor.id == VisitorHistoryDetails.visitor_id
            ).filter(
                OrganizationVisitor.organization_id == organization_id,
                VisitorHistoryDetails.check_in_time >= hour_start,
                VisitorHistoryDetails.check_in_time <= hour_end
            ).group_by(OrganizationVisitor.gender).all()
            
            gender_dict = {row[0] or 'unknown': row[1] for row in gender_data}
            
            hours_data.append({
                'label': hour_label,
                'gender': gender_dict
            })
        
        # Transform data for front-end
        hourly_gender = []
        
        for data in hours_data:
            hourly_gender.append({
                'label': data['label'],
                'male': data['gender'].get('male', 0),
                'female': data['gender'].get('female', 0)
            })
        
        return {
            'hourly_gender': hourly_gender
        }
    @staticmethod
    def _ensure_visitor_movement_status_column():
        """
        Backward-compatible schema sync for status/tower in visitor_movement_logs.
        Safe to call repeatedly.
        """
        try:
            db.session.execute(
                text(
                    """
                    ALTER TABLE IF EXISTS visitor_movement_logs
                    ADD COLUMN IF NOT EXISTS status VARCHAR(20)
                    """
                )
            )
            db.session.execute(
                text(
                    """
                    ALTER TABLE IF EXISTS visitor_movement_logs
                    ADD COLUMN IF NOT EXISTS tower VARCHAR(100)
                    """
                )
            )
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception(
                "Failed to ensure status/tower columns in visitor_movement_logs"
            )

    @staticmethod
    def pre_register_visitor(org_id, visitor_data):
        """
        Pre-register a visitor, generate a unique pass code and QR payload.
        The visitor is not checked in yet (is_checked_in=False, is_pre_registered=True).
        """
        import random
        import string
        import json
        from ..models import Location, Employee

        try:
            # 1. Find or create visitor
            visitor = OrganizationVisitor.query.filter_by(
                organization_id=org_id,
                phone=visitor_data['phone']
            ).first()

            if not visitor:
                visitor = OrganizationVisitor(
                    organization_id=org_id,
                    name=visitor_data['name'],
                    phone=visitor_data['phone'],
                    email=visitor_data.get('email'),
                    gender=visitor_data.get('gender')
                )
                db.session.add(visitor)
                db.session.flush()

            # 2. Resolve host employee if host_employee_id provided
            host_emp_id = visitor_data.get('host_employee_id')
            host_name = visitor_data.get('host_name')
            host_phone = visitor_data.get('host_number') or visitor_data.get('host_phone')

            if host_emp_id:
                emp = Employee.query.filter_by(id=host_emp_id).first()
                if emp:
                    if not host_name:
                        host_name = emp.full_name
                    if not host_phone:
                        host_phone = emp.phone_number

            # 3. Generate unique pass code (e.g. VP-748921)
            for _ in range(10):
                random_digits = ''.join(random.choices(string.digits, k=6))
                candidate_code = f"VP-{random_digits}"
                exists = VisitorHistoryDetails.query.filter_by(
                    organization_id=org_id,
                    pass_code=candidate_code
                ).first()
                if not exists:
                    pass_code = candidate_code
                    break
            else:
                pass_code = f"VP-{uuid.uuid4().hex[:8].upper()}"

            # 4. Resolve location
            location_id = visitor_data.get('allowed_location_id')
            if not location_id:
                # Fallback to any active location
                first_loc = Location.query.filter_by(organization_id=org_id, is_active=True).first()
                if first_loc:
                    location_id = first_loc.id
                else:
                    raise Exception("No active location found for this organization")

            # 5. Parse expected date / time
            from_date = visitor_data.get('from_date')
            if isinstance(from_date, str):
                from datetime import date as dt_date
                from_date = datetime.strptime(from_date, '%Y-%m-%d').date()
            elif not from_date:
                from_date = datetime.utcnow().date()

            to_date = visitor_data.get('to_date')
            if isinstance(to_date, str):
                to_date = datetime.strptime(to_date, '%Y-%m-%d').date()

            expected_time = None
            if visitor_data.get('expected_arrival_time'):
                t_str = str(visitor_data['expected_arrival_time'])
                try:
                    expected_time = datetime.strptime(t_str, '%H:%M').time()
                except Exception:
                    pass

            # 6. QR Code JSON Payload
            qr_payload = json.dumps({
                "type": "visitor_pass",
                "org_id": org_id,
                "pass_code": pass_code,
                "visitor_name": visitor.name,
                "visitor_phone": visitor.phone,
                "purpose": visitor_data.get('purpose_of_visit', 'General Visit'),
                "valid_date": from_date.isoformat(),
            })

            history = VisitorHistoryDetails(
                visitor_id=visitor.id,
                organization_id=org_id,
                visitor_type=visitor_data.get('visitor_type', 'guest'),
                host_name=host_name,
                host_number=host_phone,
                host_employee_id=host_emp_id,
                purpose_of_visit=visitor_data.get('purpose_of_visit', 'General Visit'),
                allowed_location_id=location_id,
                allowed_floor=visitor_data.get('allowed_floor') or visitor_data.get('floor'),
                from_date=from_date,
                to_date=to_date,
                check_in_time=None,
                is_checked_in=False,
                is_pre_registered=True,
                pass_code=pass_code,
                qr_code_data=qr_payload,
                expected_arrival_time=expected_time,
            )
            db.session.add(history)
            db.session.commit()

            return history.to_dict()
        except Exception as e:
            db.session.rollback()
            raise Exception(f"Pre-registration failed: {str(e)}")

    @staticmethod
    def get_pre_registered_visitors(org_id, page=1, limit=20, status='all'):
        """List pre-registered visitors for an organization."""
        query = VisitorHistoryDetails.query.filter_by(
            organization_id=org_id,
            is_pre_registered=True
        )

        if status == 'pending':
            query = query.filter_by(is_checked_in=False)
        elif status == 'checked_in':
            query = query.filter_by(is_checked_in=True)

        query = query.order_by(VisitorHistoryDetails.created_at.desc())
        total = query.count()
        records = query.offset((page - 1) * limit).limit(limit).all()

        return {
            "items": [r.to_dict() for r in records],
            "total": total,
            "page": page,
            "limit": limit,
            "pages": (total + limit - 1) // limit if limit else 1
        }

    @staticmethod
    def verify_visitor_pass(org_id, pass_code):
        """Lookup pre-registered visitor pass by code."""
        record = VisitorHistoryDetails.query.filter_by(
            organization_id=org_id,
            pass_code=pass_code
        ).first()

        if not record:
            raise NotFoundError("Visitor pass")

        return record.to_dict()

    @staticmethod
    def check_in_pre_registered(org_id, identifier):
        """
        Check in a pre-registered visitor by pass code or history ID.
        Flips status to is_checked_in=True, sets check_in_time, and dispatches host arrival notification.
        """
        from ..events.alerts import emit_visitor_checkin
        from .notification_service import NotificationService

        # Match by id or pass_code
        record = VisitorHistoryDetails.query.filter(
            VisitorHistoryDetails.organization_id == org_id,
            or_(
                VisitorHistoryDetails.id == identifier,
                VisitorHistoryDetails.pass_code == identifier
            )
        ).first()

        if not record:
            raise NotFoundError("Visitor pass")

        if record.is_checked_in:
            raise ConflictError(f"Visitor {record.visitor.name} is already checked in")

        record.is_checked_in = True
        record.check_in_time = datetime.utcnow()
        record.updated_at = datetime.utcnow()
        from .floor_log_service import FloorLogService
        log = FloorLogService.visit_movement(record, 'ENTRY', source='pre_registration',
                                             reason='pass_check_in', event_time=record.check_in_time)
        db.session.commit()
        FloorLogService.publish(log)

        # 1. Realtime socket event
        try:
            emit_visitor_checkin(org_id, {
                'id': record.visitor_id,
                'name': record.visitor.name,
                'phone': record.visitor.phone,
                'host_name': record.host_name,
                'purpose': record.purpose_of_visit,
                'pass_code': record.pass_code,
                'check_in_time': record.check_in_time.isoformat(),
            })
        except Exception:
            pass

        # 2. Host arrival notification
        try:
            target_user_id = None
            if record.host_employee_id and record.host_employee:
                emp = record.host_employee
                if getattr(emp, 'user', None):
                    target_user_id = emp.user.id
                elif getattr(emp, 'email', None):
                    from ..models import User
                    u = User.query.filter_by(email=emp.email).first()
                    if u:
                        target_user_id = u.id

            notif_title = f"Visitor Arrived: {record.visitor.name}"
            notif_msg = (
                f"Your visitor {record.visitor.name} has checked in at the gate/reception "
                f"for '{record.purpose_of_visit}'."
            )
            data_payload = {
                "visitor_id": record.visitor_id,
                "history_id": record.id,
                "pass_code": record.pass_code,
                "visitor_name": record.visitor.name,
                "check_in_time": record.check_in_time.isoformat(),
            }

            NotificationService.create_notification(
                organization_id=org_id,
                type='visitor_arrived',
                title=notif_title,
                message=notif_msg,
                user_id=target_user_id,
                data=data_payload
            )
        except Exception as _e:
            current_app.logger.warning(f"Failed to dispatch host arrival notification: {_e}")

        return record.to_dict()
