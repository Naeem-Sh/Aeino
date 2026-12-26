"""Pydantic schemas for the site_content module."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class SiteContentItem(BaseModel):
    """One editable content entry, as the admin Content Studio sees it."""

    model_config = ConfigDict(from_attributes=True)

    key: str
    page: str
    section: str
    context: str
    is_shared: bool
    label_fa: str
    value_fa: str
    sort_order: int
    updated_at: datetime


class SiteContentListOut(BaseModel):
    """Full content set for the admin, plus the page order for the nav."""

    items: list[SiteContentItem]
    pages: list[str]


class SiteContentUpdate(BaseModel):
    """Admin edit of a single content value (only the copy is mutable)."""

    key: str = Field(..., min_length=1, max_length=160)
    value_fa: str = Field(..., min_length=1, max_length=4000)


class SiteContentPublicOut(BaseModel):
    """Public payload — a flat key→value map the frontend merges over its
    compile-time fallback registry. No metadata: guests only need the copy."""

    values: dict[str, str]
