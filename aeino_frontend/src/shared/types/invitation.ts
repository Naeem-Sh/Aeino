/** API types for the invitation guest list (`/api/invitations/recipients`). */

/** How the host entered a recipient — matches the backend's `source` column. */
export type RecipientSource = 'manual' | 'excel' | 'contacts'

/**
 * Dispatch lifecycle of one guest.
 *
 * `skipped` is not a failure: no attempt was made, the order simply ran out of
 * credit before this row's turn. Keeping the two apart is what lets a host tell
 * "the operator rejected this number" from "I under-bought" (ADR 0035 §7).
 */
export type RecipientStatus = 'pending' | 'queued' | 'sent' | 'failed' | 'skipped'

/** Why the server refused one row of a bulk add. */
export type RejectReason =
  | 'invalid_phone'
  | 'invalid_name'
  | 'duplicate_in_batch'
  | 'already_added'
  | 'limit_reached'

export interface Recipient {
  id: number
  full_name: string
  /** E.164 — the backend normalizes before storing. */
  phone: string
  source: RecipientSource
  status: RecipientStatus
  /**
   * This guest turned out to hold an Aeino account, so the invitation also
   * landed in their in-app inbox (ADR 0038). Null for the common case — the
   * SMS was their only copy.
   */
  in_app_delivered_at: string | null
  /**
   * They opened it. The only genuine read receipt the invitation feature has:
   * `status: 'sent'` means the SMS operator accepted the submission and says
   * nothing about the handset.
   */
  in_app_read_at: string | null
  created_at: string
}

export interface RejectedRecipient {
  /** Spreadsheet row number, when the batch came from a file. */
  row: number | null
  full_name: string
  phone: string
  reason: RejectReason
}

export interface RecipientListOut {
  ceremony_id: number
  ceremony_title: string
  recipients: Recipient[]
  total: number
  /** Both caps are admin-configurable — never hardcode either in the UI. */
  max_recipients: number
  remaining: number
  import_max_rows: number
}

export interface RecipientBulkIn {
  source: RecipientSource
  recipients: { full_name: string; phone: string; row?: number }[]
}

export interface RecipientBulkOut {
  added: Recipient[]
  added_count: number
  rejected: RejectedRecipient[]
  total: number
  remaining: number
}

export interface RecipientDeleteOut {
  deleted: number
  total: number
  remaining: number
}

/**
 * A row the host is still editing — from a spreadsheet, the contact picker, or
 * the manual form — before it is sent to the server.
 *
 * `key` is a client-only identity so React can keep inputs stable while rows
 * are edited or removed; it never travels to the API.
 */
export interface DraftRecipient {
  key: string
  full_name: string
  phone: string
  /** 1-based source row, for spreadsheet imports. */
  row?: number
}

// ─── dispatch: orders (ADR 0035; flat per-recipient pricing 1405/05/24) ─────
//
// The host no longer buys anything to send: the price is a flat, admin-set
// amount per recipient (`per_recipient_fee_rial`) times the number of pending
// guests. So the preview already carries the exact total the order will charge,
// and the only input the order takes is the host's approval of the message.

/** Where a send order is in its life. */
export type OrderStatus = 'pending_payment' | 'paid' | 'sending' | 'completed' | 'expired'

export interface OrderPreviewOut {
  ceremony_id: number
  ceremony_title: string
  /** Rendered with the longest name on this ceremony's own list. */
  message_preview: string
  sample_guest_name: string
  body_length: number
  max_body_length: number
  body_over_limit: boolean
  pending_count: number
  total_recipients: number
  /** The flat charge per guest, set by the operator. */
  per_recipient_fee_rial: number
  /**
   * per_recipient_fee_rial × pending_count — computed by the server (an admin
   * formula can override it), so the client renders it and never derives it.
   */
  total_fee_rial: number
}

export interface OrderCreateIn {
  accept_message: boolean
}

export interface OrderCreateOut {
  order_id: number
  total_fee_rial: number
  recipient_count: number
  /** null when the order cost nothing — there is no gateway to visit. */
  payment_url: string | null
  payment_transaction_id: number | null
  status: OrderStatus
}

export interface Order {
  id: number
  status: OrderStatus
  rendered_body: string
  recipient_count_at_purchase: number
  /** The flat rate this order was charged at (total ÷ recipients). */
  per_recipient_fee_rial: number
  total_fee_rial: number
  created_at: string
  paid_at: string | null
  dispatch_finished_at: string | null
}

export interface OrderListOut {
  ceremony_id: number
  orders: Order[]
  /** {status: count} over the ceremony's whole guest list. */
  status_counts: Partial<Record<RecipientStatus, number>>
}
