
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field, field_validator
from typing import Optional
from pathlib import Path
from urllib.parse import quote
import os

from dotenv import dotenv_values


def _project_env_file():
    """
    The project's one .env, next to docker-compose.yml. None inside a container:
    docker compose passes every setting as an environment variable there.
    """
    for folder in Path(__file__).resolve().parents:
        if (folder / "docker-compose.yml").is_file():
            env_file = folder / ".env"
            return str(env_file) if env_file.is_file() else None
    return None


PROJECT_ENV_FILE = _project_env_file()


def _local_db_url() -> str:
    """Run outside Docker: the database container on this machine, from POSTGRES_* in .env."""
    values = {**(dotenv_values(PROJECT_ENV_FILE) if PROJECT_ENV_FILE else {}), **os.environ}
    password = values.get("POSTGRES_PASSWORD")
    if not password:
        return ""
    user = values.get("POSTGRES_USER") or "admin"
    database = values.get("POSTGRES_DB") or "access_hub"
    port = (values.get("POSTGRES_HOST_PORT") or "5433").strip()
    return f"postgresql://{quote(user, safe='')}:{quote(password, safe='')}@localhost:{port}/{database}"


def _build_db_url() -> str:
    """Database URL for database.py, which needs it before the Flask app exists."""
    db_url = os.environ.get('DATABASE_URL')
    if db_url and db_url.strip():
        return db_url

    try:
        from app.config import settings
        return settings.db_url
    except (ImportError, AttributeError):
        pass

    raise RuntimeError("DATABASE_URL is not set (see .env.example)")


class Settings(BaseSettings):
    # Database
    db_url: str = Field(default_factory=_local_db_url, validation_alias="DATABASE_URL", validate_default=True)
    
    # JWT
    jwt_secret_key: str = Field(..., env=["JWT_SECRET_KEY", "jwt_secret_key"])
    jwt_access_token_expires_hours: int = Field(1, env=["JWT_ACCESS_TOKEN_EXPIRES_HOURS"])
    jwt_refresh_token_expires_days: int = Field(30, env=["JWT_REFRESH_TOKEN_EXPIRES_DAYS"])

    # File storage
    upload_folder: str = Field("./uploads", env=["UPLOAD_FOLDER"])
    
    # Model path for YOLO detector
    model_path: Optional[str] = Field(None, env=["MODEL_PATH"])
    
    # Environment
    environment: str = Field("dev", env=["ENVIRONMENT", "environment"])

    # Other secrets
    secret_key: str = Field(..., env=["SECRET_KEY", "secret_key"])

    # Optional
    redis_url: Optional[str] = Field(None, env=["REDIS_URL"])
    cors_origin: Optional[str] = Field("*", env=["CORS_ORIGIN"])
    csrf_cookie_name: Optional[str] = Field("csrf_token", env=["CSRF_COOKIE_NAME"])
    session_cookie_name: Optional[str] = Field("vms_session", env=["SESSION_COOKIE_NAME"])
    session_cookie_samesite: Optional[str] = Field("Lax", env=["SESSION_COOKIE_SAMESITE"])
    session_cookie_secure: Optional[bool] = Field(False, env=["SESSION_COOKIE_SECURE"])
    
    # Swagger
    swagger_host: Optional[str] = Field("localhost:5001", env=["SWAGGER_HOST"])

    # Event payment gateway (optional .env fallback for Razorpay)
    razorpay_key_id: Optional[str] = Field(None, env=["RAZORPAY_KEY_ID"])
    razorpay_key_secret: Optional[str] = Field(None, env=["RAZORPAY_KEY_SECRET"])
    razorpay_webhook_secret: Optional[str] = Field(None, env=["RAZORPAY_WEBHOOK_SECRET"])


    @field_validator("db_url")
    @classmethod
    def validate_db_url(cls, value):
        if not (value or "").strip():
            raise ValueError("DATABASE_URL is not set (or POSTGRES_PASSWORD in the project .env)")
        return value

    @field_validator("environment")
    @classmethod
    def validate_env(cls, value):
        if value not in ("dev", "stage", "prod"):
            raise ValueError("ENVIRONMENT must be one of: dev, stage, prod")
        return value

    @field_validator("secret_key")
    @classmethod
    def check_secret_key(cls, value, info):
        # Only enforce strict validation in production
        environment = info.data.get("environment", "dev")
        if environment == "prod":
            if not value or value.startswith("dev-") or value == "change-this-to-a-random-secret-key-in-production":
                raise ValueError("secret_key must be set to a secure value in production!")
        elif not value:
            raise ValueError("secret_key cannot be empty!")
        return value

    @field_validator("jwt_secret_key")
    @classmethod
    def check_jwt_secret_key(cls, value, info):
        # Only enforce strict validation in production
        environment = info.data.get("environment", "dev")
        if environment == "prod":
            if not value or value.startswith("dev-") or value == "change-this-to-a-random-secret-key-in-production":
                raise ValueError("jwt_secret_key must be set to a secure value in production!")
        elif not value:
            raise ValueError("jwt_secret_key cannot be empty!")
        return value

    model_config = SettingsConfigDict(
        env_file=PROJECT_ENV_FILE,
        env_file_encoding="utf-8",
        extra="allow",  # Allow extra fields in .env file that aren't defined in the model
        case_sensitive=False  # Make environment variable names case-insensitive
    )

settings = Settings()


# Flask Config class (for app.config.from_object)
class Config:
    """Flask application configuration from Pydantic settings"""
    
    # Database
    SQLALCHEMY_DATABASE_URI = settings.db_url
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    # pool_pre_ping: a connection dropped by a Postgres restart is replaced instead of
    # failing the next request. search_path is a Postgres-only connect option.
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
        **({"connect_args": {"options": "-csearch_path=public"},
            # gunicorn runs 64 request threads (gunicorn.conf.py). SQLAlchemy's default pool is 5 + 10,
            # so a burst of camera events queued for a connection and then failed after the timeout.
            # Postgres allows 100 connections; keep this plus celery below that.
            "pool_size": int(os.getenv("DB_POOL_SIZE", 20)),
            "max_overflow": int(os.getenv("DB_MAX_OVERFLOW", 20)),
            "pool_timeout": int(os.getenv("DB_POOL_TIMEOUT", 30)),
            "pool_recycle": int(os.getenv("DB_POOL_RECYCLE", 1800))}
           if settings.db_url.startswith("postgres") else {}),
    }
    
    # JWT
    JWT_SECRET_KEY = settings.jwt_secret_key
    JWT_ACCESS_TOKEN_EXPIRES = settings.jwt_access_token_expires_hours * 3600  # Convert to seconds
    JWT_REFRESH_TOKEN_EXPIRES = settings.jwt_refresh_token_expires_days * 86400  # Convert to seconds
    
    # Session and security
    SECRET_KEY = settings.secret_key
    SESSION_COOKIE_NAME = settings.session_cookie_name
    SESSION_COOKIE_SAMESITE = settings.session_cookie_samesite
    SESSION_COOKIE_SECURE = settings.session_cookie_secure
    
    # CORS
    CORS_ORIGIN = settings.cors_origin
    ENVIRONMENT = settings.environment
    
    # CSRF
    CSRF_COOKIE_NAME = settings.csrf_cookie_name
    
    # Upload
    UPLOAD_FOLDER = settings.upload_folder
    
    # YOLO detector model; defaults to the one shipped in app/detector
    MODEL_PATH = settings.model_path or os.environ.get("MODEL_PATH") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "detector", "face_detector.pt")
    # Redis (optional)
    REDIS_URL = settings.redis_url

    # Swagger
    SWAGGER_HOST = settings.swagger_host
    
    # Cache configuration
    CACHE_TYPE = "redis" if settings.redis_url else "SimpleCache"
    CACHE_REDIS_URL = settings.redis_url
    CACHE_DEFAULT_TIMEOUT = 300
