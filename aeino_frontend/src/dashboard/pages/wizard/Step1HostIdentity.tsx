import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useMutation, useQuery } from '@tanstack/react-query'
import { toast } from 'sonner'
import { Loader2, ShieldCheck, IdCard, CalendarDays, Info } from 'lucide-react'

import { publicApi } from '@api/client'
import { mapBackendError } from '@api/errors'
import {
  ageInYears,
  isValidIranianNationalId,
  normalizeDigits,
} from '@shared/utils/validators'
import StepUpOtpModal from '@shared/ui/StepUpOtpModal'
import type {
  HostIdentityStep1In,
  HostIdentityStep1Out,
  RenderedMessageOut,
} from '@shared/types/ceremony'

import type { WizardStep1 } from '../../hooks/useCeremonyWizard'
import JalaliDateInput from './JalaliDateInput'

interface Props {
  value: WizardStep1
  onChange: (patch: Partial<WizardStep1>) => void
  onCompleted: () => void
}

const MIN_AGE = 18

export default function Step1HostIdentity({ value, onChange, onCompleted }: Props) {
  const { t } = useTranslation()
  const [localErrors, setLocalErrors] = useState<Partial<Record<keyof WizardStep1, string>>>({})
  const [stepUpOpen, setStepUpOpen] = useState(false)

  // Admin-editable identity-policy notice (renders «میزبان گرامی، ...»). The
  // body is server-rendered so an admin can amend the wording without a
  // frontend deploy. Failure to fetch just hides the banner — the wizard
  // still works.
  const policyQuery = useQuery<RenderedMessageOut>({
    queryKey: ['notification', 'rendered-message', 'ceremony.registration_start.host'],
    queryFn: () =>
      publicApi
        .get<RenderedMessageOut>(
          '/notifications/rendered-message?trigger_code=ceremony.registration_start.host',
        )
        .then((r) => r.data),
    staleTime: 5 * 60_000,
    retry: 0,
  })

  const mutation = useMutation({
    mutationFn: (body: HostIdentityStep1In) =>
      publicApi
        .post<HostIdentityStep1Out>('/ceremonies/wizard/step1', body)
        .then((r) => r.data),
    onSuccess: (data) => {
      onChange({ serverVerified: data.host_identity_verified_at !== null })
      onCompleted()
    },
    onError: (err) => {
      toast.error(mapBackendError(err, t))
    },
  })

  function validate(): boolean {
    const errs: Partial<Record<keyof WizardStep1, string>> = {}
    if (!isValidIranianNationalId(value.nationalId)) {
      errs.nationalId = 'national_id.invalid'
    }
    if (!value.birthDate) {
      errs.birthDate = 'birth_date_required'
    } else if (ageInYears(value.birthDate) < MIN_AGE) {
      errs.birthDate = 'host.age_too_low'
    }
    if (!value.identityVerifiedToggle) {
      errs.identityVerifiedToggle = 'host.identity_not_verified'
    }
    setLocalErrors(errs)
    return Object.keys(errs).length === 0
  }

  function handleSubmit() {
    if (!validate()) return
    // A fresh step-up OTP is required immediately before this sensitive
    // action — the real submit only fires once StepUpOtpModal confirms it.
    // (validate() already requires identityVerifiedToggle=true to get here.)
    setStepUpOpen(true)
  }

  function doSubmit() {
    mutation.mutate({
      national_id: value.nationalId,
      birth_date: value.birthDate,
      identity_verified_toggle: value.identityVerifiedToggle,
    })
  }

  return (
    <div className="space-y-5">
      <div className="text-center mb-2">
        <h2 className="text-lg font-bold text-gray-900">{t('ceremony.wizard.step1.title')}</h2>
        <p className="text-sm text-gray-400 mt-1">{t('ceremony.wizard.step1.desc')}</p>
      </div>

      {/* identity policy notice — body comes from admin-editable template */}
      {policyQuery.data?.body && (
        <div
          className="bg-emerald-50 border border-emerald-200 rounded-2xl p-4 flex items-start gap-3"
          role="note"
        >
          <Info size={16} className="text-emerald-600 mt-0.5 flex-shrink-0" />
          <p className="text-xs leading-relaxed text-emerald-900 whitespace-pre-wrap">
            {policyQuery.data.body}
          </p>
        </div>
      )}

      {/* national id */}
      <div>
        <label htmlFor="wizard-national-id" className="block text-sm font-medium text-gray-700 mb-1.5">
          <span className="flex items-center gap-1.5">
            <IdCard size={14} className="text-gray-400" />
            {t('ceremony.wizard.step1.national_id_label')}
            <span className="text-red-500">*</span>
          </span>
        </label>
        <input
          id="wizard-national-id"
          value={value.nationalId}
          onChange={(e) =>
            onChange({ nationalId: normalizeDigits(e.target.value).slice(0, 10) })
          }
          inputMode="numeric"
          maxLength={10}
          dir="ltr"
          placeholder={t('ceremony.wizard.step1.national_id_placeholder')}
          className="w-full border-2 border-gray-200 rounded-xl px-4 py-3 text-sm focus:outline-none focus:border-primary transition-colors text-left tracking-wider"
        />
        <p className="mt-1 text-xs text-gray-400">{t('ceremony.wizard.step1.national_id_hint')}</p>
        {localErrors.nationalId && (
          <p className="mt-1 text-xs text-red-500">{t(`errors.${localErrors.nationalId}`)}</p>
        )}
      </div>

      {/* birth date */}
      <div>
        <label htmlFor="wizard-birth-date" className="block text-sm font-medium text-gray-700 mb-1.5">
          <span className="flex items-center gap-1.5">
            <CalendarDays size={14} className="text-gray-400" />
            {t('ceremony.wizard.step1.birth_date_label')}
            <span className="text-red-500">*</span>
          </span>
        </label>
        <JalaliDateInput
          id="wizard-birth-date"
          value={value.birthDate}
          onChange={(iso) => onChange({ birthDate: iso })}
          maxDate={new Date()}
          placeholder={t('ceremony.wizard.step1.birth_date_label')}
        />
        <p className="mt-1 text-xs text-gray-400">{t('ceremony.wizard.step1.birth_date_hint')}</p>
        {localErrors.birthDate && (
          <p className="mt-1 text-xs text-red-500">{t(`errors.${localErrors.birthDate}`)}</p>
        )}
      </div>

      {/* identity verified toggle */}
      <div className="bg-amber-50 border border-amber-200 rounded-2xl p-4">
        <label className="flex items-start gap-3 cursor-pointer">
          <button
            type="button"
            onClick={() =>
              onChange({ identityVerifiedToggle: !value.identityVerifiedToggle })
            }
            className={`mt-0.5 w-12 h-6 rounded-full transition-colors flex items-center flex-shrink-0 ${
              value.identityVerifiedToggle ? 'bg-primary' : 'bg-gray-300'
            }`}
            aria-pressed={value.identityVerifiedToggle}
          >
            {/* RTL: `translate-x-*` is a CSS transform — it does NOT mirror
                with dir="rtl". The `rtl:-translate-x-6` variant overrides to
                a negative value so the knob slides LEFT (the "on" side in
                Persian flow) instead of off the right edge. */}
            <div
              className={`w-5 h-5 bg-white rounded-full shadow-sm transition-transform mx-0.5 ${
                value.identityVerifiedToggle
                  ? 'translate-x-6 rtl:-translate-x-6'
                  : 'translate-x-0'
              }`}
            />
          </button>
          <div className="flex-1 min-w-0">
            <p className="text-sm font-semibold text-gray-800 flex items-center gap-1.5">
              <ShieldCheck size={14} className="text-amber-600" />
              {t('ceremony.wizard.step1.verify_toggle_label')}
            </p>
            <p className="text-xs text-gray-500 mt-1 leading-relaxed">
              {t('ceremony.wizard.step1.verify_toggle_desc')}
            </p>
          </div>
        </label>
        {localErrors.identityVerifiedToggle && (
          <p className="mt-2 text-xs text-red-500">
            {t(`errors.${localErrors.identityVerifiedToggle}`)}
          </p>
        )}
      </div>

      <button
        onClick={handleSubmit}
        disabled={mutation.isPending}
        className="w-full flex items-center justify-center gap-2 bg-primary text-primary-fg font-bold text-sm rounded-2xl py-4 disabled:opacity-60 active:scale-[0.98] transition-transform"
      >
        {mutation.isPending ? (
          <Loader2 size={18} className="animate-spin" />
        ) : (
          t('ceremony.wizard.step1.submit')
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
