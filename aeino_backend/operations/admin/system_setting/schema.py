"""Pydantic schemas for system settings."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class SettingOut(BaseModel):
    id: int
    key: str
    value: Any
    label_fa: str
    description_fa: str | None = None
    value_type: str
    is_super_admin_only: bool
    is_locked: bool
    updated_at: datetime
    model_config = ConfigDict(from_attributes=True)


class SettingUpdate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    value: Any


class SettingCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    key: str = Field(..., min_length=2, max_length=120, pattern=r"^[a-z][a-z0-9_.]*$")
    value: Any
    label_fa: str = Field(..., min_length=1, max_length=200)
    description_fa: str | None = None
    value_type: str = Field(..., pattern=r"^(string|int|float|bool|json)$")
    is_super_admin_only: bool = True
