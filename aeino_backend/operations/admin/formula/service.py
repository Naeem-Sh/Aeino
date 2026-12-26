"""Service layer for formula management."""

from typing import TYPE_CHECKING, Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from errors import ErrorCode, app_error

from .crud import (
    crud_activate_version,
    crud_create_template,
    crud_create_version,
    crud_get_current_version,
    crud_get_template_by_code,
    crud_list_templates,
    crud_list_versions,
    crud_update_template,
)
from .engine import (
    ALL_CONTEXTS,
    FormulaError,
    context_keys,
    default_sample_for_context,
    evaluate_formula,
    validate_formula,
)

if TYPE_CHECKING:
    from .schema import (
        FormulaPreviewIn,
        FormulaTemplateCreate,
        FormulaTemplateUpdate,
        FormulaVersionCreate,
    )


# ─────────────── Templates ───────────────


async def svc_list_templates(db: AsyncSession) -> list[dict[str, Any]]:
    rows = await crud_list_templates(db)
    # Inject runtime context_keys from engine (DB column is for display only)
    for r in rows:
        r["context_keys"] = context_keys(str(r["code"]))
    return rows


async def svc_create_template(db: AsyncSession, payload: "FormulaTemplateCreate") -> dict[str, Any]:
    if await crud_get_template_by_code(db, payload.code):
        raise app_error(409, ErrorCode.FORMULA_CODE_TAKEN)
    ctx = context_keys(payload.code)
    if not ctx:
        # Reject codes the engine does not recognise — engine.ALL_CONTEXTS is the gate.
        raise app_error(400, ErrorCode.VALIDATION, reason="unknown template code")
    try:
        tid = await crud_create_template(
            db, payload.code, payload.label_fa, payload.description_fa, ctx
        )
    except IntegrityError as err:
        raise app_error(409, ErrorCode.FORMULA_CODE_TAKEN) from err
    return {"id": tid, "code": payload.code, "label_fa": payload.label_fa, "context_keys": ctx}


async def svc_update_template(
    db: AsyncSession, template_id: int, payload: "FormulaTemplateUpdate"
) -> None:
    ok = await crud_update_template(
        db, template_id, payload.label_fa, payload.description_fa, payload.is_active
    )
    if not ok:
        raise app_error(404, ErrorCode.FORMULA_NOT_FOUND)


# ─────────────── Versions ───────────────


async def svc_list_versions(db: AsyncSession, template_id: int) -> list[dict[str, Any]]:
    return await crud_list_versions(db, template_id)


async def svc_create_version(
    db: AsyncSession,
    template_id: int,
    payload: "FormulaVersionCreate",
    created_by: int,
) -> dict[str, Any]:
    # Look up template to know its context
    stmt_row = await db.execute(  # orm2: ignore — dict-form params to execute() are safe bindparams
        __import__("sqlalchemy").text("SELECT code FROM formula_templates WHERE id = :id"),
        {"id": template_id},
    )
    row = stmt_row.first()
    if not row:
        raise app_error(404, ErrorCode.FORMULA_NOT_FOUND)
    code = str(row[0])

    # Validate before saving — broken formulas never enter the DB.
    try:
        validate_formula(payload.expression, context_keys(code))
    except FormulaError as exc:
        raise app_error(400, exc.code, message=str(exc)) from exc

    return await crud_create_version(
        db, template_id, payload.expression, payload.notes, created_by, payload.activate_immediately
    )


async def svc_activate_version(db: AsyncSession, template_id: int, version_id: int) -> None:
    ok = await crud_activate_version(db, template_id, version_id)
    if not ok:
        raise app_error(404, ErrorCode.FORMULA_VERSION_NOT_FOUND)


# ─────────────── Preview ───────────────


async def svc_preview(payload: "FormulaPreviewIn") -> dict[str, Any]:
    """Validate + evaluate a candidate expression without saving."""
    code = payload.template_code
    if code not in ALL_CONTEXTS:
        return {
            "ok": False,
            "result": None,
            "error_code": ErrorCode.VALIDATION.value,
            "error_detail": f"unknown template code: {code}",
            "variables_used": {},
        }

    vars_used = {**default_sample_for_context(code), **(payload.variables or {})}
    try:
        validate_formula(payload.expression, vars_used.keys())
        result = evaluate_formula(payload.expression, vars_used)
    except FormulaError as exc:
        return {
            "ok": False,
            "result": None,
            "error_code": exc.code.value,
            "error_detail": str(exc),
            "variables_used": vars_used,
        }
    return {"ok": True, "result": result, "variables_used": vars_used}


# ─────────────── Runtime evaluation ───────────────


async def svc_eval_active(
    db: AsyncSession,
    template_code: str,
    variables: dict[str, Any],
    fallback: Any = None,
) -> Any:
    """Find the active version of a template and evaluate it.

    Used by the rest of the system (e.g. payment module) to compute commission.
    Returns `fallback` if no active version exists or evaluation fails.
    """
    current = await crud_get_current_version(db, template_code)
    if not current:
        return fallback
    try:
        return evaluate_formula(str(current["expression"]), variables)
    except FormulaError:
        return fallback


# ─────────────── Seed defaults ───────────────


# Only templates something actually evaluates are seeded. `gift.suggested_amount`
# was seeded for two years with no consumer: it rendered as an editable formula
# in the admin panel, and changing it did nothing anywhere. Its context stays in
# the engine so an existing row still renders, but a fresh install no longer
# grows a knob that is not wired to anything.
#
# `invitation.fee` was removed for the same reason (1405/06/01): invitation
# pricing became a flat per-recipient amount with no formula path, so the seeded
# `base_fee + packages_price` version priced every send at zero once those
# variables stopped existing. Its context stays in the engine so an existing row
# still renders; nothing evaluates it any more.
_DEFAULT_TEMPLATES: list[tuple[str, str, str, str]] = [
    # (code, label_fa, description_fa, default_expression)
    (
        "commission.gift",
        "کارمزد هدیه",
        "محاسبه‌ی کارمزد آیینو از هر هدیه (به ریال). متغیرها: amount, ceremony_type, host_tier, gift_count_today, is_proxy_gift.",  # noqa: E501
        # Mirrors the simple rule's shipped default (commission.fixed_rial), so
        # switching to formula mode does not change pricing until the operator
        # edits the expression.
        "5000",
    ),
]


async def svc_seed_default_templates(db: AsyncSession, super_admin_id: int) -> int:
    """Idempotent: ensure default templates + an initial active version exist."""
    inserted = 0
    for code, label, desc, expr in _DEFAULT_TEMPLATES:
        existing = await crud_get_template_by_code(db, code)
        if existing is None:
            tid = await crud_create_template(db, code, label, desc, context_keys(code))
            await crud_create_version(
                db,
                template_id=tid,
                expression=expr,
                notes="seed",
                created_by=super_admin_id,
                activate=True,
            )
            inserted += 1
    return inserted
