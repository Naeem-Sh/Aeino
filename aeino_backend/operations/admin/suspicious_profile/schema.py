"""Pydantic schemas for the suspicious-profile admin endpoints."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class SuspiciousProfileItem(BaseModel):
    model_config = ConfigDict(extra="ignore", from_attributes=True)

    id: int
    user_id: int
    phone: str
    full_name: str | None
    # True while the User row itself carries a suspension — not necessarily one
    # this flag caused (an admin may have suspended them for another reason).
    user_suspended_at: datetime | None

    ceremony_id: int
    ceremony_display_name: str | None
    ceremony_short_code: str | None

    payment_count: int
    total_paid_rial: int
    # The rule's cut-offs, snapshotted when the flag was raised. null unless the
    # caller is super_admin — a reviewer must not learn what count to stay under.
    report_threshold: int | None = None
    suspend_threshold: int | None = None

    first_detected_at: datetime
    last_detected_at: datetime
    # Set only when THIS flag triggered the automatic suspension.
    auto_suspended_at: datetime | None

    status: Literal["open", "dismissed", "confirmed"]
    reviewed_at: datetime | None
    review_note: str | None


class SuspiciousProfileListOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    items: list[SuspiciousProfileItem]
    total: int
    page: int
    page_size: int
    open_count: int


class SuspiciousProfileReviewIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    # "dismissed" = legitimate, "confirmed" = abuse.
    status: Literal["dismissed", "confirmed"]
    note: str | None = Field(default=None, max_length=1000)
    # Only meaningful with status="confirmed": suspend a profile the automatic
    # rule reported but did not suspend (count below the suspend threshold).
    suspend_user: bool = False
