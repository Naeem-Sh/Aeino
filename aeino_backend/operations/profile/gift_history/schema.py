"""Pydantic schemas for the gift-history-consent endpoints (ADR 0021)."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class StatusOut(BaseModel):
    """Snapshot of the consent state for the welcome modal + profile card."""

    state: Literal["not_asked", "show_all", "blur_pre_reg", "revealed"]
    decided_at: datetime | None = None
    revealed_at: datetime | None = None
    pre_registration_count: int

    model_config = ConfigDict(extra="ignore")


class RedactedCountOut(BaseModel):
    count: int


class DecideIn(BaseModel):
    choice: Literal["show_all", "blur_pre_reg"]

    model_config = ConfigDict(extra="ignore")


class RevealIn(BaseModel):
    confirmation_phrase: str = Field(..., min_length=1, max_length=200)

    model_config = ConfigDict(extra="ignore")
