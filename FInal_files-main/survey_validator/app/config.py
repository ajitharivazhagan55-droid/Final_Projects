import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent


def _resolve_database_uri(database_url: str | None) -> str:
    if not database_url:
        return f"sqlite:///{(BASE_DIR / 'survey_validator.db').as_posix()}"
    prefix = "sqlite:///"
    if not database_url.startswith(prefix):
        return database_url

    database_path, separator, query = database_url[len(prefix):].partition("?")
    if (
        database_path == ":memory:"
        or database_path.startswith("file:")
        or Path(database_path).is_absolute()
    ):
        return database_url
    resolved_path = (BASE_DIR / database_path).resolve().as_posix()
    suffix = f"?{query}" if separator else ""
    return f"{prefix}{resolved_path}{suffix}"


class Config:
    SECRET_KEY: str = os.getenv("SECRET_KEY", "dev-secret-key")
    SQLALCHEMY_DATABASE_URI: str = _resolve_database_uri(os.getenv("DATABASE_URL"))
    SQLALCHEMY_TRACK_MODIFICATIONS: bool = False
    WTF_CSRF_ENABLED: bool = False
    PERMANENT_SESSION_LIFETIME = timedelta(hours=8)
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"

    AI_PROVIDER: str = os.getenv("AI_PROVIDER", "deterministic")
    OLLAMA_BASE_URL: str = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
    OLLAMA_MODEL: str = os.getenv("OLLAMA_MODEL", "mistral:7b")
    OLLAMA_REASONING_MODEL: str = os.getenv("OLLAMA_REASONING_MODEL", "deepseek-r1:latest")
    AI_TIMEOUT_SECONDS: int = int(os.getenv("AI_TIMEOUT_SECONDS", "60"))

    UPLOAD_FOLDER: Path = BASE_DIR / os.getenv("UPLOAD_FOLDER", "uploads")
    MAX_CONTENT_LENGTH: int = int(os.getenv("MAX_UPLOAD_MB", "20")) * 1024 * 1024
    ALLOWED_EXTENSIONS: set = set(os.getenv("ALLOWED_EXTENSIONS", "pdf,docx,xlsx").split(","))

    RATING_ENGINE_MODE: str = os.getenv("RATING_ENGINE_MODE", "SIMULATED_RATING_ENGINE")
    SURVEY_PREMIUM_MOVEMENT_THRESHOLD: float = float(
        os.getenv("SURVEY_PREMIUM_MOVEMENT_THRESHOLD", "0.15")
    )
    SYNTHETIC_MIN_VEHICLE_YEAR: int = int(os.getenv("SYNTHETIC_MIN_VEHICLE_YEAR", "1980"))
    SYNTHETIC_MAX_VEHICLE_YEAR: int = int(os.getenv("SYNTHETIC_MAX_VEHICLE_YEAR", "2030"))


class TestConfig(Config):
    TESTING: bool = True
    SQLALCHEMY_DATABASE_URI: str = "sqlite:///:memory:"
    AI_PROVIDER: str = "deterministic"
    WTF_CSRF_ENABLED: bool = False
