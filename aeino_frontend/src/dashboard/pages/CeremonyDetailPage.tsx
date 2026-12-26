import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { saveAs } from 'file-saver'
import {
  AlertTriangle,
  Archive,
  ArrowLeft,
  ArrowRight,
  CalendarDays,
  CheckCircle2,
  Copy,
  Download,
  ExternalLink,
  Gift,
  Loader2,
  MapPin,
  QrCode,
  Radio,
  Send,
  Share2,
  Wallet,
  X,
  XCircle,
} from 'lucide-react'
import { toast } from 'sonner'

import { dashboardApi, publicApi } from '@api/client'
import { mapBackendError } from '@api/errors'
import type {
  CeremonyDetail,
  CeremonyDraftResumeOut,
  CeremonySetupPaymentRetryOut,
  RenderedMessageOut,
} from '@shared/types/ceremony'
import type { GiftListItem, GiftListOut } from '@shared/types/gift'
import MapPicker from '@shared/ui/MapPicker'
import { neshanMapUrl } from '@shared/utils/mapsUrl'
import QrShareModal from '@dashboard/components/QrShareModal'
import AgreementAcceptedSection from '@dashboard/components/AgreementAcceptedSection'
import GiftTable from '@dashboard/components/GiftTable'
import GiftListPdfDocument from '@dashboard/components/GiftListPdfDocument'
import { useRealtimeCeremony } from '@dashboard/hooks/useRealtimeCeremony'
import { copyToClipboard } from '@shared/utils/clipboard'
import { formatNumber } from '@shared/utils/format'
import Money from '@shared/ui/Money'
import GiftWindowNotice from '@shared/ui/GiftWindowNotice'

function toJalali(isoDate: string): string {
  try {
    const datePart = isoDate.split('T')[0]
    const [y, m, d] = (datePart ?? '').split('-').map(Number)
    if (y === undefined || m === undefined || d === undefined) return isoDate
    return new Intl.DateTimeFormat('fa-IR', {
      calendar: 'persian',
      year: 'numeric',
      month: 'long',
      day: 'numeric',
    }).format(new Date(y, m - 1, d))
  } catch {
    return isoDate
  }
}

export default function CeremonyDetailPage() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const { id: idParam } = useParams<{ id: string }>()
  const [searchParams, setSearchParams] = useSearchParams()
  const id = Number(idParam)
  const queryClient = useQueryClient()
  const setupParam = searchParams.get('setup')
  const setupCode = searchParams.get('code')
  const setupToastShown = useRef(false)

  const {
    data: ceremony,
    isLoading: ceremonyLoading,
    isError,
  } = useQuery<CeremonyDetail>({
    queryKey: ['ceremony', 'detail', id],
    queryFn: () =>
      publicApi.get<CeremonyDetail>('/ceremonies/detail', { params: { id } }).then(r => r.data),
    enabled: !!id,
  })

  const status = ceremony?.status
  const isPending = status === 'pending_payment'
  const isExpired = status === 'expired'
  // `active` is the legacy spelling of `published` on pre-ADR-0020 rows; it is
  // still in `CeremonyStatus`, so treat it the same or those hosts get the
  // stripped-down page this component used to show every closed ceremony.
  const isPublished = status === 'published' || status === 'active'
  const isArchived = status === 'archived'

  // A ceremony that reached the guest-facing stage owns a gift ledger, a
  // settlement balance and a signed agreement — and the host needs all three
  // *after* the gift window shuts far more than during it (that is when they
  // reconcile and withdraw). Gating those panels on `published` alone left a
  // host with a closed ceremony looking at a date and nothing else.
  const hasLedger = isPublished || status === 'closed' || isArchived

  // Backend returns a paginated envelope (`GiftListOut`), not a raw array —
  // typing the query as `GiftListItem[]` silently treated the envelope as an
  // array and blew up the first `.filter()` call with "filter is not a
  // function". Unwrap to `items` here so the rest of the component continues
  // to treat `gifts` as the array it expects.
  const { data: giftsData, isLoading: giftsLoading } = useQuery<GiftListOut>({
    queryKey: ['gift', 'list', { ceremonyId: id }],
    queryFn: () =>
      dashboardApi
        .get<GiftListOut>('/gifts', { params: { ceremony_id: id } })
        .then(r => r.data),
    enabled: !!id && hasLedger,
    staleTime: 0,
    refetchOnMount: 'always',
  })
  // Pending/failed/refunded gifts are nothing the host needs to act on or
  // reconcile against, so this preview (and the full list it links to) only
  // ever shows completed payments — see the same filter in `GiftListPage`.
  const gifts: GiftListItem[] = (giftsData?.items ?? []).filter(g => g.status === 'paid')

  const { isLive } = useRealtimeCeremony(isPublished ? id : null)


  const { data: stats } = useQuery<{ total_amount_rial: number; gift_count: number }>({
    queryKey: ['ceremony', 'stats', id],
    queryFn: () =>
      dashboardApi
        .get<{ total_amount_rial: number; gift_count: number }>('/ceremonies/stats', {
          params: { id },
        })
        .then(r => r.data),
    enabled: !!id && hasLedger,
    staleTime: 0,
    refetchOnMount: 'always',
  })


  // surface the gateway-return banner once, then strip the query so refresh
  // doesn't replay the toast.
  useEffect(() => {
    if (!setupParam || setupToastShown.current) return
    setupToastShown.current = true
    if (setupParam === 'paid') {
      toast.success(t('ceremony.wizard.setup_success_title'))
    } else if (setupParam === 'failed') {
      const reason = setupCode ? ` (${setupCode})` : ''
      toast.error(`${t('ceremony.wizard.setup_failed_title')}${reason}`)
    }
    const next = new URLSearchParams(searchParams)
    next.delete('setup')
    next.delete('code')
    next.delete('slug')
    setSearchParams(next, { replace: true })
  }, [setupParam, setupCode, searchParams, setSearchParams, t])


  // A pending ceremony splits into two very different situations, and the page
  // used to treat them as one: an agreement was accepted and only the payment
  // failed (retry straight to the gateway), versus the host walked away before
  // signing anything (nothing to retry — they have to finish step 3). Firing
  // retry_payment at the second case answered «this ceremony's status is not
  // eligible for payment», which is both wrong and a dead end. The draft read
  // tells the two apart.
  const { data: draft } = useQuery<CeremonyDraftResumeOut>({
    queryKey: ['ceremony', 'draft', id],
    queryFn: () =>
      dashboardApi
        .get<CeremonyDraftResumeOut>('/ceremonies/wizard/draft', { params: { id } })
        .then((r) => r.data),
    enabled: !!id && isPending,
    staleTime: 0,
    retry: 0,
  })
  const canRetryPayment = draft?.legal_terms_accepted === true

  const retryMutation = useMutation({
    mutationFn: () =>
      dashboardApi
        .post<CeremonySetupPaymentRetryOut>(
          `/ceremonies/retry_payment?id=${id}`,
        )
        .then((r) => r.data),
    onSuccess: (data) => {
      window.location.href = data.payment_url
    },
    onError: (err) => {
      toast.error(mapBackendError(err, t))
    },
  })

  const [cancelOpen, setCancelOpen] = useState(false)
  const cancelMutation = useMutation({
    mutationFn: () =>
      dashboardApi.post<CeremonyDetail>(`/ceremonies/cancel?id=${id}`).then((r) => r.data),
    onSuccess: () => {
      setCancelOpen(false)
      toast.success(t('ceremony.wizard.cancel_success'))
      void queryClient.invalidateQueries({ queryKey: ['ceremony', 'detail', id] })
      void queryClient.invalidateQueries({ queryKey: ['ceremony', 'list'] })
    },
    onError: (err) => {
      toast.error(mapBackendError(err, t))
    },
  })

  // Show the published-confirmation card + invitation-offer card the first
  // time the user lands on this page after paying the setup fee. The flag
  // sticks around even after `setup=paid` is stripped from the URL by the
  // toast effect above, so the cards survive the redirect cleanup.
  const [postPublishCardsVisible, setPostPublishCardsVisible] = useState(
    () => setupParam === 'paid',
  )

  const publishedMsgQuery = useQuery<RenderedMessageOut>({
    queryKey: ['notification', 'rendered-message', 'ceremony.published.host', id],
    queryFn: () =>
      publicApi
        .get<RenderedMessageOut>('/notifications/rendered-message', {
          params: {
            trigger_code: 'ceremony.published.host',
            ceremony_id: id,
          },
        })
        .then((r) => r.data),
    enabled: !!id && postPublishCardsVisible,
    staleTime: 5 * 60_000,
    retry: 0,
  })

  // Same PDF download as the full gift-list page (`GiftListPage.tsx`) — this
  // page already fetches the whole `giftsData` envelope to compute totals, it
  // just renders the first 3 rows, so no extra request is needed to export
  // the full list from here too.
  const pdfNodeRef = useRef<HTMLDivElement>(null)
  const [exportingGifts, setExportingGifts] = useState(false)

  // A ceremony still collecting gifts has no "final" total to hand out — see
  // the matching gate in `GiftListPage`, which this preview's download button
  // must agree with.
  const canExportGifts = ceremony?.status === 'closed' || ceremony?.status === 'archived'

  async function handleExportGifts() {
    if (exportingGifts || gifts.length === 0) return
    const node = pdfNodeRef.current
    if (!node) return
    setExportingGifts(true)
    try {
      // Defense in depth — see the matching comment in `GiftListPage`.
      await dashboardApi.get<GiftListOut>('/gifts', {
        params: { ceremony_id: id, purpose: 'export' },
      })
    } catch (err) {
      toast.error(mapBackendError(err, t))
      setExportingGifts(false)
      return
    }
    try {
      const { renderNodeToPdf } = await import('@shared/utils/domToPdf')
      const blob = await renderNodeToPdf(node, t('gift.pdf_title'), { paperSize: 'a4' })
      saveAs(blob, `gifts-${ceremony?.display_name ?? id}.pdf`)
    } catch {
      toast.error(t('gift.pdf_download_failed'))
    } finally {
      setExportingGifts(false)
    }
  }

  const [copied, setCopied] = useState(false)
  const [qrOpen, setQrOpen] = useState(false)
  const copyShortCode = async () => {
    if (!ceremony?.short_code) return
    const ok = await copyToClipboard(ceremony.short_code)
    if (ok) {
      setCopied(true)
      toast.success(t('ceremony.short_code_copied'))
      setTimeout(() => setCopied(false), 1500)
    } else {
      toast.error(t('errors.copy_failed'))
    }
  }

  if (ceremonyLoading) {
    return (
      <div className="min-h-dvh pb-24 flex items-center justify-center bg-paper">
        <Loader2 size={32} className="text-primary animate-spin" />
      </div>
    )
  }

  if (isError || !ceremony) {
    return (
      <div className="min-h-dvh pb-24 flex flex-col bg-paper" dir="rtl">
        <main className="flex-1 flex items-center justify-center px-6">
          <div className="text-center">
            <p className="text-sm text-gray-500 mb-4">{t('errors.ceremony.not_found')}</p>
            <button
              onClick={() => navigate('/ceremonies')}
              className="inline-flex items-center gap-1.5 text-sm text-primary font-bold"
            >
              <ArrowRight size={15} />
              {t('ceremony.back_to_list')}
            </button>
          </div>
        </main>
      </div>
    )
  }

  // Backend already computes the paid-only sum server-side; prefer that over
  // re-summing in the browser so the dashboard total matches the value the
  // settlement / accounting modules see.
  const totalRials = giftsData?.total_paid_amount ?? 0

  return (
    <div className="min-h-dvh pb-24 bg-paper" dir="rtl">
      <header className="sticky top-0 z-10 bg-white border-b border-gray-100 px-4 py-3 flex items-center gap-3">
        <button
          onClick={() => navigate('/ceremonies')}
          className="w-9 h-9 flex items-center justify-center rounded-xl hover:bg-gray-100"
          aria-label={t('buttons.back')}
        >
          <ArrowRight size={18} className="text-gray-600" />
        </button>
        <h1 className="text-base font-bold text-gray-900 truncate flex-1">{ceremony.display_name}</h1>
        {isLive && (
          <span
            className="flex items-center gap-1 bg-amber-50 text-primary text-[10px] font-bold rounded-full px-2 py-0.5"
            title={t('realtime.live_hint')}
          >
            <Radio size={10} className="animate-pulse" />
            {t('realtime.live_badge')}
          </span>
        )}
      </header>

      <main className="max-w-lg mx-auto px-4 py-5 space-y-4">
        {/* Gift window (ADR 0028). Sits at the very top: a host arriving to
            find their ceremony closed needs the reason before anything else,
            and one that is still open needs to know the deadline is coming
            while they can still act on it. */}
        {ceremony && (
          <GiftWindowNotice
            status={ceremony.status}
            giftsCloseAt={ceremony.gifts_close_at}
            closedReason={ceremony.closed_reason}
          />
        )}

        {/* status banner — pending or expired */}
        {isPending && (
          <div className="bg-amber-50 border border-amber-200 rounded-2xl p-4 space-y-3">
            <div className="flex items-start gap-2.5">
              <AlertTriangle size={18} className="text-amber-600 flex-shrink-0 mt-0.5" />
              <p className="text-sm text-amber-800 leading-relaxed">
                {canRetryPayment
                  ? t('ceremony.wizard.pending_payment_banner')
                  : t('ceremony.wizard.pending_incomplete_banner')}
              </p>
            </div>
            {canRetryPayment ? (
              <button
                onClick={() => retryMutation.mutate()}
                disabled={retryMutation.isPending}
                className="w-full flex items-center justify-center gap-2 bg-amber-600 text-white font-bold text-sm rounded-xl py-3 disabled:opacity-60 active:scale-[0.98] transition-transform"
              >
                {retryMutation.isPending ? (
                  <Loader2 size={16} className="animate-spin" />
                ) : (
                  <>
                    <Wallet size={16} />
                    {t('ceremony.wizard.complete_payment')}
                  </>
                )}
              </button>
            ) : (
              <button
                onClick={() => navigate(`/ceremonies/new?resume=${id}`)}
                className="w-full flex items-center justify-center gap-2 bg-amber-600 text-white font-bold text-sm rounded-xl py-3 active:scale-[0.98] transition-transform"
              >
                <ArrowLeft size={16} />
                {t('ceremony.wizard.resume_registration')}
              </button>
            )}
            {/* The escape hatch this page never had. Without it an abandoned
                draft holds the beneficiary's national ID against the duplicate
                cap until the TTL sweep runs, and the host has no way to
                register that person again in the meantime. */}
            <button
              onClick={() => setCancelOpen(true)}
              className="w-full text-center text-xs font-bold text-amber-700 underline underline-offset-4 py-1"
            >
              {t('ceremony.wizard.cancel_registration')}
            </button>
          </div>
        )}

        {cancelOpen && (
          <div
            className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 px-4"
            onClick={() => setCancelOpen(false)}
          >
            <div
              role="dialog"
              aria-modal="true"
              aria-labelledby="cancel-registration-title"
              className="w-full max-w-sm bg-white rounded-3xl p-6 space-y-4"
              onClick={(e) => e.stopPropagation()}
              dir="rtl"
            >
              <div className="flex items-start gap-3">
                <span className="w-10 h-10 rounded-2xl bg-amber-50 flex items-center justify-center flex-shrink-0">
                  <AlertTriangle size={19} className="text-amber-500" />
                </span>
                <div className="min-w-0">
                  <h2
                    id="cancel-registration-title"
                    className="text-base font-bold text-gray-900"
                  >
                    {t('ceremony.wizard.cancel_title')}
                  </h2>
                  <p className="mt-1 text-xs text-gray-500 leading-relaxed">
                    {t('ceremony.wizard.cancel_confirm')}
                  </p>
                </div>
              </div>
              <div className="flex gap-2">
                <button
                  onClick={() => setCancelOpen(false)}
                  disabled={cancelMutation.isPending}
                  className="flex-1 bg-primary text-primary-fg text-sm font-bold rounded-xl py-3 disabled:opacity-60 active:scale-[0.98] transition-transform"
                >
                  {t('buttons.cancel')}
                </button>
                <button
                  onClick={() => cancelMutation.mutate()}
                  disabled={cancelMutation.isPending}
                  className="flex-1 flex items-center justify-center gap-2 border border-red-200 text-red-600 text-sm font-bold rounded-xl py-3 hover:bg-red-50 disabled:opacity-60 transition-colors"
                >
                  {cancelMutation.isPending && (
                    <Loader2 size={15} className="animate-spin" />
                  )}
                  {t('ceremony.wizard.cancel_confirm_cta')}
                </button>
              </div>
            </div>
          </div>
        )}

        {/* Muted, not red — matches how the list renders an expired ceremony.
            Nothing was charged and no gift exists, so this is an inert record,
            not a failure the host has to answer for. */}
        {isExpired && (
          <div className="bg-slate-50 border border-slate-200 rounded-2xl p-4 flex items-start gap-2.5">
            <XCircle size={18} className="text-slate-500 flex-shrink-0 mt-0.5" />
            <p className="text-sm text-slate-600 leading-relaxed">
              {t('ceremony.wizard.expired_banner')}
            </p>
          </div>
        )}

        {/* Archived is read-only, not gone. GiftWindowNotice only speaks for
            `closed`, so without this an archived ceremony would explain
            nothing about why its actions have disappeared. */}
        {isArchived && (
          <div className="bg-slate-50 border border-slate-200 rounded-2xl p-4 flex items-start gap-2.5">
            <Archive size={18} className="text-slate-500 flex-shrink-0 mt-0.5" />
            <p className="text-sm text-slate-600 leading-relaxed">
              {t('ceremony.archived_banner')}
            </p>
          </div>
        )}

        {postPublishCardsVisible && isPublished && (
          <div className="bg-amber-50 border border-amber-200 rounded-2xl p-4">
            <div className="flex items-start gap-2.5">
              <CheckCircle2 size={18} className="text-primary flex-shrink-0 mt-0.5" />
              <div className="flex-1 min-w-0">
                <p className="text-sm font-bold text-ink">
                  {t('ceremony.wizard.setup_success_title')}
                </p>
                {publishedMsgQuery.data?.body ? (
                  <p className="text-xs text-ink mt-2 leading-relaxed whitespace-pre-wrap">
                    {publishedMsgQuery.data.body}
                  </p>
                ) : (
                  <p className="text-xs text-primary mt-1 leading-relaxed">
                    {t('ceremony.wizard.setup_success_body')}
                  </p>
                )}
              </div>
              <button
                onClick={() => setPostPublishCardsVisible(false)}
                className="text-primary hover:text-primary-dark text-xs font-bold"
                aria-label={t('buttons.close')}
              >
                <X size={14} />
              </button>
            </div>
          </div>
        )}

        {/* Primary action — share + totals lifted above meta/map so the
            host's "send the link to guests" loop is reachable without
            scrolling. Previously buried after meta + map + (often) post-
            publish welcome cards. */}
        {/* Share + QR are the one thing that genuinely stops at close: handing a
            guest a code that can no longer take a gift is worse than hiding it.
            The code itself stays on screen (read-only below) because it is how
            the host and support refer to the ceremony afterwards. */}
        {ceremony.short_code && (
          <div className="bg-white rounded-2xl p-4 border border-gray-100">
            <p className="text-xs text-gray-400 mb-2">
              {isPublished ? t('gift.share_code_hint') : t('ceremony.code_after_close_hint')}
            </p>
            <div className="flex items-center gap-2">
              <div className="flex-1 bg-gray-50 border border-gray-200 rounded-xl px-3 py-2.5 text-center">
                <p className="text-lg font-black text-gray-700 font-mono tracking-widest">
                  {ceremony.short_code}
                </p>
              </div>
              <button
                onClick={copyShortCode}
                className="w-11 h-11 flex items-center justify-center bg-primary text-primary-fg rounded-xl active:scale-95 transition-transform"
                aria-label={t('ceremony.short_code_copy')}
              >
                {copied ? <Share2 size={16} /> : <Copy size={16} />}
              </button>
              {isPublished && (
                <button
                  onClick={() => setQrOpen(true)}
                  className="w-11 h-11 flex items-center justify-center bg-white border-2 border-primary text-primary rounded-xl active:scale-95 transition-transform"
                  aria-label={t('ceremony.qr_open')}
                >
                  <QrCode size={16} />
                </button>
              )}
            </div>
          </div>
        )}

        {/* meta card — sits above the همیاری‌ها totals box so the when/where
            of the ceremony reads before its money summary. */}
        <div className="bg-white rounded-2xl p-4 border border-gray-100">
          <div className="flex items-center gap-2 text-sm text-gray-700 mb-2">
            <CalendarDays size={14} className="text-gray-400" />
            <span>{toJalali(ceremony.event_date)}</span>
          </div>
          {ceremony.location && (
            <div className="flex items-center gap-2 text-sm text-gray-700">
              <MapPin size={14} className="text-gray-400" />
              <span>{ceremony.location}</span>
            </div>
          )}
        </div>

        {hasLedger && (
          <div className="bg-gradient-to-b from-primary to-accent rounded-2xl p-5 text-center text-white">
            <p className="text-xs text-white/70 mb-1">{t('ceremony.stats_total_label')}</p>
            <p className="text-2xl font-black tabular-nums" dir="ltr">
              <Money rials={stats?.total_amount_rial ?? totalRials} />
            </p>
            <p className="text-xs text-white/70 mt-1">
              {t('ceremony.gift_count', {
                giftCount: formatNumber(stats?.gift_count ?? gifts.length),
              })}
            </p>

            {/* The one prominent download CTA on the page — white-on-gradient
                so it reads as the featured action, not the easy-to-miss text
                link this replaced next to the gift-list section header. */}
            {gifts.length > 0 && (
              <div className="mt-4 flex justify-center">
                <button
                  onClick={handleExportGifts}
                  disabled={exportingGifts || !canExportGifts}
                  title={canExportGifts ? undefined : t('gift.download_locked_hint')}
                  className="inline-flex items-center gap-2 bg-white text-primary font-bold text-sm rounded-xl px-5 py-2.5 shadow-md active:scale-95 transition-transform disabled:opacity-60 disabled:active:scale-100"
                  aria-label={t('gift.export_pdf')}
                >
                  {exportingGifts
                    ? <Loader2 size={16} className="animate-spin" />
                    : <Download size={16} />
                  }
                  {exportingGifts ? t('gift.pdf_download_preparing') : t('gift.export_pdf')}
                </button>
              </div>
            )}
            {gifts.length > 0 && !canExportGifts && (
              <p className="mt-2 text-[11px] text-white/70">{t('gift.download_locked_hint')}</p>
            )}
          </div>
        )}

        {/* map (read-only) — only when host pinned a location */}
        {ceremony.location_lat !== null && ceremony.location_lng !== null && (
          <div className="bg-white rounded-2xl p-3 border border-gray-100 space-y-2">
            <MapPicker
              value={{ lat: ceremony.location_lat, lng: ceremony.location_lng }}
              editable={false}
              height={200}
            />
            {/* Deep-link uses Neshan's public-map hash format (ADR 0022 — we
                migrated osm→Neshan SDK; the standalone "open in maps" link
                was the last OSM holdout). Format centers + zooms the map; no
                pin parameter is needed because the host's coordinate dot is
                what they're trying to share with a visitor. */}
            <a
              href={neshanMapUrl(ceremony.location_lat, ceremony.location_lng)}
              target="_blank"
              rel="noopener noreferrer"
              className="flex items-center justify-center gap-1.5 text-xs text-primary font-bold py-1"
            >
              {t('map.open_in_maps')}
              <ExternalLink size={13} />
            </a>
          </div>
        )}

        {/* gifts list + signed agreement — every ceremony that ever went
            live, not just the ones still taking gifts. Share card + totals
            already rendered above (action-first layout). */}
        {hasLedger && (
          <>
            <section>
              {giftsLoading ? (
                <div className="flex justify-center py-8">
                  <Loader2 size={24} className="text-primary animate-spin" />
                </div>
              ) : gifts.length === 0 ? (
                <div className="bg-white rounded-2xl border border-gray-100 p-8 text-center">
                  <Gift size={32} className="text-gray-300 mx-auto mb-3" />
                  <p className="text-sm text-gray-500">{t('gift.host_list_empty')}</p>
                </div>
              ) : (
                <GiftTable
                  items={gifts.slice(0, 3)}
                  footer={
                    <button
                      onClick={() => navigate(`/ceremonies/${id}/gifts`)}
                      className="w-full flex items-center justify-center gap-2 text-xs text-primary font-bold py-1"
                    >
                      <Gift size={13} />
                      {t('gift.view_all')} ({formatNumber(gifts.length)})
                      <ArrowLeft size={14} />
                    </button>
                  }
                />
              )}
            </section>

            <AgreementAcceptedSection
              ceremonyId={id}
              shortCode={ceremony.short_code}
              ceremonyTitle={ceremony.display_name}
            />
          </>
        )}
      </main>

      {/* Invitation FAB — the guest-list entry, and the only one: it shows on
          every published ceremony (not just right after setup payment), so a
          host reaching /ceremonies/:id later still finds it. Same coordinates
          and elevated pill treatment as the "new ceremony" FAB on
          CeremoniesPage, for the same prominence. */}
      {isPublished && (
        <button
          onClick={() => navigate(`/ceremonies/${id}/invite`)}
          className="fixed bottom-[calc(env(safe-area-inset-bottom)+5rem)] left-1/2 -translate-x-1/2 z-30 flex items-center gap-2 bg-primary text-primary-fg font-bold text-sm rounded-full px-6 py-3.5 shadow-lg active:scale-95 transition-transform"
        >
          <Send size={16} />
          {t('ceremony.invite.open')}
        </button>
      )}

      {/* QR share modal — mounted at page root so its fixed overlay sits above
          BottomTabBar (z-50 vs the bar's z-40). Renders nothing while closed. */}
      {isPublished && ceremony.short_code && (
        <QrShareModal
          open={qrOpen}
          onClose={() => setQrOpen(false)}
          shortCode={ceremony.short_code}
          ceremonyTitle={ceremony.display_name}
        />
      )}

      {/* Off-screen — captured by `handleExportGifts` via `pdfNodeRef`, never
          shown to the user. Same document `GiftListPage` downloads, so the
          two "دانلود" buttons produce an identical file. A modest, fixed
          offset (not the huge one that broke on iOS, not a 0×0 clip that
          breaks html2canvas capture) — see the matching note in
          `GiftListPage`. */}
      {hasLedger && (
        <div className="fixed top-0" style={{ left: -3000 }} aria-hidden="true">
          <GiftListPdfDocument
            ref={pdfNodeRef}
            ceremonyTitle={ceremony.display_name}
            hostName={ceremony.host_name}
            eventDate={ceremony.event_date}
            gifts={gifts}
            totalPaidAmountRial={giftsData?.total_paid_amount ?? 0}
            totalCount={gifts.length}
          />
        </div>
      )}
    </div>
  )
}
