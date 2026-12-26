import { render, screen } from '@testing-library/react'
import { describe, it, expect, vi } from 'vitest'

vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (key: string) => key,
  }),
  // AgreementViewer now mounts AgreementPdfDocument, which pulls in
  // @shared/utils/format → @shared/i18n, calling i18n.use(initReactI18next)
  // at module load time — same fix as GiftReceiptPage.test.tsx.
  initReactI18next: { type: '3rdParty', init: () => undefined },
}))

import AgreementViewer from './AgreementViewer'

// ─── tests ────────────────────────────────────────────────────────────────────

describe('AgreementViewer — download gating', () => {
  it('offers only PDF — Word is admin-only, downloaded from the Agreements page instead', () => {
    render(<AgreementViewer contentHtml="<p>متن قرارداد</p>" />)

    expect(
      screen.getByRole('button', { name: /ceremony\.agreement\.download_pdf$/ }),
    ).not.toBeDisabled()
    expect(
      screen.queryByRole('button', { name: /ceremony\.agreement\.download$/ }),
    ).not.toBeInTheDocument()
    expect(
      screen.queryByText('ceremony.agreement.download_gated_hint'),
    ).not.toBeInTheDocument()
  })

  it('disables the PDF download and shows the hint until the caller confirms acceptance', () => {
    render(<AgreementViewer contentHtml="<p>متن قرارداد</p>" downloadEnabled={false} />)

    expect(
      screen.getByRole('button', { name: /ceremony\.agreement\.download_pdf$/ }),
    ).toBeDisabled()
    expect(screen.getByText('ceremony.agreement.download_gated_hint')).toBeInTheDocument()
  })

  it('re-enables the PDF download once the caller flips downloadEnabled to true', () => {
    const { rerender } = render(
      <AgreementViewer contentHtml="<p>متن قرارداد</p>" downloadEnabled={false} />,
    )
    expect(
      screen.getByRole('button', { name: /ceremony\.agreement\.download_pdf$/ }),
    ).toBeDisabled()

    rerender(<AgreementViewer contentHtml="<p>متن قرارداد</p>" downloadEnabled />)

    expect(
      screen.getByRole('button', { name: /ceremony\.agreement\.download_pdf$/ }),
    ).not.toBeDisabled()
  })

  it('hides the whole download section when showDownloads is false (Step 3)', () => {
    // Step 3 has no short_code/QR yet to put in a download, so it hides the
    // section entirely rather than showing downloadEnabled's own gated hint,
    // which would misleadingly imply a download becomes available here.
    render(
      <AgreementViewer contentHtml="<p>متن قرارداد</p>" showDownloads={false} />,
    )

    expect(
      screen.queryByRole('button', { name: /ceremony\.agreement\.download_pdf$/ }),
    ).not.toBeInTheDocument()
    expect(
      screen.queryByText('ceremony.agreement.download_gated_hint'),
    ).not.toBeInTheDocument()
  })
})
