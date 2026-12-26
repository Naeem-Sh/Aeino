import { describe, expect, it } from 'vitest'

import {
  UnsupportedImportFile,
  detectMapping,
  parseRecipientFile,
  rowsToDrafts,
  type ParsedFile,
} from './recipientImport'

const MAX_ROWS = 1000

function csvFile(body: string, name = 'guests.csv'): File {
  return new File([body], name, { type: 'text/csv' })
}

describe('parseRecipientFile — CSV', () => {
  it('reads a comma-delimited file with a UTF-8 BOM', async () => {
    const parsed = await parseRecipientFile(
      csvFile('﻿نام,موبایل\nعلی رضایی,09121112233\n'),
      MAX_ROWS,
    )
    expect(parsed.rows).toEqual([
      ['نام', 'موبایل'],
      ['علی رضایی', '09121112233'],
    ])
    expect(parsed.columnCount).toBe(2)
  })

  it('falls back to semicolons when Excel used them as the delimiter', async () => {
    const parsed = await parseRecipientFile(
      csvFile('نام;موبایل\nعلی رضایی;09121112233\n'),
      MAX_ROWS,
    )
    expect(parsed.rows[1]).toEqual(['علی رضایی', '09121112233'])
  })

  it('keeps a comma that sits inside a quoted field', async () => {
    const parsed = await parseRecipientFile(
      csvFile('name,phone\n"رضایی, علی",09121112233\n'),
      MAX_ROWS,
    )
    expect(parsed.rows[1]?.[0]).toBe('رضایی, علی')
  })

  it('drops blank lines rather than turning them into empty guests', async () => {
    const parsed = await parseRecipientFile(
      csvFile('name,phone\nعلی,09121112233\n\n,\nرضا,09121112244\n'),
      MAX_ROWS,
    )
    expect(parsed.rows).toHaveLength(3)
  })

  it('reports rows dropped by the per-request cap instead of hiding them', async () => {
    const body = ['name,phone', 'a,09121110001', 'b,09121110002', 'c,09121110003'].join('\n')
    const parsed = await parseRecipientFile(csvFile(body), 2)
    expect(parsed.rows).toHaveLength(2)
    expect(parsed.truncated).toBe(2)
  })

  it('refuses a legacy .xls binary rather than failing opaquely later', async () => {
    await expect(
      parseRecipientFile(new File(['x'], 'guests.xls', { type: 'application/vnd.ms-excel' }), MAX_ROWS),
    ).rejects.toBeInstanceOf(UnsupportedImportFile)
  })
})

function sheet(rows: string[][]): ParsedFile {
  return {
    rows,
    columnCount: rows.reduce((max, row) => Math.max(max, row.length), 0),
    truncated: 0,
  }
}

describe('detectMapping', () => {
  it('recognises Persian headers', () => {
    const mapping = detectMapping(
      sheet([
        ['نام و نام خانوادگی', 'شماره موبایل'],
        ['علی رضایی', '09121112233'],
      ]),
    )
    expect(mapping).toEqual({ nameIndex: 0, phoneIndex: 1, skipFirstRow: true })
  })

  it('recognises headers written with Arabic ي/ك and a ZWNJ', () => {
    const mapping = detectMapping(
      sheet([
        ['نام‌خانوادگي', 'موبايل'],
        ['علی رضایی', '09121112233'],
      ]),
    )
    expect(mapping.skipFirstRow).toBe(true)
    expect(mapping.phoneIndex).toBe(1)
  })

  it('recognises a Google Contacts export', () => {
    const mapping = detectMapping(
      sheet([
        ['Name', 'Given Name', 'Phone 1 - Value'],
        ['Ali Rezaei', 'Ali', '+989121112233'],
      ]),
    )
    expect(mapping).toEqual({ nameIndex: 0, phoneIndex: 2, skipFirstRow: true })
  })

  it('guesses from content when the file has no header row', () => {
    const mapping = detectMapping(
      sheet([
        ['علی رضایی', '09121112233'],
        ['رضا محمدی', '09121112244'],
      ]),
    )
    expect(mapping).toEqual({ nameIndex: 0, phoneIndex: 1, skipFirstRow: false })
  })

  it('finds the phone column when the columns are the other way round', () => {
    const mapping = detectMapping(
      sheet([
        ['09121112233', 'علی رضایی'],
        ['09121112244', 'رضا محمدی'],
      ]),
    )
    expect(mapping.phoneIndex).toBe(0)
    expect(mapping.nameIndex).toBe(1)
  })
})

describe('rowsToDrafts', () => {
  it('numbers rows the way the host sees them in Excel', () => {
    const parsed = sheet([
      ['نام', 'موبایل'],
      ['علی رضایی', '09121112233'],
      ['رضا محمدی', '09121112244'],
    ])
    const drafts = rowsToDrafts(parsed, detectMapping(parsed))
    expect(drafts.map((d) => d.row)).toEqual([2, 3])
    expect(drafts[0]?.full_name).toBe('علی رضایی')
    expect(drafts[0]?.phone).toBe('09121112233')
  })

  it('keeps a row that is missing one field so the host can fix it', () => {
    const parsed = sheet([
      ['نام', 'موبایل'],
      ['', '09121112233'],
      ['بدون شماره', ''],
    ])
    const drafts = rowsToDrafts(parsed, detectMapping(parsed))
    expect(drafts).toHaveLength(2)
  })

  it('re-maps rows when the host corrects the column guess', () => {
    const parsed = sheet([
      ['علی رضایی', '09121112233'],
      ['رضا محمدی', '09121112244'],
    ])
    const drafts = rowsToDrafts(parsed, { nameIndex: 1, phoneIndex: 0, skipFirstRow: false })
    expect(drafts[0]).toMatchObject({ full_name: '09121112233', phone: 'علی رضایی' })
  })
})
