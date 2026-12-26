/**
 * Sanitized agreement HTML → a real Word document.
 *
 * The download used to be an HTML string in a `Blob` typed `application/msword`
 * and named `.doc`. That trick stopped working: a `.doc` is an OLE2 compound
 * file, so the bytes never matched the extension, and Office blocks the
 * mismatch by default — Word refuses to open it and Windows does not recognise
 * it as a document either. Nothing about it was salvageable by tweaking the
 * MIME or the BOM; the file has to actually be a Word file.
 *
 * So we emit genuine OOXML via `docx`, mirroring how `recipientImport.ts`
 * already emits genuine XLSX via `exceljs` for the invite-recipients import
 * template: the writer is `await import`ed inside the click handler, so it
 * lands in its own chunk and costs the public bundle nothing until a host
 * asks for the file.
 *
 * The input is the same server-sanitized body the viewer renders (nh3
 * allow-list, ADR 0026 / AG-1). Everything that allow-list permits is mapped
 * here — a contract that silently dropped its fee table on export would be
 * worse than no export at all.
 *
 * Currently uncalled (ADR 0041 v0.7): Word download was removed from the host
 * detail page (`AgreementViewer` now offers PDF only — Word is admin-only,
 * via the Agreements page's own unrelated "download original template"
 * mechanism). Kept rather than deleted: this writer is complete and tested,
 * including the `<img>`/`ImageRun` support added for the code+QR addendum
 * (ADR 0041 v0.6), and is the natural starting point if a per-ceremony Word
 * export is ever added somewhere (e.g. an admin tool) — see the ADR.
 */

import type { IRunStylePropertiesOptions, Paragraph, ParagraphChild, Table } from 'docx'

type DocxModule = typeof import('docx')

/**
 * Inline marks carried down the tree while walking a block's children. Plain
 * booleans, not the writer's own run options — `underline` is an object there,
 * and this is a set of flags to accumulate, not formatting to apply yet.
 */
interface InlineFormat {
  bold?: boolean
  italics?: boolean
  underline?: boolean
  strike?: boolean
}

type Block = Paragraph | Table

/** Word measures indents in twips; 360 is the usual one-level list step. */
const INDENT_STEP = 360

/** Reference name for the ordered-list numbering defined on the document. */
const OL_NUMBERING = 'agreement-ordered'

const HEADING_TAGS = ['h1', 'h2', 'h3', 'h4', 'h5', 'h6'] as const

function tagOf(node: Node): string {
  return node.nodeType === Node.ELEMENT_NODE ? (node as Element).tagName.toLowerCase() : ''
}

/**
 * Persian is a complex script, and Word keeps a *separate* set of properties
 * for it: `b` styles Latin runs, `bCs` styles complex-script ones. Setting only
 * the former leaves Persian bold text rendering regular, which is exactly what
 * a contract's emphasis must not do. Same story for italics and font size.
 */
function runProps(fmt: InlineFormat, d: DocxModule): IRunStylePropertiesOptions {
  return {
    rightToLeft: true,
    ...(fmt.bold ? { bold: true, boldComplexScript: true } : {}),
    ...(fmt.italics ? { italics: true, italicsComplexScript: true } : {}),
    ...(fmt.underline ? { underline: { type: d.UnderlineType.SINGLE } } : {}),
    ...(fmt.strike ? { strike: true } : {}),
  }
}

/**
 * Collapse HTML whitespace the way a browser would. Without this, the newlines
 * and indentation between the source tags become visible gaps in the document.
 */
function normalizeText(value: string): string {
  return value.replace(/\s+/g, ' ')
}

type DocxImageType = 'png' | 'jpg' | 'gif' | 'bmp'

/**
 * Decode a `data:image/...;base64,...` URI into the raw bytes `docx.ImageRun`
 * needs. The only source of these in agreement HTML today is the code+QR
 * addendum `AgreementAcceptedSection` composes client-side (never admin-typed
 * content, which the server sanitizer strips `<img>` from entirely) — but this
 * decodes whatever `src` it is given, so it stays correct if that ever changes.
 */
function decodeDataUrlImage(src: string): { type: DocxImageType; bytes: Uint8Array } | null {
  const match = /^data:image\/(png|jpe?g|gif|bmp);base64,(.+)$/i.exec(src)
  if (!match) return null
  const mime = match[1]!.toLowerCase()
  const type: DocxImageType = mime === 'jpeg' ? 'jpg' : (mime as DocxImageType)
  const binary = atob(match[2]!)
  const bytes = new Uint8Array(binary.length)
  for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i)
  return { type, bytes }
}

/** Flatten one block element's children into Word runs, carrying marks down. */
function collectRuns(d: DocxModule, node: Node, fmt: InlineFormat): ParagraphChild[] {
  const out: ParagraphChild[] = []

  for (const child of Array.from(node.childNodes)) {
    if (child.nodeType === Node.TEXT_NODE) {
      const text = normalizeText(child.textContent ?? '')
      if (text.trim() === '' && out.length === 0) continue
      if (text !== '') out.push(new d.TextRun({ text, ...runProps(fmt, d) }))
      continue
    }
    if (child.nodeType !== Node.ELEMENT_NODE) continue

    const el = child as Element
    switch (tagOf(el)) {
      case 'br':
        out.push(new d.TextRun({ break: 1, ...runProps(fmt, d) }))
        break
      case 'strong':
      case 'b':
        out.push(...collectRuns(d, el, { ...fmt, bold: true }))
        break
      case 'em':
      case 'i':
        out.push(...collectRuns(d, el, { ...fmt, italics: true }))
        break
      case 'u':
        out.push(...collectRuns(d, el, { ...fmt, underline: true }))
        break
      case 's':
        out.push(...collectRuns(d, el, { ...fmt, strike: true }))
        break
      case 'img': {
        const src = el.getAttribute('src')
        const image = src ? decodeDataUrlImage(src) : null
        // A data URI docx can't decode (or no src at all) drops silently
        // rather than throwing — an admin-authored contract must still
        // export even if one image is malformed.
        if (image) {
          const width = Number(el.getAttribute('width')) || 120
          const height = Number(el.getAttribute('height')) || 120
          out.push(
            new d.ImageRun({
              type: image.type,
              data: image.bytes,
              transformation: { width, height },
            }),
          )
        }
        break
      }
      case 'a': {
        const href = el.getAttribute('href')
        const children = collectRuns(d, el, fmt)
        // A link with no href is just text; only a real target earns a
        // hyperlink, since Word renders a dead one as a clickable no-op.
        if (href) out.push(new d.ExternalHyperlink({ children, link: href }))
        else out.push(...children)
        break
      }
      default:
        // span, code and anything else inline the allow-list permits: keep the
        // text, drop the wrapper. `code` deliberately does not switch to a
        // monospace face — CLAUDE.md § Font Policy allows exactly two of those,
        // and neither is a contract.
        out.push(...collectRuns(d, el, fmt))
    }
  }

  return out
}

interface BlockContext {
  /** Nesting depth of the enclosing list, or -1 outside any list. */
  listLevel: number
  /** Extra indent (twips) from an enclosing blockquote. */
  indent: number
}

function paragraph(
  d: DocxModule,
  children: ParagraphChild[],
  extra: Record<string, unknown>,
): Paragraph {
  return new d.Paragraph({
    bidirectional: true,
    alignment: d.AlignmentType.START,
    children,
    ...extra,
  })
}

function buildTable(d: DocxModule, el: Element): Table {
  const rows = Array.from(el.querySelectorAll('tr')).map((tr) => {
    const cells = Array.from(tr.children).filter((c) =>
      ['td', 'th'].includes(tagOf(c)),
    )
    return new d.TableRow({
      children: cells.map((cell) => {
        const isHeader = tagOf(cell) === 'th'
        return new d.TableCell({
          shading: isHeader ? { fill: 'F3F4F6' } : undefined,
          columnSpan: Number(cell.getAttribute('colspan') ?? 1) || 1,
          rowSpan: Number(cell.getAttribute('rowspan') ?? 1) || 1,
          children: [
            paragraph(d, collectRuns(d, cell, { bold: isHeader }), {
              spacing: { before: 40, after: 40 },
            }),
          ],
        })
      }),
    })
  })

  return new d.Table({
    rows,
    width: { size: 100, type: d.WidthType.PERCENTAGE },
    // Word lays a table out left-to-right unless told otherwise, which puts the
    // first column of a Persian table on the wrong side.
    visuallyRightToLeft: true,
  })
}

function buildBlocks(d: DocxModule, nodes: Iterable<Node>, ctx: BlockContext): Block[] {
  const out: Block[] = []

  for (const node of Array.from(nodes)) {
    if (node.nodeType === Node.TEXT_NODE) {
      // Bare text between blocks (the markdown seed produces some) still has to
      // reach the document.
      const text = normalizeText(node.textContent ?? '')
      if (text.trim() !== '') {
        out.push(
          paragraph(d, [new d.TextRun({ text, ...runProps({}, d) })], {
            indent: ctx.indent ? { start: ctx.indent } : undefined,
          }),
        )
      }
      continue
    }
    if (node.nodeType !== Node.ELEMENT_NODE) continue

    const el = node as Element
    const tag = tagOf(el)
    const indent = ctx.indent ? { start: ctx.indent } : undefined

    if (HEADING_TAGS.includes(tag as (typeof HEADING_TAGS)[number])) {
      const level = Number(tag.slice(1))
      out.push(
        paragraph(d, collectRuns(d, el, { bold: true }), {
          heading: [
            d.HeadingLevel.HEADING_1,
            d.HeadingLevel.HEADING_2,
            d.HeadingLevel.HEADING_3,
            d.HeadingLevel.HEADING_4,
            d.HeadingLevel.HEADING_5,
            d.HeadingLevel.HEADING_6,
          ][level - 1],
          indent,
        }),
      )
      continue
    }

    switch (tag) {
      case 'ul':
      case 'ol': {
        const ordered = tag === 'ol'
        const level = ctx.listLevel + 1
        for (const li of Array.from(el.children).filter((c) => tagOf(c) === 'li')) {
          // Split the item's own text from any list nested inside it, so the
          // sub-list becomes its own indented items instead of being flattened
          // into the parent's line.
          const nested = Array.from(li.children).filter((c) =>
            ['ul', 'ol'].includes(tagOf(c)),
          )
          const inline = Array.from(li.childNodes).filter((c) => !nested.includes(c as Element))

          const runs = collectRuns(d, wrap(li, inline), {})
          if (runs.length > 0) {
            out.push(
              paragraph(d, runs, {
                ...(ordered
                  ? { numbering: { reference: OL_NUMBERING, level: Math.min(level, 2) } }
                  : { bullet: { level: Math.min(level, 2) } }),
                indent: ctx.indent ? { start: ctx.indent } : undefined,
              }),
            )
          }
          out.push(...buildBlocks(d, nested, { ...ctx, listLevel: level }))
        }
        break
      }

      case 'table':
        out.push(buildTable(d, el))
        // A table and the paragraph after it collide without a spacer, and Word
        // cannot even place two adjacent tables without one.
        out.push(paragraph(d, [], { spacing: { after: 120 } }))
        break

      case 'blockquote':
        out.push(
          ...buildBlocks(d, el.childNodes, {
            ...ctx,
            indent: ctx.indent + INDENT_STEP,
          }),
        )
        break

      case 'hr':
        out.push(paragraph(d, [], { thematicBreak: true }))
        break

      case 'pre':
        // Preformatted text is the one place the source newlines are meaningful.
        for (const line of (el.textContent ?? '').split('\n')) {
          out.push(
            paragraph(d, [new d.TextRun({ text: line, ...runProps({}, d) })], { indent }),
          )
        }
        break

      case 'div':
        // A div is a grouping, not a paragraph: recurse so its block children
        // keep their own shapes. A div holding only inline content still needs
        // a paragraph of its own, which the fallback below provides.
        if (Array.from(el.children).some((c) => isBlockTag(tagOf(c)))) {
          out.push(...buildBlocks(d, el.childNodes, ctx))
          break
        }
        out.push(paragraph(d, collectRuns(d, el, {}), { indent }))
        break

      default: {
        // p, and any inline element that appears at block level.
        const runs = collectRuns(d, el, {})
        if (runs.length > 0) out.push(paragraph(d, runs, { indent }))
      }
    }
  }

  return out
}

function isBlockTag(tag: string): boolean {
  return ['p', 'div', 'ul', 'ol', 'table', 'blockquote', 'pre', 'hr', ...HEADING_TAGS].includes(
    tag,
  )
}

/** A throwaway element holding `nodes`, so `collectRuns` can walk them. */
function wrap(source: Element, nodes: ChildNode[]): Element {
  const holder = source.ownerDocument.createElement('span')
  for (const n of nodes) holder.appendChild(n.cloneNode(true))
  return holder
}

/**
 * Build a real `.docx` from the sanitized agreement body.
 *
 * @param contentHtml Server-sanitized HTML — the same string the viewer renders.
 * @param title Document title, used for the Word title bar and metadata.
 */
export async function buildAgreementDocx(contentHtml: string, title: string): Promise<Blob> {
  const d = await import('docx')

  const parsed = new DOMParser().parseFromString(contentHtml, 'text/html')
  const blocks = buildBlocks(d, parsed.body.childNodes, { listLevel: -1, indent: 0 })

  // Vazir here is a *request*, not a guarantee: this file is opened by Word on
  // the reader's own machine, where a web `@font-face` means nothing and the
  // app's copy of the font is out of reach. It renders in Vazir for anyone who
  // has it installed and degrades through the usual chain for anyone who does
  // not — the most this format can promise. See CLAUDE.md § Font Policy.
  const font = 'Vazir'
  const heading = (size: number) => ({
    run: { font, size, bold: true, boldComplexScript: true, color: '111827' },
    paragraph: { spacing: { before: 240, after: 120 } },
  })

  const doc = new d.Document({
    title,
    description: title,
    styles: {
      default: {
        document: {
          run: { font, size: 22, sizeComplexScript: 22 },
          paragraph: { spacing: { after: 120, line: 300 } },
        },
        heading1: heading(32),
        heading2: heading(28),
        heading3: heading(26),
        heading4: heading(24),
        heading5: heading(22),
        heading6: heading(22),
      },
      // `docDefaults` alone leaves body paragraphs pointing at a `Normal` style
      // that the package never defines. Word falls back gracefully, but stricter
      // readers (python-docx, some converters) treat the dangling reference as a
      // missing style — cheap to define, so define it.
      paragraphStyles: [
        {
          id: 'Normal',
          name: 'Normal',
          quickFormat: true,
          run: { font, size: 22, sizeComplexScript: 22 },
          paragraph: { spacing: { after: 120, line: 300 } },
        },
      ],
    },
    numbering: {
      config: [
        {
          reference: OL_NUMBERING,
          levels: [0, 1, 2].map((level) => ({
            level,
            format: d.LevelFormat.DECIMAL,
            text: `%${level + 1}.`,
            alignment: d.AlignmentType.START,
            style: {
              paragraph: {
                indent: { start: INDENT_STEP * (level + 1), hanging: INDENT_STEP },
              },
            },
          })),
        },
      ],
    },
    sections: [
      {
        properties: { page: { margin: { top: 1134, bottom: 1134, left: 1134, right: 1134 } } },
        children: [
          new d.Paragraph({
            bidirectional: true,
            alignment: d.AlignmentType.CENTER,
            heading: d.HeadingLevel.TITLE,
            children: [
              new d.TextRun({
                text: title,
                font,
                size: 36,
                sizeComplexScript: 36,
                bold: true,
                boldComplexScript: true,
                rightToLeft: true,
              }),
            ],
          }),
          ...blocks,
        ],
      },
    ],
  })

  return d.Packer.toBlob(doc)
}
