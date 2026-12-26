import DatePicker, { DateObject } from 'react-multi-date-picker'
import persian from 'react-date-object/calendars/persian'
import persian_fa from 'react-date-object/locales/persian_fa'
import gregorian from 'react-date-object/calendars/gregorian'
import gregorian_en from 'react-date-object/locales/gregorian_en'

interface Props {
  value: string // ISO YYYY-MM-DD (Gregorian)
  onChange: (iso: string) => void
  minDate?: Date | null
  maxDate?: Date | null
  placeholder?: string
  id?: string
}

/**
 * Wraps `react-multi-date-picker` so the page-level API stays a plain ISO
 * Gregorian string. The picker shows Jalali (Solar) to the user but emits a
 * Gregorian YYYY-MM-DD that the backend stores.
 *
 * Critical: the ISO string MUST be parsed as Gregorian first and converted to
 * a Persian `DateObject` before being handed to the picker. Passing the raw
 * "2026-05-24" string with `calendar={persian}` makes the picker parse it as
 * Persian (year 2026 ≈ year 4647 AD), so the input shows the wrong year.
 * See ~/.claude/knowledge/jalali-date-picker.rtl.md for the full case study.
 */
export default function JalaliDateInput({
  value,
  onChange,
  minDate,
  maxDate,
  placeholder,
  id,
}: Props) {
  const pickerValue = value
    ? new DateObject({
        date: value,
        calendar: gregorian,
        locale: gregorian_en,
      }).convert(persian, persian_fa)
    : null

  return (
    <DatePicker
      value={pickerValue}
      calendar={persian}
      locale={persian_fa}
      format="YYYY/MM/DD"
      calendarPosition="bottom-right"
      onChange={(date: DateObject | DateObject[] | DateObject[][] | null) => {
        if (date && !Array.isArray(date)) {
          const greg = date.convert(undefined, undefined).toDate()
          // Build the ISO locally — toISOString() would shift by timezone.
          const y = greg.getFullYear()
          const m = String(greg.getMonth() + 1).padStart(2, '0')
          const d = String(greg.getDate()).padStart(2, '0')
          onChange(`${y}-${m}-${d}`)
        } else if (date === null) {
          onChange('')
        }
      }}
      minDate={minDate ?? undefined}
      maxDate={maxDate ?? undefined}
      inputClass="w-full border-2 border-gray-200 rounded-xl px-4 py-3 text-sm focus:outline-none focus:border-primary transition-colors"
      placeholder={placeholder}
      containerClassName="w-full"
      id={id}
    />
  )
}
