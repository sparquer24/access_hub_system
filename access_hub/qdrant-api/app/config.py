import os

QDRANT_HOST = os.getenv("QDRANT_HOST", "qdrant")
QDRANT_PORT = int(os.getenv("QDRANT_PORT", 6333))
# Single unified collection with person_type field distinguishing visitor/employee
COLLECTION_NAME = os.getenv("QDRANT_COLLECTION", "vector-embeddings")
VECTOR_SIZE = int(os.getenv("VECTOR_SIZE", 512))
# Minimum cosine similarity for a face to count as a match. ArcFace scores between
# two different people commonly reach 0.2-0.3, so a low value causes false matches.
# Calibrate against your cameras using the best_score logged for every search.
SCORE_THRESHOLD = float(os.getenv("QDRANT_SCORE_THRESHOLD", 0.45))
# Duplicate detection threshold - prevents same face registered as both visitor and employee
DUPLICATE_THRESHOLD = float(os.getenv("DUPLICATE_THRESHOLD", 0.45))
# Points fetched per search, so the best match of a *different* person is found too. A person
# has up to 5 photos x 3 variants (photo, cctv, night) + CAMERA_LEARN_MAX_PER_PERSON camera
# vectors; the limit must stay well above that or a second person is never seen.
SEARCH_LIMIT = int(os.getenv("QDRANT_SEARCH_LIMIT", 64))

# ── Camera vectors: faces the cameras confirmed, kept as extra vectors of that person ──
# A camera face is stored only when it matches the person's enrolled (non-camera) vectors at
# least this well, and every other person at least CAMERA_LEARN_MIN_MARGIN less. Checking
# against enrolled vectors only keeps camera vectors from drifting away from the real person.
# Off by default: turn on per site after checking the [LEARN] logs (the recognizer's
# CAMERA_LEARN_ENABLED must be on too, or nothing is offered).
CAMERA_LEARN_ENABLED = os.getenv("CAMERA_LEARN_ENABLED", "false").lower() == "true"
CAMERA_LEARN_MIN_SCORE = float(os.getenv("CAMERA_LEARN_MIN_SCORE", 0.40))
CAMERA_LEARN_MIN_MARGIN = float(os.getenv("CAMERA_LEARN_MIN_MARGIN", 0.10))
# At most this many per person, camera and lighting (day / night), and per person overall;
# the oldest goes first
CAMERA_LEARN_MAX_PER_CAMERA = int(os.getenv("CAMERA_LEARN_MAX_PER_CAMERA", 3))
CAMERA_LEARN_MAX_PER_PERSON = int(os.getenv("CAMERA_LEARN_MAX_PER_PERSON", 12))
# A new face this similar to a kept one adds nothing: the kept one is refreshed instead
CAMERA_LEARN_REDUNDANT = float(os.getenv("CAMERA_LEARN_REDUNDANT", 0.90))
# Camera vectors not refreshed for this many days are deleted (looks change; mistakes fade)
CAMERA_LEARN_MAX_AGE_DAYS = float(os.getenv("CAMERA_LEARN_MAX_AGE_DAYS", 45))