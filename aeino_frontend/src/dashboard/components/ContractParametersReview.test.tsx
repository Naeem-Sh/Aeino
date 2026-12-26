import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, it, expect, vi } from 'vitest'

// Echo the key plus its interpolation so a problem message proves the field
// name is actually threaded through, without pinning the test to Persian copy.
vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      opts && 'field' in opts ? `${key}::${String(opts.field)}` : key,
  }),
  initReactI18next: { type: '3rdParty', init: () => undefined },
}))

import ContractParametersReview from './ContractParametersReview'

const PARAMS = [
  { placeholder: 'event_date', group: 'ceremony', label: 'تاریخ مراسم', value: '۱۴۰۹/۰۳/۲۵' },
  { placeholder: 'event_venue_name', group: 'ceremony', label: 'نام تالار', value: '' },
  { placeholder: 'host_full_name', group: 'host', label: 'نام میزبان', value: 'علی محمدی' },
]

describe('ContractParametersReview', () => {
  it('shows the real value the contract will carry, not a schematic one', () => {
    render(<ContractParametersReview parameters={PARAMS} problems={[]} onEdit={() => {}} />)
    expect(screen.getByText('۱۴۰۹/۰۳/۲۵')).toBeInTheDocument()
    expect(screen.getByText('علی محمدی')).toBeInTheDocument()
  })

  it('marks a blank value instead of leaving a row that reads as fine', () => {
    render(<ContractParametersReview parameters={PARAMS} problems={[]} onEdit={() => {}} />)
    expect(
      screen.getByText('ceremony.wizard.step3.contract_params_empty'),
    ).toBeInTheDocument()
  })

  it('names the offending field in the problem message', () => {
    render(
      <ContractParametersReview
        parameters={PARAMS}
        problems={[
          { placeholder: 'event_venue_name', label: 'نام تالار', code: 'missing' },
        ]}
        onEdit={() => {}}
      />,
    )
    expect(
      screen.getByText('ceremony.wizard.step3.contract_problem.missing::نام تالار'),
    ).toBeInTheDocument()
    expect(screen.getByRole('alert')).toBeInTheDocument()
  })

  it('offers the way back to the step that owns the wrong value', async () => {
    // "Notice it and fix it" is only half done if the host cannot get back to
    // the form — a read-only list would just tell them they are stuck.
    const onEdit = vi.fn()
    render(<ContractParametersReview parameters={PARAMS} problems={[]} onEdit={onEdit} />)
    await userEvent.click(
      screen.getByRole('button', { name: /contract_params_edit/ }),
    )
    expect(onEdit).toHaveBeenCalledOnce()
  })

  it('renders nothing for a contract with no parameters', () => {
    // A fixed-text agreement has nothing to check; an empty card is noise.
    const { container } = render(
      <ContractParametersReview parameters={[]} problems={[]} onEdit={() => {}} />,
    )
    expect(container).toBeEmptyDOMElement()
  })

  it('groups the parameters so the parties do not blur into the ceremony', () => {
    render(<ContractParametersReview parameters={PARAMS} problems={[]} onEdit={() => {}} />)
    expect(
      screen.getByText('ceremony.wizard.step3.contract_group.host'),
    ).toBeInTheDocument()
    expect(
      screen.getByText('ceremony.wizard.step3.contract_group.ceremony'),
    ).toBeInTheDocument()
  })
})
