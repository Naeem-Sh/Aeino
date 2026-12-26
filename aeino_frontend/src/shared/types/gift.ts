// Gift module — types shared between public submission flow and host dashboard.
// Mirrors the backend Pydantic schemas in operations/gift/schema.py.

export type GiftStatus = 'pending' | 'paid' | 'failed' | 'refunded'

export interface HonoreeInput {
  name: string
  phone?: string | null
  /** Per-honoree contribution in Rials. Each honoree carries their own amount. */
  amount: number
  /**
   * Client intent flag — this honoree IS the authenticated payer ("خودم").
   * When true the server stamps name/phone from the session identity and
   * ignores the client-supplied values (anti-tamper). Never trusted for
   * identity, only as intent.
   */
  is_self?: boolean
}

export interface GiftInitiateBody {
  ceremony_short_code: string
  /** Guest confirmed the ceremony identity on the confirm screen. Must be true — backend rejects anything else. */
  ceremony_confirmed: true
  /** Top-level amount in Rials — used ONLY when honorees is empty (self-gift). */
  amount?: number | null
  /** Empty list ⇒ single self-gift in the payer's name using top-level amount. */
  honorees?: HonoreeInput[]
  /**
   * Optional co-contributor phone numbers. These are snapshotted on the gift
   * row as a shared attribution — NOT a payment split. All phones in this list
   * are recorded alongside the payer on every sibling gift row.
   */
  co_contributors?: string[]
  /**
   * Acknowledges a second direct (self-name) gift to a ceremony the payer has
   * already paid one on. Omitted/false on the first attempt so the backend
   * returns `gift.duplicate_self_needs_confirm` (409); the re-submit after the
   * guest confirms carries true and the payment goes through.
   */
  confirm_duplicate?: boolean
}

export interface GiftInitiateResponse {
  gift_ids: number[]
  gift_count: number
  commission_per_honoree: number
  total_amount: number
  payment_authority: string
  redirect_url: string
}

/**
 * Host-facing gift row. Carries no payer identity and no proxy flag — a gift
 * paid on someone else's behalf is indistinguishable from a direct one on
 * every host surface. The distinction lives only in the admin panel.
 */
export interface GiftListItem {
  id: number
  ceremony_id: number
  honoree_name: string
  amount: number
  commission_amount: number
  total_paid: number
  status: GiftStatus
  paid_at: string | null
  created_at: string
}

export interface GiftListOut {
  items: GiftListItem[]
  total_count: number
  total_paid_amount: number
}

export interface GiftDetail extends GiftListItem {
  honoree_phone: string | null
  payment_transaction_id: number | null
  failed_at: string | null
  refunded_at: string | null
  failure_reason: string | null
}

/** One contributor line on the post-payment summary. */
export interface GiftPaymentSummaryItem {
  gift_id: number
  honoree_name: string
  is_proxy_gift: boolean
  /** This contributor's own share in Rials — commission excluded. */
  amount: number
}

/**
 * GET /gifts/payment-summary?gift_id= — the whole payment a gift belonged to.
 *
 * Scoped to a payment GROUP, not one gift: a multi-honoree initiate creates N
 * sibling rows sharing one PaymentTransaction, and the guest paid for all of
 * them at once. Money is Rials (convert with `formatToman`). No copy in here —
 * every sentence on that screen is admin-editable site_content read via `t()`.
 * Mirrors backend `GiftPaymentSummaryOut`.
 */
export interface GiftPaymentSummary {
  ceremony_title: string
  ceremony_short_code: string | null
  ceremony_type_code: string
  ceremony_type_name_fa: string
  host_name: string | null
  items: GiftPaymentSummaryItem[]
  gift_count: number
  /** Σ item amounts — the «جمع کل همیاری» figure. */
  total_amount: number
  total_commission: number
  /** Σ (amount + commission) — what actually left the payer's card. */
  total_paid: number
  /** Gateway reference for support lookups; null for host-recorded cash gifts. */
  tracking_code: string | null
  paid_at: string | null
}

/**
 * Public gift config (GET /gifts/config) — admin-editable copy + bounds.
 * Every string here is a SYSTEM_SETTING so legal-adjacent wording can change
 * without a deploy. Mirrors backend `GiftConfigOut`.
 */
export interface CommissionRule {
  /** `formula` means an admin expression decides — only /gifts/quote knows the real figure. */
  mode: 'simple' | 'formula'
  fixed_rial: number
  percent: number
  min_rial: number
  /** 0 means no ceiling. */
  max_rial: number
}

/** POST /gifts/quote — the exact price, from the same resolver that charges. */
export interface GiftQuoteLineIn {
  amount_rial: number
  is_proxy_gift?: boolean
}

export interface GiftQuoteLine {
  amount_rial: number
  commission_rial: number
  total_rial: number
}

export interface GiftQuote {
  lines: GiftQuoteLine[]
  total_amount_rial: number
  total_commission_rial: number
  grand_total_rial: number
}

export interface GiftConfig {
  gift_min_rial: number
  gift_max_rial: number
  /**
   * Commission for a gift of exactly `gift_min_rial` — a real number to show
   * before the guest has typed anything. NOT the price of every gift: under a
   * percentage rule it grows with the amount, so anything shown next to a real
   * amount must come from /gifts/quote.
   */
  commission_rial: number
  commission: CommissionRule
  otp_expiry_seconds: number
  /** Irreversibility warning shown next to the acknowledgement checkbox. */
  ceremony_confirmation_message: string
  /** Heading above the ceremony detail box. */
  confirmation_intro: string
  /**
   * Acknowledgement checkbox label. May contain the literal token
   * `{disclaimer}`, which renders as the «سلب مسئولیت» link.
   */
  acknowledgement_text: string
  /** Body shown when the guest opens the «سلب مسئولیت» link. */
  disclaimer_text: string
  /** Post-payment result screen copy — festive/somber success + failure. */
  result_festive_title: string
  result_festive_body: string
  result_somber_title: string
  result_somber_body: string
  result_failure_title: string
  result_failure_hint: string
}

// Ceremony as seen by a guest (no host-only fields).
export interface CeremonyPublicView {
  id: number
  display_name: string
  /** Host display name shown on the confirmation screen. Null on legacy rows. */
  host_name: string | null
  short_code: string
  event_date: string
  /** Local wall-clock start time as "HH:MM:SS". Null when the host left it blank. */
  event_time: string | null
  location: string | null
  location_lat: number | null
  location_lng: number | null
  status: string
  /**
   * ISO instant this ceremony stops accepting gifts (ADR 0028). NULL until the
   * first paid gift opens the window; frozen from then on, so it is safe to
   * show a guest as a deadline rather than an estimate.
   */
  gifts_close_at: string | null
  is_public: boolean
  gift_target_amount: number | null
  ceremony_type_name_fa: string
  ceremony_type_code: string
  // Principal characters: role label + registered name (ADR 0025 CR-5).
  // Ordered primary then secondary; empty when no names are set.
  personas: { label_fa: string; name: string }[]
}
