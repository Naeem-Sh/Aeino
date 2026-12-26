import type { AxiosError } from 'axios'
import type { FieldValues, Path, UseFormSetError } from 'react-hook-form'
import type { TFunction } from 'i18next'

// Backend structured error: {"detail": {"code": "auth.otp.xxx", ...}}
interface StructuredDetail {
  code?: string
  request_id?: string
  [key: string]: unknown
}

interface BackendResponse {
  detail?: StructuredDetail | StructuredDetail[] | string
}

interface ValidationDetail {
  loc: string[]
  msg: string
}

export function isAxiosError(err: unknown): err is AxiosError {
  return typeof err === 'object' && err !== null && (err as AxiosError).isAxiosError === true
}

export function map422ToFieldErrors<T extends FieldValues>(
  err: unknown,
  setError: UseFormSetError<T>,
): boolean {
  if (!isAxiosError(err) || err.response?.status !== 422) return false
  const detail = (err.response.data as BackendResponse | undefined)?.detail
  if (!Array.isArray(detail)) return false
  ;(detail as unknown as ValidationDetail[]).forEach(({ loc, msg }) => {
    const field = (loc.at(-1) ?? 'root') as Path<T>
    setError(field, { message: msg }) // fe-val1: ignore — backend-422 mapping utility, not submit-handler validation
  })
  return true
}

/**
 * The structured backend error code (`detail.code`) if present — e.g.
 * `gift.duplicate_self_needs_confirm`. Lets a caller branch on a specific code
 * before falling back to `mapBackendError`'s translated message.
 */
export function extractErrorCode(err: unknown): string | undefined {
  if (!isAxiosError(err)) return undefined
  const detail = (err.response?.data as BackendResponse | undefined)?.detail
  if (typeof detail === 'object' && !Array.isArray(detail) && detail !== null) {
    return (detail as StructuredDetail).code
  }
  return undefined
}

export function mapBackendError(err: unknown, t: TFunction): string {
  if (isAxiosError(err)) {
    const data = err.response?.data as BackendResponse | undefined
    const detail = data?.detail
    const code =
      typeof detail === 'object' && !Array.isArray(detail) && detail !== null
        ? (detail as StructuredDetail).code
        : undefined
    if (code) return t(`errors.${code}`, { defaultValue: t('errors.unknown') })
    if (err.response?.status === 503) return t('errors.service_unavailable')
    if (err.response?.status === 429) return t('errors.auth.otp.rate_limited', { time: t('errors.few_minutes') })
  }
  return t('errors.unknown')
}
