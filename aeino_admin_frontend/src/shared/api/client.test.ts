import type { AxiosError } from 'axios'
import { describe, it, expect } from 'vitest'

import { extractBackendError, mapBackendError } from './client'

// ─── helpers ──────────────────────────────────────────────────────────────────

function makeAxiosError(opts: {
  status?: number
  data?: unknown
  code?: string
  hasResponse?: boolean
}): AxiosError {
  const { status = 400, data, code, hasResponse = true } = opts
  return {
    isAxiosError: true,
    code,
    response: hasResponse
      ? { status, data, statusText: '', headers: {}, config: {} }
      : undefined,
  } as unknown as AxiosError
}

function makeT(translations: Record<string, string> = {}) {
  return (key: string): string => translations[key] ?? key
}

// ─── extractBackendError ───────────────────────────────────────────────────────

describe('extractBackendError', () => {
  it('returns null for a plain non-axios error', () => {
    expect(extractBackendError(new Error('boom'))).toBeNull()
  })

  it('returns the structured detail object when present', () => {
    const err = makeAxiosError({ data: { detail: { code: 'admin.not_found', details: { id: 1 } } } })
    expect(extractBackendError(err)).toEqual({ code: 'admin.not_found', details: { id: 1 } })
  })

  it('wraps a string detail into { code: detail }', () => {
    const err = makeAxiosError({ data: { detail: 'Internal Server Error' } })
    expect(extractBackendError(err)).toEqual({ code: 'Internal Server Error' })
  })

  it('returns null when the response body has no detail', () => {
    const err = makeAxiosError({ data: {} })
    expect(extractBackendError(err)).toBeNull()
  })

  it('returns null when the axios error has no response (network error)', () => {
    const err = makeAxiosError({ hasResponse: false })
    expect(extractBackendError(err)).toBeNull()
  })
})

// ─── mapBackendError ──────────────────────────────────────────────────────────

describe('mapBackendError', () => {
  it('returns the translated message for a known structured error code', () => {
    const t = makeT({ 'errors.admin.not_found': 'یافت نشد' })
    const err = makeAxiosError({ data: { detail: { code: 'admin.not_found' } } })
    expect(mapBackendError(err, t)).toBe('یافت نشد')
  })

  it('falls back to the raw code when the translation key is missing', () => {
    const t = makeT()
    const err = makeAxiosError({ data: { detail: { code: 'admin.unmapped_code' } } })
    expect(mapBackendError(err, t)).toBe('admin.unmapped_code')
  })

  it('returns the network timeout message for ECONNABORTED', () => {
    const t = makeT({ 'errors.network.timeout': 'زمان درخواست تمام شد' })
    const err = makeAxiosError({ code: 'ECONNABORTED', hasResponse: false })
    expect(mapBackendError(err, t)).toBe('زمان درخواست تمام شد')
  })

  it('returns the network unreachable message when there is no response', () => {
    const t = makeT({ 'errors.network.unreachable': 'سرور در دسترس نیست' })
    const err = makeAxiosError({ hasResponse: false })
    expect(mapBackendError(err, t)).toBe('سرور در دسترس نیست')
  })

  it('returns the generic message for a non-axios error', () => {
    const t = makeT({ 'errors.generic': 'خطای ناشناخته' })
    expect(mapBackendError(new Error('boom'), t)).toBe('خطای ناشناخته')
  })

  it('returns the generic message for an axios error with a response but no structured code', () => {
    const t = makeT({ 'errors.generic': 'خطای ناشناخته' })
    const err = makeAxiosError({ status: 500, data: {} })
    expect(mapBackendError(err, t)).toBe('خطای ناشناخته')
  })
})
