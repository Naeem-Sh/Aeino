import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { describe, it, expect, vi, beforeEach } from 'vitest'

// ─── module mocks ─────────────────────────────────────────────────────────────

vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      opts ? `${key}::${JSON.stringify(opts)}` : key,
  }),
  initReactI18next: { type: '3rdParty', init: () => undefined },
}))

const mockPost = vi.fn()
vi.mock('@api', () => ({
  publicApi: {
    get: vi.fn().mockResolvedValue({ data: { messages: [] } }),
    post: (...args: unknown[]) => mockPost(...args),
  },
}))
vi.mock('@api/errors', () => ({ mapBackendError: () => 'error' }))

const mockToastError = vi.fn()
vi.mock('sonner', () => ({
  toast: { error: (...a: unknown[]) => mockToastError(...a), success: vi.fn() },
}))

let currentUser: { id: number; phone: string; full_name: string } | null = null
vi.mock('@shared/auth/AuthProvider', () => ({
  useAuthContext: () => ({ user: currentUser, loading: false }),
}))

import SupportWidget from './SupportWidget'

// ─── helpers ──────────────────────────────────────────────────────────────────

function renderWidget() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <SupportWidget />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

/**
 * Open the panel and land on the ceremony-report form.
 *
 * The step body lives inside `AnimatePresence mode="wait"`, so the outgoing
 * step is still mounted for a frame after the click — every step transition
 * has to be awaited on the content that arrives, not asserted synchronously.
 */
async function openReportForm(user: ReturnType<typeof userEvent.setup>) {
  await user.click(screen.getByLabelText('support.panel.title'))
  await user.click(await screen.findByText('support.menu.report_title'))
  await screen.findByText('support.report.send_otp')
}

/** The six OTP boxes, once the OTP step has actually swapped in. */
async function otpBoxes(): Promise<HTMLElement[]> {
  await screen.findByText('support.report.submit')
  return (await screen.findAllByRole('textbox')).slice(-6)
}

const VALID_CODE = 'ABC234'
const VALID_DESCRIPTION = 'این مراسم جعلی به نظر می‌رسد و نام‌ها نمی‌خواند'

describe('SupportWidget — ceremony report', () => {
  beforeEach(() => {
    currentUser = null
    mockPost.mockReset()
    mockToastError.mockReset()
  })

  it('sends no OTP until the code and the description both validate', async () => {
    const user = userEvent.setup()
    renderWidget()
    await openReportForm(user)

    // Nothing filled in — the request must not leave the browser.
    await user.click(screen.getByText('support.report.send_otp'))

    expect(await screen.findByText('support.report.code_invalid')).toBeInTheDocument()
    expect(screen.getByText(/support\.report\.description_too_short/)).toBeInTheDocument()
    expect(mockPost).not.toHaveBeenCalled()
  })

  it('rejects a short code that is the wrong shape before any request', async () => {
    const user = userEvent.setup()
    renderWidget()
    await openReportForm(user)

    await user.type(screen.getByLabelText('join.code_label'), 'AB1')
    await user.type(screen.getByLabelText('support.report.description_label'), VALID_DESCRIPTION)
    await user.click(screen.getByText('support.report.send_otp'))

    expect(await screen.findByText('support.report.code_invalid')).toBeInTheDocument()
    expect(mockPost).not.toHaveBeenCalled()
  })

  it('walks a guest from the form through the OTP to the confirmation', async () => {
    const user = userEvent.setup()
    mockPost
      .mockResolvedValueOnce({ data: { expires_in: 120, phone: '+989121234567' } })
      .mockResolvedValueOnce({ data: { report_id: 5, message: 'support.report.success' } })

    renderWidget()
    await openReportForm(user)

    await user.type(screen.getByLabelText('join.code_label'), VALID_CODE)
    await user.type(screen.getByLabelText('support.report.description_label'), VALID_DESCRIPTION)
    await user.type(screen.getByLabelText('support.report.phone_label'), '09121234567')
    await user.click(screen.getByText('support.report.send_otp'))

    await waitFor(() =>
      expect(mockPost).toHaveBeenCalledWith('/support/ceremony-reports/request-otp', {
        phone: '09121234567',
      }),
    )

    // Typing the last digit submits — the OTP field auto-advances.
    const boxes = await otpBoxes()
    for (let i = 0; i < 6; i += 1) await user.type(boxes[i]!, String(i + 1))

    await waitFor(() =>
      expect(mockPost).toHaveBeenLastCalledWith('/support/ceremony-reports', {
        ceremony_code: VALID_CODE,
        description: VALID_DESCRIPTION,
        phone: '09121234567',
        otp_code: '123456',
      }),
    )
    expect(await screen.findByText('support.report.success_title')).toBeInTheDocument()
  })

  it('asks a logged-in reporter for no phone and uses the account number', async () => {
    currentUser = { id: 3, phone: '+989120001111', full_name: 'رضا' }
    const user = userEvent.setup()
    mockPost.mockResolvedValueOnce({ data: { expires_in: 120, phone: '+989120001111' } })

    renderWidget()
    await openReportForm(user)

    expect(screen.queryByLabelText('support.report.phone_label')).not.toBeInTheDocument()

    await user.type(screen.getByLabelText('join.code_label'), VALID_CODE)
    await user.type(screen.getByLabelText('support.report.description_label'), VALID_DESCRIPTION)
    await user.click(screen.getByText('support.report.send_otp'))

    await waitFor(() =>
      expect(mockPost).toHaveBeenCalledWith('/support/ceremony-reports/request-otp', {
        phone: '+989120001111',
      }),
    )
  })

  it('keeps the typed description when the code is wrong', async () => {
    const user = userEvent.setup()
    mockPost
      .mockResolvedValueOnce({ data: { expires_in: 120, phone: '+989121234567' } })
      .mockRejectedValueOnce(new Error('bad code'))

    renderWidget()
    await openReportForm(user)

    await user.type(screen.getByLabelText('join.code_label'), VALID_CODE)
    await user.type(screen.getByLabelText('support.report.description_label'), VALID_DESCRIPTION)
    await user.type(screen.getByLabelText('support.report.phone_label'), '09121234567')
    await user.click(screen.getByText('support.report.send_otp'))

    const boxes = await otpBoxes()
    for (let i = 0; i < 6; i += 1) await user.type(boxes[i]!, '9')

    await waitFor(() => expect(mockToastError).toHaveBeenCalled())
    // Still on the OTP step, and the report was never written.
    expect(screen.queryByText('support.report.success_title')).not.toBeInTheDocument()

    // Going back shows the description intact — retyping it because of a
    // mistyped digit is the fastest way to lose a report.
    await user.click(screen.getByLabelText('buttons.back'))
    expect(await screen.findByLabelText('support.report.description_label')).toHaveValue(
      VALID_DESCRIPTION,
    )
  })
})
