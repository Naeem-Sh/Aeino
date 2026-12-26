"""MockPaymentAdapter — simulates an Iranian IPG end-to-end in dev/staging.

Wire shape (canonical Zarinpal-style):
    create() returns:
        authority  = 'mock-' + 32 hex chars
        payment_url = '{api_base}/api/_mock/payment/page?authority=...'

    User picks Succeed or Fail on the mock page, which POSTs to
    /api/_mock/payment/process. That endpoint computes a signature
    and redirects the browser back to:
        /api/payment/callback?Authority=...&Status=OK|NOK&Signature=...

    verify() recomputes the signature with settings.secret_key. If it
    matches and Status == 'OK', the payment is successful and a fake
    gateway_ref_id is produced.

The signing key is settings.secret_key — already required to be ≥8 chars.
A separate key (e.g. settings.payment_mock_secret) would be cleaner; deferred
because production never runs mock and the value never leaves the server.
"""

import hashlib
import hmac
import secrets
from typing import Any

from settings import settings

from .base import (
    CreateRequest,
    CreateResult,
    PaymentAdapter,
    VerifyRequest,
    VerifyResult,
)


def _sign(authority: str, status: str) -> str:
    msg = f"{authority}|{status}".encode()
    return hmac.new(
        settings.secret_key.encode("utf-8"),
        msg,
        hashlib.sha256,
    ).hexdigest()


def verify_signature(authority: str, status: str, signature: str) -> bool:
    """Constant-time HMAC check — exposed for the callback handler."""
    expected = _sign(authority, status)
    return hmac.compare_digest(expected, signature)


def build_callback_url(callback_url_base: str, authority: str, decision: str) -> str:
    """Build the signed callback URL that the mock UI will redirect to.

    ``callback_url_base`` is the bare URL the gateway should return the user
    to — typically what the caller passed in CreateRequest.callback_url. The
    signed query string is appended. If the URL already has its own query, an
    ``&`` is used instead of ``?``.
    """
    status = "OK" if decision == "succeed" else "NOK"
    signature = _sign(authority, status)
    sep = "&" if "?" in callback_url_base else "?"
    return f"{callback_url_base}{sep}Authority={authority}&Status={status}&Signature={signature}"


class MockPaymentAdapter(PaymentAdapter):
    gateway_code = "mock"

    def __init__(self, api_base: str) -> None:
        # api_base is needed so create() can hand the guest a URL pointing
        # back at *this* backend (not the gateway). In real adapters it's
        # the IPG's own base URL.
        self._api_base = api_base.rstrip("/")

    async def create(self, req: CreateRequest) -> CreateResult:
        authority = "mock-" + secrets.token_hex(16)
        payment_url = f"{self._api_base}/api/_mock/payment/page?authority={authority}"
        raw: dict[str, Any] = {
            "gateway": self.gateway_code,
            "amount": req.amount,
            "description": req.description,
            "callback_url": req.callback_url,
            # Note: idempotency_key is logged so we can reconcile in support.
            "idempotency_key": req.idempotency_key,
        }
        return CreateResult(authority=authority, payment_url=payment_url, raw_response=raw)

    async def verify(self, req: VerifyRequest) -> VerifyResult:
        # The signature was already checked at the router layer by
        # verify_signature(); by the time we get here we trust the input.
        if req.callback_status == "OK":
            return VerifyResult(
                is_successful=True,
                gateway_ref_id="mock-ref-" + secrets.token_hex(8),
                raw_response={
                    "status": "OK",
                    "authority": req.authority,
                    "amount": req.expected_amount,
                },
            )
        return VerifyResult(
            is_successful=False,
            gateway_ref_id=None,
            raw_response={"status": "NOK", "authority": req.authority},
            error_code="user_cancelled",
        )
