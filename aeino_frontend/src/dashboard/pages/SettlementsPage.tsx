import { useTranslation } from 'react-i18next'
import { useNavigate, useParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { ArrowRight, Banknote, Loader2 } from 'lucide-react'

import { dashboardApi, publicApi } from '@api/client'
import { formatJalaliDate } from '@shared/utils/format'
import type { CeremonyDetail } from '@shared/types/ceremony'
import type { SettlementListItem, SettlementStatus } from '@shared/types/settlement'
import Money from '@shared/ui/Money'



const STATUS_STYLES: Record<SettlementStatus, string> = {
  requested: 'bg-blue-50 text-blue-700',
  processing: 'bg-amber-50 text-amber-700',
  paid: 'bg-amber-50 text-primary',
  failed: 'bg-red-50 text-red-600',
}

function SettlementCard({ item }: { item: SettlementListItem }) {
  const { t } = useTranslation()

  return (
    <div className="bg-white rounded-2xl p-4 border border-gray-100 shadow-sm space-y-3">
      <div className="flex items-center justify-between">
        <span
          className={`text-xs font-medium rounded-full px-2.5 py-0.5 ${STATUS_STYLES[item.status]}`}
        >
          {t(`settlement.status_${item.status}`)}
        </span>
        <div dir="ltr" className="flex items-baseline gap-1">
          <span className="text-base font-black text-gray-800 tabular-nums">
            <Money rials={item.amount} />
          </span>
          <span className="text-xs text-gray-400">{t('settlement.toman_unit')}</span>
        </div>
      </div>

      <div className="flex items-center justify-between text-xs text-gray-500">
        <span>{t('settlement.date_label')}</span>
        <span>{formatJalaliDate(item.created_at)}</span>
      </div>

      <div className="flex items-center justify-between text-xs text-gray-500">
        <span>{t('settlement.iban_label')}</span>
        <span dir="ltr" className="font-mono truncate max-w-[60%]">
          {item.iban_snapshot}
        </span>
      </div>

      {item.status === 'paid' && item.paid_at && (
        <div className="flex items-center justify-between text-xs text-primary border-t border-gray-50 pt-2">
          <span>{t('settlement.paid_at_label')}</span>
          <span>{formatJalaliDate(item.paid_at)}</span>
        </div>
      )}

      {item.status === 'failed' && item.failure_reason && (
        <p className="text-xs text-red-600 border-t border-gray-50 pt-2">
          {item.failure_reason}
        </p>
      )}
    </div>
  )
}

export default function SettlementsPage() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const { id: idParam } = useParams<{ id: string }>()
  const ceremonyId = Number(idParam)

  const { data: ceremony } = useQuery<CeremonyDetail>({
    queryKey: ['ceremony', 'detail', ceremonyId],
    queryFn: () =>
      publicApi
        .get<CeremonyDetail>('/ceremonies/detail', { params: { id: ceremonyId } })
        .then(r => r.data),
    enabled: !!ceremonyId,
  })

  const { data: settlements = [], isLoading } = useQuery<SettlementListItem[]>({
    queryKey: ['settlement', 'list', { ceremonyId }],
    queryFn: () =>
      dashboardApi
        .get<SettlementListItem[]>('/settlements', { params: { ceremony_id: ceremonyId } })
        .then(r => r.data),
    enabled: !!ceremonyId,
    staleTime: 0,
    refetchOnMount: 'always',
  })

  return (
    <div className="min-h-dvh pb-24 bg-paper" dir="rtl">
      <header className="sticky top-0 z-10 bg-white border-b border-gray-100 px-4 py-3 flex items-center gap-3">
        <button
          onClick={() => navigate(`/ceremonies/${ceremonyId}`)}
          className="w-9 h-9 flex items-center justify-center rounded-xl hover:bg-gray-100 transition-colors"
          aria-label={t('buttons.back')}
        >
          <ArrowRight size={18} className="text-gray-600" />
        </button>
        <div className="flex-1 min-w-0">
          <h1 className="text-sm font-bold text-gray-900">{t('settlement.list_title')}</h1>
          {ceremony && (
            <p className="text-xs text-gray-400 truncate">{ceremony.display_name}</p>
          )}
        </div>
      </header>

      <main className="max-w-lg mx-auto px-4 py-5 space-y-3">
        {isLoading ? (
          <div className="flex justify-center py-16">
            <Loader2 size={28} className="text-primary animate-spin" />
          </div>
        ) : settlements.length === 0 ? (
          <div className="bg-white rounded-2xl border border-gray-100 p-10 text-center">
            <Banknote size={36} className="text-gray-300 mx-auto mb-3" />
            <p className="text-sm text-gray-500">{t('settlement.list_empty')}</p>
          </div>
        ) : (
          settlements.map(s => <SettlementCard key={s.id} item={s} />)
        )}
      </main>
    </div>
  )
}
