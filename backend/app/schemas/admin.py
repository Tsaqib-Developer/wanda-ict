"""Strict Pydantic v2 schemas for Admin APIs (`/api/v1/admin/*`, JURU-012)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
import uuid

from pydantic import BaseModel, Field, field_validator


# --- 2.4.1 Intent & Canonical Answer Management ---
class IntentCreateRequest(BaseModel):
    intent_code: str = Field(..., min_length=2, max_length=128, pattern=r"^[A-Za-z0-9_-]{2,128}$")
    display_name: str | None = Field(default=None, max_length=160)
    canonical_answer: str = Field(..., min_length=1, max_length=10000)
    is_active: bool = True

    @field_validator("canonical_answer")
    @classmethod
    def _strip_answer(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("canonical_answer cannot be blank")
        return cleaned

    @field_validator("display_name")
    @classmethod
    def _strip_display_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None


class IntentUpdateRequest(BaseModel):
    display_name: str | None = Field(default=None, max_length=160)
    canonical_answer: str | None = Field(default=None, min_length=1, max_length=10000)
    is_active: bool | None = None

    @field_validator("canonical_answer")
    @classmethod
    def _strip_answer(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("canonical_answer cannot be blank")
        return cleaned

    @field_validator("display_name")
    @classmethod
    def _strip_display_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None


class IntentItem(BaseModel):
    id: str
    intent_code: str
    display_name: str | None = None
    canonical_answer: str
    is_active: bool
    question_count: int = 0
    created_at: datetime
    updated_at: datetime


class PaginatedIntents(BaseModel):
    items: list[IntentItem]
    total: int
    page: int
    page_size: int


# --- 2.4.2 Dataset Question Management & CSV Import/Export ---
class DatasetQuestionCreateRequest(BaseModel):
    intent_id: uuid.UUID
    question_text: str = Field(..., min_length=1, max_length=500)


class DatasetQuestionUpdateRequest(BaseModel):
    intent_id: uuid.UUID | None = None
    question_text: str | None = Field(default=None, min_length=1, max_length=500)


class DatasetQuestionItem(BaseModel):
    id: str
    intent_id: str
    intent_code: str
    question_text: str
    question_normalized: str
    created_at: datetime
    updated_at: datetime


class PaginatedDatasetQuestions(BaseModel):
    items: list[DatasetQuestionItem]
    total: int
    page: int
    page_size: int


class CsvImportResponse(BaseModel):
    intents_created: int
    intents_updated: int
    questions_inserted: int
    questions_skipped_duplicate: int
    errors: list[str]


# --- 2.4.3 Live Chatbot Testing ---
class LiveChatbotTestRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=500)
    top_k: int = Field(default=5, ge=1, le=10)


class TopKCandidate(BaseModel):
    intent_code: str
    confidence: float = Field(..., ge=0.0, le=1.0)


class LiveChatbotTestResponse(BaseModel):
    query_clean: str
    predicted_intent_code: str
    confidence: float = Field(..., ge=0.0, le=1.0)
    threshold: float
    is_in_scope: bool
    returned_answer: str
    top_k: list[TopKCandidate]
    model_version: str
    latency_ms: float = Field(..., ge=0.0)


# --- 2.4.4 UI-Triggered Retraining Jobs ---
class TrainingJobCreateRequest(BaseModel):
    epochs: int = Field(default=4, ge=1, le=10)
    learning_rate: float = Field(default=3e-5, ge=1e-6, le=5e-4)
    seed: int = Field(default=42)


class TrainingJobAcceptedResponse(BaseModel):
    job_id: str
    status: Literal["queued"] = "queued"
    base_model: str
    dataset_row_count: int
    num_intents: int
    created_at: datetime


class TrainingJobItem(BaseModel):
    id: str
    triggered_by: str
    status: Literal["queued", "running", "completed", "failed"]
    base_model: str
    model_version: str | None = None
    dataset_row_count: int | None = None
    num_intents: int | None = None
    dataset_sha256: str | None = None
    hyperparams: dict[str, Any] = Field(default_factory=dict)
    error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime
    evaluation_report_id: str | None = None


class PaginatedTrainingJobs(BaseModel):
    items: list[TrainingJobItem]
    total: int
    page: int
    page_size: int


# --- 2.4.5 Evaluation Reports ---
class EvaluationRunRequest(BaseModel):
    oos_queries: list[str] = Field(default_factory=list, max_length=500)


class EvaluationImportRequest(BaseModel):
    model_version: str = Field(..., min_length=1, max_length=128)
    dataset_version: str = Field(..., min_length=1, max_length=128)
    oos_threshold: float = Field(default=0.65, gt=0.0, lt=1.0)
    accuracy: float = Field(..., ge=0.0, le=1.0)
    macro_f1: float = Field(..., ge=0.0, le=1.0)
    weighted_f1: float | None = Field(default=None, ge=0.0, le=1.0)
    per_class_metrics: dict[str, Any]
    confusion_matrix_summary: dict[str, Any]
    oos_metrics: dict[str, Any] | None = None

    @field_validator("model_version", "dataset_version")
    @classmethod
    def _strip_non_blank(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("field cannot be blank")
        return cleaned


class EvaluationReportItem(BaseModel):
    id: str
    training_job_id: str | None = None
    trigger_source: Literal["ui_retrain", "ui_eval", "offline"]
    model_version: str
    dataset_version: str
    oos_threshold: float
    accuracy: float
    macro_f1: float
    weighted_f1: float | None = None
    per_class_metrics: dict[str, Any]
    confusion_matrix_summary: dict[str, Any]
    oos_metrics: dict[str, Any] | None = None
    evaluated_by: str | None = None
    created_at: datetime


class PaginatedEvaluations(BaseModel):
    items: list[EvaluationReportItem]
    total: int
    page: int
    page_size: int
