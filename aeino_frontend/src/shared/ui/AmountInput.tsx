import { useRef, type CSSProperties } from 'react'
import { useTranslation } from 'react-i18next'

import { formatNumber, formatTomanInWords, toLatinDigits } from '@shared/utils/format'

interface AmountInputProps {
  value: number | undefined
  onChange: (value: number | undefined) => void
  onBlur?: () => void
  placeholder?: string
  className?: string
  style?: CSSProperties
  /** Native browser tooltip on mouse hover — pass the amount spelled out in words. */
  title?: string
  autoFocus?: boolean
  'aria-label'?: string
}

/**
 * Free-entry amount field with live thousand-separator formatting.
 *
 * A native `type="number"` input cannot render grouped digits — browsers
 * strip anything that isn't `0-9.-`, so a separator can never appear while
 * typing. This renders `type="text"` instead and reformats via the shared
 * locale-aware `formatNumber` on every keystroke.
 *
 * Caret position is restored by digit-count-from-the-end (not raw string
 * index) so inserting/deleting a digit in the middle of the value doesn't
 * jump the cursor to the end — the separator count on either side of the
 * caret shifts as digits are grouped/regrouped, but the digit count doesn't.
 *
 * «ریال» sits against the field itself because that is what the number being
 * typed *is* — an amount box with no unit is the classic way to get a 10×
 * mistake. Under the box the same amount is spelled out in Toman words: Rial
 * is the storage unit and Toman is the unit Iranians actually think in, and
 * the cheque convention is what catches the extra zero. Words only — a second
 * row of digits restating the first is noise, and the mistake this line exists
 * to catch is invisible in digits and obvious in «پانصد هزار تومان».
 */
export default function AmountInput({
  value,
  onChange,
  onBlur,
  placeholder,
  className,
  style,
  title,
  autoFocus,
  ...rest
}: AmountInputProps) {
  const { t } = useTranslation()
  const ref = useRef<HTMLInputElement>(null)

  const displayValue = value !== undefined ? formatNumber(value) : ''

  const handleChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const raw = e.target.value
    const caret = e.target.selectionStart ?? raw.length
    const digitsAfterCaret = toLatinDigits(raw.slice(caret)).replace(/\D/g, '').length

    const digitsOnly = toLatinDigits(raw).replace(/\D/g, '')
    const numeric = digitsOnly === '' ? undefined : Number(digitsOnly)
    onChange(numeric)

    const formatted = numeric !== undefined ? formatNumber(numeric) : ''
    requestAnimationFrame(() => {
      const el = ref.current
      if (!el) return
      let pos = formatted.length
      let count = 0
      for (let i = formatted.length - 1; i >= 0; i--) {
        if (/[0-9۰-۹]/.test(formatted[i] ?? '')) count++
        if (count === digitsAfterCaret) {
          pos = i
          break
        }
      }
      el.setSelectionRange(pos, pos)
    })
  }

  const hasAmount = value !== undefined && value > 0

  return (
    <div>
      <div className="relative">
        <input
          ref={ref}
          type="text"
          inputMode="numeric"
          dir="ltr"
          placeholder={placeholder}
          title={title ?? (hasAmount ? formatTomanInWords(value) : undefined)}
          autoFocus={autoFocus}
          value={displayValue}
          onChange={handleChange}
          onBlur={onBlur}
          className={`${className ?? ''} text-right pl-14`}
          style={style}
          {...rest}
        />
        {/* `dir="ltr"` keeps the digits and their separators in machine order —
            the caret restore below counts digits left-to-right — while
            `text-right` anchors the field where every other field in an RTL
            form starts. So the amount lines up under the name and phone boxes
            instead of drifting to the far side of the form, and the Persian
            placeholder sits where a Persian reader starts reading.

            The unit then belongs on the physical left: right-to-left, the
            number comes first and «ریال» after it — «۵۰۰٬۰۰۰ ریال» in reading
            order. Physical `left`, not logical `start`, because the wrapper is
            RTL while the input is LTR, so one logical edge would resolve to two
            opposite sides. `pl-14` reserves the room so a long amount stops
            before the unit rather than sliding under it. Not a <label>: it
            names the unit, not the field, and must not steal the tap target. */}
        <span
          aria-hidden="true"
          className="pointer-events-none absolute inset-y-0 left-4 flex items-center text-xs font-medium text-theme-muted"
        >
          {t('currency.rial')}
        </span>
      </div>

      {hasAmount && (
        // Right-aligned to sit under the figure it restates, now that the field
        // itself is right-aligned.
        <p className="mt-1.5 text-right text-xs text-theme-muted">{formatTomanInWords(value)}</p>
      )}
    </div>
  )
}
