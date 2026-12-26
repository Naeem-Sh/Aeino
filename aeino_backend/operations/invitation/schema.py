"""Pydantic schemas for the invitation module."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .constants import NAME_MAX_LEN, PHONE_MAX_LEN

RecipientSource = Literal["manual", "excel", "contacts"]
# Must list every value `constants.STATUS_*` can write to the column, `skipped`
# included. It is a *response* Literal: a row Pydantic cannot name does not
# render as an unknown string, it raises ResponseValidationError and takes the
# whole guest list down with a 500. `skipped` was missing, which meant the first
# order to run out of credit (crud_skip_remaining) broke the list page for that
# ceremony outright — invisible until a host under-bought.
RecipientStatus = Literal["pending", "queued", "sent", "failed", "skipped"]
RejectReason = Literal[
    "invalid_phone",
    "invalid_name",
    "duplicate_in_batch",
    "already_added",
    "limit_reached",
]


class RecipientIn(BaseModel):
    """One guest as the client submitted it — unvalidated phone shape.

    The phone arrives in whatever form the source produced (a typed ``0912…``,
    a spreadsheet cell, a ``tel`` value from the device contact picker), so the
    field is deliberately wide here; ``normalize_phone`` + the E.164 check in
    the service decide whether it is usable, and a bad row comes back in
    ``rejected`` rather than failing the whole batch with a 422.
    """

    model_config = ConfigDict(extra="ignore")

    full_name: str = Field(..., max_length=NAME_MAX_LEN)
    # Wider than the column: a raw contact-picker value can carry spaces,
    # dashes and a country prefix that normalization strips.
    phone: str = Field(..., max_length=32)
    # Spreadsheet row number, echoed back on rejection so the host can find the
    # offending line in their own file. None for manual / contact-picker entry.
    row: int | None = Field(default=None, ge=1)

    @field_validator("full_name", "phone")
    @classmethod
    def strip(cls, v: str) -> str:
        return v.strip()


class RecipientBulkIn(BaseModel):
    """The single write contract behind all three entry methods."""

    model_config = ConfigDict(extra="ignore")

    source: RecipientSource = "manual"
    # Length is bounded by the `invitation.import_max_rows` setting in the
    # service — not by a literal here, so an operator can raise it.
    recipients: list[RecipientIn] = Field(..., min_length=1)


class RecipientUpdateIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    full_name: str = Field(..., min_length=1, max_length=NAME_MAX_LEN)
    phone: str = Field(..., max_length=32)

    @field_validator("full_name", "phone")
    @classmethod
    def strip(cls, v: str) -> str:
        return v.strip()


class RecipientOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: str
    phone: str = Field(..., max_length=PHONE_MAX_LEN)
    source: RecipientSource
    status: RecipientStatus
    # ─── in-app delivery (ADR 0038) ───
    # `delivered` says this guest had an Aeino account and got the invitation in
    # their inbox as well as by SMS; `read` says they opened it. `read` is the
    # only genuine read receipt in the invitation feature — `status='sent'`
    # means the SMS operator accepted the submission, nothing about the handset.
    in_app_delivered_at: datetime | None = None
    in_app_read_at: datetime | None = None
    created_at: datetime


class RejectedRecipient(BaseModel):
    """A row the server refused, with enough context to fix it in place."""

    model_config = ConfigDict(from_attributes=True)

    row: int | None
    full_name: str
    phone: str
    reason: RejectReason


class RecipientListOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    ceremony_id: int
    ceremony_title: str
    recipients: list[RecipientOut]
    total: int
    # Both limits travel to the client so the UI never hardcodes a number the
    # admin panel can change (Configuration Discipline, tier 1).
    max_recipients: int
    remaining: int
    import_max_rows: int


class RecipientBulkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    added: list[RecipientOut]
    added_count: int
    rejected: list[RejectedRecipient]
    total: int
    remaining: int


class RecipientDeleteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    deleted: int
    total: int
    remaining: int


# ═════════════════════ dispatch: orders + pricing (ADR 0035) ════════════════
#
# The host no longer picks anything to pay: the price is a flat, admin-set
# amount per recipient (`invitation.per_recipient_fee_rial`) times the number of
# pending guests. So there is no selection to quote — the preview already
# carries the exact total the order will charge.


class OrderPreviewOut(BaseModel):
    """Everything the send screen needs: the text to approve and the price."""

    model_config = ConfigDict(from_attributes=True)

    ceremony_id: int
    ceremony_title: str

    # ─── the message, as the host will approve it ───
    # Rendered with the *longest name on this ceremony's own list*, not a
    # generic sample: the point of showing a length is to show the worst case
    # the host will actually pay for.
    message_preview: str
    sample_guest_name: str
    body_length: int
    max_body_length: int
    # True when even the longest real name pushes the body past one SMS. Not an
    # error for the host — the price is per guest either way — but the operator
    # needs it visible, because it is their margin.
    body_over_limit: bool

    # ─── who would be sent to ───
    pending_count: int
    total_recipients: int

    # ─── the price (server-computed; the client renders it, never derives it) ───
    per_recipient_fee_rial: int
    # per_recipient_fee_rial × pending_count, unless an admin formula overrides.
    total_fee_rial: int


class OrderCreateIn(BaseModel):
    """The host's explicit approval of the exact message — the only input.

    ``accept_message`` is not a formality: the host cannot write the invitation
    text, so their consent to *this exact body* is the only thing standing
    between an admin template edit and a message they never agreed to send.
    """

    model_config = ConfigDict(extra="ignore")

    accept_message: bool = Field(...)


class OrderCreateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    order_id: int
    total_fee_rial: int
    recipient_count: int
    # None when the order cost nothing (the operator set the per-recipient fee
    # to zero) — the caller then has nowhere to redirect and the order is
    # already paid.
    payment_url: str | None
    payment_transaction_id: int | None
    status: str


class OrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    status: str
    rendered_body: str
    recipient_count_at_purchase: int
    # The flat rate this order was charged at (total ÷ recipients), snapshotted
    # so a later admin change cannot rewrite the receipt.
    per_recipient_fee_rial: int
    total_fee_rial: int
    created_at: datetime
    paid_at: datetime | None
    dispatch_finished_at: datetime | None


class OrderListOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    ceremony_id: int
    orders: list[OrderOut]
    # {pending|queued|sent|failed|skipped: count} — the dispatch progress bar.
    status_counts: dict[str, int]
