"""Authentication request and response schemas (`/api/v1/auth/*`)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class UserProfile(BaseModel):
    id: str
    role: Literal["student", "admin"]
    nim: str | None = None
    full_name: str | None = None


class RegisterRequest(BaseModel):
    # Explicitly ignore any client-supplied `role` field (anti-escalation, SECURITY_DESIGN 2.1)
    model_config = ConfigDict(extra="ignore")

    nim: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=8, max_length=128)
    full_name: str | None = Field(default=None, max_length=120)


class LoginRequest(BaseModel):
    identifier: str = Field(..., min_length=1, max_length=254)
    password: str = Field(..., min_length=1, max_length=128)


class AuthResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"
    user: UserProfile
