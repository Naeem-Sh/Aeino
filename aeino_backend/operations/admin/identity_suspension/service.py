"""Applying, reading and lifting identity suspensions.

The write path is driven from one place — the «تعلیق» dialog on the admin
ceremony table — and fans out to at most four identifiers:

  * the host's national id           (``suspend_host_national_id``)
  * the principal characters' ids    (``suspend_beneficiary_national_ids``, 0-2)
  * the host's phone                 (``suspend_host_phone``)

The read path is the enforcement helpers at the bottom, imported by the auth and
ceremony modules. They are the whole point of the table: a row nobody checks is
a note, not a suspension.
"""

import logging
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from errors import ErrorCode, app_error

from .crud import (
    crud_any_active,
    crud_create,
    crud_find_active,
    crud_find_user_by_national_id,
    crud_get,
    crud_lift,
    crud_list_for_ceremony,
    crud_suspend_user_if_active,
    crud_unsuspend_user,
)
from .models import (
    ORIGIN_BENEFICIARY_NATIONAL_ID,
    ORIGIN_HOST_NATIONAL_ID,
    ORIGIN_HOST_PHONE,
    SUBJECT_NATIONAL_ID,
    SUBJECT_PHONE,
)
from .schema import (
    CeremonySuspendIn,
    CeremonySuspensionStateOut,
    LiftSuspensionIn,
    SuspensionAppliedOut,
    SuspensionItem,
)

logger = logging.getLogger(__name__)

# Stamped on User.suspended_reason so the host-users page and the support desk
# can read why an account froze without opening the ceremony surface.
_ACCOUNT_SUSPEND_REASON = "تعلیق از سمت مراسم #{ceremony_id}: {reason}"
# Written onto the reports that this suspension answers.
_REPORT_RESOLUTION_NOTE = "با اعمال تعلیق روی مراسم بسته شد: {reason}"


def _item(row: Any) -> SuspensionItem:
    return SuspensionItem(**dict(row))


async def svc_get_ceremony_suspension_state(
    db: AsyncSession, ceremony_id: int
) -> CeremonySuspensionStateOut:
    from operations.admin.host_ceremonies.crud import crud_get_ceremony_identifiers

    identifiers = await crud_get_ceremony_identifiers(db, ceremony_id)
    if identifiers is None:
        raise app_error(404, ErrorCode.CEREMONY_NOT_FOUND)

    rows = await crud_list_for_ceremony(db, ceremony_id)

    host_nid = identifiers["host_national_id"]
    host_phone = identifiers["host_phone"]
    beneficiary_nids = [
        nid
        for nid in (
            identifiers["beneficiary_primary_national_id"],
            identifiers["beneficiary_secondary_national_id"],
        )
        if nid
    ]

    return CeremonySuspensionStateOut(
        ceremony_id=ceremony_id,
        items=[_item(r) for r in rows],
        host_national_id_suspended=bool(host_nid)
        and await crud_any_active(db, SUBJECT_NATIONAL_ID, [str(host_nid)]),
        beneficiary_national_ids_suspended=bool(beneficiary_nids)
        and await crud_any_active(db, SUBJECT_NATIONAL_ID, [str(n) for n in beneficiary_nids]),
        host_phone_suspended=bool(host_phone)
        and await crud_any_active(db, SUBJECT_PHONE, [str(host_phone)]),
    )


async def svc_suspend_from_ceremony(
    db: AsyncSession,
    *,
    ceremony_id: int,
    payload: CeremonySuspendIn,
    admin_user_id: int,
) -> SuspensionAppliedOut:
    """Apply the operator's selection. Idempotent per identifier.

    Nothing here is all-or-nothing on purpose: an operator who ticks all three
    boxes on a ceremony whose type has no principal-character national IDs still
    gets the host blocked, and the untouched selection comes back in ``skipped``
    so the UI can say which of the three actually took effect.
    """
    if not (
        payload.suspend_host_national_id
        or payload.suspend_beneficiary_national_ids
        or payload.suspend_host_phone
    ):
        raise app_error(400, ErrorCode.IDENTITY_SUSPENSION_NOTHING_SELECTED)

    from operations.admin.host_ceremonies.crud import crud_get_ceremony_identifiers

    identifiers = await crud_get_ceremony_identifiers(db, ceremony_id)
    if identifiers is None:
        raise app_error(404, ErrorCode.CEREMONY_NOT_FOUND)

    now = datetime.now(tz=UTC)
    host_user_id = int(identifiers["host_user_id"])
    created: list[SuspensionItem] = []
    skipped: list[str] = []
    account_suspended = False

    async def _apply(
        *, subject_type: str, subject_value: str, origin: str, user_id: int | None
    ) -> None:
        nonlocal account_suspended
        if await crud_find_active(db, subject_type, subject_value) is not None:
            skipped.append(f"{origin}:already_suspended")
            return
        froze = False
        if user_id is not None:
            froze = await crud_suspend_user_if_active(
                db,
                user_id=user_id,
                reason=_ACCOUNT_SUSPEND_REASON.format(
                    ceremony_id=ceremony_id, reason=payload.reason
                ),
                now=now,
            )
            account_suspended = account_suspended or froze
        row = await crud_create(
            db,
            subject_type=subject_type,
            subject_value=subject_value,
            origin=origin,
            ceremony_id=ceremony_id,
            user_id=user_id,
            reason=payload.reason,
            created_by_user_id=admin_user_id,
            froze_account=froze,
        )
        created.append(
            SuspensionItem(
                id=int(row.id),
                subject_type=subject_type,
                subject_value=subject_value,
                origin=origin,
                reason=payload.reason,
                user_id=user_id,
                froze_account=froze,
                # `now`, not `row.created_at`: created_at carries a server
                # default, so after a flush the attribute is expired and reading
                # it would fire a lazy SELECT — which in an async session raises
                # rather than silently loading. The two differ by microseconds.
                created_at=now,
            )
        )

    # ── host national id ──
    if payload.suspend_host_national_id:
        host_nid = identifiers["host_national_id"]
        if not host_nid:
            skipped.append(f"{ORIGIN_HOST_NATIONAL_ID}:no_value")
        else:
            await _apply(
                subject_type=SUBJECT_NATIONAL_ID,
                subject_value=str(host_nid),
                origin=ORIGIN_HOST_NATIONAL_ID,
                user_id=host_user_id,
            )

    # ── principal characters' national ids ──
    if payload.suspend_beneficiary_national_ids:
        nids = [
            str(nid)
            for nid in (
                identifiers["beneficiary_primary_national_id"],
                identifiers["beneficiary_secondary_national_id"],
            )
            if nid
        ]
        if not nids:
            skipped.append(f"{ORIGIN_BENEFICIARY_NATIONAL_ID}:no_value")
        for nid in nids:
            # A principal character is usually not an account holder, but they
            # can be — a bride who hosts her own ceremonies, say. Freezing that
            # account is the same call the host branch makes.
            owner = await crud_find_user_by_national_id(db, nid)
            await _apply(
                subject_type=SUBJECT_NATIONAL_ID,
                subject_value=nid,
                origin=ORIGIN_BENEFICIARY_NATIONAL_ID,
                user_id=int(owner["id"]) if owner else None,
            )

    # ── host phone ──
    if payload.suspend_host_phone:
        host_phone = identifiers["host_phone"]
        if not host_phone:
            skipped.append(f"{ORIGIN_HOST_PHONE}:no_value")
        else:
            await _apply(
                subject_type=SUBJECT_PHONE,
                subject_value=str(host_phone),
                origin=ORIGIN_HOST_PHONE,
                user_id=host_user_id,
            )

    # The suspension IS the answer to whatever was reported here; leaving those
    # reports open would keep the alarm lit on a ceremony already dealt with.
    reports_resolved = 0
    if created:
        from operations.ceremony_report.crud import crud_mark_ceremony_reports_resolved

        reports_resolved = await crud_mark_ceremony_reports_resolved(
            db,
            ceremony_id=ceremony_id,
            reviewed_by_user_id=admin_user_id,
            note=_REPORT_RESOLUTION_NOTE.format(reason=payload.reason),
            now=now,
        )

    await db.commit()

    logger.warning(
        "identity_suspension_applied ceremony=%s admin=%s created=%s skipped=%s",
        ceremony_id,
        admin_user_id,
        [c.subject_type for c in created],
        skipped,
    )

    return SuspensionAppliedOut(
        ceremony_id=ceremony_id,
        created=created,
        skipped=skipped,
        host_account_suspended=account_suspended,
        reports_resolved=reports_resolved,
    )


async def svc_lift_suspension(
    db: AsyncSession,
    *,
    suspension_id: int,
    payload: LiftSuspensionIn,
    admin_user_id: int,
) -> None:
    row = await crud_get(db, suspension_id)
    if row is None or row["lifted_at"] is not None:
        raise app_error(404, ErrorCode.IDENTITY_SUSPENSION_NOT_FOUND)

    now = datetime.now(tz=UTC)
    await crud_lift(
        db,
        suspension_id=suspension_id,
        lifted_by_user_id=admin_user_id,
        lift_reason=payload.reason,
        now=now,
    )

    # Thaw the account only when this row is what froze it. If the account was
    # already suspended for something else, that suspension is still standing
    # and is lifted from the host-users page, which is where account-level
    # suspension has always been reversed.
    if row["froze_account"] and row["user_id"] is not None:
        await crud_unsuspend_user(db, int(row["user_id"]))

    await db.commit()
    logger.warning(
        "identity_suspension_lifted id=%s admin=%s thawed_account=%s",
        suspension_id,
        admin_user_id,
        bool(row["froze_account"]),
    )


# ─── enforcement — imported by auth and ceremony ─────────────────────────────


async def assert_phone_not_suspended(db: AsyncSession, phone: str) -> None:
    """Refuse an OTP for a blocked number.

    Called before a code is generated, not after: the point is that a suspended
    person never receives an SMS, so the block costs nothing to enforce and
    leaks nothing beyond «this number cannot sign in».
    """
    if await crud_find_active(db, SUBJECT_PHONE, phone) is not None:
        raise app_error(403, ErrorCode.ACCOUNT_SUSPENDED)


async def assert_national_id_not_suspended(db: AsyncSession, national_id: str) -> None:
    """Refuse host-identity verification under a blocked national id."""
    if await crud_find_active(db, SUBJECT_NATIONAL_ID, national_id) is not None:
        raise app_error(403, ErrorCode.IDENTITY_NATIONAL_ID_SUSPENDED)


async def assert_beneficiary_nids_not_suspended(db: AsyncSession, national_ids: list[str]) -> None:
    """Refuse a ceremony that names a blocked person as a principal character."""
    values = [nid for nid in national_ids if nid]
    if values and await crud_any_active(db, SUBJECT_NATIONAL_ID, values):
        raise app_error(403, ErrorCode.IDENTITY_BENEFICIARY_SUSPENDED)
