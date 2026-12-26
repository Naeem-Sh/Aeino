"""Ceremony-type palettes — the two token sets the guest surface renders.

A ceremony page is skinned by one of two palettes, chosen from
``ceremony.event_type``: **festive** (wedding, birthday, engagement …) and
**somber** (funeral, memorial …). The guest bundle applies
``html.theme-festive`` / ``html.theme-somber`` on the document element and every
themed component reads the tokens below through the ``theme-*`` Tailwind
colours, so re-colouring a ceremony type never touches a component.

Until now those two blocks lived only in ``aeino_frontend/src/index.css``, which
means re-colouring a ceremony type needed a developer and a deploy. This module
is the source of truth for the same token set on the server: the values are
stored one SYSTEM_SETTING row per token per mode
(``theme.palette.<mode>.<token>``, 17 × 2 = 34 rows) and emitted into
``/api/theme.css``.

Two properties this file exists to keep true:

1. **Shape parity.** The two palettes carry the same token set. index.css warns
   that a token present in one block and missing from the other silently falls
   through to the neutral ``:root`` value and reads as a bug in whichever theme
   forgot it — here that is structurally impossible, since both modes are built
   from ``PALETTE_TOKENS``.
2. **Contrast is not optional.** ``CONTRAST_RULES`` names every foreground /
   background pair the guest flow actually paints, and the palette is rejected
   at write time unless each clears WCAG AA. An admin picking festive gold
   (#D4AF37) as a *text* colour on white is a 2.1:1 regression — the guard is
   what makes the palette safe to hand to a non-developer.

``PALETTE_DEFAULTS`` mirrors ``aeino_frontend/src/index.css`` token-for-token.
They are the FOUC fallback the guest bundle ships with, so the two must stay in
sync — a divergence shows up as a colour flash on first paint before
``/api/theme.css`` lands.
"""

from typing import Final

# ── Modes ────────────────────────────────────────────────────────────────────

PALETTE_MODE_FESTIVE: Final = "festive"
PALETTE_MODE_SOMBER: Final = "somber"
PALETTE_MODES: Final[tuple[str, ...]] = (PALETTE_MODE_FESTIVE, PALETTE_MODE_SOMBER)

# ── Tokens ───────────────────────────────────────────────────────────────────
#
# (token, css custom property). Emit order — keep it grouped the way index.css
# is, so a diff between the two files stays readable.
PALETTE_TOKENS: Final[tuple[tuple[str, str], ...]] = (
    ("primary", "--brand-primary"),
    ("primary_dark", "--brand-primary-dark"),
    ("primary_fg", "--brand-primary-fg"),
    ("bg_page", "--theme-bg-page"),
    ("bg_card", "--theme-bg-card"),
    ("bg_field", "--theme-bg-field"),
    ("tint", "--theme-tint"),
    ("header_from", "--theme-header-from"),
    ("header_to", "--theme-header-to"),
    ("header_fg", "--theme-header-fg"),
    ("text_primary", "--theme-text-primary"),
    ("text_secondary", "--theme-text-secondary"),
    ("border", "--theme-border"),
    ("cta_bg", "--theme-cta-bg"),
    ("cta_text", "--theme-cta-text"),
    ("accent_strong", "--theme-accent-strong"),
    ("ring", "--theme-ring"),
)

PALETTE_TOKEN_NAMES: Final[tuple[str, ...]] = tuple(name for name, _ in PALETTE_TOKENS)

# ── Defaults — mirror of aeino_frontend/src/index.css ────────────────────────

PALETTE_DEFAULTS: Final[dict[str, dict[str, str]]] = {
    PALETTE_MODE_FESTIVE: {
        "primary": "#D4AF37",
        "primary_dark": "#B8960C",
        "primary_fg": "#1C1917",
        "bg_page": "#FFFBEB",
        "bg_card": "#FFFFFF",
        "bg_field": "#FEF6DF",
        "tint": "#FFF8E1",
        "header_from": "#FFD700",
        "header_to": "#F59E0B",
        "header_fg": "#1C1917",
        "text_primary": "#1C1917",
        "text_secondary": "#7A6A45",
        "border": "#FDE68A",
        "cta_bg": "#D4AF37",
        "cta_text": "#1C1917",
        "accent_strong": "#8A6516",
        "ring": "#FDE68A",
    },
    PALETTE_MODE_SOMBER: {
        "primary": "#475569",
        "primary_dark": "#334155",
        "primary_fg": "#F8FAFC",
        "bg_page": "#F8FAFC",
        "bg_card": "#FFFFFF",
        "bg_field": "#F1F5F9",
        "tint": "#F1F5F9",
        "header_from": "#1E293B",
        "header_to": "#334155",
        "header_fg": "#F8FAFC",
        "text_primary": "#0F172A",
        "text_secondary": "#64748B",
        "border": "#E2E8F0",
        "cta_bg": "#475569",
        "cta_text": "#F8FAFC",
        "accent_strong": "#334155",
        "ring": "#CBD5E1",
    },
}

# ── Persian labels for the SYSTEM_SETTING rows ───────────────────────────────
#
# Only ever read when a row is created (seed migration, or the self-healing
# upsert in the service). The admin editor labels its own fields from i18n.

PALETTE_MODE_LABELS_FA: Final[dict[str, str]] = {
    PALETTE_MODE_FESTIVE: "جشن",
    PALETTE_MODE_SOMBER: "سوگ",
}

PALETTE_TOKEN_LABELS_FA: Final[dict[str, tuple[str, str]]] = {
    "primary": ("رنگ اصلی", "رنگ برند در صفحه‌ی این دسته از آیین‌ها"),
    "primary_dark": ("رنگ اصلی تیره", "حالت تیره‌ی رنگ اصلی — hover و حالت فشرده"),
    "primary_fg": ("متن روی رنگ اصلی", "رنگ متنی که روی رنگ اصلی می‌نشیند"),
    "bg_page": ("پس‌زمینه صفحه", "رنگ زمینه‌ی کل صفحه‌ی آیین"),
    "bg_card": ("پس‌زمینه کارت", "رنگ زمینه‌ی کارت‌ها و پانل‌ها"),
    "bg_field": ("پس‌زمینه فیلد", "رنگ زمینه‌ی ورودی‌های فرم"),
    "tint": ("رنگ ملایم بخش‌ها", "زمینه‌ی بخش‌های کم‌رنگ و نوارهای اطلاع‌رسانی"),
    "header_from": ("شروع گرادیان سربرگ", "رنگ ابتدای گرادیان سربرگ صفحه‌ی آیین"),
    "header_to": ("پایان گرادیان سربرگ", "رنگ انتهای گرادیان سربرگ صفحه‌ی آیین"),
    "header_fg": ("متن سربرگ", "رنگ متن روی سربرگ — باید روی هر دو سر گرادیان خوانا باشد"),
    "text_primary": ("متن اصلی", "رنگ متن پیش‌فرض صفحه‌ی آیین"),
    "text_secondary": ("متن فرعی", "رنگ توضیحات و متن‌های کم‌اهمیت‌تر"),
    "border": ("رنگ حاشیه", "خط‌های جداکننده و border کارت‌ها"),
    "cta_bg": ("پس‌زمینه دکمه اصلی", "رنگ پرکننده‌ی دکمه‌ی «ثبت هدیه»"),
    "cta_text": ("متن دکمه اصلی", "رنگ متن روی دکمه‌ی اصلی"),
    "accent_strong": (
        "تأکید تیره (متن رنگی)",
        "برای متن رنگی روی زمینه‌ی روشن — جایگزین رنگ اصلی که روی سفید خوانا نیست",
    ),
    "ring": ("حلقه فوکوس", "رنگ حاشیه‌ی عناصر فعال و حلقه‌ی فوکوس"),
}

# ── Contrast contract ────────────────────────────────────────────────────────
#
# (foreground token, background token). Each pair must clear WCAG AA for normal
# body text. 4.5 is fixed by WCAG 2.1 SC 1.4.3, not a policy knob, so it is a
# constant here rather than a SYSTEM_SETTING.
#
# Two combinations index.css paints are deliberately absent, because the shipped
# somber defaults sit at 4.34:1 on them and a floor that rejects the values we
# ship is a floor nobody can save against: `text_secondary` over `bg_field` and
# over `tint`. Secondary text is not placed on a form field (that is
# `text_primary`), and on tinted strips it is the exception rather than the
# rule. Everything the guest actually reads is covered below.
MIN_CONTRAST_AA: Final = 4.5

CONTRAST_RULES: Final[tuple[tuple[str, str], ...]] = (
    # Header text sits on a gradient — it has to clear AA on BOTH stops, not
    # just the darker one, or it goes unreadable halfway across the banner.
    ("header_fg", "header_from"),
    ("header_fg", "header_to"),
    # The gift CTA. If this pair fails, the primary action of the whole product
    # is unreadable.
    ("cta_text", "cta_bg"),
    ("primary_fg", "primary"),
    ("primary_fg", "primary_dark"),
    # Body copy on every surface it is painted on.
    ("text_primary", "bg_page"),
    ("text_primary", "bg_card"),
    ("text_primary", "bg_field"),
    ("text_primary", "tint"),
    ("text_secondary", "bg_page"),
    ("text_secondary", "bg_card"),
    # Coloured text on a light surface uses accent_strong, never cta_bg.
    ("accent_strong", "bg_page"),
    ("accent_strong", "bg_card"),
)


# ── Key / selector helpers ───────────────────────────────────────────────────

PALETTE_KEY_PREFIX: Final = "theme.palette."


def palette_setting_key(mode: str, token: str) -> str:
    """SYSTEM_SETTING key for one token of one palette."""
    return f"{PALETTE_KEY_PREFIX}{mode}.{token}"


def all_palette_setting_keys() -> list[str]:
    """Every palette key, sorted — used by the seed and the hide registry."""
    return sorted(
        palette_setting_key(mode, token) for mode in PALETTE_MODES for token in PALETTE_TOKEN_NAMES
    )


def palette_css_selector(mode: str) -> str:
    """CSS selector for a palette block.

    ``:root.theme-festive`` rather than index.css's ``html.theme-festive`` on
    purpose. The two files declare the same tokens and the served stylesheet has
    to win regardless of which ``<link>`` the browser resolves last —
    ``:root.theme-x`` scores (0,2,0) against index.css's (0,1,1), so specificity
    decides it instead of load order. Anything relying on source order here
    breaks the first time Vite moves where it injects the bundle's stylesheet.
    """
    return f":root.theme-{mode}"
