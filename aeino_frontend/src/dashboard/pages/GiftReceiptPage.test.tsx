import { render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { describe, it, expect, vi, beforeEach } from 'vitest'

import type { GiftReceiptData } from '@shared/types/receipt'

// ─── module mocks ─────────────────────────────────────────────────────────────

vi.mock('react-i18next', () => ({
  useTranslation: () => ({ t: (key: string) => key }),
  // GiftReceiptPage pulls in @shared/utils/format → @shared/i18n, which calls
  // i18n.use(initReactI18next).init(...) at module load time.
  initReactI18next: { type: '3rdParty', init: () => undefined },
}))

const mockNavigate = vi.fn()
vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual<typeof import('react-router-dom')>('react-router-dom')
  return { ...actual, useNavigate: () => mockNavigate }
})

const mockGet = vi.fn()
// GiftReceiptPage pulls in `useLandingContent` for the brand tagline/description
// printed under the logo, which reads from `publicApi` — resolved with empty
// data by default so the hook falls back to `LANDING_CONTENT_FALLBACK`.
const mockPublicGet = vi.fn().mockResolvedValue({ data: {} })
vi.mock('@api/client', () => ({
  dashboardApi: { get: (...args: unknown[]) => mockGet(...args) },
  publicApi: { get: (...args: unknown[]) => mockPublicGet(...args) },
}))

// ─── fixtures ─────────────────────────────────────────────────────────────────

const RECEIPT: GiftReceiptData = {
  gift_id: 42,
  ceremony_title: 'مراسم عروسی آزمون',
  ceremony_type_code: 'wedding',
  event_date: '2026-06-01',
  host_name: 'علی احمدی',
  payer_name: 'رضا محمدی',
  honoree_name: 'مریم صادقی',
  is_proxy_gift: false,
  amount: 1_000_000,
  total_paid: 1_000_000,
  paid_at: '2026-05-30T10:30:00Z',
}

// ─── helpers ──────────────────────────────────────────────────────────────────

function makeQueryClient() {
  return new QueryClient({
    defaultOptions: { queries: { retry: 0 } },
  })
}

function renderReceipt(search: string) {
  return render(
    <QueryClientProvider client={makeQueryClient()}>
      <MemoryRouter initialEntries={[`/gifts/receipt${search}`]}>
        <GiftReceiptPage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

import GiftReceiptPage from './GiftReceiptPage'

// ─── tests ────────────────────────────────────────────────────────────────────

describe('GiftReceiptPage', () => {
  beforeEach(() => {
    mockNavigate.mockReset()
    mockGet.mockReset()
  })

  it('shows loading state while fetching', async () => {
    // Never resolves → stays loading
    mockGet.mockReturnValue(new Promise(() => undefined))
    renderReceipt('?gift_id=42')
    expect(screen.getByText('receipt.loading')).toBeInTheDocument()
  })

  it('renders receipt fields after successful fetch', async () => {
    mockGet.mockResolvedValue({ data: RECEIPT })
    renderReceipt('?gift_id=42')

    await waitFor(() => expect(screen.getByText('مراسم عروسی آزمون')).toBeInTheDocument())
    expect(screen.getByText('علی احمدی')).toBeInTheDocument()
    expect(screen.getByText('رضا محمدی')).toBeInTheDocument()
    expect(screen.getByText('مریم صادقی')).toBeInTheDocument()
    expect(screen.getByText('receipt.title')).toBeInTheDocument()
    expect(screen.getByText('#42')).toBeInTheDocument()
  })

  it('shows the download button in the action bar', async () => {
    mockGet.mockResolvedValue({ data: RECEIPT })
    renderReceipt('?gift_id=42')

    await waitFor(() => screen.getByText('receipt.download_btn'))
    expect(screen.getByText('receipt.download_btn')).toBeInTheDocument()
  })

  it('shows error state when gift_id is missing from URL', () => {
    renderReceipt('')
    expect(screen.getByText('receipt.not_found')).toBeInTheDocument()
  })

  it('shows error state when the API returns an error', async () => {
    mockGet.mockRejectedValue(new Error('404'))
    renderReceipt('?gift_id=999')

    await waitFor(() => expect(screen.getByText('receipt.not_found')).toBeInTheDocument())
  })
})
