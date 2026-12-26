/**
 * API types for the message inbox — «دعوت‌نامه‌ها و پیام‌ها» (ADR 0038).
 *
 * The inbox is a second *delivery* of a message, never a second authoring of
 * one: every `body` here was written by an admin through the message-template
 * panel and is the same text the SMS carried.
 */

/**
 * How the message reached the user.
 *
 * `in_app` rows were delivered inside Aeino and are the only ones that can be
 * unread — an `sms` row already reached the handset, so it is listed as history
 * and never counted in the badge.
 */
export type MessageChannel = 'sms' | 'in_app'

export interface InboxMessage {
  id: number
  /** e.g. `invitation.guest`, `gift_paid.payer`. Unmapped codes fall back to a
   *  generic heading rather than rendering raw. */
  trigger_code: string
  channel: MessageChannel
  body: string
  read_at: string | null
  created_at: string

  /** Present only when the message is about a ceremony. */
  ceremony_id: number | null
  ceremony_title: string | null
  /** The only one of the two that can address the public ceremony page. */
  ceremony_short_code: string | null
  gift_id: number | null
}

export interface InboxListOut {
  items: InboxMessage[]
  total: number
  unread: number
  page: number
  page_size: number
}

export interface InboxUnreadOut {
  unread: number
}

export interface InboxMarkReadOut {
  /** How many rows moved from unread to read. 0 is normal — re-opening an
   *  already-read message is idempotent, not an error. */
  marked: number
  unread: number
}
