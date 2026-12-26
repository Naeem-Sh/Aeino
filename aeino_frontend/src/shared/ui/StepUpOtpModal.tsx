import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'
import { Loader2, ShieldCheck, X, Check } from 'lucide-react'

import { publicApi } from '@api/client'
import { mapBackendError } from '@api/errors'
import OtpInput from './OtpInput'

interface StepUpOtpModalProps {
  /** Controls visibility. A fresh OTP is requested each time this flips to true. */
  open: boolean
  /** User cancelled (X / Escape) — no verified flag was obtained. */
  onClose: () => void
  /** The step-up OTP was verified — the flag is now set server-side (single-use).
   * Caller is responsible for closing the modal and immediately firing the
   * actual gated action (the flag is consumed by the NEXT gated call). */
  onVerified: () => void
}

const CODE_LENGTH = 6

function formatCountdown(s: number): string {
  const m = Math.floor(s / 60)
  const sec = s % 60
  return `${m}:${String(sec).padStart(2, '0')}`
}

/** Step-up re-authentication modal — requests + verifies a fresh OTP before a
 * sensitive action (identity verification, bank card registration). Distinct
 * from the login OTP: this proves the CURRENT session holder still controls
 * the phone, immediately before the write. See operations.auth.stepup (backend). */
export default function StepUpOtpModal({ open, onClose, onVerified }: StepUpOtpModalProps) {
  const { t } = useTranslation()
  const [code, setCode] = useState('')
  const [requesting, setRequesting] = useState(false)
  const [verifying, setVerifying] = useState(false)
  const [remaining, setRemaining] = useState(0)
  const requestedForOpen = useRef(false)

  useEffect(() => {
    if (!open) {
      requestedForOpen.current = false
      setCode('')
      return
    }
    if (requestedForOpen.current) return
    requestedForOpen.current = true
    void handleRequest()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open])

  useEffect(() => {
    if (!open) return
    document.body.style.overflow = 'hidden'
    function onKey(e: KeyboardEvent): void {
      if (e.key === 'Escape' && !verifying) onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => {
      document.body.style.overflow = ''
      window.removeEventListener('keydown', onKey)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, verifying])

  useEffect(() => {
    if (remaining <= 0) return
    const id = setInterval(() => setRemaining((r) => (r > 0 ? r - 1 : 0)), 1000)
    return () => clearInterval(id)
  }, [remaining])

  useEffect(() => {
    if (code.length === CODE_LENGTH && !verifying) void handleVerify()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [code])

  async function handleRequest() {
    setRequesting(true)
    setCode('')
    try {
      const res = await publicApi.post<{ expires_in: number }>('/auth/step-up/request-otp')
      setRemaining(res.data.expires_in)
    } catch (err) {
      toast.error(mapBackendError(err, t))
      onClose()
    } finally {
      setRequesting(false)
    }
  }

  async function handleVerify() {
    if (code.length !== CODE_LENGTH) return
    setVerifying(true)
    try {
      await publicApi.post('/auth/step-up/verify-otp', { code })
      onVerified()
    } catch (err) {
      toast.error(mapBackendError(err, t))
      setCode('')
      setVerifying(false)
    }
  }

  if (!open) return null

  return (
    <div
      className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/40 px-4"
      dir="rtl"
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="stepup-otp-modal-title"
        className="w-full max-w-sm bg-white rounded-t-3xl sm:rounded-3xl overflow-hidden shadow-xl"
      >
        <div className="flex items-center justify-between px-5 py-4 border-b border-gray-100">
          <h3
            id="stepup-otp-modal-title"
            className="text-base font-bold text-gray-900 inline-flex items-center gap-2"
          >
            <ShieldCheck size={16} className="text-primary" />
            {t('step_up.otp_modal_title')}
          </h3>
          <button
            onClick={onClose}
            disabled={verifying}
            className="w-8 h-8 flex items-center justify-center rounded-full hover:bg-gray-100 disabled:opacity-40"
            aria-label={t('buttons.close')}
          >
            <X size={18} className="text-gray-500" />
          </button>
        </div>

        <div className="p-5 space-y-4">
          <p className="text-xs text-gray-500 leading-relaxed text-center">
            {t('step_up.otp_modal_desc')}
          </p>

          {requesting ? (
            <div className="flex justify-center py-6">
              <Loader2 size={24} className="animate-spin text-gray-300" />
            </div>
          ) : (
            <>
              <OtpInput value={code} onChange={setCode} disabled={verifying} autoFocus />

              <button
                onClick={() => void handleVerify()}
                disabled={code.length !== CODE_LENGTH || verifying}
                className="w-full flex items-center justify-center gap-2 bg-primary text-primary-fg font-bold text-sm rounded-2xl py-3.5 disabled:opacity-60"
              >
                {verifying ? <Loader2 size={16} className="animate-spin" /> : <Check size={16} />}
                {t('step_up.otp_submit')}
              </button>

              <div className="text-center">
                {remaining > 0 ? (
                  <p className="text-xs text-gray-400">
                    {t('step_up.otp_countdown', { time: formatCountdown(remaining) })}
                  </p>
                ) : (
                  <button
                    onClick={() => void handleRequest()}
                    className="text-xs font-medium text-primary"
                  >
                    {t('step_up.otp_resend')}
                  </button>
                )}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  )
}
