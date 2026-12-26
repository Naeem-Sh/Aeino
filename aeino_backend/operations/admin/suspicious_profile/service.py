"""Suspicious-profile detection + the admin review surface.

The rule, in one sentence: a profile that settles more than one SEPARATE payment
into the same ceremony gets reported, and once it crosses the suspend threshold
the account is suspended automatically pending review.

Both thresholds are SYSTEM_SETTING rows (Configuration Discipline tier 1), so an
operator can retune the rule during a live event without a deploy.
"""

import logging
from typing import TYPE_CHECKING, Any

from sqlalchemy.ext.asyncio import AsyncSession

from errors import ErrorCode, app_error

from .crud import (
    crud_count_distinct_paid_payments,
    crud_count_open_flags,
    crud_get_flag,
    crud_list_flags,
    crud_mark_auto_suspended,
    crud_review_flag,
    crud_suspend_user_if_active,
    crud_upsert_flag,
)

if TYPE_CHECKING:
    from .schema import SuspiciousProfileReviewIn

logger = logging.getLogger(__name__)

# Fallbacks used only when the SYSTEM_SETTING row is missing (fresh DB seeded
# before this module shipped). The seeded values in system_setting/service.py
# are the real defaults.
_DEFAULT_REPORT_THRESHOLD = 2
_DEFAULT_SUSPEND_THRESHOLD = 5

SETTING_ENABLED = "risk.duplicate_payment_detection_enabled"
SETTING_REPORT_THRESHOLD = "risk.duplicate_payment_report_threshold"
SETTING_SUSPEND_THRESHOLD = "risk.duplicate_payment_suspend_threshold"
SETTING_AUTO_SUSPEND_ENABLED = "risk.duplicate_payment_auto_suspend_enabled"

# Stamped on User.suspended_reason so an admin opening the host-users page sees
# why the account froze without cross-referencing the risk report. It never
# carries the threshold: that page is readable without super_admin, and the
# cut-off is what a payer would tune their activity to stay under.
SUSPEND_REASON_TEMPLATE = (
    "تعلیق خودکار: {count} پرداخت جداگانه با یک پروفایل در مراسم #{ceremony_id} — در انتظار بررسی"
)

# Flag-row fields that only a super_admin may read: the rule's cut-offs, the same
# values the settings list withholds (risk.* in system_setting/service.py).
_SUPER_ADMIN_ONLY_FIELDS: tuple[str, ...] = ("report_threshold", "suspend_threshold")


async def _read_setting(db: AsyncSession, key: str) -> Any:
    from operations.admin.system_setting.crud import crud_get_setting

    row = await crud_get_setting(db, key)
    return None if row is None else row["value"]


async def _read_int_setting(db: AsyncSession, key: str, default: int) -> int:
    raw = await _read_setting(db, key)
    try:
        return int(raw)
    except (TypeError, ValueError):
        return default


async def _read_bool_setting(db: AsyncSession, key: str, default: bool) -> bool:
    raw = await _read_setting(db, key)
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, str):
        return raw.strip().lower() in ("true", "1", "yes")
    return default


# ─────────────── detection (called from the gift payment path) ───────────────


async def svc_evaluate_profile_after_payment(
    db: AsyncSession,
    *,
    user_id: int,
    ceremony_id: int,
    phone: str,
) -> dict[str, Any] | None:
    """Re-evaluate one profile against one ceremony after a payment settles.

    Returns a summary dict when a flag was raised or refreshed, ``None`` when the
    profile is still below the report threshold (the overwhelmingly common case:
    one guest, one payment).

    Called from the gift gateway-return handler. It re-counts from the ``gifts``
    table rather than incrementing a counter, so a duplicate gateway callback
    cannot inflate the tally — the count is always the truth in the DB.
    """
    if not await _read_bool_setting(db, SETTING_ENABLED, True):
        return None

    report_threshold = await _read_int_setting(
        db, SETTING_REPORT_THRESHOLD, _DEFAULT_REPORT_THRESHOLD
    )
    suspend_threshold = await _read_int_setting(
        db, SETTING_SUSPEND_THRESHOLD, _DEFAULT_SUSPEND_THRESHOLD
    )

    tally = await crud_count_distinct_paid_payments(db, user_id=user_id, ceremony_id=ceremony_id)
    payment_count = int(tally["payment_count"])
    if payment_count < report_threshold:
        return None

    flag = await crud_upsert_flag(
        db,
        user_id=user_id,
        ceremony_id=ceremony_id,
        phone=phone,
        payment_count=payment_count,
        total_paid_rial=int(tally["total_paid_rial"]),
        report_threshold=report_threshold,
        suspend_threshold=suspend_threshold,
    )
    flag_id = int(flag["id"])

    suspended_now = False
    auto_suspend_enabled = await _read_bool_setting(db, SETTING_AUTO_SUSPEND_ENABLED, True)
    if (
        auto_suspend_enabled
        and payment_count >= suspend_threshold
        and flag["auto_suspended_at"] is None
    ):
        reason = SUSPEND_REASON_TEMPLATE.format(count=payment_count, ceremony_id=ceremony_id)
        # If an admin already suspended this account for another reason we do not
        # overwrite their note, but the flag is still stamped: this rule is what
        # would have suspended them, and the report must say so.
        suspended_now = await crud_suspend_user_if_active(db, user_id=user_id, reason=reason)
        await crud_mark_auto_suspended(db, flag_id)
        logger.warning(
            "suspicious_profile_auto_suspend user=%s ceremony=%s payments=%s flag=%s",
            user_id,
            ceremony_id,
            payment_count,
            flag_id,
        )
    else:
        logger.info(
            "suspicious_profile_flagged user=%s ceremony=%s payments=%s",
            user_id,
            ceremony_id,
            payment_count,
        )

    return {
        "flag_id": flag_id,
        "payment_count": payment_count,
        "report_threshold": report_threshold,
        "suspend_threshold": suspend_threshold,
        "auto_suspended": suspended_now,
    }


# ─────────────── admin review surface ───────────────


async def svc_list_suspicious_profiles(
    db: AsyncSession,
    *,
    status: str | None,
    only_suspended: bool,
    q: str,
    page: int,
    page_size: int,
    is_super_admin: bool,
) -> tuple[list[dict[str, Any]], int, int]:
    """The report page. A reviewer without super_admin gets every flag but not the
    thresholds; ``payment_count`` and ``auto_suspended_at`` stay, because they are
    the evidence the review is decided on (they bound the cut-offs, never state them).
    """
    items, total = await crud_list_flags(
        db,
        status=status,
        only_suspended=only_suspended,
        q=q,
        page=page,
        page_size=page_size,
    )
    if not is_super_admin:
        for item in items:
            for field in _SUPER_ADMIN_ONLY_FIELDS:
                item[field] = None
    return items, total, await crud_count_open_flags(db)


async def svc_review_suspicious_profile(
    db: AsyncSession,
    *,
    flag_id: int,
    payload: "SuspiciousProfileReviewIn",
    admin_user_id: int,
) -> None:
    """Close a flag as dismissed or confirmed, optionally suspending the profile.

    Un-suspending a profile is deliberately NOT done here: that lives on the
    host-users page, which is the one place a suspension is lifted, so there is a
    single audited path back to an active account.
    """
    flag = await crud_get_flag(db, flag_id)
    if flag is None:
        raise app_error(404, ErrorCode.SUSPICIOUS_PROFILE_FLAG_NOT_FOUND)
    if flag["status"] != "open":
        raise app_error(409, ErrorCode.SUSPICIOUS_PROFILE_ALREADY_REVIEWED)

    if payload.suspend_user and payload.status == "confirmed":
        await crud_suspend_user_if_active(
            db,
            user_id=int(flag["user_id"]),
            reason=payload.note or "تعلیق دستی پس از بررسی گزارش پروفایل مشکوک",
        )

    await crud_review_flag(
        db,
        flag_id=flag_id,
        status=payload.status,
        reviewed_by_user_id=admin_user_id,
        note=payload.note,
    )
    await db.commit()
