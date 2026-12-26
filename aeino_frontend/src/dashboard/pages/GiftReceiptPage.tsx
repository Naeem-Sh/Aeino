import { useCallback, useRef, useState } from 'react'
import { useSearchParams, useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { useQuery } from '@tanstack/react-query'
import { saveAs } from 'file-saver'
import { toast } from 'sonner'
import { Download, ArrowRight, CheckCircle2 } from 'lucide-react'

import { dashboardApi } from '@api/client'
import { formatToman, formatTomanInWords } from '@shared/utils/format'
import type { GiftReceiptData } from '@shared/types/receipt'
import { useLandingContent } from '@shared/hooks/useLandingContent'
import AeinoLockup from '@shared/components/AeinoLockup'
// Bypasses the AeinoLogo component: the watermark needs a size that scales
// with the card (a CSS width percentage), and AeinoLogo's `size` prop always
// wins as an inline style over any Tailwind width class given alongside it.
import { aeinoMarkUrl } from '@shared/assets/brand'

// ─── helpers ──────────────────────────────────────────────────────────────────

function toJalali(iso: string | null): string {
  if (!iso) return '—'
  try {
    return new Intl.DateTimeFormat('fa-IR', {
      calendar: 'persian',
      timeZone: 'Asia/Tehran',
      year: 'numeric',
      month: 'long',
      day: 'numeric',
    }).format(new Date(iso))
  } catch {
    return iso
  }
}

function toJalaliTime(iso: string | null): string {
  if (!iso) return '—'
  try {
    return new Intl.DateTimeFormat('fa-IR', {
      calendar: 'persian',
      timeZone: 'Asia/Tehran',
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
    }).format(new Date(iso))
  } catch {
    return iso
  }
}


// ─── ReceiptRow ───────────────────────────────────────────────────────────────

function ReceiptRow({
  label,
  value,
  /** The same figure spelled out, shown on hover — see Money. */
  title,
}: {
  label: string
  value: string
  title?: string
}) {
  return (
    <div className="flex justify-between items-start gap-4 py-2 border-b border-gray-100 last:border-0">
      <span className="text-sm text-gray-500 shrink-0">{label}</span>
      <span
        className="text-sm font-medium text-gray-800 text-left break-words"
        title={title || undefined}
      >
        {value}
      </span>
    </div>
  )
}

// ─── GiftReceiptPage ──────────────────────────────────────────────────────────

export default function GiftReceiptPage() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const giftId = params.get('gift_id')
  const cardRef = useRef<HTMLDivElement>(null)
  const [downloading, setDownloading] = useState(false)

  const landing = useLandingContent()

  const { data, isLoading, isError } = useQuery<GiftReceiptData>({
    queryKey: ['gift', 'receipt', giftId],
    queryFn: async () => {
      const res = await dashboardApi.get<GiftReceiptData>(`/gifts/receipt?id=${giftId}`)
      return res.data
    },
    enabled: !!giftId,
    staleTime: 0,
    retry: 0,
  })

  // `window.print()` used to be the download path here, but it printed a
  // blank page: the old print stylesheet hid every `body > *` and only
  // un-hid `#receipt-root` — which sits *inside* `#root`, not directly under
  // `body`, so it stayed hidden along with everything else. A real PDF file
  // sidesteps that whole class of stylesheet bug, and matches what most apps
  // offer here anyway — same writer the signed-agreement download already
  // uses, imported on click so html2canvas + jsPDF cost nothing until a host
  // actually presses the button.
  const handleDownload = useCallback(async () => {
    if (downloading) return
    const node = cardRef.current
    if (!node || !data) return
    setDownloading(true)
    try {
      const { renderNodeToPdf } = await import('@shared/utils/domToPdf')
      // 'fit': a receipt is a short card, not a multi-page document — one
      // page sized to the card itself instead of a mostly-blank A4 sheet.
      const blob = await renderNodeToPdf(node, t('receipt.title'), { paperSize: 'fit' })
      saveAs(blob, `receipt-${data.gift_id}.pdf`)
    } catch {
      toast.error(t('receipt.download_failed'))
    } finally {
      setDownloading(false)
    }
  }, [data, downloading, t])

  if (!giftId || isError) {
    return (
      <div className="min-h-dvh flex items-center justify-center bg-paper" dir="rtl">
        <div className="text-center">
          <p className="text-gray-500 mb-4">{t('receipt.not_found')}</p>
          <button
            onClick={() => navigate(-1)}
            className="text-sm text-primary underline"
          >
            {t('receipt.back_btn')}
          </button>
        </div>
      </div>
    )
  }

  if (isLoading) {
    return (
      <div className="min-h-dvh flex items-center justify-center bg-paper" dir="rtl">
        <p className="text-gray-400 text-sm">{t('receipt.loading')}</p>
      </div>
    )
  }

  if (!data) return null

  const isFestive = data.ceremony_type_code === 'wedding'

  return (
    <div id="receipt-root" className="min-h-dvh bg-paper flex flex-col items-center py-5 px-4" dir="rtl">

      {/* Action bar */}
      <div id="receipt-actions" className="flex gap-3 mb-3 w-full max-w-md">
        <button
          onClick={() => navigate(-1)}
          className="flex items-center gap-1 text-sm text-gray-600 hover:text-gray-900"
        >
          <ArrowRight size={16} />
          {t('receipt.back_btn')}
        </button>
        <button
          onClick={handleDownload}
          disabled={downloading}
          className="mr-auto flex items-center gap-2 bg-primary text-primary-fg text-sm font-semibold px-4 py-2 rounded-xl hover:bg-primary-dark active:scale-95 transition-transform disabled:opacity-60 disabled:cursor-not-allowed"
        >
          <Download size={16} />
          {downloading ? t('receipt.download_preparing') : t('receipt.download_btn')}
        </button>
      </div>

      {/* Receipt card — the node handleDownload rasterizes into the PDF, so
          everything meant to appear in the download (including the watermark)
          has to actually be painted here, not simulated with print CSS. */}
      <div
        id="receipt-card"
        ref={cardRef}
        className="relative w-full max-w-md bg-white rounded-3xl shadow-md overflow-hidden"
      >
        {/* Header — outside the watermark's positioning context on purpose:
            the header already has its own tinted background, so centering the
            watermark against the WHOLE card (header included) pulled its
            visual center up into that band instead of the plain white area
            below it. */}
        <div
          className={`px-3 pt-5 pb-4 flex flex-col items-center text-center ${
            isFestive
              ? 'bg-gradient-to-br from-amber-50 to-yellow-50'
              : 'bg-slate-50'
          }`}
        >
          {/* Same lockup (mark + «آیینو» wordmark) as the public homepage
              hero, not the bare mark — a receipt is a brand-facing document
              on its own, so it needs the full logo, not just the icon. */}
          <AeinoLockup variant="on-light" height={32} alt={t('app.name')} className="mb-1" />
          {/* Same tagline + description shown under the logo on the public
              homepage — printed here too so a downloaded receipt carries the
              same brand introduction, not just the bare mark. Tight margins
              on purpose: on a short mobile viewport (iPhone SE / small
              Android) these two lines were the difference between the whole
              receipt fitting on screen and it needing a scroll.

              No `max-w-xs` on the description: at the card's own width that
              cap forced an early break ("…یادبود و ترحیم" fell to its own
              line) before the header's own padding ran out of room. Header
              padding taken down to `px-3` (was `px-6`) for the same reason —
              together the two fit the full sentence on one line from ~393px
              card width up (any viewport wide enough that the card isn't
              squeezed thinner by its own `px-4` page gutter — verified by
              rendering the built receipt header at several widths). Below
              that it still wraps gracefully rather than being clipped by
              the card's `overflow-hidden`. */}
          <p className={`text-[11px] font-medium mb-0.5 ${isFestive ? 'text-amber-700' : 'text-slate-600'}`}>
            {landing.tagline}
          </p>
          <p className="text-[10px] text-gray-400 mb-2 leading-snug">
            {landing.description}
          </p>
          <CheckCircle2
            size={36}
            className={isFestive ? 'text-amber-500 mb-2' : 'text-slate-500 mb-2'}
          />
          <h1 className={`text-base font-black mb-1 ${isFestive ? 'text-amber-900' : 'text-slate-700'}`}>
            {t('receipt.title')}
          </h1>
          <p className="text-xs text-gray-400 font-mono" dir="ltr">
            #{data.gift_id}
          </p>
        </div>

        {/* Everything below the header — the watermark centers within this
            box alone, so it lands in the middle of the plain white area
            (body + footer) instead of the card as a whole. */}
        <div className="relative">
          {/* Faint brand watermark, sized off the card itself (not a fixed px
              logo) so it stays proportionate at any card width — from a small
              phone up to max-w-md. */}
          <img
            src={aeinoMarkUrl}
            alt=""
            aria-hidden="true"
            draggable={false}
            className="pointer-events-none select-none absolute left-1/2 top-1/2 w-2/3 h-auto -translate-x-1/2 -translate-y-1/2 opacity-[0.06] z-0"
          />

          <div className="relative z-10">
            {/* Body */}
            <div className="px-6 py-3">
              <ReceiptRow label={t('receipt.ceremony')} value={data.ceremony_title} />
              <ReceiptRow label={t('receipt.event_date')} value={toJalali(data.event_date)} />
              <ReceiptRow label={t('receipt.host')} value={data.host_name} />
              <ReceiptRow label={t('receipt.payer')} value={data.payer_name} />
              <ReceiptRow
                label={data.is_proxy_gift ? t('receipt.proxy_label') : t('receipt.honoree')}
                value={data.honoree_name}
              />
              <ReceiptRow
                label={t('receipt.amount')}
                value={`${formatToman(data.amount)} ${t('receipt.toman_unit')}`}
                title={formatTomanInWords(data.amount)}
              />
              <ReceiptRow
                label={t('receipt.total_paid')}
                value={`${formatToman(data.total_paid)} ${t('receipt.toman_unit')}`}
                title={formatTomanInWords(data.total_paid)}
              />
              <ReceiptRow label={t('receipt.paid_at')} value={toJalaliTime(data.paid_at)} />
            </div>

            {/* Footer */}
            <div className="px-6 py-3 border-t border-gray-100">
              <p className="text-center text-xs text-gray-400">{t('receipt.footer')}</p>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
