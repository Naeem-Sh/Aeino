import { useTranslation } from 'react-i18next'
import { Check, MessageSquareText } from 'lucide-react'

import { formatNumber } from '@shared/utils/format'

interface Props {
  body: string
  sampleGuestName: string
  bodyLength: number
  maxBodyLength: number
  accepted: boolean
  onAccept: (next: boolean) => void
}

/**
 * The text the host approves — read-only, on purpose.
 *
 * Hosts cannot write invitation copy anywhere in Aeino: the body is admin-owned
 * per ceremony type, so this screen is the single point where a human agrees to
 * what will be sent under their name. That makes the checkbox the real content
 * of this component, not decoration around a preview.
 *
 * The name shown is the *longest* one on this ceremony's own guest list, so the
 * length under the box is the worst case the host is paying for rather than a
 * flattering sample.
 */
export default function MessageReview({
  body,
  sampleGuestName,
  bodyLength,
  maxBodyLength,
  accepted,
  onAccept,
}: Props) {
  const { t } = useTranslation()

  return (
    <section className="bg-white rounded-2xl border border-gray-100 p-4">
      <p className="flex items-center gap-1.5 text-sm font-bold text-gray-900 mb-1">
        <MessageSquareText size={15} className="text-primary" />
        {t('invite.send.message_title')}
      </p>
      <p className="text-xs text-gray-500 leading-relaxed mb-3">
        {t('invite.send.message_hint')}
      </p>

      <div className="rounded-xl bg-gray-50 border border-gray-100 p-3">
        <p className="text-sm text-gray-800 leading-relaxed whitespace-pre-wrap break-words">
          {body}
        </p>
      </div>

      <div className="mt-2 flex items-center justify-between gap-2 text-[11px]">
        <span className="text-gray-400">
          {t('invite.send.sample_name', { guestName: sampleGuestName })}
        </span>
        <span className={bodyLength > maxBodyLength ? 'text-amber-700' : 'text-gray-400'}>
          {t('invite.send.length', {
            bodyLength: formatNumber(bodyLength),
            maxLength: formatNumber(maxBodyLength),
          })}
        </span>
      </div>

      <label className="mt-4 flex items-start gap-2.5 cursor-pointer">
        <span
          className={`mt-0.5 w-5 h-5 shrink-0 rounded-md border flex items-center justify-center transition-colors ${
            accepted ? 'bg-primary border-primary' : 'bg-white border-gray-300'
          }`}
        >
          {accepted && <Check size={13} className="text-primary-fg" strokeWidth={3} />}
        </span>
        <input
          type="checkbox"
          className="sr-only"
          checked={accepted}
          onChange={(e) => onAccept(e.target.checked)}
        />
        <span className="text-xs text-gray-700 leading-relaxed">
          {t('invite.send.accept_label')}
        </span>
      </label>
    </section>
  )
}
