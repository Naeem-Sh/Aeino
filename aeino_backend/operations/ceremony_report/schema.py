"""Pydantic schemas for guest-submitted ceremony reports."""

from datetime import datetime

from pydantic import BaseModel, Field

from operations.ceremony.constants import SHORT_CODE_ALPHABET

# The short code the guest types. Mirrors `ceremonyCodeSchema` on the frontend
# and `_generate_short_code` on the backend: 6 chars at mint time, 8 on a
# collision retry, from an alphabet with no O/I/L/0/1.
_SHORT_CODE_PATTERN = f"^[{SHORT_CODE_ALPHABET}]{{6,8}}$"

# ─── inbound ──────────────────────────────────────────────────────────────────


class ReportOtpRequestIn(BaseModel):
    """Ask for the OTP that will authorise one report submission.

    ``phone`` is ignored for authenticated callers — the server uses the
    session's own number so a logged-in user cannot route the code elsewhere.
    """

    phone: str = Field(min_length=10, max_length=20)


class ReportOtpRequestOut(BaseModel):
    expires_in: int
    # Echoed back normalized so the client shows the number the code went to
    # rather than the shape the user typed.
    phone: str


class CreateReportIn(BaseModel):
    ceremony_code: str = Field(pattern=_SHORT_CODE_PATTERN)
    description: str = Field(min_length=10, max_length=2000)
    phone: str = Field(min_length=10, max_length=20)
    otp_code: str = Field(min_length=4, max_length=10)


class CreateReportOut(BaseModel):
    report_id: int
    # i18n key, not a sentence — the copy lives in the locale files.
    message: str = "support.report.success"


# ─── admin ────────────────────────────────────────────────────────────────────


class CeremonyReportItem(BaseModel):
    id: int
    ceremony_id: int
    ceremony_short_code: str
    reporter_phone: str
    reporter_user_id: int | None = None
    reporter_name: str | None = None
    description: str
    status: str
    admin_note: str | None = None
    reviewed_at: datetime | None = None
    created_at: datetime


class CeremonyReportListOut(BaseModel):
    items: list[CeremonyReportItem]
    total: int
    open_count: int


class OpenReportCountOut(BaseModel):
    open_count: int


class ReviewReportIn(BaseModel):
    status: str = Field(pattern="^(reviewing|resolved|rejected)$")
    note: str | None = Field(None, max_length=2000)
