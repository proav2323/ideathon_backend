from functools import lru_cache
from pathlib import Path
from typing import Optional
import logging
import os

from dotenv import load_dotenv

load_dotenv()
logger = logging.getLogger("cropcycle.config")

APP_DIR = Path(__file__).resolve().parent
BASE_DIR = APP_DIR.parent


def _resolve_database_url() -> str:
    url = os.getenv("DATABASE_URL")
    if not url:
        legacy_url = os.getenv("DATABASe_URL")
        if legacy_url:
            logger.warning("Using legacy env var 'DATABASe_URL'; please rename it to 'DATABASE_URL'.")
            url = legacy_url
    if not url:
        url = f"sqlite:///{BASE_DIR / 'cropcycle.db'}"
    # SQLAlchemy 2.x prefers postgresql:// over postgres://
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql://", 1)
    return url


def _resolve_firebase_credentials() -> Optional[str]:
    env_path = os.getenv("FIREBASE_CREDENTIALS_PATH")
    if env_path:
        path = Path(env_path)
        return str(path if path.is_absolute() else BASE_DIR / path)
    # Backward compatibility with existing local credential filename pattern
    matches = sorted(APP_DIR.glob("ideathon-project-*.json"))
    if matches:
        return str(matches[0])
    return None


def _parse_bool(value: Optional[str], default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_cors_origins(value: Optional[str]) -> list[str]:
    if not value or value.strip() == "*":
        return ["*"]
    return [origin.strip() for origin in value.split(",") if origin.strip()]


class Settings:
    def __init__(self) -> None:
        self.app_name: str = "CropCycle AI - Smart Crop Health API"
        self.app_version: str = "1.1.0"
        self.database_url: str = _resolve_database_url()
        self.firebase_credentials_path: Optional[str] = _resolve_firebase_credentials()
        self.dev_auth_bypass: bool = _parse_bool(os.getenv("DEV_AUTH_BYPASS"), default=False)
        self.gemini_api_key: Optional[str] = os.getenv("GEMINI_API_KEY") or None
        self.gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
        self.upload_dir: str = os.getenv("UPLOAD_DIR", str(BASE_DIR / "uploads"))
        self.cors_origins: list[str] = _parse_cors_origins(os.getenv("CORS_ORIGINS"))
        self.max_upload_mb: int = int(os.getenv("MAX_UPLOAD_MB", "10"))


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
