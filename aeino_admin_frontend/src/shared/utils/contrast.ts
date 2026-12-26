/**
 * WCAG 2.1 contrast maths — a mirror of the backend's
 * `operations/admin/theme/validators.py`.
 *
 * The server is the authority: it re-checks every palette on save and refuses
 * the write. This copy exists so the palette editor can show an admin which
 * pair is failing *while they drag the colour picker*, rather than after a
 * round-trip that rejects everything they just did. Keep the two in sync — a
 * client that says AA-pass on a palette the server refuses is worse than no
 * indicator at all.
 */

/** WCAG AA for normal body text. Fixed by SC 1.4.3, not a tunable. */
export const MIN_CONTRAST_AA = 4.5;

function expandHex(value: string): [number, number, number] | null {
  let digits = value.replace(/^#/, "");
  if (digits.length === 3) digits = [...digits].map((c) => c + c).join("");
  if (digits.length !== 6 || !/^[0-9a-fA-F]{6}$/.test(digits)) return null;
  return [
    parseInt(digits.slice(0, 2), 16),
    parseInt(digits.slice(2, 4), 16),
    parseInt(digits.slice(4, 6), 16),
  ];
}

/** WCAG relative luminance (0…1), or null for anything that is not opaque hex. */
export function relativeLuminance(value: string): number | null {
  const rgb = expandHex(value);
  if (!rgb) return null;
  const [r, g, b] = rgb.map((raw) => {
    const c = raw / 255;
    return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
  }) as [number, number, number];
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

/** Contrast ratio between two opaque hex colours (1…21). Null if either is unparseable. */
export function contrastRatio(foreground: string, background: string): number | null {
  const a = relativeLuminance(foreground);
  const b = relativeLuminance(background);
  if (a === null || b === null) return null;
  return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
}
