import { useEffect, useRef } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'

import { publicApi } from '@api/client'
import { useAuthContext } from '@providers/AuthProvider'
import type {
  CeremonyListItem,
  CeremonyListPageOut,
  CeremonyStatus,
} from '@shared/types/ceremony'
import { ceremonyTypeIcon } from '@shared/types/ceremony'
import { formatNumber } from '@shared/utils/format'
import { Plus, Gift, CalendarDays, Loader2 } from 'lucide-react'
import AccountMenu from '@shared/components/AccountMenu'
import EmptyState from '@shared/ui/EmptyState'
import Money from '@shared/ui/Money'

// ─── helpers ─────────────────────────────────────────────────────────────────

function toJalali(isoDate: string): string {
  try {
    const datePart = isoDate.split('T')[0] ?? ''
    const [y, m, d] = datePart.split('-').map(Number)
    if (y === undefined || m === undefined || d === undefined) return isoDate
    return new Intl.DateTimeFormat('fa-IR', {
      calendar: 'persian', year: 'numeric', month: 'short', day: 'numeric',
    }).format(new Date(y, m - 1, d))
  } catch {
    return isoDate
  }
}

const STATUS_CONFIG: Record<CeremonyStatus, { label: string; cls: string; stripe: string }> = {
  pending_payment: {
    label: 'ceremony.status_pending_payment',
    cls: 'bg-amber-100 text-amber-700',
    stripe: 'bg-amber-400',
  },
  published: {
    label: 'ceremony.status_published',
    cls: 'bg-amber-100 text-primary',
    stripe: 'bg-primary',
  },
  closed: {
    label: 'ceremony.status_closed',
    cls: 'bg-blue-100 text-blue-600',
    stripe: 'bg-blue-400',
  },
  archived: {
    label: 'ceremony.status_archived',
    cls: 'bg-slate-100 text-slate-500',
    stripe: 'bg-gray-300',
  },
  // Muted, not red. An expired ceremony is inert, not broken: the host never
  // paid the setup fee, so nothing was charged and no guest ever gifted. Red
  // reads as «something went wrong, act now» — there is nothing left to act on.
  expired: {
    label: 'ceremony.status_expired',
    cls: 'bg-slate-100 text-slate-500',
    stripe: 'bg-slate-300',
  },
  draft: {
    label: 'ceremony.status_draft',
    cls: 'bg-gray-100 text-gray-500',
    stripe: 'bg-amber-400',
  },
  active: {
    label: 'ceremony.status_active',
    cls: 'bg-amber-100 text-primary',
    stripe: 'bg-primary',
  },
}

/** A ceremony the host started registering and never finished: the setup fee
 *  was never paid (so no gift could ever arrive) and the completion deadline
 *  has passed. The backend flips these to `expired` and already sorts them
 *  last; the list re-groups them so the boundary is visible rather than
 *  implied by colour alone. */
function isInactiveCeremony(item: CeremonyListItem): boolean {
  return item.status === 'expired'
}

// ─── ceremony card ────────────────────────────────────────────────────────────

function CeremonyCard({ item }: { item: CeremonyListItem }) {
  const { t } = useTranslation()
  const navigate = useNavigate()

  const statusCfg = STATUS_CONFIG[item.status] ?? STATUS_CONFIG.published
  const TypeIcon = ceremonyTypeIcon(item.ceremony_type_code)
  const inactive = isInactiveCeremony(item)

  return (
    <button
      onClick={() => navigate(`/ceremonies/${item.id}`)}
      className={`w-full text-right rounded-2xl overflow-hidden active:scale-[0.99] transition-transform ${
        inactive
          ? 'bg-slate-50 border border-dashed border-slate-200'
          : 'bg-white shadow-sm border border-gray-100'
      }`}
    >
      {/* colored top stripe by status */}
      <div className={`h-1 w-full ${statusCfg.stripe}`} />

      <div className="p-4">
        <div className="flex items-start justify-between gap-3">
          <div className="flex-1 min-w-0">
            {/* type badge + status */}
            <div className="flex items-center gap-2 mb-2 flex-wrap">
              <span
                className={`inline-flex items-center gap-1 text-xs rounded-full px-2.5 py-0.5 font-medium ${
                  inactive ? 'bg-slate-100 text-slate-500' : 'bg-gray-100 text-gray-600'
                }`}
              >
                <TypeIcon size={12} />
                {item.ceremony_type_name_fa}
              </span>
              <span
                className={`text-xs rounded-full px-2.5 py-0.5 font-medium ${statusCfg.cls}`}
              >
                {t(statusCfg.label)}
              </span>
            </div>

            {/* title */}
            <h3
              className={`text-base font-bold truncate ${
                inactive ? 'text-slate-500' : 'text-gray-900'
              }`}
            >
              {item.display_name}
            </h3>

            {/* date */}
            <div
              className={`flex items-center gap-1.5 mt-1.5 text-xs ${
                inactive ? 'text-slate-400' : 'text-gray-500'
              }`}
            >
              <CalendarDays size={12} />
              <span>{toJalali(item.event_date)}</span>
            </div>

            {/* why it is down here — the status pill says «منقضی شده», this
                says what that cost the host, which is nothing. */}
            {inactive && (
              <p className="mt-2 text-xs text-slate-400 leading-relaxed">
                {t('ceremony.inactive_card_note')}
              </p>
            )}
          </div>

          {/* short code chip — only after publish (slug+short_code generated) */}
          {item.short_code && (
            <div className="flex-shrink-0 text-center">
              <div className="bg-gray-50 border border-gray-200 rounded-xl px-3 py-2">
                <p className="text-[10px] text-gray-400 leading-none mb-0.5">
                  {t('ceremony.short_code_label')}
                </p>
                <p className="text-sm font-black text-gray-700 font-mono tracking-widest">
                  {item.short_code}
                </p>
              </div>
            </div>
          )}
        </div>

        {/* gift stats — the amount is rendered exactly as «پرداخت‌های من» renders
            one, same <Money withUnit> and same type slot, so a host reads the
            same figure the same way on both pages. */}
        {item.gift_count > 0 && (
          <div className="flex items-center justify-between gap-3 mt-3 pt-3 border-t border-gray-50">
            <span className="flex items-center gap-1.5 text-xs text-gray-400">
              <Gift size={12} />
              {t('ceremony.gift_count', { giftCount: formatNumber(item.gift_count) })}
            </span>
            <Money
              rials={item.total_gifts_amount}
              withUnit
              className="text-xs font-bold text-gray-900 tabular-nums"
            />
          </div>
        )}
      </div>
    </button>
  )
}

// ─── inactive-group separator ─────────────────────────────────────────────────

function InactiveSectionHeader() {
  const { t } = useTranslation()

  return (
    <div className="flex items-center gap-3 pt-4 pb-1">
      <div className="h-px flex-1 bg-slate-200" />
      <div className="text-center">
        <p className="text-xs font-bold text-slate-500">{t('ceremony.inactive_section_title')}</p>
        <p className="text-[11px] text-slate-400 mt-0.5">{t('ceremony.inactive_section_hint')}</p>
      </div>
      <div className="h-px flex-1 bg-slate-200" />
    </div>
  )
}

// ─── empty state ──────────────────────────────────────────────────────────────

function CeremoniesEmpty() {
  const { t } = useTranslation()
  const navigate = useNavigate()

  return (
    <EmptyState
      variant="page"
      Icon={CalendarDays}
      title={t('ceremony.empty_title')}
      description={t('ceremony.empty_desc')}
      action={{ label: t('ceremony.empty_cta'), onClick: () => navigate('/ceremonies/new') }}
    />
  )
}

// ─── main ──────────────────────────────────────────────────────────────────────

export default function CeremoniesPage() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const { user } = useAuthContext()
  const [searchParams, setSearchParams] = useSearchParams()
  const setupParam = searchParams.get('setup')
  const setupCode = searchParams.get('code')
  const setupToastShown = useRef(false)

  const { data: ceremonies = [], isLoading } = useQuery<CeremonyListItem[]>({
    queryKey: ['ceremony', 'list'],
    queryFn: () =>
      publicApi
        .get<CeremonyListPageOut>('/ceremonies')
        .then(r => r.data.items),
    enabled: !!user,
  })

  // The backend already returns abandoned registrations last (ordered in SQL so
  // the rule survives pagination). Partitioning again here is not a re-sort —
  // it is what lets the two groups be separated by a header instead of running
  // together as one undifferentiated list.
  const liveCeremonies = ceremonies.filter(c => !isInactiveCeremony(c))
  const inactiveCeremonies = ceremonies.filter(isInactiveCeremony)

  // Handle gateway-return when callback couldn't identify the ceremony.
  useEffect(() => {
    if (!setupParam || setupToastShown.current) return
    setupToastShown.current = true
    if (setupParam === 'failed') {
      const reason = setupCode ? ` (${setupCode})` : ''
      toast.error(`${t('ceremony.wizard.setup_failed_title')}${reason}`)
    }
    const next = new URLSearchParams(searchParams)
    next.delete('setup')
    next.delete('code')
    setSearchParams(next, { replace: true })
  }, [setupParam, setupCode, searchParams, setSearchParams, t])

  return (
    <div className="min-h-dvh pb-24 bg-paper" dir="rtl">
      {/* header */}
      <header className="sticky top-0 z-10 bg-white border-b border-gray-100 px-4 py-3 grid grid-cols-3 items-center">
        <AccountMenu />
        <h1 className="text-base font-bold text-gray-900 text-center truncate">{t('ceremony.list_title')}</h1>
        <div className="flex justify-end">
          <button
            onClick={() => navigate('/ceremonies/new')}
            className="w-9 h-9 flex items-center justify-center bg-primary rounded-xl text-primary-fg active:scale-95 transition-transform"
            aria-label={t('dashboard.new_ceremony')}
          >
            <Plus size={18} />
          </button>
        </div>
      </header>

      <main className="max-w-lg mx-auto px-4 py-5">
        {isLoading ? (
          <div className="flex justify-center py-16">
            <Loader2 size={28} className="text-primary animate-spin" />
          </div>
        ) : ceremonies.length === 0 ? (
          <CeremoniesEmpty />
        ) : (
          <div className="space-y-3">
            {liveCeremonies.map(item => (
              <CeremonyCard key={item.id} item={item} />
            ))}

            {inactiveCeremonies.length > 0 && (
              <>
                {liveCeremonies.length > 0 && <InactiveSectionHeader />}
                {inactiveCeremonies.map(item => (
                  <CeremonyCard key={item.id} item={item} />
                ))}
              </>
            )}
          </div>
        )}
      </main>

      {/* FAB — only shown when there are ceremonies */}
      {ceremonies.length > 0 && !isLoading && (
        <button
          onClick={() => navigate('/ceremonies/new')}
          className="fixed bottom-[calc(env(safe-area-inset-bottom)+5rem)] left-1/2 -translate-x-1/2 z-30 flex items-center gap-2 bg-primary text-primary-fg font-bold text-sm rounded-full px-6 py-3.5 shadow-lg active:scale-95 transition-transform"
        >
          <Plus size={16} />
          {t('dashboard.new_ceremony')}
        </button>
      )}
    </div>
  )
}
