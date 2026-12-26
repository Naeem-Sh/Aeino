import type { ReactNode } from 'react'
import { useTranslation } from 'react-i18next'

import type { GiftListItem, GiftStatus } from '@shared/types/gift'
import {
  formatJalaliDate,
  formatJalaliDateShort,
  formatNumber,
} from '@shared/utils/format'
import Money from '@shared/ui/Money'

/**
 * Text colour per status, for the sub-line under a name. `paid` has no entry
 * because a paid gift prints no sub-line at all — see the note in the component.
 */
const STATUS_STYLES: Record<Exclude<GiftStatus, 'paid'>, string> = {
  pending: 'text-amber-700',
  failed: 'text-red-600',
  refunded: 'text-blue-600',
}

interface Props {
  /** Rows to render, already filtered/sliced by the caller. */
  items: GiftListItem[]
  /**
   * Optional footer rendered inside the same card, below the table and
   * separated by a divider — e.g. a "view all" link. Mirrors how the
   * settlement balance card places its "برداشت از کیف پول" action inside
   * its own box rather than as a separate box underneath.
   */
  footer?: ReactNode
}

/**
 * The gifts a host received, as a table — same shell, type scale and column
 * rhythm as «پرداخت‌های من» (`MyGiftsPage`), so a host reading either list
 * reads one layout. The three columns the two tables share are declared at the
 * same widths; the width this one saves by not carrying a ceremony column goes
 * to the name.
 *
 * Shared by the ceremony detail page (first few rows) and the full gift list
 * page. They render the same entity, so they render from the same component:
 * that is the only way the two stay identical after the next change.
 *
 * `ceremony` is not a column here — every row belongs to the ceremony the host
 * is already looking at.
 *
 * Neither is `وضعیت`, any more: the gift list page filters by status from a
 * chip row above the table, so a column repeating it on every row bought
 * nothing and cost ~۷۲px of a phone's width. What a column WAS carrying, and a
 * filter chip is not, is the detail page — it renders the first three gifts
 * unfiltered with no chips in sight. So a non-paid gift prints its status as a
 * sub-line under the name instead. A paid one prints nothing: it is the
 * overwhelming majority and the amount already says the payment went through.
 *
 * Row numbers count the *rendered* rows, so a filtered or truncated view is
 * numbered 1..n rather than carrying gaps from the unfiltered set.
 */
export default function GiftTable({ items, footer }: Props) {
  const { t } = useTranslation()

  return (
    <div className="bg-white rounded-2xl border border-gray-100 shadow-sm">
      <div className="overflow-x-auto">
        <table className="w-full table-fixed text-right border-collapse">
          {/* Column widths are declared, not inferred — see the same colgroup in
              MyGiftsPage for why: auto layout let the Persian columns grow past a
              phone's width and pushed the date off-screen. */}
          <colgroup>
            <col className="w-8" />
            <col />
            <col className="w-[7.5rem]" />
            <col className="w-[4.25rem]" />
          </colgroup>
          <thead>
            <tr className="bg-gray-50 text-[11px] font-semibold text-gray-500">
              <th scope="col" className="px-1.5 py-2.5">
                {t('gift.col_row')}
              </th>
              <th scope="col" className="px-1.5 py-2.5">
                {t('gift.col_honoree')}
              </th>
              <th scope="col" className="px-1.5 py-2.5">
                {t('gift.col_amount')}
              </th>
              <th scope="col" className="px-1.5 py-2.5">
                {t('gift.col_date')}
              </th>
            </tr>
          </thead>
          <tbody>
            {items.map((item, index) => (
              <tr key={item.id} className="border-t border-gray-100 hover:bg-amber-50/40">
                <td className="px-1.5 py-3 text-[11px] text-gray-400 tabular-nums">
                  {formatNumber(index + 1)}
                </td>

                {/* Only the honoree — the person the gift is credited to. The payer
                    is an implementation detail of proxy gifts and is not shown. */}
                <td className="px-1.5 py-3">
                  <span className="block truncate text-xs font-bold text-gray-900">
                    {item.honoree_name}
                  </span>
                  {item.status !== 'paid' && (
                    <span
                      className={`mt-0.5 block truncate text-[11px] font-medium ${STATUS_STYLES[item.status]}`}
                    >
                      {t(`gift.status_${item.status}`)}
                    </span>
                  )}
                </td>

                {/* `withUnit` stays — the unit belongs next to the figure, not in
                    a column heading. The colgroup budgets for it, and the cell may
                    wrap rather than clip an amount above the configured ceiling;
                    see the longer note in MyGiftsPage. */}
                <td className="px-1.5 py-3">
                  <Money
                    rials={item.amount}
                    withUnit
                    className="text-xs font-bold text-gray-900 tabular-nums"
                  />
                </td>

                <td
                  className="px-1.5 py-3 whitespace-nowrap text-[11px] text-gray-400 tabular-nums"
                  title={formatJalaliDate(item.paid_at ?? item.created_at)}
                >
                  {formatJalaliDateShort(item.paid_at ?? item.created_at)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {footer && <div className="px-4 py-3 border-t border-gray-100">{footer}</div>}
    </div>
  )
}
