import { render, screen, fireEvent } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { describe, it, expect, vi, beforeEach } from 'vitest'

// ─── module mocks ─────────────────────────────────────────────────────────────

vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      opts ? `${key}::${JSON.stringify(opts)}` : key,
  }),
  // The page pulls in @shared/utils/format → @shared/i18n, which calls
  // i18n.use(initReactI18next).init(...) at module load time.
  initReactI18next: { type: '3rdParty', init: () => undefined },
}))

vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual<typeof import('react-router-dom')>('react-router-dom')
  return { ...actual, useNavigate: () => vi.fn() }
})

vi.mock('@providers/AuthProvider', () => ({
  useAuthContext: () => ({ user: { id: 7, full_name: 'رضا محمدی' }, loading: false }),
}))

// The account menu is chrome here and drags in its own auth/navigation wiring.
vi.mock('@shared/components/AccountMenu', () => ({ default: () => <div /> }))

const mockGet = vi.fn()
vi.mock('@api/client', () => ({
  publicApi: { get: (...args: unknown[]) => mockGet(...args) },
}))

import MyGiftsPage from './MyGiftsPage'

// ─── fixtures ─────────────────────────────────────────────────────────────────

/** One gift the payer made for themselves, one made for someone else. */
const GIFTS = {
  items: [
    {
      is_redacted: false,
      id: 1,
      ceremony_id: 10,
      ceremony_title: 'شادروان حسن رضایی',
      ceremony_host_name: 'مریم رضایی',
      amount: 5_000_000,
      commission_amount: 5_000,
      total_paid: 5_005_000,
      honoree_name: 'رضا محمدی',
      is_proxy_gift: false,
      status: 'paid',
      paid_at: '2026-05-30T10:30:00Z',
      refunded_at: null,
      created_at: '2026-05-30T10:30:00Z',
    },
    {
      is_redacted: false,
      id: 2,
      ceremony_id: 10,
      ceremony_title: 'شادروان حسن رضایی',
      ceremony_host_name: 'مریم رضایی',
      amount: 3_000_000,
      commission_amount: 5_000,
      total_paid: 3_005_000,
      honoree_name: 'سارا نوری',
      is_proxy_gift: true,
      status: 'paid',
      paid_at: '2026-05-30T10:30:00Z',
      refunded_at: null,
      created_at: '2026-05-30T10:30:00Z',
    },
  ],
  total: 2,
  page: 1,
  page_size: 20,
}

function renderPage() {
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: 0 } } })}>
      <MemoryRouter initialEntries={['/gifts/my']}>
        <MyGiftsPage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

// ─── tests ────────────────────────────────────────────────────────────────────

describe('MyGiftsPage — «مراسم» column', () => {
  beforeEach(() => {
    mockGet.mockReset()
    mockGet.mockImplementation((url: string) => {
      if (url === '/gifts/my') return Promise.resolve({ data: GIFTS })
      if (url === '/profile/gift-history/status') {
        return Promise.resolve({ data: { state: 'show_all', pre_registration_count: 0 } })
      }
      return Promise.reject(new Error(`unexpected GET ${url}`))
    })
  })

  it('leads the مستقیم row with the ceremony title over the host name — no payer name', async () => {
    // Every gift on this tab is the payer's own, so repeating their own name
    // is redundant — the merged row now shows the host instead, prefixed
    // «به میزبانی».
    renderPage()
    fireEvent.click(
      await screen.findByRole('button', { name: /myGifts\.filter_direct/ }),
    )
    // The single direct gift renders as a one-gift row: title as its receipt
    // link, host name beneath.
    const title = await screen.findByText('شادروان حسن رضایی')
    expect(title.closest('a')).toHaveAttribute('href', '/gifts/receipt?gift_id=1')
    expect(
      screen.getByText(`myGifts.hosted_by::${JSON.stringify({ host: 'مریم رضایی' })}`),
    ).toBeInTheDocument()
    expect(screen.queryByText('رضا محمدی')).not.toBeInTheDocument()
  })

  it('groups the همه tab by ceremony too, folding a direct and a proxy gift under one header', async () => {
    renderPage()
    // Both gifts share ceremony_id 10, so the همه tab now folds them under a
    // single collapsible header — same shape as the پرداخت بجای دیگران tab —
    // count and summed total on the header, collapsed by default.
    const header = await screen.findByRole('button', {
      name: `myGifts.group_toggle_aria::${JSON.stringify({ title: 'شادروان حسن رضایی' })}`,
    })
    expect(header).toHaveAttribute('aria-expanded', 'false')
    expect(
      screen.getByText(`myGifts.group_gift_count::${JSON.stringify({ giftCount: '۲' })}`),
    ).toBeInTheDocument()
    // The group header itself (always rendered, expanded or not) carries the
    // host name — same «به میزبانی» line the مستقیم tab shows.
    expect(
      screen.getByText(`myGifts.hosted_by::${JSON.stringify({ host: 'مریم رضایی' })}`),
    ).toBeInTheDocument()
    expect(screen.queryByText('رضا محمدی')).not.toBeInTheDocument()
    expect(screen.queryByText('سارا نوری')).not.toBeInTheDocument()

    // Expand — the direct gift (id 1) leads with the payer's own name (the
    // recorded honouree IS the payer on a direct gift); the proxy gift (id 2)
    // leads with the honouree it was paid for, never the payer's own name.
    fireEvent.click(header)
    const directTitle = screen.getByText('رضا محمدی')
    expect(directTitle.closest('a')).toHaveAttribute(
      'href',
      '/gifts/receipt?gift_id=1',
    )
    const proxyTitle = screen.getByText('سارا نوری')
    expect(proxyTitle.closest('a')).toHaveAttribute(
      'href',
      '/gifts/receipt?gift_id=2',
    )
  })

  it('the مستقیم / پرداخت بجای دیگران toggle narrows the list to the matching rows only', async () => {
    renderPage()
    // Wait for the همه tab's ceremony group header to render before switching
    // tabs.
    await screen.findByRole('button', {
      name: `myGifts.group_toggle_aria::${JSON.stringify({ title: 'شادروان حسن رضایی' })}`,
    })

    fireEvent.click(
      screen.getByRole('button', { name: /myGifts\.filter_proxy/ }),
    )
    // Proxy gifts group by ceremony: the ceremony becomes a collapsible group
    // header (collapsed by default, so the honouree row is folded away).
    // Only the proxy gift (id 2, for سارا نوری) should remain.
    expect(screen.getByText('شادروان حسن رضایی')).toBeInTheDocument()
    expect(screen.queryByText('سارا نوری')).not.toBeInTheDocument()

    fireEvent.click(
      screen.getByRole('button', { name: /myGifts\.filter_direct/ }),
    )
    // Only the direct gift (id 1, the payer's own) should remain: title over
    // the host name, no payer name.
    expect(screen.queryByText('سارا نوری')).not.toBeInTheDocument()
    expect(screen.queryByText('رضا محمدی')).not.toBeInTheDocument()
    expect(
      screen.getByText(`myGifts.hosted_by::${JSON.stringify({ host: 'مریم رضایی' })}`),
    ).toBeInTheDocument()
  })

  it('collapses and expands a ceremony group in the پرداخت بجای دیگران tab', async () => {
    renderPage()
    fireEvent.click(
      await screen.findByRole('button', { name: /myGifts\.filter_proxy/ }),
    )

    const header = screen.getByRole('button', {
      name: `myGifts.group_toggle_aria::${JSON.stringify({ title: 'شادروان حسن رضایی' })}`,
    })

    // Collapsed by default — the header shows (host name included, same as
    // the مستقیم tab's row), the honouree row is folded away.
    expect(screen.getByText('شادروان حسن رضایی')).toBeInTheDocument()
    expect(
      screen.getByText(`myGifts.hosted_by::${JSON.stringify({ host: 'مریم رضایی' })}`),
    ).toBeInTheDocument()
    expect(screen.queryByText('سارا نوری')).not.toBeInTheDocument()
    expect(header).toHaveAttribute('aria-expanded', 'false')

    // Expand — the member row appears.
    fireEvent.click(header)
    expect(screen.getByText('سارا نوری')).toBeInTheDocument()
    expect(header).toHaveAttribute('aria-expanded', 'true')

    // Collapse again — the member row folds back away.
    fireEvent.click(header)
    expect(screen.queryByText('سارا نوری')).not.toBeInTheDocument()
    expect(header).toHaveAttribute('aria-expanded', 'false')
  })

  it('merges a ceremony’s direct gifts into one summed row in the مستقیم tab', async () => {
    // Two direct (self-name) gifts to the SAME ceremony — the case that used to
    // render as two near-identical rows.
    const TWO_DIRECT = {
      items: [
        {
          is_redacted: false, id: 1, ceremony_id: 10,
          ceremony_title: 'عروسی الف', ceremony_host_name: 'میزبان الف',
          amount: 5_000_000, commission_amount: 0, total_paid: 5_000_000,
          honoree_name: 'رضا محمدی', is_proxy_gift: false, status: 'paid',
          paid_at: '2026-05-30T10:00:00Z', refunded_at: null, created_at: '2026-05-30T10:00:00Z',
        },
        {
          is_redacted: false, id: 2, ceremony_id: 10,
          ceremony_title: 'عروسی الف', ceremony_host_name: 'میزبان الف',
          amount: 2_000_000, commission_amount: 0, total_paid: 2_000_000,
          honoree_name: 'رضا محمدی', is_proxy_gift: false, status: 'paid',
          paid_at: '2026-05-31T10:00:00Z', refunded_at: null, created_at: '2026-05-31T10:00:00Z',
        },
      ],
      total: 2, page: 1, page_size: 20,
    }
    mockGet.mockImplementation((url: string) => {
      if (url === '/gifts/my') return Promise.resolve({ data: TWO_DIRECT })
      if (url === '/profile/gift-history/status') {
        return Promise.resolve({ data: { state: 'show_all', pre_registration_count: 0 } })
      }
      return Promise.reject(new Error(`unexpected GET ${url}`))
    })

    renderPage()
    // Default «همه» tab: both direct gifts share a ceremony, so they fold
    // under one collapsed group header too — count ۲, title appears once.
    await screen.findByRole('button', {
      name: `myGifts.group_toggle_aria::${JSON.stringify({ title: 'عروسی الف' })}`,
    })
    expect(screen.getAllByText('عروسی الف')).toHaveLength(1)
    expect(
      screen.getByText(`myGifts.group_gift_count::${JSON.stringify({ giftCount: '۲' })}`),
    ).toBeInTheDocument()

    fireEvent.click(
      screen.getByRole('button', { name: /myGifts\.filter_direct/ }),
    )
    // «مستقیم» folds them into one summed row (title appears once), with one
    // receipt link per payment stacked beneath it.
    expect(screen.getAllByText('عروسی الف')).toHaveLength(1)
    const receiptLinks = screen.getAllByText('myGifts.view_receipt')
    expect(receiptLinks).toHaveLength(2)
    expect(receiptLinks[0]?.closest('a')).toHaveAttribute('href', '/gifts/receipt?gift_id=1')
    expect(receiptLinks[1]?.closest('a')).toHaveAttribute('href', '/gifts/receipt?gift_id=2')
  })

  it('groups the همه tab into one header per ceremony, each expanding independently', async () => {
    // Two different ceremonies, one direct gift each — the همه tab should show
    // two separate collapsed group headers, not a single flat list.
    const TWO_CEREMONIES = {
      items: [
        {
          is_redacted: false, id: 1, ceremony_id: 10,
          ceremony_title: 'عروسی الف', ceremony_host_name: 'میزبان الف',
          amount: 5_000_000, commission_amount: 0, total_paid: 5_000_000,
          honoree_name: 'رضا محمدی', is_proxy_gift: false, status: 'paid',
          paid_at: '2026-05-30T10:00:00Z', refunded_at: null, created_at: '2026-05-30T10:00:00Z',
        },
        {
          is_redacted: false, id: 2, ceremony_id: 20,
          ceremony_title: 'عروسی ب', ceremony_host_name: 'میزبان ب',
          amount: 2_000_000, commission_amount: 0, total_paid: 2_000_000,
          honoree_name: 'رضا محمدی', is_proxy_gift: false, status: 'paid',
          paid_at: '2026-05-31T10:00:00Z', refunded_at: null, created_at: '2026-05-31T10:00:00Z',
        },
      ],
      total: 2, page: 1, page_size: 20,
    }
    mockGet.mockImplementation((url: string) => {
      if (url === '/gifts/my') return Promise.resolve({ data: TWO_CEREMONIES })
      if (url === '/profile/gift-history/status') {
        return Promise.resolve({ data: { state: 'show_all', pre_registration_count: 0 } })
      }
      return Promise.reject(new Error(`unexpected GET ${url}`))
    })

    renderPage()
    const headerA = await screen.findByRole('button', {
      name: `myGifts.group_toggle_aria::${JSON.stringify({ title: 'عروسی الف' })}`,
    })
    const headerB = screen.getByRole('button', {
      name: `myGifts.group_toggle_aria::${JSON.stringify({ title: 'عروسی ب' })}`,
    })
    expect(headerA).toHaveAttribute('aria-expanded', 'false')
    expect(headerB).toHaveAttribute('aria-expanded', 'false')

    // Expanding one group leaves the other collapsed, and its member row's
    // payer name links to that gift's own receipt page.
    fireEvent.click(headerA)
    expect(headerA).toHaveAttribute('aria-expanded', 'true')
    expect(headerB).toHaveAttribute('aria-expanded', 'false')
    expect(screen.getByText('رضا محمدی').closest('a')).toHaveAttribute(
      'href',
      '/gifts/receipt?gift_id=1',
    )
  })

  it('renders the «پرداخت‌های پنهان» section heading when a redacted gift is present', async () => {
    const WITH_REDACTED = {
      items: [...GIFTS.items, { is_redacted: true, id: 99 }],
      total: 3,
      page: 1,
      page_size: 20,
    }
    mockGet.mockImplementation((url: string) => {
      if (url === '/gifts/my') return Promise.resolve({ data: WITH_REDACTED })
      if (url === '/profile/gift-history/status') {
        return Promise.resolve({ data: { state: 'show_all', pre_registration_count: 0 } })
      }
      return Promise.reject(new Error(`unexpected GET ${url}`))
    })

    renderPage()
    expect(await screen.findByText('myGifts.redacted_section')).toBeInTheDocument()
  })
})
