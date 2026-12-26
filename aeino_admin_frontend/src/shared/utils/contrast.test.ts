import { describe, expect, it } from "vitest";

import { MIN_CONTRAST_AA, contrastRatio, relativeLuminance } from "./contrast";
import {
  CONTRAST_RULES,
  PALETTE_DEFAULTS,
  PALETTE_MODES,
  PALETTE_TOKENS,
} from "@admin/components/theme/paletteTokens";

describe("contrastRatio", () => {
  it("matches the two ratios WCAG itself fixes", () => {
    expect(contrastRatio("#000000", "#FFFFFF")).toBeCloseTo(21, 2);
    expect(contrastRatio("#FFFFFF", "#FFFFFF")).toBeCloseTo(1, 2);
  });

  it("is symmetric — the ratio does not care which colour is the text", () => {
    expect(contrastRatio("#FFFFFF", "#000000")).toBeCloseTo(21, 2);
  });

  it("expands shorthand hex the way a browser does", () => {
    expect(contrastRatio("#FFF", "#000")).toBeCloseTo(21, 2);
  });

  it("flags the regression the guard exists for: festive gold as text on white", () => {
    // index.css calls this one out by name — #D4AF37 on white is 2.1:1.
    expect(contrastRatio("#D4AF37", "#FFFFFF")).toBeLessThan(MIN_CONTRAST_AA);
    // …and accent_strong reads the same hue while clearing AA.
    expect(contrastRatio("#8A6516", "#FFFFFF")).toBeGreaterThanOrEqual(MIN_CONTRAST_AA);
  });

  it("returns null rather than a wrong number for an unparseable colour", () => {
    expect(contrastRatio("goldenrod", "#FFFFFF")).toBeNull();
    // Alpha is refused on purpose: a translucent colour has no single
    // luminance, and the backend rejects it for the same reason.
    expect(relativeLuminance("#FFFFFF80")).toBeNull();
  });
});

describe("shipped palettes", () => {
  it.each(PALETTE_MODES)("%s clears the AA floor on every rule", (mode) => {
    for (const [foreground, background] of CONTRAST_RULES) {
      const ratio = contrastRatio(
        PALETTE_DEFAULTS[mode][foreground],
        PALETTE_DEFAULTS[mode][background],
      );
      expect(ratio, `${mode}: ${foreground} on ${background}`).not.toBeNull();
      expect(ratio, `${mode}: ${foreground} on ${background}`).toBeGreaterThanOrEqual(
        MIN_CONTRAST_AA,
      );
    }
  });

  it.each(PALETTE_MODES)("%s defines every token", (mode) => {
    expect(Object.keys(PALETTE_DEFAULTS[mode]).sort()).toEqual([...PALETTE_TOKENS].sort());
  });
});
