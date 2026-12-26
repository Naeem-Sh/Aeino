import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { toast } from 'sonner'
import { useTranslation } from 'react-i18next'

import { publicApi } from '@api/client'
import { mapBackendError } from '@api/errors'
import { useAuthContext } from '@providers/AuthProvider'
import { formatPhoneForDisplay } from '@shared/utils/phone'
import {
  isValidCardPan,
  isValidIbanIr,
  isValidIranianNationalId,
  normalizeDigits,
} from '@shared/utils/validators'
import type {
  BankCardListOut,
  BankCardResponse,
  IdentityInquireBody,
  IdentityInquireResponse,
  IdentityVerifyResponse,
  UserProfile,
} from '@shared/types/ceremony'
import GiftHistoryRevealCard from '@dashboard/components/GiftHistoryRevealCard'
import { clearCeremonyWizardStorage } from '@shared/utils/wizardDraftStorage'
import StepUpOtpModal from '@shared/ui/StepUpOtpModal'
import JalaliDateInput from './wizard/JalaliDateInput'
import AccountMenu from '@shared/components/AccountMenu'
import {
  Pencil, X, Check, CreditCard,
  CheckCircle, LogOut, Loader2,
  Plus, Star, Trash2,
  ChevronDown, IdCard, CalendarDays, ShieldCheck, Search,
} from 'lucide-react'

// ─── helpers ─────────────────────────────────────────────────────────────────

/**
 * Shows the mocked-Shahkar affordances (the "[simulation]" notice and the
 * on-screen code). Dev builds only — see the identity modal below.
 */
const SHOW_IDENTITY_SIMULATION = import.meta.env.DEV

function toJalali(isoDate: string): string {
  try {
    const datePart = isoDate.split('T')[0] ?? ''
    const [y, m, d] = datePart.split('-').map(Number)
    if (y === undefined || m === undefined || d === undefined) return isoDate
    return new Intl.DateTimeFormat('fa-IR', {
      calendar: 'persian', year: 'numeric', month: 'long', day: 'numeric',
    }).format(new Date(y, m - 1, d))
  } catch {
    return isoDate
  }
}


// ─── collapsible body animation ───────────────────────────────────────────────

function CollapsibleBody({ open, children }: { open: boolean; children: React.ReactNode }) {
  return (
    <div
      className={`grid transition-all duration-300 ease-in-out ${
        open ? 'grid-rows-[1fr]' : 'grid-rows-[0fr]'
      }`}
    >
      <div className="overflow-hidden">{children}</div>
    </div>
  )
}

// KycBadge removed — restore from git history when KYC section is re-enabled

// ─── personal info section ────────────────────────────────────────────────────

const personalSchema = z.object({
  full_name: z.string().min(3, 'full_name_too_short').max(100).transform(v => v.trim()),
})
type PersonalForm = z.infer<typeof personalSchema>

function PersonalSection({
  profile,
  onSaved,
}: {
  profile: UserProfile
  onSaved: () => void
}) {
  const { t } = useTranslation()
  const isComplete = !!profile.full_name
  const [open, setOpen] = useState(!isComplete)
  const [editing, setEditing] = useState(false)
  const { setUser } = useAuthContext()

  const {
    register,
    handleSubmit,
    reset,
    formState: { errors, isSubmitting },
  } = useForm<PersonalForm>({
    resolver: zodResolver(personalSchema),
    defaultValues: { full_name: profile.full_name ?? '' },
    mode: 'onBlur',
  })

  // Name-lock (also server-enforced on /auth/me + /api/user): once the host has
  // registered a bank card, the name is frozen to keep the name↔bank identity
  // binding stable. Shares the bank-cards query cache with BankCardsSection.
  const cardsQuery = useQuery<BankCardListOut>({
    queryKey: ['bank-cards', 'list'],
    queryFn: () => publicApi.get<BankCardListOut>('/bank-cards').then((r) => r.data),
    staleTime: 60_000,
  })
  const nameLocked = (cardsQuery.data?.cards.length ?? 0) > 0

  async function onSubmit({ full_name }: PersonalForm) {
    try {
      const res = await publicApi.patch<{
        id: number
        phone: string
        full_name: string | null
        role: string
        kyc_status: string
        host_identity_verified_at: string | null
      }>('/auth/me', { full_name })
      setUser({
        id: res.data.id,
        phone: res.data.phone,
        full_name: res.data.full_name,
        role: res.data.role,
        kyc_status: res.data.kyc_status,
        host_identity_verified_at: res.data.host_identity_verified_at,
      })
      toast.success(t('profile.saved'))
      setEditing(false)
      onSaved()
    } catch (err) {
      toast.error(mapBackendError(err, t))
    }
  }

  function handleCancel() {
    reset({ full_name: profile.full_name ?? '' })
    setEditing(false)
  }

  return (
    <div className="bg-white rounded-2xl shadow-sm border border-gray-100 overflow-hidden">
      {/* header — clicking toggles the section */}
      <div
        role="button"
        tabIndex={0}
        onClick={() => { if (!editing) setOpen(o => !o) }}
        onKeyDown={(e) => { if (!editing && (e.key === 'Enter' || e.key === ' ')) setOpen(o => !o) }}
        className="flex items-center justify-between px-5 py-4 border-b border-gray-50 cursor-pointer select-none"
      >
        <div className="flex items-center gap-2 min-w-0">
          <h2 className="text-sm font-bold text-gray-700 flex-shrink-0">
            {t('profile.section_personal')}
          </h2>
          {isComplete && !open && (
            <span className="text-xs text-gray-400 truncate max-w-[140px]">
              {profile.full_name}
            </span>
          )}
        </div>
        <div className="flex items-center gap-2 flex-shrink-0">
          {isComplete && <CheckCircle size={13} className="text-primary" />}
          {!editing && (
            <ChevronDown
              size={15}
              className={`text-gray-400 transition-transform duration-200 ${
                open ? 'rotate-0' : 'rotate-180'
              }`}
            />
          )}
        </div>
      </div>

      <CollapsibleBody open={open || editing}>
        <div className="p-5 space-y-4">
          {/* phone — always read-only */}
          <div>
            <label className="block text-xs font-medium text-gray-400 mb-1">
              {t('profile.phone_label')}
            </label>
            <p
              className="text-sm text-gray-700 font-mono bg-gray-50 rounded-xl px-4 py-3"
              dir="ltr"
            >
              {formatPhoneForDisplay(profile.phone)}
            </p>
          </div>

          {/* full name */}
          <div>
            <label htmlFor="profile-full-name-edit" className="block text-xs font-medium text-gray-400 mb-1">
              {t('profile.full_name_label')}
            </label>
            {editing ? (
              <form onSubmit={handleSubmit(onSubmit)} noValidate>
                <input
                  id="profile-full-name-edit"
                  {...register('full_name')}
                  autoFocus
                  type="text"
                  placeholder={t('profile.full_name_placeholder')}
                  className="w-full border-2 border-primary rounded-xl px-4 py-3 text-sm focus:outline-none focus:border-primary transition-colors"
                />
                {errors.full_name && (
                  <p className="mt-1 text-xs text-red-500">
                    {t(`errors.${errors.full_name.message}`)}
                  </p>
                )}
                <div className="flex gap-2 mt-3">
                  <button
                    type="submit"
                    disabled={isSubmitting}
                    className="flex items-center gap-1.5 bg-primary text-primary-fg text-xs font-bold rounded-xl px-4 py-2.5 disabled:opacity-60"
                  >
                    {isSubmitting ? <Loader2 size={14} className="animate-spin" /> : <Check size={14} />}
                    {t('buttons.save')}
                  </button>
                  <button
                    type="button"
                    onClick={handleCancel}
                    className="flex items-center gap-1.5 border border-gray-200 text-gray-500 text-xs font-medium rounded-xl px-4 py-2.5 hover:bg-gray-50"
                  >
                    <X size={14} />
                    {t('buttons.cancel')}
                  </button>
                </div>
              </form>
            ) : (
              <div className="flex items-center gap-2">
                <p className="flex-1 text-sm text-gray-900 bg-gray-50 rounded-xl px-4 py-3">
                  {profile.full_name ?? (
                    <span className="text-gray-400 italic">{t('profile.full_name_placeholder')}</span>
                  )}
                </p>
                {nameLocked ? (
                  <span className="flex-shrink-0 inline-flex items-center gap-1 text-xs text-gray-400 bg-gray-50 rounded-xl px-3 py-2.5">
                    <ShieldCheck size={13} />
                    {t('profile.name_locked_after_bank')}
                  </span>
                ) : (
                  <button
                    onClick={(e) => { e.stopPropagation(); setEditing(true) }}
                    className="flex-shrink-0 flex items-center gap-1 text-xs text-primary font-medium hover:text-primary-dark bg-amber-50 hover:bg-amber-100 rounded-xl px-3 py-2.5 transition-colors"
                  >
                    <Pencil size={13} />
                    {t('buttons.edit')}
                  </button>
                )}
              </div>
            )}
          </div>
        </div>
      </CollapsibleBody>
    </div>
  )
}

// ─── bank cards section ───────────────────────────────────────────────────────

type AddCardErrs = { cardPan?: string; sheba?: string }

function BankCardsSection() {
  const { t } = useTranslation()
  const { user } = useAuthContext()
  const queryClient = useQueryClient()
  // Starts closed — it used to start open and then collapse itself the
  // instant the cards query resolved, which on a page that already had the
  // query cached (e.g. arriving from another tab) read as the section
  // flashing open and snapping shut on its own.
  const [open, setOpen] = useState(false)
  const [showAdd, setShowAdd] = useState(false)
  const [cardPan, setCardPan] = useState('')
  const [sheba, setSheba] = useState('')
  const [errs, setErrs] = useState<AddCardErrs>({})
  const [stepUpOpen, setStepUpOpen] = useState(false)

  const holderName = (user?.full_name ?? '').trim()

  const cardsQuery = useQuery<BankCardListOut>({
    queryKey: ['bank-cards', 'list'],
    queryFn: () => publicApi.get<BankCardListOut>('/bank-cards').then((r) => r.data),
    staleTime: 60_000,
  })

  const addMutation = useMutation({
    mutationFn: (body: object) =>
      publicApi.post<BankCardResponse>('/bank-cards', body).then((r) => r.data),
    onSuccess: () => {
      toast.success(t('profile.saved'))
      queryClient.invalidateQueries({ queryKey: ['bank-cards', 'list'] })
      setShowAdd(false)
      setCardPan('')
      setSheba('')
      setErrs({})
    },
    onError: (err) => toast.error(mapBackendError(err, t)),
  })

  const deleteMutation = useMutation({
    mutationFn: (cardId: number) =>
      publicApi.delete(`/bank-cards/${cardId}`),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['bank-cards', 'list'] })
    },
    onError: (err) => toast.error(mapBackendError(err, t)),
  })

  const defaultMutation = useMutation({
    mutationFn: (cardId: number) =>
      publicApi.patch(`/bank-cards/${cardId}/set-default`),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['bank-cards', 'list'] })
    },
    onError: (err) => toast.error(mapBackendError(err, t)),
  })

  function handleAdd() {
    const e: AddCardErrs = {}
    const rawPan = normalizeDigits(cardPan.replace(/\s/g, ''))
    if (!isValidCardPan(rawPan)) e.cardPan = t('errors.bank_card.invalid_card')
    if (!isValidIbanIr(sheba)) e.sheba = t('errors.bank_card.invalid_sheba')
    setErrs(e)
    if (Object.keys(e).length > 0) return
    // A fresh step-up OTP is required immediately before this sensitive
    // action — the real submit only fires once StepUpOtpModal confirms it.
    setStepUpOpen(true)
  }

  const cards = cardsQuery.data?.cards ?? []
  const isComplete = cards.length > 0

  return (
    <div className="bg-white rounded-2xl shadow-sm border border-gray-100 overflow-hidden">
      <div
        role="button"
        tabIndex={0}
        onClick={() => { if (!showAdd) setOpen(o => !o) }}
        onKeyDown={(e) => { if (!showAdd && (e.key === 'Enter' || e.key === ' ')) setOpen(o => !o) }}
        className="flex items-center justify-between px-5 py-4 border-b border-gray-50 cursor-pointer select-none"
      >
        <div className="flex items-center gap-2 min-w-0">
          <CreditCard size={15} className="text-gray-400 flex-shrink-0" />
          <h2 className="text-sm font-bold text-gray-700 flex-shrink-0">
            {t('profile.section_bank_cards')}
          </h2>
          {isComplete && !open && (
            <span className="text-xs text-gray-400">
              {t('profile.bank_cards_count', { count: cards.length })}
            </span>
          )}
        </div>
        <div className="flex items-center gap-2 flex-shrink-0">
          {isComplete && <CheckCircle size={13} className="text-primary" />}
          {!showAdd && (
            <ChevronDown
              size={15}
              className={`text-gray-400 transition-transform duration-200 ${
                open ? 'rotate-0' : 'rotate-180'
              }`}
            />
          )}
        </div>
      </div>

      <CollapsibleBody open={open || showAdd}>
        <div className="p-4 space-y-3">
          <div className="flex items-center justify-between">
            <p className="text-xs text-gray-400 leading-relaxed flex-1">
              {t('profile.bank_cards_hint')}
            </p>
            {!showAdd && (
              <button
                onClick={(e) => {
                  e.stopPropagation()
                  // Order gate (also server-enforced on POST /bank-cards): civil-
                  // registry identity must be verified before a card can be added.
                  // Button stays enabled — we only show a message on click.
                  if (!user?.host_identity_verified_at) {
                    toast.error(t('profile.bank_requires_identity'))
                    return
                  }
                  setShowAdd(true)
                }}
                className="flex-shrink-0 flex items-center gap-1 text-xs text-primary font-medium hover:text-primary-dark bg-amber-50 hover:bg-amber-100 rounded-xl px-3 py-2 mr-3 transition-colors"
              >
                <Plus size={13} />
                {t('profile.bank_cards_add')}
              </button>
            )}
          </div>

          {cardsQuery.isLoading && (
            <div className="flex justify-center py-3">
              <Loader2 size={20} className="animate-spin text-gray-300" />
            </div>
          )}

          {!cardsQuery.isLoading && cards.length === 0 && !showAdd && (
            <p className="text-xs text-gray-400 text-center py-2">{t('profile.bank_cards_empty')}</p>
          )}

          {cards.map((card) => (
            <div
              key={card.id}
              className="flex items-start justify-between gap-3 bg-gray-50 border border-gray-100 rounded-xl p-3"
            >
              <div className="flex-1 min-w-0 space-y-1">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="text-xs font-mono text-gray-800" dir="ltr">
                    {t('profile.bank_cards_card_label', { last4: card.card_last_4 })}
                  </span>
                  {card.is_default && (
                    <span className="text-[10px] bg-amber-100 text-primary font-semibold px-2 py-0.5 rounded-full">
                      {t('profile.bank_cards_default_badge')}
                    </span>
                  )}
                  {card.sheba_owner_verified_at ? (
                    <span className="text-[10px] bg-amber-50 text-primary font-medium px-2 py-0.5 rounded-full flex items-center gap-0.5">
                      <CheckCircle size={10} />
                      {t('profile.bank_cards_verified')}
                    </span>
                  ) : (
                    <span className="text-[10px] bg-amber-100 text-amber-700 font-semibold px-2 py-0.5 rounded-full">
                      {t('profile.bank_cards_pending')}
                    </span>
                  )}
                </div>
                <p className="text-[11px] text-gray-500 font-mono" dir="ltr">
                  {t('profile.bank_cards_sheba_label', { sheba: card.sheba_masked })}
                </p>
                <p className="text-[11px] text-gray-500">{card.holder_name}</p>
              </div>
              <div className="flex flex-col gap-1.5 flex-shrink-0">
                {!card.is_default && (
                  <button
                    onClick={() => defaultMutation.mutate(card.id)}
                    disabled={defaultMutation.isPending}
                    className="text-[11px] text-primary font-medium hover:text-primary-dark disabled:opacity-50 flex items-center gap-0.5"
                  >
                    <Star size={11} />
                    {t('profile.bank_cards_set_default')}
                  </button>
                )}
                <button
                  onClick={() => deleteMutation.mutate(card.id)}
                  disabled={deleteMutation.isPending}
                  className="text-[11px] text-red-500 font-medium hover:text-red-600 disabled:opacity-50 flex items-center gap-0.5"
                >
                  <Trash2 size={11} />
                  {t('profile.bank_cards_delete')}
                </button>
              </div>
            </div>
          ))}

          {showAdd && (
            <div className="border border-gray-200 rounded-xl p-4 space-y-3 bg-gray-50">
              <p className="text-sm font-semibold text-gray-700">{t('profile.bank_cards_add_form_title')}</p>

              {/* card PAN */}
              <div>
                <label htmlFor="bank-card-pan" className="block text-xs font-medium text-gray-600 mb-1">
                  {t('profile.bank_cards_card_pan_label')}
                  <span className="text-red-500 mr-1">*</span>
                </label>
                <input
                  id="bank-card-pan"
                  value={cardPan}
                  onChange={(e) => setCardPan(normalizeDigits(e.target.value).slice(0, 16))}
                  inputMode="numeric"
                  dir="ltr"
                  placeholder="1234 5678 9012 3456"
                  className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:border-primary text-left tracking-widest"
                />
                {errs.cardPan && <p className="mt-1 text-xs text-red-500">{errs.cardPan}</p>}
              </div>

              {/* SHEBA */}
              <div>
                <label htmlFor="bank-card-sheba" className="block text-xs font-medium text-gray-600 mb-1">
                  {t('profile.bank_cards_sheba_label2')}
                  <span className="text-red-500 mr-1">*</span>
                </label>
                <input
                  id="bank-card-sheba"
                  value={sheba}
                  onChange={(e) => {
                    const raw = e.target.value.trim().toUpperCase()
                    const digits = normalizeDigits(raw.startsWith('IR') ? raw.slice(2) : raw).slice(0, 24)
                    setSheba('IR' + digits)
                  }}
                  maxLength={26}
                  dir="ltr"
                  placeholder={t('ceremony.wizard.step3.sheba_placeholder')}
                  className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:border-primary text-left font-mono"
                />
                {errs.sheba && <p className="mt-1 text-xs text-red-500">{errs.sheba}</p>}
              </div>

              {/* holder name (read-only) */}
              <div>
                <label htmlFor="bank-card-holder" className="block text-xs font-medium text-gray-600 mb-1">
                  {t('profile.bank_cards_holder_label')}
                </label>
                <input
                  id="bank-card-holder"
                  value={holderName}
                  readOnly
                  className="w-full border border-gray-100 rounded-lg px-3 py-2 text-sm bg-white text-gray-600"
                />
              </div>

              {/* actions */}
              <div className="flex gap-2 pt-1">
                <button
                  onClick={handleAdd}
                  disabled={addMutation.isPending}
                  className="flex-1 bg-primary text-primary-fg text-sm font-semibold rounded-xl py-2.5 disabled:opacity-60 flex items-center justify-center gap-1.5"
                >
                  {addMutation.isPending ? (
                    <Loader2 size={16} className="animate-spin" />
                  ) : (
                    <Check size={16} />
                  )}
                  {t('buttons.save')}
                </button>
                <button
                  onClick={() => { setShowAdd(false); setErrs({}); setCardPan(''); setSheba('') }}
                  className="px-4 text-sm text-gray-500 border border-gray-200 rounded-xl hover:bg-gray-50"
                >
                  <X size={16} />
                </button>
              </div>
            </div>
          )}
        </div>
      </CollapsibleBody>

      <StepUpOtpModal
        open={stepUpOpen}
        onClose={() => setStepUpOpen(false)}
        onVerified={() => {
          setStepUpOpen(false)
          const rawPan = normalizeDigits(cardPan.replace(/\s/g, ''))
          addMutation.mutate({ card_pan: rawPan, sheba, holder_name: holderName })
        }}
      />
    </div>
  )
}

// ─── identity (Shahkar) section ───────────────────────────────────────────────
// National-ID verification gates ceremony creation (ADR 0024). MVP simulates the
// Shahkar inquiry (mobile↔national_id↔name match): the backend returns a code
// inline; in production it arrives by SMS and the flow shape (inquire → verify)
// stays identical, so this component does not change.

function IdentitySection({
  profile,
  onSaved,
}: {
  profile: UserProfile
  onSaved: () => void
}) {
  const { t } = useTranslation()
  const { user, setUser } = useAuthContext()
  const verified = !!profile.host_identity_verified_at
  const [open, setOpen] = useState(!verified)
  const [editing, setEditing] = useState(false)
  const [nationalId, setNationalId] = useState('')
  const [birthDate, setBirthDate] = useState('')
  const [inquiring, setInquiring] = useState(false)
  const [simulationOpen, setSimulationOpen] = useState(false)
  const [simulatedCode, setSimulatedCode] = useState('')
  const [otpInput, setOtpInput] = useState('')
  const [verifying, setVerifying] = useState(false)
  const [errs, setErrs] = useState<{ nid?: string; date?: string }>({})
  const [stepUpOpen, setStepUpOpen] = useState(false)

  useEffect(() => {
    if (!simulationOpen) return
    document.body.style.overflow = 'hidden'
    function onKey(e: KeyboardEvent): void {
      if (e.key === 'Escape' && !verifying) setSimulationOpen(false)
    }
    window.addEventListener('keydown', onKey)
    return () => {
      document.body.style.overflow = ''
      window.removeEventListener('keydown', onKey)
    }
  }, [simulationOpen, verifying])

  function handleInquire() {
    const e: { nid?: string; date?: string } = {}
    if (!isValidIranianNationalId(nationalId)) e.nid = 'national_id.invalid'
    if (!birthDate) e.date = 'birth_date_required'
    setErrs(e)
    if (Object.keys(e).length > 0) return

    // A fresh step-up OTP is required immediately before this sensitive
    // action — doInquire() only fires once StepUpOtpModal confirms it.
    setStepUpOpen(true)
  }

  async function doInquire() {
    setInquiring(true)
    try {
      const body: IdentityInquireBody = {
        national_id: nationalId,
        birth_date: birthDate,
      }
      const res = await publicApi.post<IdentityInquireResponse>(
        '/user/identity/inquire',
        body,
      )
      setSimulatedCode(res.data.simulated_code)
      // Pre-filling the OTP is a dev convenience only; in production the host
      // types the code they received by SMS.
      if (SHOW_IDENTITY_SIMULATION) setOtpInput(res.data.simulated_code)
      setSimulationOpen(true)
    } catch (err) {
      toast.error(mapBackendError(err, t))
    } finally {
      setInquiring(false)
    }
  }

  async function handleVerify() {
    if (otpInput.length !== 6) return
    setVerifying(true)
    try {
      const res = await publicApi.post<IdentityVerifyResponse>(
        '/user/identity/verify',
        { code: otpInput },
      )
      if (user) {
        setUser({ ...user, host_identity_verified_at: res.data.host_identity_verified_at })
      }
      toast.success(t('profile.identity.verify_success'))
      setSimulationOpen(false)
      setEditing(false)
      onSaved()
    } catch (err) {
      toast.error(mapBackendError(err, t))
    } finally {
      setVerifying(false)
    }
  }

  return (
    <div className="bg-white rounded-2xl shadow-sm border border-gray-100 overflow-hidden">
      <div
        role="button"
        tabIndex={0}
        onClick={() => { if (verified && !editing) setOpen(o => !o) }}
        onKeyDown={(e) => { if (verified && !editing && (e.key === 'Enter' || e.key === ' ')) setOpen(o => !o) }}
        className={`flex items-center justify-between px-5 py-4 border-b border-gray-50 ${
          verified ? 'cursor-pointer select-none' : 'cursor-default'
        }`}
      >
        <div className="flex items-center gap-2 min-w-0">
          <ShieldCheck size={15} className={`flex-shrink-0 ${verified ? 'text-primary' : 'text-amber-500'}`} />
          <h2 className="text-sm font-bold text-gray-700 flex-shrink-0">{t('profile.section_kyc')}</h2>
          {verified && !open && (
            <span className="text-xs text-gray-400">{t('profile.kyc_verified')}</span>
          )}
        </div>
        <div className="flex items-center gap-2 flex-shrink-0">
          {verified && (
            <span className="inline-flex items-center gap-1 text-xs text-primary bg-amber-50 border border-amber-200 rounded-full px-2 py-0.5">
              <CheckCircle size={12} />
              {t('profile.identity.verified_badge')}
            </span>
          )}
          {verified && !editing && (
            <ChevronDown
              size={15}
              className={`text-gray-400 transition-transform duration-200 ${
                open ? 'rotate-0' : 'rotate-180'
              }`}
            />
          )}
        </div>
      </div>

      <CollapsibleBody open={open || editing || !verified}>
        <div className="p-5">
          {verified ? (
            <div className="space-y-3">
              <div>
                <label className="block text-xs font-medium text-gray-400 mb-1">
                  {t('profile.identity.national_id_label')}
                </label>
                <p className="text-sm font-mono text-gray-800 bg-gray-50 rounded-xl px-4 py-3" dir="ltr">
                  {profile.national_id}
                </p>
              </div>
              <div>
                <label className="block text-xs font-medium text-gray-400 mb-1">
                  {t('profile.identity.birth_date_label')}
                </label>
                <p className="text-sm text-gray-800 bg-gray-50 rounded-xl px-4 py-3">
                  {profile.birth_date ? toJalali(profile.birth_date) : '—'}
                </p>
              </div>
              <p className="text-xs text-gray-400 leading-relaxed">
                {t('profile.identity.verified_note')}
              </p>
            </div>
          ) : editing ? (
            <div className="space-y-4">
              <p className="text-xs text-gray-500 leading-relaxed">
                {t('profile.identity.intro')}
              </p>

              <div>
                <label htmlFor="profile-national-id" className="block text-xs font-medium text-gray-500 mb-1.5">
                  <span className="inline-flex items-center gap-1.5">
                    <IdCard size={13} className="text-gray-400" />
                    {t('profile.identity.national_id_label')}
                  </span>
                </label>
                <input
                  id="profile-national-id"
                  value={nationalId}
                  onChange={(e) =>
                    setNationalId(normalizeDigits(e.target.value).slice(0, 10))
                  }
                  inputMode="numeric"
                  maxLength={10}
                  dir="ltr"
                  placeholder={t('profile.identity.national_id_placeholder')}
                  className="w-full border-2 border-gray-200 rounded-xl px-4 py-3 text-sm focus:outline-none focus:border-primary transition-colors text-left tracking-wider"
                />
                {errs.nid && (
                  <p className="mt-1 text-xs text-red-500">{t(`errors.${errs.nid}`)}</p>
                )}
              </div>

              <div>
                <label htmlFor="profile-birth-date" className="block text-xs font-medium text-gray-500 mb-1.5">
                  <span className="inline-flex items-center gap-1.5">
                    <CalendarDays size={13} className="text-gray-400" />
                    {t('profile.identity.birth_date_label')}
                  </span>
                </label>
                <JalaliDateInput
                  id="profile-birth-date"
                  value={birthDate}
                  onChange={(iso) => setBirthDate(iso)}
                  maxDate={new Date()}
                  placeholder={t('profile.identity.birth_date_placeholder')}
                />
                {errs.date && (
                  <p className="mt-1 text-xs text-red-500">{t(`errors.${errs.date}`)}</p>
                )}
              </div>

              <div className="flex gap-2 pt-1">
                <button
                  onClick={handleInquire}
                  disabled={inquiring}
                  className="flex items-center gap-1.5 bg-primary text-primary-fg text-xs font-bold rounded-xl px-4 py-2.5 disabled:opacity-60"
                >
                  {inquiring ? <Loader2 size={14} className="animate-spin" /> : <Search size={14} />}
                  {t('profile.identity.inquire_btn')}
                </button>
                <button
                  onClick={() => {
                    setEditing(false)
                    setErrs({})
                  }}
                  className="flex items-center gap-1.5 border border-gray-200 text-gray-500 text-xs font-medium rounded-xl px-4 py-2.5 hover:bg-gray-50"
                >
                  <X size={14} />
                  {t('buttons.cancel')}
                </button>
              </div>
            </div>
          ) : (
            /* not verified, not editing — CTA state */
            <div className="flex items-center gap-4">
              <div className="w-10 h-10 bg-amber-50 rounded-full flex items-center justify-center flex-shrink-0">
                <ShieldCheck size={20} className="text-amber-500" />
              </div>
              <div className="flex-1 min-w-0">
                <p className="text-sm text-gray-700 font-medium">
                  {t('profile.identity.cta_title')}
                </p>
                <p className="text-xs text-gray-500 mt-0.5 leading-relaxed">
                  {t('profile.identity.cta_desc')}
                </p>
              </div>
              <button
                onClick={() => setEditing(true)}
                className="flex-shrink-0 flex items-center gap-1.5 bg-amber-500 text-white text-xs font-bold rounded-xl px-4 py-2.5 hover:bg-amber-600 transition-colors"
              >
                <Pencil size={13} />
                {t('profile.identity.cta_btn')}
              </button>
            </div>
          )}
        </div>
      </CollapsibleBody>

      {/* simulated Shahkar inquiry modal */}
      {simulationOpen && (
        <div
          className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/40 px-4"
          dir="rtl"
        >
          <div role="dialog" aria-modal="true" aria-labelledby="shahkar-modal-title" className="w-full max-w-sm bg-white rounded-t-3xl sm:rounded-3xl overflow-hidden shadow-xl">
            <div className="flex items-center justify-between px-5 py-4 border-b border-gray-100">
              <h3 id="shahkar-modal-title" className="text-base font-bold text-gray-900 inline-flex items-center gap-2">
                <Search size={16} className="text-primary" />
                {t('profile.identity.modal_title')}
              </h3>
              <button
                onClick={() => setSimulationOpen(false)}
                disabled={verifying}
                className="w-8 h-8 flex items-center justify-center rounded-full hover:bg-gray-100 disabled:opacity-40"
                aria-label={t('buttons.close')}
              >
                <X size={18} className="text-gray-500" />
              </button>
            </div>
            <div className="p-5 space-y-4">
              {/* Development-only. The backend still returns `simulated_code`
                  while the Shahkar integration is mocked, but a real host must
                  never be shown a box labelled "simulation" with the code
                  already filled in — in production this modal is a plain
                  "enter the code we texted you" prompt. */}
              {SHOW_IDENTITY_SIMULATION && (
                <>
                  <div className="bg-amber-50 border border-amber-200 rounded-xl p-3 text-xs text-amber-900 leading-relaxed">
                    {t('profile.identity.sim_notice')}
                  </div>

                  <div className="text-center">
                    <p className="text-xs text-gray-500 mb-2">
                      {t('profile.identity.sim_code_label')}
                    </p>
                    <div
                      className="text-2xl font-black tracking-[0.5em] text-primary bg-amber-50 border border-amber-200 rounded-xl py-3 inline-block px-6 tabular-nums"
                      dir="ltr"
                    >
                      {simulatedCode}
                    </div>
                  </div>
                </>
              )}

              <div>
                <label htmlFor="shahkar-sim-otp" className="block text-xs font-medium text-gray-500 mb-1.5">
                  {SHOW_IDENTITY_SIMULATION
                    ? t('profile.identity.otp_label_sim')
                    : t('profile.identity.otp_label')}
                </label>
                <input
                  id="shahkar-sim-otp"
                  value={otpInput}
                  onChange={(e) =>
                    setOtpInput(normalizeDigits(e.target.value).slice(0, 6))
                  }
                  inputMode="numeric"
                  maxLength={6}
                  dir="ltr"
                  className="w-full text-center text-xl font-black tracking-[0.5em] tabular-nums border-2 border-gray-200 rounded-xl py-3 focus:outline-none focus:border-primary"
                />
              </div>

              <button
                onClick={() => void handleVerify()}
                disabled={otpInput.length !== 6 || verifying}
                className="w-full flex items-center justify-center gap-2 bg-primary text-primary-fg font-bold text-sm rounded-2xl py-3.5 disabled:opacity-60"
              >
                {verifying ? <Loader2 size={16} className="animate-spin" /> : <Check size={16} />}
                {t('profile.identity.verify_btn')}
              </button>
            </div>
          </div>
        </div>
      )}

      <StepUpOtpModal
        open={stepUpOpen}
        onClose={() => setStepUpOpen(false)}
        onVerified={() => {
          setStepUpOpen(false)
          void doInquire()
        }}
      />
    </div>
  )
}

// ─── main ──────────────────────────────────────────────────────────────────────

export default function ProfilePage() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const { user, setUser } = useAuthContext()
  const [loggingOut, setLoggingOut] = useState(false)
  const queryClient = useQueryClient()

  const { data: profile, isLoading } = useQuery<UserProfile>({
    queryKey: ['user', 'profile'],
    queryFn: () => publicApi.get<UserProfile>('/user').then(r => r.data),
    enabled: !!user,
  })

  async function handleLogout() {
    setLoggingOut(true)
    try {
      await publicApi.post('/auth/logout', {})
    } catch { /* ignore */ }
    setUser(null)
    // Clears every cached query (profile, bank-cards, ceremonies, …) so the
    // next user to log in on this tab never sees a stale cross-account value.
    queryClient.clear()
    clearCeremonyWizardStorage()
    navigate('/', { replace: true })
  }

  function invalidateProfile() {
    void queryClient.invalidateQueries({ queryKey: ['user', 'profile'] })
  }

  if (!user) return null

  // The avatar + profile-completion bar were removed with their markup; git
  // history has both if they come back.

  return (
    <div className="min-h-dvh pb-24 bg-paper" dir="rtl">
      {/* sticky header — avatar/menu on one side, owner name + join date on the other, same row */}
      <header className="sticky top-0 z-10 bg-white border-b border-gray-100 px-4 py-3 flex items-center justify-between gap-3">
        <AccountMenu />
        <div className="min-w-0 flex items-center justify-end gap-1.5 flex-wrap">
          <span className="text-sm font-bold text-gray-900 truncate">
            {profile?.full_name ?? (
              <span className="text-gray-400 text-xs font-normal">
                {t('profile.full_name_placeholder')}
              </span>
            )}
          </span>
          {profile?.created_at && (
            <span className="text-[11px] text-gray-400 flex-shrink-0">
              · {t('profile.member_since')} {toJalali(profile.created_at)}
            </span>
          )}
        </div>
      </header>

      {/* sections */}
      <main className="max-w-lg mx-auto px-4 py-5 space-y-4">
        {isLoading || !profile ? (
          <div className="flex justify-center py-12">
            <Loader2 size={28} className="text-primary animate-spin" />
          </div>
        ) : (
          <>
            <PersonalSection profile={profile} onSaved={invalidateProfile} />
            <IdentitySection profile={profile} onSaved={invalidateProfile} />
            <BankCardsSection />

            {/* Gift-history reveal card — only renders when state is blur_pre_reg or revealed */}
            <GiftHistoryRevealCard />

            {/* logout */}
            <div className="bg-white rounded-2xl shadow-sm border border-gray-100 overflow-hidden">
              <button
                onClick={() => void handleLogout()}
                disabled={loggingOut}
                className="w-full flex items-center justify-between px-5 py-4 text-red-500 hover:bg-red-50 transition-colors disabled:opacity-50"
              >
                <span className="text-sm font-medium">{t('profile.logout')}</span>
                {loggingOut ? <Loader2 size={16} className="animate-spin" /> : <LogOut size={16} />}
              </button>
            </div>
          </>
        )}
      </main>
    </div>
  )
}
