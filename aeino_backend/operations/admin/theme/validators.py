"""Theme value validators — CSS injection prevention + WCAG contrast floor.

Four types: hex color, font allowlist, px radius, and — for the ceremony
palettes — an opaque colour whose contrast against its paired background is
checked as a set rather than per field.

Each raises ValueError (not HTTPException) on bad input so the service layer
can catch, log, and fall back to the hardcoded default without leaking
internals to the client.
"""

import re

from .palettes import CONTRAST_RULES, MIN_CONTRAST_AA

_HEX_RE = re.compile(r"^#[0-9a-fA-F]{3,8}$")
_RADIUS_RE = re.compile(r"^\d{1,3}px$")

# Vazir, and nothing else (locked 1405/05/17, product owner).
#
# This used to also allow Vazirmatn, IRANSans and Tahoma, on the reasoning that
# an operator might want to pin a system fallback. That was the wrong shape for
# the setting: Vazir is the only face the bundle self-hosts, so picking any other
# entry did not switch the site to that font — it switched the site to whatever
# the visitor's device happened to have under that name, which is a different
# rendering per device and, on most phones, no match at all. A one-value
# allowlist keeps `theme.font_body` as the seam it was built to be (the CSS
# variable still drives `/api/theme.css`) while making the brand face
# non-negotiable from the admin panel.
#
# Adding a face here means vendoring its woff2 into BOTH frontends first —
# offering a font that does not ship renders as the browser's default sans.
# Mirrored by FONT_OPTIONS in aeino_admin_frontend/src/admin/pages/ThemeConfigPage.tsx.
_FONT_ALLOWLIST: frozenset[str] = frozenset({"Vazir"})

# Strings that must never appear in any theme value — CSS injection markers
_INJECTION_MARKERS = ("</", "<script", "@import", "url(", "expression(", ";}", "{")


def _no_injection(value: str, kind: str) -> None:
    low = value.lower()
    for marker in _INJECTION_MARKERS:
        if marker in low:
            raise ValueError(f"{kind}: injection marker {marker!r} found in {value!r}")


def validate_hex_color(value: str) -> str:
    _no_injection(value, "hex_color")
    if not _HEX_RE.match(value):
        raise ValueError(f"hex_color: {value!r} is not a valid hex color (expected #RRGGBB)")
    return value


def validate_font(value: str) -> str:
    _no_injection(value, "font")
    if value not in _FONT_ALLOWLIST:
        allowed = ", ".join(sorted(_FONT_ALLOWLIST))
        raise ValueError(f"font: {value!r} not in allowlist [{allowed}]")
    return value


def validate_radius(value: str) -> str:
    _no_injection(value, "radius")
    if not _RADIUS_RE.match(value):
        raise ValueError(f"radius: {value!r} must match \\d{{1,3}}px (e.g. '8px')")
    return value


# ── Ceremony palettes: opaque colour + WCAG AA contrast ──────────────────────

_OPAQUE_HEX_LENGTHS = (4, 7)  # '#RGB' and '#RRGGBB'


class ContrastError(ValueError):
    """A palette pair that fails the WCAG AA floor.

    Carries the offending tokens and the measured ratio so the API can hand the
    admin a message naming the two fields, instead of a bare "invalid value" the
    operator has no way to act on.
    """

    def __init__(self, foreground: str, background: str, ratio: float, required: float) -> None:
        self.foreground = foreground
        self.background = background
        self.ratio = ratio
        self.required = required
        super().__init__(
            f"contrast: {foreground} on {background} is {ratio:.2f}:1, "
            f"below the {required}:1 WCAG AA floor"
        )


def validate_palette_color(value: str) -> str:
    """A palette token: a hex colour with no alpha channel.

    Alpha is refused because every palette value is one half of a contrast pair
    and a translucent colour has no single luminance to measure — an
    ``#RRGGBBAA`` token would silently opt itself out of the AA guard.
    """
    _no_injection(value, "palette_color")
    if not _HEX_RE.match(value) or len(value) not in _OPAQUE_HEX_LENGTHS:
        raise ValueError(f"palette_color: {value!r} is not an opaque hex colour (expected #RRGGBB)")
    return value


def _expand_hex(value: str) -> tuple[int, int, int]:
    digits = value.lstrip("#")
    if len(digits) == 3:
        digits = "".join(c * 2 for c in digits)
    return int(digits[0:2], 16), int(digits[2:4], 16), int(digits[4:6], 16)


def relative_luminance(value: str) -> float:
    """WCAG 2.1 relative luminance of an opaque hex colour (0.0 … 1.0)."""

    def channel(raw: int) -> float:
        c = raw / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (channel(c) for c in _expand_hex(validate_palette_color(value)))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(foreground: str, background: str) -> float:
    """WCAG 2.1 contrast ratio between two opaque hex colours (1.0 … 21.0)."""
    a, b = relative_luminance(foreground), relative_luminance(background)
    lighter, darker = max(a, b), min(a, b)
    return (lighter + 0.05) / (darker + 0.05)


def validate_palette_contrast(values: dict[str, str]) -> None:
    """Check every pair in ``CONTRAST_RULES`` against a COMPLETE palette.

    ``values`` must be the merged palette (stored values with the incoming patch
    applied), never the patch alone: a single darker background is legal in
    isolation and illegal against the text colour already stored, and checking
    the patch on its own would wave that through.

    Raises :class:`ContrastError` on the first failing pair.
    """
    for foreground, background in CONTRAST_RULES:
        fg, bg = values.get(foreground), values.get(background)
        if fg is None or bg is None:
            raise ValueError(
                f"contrast: incomplete palette — missing {foreground!r}/{background!r}"
            )
        ratio = contrast_ratio(fg, bg)
        if ratio < MIN_CONTRAST_AA:
            raise ContrastError(foreground, background, ratio, MIN_CONTRAST_AA)
