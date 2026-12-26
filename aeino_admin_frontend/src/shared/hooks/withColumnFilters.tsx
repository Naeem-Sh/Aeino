import React from 'react'
import type { ColumnType, ColumnsType } from 'antd/es/table'
import { ColumnFilterHeader } from '@shared/components/ColumnFilterHeader'
import { TableExportBar } from '@shared/components/TableExportBar'
import type { ColumnOption } from '@shared/components/ColumnVisibilityButton'
import type {
  FilterValue,
  SortDirection,
  ColumnFilterConfig,
  TableFilterState,
} from './useTableFilter'
import type { ExportColumnDef } from './tableExportUtils'

export type ExportableColumn<T> = ColumnType<T> & {
  renderText?: (value: unknown, record: T) => string | number
  noExport?: boolean
  /** Column the operator may not hide (kept visible in the column chooser). */
  alwaysVisible?: boolean
}

export interface WithColumnFiltersOptions {
  exclude?: string[]
  sortable?: boolean
  filterable?: boolean
  disabled?: boolean
  /** `false` drops the column chooser from the toolbar. Defaults to on. */
  columnChooser?: boolean
  export?: {
    title: string
    excludeFromExport?: string[]
  }
}

export interface WithColumnFiltersResult<T> {
  columns: ColumnsType<T>
  ExportBar: React.FC<{ className?: string; style?: React.CSSProperties }>
}

const ALWAYS_EXCLUDE = new Set([
  'actions', 'action', 'operations', 'rowNumber', 'row', 'selection', 'expand',
])

function columnKey<T>(col: ExportableColumn<T>): string | undefined {
  return (
    (col.key as string | undefined) ??
    (typeof col.dataIndex === 'string' ? col.dataIndex : undefined)
  )
}

/**
 * Filter/sort headers, a column chooser and the export toolbar for an Antd table.
 *
 * Hidden columns are removed from the rendered table *and* from the export
 * columns, so print/PDF/Excel always match what is on screen.
 */
export function withColumnFilters<T>(
  columns: ExportableColumn<T>[],
  filterState: Pick<
    TableFilterState,
    | 'filters'
    | 'sorts'
    | 'setFilter'
    | 'setSort'
    | 'autoDetect'
    | 'filteredData'
    | 'hasData'
    | 'hiddenColumns'
    | 'setHiddenColumns'
  >,
  options: WithColumnFiltersOptions = {},
): WithColumnFiltersResult<T> {
  const {
    disabled = false,
    exclude = [],
    sortable = true,
    filterable = true,
    columnChooser = true,
    export: exportOpts,
  } = options

  if (disabled) {
    return { columns: columns as ColumnsType<T>, ExportBar: () => null }
  }

  const excludeSet = new Set([...ALWAYS_EXCLUDE, ...exclude])
  const exportExcludeSet = new Set([
    ...ALWAYS_EXCLUDE,
    ...exclude,
    ...(exportOpts?.excludeFromExport ?? []),
  ])

  const showFilterUI = filterState.hasData

  // Anything keyed and titled can be hidden — except the structural columns
  // (row actions, selection), which would strand the operator without a way
  // back to the row they were acting on.
  const toggleableColumns: ColumnOption[] = columnChooser
    ? columns.flatMap((col) => {
        const key = columnKey(col)
        if (!key || col.alwaysVisible || ALWAYS_EXCLUDE.has(key)) return []
        return [{ key, label: typeof col.title === 'string' ? col.title : key }]
      })
    : []

  const toggleableKeys = new Set(toggleableColumns.map((c) => c.key))
  const hiddenSet = new Set(
    filterState.hiddenColumns.filter((k) => toggleableKeys.has(k)),
  )

  const visibleColumns = columns.filter((col) => {
    const key = columnKey(col)
    return !key || !hiddenSet.has(key)
  })

  const enhancedColumns: ColumnsType<T> = visibleColumns.map((col) => {
    const key = columnKey(col)

    if (
      !showFilterUI ||
      !key ||
      excludeSet.has(key) ||
      !col.dataIndex ||
      typeof col.title === 'function'
    ) {
      return col as ColumnType<T>
    }

    const dataIndex = Array.isArray(col.dataIndex)
      ? col.dataIndex.join('.')
      : (col.dataIndex as string)

    const filterConfig: ColumnFilterConfig = filterState.autoDetect(dataIndex)

    return {
      ...col,
      title: (
        <ColumnFilterHeader
          title={col.title as React.ReactNode}
          dataIndex={dataIndex}
          filterConfig={filterConfig}
          filterValue={filterState.filters[dataIndex] ?? null}
          sortDirection={(filterState.sorts[dataIndex] ?? null) as SortDirection}
          onFilterChange={
            filterState.setFilter as (key: string, value: FilterValue | null) => void
          }
          onSortChange={filterState.setSort as (key: string, dir: SortDirection) => void}
          sortable={sortable}
          filterable={filterable}
        />
      ),
    } as ColumnType<T>
  })

  const exportCols: ExportColumnDef[] = visibleColumns
    .filter((col) => {
      if (col.noExport) return false
      const key = columnKey(col)
      return key && !exportExcludeSet.has(key) && col.dataIndex
    })
    .map((col) => {
      const dataIndex = Array.isArray(col.dataIndex)
        ? col.dataIndex.join('.')
        : (col.dataIndex as string)

      const label =
        typeof col.title === 'string'
          ? col.title
          : typeof col.title === 'number'
            ? String(col.title)
            : dataIndex

      return {
        label,
        dataIndex,
        renderText: col.renderText as ExportColumnDef['renderText'],
      }
    })

  const ExportBar: React.FC<{ className?: string; style?: React.CSSProperties }> = (barProps) => {
    if (!exportOpts && toggleableColumns.length === 0) return null
    return (
      <TableExportBar
        exportCols={exportCols}
        data={filterState.filteredData as Record<string, unknown>[]}
        title={exportOpts?.title ?? ''}
        showExport={!!exportOpts}
        columnVisibility={
          toggleableColumns.length > 0
            ? {
                columns: toggleableColumns,
                hidden: filterState.hiddenColumns,
                onChange: filterState.setHiddenColumns,
              }
            : undefined
        }
        {...barProps}
      />
    )
  }

  return { columns: enhancedColumns, ExportBar }
}
