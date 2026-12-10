import re
import uuid
from datetime import datetime, timedelta

from sqlalchemy import func, or_

from ..extensions import db
from ..models.lpr import LPRLog, LPRHotlist, LPRWhitelist

# Vehicles still on site after this long are flagged as overstaying.
OVERSTAY_MINUTES = 480


def normalize_plate(value):
    """
    Canonical plate text: uppercase, no spaces, hyphens or dots, so
    "ka-01 ab 1234" and "KA01AB1234" are the same vehicle.
    """
    if not value:
        return ""
    return re.sub(r"[^A-Z0-9]", "", str(value).upper())


class LPRConflictError(ValueError):
    """An active list entry already exists for this plate."""


class LPRService:
    # --- Lookups ---------------------------------------------------------

    @staticmethod
    def _match_list(model, organization_id, plate):
        """Active list entry for this plate. Compares normalized text so
        entries saved before normalization (with spaces/lowercase) still match."""
        for entry in model.query.filter_by(organization_id=organization_id, is_active=True).all():
            if normalize_plate(entry.vehicle_number) == plate:
                return entry
        return None

    @staticmethod
    def find_hotlist_match(organization_id, plate):
        return LPRService._match_list(LPRHotlist, organization_id, normalize_plate(plate))

    @staticmethod
    def find_whitelist_match(organization_id, plate):
        entry = LPRService._match_list(LPRWhitelist, organization_id, normalize_plate(plate))
        if entry and entry.valid_until and entry.valid_until < datetime.utcnow():
            return None  # authorization expired
        return entry

    # --- The register (logs) ---------------------------------------------

    @staticmethod
    def get_logs(organization_id, page=1, per_page=20, vehicle_number=None, date=None,
                 status=None, on_site=False, direction=None):
        query = LPRLog.query.filter_by(organization_id=organization_id)

        if vehicle_number:
            plate = normalize_plate(vehicle_number)
            query = query.filter(or_(
                LPRLog.vehicle_number.ilike(f"%{plate}%"),
                LPRLog.vehicle_number.ilike(f"%{vehicle_number.strip()}%"),
            ))
        if date:
            # 'YYYY-MM-DD'
            query = query.filter(func.date(LPRLog.timestamp) == date)
        if status:
            statuses = [s.strip() for s in str(status).split(",") if s.strip()]
            query = query.filter(LPRLog.status.in_(statuses))
        if direction:
            query = query.filter(LPRLog.direction == direction)
        if on_site:
            query = query.filter(LPRLog.exit_time.is_(None), LPRLog.direction == "entry")

        return query.order_by(LPRLog.timestamp.desc()).paginate(page=page, per_page=per_page, error_out=False)

    @staticmethod
    def record_entry(organization_id, data, source="manual"):
        """
        Record a vehicle arriving at a gate, checked against the block and
        allow lists. Used by manual gate entry now and by automatic plate
        reading later (source="camera").
        """
        plate = normalize_plate(data.get("vehicle_number"))
        if len(plate) < 4:
            raise ValueError("vehicle_number is required (at least 4 letters/digits)")

        hotlist_match = LPRService.find_hotlist_match(organization_id, plate)
        whitelist_match = None if hotlist_match else LPRService.find_whitelist_match(organization_id, plate)

        if hotlist_match:
            status, category = "flagged", "blacklisted"
        elif whitelist_match:
            status, category = "allowed", "whitelist"
        else:
            status, category = "allowed", data.get("category") or "visitor"

        photos = data.get("vehicle_photos") if isinstance(data.get("vehicle_photos"), list) else []

        log_entry = LPRLog(
            organization_id=organization_id,
            vehicle_number=plate,
            driver_name=data.get("driver_name"),
            driver_phone=data.get("driver_phone"),
            driver_license_id=data.get("driver_license_id"),
            direction="entry",
            status=status,
            category=category,
            gate_name=data.get("gate_name") or "Main Gate",
            camera_id=data.get("camera_id"),
            vehicle_image_url=data.get("vehicle_image_url"),
            plate_image_url=data.get("plate_image_url"),
            checklist_status=data.get("checklist_status") or {},
            vehicle_photos=photos,
            material_declaration=data.get("material_declaration"),
            vehicle_security_check_notes=data.get("vehicle_security_check_notes"),
            gate_pass_id=f"GP-{datetime.now():%Y%m%d}-{uuid.uuid4().hex[:4].upper()}",
            processing_time_ms=int(data.get("processing_time_ms") or 0),
            confidence_score=float(data.get("confidence_score") or (1.0 if source == "manual" else 0.0)),
        )
        db.session.add(log_entry)
        db.session.commit()

        result = log_entry.to_dict()
        result["hotlist_alert"] = bool(hotlist_match)
        if hotlist_match:
            result["hotlist_reason"] = hotlist_match.reason
            result["hotlist_severity"] = hotlist_match.severity
        if whitelist_match:
            result["whitelist_owner"] = whitelist_match.owner_name
        return result

    # Kept for existing callers
    @staticmethod
    def create_manual_entry(organization_id, data):
        return LPRService.record_entry(organization_id, data, source="manual")

    @staticmethod
    def process_exit(organization_id, log_id):
        """Set exit time, duration and overstay. Returns None if not found."""
        log_entry = LPRLog.query.filter_by(id=log_id, organization_id=organization_id).first()
        if not log_entry:
            return None
        if log_entry.exit_time:
            return log_entry  # already exited

        now = datetime.utcnow()
        log_entry.exit_time = now
        duration_minutes = int((now - log_entry.timestamp).total_seconds() / 60)
        log_entry.duration_minutes = duration_minutes
        log_entry.is_overstay = duration_minutes > OVERSTAY_MINUTES
        if log_entry.status == "allowed":
            log_entry.status = "completed"
        db.session.commit()
        return log_entry

    # --- Automatic reads (ANPR cameras / plate-reading pipeline) ---------

    @staticmethod
    def record_camera_read(camera, data):
        """
        One plate read from a gate camera. Returns (result, outcome) where
        outcome is 'entry', 'exit', 'duplicate' or 'low_confidence'.

        - Direction comes from the request, else the camera: CHECK_OUT cameras
          are exit gates, everything else is an entry gate.
        - Cameras report the same plate many times while a car waits at the
          barrier; repeats on the same camera inside LPR_DEDUP_SECONDS are ignored.
        - An exit closes that plate's open entry (exit time, duration, overstay).
        """
        import os

        plate = normalize_plate(data.get("vehicle_number"))
        if len(plate) < 4:
            raise ValueError("vehicle_number is required (at least 4 letters/digits)")

        confidence = float(data.get("confidence") or 0.0)
        min_conf = float(os.getenv("LPR_MIN_CONFIDENCE", "0.5"))
        if confidence and confidence < min_conf:
            return {"vehicle_number": plate, "confidence": confidence, "min_confidence": min_conf}, "low_confidence"

        direction = (data.get("direction") or "").lower()
        if direction not in ("entry", "exit"):
            direction = "exit" if (camera.camera_type or "").upper() == "CHECK_OUT" else "entry"

        org_id = camera.organization_id
        dedup = int(os.getenv("LPR_DEDUP_SECONDS", "60"))
        recent = LPRLog.query.filter(
            LPRLog.organization_id == org_id,
            LPRLog.camera_id == camera.id,
            LPRLog.vehicle_number == plate,
            LPRLog.timestamp >= datetime.utcnow() - timedelta(seconds=dedup),
        ).first()
        recent_exit = LPRLog.query.filter(
            LPRLog.organization_id == org_id,
            LPRLog.vehicle_number == plate,
            LPRLog.exit_time >= datetime.utcnow() - timedelta(seconds=dedup),
        ).first() if direction == "exit" else None
        if recent or recent_exit:
            return (recent or recent_exit).to_dict(), "duplicate"

        common = {
            "vehicle_number": plate,
            "gate_name": data.get("gate_name") or camera.name,
            "camera_id": camera.id,
            "confidence_score": confidence,
            "processing_time_ms": data.get("processing_time_ms"),
            "vehicle_image_url": data.get("vehicle_image_url"),
            "plate_image_url": data.get("plate_image_url"),
        }

        if direction == "entry":
            return LPRService.record_entry(org_id, common, source="camera"), "entry"

        # Exit: close the most recent open entry for this plate (last 7 days)
        open_entry = LPRLog.query.filter(
            LPRLog.organization_id == org_id,
            LPRLog.vehicle_number == plate,
            LPRLog.direction == "entry",
            LPRLog.exit_time.is_(None),
            LPRLog.timestamp >= datetime.utcnow() - timedelta(days=7),
        ).order_by(LPRLog.timestamp.desc()).first()
        if open_entry:
            closed = LPRService.process_exit(org_id, open_entry.id)
            result = closed.to_dict()
            result["matched_entry"] = True
            return result, "exit"

        # Exit with no recorded entry (e.g. it arrived before the system was
        # installed): keep a record, still checked against the block list.
        hot = LPRService.find_hotlist_match(org_id, plate)
        log = LPRLog(
            organization_id=org_id,
            vehicle_number=plate,
            direction="exit",
            status="flagged" if hot else "completed",
            category="blacklisted" if hot else "visitor",
            gate_name=common["gate_name"],
            camera_id=camera.id,
            confidence_score=confidence,
            exit_time=datetime.utcnow(),
            vehicle_image_url=common["vehicle_image_url"],
            plate_image_url=common["plate_image_url"],
        )
        db.session.add(log)
        db.session.commit()
        result = log.to_dict()
        result["matched_entry"] = False
        result["hotlist_alert"] = bool(hot)
        if hot:
            result["hotlist_reason"] = hot.reason
            result["hotlist_severity"] = hot.severity
        return result, "exit"

    @staticmethod
    def emit_alert(organization_id, entry):
        """Push a block-list hit to everyone watching this organization's alerts."""
        from ..extensions import socketio
        try:
            socketio.emit("lpr_alert", {
                "organization_id": organization_id,
                "log_id": entry.get("id"),
                "vehicle_number": entry.get("vehicle_number"),
                "gate_name": entry.get("gate_name"),
                "timestamp": entry.get("timestamp"),
                "reason": entry.get("hotlist_reason"),
                "severity": entry.get("hotlist_severity"),
            }, room=f"alerts_{organization_id}")
        except Exception:
            # Real-time push is best effort; the entry is already saved and flagged.
            pass

    # --- Dashboard -------------------------------------------------------

    @staticmethod
    def get_dashboard_stats(organization_id):
        from ..models import Camera

        today = datetime.utcnow().date()
        today_logs = LPRLog.query.filter(
            LPRLog.organization_id == organization_id,
            func.date(LPRLog.timestamp) == today,
        )
        on_site = LPRLog.query.filter(
            LPRLog.organization_id == organization_id,
            LPRLog.direction == "entry",
            LPRLog.exit_time.is_(None),
        )
        overstay_cutoff = datetime.utcnow() - timedelta(minutes=OVERSTAY_MINUTES)

        return {
            "entries_today": today_logs.count(),
            "security_alerts": today_logs.filter(LPRLog.status.in_(["flagged", "denied"])).count(),
            "vip_movements": today_logs.filter(LPRLog.category == "whitelist").count(),
            "vehicles_on_site": on_site.count(),
            "overstaying": on_site.filter(LPRLog.timestamp < overstay_cutoff).count(),
            "hotlist_count": LPRHotlist.query.filter_by(organization_id=organization_id, is_active=True).count(),
            "whitelist_count": LPRWhitelist.query.filter_by(organization_id=organization_id, is_active=True).count(),
            "active_cameras": Camera.query.filter(
                Camera.organization_id == organization_id,
                Camera.is_active.is_(True),
                Camera.deleted_at.is_(None),
            ).count(),
        }

    # --- Block list (hotlist) --------------------------------------------

    @staticmethod
    def get_hotlist(organization_id):
        return LPRHotlist.query.filter_by(
            organization_id=organization_id, is_active=True
        ).order_by(LPRHotlist.created_at.desc()).all()

    @staticmethod
    def add_to_hotlist(organization_id, data):
        plate = normalize_plate(data["vehicle_number"])
        if LPRService.find_hotlist_match(organization_id, plate):
            raise LPRConflictError(f"{plate} is already on the block list")
        new_entry = LPRHotlist(
            organization_id=organization_id,
            vehicle_number=plate,
            reason=data["reason"],
            fir_number=data.get("fir_number"),
            reporting_officer=data.get("reporting_officer"),
            severity=data.get("severity", "warning"),
        )
        db.session.add(new_entry)
        db.session.commit()
        return new_entry

    @staticmethod
    def remove_from_hotlist(entry_id, organization_id):
        entry = LPRHotlist.query.filter_by(id=entry_id, organization_id=organization_id).first()
        if entry:
            entry.is_active = False  # soft delete
            db.session.commit()
            return True
        return False

    # --- Allow list (whitelist) ------------------------------------------

    @staticmethod
    def get_whitelist(organization_id):
        return LPRWhitelist.query.filter_by(
            organization_id=organization_id, is_active=True
        ).order_by(LPRWhitelist.created_at.desc()).all()

    @staticmethod
    def add_to_whitelist(organization_id, data):
        plate = normalize_plate(data["vehicle_number"])
        if LPRService._match_list(LPRWhitelist, organization_id, plate):
            raise LPRConflictError(f"{plate} is already on the allow list")
        new_entry = LPRWhitelist(
            organization_id=organization_id,
            vehicle_number=plate,
            owner_name=data["owner_name"],
            designation=data.get("designation"),
            department=data.get("department"),
            priority=data.get("priority", "medium"),
            access_zones=data.get("access_zones", "all"),
            valid_until=data.get("valid_until"),
        )
        db.session.add(new_entry)
        db.session.commit()
        return new_entry

    @staticmethod
    def remove_from_whitelist(entry_id, organization_id):
        entry = LPRWhitelist.query.filter_by(id=entry_id, organization_id=organization_id).first()
        if entry:
            entry.is_active = False  # soft delete
            db.session.commit()
            return True
        return False


# Instance for easy import
lpr_service = LPRService()
