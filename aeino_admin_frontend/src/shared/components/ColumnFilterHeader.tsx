import { formatNumber } from "@shared/utils/format";
import { NumberInput } from "@shared/components/NumberInput";
import { useState, useEffect } from 'react'
import {
  Popover,
  Checkbox,
  Input,
  Button,
  Divider,
  Space,
  Select,
  Badge,
  theme,
  Tooltip,
} from 'antd'
import {
  FilterOutlined,
  FilterFilled,
  SortAscendingOutlined,
  SortDescendingOutlined,
  SearchOutlined,
  CloseOutlined,
} from '@ant-design/icons'
import { Calendar } from 'react-multi-date-picker'
import persian from 'react-date-object/calendars/persian'
import persian_fa from 'react-date-object/locales/persian_fa'
import { useTranslation } from 'react-i18next'
import type {
  FilterValue,
  ColumnFilterConfig,
  EnumOption,
  SortDirection,
  TextOperator,
} from '@shared/hooks/useTableFilter'
import { toIsoDate } from '@shared/utils/jalali'
import './ColumnFilterHeader.css'

export interface ColumnFilterHeaderProps {
  title: React.ReactNode
  dataIndex: string
  filterConfig?: ColumnFilterConfig
  filterValue?: FilterValue | null
  sortDirection?: SortDirection
  onFilterChange?: (dataIndex: string, value: FilterValue | null) => void
  onSortChange?: (dataIndex: string, dir: SortDirection) => void
  sortable?: boolean
  filterable?: boolean
}

function EnumFilter({
  config,
  draft,
  onChange,
}: {
  config: ColumnFilterConfig
  draft: FilterValue | null
  onChange: (v: FilterValue | null) => void
}) {
  const { t } = useTranslation()
  const [search, setSearch] = useState('')

  const options: EnumOption[] = config.enumOptions ?? []
  const selected: (string | number | boolean)[] = draft?.selectedValues ?? []

  const filtered = options.filter((o) =>
    String(o.label).toLowerCase().includes(search.toLowerCase()),
  )

  const toggle = (val: string | number | boolean) => {
    const next = selected.includes(val)
      ? selected.filter((v) => v !== val)
      : [...selected, val]
    onChange(next.length ? { type: 'enum', selectedValues: next } : null)
  }

  const toggleAll = () => {
    if (selected.length === options.length) {
      onChange(null)
    } else {
      onChange({ type: 'enum', selectedValues: options.map((o) => o.value) })
    }
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
      <Input
        prefix={<SearchOutlined style={{ opacity: 0.4 }} />}
        placeholder={t('table.filterSearch')}
        size="small"
        value={search}
        onChange={(e) => setSearch(e.target.value)}
        allowClear
      />

      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <span style={{ fontSize: 11, opacity: 0.5 }}>
          {selected.length > 0
            ? t('table.filterSelectedCount', { selectedCount: formatNumber(selected.length) })
            : t('table.filterSelectAll')}
        </span>
        <Button type="link" size="small" style={{ padding: 0, fontSize: 11 }} onClick={toggleAll}>
          {selected.length === options.length
            ? t('table.filterDeselectAll')
            : t('table.filterSelectAll')}
        </Button>
      </div>

      <div
        style={{
          display: 'flex',
          flexDirection: 'column',
          gap: 2,
          maxHeight: 200,
          overflowY: 'auto',
          paddingInlineEnd: 2,
        }}
      >
        {filtered.length === 0 ? (
          <span style={{ fontSize: 12, opacity: 0.5, textAlign: 'center', padding: '8px 0' }}>
            {t('table.noData')}
          </span>
        ) : (
          filtered.map((opt) => (
            <label key={String(opt.value)} className="cfh-enum-row">
              <Checkbox
                checked={selected.includes(opt.value)}
                onChange={() => toggle(opt.value)}
              />
              <span style={{ fontSize: 13, flex: 1 }}>{opt.label}</span>
            </label>
          ))
        )}
      </div>
    </div>
  )
}

function TextFilter({
  config,
  draft,
  onChange,
}: {
  config: ColumnFilterConfig
  draft: FilterValue | null
  onChange: (v: FilterValue | null) => void
}) {
  const { t } = useTranslation()
  const operators: { value: TextOperator; label: string }[] = (
    config.textOperators ?? ['contains', 'notContains', 'equals', 'startsWith']
  ).map((op) => ({ value: op, label: t(`table.op_${op}`) }))

  const operator: TextOperator = draft?.operator ?? 'contains'
  const textValue = draft?.textValue ?? ''

  const update = (op: TextOperator, val: string) => {
    onChange(val.trim() ? { type: 'text', operator: op, textValue: val } : null)
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      <Select
        size="small"
        style={{ width: '100%' }}
        value={operator}
        options={operators}
        onChange={(op) => update(op, textValue)}
      />
      <Input
        size="small"
        prefix={<SearchOutlined style={{ opacity: 0.4 }} />}
        placeholder={t('table.filterTextPh')}
        value={textValue}
        onChange={(e) => update(operator, e.target.value)}
        allowClear
        onClear={() => onChange(null)}
      />
    </div>
  )
}

function NumberFilter({
  draft,
  onChange,
}: {
  draft: FilterValue | null
  onChange: (v: FilterValue | null) => void
}) {
  const { t } = useTranslation()
  const min = draft?.min ?? null
  const max = draft?.max ?? null

  const update = (nextMin: number | null, nextMax: number | null) => {
    if (nextMin === null && nextMax === null) {
      onChange(null)
    } else {
      onChange({ type: 'number', min: nextMin, max: nextMax })
    }
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
        <span style={{ fontSize: 12, whiteSpace: 'nowrap', minWidth: 20 }}>{t('table.filterFrom')}</span>
        <NumberInput size="small" style={{ flex: 1 }} value={min} onChange={(v) => update(v, max)} placeholder="..." />
      </div>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
        <span style={{ fontSize: 12, whiteSpace: 'nowrap', minWidth: 20 }}>{t('table.filterTo')}</span>
        <NumberInput size="small" style={{ flex: 1 }} value={max} onChange={(v) => update(min, v)} placeholder="..." />
      </div>
    </div>
  )
}

function DateFilter({
  draft,
  onChange,
  onRangeComplete,
}: {
  draft: FilterValue | null
  onChange: (v: FilterValue | null) => void
  onRangeComplete?: (v: FilterValue | null) => void
}) {
  // Admin is always Persian/Jalali — no useThemeCtx needed
  const dateFrom = draft?.dateFrom ?? null
  const dateTo = draft?.dateTo ?? null
  const calValue: string[] = dateFrom ? (dateTo ? [dateFrom, dateTo] : [dateFrom]) : []

  return (
    <Calendar<false, true>
      range
      calendar={persian}
      locale={persian_fa}
      className="bg-dark"
      value={calValue.length ? calValue : undefined}
      onChange={(dates) => {
        const d0 = dates[0]
        const d1 = dates[1]
        // toIsoDate reads local Y/M/D. The obvious `.toISOString().slice(0, 10)`
        // that used to be here re-expresses local midnight as UTC, which in
        // Tehran (+03:30) lands on the previous day — so every range filtered
        // one day early and quietly dropped the newest rows.
        const from = d0 ? toIsoDate(d0) : null
        const to = d1 ? toIsoDate(d1) : null
        const newFilter: FilterValue | null =
          from || to ? { type: 'date', dateFrom: from, dateTo: to } : null
        onChange(newFilter)
        if (from && to) onRangeComplete?.(newFilter)
      }}
    />
  )
}

function FilterPanel({
  dataIndex,
  filterConfig,
  filterValue,
  sortDirection,
  sortable,
  filterable,
  onFilterChange,
  onSortChange,
  onClose,
}: Omit<ColumnFilterHeaderProps, 'title'> & { onClose: () => void }) {
  const { t } = useTranslation()
  const { token } = theme.useToken()

  const [draft, setDraft] = useState<FilterValue | null>(filterValue ?? null)

  useEffect(() => {
    setDraft(filterValue ?? null)
  }, [filterValue])

  const hasFilter = draft !== null
  const hasSort = sortDirection != null

  const handleApply = () => {
    onFilterChange?.(dataIndex, draft)
    onClose()
  }

  const handleClearFilter = () => {
    setDraft(null)
    onFilterChange?.(dataIndex, null)
  }

  const handleSort = (dir: SortDirection) => {
    onSortChange?.(dataIndex, sortDirection === dir ? null : dir)
    onClose()
  }

  const sectionLabel: React.CSSProperties = {
    fontSize: 11,
    fontWeight: 600,
    color: token.colorTextTertiary,
    textTransform: 'uppercase',
    letterSpacing: '0.04em',
    marginBottom: 8,
  }

  return (
    <div style={{ width: filterConfig?.type === 'enum' ? 240 : filterConfig?.type === 'date' ? 'auto' : 220, display: 'flex', flexDirection: 'column' }}>
      {sortable && (
        <>
          <div style={sectionLabel}>{t('table.sort')}</div>
          <Space.Compact style={{ width: '100%', marginBottom: 12 }}>
            <Button
              size="small"
              style={{ flex: 1 }}
              type={sortDirection === 'asc' ? 'primary' : 'default'}
              icon={<SortAscendingOutlined />}
              onClick={() => handleSort('asc')}
            >
              {t('table.sortAsc')}
            </Button>
            <Button
              size="small"
              style={{ flex: 1 }}
              type={sortDirection === 'desc' ? 'primary' : 'default'}
              icon={<SortDescendingOutlined />}
              onClick={() => handleSort('desc')}
            >
              {t('table.sortDesc')}
            </Button>
            {hasSort && (
              <Tooltip title={t('table.clearSort')}>
                <Button
                  size="small"
                  danger
                  icon={<CloseOutlined />}
                  onClick={() => { onSortChange?.(dataIndex, null); onClose() }}
                />
              </Tooltip>
            )}
          </Space.Compact>
        </>
      )}

      {filterable && filterConfig && (
        <>
          {sortable && <Divider style={{ margin: '0 0 12px 0' }} />}
          <div style={sectionLabel}>{t('table.filter')}</div>

          {filterConfig.type === 'enum' && (
            <EnumFilter config={filterConfig} draft={draft} onChange={setDraft} />
          )}
          {filterConfig.type === 'text' && (
            <TextFilter config={filterConfig} draft={draft} onChange={setDraft} />
          )}
          {filterConfig.type === 'number' && (
            <NumberFilter draft={draft} onChange={setDraft} />
          )}
          {filterConfig.type === 'date' && (
            <DateFilter
              draft={draft}
              onChange={setDraft}
              onRangeComplete={(v) => {
                onFilterChange?.(dataIndex, v)
                onClose()
              }}
            />
          )}

          <Divider style={{ margin: '12px 0 8px 0' }} />

          <div style={{ display: 'flex', gap: 6 }}>
            <Button size="small" style={{ flex: 1 }} disabled={!hasFilter} onClick={handleClearFilter}>
              {t('table.clearFilter')}
            </Button>
            <Button type="primary" size="small" style={{ flex: 1 }} onClick={handleApply}>
              {t('table.applyFilter')}
            </Button>
          </div>
        </>
      )}
    </div>
  )
}

export function ColumnFilterHeader({
  title,
  dataIndex,
  filterConfig,
  filterValue,
  sortDirection,
  onFilterChange,
  onSortChange,
  sortable = true,
  filterable = true,
}: ColumnFilterHeaderProps) {
  const { token } = theme.useToken()
  const [open, setOpen] = useState(false)

  const isFiltered = filterValue != null
  const isSorted = sortDirection != null
  const isActive = isFiltered || isSorted

  const shouldShowFilter = filterable && filterConfig != null
  const shouldShowSort = sortable

  if (!shouldShowFilter && !shouldShowSort) {
    return <span>{title}</span>
  }

  const SortIcon =
    sortDirection === 'asc'
      ? SortAscendingOutlined
      : sortDirection === 'desc'
        ? SortDescendingOutlined
        : null

  return (
    <Popover
      open={open}
      onOpenChange={setOpen}
      trigger="click"
      content={
        <FilterPanel
          dataIndex={dataIndex}
          filterConfig={filterConfig}
          filterValue={filterValue}
          sortDirection={sortDirection}
          sortable={shouldShowSort}
          filterable={shouldShowFilter}
          onFilterChange={onFilterChange}
          onSortChange={onSortChange}
          onClose={() => setOpen(false)}
        />
      }
      placement="bottomLeft"
      arrow={false}
      overlayInnerStyle={{
        padding: 14,
        borderRadius: 10,
        boxShadow: token.boxShadowSecondary,
      }}
    >
      <div className="cfh-root">
        <span className="cfh-title">{title}</span>
        <span className={`cfh-icons${isActive ? ' cfh-icons--active' : ''}`}>
          {SortIcon && (
            <SortIcon style={{ fontSize: 13, color: token.colorPrimary }} />
          )}
          {shouldShowFilter && (
            <Badge dot={isFiltered} size="small" color={token.colorPrimary} offset={[-1, 1]}>
              {isFiltered
                ? <FilterFilled style={{ fontSize: 12, color: token.colorPrimary }} />
                : <FilterOutlined style={{ fontSize: 12 }} />
              }
            </Badge>
          )}
        </span>
      </div>
    </Popover>
  )
}

export default ColumnFilterHeader
