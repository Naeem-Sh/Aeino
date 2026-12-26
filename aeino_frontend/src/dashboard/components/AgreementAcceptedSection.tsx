import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useQuery } from '@tanstack/react-query'
import { ChevronDown, ChevronUp, FileCheck2 } from 'lucide-react'
import { QRCodeCanvas } from 'qrcode.react'

import { publicApi } from '@api/client'
import type { AgreementAcceptedOut } from '@shared/types/ceremony'
import AgreementViewer from '@shared/ui/AgreementViewer'

interface Props {
  ceremonyId: number
  /**
   * Present once the ceremony is published, absent before. ماده ۱۱ of the
   * contract itself promises that "شناسه‌های اختصاصی" are attached *after*
   * signing — this is that attachment. It is composed onto `content_html`
   * here, at view/export time only: the signed snapshot this component reads
   * (`data.content_html`, frozen and hash-anchored per ADR 0026) is never
   * mutated, since `short_code` genuinely did not exist at signing time and
   * cannot be retroactively inserted into an already-hashed document.
   */
  shortCode?: string | null
  ceremonyTitle?: string
}

/** Canvas pixels the QR renders at — high enough to stay crisp in a printed/exported document. */
const QR_CANVAS_SIZE = 240
/** Display size (px) the QR image is embedded at, in both the HTML view and the PDF export. */
const QR_DISPLAY_SIZE = 150

function toJalaliShort(iso: string | null): string {
  if (!iso) return '—'
  try {
    return new Intl.DateTimeFormat('fa-IR', {
      calendar: 'persian',
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
    }).format(new Date(iso))
  } catch {
    return iso
  }
}

/**
 * Read-only view of the *frozen* agreement a host accepted for this ceremony
 * (ADR 0026 / AG-4). The snapshot is immutable, so this always shows the host
 * their own version — never the currently-active one. Renders nothing until an
 * acceptance exists (legacy/draft ceremonies return accepted=false).
 */
export default function AgreementAcceptedSection({
  ceremonyId,
  shortCode,
  ceremonyTitle,
}: Props) {
  const { t } = useTranslation()
  const [open, setOpen] = useState(false)
  const qrWrapperRef = useRef<HTMLDivElement>(null)
  const [qrDataUrl, setQrDataUrl] = useState<string | null>(null)

  const publicUrl = shortCode ? `${window.location.origin}/ceremony/${shortCode}` : null

  // The canvas only exists in the DOM once the section is expanded (it's
  // nested under `{open && (...)}` below), so `open` has to be a dependency
  // too — otherwise the first expand would find a still-null ref, because
  // this effect last ran while the canvas hadn't mounted yet. It draws
  // synchronously (no logo overlay here, unlike QrShareModal — a plain code
  // is simpler and there is no click-triggered moment to be sure an
  // overlaid image has finished loading), so reading it back right after is
  // reliable once the ref is actually populated.
  useEffect(() => {
    if (!publicUrl || !open) {
      setQrDataUrl(null)
      return
    }
    const canvas = qrWrapperRef.current?.querySelector('canvas')
    setQrDataUrl(canvas ? canvas.toDataURL('image/png') : null)
  }, [publicUrl, open])

  const query = useQuery<AgreementAcceptedOut>({
    queryKey: ['ceremony', 'agreement-accepted', ceremonyId],
    queryFn: () =>
      publicApi
        .get<AgreementAcceptedOut>('/ceremonies/agreement-accepted', {
          params: { id: ceremonyId },
        })
        .then((r) => r.data),
    enabled: !!ceremonyId,
    staleTime: Infinity, // immutable snapshot — it can never change
  })

  const data = query.data
  if (!data || !data.accepted || !data.content_html) return null

  // Never written back to the server, never re-hashed — a presentation-only
  // addition composed onto the frozen signed text for the *downloaded copy*
  // only. Uses the same tag vocabulary AgreementViewer's typography classes
  // and `buildAgreementDocx`'s HTML walker already understand (p, hr, img).
  const addendumHtml =
    shortCode && qrDataUrl
      ? `<hr/><p>&nbsp;</p><p><strong>${t('ceremony.agreement.addendum_title')}</strong></p>` +
        `<p>${t('ceremony.agreement.addendum_code_label')}: <strong>${shortCode}</strong></p>` +
        `<p><img src="${qrDataUrl}" alt="${t('ceremony.agreement.addendum_qr_alt')}" ` +
        `width="${QR_DISPLAY_SIZE}" height="${QR_DISPLAY_SIZE}" /></p>`
      : ''

  return (
    <section className="bg-white rounded-2xl border border-gray-100 p-4">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="w-full flex items-center justify-between"
      >
        <div className="flex items-center gap-2 text-sm font-bold text-gray-700">
          <FileCheck2 size={16} className="text-primary" />
          <span>{t('ceremony.agreement.accepted_title')}</span>
        </div>
        {open ? (
          <ChevronUp size={18} className="text-gray-400" />
        ) : (
          <ChevronDown size={18} className="text-gray-400" />
        )}
      </button>

      <p className="text-xs text-gray-400 mt-1.5">
        {t('ceremony.agreement.accepted_meta', {
          version: data.version ?? '',
          date: toJalaliShort(data.accepted_at),
        })}
      </p>

      {open && (
        <div className="mt-3">
          {shortCode && (
            // Off-screen — only its rendered bitmap (via toDataURL) is used.
            // A canvas draws to its backing buffer regardless of CSS display,
            // so this stays reliable even though nothing here is visible.
            <div ref={qrWrapperRef} className="hidden" aria-hidden="true">
              <QRCodeCanvas
                value={publicUrl ?? ''}
                size={QR_CANVAS_SIZE}
                level="H"
                bgColor="#ffffff"
                fgColor="#14171a"
              />
            </div>
          )}

          <AgreementViewer
            contentHtml={data.content_html + addendumHtml}
            title={data.title ?? ceremonyTitle}
            filename={`agreement-${data.version ?? 'accepted'}`}
            version={data.version}
            acceptedAt={data.accepted_at}
          />

          {!shortCode && (
            <p className="text-xs text-gray-400 mt-2">
              {t('ceremony.agreement.addendum_pending_hint')}
            </p>
          )}
        </div>
      )}
    </section>
  )
}
