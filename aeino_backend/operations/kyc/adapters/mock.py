"""MockKycAdapter — simulates a payment-partner KYC flow in dev/staging.

Flow:
  1. initiate() creates a mock provider_ref and returns status='pending'.
     No user redirect (kyc_url=None) — the mock resolves via a dev endpoint.
  2. The dev endpoint GET /api/_mock/kyc/resolve?ref=...&action=approve|reject
     builds a signed mock webhook payload and POSTs it to the local webhook
     handler, exactly as a real partner would.
  3. verify_webhook_signature() checks the HMAC-SHA256 signature baked into
     the mock payload — same signing key as the payment mock (settings.secret_key).

This means the full webhook path is exercised in dev at zero cost, and
swapping to a real adapter later requires only a new class + settings change.
"""

import hashlib
import hmac
import secrets
from typing import Any

from settings import settings

from .base import InitiateRequest, InitiateResult, KycAdapter, WebhookPayload


def _sign(provider_ref: str, action: str) -> str:
    msg = f"{provider_ref}|{action}".encode()
    return hmac.new(
        settings.kyc_webhook_secret.encode("utf-8"),
        msg,
        hashlib.sha256,
    ).hexdigest()


def verify_mock_signature(provider_ref: str, action: str, signature: str) -> bool:
    """Constant-time HMAC check — exposed so the dev endpoint can build payloads."""
    return hmac.compare_digest(_sign(provider_ref, action), signature)


def build_mock_webhook_body(provider_ref: str, action: str) -> dict[str, Any]:
    """Build a signed mock webhook payload (action: 'approve' | 'reject')."""
    sig = _sign(provider_ref, action)
    return {
        "provider": "mock",
        "provider_ref": provider_ref,
        "action": action,
        "signature": sig,
    }


class MockKycAdapter(KycAdapter):
    provider_code = "mock"

    async def initiate(self, req: InitiateRequest) -> InitiateResult:
        provider_ref = "mock-kyc-" + secrets.token_hex(12)
        return InitiateResult(
            provider_ref=provider_ref,
            kyc_url=None,  # mock resolves via dev endpoint
            raw_response={
                "provider": self.provider_code,
                "user_id": req.user_id,
                "national_id_length": len(req.national_id),  # never log the actual NID
                "status": "pending",
            },
        )

    def verify_webhook_signature(self, raw_body: bytes, headers: dict[str, str]) -> bool:
        # Mock signature lives inside the JSON body — not in headers.
        # parse_webhook is called first; the router validates after parsing.
        # We accept everything and rely on HMAC inside parse_webhook.
        return True  # signature checked inside parse_webhook for the mock

    def parse_webhook(self, raw: dict[str, Any]) -> WebhookPayload:
        provider_ref = str(raw.get("provider_ref", ""))
        action = str(raw.get("action", ""))
        signature = str(raw.get("signature", ""))

        if not verify_mock_signature(provider_ref, action, signature):
            # Return a rejected payload so the service surfaces the error cleanly.
            return WebhookPayload(
                provider_ref=provider_ref,
                is_verified=False,
                rejection_reason="invalid_mock_signature",
                raw=raw,
            )

        return WebhookPayload(
            provider_ref=provider_ref,
            is_verified=(action == "approve"),
            rejection_reason=None if action == "approve" else "mock_rejection",
            raw=raw,
        )
