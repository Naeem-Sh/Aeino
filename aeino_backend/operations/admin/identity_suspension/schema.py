"""Pydantic schemas for identity suspensions."""

from datetime import datetime

from pydantic import BaseModel, Field


class CeremonySuspendIn(BaseModel):
    """The three checkboxes on the ceremony table's «تعلیق» dialog.

    All three default to ``True`` — the same defaults the dialog opens with.
    A suspension that only froze the phone would be undone by the host buying a
    new SIM, and one that only froze the host's national ID would leave the
    fabricated principal characters free to reappear under a different host. The
    operator can still narrow it, but narrowing has to be a deliberate act.
    """

    suspend_host_national_id: bool = True
    suspend_beneficiary_national_ids: bool = True
    suspend_host_phone: bool = True
    reason: str = Field(min_length=3, max_length=2000)


class SuspensionItem(BaseModel):
    id: int
    subject_type: str
    subject_value: str
    origin: str
    reason: str
    user_id: int | None = None
    froze_account: bool = False
    lifted_at: datetime | None = None
    lift_reason: str | None = None
    created_at: datetime


class CeremonySuspensionStateOut(BaseModel):
    ceremony_id: int
    items: list[SuspensionItem]
    # What is blocked right now, so the dialog can pre-disable the boxes that
    # would be no-ops.
    host_national_id_suspended: bool
    beneficiary_national_ids_suspended: bool
    host_phone_suspended: bool


class SuspensionAppliedOut(BaseModel):
    ceremony_id: int
    created: list[SuspensionItem]
    # Selections that were already blocked, or that the ceremony has no value
    # for (e.g. a type whose principal characters carry no national id).
    skipped: list[str]
    host_account_suspended: bool
    reports_resolved: int


class LiftSuspensionIn(BaseModel):
    reason: str | None = Field(None, max_length=2000)
