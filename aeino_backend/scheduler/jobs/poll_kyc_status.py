"""Scheduler job: poll pending KYC requests from the payment provider.

For providers that resolve KYC via webhook (including mock), this job is a
no-op — poll_status() returns None and the row is skipped.  When a real
adapter that supports polling is configured (e.g. a future zarinpal adapter),
this job will call the provider API and resolve pending requests that arrived
without a webhook callback (network failure, missed delivery, etc.).

Finds users where:
  - kyc_status = 'pending'
  - kyc_provider_ref IS NOT NULL

For each, loads the most recent pending KycRequest to discover the provider,
then calls adapter.poll_status(provider_ref).  On a resolved result it
triggers the same state transitions as the webhook handler.

Configuration (SYSTEM_SETTING):
  kyc.poll_batch_size   default 50

Runs hourly (see runner.py).
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database import AsyncSessionLocal
from operations.admin.system_setting.crud import crud_get_setting
from operations.auth.models import User
from operations.kyc.adapters.base import PollStatusResult
from operations.kyc.crud import (
    crud_get_active_kyc_request_by_user,
    crud_resolve_kyc_request,
    crud_set_user_kyc_rejected,
    crud_set_user_kyc_verified,
)
from operations.kyc.service import _resolve_adapter  # internal — same module family

logger = logging.getLogger(__name__)

_DEFAULT_BATCH = 50


async def _read_batch_size(db: AsyncSession) -> int:
    try:
        row = await crud_get_setting(db, "kyc.poll_batch_size")
        return int(row["value"]) if row else _DEFAULT_BATCH  # type: ignore[call-overload]
    except Exception:
        return _DEFAULT_BATCH


async def _resolve_pending(
    db: AsyncSession,
    *,
    user_id: int,
    provider_ref: str,
    provider: str,
    kyc_request_id: int,
    result: PollStatusResult,
) -> None:
    """Apply a resolved poll result — mirrors the webhook handler logic."""
    now = datetime.now(tz=UTC)
    if result.is_verified:
        await crud_set_user_kyc_verified(db, user_id, provider_ref=provider_ref, verified_at=now)
        await crud_resolve_kyc_request(
            db,
            kyc_request_id,
            status="verified",
            rejection_reason=None,
            webhook_payload=result.raw,
            resolved_at=now,
        )
        logger.info(
            "kyc_poll verified user_id=%s provider=%s ref=%s",
            user_id,
            provider,
            provider_ref[:30],
        )
    else:
        await crud_set_user_kyc_rejected(db, user_id, provider_ref=provider_ref)
        await crud_resolve_kyc_request(
            db,
            kyc_request_id,
            status="rejected",
            rejection_reason=result.rejection_reason,
            webhook_payload=result.raw,
            resolved_at=now,
        )
        logger.info(
            "kyc_poll rejected user_id=%s provider=%s reason=%s",
            user_id,
            provider,
            result.rejection_reason,
        )


async def run_once() -> int:
    """Single pass — returns number of requests actually resolved."""
    resolved = 0

    async with AsyncSessionLocal() as session:
        try:
            batch_size = await _read_batch_size(session)

            pending_stmt = (
                select(User.id, User.kyc_provider_ref)
                .where(User.kyc_status == "pending")
                .where(User.kyc_provider_ref.isnot(None))
                .order_by(User.id)
                .limit(batch_size)
            )
            users = (await session.execute(pending_stmt)).mappings().all()

            for user_row in users:
                user_id = int(user_row["id"])
                provider_ref = str(user_row["kyc_provider_ref"])

                kyc_req = await crud_get_active_kyc_request_by_user(session, user_id)
                if kyc_req is None:
                    logger.debug(
                        "kyc_poll: no active KycRequest for user_id=%s — skipping", user_id
                    )
                    continue

                provider = str(kyc_req["provider"])
                kyc_request_id = int(kyc_req["id"])

                try:
                    adapter = _resolve_adapter(provider)
                    poll_result = await adapter.poll_status(provider_ref)
                except Exception as err:
                    logger.warning(
                        "kyc_poll adapter error user_id=%s provider=%s err=%s",
                        user_id,
                        provider,
                        err,
                    )
                    continue

                if poll_result is None or not poll_result.is_resolved:
                    # Provider doesn't support polling, or still genuinely pending.
                    continue

                await _resolve_pending(
                    session,
                    user_id=user_id,
                    provider_ref=provider_ref,
                    provider=provider,
                    kyc_request_id=kyc_request_id,
                    result=poll_result,
                )
                resolved += 1

            await session.commit()
        except Exception:
            await session.rollback()
            logger.exception("poll_kyc_status job crashed")

    return resolved


__all__ = ["run_once"]
