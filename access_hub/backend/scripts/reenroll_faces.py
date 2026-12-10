"""
Re-enroll stored face photos into the aligned-face ("-v2") Qdrant collections.

Embeddings made before face alignment are not comparable with the new ones, so
after deploying the alignment change every employee/visitor photo must be
re-embedded. Photos are read from the `images` table: up to 5 recent face photos per
person (primary first), each stored as its own vector.

Run inside the backend container (it needs the models and FASTAPI_EMBEDDING_URL*):
  docker exec -it <backend-container> python scripts/reenroll_faces.py
  docker exec -it <backend-container> python scripts/reenroll_faces.py --only employees
  docker exec -it <backend-container> python scripts/reenroll_faces.py --only visitors --visitor-days 30
  docker exec -it <backend-container> python scripts/reenroll_faces.py --dry-run
"""
import argparse
import os
import sys
from datetime import datetime, timedelta

# Add the parent directory to sys.path so the 'app' module can be found
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app
from app.models.employee import Employee
from app.models.image import Image
from app.models.visitor import OrganizationVisitor
from app.utils.face_enrollment_background import process_face_enrollment_background
from app.utils.face_index import stored_face_photos
from app.utils.generate_faceenrollment_background_vms import process_face_enrollment_background_vms


def entities_with_photos(entity_type, since=None):
    """Ids of entities that have at least one active primary image."""
    q = Image.query.with_entities(Image.entity_id).filter(
        Image.entity_type == entity_type,
        Image.primary.is_(True),
        Image.is_active.is_(True),
        Image.deleted.is_(False),
    )
    if since is not None:
        q = q.filter(Image.created_at >= since)
    return sorted({row.entity_id for row in q.distinct().all()})


def run(label, entity_type, entity_ids, enroll, dry_run, model):
    print(f"\n{label}: {len(entity_ids)} people to re-enroll")
    failed = []
    for n, entity_id in enumerate(entity_ids, 1):
        photos = stored_face_photos(entity_type, entity_id)
        if dry_run:
            print(f"  [{n}/{len(entity_ids)}] would re-enroll {entity_id} from {len(photos)} photo(s)")
            continue
        entity = model.query.filter_by(id=entity_id).first()
        ok = bool(photos) and enroll(entity_id=entity_id, images_b64=photos,
                                     organization_id=entity.organization_id if entity else None)
        print(f"  [{n}/{len(entity_ids)}] {entity_id} ({len(photos)} photo(s)): {'ok' if ok else 'FAILED'}")
        if not ok:
            failed.append(entity_id)
    if failed:
        print(f"{label}: {len(failed)} failed (no usable face in the stored photo; capture a new one):")
        for entity_id in failed:
            print(f"  - {entity_id}")
    return failed


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--only", choices=["all", "employees", "visitors"], default="all")
    parser.add_argument("--visitor-days", type=int, default=None,
                        help="only visitors whose photo was taken in the last N days")
    parser.add_argument("--dry-run", action="store_true", help="list what would be re-enrolled")
    args = parser.parse_args()

    app = create_app()
    with app.app_context():
        failed = []

        if args.only in ("all", "employees"):
            active_ids = {
                e.id for e in Employee.query.filter(
                    Employee.is_active.is_(True), Employee.deleted_at.is_(None)
                ).all()
            }
            ids = [i for i in entities_with_photos("employee") if i in active_ids]
            failed += run("Employees (AMS)", "employee", ids, process_face_enrollment_background, args.dry_run, Employee)

        if args.only in ("all", "visitors"):
            since = datetime.utcnow() - timedelta(days=args.visitor_days) if args.visitor_days else None
            ids = entities_with_photos("visitor", since)
            failed += run("Visitors (VMS)", "visitor", ids, process_face_enrollment_background_vms, args.dry_run,
                          OrganizationVisitor)

    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
