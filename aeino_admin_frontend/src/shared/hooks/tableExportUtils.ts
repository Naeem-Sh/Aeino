import { saveAs } from 'file-saver'

import { VAZIR_FONT_STACK, vazirFontFaceCss } from '@shared/assets/fonts'

// ─────────────────────────────────────────────────────────────────────────────
// Column descriptor used by all export methods
// ─────────────────────────────────────────────────────────────────────────────

export interface ExportColumnDef {
  label: string
  dataIndex: string
  renderText?: (value: unknown, record: Record<string, unknown>) => string | number
  width?: number
}

// ─────────────────────────────────────────────────────────────────────────────
// HTML escape
// ─────────────────────────────────────────────────────────────────────────────

function esc(s: string | number): string {
  return String(s)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}

// ─────────────────────────────────────────────────────────────────────────────
// Cell value extraction
// ─────────────────────────────────────────────────────────────────────────────

function cellValue(
  col: ExportColumnDef,
  row: Record<string, unknown>,
): string | number {
  const raw = row[col.dataIndex]
  if (col.renderText) return col.renderText(raw, row)
  if (raw == null) return ''
  if (typeof raw === 'number') return raw
  return String(raw)
}

// ─────────────────────────────────────────────────────────────────────────────
// Excel formula-injection sanitizer (OWASP CSV Injection)
// ─────────────────────────────────────────────────────────────────────────────

const FORMULA_LEAD = /^[=+\-@|\r\n\t]/

export function sanitizeExcelCell(value: string | number): string | number {
  if (typeof value === 'number') return value
  const s = String(value ?? '')
  if (s.length === 0) return s
  return FORMULA_LEAD.test(s) ? "'" + s : s
}

// ─────────────────────────────────────────────────────────────────────────────
// Minimal inline printHtml (no dependency on @shared/print module)
// Uses a hidden iframe so the main page is never disrupted.
// ─────────────────────────────────────────────────────────────────────────────

function printHtml(htmlContent: string): Promise<void> {
  return new Promise<void>((resolve, reject) => {
    const iframe = document.createElement('iframe')
    iframe.style.cssText = 'position:absolute;left:-9999px;top:0;width:0;height:0;border:0'
    document.body.appendChild(iframe)

    const doc = iframe.contentDocument ?? iframe.contentWindow?.document
    if (!doc) {
      document.body.removeChild(iframe)
      reject(new Error('iframe document unavailable'))
      return
    }

    doc.open()
    doc.write(htmlContent)
    doc.close()

    const cleanup = () => {
      try { document.body.removeChild(iframe) } catch { /* already removed */ }
      resolve()
    }

    iframe.onload = () => {
      try {
        iframe.contentWindow?.focus()
        iframe.contentWindow?.print()
      } finally {
        setTimeout(cleanup, 500)
      }
    }
  })
}

// ─────────────────────────────────────────────────────────────────────────────
// Print
// ─────────────────────────────────────────────────────────────────────────────

export async function printTable(
  cols: ExportColumnDef[],
  data: Record<string, unknown>[],
  title: string,
  dir: 'rtl' | 'ltr' = 'rtl',
): Promise<void> {
  const html = buildTableHtml(cols, data, title, dir)
  await printHtml(html)
}

// ─────────────────────────────────────────────────────────────────────────────
// PDF
// ─────────────────────────────────────────────────────────────────────────────

export async function exportToPdf(
  cols: ExportColumnDef[],
  data: Record<string, unknown>[],
  title: string,
  dir: 'rtl' | 'ltr' = 'rtl',
): Promise<void> {
  const [{ jsPDF }, { default: html2canvas }] = await Promise.all([
    import('jspdf'),
    import('html2canvas'),
  ])

  // This container is mounted into the live panel document (off-screen) and
  // rasterised by html2canvas, so it inherits the app's already-loaded Vazir —
  // no @font-face needed here, unlike the print iframe below.
  const container = document.createElement('div')
  container.style.cssText = [
    'position:absolute', 'left:-9999px', 'top:0',
    'width:1100px', 'background:#fff', 'padding:24px',
    `direction:${dir}`,
    `font-family:${VAZIR_FONT_STACK}`,
    'font-size:12px', 'color:#1a1a1a',
  ].join(';')
  container.innerHTML = buildTableContent(cols, data, title)
  document.body.appendChild(container)

  try {
    const canvas = await html2canvas(container, {
      scale: 1.5,
      useCORS: true,
      logging: false,
      backgroundColor: '#ffffff',
    })

    const pdf = new jsPDF({ orientation: 'landscape', unit: 'mm', format: 'a4' })
    const pageW = pdf.internal.pageSize.getWidth()
    const pageH = pdf.internal.pageSize.getHeight()
    const imgW = pageW
    const imgH = (canvas.height * imgW) / canvas.width
    const imgData = canvas.toDataURL('image/png')

    let remaining = imgH
    let yOffset = 0
    pdf.addImage(imgData, 'PNG', 0, yOffset, imgW, imgH)
    remaining -= pageH

    while (remaining > 0) {
      yOffset -= pageH
      pdf.addPage()
      pdf.addImage(imgData, 'PNG', 0, yOffset, imgW, imgH)
      remaining -= pageH
    }

    pdf.save(`${title}.pdf`)
  } finally {
    document.body.removeChild(container)
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// Excel
// ─────────────────────────────────────────────────────────────────────────────

const PRIMARY_ARGB = 'FF1677FF'
const HEADER_TEXT = 'FFFFFFFF'
const ALT_ROW_ARGB = 'FFF5F7FA'
const BORDER_ARGB = 'FFD9D9D9'

export async function exportToExcel(
  cols: ExportColumnDef[],
  data: Record<string, unknown>[],
  title: string,
): Promise<void> {
  const ExcelJS = (await import('exceljs')).default

  const wb = new ExcelJS.Workbook()
  wb.creator = 'Aeino Admin'
  const ws = wb.addWorksheet('داده', { views: [{ rightToLeft: true }] })

  const colCount = cols.length

  ws.mergeCells(1, 1, 1, colCount)
  const titleCell = ws.getCell(1, 1)
  titleCell.value = title
  titleCell.font = { bold: true, size: 14, name: 'Calibri' }
  titleCell.alignment = { horizontal: 'center', vertical: 'middle', readingOrder: 'rtl' }
  titleCell.fill = { type: 'pattern', pattern: 'solid', fgColor: { argb: 'FFEEF2FF' } }
  ws.getRow(1).height = 30

  const headerRow = ws.addRow(cols.map((c) => c.label))
  headerRow.height = 22
  headerRow.eachCell((cell) => {
    cell.font = { bold: true, color: { argb: HEADER_TEXT }, size: 11, name: 'Calibri' }
    cell.fill = { type: 'pattern', pattern: 'solid', fgColor: { argb: PRIMARY_ARGB } }
    cell.alignment = { horizontal: 'center', vertical: 'middle', readingOrder: 'rtl' }
    cell.border = { bottom: { style: 'thin', color: { argb: BORDER_ARGB } } }
  })

  data.forEach((row, i) => {
    const values = cols.map((c) => sanitizeExcelCell(cellValue(c, row)))
    const dr = ws.addRow(values)
    dr.height = 18
    const isAlt = i % 2 === 1
    dr.eachCell((cell, colNum) => {
      cell.alignment = { vertical: 'middle', readingOrder: 'rtl' }
      if (isAlt) {
        cell.fill = { type: 'pattern', pattern: 'solid', fgColor: { argb: ALT_ROW_ARGB } }
      }
      cell.border = {
        bottom: { style: 'hair', color: { argb: BORDER_ARGB } },
        left: colNum === 1 ? { style: 'thin', color: { argb: BORDER_ARGB } } : undefined,
        right: colNum === colCount ? { style: 'thin', color: { argb: BORDER_ARGB } } : undefined,
      }
    })
  })

  ws.columns = cols.map((c) => {
    const dataMax = Math.max(
      ...data.slice(0, 50).map((row) => String(cellValue(c, row)).length),
    )
    return { width: Math.max(c.width ?? 0, c.label.length + 2, dataMax + 2, 10) }
  })

  ws.views = [{ state: 'frozen', ySplit: 2, rightToLeft: true }]

  const buffer = await wb.xlsx.writeBuffer()
  const blob = new Blob([buffer as ArrayBuffer], {
    type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
  })
  saveAs(blob, `${title}.xlsx`)
}

// ─────────────────────────────────────────────────────────────────────────────
// HTML content builder (for PDF / html2canvas)
// ─────────────────────────────────────────────────────────────────────────────

function buildTableContent(
  cols: ExportColumnDef[],
  data: Record<string, unknown>[],
  title: string,
): string {
  const th = (label: string) =>
    `<th style="background:#1677ff;color:#fff;font-weight:bold;padding:8px 10px;border:1px solid #1677ff;white-space:nowrap">${esc(label)}</th>`
  const td = (val: string | number, alt: boolean) =>
    `<td style="padding:6px 10px;border:1px solid #e8e8e8;vertical-align:middle${alt ? ';background:#f5f7fa' : ''}">${esc(val)}</td>`

  const headers = cols.map((c) => th(c.label)).join('')
  const rows = data
    .map((row, i) =>
      `<tr>${cols.map((c) => td(cellValue(c, row), i % 2 === 1)).join('')}</tr>`,
    )
    .join('')

  return `
    <h2 style="text-align:center;color:#1677ff;margin:0 0 16px;font-size:16px;font-weight:bold">${esc(title)}</h2>
    <table style="width:100%;border-collapse:collapse">
      <thead><tr>${headers}</tr></thead>
      <tbody>${rows || `<tr><td colspan="${cols.length}" style="text-align:center;padding:20px;color:#999">داده‌ای یافت نشد</td></tr>`}</tbody>
    </table>`
}

// ─────────────────────────────────────────────────────────────────────────────
// HTML document builder (for Print iframe)
// Vazir, self-hosted and same-origin — no foreign CDN. The iframe is its own
// document and does not inherit the panel's stylesheet, so it carries its own
// @font-face pointing at the app's hashed font URLs.
// ─────────────────────────────────────────────────────────────────────────────

function buildTableHtml(
  cols: ExportColumnDef[],
  data: Record<string, unknown>[],
  title: string,
  dir: 'rtl' | 'ltr',
): string {
  const headers = cols.map((c) => `<th>${esc(c.label)}</th>`).join('')
  const rows = data
    .map(
      (row, i) =>
        `<tr class="${i % 2 ? 'alt' : ''}">
          ${cols.map((c) => `<td>${esc(cellValue(c, row))}</td>`).join('')}
        </tr>`,
    )
    .join('')

  return `<!DOCTYPE html>
<html dir="${dir}" lang="${dir === 'rtl' ? 'fa' : 'en'}">
<head>
  <meta charset="UTF-8"/>
  <title>${esc(title)}</title>
  <style>
${vazirFontFaceCss()}
    *, body { font-family: ${VAZIR_FONT_STACK}; margin: 0; padding: 0; box-sizing: border-box; }
    body { background: #fff; color: #1a1a1a; font-size: 12px; padding: 24px; direction: ${dir}; }
    h2 { text-align: center; font-size: 16px; margin-bottom: 16px; color: #1677ff; font-weight: 700; }
    table { width: 100%; border-collapse: collapse; margin-top: 8px; }
    thead th {
      background: #1677ff; color: #fff; font-weight: 700; padding: 8px 10px;
      text-align: center; border: 1px solid #1677ff; font-size: 12px;
    }
    tbody tr td { padding: 6px 10px; border: 1px solid #e8e8e8; vertical-align: middle; }
    tbody tr.alt td { background: #f5f7fa; }
    @media print {
      body { padding: 10px; }
      @page { margin: 15mm; }
    }
  </style>
</head>
<body>
  <h2>${esc(title)}</h2>
  <table>
    <thead><tr>${headers}</tr></thead>
    <tbody>${rows || `<tr><td colspan="${cols.length}" style="text-align:center;color:#999;padding:20px">داده‌ای یافت نشد</td></tr>`}</tbody>
  </table>
</body>
</html>`
}
