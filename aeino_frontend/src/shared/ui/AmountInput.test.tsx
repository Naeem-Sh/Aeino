import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { describe, it, expect, vi } from 'vitest'

vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (key: string) => (key === 'currency.rial' ? 'ریال' : key),
  }),
  // `format.ts` pulls in the i18n bootstrap, which needs this export to exist.
  initReactI18next: { type: '3rdParty', init: () => undefined },
}))

import AmountInput from './AmountInput'

function Harness({ initial }: { initial?: number }) {
  const [value, setValue] = useState<number | undefined>(initial)
  return <AmountInput value={value} onChange={setValue} aria-label="amount" />
}

describe('AmountInput', () => {
  it('states the unit of the number being typed against the box', () => {
    render(<Harness />)
    expect(screen.getByText('ریال')).toBeInTheDocument()
  })

  it('shows nothing below the box until an amount is entered', () => {
    render(<Harness />)
    expect(screen.queryByText(/تومان/)).not.toBeInTheDocument()
  })

  it('spells the Toman amount out — the extra zero the digits hide', async () => {
    render(<Harness />)
    await userEvent.type(screen.getByRole('textbox'), '5000000')
    // 5,000,000 rials → 500,000 tomans
    expect(screen.getByText('پانصد هزار تومان')).toBeInTheDocument()
  })

  it('restates the amount in words only — no second row of digits', async () => {
    render(<Harness />)
    await userEvent.type(screen.getByRole('textbox'), '5000000')
    expect(screen.queryByText(/۵۰۰٬۰۰۰/)).not.toBeInTheDocument()
  })

  it('groups the digits as they are typed', async () => {
    render(<Harness />)
    const input = screen.getByRole('textbox')
    await userEvent.type(input, '5000000')
    expect(input).toHaveValue('۵٬۰۰۰٬۰۰۰')
  })

  it('reports the typed value to the caller in Rials, ungrouped', async () => {
    const onChange = vi.fn()
    render(<AmountInput value={undefined} onChange={onChange} aria-label="amount" />)
    await userEvent.type(screen.getByRole('textbox'), '5')
    expect(onChange).toHaveBeenLastCalledWith(5)
  })
})
