"""CRUD layer for site_content."""

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .models import SiteContent


async def crud_list_all(db: AsyncSession):
    stmt = select(
        SiteContent.key,
        SiteContent.page,
        SiteContent.section,
        SiteContent.context,
        SiteContent.is_shared,
        SiteContent.label_fa,
        SiteContent.value_fa,
        SiteContent.sort_order,
        SiteContent.updated_at,
    ).order_by(SiteContent.page, SiteContent.section, SiteContent.sort_order, SiteContent.key)
    return (await db.execute(stmt)).mappings().all()


async def crud_all_values(db: AsyncSession):
    """Flat key→value pairs for the public payload."""
    stmt = select(SiteContent.key, SiteContent.value_fa)
    return (await db.execute(stmt)).mappings().all()


async def crud_get(db: AsyncSession, key: str):
    stmt = select(SiteContent.key, SiteContent.value_fa).where(SiteContent.key == key)
    return (await db.execute(stmt)).mappings().first()


async def crud_update_value(db: AsyncSession, key: str, value_fa: str, updated_by_user_id: int):
    stmt = (
        update(SiteContent)
        .where(SiteContent.key == key)
        .values(value_fa=value_fa, updated_by_user_id=updated_by_user_id)
    )
    result = await db.execute(stmt)
    return result.rowcount


async def crud_backfill_value(db: AsyncSession, key: str, value_fa: str):
    """Legacy carry-over write — only rows no admin has edited in Content Studio.

    Two guards, both load-bearing:
      * ``updated_by_user_id IS NULL`` — a Content Studio edit always outranks a
        pre-migration value, so a row a human has already fixed is never
        rewritten by a redeploy.
      * the stored ``value_fa`` differing from the incoming one — makes a second
        run a no-op instead of a rewrite, so the reported count is 0 on an
        already-migrated DB.

    ``updated_by_user_id`` is deliberately left NULL: no admin made this edit,
    and stamping one would make the row look hand-edited to the guard above.
    """
    stmt = (
        update(SiteContent)
        .where(
            SiteContent.key == key,
            SiteContent.updated_by_user_id.is_(None),
            SiteContent.value_fa != value_fa,
        )
        .values(value_fa=value_fa)
    )
    result = await db.execute(stmt)
    return result.rowcount


async def crud_replace_untouched_default(
    db: AsyncSession, key: str, old_value: str, new_value: str
):
    """Rewrite one row only if it still holds the exact superseded default.

    The seed is insert-if-absent, so a key whose shipped default changes after
    the DB was seeded keeps the old copy forever. Matching on the old value (and
    on ``updated_by_user_id IS NULL``, same as the legacy carry-over above)
    means an admin's Content Studio edit — or any other divergence — is never
    clobbered: only untouched, verbatim-default rows move.
    """
    stmt = (
        update(SiteContent)
        .where(
            SiteContent.key == key,
            SiteContent.updated_by_user_id.is_(None),
            SiteContent.value_fa == old_value,
        )
        .values(value_fa=new_value)
    )
    result = await db.execute(stmt)
    return result.rowcount


async def crud_insert_if_absent(db: AsyncSession, row: dict):
    """Seed helper — insert one row only when its key is not present yet."""
    existing = await crud_get(db, row["key"])
    if existing is not None:
        return False
    db.add(SiteContent(**row))
    return True
