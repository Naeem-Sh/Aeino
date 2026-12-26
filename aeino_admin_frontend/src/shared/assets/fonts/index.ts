/**
 * Vazir — the brand face. See project CLAUDE.md § Font Policy.
 *
 * Deliberately a copy of `aeino_frontend/src/shared/assets/fonts/index.ts` and
 * not an import from it: ADR 0012 makes admin a fully separate project with its
 * own build, so the two cannot share modules. Keep them in step by hand.
 *
 * `src/index.css` declares the `@font-face` rules for the panel itself. This
 * module is for the documents the panel *generates* — the print iframe and the
 * PDF export in `@shared/hooks/tableExportUtils`. Those are separate documents
 * that do not inherit the panel's stylesheet, so a bare `font-family: Vazir`
 * would resolve to nothing there and fall back to Tahoma.
 *
 * Importing the woff2 files (rather than hardcoding paths) is what makes the
 * URLs survive a production build — Vite content-hashes them into
 * `dist/assets/` and rewrites these imports to the hashed names.
 */
import vazirBlackUrl from "./vazir/Vazir-Black.woff2";
import vazirBoldUrl from "./vazir/Vazir-Bold.woff2";
import vazirMediumUrl from "./vazir/Vazir-Medium.woff2";
import vazirRegularUrl from "./vazir/Vazir-Regular.woff2";

/** The four vendored weights, as build-rewritten URLs. */
export const vazirUrls = {
  400: vazirRegularUrl,
  500: vazirMediumUrl,
  700: vazirBoldUrl,
  900: vazirBlackUrl,
} as const;

/**
 * The `font-family` value the whole panel uses, via the Antd `fontFamily` token.
 * The fallbacks only ever apply in the instant before the woff2 lands; Vazir
 * itself is same-origin.
 */
export const VAZIR_FONT_STACK = "Vazir, Vazirmatn, IRANSans, Tahoma, sans-serif";

/**
 * `@font-face` rules for a generated document, with absolute URLs.
 *
 * Absolute is not optional: a `srcdoc`-less print iframe resolves relative URLs
 * against `about:blank`, where the `/assets/…` path Vite emits means nothing.
 *
 * @param weights Which weights to embed. Default is 400 + 700 — body and header
 *   row, which is all an exported table renders. Each face is a real ~44KB
 *   fetch, so do not widen this without a reason.
 */
export function vazirFontFaceCss(
  weights: readonly (keyof typeof vazirUrls)[] = [400, 700],
): string {
  return weights
    .map(
      (weight) => `@font-face {
  font-family: 'Vazir';
  src: url('${new URL(vazirUrls[weight], window.location.origin).href}') format('woff2');
  font-weight: ${weight};
  font-style: normal;
  font-display: swap;
}`,
    )
    .join("\n");
}
