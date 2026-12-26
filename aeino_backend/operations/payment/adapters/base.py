"""PaymentAdapter abstract base + transport DTOs.

A PaymentAdapter abstracts away the wire protocol of a single gateway.
The PaymentClient facade selects an adapter at runtime based on
settings.payment_gateway, then calls these two methods. Real-gateway
adapters (Zarinpal, IDPay, NextPay) implement this interface to
participate in the same state machine.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class CreateRequest:
    """Input to PaymentAdapter.create() — built by service layer."""

    amount: int
    description: str
    callback_url: str
    idempotency_key: str
    # Optional metadata that may help the gateway (e.g. mobile, email).
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class CreateResult:
    """Output of PaymentAdapter.create() — returned to service layer."""

    authority: str
    payment_url: str
    raw_response: dict[str, Any]


@dataclass(frozen=True)
class VerifyRequest:
    """Input to PaymentAdapter.verify() — built from callback query params."""

    authority: str
    callback_status: str  # 'OK' | 'NOK' in canonical Zarinpal style
    expected_amount: int
    raw_query: dict[str, str]


@dataclass(frozen=True)
class VerifyResult:
    """Output of PaymentAdapter.verify() — feeds the state machine."""

    is_successful: bool
    gateway_ref_id: str | None
    raw_response: dict[str, Any]
    # error_code is set when is_successful is False — passed to the frontend
    # so the failure page can show a meaningful reason.
    error_code: str | None = None


class PaymentAdapter(ABC):
    """Interface every concrete gateway adapter must implement."""

    gateway_code: str  # e.g. 'mock', 'zarinpal'

    @abstractmethod
    async def create(self, req: CreateRequest) -> CreateResult:
        """Tell the gateway to start a payment. Returns authority + URL."""

    @abstractmethod
    async def verify(self, req: VerifyRequest) -> VerifyResult:
        """Confirm the result of a payment after the user returns."""
