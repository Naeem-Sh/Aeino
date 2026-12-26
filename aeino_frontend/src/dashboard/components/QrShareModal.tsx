import { useEffect, useRef } from 'react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'
import { Download, Printer, Share2, X } from 'lucide-react'
import { QRCodeCanvas } from 'qrcode.react'
import { copyToClipboard } from '@shared/utils/clipboard'
import { aeinoMarkUrl } from '@shared/assets/brand'
import { VAZIR_FONT_STACK, vazirFontFaceCss } from '@shared/assets/fonts'

interface Props {
  open: boolean
  onClose: () => void
  shortCode: string
  ceremonyTitle: string
  /** Optional override; defaults to `${window.location.origin}/ceremony/${shortCode}`. */
  url?: string
}

const escapeHtml = (s: string): string =>
  s.replace(/[&<>"']/g, (c) => {
    const map: Record<string, string> = {
      '&': '&amp;',
      '<': '&lt;',
      '>': '&gt;',
      '"': '&quot;',
      "'": '&#39;',
    }
    return map[c] ?? c
  })

/**
 * Bottom-sheet style modal that renders the ceremony's share QR with the
 * Aeino mark overlaid, plus actions to download as PNG, share via the native
 * share sheet (where supported), or print on a 4-up card layout.
 *
 * Display uses a high error-correction (level="H") canvas so the logo cut-out
 * doesn't break scannability. The same canvas is reused as the export source
 * — guarantees the printed/shared/downloaded image is byte-identical to what
 * the host sees on screen.
 */
export default function QrShareModal({
  open,
  onClose,
  shortCode,
  ceremonyTitle,
  url,
}: Props) {
  const { t } = useTranslation()
  const wrapperRef = useRef<HTMLDivElement>(null)

  const effectiveUrl =
    url ?? `${window.location.origin}/ceremony/${shortCode}`

  // Lock body scroll + bind Escape while open.
  useEffect(() => {
    if (!open) return
    document.body.style.overflow = 'hidden'
    function onKey(e: KeyboardEvent): void {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => {
      document.body.style.overflow = ''
      window.removeEventListener('keydown', onKey)
    }
  }, [open, onClose])

  if (!open) return null

  function getCanvas(): HTMLCanvasElement | null {
    return wrapperRef.current?.querySelector('canvas') ?? null
  }

  async function handleDownload(): Promise<void> {
    const canvas = getCanvas()
    if (!canvas) return
    canvas.toBlob((blob) => {
      if (!blob) return
      const objectUrl = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = objectUrl
      a.download = `aeino-${shortCode}.png`
      document.body.appendChild(a)
      a.click()
      document.body.removeChild(a)
      // Revoke on next tick so the download has time to consume the URL.
      setTimeout(() => URL.revokeObjectURL(objectUrl), 1000)
    }, 'image/png')
  }

  async function handleShare(): Promise<void> {
    const canvas = getCanvas()
    if (!canvas) return
    canvas.toBlob(async (blob) => {
      if (!blob) return
      const file = new File([blob], `aeino-${shortCode}.png`, {
        type: 'image/png',
      })
      const shareData: ShareData = {
        files: [file],
        title: ceremonyTitle,
        text: t('ceremony.qr.share_text', { code: shortCode }),
        url: effectiveUrl,
      }
      // navigator.canShare may not exist in older browsers; treat absence
      // as "can't share files" and fall back to copying the URL.
      const canShare =
        typeof navigator.canShare === 'function' && navigator.canShare(shareData)
      if (canShare && typeof navigator.share === 'function') {
        try {
          await navigator.share(shareData)
        } catch {
          // User dismissed the native sheet — silent, not an error.
        }
      } else {
        const ok = await copyToClipboard(effectiveUrl)
        if (ok) {
          toast.success(t('ceremony.qr.url_copied'))
        } else {
          toast.error(t('ceremony.qr.share_unsupported'))
        }
      }
    }, 'image/png')
  }

  function handlePrint(): void {
    const canvas = getCanvas()
    if (!canvas) return
    const qrDataUrl = canvas.toDataURL('image/png')
    const w = window.open('', '_blank', 'width=600,height=820')
    if (!w) {
      toast.error(t('ceremony.qr.print_blocked'))
      return
    }
    const html = `<!DOCTYPE html>
<html dir="rtl" lang="fa">
<head>
<meta charset="utf-8">
<title>${escapeHtml(t('ceremony.qr.print_title'))} — ${escapeHtml(ceremonyTitle)}</title>
<style>
${vazirFontFaceCss()}
  @page { size: A6 portrait; margin: 10mm; }
  body {
    font-family: ${VAZIR_FONT_STACK};
    text-align: center;
    margin: 0;
    padding: 18px 12px;
    color: #14171a;
  }
  h1 { font-size: 16px; margin: 0 0 14px; font-weight: 700; line-height: 1.4; }
  img { width: 240px; height: 240px; display: block; margin: 0 auto 12px; }
  /* The short code is Vazir like everything else. It used to be monospace, for
     the even letter-spacing a guest needs when copying a code by hand — Vazir's
     tabular figures give the same column alignment without a second typeface. */
  .code {
    font-variant-numeric: tabular-nums;
    letter-spacing: 4px;
    font-size: 22px;
    font-weight: 700;
  }
  .url { font-size: 11px; color: #6b7280; margin-top: 6px; direction: ltr; }
  .hint { font-size: 11px; color: #6b7280; margin-top: 14px; line-height: 1.6; }
</style>
</head>
<body>
  <h1>${escapeHtml(ceremonyTitle)}</h1>
  <img src="${qrDataUrl}" alt="QR Code">
  <div class="code">${escapeHtml(shortCode)}</div>
  <div class="url">${escapeHtml(effectiveUrl)}</div>
  <p class="hint">${escapeHtml(t('ceremony.qr.print_hint'))}</p>
  <script>
    window.onload = function () {
      window.focus();
      window.print();
    };
    window.onafterprint = function () { window.close(); };
  </script>
</body>
</html>`
    w.document.write(html)
    w.document.close()
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="qr-share-title"
      className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/40 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        // Stop propagation so taps inside the card don't dismiss the modal.
        onClick={(e) => e.stopPropagation()}
        dir="rtl"
        className="w-full max-w-sm bg-white rounded-t-3xl sm:rounded-3xl shadow-xl flex flex-col"
        style={{ paddingBottom: 'env(safe-area-inset-bottom)' }}
      >
        {/* header */}
        <div className="flex items-center justify-between px-5 pt-5 pb-2">
          <h2 id="qr-share-title" className="text-sm font-bold text-gray-800">
            {t('ceremony.qr.modal_title')}
          </h2>
          <button
            onClick={onClose}
            aria-label={t('buttons.close')}
            className="w-9 h-9 flex items-center justify-center rounded-xl hover:bg-gray-100 transition-colors"
          >
            <X size={18} className="text-gray-500" />
          </button>
        </div>

        {/* QR card */}
        <div className="px-5 pt-2 pb-4">
          <div className="bg-white border-2 border-gray-100 rounded-2xl py-5 flex flex-col items-center">
            <div ref={wrapperRef}>
              <QRCodeCanvas
                value={effectiveUrl}
                size={220}
                level="H"
                bgColor="#ffffff"
                fgColor="#14171a"
                imageSettings={{
                  src: aeinoMarkUrl,
                  height: 44,
                  width: 44,
                  excavate: true,
                }}
              />
            </div>
            <p className="mt-4 text-2xl font-black text-gray-800 font-mono tracking-widest" dir="ltr">
              {shortCode}
            </p>
            <p className="mt-1 text-xs text-gray-400" dir="ltr">
              {effectiveUrl}
            </p>
          </div>
        </div>

        {/* action grid */}
        <div className="px-5 pb-5 grid grid-cols-3 gap-2">
          <button
            onClick={handleDownload}
            className="flex flex-col items-center justify-center gap-1 py-3 rounded-xl bg-amber-50 text-primary active:scale-95 transition-transform"
          >
            <Download size={18} />
            <span className="text-[11px] font-bold">{t('ceremony.qr.btn_download')}</span>
          </button>
          <button
            onClick={handleShare}
            className="flex flex-col items-center justify-center gap-1 py-3 rounded-xl bg-amber-50 text-primary active:scale-95 transition-transform"
          >
            <Share2 size={18} />
            <span className="text-[11px] font-bold">{t('ceremony.qr.btn_share')}</span>
          </button>
          <button
            onClick={handlePrint}
            className="flex flex-col items-center justify-center gap-1 py-3 rounded-xl bg-amber-50 text-primary active:scale-95 transition-transform"
          >
            <Printer size={18} />
            <span className="text-[11px] font-bold">{t('ceremony.qr.btn_print')}</span>
          </button>
        </div>
      </div>
    </div>
  )
}
