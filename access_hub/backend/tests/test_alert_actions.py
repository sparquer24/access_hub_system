"""
Tests for bulk alert review and alert person-assignment endpoints:
  * POST /api/v2/organizations/<org_id>/alerts/bulk-acknowledge
  * POST /api/v2/organizations/<org_id>/alerts/assign
"""
import base64
from datetime import datetime

import pytest

from app import db
from app.models import (
    Alert,
    Department,
    Employee,
    FloorLog,
    Image,
    Location,
    Notification,
    Organization,
    OrganizationVisitor,
    Role,
    User,
    VisitorHistoryDetails,
)
from app.services import alert_actions_service


def _jpeg(tag="a"):
    return base64.b64encode(b"\xff\xd8" + tag.encode() + b"\x00" * 16).decode()


@pytest.fixture
def env(app, monkeypatch):
    # Prevent background Qdrant calls during unit tests
    queued = []

    def fake_queue(entity_type, entity_id, organization_id):
        queued.append((entity_type, entity_id, organization_id))
        return True, 1

    monkeypatch.setattr(alert_actions_service, "_queue_face_enrollment", fake_queue)

    admin_role = Role.query.filter_by(name="org_admin").first()
    if not admin_role:
        admin_role = Role(name="org_admin", description="Org admin")
        db.session.add(admin_role)
    emp_role = Role.query.filter_by(name="employee").first()
    if not emp_role:
        emp_role = Role(name="employee", description="Employee")
        db.session.add(emp_role)
    db.session.flush()

    org = Organization(
        name="Alert Org",
        code="ALRT_ORG",
        organization_type="office",
        subscription_tier="basic",
        is_active=True,
    )
    other_org = Organization(
        name="Other Org",
        code="OTH_ORG",
        organization_type="office",
        subscription_tier="basic",
        is_active=True,
    )
    db.session.add_all([org, other_org])
    db.session.flush()

    dept = Department(organization_id=org.id, name="Engineering", code="ENG", is_active=True)
    loc = Location(organization_id=org.id, name="HQ Lobby", floor="Ground Floor", location_type="ENTRY", is_active=True)
    admin = User(
        email="admin@alrt.local",
        username="admin_alrt",
        password_hash="hashed",
        role_id=admin_role.id,
        organization_id=org.id,
        is_active=True,
    )
    emp_user = User(
        email="emp@alrt.local",
        username="emp_alrt",
        password_hash="hashed",
        role_id=emp_role.id,
        organization_id=org.id,
        is_active=True,
    )
    db.session.add_all([dept, loc, admin, emp_user])
    db.session.flush()

    employee = Employee(
        user_id=emp_user.id,
        organization_id=org.id,
        department_id=dept.id,
        employee_code="EMP-100",
        full_name="Asha Rao",
        is_active=True,
        face_enrollment_status="enrolled",
    )
    existing_img = Image(
        entity_type="employee",
        entity_id="",
        organization_id=org.id,
        image_base64=_jpeg("primary"),
        image_type="photo",
        primary=True,
        is_active=True,
        deleted=False,
    )
    visitor = OrganizationVisitor(
        organization_id=org.id,
        name="Old Guest",
        phone="9999999999",
        face_enrollment_status="none",
    )
    db.session.add_all([employee, visitor])
    db.session.flush()
    existing_img.entity_id = employee.id
    db.session.add(existing_img)

    a1 = Alert(
        organization_id=org.id,
        alert_type="unknown_visitor",
        severity="critical",
        location_id=loc.id,
        floor="Ground Floor",
        alert_time=datetime(2026, 12, 23, 6, 0, 0),
        alert_status="yet_to_handle",
        annotated_image_base64=_jpeg("snap1"),
    )
    a2 = Alert(
        organization_id=org.id,
        alert_type="unknown_visitor",
        severity="critical",
        location_id=loc.id,
        floor="Ground Floor",
        alert_time=datetime(2026, 12, 23, 6, 5, 0),
        alert_status="yet_to_handle",
        annotated_image_base64=_jpeg("snap2"),
    )
    other_alert = Alert(
        organization_id=other_org.id,
        alert_type="unknown_visitor",
        severity="critical",
        alert_time=datetime(2026, 12, 23, 6, 0, 0),
        alert_status="yet_to_handle",
    )
    db.session.add_all([a1, a2, other_alert])
    db.session.flush()

    log1 = FloorLog(
        organization_id=org.id,
        person_type="unknown",
        access_status="unauthorized",
        reason="unregistered_person",
        event_time=datetime(2026, 12, 23, 6, 0, 0),
        alert_id=a1.id,
    )
    notif1 = Notification(
        organization_id=org.id,
        type="unknown_visitor",
        title="Unknown person",
        message="Seen at lobby",
        data={"alert_id": a1.id},
        is_read=False,
    )
    db.session.add_all([log1, notif1])
    db.session.commit()

    return {
        "org": org.id,
        "dept": dept.id,
        "loc": loc.id,
        "admin": admin.id,
        "employee": employee.id,
        "visitor": visitor.id,
        "a1": a1.id,
        "a2": a2.id,
        "other_alert": other_alert.id,
        "log1": log1.id,
        "notif1": notif1.id,
        "queued": queued,
    }


def test_bulk_acknowledge_marks_alerts_and_clears_notifications(app, env):
    res = alert_actions_service.bulk_acknowledge_alerts(env["org"], [env["a1"], env["a2"]], user_id=env["admin"])
    assert res["updated"] == 2
    assert db.session.get(Alert, env["a1"]).alert_status == "handled"
    assert db.session.get(Alert, env["a2"]).alert_status == "handled"
    assert db.session.get(Notification, env["notif1"]).is_read is True


def test_bulk_acknowledge_rejects_other_org_alert(app, env):
    with pytest.raises(ValueError):
        alert_actions_service.bulk_acknowledge_alerts(env["org"], [env["a1"], env["other_alert"]], user_id=env["admin"])


def test_assign_new_employee_creates_employee_and_links_alert(app, env):
    res = alert_actions_service.assign_alerts_to_person(
        env["org"],
        {
            "alert_ids": [env["a1"], env["a2"]],
            "action": "new_employee",
            "full_name": "Priya Sharma",
            "department_id": env["dept"],
            "enroll_face": True,
            "mark_reviewed": True,
        },
        user_id=env["admin"],
    )
    assert res["person_type"] == "employee"
    assert res["alerts_updated"] == 2
    assert res["enrollment_started"] is True
    assert db.session.get(Alert, env["a1"]).employee_id == res["person_id"]
    assert db.session.get(Alert, env["a1"]).alert_status == "handled"
    assert db.session.get(FloorLog, env["log1"]).person_type == "employee"
    assert db.session.get(FloorLog, env["log1"]).employee_id == res["person_id"]
    assert env["queued"] == [("employee", res["person_id"], env["org"])]


def test_assign_existing_employee_preserves_primary_photo(app, env):
    res = alert_actions_service.assign_alerts_to_person(
        env["org"],
        {
            "alert_ids": [env["a1"]],
            "action": "existing_employee",
            "employee_id": env["employee"],
            "enroll_face": True,
            "mark_reviewed": True,
        },
        user_id=env["admin"],
    )
    assert res["person_id"] == env["employee"]
    imgs = Image.query.filter_by(entity_type="employee", entity_id=env["employee"], deleted=False).all()
    assert len(imgs) == 2
    primaries = [i for i in imgs if i.primary]
    assert len(primaries) == 1
    assert primaries[0].image_base64 == _jpeg("primary")


def test_assign_new_visitor_checks_in_for_today(app, env):
    res = alert_actions_service.assign_alerts_to_person(
        env["org"],
        {
            "alert_ids": [env["a1"]],
            "action": "new_visitor",
            "name": "Ravi Kumar",
            "check_in_today": True,
            "enroll_face": True,
            "mark_reviewed": True,
        },
        user_id=env["admin"],
    )
    assert res["person_type"] == "visitor"
    assert res["visit_created"] is True
    visit = VisitorHistoryDetails.query.filter_by(visitor_id=res["person_id"], is_checked_in=True).first()
    assert visit is not None
    assert visit.allowed_location_id == env["loc"]
    assert db.session.get(Alert, env["a1"]).visitor_id == res["person_id"]


def test_assign_rejects_photo_less_unclear_spoof_and_identified_alerts(app, env):
    no_photo = Alert(
        organization_id=env["org"],
        alert_type="unknown_visitor",
        severity="critical",
        alert_time=datetime(2026, 12, 23, 7, 0, 0),
        alert_status="yet_to_handle",
        annotated_image_base64=None,
    )
    unclear = Alert(
        organization_id=env["org"],
        alert_type="person_unverified",
        severity="info",
        alert_time=datetime(2026, 12, 23, 7, 1, 0),
        alert_status="yet_to_handle",
        annotated_image_base64=_jpeg("unclear"),
    )
    spoof = Alert(
        organization_id=env["org"],
        alert_type="spoof",
        severity="critical",
        alert_time=datetime(2026, 12, 23, 7, 2, 0),
        alert_status="yet_to_handle",
        annotated_image_base64=_jpeg("spoof"),
    )
    identified = Alert(
        organization_id=env["org"],
        employee_id=env["employee"],
        alert_type="restricted_zone",
        severity="critical",
        alert_time=datetime(2026, 12, 23, 7, 3, 0),
        alert_status="yet_to_handle",
        annotated_image_base64=_jpeg("known"),
    )
    db.session.add_all([no_photo, unclear, spoof, identified])
    db.session.commit()

    for bad_alert in (no_photo, unclear, spoof, identified):
        with pytest.raises(ValueError):
            alert_actions_service.assign_alerts_to_person(
                env["org"],
                {
                    "alert_ids": [bad_alert.id],
                    "action": "new_visitor",
                    "name": "Should Fail",
                },
                user_id=env["admin"],
            )


def test_assign_with_face_angles_saves_and_merges_existing_angles(app, env):
    existing_angle = Image(
        entity_type="employee",
        entity_id=env["employee"],
        organization_id=env["org"],
        image_base64=_jpeg("old_left"),
        image_type="face_angle",
        file_name="left.jpg",
        primary=False,
        is_active=True,
        deleted=False,
    )
    db.session.add(existing_angle)
    db.session.commit()

    res = alert_actions_service.assign_alerts_to_person(
        env["org"],
        {
            "alert_ids": [env["a1"]],
            "action": "existing_employee",
            "employee_id": env["employee"],
            "enroll_face": True,
            "mark_reviewed": True,
            "face_angles": {"right": _jpeg("new_right")},
        },
        user_id=env["admin"],
    )
    assert res["angles_saved"] == 1
    active_angles = Image.query.filter_by(
        entity_type="employee",
        entity_id=env["employee"],
        image_type="face_angle",
        is_active=True,
        deleted=False,
    ).all()
    angle_names = {img.file_name for img in active_angles}
    assert "left.jpg" in angle_names
    assert "right.jpg" in angle_names


def test_assign_rejects_invalid_face_angle_key(app, env):
    with pytest.raises(ValueError, match="Invalid face angle"):
        alert_actions_service.assign_alerts_to_person(
            env["org"],
            {
                "alert_ids": [env["a1"]],
                "action": "new_visitor",
                "name": "Angle Tester",
                "face_angles": {"diagonal": _jpeg("bad")},
            },
            user_id=env["admin"],
        )


def test_assign_extended_cctv_angle_and_alert_tag_never_replaces_existing_primary(app, env):
    res = alert_actions_service.assign_alerts_to_person(
        env["org"],
        {
            "alert_ids": [env["a1"]],
            "action": "existing_employee",
            "employee_id": env["employee"],
            "enroll_face": True,
            "mark_reviewed": True,
            "alert_angle_tags": {env["a1"]: "overhead"},
            "face_angles": {"night_ir": _jpeg("night")},
        },
        user_id=env["admin"],
    )
    assert res["angles_saved"] == 1
    imgs = Image.query.filter_by(
        entity_type="employee",
        entity_id=env["employee"],
        is_active=True,
        deleted=False,
    ).all()
    primaries = [i for i in imgs if i.primary]
    assert len(primaries) == 1
    assert primaries[0].image_base64 == _jpeg("primary")
    names = {i.file_name for i in imgs if not i.primary}
    assert "cctv_overhead.jpg" in names
    assert "cctv_night_ir.jpg" in names
    # Extended CCTV conditions must stay image_type='photo' (not misclassified as cardinal face_angle)
    for img in imgs:
        if img.file_name in ("cctv_overhead.jpg", "cctv_night_ir.jpg"):
            assert img.image_type == "photo"
