"""
One-time backfill of employees.face_enrollment_status for employees enrolled
before the status columns existed: counts each employee's face vectors in
Qdrant and sets 'enrolled' (with the count) or 'none'.

Only touches employees whose status is still NULL. Safe to re-run.

    docker compose exec backend python scripts/backfill_enrollment_status.py [--dry-run]
"""
import os
import sys
from datetime import datetime

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import Employee  # noqa: E402

QDRANT_URL = os.environ.get("QDRANT_URL", "http://qdrant:6333").rstrip("/")
COLLECTION = os.environ.get("QDRANT_COLLECTION", "vector-embeddings")


def vector_count(employee_id):
    r = requests.post(
        f"{QDRANT_URL}/collections/{COLLECTION}/points/count",
        json={
            "exact": True,
            "filter": {
                "must": [
                    {"key": "person_type", "match": {"value": "employee"}},
                    {"key": "person_id", "match": {"value": employee_id}},
                ]
            },
        },
        timeout=15,
    )
    r.raise_for_status()
    return r.json()["result"]["count"]


def main():
    dry_run = "--dry-run" in sys.argv
    app = create_app()
    with app.app_context():
        employees = Employee.query.filter(Employee.face_enrollment_status.is_(None)).all()
        enrolled = none = 0
        for employee in employees:
            count = vector_count(employee.id)
            status = "enrolled" if count else "none"
            enrolled += status == "enrolled"
            none += status == "none"
            if not dry_run:
                employee.face_enrollment_status = status
                employee.face_photos_enrolled = count
                employee.face_enrollment_updated_at = datetime.utcnow()
        if not dry_run:
            db.session.commit()
        print(f"{'[dry run] ' if dry_run else ''}checked {len(employees)} employees: "
              f"{enrolled} enrolled, {none} without face data")


if __name__ == "__main__":
    main()
