"""Strict Pydantic v2 schemas for `/internal/v1/*` (docs/API_SPECIFICATION.md Section 3)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: Any | None = None


class ErrorEnvelope(BaseModel):
    error: ErrorDetail


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    model_loaded: bool
    active_model_version: str | None
    base_model: str
    num_labels: int
    oos_threshold: float
    device: str
    is_training: bool


class PredictRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=500)
    top_k: int = Field(default=3, ge=1, le=10)


class TopKCandidate(BaseModel):
    intent_code: str
    confidence: float = Field(..., ge=0.0, le=1.0)


class PredictResponse(BaseModel):
    text_clean: str
    predicted_intent_code: str
    confidence: float = Field(..., ge=0.0, le=1.0)
    threshold: float
    is_in_scope: bool
    top_k: list[TopKCandidate]
    model_version: str
    latency_ms: float = Field(..., ge=0.0)


class DatasetRecordInput(BaseModel):
    intent_code: str = Field(..., min_length=2, max_length=128, pattern=r"^[A-Za-z0-9_-]{2,128}$")
    question: str = Field(..., min_length=1, max_length=500)


class TrainRequest(BaseModel):
    job_id: str = Field(..., min_length=1, max_length=128)
    dataset_records: list[DatasetRecordInput] = Field(..., min_length=1)
    dataset_sha256: str = Field(..., min_length=1, max_length=128)
    epochs: int = Field(default=8, ge=1, le=20)
    learning_rate: float = Field(default=3e-5, ge=1e-6, le=5e-4)
    seed: int = Field(default=42)


class TrainAcceptedResponse(BaseModel):
    job_id: str
    status: Literal["queued"] = "queued"


class EvaluationMetrics(BaseModel):
    oos_threshold: float
    accuracy: float = Field(..., ge=0.0, le=1.0)
    macro_f1: float = Field(..., ge=0.0, le=1.0)
    weighted_f1: float = Field(..., ge=0.0, le=1.0)
    per_class_metrics: dict[str, Any]
    confusion_matrix_summary: dict[str, Any]
    oos_metrics: dict[str, Any] | None = None


class JobStatusResponse(BaseModel):
    job_id: str
    status: Literal["queued", "running", "completed", "failed"]
    model_version: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    error_message: str | None = None
    evaluation: EvaluationMetrics | None = None


class EvaluateRequest(BaseModel):
    dataset_records: list[DatasetRecordInput] = Field(..., min_length=1)
    oos_queries: list[str] = Field(default_factory=list)


class EvaluateResponse(EvaluationMetrics):
    model_version: str
