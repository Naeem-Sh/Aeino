import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { describe, it, expect, vi, beforeEach } from 'vitest'

vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      opts ? `${key}::${JSON.stringify(opts)}` : key,
  }),
  initReactI18next: { type: '3rdParty', init: () => undefined },
}))

vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual<typeof import('react-router-dom')>('react-router-dom')
  return { ...actual, useNavigate: () => vi.fn() }
})

const USER = { id: 7, full_name: 'رضا محمدی', phone: '+989121110001' }
vi.mock('@providers/AuthProvider', () => ({
  useAuthContext: () => ({ user: USER, setUser: vi.fn(), loading: false }),
}))

vi.mock('@api', () => ({ publicApi: { post: vi.fn() } }))

const mockGet = vi.fn()
vi.mock('@api/client', () => ({
  dashboardApi: { get: (...args: unknown[]) => mockGet(...args) },
}))

import AccountMenu from './AccountMenu'

function renderMenu() {
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: 0 } } })}>
      <MemoryRouter>
        <AccountMenu />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('AccountMenu — the unread badge', () => {
  beforeEach(() => {
    mockGet.mockReset()
  })

  it('leaves the avatar clean when nothing is waiting', async () => {
    mockGet.mockResolvedValue({ data: { unread: 0 } })
    renderMenu()
    const trigger = await screen.findByLabelText('account_menu.open_label')
    expect(trigger).toBeInTheDocument()
    expect(screen.queryByText('۳')).not.toBeInTheDocument()
  })

  it('puts the count on the avatar and in the trigger label', async () => {
    // The badge itself is aria-hidden, so the count has to reach a screen
    // reader through the trigger's own label — otherwise the only signal that
    // something arrived is a coloured dot.
    mockGet.mockResolvedValue({ data: { unread: 3 } })
    renderMenu()
    await screen.findByLabelText(
      `account_menu.open_label_unread::${JSON.stringify({ unreadCount: '۳' })}`,
    )
    expect(screen.getByText('۳')).toBeInTheDocument()
  })

  it('caps the badge rather than letting it outgrow the avatar', async () => {
    mockGet.mockResolvedValue({ data: { unread: 47 } })
    renderMenu()
    expect(await screen.findByText('۹+')).toBeInTheDocument()
  })

  it('lists the inbox directly above the wallet', async () => {
    // Order is the whole point of where this entry went: the inbox and the
    // wallet are the two rows that can be *waiting* for the user, and the one
    // that fills up without them doing anything goes first.
    mockGet.mockResolvedValue({ data: { unread: 2 } })
    renderMenu()
    await userEvent.click(await screen.findByLabelText(/account_menu\.open_label/))

    const labels = screen
      .getAllByRole('button')
      .map((b) => b.textContent ?? '')
      .filter((text) => text.startsWith('account_menu.'))
    const inbox = labels.findIndex((l) => l.startsWith('account_menu.inbox'))
    const wallet = labels.findIndex((l) => l.startsWith('account_menu.wallet'))
    expect(inbox).toBeGreaterThanOrEqual(0)
    expect(wallet).toBe(inbox + 1)
  })
})
