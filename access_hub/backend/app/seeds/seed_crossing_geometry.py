"""
Standalone seed script to create/update only camera crossing_geometry
(crossing lines, inside/outside areas, and preloaded test walks) for one organization
(default 'nikki') without running full master-data seeding (roles, users, employees, etc.).

    python manage.py seed-crossing-geometry --org Nettlinx \
        --in-camera "Main Gate Check-In Cam" --out-camera "Main Gate Check-Out Cam"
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
from app.seeds.seed_master_data import (
    DEFAULT_CHECK_IN_CAMERA,
    DEFAULT_CHECK_OUT_CAMERA,
    DEFAULT_CROSSING_ORG,
    create_entrances,
)


def seed_crossing_geometry(org_name=DEFAULT_CROSSING_ORG, check_in_camera=DEFAULT_CHECK_IN_CAMERA,
                           check_out_camera=DEFAULT_CHECK_OUT_CAMERA):
    """Update crossing_geometry and preloaded test walks for one organization's gate cameras.

    Returns False when it fails or when it finds nothing to seed (organization or both
    cameras missing), so the caller can exit with an error.
    """
    print("\n" + "=" * 60)
    print(f"Seeding Crossing Geometry (lines, zones & test walks) for '{org_name}'")
    print("=" * 60)

    try:
        organizations = Organization.query.all()
        locations = Location.query.all()
        cameras = Camera.query.all()

        entrances, configs = create_entrances(
            organizations, locations, cameras, org_name=org_name,
            check_in_camera=check_in_camera, check_out_camera=check_out_camera,
        )
        db.session.commit()

        if not configs:
            print("\n" + "=" * 60)
            print("[ERROR] Nothing was seeded: the organization or its cameras were not found.")
            print("        Check the names listed above and pass them with --org,")
            print("        --in-camera and --out-camera.")
            print("=" * 60 + "\n")
            return False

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
        sys.exit(0 if seed_crossing_geometry() else 1)
