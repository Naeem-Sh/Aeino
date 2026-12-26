import { useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate, useParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { saveAs } from 'file-saver'
import { toast } from 'sonner'
import {
  ArrowRight,
  Download,
  Gift,
  Loader2,
  Search,
} from 'lucide-react'

import { dashboardApi, publicApi } from '@api/client'
import { mapBackendError } from '@api/errors'
import type { CeremonyDetail } from '@shared/types/ceremony'
import {
  formatNumber,
  formatToman,
  formatTomanInWords,
} from '@shared/utils/format'
import type { GiftListOut } from '@shared/types/gift'
import Money from '@shared/ui/Money'
import EmptyState from '@shared/ui/EmptyState'
import GiftTable from '@dashboard/components/GiftTable'
import GiftListPdfDocument from '@dashboard/components/GiftListPdfDocument'

// ─── main ──────────────────────────────────────────────────────────────────────

export default function GiftListPage() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const { id: idParam } = useParams<{ id: string }>()
  const id = Number(idParam)

  const [search, setSearch] = useState('')
  const [exporting, setExporting] = useState(false)
  const pdfNodeRef = useRef<HTMLDivElement>(null)

  const { data: ceremony } = useQuery<CeremonyDetail>({
    queryKey: ['ceremony', 'detail', id],
    queryFn: () =>
      publicApi.get<CeremonyDetail>('/ceremonies/detail', { params: { id } }).then(r => r.data),
    enabled: !!id,
  })

  const { data, isLoading } = useQuery<GiftListOut>({
    queryKey: ['gift', 'list', { ceremonyId: id }],
    queryFn: () =>
      dashboardApi
        .get<GiftListOut>('/gifts', { params: { ceremony_id: id } })
        .then(r => r.data),
    enabled: !!id,
    staleTime: 0,
    refetchOnMount: 'always',
  })

  // A pending/failed/refunded gift is nothing the host needs to act on or
  // reconcile against — it never reaches their balance, so this list (and
  // its PDF export) only ever shows completed payments. No tab to switch
  // this back on: there is only one category left to show.
  const gifts = useMemo(() => (data?.items ?? []).filter(g => g.status === 'paid'), [data])

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase()
    if (!q) return gifts
    // Search the displayed name only — matching a hidden payer name would
    // return rows that look unrelated to the query.
    return gifts.filter(g => (g.honoree_name ?? '').toLowerCase().includes(q))
  }, [gifts, search])

  // A ceremony still collecting gifts has no "final" total to hand out — the
  // button stays disabled (with an explanatory hint) until the backend's own
  // status says the window has ended (ADR 0028). This mirrors the source of
  // truth `assert_export_allowed` uses server-side; it is not a client-side
  // date computation.
  const canExportGifts = ceremony?.status === 'closed' || ceremony?.status === 'archived'

  // Same download technique as the single-gift receipt: rasterize a live,
  // off-screen DOM node (html2canvas) into a paginated PDF (jsPDF), imported
  // on click so the cost is paid only when a host actually presses the button.
  async function handleExport() {
    if (exporting || gifts.length === 0) return
    const node = pdfNodeRef.current
    if (!node) return
    setExporting(true)
    try {
      // Defense in depth: the button is already gated on `canExportGifts`,
      // but that reads a possibly-stale ceremony fetch. This re-checks against
      // the live backend rule right before generating anything, so a window
      // that closes between page load and the click is still caught.
      await dashboardApi.get<GiftListOut>('/gifts', {
        params: { ceremony_id: id, purpose: 'export' },
      })
    } catch (err) {
      toast.error(mapBackendError(err, t))
      setExporting(false)
      return
    }
    try {
      const { renderNodeToPdf } = await import('@shared/utils/domToPdf')
      const blob = await renderNodeToPdf(node, t('gift.pdf_title'), { paperSize: 'a4' })
      saveAs(blob, `gifts-${ceremony?.display_name ?? id}.pdf`)
    } catch {
      toast.error(t('gift.pdf_download_failed'))
    } finally {
      setExporting(false)
    }
  }

  return (
    <div className="min-h-dvh pb-24 bg-paper" dir="rtl">
      <header className="sticky top-0 z-10 bg-white border-b border-gray-100 px-4 py-3 flex items-center gap-3">
        <button
          onClick={() => navigate(`/ceremonies/${id}`)}
          className="w-9 h-9 flex items-center justify-center rounded-xl hover:bg-gray-100 transition-colors"
          aria-label={t('buttons.back')}
        >
          <ArrowRight size={18} className="text-gray-600" />
        </button>
        <div className="flex-1 min-w-0">
          <h1 className="text-sm font-bold text-gray-900">{t('gift.host_list_title')}</h1>
          {ceremony && (
            <p className="text-xs text-gray-400 truncate">{ceremony.display_name}</p>
          )}
        </div>
      </header>

      {/* Off-screen — captured by `handleExport` via `pdfNodeRef`, never shown
          to the user. `left: -10000px` used to render the whole card inline
          at the top of the page on iOS Safari (position:fixed at that
          magnitude of offset is not reliable there) — a 0×0 `overflow:hidden`
          wrapper "fixes" the visibility but was verified (html2canvas test
          harness) to make html2canvas capture a zero-size canvas instead, so
          neither extreme is safe. -3000px clears any real viewport/layout
          width many times over without approaching whatever limit the huge
          offset was hitting. */}
      <div className="fixed top-0" style={{ left: -3000 }} aria-hidden="true">
        <GiftListPdfDocument
          ref={pdfNodeRef}
          ceremonyTitle={ceremony?.display_name ?? String(id)}
          hostName={ceremony?.host_name ?? null}
          eventDate={ceremony?.event_date ?? null}
          gifts={gifts}
          totalPaidAmountRial={data?.total_paid_amount ?? 0}
          totalCount={gifts.length}
        />
      </div>

      <main className="max-w-lg mx-auto px-4 py-5 space-y-4">
        {isLoading ? (
          <div className="flex justify-center py-16">
            <Loader2 size={28} className="text-primary animate-spin" />
          </div>
        ) : (
          <>
            {/* Action bar — same structure as the single-gift receipt's own
                action bar (`GiftReceiptPage#receipt-actions`): a dedicated row
                above the card, not a button squeezed into the sticky header. */}
            {gifts.length > 0 && (
              <div className="flex justify-end">
                <button
                  onClick={handleExport}
                  disabled={exporting || !canExportGifts}
                  title={canExportGifts ? undefined : t('gift.download_locked_hint')}
                  className="flex items-center gap-2 bg-primary text-primary-fg text-sm font-semibold px-4 py-2 rounded-xl active:scale-95 transition-transform disabled:opacity-60 disabled:cursor-not-allowed"
                  aria-label={t('gift.export_pdf')}
                >
                  {exporting
                    ? <Loader2 size={16} className="animate-spin" />
                    : <Download size={16} />
                  }
                  {exporting ? t('gift.pdf_download_preparing') : t('gift.export_pdf')}
                </button>
              </div>
            )}

            {/* stats */}
            <div className="grid grid-cols-2 gap-3">
              <div className="bg-gradient-to-b from-primary to-accent rounded-2xl p-4 text-primary-fg text-center">
                <p className="text-xs text-primary-fg/70 mb-1">{t('gift.stats_total_paid')}</p>
                <p className="text-xl font-black tabular-nums" dir="ltr">
                  <Money rials={data?.total_paid_amount ?? 0} />
                </p>
                <p className="text-[10px] text-primary-fg/60 mt-0.5">{t('gift.toman_unit')}</p>
              </div>
              <div className="bg-white rounded-2xl p-4 text-center border border-gray-100">
                <p className="text-xs text-gray-400 mb-1">{t('gift.stats_paid_count')}</p>
                <p className="text-xl font-black text-gray-800 tabular-nums">
                  {formatNumber(gifts.length)}
                </p>
                <p className="text-[10px] text-gray-400 mt-0.5">{t('gift.summary_count_unit')}</p>
              </div>
            </div>

            {/* search */}
            <div className="relative">
              <Search
                size={14}
                className="absolute right-3 top-1/2 -translate-y-1/2 text-gray-400 pointer-events-none"
              />
              <input
                type="search"
                value={search}
                onChange={e => setSearch(e.target.value)}
                placeholder={t('gift.search_placeholder')}
                className="w-full bg-white border border-gray-200 rounded-xl pr-9 pl-4 py-2.5 text-sm text-gray-700 placeholder-gray-400 focus:outline-none focus:ring-2 focus:ring-primary focus:border-transparent"
              />
            </div>

            {/* footer summary */}
            {gifts.length > 0 && (
              <p
                className="text-xs text-gray-400 text-center"
                title={formatTomanInWords(data?.total_paid_amount ?? 0) || undefined}
              >
                {formatNumber(gifts.length)}
                {' '}
                {t('gift.summary_count_unit')}
                {' — '}
                {t('gift.summary_total_with_amount', { amount: formatToman(data?.total_paid_amount ?? 0) })}
              </p>
            )}

            {/* Explains the disabled download button — a bare `title` attribute
                is not discoverable on a touch device with no hover state. */}
            {gifts.length > 0 && !canExportGifts && (
              <p className="text-xs text-amber-600 bg-amber-50 border border-amber-200 rounded-xl px-3 py-2 text-center">
                {t('gift.download_locked_hint')}
              </p>
            )}

            {/* list */}
            {filtered.length === 0 ? (
              <div className="bg-white rounded-2xl border border-gray-100">
                {gifts.length === 0 ? (
                  <EmptyState
                    Icon={Gift}
                    title={t('gift.host_list_empty')}
                    description={t('gift.host_list_empty_desc')}
                  />
                ) : (
                  <EmptyState Icon={Search} title={t('gift.no_results')} />
                )}
              </div>
            ) : (
              <GiftTable items={filtered} />
            )}
          </>
        )}
      </main>
    </div>
  )
}