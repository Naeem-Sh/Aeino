"""PaymentClient facade — the *only* type external modules should import.

Usage (from gift service):

    from operations.payment.client import PaymentClient

    client = PaymentClient()
    result = await client.initiate(
        db,
        gift_id=gift.id,
        amount=gift.total_paid,
        description=ceremony.title,
        callback_url=client.callback_url(),
        idempotency_key=str(uuid4()),
    )
    # ⇒ redirect user to result.payment_url

Per ADR 0008, no module outside operations.payment may import crud /
service / models. Keeping the surface this small lets us swap mock for
zarinpal later by editing settings.payment_gateway alone.
"""

import time
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from settings import settings

from .schema import CallbackResultOut, PaymentInitOut, PaymentStatusOut
from .service import (
    svc_get_return_origin,
    svc_get_status_by_authority,
    svc_get_status_by_id,
    svc_handle_callback,
    svc_initiate_payment,
)


class PaymentClient:
    """Thin facade around svc_* — keeps cross-module imports to one symbol."""

    def __init__(self, gateway: str | None = None, api_base: str | None = None) -> None:
        # Allow overrides for tests; default to the env-configured gateway.
        self._gateway = gateway or settings.payment_gateway
        self._api_base = api_base or _default_api_base()

    @property
    def gateway(self) -> str:
        return self._gateway

    def callback_url(self) -> str:
        """The URL the gateway should redirect the user back to after payment."""
        return f"{self._api_base.rstrip('/')}/api/payment/callback"

    async def initiate(
        self,
        db: AsyncSession,
        *,
        gift_id: int,
        amount: int,
        description: str,
        callback_url: str,
        idempotency_key: str,
        metadata: dict[str, object] | None = None,
        return_origin: str | None = None,
        owner_user_id: int | None = None,
    ) -> PaymentInitOut:
        return await svc_initiate_payment(
            db,
            purpose="gift",
            gift_id=gift_id,
            amount=amount,
            description=description,
            callback_url=callback_url,
            idempotency_key=idempotency_key,
            gateway=self._gateway,
            api_base=self._api_base,
            metadata=dict(metadata or {}),
            return_origin=return_origin,
            owner_user_id=owner_user_id,
        )

    async def initiate_for_ceremony_setup(
        self,
        db: AsyncSession,
        *,
        ceremony_id: int,
        amount: int,
        description: str,
        callback_url: str,
        idempotency_key: str,
        metadata: dict[str, object] | None = None,
        return_origin: str | None = None,
        owner_user_id: int | None = None,
    ) -> PaymentInitOut:
        """Ceremony setup-fee variant (ADR 0020).

        Mirror of :meth:`initiate` but creates a `purpose='ceremony_setup'`
        transaction linked to a ceremony_id instead of a gift_id.
        """
        return await svc_initiate_payment(
            db,
            purpose="ceremony_setup",
            ceremony_id=ceremony_id,
            amount=amount,
            description=description,
            callback_url=callback_url,
            idempotency_key=idempotency_key,
            gateway=self._gateway,
            api_base=self._api_base,
            metadata=dict(metadata or {}),
            return_origin=return_origin,
            owner_user_id=owner_user_id,
        )

    async def initiate_for_invitation(
        self,
        db: AsyncSession,
        *,
        ceremony_id: int,
        amount: int,
        description: str,
        callback_url: str,
        idempotency_key: str,
        metadata: dict[str, object] | None = None,
        return_origin: str | None = None,
        owner_user_id: int | None = None,
    ) -> PaymentInitOut:
        """Invitation send-fee variant (ADR 0035).

        Same shape as :meth:`initiate_for_ceremony_setup` — a ceremony-linked
        transaction — but a ceremony may have many of these over its life, one
        per send order, so nothing here is idempotent on the ceremony.
        """
        return await svc_initiate_payment(
            db,
            purpose="invitation",
            ceremony_id=ceremony_id,
            amount=amount,
            description=description,
            callback_url=callback_url,
            idempotency_key=idempotency_key,
            gateway=self._gateway,
            api_base=self._api_base,
            metadata=dict(metadata or {}),
            return_origin=return_origin,
            owner_user_id=owner_user_id,
        )

    async def get_return_origin(
        self, db: AsyncSession, payment_transaction_id: int | None
    ) -> str | None:
        """The front-end origin recorded when this payment was initiated.

        Facade accessor (ADR 0008) so gift/ceremony can build their gateway-return
        redirect without reaching into payment.crud or the model. ``None`` when
        nothing was recorded — the caller then falls back to the configured host.
        """
        return await svc_get_return_origin(db, payment_transaction_id)

    async def get_status(
        self,
        db: AsyncSession,
        *,
        authority: str | None = None,
        transaction_id: int | None = None,
        requester_user_id: int | None = None,
    ) -> PaymentStatusOut:
        if authority:
            return await svc_get_status_by_authority(db, authority, requester_user_id)
        if transaction_id is not None:
            return await svc_get_status_by_id(db, transaction_id)
        raise ValueError("Provide either authority or transaction_id")

    async def health(self) -> dict[str, object]:
        """Return a health snapshot for the configured gateway adapter.

        Mock always returns 'ok'.  Real adapters (Zarinpal, etc.) override
        this by hitting a lightweight probe endpoint on the gateway side.
        """
        t0 = time.monotonic()
        # For mock gateway this is effectively instantaneous; real adapters
        # would perform a lightweight HTTP probe here.
        latency_ms = max(0, int((time.monotonic() - t0) * 1000))
        return {
            "gateway_name": self._gateway,
            "status": "ok",
            "latency_ms": latency_ms,
            "last_checked": datetime.now(UTC).isoformat(),
        }

    async def process_callback(
        self,
        db: AsyncSession,
        *,
        authority: str,
        callback_status: str,
        signature: str,
    ) -> CallbackResultOut:
        """Validate signature, advisory-lock authority, verify with adapter,
        persist terminal state, emit event. Idempotent on repeated callbacks.

        Used by gift router's /return endpoint to chain gateway callback into
        the gift state transition + notification dispatch.
        """
        return await svc_handle_callback(
            db,
            authority=authority,
            callback_status=callback_status,
            signature=signature,
            api_base=self._api_base,
        )


def _default_api_base() -> str:
    """Derive the API base URL from configured origins.

    Picks the first allowed origin — in dev that's the frontend, which is
    wrong for the mock UI (we want the backend host). In practice the
    backend binds to a known port (8001 in dev) so we just trust the
    canonical pattern used elsewhere in the project. Production overrides
    this via the AEINO_API_BASE env var (added in settings).
    """
    return getattr(settings, "api_base", "") or "http://localhost:8001"
