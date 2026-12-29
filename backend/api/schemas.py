"""Pydantic request and response schemas for Spend It Right API."""

from __future__ import annotations

from typing import Any
from pydantic import BaseModel, Field


class CampaignCreateRequest(BaseModel):
    request_text: str = Field(..., min_length=3, max_length=2000)
    strategy: str | None = Field(default=None)


class MessageRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=2000)


class OverrideRequest(BaseModel):
    creator_code: str = Field(..., pattern=r"^C\d{4}$")
    action: str = Field(..., pattern=r"^(include|exclude)$")


class ErrorResponse(BaseModel):
    code: str
    message: str
