import os
import secrets

SECRET_KEY = os.getenv("SECRET_KEY") or secrets.token_hex(32)
SQLALCHEMY_DB_URL = os.environ["POSTGRES_DB_URL"]
SQLALCHEMY_TRACK_MODIFICATIONS = False
REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")
QDRANT_API_URL=os.getenv("QDRANT_API_URL", "http://qdrant_api:8000/embedding")

MODEL_NAME = os.getenv('MODEL_NAME', 'face_detector.pt')
MODEL_PATH = os.path.join("app/detector", MODEL_NAME)