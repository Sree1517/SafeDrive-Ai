"""Application configuration using pydantic-settings."""

from pathlib import Path
from pydantic_settings import BaseSettings
from pydantic import AliasChoices, Field, field_validator
from typing import Optional

_PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """Application settings loaded from environment variables / .env file."""

    # General
    APP_NAME: str = "SafeDrive AI - Driver Monitoring System"
    DEBUG: bool = False

    # Webcam
    WEBCAM_INDEX: int = 0

    # Serial / Arduino
    SERIAL_PORT: Optional[str] = None
    SERIAL_BAUD: int = 9600

    # SMTP / Email (supports both SMTP_USER/SMTP_USERNAME and SMTP_FROM/SENDER_EMAIL)
    SMTP_HOST: Optional[str] = None
    SMTP_PORT: int = 587
    SMTP_USER: Optional[str] = Field(default=None, validation_alias=AliasChoices("SMTP_USER", "SMTP_USERNAME"))
    SMTP_PASSWORD: Optional[str] = None
    SMTP_FROM: Optional[str] = Field(default=None, validation_alias=AliasChoices("SMTP_FROM", "SENDER_EMAIL"))

    # ML Model
    MODEL_PATH: str = str(_PROJECT_ROOT / "models" / "drowsiness_model.joblib")

    @field_validator("MODEL_PATH", mode="after")
    @classmethod
    def _resolve_model_path(cls, value: str) -> str:
        p = Path(value)
        if not p.is_absolute() and not p.exists():
            candidate = _PROJECT_ROOT / p
            if candidate.exists():
                return str(candidate)
        return value

    # Database
    DATABASE_URL: str = "sqlite:///./driver_monitoring.db"

    # Feature-extraction reference thresholds (used for blink counting, NOT classification)
    EAR_THRESHOLD: float = 0.25
    MAR_THRESHOLD: float = 0.6
    PERCLOS_THRESHOLD: float = 0.4

    # Temporal / state-machine
    TEMPORAL_WINDOW_SIZE: int = 30
    TEMPORAL_WINDOW_SECONDS: float = 12.0
    MIN_WARMUP_OBSERVATIONS: int = 10
    ATTENTION_THRESHOLD: float = 0.4
    SEVERE_THRESHOLD: float = 0.6

    # Monitoring & Logging
    MONITORING_FPS: int = 10
    LOG_INTERVAL_SECONDS: float = 2.0

    model_config = {
        "env_file": (str(_PROJECT_ROOT / ".env"), str(_PROJECT_ROOT / "backend" / ".env")),
        "env_file_encoding": "utf-8",
        "case_sensitive": True,
    }


settings = Settings()
