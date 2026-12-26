import { useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { saveAs } from 'file-saver'
import { Download, FileSpreadsheet, Loader2 } from 'lucide-react'

import type { DraftRecipient } from '@shared/types/invitation'
import {
  IMPORT_ACCEPT,
  UnsupportedImportFile,
  buildImportTemplate,
  detectMapping,
  parseRecipientFile,
  rowsToDrafts,
  type ColumnMapping,
  type ParsedFile,
} from '@shared/utils/recipientImport'
import { formatNumber } from '@shared/utils/format'

interface Props {
  disabled: boolean
  /** Server's per-request row cap — extra rows are dropped at parse time. */
  importMaxRows: number
  onParsed: (drafts: DraftRecipient[], truncated: number) => void
  onError: (message: string) => void
}

/**
 * Import a guest list from a spreadsheet.
 *
 * Two things make this survive contact with a real host's file: a template
 * they can start from, and a visible column mapping they can correct. The
 * parser's guess is shown as two selects, not applied silently — a list where
 * names and numbers ended up in the wrong columns is worse than no import.
 */
export default function FileImportPanel({
  disabled,
  importMaxRows,
  onParsed,
  onError,
}: Props) {
  const { t } = useTranslation()
  const inputRef = useRef<HTMLInputElement>(null)
  const [parsing, setParsing] = useState(false)
  const [parsed, setParsed] = useState<ParsedFile | null>(null)
  const [fileName, setFileName] = useState('')
  const [mapping, setMapping] = useState<ColumnMapping | null>(null)

  async function handleFile(file: File) {
    setParsing(true)
    try {
      const result = await parseRecipientFile(file, importMaxRows)
      if (result.rows.length === 0) {
        onError(t('invite.file.empty'))
        return
      }
      const guess = detectMapping(result)
      setParsed(result)
      setMapping(guess)
      setFileName(file.name)
      onParsed(rowsToDrafts(result, guess), result.truncated)
    } catch (err) {
      onError(
        err instanceof UnsupportedImportFile
          ? t('invite.file.unsupported')
          : t('invite.file.parse_failed'),
      )
      reset()
    } finally {
      setParsing(false)
    }
  }

  function applyMapping(next: ColumnMapping) {
    setMapping(next)
    if (parsed) onParsed(rowsToDrafts(parsed, next), parsed.truncated)
  }

  function reset() {
    setParsed(null)
    setMapping(null)
    setFileName('')
    if (inputRef.current) inputRef.current.value = ''
  }

  async function downloadTemplate() {
    const blob = await buildImportTemplate({
      sheetName: t('invite.file.template_sheet'),
      nameHeader: t('invite.manual.name_label'),
      phoneHeader: t('invite.manual.phone_label'),
      sampleName: t('invite.file.template_sample_name'),
      samplePhone: t('invite.file.template_sample_phone'),
    })
    saveAs(blob, t('invite.file.template_filename'))
  }

  const columnOptions = parsed
    ? Array.from({ length: parsed.columnCount }, (_, i) => i)
    : []

  return (
    <div className="space-y-3">
      <p className="text-xs text-gray-500 leading-relaxed">{t('invite.file.hint')}</p>

      <input
        ref={inputRef}
        type="file"
        accept={IMPORT_ACCEPT}
        className="sr-only"
        onChange={(e) => {
          const file = e.target.files?.[0]
          if (file) void handleFile(file)
        }}
      />

      <div className="flex items-center gap-2">
        <button
          type="button"
          onClick={() => inputRef.current?.click()}
          disabled={disabled || parsing}
          className="flex-1 flex items-center justify-center gap-2 bg-primary text-primary-fg font-bold text-sm rounded-xl py-3 active:scale-[0.98] transition-transform disabled:opacity-40"
        >
          {parsing ? (
            <Loader2 size={16} className="animate-spin" />
          ) : (
            <FileSpreadsheet size={16} />
          )}
          {t('invite.file.choose')}
        </button>
        <button
          type="button"
          onClick={() => void downloadTemplate()}
          className="flex items-center justify-center gap-1.5 bg-white border border-gray-200 text-gray-600 font-medium text-xs rounded-xl px-3 py-3 active:scale-[0.98] transition-transform"
        >
          <Download size={14} />
          {t('invite.file.template')}
        </button>
      </div>

      {parsed && mapping && (
        <div className="bg-gray-50 border border-gray-200 rounded-xl p-3 space-y-3">
          <p className="text-xs text-gray-600 truncate">
            {t('invite.file.loaded', {
              fileName,
              rowCount: formatNumber(parsed.rows.length),
            })}
          </p>
          <div className="grid grid-cols-2 gap-2">
            <label className="block">
              <span className="block text-[11px] text-gray-400 mb-1">
                {t('invite.file.name_column')}
              </span>
              <select
                value={mapping.nameIndex}
                onChange={(e) =>
                  applyMapping({ ...mapping, nameIndex: Number(e.target.value) })
                }
                className="w-full bg-white border border-gray-200 rounded-lg px-2 py-2 text-xs focus:outline-none focus:border-primary"
              >
                {columnOptions.map((i) => (
                  <option key={i} value={i}>
                    {columnLabel(parsed, i, mapping.skipFirstRow)}
                  </option>
                ))}
              </select>
            </label>
            <label className="block">
              <span className="block text-[11px] text-gray-400 mb-1">
                {t('invite.file.phone_column')}
              </span>
              <select
                value={mapping.phoneIndex}
                onChange={(e) =>
                  applyMapping({ ...mapping, phoneIndex: Number(e.target.value) })
                }
                className="w-full bg-white border border-gray-200 rounded-lg px-2 py-2 text-xs focus:outline-none focus:border-primary"
              >
                {columnOptions.map((i) => (
                  <option key={i} value={i}>
                    {columnLabel(parsed, i, mapping.skipFirstRow)}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <label className="flex items-center gap-2 text-xs text-gray-600">
            <input
              type="checkbox"
              checked={mapping.skipFirstRow}
              onChange={(e) =>
                applyMapping({ ...mapping, skipFirstRow: e.target.checked })
              }
              className="w-4 h-4 accent-[color:var(--color-primary,#15803d)]"
            />
            {t('invite.file.skip_header')}
          </label>
        </div>
      )}
    </div>
  )
}

/** «ستون ۱ — علی رضایی»: the index plus a sample so the choice is checkable. */
function columnLabel(parsed: ParsedFile, index: number, skipFirstRow: boolean): string {
  const sampleRow = parsed.rows[skipFirstRow ? 1 : 0] ?? parsed.rows[0] ?? []
  const header = skipFirstRow ? (parsed.rows[0]?.[index] ?? '') : ''
  const sample = sampleRow[index] ?? ''
  const preview = (header || sample).slice(0, 18)
  return preview ? `${index + 1} — ${preview}` : String(index + 1)
}
