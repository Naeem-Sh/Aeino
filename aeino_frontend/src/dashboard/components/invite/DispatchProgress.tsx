import { useTranslation } from 'react-i18next'

import type { Order, OrderListOut } from '@shared/types/invitation'
import { formatJalaliDateTime } from '@shared/utils/format'
import DispatchStatusGrid from '@dashboard/components/invite/DispatchStatusGrid'
import { hasDispatchActivity } from '@dashboard/components/invite/dispatchStatus'

const STATUS_TONE: Record<Order['status'], string> = {
  pending_payment: 'bg-amber-50 text-amber-700',
  paid: 'bg-sky-50 text-sky-700',
  sending: 'bg-sky-50 text-sky-700',
  completed: 'bg-emerald-50 text-emerald-700',
  expired: 'bg-gray-100 text-gray-500',
}

interface Props {
  data: OrderListOut
}

/**
 * What became of the invitations — the summary above the guest list.
 *
 * The same block serves the send page and the guest-list page, because a host
 * asks the same question on both and a second card phrased differently is how
 * two screens start disagreeing about one number.
 *
 * It is a summary on purpose: the tally and the state of the latest order.
 * Per-order receipts stay in `OrderHistory` on the send page, and which
 * individual guest got their message is the tick beside their row.
 */
export default function DispatchProgress({ data }: Props) {
  const { t } = useTranslation()

  if (!hasDispatchActivity(data.status_counts)) return null

  // Orders come back newest-first, so the head is the one whose state the host
  // is actually asking about.
  //
  // No spinner on the badge, deliberately. `paid` and `sending` can both sit
  // still for minutes — the dispatcher is a scheduled job, not a live stream —
  // and a spinner that never resolves reads as a hung page rather than as work
  // in progress. The label already names the state, and the tally underneath
  // moves when there is actually movement to report.
  const latest = data.orders[0]

  return (
    <section className="bg-white rounded-2xl border border-gray-100 p-4 space-y-3">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="text-sm font-bold text-gray-900">{t('invite.send.progress_title')}</p>
          {latest && (
            <p className="mt-0.5 text-xs text-gray-400">
              {t('invite.send.progress_last_order', {
                date: formatJalaliDateTime(latest.paid_at ?? latest.created_at),
              })}
            </p>
          )}
        </div>
        {latest && (
          <span
            className={`shrink-0 rounded-lg px-2 py-1 text-[11px] font-bold ${
              STATUS_TONE[latest.status]
            }`}
          >
            {t(`invite.send.order_status.${latest.status}`)}
          </span>
        )}
      </div>

      <DispatchStatusGrid counts={data.status_counts} />

      {/* Said once, where the number it qualifies is: a host reading "sent" as
          "delivered" concludes a guest ignored them, when the message may never
          have reached the handset. Aeino is not told either way — the operator
          returns an acceptance, not a delivery receipt. */}
      {(data.status_counts.sent ?? 0) > 0 && (
        <p className="text-[11px] text-gray-400 leading-relaxed">
          {t('invite.send.sent_meaning')}
        </p>
      )}
    </section>
  )
}
