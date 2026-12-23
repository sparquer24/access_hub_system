"""
seed-crossing-geometry for any organization (manage.py seed-crossing-geometry --org ...):
names match without regard to case, other organizations are left alone, and a run that
finds nothing to seed is reported as a failure instead of "SUCCESS".
"""
from app import db
from app.models import Camera, Location, Organization
from app.models.entrance import CameraEntranceConfig
from app.seeds.seed_crossing_geometry import seed_crossing_geometry


def _org(name, code, cameras=("Main Gate Check-In Cam", "Main Gate Check-Out Cam")):
    org = Organization(name=name, code=code, organization_type="office",
                       subscription_tier="basic", is_active=True)
    db.session.add(org)
    db.session.flush()
    loc = Location(organization_id=org.id, name="Main Gate", location_type="BOTH", floor="Ground")
    db.session.add(loc)
    db.session.flush()
    for cam_name, ctype in zip(cameras, ("CHECK_IN", "CHECK_OUT")):
        db.session.add(Camera(organization_id=org.id, location_id=loc.id, name=cam_name,
                              camera_type=ctype, source_type="IP_CAMERA",
                              source_url=f"rtsp://{code}/{ctype}", is_active=True))
    db.session.commit()
    return org


def _configs(org):
    return CameraEntranceConfig.query.filter_by(organization_id=org.id).all()


def test_seeds_the_named_organization_only(app):
    nettlinx = _org("Nettlinx", "NETTLINX")
    nikki = _org("nikki", "NIKKI_HYD")

    assert seed_crossing_geometry("nettlinx") is True

    configs = _configs(nettlinx)
    assert sorted(c.config["role"] for c in configs) == ["ENTRY", "EXIT"]
    assert all(c.config["lines"] and c.status != "active" for c in configs)
    assert _configs(nikki) == []


def test_camera_names_can_be_given(app):
    org = _org("Nettlinx", "NETTLINX", cameras=("Gate In", "Gate Out"))

    assert seed_crossing_geometry("Nettlinx") is False      # default camera names: not there
    assert _configs(org) == []

    assert seed_crossing_geometry("Nettlinx", "gate in", " Gate Out ") is True
    assert len(_configs(org)) == 2


def test_missing_organization_is_a_failure(app, capsys):
    _org("nikki", "NIKKI_HYD")

    assert seed_crossing_geometry("Nettlinx") is False
    out = capsys.readouterr().out
    assert "Organizations in this database: nikki" in out
    assert "[SUCCESS]" not in out
