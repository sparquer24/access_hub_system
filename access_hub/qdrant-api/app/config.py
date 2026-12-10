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