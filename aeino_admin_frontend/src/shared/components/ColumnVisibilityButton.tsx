import { useMemo, useState } from 'react'
import { Badge, Button, Checkbox, Divider, Input, Popover, Tooltip, theme } from 'antd'
import { SettingOutlined, SearchOutlined } from '@ant-design/icons'
import { useTranslation } from 'react-i18next'
import { formatDigits, formatNumber } from '@shared/utils/format'
import './ColumnFilterHeader.css'

/** How many columns before the panel is worth a search box. */
const SEARCH_THRESHOLD = 10

export interface ColumnOption {
  key: string
  label: string
}

export interface ColumnVisibilityButtonProps {
  /** Every column the operator may hide, in table order. */
  columns: ColumnOption[]
  /** Keys currently hidden. */
  hidden: string[]
  onChange: (hidden: string[]) => void
  size?: 'small' | 'middle' | 'large'
}

function Panel({
  columns,
  hidden,
  onChange,
}: Pick<ColumnVisibilityButtonProps, 'columns' | 'hidden' | 'onChange'>) {
  const { t } = useTranslation()
  const [search, setSearch] = useState('')

  const hiddenSet = useMemo(() => new Set(hidden), [hidden])
  const visibleCount = columns.length - columns.filter((c) => hiddenSet.has(c.key)).length

  const q = search.trim().toLowerCase()
  const shown = q
    ? columns.filter((c) => c.label.toLowerCase().includes(q))
    : columns

  const toggle = (key: string, visible: boolean) => {
    onChange(visible ? hidden.filter((k) => k !== key) : [...hidden, key])
  }

  return (
    <div style={{ width: 240, display: 'flex', flexDirection: 'column' }}>
      <div style={{ fontSize: 12, fontWeight: 600, marginBottom: 8, opacity: 0.65 }}>
        {t('table.columns.title')}
      </div>

      {columns.length >= SEARCH_THRESHOLD && (
        <Input
          size="small"
          allowClear
          prefix={<SearchOutlined style={{ opacity: 0.45 }} />}
          placeholder={t('table.columns.search')}
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          style={{ marginBottom: 8 }}
        />
      )}

      <div style={{ maxHeight: 260, overflowY: 'auto', marginInline: -6, paddingInline: 6 }}>
        {shown.length === 0 && (
          <div style={{ fontSize: 12, opacity: 0.5, padding: '6px 2px' }}>
            {t('table.noData')}
          </div>
        )}
        {shown.map((col) => {
          const isVisible = !hiddenSet.has(col.key)
          // The last visible column cannot be hidden — an all-hidden table is a
          // dead end the operator would have to reload the page to escape.
          const isLastVisible = isVisible && visibleCount === 1
          return (
            <label
              key={col.key}
              className="cfh-enum-row"
              style={{ cursor: isLastVisible ? 'not-allowed' : 'pointer' }}
            >
              <Checkbox
                checked={isVisible}
                disabled={isLastVisible}
                onChange={(e) => toggle(col.key, e.target.checked)}
              />
              <span
                style={{
                  flex: 1,
                  fontSize: 13,
                  overflow: 'hidden',
                  textOverflow: 'ellipsis',
                  whiteSpace: 'nowrap',
                }}
                title={col.label}
              >
                {col.label}
              </span>
            </label>
          )
        })}
      </div>

      <Divider style={{ margin: '8px 0' }} />

      <Button
        size="small"
        block
        disabled={hidden.length === 0}
        onClick={() => onChange([])}
      >
        {t('table.columns.showAll')}
      </Button>
    </div>
  )
}

/**
 * Toolbar control that hides/shows table columns.
 *
 * Rendered by {@link TableExportBar}, so every admin table built through
 * `withColumnFilters` gets it without touching the page.
 */
export function ColumnVisibilityButton({
  columns,
  hidden,
  onChange,
  size = 'small',
}: ColumnVisibilityButtonProps) {
  const { t } = useTranslation()
  const { token } = theme.useToken()
  const [open, setOpen] = useState(false)

  if (columns.length === 0) return null

  const keys = new Set(columns.map((c) => c.key))
  const hiddenCount = hidden.filter((k) => keys.has(k)).length

  return (
    <Popover
      open={open}
      onOpenChange={setOpen}
      trigger="click"
      placement="bottomLeft"
      arrow={false}
      content={<Panel columns={columns} hidden={hidden} onChange={onChange} />}
      overlayInnerStyle={{
        padding: 14,
        borderRadius: 10,
        boxShadow: token.boxShadowSecondary,
      }}
    >
      <span>
        <Tooltip
          title={
            hiddenCount > 0
              ? t('table.columns.hiddenTip', { hiddenCount: formatNumber(hiddenCount) })
              : t('table.columns.tip')
          }
        >
          {/* A formatted string is truthy, so zero has to stay a number —
              that is what tells Badge to render nothing at all. */}
          <Badge
            count={hiddenCount > 0 ? formatDigits(hiddenCount) : 0}
            size="small"
            offset={[-2, 2]}
          >
            <Button size={size} icon={<SettingOutlined />}>
              {t('table.columns.button')}
            </Button>
          </Badge>
        </Tooltip>
      </span>
    </Popover>
  )
}

export default ColumnVisibilityButton
