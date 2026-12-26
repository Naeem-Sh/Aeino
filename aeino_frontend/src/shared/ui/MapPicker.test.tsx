import { render } from '@testing-library/react'
import { describe, it, expect, vi } from 'vitest'

vi.mock('react-i18next', () => ({
  useTranslation: () => ({ t: (key: string) => key }),
  initReactI18next: { type: '3rdParty', init: () => undefined },
}))

import MapPicker from './MapPicker'

describe('MapPicker', () => {
  // Leaflet paints its panes at z-index 400 and its controls at 1000, and it
  // leaves `.leaflet-container` as `position: relative` with no z-index — so
  // without an explicit stacking context those numbers compete against the
  // whole page. That is how the province/city Combobox on the ceremony wizard
  // ended up rendering *behind* the map: its popover portals to <body> at
  // z-50, and 50 loses to 400. Verified in Chromium — at a point where the two
  // overlap, the topmost element is the Leaflet pane without `isolation:
  // isolate` on the container and the popover with it.
  //
  // jsdom computes no stacking contexts, so this asserts the class rather than
  // the paint order. It exists to stop someone tidying `isolate` away as a
  // stray utility: the bug it prevents is invisible until a dropdown opens
  // over a map.
  it('keeps the map in its own stacking context so overlays can sit on top', () => {
    const { container } = render(<MapPicker value={null} />)
    const mapContainer = container.querySelector('.isolate')
    expect(mapContainer).not.toBeNull()
    expect(mapContainer).toHaveClass('overflow-hidden')
  })

  it('renders the map container even when the SDK never loads', () => {
    // No VITE_NESHAN_API_KEY in the test env: the picker reports the error but
    // must still lay out its box, or the wizard step collapses around it.
    const { container } = render(<MapPicker value={null} />)
    expect(container.querySelector('.isolate')).toBeInTheDocument()
  })
})
