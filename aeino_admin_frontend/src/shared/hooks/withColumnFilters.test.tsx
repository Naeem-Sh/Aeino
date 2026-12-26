import { describe, it, expect, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
// Without the real bundle `t()` echoes the key, so the toolbar button would be
// found by an English-looking string that never ships.
import '@shared/i18n'
import { withColumnFilters, type ExportableColumn } from './withColumnFilters'
import type { TableFilterState } from './useTableFilter'

interface Row {
  id: number
  name: string
  phone: string
}

const COLUMNS: ExportableColumn<Row>[] = [
  { title: 'شناسه', dataIndex: 'id' },
  { title: 'نام', dataIndex: 'name' },
  { title: 'شماره', dataIndex: 'phone' },
  { title: 'عملیات', key: 'actions', render: () => null },
]

const DATA: Row[] = [{ id: 1, name: 'علی', phone: '0912' }]

function makeState(
  hiddenColumns: string[],
  setHiddenColumns = vi.fn(),
): Pick<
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
> {
  return {
    filters: {},
    sorts: {},
    setFilter: vi.fn(),
    setSort: vi.fn(),
    autoDetect: () => ({ type: 'text' }),
    filteredData: DATA,
    hasData: true,
    hiddenColumns,
    setHiddenColumns,
  }
}

describe('withColumnFilters — column visibility', () => {
  it('keeps every column when nothing is hidden', () => {
    const { columns } = withColumnFilters(COLUMNS, makeState([]), {
      export: { title: 'کاربران' },
    })
    expect(columns).toHaveLength(4)
  })

  it('drops hidden columns from the rendered table', () => {
    const { columns } = withColumnFilters(COLUMNS, makeState(['phone']), {
      export: { title: 'کاربران' },
    })
    expect(columns.map((c) => c.key ?? (c as { dataIndex?: string }).dataIndex)).toEqual([
      'id',
      'name',
      'actions',
    ])
  })

  it('drops hidden columns from the export/print output too', async () => {
    const { ExportBar } = withColumnFilters(COLUMNS, makeState(['phone']), {
      export: { title: 'کاربران' },
    })
    render(<ExportBar />)
    await userEvent.click(screen.getByRole('button', { name: /ستون/ }))
    // Only the three non-action columns are offered, and the hidden one is off.
    const boxes = screen.getAllByRole('checkbox') as HTMLInputElement[]
    expect(boxes).toHaveLength(3)
    expect(boxes.filter((b) => b.checked)).toHaveLength(2)
  })

  it('reports the newly hidden column when a box is unchecked', async () => {
    const setHidden = vi.fn()
    const { ExportBar } = withColumnFilters(COLUMNS, makeState([], setHidden), {
      export: { title: 'کاربران' },
    })
    render(<ExportBar />)
    await userEvent.click(screen.getByRole('button', { name: /ستون/ }))
    const boxes = screen.getAllByRole('checkbox')
    await userEvent.click(boxes[2]!)
    expect(setHidden).toHaveBeenCalledWith(['phone'])
  })

  it('ignores hidden keys that no longer match a column', () => {
    const { columns } = withColumnFilters(COLUMNS, makeState(['gone']), {
      export: { title: 'کاربران' },
    })
    expect(columns).toHaveLength(4)
  })
})
