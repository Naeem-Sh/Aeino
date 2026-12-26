"""Pydantic schemas for the payment module.

These are used by the public callback endpoint, the status lookup, and
the mock-only endpoints. The internal facade methods use the DTOs in
adapters/base.py instead.
"""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class PaymentInitOut(BaseModel):
    """Returned by PaymentClient.initiate() to the gift service."""

    payment_transaction_id: int
    gateway: str
    authority: str
    payment_url: str
    amount: int
    idempotency_key: str

    model_config = ConfigDict(from_attributes=True)


class PaymentStatusOut(BaseModel):
    """Returned by GET /api/payment/status?authority=... — used by frontend
    while polling after a callback round-trip."""

    payment_transaction_id: int
    purpose: str = "gift"
    gift_id: int | None = None
    ceremony_id: int | None = None
    gateway: str
    authority: str
    gateway_ref_id: str | None
    status: str
    amount: int
    verified_at: datetime | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CallbackQuery(BaseModel):
    """Schema used for FastAPI Depends() on the public callback endpoint.

    Field names match the canonical Zarinpal-style query params so a real
    adapter can later parse the same shape from a real gateway.
    """

    Authority: str = Field(..., min_length=4, max_length=255)
    Status: str = Field(..., pattern=r"^(OK|NOK)$")
    Signature: str = Field(..., min_length=8, max_length=128)


class MockProcessIn(BaseModel):
    """Body for /api/_mock/payment/process — used by the mock UI form."""

    model_config = ConfigDict(extra="ignore")

    authority: str = Field(..., min_length=4, max_length=255)
    decision: str = Field(..., pattern=r"^(succeed|fail)$")


class CallbackResultOut(BaseModel):
    """Returned by the public callback after processing."""

    model_config = ConfigDict(from_attributes=True)

    status: str
    payment_transaction_id: int
    purpose: str = "gift"
    gift_id: int | None = None
    ceremony_id: int | None = None
    gateway_ref_id: str | None
    amount: int
    code: str | None = None  # error code if status == 'failed'


class PaymentLogEntry(BaseModel):
    """Sanitized snapshot used in request_payload / response_payload columns."""

    payload: dict[str, Any]
    model_config = ConfigDict(from_attributes=True)
