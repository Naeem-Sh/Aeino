"""CRUD layer for formula templates + versions."""

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .models import FormulaTemplate, FormulaVersion


async def crud_list_templates(db: AsyncSession) -> list[dict[str, object]]:
    versions_subq = (
        select(
            FormulaVersion.template_id,
            func.count(FormulaVersion.id).label("versions_count"),
        )
        .group_by(FormulaVersion.template_id)
        .subquery()
    )
    current_subq = (
        select(
            FormulaVersion.template_id,
            FormulaVersion.version_number.label("current_version_number"),
            FormulaVersion.expression.label("current_expression"),
        )
        .where(FormulaVersion.is_current.is_(True))
        .subquery()
    )
    stmt = (
        select(
            FormulaTemplate.id,
            FormulaTemplate.code,
            FormulaTemplate.label_fa,
            FormulaTemplate.description_fa,
            FormulaTemplate.is_active,
            FormulaTemplate.context_keys_json,
            versions_subq.c.versions_count,
            current_subq.c.current_version_number,
            current_subq.c.current_expression,
        )
        .outerjoin(versions_subq, versions_subq.c.template_id == FormulaTemplate.id)
        .outerjoin(current_subq, current_subq.c.template_id == FormulaTemplate.id)
        .order_by(FormulaTemplate.code)
        .limit(200)
    )
    rows = (await db.execute(stmt)).mappings().all()
    return [dict(r) for r in rows]


async def crud_get_template_by_code(db: AsyncSession, code: str) -> dict[str, object] | None:
    stmt = select(
        FormulaTemplate.id,
        FormulaTemplate.code,
        FormulaTemplate.label_fa,
        FormulaTemplate.description_fa,
        FormulaTemplate.is_active,
        FormulaTemplate.context_keys_json,
    ).where(FormulaTemplate.code == code)
    row = (await db.execute(stmt)).mappings().first()
    return dict(row) if row else None


async def crud_create_template(
    db: AsyncSession,
    code: str,
    label_fa: str,
    description_fa: str | None,
    context_keys: list[str],
) -> int:
    tpl = FormulaTemplate(
        code=code,
        label_fa=label_fa,
        description_fa=description_fa,
        is_active=True,
        context_keys_json=context_keys,
    )
    db.add(tpl)
    await db.flush()
    return int(tpl.id)


async def crud_update_template(
    db: AsyncSession,
    template_id: int,
    label_fa: str | None,
    description_fa: str | None,
    is_active: bool | None,
) -> bool:
    values: dict[str, object] = {}
    if label_fa is not None:
        values["label_fa"] = label_fa
    if description_fa is not None:
        values["description_fa"] = description_fa
    if is_active is not None:
        values["is_active"] = is_active
    if not values:
        return True
    result = await db.execute(
        update(FormulaTemplate).where(FormulaTemplate.id == template_id).values(**values)
    )
    return bool(result.rowcount)


async def crud_list_versions(db: AsyncSession, template_id: int) -> list[dict[str, object]]:
    stmt = (
        select(
            FormulaVersion.id,
            FormulaVersion.template_id,
            FormulaVersion.version_number,
            FormulaVersion.expression,
            FormulaVersion.notes,
            FormulaVersion.is_current,
            FormulaVersion.created_by_user_id,
            FormulaVersion.created_at,
        )
        .where(FormulaVersion.template_id == template_id)
        .order_by(FormulaVersion.version_number.desc())
        .limit(200)
    )
    rows = (await db.execute(stmt)).mappings().all()
    return [dict(r) for r in rows]


async def crud_get_current_version(
    db: AsyncSession, template_code: str
) -> dict[str, object] | None:
    stmt = (
        select(
            FormulaVersion.id,
            FormulaVersion.template_id,
            FormulaVersion.version_number,
            FormulaVersion.expression,
        )
        .join(FormulaTemplate, FormulaTemplate.id == FormulaVersion.template_id)
        .where(FormulaTemplate.code == template_code, FormulaVersion.is_current.is_(True))
    )
    row = (await db.execute(stmt)).mappings().first()
    return dict(row) if row else None


async def crud_create_version(
    db: AsyncSession,
    template_id: int,
    expression: str,
    notes: str | None,
    created_by: int,
    activate: bool,
) -> dict[str, object]:
    # Next version_number = max+1 (atomic via subquery)
    max_stmt = select(func.coalesce(func.max(FormulaVersion.version_number), 0)).where(
        FormulaVersion.template_id == template_id
    )
    next_num = int((await db.execute(max_stmt)).scalar_one()) + 1

    if activate:
        await db.execute(
            update(FormulaVersion)
            .where(FormulaVersion.template_id == template_id, FormulaVersion.is_current.is_(True))
            .values(is_current=False)
        )

    v = FormulaVersion(
        template_id=template_id,
        version_number=next_num,
        expression=expression,
        notes=notes,
        is_current=activate,
        created_by_user_id=created_by,
    )
    db.add(v)
    await db.flush()
    return {
        "id": int(v.id),
        "template_id": template_id,
        "version_number": next_num,
        "expression": expression,
        "notes": notes,
        "is_current": activate,
        "created_by_user_id": created_by,
        "created_at": v.created_at,
    }


async def crud_activate_version(db: AsyncSession, template_id: int, version_id: int) -> bool:
    """Activate one version, deactivate all others for the same template."""
    # Verify version belongs to template
    check = await db.execute(
        select(FormulaVersion.id).where(
            FormulaVersion.id == version_id, FormulaVersion.template_id == template_id
        )
    )
    if check.scalar_one_or_none() is None:
        return False
    await db.execute(
        update(FormulaVersion)
        .where(FormulaVersion.template_id == template_id)
        .values(is_current=False)
    )
    await db.execute(
        update(FormulaVersion).where(FormulaVersion.id == version_id).values(is_current=True)
    )
    return True
