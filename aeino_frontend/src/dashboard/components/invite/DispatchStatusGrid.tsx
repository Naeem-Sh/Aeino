import { useTranslation } from 'react-i18next'

import type { OrderListOut } from '@shared/types/invitation'
import { formatNumber } from '@shared/utils/format'
import { DISPATCH_STATUSES } from '@dashboard/components/invite/dispatchStatus'

interface Props {
  counts: OrderListOut['status_counts']
}

/** The dispatch tally, one tile per status that has anything in it. */
export default function DispatchStatusGrid({ counts }: Props) {
  const { t } = useTranslation()
  const visible = DISPATCH_STATUSES.filter((row) => (counts[row.key] ?? 0) > 0)

  if (visible.length === 0) return null

  return (
    <ul className="grid grid-cols-2 gap-2">
      {visible.map(({ key, icon: Icon, tone }) => (
        <li key={key} className="flex items-center gap-2 rounded-xl bg-gray-50 px-3 py-2.5">
          <Icon size={15} className={`shrink-0 ${tone}`} />
          <span className="text-xs text-gray-600 flex-1 min-w-0 truncate">
            {t(`invite.send.status.${key}`)}
          </span>
          <span className="text-sm font-bold text-gray-900 tabular-nums">
            {formatNumber(counts[key] ?? 0)}
          </span>
        </li>
      ))}
    </ul>
  )
}
