"""Business logic for the payment module.

State machine:
    initiated  →  redirected  →  verified   (terminal, success)
                              ↘
                                failed      (terminal, failure)

Idempotency:
  * initiate(): keyed on caller-supplied idempotency_key. Replays return
    the existing row.
  * handle_callback(): keyed on (authority). Uses PG advisory lock so a
    burst of duplicate callbacks serialises through one verify call.
"""

import logging
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from errors import ErrorCode, app_error

from .adapters.base import (
    CreateRequest,
    PaymentAdapter,
    VerifyRequest,
)
from .adapters.mock import MockPaymentAdapter, verify_signature
from .crud import (
    crud_create_transaction,
    crud_get_by_authority,
    crud_get_by_id,
    crud_get_by_idempotency_key,
    crud_mark_failed,
    crud_mark_verified,
    crud_set_authority,
)
from .events import publish_payment_event
from .models import PaymentTransaction
from .schema import (
    CallbackResultOut,
    PaymentInitOut,
    PaymentStatusOut,
)

logger = logging.getLogger(__name__)


def _resolve_adapter(gateway: str, api_base: str) -> PaymentAdapter:
    if gateway == "mock":
        return MockPaymentAdapter(api_base=api_base)
    # Real adapters land here as they are written. Until then any non-mock
    # configured gateway is a misconfiguration that must surface loudly.
    raise app_error(500, ErrorCode.PAYMENT_GATEWAY_NOT_CONFIGURED, gateway=gateway)


def _advisory_lock_key(authority: str) -> int:
    """Hash an authority string to a stable signed 63-bit int for pg_advisory_xact_lock."""
    import hashlib

    h = hashlib.blake2b(authority.encode("utf-8"), digest_size=8).digest()
    val = int.from_bytes(h, "big", signed=False)
    # Postgres advisory locks accept signed bigint — fold to fit
    return val & 0x7FFFFFFFFFFFFFFF


# ───────────────────────── initiate (called by gift service) ─────────────────


async def svc_initiate_payment(
    db: AsyncSession,
    *,
    amount: int,
    description: str,
    callback_url: str,
    idempotency_key: str,
    gateway: str,
    api_base: str,
    purpose: str = "gift",
    gift_id: int | None = None,
    ceremony_id: int | None = None,
    metadata: dict[str, Any] | None = None,
    return_origin: str | None = None,
    owner_user_id: int | None = None,
) -> PaymentInitOut:
    """Create (or replay) a PaymentTransaction and obtain the gateway URL.

    Idempotent on idempotency_key — a retry with the same key returns the
    existing transaction's URL instead of creating a new one or hitting
    the gateway again.

    Per ADR 0020, `purpose` chooses the linked entity. Service-layer xor
    invariant: gift_id is set iff purpose='gift'; ceremony_id is set for both
    'ceremony_setup' and 'invitation' (ADR 0035), which are two different fees
    charged against the same ceremony — the invitation order that owns the
    payment is found through `invitation_orders.payment_transaction_id`.
    """
    if purpose == "gift":
        if gift_id is None or ceremony_id is not None:
            raise ValueError("purpose='gift' requires gift_id and no ceremony_id")
    elif purpose in ("ceremony_setup", "invitation"):
        if ceremony_id is None or gift_id is not None:
            raise ValueError(f"purpose={purpose!r} requires ceremony_id and no gift_id")
    else:
        raise ValueError(f"unknown payment purpose: {purpose!r}")

    existing = await crud_get_by_idempotency_key(db, idempotency_key)
    if existing is not None:
        # Replay path — caller (or a retry) already initiated this transaction.
        return PaymentInitOut(
            payment_transaction_id=existing["id"],
            gateway=existing["gateway"],
            authority=existing["gateway_authority"],
            payment_url=_replay_url(existing["gateway"], existing["gateway_authority"], api_base),
            amount=existing["amount"],
            idempotency_key=idempotency_key,
        )

    adapter = _resolve_adapter(gateway, api_base)
    create_req = CreateRequest(
        amount=amount,
        description=description,
        callback_url=callback_url,
        idempotency_key=idempotency_key,
        metadata=metadata or {},
    )

    # Step 1 — insert in 'initiated' state with a placeholder authority. We
    # cannot leave gateway_authority NULL (it's NOT NULL) — use the key as a
    # temporary marker that gets overwritten in step 3.
    transaction_id = await crud_create_transaction(
        db,
        purpose=purpose,
        gift_id=gift_id,
        ceremony_id=ceremony_id,
        gateway=adapter.gateway_code,
        gateway_authority=f"pending-{idempotency_key}",
        amount=amount,
        idempotency_key=idempotency_key,
        status="initiated",
        request_payload=_sanitize_request(create_req, return_origin, owner_user_id),
        response_payload={},
    )

    # Step 2 — call the gateway. Real adapters make a network call here; the
    # mock just synthesises an authority.
    try:
        create_result = await adapter.create(create_req)
    except Exception as err:
        logger.exception("Gateway create() failed for tx %s: %s", transaction_id, err)
        await crud_mark_failed(
            db, transaction_id, {"error": "gateway_unreachable", "exception": str(err)[:200]}
        )
        raise app_error(502, ErrorCode.PAYMENT_GATEWAY_ERROR) from err

    # Step 3 — promote to 'redirected' with the real authority + response snapshot.
    await crud_set_authority(
        db, transaction_id, create_result.authority, _sanitize_response(create_result.raw_response)
    )

    return PaymentInitOut(
        payment_transaction_id=transaction_id,
        gateway=adapter.gateway_code,
        authority=create_result.authority,
        payment_url=create_result.payment_url,
        amount=amount,
        idempotency_key=idempotency_key,
    )


def _replay_url(gateway: str, authority: str, api_base: str) -> str:
    """Rebuild the payment URL for an existing transaction (idempotent replay)."""
    if gateway == "mock":
        return f"{api_base.rstrip('/')}/api/_mock/payment/page?authority={authority}"
    # For real gateways the original URL is stored in response_payload; if a
    # replay arrives we don't try to reconstruct — caller should keep the URL.
    return ""


def _sanitize_request(
    req: CreateRequest, return_origin: str | None = None, owner_user_id: int | None = None
) -> dict[str, Any]:
    """Snapshot what we sent to the gateway, with no secrets.

    ``return_origin`` is *not* sent to the gateway — it is the front-end origin
    the host's browser was on when the payment started, kept here so the
    gateway-return handler can send them back to that same origin instead of a
    fixed configured host. Already allow-list validated by the caller.

    ``owner_user_id`` is the authenticated user who initiated the payment. It is
    stored here — not sent to the gateway — so the status endpoint can reject a
    caller polling a transaction that is not theirs (a random ``authority`` is
    otherwise the only thing guarding another user's payment status).
    """
    payload: dict[str, Any] = {
        "amount": req.amount,
        "description": req.description[:200],
        "callback_url": req.callback_url,
        "idempotency_key": req.idempotency_key,
        "metadata_keys": sorted(req.metadata.keys()),
    }
    if return_origin:
        payload["return_origin"] = return_origin
    if owner_user_id is not None:
        payload["owner_user_id"] = owner_user_id
    return payload


def _sanitize_response(raw: dict[str, Any]) -> dict[str, Any]:
    """Drop any field that looks sensitive before persisting the response."""
    blocked = {"signature", "secret", "token", "api_key"}
    return {k: v for k, v in raw.items() if k.lower() not in blocked}


async def svc_get_return_origin(db: AsyncSession, payment_transaction_id: int | None) -> str | None:
    """Read back the front-end origin stored on a transaction at initiate time.

    The gateway's return request carries no Origin of its own, so this snapshot
    is what lets the return handler send the browser back to the host it came
    from instead of the fixed ``settings.frontend_base_url``.
    """
    if payment_transaction_id is None:
        return None
    stmt = select(PaymentTransaction.request_payload).where(
        PaymentTransaction.id == payment_transaction_id
    )
    payload = (await db.execute(stmt)).scalar_one_or_none()
    value = (payload or {}).get("return_origin")
    return str(value) if value else None


# ────────────────────────── public callback handler ──────────────────────────


async def svc_handle_callback(
    db: AsyncSession,
    *,
    authority: str,
    callback_status: str,
    signature: str,
    api_base: str,
) -> CallbackResultOut:
    """Process a gateway redirect back to /api/payment/callback.

    Signature is verified BEFORE any DB write to prevent attacker-driven
    state changes. The actual verify() call is gated by a PG advisory lock
    so duplicate callbacks serialise — at most one of them does work, the
    rest re-read the (now terminal) row and return the cached result.
    """
    # 1. Signature check — currently mock-only. Real adapters will add their
    #    own gateway-specific verification here.
    if not verify_signature(authority, callback_status, signature):
        logger.warning("Invalid callback signature for authority=%s", authority[:32])
        raise app_error(400, ErrorCode.PAYMENT_INVALID_SIGNATURE)

    # 2. Lookup transaction.
    tx = await crud_get_by_authority(db, authority)
    if tx is None:
        raise app_error(404, ErrorCode.PAYMENT_INVALID_AUTHORITY)

    # 3. Acquire advisory lock so duplicate callbacks queue up.
    lock_key = _advisory_lock_key(authority)
    await db.execute(text("SELECT pg_advisory_xact_lock(:key)").bindparams(key=lock_key))

    # 4. Re-read inside the lock — another concurrent callback may have
    #    already finished while we waited.
    fresh = await crud_get_by_id(db, tx["id"])
    if fresh is None:
        raise app_error(404, ErrorCode.PAYMENT_TRANSACTION_NOT_FOUND)

    if fresh["status"] in ("verified", "failed"):
        # Idempotent replay — return the cached terminal result.
        return CallbackResultOut(
            status=fresh["status"],
            payment_transaction_id=fresh["id"],
            gift_id=fresh["gift_id"],
            ceremony_id=fresh["ceremony_id"],
            purpose=fresh["purpose"],
            gateway_ref_id=fresh["gateway_ref_id"],
            amount=fresh["amount"],
            code=None if fresh["status"] == "verified" else "previously_failed",
        )

    # 5. Ask the adapter to verify.
    adapter = _resolve_adapter(fresh["gateway"], api_base)
    verify_req = VerifyRequest(
        authority=authority,
        callback_status=callback_status,
        expected_amount=fresh["amount"],
        raw_query={"Authority": authority, "Status": callback_status},
    )
    try:
        verify_result = await adapter.verify(verify_req)
    except Exception as err:
        logger.exception("Gateway verify() failed for tx %s: %s", fresh["id"], err)
        await crud_mark_failed(
            db, fresh["id"], {"error": "verify_exception", "exception": str(err)[:200]}
        )
        raise app_error(502, ErrorCode.PAYMENT_GATEWAY_ERROR) from err

    # 6. Persist outcome + emit event.
    if verify_result.is_successful:
        if verify_result.gateway_ref_id is None:
            # Adapter contract violation — refuse to mark verified without a ref.
            await crud_mark_failed(db, fresh["id"], {"error": "adapter_missing_ref_id"})
            raise app_error(502, ErrorCode.PAYMENT_VERIFY_FAILED)

        await crud_mark_verified(
            db,
            fresh["id"],
            verify_result.gateway_ref_id,
            _sanitize_response(verify_result.raw_response),
        )
        await publish_payment_event(
            "payment.verified",
            {
                "payment_transaction_id": fresh["id"],
                "purpose": fresh["purpose"],
                "gift_id": fresh["gift_id"],
                "ceremony_id": fresh["ceremony_id"],
                "amount": fresh["amount"],
                "gateway_ref_id": verify_result.gateway_ref_id,
            },
        )
        return CallbackResultOut(
            status="verified",
            payment_transaction_id=fresh["id"],
            gift_id=fresh["gift_id"],
            ceremony_id=fresh["ceremony_id"],
            purpose=fresh["purpose"],
            gateway_ref_id=verify_result.gateway_ref_id,
            amount=fresh["amount"],
        )

    await crud_mark_failed(db, fresh["id"], _sanitize_response(verify_result.raw_response))
    await publish_payment_event(
        "payment.failed",
        {
            "payment_transaction_id": fresh["id"],
            "purpose": fresh["purpose"],
            "gift_id": fresh["gift_id"],
            "ceremony_id": fresh["ceremony_id"],
            "amount": fresh["amount"],
            "error_code": verify_result.error_code,
        },
    )
    return CallbackResultOut(
        status="failed",
        payment_transaction_id=fresh["id"],
        gift_id=fresh["gift_id"],
        ceremony_id=fresh["ceremony_id"],
        purpose=fresh["purpose"],
        gateway_ref_id=None,
        amount=fresh["amount"],
        code=verify_result.error_code or "verify_failed",
    )


# ─────────────────────────── status lookup ───────────────────────────────────


def _row_to_status_out(row: object) -> PaymentStatusOut:
    """Map a CRUD mapping row to PaymentStatusOut.

    The CRUD row uses column-level names (id, gateway_authority) while the
    public schema uses human-facing names (payment_transaction_id, authority).
    """
    return PaymentStatusOut(
        payment_transaction_id=row["id"],  # type: ignore[index]
        purpose=row["purpose"],  # type: ignore[index]
        gift_id=row["gift_id"],  # type: ignore[index]
        ceremony_id=row["ceremony_id"],  # type: ignore[index]
        gateway=row["gateway"],  # type: ignore[index]
        authority=row["gateway_authority"],  # type: ignore[index]
        gateway_ref_id=row["gateway_ref_id"],  # type: ignore[index]
        status=row["status"],  # type: ignore[index]
        amount=row["amount"],  # type: ignore[index]
        verified_at=row["verified_at"],  # type: ignore[index]
        created_at=row["created_at"],  # type: ignore[index]
    )


async def svc_get_status_by_authority(
    db: AsyncSession, authority: str, requester_user_id: int | None = None
) -> PaymentStatusOut:
    row = await crud_get_by_authority(db, authority)
    if row is None:
        raise app_error(404, ErrorCode.PAYMENT_TRANSACTION_NOT_FOUND)

    # Ownership guard. The endpoint is authenticated but keyed on a gateway
    # ``authority`` token, so without this any logged-in user who learns another
    # user's authority could read that transaction's status. The owner is
    # stamped into request_payload at initiate time (see _sanitize_request).
    # A 404 (not 403) is returned on mismatch so the endpoint never confirms
    # that an authority the caller does not own exists.
    if requester_user_id is not None:
        owner = await _transaction_owner_user_id(db, int(row["id"]))
        if owner is not None and owner != requester_user_id:
            logger.warning(
                "payment_status_owner_mismatch tx=%s requester=%s",
                row["id"],
                requester_user_id,
            )
            raise app_error(404, ErrorCode.PAYMENT_TRANSACTION_NOT_FOUND)

    return _row_to_status_out(row)


async def _transaction_owner_user_id(db: AsyncSession, transaction_id: int) -> int | None:
    """Read the owner_user_id stamped on a transaction's request_payload, or None."""
    stmt = select(PaymentTransaction.request_payload).where(PaymentTransaction.id == transaction_id)
    payload = (await db.execute(stmt)).scalar_one_or_none()
    value = (payload or {}).get("owner_user_id")
    return int(value) if isinstance(value, int | str) else None


async def svc_get_status_by_id(db: AsyncSession, transaction_id: int) -> PaymentStatusOut:
    row = await crud_get_by_id(db, transaction_id)
    if row is None:
        raise app_error(404, ErrorCode.PAYMENT_TRANSACTION_NOT_FOUND)
    return _row_to_status_out(row)
