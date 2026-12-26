"""Service layer for the theme configuration.

Two token families, one stylesheet:

  * the **global brand palette** (9 keys, ``theme.*``) — the site-wide
    ``--brand-*`` defaults, emitted into ``:root``;
  * the **ceremony-type palettes** (17 keys × 2 modes, ``theme.palette.*``) —
    the festive/somber token sets a guest sees on a ceremony page, emitted into
    ``:root.theme-festive`` / ``:root.theme-somber``. See ``palettes.py``.

Responsibilities:
  1. svc_get_theme_css — build a validated CSS text for the public endpoint
  2. svc_get_theme_preview / svc_get_palettes — current values for the admin UI
  3. svc_patch_theme / svc_patch_palette — validate + persist + invalidate cache

Security model:
  - Every value passes through its validator before being written to CSS or DB.
  - If DB contains a corrupt value, the CSS endpoint silently substitutes the
    hardcoded default — raw DB values never reach the browser.
  - Palettes carry one extra guard the global palette does not: a WCAG AA
    contrast floor across the pairs the guest surface actually paints. It is
    enforced on write, and re-checked on read so a value edited around the API
    can never ship an unreadable ceremony page.
  - Cache key: "theme:css" (TTL 60 s).  Invalidated on every successful PATCH.
"""

import logging
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from errors import ErrorCode, app_error
from operations.admin.audit.writer import record_admin_action
from operations.admin.system_setting.crud import crud_get_setting, crud_upsert_setting
from redis_cache import cache_delete, cache_get, cache_set

from .palettes import (
    PALETTE_DEFAULTS,
    PALETTE_MODE_LABELS_FA,
    PALETTE_MODES,
    PALETTE_TOKEN_LABELS_FA,
    PALETTE_TOKENS,
    palette_css_selector,
    palette_setting_key,
)
from .validators import (
    ContrastError,
    validate_font,
    validate_hex_color,
    validate_palette_color,
    validate_palette_contrast,
    validate_radius,
)

logger = logging.getLogger(__name__)

# ── Constants ────────────────────────────────────────────────────────────────

_CACHE_KEY = "theme:css"
_CACHE_TTL = 60  # seconds

# Default values — Aeino brand palette (golden tones).
# These are rendered when a DB key is missing OR fails validation.
_DEFAULTS: dict[str, str] = {
    "theme.color_primary": "#C49A3C",
    "theme.color_primary_fg": "#FFFFFF",
    "theme.color_accent": "#8B5E3C",
    "theme.color_bg": "#FDFBF7",
    "theme.color_surface": "#FFFFFF",
    "theme.color_border": "#E5E0D8",
    "theme.color_text": "#2C2520",
    "theme.font_body": "Vazir",
    "theme.radius": "8px",
}

# Persian label/description for self-healing inserts (mirrors the
# b37edb14f203_seed_theme_settings migration — used only when a key is
# missing at patch time, e.g. a deploy where the seed step never ran).
_LABELS: dict[str, tuple[str, str]] = {
    "theme.color_primary": ("رنگ اصلی برند", "رنگ دکمه‌ها، لینک‌ها و عناصر فعال"),
    "theme.color_primary_fg": ("رنگ متن روی رنگ اصلی", "رنگ متن روی دکمه‌های رنگی"),
    "theme.color_accent": ("رنگ تأکیدی", "رنگ ثانویه برای نشانگرها و تزئینات"),
    "theme.color_bg": ("رنگ پس‌زمینه صفحه", "رنگ پس‌زمینه‌ی عمومی سایت"),
    "theme.color_surface": ("رنگ سطح کارت", "پس‌زمینه‌ی کارت‌ها و پانل‌ها"),
    "theme.color_border": ("رنگ حاشیه", "رنگ خط‌های جداکننده و border"),
    "theme.color_text": ("رنگ متن اصلی", "رنگ متن پیش‌فرض در سراسر سایت"),
    "theme.font_body": ("فونت اصلی", "فونت سراسری سایت — فقط از allowlist انتخاب شود"),
    "theme.radius": ("شعاع گوشه", "شعاع گوشه‌ی المان‌ها (مثلاً ۸px)"),
}

# Mapping: SYSTEM_SETTING key → (CSS variable name, validator function)
_KEY_MAP: list[tuple[str, str, Any]] = [
    ("theme.color_primary", "--brand-primary", validate_hex_color),
    ("theme.color_primary_fg", "--brand-primary-fg", validate_hex_color),
    ("theme.color_accent", "--brand-accent", validate_hex_color),
    ("theme.color_bg", "--brand-paper", validate_hex_color),
    ("theme.color_surface", "--brand-surface", validate_hex_color),
    ("theme.color_border", "--brand-border", validate_hex_color),
    ("theme.color_text", "--brand-ink", validate_hex_color),
    ("theme.font_body", "--font-body", validate_font),
    ("theme.radius", "--brand-radius", validate_radius),
]


# ── Helpers ──────────────────────────────────────────────────────────────────


async def _load_validated(db: AsyncSession) -> dict[str, str]:
    """Fetch all 9 theme keys from DB.  If a key is missing or fails validation,
    the hardcoded default is silently used so the CSS is always valid."""
    result: dict[str, str] = {}
    for setting_key, _css_var, validator in _KEY_MAP:
        row = await crud_get_setting(db, setting_key)
        default = _DEFAULTS[setting_key]
        if row is None:
            result[setting_key] = default
            continue
        raw = str(row["value"])
        try:
            result[setting_key] = validator(raw)
        except ValueError:
            logger.warning("theme: corrupt value for %s=%r — using default", setting_key, raw)
            result[setting_key] = default
    return result


async def _load_palette_rows(db: AsyncSession, mode: str) -> dict[str, str | None]:
    """Raw stored value per token — ``None`` where the row does not exist.

    Kept separate from the sanitized read so the patch path can compare against
    what is actually in the DB. Comparing against the sanitized palette instead
    would let a corrupt row survive a save: the sanitized value already reads as
    the default, so a save of that default looks like "no change" and the bad
    row stays to be reverted again on the next request.
    """
    return {
        token: (None if row is None else str(row["value"]))
        for token, _css_var in PALETTE_TOKENS
        for row in [await crud_get_setting(db, palette_setting_key(mode, token))]
    }


def _sanitize_palette(mode: str, stored: dict[str, str | None]) -> dict[str, str]:
    """Turn raw stored values into a palette that is safe to serve.

    Two levels of fallback, and the second one is the interesting half:

      * a token that is missing or fails its own validator falls back to that
        token's default — same rule as the global palette;
      * if the assembled palette then fails the contrast contract, the WHOLE
        mode falls back to defaults. A palette is only coherent as a set: if
        someone wrote a near-white ``text_primary`` straight into
        ``system_settings``, keeping the other 16 tokens and swapping one would
        produce a combination nobody designed. Serving an unreadable ceremony
        page is worse than serving the shipped one, so the set is what reverts.

    Both paths log a warning — a silent revert is how a "why did my colours come
    back" ticket gets written.
    """
    defaults = PALETTE_DEFAULTS[mode]
    values: dict[str, str] = {}
    for token, _css_var in PALETTE_TOKENS:
        raw = stored.get(token)
        if raw is None:
            values[token] = defaults[token]
            continue
        try:
            values[token] = validate_palette_color(raw)
        except ValueError:
            logger.warning("theme: corrupt palette value for %s.%s=%r", mode, token, raw)
            values[token] = defaults[token]

    try:
        validate_palette_contrast(values)
    except ValueError as exc:
        logger.warning("theme: palette %s fails contrast (%s) — reverting to defaults", mode, exc)
        return dict(defaults)
    return values


async def _load_palette(db: AsyncSession, mode: str) -> dict[str, str]:
    return _sanitize_palette(mode, await _load_palette_rows(db, mode))


async def _load_all_palettes(db: AsyncSession) -> dict[str, dict[str, str]]:
    return {mode: await _load_palette(db, mode) for mode in PALETTE_MODES}


def _hex_to_rgb_triplet(value: str) -> str:
    """'#D4AF37' → '212, 175, 55' for the rgba() focus-ring token."""
    digits = value.lstrip("#")
    if len(digits) == 3:
        digits = "".join(c * 2 for c in digits)
    r, g, b = (int(digits[i : i + 2], 16) for i in (0, 2, 4))
    return f"{r}, {g}, {b}"


def _build_css(values: dict[str, str], palettes: dict[str, dict[str, str]]) -> str:
    lines = [":root {"]
    for setting_key, css_var, _ in _KEY_MAP:
        lines.append(f"  {css_var}: {values[setting_key]};")
    lines.append("}")
    lines.append("body { font-family: var(--font-body), Vazirmatn, IRANSans, Tahoma, sans-serif; }")

    for mode in PALETTE_MODES:
        palette = palettes[mode]
        selector = palette_css_selector(mode)
        lines.append(f"{selector} {{")
        for token, css_var in PALETTE_TOKENS:
            lines.append(f"  {css_var}: {palette[token]};")
        lines.append("}")
        # The focus ring is an rgba() built from a bare "r, g, b" triplet, so it
        # cannot read the hex token directly. Deriving it from `primary` here is
        # what keeps a re-coloured palette from leaving a stale ring behind.
        lines.append(
            f"{selector} *:focus-visible {{ "
            f"--focus-ring-color: {_hex_to_rgb_triplet(palette['primary'])}; }}"
        )

    return "\n".join(lines) + "\n"


# ── Public API ───────────────────────────────────────────────────────────────


async def svc_get_theme_css(db: AsyncSession) -> str:
    """Return CSS text from cache, or build from DB and cache it."""
    cached = await cache_get(_CACHE_KEY)
    if isinstance(cached, str):
        return cached
    values = await _load_validated(db)
    palettes = await _load_all_palettes(db)
    css = _build_css(values, palettes)
    await cache_set(_CACHE_KEY, css, ttl=_CACHE_TTL)
    return css


async def svc_get_theme_preview(db: AsyncSession) -> dict[str, str]:
    """Return current raw values for the admin preview panel (admin-only)."""
    values = await _load_validated(db)
    return {k.removeprefix("theme."): v for k, v in values.items()}


async def svc_patch_theme(
    db: AsyncSession,
    updates: dict[str, str | None],
    *,
    actor_user_id: int,
    actor_role: str,
    ip_address: str,
    user_agent: str,
    request_id: str,
) -> None:
    """Validate, persist, audit, and invalidate cache for each changed key."""
    validator_map = {k: v for k, _, v in _KEY_MAP}
    setting_key_for = {k.removeprefix("theme."): k for k, _, _ in _KEY_MAP}

    before: dict[str, str] = {}
    after: dict[str, str] = {}

    for field, raw_value in updates.items():
        if raw_value is None:
            continue
        setting_key = setting_key_for.get(field)
        if setting_key is None:
            continue
        validator = validator_map[setting_key]
        try:
            clean = validator(raw_value)
        except ValueError as exc:
            raise app_error(422, ErrorCode.VALIDATION, reason=str(exc)) from exc

        row = await crud_get_setting(db, setting_key)
        before[field] = str(row["value"]) if row else _DEFAULTS[setting_key]
        # Upsert, not update-only: a plain UPDATE silently no-ops (0 rows
        # affected, no error) if the key was never seeded — e.g. a deploy
        # where the data-seed step was skipped. Theme keys always have a
        # known-good default, so self-healing here is correct rather than
        # 404ing like the generic system_setting service does.
        label_fa, description_fa = _LABELS[setting_key]
        await crud_upsert_setting(db, setting_key, clean, label_fa, description_fa, "string", True)
        after[field] = clean

    if not after:
        return

    await cache_delete(_CACHE_KEY)

    await record_admin_action(
        actor_user_id=actor_user_id,
        actor_role=actor_role,
        action="admin.theme.patch",
        resource_type="theme_config",
        resource_id=0,
        request_method="PATCH",
        request_path="/api/admin/theme",
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
        status_code=200,
        metadata={"before": before, "after": after},
    )


# ── Ceremony-type palettes ───────────────────────────────────────────────────


async def svc_get_palettes(db: AsyncSession) -> dict[str, dict[str, str]]:
    """Both ceremony palettes, keyed by mode — drives the admin editor's tabs."""
    return await _load_all_palettes(db)


async def svc_patch_palette(
    db: AsyncSession,
    mode: str,
    updates: dict[str, str | None],
    *,
    actor_user_id: int,
    actor_role: str,
    ip_address: str,
    user_agent: str,
    request_id: str,
) -> None:
    """Validate one ceremony palette as a set, persist it, audit, drop the cache.

    Order matters: every token is validated on its own, the patch is merged over
    the stored palette, and only THEN is contrast checked. Validating the patch
    alone would accept a darker ``bg_page`` that is illegal against the
    ``text_secondary`` already in the DB — the failure only exists in the
    combination, which is exactly what a partial PATCH hides.

    Nothing is written until the merged palette passes, so a rejected save
    leaves the stored palette untouched rather than half-applied.
    """
    if mode not in PALETTE_MODES:
        raise app_error(422, ErrorCode.THEME_PALETTE_MODE_UNKNOWN, mode=mode)

    stored = await _load_palette_rows(db, mode)
    current = _sanitize_palette(mode, stored)
    merged = dict(current)

    for token, raw_value in updates.items():
        if raw_value is None or token not in merged:
            continue
        try:
            merged[token] = validate_palette_color(raw_value)
        except ValueError as exc:
            raise app_error(422, ErrorCode.VALIDATION, reason=str(exc)) from exc

    try:
        validate_palette_contrast(merged)
    except ContrastError as exc:
        raise app_error(
            422,
            ErrorCode.THEME_CONTRAST_TOO_LOW,
            mode=mode,
            foreground=exc.foreground,
            background=exc.background,
            ratio=round(exc.ratio, 2),
            required=exc.required,
        ) from exc
    except ValueError as exc:  # incomplete palette — should be unreachable
        raise app_error(422, ErrorCode.VALIDATION, reason=str(exc)) from exc

    before: dict[str, str] = {}
    after: dict[str, str] = {}
    mode_label = PALETTE_MODE_LABELS_FA[mode]

    for token, _css_var in PALETTE_TOKENS:
        # Against the RAW stored value, not the sanitized one: a save is also
        # the moment to overwrite a row that was corrupt or absent, even when
        # the value the site was serving for it happens to be what we are about
        # to write.
        if merged[token] == stored.get(token):
            continue
        setting_key = palette_setting_key(mode, token)
        label_fa, description_fa = PALETTE_TOKEN_LABELS_FA[token]
        # Upsert with is_hidden=True: these rows have a dedicated editor that
        # validates them as one set, so exposing them individually in the
        # generic settings table would let an operator save half a palette.
        await crud_upsert_setting(
            db,
            setting_key,
            merged[token],
            f"{mode_label} — {label_fa}",
            description_fa,
            "string",
            True,
            is_hidden=True,
        )
        before[token] = current[token]
        after[token] = merged[token]

    if not after:
        return

    await cache_delete(_CACHE_KEY)

    await record_admin_action(
        actor_user_id=actor_user_id,
        actor_role=actor_role,
        action="admin.theme.palette.patch",
        resource_type="theme_palette",
        resource_id=0,
        request_method="PATCH",
        request_path="/api/admin/theme/palette",
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
        status_code=200,
        metadata={"mode": mode, "before": before, "after": after},
    )
