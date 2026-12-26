/**
 * Brand asset URLs.
 *
 * Every file here is imported rather than referenced by a `/public` path, so
 * Vite emits it under `dist/assets/` with a content hash. A `public/` file
 * keeps the same URL forever, which lets any proxy or browser holding it under
 * a long `Cache-Control` serve the OLD artwork after a redesign — the failure
 * we hit shipping the v0.3 logo. A hashed filename cannot go stale: new content
 * means a new URL. See docs/knowledge/static-asset-cache-busting.rtl.md.
 *
 * The files themselves are generated from the designer's masters by
 * `design/brand/build-assets.mjs` — never hand-edited.
 *
 * Prefer the `AeinoLogo` / `AeinoLockup` components over these URLs. Import a
 * URL directly only when an API needs a string (e.g. drawing into a canvas).
 */
export { default as aeinoMarkUrl } from "./aeino-logo.svg";
export { default as aeinoLockupOnDarkUrl } from "./aeino-lockup-on-dark.png";
export { default as aeinoLockupOnLightUrl } from "./aeino-lockup-on-light.png";
