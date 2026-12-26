import { useTranslation } from 'react-i18next'
import { Loader2 } from 'lucide-react'

import Money from '@shared/ui/Money'
import { formatNumber } from '@shared/utils/format'

interface Props {
  /** Guests this order will send to — the pending count. */
  recipientCount: number
  /** The flat, admin-set charge per guest. */
  perRecipientFeeRial: number
  /** recipientCount × perRecipientFeeRial — computed server-side. */
  totalFeeRial: number
  accepted: boolean
  submitting: boolean
  onSubmit: () => void
}

/**
 * The price, straight from the server.
 *
 * Not one figure here is computed in the browser. The fee can come from an
 * admin-published formula, so a second implementation in TypeScript could show
 * the host a total different from the one that reaches the gateway — the exact
 * class of bug that turns into a refund. The host chooses nothing: the whole
 * price is «this many guests × this flat rate».
 */
export default function OrderSummary({
  recipientCount,
  perRecipientFeeRial,
  totalFeeRial,
  accepted,
  submitting,
  onSubmit,
}: Props) {
  const { t } = useTranslation()

  return (
    <section className="bg-white rounded-2xl border border-gray-100 p-4">
      <p className="text-sm font-bold text-gray-900 mb-3">{t('invite.send.summary_title')}</p>

      <dl className="space-y-2">
        <div className="flex items-center justify-between gap-3 text-xs">
          <dt className="text-gray-500">{t('invite.send.row_recipients')}</dt>
          <dd className="text-gray-800 font-bold tabular-nums">{formatNumber(recipientCount)}</dd>
        </div>
        <div className="flex items-center justify-between gap-3 text-xs">
          <dt className="text-gray-500">{t('invite.send.row_per_recipient')}</dt>
          <dd className="text-gray-800 tabular-nums">
            <Money rials={perRecipientFeeRial} withUnit />
          </dd>
        </div>
      </dl>

      <div className="mt-4 pt-4 border-t border-gray-100">
        <div className="flex items-center justify-between gap-3">
          <span className="text-sm font-bold text-gray-900">{t('invite.send.row_total')}</span>
          <span className="text-sm font-black text-primary tabular-nums">
            <Money rials={totalFeeRial} withUnit />
          </span>
        </div>
      </div>

      <button
        type="button"
        onClick={onSubmit}
        disabled={!accepted || submitting || recipientCount === 0}
        className="mt-4 w-full flex items-center justify-center gap-2 bg-primary text-primary-fg font-bold text-sm rounded-xl py-3 active:scale-[0.98] transition-transform disabled:opacity-40"
      >
        {submitting && <Loader2 size={15} className="animate-spin" />}
        {t('invite.send.pay_and_send')}
      </button>
      {!accepted && (
        <p className="mt-2 text-center text-[11px] text-gray-400">
          {t('invite.send.accept_required')}
        </p>
      )}
    </section>
  )
}
