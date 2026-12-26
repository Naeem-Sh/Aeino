import { useState } from 'react'
import { Button, Space, Tooltip } from 'antd'
import { PrinterOutlined, FileExcelOutlined, FilePdfOutlined } from '@ant-design/icons'
import { useTranslation } from 'react-i18next'
import {
  printTable,
  exportToPdf,
  exportToExcel,
  type ExportColumnDef,
} from '@shared/hooks/tableExportUtils'
import {
  ColumnVisibilityButton,
  type ColumnOption,
} from '@shared/components/ColumnVisibilityButton'

export interface ColumnVisibilityControl {
  columns: ColumnOption[]
  hidden: string[]
  onChange: (hidden: string[]) => void
}

export interface TableExportBarProps {
  exportCols: ExportColumnDef[]
  data: Record<string, unknown>[]
  title: string
  /** Omit to render the export buttons only. */
  columnVisibility?: ColumnVisibilityControl
  /** `false` renders the column chooser alone (table without an export title). */
  showExport?: boolean
  className?: string
  style?: React.CSSProperties
}

export function TableExportBar({
  exportCols,
  data,
  title,
  columnVisibility,
  showExport = true,
  className,
  style,
}: TableExportBarProps) {
  const { t } = useTranslation()
  // Admin is always RTL
  const dir = 'rtl' as const
  const [excelLoading, setExcelLoading] = useState(false)
  const [printLoading, setPrintLoading] = useState(false)
  const [pdfLoading, setPdfLoading] = useState(false)

  const handlePrint = async () => {
    setPrintLoading(true)
    try { await printTable(exportCols, data, title, dir) } finally { setPrintLoading(false) }
  }

  const handlePdf = async () => {
    setPdfLoading(true)
    try { await exportToPdf(exportCols, data, title, dir) } finally { setPdfLoading(false) }
  }

  const handleExcel = async () => {
    setExcelLoading(true)
    try { await exportToExcel(exportCols, data, title) } finally { setExcelLoading(false) }
  }

  return (
    <Space className={className} style={{ marginBottom: 8, ...style }}>
      {showExport && (
        <>
          <Tooltip title={t('table.export.printTip')}>
            <Button size="small" icon={<PrinterOutlined />} loading={printLoading} onClick={handlePrint}>
              {t('table.export.print')}
            </Button>
          </Tooltip>

          <Tooltip title={t('table.export.pdfTip')}>
            <Button
              size="small"
              icon={<FilePdfOutlined />}
              loading={pdfLoading}
              onClick={handlePdf}
              style={{ color: '#d4380d', borderColor: '#d4380d' }}
            >
              {t('table.export.pdf')}
            </Button>
          </Tooltip>

          <Tooltip title={t('table.export.excelTip')}>
            <Button
              size="small"
              icon={<FileExcelOutlined />}
              loading={excelLoading}
              onClick={handleExcel}
              style={{ color: '#389e0d', borderColor: '#389e0d' }}
            >
              {t('table.export.excel')}
            </Button>
          </Tooltip>
        </>
      )}

      {columnVisibility && (
        <ColumnVisibilityButton
          columns={columnVisibility.columns}
          hidden={columnVisibility.hidden}
          onChange={columnVisibility.onChange}
        />
      )}
    </Space>
  )
}
