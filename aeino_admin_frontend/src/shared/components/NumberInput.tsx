import { InputNumber } from 'antd'
import type { InputNumberProps } from 'antd'
import {
  PERSIAN_DECIMAL_SEP,
  PERSIAN_GROUP_SEP,
  toLatinDigits,
  toPersianDigits,
} from '@shared/utils/format'

/** «1234567.5» → «۱٬۲۳۴٬۵۶۷٫۵». Grouping applies to the integer part only. */
function group(raw: string): string {
  const negative = raw.startsWith('-')
  const body = negative ? raw.slice(1) : raw
  const dot = body.indexOf('.')
  const int = dot === -1 ? body : body.slice(0, dot)
  // Kept as a string: a half-typed «12.» must survive until the user finishes.
  const frac = dot === -1 ? null : body.slice(dot + 1)

  const grouped = int.replace(/\B(?=(\d{3})+(?!\d))/g, PERSIAN_GROUP_SEP)
  const out = frac === null ? grouped : `${grouped}${PERSIAN_DECIMAL_SEP}${frac}`
  return toPersianDigits(negative ? `-${out}` : out)
}

/**
 * `InputNumber` that reads and writes Persian.
 *
 * Antd renders bare Latin digits with no grouping, which on a Rial field is a
 * genuine hazard: `50000000` and `500000000` are one glance apart, and the
 * staff typing them read Persian. The value handed to the form stays a plain
 * number — only the display is Persian — and the parser accepts Persian,
 * Arabic-Indic *and* Latin digits, because both keyboards are in use.
 */
export interface NumberInputProps extends InputNumberProps<number> {
  /**
   * `false` for numbers that identify rather than count — a user id, a ceremony
   * id, a fiscal year. «۱٬۴۰۴» is not the year ۱۴۰۴, and «#۱٬۲۳۴» is not user
   * ۱۲۳۴. Digits still become Persian.
   */
  grouping?: boolean
}

export function NumberInput({ grouping = true, ...props }: NumberInputProps) {
  return (
    <InputNumber<number>
      formatter={(value) =>
        value === undefined || value === null
          ? ''
          : grouping
            ? group(String(value))
            : toPersianDigits(String(value))
      }
      parser={(display) => {
        const latin = toLatinDigits(display ?? '').replace(/[^\d.-]/g, '')
        return latin as unknown as number
      }}
      {...props}
    />
  )
}

export default NumberInput
