import { useTranslation } from 'react-i18next'
import { Clock, Lock } from 'lucide-react'

import { formatJalaliDateTime } from '@shared/utils/format'

interface Props {
  /** Ceremony status — 'published', 'closed', … */
  status: string
  /** ISO instant the gift window closes. NULL until the first gift opens it. */
  giftsCloseAt?: string | null
  /**
   * 'host' | 'gift_window_expired' | 'no_gift_received' | null. Absent on the
   * public payload.
   */
  closedReason?: string | null
  className?: string
}

/**
 * The one line that tells a host or guest when this ceremony stops taking
 * gifts — and, once it has stopped, why (ADR 0028).
 *
 * The backend freezes `gifts_close_at` the moment the first gift is paid
 * precisely so it can be *quoted*; without something rendering it, a host's
 * ceremony would auto-close with no prior warning and no explanation
 * afterwards, which is a support ticket rather than a feature.
 *
 * Four states, in the order they occur:
 *   - window open           → «مهلت دریافت همیاری تا ‹تاریخ›»
 *   - closed by deadline    → «مهلت دریافت همیاری در ‹تاریخ› به پایان رسید»
 *   - closed by the host    → «میزبان دریافت همیاری را پایان داده است»
 *   - closed, no gift ever  → «این مراسم بدون دریافت هیچ همیاری‌ای بسته شد»
 *     came (ADR 0040)
 *
 * The fourth state has no deadline to quote — `gifts_close_at` stays NULL
 * forever on a ceremony ADR 0028's window never opened for — so unlike the
 * deadline branch it does not interpolate one.
 *
 * Renders nothing when no gift has been paid yet and the ceremony is still
 * open: there is no deadline to announce, and inventing a hypothetical one
 * ("48 hours after your first gift") on the ceremony page would just be
 * noise.
 *
 * All three strings resolve through `t()`, so they are editable in the admin
 * Content Studio like every other piece of public copy — the seeded keys live
 * in `operations/site_content/seed_data.py` under `ceremony.gift_window.*`.
 * `{{deadline}}` is i18next interpolation, so an admin rewriting the sentence
 * keeps the date wherever they put the placeholder.
 */
export default function GiftWindowNotice({
  status,
  giftsCloseAt,
  closedReason,
  className,
}: Props) {
  const { t } = useTranslation()

  if (status === 'closed') {
    // A host who ended it themselves already knows why; the sentence exists for
    // everyone else looking at the ceremony afterwards.
    if (closedReason === 'host') {
      return (
        <Notice tone="neutral" Icon={Lock} className={className}>
          {t('ceremony.gift_window.closed_by_host')}
        </Notice>
      )
    }
    if (giftsCloseAt) {
      return (
        <Notice tone="neutral" Icon={Lock} className={className}>
          {t('ceremony.gift_window.closed_expired', {
            deadline: formatJalaliDateTime(giftsCloseAt),
          })}
        </Notice>
      )
    }
    // ADR 0028's window never opened for this ceremony — no gift ever landed,
    // so there is no `gifts_close_at` to quote — but ADR 0040's own deadline
    // is still a distinct, nameable reason from either branch above.
    if (closedReason === 'no_gift_received') {
      return (
        <Notice tone="neutral" Icon={Lock} className={className}>
          {t('ceremony.gift_window.closed_no_gift')}
        </Notice>
      )
    }
    return null
  }

  if (!giftsCloseAt) return null

  return (
    <Notice tone="info" Icon={Clock} className={className}>
      {t('ceremony.gift_window.open', { deadline: formatJalaliDateTime(giftsCloseAt) })}
    </Notice>
  )
}

function Notice({
  tone,
  Icon,
  className,
  children,
}: {
  tone: 'info' | 'neutral'
  Icon: typeof Clock
  className?: string
  children: React.ReactNode
}) {
  const styles =
    tone === 'info'
      ? 'bg-amber-50 border-amber-200 text-amber-800'
      : 'bg-gray-50 border-gray-200 text-gray-600'
  return (
    <div
      className={`flex items-start gap-2.5 rounded-2xl border p-3.5 ${styles} ${className ?? ''}`}
    >
      <Icon size={16} className="mt-0.5 flex-shrink-0" />
      <p className="text-xs leading-relaxed">{children}</p>
    </div>
  )
}
