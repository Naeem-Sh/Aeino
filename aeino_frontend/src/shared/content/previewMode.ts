/**
 * Content Studio preview mode — the public app's half of the admin "live shadow"
 * editor.
 *
 * The admin panel frames a real public page with `?__contentEdit=1` so an
 * operator can click the copy they want to change. For that to be worth
 * anything the page has to actually RENDER, and three of the pages the Studio
 * lists are gated behind things an operator sitting in the admin panel does not
 * have:
 *
 *   * `/ceremony/:code`  — the OTP-first gate sends anyone without a public
 *     session to `/login`, so the ceremony page (and the confirmation card,
 *     which lives on it) could never be previewed.
 *   * `/gift/new/:code`  — the acknowledgement gate bounces straight back to
 *     the ceremony page, which bounces to `/login`.
 *   * `/verify`          — redirects to `/login` when it has no phone in
 *     navigation state, which a framed load never has.
 *   * `/gift/result`     — the «paid_summary» section (`gift.paid_summary_*`)
 *     only ever renders once `GET /gifts/payment-summary` resolves, and that
 *     endpoint is payer-only: an operator sitting in the admin panel is never
 *     the payer, so those content rows could never be reached, let alone
 *     previewed. Unlike the pages above, relaxing the *client-side* gate would
 *     not help here — the data itself is guarded server-side, and fetching a
 *     real one to look at would show the operator an actual guest's name and
 *     payment amount just to proof-read a sentence. So this page gets a
 *     synthetic summary (`CONTENT_PREVIEW_GIFT_SUMMARY` below) instead of a
 *     real fetch — same "never real, never sent anywhere" shape as the stand-in
 *     user below, applied to a second endpoint preview mode cannot legitimately
 *     call.
 *
 * And in the other direction: an operator who happens to be logged in on the
 * public site as a host was redirected off `/`, `/login` and `/verify` to the
 * dashboard, so the landing page could not be previewed either.
 *
 * Preview mode relaxes exactly those client-side gates and nothing else. It is
 * NOT an authorisation bypass:
 *
 *   * Every request the framed page makes still carries whatever session the
 *     browser has (usually none) and is authorised server-side as usual. The
 *     one endpoint these pages read without a session — `GET
 *     /api/ceremonies/public?code=` — is already public by design and rate
 *     limited per IP against enumeration, so viewing it here reveals nothing a
 *     visitor holding the same code could not already fetch.
 *   * Nothing is written: ContentEditOverlay blocks link navigations and form
 *     submits inside the frame, and the backend would reject an unauthenticated
 *     write anyway.
 *
 * The flag is latched at module load rather than read live from the URL,
 * because a client-side navigation inside the frame (the operator pressing a
 * button on the page they are editing) drops the query string and would
 * otherwise silently end the session mid-edit. `ContentPreviewRouteSync` writes
 * the params back onto the URL so a full reload inside the frame stays in
 * preview too.
 */

import type { GiftPaymentSummary } from "@shared/types/gift";

export const CONTENT_EDIT_PARAM = "__contentEdit";
export const CONTENT_PARENT_PARAM = "__contentParent";

const initialSearch =
  typeof window === "undefined"
    ? new URLSearchParams()
    : new URLSearchParams(window.location.search);

const EDIT_MODE = initialSearch.has(CONTENT_EDIT_PARAM);
const PARENT_RAW = initialSearch.get(CONTENT_PARENT_PARAM);

/** True when this document was opened by the admin Content Studio. */
export function isContentEditMode(): boolean {
  return EDIT_MODE;
}

/** The admin origin as it was passed in, unparsed — for rebuilding the URL. */
export function contentParentParam(): string | null {
  return PARENT_RAW;
}

/**
 * Origin of the admin window this page talks to, or null when the param is
 * absent or unparseable (then the overlay falls back to its old permissive
 * behaviour, so a rolling deploy keeps working).
 */
export function contentParentOrigin(): string | null {
  if (!PARENT_RAW) return null;
  try {
    return new URL(PARENT_RAW).origin;
  } catch {
    return null;
  }
}

/**
 * Stand-in identity for the pages that read `user` while rendering. It exists
 * only so the gift form can lay out its "myself" row; it is never sent
 * anywhere, and the mutation it would feed is blocked in preview mode.
 */
export const CONTENT_PREVIEW_USER = {
  id: 0,
  phone: "09120000000",
  full_name: "مهمان نمونه",
  role: "user",
  kyc_status: "none",
  host_identity_verified_at: null,
} as const;

/**
 * Shown when someone presses the pay button inside a preview.
 *
 * Deliberately not an i18n key: it is operator-facing and can only ever appear
 * inside the Content Studio's frame, so it must not become a `site_content`
 * row cluttering the very page list the operator is editing — nor be shipped in
 * the public copy payload every guest downloads.
 */
export const PREVIEW_NO_PAYMENT_MESSAGE =
  "این صفحه در حالت پیش‌نمایش متن باز شده و پرداختی انجام نمی‌شود";

/**
 * Stand-in payment summary for `/gift/result`'s «paid_summary» section — see
 * the module docstring above for why this cannot be a real fetch. Fabricated
 * end-to-end (no ceremony, host, or gift in the database backs these ids),
 * two items so the per-contributor list and the total both have something to
 * render, and a host name present so the `paid_summary_intro` (not the
 * `_no_host` variant) is the one an operator sees by default.
 */
export const CONTENT_PREVIEW_GIFT_SUMMARY: GiftPaymentSummary = {
  ceremony_title: "مراسم نمونه",
  ceremony_short_code: "AB12CD",
  ceremony_type_code: "wedding",
  ceremony_type_name_fa: "عروسی",
  host_name: "میزبان نمونه",
  items: [
    { gift_id: 0, honoree_name: "مهمان نمونه یک", is_proxy_gift: false, amount: 5_000_000 },
    { gift_id: -1, honoree_name: "مهمان نمونه دو", is_proxy_gift: true, amount: 3_000_000 },
  ],
  gift_count: 2,
  total_amount: 8_000_000,
  total_commission: 160_000,
  total_paid: 8_160_000,
  tracking_code: "123456789012",
  paid_at: null,
} as const;
