"""Student chat & history request/response schemas (`/api/v1/chat/*`)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
import uuid

from pydantic import BaseModel, Field, field_validator


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=500)
    session_id: uuid.UUID | None = None

    @field_validator("message")
    @classmethod
    def _strip_non_empty(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Pesan tidak boleh kosong.")
        return stripped


class ChatResponse(BaseModel):
    session_id: str | None
    user_message_id: str | None
    assistant_message_id: str | None
    answer: str
    predicted_intent_code: str
    confidence: float = Field(..., ge=0.0, le=1.0)
    threshold: float
    is_in_scope: bool
    model_version: str
    created_at: datetime
    recommended_questions: list[str] = Field(default_factory=list)


class ChatSessionSummary(BaseModel):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime


class PaginatedChatSessions(BaseModel):
    items: list[ChatSessionSummary]
    total: int
    page: int
    page_size: int


class ChatMessageItem(BaseModel):
    id: str
    sender: Literal["user", "assistant"]
    content: str
    predicted_intent_code: str | None = None
    confidence: float | None = None
    is_in_scope: bool | None = None
    created_at: datetime


class ChatSessionDetail(BaseModel):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime
    messages: list[ChatMessageItem]
