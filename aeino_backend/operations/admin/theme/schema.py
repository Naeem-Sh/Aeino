"""Pydantic schemas for the theme endpoints."""

from typing import Literal

from pydantic import BaseModel, ConfigDict


class ThemePreviewOut(BaseModel):
    model_config = ConfigDict(extra="ignore", from_attributes=True)

    color_primary: str
    color_primary_fg: str
    color_accent: str
    color_bg: str
    color_surface: str
    color_border: str
    color_text: str
    font_body: str
    radius: str


class ThemePatchIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    color_primary: str | None = None
    color_primary_fg: str | None = None
    color_accent: str | None = None
    color_bg: str | None = None
    color_surface: str | None = None
    color_border: str | None = None
    color_text: str | None = None
    font_body: str | None = None
    radius: str | None = None


# ── Ceremony-type palettes ───────────────────────────────────────────────────
#
# The field list mirrors palettes.PALETTE_TOKENS. Spelled out rather than
# generated so the OpenAPI schema names every colour an admin can set —
# `test_palettes.py` pins the two lists together, which is the part that would
# actually rot.


class CeremonyPaletteOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    primary: str
    primary_dark: str
    primary_fg: str
    bg_page: str
    bg_card: str
    bg_field: str
    tint: str
    header_from: str
    header_to: str
    header_fg: str
    text_primary: str
    text_secondary: str
    border: str
    cta_bg: str
    cta_text: str
    accent_strong: str
    ring: str


class CeremonyPalettesOut(BaseModel):
    """Both palettes in one response — the editor renders them as two tabs and
    would otherwise fire two requests that can disagree mid-save."""

    model_config = ConfigDict(extra="ignore")

    festive: CeremonyPaletteOut
    somber: CeremonyPaletteOut


class CeremonyPalettePatchIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    # Spelled out rather than built from PALETTE_MODES: a Literal needs literal
    # members, and this is the layer that turns an unknown mode into a 422
    # before it reaches the service. test_palettes pins the two lists together.
    mode: Literal["festive", "somber"]

    primary: str | None = None
    primary_dark: str | None = None
    primary_fg: str | None = None
    bg_page: str | None = None
    bg_card: str | None = None
    bg_field: str | None = None
    tint: str | None = None
    header_from: str | None = None
    header_to: str | None = None
    header_fg: str | None = None
    text_primary: str | None = None
    text_secondary: str | None = None
    border: str | None = None
    cta_bg: str | None = None
    cta_text: str | None = None
    accent_strong: str | None = None
    ring: str | None = None
