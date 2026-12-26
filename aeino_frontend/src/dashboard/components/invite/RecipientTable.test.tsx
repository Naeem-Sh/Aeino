import { render, screen } from '@testing-library/react'
import { describe, it, expect, vi } from 'vitest'

import type { Recipient } from '@shared/types/invitation'

vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      opts ? `${key}::${JSON.stringify(opts)}` : key,
  }),
  initReactI18next: { type: '3rdParty', init: () => undefined },
}))

import RecipientTable from './RecipientTable'

function guest(over: Partial<Recipient>): Recipient {
  return {
    id: 1,
    full_name: 'مهمان',
    phone: '+989121110001',
    source: 'manual',
    status: 'sent',
    in_app_delivered_at: null,
    in_app_read_at: null,
    created_at: '2026-08-10T10:00:00Z',
    ...over,
  }
}

function renderTable(recipients: Recipient[]) {
  return render(
    <RecipientTable
      recipients={recipients}
      busyId={null}
      onEdit={async () => true}
      onDelete={() => undefined}
    />,
  )
}

describe('RecipientTable — the in-app read mark', () => {
  it('says nothing for a guest who has no Aeino account', () => {
    // Most guests. A "not read" icon here would read as «دعوت‌نامه را ندید»,
    // when in truth there was never an in-app copy to open.
    renderTable([guest({ full_name: 'بدون حساب' })])
    expect(screen.queryByLabelText('invite.list.in_app_delivered')).not.toBeInTheDocument()
    expect(screen.queryByLabelText(/invite\.list\.in_app_read/)).not.toBeInTheDocument()
  })

  it('marks an invitation that reached the inbox but has not been opened', () => {
    renderTable([
      guest({ full_name: 'نخوانده', in_app_delivered_at: '2026-08-10T11:00:00Z' }),
    ])
    expect(screen.getByLabelText('invite.list.in_app_delivered')).toBeInTheDocument()
  })

  it('marks an invitation the guest opened, and dates it', () => {
    // The one genuine read receipt the feature has — `status: 'sent'` only ever
    // meant the SMS operator accepted the submission.
    renderTable([
      guest({
        full_name: 'خوانده',
        in_app_delivered_at: '2026-08-10T11:00:00Z',
        in_app_read_at: '2026-08-11T09:30:00Z',
      }),
    ])
    const mark = screen.getByLabelText(/^invite\.list\.in_app_read::/)
    expect(mark).toBeInTheDocument()
    // The date travels with the label rather than sitting in a column of its
    // own — on a 360px phone the table has no width to spare for one.
    expect(mark.getAttribute('aria-label')).toContain('date')
  })
})
