export type SettlementStatus = 'requested' | 'processing' | 'paid' | 'failed'

export interface SettlementBalance {
  ceremony_id: number
  total_paid_amount: number
  already_settled_amount: number
  available_amount: number
  pending_settlement_id: number | null
}

export interface SettlementListItem {
  id: number
  ceremony_id: number
  status: SettlementStatus
  amount: number
  iban_snapshot: string
  bank_account_name_snapshot: string | null
  created_at: string
  paid_at: string | null
  failed_at: string | null
  failure_reason: string | null
}
