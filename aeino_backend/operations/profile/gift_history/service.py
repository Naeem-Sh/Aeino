"""Business logic for the gift-history-consent state machine (ADR 0021)."""

import logging
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from errors import ErrorCode, app_error
from operations.auth.consent import (
    ALLOWED_TRANSITIONS,
    REVEAL_CONFIRMATION_PHRASE,
    GiftHistoryConsent,
)
from operations.auth.models import User
from operations.gift.crud import crud_count_pre_registration_paid_gifts

from .schema import DecideIn, RevealIn, StatusOut

logger = logging.getLogger(__name__)


async def _load_user_locked(db: AsyncSession, user_id: int) -> User:
    """SELECT … FOR UPDATE on the user row to serialize concurrent state
    transitions (ADR 0021 § Threat Model — race condition defense).

    ``execution_options(populate_existing=True)`` forces the identity map to
    refresh from the DB result so we observe writes made by other coroutines
    (or by raw-SQL updates earlier in the same transaction).
    """
    stmt = select(User).where(User.id == user_id).with_for_update()
    result = await db.execute(stmt, execution_options={"populate_existing": True})
    user = result.scalar_one_or_none()
    if user is None:
        raise app_error(404, ErrorCode.USER_NOT_FOUND)
    return user


def _coerce_state(value: object) -> GiftHistoryConsent:
    """Tolerate both the enum and a raw string coming back from the DB."""
    if isinstance(value, GiftHistoryConsent):
        return value
    return GiftHistoryConsent(str(value))


async def svc_get_status(db: AsyncSession, *, user_id: int) -> StatusOut:
    """Return the user's current consent state + pre-reg count.

    Idempotent and safe to poll. Used by the welcome-modal trigger and by the
    profile card to render the right UI variant.
    """
    stmt = select(
        User.gift_history_consent,
        User.consent_decided_at,
        User.consent_revealed_at,
    ).where(User.id == user_id)
    result = await db.execute(stmt)
    row = result.first()
    if row is None:
        raise app_error(404, ErrorCode.USER_NOT_FOUND)
    state = _coerce_state(row[0])
    count = await crud_count_pre_registration_paid_gifts(db, user_id=user_id)
    return StatusOut(
        state=state.value,
        decided_at=row[1],
        revealed_at=row[2],
        pre_registration_count=count,
    )


async def svc_get_redacted_count(db: AsyncSession, *, user_id: int) -> int:
    """Count of paid gifts the user sent before this account was created."""
    return await crud_count_pre_registration_paid_gifts(db, user_id=user_id)


async def svc_decide_consent(db: AsyncSession, *, user_id: int, body: DecideIn) -> StatusOut:
    """Move ``not_asked`` → one of the user's chosen terminal states.

    Locks the user row so two parallel ``POST /consent`` requests cannot land
    in different states. The second one observes the first's decision and
    raises 409.
    """
    target = GiftHistoryConsent(body.choice)
    user = await _load_user_locked(db, user_id)
    current = _coerce_state(user.gift_history_consent)
    if current != GiftHistoryConsent.NOT_ASKED:
        raise app_error(409, ErrorCode.CONSENT_ALREADY_DECIDED)
    if target not in ALLOWED_TRANSITIONS[current]:
        raise app_error(409, ErrorCode.CONSENT_TRANSITION_FORBIDDEN)
    now = datetime.now(UTC)
    await db.execute(
        update(User)
        .where(User.id == user_id)
        .values(gift_history_consent=target, consent_decided_at=now)
    )
    try:
        from operations.admin.audit.writer import record_admin_action

        await record_admin_action(
            actor_user_id=user_id,
            actor_role="user",
            action="user.consent.decided",
            resource_type="user",
            resource_id=user_id,
            metadata={"choice": target.value},
        )
    except Exception as err:  # pragma: no cover — defensive
        logger.warning("audit enqueue failed for consent.decided: %s", err)
    return await svc_get_status(db, user_id=user_id)


async def svc_reveal(db: AsyncSession, *, user_id: int, body: RevealIn) -> StatusOut:
    """Move ``blur_pre_reg`` → ``revealed`` after the user types the
    confirmation phrase exactly (Dangerous-Action-Confirm pattern, P5)."""
    typed = body.confirmation_phrase.strip()
    if typed != REVEAL_CONFIRMATION_PHRASE:
        raise app_error(400, ErrorCode.CONSENT_PHRASE_MISMATCH)
    user = await _load_user_locked(db, user_id)
    current = _coerce_state(user.gift_history_consent)
    if current != GiftHistoryConsent.BLUR_PRE_REG:
        raise app_error(409, ErrorCode.CONSENT_ALREADY_DECIDED)
    now = datetime.now(UTC)
    await db.execute(
        update(User)
        .where(User.id == user_id)
        .values(
            gift_history_consent=GiftHistoryConsent.REVEALED,
            consent_revealed_at=now,
        )
    )
    try:
        from operations.admin.audit.writer import record_admin_action

        await record_admin_action(
            actor_user_id=user_id,
            actor_role="user",
            action="user.consent.revealed",
            resource_type="user",
            resource_id=user_id,
            metadata={"from_state": current.value},
        )
    except Exception as err:  # pragma: no cover — defensive
        logger.warning("audit enqueue failed for consent.revealed: %s", err)
    return await svc_get_status(db, user_id=user_id)
