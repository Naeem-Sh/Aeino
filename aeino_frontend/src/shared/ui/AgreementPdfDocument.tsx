import { forwardRef, useLayoutEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { formatJalaliDate } from '@shared/utils/format'
import AeinoLockup from '@shared/components/AeinoLockup'
// Same reasoning as the gift receipt / gift-list watermarks: `aeinoMarkUrl` is
// used directly because the watermark needs a page-relative width percentage,
// and `AeinoLogo`'s `size` prop always wins over a Tailwind width class.
import { aeinoMarkUrl } from '@shared/assets/brand'
import { AGREEMENT_PROSE_CLASSES } from './agreementProseClasses'

// A4 at 96 CSS px/in — same convention `domToPdf.ts` assumes for its own
// px↔mm math. Every page below is built to exactly this pixel height, so
// `renderNodeToPdf`'s default 'a4' mode (which slices the rendered canvas
// into A4-height bands from the top) cuts precisely at each page's own
// boundary without either module knowing about the other's internals.
const PAGE_WIDTH_PX = 794
const PAGE_HEIGHT_PX = 1123
const BODY_PADDING_X_PX = 56
const BODY_PADDING_Y_PX = 32
const HEADER_HEIGHT_PX = 108
const FOOTER_HEIGHT_PX = 44
const CONTENT_AREA_WIDTH_PX = PAGE_WIDTH_PX - 2 * BODY_PADDING_X_PX
const CONTENT_AREA_HEIGHT_PX =
  PAGE_HEIGHT_PX - HEADER_HEIGHT_PX - FOOTER_HEIGHT_PX - 2 * BODY_PADDING_Y_PX

/**
 * Splits sanitized agreement HTML into per-page chunks that each fit within
 * one A4 content area, breaking only between top-level block elements (never
 * inside a paragraph). Measures with a real, attached-to-body probe carrying
 * the exact width and prose classes the final pages render with — a detached
 * node reports zero layout, and a mismatched width/typography would measure
 * text at a size different from what actually gets painted.
 */
function buildPages(contentHtml: string): string[] {
  if (!contentHtml.trim()) return ['']

  // A 0×0 `overflow:hidden` box at the viewport origin, not a huge negative
  // offset — a large `left: -10000px` briefly rendered this probe's content
  // inline at the top of the page on iOS Safari (`position:fixed` at that
  // magnitude of offset is not reliable there). `overflow:hidden` clips
  // painting only, not layout, so the children below still measure at their
  // real flow height regardless of the 0×0 box around them.
  const probe = document.createElement('div')
  probe.className = `fixed top-0 left-0 h-0 overflow-hidden text-xs text-gray-700 leading-relaxed ${AGREEMENT_PROSE_CLASSES}`
  probe.style.width = `${CONTENT_AREA_WIDTH_PX}px`
  probe.innerHTML = contentHtml
  document.body.appendChild(probe)

  const children = Array.from(probe.children) as HTMLElement[]
  if (children.length === 0) {
    document.body.removeChild(probe)
    return [contentHtml]
  }

  const pages: string[] = []
  let pageStartTop = children[0]?.offsetTop ?? 0
  let startIdx = 0

  for (let i = 0; i < children.length; i++) {
    const child = children[i]
    if (!child) continue
    const bottomWithinPage = child.offsetTop + child.offsetHeight - pageStartTop
    if (bottomWithinPage > CONTENT_AREA_HEIGHT_PX && i > startIdx) {
      pages.push(children.slice(startIdx, i).map(c => c.outerHTML).join(''))
      startIdx = i
      pageStartTop = child.offsetTop
    }
  }
  pages.push(children.slice(startIdx).map(c => c.outerHTML).join(''))

  document.body.removeChild(probe)
  return pages
}

interface Props {
  /** Server-sanitized agreement body (nh3 allow-list, ADR 0026 / AG-1). */
  contentHtml: string
  title: string
  /** Shown on the letterhead when known — the legal document's own version tag. */
  version?: string | null
  /** Shown on the letterhead once the agreement is signed; omitted before that. */
  acceptedAt?: string | null
}

/**
 * The printable A4 document `AgreementViewer` downloads — every page sized,
 * bordered and watermarked exactly like the gift receipt / gift-list PDFs
 * (`GiftReceiptPage`, `GiftListPdfDocument`): same brand letterhead, same
 * faint centered mark, same footer band, so every downloadable Aeino
 * document reads as one family.
 */
const AgreementPdfDocument = forwardRef<HTMLDivElement, Props>(function AgreementPdfDocument(
  { contentHtml, title, version, acceptedAt },
  ref,
) {
  const { t } = useTranslation()
  const [pages, setPages] = useState<string[]>(() => [''])

  // Layout effect, not a plain effect: it must finish measuring before the
  // browser paints so a download click right after mount never captures a
  // stale single-page placeholder.
  useLayoutEffect(() => {
    setPages(buildPages(contentHtml))
  }, [contentHtml])

  const metaLine = acceptedAt
    ? t('ceremony.agreement.accepted_meta', { version: version ?? '', date: formatJalaliDate(acceptedAt) })
    : version
      ? t('ceremony.agreement.version_only_label', { version })
      : null

  return (
    <div ref={ref} dir="rtl">
      {pages.map((pageHtml, idx) => (
        <div
          key={idx}
          className="relative bg-white border border-gray-300 overflow-hidden"
          style={{ width: PAGE_WIDTH_PX, height: PAGE_HEIGHT_PX }}
        >
          {/* Letterhead — same tinted band + logo pattern as the gift receipt
              header, repeated on every page like a real contract's letterhead. */}
          <div
            className="flex flex-col items-center text-center bg-gradient-to-br from-amber-50 to-yellow-50 border-b border-amber-100"
            style={{ height: HEADER_HEIGHT_PX, paddingTop: 14 }}
          >
            {/* Full lockup (mark + «آیینو» wordmark), matching the gift
                receipt and gift-list letterhead pattern. */}
            <AeinoLockup variant="on-light" height={28} alt={t('app.name')} className="mb-1.5" />
            <h1 className="text-sm font-black text-amber-900">{title}</h1>
            {metaLine && <p className="text-[10px] text-gray-500 mt-0.5">{metaLine}</p>}
          </div>

          {/* Body — fixed height, watermark centered behind it, matching the
              gift documents' positioning (relative to the box below the
              header, not the whole page). */}
          <div className="relative" style={{ height: PAGE_HEIGHT_PX - HEADER_HEIGHT_PX - FOOTER_HEIGHT_PX }}>
            <img
              src={aeinoMarkUrl}
              alt=""
              aria-hidden="true"
              draggable={false}
              className="pointer-events-none select-none absolute left-1/2 top-1/2 w-1/2 h-auto -translate-x-1/2 -translate-y-1/2 opacity-[0.06] z-0"
            />
            <div
              className={`relative z-10 text-xs text-gray-700 leading-relaxed overflow-hidden ${AGREEMENT_PROSE_CLASSES}`}
              style={{
                width: CONTENT_AREA_WIDTH_PX,
                height: CONTENT_AREA_HEIGHT_PX,
                padding: `${BODY_PADDING_Y_PX}px ${BODY_PADDING_X_PX}px`,
              }}
              // Chunked straight from the already-sanitized `contentHtml`
              // (nh3 allow-list, ADR 0026 / AG-1) — pagination only regroups
              // the same trusted nodes, it introduces no new markup.
              dangerouslySetInnerHTML={{ __html: pageHtml }}
            />
          </div>

          {/* Footer — page number, same subdued style as the gift documents'
              footer band. */}
          <div
            className="flex items-center justify-center border-t border-gray-100"
            style={{ height: FOOTER_HEIGHT_PX }}
          >
            <p className="text-[10px] text-gray-400">
              {t('ceremony.agreement.page_label', { current: idx + 1, total: pages.length })}
            </p>
          </div>
        </div>
      ))}
    </div>
  )
})

export default AgreementPdfDocument
