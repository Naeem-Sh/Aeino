import { describe, it, expect } from 'vitest'

import { a4PageHeightPx } from './domToPdf'

describe('a4PageHeightPx', () => {
  it('matches the A4 aspect ratio (297/210) at the given CSS-px width', () => {
    expect(a4PageHeightPx(210)).toBeCloseTo(297, 5)
    expect(a4PageHeightPx(780)).toBeCloseTo(297 * (780 / 210), 5)
  })

  it('scales linearly with width, independent of render scale', () => {
    expect(a4PageHeightPx(1560)).toBeCloseTo(a4PageHeightPx(780) * 2, 5)
  })
})
