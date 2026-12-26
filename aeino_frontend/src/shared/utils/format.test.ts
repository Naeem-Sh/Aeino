import { describe, expect, it } from 'vitest'

import { formatJalaliLongDate } from './format'

describe('formatJalaliLongDate', () => {
  it('orders parts as «weekday day month year», not the locale-default order', () => {
    // 2026-07-28 is a Tuesday — 6 Mordad 1405 on the Jalali calendar.
    // `Intl.DateTimeFormat('fa-IR', { calendar: 'persian', ... }).format()`
    // renders this as «۱۴۰۵ مرداد ۶, سه‌شنبه» (year month day, weekday) on at
    // least one ICU build — scrambled next to the invitation-card convention
    // «سه‌شنبه ۶ مرداد ۱۴۰۵». The guest confirmation card must never show the
    // reversed order regardless of the runtime's ICU data.
    const result = formatJalaliLongDate('2026-07-28')
    expect(result).toBe('سه‌شنبه ۶ مرداد ۱۴۰۵')
  })

  it('returns an em dash for a missing date', () => {
    expect(formatJalaliLongDate(null)).toBe('—')
    expect(formatJalaliLongDate(undefined)).toBe('—')
  })

  it('falls back to the raw string for a malformed date', () => {
    expect(formatJalaliLongDate('not-a-date')).toBe('not-a-date')
  })
})
