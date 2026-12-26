/**
 * Rendered DOM node → a real PDF file.
 *
 * jsPDF's own text mode does not shape Persian correctly — Arabic-script glyph
 * joining and RTL ordering need a real text-shaping engine, which is exactly
 * what the browser already did when it painted the node onto the screen. So
 * this does not re-parse the node into PDF text objects — it rasterizes the
 * already-correctly-rendered live node with `html2canvas` and lays the result
 * into `jsPDF` as a paginated image. The trade is a non-selectable PDF in
 * exchange for guaranteed-correct Persian rendering with zero shaping code to
 * get wrong.
 *
 * Generic on purpose — the agreement viewer and the gift receipt both hand it
 * a live node and get back a downloadable PDF; a third caller needs no new
 * writer, just this one. Both callers `await import` it inside their click
 * handler, so html2canvas + jsPDF cost nothing until a user actually presses
 * a download button.
 *
 * Two page modes, chosen per caller by what the node actually is:
 *  - 'a4' (default): paginated A4 bands. Right for a long, potentially
 *    multi-page document — the agreement text this was written for.
 *  - 'fit': one page sized to the node's own aspect ratio, no pagination.
 *    Right for a short, card-shaped node like a receipt — an A4 sheet would
 *    be almost entirely blank margin, and a receipt is never long enough to
 *    need a second page (splitting one across a page boundary would be worse
 *    than either problem).
 */

/** A4 at 96 CSS px/in, which is what html2canvas's default scale assumes. */
const A4_WIDTH_MM = 210
const A4_HEIGHT_MM = 297
/** CSS px → mm at 96 CSS px/in (25.4mm / 96px), for 'fit' mode's page size. */
const MM_PER_CSS_PX = 25.4 / 96
const RENDER_SCALE = 2 // sharper glyphs than a 1:1 raster would give

/**
 * CSS-px height of one 'a4' page for a node rendered at the given CSS-px
 * width — the same page height the loop below cuts on, just expressed in the
 * live DOM's own units instead of the rasterized (RENDER_SCALE-multiplied)
 * canvas's. `RENDER_SCALE` cancels out of the ratio, so this needs none of
 * it: a node this wide always paginates into pages this tall, regardless of
 * capture resolution.
 *
 * Lets a caller line up a per-page decoration — a repeating watermark, page
 * numbers, anything meant to land in the same spot on every physical page —
 * with the real page boundaries `renderNodeToPdf`'s 'a4' mode will cut,
 * without duplicating the A4 math or reaching into this module's internals.
 */
export function a4PageHeightPx(nodeWidthPx: number): number {
  return (A4_HEIGHT_MM / A4_WIDTH_MM) * nodeWidthPx
}

export async function renderNodeToPdf(
  node: HTMLElement,
  title?: string | null,
  options?: { paperSize?: 'a4' | 'fit' },
): Promise<Blob> {
  const paperSize = options?.paperSize ?? 'a4'
  const html2canvas = (await import('html2canvas')).default
  const { jsPDF } = await import('jspdf')

  // A caller's node may be clipped to a scroll box (e.g. the agreement
  // viewer's `max-h-72 overflow-y-auto`) so a long text reads inline without
  // growing the page. A PDF has no such box — it must capture everything the
  // node *could* scroll to, so the clip is lifted on the live node for the
  // snapshot and restored immediately after, whether the capture succeeds or
  // not. A node with no clipping of its own (its inline styles are empty) is
  // unaffected — this is a no-op restore for those callers.
  const prevMaxHeight = node.style.maxHeight
  const prevOverflow = node.style.overflow
  const prevHeight = node.style.height
  const prevScrollTop = node.scrollTop
  node.style.maxHeight = 'none'
  node.style.overflow = 'visible'
  node.style.height = 'auto'

  try {
    const canvas = await html2canvas(node, {
      scale: RENDER_SCALE,
      useCORS: true,
      backgroundColor: '#ffffff',
    })

    if (paperSize === 'fit') {
      const widthMm = (canvas.width / RENDER_SCALE) * MM_PER_CSS_PX
      const heightMm = (canvas.height / RENDER_SCALE) * MM_PER_CSS_PX
      const pdf = new jsPDF({
        unit: 'mm',
        format: [widthMm, heightMm],
        orientation: widthMm > heightMm ? 'landscape' : 'portrait',
      })
      pdf.addImage(canvas.toDataURL('image/jpeg', 0.92), 'JPEG', 0, 0, widthMm, heightMm)
      if (title) pdf.setProperties({ title })
      return pdf.output('blob')
    }

    const pdf = new jsPDF({ unit: 'mm', format: 'a4', orientation: 'portrait' })
    const pxPerMm = canvas.width / A4_WIDTH_MM
    const pageHeightPx = Math.floor(A4_HEIGHT_MM * pxPerMm)

    // Slice the tall source canvas into A4-height bands rather than scaling
    // the whole thing onto one page — a long document is almost never one
    // page, and jsPDF's `addImage` has no built-in pagination of its own.
    let renderedPx = 0
    let isFirstPage = true
    while (renderedPx < canvas.height) {
      const sliceHeightPx = Math.min(pageHeightPx, canvas.height - renderedPx)
      const slice = document.createElement('canvas')
      slice.width = canvas.width
      slice.height = sliceHeightPx
      const ctx = slice.getContext('2d')
      if (!ctx) break
      ctx.drawImage(
        canvas,
        0,
        renderedPx,
        canvas.width,
        sliceHeightPx,
        0,
        0,
        canvas.width,
        sliceHeightPx,
      )
      if (!isFirstPage) pdf.addPage()
      pdf.addImage(
        slice.toDataURL('image/jpeg', 0.92),
        'JPEG',
        0,
        0,
        A4_WIDTH_MM,
        sliceHeightPx / pxPerMm,
      )
      renderedPx += sliceHeightPx
      isFirstPage = false
    }

    if (title) pdf.setProperties({ title })
    return pdf.output('blob')
  } finally {
    node.style.maxHeight = prevMaxHeight
    node.style.overflow = prevOverflow
    node.style.height = prevHeight
    node.scrollTop = prevScrollTop
  }
}
