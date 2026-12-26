import { useEffect, useRef } from 'react'
import { useTranslation } from 'react-i18next'
import { clsx } from 'clsx'
import { normalizeDigits } from '@shared/utils/validators'

interface OtpInputProps {
  value: string
  onChange: (value: string) => void
  length?: number
  disabled?: boolean
  autoFocus?: boolean
}

export default function OtpInput({
  value,
  onChange,
  length = 6,
  disabled = false,
  autoFocus = true,
}: OtpInputProps) {
  const { t } = useTranslation()
  const refs = useRef<(HTMLInputElement | null)[]>([])

  useEffect(() => {
    if (autoFocus) refs.current[0]?.focus()
  }, [autoFocus])

  useEffect(() => {
    if (value.length === length) refs.current[length - 1]?.blur()
  }, [value, length])

  function handleChange(index: number, raw: string) {
    const digit = normalizeDigits(raw).slice(-1)
    const chars = value.padEnd(length, ' ').split('')
    chars[index] = digit || ' '
    const next = chars.join('').trimEnd()
    onChange(next)
    if (digit && index < length - 1) refs.current[index + 1]?.focus()
  }

  function handleKeyDown(index: number, e: React.KeyboardEvent<HTMLInputElement>) {
    if (e.key === 'Backspace') {
      if (!value[index] && index > 0) {
        refs.current[index - 1]?.focus()
      } else {
        const chars = value.padEnd(length, ' ').split('')
        chars[index] = ' '
        onChange(chars.join('').trimEnd())
      }
    }
    if (e.key === 'ArrowRight' && index > 0) refs.current[index - 1]?.focus()
    if (e.key === 'ArrowLeft' && index < length - 1) refs.current[index + 1]?.focus()
  }

  function handlePaste(e: React.ClipboardEvent) {
    e.preventDefault()
    const text = normalizeDigits(e.clipboardData.getData('text')).slice(0, length)
    if (!text) return
    onChange(text)
    refs.current[Math.min(text.length, length - 1)]?.focus()
  }

  return (
    <div className="flex gap-2 sm:gap-3 justify-center" dir="ltr" role="group" aria-label={t('auth.otp_input_group')}>
      {Array.from({ length }, (_, i) => (
        <input
          key={i}
          ref={(el) => { refs.current[i] = el }}
          type="text"
          inputMode="numeric"
          pattern="[0-9]*"
          autoComplete={i === 0 ? 'one-time-code' : 'off'}
          aria-label={t('auth.otp_digit_aria', { position: i + 1, total: length })}
          maxLength={1}
          value={value[i] ?? ''}
          onChange={(e) => handleChange(i, e.target.value)}
          onKeyDown={(e) => handleKeyDown(i, e)}
          onPaste={i === 0 ? handlePaste : undefined}
          disabled={disabled}
          className={clsx(
            // Fluid width: each box fills an equal share of the row and shrinks
            // to fit narrow containers (the support widget's ~280px panel, small
            // phones), capped at 2.75rem so on a wide screen the row looks exactly
            // as it did at the old fixed `w-11`. `min-w-0` lets it shrink below
            // its intrinsic size instead of overflowing the box.
            'flex-1 min-w-0 max-w-[2.75rem] h-14 text-center text-2xl font-bold rounded-xl border-2 transition-colors',
            'focus:outline-none focus:border-green-600',
            value[i]
              ? 'border-green-500 bg-green-50 text-green-800'
              : 'border-gray-200 bg-white text-gray-900',
            disabled && 'opacity-50 cursor-not-allowed',
          )}
        />
      ))}
    </div>
  )
}
