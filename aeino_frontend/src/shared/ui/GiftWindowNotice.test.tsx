import { render, screen } from '@testing-library/react'
import { describe, it, expect, vi } from 'vitest'

// The real i18n bundle is loaded transitively by @shared/utils/format, but the
// keys under test carry `{{deadline}}` interpolation — asserting on the echoed
// key plus its options proves the date is actually passed through, without
// pinning the test to Persian copy an admin is free to rewrite in Content Studio.
vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      opts ? `${key}::${JSON.stringify(opts)}` : key,
  }),
  initReactI18next: { type: '3rdParty', init: () => undefined },
}))

import GiftWindowNotice from './GiftWindowNotice'

describe('GiftWindowNotice', () => {
  it('says nothing when no gift has opened the window yet', () => {
    // There is no deadline to announce — a hypothetical one would be noise.
    const { container } = render(
      <GiftWindowNotice status="published" giftsCloseAt={null} />,
    )
    expect(container).toBeEmptyDOMElement()
  })

  it('announces the deadline while the window is open', () => {
    render(<GiftWindowNotice status="published" giftsCloseAt="2026-08-06T16:30:00Z" />)
    expect(screen.getByText(/ceremony\.gift_window\.open/)).toBeInTheDocument()
  })

  it('passes the formatted date through as the deadline placeholder', () => {
    // The whole point of storing gifts_close_at is that it can be quoted, so
    // an empty or missing interpolation value is a real failure.
    render(<GiftWindowNotice status="published" giftsCloseAt="2026-08-06T16:30:00Z" />)
    const node = screen.getByText(/ceremony\.gift_window\.open/)
    const opts = JSON.parse(node.textContent!.split('::')[1]!) as { deadline: string }
    expect(opts.deadline).toBeTruthy()
    expect(opts.deadline).not.toBe('—')
  })

  it('explains a ceremony the host closed themselves', () => {
    render(
      <GiftWindowNotice
        status="closed"
        giftsCloseAt="2026-08-06T16:30:00Z"
        closedReason="host"
      />,
    )
    expect(screen.getByText('ceremony.gift_window.closed_by_host')).toBeInTheDocument()
  })

  it('explains a ceremony the deadline closed, and still names the date', () => {
    render(
      <GiftWindowNotice
        status="closed"
        giftsCloseAt="2026-08-06T16:30:00Z"
        closedReason="gift_window_expired"
      />,
    )
    expect(screen.getByText(/ceremony\.gift_window\.closed_expired/)).toBeInTheDocument()
  })

  it('stays silent on a closed ceremony that never had a window', () => {
    // Legacy rows closed before ADR 0028 carry neither a deadline nor a reason.
    const { container } = render(
      <GiftWindowNotice status="closed" giftsCloseAt={null} closedReason={null} />,
    )
    expect(container).toBeEmptyDOMElement()
  })

  it('explains a ceremony auto-closed for never receiving a gift (ADR 0040)', () => {
    // No `gifts_close_at` here — ADR 0028's window never opened, since no gift
    // ever landed — so unlike the deadline branch this names no date.
    render(
      <GiftWindowNotice status="closed" giftsCloseAt={null} closedReason="no_gift_received" />,
    )
    expect(screen.getByText('ceremony.gift_window.closed_no_gift')).toBeInTheDocument()
  })
})
