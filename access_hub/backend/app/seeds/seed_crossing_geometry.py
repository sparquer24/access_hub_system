"""
Standalone seed script to create/update only camera crossing_geometry
(crossing lines, inside/outside areas, and preloaded test walks) for 'nikki'
without running full master-data seeding (roles, users, employees, attendance, etc.).
"""

import os
import sys

from dotenv import load_dotenv

if __name__ == "__main__":
    sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
    load_dotenv(os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", ".env"))

from app import create_app
from app.extensions import db
from app.models import Organization, Location, Camera
from app.seeds.seed_master_data import create_entrances


def seed_crossing_geometry():
    """Update crossing_geometry and preloaded test walks for 'nikki' cameras."""
    print("\n" + "=" * 60)
    print("Seeding Crossing Geometry (lines, zones & test walks)")
    print("=" * 60)

    try:
        organizations = Organization.query.all()
        locations = Location.query.all()
        cameras = Camera.query.all()

        entrances, configs = create_entrances(organizations, locations, cameras)
        db.session.commit()

        print("\n" + "=" * 60)
        print("[SUCCESS] Crossing Geometry Seeding Complete!")
        print(f"  • Entrances created/reused: {len(entrances)}")
        print(f"  • Door-line configs processed: {len(configs)}")
        print("=" * 60 + "\n")
        return True
    except Exception as e:
        db.session.rollback()
        print(f"\n[ERROR] Error during crossing geometry seeding: {e}")
        import traceback
        traceback.print_exc()
        return False


if __name__ == "__main__":
    app = create_app()
    with app.app_context():
        seed_crossing_geometry()
