import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { describe, it, expect, vi, beforeEach } from 'vitest'

import type { CeremonyStatus } from '@shared/types/ceremony'
import { formatNumber } from '@shared/utils/format'

// ─── module mocks ─────────────────────────────────────────────────────────────

vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      opts ? `${key}::${JSON.stringify(opts)}` : key,
  }),
  initReactI18next: { type: '3rdParty', init: () => undefined },
}))

vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual<typeof import('react-router-dom')>('react-router-dom')
  return { ...actual, useNavigate: () => vi.fn(), useParams: () => ({ id: '10' }) }
})

// Leaflet/Neshan and the SSE stream are chrome for this test and both reach
// for browser APIs jsdom does not provide.
vi.mock('@shared/ui/MapPicker', () => ({ default: () => <div /> }))
vi.mock('@dashboard/hooks/useRealtimeCeremony', () => ({
  useRealtimeCeremony: () => ({ isLive: false }),
}))

const mockGet = vi.fn()
vi.mock('@api/client', () => ({
  publicApi: { get: (...args: unknown[]) => mockGet(...args) },
  dashboardApi: { get: (...args: unknown[]) => mockGet(...args), post: vi.fn() },
}))

import CeremonyDetailPage from './CeremonyDetailPage'

// ─── fixtures ─────────────────────────────────────────────────────────────────

function ceremony(status: CeremonyStatus) {
  return {
    id: 10,
    display_name: 'شادروان حسن رضایی',
    host_name: 'مریم رضایی',
    slug: 'hasan-rezaei',
    short_code: 'AB12CD',
    event_date: '2026-05-30',
    event_time: null,
    location: 'شهر تهران، تالار ارکیده',
    location_lat: null,
    location_lng: null,
    status,
    first_gift_paid_at: '2026-05-30T10:30:00Z',
    gifts_close_at: '2026-06-01T10:30:00Z',
    closed_at: status === 'closed' ? '2026-06-01T10:30:00Z' : null,
    closed_reason: status === 'closed' ? ('host' as const) : null,
    is_public: true,
    gift_target_amount: null,
    ceremony_type_id: 3,
    ceremony_type_name_fa: 'ترحیم',
    host_user_id: 7,
    created_at: '2026-05-20T08:00:00Z',
  }
}

const GIFTS = {
  items: [
    {
      id: 1,
      ceremony_id: 10,
      amount: 5_000_000,
      commission_amount: 5_000,
      total_paid: 5_005_000,
      honoree_name: 'سارا نوری',
      is_proxy_gift: false,
      status: 'paid',
      paid_at: '2026-05-30T10:30:00Z',
      refunded_at: null,
      created_at: '2026-05-30T10:30:00Z',
    },
  ],
  total_count: 1,
  total_paid_amount: 5_000_000,
  page: 1,
  page_size: 20,
}

const BALANCE = {
  ceremony_id: 10,
  total_paid_amount: 5_000_000,
  already_settled_amount: 0,
  available_amount: 4_995_000,
  pending_settlement_id: null,
}

/** The unfinished-registration read the page makes while status is pending. */
function draft(legalTermsAccepted: boolean) {
  return {
    ceremony_id: 10,
    status: 'pending_payment',
    setup_fee_amount: 2_000_000,
    ceremony_type_code: 'funeral',
    beneficiary_primary: { name: 'حسن رضایی', national_id: '3000000003' },
    beneficiary_secondary: null,
    event_date: '2026-05-30',
    event_time: null,
    event_province: 'تهران',
    event_city: 'تهران',
    event_venue_name: 'تالار ارکیده',
    event_venue_location: null,
    legal_terms_accepted: legalTermsAccepted,
  }
}

function renderPage(status: CeremonyStatus, legalTermsAccepted = false) {
  mockGet.mockImplementation((url: string) => {
    if (url === '/ceremonies/detail') return Promise.resolve({ data: ceremony(status) })
    if (url === '/ceremonies/wizard/draft') {
      return Promise.resolve({ data: draft(legalTermsAccepted) })
    }
    if (url === '/gifts') return Promise.resolve({ data: GIFTS })
    if (url === '/settlements/balance') return Promise.resolve({ data: BALANCE })
    if (url === '/ceremonies/stats') {
      return Promise.resolve({ data: { total_amount_rial: 5_000_000, gift_count: 1 } })
    }
    // agreement-accepted / rendered-message — irrelevant here, and the
    // components that request them self-hide on failure.
    return Promise.reject(new Error(`unexpected GET ${url}`))
  })
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: 0 } } })}>
      <MemoryRouter initialEntries={['/ceremonies/10']}>
        <CeremonyDetailPage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

/** Which endpoints the page actually asked for, once it settled. */
function requestedUrls(): string[] {
  return mockGet.mock.calls.map((c) => c[0] as string)
}

// ─── tests ────────────────────────────────────────────────────────────────────

describe('CeremonyDetailPage — the host keeps their ceremony after it closes', () => {
  beforeEach(() => {
    mockGet.mockReset()
  })

  it.each<CeremonyStatus>(['published', 'closed', 'archived'])(
    'shows gifts and totals when status is %s',
    async (status) => {
      renderPage(status)

      // Totals card — the headline number a host comes back for. The count
      // starts at zero and fills in when /ceremonies/stats resolves, so wait
      // for the real figure rather than the placeholder.
      expect(await screen.findByText('ceremony.stats_total_label')).toBeInTheDocument()
      expect(
        await screen.findByText(
          `ceremony.gift_count::${JSON.stringify({ giftCount: formatNumber(1) })}`,
        ),
      ).toBeInTheDocument()

      // Gift ledger — the "view all" action now lives inside the table's own
      // card as a footer, not a separate box or heading above it.
      expect(await screen.findByText(/gift\.view_all/)).toBeInTheDocument()

      expect(requestedUrls()).toEqual(
        expect.arrayContaining(['/gifts', '/ceremonies/stats']),
      )
    },
  )

  it('stops offering the QR/share action once the gift window has closed', async () => {
    renderPage('closed')

    // The code stays — it is how the host and support refer to the ceremony —
    // but handing a guest a code that can no longer take a gift does not.
    expect(await screen.findByText('AB12CD')).toBeInTheDocument()
    expect(screen.getByText('ceremony.code_after_close_hint')).toBeInTheDocument()
    expect(screen.queryByLabelText('ceremony.qr_open')).not.toBeInTheDocument()
  })

  it('keeps the ledger hidden while the setup fee is still unpaid', async () => {
    renderPage('pending_payment', true)

    expect(await screen.findByText('ceremony.wizard.pending_payment_banner')).toBeInTheDocument()
    expect(screen.queryByText('ceremony.stats_total_label')).not.toBeInTheDocument()
    expect(requestedUrls()).not.toEqual(expect.arrayContaining(['/gifts']))
  })

  it('offers to retry the payment when the agreement was already accepted', async () => {
    renderPage('pending_payment', true)

    // Only the payment failed — the signed contract is still good, so the host
    // goes straight back to the gateway rather than re-reading the agreement.
    expect(await screen.findByText('ceremony.wizard.complete_payment')).toBeInTheDocument()
    expect(screen.queryByText('ceremony.wizard.resume_registration')).not.toBeInTheDocument()
  })

  it('offers to resume the wizard when the host never reached the agreement', async () => {
    renderPage('pending_payment', false)

    // This is the case that used to answer «this ceremony's status is not
    // eligible for payment»: there is nothing to retry, so the only honest
    // action is to finish the step the host abandoned.
    expect(
      await screen.findByText('ceremony.wizard.pending_incomplete_banner'),
    ).toBeInTheDocument()
    expect(screen.getByText('ceremony.wizard.resume_registration')).toBeInTheDocument()
    expect(screen.queryByText('ceremony.wizard.complete_payment')).not.toBeInTheDocument()
  })

  it('always offers a way out of an unfinished registration', async () => {
    // Without this the draft holds the beneficiary's national ID against the
    // duplicate cap and the host cannot register that person again.
    renderPage('pending_payment', false)

    expect(await screen.findByText('ceremony.wizard.cancel_registration')).toBeInTheDocument()
  })
})
