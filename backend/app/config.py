import os
from functools import lru_cache
from typing import List
from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict

load_dotenv()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    APP_NAME: str = "FaceTrack — ACE Engineering College"
    COLLEGE_NAME: str = "ACE Engineering College"
    ENVIRONMENT: str = "development"

    JWT_SECRET_KEY: str = os.getenv("JWT_SECRET_KEY", "facetrack-dev-secret-change-in-production-9f4a2e")
    JWT_EXPIRE_HOURS: int = 24
    ALLOWED_ORIGINS: str = (
        "http://localhost:5173,http://127.0.0.1:5173,"
        "http://localhost:8000,http://127.0.0.1:8000,"
        "http://localhost:3000,http://127.0.0.1:3000"
    )

    # Supports postgresql+asyncpg://... or sqlite+aiosqlite:///./facetrack.db
    DATABASE_URL: str = "sqlite+aiosqlite:///./facetrack.db"

    DEFAULT_CONFIDENCE_THRESHOLD: float = 0.55
    DEFAULT_LIVENESS_MIN_SCORE: float = 0.50
    DEFAULT_LATE_CUTOFF_TIME: str = "09:15"
    DEFAULT_ATTENDANCE_THRESHOLD: int = 75

    # Priority 1: Self-Hosted WhatsApp Bridge
    WA_BRIDGE_URL: str = "http://127.0.0.1:3001"
    WA_BRIDGE_SECRET: str = ""

    # Priority 2: SMS Fallback (Twilio)
    TWILIO_ACCOUNT_SID: str = ""
    TWILIO_AUTH_TOKEN: str = ""
    TWILIO_SMS_FROM: str = ""
    TWILIO_WHATSAPP_FROM: str = "whatsapp:+14155238886"

    # Priority 3: Email Fallback (SMTP / SendGrid)
    SMTP_HOST: str = "smtp.gmail.com"
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM_EMAIL: str = ""
    SENDGRID_API_KEY: str = ""

    # APScheduler jobs
    AUTO_NOTIFY_ENABLED: bool = True
    AUTO_NOTIFY_TIME: str = "17:00"
    AUTO_BACKUP_ENABLED: bool = True
    AUTO_BACKUP_TIME: str = "23:00"
    AUTO_REPORT_ENABLED: bool = True

    RATE_LIMIT_REQUESTS: int = 120
    RATE_LIMIT_WINDOW_SEC: int = 60

    @property
    def cors_origins(self) -> List[str]:
        origins = [o.strip() for o in self.ALLOWED_ORIGINS.split(",") if o.strip()]
        # Never allow wildcard '*' in production CORS
        return [o for o in origins if o != "*"] or ["http://localhost:5173"]

    @property
    def is_postgres(self) -> bool:
        return self.DATABASE_URL.startswith("postgresql")


@lru_cache
def get_settings() -> Settings:
    return Settings()
