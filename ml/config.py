"""Configuration settings for the JuruIF Decoupled ML Microservice (`ml/`)."""

from __future__ import annotations

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class MLSettings(BaseSettings):
    """Runtime settings loaded from environment variables or `ml/.env`."""

    model_config = SettingsConfigDict(
        env_file="ml/.env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    internal_ml_api_key: str = Field(default="", alias="INTERNAL_ML_API_KEY")
    model_storage_dir: Path = Field(default=Path("ml/artifacts"), alias="MODEL_STORAGE_DIR")
    base_model_name: str = Field(
        default="indobenchmark/indobert-base-p1",
        alias="BASE_MODEL_NAME",
    )
    oos_threshold: float = Field(default=0.65, ge=0.01, le=0.99, alias="OOS_THRESHOLD")
    max_seq_length: int = Field(default=128, ge=16, le=512, alias="MAX_SEQ_LENGTH")
    train_batch_size: int = Field(default=8, ge=1, le=64, alias="TRAIN_BATCH_SIZE")
    grad_accum_steps: int = Field(default=4, ge=1, le=32, alias="GRAD_ACCUM_STEPS")
    use_fp16: bool = Field(default=True, alias="USE_FP16")
    max_backups: int = Field(default=1, ge=0, le=5, alias="MAX_BACKUPS")
