/**
 * Turning a host's spreadsheet into guest-list rows.
 *
 * Hosts do not keep their guests in a format we chose — they arrive with a
 * wedding list a relative typed, a Google Contacts export, or a two-column
 * sheet with the columns the other way round. So parsing is deliberately
 * forgiving: header names are matched against Persian and English aliases,
 * and when no header is recognisable the columns are guessed from their
 * *contents* instead. The host always gets to correct the guess before the
 * rows are sent — `detectMapping` produces a suggestion, never a commitment.
 *
 * Everything here is client-side. The file itself never leaves the browser;
 * only the extracted name/phone pairs are POSTed.
 */

import type { DraftRecipient } from '@shared/types/invitation'

/** Extensions the file picker accepts, and that `parseRecipientFile` handles. */
export const IMPORT_ACCEPT = '.xlsx,.csv,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'

export interface ColumnMapping {
  nameIndex: number
  phoneIndex: number
  /** True when row 0 looked like a header rather than a guest. */
  skipFirstRow: boolean
}

export interface ParsedFile {
  /** Every non-empty row, cells as trimmed strings. */
  rows: string[][]
  /** Column count, widened to the longest row so mapping selects line up. */
  columnCount: number
  /** Rows dropped because the file exceeded the server's per-request cap. */
  truncated: number
}

export class UnsupportedImportFile extends Error {
  constructor() {
    super('unsupported import file')
    this.name = 'UnsupportedImportFile'
  }
}

// ─── header matching ──────────────────────────────────────────────────────────

/**
 * Fold a header cell to a comparable key.
 *
 * Persian text arriving from Windows Excel routinely mixes the Arabic ي/ك with
 * the Persian ی/ک and sprinkles zero-width non-joiners, so a plain `===`
 * against «نام خانوادگی» misses far more often than it hits.
 */
function foldHeader(raw: string): string {
  return raw
    .toLowerCase()
    .replace(/[\u200c\u200e\u200f]/g, '')
    .replace(/ي/g, 'ی')
    .replace(/ك/g, 'ک')
    .replace(/[_\-.]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
}

const NAME_HEADERS = new Set(
  [
    'نام',
    'نام و نام خانوادگی',
    'نام کامل',
    'نام خانوادگی',
    'نام مهمان',
    'مهمان',
    'مخاطب',
    'اسم',
    'name',
    'full name',
    'fullname',
    'first name',
    'display name',
    'contact',
    'guest',
  ].map(foldHeader),
)

const PHONE_HEADERS = new Set(
  [
    'موبایل',
    'شماره موبایل',
    'شماره همراه',
    'همراه',
    'تلفن',
    'شماره تلفن',
    'شماره',
    'شماره تماس',
    'تماس',
    'phone',
    'phone number',
    'mobile',
    'mobile number',
    'tel',
    'telephone',
    'cell',
    // Google Contacts CSV export.
    'phone 1 value',
  ].map(foldHeader),
)

// A cell that plausibly holds a phone number: enough digits, and nothing that
// is obviously prose. Deliberately loose — `normalizePhone` + the server decide
// validity; this only has to separate a phone column from a name column.
const PHONE_ISH = /^[+\d][\d\s()+-]{6,}$/

function looksLikePhone(cell: string): boolean {
  const compact = cell.replace(/[\s()-]/g, '')
  if (!PHONE_ISH.test(cell)) return false
  return compact.replace(/\D/g, '').length >= 7
}

// ─── parsing ──────────────────────────────────────────────────────────────────

/**
 * Read a File's bytes.
 *
 * `FileReader` rather than `file.arrayBuffer()` because it is the one API
 * present everywhere this runs — including jsdom, where `arrayBuffer`/`text`
 * are not implemented and the parser would otherwise be untestable.
 */
function readArrayBuffer(file: File): Promise<ArrayBuffer> {
  if (typeof file.arrayBuffer === 'function') return file.arrayBuffer()
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => {
      const result = reader.result
      if (result instanceof ArrayBuffer) resolve(result)
      else reject(new Error('unexpected FileReader result'))
    }
    reader.onerror = () => reject(reader.error ?? new Error('file read failed'))
    reader.readAsArrayBuffer(file)
  })
}

/**
 * Decode CSV bytes to text, honouring the byte-order mark.
 *
 * Excel's «Unicode Text» export is UTF-16LE, and its «CSV UTF-8» writes a
 * UTF-8 BOM. Decoding either as plain UTF-8 turns a Persian guest list into
 * mojibake or into a single column of NUL-separated characters — so the BOM
 * decides the encoding, and is then stripped so the first header cell still
 * matches.
 */
function decodeCsvBytes(buffer: ArrayBuffer): string {
  const bytes = new Uint8Array(buffer)
  let encoding = 'utf-8'
  if (bytes[0] === 0xff && bytes[1] === 0xfe) encoding = 'utf-16le'
  else if (bytes[0] === 0xfe && bytes[1] === 0xff) encoding = 'utf-16be'
  return new TextDecoder(encoding).decode(buffer).replace(/^\uFEFF/, '')
}

/** Split a CSV line, honouring double-quoted fields (and `""` escapes). */
function splitCsvLine(line: string, delimiter: string): string[] {
  const cells: string[] = []
  let cell = ''
  let inQuotes = false

  for (let i = 0; i < line.length; i += 1) {
    const ch = line[i]
    if (inQuotes) {
      if (ch === '"') {
        if (line[i + 1] === '"') {
          cell += '"'
          i += 1
        } else {
          inQuotes = false
        }
      } else {
        cell += ch
      }
    } else if (ch === '"') {
      inQuotes = true
    } else if (ch === delimiter) {
      cells.push(cell)
      cell = ''
    } else {
      cell += ch ?? ''
    }
  }
  cells.push(cell)
  return cells.map((c) => c.trim())
}

function parseCsv(text: string): string[][] {
  const lines = text.split(/\r\n|\r|\n/)
  const firstLine = lines[0] ?? ''
  // Excel on a locale with a comma decimal separator exports semicolons.
  const delimiter = (firstLine.match(/;/g)?.length ?? 0) > (firstLine.match(/,/g)?.length ?? 0)
    ? ';'
    : ','
  return lines.map((line) => splitCsvLine(line, delimiter))
}

/** Coerce one exceljs cell value to display text. */
function cellText(value: unknown): string {
  if (value === null || value === undefined) return ''
  if (typeof value === 'string') return value.trim()
  if (typeof value === 'number' || typeof value === 'boolean') return String(value)
  if (value instanceof Date) return value.toISOString()
  if (typeof value === 'object') {
    const obj = value as Record<string, unknown>
    // Formula cells carry the computed value; hyperlinks carry `text`;
    // rich text carries an array of runs.
    if ('result' in obj) return cellText(obj.result)
    if ('text' in obj) return cellText(obj.text)
    if ('richText' in obj && Array.isArray(obj.richText)) {
      return obj.richText.map((run) => cellText((run as { text?: unknown }).text)).join('')
    }
    if ('hyperlink' in obj) return cellText(obj.hyperlink)
  }
  return String(value)
}

async function parseXlsx(file: File): Promise<string[][]> {
  // Dynamic import: exceljs is ~250KB and only a host who actually imports a
  // spreadsheet should pay for it. Same treatment as the gift-list export.
  const ExcelJS = (await import('exceljs')).default
  const wb = new ExcelJS.Workbook()
  await wb.xlsx.load(await readArrayBuffer(file))

  const ws = wb.worksheets[0]
  if (!ws) return []

  const rows: string[][] = []
  ws.eachRow({ includeEmpty: false }, (row) => {
    const cells: string[] = []
    // `row.values` is 1-based with a leading hole, so read by column index.
    for (let col = 1; col <= ws.columnCount; col += 1) {
      cells.push(cellText(row.getCell(col).value))
    }
    rows.push(cells)
  })
  return rows
}

/**
 * Read a `.xlsx` or `.csv` file into rows of trimmed cell text.
 *
 * @param maxRows Server's per-request cap. Extra rows are dropped and counted
 *   in `truncated`, so the UI can say so instead of silently importing a prefix.
 */
export async function parseRecipientFile(file: File, maxRows: number): Promise<ParsedFile> {
  const lower = file.name.toLowerCase()
  let rows: string[][]

  if (lower.endsWith('.xlsx')) {
    rows = await parseXlsx(file)
  } else if (lower.endsWith('.csv') || file.type === 'text/csv') {
    rows = parseCsv(decodeCsvBytes(await readArrayBuffer(file)))
  } else {
    // .xls is the pre-2007 binary format — exceljs cannot read it, and failing
    // loudly here beats an opaque parse error further down.
    throw new UnsupportedImportFile()
  }

  const nonEmpty = rows.filter((row) => row.some((cell) => cell !== ''))
  const kept = nonEmpty.slice(0, maxRows)
  return {
    rows: kept,
    columnCount: kept.reduce((max, row) => Math.max(max, row.length), 0),
    truncated: nonEmpty.length - kept.length,
  }
}

// ─── column mapping ───────────────────────────────────────────────────────────

/**
 * Best guess at which column is the name and which is the phone.
 *
 * Header names win when they are recognisable. Otherwise the phone column is
 * the one whose cells most often look like phone numbers, and the name column
 * is the first other column with text in it — which is what actually happens
 * with the hand-typed two-column lists hosts bring.
 */
export function detectMapping(parsed: ParsedFile): ColumnMapping {
  const { rows, columnCount } = parsed
  const header = rows[0] ?? []

  let nameIndex = -1
  let phoneIndex = -1
  for (let col = 0; col < columnCount; col += 1) {
    const key = foldHeader(header[col] ?? '')
    if (nameIndex === -1 && NAME_HEADERS.has(key)) nameIndex = col
    if (phoneIndex === -1 && PHONE_HEADERS.has(key)) phoneIndex = col
  }
  const skipFirstRow = nameIndex !== -1 || phoneIndex !== -1

  if (phoneIndex === -1) {
    const body = skipFirstRow ? rows.slice(1) : rows
    let bestScore = 0
    for (let col = 0; col < columnCount; col += 1) {
      const score = body.filter((row) => looksLikePhone(row[col] ?? '')).length
      if (score > bestScore) {
        bestScore = score
        phoneIndex = col
      }
    }
    // Nothing looked like a phone anywhere: fall back to the second column,
    // which is the shape of every template we hand out.
    if (bestScore === 0) phoneIndex = columnCount > 1 ? 1 : 0
  }

  if (nameIndex === -1) {
    const body = skipFirstRow ? rows.slice(1) : rows
    for (let col = 0; col < columnCount; col += 1) {
      if (col === phoneIndex) continue
      if (body.some((row) => (row[col] ?? '') !== '')) {
        nameIndex = col
        break
      }
    }
    if (nameIndex === -1) nameIndex = phoneIndex === 0 ? Math.min(1, columnCount - 1) : 0
  }

  return { nameIndex, phoneIndex, skipFirstRow }
}

let draftSeq = 0

/** Apply a mapping and produce editable draft rows. */
export function rowsToDrafts(parsed: ParsedFile, mapping: ColumnMapping): DraftRecipient[] {
  const { rows } = parsed
  const start = mapping.skipFirstRow ? 1 : 0
  const drafts: DraftRecipient[] = []

  for (let i = start; i < rows.length; i += 1) {
    const row = rows[i] ?? []
    const full_name = (row[mapping.nameIndex] ?? '').trim()
    const phone = (row[mapping.phoneIndex] ?? '').trim()
    if (full_name === '' && phone === '') continue
    draftSeq += 1
    drafts.push({
      key: `import-${draftSeq}`,
      full_name,
      phone,
      // 1-based, so it matches the row number the host sees in Excel.
      row: i + 1,
    })
  }
  return drafts
}

/** Wrap already-extracted pairs (contact picker, manual entry) as drafts. */
export function toDrafts(pairs: { full_name: string; phone: string }[]): DraftRecipient[] {
  return pairs.map((pair) => {
    draftSeq += 1
    return { key: `pick-${draftSeq}`, full_name: pair.full_name, phone: pair.phone }
  })
}

// ─── template ─────────────────────────────────────────────────────────────────

/**
 * Build the two-column starter workbook offered next to the file picker.
 *
 * Handing hosts the exact shape the parser expects removes most import
 * failures before they happen — and the phone column is written as **text**
 * on purpose: as a number, Excel eats the leading zero of `0912…`.
 */
export async function buildImportTemplate(labels: {
  sheetName: string
  nameHeader: string
  phoneHeader: string
  sampleName: string
  samplePhone: string
}): Promise<Blob> {
  const ExcelJS = (await import('exceljs')).default
  const wb = new ExcelJS.Workbook()
  const ws = wb.addWorksheet(labels.sheetName, { views: [{ rightToLeft: true }] })

  ws.addRow([labels.nameHeader, labels.phoneHeader])
  const headerRow = ws.getRow(1)
  headerRow.font = { bold: true, color: { argb: 'FFFFFFFF' } }
  headerRow.fill = { type: 'pattern', pattern: 'solid', fgColor: { argb: 'FF15803D' } }
  headerRow.alignment = { horizontal: 'center', vertical: 'middle' }
  headerRow.height = 24

  const sample = ws.addRow([labels.sampleName, labels.samplePhone])
  sample.getCell(2).numFmt = '@'

  ws.getColumn(1).width = 28
  ws.getColumn(2).width = 20
  ws.getColumn(1).alignment = { horizontal: 'right', vertical: 'middle' }
  ws.getColumn(2).alignment = { horizontal: 'right', vertical: 'middle' }
  ws.getColumn(2).numFmt = '@'
  ws.views = [{ state: 'frozen', ySplit: 1, rightToLeft: true }]

  const buffer = await wb.xlsx.writeBuffer()
  return new Blob([buffer as ArrayBuffer], {
    type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
  })
}
