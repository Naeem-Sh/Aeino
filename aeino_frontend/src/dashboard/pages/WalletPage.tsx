import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Wallet,
  TrendingDown,
  TrendingUp,
  Loader2,
  ReceiptText,
  CreditCard,
  X,
  CheckCircle,
  ArrowDownToLine,
} from 'lucide-react'
import { toast } from 'sonner'

import { dashboardApi, publicApi } from '@api/client'
import { mapBackendError } from '@api/errors'
import { formatJalaliDate } from '@shared/utils/format'
import AccountMenu from '@shared/components/AccountMenu'
import type {
  WalletBalance,
  WalletTransactionItem,
  WalletTransactions,
  WalletWithdrawOut,
} from '@shared/types/wallet'
import type { BankCardListOut, BankCardResponse } from '@shared/types/ceremony'
import Money from '@shared/ui/Money'
import EmptyState from '@shared/ui/EmptyState'

const PAGE_SIZE = 20


// ─── balance card ─────────────────────────────────────────────────────────────

function BalanceCard({
  balance,
  onWithdraw,
}: {
  balance: WalletBalance
  onWithdraw: () => void
}) {
  const { t } = useTranslation()
  return (
    <div className="bg-primary rounded-2xl p-5 text-primary-fg shadow-md">
      <div className="flex items-center gap-2 mb-4">
        <Wallet size={18} className="opacity-80" />
        <span className="text-sm font-semibold opacity-90">{t('wallet.title')}</span>
      </div>

      <div className="mb-5">
        <p className="text-xs opacity-70 mb-1">{t('wallet.balance_label')}</p>
        {/* `dir="ltr"` sits on the figure alone, never on the row: it keeps the
            digits (and any sign) in Latin order while the row stays RTL, so the
            unit reads after the number — «۱۲۳٬۴۵۶ تومان» — instead of landing
            to the right of it. */}
        <div className="flex items-baseline gap-2">
          <span className="text-3xl font-black tabular-nums" dir="ltr">
            <Money rials={balance.balance_rial} />
          </span>
          <span className="text-sm opacity-80">{t('wallet.toman_unit')}</span>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3 border-t border-white/20 pt-4 mb-4">
        <div>
          <div className="flex items-center gap-1 mb-1 opacity-70">
            <TrendingUp size={13} />
            <span className="text-xs">{t('wallet.received_label')}</span>
          </div>
          <div className="flex items-baseline gap-1">
            <span className="font-bold tabular-nums text-sm" dir="ltr">
              <Money rials={balance.total_received_rial} />
            </span>
            <span className="text-xs opacity-70">{t('wallet.toman_unit')}</span>
          </div>
        </div>

        <div>
          <div className="flex items-center gap-1 mb-1 opacity-70">
            <TrendingDown size={13} />
            <span className="text-xs">{t('wallet.withdrawn_label')}</span>
          </div>
          <div className="flex items-baseline gap-1">
            <span className="font-bold tabular-nums text-sm" dir="ltr">
              <Money rials={balance.total_withdrawn_rial} />
            </span>
            <span className="text-xs opacity-70">{t('wallet.toman_unit')}</span>
          </div>
        </div>
      </div>

      {balance.pending_withdrawal_rial > 0 && (
        <div className="flex items-center justify-between bg-white/10 rounded-xl px-3 py-2 mb-3">
          <span className="flex items-center gap-1.5 text-xs opacity-80">
            <Loader2 size={13} className="animate-spin" />
            {t('wallet.pending_label')}
          </span>
          <div className="flex items-baseline gap-1">
            <span className="font-bold tabular-nums text-sm" dir="ltr">
              <Money rials={balance.pending_withdrawal_rial} />
            </span>
            <span className="text-xs opacity-70">{t('wallet.toman_unit')}</span>
          </div>
        </div>
      )}

      {balance.balance_rial > 0 && (
        <button
          onClick={onWithdraw}
          className="w-full flex items-center justify-center gap-2 bg-white/20 hover:bg-white/30 active:scale-[0.98] transition-all text-white font-bold text-sm rounded-xl py-3"
        >
          <ArrowDownToLine size={16} />
          {t('wallet.withdraw_btn')}
        </button>
      )}
    </div>
  )
}

// ─── settlement status chip ───────────────────────────────────────────────────

const SETTLEMENT_STATUS_STYLES: Record<string, string> = {
  requested: 'bg-blue-50 text-blue-700',
  processing: 'bg-amber-50 text-amber-700',
  paid: 'bg-amber-50 text-primary',
  failed: 'bg-red-50 text-red-600',
}

// ─── transaction row ──────────────────────────────────────────────────────────

function TransactionRow({ item }: { item: WalletTransactionItem }) {
  const { t } = useTranslation()
  const navigate = useNavigate()

  const isCollection = item.type === 'collection'

  function handleClick() {
    if (isCollection && item.ceremony_id) {
      navigate(`/ceremonies/${item.ceremony_id}`)
    }
  }

  return (
    <div
      className={`bg-white rounded-2xl p-4 border border-gray-100 shadow-sm ${
        isCollection ? 'cursor-pointer active:scale-[0.99] transition-transform' : ''
      }`}
      onClick={isCollection ? handleClick : undefined}
      role={isCollection ? 'button' : undefined}
      tabIndex={isCollection ? 0 : undefined}
      onKeyDown={
        isCollection
          ? (e) => {
              if (e.key === 'Enter' || e.key === ' ') handleClick()
            }
          : undefined
      }
    >
      <div className="flex items-start justify-between gap-3">
        <span
          className={`flex-shrink-0 text-xs font-medium rounded-full px-2.5 py-0.5 ${
            isCollection
              ? 'bg-amber-50 text-primary'
              : (SETTLEMENT_STATUS_STYLES[item.settlement_status ?? ''] ??
                'bg-gray-50 text-gray-600')
          }`}
        >
          {isCollection ? t('wallet.type_collection') : t('wallet.type_withdrawal')}
        </span>

        {/* The sign is what forces `dir="ltr"` here — a leading «+/−» is a
            neutral character, so in an RTL run it would flip to the far side of
            the digits. Isolating the figure keeps «−۱۲۳٬۴۵۶» intact and leaves
            the unit outside the isolate, where RTL puts it after the number. */}
        <div className="flex items-baseline gap-1 flex-shrink-0">
          <span
            className={`font-black text-base tabular-nums ${
              isCollection ? 'text-primary' : 'text-gray-700'
            }`}
            dir="ltr"
          >
            {isCollection ? '+' : '−'}
            <Money rials={item.amount_rial} />
          </span>
          <span className="text-xs text-gray-400">{t('wallet.toman_unit')}</span>
        </div>
      </div>

      <p className="mt-2 text-sm text-gray-800 leading-snug">
        {isCollection && item.ceremony_title
          ? t('wallet.collection_desc', { title: item.ceremony_title })
          : t('wallet.withdrawal_desc')}
      </p>

      <div className="mt-1.5 flex items-center gap-2">
        <p className="text-xs text-gray-400">{formatJalaliDate(item.transaction_date)}</p>
        {!isCollection && item.settlement_status && (
          <span
            className={`text-[11px] font-medium rounded-full px-2 py-0.5 ${
              SETTLEMENT_STATUS_STYLES[item.settlement_status] ?? 'bg-gray-50 text-gray-600'
            }`}
          >
            {t(`wallet.settlement_status.${item.settlement_status}`, {
              defaultValue: item.settlement_status,
            })}
          </span>
        )}
      </div>

      {!isCollection && item.settlement_status === 'failed' && item.failure_reason && (
        <p className="mt-1.5 text-xs text-red-600 bg-red-50 rounded-lg px-2.5 py-1.5 leading-relaxed">
          {t('wallet.withdrawal_failure_reason', { reason: item.failure_reason })}
        </p>
      )}
    </div>
  )
}

// ─── withdrawal modal ─────────────────────────────────────────────────────────

function WithdrawSheet({
  balance,
  onClose,
  onSuccess,
}: {
  balance: WalletBalance
  onClose: () => void
  onSuccess: () => void
}) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [selectedCardId, setSelectedCardId] = useState<number | null>(null)

  const cardsQuery = useQuery<BankCardListOut>({
    queryKey: ['bank-cards', 'list'],
    queryFn: () => publicApi.get<BankCardListOut>('/bank-cards').then((r) => r.data),
    staleTime: 60_000,
  })
  // Show all cards; only admin/central-bank-approved ones (sheba_owner_verified_at)
  // are selectable for withdrawal. Pending cards are shown so the user knows why.
  const cards = cardsQuery.data?.cards ?? []
  const isApproved = (c: BankCardResponse): boolean => c.sheba_owner_verified_at != null
  const hasApprovedCard = cards.some(isApproved)
  const selectedCard = cards.find((c) => c.id === selectedCardId) ?? null
  const canConfirm = selectedCard != null && isApproved(selectedCard)

  const withdrawMutation = useMutation({
    mutationFn: (cardId: number) =>
      dashboardApi
        .post<WalletWithdrawOut>(`/wallet/withdraw?bank_card_id=${cardId}`)
        .then((r) => r.data),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['wallet'] })
      toast.success(t('wallet.withdraw_success'))
      onSuccess()
    },
    onError: (err) => {
      toast.error(mapBackendError(err, t))
    },
  })

  function handleConfirm() {
    if (!selectedCardId) return
    withdrawMutation.mutate(selectedCardId)
  }

  // Same lock/Escape behaviour as the همیاری payment modal (DashboardPage) —
  // this is meant to read as its centered-modal sibling, not a one-off.
  useEffect(() => {
    document.body.style.overflow = 'hidden'
    function onKey(e: KeyboardEvent): void {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => {
      document.body.style.overflow = ''
      window.removeEventListener('keydown', onKey)
    }
  }, [onClose])

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/40"
      onClick={onClose}
    >
      {/* Cap-then-pad, same order the ceremony-code modal uses (see
          DashboardPage's PayGiftModal): the wrapper caps at max-w-lg first,
          padding goes inside it — so this dialog's width is pixel-identical
          to every `max-w-lg` page column at any viewport, not just on
          phones. Padding the overlay instead (capping the padded box after)
          is what made that other modal up to 32px wider than the rest of
          the app past a ~512px viewport; it's not repeated here. */}
      <div className="w-full max-w-lg px-5">
        <div
          className="bg-white rounded-3xl shadow-2xl max-h-[85vh] overflow-y-auto"
          dir="rtl"
          role="dialog"
          aria-modal="true"
          aria-label={t('wallet.withdraw_sheet_title')}
          onClick={(e) => e.stopPropagation()}
        >
          <div className="px-5 pb-8 pt-6 space-y-5">
            {/* header */}
            <div className="flex items-center justify-between">
              <h2 className="text-base font-bold text-gray-900">
                {t('wallet.withdraw_sheet_title')}
              </h2>
              <button
                onClick={onClose}
                className="w-8 h-8 flex items-center justify-center rounded-full hover:bg-gray-100"
                aria-label={t('buttons.close')}
              >
                <X size={16} className="text-gray-500" />
              </button>
            </div>

            {/* amount */}
            <div className="bg-amber-50 rounded-2xl px-4 py-3">
              <p className="text-xs text-primary mb-0.5">{t('wallet.withdraw_amount_label')}</p>
              <div className="flex items-baseline gap-1.5">
                <span className="text-xl font-black text-ink tabular-nums" dir="ltr">
                  <Money rials={balance.balance_rial} />
                </span>
                <span className="text-sm text-primary">{t('wallet.toman_unit')}</span>
              </div>
            </div>

            {/* card picker */}
            <div>
              <p className="text-xs font-semibold text-gray-700 mb-2">
                {t('wallet.withdraw_card_label')}
              </p>

              {cardsQuery.isLoading ? (
                <div className="flex justify-center py-4">
                  <Loader2 size={20} className="animate-spin text-gray-300" />
                </div>
              ) : cards.length === 0 ? (
                <EmptyState
                  Icon={CreditCard}
                  title={t('wallet.withdraw_no_cards')}
                  description={t('wallet.withdraw_no_cards_desc')}
                  action={{ label: t('profile.bank_cards_add'), onClick: () => navigate('/profile') }}
                />
              ) : (
                <div className="space-y-2">
                  {cards.map((card: BankCardResponse) => {
                    const approved = isApproved(card)
                    const selected = selectedCardId === card.id
                    return (
                      <button
                        key={card.id}
                        onClick={() => approved && setSelectedCardId(card.id)}
                        disabled={!approved}
                        className={`w-full flex items-start gap-3 p-3 rounded-xl border-2 text-right transition-colors ${
                          !approved
                            ? 'border-gray-100 bg-gray-50 opacity-70 cursor-not-allowed'
                            : selected
                              ? 'border-primary bg-amber-50'
                              : 'border-gray-100 bg-gray-50 hover:border-gray-200'
                        }`}
                      >
                        <div className="flex-1 min-w-0 space-y-0.5">
                          <div className="flex items-center gap-2 flex-wrap">
                            <span className="text-xs font-mono text-gray-800" dir="ltr">
                              ****{card.card_last_4}
                            </span>
                            {card.is_default && (
                              <span className="text-[10px] bg-amber-100 text-primary font-semibold px-1.5 py-0.5 rounded-full">
                                {t('profile.bank_cards_default_badge')}
                              </span>
                            )}
                            {approved ? (
                              <span className="text-[10px] text-primary flex items-center gap-0.5">
                                <CheckCircle size={10} />
                                {t('wallet.card_approved')}
                              </span>
                            ) : (
                              <span className="text-[10px] bg-amber-100 text-amber-700 font-semibold px-1.5 py-0.5 rounded-full">
                                {t('wallet.card_pending')}
                              </span>
                            )}
                          </div>
                          <p className="text-[11px] text-gray-500 font-mono" dir="ltr">
                            {card.sheba_masked}
                          </p>
                        </div>
                        {approved && (
                          <div
                            className={`w-5 h-5 rounded-full border-2 flex-shrink-0 mt-0.5 flex items-center justify-center ${
                              selected ? 'border-primary bg-primary' : 'border-gray-300'
                            }`}
                          >
                            {selected && <div className="w-2 h-2 bg-white rounded-full" />}
                          </div>
                        )}
                      </button>
                    )
                  })}

                  {!hasApprovedCard && (
                    <p className="text-[11px] text-amber-700 bg-amber-50 rounded-xl px-3 py-2 leading-relaxed">
                      {t('wallet.withdraw_pending_hint')}
                    </p>
                  )}
                </div>
              )}
            </div>

            {/* confirm button */}
            <button
              onClick={handleConfirm}
              disabled={!canConfirm || withdrawMutation.isPending}
              className="w-full flex items-center justify-center gap-2 bg-primary text-primary-fg font-bold text-sm rounded-2xl py-4 disabled:opacity-50 active:scale-[0.98] transition-transform"
            >
              {withdrawMutation.isPending ? (
                <Loader2 size={18} className="animate-spin" />
              ) : (
                <>
                  <ArrowDownToLine size={16} />
                  {t('wallet.withdraw_confirm_btn')}
                </>
              )}
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}

// ─── main page ────────────────────────────────────────────────────────────────

export default function WalletPage() {
  const { t } = useTranslation()
  const [page, setPage] = useState(1)
  const [showWithdraw, setShowWithdraw] = useState(false)

  const { data: balance, isLoading: balanceLoading } = useQuery<WalletBalance>({
    queryKey: ['wallet', 'balance'],
    queryFn: () => dashboardApi.get<WalletBalance>('/wallet/balance').then((r) => r.data),
    staleTime: 0,
    refetchOnMount: 'always',
  })

  const { data: txns, isLoading: txnsLoading } = useQuery<WalletTransactions>({
    queryKey: ['wallet', 'transactions', page],
    queryFn: () =>
      dashboardApi
        .get<WalletTransactions>('/wallet/transactions', {
          params: { page, page_size: PAGE_SIZE },
        })
        .then((r) => r.data),
    staleTime: 0,
    refetchOnMount: 'always',
  })

  const totalPages = txns ? Math.ceil(txns.total / PAGE_SIZE) : 1

  return (
    <div className="min-h-dvh pb-24 bg-paper" dir="rtl">
      {/* header */}
      <header className="sticky top-0 z-10 bg-white border-b border-gray-100 px-4 py-3 grid grid-cols-3 items-center">
        <AccountMenu />
        <h1 className="text-sm font-bold text-gray-900 text-center truncate">{t('wallet.title')}</h1>
        <div />
      </header>

      <main className="max-w-lg mx-auto px-4 py-5 space-y-4">
        {/* balance card */}
        {balanceLoading ? (
          <div className="bg-primary rounded-2xl p-6 flex justify-center">
            <Loader2 size={24} className="text-white animate-spin" />
          </div>
        ) : balance ? (
          <BalanceCard balance={balance} onWithdraw={() => setShowWithdraw(true)} />
        ) : null}

        {/* transactions section */}
        <div>
          <h2 className="text-xs font-bold text-gray-500 uppercase tracking-wide mb-3">
            {t('wallet.transactions_title')}
          </h2>

          {txnsLoading ? (
            <div className="flex justify-center py-10">
              <Loader2 size={28} className="text-primary animate-spin" />
            </div>
          ) : !txns || txns.total === 0 ? (
            <div className="bg-white rounded-2xl border border-gray-100">
              <EmptyState
                Icon={ReceiptText}
                title={t('wallet.empty')}
                description={t('wallet.empty_desc')}
              />
            </div>
          ) : (
            <div className="space-y-3">
              {txns.items.map((item, idx) => (
                <TransactionRow
                  key={`${item.type}-${item.ceremony_id ?? item.settlement_id}-${idx}`}
                  item={item}
                />
              ))}
            </div>
          )}
        </div>

        {/* pagination */}
        {txns && txns.total > PAGE_SIZE && (
          <div className="flex items-center justify-center gap-3 pt-2">
            <button
              disabled={page >= totalPages}
              onClick={() => setPage((p) => p + 1)}
              className="text-sm text-primary font-semibold disabled:opacity-30"
            >
              {t('wallet.page_older')}
            </button>
            <span className="text-xs text-gray-400">
              {t('wallet.page_info', { page, total: totalPages })}
            </span>
            <button
              disabled={page <= 1}
              onClick={() => setPage((p) => p - 1)}
              className="text-sm text-primary font-semibold disabled:opacity-30"
            >
              {t('wallet.page_newer')}
            </button>
          </div>
        )}
      </main>

      {/* withdrawal sheet */}
      {showWithdraw && balance && (
        <WithdrawSheet
          balance={balance}
          onClose={() => setShowWithdraw(false)}
          onSuccess={() => setShowWithdraw(false)}
        />
      )}
    </div>
  )
}
