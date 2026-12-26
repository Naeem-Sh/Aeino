import { render, screen } from '@testing-library/react'
import { describe, it, expect, vi } from 'vitest'

// initReactI18next must be stubbed too: this suite pulls in `format.ts`, which
// imports the real i18n instance, which calls i18n.use(initReactI18next).
vi.mock('react-i18next', () => ({
  useTranslation: () => ({ t: (key: string) => key }),
  initReactI18next: { type: '3rdParty', init: () => undefined },
}))

vi.mock('@shared/hooks/useLandingContent', () => ({
  useLandingContent: () => ({ tagline: 'تگ‌لاین', description: 'توضیحات' }),
}))

import GiftListPdfDocument, { watermarkCentersPx } from './GiftListPdfDocument'
import type { GiftListItem } from '@shared/types/gift'

const GIFT: GiftListItem = {
  id: 1,
  ceremony_id: 1,
  honoree_name: 'میثاق خاتمی',
  amount: 5_000_000,
  commission_amount: 100_000,
  total_paid: 5_100_000,
  status: 'paid',
  paid_at: '2026-07-20T12:00:00Z',
  created_at: '2026-07-20T12:00:00Z',
}

describe('watermarkCentersPx', () => {
  it('always returns at least one center, for a card shorter than one page', () => {
    expect(watermarkCentersPx(0, 1000)).toEqual([500])
    expect(watermarkCentersPx(400, 1000)).toEqual([500])
  })

  it('adds one center per additional page the content spans', () => {
    expect(watermarkCentersPx(1000, 1000)).toEqual([500])
    expect(watermarkCentersPx(1001, 1000)).toEqual([500, 1500])
    expect(watermarkCentersPx(2500, 1000)).toEqual([500, 1500, 2500])
  })

  it('centers land in the middle of their own page, not the whole document', () => {
    const centers = watermarkCentersPx(3200, 1000)
    centers.forEach((center, i) => {
      expect(center).toBe(i * 1000 + 500)
    })
  })
})

describe('GiftListPdfDocument', () => {
  // jsdom's ResizeObserver stub (src/test/setup.ts) never fires, so the
  // component never learns a real content height — it should still fall back
  // to exactly one, page-centered watermark rather than rendering none.
  it('renders exactly one watermark when content height cannot be measured', () => {
    render(
      <GiftListPdfDocument
        ceremonyTitle="جشن ازدواج"
        hostName="محمدرضا حمیدی"
        eventDate="2026-07-20T12:00:00Z"
        gifts={[GIFT]}
        totalPaidAmountRial={5_000_000}
        totalCount={1}
      />,
    )
    expect(screen.getAllByTestId('gift-list-watermark')).toHaveLength(1)
  })
})
