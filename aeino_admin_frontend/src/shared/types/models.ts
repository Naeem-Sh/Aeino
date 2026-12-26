// Backend response types — keep in sync with aeino_backend Pydantic schemas.

export interface AdminMe {
  id: number;
  email: string;
  full_name: string | null;
  role: "super_admin" | "admin" | "support";
  permissions: Record<string, ActivityFlags>;
  is_super_admin: boolean;
  force_password_change: boolean;
}

export interface ActivityFlags {
  can_view: boolean;
  can_create: boolean;
  can_edit: boolean;
  can_delete: boolean;
  can_print: boolean;
  can_export: boolean;
}

export interface AdminLoginStep1Out {
  status: "totp_required" | "totp_enroll_required";
  pre_auth_token: string;
  requires_password_change: boolean;
  requires_totp_enroll: boolean;
}

export interface AdminLoginStep2Out {
  id: number;
  email: string;
  full_name: string | null;
  role: string;
}

export interface AdminTotpEnrollStartOut {
  secret: string;
  provisioning_uri: string;
  recovery_codes: string[];
}

export interface AdminUser {
  id: number;
  email: string | null;
  phone: string | null;
  full_name: string | null;
  role: "super_admin" | "admin" | "support";
  is_active: boolean;
  suspended_at: string | null;
  suspended_reason: string | null;
  last_login_at: string | null;
  last_login_ip: string | null;
  totp_enabled: boolean;
  force_password_change: boolean;
  force_totp_enroll: boolean;
  created_at: string;
  groups: string[];
}

export interface AdminUserList {
  items: AdminUser[];
}

export interface AccessEntity {
  id: number;
  key: string;
  label_fa: string;
  description_fa: string | null;
}

export interface AccessGroup {
  id: number;
  name: string;
  description: string | null;
  is_active: boolean;
  is_system: boolean;
  member_count: number;
}

export interface PermissionRow {
  id: number | null;
  entity_id: number;
  entity_key: string;
  entity_label_fa: string;
  can_view: boolean;
  can_create: boolean;
  can_edit: boolean;
  can_delete: boolean;
  can_print: boolean;
  can_export: boolean;
}

export interface AccessGroupMember {
  id: number;
  user_id: number;
  group_id: number;
  user_full_name: string | null;
  user_email: string | null;
  user_phone: string | null;
  group_name: string | null;
}

export interface AuditLog {
  id: number;
  actor_user_id: number | null;
  actor_role: string | null;
  actor_email: string | null;
  actor_phone: string | null;
  action: string | null;
  resource_type: string | null;
  resource_id: number | null;
  request_method: string;
  request_path: string;
  query_string: string | null;
  ip_address: string;
  user_agent: string | null;
  request_id: string | null;
  status_code: number;
  duration_ms: number;
  request_body: Record<string, unknown> | null;
  response_summary: string | null;
  error_code: string | null;
  created_at: string;
}

export interface AuditLogList {
  items: AuditLog[];
  total: number;
  page: number;
  page_size: number;
}

export interface LoginEvent {
  id: number;
  user_id: number;
  phone: string | null;
  email: string | null;
  event_type: string;
  success: boolean;
  ip_address: string;
  user_agent: string | null;
  created_at: string;
}

export interface LoginEventList {
  items: LoginEvent[];
  total: number;
  page: number;
  page_size: number;
}

export interface FormulaTemplate {
  id: number;
  code: string;
  label_fa: string;
  description_fa: string | null;
  is_active: boolean;
  context_keys: string[];
  current_version_number: number | null;
  current_expression: string | null;
  versions_count: number;
}

export interface FormulaVersion {
  id: number;
  template_id: number;
  version_number: number;
  expression: string;
  notes: string | null;
  is_current: boolean;
  created_by_user_id: number;
  created_at: string;
}

export interface FormulaPreviewOut {
  ok: boolean;
  result: unknown;
  error_code: string | null;
  error_detail: string | null;
  variables_used: Record<string, unknown>;
}

export interface FormulaContextInfo {
  variables: Record<string, string>;
  sample: Record<string, unknown>;
}

export interface FormulaContexts {
  contexts: Record<string, FormulaContextInfo>;
  safe_functions: string[];
}

// ─────────────── Accounting ───────────────

export interface AccAccount {
  id: number;
  code: string;
  title_fa: string;
  title_en: string | null;
  nature: "debtor" | "creditor" | "both";
  category: "asset" | "liability" | "equity" | "revenue" | "expense";
  parent_id: number | null;
  level: number;
  is_active: boolean;
  is_detail: boolean;
  description: string | null;
}

export interface AccAccountTreeNode extends AccAccount {
  children: AccAccountTreeNode[];
}

export interface JournalLine {
  id: number;
  journal_entry_id: number;
  account_id: number;
  line_number: number;
  description: string | null;
  debit: string;
  credit: string;
  account_code: string | null;
  account_title_fa: string | null;
}

export interface JournalEntry {
  id: number;
  entry_number: number;
  entry_date: string;
  description: string;
  journal_type: string;
  status: "draft" | "confirmed" | "posted";
  total_debit: string;
  total_credit: string;
  is_auto_generated: boolean;
  created_by_user_id: number;
  confirmed_at: string | null;
  posted_at: string | null;
  created_at: string;
  lines: JournalLine[];
}

export interface JournalEntryListItem {
  id: number;
  entry_number: number;
  entry_date: string;
  description: string;
  journal_type: string;
  status: "draft" | "confirmed" | "posted";
  total_debit: string;
  total_credit: string;
  lines_count: number;
}

export interface FiscalPeriod {
  id: number;
  year: number;
  month: number; // 0 = annual period, 1-12 = monthly
  status: "open" | "closed";
  closed_at: string | null;
  closed_by_user_id: number | null;
  closing_entry_id: number | null;
  created_at: string;
}

export interface TrialBalanceRow {
  account_id: number;
  account_code: string;
  account_title_fa: string;
  category: string;
  debit_sum: string;
  credit_sum: string;
  balance: string;
}

// ─────────────── Financial reports (ACC-4) ───────────────

export interface AccountLedgerRow {
  entry_id: number;
  entry_number: number;
  entry_date: string;
  description: string;
  debit: string;
  credit: string;
  balance: string;
}

export interface AccountLedgerOut {
  account_id: number;
  account_code: string;
  account_title_fa: string;
  category: string;
  nature: string;
  from_date: string | null;
  to_date: string | null;
  opening_balance: string;
  rows: AccountLedgerRow[];
  total_debit: string;
  total_credit: string;
  closing_balance: string;
}

export interface BalanceSheetLine {
  account_id: number;
  account_code: string;
  account_title_fa: string;
  amount: string;
}

export interface BalanceSheetOut {
  as_of: string;
  assets: BalanceSheetLine[];
  total_assets: string;
  liabilities: BalanceSheetLine[];
  total_liabilities: string;
  equity: BalanceSheetLine[];
  total_equity_base: string;
  net_income: string;
  total_equity: string;
  total_liabilities_and_equity: string;
  is_balanced: boolean;
}

export interface IncomeStatementLine {
  account_id: number;
  account_code: string;
  account_title_fa: string;
  amount: string;
}

export interface IncomeStatementOut {
  from_date: string | null;
  to_date: string | null;
  revenues: IncomeStatementLine[];
  total_revenue: string;
  expenses: IncomeStatementLine[];
  total_expense: string;
  net_income: string;
}

// ─────────────── System settings ───────────────

export interface SystemSetting {
  id: number;
  key: string;
  value: unknown;
  label_fa: string;
  description_fa: string | null;
  value_type: "string" | "int" | "float" | "bool" | "json";
  is_super_admin_only: boolean;
  is_locked: boolean;
  updated_at: string;
}

// Content Studio — one editable public-surface string.
export interface SiteContentItem {
  key: string;
  page: string;
  section: string;
  context: "inline" | "modal" | "toast" | "input";
  is_shared: boolean;
  label_fa: string;
  value_fa: string;
  sort_order: number;
  updated_at: string;
}

export interface SiteContentList {
  items: SiteContentItem[];
  pages: string[];
}

// Read-only reference data for the message-template ceremony-type dropdown
// (ADR 0027 — no admin management path, matches backend CeremonyTypeOut).
export interface CeremonyType {
  id: number;
  code: string;
  name_fa: string;
}

export interface MessageTemplate {
  id: number;
  ceremony_type_id: number | null;
  trigger_code: string;
  body_fa: string;
  is_active: boolean;
  notes: string | null;
  updated_at: string;
}

export interface MessageTemplateList {
  items: MessageTemplate[];
}

/** One `{token}` an admin may write into a template body. */
export interface TemplatePlaceholder {
  name: string;
  /** Trigger codes whose render context supplies this token. */
  triggers: string[];
  /** What the value is an alias for — DB column or derivation, in Persian. */
  source: string;
  sample: string;
}

/** What one trigger is for: when it fires, who receives it, on what channel. */
export interface TriggerDoc {
  code: string;
  /** `sms` | `in_app` | `sms_in_app` | `sms_push` — the panel owns the label. */
  channel: string;
  recipient: string;
  when: string;
}

export interface PlaceholderCatalogue {
  placeholders: TemplatePlaceholder[];
  /** Trigger codes an admin may write a template for. */
  triggers: string[];
  /** One entry per code in `triggers`, same order. */
  trigger_docs: TriggerDoc[];
}

export interface AuditStats {
  total_events: number;
  error_events: number;
  unique_actors: number;
  last_event_at: string | null;
}

// ─────────────── Host users (admin) ───────────────

export interface HostUserCeremonyItem {
  id: number;
  /** Derived server-side from the ceremony type + principal characters. */
  display_name: string;
  status: string;
  event_date: string;
  created_at: string;
}

export interface HostUserListItem {
  id: number;
  phone: string;
  full_name: string | null;
  role: string;
  kyc_status: string;
  bank_verified: boolean;
  is_active: boolean;
  suspended_at: string | null;
  ceremony_count: number;
  created_at: string;
}

export interface HostUserDetail {
  id: number;
  phone: string;
  full_name: string | null;
  role: string;
  kyc_status: string;
  bank_verified: boolean;
  is_active: boolean;
  suspended_at: string | null;
  suspended_reason: string | null;
  national_id: string | null;
  birth_date: string | null;
  iban: string | null;
  bank_account_name: string | null;
  created_at: string;
  ceremony_count: number;
  gift_count_as_payer: number;
  gift_total_paid_rial: number;
  recent_ceremonies: HostUserCeremonyItem[];
}

// ─────────────── Suspicious profiles (admin risk report) ───────────────

export type SuspiciousProfileStatus = "open" | "dismissed" | "confirmed";

export interface SuspiciousProfileItem {
  id: number;
  user_id: number;
  phone: string;
  full_name: string | null;
  /** Set while the account is suspended — for any reason, not only this flag. */
  user_suspended_at: string | null;

  ceremony_id: number;
  ceremony_display_name: string | null;
  ceremony_short_code: string | null;

  /** Distinct settled gateway payments this profile made into that ceremony. */
  payment_count: number;
  total_paid_rial: number;
  // null unless the caller is super_admin — the cut-offs are risk.* config.
  report_threshold: number | null;
  suspend_threshold: number | null;

  first_detected_at: string;
  last_detected_at: string;
  /** Set only when this flag is what triggered the automatic suspension. */
  auto_suspended_at: string | null;

  status: SuspiciousProfileStatus;
  reviewed_at: string | null;
  review_note: string | null;
}

export interface SuspiciousProfileList {
  items: SuspiciousProfileItem[];
  total: number;
  page: number;
  page_size: number;
  open_count: number;
}

// ─────────────── Bank-card verification (admin) ───────────────

export interface UserBankCardItem {
  bank_card_id: number;
  card_last_4: string;
  sheba_masked: string;
  holder_name: string;
  is_default: boolean;
  verified_at: string | null;
  sheba_owner_verified_at: string | null;
  created_at: string;
}

export interface UserBankCardListOut {
  user_id: number;
  items: UserBankCardItem[];
}

export interface VerificationOverrideOut {
  target_type: string;
  target_id: number;
  verified_at: string;
  already_verified: boolean;
}

// ─────────────── Settlement (admin) ───────────────

export interface SettlementItemOut {
  id: number;
  gift_id: number;
  amount: number;
  created_at: string;
}

export interface SettlementAdminListItem {
  id: number;
  host_user_id: number;
  host_name: string | null;
  host_phone: string;
  /** null for wallet-level withdrawals spanning all ceremonies */
  ceremony_id: number | null;
  ceremony_title: string | null;
  status: string;
  amount: number;
  iban_snapshot: string;
  created_at: string;
  paid_at: string | null;
  failed_at: string | null;
  failure_reason: string | null;
  admin_note: string | null;
  item_count: number;
}

export interface SettlementAdminDetail {
  id: number;
  host_user_id: number;
  host_name: string | null;
  host_phone: string;
  /** null for wallet-level withdrawals spanning all ceremonies */
  ceremony_id: number | null;
  ceremony_title: string | null;
  status: string;
  amount: number;
  iban_snapshot: string;
  bank_account_name_snapshot: string | null;
  processed_at: string | null;
  created_at: string;
  paid_at: string | null;
  failed_at: string | null;
  failure_reason: string | null;
  admin_note: string | null;
  item_count: number;
  items: SettlementItemOut[];
}

export interface RevenueSummaryOut {
  from_date: string;
  to_date: string;
  setup_fee_total: number;
  gift_commission_total: number;
  period_gift_count: number;
  period_ceremony_count: number;
}

export interface GatewayHealthResult {
  gateway_name: string;
  status: "ok" | "degraded" | "down";
  latency_ms: number | null;
  last_checked: string;
}

export interface GatewayStatusOut {
  gateways: GatewayHealthResult[];
}

export interface IpBlocklistItem {
  ip: string;
  reason: string;
  blocked_at: string;
  blocked_by_user_id: number | null;
  expires_at: string | null;
}

export interface IpBlocklistList {
  items: IpBlocklistItem[];
  total: number;
  page: number;
  page_size: number;
}

// ─────────────── Refund (admin) ───────────────

export interface RefundListItem {
  id: number;
  gift_id: number;
  amount_snapshot: number;
  status: string;
  reason: string;
  requested_by_admin_id: number;
  created_at: string;
  approved_at: string | null;
  rejected_at: string | null;
}

export interface RefundRequestOut {
  id: number;
  gift_id: number;
  amount_snapshot: number;
  status: string;
  reason: string;
  requested_by_admin_id: number;
  approved_by_admin_id: number | null;
  approved_at: string | null;
  rejected_at: string | null;
  admin_note: string | null;
  created_at: string;
}

export interface RefundSearchOut {
  items: RefundListItem[];
  total: number;
  page: number;
  page_size: number;
}

// ─────────────── User Journey (admin support) ───────────────

export interface JourneyEvent {
  event_type: string;
  timestamp: string;
  label: string;
  amount: number | null;
  ceremony_id: number | null;
  ceremony_title: string | null;
  extra: Record<string, unknown>;
}

export interface UserJourneyOut {
  user_id: number;
  phone: string;
  full_name: string | null;
  national_id: string | null;
  kyc_status: string;
  is_active: boolean;
  suspended_at: string | null;
  created_at: string;
  events: JourneyEvent[];
  total_ceremonies: number;
  total_gifts_received: number;
  total_gifts_received_amount: number;
  total_settlements_paid: number;
  total_settlements_paid_amount: number;
}

// ─────────────── Pricing (admin) ───────────────

/** How the gift commission is priced. `formula` hands it to the expression engine. */
export type CommissionMode = "simple" | "formula";

export interface Pricing {
  commission_mode: CommissionMode;
  commission_fixed_rial: number;
  commission_percent: number;
  commission_min_rial: number;
  /** 0 means no ceiling. */
  commission_max_rial: number;
  gift_min_amount_rial: number;
  gift_max_amount_rial: number;
  refund_auto_approval_threshold_rial: number;
  /** False in formula mode = the expression is not running; the simple rule prices instead. */
  formula_active: boolean;
  formula_expression: string | null;
}

export interface PricingPreview {
  amount_rial: number;
  commission_rial: number;
  total_rial: number;
  /** "simple" | "formula" | "formula_fallback" — which branch produced the number. */
  source: string;
}

// ─── Invitation pricing (admin, ADR 0035; flat per-recipient 1405/05/24) ───

export interface InvitationPricing {
  /** Flat charge per recipient. The order total is this × the pending count. */
  per_recipient_fee_rial: number;
  /** Internal retry cap — how many times a failed guest is re-sent to. */
  max_attempts: number;
}

// ─────────────── Agreement documents (admin legal, ADR 0026) ───────────────

/** Document families served by the platform. One published version each. */
export const AGREEMENT_DOCUMENT_KEYS = ["ceremony_hosting_agreement", "privacy_policy"] as const;
export type AgreementDocumentKey = (typeof AGREEMENT_DOCUMENT_KEYS)[number];

export type AgreementStatus = "draft" | "published" | "archived";

export interface AgreementListItem {
  id: number;
  document_key: string;
  version_number: number;
  title: string | null;
  original_filename: string;
  status: AgreementStatus;
  published_at: string | null;
  created_by_admin_id: number | null;
  created_at: string;
}

export interface AgreementDetail extends AgreementListItem {
  content_html: string;
  content_hash: string;
  /** Placeholder-shaped text (e.g. `{{تاریخ روز}}`) this body will never
   * substitute — computed on every read from `content_html`. Empty when the
   * body only uses real catalogued `{token}`s. */
  placeholder_mistakes: string[];
}

export interface AgreementSource {
  id: number;
  document_key: string;
  version_number: number;
  title: string | null;
  original_mime: string;
  /** null for .docx-uploaded versions — those have no editable text source. */
  source_markdown: string | null;
}

// ─────────────── Judicial Report (admin legal) ───────────────

export interface JudicialGiftItem {
  gift_id: number;
  amount: number;
  commission_amount: number;
  total_paid: number;
  status: string;
  honoree_name: string | null;
  honoree_phone: string | null;
  paid_at: string | null;
  refunded_at: string | null;
  created_at: string;
}

export interface JudicialSettlementItem {
  settlement_id: number;
  amount: number;
  status: string;
  iban_snapshot: string;
  bank_account_name_snapshot: string | null;
  created_at: string;
  processed_at: string | null;
}

export interface JudicialCeremonyItem {
  ceremony_id: number;
  display_name: string;
  event_date: string;
  status: string;
  slug: string | null;
  beneficiary_primary_name: string | null;
  beneficiary_primary_national_id: string | null;
  beneficiary_secondary_name: string | null;
  published_at: string | null;
  created_at: string;
  total_gifts: number;
  total_paid_amount: number;
  total_commission: number;
  settlements: JudicialSettlementItem[];
  gifts: JudicialGiftItem[];
}

export interface JudicialReportOut {
  generated_at: string;
  report_type: string;
  user_id: number;
  phone: string;
  full_name: string | null;
  national_id: string | null;
  birth_date: string | null;
  kyc_status: string;
  iban: string | null;
  bank_account_name: string | null;
  account_created_at: string;
  ceremonies: JudicialCeremonyItem[];
  summary_total_ceremonies: number;
  summary_total_gifts_paid: number;
  summary_total_gift_amount: number;
  summary_total_commission: number;
  summary_total_settled: number;
}

// ─────────────── Host ceremonies (admin) ───────────────

export interface AdminCeremonyListItem {
  id: number;
  display_name: string;
  slug: string | null;
  short_code: string | null;
  ceremony_type_name_fa: string;
  event_date: string;
  location_display: string | null;
  host_name: string | null;
  host_phone: string;
  status: string;
  paid_gift_count: number;
  total_paid_gift_amount: number;
  /** Reports still awaiting an operator — drives the row's alarm marker. */
  open_report_count: number;
  /** Every report ever filed, so an actioned ceremony stays legible. */
  report_count: number;
  /** Identifiers currently blocked because of this ceremony. */
  active_suspension_count: number;
  created_at: string;
}

export interface AdminCeremonyListOut {
  items: AdminCeremonyListItem[];
  total: number;
  /** Open reports across every ceremony — the sidebar badge. */
  open_report_count: number;
}

/** A problem report a guest filed against a ceremony. */
export interface CeremonyReportItem {
  id: number;
  ceremony_id: number;
  ceremony_short_code: string;
  reporter_phone: string;
  reporter_user_id: number | null;
  reporter_name: string | null;
  description: string;
  status: "new" | "reviewing" | "resolved" | "rejected";
  admin_note: string | null;
  reviewed_at: string | null;
  created_at: string;
}

export interface CeremonyReportListOut {
  items: CeremonyReportItem[];
  total: number;
  open_count: number;
}

export type SuspensionSubjectType = "national_id" | "phone";
export type SuspensionOrigin =
  | "host_national_id"
  | "beneficiary_national_id"
  | "host_phone";

export interface IdentitySuspensionItem {
  id: number;
  subject_type: SuspensionSubjectType;
  subject_value: string;
  origin: SuspensionOrigin;
  reason: string;
  user_id: number | null;
  froze_account: boolean;
  lifted_at: string | null;
  lift_reason: string | null;
  created_at: string;
}

export interface CeremonySuspensionState {
  ceremony_id: number;
  items: IdentitySuspensionItem[];
  host_national_id_suspended: boolean;
  beneficiary_national_ids_suspended: boolean;
  host_phone_suspended: boolean;
}

export interface CeremonySuspendPayload {
  suspend_host_national_id: boolean;
  suspend_beneficiary_national_ids: boolean;
  suspend_host_phone: boolean;
  reason: string;
}

export interface SuspensionApplied {
  ceremony_id: number;
  created: IdentitySuspensionItem[];
  /** `"<origin>:already_suspended"` / `"<origin>:no_value"` — why a tick did nothing. */
  skipped: string[];
  host_account_suspended: boolean;
  reports_resolved: number;
}

/** A real ceremony the Content Studio can frame while editing public copy. */
export interface CeremonyPreviewSample {
  short_code: string;
  display_name: string;
  ceremony_type_code: string;
  ceremony_type_name_fa: string;
  status: string;
  event_date: string;
}

export interface CeremonyPreviewSampleList {
  items: CeremonyPreviewSample[];
}

export interface CeremonyGiftAdminItem {
  id: number;
  honoree_name: string;
  payer_phone: string;
  amount: number;
  commission_amount: number;
  total_paid: number;
  status: string;
  is_proxy_gift: boolean;
  paid_at: string | null;
  created_at: string;
}

export interface AdminCeremonyDetail {
  id: number;
  display_name: string;
  slug: string | null;
  short_code: string | null;
  ceremony_type_name_fa: string;
  event_date: string;
  location_display: string | null;
  host_name: string | null;
  host_phone: string;
  status: string;
  beneficiary_primary_name: string | null;
  beneficiary_secondary_name: string | null;
  paid_gift_count: number;
  total_paid_gift_amount: number;
  open_report_count: number;
  report_count: number;
  active_suspension_count: number;
  created_at: string;
  published_at: string | null;
  gifts: CeremonyGiftAdminItem[];
}

// ─────────────── Finance Reconciliation ───────────────

export interface ReconciliationDiscrepancyItem {
  gift_id: number;
  gift_amount_rial: number;
  gift_status: string;
  txn_id: number | null;
  txn_amount: number | null;
  txn_status: string | null;
  discrepancy_type: "missing_txn" | "amount_mismatch" | "unmatched_txn";
}

export interface ReconciliationOut {
  from_date: string;
  to_date: string;
  paid_gifts_count: number;
  paid_gifts_db_total: number;
  verified_gift_txns_count: number;
  verified_gift_txns_total: number;
  gift_discrepancy: number;
  setup_fee_db_count: number;
  setup_fee_db_total: number;
  setup_fee_txns_count: number;
  setup_fee_txns_total: number;
  setup_fee_discrepancy: number;
  suspicious_items: ReconciliationDiscrepancyItem[];
}

// One `{token}` a contract body may reference. Served by
// GET /api/admin/agreement/placeholders straight from the same catalogue the
// renderer substitutes from, so the reference table can never advertise a token
// that does not resolve.
export interface ContractPlaceholder {
  name: string;
  group: string;
  group_label: string;
  label: string;
  source: string;
  sample: string;
  required: boolean;
}

/** One payment behind a revenue tile — served by /api/admin/finance/revenue-breakdown. */
export interface RevenueBreakdownItem {
  /** PaymentTransaction.id for the host-paid fees, Gift.id for commissions. */
  id: number;
  ceremony_id: number | null;
  ceremony_title: string | null;
  ceremony_short_code: string | null;
  host_name: string | null;
  /** The host for a fee, the paying guest for a gift commission. */
  payer_name: string | null;
  amount: number;
  /** The timestamp the period filter counted this row on. */
  occurred_at: string;
}

export interface RevenueBreakdown {
  kind: string;
  from_date: string;
  to_date: string;
  items: RevenueBreakdownItem[];
  total: number;
  /** Sum over the whole period — the figure shown on the tile. */
  total_amount: number;
  page: number;
  page_size: number;
}

/** One ceremony's contribution to Aeino's revenue over the selected period. */
export interface CeremonyRevenueItem {
  ceremony_id: number;
  ceremony_title: string | null;
  ceremony_short_code: string | null;
  ceremony_type_name_fa: string | null;
  host_name: string | null;
  host_phone: string | null;
  event_date: string | null;
  status: string;

  paid_gift_count: number;
  gift_amount_total: number;
  /** Mean paid gift in the period, floor-divided. 0 when no gift was paid. */
  avg_gift_amount: number;

  setup_fee_amount: number;
  gift_commission_amount: number;
  /** Verified invitation-order payments in the period — a ceremony may buy several. */
  invitation_fee_amount: number;
  /** How many of those orders, the count behind `invitation_fee_amount`. */
  invitation_order_count: number;
  total_revenue: number;
  /** Commission ÷ gift volume, in percent. Null when no gift was paid. */
  effective_commission_rate: number | null;
  /** Share of the period's whole revenue, in percent. */
  revenue_share_pct: number;

  /** Booked and then reversed — excluded from `gift_commission_amount`. */
  refunded_gift_count: number;
  refunded_commission_amount: number;

  last_revenue_at: string | null;
}

export interface CeremonyRevenue {
  from_date: string;
  to_date: string;
  items: CeremonyRevenueItem[];
  /** Ceremonies with revenue in the period, before truncation. */
  total: number;
  /** Period grand totals — the same figures the tiles show. */
  setup_fee_total: number;
  gift_commission_total: number;
  invitation_fee_total: number;
  total_revenue: number;
  /** Revenue no ceremony row accounts for. Normally 0. */
  unattributed_revenue: number;
  /** True when the row cap trimmed the tail (highest revenue kept). */
  truncated: boolean;
}
