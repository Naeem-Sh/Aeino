import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useMutation, useQuery } from '@tanstack/react-query'
import { toast } from 'sonner'
import { FileText, Loader2, Users } from 'lucide-react'

import { publicApi } from '@api/client'
import { mapBackendError } from '@api/errors'
import type { LegalTermsOut, SetupPaymentStep3In, SetupPaymentStep3Out } from '@shared/types/ceremony'
import AgreementViewer from '@shared/ui/AgreementViewer'
import StepUpOtpModal from '@shared/ui/StepUpOtpModal'
import ContractParametersReview from '@dashboard/components/ContractParametersReview'

import type {
  WizardBeneficiary,
  WizardStep3,
} from '../../hooks/useCeremonyWizard'
import { useCeremonyTypeConfig } from '../../hooks/useCeremonyTypeConfig'
import Money from '@shared/ui/Money'

interface Props {
  ceremonyId: number
  setupFeeAmount: number
  ceremonyTypeCode: string | null
  beneficiaryPrimary: WizardBeneficiary
  beneficiarySecondary: WizardBeneficiary
  value: WizardStep3
  onChange: (patch: Partial<WizardStep3>) => void
  onRedirect: (paymentUrl: string) => void
  /** Return to the ceremony-info step so the host can correct a contract value. */
  onEditCeremonyInfo: () => void
}

export default function Step3SetupPayment({
  ceremonyId,
  setupFeeAmount,
  ceremonyTypeCode,
  beneficiaryPrimary,
  beneficiarySecondary,
  value,
  onChange,
  onRedirect,
  onEditCeremonyInfo,
}: Props) {
  const { t } = useTranslation()
  // Acceptance is gated on reading: the checkbox stays disabled until the host
  // scrolls the agreement to its end (AgreementViewer reports back here). Seed
  // from the persisted wizard state so a remount after a prior accept doesn't
  // re-trap the host behind the gate.
  const [legalReadComplete, setLegalReadComplete] = useState(value.legalTermsAccepted)
  // A fresh step-up OTP is required immediately before signing the contract —
  // the real submit only fires once StepUpOtpModal confirms it (same gate the
  // identity and bank-card writes use).
  const [stepUpOpen, setStepUpOpen] = useState(false)

  // Persona review — label each entered beneficiary with its configured role
  // name (ADR 0025). Cached from Step 2's fetch, so this is a no-op network-wise.
  const configQuery = useCeremonyTypeConfig(ceremonyTypeCode)
  const roles = [...(configQuery.data?.roles ?? [])].sort(
    (a, b) => a.sort_order - b.sort_order,
  )
  const personas = roles
    .slice(0, 2)
    .map((role, i) => ({
      label: role.label_fa,
      name: (i === 0 ? beneficiaryPrimary : beneficiarySecondary).name.trim(),
    }))
    .filter((p) => p.name.length > 0)

  // Keyed by ceremony: the body comes back with this ceremony's own date,
  // venue and parties substituted, so two ceremonies must never share a cache
  // entry. `staleTime: 0` because step 2 can be edited and returned from, and
  // a contract showing the value the host just corrected away is worse than a
  // refetch.
  const legalQuery = useQuery<LegalTermsOut>({
    queryKey: ['ceremony', 'legal_terms', ceremonyId],
    queryFn: () =>
      publicApi
        .get<LegalTermsOut>('/ceremonies/legal_terms', { params: { ceremony_id: ceremonyId } })
        .then((r) => r.data),
    staleTime: 0,
    refetchOnMount: 'always',
  })

  const parameters = legalQuery.data?.parameters ?? []
  // The backend refuses these at step 3 anyway; blocking here turns a rejected
  // payment attempt into an obvious "fix this first".
  const problems = legalQuery.data?.problems ?? []
  const hasProblems = problems.length > 0

  const mutation = useMutation({
    mutationFn: (body: SetupPaymentStep3In) =>
      publicApi
        .post<SetupPaymentStep3Out>(`/ceremonies/wizard/step3?id=${ceremonyId}`, body)
        .then((r) => r.data),
    onSuccess: (data) => {
      onRedirect(data.payment_url)
    },
    onError: (err) => {
      toast.error(mapBackendError(err, t))
    },
  })

  // Legal acceptance is a required boolean — button is disabled until checked.
  // No validation logic in handler; the disabled state IS the guard. The
  // sensitive submit is gated behind a fresh step-up OTP: the button opens the
  // modal, and the real payment call only fires once the OTP is verified.
  function handleSubmit() {
    setStepUpOpen(true)
  }

  function doSubmit() {
    mutation.mutate({ legal_terms_accepted: value.legalTermsAccepted })
  }

  return (
    <div className="space-y-5">
      <div className="text-center mb-2">
        <h2 className="text-lg font-bold text-gray-900">{t('ceremony.wizard.step3.title')}</h2>
        <p className="text-sm text-gray-400 mt-1">{t('ceremony.wizard.step3.desc')}</p>
      </div>

      {/* persona review — names entered in Step 2, labelled by their role */}
      {personas.length > 0 && (
        <div className="bg-white border border-gray-100 rounded-2xl p-4 space-y-3">
          <div className="flex items-center gap-2 text-sm font-bold text-gray-800">
            <Users size={16} className="text-slate-500" />
            <span>{t('ceremony.wizard.step3.section_personas')}</span>
          </div>
          <dl className="space-y-2">
            {personas.map((p) => (
              <div
                key={p.label}
                className="flex items-center justify-between gap-3 text-sm"
              >
                <dt className="text-gray-500 flex-shrink-0">{p.label}</dt>
                <dd className="font-semibold text-gray-800 text-left truncate">
                  {p.name}
                </dd>
              </div>
            ))}
          </dl>
        </div>
      )}

      {/* contract parameters — the values the agreement below will carry */}
      <ContractParametersReview
        parameters={parameters}
        problems={problems}
        onEdit={onEditCeremonyInfo}
      />

      {/* legal terms */}
      <div className="bg-white border border-gray-100 rounded-2xl p-4 space-y-3">
        <div className="flex items-center gap-2 text-sm font-bold text-gray-800">
          <FileText size={16} className="text-primary" />
          <span>
            {legalQuery.data
              ? t('ceremony.wizard.step3.legal_accordion_label', {
                  version: legalQuery.data.version,
                })
              : t('ceremony.wizard.step3.section_legal')}
          </span>
        </div>

        {legalQuery.isLoading || !legalQuery.data ? (
          <p className="text-xs text-gray-400">
            {t('ceremony.wizard.step3.legal_loading')}
          </p>
        ) : (
          <AgreementViewer
            contentHtml={legalQuery.data.content_html}
            title={legalQuery.data.title}
            filename={`agreement-${legalQuery.data.version}`}
            requireScrollToEnd
            onReachedEnd={() => setLegalReadComplete(true)}
            // No download here at all: the ceremony has no short_code/QR yet
            // at this step (both are generated at publish, which happens
            // after this step), so a download taken here could never carry
            // them. The real download — with code + QR attached — lives on
            // the ceremony detail page once the ceremony is published.
            showDownloads={false}
          />
        )}

        {legalQuery.data && (
          <p className="text-xs text-gray-400 -mt-1">
            {t('ceremony.agreement.download_deferred_hint')}
          </p>
        )}

        <label
          className={`flex items-start gap-2.5 ${
            legalReadComplete && !hasProblems
              ? 'cursor-pointer'
              : 'cursor-not-allowed opacity-60'
          }`}
        >
          <input
            type="checkbox"
            disabled={!legalReadComplete || hasProblems}
            checked={value.legalTermsAccepted}
            onChange={(e) => {
              onChange({ legalTermsAccepted: e.target.checked })
            }}
            className="mt-1 w-4 h-4 accent-[var(--brand-primary)] disabled:cursor-not-allowed"
          />
          <span className="text-sm text-gray-700 leading-relaxed">
            {t('ceremony.wizard.step3.legal_accept_label')}
          </span>
        </label>
      </div>

      {/* setup fee */}
      <div className="bg-gradient-to-br from-primary to-accent rounded-2xl p-5 text-white">
        <p className="text-xs opacity-80 mb-1">{t('ceremony.wizard.step3.section_fee')}</p>
        <div className="flex items-baseline gap-2">
          <span className="text-2xl font-black tabular-nums" dir="ltr">
            <Money rials={setupFeeAmount} />
          </span>
          <span className="text-sm opacity-80">{t('ceremony.wizard.step3.fee_unit')}</span>
        </div>
        <p className="text-xs opacity-70 mt-2 leading-relaxed">
          {t('ceremony.wizard.step3.fee_amount_hint')}
        </p>
      </div>

      <button
        onClick={handleSubmit}
        disabled={!value.legalTermsAccepted || hasProblems || mutation.isPending}
        className="w-full flex items-center justify-center gap-2 bg-primary text-primary-fg font-bold text-sm rounded-2xl py-4 disabled:opacity-60 active:scale-[0.98] transition-transform"
      >
        {mutation.isPending ? (
          <>
            <Loader2 size={18} className="animate-spin" />
            <span>{t('ceremony.wizard.step3.redirecting')}</span>
          </>
        ) : (
          t('ceremony.wizard.step3.submit')
        )}
      </button>

      <StepUpOtpModal
        open={stepUpOpen}
        onClose={() => setStepUpOpen(false)}
        onVerified={() => {
          setStepUpOpen(false)
          doSubmit()
        }}
      />
    </div>
  )
}
