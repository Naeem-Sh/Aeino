import { useCallback, useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { saveAs } from 'file-saver'
import { FileText } from 'lucide-react'
import { toast } from 'sonner'

import { AGREEMENT_PROSE_CLASSES } from './agreementProseClasses'
import AgreementPdfDocument from './AgreementPdfDocument'

interface Props {
  /** Server-sanitized agreement body (nh3 allow-list, ADR 0026 / AG-1). */
  contentHtml: string
  title?: string | null
  /** Download filename base, without extension. */
  filename?: string
  /** Shown on the exported PDF's letterhead alongside the version, when known. */
  version?: string | null
  /** Shown on the exported PDF's letterhead when the agreement is already signed. */
  acceptedAt?: string | null
  /**
   * When true (Step 3 acceptance), the viewer reports back via `onReachedEnd`
   * only once the host has scrolled to the bottom — the caller uses that to
   * enable the acceptance checkbox. When false (read-only review on the detail
   * page), no gating is applied.
   */
  requireScrollToEnd?: boolean
  /** Fired once, the first time the end of the text becomes visible. */
  onReachedEnd?: () => void
  /** Tailwind max-height class for the scroll box. */
  maxHeightClass?: string
  /**
   * Gates the download button. Defaults to true (the read-only review on
   * the detail page shows an already-*signed* agreement — there is nothing
   * left to gate). Step 3 passes the acceptance checkbox's own checked state,
   * so a host cannot walk away with a copy of terms they never confirmed.
   */
  downloadEnabled?: boolean
  /**
   * Whether to render the download section (button + gated hint) at all.
   * Defaults to true. Step 3 sets this to false: at that point in the wizard
   * the ceremony has no `short_code`/QR yet (both are generated at publish,
   * after this step), so the only download worth offering is the one on the
   * ceremony detail page post-publish, which carries them as an addendum.
   * `downloadEnabled`'s own gated-hint text would be misleading here — it
   * implies downloading becomes possible once accepted, which is no longer
   * true — so the caller shows its own explanation instead.
   */
  showDownloads?: boolean
}

export default function AgreementViewer({
  contentHtml,
  title,
  filename = 'agreement',
  version,
  acceptedAt,
  requireScrollToEnd = false,
  onReachedEnd,
  maxHeightClass = 'max-h-72',
  downloadEnabled = true,
  showDownloads = true,
}: Props) {
  const { t } = useTranslation()
  const scrollRef = useRef<HTMLDivElement>(null)
  const pdfNodeRef = useRef<HTMLDivElement>(null)
  const [reachedEnd, setReachedEnd] = useState(false)
  const [downloadingPdf, setDownloadingPdf] = useState(false)

  // PDF is the only host-facing download (Word is admin-only — the admin
  // Agreements page downloads the authored original file directly, a
  // different mechanism from this per-ceremony rendered copy). html2canvas +
  // jsPDF are dead weight for the majority of visits that never reach for
  // this button, so the writer is imported on click, same treatment the
  // gift XLSX export gets.
  //
  // Captures `pdfNodeRef`, not `scrollRef` — the visible box is a compact
  // reading widget (fixed max-height, scroll-to-read gating), not something
  // meant to be screenshotted. `AgreementPdfDocument` renders the same
  // content paginated into bordered, watermarked, letterhead A4 pages, and
  // `renderNodeToPdf`'s default 'a4' slicing cuts it exactly at each page's
  // own boundary because every page is built to that exact pixel height.
  const handleDownloadPdf = useCallback(async () => {
    if (downloadingPdf || !downloadEnabled) return
    const node = pdfNodeRef.current
    if (!node) return
    setDownloadingPdf(true)
    try {
      const { renderNodeToPdf } = await import('@shared/utils/domToPdf')
      const blob = await renderNodeToPdf(node, title ?? filename)
      saveAs(blob, `${filename}.pdf`)
    } catch {
      toast.error(t('ceremony.agreement.download_pdf_failed'))
    } finally {
      setDownloadingPdf(false)
    }
  }, [downloadEnabled, downloadingPdf, filename, t, title])

  // Mark "reached end" exactly once. Short texts that don't overflow the box
  // count as immediately read, so the gate never traps a host on tiny content.
  const checkAtEnd = useCallback(() => {
    if (reachedEnd) return
    const el = scrollRef.current
    if (!el) return
    const fits = el.scrollHeight <= el.clientHeight + 4
    const atBottom = el.scrollTop + el.clientHeight >= el.scrollHeight - 4
    if (fits || atBottom) setReachedEnd(true)
  }, [reachedEnd])

  // Re-evaluate when content arrives or the box resizes — the "fits without
  // scrolling" case can only be known after layout, not on first render.
  useEffect(() => {
    checkAtEnd()
    const el = scrollRef.current
    if (!el || typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver(() => checkAtEnd())
    ro.observe(el)
    return () => ro.disconnect()
  }, [checkAtEnd, contentHtml])

  useEffect(() => {
    if (reachedEnd) onReachedEnd?.()
  }, [reachedEnd, onReachedEnd])

  return (
    <div className="space-y-2">
      <div
        ref={scrollRef}
        onScroll={checkAtEnd}
        className={`agreement-html bg-gray-50 border border-gray-100 rounded-xl px-4 py-3 ${maxHeightClass} overflow-y-auto text-xs text-gray-700 leading-relaxed ${AGREEMENT_PROSE_CLASSES}`}
        // Body is sanitized server-side with a hard nh3 allow-list (AG-1); the
        // trust boundary is the backend, so dangerouslySetInnerHTML is safe here.
        dangerouslySetInnerHTML={{ __html: contentHtml }}
      />

      {requireScrollToEnd && !reachedEnd && (
        <p className="text-xs text-amber-600 px-1">
          {t('ceremony.agreement.scroll_hint')}
        </p>
      )}

      {showDownloads && (
        <>
          {/* Ungated everywhere except Step 3: a host must confirm the
              acceptance checkbox before walking away with a copy of terms
              they haven't agreed to yet. The already-signed copy on the
              detail page has no checkbox to gate on, so it stays
              download-enabled unconditionally (downloadEnabled defaults to
              true). */}
          {!downloadEnabled && (
            <p className="text-xs text-gray-400 px-1">
              {t('ceremony.agreement.download_gated_hint')}
            </p>
          )}

          <div className="flex items-center gap-4">
            <button
              type="button"
              onClick={handleDownloadPdf}
              disabled={downloadingPdf || !downloadEnabled}
              className="flex items-center gap-1.5 text-xs font-semibold text-primary hover:opacity-80 transition-opacity px-1 disabled:opacity-50 disabled:cursor-not-allowed"
            >
              <FileText size={14} />
              <span>
                {downloadingPdf
                  ? t('ceremony.agreement.download_preparing')
                  : t('ceremony.agreement.download_pdf')}
              </span>
            </button>
          </div>
        </>
      )}

      {/* Off-screen — captured by `handleDownloadPdf` via `pdfNodeRef`, never
          shown to the user. Only mounted when a download can actually happen
          (Step 3's read-only review never renders it, saving the pagination
          pass on a screen that has no download button at all). A modest,
          fixed offset (not the huge one that broke on iOS, not a 0×0 clip
          that breaks html2canvas capture) — see the matching note in
          `GiftListPage`. */}
      {showDownloads && (
        <div className="fixed top-0" style={{ left: -3000 }} aria-hidden="true">
          <AgreementPdfDocument
            ref={pdfNodeRef}
            contentHtml={contentHtml}
            title={title ?? filename}
            version={version}
            acceptedAt={acceptedAt}
          />
        </div>
      )}
    </div>
  )
}
