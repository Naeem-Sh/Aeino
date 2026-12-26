import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { motion, AnimatePresence } from 'framer-motion'
import { Eye, EyeOff, Loader2 } from 'lucide-react'
import { toast } from 'sonner'

import { publicApi } from '@api/client'
import { mapBackendError } from '@api/errors'

type ConsentChoice = 'show_all' | 'blur_pre_reg'

interface Props {
  open: boolean
  preRegistrationCount: number
  onDecided: () => void
}

/**
 * Un-dismissable welcome modal that asks the user — on first dashboard
 * visit — whether to show or hide gifts they sent before signing up.
 *
 * Locked decisions (ADR 0021):
 *  - No close button, no click-outside, no Esc — the user MUST pick.
 *  - Both buttons POST /api/profile/gift-history/consent.
 *  - Counts come from the parent (already fetched by ConsentModalGate).
 */
export default function GiftHistoryConsentModal({
  open,
  preRegistrationCount,
  onDecided,
}: Props): React.ReactElement | null {
  const { t } = useTranslation()
  const [submitting, setSubmitting] = useState<ConsentChoice | null>(null)

  async function handleDecide(choice: ConsentChoice): Promise<void> {
    if (submitting) return
    setSubmitting(choice)
    try {
      await publicApi.post('/profile/gift-history/consent', { choice })
      toast.success(t('consent.toast.decision_saved'))
      onDecided()
    } catch (err) {
      toast.error(mapBackendError(err, t))
    } finally {
      setSubmitting(null)
    }
  }

  return (
    <AnimatePresence>
      {open && (
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.18 }}
          className="fixed inset-0 z-50 bg-black/50 flex items-end sm:items-center justify-center p-0 sm:p-4"
          dir="rtl"
          role="dialog"
          aria-modal="true"
          aria-labelledby="consent-modal-title"
        >
          <motion.div
            initial={{ y: 40, opacity: 0 }}
            animate={{ y: 0, opacity: 1 }}
            exit={{ y: 40, opacity: 0 }}
            transition={{ duration: 0.22 }}
            className="w-full sm:max-w-md bg-white rounded-t-3xl sm:rounded-3xl shadow-2xl overflow-hidden"
          >
            <div className="px-6 pt-6 pb-2">
              <h2
                id="consent-modal-title"
                className="text-lg font-bold text-gray-900"
              >
                {t('consent.modal.title')}
              </h2>
              <p className="mt-3 text-sm text-gray-600 leading-relaxed">
                {t('consent.modal.body', { count: preRegistrationCount })}
              </p>
            </div>

            <div className="px-6 pb-6 pt-4 flex flex-col gap-3">
              <button
                onClick={() => void handleDecide('show_all')}
                disabled={submitting !== null}
                className="w-full flex items-center justify-center gap-2 bg-primary text-primary-fg font-bold text-sm rounded-2xl py-3.5 disabled:opacity-60 active:scale-[0.98] transition-transform"
              >
                {submitting === 'show_all' ? (
                  <Loader2 size={18} className="animate-spin" />
                ) : (
                  <Eye size={18} />
                )}
                {t('consent.modal.show_all')}
              </button>
              <button
                onClick={() => void handleDecide('blur_pre_reg')}
                disabled={submitting !== null}
                className="w-full flex items-center justify-center gap-2 bg-white text-gray-800 border border-gray-300 font-bold text-sm rounded-2xl py-3.5 disabled:opacity-60 active:scale-[0.98] transition-transform"
              >
                {submitting === 'blur_pre_reg' ? (
                  <Loader2 size={18} className="animate-spin" />
                ) : (
                  <EyeOff size={18} />
                )}
                {t('consent.modal.blur_pre_reg')}
              </button>
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  )
}
