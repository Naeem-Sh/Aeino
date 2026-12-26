import { useState, useCallback, useMemo, useRef, useEffect } from 'react'

export type SortDirection = 'asc' | 'desc' | null
export type TextOperator = 'contains' | 'notContains' | 'equals' | 'startsWith'
export type FilterType = 'enum' | 'text' | 'number' | 'date'

export interface EnumOption {
  label: string
  value: string | number | boolean
}

export interface ColumnFilterConfig {
  type: FilterType
  enumOptions?: EnumOption[]
  textOperators?: TextOperator[]
}

export interface FilterValue {
  type: FilterType
  selectedValues?: (string | number | boolean)[]
  operator?: TextOperator
  textValue?: string
  min?: number | null
  max?: number | null
  dateFrom?: string | null
  dateTo?: string | null
}

function detectFilterConfig(
  data: Record<string, unknown>[],
  key: string,
): ColumnFilterConfig {
  const values = data
    .map((row) => row[key])
    .filter((v) => v !== null && v !== undefined)

  if (values.length === 0) return { type: 'text' }

  const unique = [...new Set(values)]

  if (unique.every((v) => typeof v === 'boolean')) {
    return {
      type: 'enum',
      enumOptions: [
        { value: true as unknown as string, label: 'بله' },
        { value: false as unknown as string, label: 'خیر' },
      ],
    }
  }

  if (
    unique.length <= 15 &&
    unique.every((v) => typeof v === 'string' || typeof v === 'number')
  ) {
    return {
      type: 'enum',
      enumOptions: unique.map((v) => ({
        value: v as string | number,
        label: String(v),
      })),
    }
  }

  if (unique.every((v) => typeof v === 'number')) {
    return { type: 'number' }
  }

  if (
    unique.every(
      (v) => typeof v === 'string' && /^\d{4}-\d{2}-\d{2}/.test(v as string),
    )
  ) {
    return { type: 'date' }
  }

  return { type: 'text' }
}

function applyFilter(value: unknown, filter: FilterValue): boolean {
  switch (filter.type) {
    case 'enum': {
      if (!filter.selectedValues?.length) return true
      return filter.selectedValues.some((sv) => String(sv) === String(value))
    }
    case 'text': {
      const str = String(value ?? '').toLowerCase()
      const q = (filter.textValue ?? '').trim().toLowerCase()
      if (!q) return true
      switch (filter.operator) {
        case 'equals':
          return str === q
        case 'startsWith':
          return str.startsWith(q)
        case 'notContains':
          return !str.includes(q)
        default:
          return str.includes(q)
      }
    }
    case 'number': {
      const n = Number(value)
      if (filter.min !== null && filter.min !== undefined && n < filter.min) return false
      if (filter.max !== null && filter.max !== undefined && n > filter.max) return false
      return true
    }
    case 'date': {
      if (!filter.dateFrom && !filter.dateTo) return true
      const d = new Date(String(value ?? ''))
      if (isNaN(d.getTime())) return true
      if (filter.dateFrom && d < new Date(filter.dateFrom)) return false
      if (filter.dateTo) {
        const to = new Date(filter.dateTo)
        to.setHours(23, 59, 59, 999)
        if (d > to) return false
      }
      return true
    }
  }
}

export function useTableFilter<T>(
  data: T[],
  configs?: Partial<Record<string, ColumnFilterConfig>>,
) {
  const [filters, setFiltersState] = useState<Record<string, FilterValue>>({})
  const [sorts, setSortsState] = useState<Record<string, SortDirection>>({})
  // Column keys the operator chose to hide. Lives here rather than inside the
  // toolbar because `withColumnFilters` must drop the same columns from both
  // the rendered table and the export/print output.
  const [hiddenColumns, setHiddenColumns] = useState<string[]>([])

  const detectCache = useRef<Map<string, ColumnFilterConfig>>(new Map())
  useEffect(() => {
    detectCache.current.clear()
  }, [data])

  const setFilter = useCallback((key: string, value: FilterValue | null) => {
    setFiltersState((prev) => {
      if (!value) {
        const next = { ...prev }
        delete next[key]
        return next
      }
      return { ...prev, [key]: value }
    })
  }, [])

  const setSort = useCallback((key: string, dir: SortDirection) => {
    setSortsState(() => (!dir ? {} : { [key]: dir }))
  }, [])

  const clearAll = useCallback(() => {
    setFiltersState({})
    setSortsState({})
  }, [])

  const autoDetect = useCallback(
    (key: string): ColumnFilterConfig => {
      if (configs?.[key]) return configs[key] as ColumnFilterConfig
      const cached = detectCache.current.get(key)
      if (cached) return cached
      const config = detectFilterConfig(data as Record<string, unknown>[], key)
      detectCache.current.set(key, config)
      return config
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [data, configs],
  )

  const filteredData = useMemo(() => {
    let result = [...data]

    for (const [key, filter] of Object.entries(filters)) {
      result = result.filter((row) =>
        applyFilter((row as Record<string, unknown>)[key], filter),
      )
    }

    const sortKey = Object.keys(sorts)[0]
    const sortDir = sortKey ? sorts[sortKey] : null
    if (sortKey && sortDir) {
      result = [...result].sort((a, b) => {
        const av = (a as Record<string, unknown>)[sortKey]
        const bv = (b as Record<string, unknown>)[sortKey]
        if (av == null) return 1
        if (bv == null) return -1
        if (typeof av === 'number' && typeof bv === 'number')
          return sortDir === 'asc' ? av - bv : bv - av
        const cmp = String(av).localeCompare(String(bv), 'fa')
        return sortDir === 'asc' ? cmp : -cmp
      })
    }

    return result
  }, [data, filters, sorts])

  return {
    filteredData,
    filters,
    sorts,
    setFilter,
    setSort,
    clearAll,
    autoDetect,
    hiddenColumns,
    setHiddenColumns,
    activeFilterCount: Object.keys(filters).length,
    hasData: data.length > 0,
  }
}

export type TableFilterState = ReturnType<typeof useTableFilter>
