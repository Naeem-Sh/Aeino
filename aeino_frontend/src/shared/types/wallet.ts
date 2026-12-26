export interface WalletBalance {
  balance_rial: number
  total_received_rial: number
  total_withdrawn_rial: number
  pending_withdrawal_rial: number
}

export type WalletTransactionType = 'collection' | 'withdrawal'

export interface WalletTransactionItem {
  type: WalletTransactionType

  // collection-specific
  ceremony_id: number | null
  ceremony_title: string | null
  ceremony_slug: string | null

  // withdrawal-specific
  settlement_id: number | null
  settlement_status: string | null
  /** admin-entered reason — only set on failed withdrawals */
  failure_reason?: string | null

  // common
  amount_rial: number
  transaction_date: string | null
}

export interface WalletTransactions {
  items: WalletTransactionItem[]
  total: number
  page: number
  page_size: number
}

export interface WalletWithdrawOut {
  settlement_id: number
  amount_rial: number
  bank_card_last_4: string
  sheba_masked: string
  status: string
}
