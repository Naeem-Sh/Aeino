import { describe, it, expect } from 'vitest'
import { render } from '@testing-library/react'
import { Table } from 'antd'

import { FitTableCard } from '@shared/components/FitTableCard'
import {
  computeTableBodyHeight,
  MIN_BODY_HEIGHT,
  type TableGeometry,
} from './useFitTableHeight'

/**
 * A 600px-tall container holding a table with a 40px pinned header at the top and
 * a 32px pager below the body — so 528px is left for the rows.
 */
const GEOMETRY: TableGeometry = {
  containerHeight: 600,
  containerTop: 200,
  bodyTop: 240,
  bodyBottom: 768,
  wrapperBottom: 800,
}

describe('computeTableBodyHeight', () => {
  it('subtracts what sits above and below the body', () => {
    expect(computeTableBodyHeight(GEOMETRY)).toBe(528)
  })

  it('is a fixed point — feeding the result back reproduces it', () => {
    // This is the property that keeps the measurement from oscillating: applying
    // the computed height moves bodyBottom and wrapperBottom by the same delta,
    // and the next pass must land on the same number.
    const applied = computeTableBodyHeight(GEOMETRY)
    const delta = applied - (GEOMETRY.bodyBottom - GEOMETRY.bodyTop)
    expect(
      computeTableBodyHeight({
        ...GEOMETRY,
        bodyBottom: GEOMETRY.bodyBottom + delta,
        wrapperBottom: GEOMETRY.wrapperBottom + delta,
      }),
    ).toBe(applied)
  })

  it('ignores a bottom pager that is not there', () => {
    expect(
      computeTableBodyHeight({ ...GEOMETRY, wrapperBottom: GEOMETRY.bodyBottom }),
    ).toBe(560)
  })

  it('floors at MIN_BODY_HEIGHT rather than collapsing on a short viewport', () => {
    // 120px of container against 40px of header and 32px of pager would leave
    // 48px — less than two rows.
    expect(computeTableBodyHeight({ ...GEOMETRY, containerHeight: 120 })).toBe(
      MIN_BODY_HEIGHT,
    )
  })

  it('rounds to whole pixels', () => {
    expect(computeTableBodyHeight({ ...GEOMETRY, bodyTop: 240.4 })).toBe(528)
  })
})

describe('FitTableCard', () => {
  it('gives the table a scrolling body rather than letting it grow', () => {
    const { container } = render(
      <FitTableCard>
        {(scrollY) => (
          <Table
            rowKey="id"
            dataSource={[{ id: 1, name: 'علی' }]}
            columns={[{ title: 'نام', dataIndex: 'name' }]}
            pagination={false}
            scroll={{ y: scrollY }}
          />
        )}
      </FitTableCard>,
    )

    // The split header/body markup only exists when `scroll.y` reached the table,
    // which is the whole point of the render prop.
    expect(container.querySelector('.ant-table-header')).not.toBeNull()
    expect(container.querySelector('.ant-table-body')).not.toBeNull()
  })

  it('renders the toolbar above the measured area, not inside it', () => {
    const { container } = render(
      <FitTableCard toolbar={<button type="button">خروجی</button>}>
        {(scrollY) => (
          <Table
            rowKey="id"
            dataSource={[]}
            columns={[{ title: 'نام', dataIndex: 'name' }]}
            pagination={false}
            scroll={{ y: scrollY }}
          />
        )}
      </FitTableCard>,
    )

    // A toolbar inside the measured element would be counted twice: once as part
    // of the container's height and again as overhead above the body.
    const measured = container.querySelector('.fit-table-card__body')
    expect(container.querySelector('.fit-table-card__toolbar button')).not.toBeNull()
    expect(measured?.querySelector('button')).toBeNull()
  })
})
