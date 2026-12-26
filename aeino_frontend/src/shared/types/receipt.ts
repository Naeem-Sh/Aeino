export interface GiftReceiptData {
  gift_id: number
  ceremony_title: string
  ceremony_type_code: string
  event_date: string         // ISO date string "YYYY-MM-DD"
  host_name: string
  payer_name: string
  honoree_name: string
  is_proxy_gift: boolean
  amount: number             // Rials
  total_paid: number         // Rials
  paid_at: string            // ISO datetime string
}
