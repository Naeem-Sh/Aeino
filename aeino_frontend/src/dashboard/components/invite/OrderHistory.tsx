import { useTranslation } from 'react-i18next'
import { Receipt } from 'lucide-react'

import type { Order } from '@shared/types/invitation'
import Money from '@shared/ui/Money'
import { formatJalaliDateTime, formatNumber } from '@shared/utils/format'

interface Props {
  orders: Order[]
}

const STATUS_TONE: Record<Order['status'], string> = {
  pending_payment: 'bg-amber-50 text-amber-700',
  paid: 'bg-sky-50 text-sky-700',
  sending: 'bg-sky-50 text-sky-700',
  completed: 'bg-emerald-50 text-emerald-700',
  expired: 'bg-gray-100 text-gray-500',
}

/**
 * Past send orders — the host's receipt trail.
 *
 * Each row shows the total charged and the guest count it covered — the two
 * numbers a host looks for when reconciling a send against their bank statement.
 */
export default function OrderHistory({ orders }: Props) {
  const { t } = useTranslation()

  return (
    <section>
      <h2 className="flex items-center gap-1.5 text-sm font-bold text-gray-900 mb-3">
        <Receipt size={15} className="text-gray-400" />
        {t('invite.send.history_title')}
      </h2>
      <ul className="space-y-2">
        {orders.map((order) => (
          <li key={order.id} className="bg-white rounded-2xl border border-gray-100 p-4">
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0">
                <p className="text-xs text-gray-400">{formatJalaliDateTime(order.created_at)}</p>
                <p className="mt-1 text-sm font-bold text-gray-900 tabular-nums">
                  <Money rials={order.total_fee_rial} withUnit />
                </p>
              </div>
              <span
                className={`shrink-0 rounded-lg px-2 py-1 text-[11px] font-bold ${
                  STATUS_TONE[order.status]
                }`}
              >
                {t(`invite.send.order_status.${order.status}`)}
              </span>
            </div>
            <p className="mt-2 text-xs text-gray-500">
              {t('invite.send.history_recipients', {
                recipients: formatNumber(order.recipient_count_at_purchase),
              })}
            </p>
          </li>
        ))}
      </ul>
    </section>
  )
}
