"""Business logic for the site_content module.

Three concerns:
  * ``svc_seed_site_content`` — idempotent seed from the canonical registry
    (``SITE_CONTENT_SEED``). Runs at migrate time; existing keys are left
    untouched so an admin edit is never overwritten by a redeploy.
  * ``svc_backfill_from_system_settings`` — one-time carry-over of the copy an
    operator had edited in the old Settings panel, for a DB seeded before the
    move. Also idempotent, and never overrides a Content Studio edit.
  * ``svc_list_content`` — full metadata set for the admin Content Studio.
  * ``svc_public_content`` — flat key→value map the public frontend merges over
    its fallback registry.
  * ``svc_update_content`` — admin edit of a single value, audit-logged.
"""

import logging

from sqlalchemy.ext.asyncio import AsyncSession

from errors import ErrorCode, app_error
from redis_cache import cache_delete, cache_get, cache_set
from settings import settings

from .crud import (
    crud_all_values,
    crud_backfill_value,
    crud_insert_if_absent,
    crud_list_all,
    crud_replace_untouched_default,
    crud_update_value,
)
from .schema import (
    SiteContentItem,
    SiteContentListOut,
    SiteContentPublicOut,
)
from .seed_data import SITE_CONTENT_SEED

logger = logging.getLogger(__name__)

# Canonical page order for the admin nav — pages appear in this order, then any
# page not listed here is appended alphabetically. "shared" always comes last.
_PAGE_ORDER = [
    "landing",
    "join",
    "login",
    "otp",
    "ceremony",
    "gift_form",
    "ceremony_confirm",
    "gift_result",
    "gift_receipt",
    "privacy",
    "shared",
]

# The public map is the whole table, served unauthenticated on every guest page
# load. It meets the caching criteria exactly — identical for every caller, read
# constantly, written only by an admin — and leaving it uncached turns an
# anonymous GET into a full-table read, which is the cheapest amplification
# vector this surface has. Same pattern and TTL source as theme:css.
_PUBLIC_CACHE_KEY = "site_content:public"


async def svc_seed_site_content(db: AsyncSession) -> int:
    """Idempotent — ensure every canonical content key exists. Returns new count."""
    inserted = 0
    for idx, (key, page, section, context, is_shared, label_fa, value_fa) in enumerate(
        SITE_CONTENT_SEED
    ):
        added = await crud_insert_if_absent(
            db,
            {
                "key": key,
                "page": page,
                "section": section,
                "context": context,
                "is_shared": is_shared,
                "label_fa": label_fa,
                "value_fa": value_fa,
                "sort_order": idx,
            },
        )
        inserted += int(added)
    return inserted


# Keys whose shipped default changed *after* the registry was already seeded.
# ``svc_seed_site_content`` is insert-if-absent, so without this an existing DB
# renders the superseded copy forever while a fresh install renders the new one.
# Entries are ``(key, superseded_default)``; the replacement is whatever the
# registry ships today, and only rows still holding the old text verbatim (and
# never touched in Content Studio) are rewritten.
_SUPERSEDED_DEFAULTS: tuple[tuple[str, str], ...] = (
    # The host now types a free-form span («از ۷ تا ۹ بعد از ظهر»), so the
    # «ساعت …»/«مورخ …» framing read wrong and duplicated the row's own «زمان»
    # label on the guest confirmation screen.
    ("gift.guest.time_with_date", "ساعت {{time}} مورخ {{date}}"),
)


async def svc_retire_superseded_defaults(db: AsyncSession) -> int:
    """Move rows still holding a superseded default onto the current one.

    Idempotent: a second run matches nothing. Admin-edited rows are excluded by
    ``crud_replace_untouched_default``. Returns the number of rows rewritten.
    """
    current = {key: value_fa for key, _p, _s, _c, _sh, _l, value_fa in SITE_CONTENT_SEED}
    updated = 0
    for key, superseded in _SUPERSEDED_DEFAULTS:
        new_value = current.get(key)
        if new_value is None or new_value == superseded:
            continue
        updated += int(bool(await crud_replace_untouched_default(db, key, superseded, new_value)))
    if updated:
        # The public map is cached; without this guests keep seeing the old copy
        # until the TTL expires, right after a deploy that fixed it.
        await cache_delete(_PUBLIC_CACHE_KEY)
    return updated


async def svc_backfill_from_system_settings(db: AsyncSession) -> int:
    """Carry pre-Content-Studio copy edits into site_content. Idempotent.

    ``site_content`` was created and seeded with the content registry's defaults
    of the day, while the copy the operator had actually written still lived in
    ``system_settings``. Nothing ever moved those values across, and the seed is
    insert-if-absent, so a later registry update could not repair it either: a
    server with customised copy came out of the migration rendering shipped
    defaults (``gift.disclaimer_text`` being the visible example). This closes
    that gap, and stays in the deploy path so it also repairs a DB restored from
    a pre-migration dump.

    Returns the number of rows rewritten — 0 on an already-migrated DB.
    """
    from operations.admin.system_setting.service import svc_customised_copy_values

    legacy = await svc_customised_copy_values(db)
    updated = 0
    for key, value in legacy.items():
        updated += int(bool(await crud_backfill_value(db, key, value)))
    if updated:
        # Migrate runs in its own container while api may already be serving a
        # cached map; the TTL would heal it, but not before some guests saw the
        # pre-carry-over copy the deploy just corrected.
        await cache_delete(_PUBLIC_CACHE_KEY)
    return updated


def _page_sort_key(page: str) -> tuple[int, str]:
    return (_PAGE_ORDER.index(page), "") if page in _PAGE_ORDER else (len(_PAGE_ORDER), page)


async def svc_list_content(db: AsyncSession) -> SiteContentListOut:
    rows = await crud_list_all(db)
    items = [SiteContentItem(**dict(r)) for r in rows]
    pages = sorted({r["page"] for r in rows}, key=_page_sort_key)
    return SiteContentListOut(items=items, pages=pages)


async def svc_public_content(db: AsyncSession) -> SiteContentPublicOut:
    cached = await cache_get(_PUBLIC_CACHE_KEY)
    if isinstance(cached, dict):
        return SiteContentPublicOut(values={str(k): str(v) for k, v in cached.items()})
    rows = await crud_all_values(db)
    values = {r["key"]: r["value_fa"] for r in rows}
    await cache_set(_PUBLIC_CACHE_KEY, values, ttl=settings.public_ceremony_cache_ttl_seconds)
    return SiteContentPublicOut(values=values)


async def svc_content_value(db: AsyncSession, key: str, default: str) -> str:
    """Read one content value by key, falling back to ``default``.

    Lets other modules (landing copy, gift confirmation/result copy) source their
    text from the Content Studio store so an admin edit is reflected there,
    without those callers depending on the store's table directly.
    """
    from .crud import crud_get

    row = await crud_get(db, key)
    if row is None:
        return default
    val = row["value_fa"]
    return str(val) if val is not None else default


async def svc_update_content(
    db: AsyncSession, *, key: str, value_fa: str, admin_user_id: int
) -> None:
    updated = await crud_update_value(db, key, value_fa, admin_user_id)
    if not updated:
        raise app_error(404, ErrorCode.SETTING_NOT_FOUND)
    await db.commit()
    # Drop the public map before returning: the Studio's shadow iframe re-pulls
    # immediately after a save, and serving it a stale value would read as the
    # edit having silently failed.
    await cache_delete(_PUBLIC_CACHE_KEY)

    # Service-layer audit hook — every admin state mutation is logged, on top of
    # the per-request row the middleware writes. Best-effort: a logging failure
    # must never roll back an already-committed content edit.
    try:
        from operations.admin.audit.writer import record_admin_action

        await record_admin_action(
            actor_user_id=admin_user_id,
            action="site_content.update",
            resource_type="site_content",
            resource_id=None,
            metadata={"key": key, "value_preview": value_fa[:120]},
        )
    except Exception as err:  # pragma: no cover - defensive
        logger.warning("Audit log for site_content.update failed (non-fatal): %s", err)
