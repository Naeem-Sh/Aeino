import { render, screen } from '@testing-library/react'
import { describe, it, expect } from 'vitest'

import Money from './Money'

describe('Money', () => {
  it('renders the Toman value of a Rial amount', () => {
    render(<Money rials={5_000_000} />)
    // 5,000,000 rials = 500,000 tomans, grouped in Persian digits.
    expect(screen.getByText('۵۰۰٬۰۰۰')).toBeInTheDocument()
  })

  it('carries the amount spelled out in Toman as its hover title', () => {
    render(<Money rials={5_000_000} />)
    expect(screen.getByText('۵۰۰٬۰۰۰')).toHaveAttribute('title', 'پانصد هزار تومان')
  })

  it('tells apart two amounts one zero apart — the reason the title exists', () => {
    const { rerender } = render(<Money rials={5_000_000} />)
    expect(screen.getByText('۵۰۰٬۰۰۰')).toHaveAttribute('title', 'پانصد هزار تومان')
    rerender(<Money rials={50_000_000} />)
    expect(screen.getByText('۵٬۰۰۰٬۰۰۰')).toHaveAttribute('title', 'پنج میلیون تومان')
  })

  it('omits the title for a zero amount rather than saying «صفر تومان»', () => {
    const { container } = render(<Money rials={0} />)
    expect(container.querySelector('span')).not.toHaveAttribute('title')
  })

  it('leaves the unit off by default', () => {
    const { container } = render(<Money rials={5_000_000} />)
    expect(container.textContent).toBe('۵۰۰٬۰۰۰')
  })

  it('renders the unit beside the figure on request — so a table cell carries it instead of the column header', () => {
    const { container } = render(<Money rials={5_000_000} withUnit />)
    expect(screen.getByText('تومان')).toBeInTheDocument()
    expect(container.textContent).toBe('۵۰۰٬۰۰۰ تومان')
  })

  it('passes className through so it inherits the parent style slot', () => {
    const { container } = render(<Money rials={1_000_000} className="tabular-nums" />)
    expect(container.querySelector('span')).toHaveClass('tabular-nums')
  })
})
