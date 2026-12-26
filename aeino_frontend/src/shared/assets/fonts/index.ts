/**
 * Vazir — the brand face. See project CLAUDE.md § Font Policy.
 *
 * `src/index.css` declares the `@font-face` rules for the app document itself.
 * This module exists for the documents the app *generates* — the QR print card,
 * the agreement export, anything built with `document.write` or a `Blob`. Those
 * are separate documents: they do not inherit the app's stylesheet, so a bare
 * `font-family: Vazir` there resolves to nothing and silently falls back to
 * Tahoma. Each generated document has to carry its own `@font-face`.
 *
 * Importing the woff2 files here (rather than hardcoding a path) is what makes
 * the URLs survive a production build — Vite content-hashes them into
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
 * The `font-family` value every surface uses. The fallbacks only ever apply in
 * the instant before the woff2 lands; Vazir itself is same-origin and precached.
 */
export const VAZIR_FONT_STACK = "Vazir, Vazirmatn, IRANSans, Tahoma, sans-serif";

/**
 * `@font-face` rules for a generated document, with absolute URLs.
 *
 * Absolute is not optional here. A print window opened as `about:blank` has no
 * useful base URL of its own, so the root-relative `/assets/…` that Vite emits
 * would not resolve. `window.location.origin` is the app's own origin, which is
 * where the fonts are served from.
 *
 * @param weights Which weights to embed. Default is 400 + 700: body and heading,
 *   which is all a print sheet normally needs. Ask for more only if the document
 *   actually renders them — each face is a real ~44KB fetch.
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
