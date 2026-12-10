import os

QDRANT_HOST = os.getenv("QDRANT_HOST", "qdrant-api-container")
QDRANT_PORT = int(os.getenv("QDRANT_PORT", 8000))
# Single unified collection for both visitors and employees
COLLECTION_NAME = os.getenv("QDRANT_COLLECTION", "vector-embeddings")
VECTOR_SIZE = int(os.getenv("VECTOR_SIZE", 512))
