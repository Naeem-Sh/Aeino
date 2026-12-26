import { useState } from 'react'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, it, expect } from 'vitest'

import { NumberInput } from './NumberInput'

function Harness({ grouping = true }: { grouping?: boolean }) {
  const [value, setValue] = useState<number | null>(null)
  return (
    <>
      <NumberInput
        grouping={grouping}
        value={value ?? undefined}
        onChange={(v) => setValue(v ?? null)}
        aria-label="amount"
      />
      <output data-testid="value">{value === null ? 'null' : String(value)}</output>
    </>
  )
}

describe('NumberInput', () => {
  it('shows Latin typing back as grouped Persian digits', async () => {
    render(<Harness />)
    const input = screen.getByLabelText('amount')

    await userEvent.type(input, '1234567')

    expect(input).toHaveValue('۱٬۲۳۴٬۵۶۷')
    // The form still receives a plain number — only the display is Persian.
    expect(screen.getByTestId('value')).toHaveTextContent('1234567')
  })

  it('accepts Persian digits typed on a Persian keyboard', async () => {
    render(<Harness />)
    const input = screen.getByLabelText('amount')

    await userEvent.type(input, '۵۰۰۰۰')

    expect(screen.getByTestId('value')).toHaveTextContent('50000')
    expect(input).toHaveValue('۵۰٬۰۰۰')
  })

  it('accepts the Arabic-Indic digits an Arabic layout emits', async () => {
    render(<Harness />)
    await userEvent.type(screen.getByLabelText('amount'), '٢٥٠')

    expect(screen.getByTestId('value')).toHaveTextContent('250')
  })

  it('keeps decimals typable', async () => {
    render(<Harness />)
    const input = screen.getByLabelText('amount')

    await userEvent.type(input, '1234.5')

    expect(input).toHaveValue('۱٬۲۳۴٫۵')
    expect(screen.getByTestId('value')).toHaveTextContent('1234.5')
  })

  it('omits the separator when the number is an identifier', async () => {
    render(<Harness grouping={false} />)
    const input = screen.getByLabelText('amount')

    await userEvent.type(input, '1404')

    // A fiscal year is not «۱٬۴۰۴».
    expect(input).toHaveValue('۱۴۰۴')
    expect(screen.getByTestId('value')).toHaveTextContent('1404')
  })
})
