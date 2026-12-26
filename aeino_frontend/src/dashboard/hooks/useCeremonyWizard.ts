import { useCallback, useEffect, useRef, useState } from 'react'
import { CEREMONY_WIZARD_STORAGE_KEY } from '@shared/utils/wizardDraftStorage'

export type WizardStepNumber = 1 | 2 | 3

export interface WizardStep1 {
  nationalId: string
  birthDate: string // ISO YYYY-MM-DD (Gregorian, server-format)
  identityVerifiedToggle: boolean
  /** True once the backend has acknowledged step 1 with a non-null verified_at. */
  serverVerified: boolean
}

export interface WizardBeneficiary {
  name: string
  nationalId: string
}

export interface WizardStep2 {
  // Any active type code (ADR 0025 — was locked to 'wedding' | 'funeral').
  ceremonyTypeCode: string | null
  beneficiaryPrimary: WizardBeneficiary
  beneficiarySecondary: WizardBeneficiary
  eventDate: string
  /** Optional "HH:MM" start time. Empty string ⇒ host left it blank. */
  eventTime: string
  province: string
  city: string
  venueName: string
  venueLocation: { lat: number; lng: number } | null
  deathInquiryVerifiedToggle: boolean
  /** Populated after a successful step2 call. */
  ceremonyId: number | null
  setupFeeAmount: number | null
}

export interface WizardStep3 {
  legalTermsAccepted: boolean
}

export interface WizardState {
  step: WizardStepNumber
  step1: WizardStep1
  step2: WizardStep2
  step3: WizardStep3
}

const STORAGE_KEY = CEREMONY_WIZARD_STORAGE_KEY

const emptyState = (): WizardState => ({
  step: 1,
  step1: {
    nationalId: '',
    birthDate: '',
    identityVerifiedToggle: false,
    serverVerified: false,
  },
  step2: {
    ceremonyTypeCode: null,
    beneficiaryPrimary: { name: '', nationalId: '' },
    beneficiarySecondary: { name: '', nationalId: '' },
    eventDate: '',
    eventTime: '',
    province: '',
    city: '',
    venueName: '',
    venueLocation: null,
    deathInquiryVerifiedToggle: false,
    ceremonyId: null,
    setupFeeAmount: null,
  },
  step3: {
    legalTermsAccepted: false,
  },
})

function readStorage(): WizardState | null {
  if (typeof window === 'undefined') return null
  try {
    const raw = window.sessionStorage.getItem(STORAGE_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw) as Partial<WizardState>
    if (!parsed || typeof parsed !== 'object') return null
    const base = emptyState()
    return {
      step: (parsed.step ?? base.step) as WizardStepNumber,
      step1: { ...base.step1, ...(parsed.step1 ?? {}) },
      step2: {
        ...base.step2,
        ...(parsed.step2 ?? {}),
        beneficiaryPrimary: {
          ...base.step2.beneficiaryPrimary,
          ...(parsed.step2?.beneficiaryPrimary ?? {}),
        },
        beneficiarySecondary: {
          ...base.step2.beneficiarySecondary,
          ...(parsed.step2?.beneficiarySecondary ?? {}),
        },
      },
      step3: { ...base.step3, ...(parsed.step3 ?? {}) },
    }
  } catch {
    return null
  }
}

export function useCeremonyWizard() {
  const [state, setState] = useState<WizardState>(() => readStorage() ?? emptyState())
  // Avoid the very first effect overwriting a freshly-hydrated value
  const hydratedRef = useRef(true)

  useEffect(() => {
    if (!hydratedRef.current) {
      try {
        window.sessionStorage.setItem(STORAGE_KEY, JSON.stringify(state))
      } catch {
        // sessionStorage may be unavailable (Safari private mode) — silent
      }
    }
    hydratedRef.current = false
  }, [state])

  const setStep = useCallback((step: WizardStepNumber) => {
    setState((prev) => ({ ...prev, step }))
  }, [])

  const patchStep1 = useCallback((patch: Partial<WizardStep1>) => {
    setState((prev) => ({ ...prev, step1: { ...prev.step1, ...patch } }))
  }, [])

  const patchStep2 = useCallback((patch: Partial<WizardStep2>) => {
    setState((prev) => ({ ...prev, step2: { ...prev.step2, ...patch } }))
  }, [])

  const patchStep3 = useCallback((patch: Partial<WizardStep3>) => {
    setState((prev) => ({ ...prev, step3: { ...prev.step3, ...patch } }))
  }, [])

  const reset = useCallback(() => {
    try {
      window.sessionStorage.removeItem(STORAGE_KEY)
    } catch {
      // ignore
    }
    setState(emptyState())
  }, [])

  return { state, setStep, patchStep1, patchStep2, patchStep3, reset }
}
