import { render, screen, fireEvent } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { describe, it, expect, vi } from 'vitest'

vi.mock('react-i18next', () => ({
  useTranslation: () => ({ t: (key: string) => key }),
}))

import OtpInput from './OtpInput'

// ─── helpers ──────────────────────────────────────────────────────────────────

interface ControlledProps {
  initialValue?: string
  onChange?: (value: string) => void
  length?: number
  disabled?: boolean
  autoFocus?: boolean
}

function ControlledOtpInput({ initialValue = '', onChange, ...props }: ControlledProps) {
  const [value, setValue] = useState(initialValue)
  return (
    <OtpInput
      {...props}
      value={value}
      onChange={(v) => {
        setValue(v)
        onChange?.(v)
      }}
    />
  )
}

function getInputs() {
  return screen.getAllByRole('textbox') as HTMLInputElement[]
}

function at(inputs: HTMLInputElement[], index: number): HTMLInputElement {
  const input = inputs[index]
  if (!input) throw new Error(`expected an OTP box at index ${index}`)
  return input
}

// ─── tests ────────────────────────────────────────────────────────────────────

describe('OtpInput', () => {
  it('renders 6 digit boxes by default', () => {
    render(<ControlledOtpInput autoFocus={false} />)
    expect(getInputs()).toHaveLength(6)
  })

  it('renders a custom number of digit boxes', () => {
    render(<ControlledOtpInput autoFocus={false} length={4} />)
    expect(getInputs()).toHaveLength(4)
  })

  it('autofocuses the first box by default', () => {
    render(<ControlledOtpInput />)
    expect(at(getInputs(), 0)).toHaveFocus()
  })

  it('does not autofocus when autoFocus is false', () => {
    render(<ControlledOtpInput autoFocus={false} />)
    expect(at(getInputs(), 0)).not.toHaveFocus()
  })

  it('exposes the group with an accessible role and label', () => {
    render(<ControlledOtpInput autoFocus={false} />)
    const group = screen.getByRole('group')
    expect(group).toHaveAttribute('aria-label', 'auth.otp_input_group')
  })

  it('marks only the first box for one-time-code autocomplete', () => {
    render(<ControlledOtpInput autoFocus={false} />)
    const inputs = getInputs()
    expect(at(inputs, 0)).toHaveAttribute('autocomplete', 'one-time-code')
    expect(at(inputs, 1)).toHaveAttribute('autocomplete', 'off')
  })

  it('typing a digit fills the box and advances focus to the next box', async () => {
    render(<ControlledOtpInput autoFocus={false} />)
    const inputs = getInputs()
    await userEvent.type(at(inputs, 0), '5')
    expect(at(inputs, 0)).toHaveValue('5')
    expect(at(inputs, 1)).toHaveFocus()
  })

  it('filters out non-digit characters and does not advance focus', async () => {
    render(<ControlledOtpInput autoFocus={false} />)
    const inputs = getInputs()
    await userEvent.type(at(inputs, 0), 'a')
    expect(at(inputs, 0)).toHaveValue('')
    expect(at(inputs, 1)).not.toHaveFocus()
  })

  it('calls onChange with the accumulated value as digits are entered', async () => {
    const onChange = vi.fn()
    render(<ControlledOtpInput autoFocus={false} onChange={onChange} />)
    const inputs = getInputs()
    await userEvent.type(at(inputs, 0), '1')
    expect(onChange).toHaveBeenLastCalledWith('1')
    await userEvent.type(at(inputs, 1), '2')
    expect(onChange).toHaveBeenLastCalledWith('12')
  })

  it('fills every box when a full code is pasted', () => {
    render(<ControlledOtpInput autoFocus={false} />)
    const inputs = getInputs()
    fireEvent.paste(at(inputs, 0), { clipboardData: { getData: () => '123456' } })
    expect(inputs.map((i) => i.value).join('')).toBe('123456')
  })

  it('ignores a paste that contains no digits', () => {
    render(<ControlledOtpInput autoFocus={false} initialValue="12" />)
    const inputs = getInputs()
    fireEvent.paste(at(inputs, 0), { clipboardData: { getData: () => 'abc' } })
    expect(inputs.map((i) => i.value).join('')).toBe('12')
  })

  it('backspace on a filled box clears it without moving focus', () => {
    render(<ControlledOtpInput autoFocus={false} initialValue="12" />)
    const inputs = getInputs()
    at(inputs, 1).focus()
    fireEvent.keyDown(at(inputs, 1), { key: 'Backspace' })
    expect(at(inputs, 1)).toHaveValue('')
    expect(at(inputs, 1)).toHaveFocus()
  })

  it('backspace on an already-empty box moves focus to the previous box', () => {
    render(<ControlledOtpInput autoFocus={false} initialValue="12" />)
    const inputs = getInputs()
    at(inputs, 2).focus()
    fireEvent.keyDown(at(inputs, 2), { key: 'Backspace' })
    expect(at(inputs, 1)).toHaveFocus()
  })

  it('backspace on the first empty box does not move focus past the start', () => {
    render(<ControlledOtpInput autoFocus={false} />)
    const inputs = getInputs()
    at(inputs, 0).focus()
    fireEvent.keyDown(at(inputs, 0), { key: 'Backspace' })
    expect(at(inputs, 0)).toHaveFocus()
  })

  it('ArrowRight moves focus to the previous box', () => {
    render(<ControlledOtpInput autoFocus={false} initialValue="12" />)
    const inputs = getInputs()
    at(inputs, 1).focus()
    fireEvent.keyDown(at(inputs, 1), { key: 'ArrowRight' })
    expect(at(inputs, 0)).toHaveFocus()
  })

  it('ArrowLeft moves focus to the next box', () => {
    render(<ControlledOtpInput autoFocus={false} initialValue="12" />)
    const inputs = getInputs()
    at(inputs, 0).focus()
    fireEvent.keyDown(at(inputs, 0), { key: 'ArrowLeft' })
    expect(at(inputs, 1)).toHaveFocus()
  })

  it('ArrowRight on the first box does not move focus', () => {
    render(<ControlledOtpInput autoFocus={false} />)
    const inputs = getInputs()
    at(inputs, 0).focus()
    fireEvent.keyDown(at(inputs, 0), { key: 'ArrowRight' })
    expect(at(inputs, 0)).toHaveFocus()
  })

  it('ArrowLeft on the last box does not move focus', () => {
    render(<ControlledOtpInput autoFocus={false} length={4} initialValue="123" />)
    const inputs = getInputs()
    at(inputs, 3).focus()
    fireEvent.keyDown(at(inputs, 3), { key: 'ArrowLeft' })
    expect(at(inputs, 3)).toHaveFocus()
  })

  it('blurs the last box once the code is fully entered', async () => {
    render(<ControlledOtpInput autoFocus={false} initialValue="12345" />)
    const inputs = getInputs()
    at(inputs, 5).focus()
    await userEvent.type(at(inputs, 5), '6')
    expect(at(inputs, 5)).not.toHaveFocus()
  })

  it('disables all boxes when disabled is true', () => {
    render(<ControlledOtpInput autoFocus={false} disabled />)
    getInputs().forEach((input) => expect(input).toBeDisabled())
  })
})
