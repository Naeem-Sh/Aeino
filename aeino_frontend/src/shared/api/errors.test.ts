import type { AxiosError } from 'axios'
import type { TFunction } from 'i18next'
import type { UseFormSetError } from 'react-hook-form'
import { describe, it, expect, vi } from 'vitest'

import { map422ToFieldErrors, mapBackendError } from './errors'

// ─── helpers ──────────────────────────────────────────────────────────────────

function makeAxiosError(status: number, data: unknown): AxiosError {
  return {
    isAxiosError: true,
    response: { status, data, statusText: '', headers: {}, config: {} },
  } as unknown as AxiosError
}

// Mirrors the fake-t convention used across the test suite (e.g. OtpPage.test.tsx):
// no options -> echo the key; options present -> key + serialized options, so
// nested t(...) calls (e.g. the i18next `defaultValue` pattern) stay inspectable.
const t = ((key: string, opts?: Record<string, unknown>): string =>
  opts ? `${key}::${JSON.stringify(opts)}` : key) as unknown as TFunction

interface TestFormValues {
  phone: string
  amount: string
  nested: string
  root: string
}

// ─── mapBackendError ──────────────────────────────────────────────────────────

describe('mapBackendError', () => {
  it('returns errors.unknown for a plain non-axios error', () => {
    expect(mapBackendError(new Error('boom'), t)).toBe('errors.unknown')
  })

  it('returns errors.unknown for a non-error value (string, undefined, null)', () => {
    expect(mapBackendError('just a string', t)).toBe('errors.unknown')
    expect(mapBackendError(undefined, t)).toBe('errors.unknown')
    expect(mapBackendError(null, t)).toBe('errors.unknown')
  })

  it('returns errors.unknown when the axios error has no response (network error)', () => {
    const err = { isAxiosError: true } as unknown as AxiosError
    expect(mapBackendError(err, t)).toBe('errors.unknown')
  })

  it('translates a structured error code from detail.code', () => {
    const err = makeAxiosError(400, { detail: { code: 'auth.otp.invalid_code' } })
    expect(mapBackendError(err, t)).toBe(
      'errors.auth.otp.invalid_code::{"defaultValue":"errors.unknown"}'
    )
  })

  it('passes errors.unknown as the i18next defaultValue for an unmapped code', () => {
    const err = makeAxiosError(400, { detail: { code: 'some.unmapped.code' } })
    expect(mapBackendError(err, t)).toBe(
      'errors.some.unmapped.code::{"defaultValue":"errors.unknown"}'
    )
  })

  it('ignores detail.code when detail is a 422 validation array', () => {
    const err = makeAxiosError(422, { detail: [{ loc: ['body', 'phone'], msg: 'invalid' }] })
    expect(mapBackendError(err, t)).toBe('errors.unknown')
  })

  it('ignores detail when it is a plain string', () => {
    const err = makeAxiosError(500, { detail: 'Internal Server Error' })
    expect(mapBackendError(err, t)).toBe('errors.unknown')
  })

  it('ignores detail when the response body is missing entirely', () => {
    const err = makeAxiosError(500, undefined)
    expect(mapBackendError(err, t)).toBe('errors.unknown')
  })

  it('falls back to service_unavailable for a 503 with no structured code', () => {
    const err = makeAxiosError(503, {})
    expect(mapBackendError(err, t)).toBe('errors.service_unavailable')
  })

  it('falls back to a rate-limited message with interpolated wait time for a 429 with no structured code', () => {
    const err = makeAxiosError(429, {})
    expect(mapBackendError(err, t)).toBe(
      'errors.auth.otp.rate_limited::{"time":"errors.few_minutes"}'
    )
  })

  it('prefers the structured error code over the 429 status fallback', () => {
    const err = makeAxiosError(429, { detail: { code: 'auth.otp.rate_limited' } })
    expect(mapBackendError(err, t)).toBe(
      'errors.auth.otp.rate_limited::{"defaultValue":"errors.unknown"}'
    )
  })

  it('returns errors.unknown for an unmapped status with no structured code (e.g. 500)', () => {
    const err = makeAxiosError(500, {})
    expect(mapBackendError(err, t)).toBe('errors.unknown')
  })
})

// ─── map422ToFieldErrors ──────────────────────────────────────────────────────

describe('map422ToFieldErrors', () => {
  function makeSetError() {
    return vi.fn() as unknown as UseFormSetError<TestFormValues>
  }

  it('returns false and sets no errors for a plain non-axios error', () => {
    const setError = makeSetError()
    expect(map422ToFieldErrors<TestFormValues>(new Error('boom'), setError)).toBe(false)
    expect(setError).not.toHaveBeenCalled()
  })

  it('returns false for an axios error with a non-422 status', () => {
    const setError = makeSetError()
    const err = makeAxiosError(400, { detail: [{ loc: ['phone'], msg: 'invalid' }] })
    expect(map422ToFieldErrors<TestFormValues>(err, setError)).toBe(false)
    expect(setError).not.toHaveBeenCalled()
  })

  it('returns false when a 422 response has a structured (non-array) detail', () => {
    const setError = makeSetError()
    const err = makeAxiosError(422, { detail: { code: 'some.code' } })
    expect(map422ToFieldErrors<TestFormValues>(err, setError)).toBe(false)
    expect(setError).not.toHaveBeenCalled()
  })

  it('returns false when a 422 response has a plain string detail', () => {
    const setError = makeSetError()
    const err = makeAxiosError(422, { detail: 'Unprocessable Entity' })
    expect(map422ToFieldErrors<TestFormValues>(err, setError)).toBe(false)
    expect(setError).not.toHaveBeenCalled()
  })

  it('returns false when the response body has no detail at all', () => {
    const setError = makeSetError()
    const err = makeAxiosError(422, undefined)
    expect(map422ToFieldErrors<TestFormValues>(err, setError)).toBe(false)
    expect(setError).not.toHaveBeenCalled()
  })

  it('sets a field error for each validation item and returns true', () => {
    const setError = makeSetError()
    const err = makeAxiosError(422, {
      detail: [
        { loc: ['body', 'phone'], msg: 'شماره تلفن نامعتبر است' },
        { loc: ['body', 'amount'], msg: 'مبلغ باید مثبت باشد' },
      ],
    })

    const result = map422ToFieldErrors<TestFormValues>(err, setError)

    expect(result).toBe(true)
    expect(setError).toHaveBeenCalledTimes(2)
    expect(setError).toHaveBeenNthCalledWith(1, 'phone', { message: 'شماره تلفن نامعتبر است' })
    expect(setError).toHaveBeenNthCalledWith(2, 'amount', { message: 'مبلغ باید مثبت باشد' })
  })

  it('maps a nested loc path to its last segment as the field name', () => {
    const setError = makeSetError()
    const err = makeAxiosError(422, {
      detail: [{ loc: ['body', 'contact', 'nested'], msg: 'invalid nested field' }],
    })

    map422ToFieldErrors<TestFormValues>(err, setError)

    expect(setError).toHaveBeenCalledWith('nested', { message: 'invalid nested field' })
  })

  it('falls back to the "root" field when loc is an empty array', () => {
    const setError = makeSetError()
    const err = makeAxiosError(422, { detail: [{ loc: [], msg: 'مشکل کلی در فرم' }] })

    map422ToFieldErrors<TestFormValues>(err, setError)

    expect(setError).toHaveBeenCalledWith('root', { message: 'مشکل کلی در فرم' })
  })

  it('returns true even when the validation array is empty', () => {
    const setError = makeSetError()
    const err = makeAxiosError(422, { detail: [] })

    expect(map422ToFieldErrors<TestFormValues>(err, setError)).toBe(true)
    expect(setError).not.toHaveBeenCalled()
  })
})
