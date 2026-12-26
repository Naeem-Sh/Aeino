/**
 * Brand asset URLs (admin copy — ADR 0012 keeps the two projects independent).
 *
 * The mark is imported rather than referenced by a `/public` path, so Vite
 * emits it under `dist/assets/` with a content hash. A `public/` file keeps the
 * same URL forever, which lets any proxy or browser holding it under a long
 * `Cache-Control` serve the OLD artwork after a redesign — the failure we hit
 * shipping the v0.3 logo. See docs/knowledge/static-asset-cache-busting.rtl.md.
 *
 * Generated from the designer's masters by `design/brand/build-assets.mjs`.
 * Admin never renders the wordmark lockup, so only the mark lives here.
 */
export { default as aeinoMarkUrl } from "./aeino-logo.svg";
