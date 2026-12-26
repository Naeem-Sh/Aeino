import { Baby, Cake, Feather, Flower2, Gem, Heart, Sparkles, type LucideIcon } from 'lucide-react'

export interface CeremonyType {
  id: number
  code: string
  name_fa: string
}

// ─── ADR 0025 — ceremony-type roles + data-driven rules ─────────────────────────
// GET /api/ceremonies/type-config?code=  drives the wizard's dynamic
// principal-character (beneficiary) inputs and the date/duplicate rules.

export type CeremonyDateRule = 'future_only' | 'past_window' | 'none'
export type CeremonyDuplicateRule = 'pair' | 'single' | 'none'

/** A single principal-character slot of a ceremony type. `sort_order` 0 maps to
 *  the ceremony's `beneficiary_primary_*` columns, 1 to `beneficiary_secondary_*`
 *  (at most two roles per type). `key` is plain data — never a SQL identifier. */
export interface CeremonyTypeRoleConfig {
  key: string
  label_fa: string
  needs_national_id: boolean
  is_required: boolean
  sort_order: number
}

export interface CeremonyTypeConfig {
  id: number
  code: string
  name_fa: string
  date_rule: CeremonyDateRule
  date_past_window_days: number | null
  duplicate_rule: CeremonyDuplicateRule
  duplicate_cap: number
  roles: CeremonyTypeRoleConfig[]
}

export type CeremonyStatus =
  | 'pending_payment'
  | 'published'
  | 'closed'
  | 'archived'
  | 'expired'
  // legacy values kept for backwards compatibility while older rows linger
  | 'draft'
  | 'active'

export interface CeremonyListItem {
  id: number
  /** Derived server-side from the ceremony type + its principal characters —
   *  a ceremony has no stored title. */
  display_name: string
  slug: string | null
  short_code: string | null
  event_date: string
  status: CeremonyStatus
  /** ADR 0028 — NULL until the first paid gift opens the window. */
  gifts_close_at: string | null
  ceremony_type_code: string
  ceremony_type_name_fa: string
  gift_count: number
  total_gifts_amount: number
}

/** Paginated response of `GET /api/ceremonies` (host's own list). */
export interface CeremonyListPageOut {
  items: CeremonyListItem[]
  total: number
  page: number
  page_size: number
}

export interface CeremonyDetail {
  id: number
  display_name: string
  host_name: string | null
  slug: string | null
  short_code: string | null
  event_date: string
  /** Local wall-clock start time as "HH:MM:SS". Null when not set. */
  event_time: string | null
  location: string | null
  location_lat: number | null
  location_lng: number | null
  status: CeremonyStatus
  /**
   * Gift-acceptance window (ADR 0028). `gifts_close_at` is NULL until the first
   * paid gift opens it, then frozen — so it can be shown to the host as a
   * deadline rather than an estimate. `closed_reason` distinguishes «the host
   * ended this» from «the deadline passed» from «no gift ever came» (ADR 0040
   * — `gifts_close_at` stays NULL for that third case too, since the window
   * never opened).
   */
  first_gift_paid_at: string | null
  gifts_close_at: string | null
  closed_at: string | null
  closed_reason: 'host' | 'gift_window_expired' | 'no_gift_received' | null
  is_public: boolean
  gift_target_amount: number | null
  ceremony_type_id: number
  ceremony_type_name_fa: string
  host_user_id: number
  created_at: string
}

// ─── v2 wizard payloads (ADR 0020) ─────────────────────────────────────────────

export interface HostIdentityStep1In {
  national_id: string
  birth_date: string // ISO YYYY-MM-DD (Gregorian)
  identity_verified_toggle: boolean
}

export interface HostIdentityStep1Out {
  user_id: number
  national_id: string
  birth_date: string
  host_identity_verified_at: string | null
}

export interface BeneficiaryIn {
  name: string
  national_id: string
}

export interface CeremonyDraftStep2In {
  // Any active type code (ADR 0025 — was locked to 'wedding' | 'funeral').
  ceremony_type_code: string
  // `host_name` is not part of the payload — the backend always derives it from
  // the authenticated user's profile (anti data-manipulation).
  beneficiary_primary: BeneficiaryIn
  beneficiary_secondary: BeneficiaryIn | null
  event_date: string
  /** Optional "HH:MM" start time; null when the host left it blank. */
  event_time: string | null
  event_province: string
  event_city: string
  event_venue_name: string
  event_venue_location: { lat: number; lng: number } | null
  cover_image_url: string | null
  death_inquiry_verified_toggle: boolean
}

export interface CeremonyDraftStep2Out {
  ceremony_id: number
  status: string
  setup_fee_amount: number
}

export interface BeneficiaryOut {
  name: string
  national_id: string | null
}

/**
 * A `pending_payment` registration read back so the wizard can resume it
 * (`GET /ceremonies/wizard/draft`). The wizard's own state lives in
 * sessionStorage and dies with the tab; this is the host's route back to a
 * ceremony they created but never paid the setup fee for.
 */
export interface CeremonyDraftResumeOut {
  ceremony_id: number
  status: string
  setup_fee_amount: number
  ceremony_type_code: string
  beneficiary_primary: BeneficiaryOut
  beneficiary_secondary: BeneficiaryOut | null
  event_date: string
  event_time: string | null
  event_province: string | null
  event_city: string | null
  event_venue_name: string | null
  event_venue_location: { lat: number; lng: number } | null
  /** True once step 3 recorded an acceptance — payment can be retried directly. */
  legal_terms_accepted: boolean
}

export interface BankCardResponse {
  id: number
  card_last_4: string
  sheba_masked: string
  holder_name: string
  is_default: boolean
  verified_at: string | null
  sheba_owner_verified_at: string | null
}

export interface BankCardListOut {
  cards: BankCardResponse[]
}

export interface SetupPaymentStep3In {
  legal_terms_accepted: boolean
}

export interface SetupPaymentStep3Out {
  ceremony_id: number
  payment_transaction_id: number
  payment_url: string
  setup_fee_amount: number
}

export interface CeremonySetupPaymentRetryOut {
  ceremony_id: number
  payment_transaction_id: number
  payment_url: string
}

// The currently-active hosting agreement served for Step 3 (ADR 0026 / AG-4).
// `content_html` is server-sanitized (nh3 allow-list) — safe to render via
// dangerouslySetInnerHTML in AgreementViewer. The old `text` field is gone.
// One contract parameter resolved to this ceremony's real value. `group` is a
// stable key (`ceremony` | `host` | `beneficiary` | `contract`) the review
// block sections by; `label` is the Persian field name the backend owns,
// because it is the same wording the admin sees in the composer.
export interface ContractParameterOut {
  placeholder: string
  group: string
  label: string
  value: string
}

// A parameter the contract names that the ceremony cannot satisfy yet. `code`
// is stable (`missing` | `invalid_national_id` | `invalid_phone`) and the
// front-end owns its Persian wording.
export interface ContractProblemOut {
  placeholder: string
  label: string
  code: string
}

export interface LegalTermsOut {
  document_id: number
  version: string
  title: string | null
  content_html: string
  content_hash: string
  // Populated only when the request carried a `ceremony_id` — then
  // `content_html` is this ceremony's rendered contract rather than the template.
  parameters: ContractParameterOut[]
  problems: ContractProblemOut[]
}

// The frozen agreement snapshot a host accepted for one ceremony (AG-4).
// `accepted` is false (detail fields null) when no acceptance was recorded yet.
export interface AgreementAcceptedOut {
  ceremony_id: number
  accepted: boolean
  document_id: number | null
  version: string | null
  version_number: number | null
  title: string | null
  content_html: string | null
  content_hash: string | null
  accepted_at: string | null
  // True when `content_html` is the copy rendered for this ceremony. False only
  // for acceptances recorded before contract parameters existed, which have no
  // personalized snapshot and fall back to the shared template.
  personalized: boolean
}

// Admin-editable lifecycle messages — fetched per trigger from
// GET /api/notifications/rendered-message. Triggers in use today:
//   - ceremony.registration_start.host   → banner shown on wizard Step 1
//   - ceremony.published.host            → confirmation modal after setup-fee verify
//   - ceremony.invitation_offer.host     → post-publish digital-invite prompt
export type LifecycleTriggerCode =
  | 'ceremony.registration_start.host'
  | 'ceremony.published.host'
  | 'ceremony.invitation_offer.host'

export interface RenderedMessageOut {
  trigger_code: LifecycleTriggerCode | string
  ceremony_id: number | null
  body: string
}

export interface UserProfile {
  id: number
  phone: string
  full_name: string | null
  role: string
  kyc_status: 'none' | 'pending' | 'verified' | 'rejected'
  iban: string | null
  bank_account_name: string | null
  national_id: string | null
  birth_date: string | null  // ISO YYYY-MM-DD (Gregorian)
  host_identity_verified_at: string | null  // ISO datetime
  created_at: string
}

export interface UserProfileUpdate {
  full_name?: string | null
  iban?: string | null
  bank_account_name?: string | null
}

export interface IdentityInquireBody {
  national_id: string
  birth_date: string  // ISO YYYY-MM-DD
}

export interface IdentityInquireResponse {
  simulated_code: string
  ttl_seconds: number
}

export interface IdentityVerifyResponse {
  host_identity_verified_at: string
}

// Maps ceremony type code to display icon
export const CEREMONY_TYPE_ICON: Record<string, LucideIcon> = {
  wedding:     Heart,
  funeral:     Feather,
  birthday:    Cake,
  engagement:  Gem,
  anniversary: Flower2,
  baby_shower: Baby,
  other:       Sparkles,
}

export function ceremonyTypeIcon(code: string): LucideIcon {
  return CEREMONY_TYPE_ICON[code] ?? Sparkles
}
