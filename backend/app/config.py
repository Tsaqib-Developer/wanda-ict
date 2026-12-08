"""Runtime configuration for the JuruIF Core Backend (`backend/app/`)."""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class BackendSettings(BaseSettings):
    """Settings loaded from environment variables or `backend/.env`."""

    model_config = SettingsConfigDict(
        env_file="backend/.env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = Field(
        default="postgresql://postgres:postgres@localhost:5432/juruif",
        alias="DATABASE_URL",
    )
    jwt_secret: str = Field(default="", alias="JWT_SECRET")
    jwt_expires_seconds: int = Field(default=86400, ge=300, le=604800, alias="JWT_EXPIRES_SECONDS")

    ml_service_url: str = Field(default="http://127.0.0.1:8001", alias="ML_SERVICE_URL")
    internal_ml_api_key: str = Field(default="", alias="INTERNAL_ML_API_KEY")
    ml_timeout_seconds: float = Field(default=10.0, ge=0.5, le=120.0, alias="ML_TIMEOUT_SECONDS")

    cors_origins: str = Field(default="http://localhost:3000", alias="CORS_ORIGINS")
    nim_regex: str = Field(default=r"^[0-9]{8,15}$", alias="NIM_REGEX")
    nim_email_domain: str = Field(default="student.juruif.local", alias="NIM_EMAIL_DOMAIN")
    guest_rate_limit_per_min: int = Field(
        default=30, ge=1, le=1000, alias="GUEST_RATE_LIMIT_PER_MIN"
    )
    auth_rate_limit_per_min: int = Field(
        default=10, ge=1, le=1000, alias="AUTH_RATE_LIMIT_PER_MIN"
    )
    oos_threshold: float = Field(default=0.65, ge=0.01, le=0.99, alias="OOS_THRESHOLD")

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]
