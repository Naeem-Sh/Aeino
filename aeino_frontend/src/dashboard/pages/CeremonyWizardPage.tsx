import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { toast } from 'sonner'
import { AlertTriangle, ArrowRight, Loader2, UserCircle } from 'lucide-react'

import { useAuthContext } from '@providers/AuthProvider'
import { publicApi } from '@api/client'
import { mapBackendError } from '@api/errors'
import type { CeremonyDraftResumeOut } from '@shared/types/ceremony'
import { useCeremonyWizard } from '../hooks/useCeremonyWizard'
import Step2CeremonyInfo from './wizard/Step2CeremonyInfo'
import Step3SetupPayment from './wizard/Step3SetupPayment'

// Host-identity verification (former step 1) is deferred to withdrawal-time KYC
// (ADR 0024 superseding note, 2026-06-16). The wizard is now a 2-step flow:
//   visible step 1 = ceremony info (internal state.step === 2)
//   visible step 2 = setup payment (internal state.step === 3)
// Internal step numbers keep their original meaning so the persisted
// sessionStorage shape and Step2/Step3 components stay untouched. Step1HostIdentity
// remains on disk as a dormant fallback but is no longer wired into the flow.
const TOTAL_STEPS = 2
const FIRST_VISIBLE_STEP = 2 // internal step index of the first visible step

function StepIndicator({ step, total }: { step: number; total: number }) {
  return (
    <div className="flex items-center justify-center gap-2 py-4">
      {Array.from({ length: total }, (_, i) => (
        <div
          key={i}
          className={`rounded-full transition-all ${
            i + 1 === step
              ? 'w-6 h-2.5 bg-primary'
              : i + 1 < step
              ? 'w-2.5 h-2.5 bg-primary'
              : 'w-2.5 h-2.5 bg-gray-200'
          }`}
        />
      ))}
    </div>
  )
}

export default function CeremonyWizardPage() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const { user } = useAuthContext()
  const { state, setStep, patchStep2, patchStep3, reset } =
    useCeremonyWizard()
  const [discardOpen, setDiscardOpen] = useState(false)

  // ?resume=<id> — the host is coming back to a ceremony they registered but
  // never paid the setup fee for. The wizard's own draft lives in
  // sessionStorage and does not survive the tab, so the server-side draft is
  // the only thing left to rebuild the form from.
  const resumeId = Number(searchParams.get('resume')) || null

  const resumeQuery = useQuery<CeremonyDraftResumeOut>({
    queryKey: ['ceremony', 'draft', resumeId],
    queryFn: () =>
      publicApi
        .get<CeremonyDraftResumeOut>('/ceremonies/wizard/draft', {
          params: { id: resumeId },
        })
        .then((r) => r.data),
    enabled: resumeId !== null,
    staleTime: 0,
    retry: 0,
  })

  // Hydrate once. Guarded by a ref rather than a dependency list because the
  // patches below re-render this component, and a second pass would stomp any
  // edit the host has already started making.
  const resumeAppliedRef = useRef(false)
  const resumeDraft = resumeQuery.data
  const resumeError = resumeQuery.error
  useEffect(() => {
    if (!resumeDraft || resumeAppliedRef.current) return
    resumeAppliedRef.current = true
    patchStep2({
      ceremonyTypeCode: resumeDraft.ceremony_type_code,
      beneficiaryPrimary: {
        name: resumeDraft.beneficiary_primary.name,
        nationalId: resumeDraft.beneficiary_primary.national_id ?? '',
      },
      beneficiarySecondary: {
        name: resumeDraft.beneficiary_secondary?.name ?? '',
        nationalId: resumeDraft.beneficiary_secondary?.national_id ?? '',
      },
      eventDate: resumeDraft.event_date,
      eventTime: resumeDraft.event_time ?? '',
      province: resumeDraft.event_province ?? '',
      city: resumeDraft.event_city ?? '',
      venueName: resumeDraft.event_venue_name ?? '',
      venueLocation: resumeDraft.event_venue_location,
      // Re-affirmed rather than carried over: the toggle is a per-submission
      // attestation, and the draft row only records that one was made.
      deathInquiryVerifiedToggle: false,
      ceremonyId: resumeDraft.ceremony_id,
      setupFeeAmount: resumeDraft.setup_fee_amount,
    })
    // The agreement is re-read and re-accepted on resume. Step 2 clears the
    // stored acceptance server-side whenever the draft is edited, so a stale
    // `true` here would only offer to pay against a contract that no longer
    // exists.
    patchStep3({ legalTermsAccepted: false })
    setStep(3)
  }, [resumeDraft, patchStep2, patchStep3, setStep])

  // A draft that is gone, published, or someone else's cannot be resumed.
  // Send the host to the ceremony itself, where the real status is shown.
  useEffect(() => {
    if (!resumeError || resumeId === null) return
    toast.error(mapBackendError(resumeError, t))
    navigate(`/ceremonies/${resumeId}`, { replace: true })
  }, [resumeError, resumeId, navigate, t])

  // Gate: profile complete = display name set AND national-ID (Shahkar) verified
  // (ADR 0024). Both are done on the Profile page. An incomplete profile shows a
  // blur overlay — the form is visible but non-interactive, and the user is
  // directed to Profile. Identity verification is NOT a wizard step (former
  // step 1 was removed); the wizard is a clean 2-step info → payment flow.
  const isProfileComplete =
    Boolean(user?.full_name) && Boolean(user?.host_identity_verified_at)

  // Normalize any persisted state that still sits on the removed step 1 (e.g.
  // an in-flight wizard from before this change) up to the first visible step.
  useEffect(() => {
    if (state.step < FIRST_VISIBLE_STEP) {
      setStep(FIRST_VISIBLE_STEP)
    }
    // setStep is stable; only react to step changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [state.step])

  // "Is there anything to lose?" — any field the host actually filled in.
  // Named explicitly rather than iterating the object: a future field added to
  // WizardStep2 should be a deliberate decision here, not silently included.
  const d = state.step2
  const hasDraft =
    d.ceremonyTypeCode !== null ||
    d.beneficiaryPrimary.name.trim().length > 0 ||
    d.beneficiarySecondary.name.trim().length > 0 ||
    d.eventDate.trim().length > 0 ||
    d.eventTime.trim().length > 0 ||
    d.province.trim().length > 0 ||
    d.city.trim().length > 0 ||
    d.venueName.trim().length > 0 ||
    d.venueLocation !== null

  function handleBack() {
    // From the setup-payment step (internal 3) → back to ceremony info.
    if (state.step > FIRST_VISIBLE_STEP) {
      setStep((state.step - 1) as 1 | 2)
      return
    }
    // Ceremony-info step — both of its internal phases (type selection and the
    // details form) treat back the same way: leave the wizard for the main
    // dashboard. The ceremony type is the ceremony's primary axis; once picked
    // it is committed, and back no longer hops back to re-pick it — a mis-tap
    // is recovered by discarding and starting over.
    // The draft survives a reload (sessionStorage), which made a silent wipe on
    // a stray back-tap the most expensive misclick in the product, so confirm
    // first whenever the host has actually filled something in.
    if (hasDraft) {
      setDiscardOpen(true)
      return
    }
    reset()
    navigate('/dashboard')
  }

  function confirmDiscard() {
    setDiscardOpen(false)
    reset()
    navigate('/dashboard')
  }

  // Hold the form back until the draft has been fetched. Rendering step 2 in
  // the meantime would flash an empty «new ceremony» form at a host who asked
  // to continue an existing one.
  if (resumeId !== null && !resumeAppliedRef.current && !resumeError) {
    return (
      <div className="min-h-dvh bg-paper flex items-center justify-center">
        <Loader2 size={32} className="text-primary animate-spin" />
      </div>
    )
  }

  // Visible step number (1-based) for the indicator/header — internal 2 → 1, 3 → 2.
  const visibleStep = Math.max(1, state.step - 1)
  const stepTitle = [
    t('ceremony.wizard.step2.title'),
    t('ceremony.wizard.step3.title'),
  ][visibleStep - 1]

  return (
    <div className="min-h-dvh bg-paper" dir="rtl">
      <header className="sticky top-0 z-10 bg-white border-b border-gray-100 px-4 py-3 flex items-center justify-between">
        <div className="flex items-center gap-3">
          <button
            onClick={handleBack}
            className="w-9 h-9 flex items-center justify-center rounded-xl hover:bg-gray-100 transition-colors"
            aria-label={t('buttons.back')}
          >
            <ArrowRight size={18} className="text-gray-600" />
          </button>
          <div>
            <h1 className="text-sm font-bold text-gray-900">
              {t('ceremony.wizard.title')}
            </h1>
            <p className="text-xs text-gray-400">
              {t('ceremony.wizard.step_of', {
                current: visibleStep,
                total: TOTAL_STEPS,
              })}
            </p>
          </div>
        </div>
        <span className="text-xs font-medium text-gray-500">{stepTitle}</span>
      </header>

      {discardOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 px-4"
          onClick={() => setDiscardOpen(false)}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="discard-draft-title"
            className="w-full max-w-sm bg-white rounded-3xl p-6 space-y-4"
            onClick={(e) => e.stopPropagation()}
            dir="rtl"
          >
            <div className="flex items-start gap-3">
              <span className="w-10 h-10 rounded-2xl bg-amber-50 flex items-center justify-center flex-shrink-0">
                <AlertTriangle size={19} className="text-amber-500" />
              </span>
              <div className="min-w-0">
                <h2 id="discard-draft-title" className="text-base font-bold text-gray-900">
                  {t('ceremony.wizard.discard_title')}
                </h2>
                <p className="mt-1 text-xs text-gray-500 leading-relaxed">
                  {t('ceremony.wizard.discard_confirm')}
                </p>
              </div>
            </div>
            <div className="flex gap-2">
              <button
                onClick={() => setDiscardOpen(false)}
                className="flex-1 bg-primary text-primary-fg text-sm font-bold rounded-xl py-3 active:scale-[0.98] transition-transform"
              >
                {t('ceremony.wizard.discard_no')}
              </button>
              <button
                onClick={confirmDiscard}
                className="flex-1 border border-red-200 text-red-600 text-sm font-bold rounded-xl py-3 hover:bg-red-50 transition-colors"
              >
                {t('ceremony.wizard.discard_yes')}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Wrap body in a relative container so the overlay can be positioned
          absolutely on top of the blurred content. The header stays outside
          so the back-arrow remains functional at all times. */}
      <div className="relative">
        <div className={!isProfileComplete ? 'blur-sm pointer-events-none select-none' : ''}>
          <StepIndicator step={visibleStep} total={TOTAL_STEPS} />

          {/* pb-6, not pb-32: the wizard renders OUTSIDE DashboardLayout, so
              there is no fixed BottomTabBar to clear here. The pb-32 copied
              from the tab-bar pages left ~128px of empty page below the last
              button — the page kept scrolling after the content had ended.
              Keep just enough breathing room under the CTA, plus the phone's
              home-indicator inset. */}
          <main className="max-w-lg mx-auto px-4 pb-[calc(1.5rem+env(safe-area-inset-bottom))]">
            {state.step <= FIRST_VISIBLE_STEP && (
              <Step2CeremonyInfo
                value={state.step2}
                onChange={patchStep2}
                onCompleted={() => setStep(3)}
              />
            )}
            {state.step === 3 && state.step2.ceremonyId && state.step2.setupFeeAmount && (
              <Step3SetupPayment
                ceremonyId={state.step2.ceremonyId}
                setupFeeAmount={state.step2.setupFeeAmount}
                ceremonyTypeCode={state.step2.ceremonyTypeCode}
                beneficiaryPrimary={state.step2.beneficiaryPrimary}
                beneficiarySecondary={state.step2.beneficiarySecondary}
                value={state.step3}
                onChange={patchStep3}
                onEditCeremonyInfo={() => setStep(FIRST_VISIBLE_STEP)}
                onRedirect={(url) => {
                  // Defensive: an empty / undefined payment_url would navigate the
                  // tab to literal "undefined" → blank screen. Surface the fault
                  // instead of silently breaking the flow.
                  if (!url) {
                    // eslint-disable-next-line no-console
                    console.error('Wizard finalize returned an empty payment_url')
                    toast.error(t('ceremony.wizard.step3.no_payment_url'))
                    return
                  }
                  // Trigger navigation FIRST so the browser starts tearing down the
                  // tab before React re-renders. Resetting before navigation caused
                  // a brief flash of an empty Step 1 between mutation success and
                  // the actual page swap; the storage cleanup still runs (the
                  // navigation is async from JS's perspective until the network
                  // request completes).
                  window.location.href = url
                  reset()
                }}
              />
            )}
          </main>
        </div>

        {!isProfileComplete && (
          <div className="absolute inset-0 z-10 flex items-start justify-center pt-12 px-4">
            <div className="bg-white rounded-2xl shadow-lg border border-amber-100 p-6 max-w-sm w-full text-center">
              <div className="w-12 h-12 rounded-full bg-amber-50 flex items-center justify-center mx-auto mb-4">
                <UserCircle size={24} className="text-amber-500" />
              </div>
              <h3 className="text-sm font-bold text-gray-900 mb-2">
                {t('ceremony.wizard.profile_incomplete_title')}
              </h3>
              <p className="text-sm text-gray-500 mb-6 leading-relaxed">
                {t('ceremony.wizard.profile_incomplete_desc')}
              </p>
              <button
                onClick={() => navigate('/profile')}
                className="w-full py-2.5 bg-primary hover:bg-primary-dark active:bg-primary-dark text-primary-fg rounded-xl text-sm font-semibold transition-colors"
              >
                {t('ceremony.wizard.profile_incomplete_cta')}
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
