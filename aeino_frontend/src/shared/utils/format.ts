import i18n from '@shared/i18n'

const TZ = 'Asia/Tehran'

/** BCP 47 locale tag derived from the active i18n language. */
function currentLocale(): string {
  return i18n.language.startsWith('en') ? 'en-US' : 'fa-IR'
}

export function formatJalaliDate(iso: string | null | undefined): string {
  if (!iso) return '—'
  try {
    return new Date(iso).toLocaleDateString('fa-IR', {
      timeZone: TZ,
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
    })
  } catch {
    return iso
  }
}

/**
 * The same date with a two-digit year: «۰۵/۰۲/۱۱» instead of «۱۴۰۵/۰۲/۱۱».
 *
 * Exists for one reason — column width. On a 360px phone a five-column table
 * cannot afford the ~۲۵px the century costs, and a date column that overflows
 * the screen is worth less than one that drops two leading digits. Every caller
 * pairs it with `title={formatJalaliDate(...)}` so the full year is one
 * hover/long-press away.
 *
 * Do not reach for it outside a width-constrained table — a receipt, a
 * settlement record or anything a user might read out loud gets the full date.
 */
export function formatJalaliDateShort(iso: string | null | undefined): string {
  if (!iso) return '—'
  try {
    return new Date(iso).toLocaleDateString('fa-IR', {
      timeZone: TZ,
      year: '2-digit',
      month: '2-digit',
      day: '2-digit',
    })
  } catch {
    return iso
  }
}

export function formatJalaliDateTime(iso: string | null | undefined): string {
  if (!iso) return '—'
  try {
    const d = new Date(iso)
    const date = d.toLocaleDateString('fa-IR', {
      timeZone: TZ, year: 'numeric', month: '2-digit', day: '2-digit',
    })
    const time = d.toLocaleTimeString('fa-IR', {
      timeZone: TZ, hour: '2-digit', minute: '2-digit',
    })
    return `${date} ${time}`
  } catch {
    return iso
  }
}

/**
 * Format a DATE-ONLY value ("2026-08-03") as a long, human-readable date:
 * «یکشنبه ۱۲ مرداد ۱۴۰۵».
 *
 * Deliberately does NOT go through `new Date(iso)` + timeZone like the helpers
 * above: an event date has no time or zone, and parsing "2026-08-03" as UTC
 * midnight then rendering it in another zone can slide it to the wrong day.
 * Building a local Date from the parts keeps the calendar day exact.
 */
export function formatJalaliLongDate(dateOnly: string | null | undefined): string {
  if (!dateOnly) return '—'
  try {
    const datePart = dateOnly.split('T')[0] ?? ''
    const [y, m, d] = datePart.split('-').map(Number)
    if (y === undefined || m === undefined || d === undefined) return dateOnly
    if (Number.isNaN(y) || Number.isNaN(m) || Number.isNaN(d)) return dateOnly
    const locale = currentLocale()
    const parts = new Intl.DateTimeFormat(locale, {
      calendar: locale === 'fa-IR' ? 'persian' : 'gregory',
      weekday: 'long',
      year: 'numeric',
      month: 'long',
      day: 'numeric',
    }).formatToParts(new Date(y, m - 1, d))
    // `format()` follows the locale's internal part order, which for fa-IR
    // varies across ICU builds and can come out as «۱۴۰۵ تیر ۲۸, یکشنبه»
    // (year month day, weekday) instead of the expected «یکشنبه ۲۸ تیر
    // ۱۴۰۵». Pull the parts out and join them in a fixed order instead of
    // trusting `format()`'s ordering.
    const get = (type: Intl.DateTimeFormatPartTypes) =>
      parts.find(p => p.type === type)?.value ?? ''
    return [get('weekday'), get('day'), get('month'), get('year')].filter(Boolean).join(' ')
  } catch {
    return dateOnly
  }
}

/**
 * Format a plain integer/float with locale-appropriate digit system and
 * thousands grouping.  Persian (fa) → ۱٬۲۳۴  |  English (en) → 1,234
 */
export function formatNumber(value: number): string {
  return new Intl.NumberFormat(currentLocale()).format(value)
}

const PERSIAN_DIGITS = '۰۱۲۳۴۵۶۷۸۹'
const ARABIC_DIGITS = '٠١٢٣٤٥٦٧٨٩'

/**
 * Convert Persian (۰-۹) or Arabic-Indic (٠-٩) digits in a string to plain
 * Latin 0-9, leaving every other character untouched. Used to normalize
 * keyboard input before parsing — Persian keyboards emit Persian digits, but
 * the underlying form value must always be a plain JS number.
 */
export function toLatinDigits(value: string): string {
  return value.replace(/[۰-۹٠-٩]/g, ch => {
    const p = PERSIAN_DIGITS.indexOf(ch)
    if (p !== -1) return String(p)
    return String(ARABIC_DIGITS.indexOf(ch))
  })
}

/**
 * Convert a rial amount to tomans and format.
 * Use wherever the raw API / DB value is stored in rials (the default unit).
 */
export function formatToman(rials: number): string {
  return formatNumber(Math.floor(rials / 10))
}

/**
 * Format a value that is already in tomans (preset buttons, constants, etc.).
 */
export function formatTomanDirect(toman: number): string {
  if (!Number.isFinite(toman) || toman <= 0) return formatNumber(0)
  return formatNumber(toman)
}

const PERSIAN_ONES = [
  '', 'یک', 'دو', 'سه', 'چهار', 'پنج', 'شش', 'هفت', 'هشت', 'نه',
  'ده', 'یازده', 'دوازده', 'سیزده', 'چهارده', 'پانزده', 'شانزده', 'هفده', 'هجده', 'نوزده',
]
const PERSIAN_TENS = ['', '', 'بیست', 'سی', 'چهل', 'پنجاه', 'شصت', 'هفتاد', 'هشتاد', 'نود']
const PERSIAN_HUNDREDS = [
  '', 'صد', 'دویست', 'سیصد', 'چهارصد', 'پانصد', 'ششصد', 'هفتصد', 'هشتصد', 'نهصد',
]
const PERSIAN_SCALES = ['', 'هزار', 'میلیون', 'میلیارد', 'بیلیون', 'بیلیارد']

function threeDigitsToPersianWords(num: number): string {
  if (num === 0) return ''
  const hundred = Math.floor(num / 100)
  const remainder = num % 100
  const tens = Math.floor(remainder / 10)
  const ones = remainder % 10
  const parts: string[] = []
  if (hundred > 0) parts.push(PERSIAN_HUNDREDS[hundred] ?? '')
  if (remainder >= 20) {
    if (tens > 0) parts.push(PERSIAN_TENS[tens] ?? '')
    if (ones > 0) parts.push(PERSIAN_ONES[ones] ?? '')
  } else if (remainder > 0) {
    parts.push(PERSIAN_ONES[remainder] ?? '')
  }
  return parts.join(' و ')
}

/**
 * Spell out a non-negative integer in Persian words, e.g. `500000` →
 * «پانصد هزار». Used for the "amount in words" confirmation line on money
 * inputs — a familiar convention from Iranian cheques/transfer forms that
 * catches an accidental extra zero before the guest submits.
 */
export function numberToPersianWords(value: number): string {
  const n = Math.floor(Math.abs(value))
  if (n === 0) return 'صفر'
  const groups: number[] = []
  let rest = n
  while (rest > 0) {
    groups.push(rest % 1000)
    rest = Math.floor(rest / 1000)
  }
  const parts: string[] = []
  for (let i = groups.length - 1; i >= 0; i--) {
    const group = groups[i]
    if (!group) continue
    const words = threeDigitsToPersianWords(group)
    const scale = PERSIAN_SCALES[i]
    parts.push(scale ? `${words} ${scale}` : words)
  }
  return parts.join(' و ')
}

/**
 * Convert a rial amount to its Toman equivalent, spelled out in Persian
 * words, e.g. `5000000` (rial) → «پانصد هزار تومان». Returns '' for a
 * non-positive/invalid input so callers can conditionally render the line.
 */
export function formatTomanInWords(rials: number): string {
  if (!Number.isFinite(rials) || rials <= 0) return ''
  const toman = Math.floor(rials / 10)
  return `${numberToPersianWords(toman)} تومان`
}

