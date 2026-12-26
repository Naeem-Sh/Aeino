"""Service layer for admin verification overrides.

Three operations, all idempotent:

* :func:`svc_admin_override_host_identity` — stamps
  ``User.host_identity_verified_at`` for the host of a given ceremony.
* :func:`svc_admin_override_death_inquiry` — stamps
  ``Ceremony.death_inquiry_verified_at``. Only valid for ceremonies whose
  type is ``funeral``.
* :func:`svc_admin_override_sheba_owner` — stamps
  ``BankCard.sheba_owner_verified_at``.

Idempotency: if the target field already has a timestamp, the existing
value is returned and the field is *not* overwritten — preserving the
original verification moment. The caller (router) still records an audit
row so a duplicate-click trail is visible to compliance.
"""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from errors import ErrorCode, app_error
from operations.auth.models import User
from operations.bank_card.models import BankCard
from operations.ceremony.models import Ceremony, CeremonyType


async def _load_ceremony(db: AsyncSession, ceremony_id: int) -> dict[str, Any]:
    row = (
        (
            await db.execute(
                select(
                    Ceremony.id,
                    Ceremony.host_user_id,
                    Ceremony.ceremony_type_id,
                    Ceremony.death_inquiry_verified_at,
                ).where(Ceremony.id == ceremony_id)
            )
        )
        .mappings()
        .first()
    )
    if row is None:
        raise app_error(404, ErrorCode.CEREMONY_NOT_FOUND)
    return dict(row)


async def svc_admin_override_host_identity(db: AsyncSession, *, ceremony_id: int) -> dict[str, Any]:
    """Stamp ``host_identity_verified_at`` on the user that hosts the given
    ceremony. Returns target metadata so the router can log it.
    """
    cer = await _load_ceremony(db, ceremony_id)
    host_user_id = int(cer["host_user_id"])

    user_row = (
        (
            await db.execute(
                select(User.id, User.host_identity_verified_at).where(User.id == host_user_id)
            )
        )
        .mappings()
        .first()
    )
    if user_row is None:
        raise app_error(404, ErrorCode.USER_NOT_FOUND)

    if user_row["host_identity_verified_at"] is not None:
        return {
            "target_type": "user",
            "target_id": host_user_id,
            "verified_at": user_row["host_identity_verified_at"],
            "already_verified": True,
        }

    now_ts = datetime.now(UTC)
    await db.execute(
        update(User).where(User.id == host_user_id).values(host_identity_verified_at=now_ts)
    )
    return {
        "target_type": "user",
        "target_id": host_user_id,
        "verified_at": now_ts,
        "already_verified": False,
    }


async def svc_admin_override_death_inquiry(db: AsyncSession, *, ceremony_id: int) -> dict[str, Any]:
    """Stamp ``death_inquiry_verified_at`` on the ceremony. Only valid for
    funeral-type ceremonies — overriding death-inquiry on a wedding is a
    category error and is rejected loudly.
    """
    cer = await _load_ceremony(db, ceremony_id)

    type_row = (
        (
            await db.execute(
                select(CeremonyType.code).where(CeremonyType.id == int(cer["ceremony_type_id"]))
            )
        )
        .mappings()
        .first()
    )
    if type_row is None or type_row["code"] != "funeral":
        raise app_error(
            400,
            ErrorCode.VALIDATION,
            reason="death_inquiry override only valid for funeral",
        )

    if cer["death_inquiry_verified_at"] is not None:
        return {
            "target_type": "ceremony",
            "target_id": ceremony_id,
            "verified_at": cer["death_inquiry_verified_at"],
            "already_verified": True,
        }

    now_ts = datetime.now(UTC)
    await db.execute(
        update(Ceremony).where(Ceremony.id == ceremony_id).values(death_inquiry_verified_at=now_ts)
    )
    return {
        "target_type": "ceremony",
        "target_id": ceremony_id,
        "verified_at": now_ts,
        "already_verified": False,
    }


async def svc_list_pending_bank_cards(db: AsyncSession) -> list[dict[str, Any]]:
    """Return all bank cards awaiting central-bank owner verification.

    A card is "pending" when ``sheba_owner_verified_at IS NULL``. Joined with
    the owning host's name + phone so the admin can run the inquiry. Oldest
    first (FIFO review queue).
    """
    rows = (
        (
            await db.execute(
                select(
                    BankCard.id,
                    BankCard.user_id,
                    BankCard.card_last_4,
                    BankCard.sheba_encrypted,
                    BankCard.holder_name,
                    BankCard.created_at,
                    User.full_name,
                    User.phone,
                )
                .join(User, User.id == BankCard.user_id)
                .where(BankCard.sheba_owner_verified_at.is_(None))
                .order_by(BankCard.created_at.asc())
            )
        )
        .mappings()
        .all()
    )
    return [dict(r) for r in rows]


async def svc_list_user_bank_cards(db: AsyncSession, *, user_id: int) -> list[dict[str, Any]]:
    """Return all bank cards of a specific user, newest first, with status.

    Used by the per-user "verify bank identity" admin action so staff can see
    every card a host registered and approve the pending ones.
    """
    rows = (
        (
            await db.execute(
                select(
                    BankCard.id,
                    BankCard.card_last_4,
                    BankCard.sheba_encrypted,
                    BankCard.holder_name,
                    BankCard.is_default,
                    BankCard.verified_at,
                    BankCard.sheba_owner_verified_at,
                    BankCard.created_at,
                )
                .where(BankCard.user_id == user_id)
                .order_by(BankCard.is_default.desc(), BankCard.created_at.desc())
            )
        )
        .mappings()
        .all()
    )
    return [dict(r) for r in rows]


async def svc_admin_override_sheba_owner(db: AsyncSession, *, bank_card_id: int) -> dict[str, Any]:
    """Stamp ``sheba_owner_verified_at`` on the given bank card."""
    card_row = (
        (
            await db.execute(
                select(
                    BankCard.id,
                    BankCard.user_id,
                    BankCard.sheba_owner_verified_at,
                ).where(BankCard.id == bank_card_id)
            )
        )
        .mappings()
        .first()
    )
    if card_row is None:
        raise app_error(404, ErrorCode.NOT_FOUND, resource="bank_card")

    if card_row["sheba_owner_verified_at"] is not None:
        return {
            "target_type": "bank_card",
            "target_id": bank_card_id,
            "owner_user_id": int(card_row["user_id"]),
            "verified_at": card_row["sheba_owner_verified_at"],
            "already_verified": True,
        }

    now_ts = datetime.now(UTC)
    await db.execute(
        update(BankCard).where(BankCard.id == bank_card_id).values(sheba_owner_verified_at=now_ts)
    )
    return {
        "target_type": "bank_card",
        "target_id": bank_card_id,
        "owner_user_id": int(card_row["user_id"]),
        "verified_at": now_ts,
        "already_verified": False,
    }


__all__ = [
    "svc_admin_override_death_inquiry",
    "svc_admin_override_host_identity",
    "svc_admin_override_sheba_owner",
    "svc_list_pending_bank_cards",
    "svc_list_user_bank_cards",
]
