from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(PROJECT_ROOT / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "BizMind AI"
    APP_ENV: str = "development"  # development | production
    DEBUG: bool = True

    SECRET_KEY: str = "bizmind-dev-secret-key-change-in-production-min-32-chars"
    ENCRYPTION_KEY: str = ""
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7  # 7 days

    # Database: PostgreSQL in production, SQLite fallback in local dev if unset
    DATABASE_URL: str = f"sqlite:///{(BACKEND_DIR / 'bizmind_dev.db').as_posix()}"

    # AI Provider API Keys (never exposed to frontend)
    GEMINI_API_KEY: str = ""
    OPENAI_API_KEY: str = ""
    GROQ_API_KEY: str = ""
    DEFAULT_AI_PROVIDER: str = "gemini"

    # Optional Supabase publishable key (for PostgreSQL, set DATABASE_URL)
    SUPABASE_PUBLISHABLE_KEY: str = ""

    # Storage for immutable raw uploads and processed copies
    STORAGE_DIR: str = str(BACKEND_DIR / "storage")
    MAX_UPLOAD_MB: int = 50

    # CORS
    CORS_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000"

    # Rate limiting
    RATE_LIMIT_DEFAULT: str = "120/minute"
    RATE_LIMIT_AI: str = "30/minute"

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def is_production(self) -> bool:
        return self.APP_ENV.lower() == "production"

    @property
    def storage_path(self) -> Path:
        p = Path(self.STORAGE_DIR)
        p.mkdir(parents=True, exist_ok=True)
        (p / "raw").mkdir(parents=True, exist_ok=True)
        (p / "processed").mkdir(parents=True, exist_ok=True)
        (p / "reports").mkdir(parents=True, exist_ok=True)
        return p


@lru_cache
def get_settings() -> Settings:
    return Settings()


# Ensure storage dirs exist at import
os.makedirs(get_settings().storage_path, exist_ok=True)
