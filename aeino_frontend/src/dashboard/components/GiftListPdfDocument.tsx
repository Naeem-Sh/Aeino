import { forwardRef, useEffect, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { RIAL_PER_TOMAN } from '@shared/constants'
import {
  formatJalaliDate,
  formatJalaliLongDate,
  formatNumber,
  formatTomanInWords,
} from '@shared/utils/format'
import { a4PageHeightPx } from '@shared/utils/domToPdf'
import type { GiftListItem } from '@shared/types/gift'
import { useLandingContent } from '@shared/hooks/useLandingContent'
import AeinoLockup from '@shared/components/AeinoLockup'
// Same reasoning as the single-gift receipt watermark: `aeinoMarkUrl` is used
// directly (not `AeinoLogo`) because the watermark needs a card-relative width
// percentage, and `AeinoLogo`'s `size` prop always wins over a Tailwind width
// class placed alongside it.
import { aeinoMarkUrl } from '@shared/assets/brand'

interface Props {
  ceremonyTitle: string
  hostName: string | null
  eventDate: string | null
  gifts: GiftListItem[]
  totalPaidAmountRial: number
  totalCount: number
}

// Must match the `w-[780px]` on the card below — `renderNodeToPdf`'s 'a4'
// pagination cuts on the node's actual rendered width, and the watermark
// below has to cut at the exact same height or its instances drift off the
// pages they are meant to center on.
const CARD_WIDTH_PX = 780
const PAGE_HEIGHT_PX = a4PageHeightPx(CARD_WIDTH_PX)

/**
 * Vertical center, in the card's own top-left-at-0 coordinate frame (the same
 * frame `renderNodeToPdf`'s 'a4' mode slices in), of every physical PDF page
 * the card will span for a given natural (un-padded) height — one gift list
 * can be three rows or three hundred, so this has to hold regardless: page 0
 * covers `[0, PAGE_HEIGHT_PX)`, page 1 covers `[PAGE_HEIGHT_PX,
 * 2*PAGE_HEIGHT_PX)`, and so on. Always at least one entry, even for a card
 * shorter than a single page — a short list still gets a page-1 watermark
 * centered on the *page*, not squeezed up against wherever its own short
 * content happens to end.
 *
 * Exported for its own unit test; not meant to be called outside this file.
 */
export function watermarkCentersPx(naturalHeightPx: number, pageHeightPx: number): number[] {
  const pages = Math.max(1, Math.ceil(naturalHeightPx / pageHeightPx))
  return Array.from({ length: pages }, (_, i) => i * pageHeightPx + pageHeightPx / 2)
}

/**
 * Renders a `formatJalaliDate` string («۱۴۰۵/۰۶/۱۷») with the slashes pulled
 * in a couple pixels. Vazir's Persian-digit glyphs sit narrower within their
 * own advance box than the `/` does, so at this table's font size the
 * separators read as an oversized, uneven gap next to the tightly-set
 * `tabular-nums` digits — the browser's own measured advance widths are
 * perfectly uniform, this is a purely visual glyph-density mismatch. Local to
 * this file because it's a rasterized print document read up close; the
 * screen-only tables elsewhere don't show the same artifact at their size.
 */
function TightJalaliDate({ iso }: { iso: string | null }) {
  const formatted = formatJalaliDate(iso)
  const parts = formatted.split('/')
  if (parts.length !== 3) return <>{formatted}</>
  return (
    <>
      {parts[0]}
      <span className="mx-[-2px]">/</span>
      {parts[1]}
      <span className="mx-[-2px]">/</span>
      {parts[2]}
    </>
  )
}

/**
 * The printable/PDF document for a ceremony's gift list — rendered off-screen
 * and rasterized by `renderNodeToPdf`, exactly the same technique as
 * `GiftReceiptPage`'s single-gift receipt (html2canvas + jsPDF, live DOM node,
 * so Persian shaping is correct with zero text-shaping code). Kept in its own
 * component (rather than inline JSX in `GiftListPage`) because it is captured
 * through a ref while sitting outside the page's visible layout.
 */
const GiftListPdfDocument = forwardRef<HTMLDivElement, Props>(function GiftListPdfDocument(
  { ceremonyTitle, hostName, eventDate, gifts, totalPaidAmountRial, totalCount },
  ref,
) {
  const { t } = useTranslation()
  const landing = useLandingContent()

  // Measures the card's own *natural* content height — header + table +
  // footer, before the min-height below stretches the card to a whole number
  // of pages — so that stretch never feeds back into a taller measurement on
  // the next render. A gift list is 3 rows today and could be 300 tomorrow,
  // so this has to re-measure whenever `gifts` changes the row count.
  const contentRef = useRef<HTMLDivElement>(null)
  const [naturalHeight, setNaturalHeight] = useState(0)

  useEffect(() => {
    const el = contentRef.current
    if (!el || typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver((entries) => {
      const entry = entries[0]
      if (entry) setNaturalHeight(entry.contentRect.height)
    })
    ro.observe(el)
    return () => ro.disconnect()
  }, [])

  // One centered watermark per physical PDF page (see `watermarkCentersPx`),
  // and the card is stretched to exactly that many pages tall — a short list
  // otherwise leaves the card shorter than one A4 page, which is what made
  // the old single, content-box-centered watermark drift toward whatever the
  // table's own height happened to be instead of the page's actual center.
  const centers = useMemo(
    () => watermarkCentersPx(naturalHeight, PAGE_HEIGHT_PX),
    [naturalHeight],
  )
  const cardMinHeightPx = centers.length * PAGE_HEIGHT_PX

  return (
    <div
      ref={ref}
      dir="rtl"
      style={{ minHeight: cardMinHeightPx }}
      className="relative w-[780px] bg-white rounded-3xl shadow-md overflow-hidden"
    >
      {/* One watermark instance per page, positioned in the card's own
          coordinate frame (top of card = 0, matching what `renderNodeToPdf`
          slices on) — painted first so the opaque content below stacks over
          it without needing an explicit z-index of its own. */}
      {centers.map((top, i) => (
        <img
          key={i}
          data-testid="gift-list-watermark"
          src={aeinoMarkUrl}
          alt=""
          aria-hidden="true"
          draggable={false}
          style={{ top }}
          className="pointer-events-none select-none absolute left-1/2 w-2/3 h-auto -translate-x-1/2 -translate-y-1/2 opacity-[0.06] z-0"
        />
      ))}

      <div ref={contentRef} className="relative z-10">
        {/* Header — same tinted band + logo + title pattern as the single-gift
            receipt. Kept neutral (brand gradient) since this list spans every
            gift regardless of the ceremony's festive/somber type. */}
        <div className="px-8 pt-8 pb-6 flex flex-col items-center text-center bg-gradient-to-br from-amber-50 to-yellow-50">
          {/* Full lockup (mark + «آیینو» wordmark), same as the public
              homepage hero — matches the single-gift receipt above it. */}
          <AeinoLockup variant="on-light" height={40} alt={t('app.name')} className="mb-1.5" />
          {/* Same tagline + description as the public homepage, under the logo
              there too — keeps every downloadable Aeino document introducing
              the brand the same way. */}
          <p className="text-xs font-medium text-amber-700 mb-0.5">{landing.tagline}</p>
          <p className="text-[11px] text-gray-400 mb-3 max-w-md leading-relaxed">
            {landing.description}
          </p>
          <h1 className="text-xl font-black mb-1 text-amber-900">{t('gift.pdf_title')}</h1>
          <p className="text-sm text-gray-600">{ceremonyTitle}</p>
          <div className="flex gap-4 mt-2 text-xs text-gray-400">
            {hostName && <span>{t('receipt.host')}: {hostName}</span>}
            {eventDate && <span>{t('receipt.event_date')}: {formatJalaliLongDate(eventDate)}</span>}
          </div>
        </div>

        <div className="px-8 py-6">
          <table className="w-full text-right border-collapse text-sm">
            <colgroup>
              <col className="w-10" />
              <col />
              <col className="w-40" />
              <col className="w-28" />
            </colgroup>
            <thead>
              <tr className="bg-primary text-primary-fg text-xs font-bold">
                <th className="px-2 py-2.5 rounded-r-lg">{t('gift.pdf_col_row')}</th>
                <th className="px-2 py-2.5">{t('gift.pdf_col_honoree')}</th>
                <th className="px-2 py-2.5">{t('gift.pdf_col_amount')}</th>
                <th className="px-2 py-2.5 rounded-l-lg">{t('gift.pdf_col_date')}</th>
              </tr>
            </thead>
            <tbody>
              {gifts.map((g, idx) => (
                <tr
                  key={g.id}
                  className={`border-b border-gray-100 ${idx % 2 === 1 ? 'bg-amber-50/40' : ''}`}
                >
                  <td className="px-2 py-2 text-xs text-gray-400 tabular-nums">
                    {formatNumber(idx + 1)}
                  </td>
                  <td className="px-2 py-2 font-medium text-gray-900">{g.honoree_name}</td>
                  <td className="px-2 py-2 tabular-nums text-gray-800">
                    {formatNumber(Math.floor(g.amount / RIAL_PER_TOMAN))}
                  </td>
                  <td className="px-2 py-2 text-xs text-gray-400 tabular-nums whitespace-nowrap">
                    <TightJalaliDate iso={g.paid_at ?? g.created_at} />
                  </td>
                </tr>
              ))}
            </tbody>
            <tfoot>
              {/* Total row — amount side states the official Rial figure as a
                  number, the opposite side spells the same figure out in
                  Toman words. The "به عدد / به حروف" pairing on one closing
                  line is the same convention Iranian cheques and receipts use. */}
              <tr className="bg-amber-50 font-bold">
                <td colSpan={2} className="px-2 py-3 rounded-r-lg text-gray-900">
                  {t('gift.pdf_total_row_label')} ({formatNumber(totalCount)} {t('gift.summary_count_unit')})
                </td>
                <td colSpan={1} className="px-2 py-3 tabular-nums text-gray-900" dir="ltr">
                  {formatNumber(totalPaidAmountRial)} {t('gift.pdf_total_rial_unit')}
                </td>
                <td colSpan={1} className="px-2 py-3 rounded-l-lg text-xs font-normal text-gray-600">
                  {t('gift.pdf_total_words_label')}: {formatTomanInWords(totalPaidAmountRial)}
                </td>
              </tr>
            </tfoot>
          </table>
        </div>

        {/* Footer — the one line the admin panel can edit as a site message,
            same mechanism (and same admin menu group) as `receipt.footer`. */}
        <div className="px-8 py-4 border-t border-gray-100">
          <p className="text-center text-xs text-gray-400">{t('receipt.gift_list_footer')}</p>
        </div>
      </div>
    </div>
  )
})

export default GiftListPdfDocument
