"""Service layer for admin invitation-pricing management.

Writes the two settings that decide what a host pays to send guest invitations,
then reads them back through the same resolver the host's send screen uses, so
the preview an operator sees on save is produced by the code that will charge
the host — not by a second implementation of the same arithmetic.

Reworked 1405/06/01: the price is now a flat amount per recipient
(``invitation.per_recipient_fee_rial``) times the pending guest count. The old
package catalogue and per-order base fee are gone; ``max_attempts`` stays as the
internal retry cap.

Mirrors ``operations.admin.pricing`` deliberately: same group-write contract,
same audit shape, same "preview runs the saved rule" rule.
"""

import logging
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from operations.admin.system_setting.crud import crud_get_setting, crud_update_value
from operations.invitation.constants import (
    SETTING_MAX_ATTEMPTS,
    SETTING_PER_RECIPIENT_FEE,
)
from operations.invitation.pricing import read_pricing

from .schema import (
    InvitationPricingOut,
    InvitationPricingUpdate,
)

logger = logging.getLogger(__name__)

# Payload field → SYSTEM_SETTING key. The single place the mapping is written
# down, so a renamed field cannot silently stop being persisted.
_FIELD_TO_KEY: dict[str, str] = {
    "per_recipient_fee_rial": SETTING_PER_RECIPIENT_FEE,
    "max_attempts": SETTING_MAX_ATTEMPTS,
}

# Mirrors the seed in ``admin/system_setting/service.py`` so a key created here
# on a server seeded before this rework carries the same panel metadata.
_KEY_META: dict[str, tuple[str, str, str]] = {
    SETTING_PER_RECIPIENT_FEE: (
        "هزینه‌ی ارسال دعوت‌نامه به‌ازای هر نفر (ریال)",
        "مبلغ ثابتی که به‌ازای هر مخاطبِ ثبت‌شده دریافت می‌شود؛ کل مبلغ سفارش برابرِ "
        "این عدد ضربدر تعداد نفراتِ ارسال‌نشده است",
        "int",
    ),
    SETTING_MAX_ATTEMPTS: (
        "سقف تلاش ارسال به هر مخاطب",
        "اگر پیامک به مخاطبی نرسد، سامانه تا این تعداد دوباره تلاش می‌کند — یک محافظِ "
        "داخلیِ اطمینان از رسیدن پیام، نه انتخابِ میزبان",
        "int",
    ),
}


async def svc_get_invitation_pricing(db: AsyncSession) -> InvitationPricingOut:
    per_recipient_fee, max_attempts = await read_pricing(db)
    return InvitationPricingOut(
        per_recipient_fee_rial=per_recipient_fee,
        max_attempts=max_attempts,
    )


async def svc_update_invitation_pricing(
    db: AsyncSession, *, admin: dict[str, object], payload: InvitationPricingUpdate
) -> InvitationPricingOut:
    """Persist both settings, then audit-log what actually changed.

    Writes go through ``crud_update_value`` rather than ``svc_update_setting``
    because these keys are ``is_hidden`` — hidden means "not editable in the
    generic table", and this module is the dedicated editor that replaces it.
    Keys absent from the DB (a server seeded before this rework) are created so
    a fresh save is never silently partial.
    """
    from operations.admin.system_setting.crud import crud_upsert_setting

    changes: dict[str, Any] = {}
    for field, key in _FIELD_TO_KEY.items():
        new_value = getattr(payload, field)
        existing = await crud_get_setting(db, key)
        if existing is None:
            label, description, value_type = _KEY_META[key]
            await crud_upsert_setting(
                db, key, new_value, label, description, value_type, True, True
            )
            changes[key] = {"from": None, "to": new_value}
            continue
        if existing["value"] != new_value:
            await crud_update_value(db, key, new_value)
            changes[key] = {"from": existing["value"], "to": new_value}

    if changes:
        await _audit(admin, "invitation_pricing.updated", changes)
    return await svc_get_invitation_pricing(db)


async def _audit(admin: dict[str, object], action: str, metadata: dict[str, Any]) -> None:
    """Best-effort AUDIT_LOG hook — never lets a logging failure break the save."""
    try:
        from operations.admin.audit.writer import record_admin_action

        await record_admin_action(
            actor_user_id=int(str(admin["id"])),
            actor_role=str(admin.get("role")),
            action=action,
            resource_type="invitation_pricing",
            resource_id=None,
            metadata=metadata,
        )
    except Exception as err:  # pragma: no cover — defensive
        logger.warning("audit enqueue failed for %s: %s", action, err)
