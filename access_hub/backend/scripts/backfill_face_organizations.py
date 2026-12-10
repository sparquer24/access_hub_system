"""
Add organization_id to face vectors stored before enrollment recorded it.

Cameras now search only their own organization's people, so a vector without
organization_id can no longer be matched by any registered camera. This looks up
each person's organization in Postgres and writes it into their vectors' payload
(no re-embedding, photos are not needed). Safe to run repeatedly.

Vectors whose person no longer exists in the database are reported as orphans
(they can never match an org-scoped search); --delete-orphans removes them.

Run inside the backend container:
  docker exec <backend-container> python scripts/backfill_face_organizations.py --dry-run
  docker exec <backend-container> python scripts/backfill_face_organizations.py
"""
import argparse
import os
import sys
from collections import defaultdict

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app
from app.models.employee import Employee
from app.models.visitor import OrganizationVisitor

QDRANT_URL = os.environ.get("QDRANT_URL", "http://qdrant:6333").rstrip("/")
COLLECTIONS = [
    # (collection, payload key, model)
    (os.environ.get("QDRANT_COLLECTION_AMS", "vector-embeddings_AMS-v2"), "employee_id", Employee),
    (os.environ.get("QDRANT_COLLECTION", "vector-embeddings-v2"), "visitor_id", OrganizationVisitor),
]


def _person_filter(key, value):
    return {"must": [{"key": key, "match": {"value": value}}]}


def stored_people(collection, key):
    """person id -> set of organization_ids currently stored on their vectors."""
    people = defaultdict(set)
    offset = None
    while True:
        body = {"limit": 256, "with_payload": True, "with_vector": False}
        if offset is not None:
            body["offset"] = offset
        r = requests.post(f"{QDRANT_URL}/collections/{collection}/points/scroll", json=body, timeout=30)
        r.raise_for_status()
        result = r.json()["result"]
        for point in result["points"]:
            payload = point.get("payload") or {}
            if payload.get(key):
                people[payload[key]].add(payload.get("organization_id"))
        offset = result.get("next_page_offset")
        if offset is None:
            return people


def backfill(collection, key, model, dry_run, delete_orphans):
    people = stored_people(collection, key)
    print(f"\n{collection}: {len(people)} people with vectors")
    updated = ok = 0
    orphans = []
    for person_id, stored_orgs in sorted(people.items()):
        entity = model.query.filter_by(id=person_id).first()
        if entity is None:
            orphans.append(person_id)
            continue
        if stored_orgs == {entity.organization_id}:
            ok += 1
            continue
        print(f"  {'would set' if dry_run else 'set'} organization_id={entity.organization_id} for {key}={person_id}"
              f" (stored: {sorted(o or 'none' for o in stored_orgs)})")
        if not dry_run:
            r = requests.post(
                f"{QDRANT_URL}/collections/{collection}/points/payload?wait=true",
                json={"payload": {"organization_id": entity.organization_id}, "filter": _person_filter(key, person_id)},
                timeout=30,
            )
            r.raise_for_status()
        updated += 1

    print(f"  already correct: {ok}, {'to update' if dry_run else 'updated'}: {updated}, orphans: {len(orphans)}")
    for person_id in orphans:
        action = "deleting" if delete_orphans and not dry_run else "orphan"
        print(f"  {action}: {key}={person_id} (not in database)")
        if delete_orphans and not dry_run:
            r = requests.post(
                f"{QDRANT_URL}/collections/{collection}/points/delete?wait=true",
                json={"filter": _person_filter(key, person_id)},
                timeout=30,
            )
            r.raise_for_status()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="report what would change")
    parser.add_argument("--delete-orphans", action="store_true", help="remove vectors of people not in the database")
    args = parser.parse_args()

    app = create_app()
    with app.app_context():
        for collection, key, model in COLLECTIONS:
            backfill(collection, key, model, args.dry_run, args.delete_orphans)


if __name__ == "__main__":
    main()
