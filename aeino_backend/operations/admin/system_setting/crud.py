"""CRUD layer for system settings."""

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .models import SystemSetting


async def crud_list_settings(
    db: AsyncSession,
    *,
    include_super_admin_only: bool,
    super_admin_only_prefixes: tuple[str, ...] = (),
) -> list[dict[str, object]]:
    """List every setting the admin panel may show — hidden rows excluded.

    A hidden row still exists and keeps its value; it is simply not part of the
    editable surface any more (see SystemSetting.is_hidden).

    With ``include_super_admin_only=False`` the restricted rows are filtered in
    SQL, so their values never leave the database: every row flagged
    ``is_super_admin_only`` and every key under ``super_admin_only_prefixes``,
    whatever its flag says.
    """
    stmt = (
        select(
            SystemSetting.id,
            SystemSetting.key,
            SystemSetting.value,
            SystemSetting.label_fa,
            SystemSetting.description_fa,
            SystemSetting.value_type,
            SystemSetting.is_super_admin_only,
            SystemSetting.is_locked,
            SystemSetting.updated_at,
        )
        .where(SystemSetting.is_hidden.is_(False))
        .order_by(SystemSetting.key)
        .limit(500)
    )
    if not include_super_admin_only:
        stmt = stmt.where(SystemSetting.is_super_admin_only.is_(False))
        for prefix in super_admin_only_prefixes:
            stmt = stmt.where(~SystemSetting.key.startswith(prefix))
    rows = (await db.execute(stmt)).mappings().all()
    return [dict(r) for r in rows]


async def crud_keys_flagged_open(db: AsyncSession, keys: list[str]) -> set[str]:
    """The subset of ``keys`` whose row exists and is flagged ``is_super_admin_only = false``."""
    if not keys:
        return set()
    stmt = select(SystemSetting.key).where(
        SystemSetting.key.in_(keys), SystemSetting.is_super_admin_only.is_(False)
    )
    return set((await db.execute(stmt)).scalars().all())


async def crud_get_setting(db: AsyncSession, key: str) -> dict[str, object] | None:
    """Fetch one setting by key, hidden or not.

    Deliberately unfiltered: internal readers (``_read_int_setting`` and friends)
    must keep resolving a value regardless of panel visibility. Callers that
    represent the admin surface check ``is_hidden`` themselves.
    """
    stmt = select(
        SystemSetting.id,
        SystemSetting.key,
        SystemSetting.value,
        SystemSetting.value_type,
        SystemSetting.is_super_admin_only,
        SystemSetting.is_locked,
        SystemSetting.is_hidden,
    ).where(SystemSetting.key == key)
    row = (await db.execute(stmt)).mappings().first()
    return dict(row) if row else None


async def crud_set_hidden(db: AsyncSession, keys: list[str], hidden: bool) -> int:
    """Flip is_hidden on the given keys. Returns the number of rows changed.

    Only touches rows whose flag differs, so a redeploy that re-runs the seed
    reports 0 instead of re-stamping every row.
    """
    if not keys:
        return 0
    res = await db.execute(
        update(SystemSetting)
        .where(SystemSetting.key.in_(keys))
        .where(SystemSetting.is_hidden.is_(not hidden))
        .values(is_hidden=hidden)
    )
    return int(res.rowcount or 0)


async def crud_list_settings_by_prefix(db: AsyncSession, prefix: str) -> list[dict[str, object]]:
    """Key + value for every setting whose key starts with ``prefix``, hidden or not.

    Used by retirement paths that must read a value before dropping its row; the
    panel's own listing is :func:`crud_list_settings`.
    """
    stmt = (
        select(SystemSetting.key, SystemSetting.value)
        .where(SystemSetting.key.startswith(prefix))
        .order_by(SystemSetting.key)
    )
    rows = (await db.execute(stmt)).mappings().all()
    return [dict(r) for r in rows]


async def crud_delete_settings(db: AsyncSession, keys: list[str]) -> int:
    """Hard-delete the given setting rows. Returns the number deleted."""
    if not keys:
        return 0
    res = await db.execute(delete(SystemSetting).where(SystemSetting.key.in_(keys)))
    return int(res.rowcount or 0)


async def crud_delete_settings_by_prefix(db: AsyncSession, prefix: str) -> int:
    """Hard-delete every setting whose key starts with ``prefix``. Returns the count.

    Prefix form because the retired ``legal.text_<version>`` family grew one row
    per seeded template, so its members are not known up front.
    """
    res = await db.execute(delete(SystemSetting).where(SystemSetting.key.startswith(prefix)))
    return int(res.rowcount or 0)


async def crud_upsert_setting(
    db: AsyncSession,
    key: str,
    value: object,
    label_fa: str | None = None,
    description_fa: str | None = None,
    value_type: str | None = None,
    is_super_admin_only: bool | None = None,
    is_hidden: bool | None = None,
) -> None:
    """Insert or update one setting.

    ``is_hidden`` is for keys that have a dedicated editor elsewhere (the
    ceremony palettes, for one) and must not also appear in the generic settings
    table. Left as ``None`` the flag is never touched, so an ordinary upsert
    cannot un-hide a row by accident — un-hiding stays a deliberate act.
    """
    existing = await crud_get_setting(db, key)
    if existing is None:
        s = SystemSetting(
            key=key,
            value=value,
            label_fa=label_fa or key,
            description_fa=description_fa,
            value_type=value_type or "string",
            is_super_admin_only=is_super_admin_only if is_super_admin_only is not None else True,
            is_hidden=is_hidden if is_hidden is not None else False,
        )
        db.add(s)
        await db.flush()
        return
    values: dict[str, object] = {"value": value}
    if label_fa is not None:
        values["label_fa"] = label_fa
    if description_fa is not None:
        values["description_fa"] = description_fa
    if value_type is not None:
        values["value_type"] = value_type
    if is_hidden is not None:
        values["is_hidden"] = is_hidden
    await db.execute(update(SystemSetting).where(SystemSetting.key == key).values(**values))


async def crud_update_value(db: AsyncSession, key: str, value: object) -> bool:
    res = await db.execute(
        update(SystemSetting).where(SystemSetting.key == key).values(value=value)
    )
    return bool(res.rowcount)
