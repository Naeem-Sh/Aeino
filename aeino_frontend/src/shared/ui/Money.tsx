import { useTranslation } from 'react-i18next'

import { formatToman, formatTomanInWords } from '@shared/utils/format'

interface Props {
  /** Amount in Rials — the unit every API/DB money value is stored in. */
  rials: number
  className?: string
  /**
   * Render the currency unit («تومان») right after the figure.
   *
   * Use it wherever the amount stands on its own — a table cell, a stat tile —
   * so the unit travels with the number instead of living in a column header
   * the reader has to scroll back to.
   */
  withUnit?: boolean
}

/**
 * A money figure the user can verify at a glance.
 *
 * Renders the Toman value (the unit Iranians actually quote prices in) and
 * carries the same amount spelled out in words as its hover title — the cheque
 * convention, and the only practical way to tell ۵٬۰۰۰٬۰۰۰ from ۵۰٬۰۰۰٬۰۰۰
 * without counting digits. `title` rather than a styled tooltip: it costs no
 * bundle, works on every focusable and non-focusable element alike, and is
 * read out by screen readers.
 *
 * Renders a bare `<span>` with no styling of its own, so it can be dropped
 * inside an existing styled element without changing the layout — every colour,
 * size and `tabular-nums` on the parent still applies.
 */
export default function Money({ rials, className, withUnit = false }: Props) {
  const { t } = useTranslation()
  const words = formatTomanInWords(rials)
  return (
    <span className={className} title={words || undefined}>
      {formatToman(rials)}
      {withUnit && (
        // A plain space rather than a margin utility: the unit has to sit after
        // the figure in reading order, and a text node gets that right in both
        // RTL and LTR without a direction-aware class.
        <>
          {' '}
          <span className="text-[0.85em] font-normal opacity-70">
            {t('currency.toman_unit')}
          </span>
        </>
      )}
    </span>
  )
}
