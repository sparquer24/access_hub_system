"""Unit tests for employee/visitor face_angles persistence, prefill, update, and VMS RBAC."""
import base64
from datetime import date, datetime
from unittest.mock import patch

import pytest

from app import db
from app.models import (
    Department,
    Employee,
    Image,
    Location,
    Organization,
    OrganizationVisitor,
    Role,
    User,
    VisitorHistoryDetails,
)
from app.schemas.employee import EmployeeSchema
from app.schemas.visitor import VisitorListItemSchema, VisitorResponseSchema
from app.services.auth_service import AuthService
from app.services.visitor_service import VisitorService
from app.utils.face_index import (
    FACE_ANGLE,
    photos_for_enrollment,
    save_primary_face_photo,
    stored_face_angles,
)


def _b64(label: str) -> str:
    return base64.b64encode(label.encode("utf-8")).decode("ascii")


@pytest.fixture
def env_data(app):
    sec_role = Role(
        name="security",
        description="Security",
        permissions={"visitors": ["create", "read", "update", "checkin", "checkout"]},
    )
    emp_role = Role(name="employee", description="Employee", permissions={})
    db.session.add_all([sec_role, emp_role])
    db.session.flush()

    org = Organization(
        name="Test Org",
        code="TST",
        organization_type="office",
        subscription_tier="basic",
        is_active=True,
    )
    db.session.add(org)
    db.session.flush()

    dept = Department(organization_id=org.id, name="Ops", code="OPS", is_active=True)
    loc = Location(organization_id=org.id, name="Lobby", location_type="BOTH", floor="1st Floor")
    sec_user = User(
        username="sec_user",
        email="sec@test.com",
        password_hash="x",
        role_id=sec_role.id,
        organization_id=org.id,
        is_active=True,
    )
    emp_user = User(
        username="emp_user",
        email="emp@test.com",
        password_hash="x",
        role_id=emp_role.id,
        organization_id=org.id,
        is_active=True,
    )
    db.session.add_all([dept, loc, sec_user, emp_user])
    db.session.flush()

    employee = Employee(
        user_id=emp_user.id,
        organization_id=org.id,
        department_id=dept.id,
        employee_code="E100",
        full_name="Test Employee",
        is_active=True,
    )
    visitor = OrganizationVisitor(
        organization_id=org.id,
        name="Test Visitor",
        phone="9876543210",
        email="v@test.com",
        gender="male",
    )
    db.session.add_all([employee, visitor])
    db.session.flush()

    history = VisitorHistoryDetails(
        visitor_id=visitor.id,
        organization_id=org.id,
        visitor_type="regular",
        purpose_of_visit="Demo",
        allowed_location_id=loc.id,
        allowed_floor="1st Floor",
        host_name="Host A",
        from_date=date.today(),
        to_date=date.today(),
        check_in_time=datetime.utcnow(),
        is_checked_in=True,
    )
    db.session.add(history)
    db.session.commit()

    sec_token = AuthService.refresh_token(sec_user.id)["access_token"]
    return {
        "org": org,
        "loc": loc,
        "employee": employee,
        "visitor": visitor,
        "sec_headers": {"Authorization": f"Bearer {sec_token}"},
    }


def test_visitor_and_employee_face_angles_round_trip_and_partial_edit(app, env_data):
    org_id = env_data["org"].id
    vis_id = env_data["visitor"].id

    main_b64 = _b64("vis-main")
    left_b64 = _b64("vis-left")
    right_b64 = _b64("vis-right")
    up_b64 = _b64("vis-up")
    down_b64 = _b64("vis-down")

    save_primary_face_photo("visitor", vis_id, org_id, main_b64)
    ordered = photos_for_enrollment(
        "visitor",
        vis_id,
        org_id,
        face_angles={"left": left_b64, "right": right_b64, "up": up_b64, "down": down_b64},
        main_photo=main_b64,
    )
    assert len(ordered) == 5

    prefilled = stored_face_angles("visitor", vis_id, org_id)
    assert set(prefilled.keys()) == {"left", "right", "up", "down"}
    assert left_b64 in prefilled["left"]
    assert right_b64 in prefilled["right"]

    # Editing only 'right' preserves left/up/down and keeps primary even when main_photo omitted
    new_right = _b64("vis-right-v2")
    ordered2 = photos_for_enrollment(
        "visitor",
        vis_id,
        org_id,
        face_angles={
            "left": prefilled["left"],
            "right": new_right,
            "up": prefilled["up"],
            "down": prefilled["down"],
        },
        main_photo=None,
    )
    assert len(ordered2) == 5
    assert ordered2[0] == main_b64

    prefilled2 = stored_face_angles("visitor", vis_id, org_id)
    assert left_b64 in prefilled2["left"]
    assert new_right in prefilled2["right"]


def test_legacy_unlabeled_face_angles_prefill_and_upgrade(app, env_data):
    org_id = env_data["org"].id
    emp_id = env_data["employee"].id

    for idx in range(2):
        db.session.add(
            Image(
                entity_type="employee",
                entity_id=emp_id,
                organization_id=org_id,
                image_base64=_b64(f"legacy-{idx}"),
                image_type=FACE_ANGLE,
                file_name=None,
                is_active=True,
                deleted=False,
                primary=False,
            )
        )
    db.session.commit()

    prefilled = stored_face_angles("employee", emp_id, org_id)
    assert set(prefilled.keys()) == {"left", "right"}

    # Saving back promotes filenames in-place without leaving duplicate active rows
    photos_for_enrollment(
        "employee",
        emp_id,
        org_id,
        face_angles={"left": prefilled["left"], "right": prefilled["right"]},
        main_photo=_b64("emp-main"),
    )
    rows = Image.query.filter_by(
        entity_type="employee", entity_id=emp_id, image_type=FACE_ANGLE, is_active=True, deleted=False
    ).all()
    assert sorted(r.file_name for r in rows) == ["left.jpg", "right.jpg"]


def test_has_face_registered_false_when_none_and_true_when_enrolled(app, env_data):
    vis = env_data["visitor"]
    emp = env_data["employee"]
    assert vis.has_face_registered is False
    assert emp.has_face_registered is False

    vis.face_enrollment_status = "enrolled"
    vis.face_photos_enrolled = 5
    db.session.commit()

    dumped = VisitorResponseSchema().dump(vis)
    assert dumped["has_face_registered"] is True
    assert dumped["face_enrollment_status"] == "enrolled"
    assert dumped["face_photos_enrolled"] == 5

    list_dumped = VisitorListItemSchema().dump([vis], many=True)
    assert "face_angles" not in list_dumped[0]
    assert list_dumped[0]["has_face_registered"] is True

    emp_dumped = EmployeeSchema().dump(emp)
    assert emp_dumped["has_face_registered"] is False


def test_update_visitor_updates_profile_visit_and_primary_photo(app, env_data):
    org_id = env_data["org"].id
    vis_id = env_data["visitor"].id
    new_photo = _b64("updated-vis-photo")

    updated = VisitorService.update_visitor(
        org_id,
        vis_id,
        {
            "name": "Updated Visitor",
            "phone": "9998887776",
            "purpose_of_visit": "Updated Meeting",
            "host_name": "Host B",
            "photo_base64": new_photo,
        },
    )
    assert updated.name == "Updated Visitor"
    assert updated.phone == "9998887776"
    assert updated.visit_history[0].purpose_of_visit == "Updated Meeting"
    assert updated.get_primary_image().image_base64 == new_photo


def test_security_role_can_check_and_enroll_visitor_but_not_employee(app, client, env_data):
    headers = env_data["sec_headers"]
    vis_id = env_data["visitor"].id
    emp_id = env_data["employee"].id

    with patch("app.utils.face_prototype.decode_image_b64", return_value="rgb"), patch(
        "app.utils.face_prototype.check_photo", return_value={"usable": True, "faces": 1}
    ):
        resp_check = client.post("/api/v1/face/check", json={"img_b64": _b64("ok")}, headers=headers)
    assert resp_check.status_code == 200

    with patch("app.api.embedding_gen.routes._start") as start:
        resp_vms = client.post(
            "/api/v1/face/enroll_VMS",
            json={"entity_id": vis_id, "img_b64": _b64("m"), "face_angles": {"left": _b64("l")}},
            headers=headers,
        )
        resp_ams = client.post(
            "/api/v1/face/enroll",
            json={"entity_id": emp_id, "img_b64": _b64("m")},
            headers=headers,
        )
    assert resp_vms.status_code == 202
    start.assert_called_once()
    assert resp_ams.status_code == 403


def test_enrollment_image_compression_resizes_oversized_and_preserves_detail():
    import cv2
    import numpy as np
    from app.utils.face_index import _compress_enrollment_b64

    # High-res 2048x1536 PNG (simulating a large upload)
    rng = np.random.default_rng(42)
    img = rng.integers(0, 255, (1536, 2048, 3), dtype=np.uint8)
    ok, raw_png = cv2.imencode(".png", img)
    assert ok
    orig_b64 = base64.b64encode(raw_png.tobytes()).decode("ascii")

    compressed_b64 = _compress_enrollment_b64(f"data:image/png;base64,{orig_b64}")
    assert len(compressed_b64) < len(orig_b64)

    decoded = cv2.imdecode(np.frombuffer(base64.b64decode(compressed_b64), np.uint8), cv2.IMREAD_COLOR)
    assert decoded is not None
    assert decoded.shape[:2] == (768, 1024)
