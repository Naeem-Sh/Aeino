"""KycAdapter abstract base + transport DTOs.

A KycAdapter abstracts away the wire protocol of a single KYC provider.
The KYC service selects an adapter at runtime based on settings.kyc_provider.
Real adapters (Zarinpal, IDPay KYC) implement this interface.

KYC flow for providers that verify server-side (most Iranian partners):
  1. service calls adapter.initiate() → partner records the request, returns a ref.
  2. Partner verifies identity asynchronously.
  3. Partner calls our webhook (POST /api/kyc/webhook) with the outcome.
  4. Service calls adapter.verify_webhook_signature() before trusting the payload.
  5. Service updates user.kyc_status and KycRequest row.

For providers that redirect the user to a hosted verification page:
  InitiateResult.kyc_url is set; the host is redirected there after initiation.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class InitiateRequest:
    """Input to KycAdapter.initiate() — built by the service layer."""

    user_id: int
    national_id: str
    birth_date: str  # YYYY-MM-DD
    phone: str
    full_name: str | None
    # Provider-specific optional extras (e.g. email, gender).
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class InitiateResult:
    """Output of KycAdapter.initiate()."""

    provider_ref: str
    # URL to redirect the host to for hosted verification; None when the
    # provider verifies server-side without user interaction.
    kyc_url: str | None
    raw_response: dict[str, Any]


@dataclass(frozen=True)
class WebhookPayload:
    """Parsed, provider-neutral representation of a KYC webhook call."""

    provider_ref: str
    is_verified: bool
    rejection_reason: str | None
    raw: dict[str, Any]


@dataclass(frozen=True)
class PollStatusResult:
    """Result of KycAdapter.poll_status() — only set when the provider has resolved."""

    provider_ref: str
    # True = verified, False = rejected, None = still pending (no change)
    is_resolved: bool
    is_verified: bool
    rejection_reason: str | None
    raw: dict[str, Any]


class KycAdapter(ABC):
    """Interface every concrete KYC provider adapter must implement."""

    provider_code: str  # e.g. 'mock', 'zarinpal'

    @abstractmethod
    async def initiate(self, req: InitiateRequest) -> InitiateResult:
        """Register the KYC request with the provider.

        Returns a provider_ref to track this specific verification,
        and optionally a kyc_url for hosted-verification providers.
        """

    @abstractmethod
    def verify_webhook_signature(self, raw_body: bytes, headers: dict[str, str]) -> bool:
        """Return True iff the webhook payload is authentically from the provider."""

    @abstractmethod
    def parse_webhook(self, raw: dict[str, Any]) -> WebhookPayload:
        """Translate the provider-specific webhook body into WebhookPayload."""

    async def poll_status(self, provider_ref: str) -> PollStatusResult | None:
        """Query the provider for the current KYC status of a pending request.

        Return None when the provider does not support polling (webhook-only),
        or when the request is still genuinely pending.  Real adapters override
        this to call the provider's status-check API.
        """
        return None
