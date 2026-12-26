/**
 * Ceremony-palette token registry — the client-side mirror of the backend's
 * `operations/admin/theme/palettes.py`.
 *
 * Two palettes skin the guest surface, chosen from the ceremony's event type:
 * **festive** (wedding, birthday, engagement …) and **somber** (funeral,
 * memorial …). Each carries the same 17 tokens; the server emits them as
 * `:root.theme-festive` / `:root.theme-somber` into `/api/theme.css`.
 *
 * `CONTRAST_RULES` is the same pair list the server enforces at 4.5:1. It is
 * duplicated here so the editor can flag a failing pair live instead of waiting
 * for a 422 — the server stays the authority. If you add a pair on one side,
 * add it on the other, or the editor will happily green-light a save the API
 * refuses.
 */

export const PALETTE_MODES = ["festive", "somber"] as const;
export type PaletteMode = (typeof PALETTE_MODES)[number];

export const PALETTE_TOKENS = [
  "primary",
  "primary_dark",
  "primary_fg",
  "bg_page",
  "bg_card",
  "bg_field",
  "tint",
  "header_from",
  "header_to",
  "header_fg",
  "text_primary",
  "text_secondary",
  "border",
  "cta_bg",
  "cta_text",
  "accent_strong",
  "ring",
] as const;

export type PaletteToken = (typeof PALETTE_TOKENS)[number];
export type CeremonyPalette = Record<PaletteToken, string>;
export type CeremonyPalettes = Record<PaletteMode, CeremonyPalette>;

/** Form layout — grouped the way an operator thinks about a page, not the way
 *  the CSS file is ordered. */
export const PALETTE_GROUPS: ReadonlyArray<{ key: string; tokens: readonly PaletteToken[] }> = [
  { key: "brand", tokens: ["primary", "primary_dark", "primary_fg"] },
  { key: "surfaces", tokens: ["bg_page", "bg_card", "bg_field", "tint", "border"] },
  { key: "header", tokens: ["header_from", "header_to", "header_fg"] },
  { key: "text", tokens: ["text_primary", "text_secondary", "accent_strong"] },
  { key: "action", tokens: ["cta_bg", "cta_text", "ring"] },
];

/** Mirrors PALETTE_DEFAULTS in palettes.py, which in turn mirrors the
 *  festive/somber blocks in `aeino_frontend/src/index.css`. Used by the reset
 *  button and as the fallback while the GET is in flight. */
export const PALETTE_DEFAULTS: CeremonyPalettes = {
  festive: {
    primary: "#D4AF37",
    primary_dark: "#B8960C",
    primary_fg: "#1C1917",
    bg_page: "#FFFBEB",
    bg_card: "#FFFFFF",
    bg_field: "#FEF6DF",
    tint: "#FFF8E1",
    header_from: "#FFD700",
    header_to: "#F59E0B",
    header_fg: "#1C1917",
    text_primary: "#1C1917",
    text_secondary: "#7A6A45",
    border: "#FDE68A",
    cta_bg: "#D4AF37",
    cta_text: "#1C1917",
    accent_strong: "#8A6516",
    ring: "#FDE68A",
  },
  somber: {
    primary: "#475569",
    primary_dark: "#334155",
    primary_fg: "#F8FAFC",
    bg_page: "#F8FAFC",
    bg_card: "#FFFFFF",
    bg_field: "#F1F5F9",
    tint: "#F1F5F9",
    header_from: "#1E293B",
    header_to: "#334155",
    header_fg: "#F8FAFC",
    text_primary: "#0F172A",
    text_secondary: "#64748B",
    border: "#E2E8F0",
    cta_bg: "#475569",
    cta_text: "#F8FAFC",
    accent_strong: "#334155",
    ring: "#CBD5E1",
  },
};

/** [foreground, background] pairs that must clear WCAG AA. */
export const CONTRAST_RULES: ReadonlyArray<readonly [PaletteToken, PaletteToken]> = [
  ["header_fg", "header_from"],
  ["header_fg", "header_to"],
  ["cta_text", "cta_bg"],
  ["primary_fg", "primary"],
  ["primary_fg", "primary_dark"],
  ["text_primary", "bg_page"],
  ["text_primary", "bg_card"],
  ["text_primary", "bg_field"],
  ["text_primary", "tint"],
  ["text_secondary", "bg_page"],
  ["text_secondary", "bg_card"],
  ["accent_strong", "bg_page"],
  ["accent_strong", "bg_card"],
];
