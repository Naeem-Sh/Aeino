"""Business logic for the KYC module.

KYC is delegated entirely to the payment partner (ADR 0013).
Aeino stores zero raw PII — only opaque provider_ref and status.
national_id is stored on the User for ceremony uniqueness checks (ADR 0020),
not for identity verification purposes.

State machine (user.kyc_status):
    none  →  pending  →  verified   (terminal, settlement unlocked)
                      ↘
                        rejected    (host can re-initiate)

Re-initiation after rejection is allowed. Re-initiation when already verified
raises KYC_ALREADY_VERIFIED.
"""

import logging
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from errors import ErrorCode, app_error
from settings import settings

from .adapters.base import InitiateRequest, KycAdapter
from .adapters.mock import MockKycAdapter, build_mock_webhook_body
from .crud import (
    crud_create_kyc_request,
    crud_get_kyc_request_by_ref,
    crud_get_user_kyc_fields,
    crud_resolve_kyc_request,
    crud_set_user_kyc_pending,
    crud_set_user_kyc_rejected,
    crud_set_user_kyc_verified,
    crud_update_user_identity,
)
from .schema import (
    KycInitiateIn,
    KycInitiateOut,
    KycStatusOut,
    MockKycResolveOut,
)

logger = logging.getLogger(__name__)

# ─────────────────────────── adapter resolution ──────────────────────────────


def _resolve_adapter(provider: str) -> KycAdapter:
    if provider == "mock":
        return MockKycAdapter()
    # Real adapters (zarinpal, idpay) land here when the contract is signed.
    raise app_error(500, ErrorCode.KYC_PROVIDER_NOT_CONFIGURED, provider=provider)


# ──────────────────────────── initiate KYC ───────────────────────────────────


async def svc_initiate_kyc(
    db: AsyncSession,
    user_id: int,
    body: KycInitiateIn,
) -> KycInitiateOut:
    """Start a KYC verification for the authenticated host.

    If national_id / birth_date are provided in the body they are
    written to the user record (overwriting any earlier value). If they
    are not provided the existing user record values are used. Both
    fields must be present (from either source) before initiation.
    """
    user = await crud_get_user_kyc_fields(db, user_id)
    if user is None:
        raise app_error(404, ErrorCode.USER_NOT_FOUND)

    if str(user["kyc_status"]) == "verified":
        raise app_error(409, ErrorCode.KYC_ALREADY_VERIFIED)

    # Resolve identity fields — body takes precedence over stored values.
    national_id: str | None = body.national_id or (
        str(user["national_id"]) if user["national_id"] else None
    )
    birth_date = body.birth_date or user["birth_date"]

    if not national_id:
        raise app_error(422, ErrorCode.KYC_NATIONAL_ID_REQUIRED)
    if not birth_date:
        raise app_error(422, ErrorCode.KYC_BIRTH_DATE_REQUIRED)

    # Persist any newly supplied identity fields.
    if body.national_id or body.birth_date:
        await crud_update_user_identity(
            db,
            user_id,
            national_id=national_id,
            birth_date=birth_date,
        )

    provider = settings.kyc_provider
    adapter = _resolve_adapter(provider)

    initiate_req = InitiateRequest(
        user_id=user_id,
        national_id=national_id,
        birth_date=str(birth_date),
        phone=str(user["phone"]),
        full_name=str(user["full_name"]) if user["full_name"] else None,
    )

    try:
        result = await adapter.initiate(initiate_req)
    except Exception as err:
        logger.exception("KYC provider initiate() failed for user %s: %s", user_id, err)
        raise app_error(502, ErrorCode.KYC_PROVIDER_ERROR) from err

    # Record the request row — sanitised (no raw NID in the payload snapshot).
    request_id = await crud_create_kyc_request(
        db,
        {
            "user_id": user_id,
            "provider": provider,
            "provider_ref": result.provider_ref,
            "status": "pending",
            "request_payload": {
                "national_id_length": len(national_id),  # length only — never the value
                "birth_year": birth_date.year if hasattr(birth_date, "year") else None,
                "provider": provider,
            },
        },
    )

    await crud_set_user_kyc_pending(db, user_id)

    return KycInitiateOut(
        kyc_request_id=request_id,
        kyc_status="pending",
        kyc_url=result.kyc_url,
        provider=provider,
    )


# ──────────────────────────── status ─────────────────────────────────────────


async def svc_get_kyc_status(db: AsyncSession, user_id: int) -> KycStatusOut:
    user = await crud_get_user_kyc_fields(db, user_id)
    if user is None:
        raise app_error(404, ErrorCode.USER_NOT_FOUND)

    return KycStatusOut(
        kyc_status=str(user["kyc_status"]),
        kyc_verified_at=user["kyc_verified_at"],
        kyc_provider_ref=str(user["kyc_provider_ref"]) if user["kyc_provider_ref"] else None,
        has_national_id=bool(user["national_id"]),
        has_birth_date=bool(user["birth_date"]),
    )


# ──────────────────────────── webhook ────────────────────────────────────────


async def svc_handle_kyc_webhook(
    db: AsyncSession,
    raw_body: bytes,
    headers: dict[str, str],
    raw_json: dict[str, Any],
) -> None:
    """Process a KYC outcome webhook from the payment partner.

    Signature is validated by the adapter before any DB write.
    Duplicate webhooks for the same provider_ref are idempotent —
    a KycRequest already in a terminal state is left untouched.
    """
    provider = str(raw_json.get("provider", settings.kyc_provider))
    adapter = _resolve_adapter(provider)

    # For real adapters: verify_webhook_signature must run before parse.
    if not adapter.verify_webhook_signature(raw_body, headers):
        logger.warning("KYC webhook signature invalid — provider=%s", provider)
        raise app_error(400, ErrorCode.KYC_WEBHOOK_INVALID_SIGNATURE)

    payload = adapter.parse_webhook(raw_json)

    kyc_req = await crud_get_kyc_request_by_ref(db, payload.provider_ref)
    if kyc_req is None:
        logger.warning("KYC webhook: unknown provider_ref=%s", payload.provider_ref[:60])
        raise app_error(404, ErrorCode.KYC_REQUEST_NOT_FOUND)

    if str(kyc_req["status"]) in ("verified", "rejected"):
        # Idempotent — already terminal.
        return

    now = datetime.now(tz=UTC)
    user_id = int(kyc_req["user_id"])

    if payload.is_verified:
        await crud_set_user_kyc_verified(
            db,
            user_id,
            provider_ref=payload.provider_ref,
            verified_at=now,
        )
        await crud_resolve_kyc_request(
            db,
            int(kyc_req["id"]),
            status="verified",
            rejection_reason=None,
            webhook_payload=payload.raw,
            resolved_at=now,
        )
        logger.info("KYC verified: user_id=%s provider_ref=%s", user_id, payload.provider_ref[:40])
    else:
        await crud_set_user_kyc_rejected(
            db,
            user_id,
            provider_ref=payload.provider_ref,
        )
        await crud_resolve_kyc_request(
            db,
            int(kyc_req["id"]),
            status="rejected",
            rejection_reason=payload.rejection_reason,
            webhook_payload=payload.raw,
            resolved_at=now,
        )
        logger.info(
            "KYC rejected: user_id=%s reason=%s",
            user_id,
            payload.rejection_reason,
        )


# ──────────────────────────── mock dev helper ─────────────────────────────────


async def svc_mock_resolve(
    db: AsyncSession,
    provider_ref: str,
    action: str,
) -> MockKycResolveOut:
    """Simulate the payment partner calling our webhook (dev/staging only).

    Builds a signed mock payload and passes it directly through the same
    webhook handler the real partner would use — the full code path is
    exercised, not a stub.
    """
    if settings.kyc_provider != "mock":
        raise app_error(404, ErrorCode.ENDPOINT_DEPRECATED)

    webhook_body = build_mock_webhook_body(provider_ref, action)
    raw_body = b""  # mock adapter ignores raw_body in signature check

    await svc_handle_kyc_webhook(db, raw_body, {}, webhook_body)

    return MockKycResolveOut(
        provider_ref=provider_ref,
        action=action,
        webhook_dispatched=True,
    )


# ──────────────────────────── settlement gate ─────────────────────────────────


async def svc_require_kyc_verified(db: AsyncSession, user_id: int) -> None:
    """Raise KYC_NOT_VERIFIED if the user has not completed KYC.

    Call this from the settlement service before allowing a withdrawal.
    """
    user = await crud_get_user_kyc_fields(db, user_id)
    if user is None:
        raise app_error(404, ErrorCode.USER_NOT_FOUND)
    if str(user["kyc_status"]) != "verified":
        raise app_error(403, ErrorCode.KYC_NOT_VERIFIED)
