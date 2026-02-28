from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os

DEFAULT_DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DEFAULT_DATABASE_PATH = DEFAULT_DATA_DIR / "temp_mail.db"


@dataclass(frozen=True)
class Settings:
    mail_domain: str
    smtp_host: str
    smtp_port: int
    api_host: str
    api_port: int
    database_path: Path
    retention_days: int
    cleanup_interval_seconds: int


def _require_text(value: str, env_name: str) -> str:
    text = value.strip()
    if not text:
        raise ValueError(f"Environment variable {env_name} must not be empty")
    return text


def _parse_port(value: str, env_name: str) -> int:
    number = int(value)
    if number < 1 or number > 65535:
        raise ValueError(f"Environment variable {env_name} must be in range 1-65535")
    return number


def _parse_positive_int(value: str, env_name: str) -> int:
    number = int(value)
    if number < 1:
        raise ValueError(f"Environment variable {env_name} must be >= 1")
    return number


def load_settings() -> Settings:
    mail_domain = _require_text(os.getenv("TEMP_MAIL_DOMAIN", "temp.local"), "TEMP_MAIL_DOMAIN")
    smtp_host = _require_text(os.getenv("TEMP_MAIL_SMTP_HOST", "0.0.0.0"), "TEMP_MAIL_SMTP_HOST")
    smtp_port = _parse_port(os.getenv("TEMP_MAIL_SMTP_PORT", "2525"), "TEMP_MAIL_SMTP_PORT")
    api_host = _require_text(os.getenv("TEMP_MAIL_API_HOST", "0.0.0.0"), "TEMP_MAIL_API_HOST")
    api_port = _parse_port(os.getenv("TEMP_MAIL_API_PORT", "8001"), "TEMP_MAIL_API_PORT")
    database_env = os.getenv("TEMP_MAIL_DB_PATH")
    database_path = Path(database_env) if database_env else DEFAULT_DATABASE_PATH
    retention_days = _parse_positive_int(os.getenv("TEMP_MAIL_RETENTION_DAYS", "7"), "TEMP_MAIL_RETENTION_DAYS")
    cleanup_interval_seconds = _parse_positive_int(
        os.getenv("TEMP_MAIL_CLEANUP_INTERVAL_SECONDS", "3600"),
        "TEMP_MAIL_CLEANUP_INTERVAL_SECONDS",
    )
    database_path.parent.mkdir(parents=True, exist_ok=True)

    return Settings(
        mail_domain=mail_domain.lower(),
        smtp_host=smtp_host,
        smtp_port=smtp_port,
        api_host=api_host,
        api_port=api_port,
        database_path=database_path,
        retention_days=retention_days,
        cleanup_interval_seconds=cleanup_interval_seconds,
    )
