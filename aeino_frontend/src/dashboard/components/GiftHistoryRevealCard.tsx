import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Eye, History, Loader2 } from 'lucide-react'
import { toast } from 'sonner'

import { publicApi } from '@api/client'
import { mapBackendError } from '@api/errors'

interface ConsentStatus {
  state: 'not_asked' | 'show_all' | 'blur_pre_reg' | 'revealed'
  decided_at: string | null
  revealed_at: string | null
  pre_registration_count: number
}

function toJalali(iso: string): string {
  try {
    const datePart = iso.split('T')[0] ?? ''
    const [y, m, d] = datePart.split('-').map(Number)
    if (y === undefined || m === undefined || d === undefined) return iso
    return new Intl.DateTimeFormat('fa-IR', {
      calendar: 'persian',
      year: 'numeric',
      month: 'long',
      day: 'numeric',
    }).format(new Date(y, m - 1, d))
  } catch {
    return iso
  }
}

/**
 * Pre-registration gifts reveal card. Renders only when consent state is
 * `blur_pre_reg` (typed-phrase reveal flow) or `revealed` (confirmation
 * message). Hidden for `not_asked` (welcome modal handles it) and
 * `show_all` (no choice to undo).
 *
 * The reveal action is irreversible — type-phrase confirmation, no Esc trap,
 * server checks the phrase too (ADR 0021 § P5).
 */
export default function GiftHistoryRevealCard(): React.ReactElement | null {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const revealPhrase = t('consent.profile.confirm_phrase')
  const [phrase, setPhrase] = useState('')
  const [submitting, setSubmitting] = useState(false)

  const { data, isLoading } = useQuery<ConsentStatus>({
    queryKey: ['profile', 'gift-history', 'status'],
    queryFn: () =>
      publicApi
        .get<ConsentStatus>('/profile/gift-history/status')
        .then((r) => r.data),
    staleTime: 60_000,
  })

  if (isLoading || !data) return null
  if (data.state !== 'blur_pre_reg' && data.state !== 'revealed') return null

  async function handleReveal(): Promise<void> {
    if (submitting || phrase.trim() !== revealPhrase) return
    setSubmitting(true)
    try {
      await publicApi.post('/profile/gift-history/reveal', {
        confirmation_phrase: revealPhrase,
      })
      toast.success(t('consent.toast.revealed'))
      setPhrase('')
      await queryClient.invalidateQueries({
        queryKey: ['profile', 'gift-history', 'status'],
      })
      // Also invalidate the gift list so previously-redacted rows show up.
      await queryClient.invalidateQueries({ queryKey: ['gift', 'my'] })
    } catch (err) {
      toast.error(mapBackendError(err, t))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="bg-white rounded-2xl shadow-sm border border-gray-100 overflow-hidden">
      <div className="flex items-center gap-2 px-5 py-4 border-b border-gray-50">
        <History size={16} className="text-gray-400" />
        <h2 className="text-sm font-bold text-gray-700">
          {t('consent.profile.title')}
        </h2>
      </div>

      {data.state === 'revealed' ? (
        <div className="p-5">
          <p className="text-sm text-gray-700 leading-relaxed">
            {t('consent.profile.body_revealed', {
              date: data.revealed_at ? toJalali(data.revealed_at) : '—',
            })}
          </p>
        </div>
      ) : (
        <div className="p-5 space-y-4">
          <p className="text-sm text-gray-700 leading-relaxed">
            {t('consent.profile.body_blurred', {
              count: data.pre_registration_count,
            })}
          </p>

          <div>
            <label htmlFor="reveal-confirm-phrase" className="block text-xs font-medium text-gray-500 mb-2">
              {t('consent.profile.confirm_phrase_label')}
            </label>
            <div className="text-xs text-gray-400 mb-2 font-mono select-none">
              {revealPhrase}
            </div>
            <input
              id="reveal-confirm-phrase"
              type="text"
              value={phrase}
              onChange={(e) => setPhrase(e.target.value)}
              autoComplete="off"
              spellCheck={false}
              className="w-full border-2 border-gray-200 rounded-xl px-4 py-3 text-sm focus:outline-none focus:border-amber-400 transition-colors"
            />
          </div>

          <button
            onClick={() => void handleReveal()}
            disabled={submitting || phrase.trim() !== revealPhrase}
            className="w-full flex items-center justify-center gap-2 bg-amber-600 text-white font-bold text-sm rounded-2xl py-3 disabled:opacity-50 disabled:cursor-not-allowed active:scale-[0.98] transition-transform"
          >
            {submitting ? (
              <Loader2 size={16} className="animate-spin" />
            ) : (
              <Eye size={16} />
            )}
            {t('consent.profile.confirm_button')}
          </button>
        </div>
      )}
    </div>
  )
}
