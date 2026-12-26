"""Service layer for admin pricing management.

Writes the pricing keys as one group and reads them back through the same
resolver the gift flow uses, so the preview an operator sees on save is produced
by the code that will charge the guest — not by a second implementation of the
same arithmetic.
"""

import logging
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from operations.admin.system_setting.crud import crud_get_setting, crud_update_value
from operations.gift.commission import (
    COMMISSION_FORMULA_CODE,
    COMMISSION_MODE_SIMPLE,
    compute_simple_commission,
    svc_compute_commission,
    svc_get_commission_rule,
)

from .schema import PricingOut, PricingPreviewIn, PricingPreviewOut, PricingUpdate

logger = logging.getLogger(__name__)

# Payload field → SYSTEM_SETTING key. The single place the mapping is written
# down, so a renamed field cannot silently stop being persisted.
_FIELD_TO_KEY: dict[str, str] = {
    "commission_mode": "commission.mode",
    "commission_fixed_rial": "commission.fixed_rial",
    "commission_percent": "commission.percent",
    "commission_min_rial": "commission.min_rial",
    "commission_max_rial": "commission.max_rial",
    "gift_min_amount_rial": "gift.min_amount_rial",
    "gift_max_amount_rial": "gift.max_amount_rial",
    "refund_auto_approval_threshold_rial": "refund.auto_approval_threshold_rial",
}


async def _active_formula(db: AsyncSession) -> str | None:
    """The published commission expression, or None when there is none."""
    from operations.admin.formula.crud import crud_get_current_version

    current = await crud_get_current_version(db, COMMISSION_FORMULA_CODE)
    return str(current["expression"]) if current else None


async def svc_get_pricing(db: AsyncSession) -> PricingOut:
    """The whole rule as one object, plus whether formula mode has anything to run."""
    from operations.gift.service import _read_int_setting

    rule = await svc_get_commission_rule(db)
    expression = await _active_formula(db)
    return PricingOut(
        commission_mode=rule.mode,
        commission_fixed_rial=rule.fixed_rial,
        commission_percent=rule.percent,
        commission_min_rial=rule.min_rial,
        commission_max_rial=rule.max_rial,
        gift_min_amount_rial=await _read_int_setting(db, "gift.min_amount_rial", 100_000),
        gift_max_amount_rial=await _read_int_setting(db, "gift.max_amount_rial", 1_000_000_000),
        refund_auto_approval_threshold_rial=await _read_int_setting(
            db, "refund.auto_approval_threshold_rial", 5_000_000
        ),
        formula_active=expression is not None,
        formula_expression=expression,
    )


async def svc_update_pricing(
    db: AsyncSession, *, admin: dict[str, object], payload: PricingUpdate
) -> PricingOut:
    """Persist the whole rule, then audit-log what actually changed.

    Writes go through ``crud_update_value`` rather than ``svc_update_setting``
    because these keys are ``is_hidden`` — hidden means "not editable in the
    generic table", and this module is the dedicated editor that replaces it.
    Keys absent from the DB (a server seeded before this module) are created so
    a fresh save is never silently partial.
    """
    from operations.admin.system_setting.crud import crud_upsert_setting

    changes: dict[str, Any] = {}
    for field, key in _FIELD_TO_KEY.items():
        new_value = getattr(payload, field)
        existing = await crud_get_setting(db, key)
        if existing is None:
            await crud_upsert_setting(db, key, new_value)
            changes[key] = {"from": None, "to": new_value}
            continue
        if existing["value"] != new_value:
            await crud_update_value(db, key, new_value)
            changes[key] = {"from": existing["value"], "to": new_value}

    if changes:
        await _audit(admin, "pricing.updated", changes)
    return await svc_get_pricing(db)


async def svc_preview_pricing(db: AsyncSession, payload: PricingPreviewIn) -> PricingPreviewOut:
    """Price one amount under the saved rule, via the gift flow's own resolver.

    ``source`` reports which branch produced the figure. Formula mode that falls
    back to the simple rule is the case worth surfacing: the number looks
    plausible, so without this the operator has no way to notice their expression
    is not running.
    """
    rule = await svc_get_commission_rule(db)
    commission = await svc_compute_commission(
        db,
        rule=rule,
        amount=payload.amount_rial,
        ceremony_type=payload.ceremony_type,
        is_proxy_gift=payload.is_proxy_gift,
    )
    if rule.mode == COMMISSION_MODE_SIMPLE:
        source = "simple"
    elif (
        commission == compute_simple_commission(rule, payload.amount_rial)
        and (await _active_formula(db)) is None
    ):
        source = "formula_fallback"
    else:
        source = "formula"
    return PricingPreviewOut(
        amount_rial=payload.amount_rial,
        commission_rial=commission,
        total_rial=payload.amount_rial + commission,
        source=source,
    )


async def _audit(admin: dict[str, object], action: str, metadata: dict[str, Any]) -> None:
    """Best-effort AUDIT_LOG hook — never lets a logging failure break the save."""
    try:
        from operations.admin.audit.writer import record_admin_action

        await record_admin_action(
            actor_user_id=int(str(admin["id"])),
            actor_role=str(admin.get("role")),
            action=action,
            resource_type="pricing",
            resource_id=None,
            metadata=metadata,
        )
    except Exception as err:  # pragma: no cover — defensive
        logger.warning("audit enqueue failed for %s: %s", action, err)
