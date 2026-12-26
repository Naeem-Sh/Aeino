import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router-dom'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { toast } from 'sonner'
import { Plus, Gift, ArrowLeft, X } from 'lucide-react'
import { publicApi } from '@api/client'
import { mapBackendError } from '@api/errors'
import { useAuthContext } from '@providers/AuthProvider'
import { formatPhoneForDisplay } from '@shared/utils/phone'
import AccountMenu from '@shared/components/AccountMenu'
import AeinoLockup from '@shared/components/AeinoLockup'
import CeremonyCodeInput from '@shared/ui/CeremonyCodeInput'
import { ceremonyCodeSchema, type CeremonyCodeForm } from '@shared/utils/ceremonyCode'

// ─── pay gift modal ───────────────────────────────────────────────────────────
//
// Same task as the public /join page, so it renders the same field and
// validates with the same schema (@shared/utils/ceremonyCode). The two used to
// disagree — this modal accepted 4 characters while a real code is 6 or 8 —
// which let a typo through here and 404'd one route later.

function PayGiftModal({ onClose }: { onClose: () => void }) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<CeremonyCodeForm>({ resolver: zodResolver(ceremonyCodeSchema), mode: 'onBlur' })

  function onSubmit({ code }: CeremonyCodeForm) {
    onClose()
    navigate(`/ceremony/${code}`)
  }

  useEffect(() => {
    document.body.style.overflow = 'hidden'
    function onKey(e: KeyboardEvent): void {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => {
      document.body.style.overflow = ''
      window.removeEventListener('keydown', onKey)
    }
  }, [onClose])

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50"
      onClick={onClose}
    >
      {/* Every other modal on this overlay pattern caps its dialog directly
          (`max-w-sm`) with the overlay padded from the outside — fine, since
          that cap is well under any page's content width. This one is meant
          to read exactly as wide as a page's content column (this page's own
          `main` above, MyGiftsPage's `main`) — `max-w-lg`, the same token
          those use. Padding the overlay first and capping the dialog after
          caps the PADDED box at 512px, so past a ~512px viewport the dialog
          ends up up to 32px wider than that column. Capping this wrapper at
          512px first and padding inside it — the same order those pages use
          (`max-w-lg` then `px-4`) — keeps the two pixel-identical at every
          width instead of only on phones. */}
      <div className="w-full max-w-lg px-4">
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="pay-gift-modal-title"
          className="bg-white rounded-3xl p-6 space-y-4"
          onClick={(e) => e.stopPropagation()}
          dir="rtl"
        >
          <div className="flex items-center justify-between">
            <h2 id="pay-gift-modal-title" className="text-base font-black text-gray-900">
              {t('dashboard.pay_gift_modal_title')}
            </h2>
            <button
              onClick={onClose}
              className="w-8 h-8 flex items-center justify-center rounded-full bg-gray-100 text-gray-500"
              aria-label={t('buttons.close')}
            >
              <X size={16} />
            </button>
          </div>
          <p className="text-xs text-gray-500">{t('dashboard.pay_gift_modal_desc')}</p>

          <form onSubmit={handleSubmit(onSubmit)} noValidate className="flex flex-col gap-3">
            <CeremonyCodeInput
              id="pay-gift-code"
              autoFocus
              {...register('code')}
              errorKey={errors.code?.message}
            />
            <button
              type="submit"
              className="w-full bg-primary text-primary-fg font-bold text-sm rounded-xl py-3 flex items-center justify-center gap-2 active:scale-[0.98] transition-transform"
            >
              <ArrowLeft size={16} />
              {t('join.submit_logged_in')}
            </button>
          </form>
        </div>
      </div>
    </div>
  )
}

// ─── profile completion form ──────────────────────────────────────────────────

const profileSchema = z.object({
  full_name: z
    .string()
    .min(3, 'full_name_too_short')
    .max(100)
    .transform((v) => v.trim()),
})
type ProfileFormData = z.infer<typeof profileSchema>

function ProfileCompletionCard() {
  const { t } = useTranslation()
  const { setUser, user } = useAuthContext()
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<ProfileFormData>({ resolver: zodResolver(profileSchema), mode: 'onBlur' })

  async function onSubmit({ full_name }: ProfileFormData) {
    try {
      const res = await publicApi.patch<{
        id: number
        phone: string
        full_name: string | null
        role: string
        kyc_status: string
        host_identity_verified_at: string | null
      }>('/auth/me', { full_name })
      setUser(res.data)
    } catch (err) {
      toast.error(mapBackendError(err, t))
    }
  }

  return (
    <div className="bg-amber-50 border border-amber-200 rounded-2xl p-5">
      <div className="flex items-start gap-3 mb-4">
        <div className="w-8 h-8 bg-amber-200 rounded-full flex items-center justify-center flex-shrink-0 mt-0.5">
          <span className="text-amber-700 text-sm font-bold">!</span>
        </div>
        <div>
          <h3 className="font-bold text-gray-900 text-sm">{t('dashboard.complete_profile_title')}</h3>
          <p className="text-xs text-gray-600 mt-0.5 leading-relaxed">
            {t('dashboard.complete_profile_desc')}
          </p>
          {user && (
            <p className="text-xs text-gray-400 mt-1 tabular-nums" dir="ltr">
              {formatPhoneForDisplay(user.phone)}
            </p>
          )}
        </div>
      </div>

      <form onSubmit={handleSubmit(onSubmit)} noValidate className="flex flex-col gap-3">
        <div>
          <label htmlFor="profile-full-name" className="sr-only">
            {t('dashboard.full_name_placeholder')}
          </label>
          <input
            id="profile-full-name"
            {...register('full_name')}
            type="text"
            autoComplete="name"
            placeholder={t('dashboard.full_name_placeholder')}
            className="w-full border-2 border-amber-200 rounded-xl px-4 py-3 text-sm focus:outline-none focus:border-primary transition-colors bg-white placeholder:text-gray-400"
          />
          {errors.full_name && (
            <p className="mt-1 text-xs text-red-500">
              {t(`errors.${errors.full_name.message}`)}
            </p>
          )}
        </div>
        <button
          type="submit"
          disabled={isSubmitting}
          className="w-full bg-primary text-primary-fg font-bold text-sm rounded-xl py-3 disabled:opacity-60 active:scale-95 transition-transform"
        >
          {isSubmitting ? '...' : t('dashboard.save_profile')}
        </button>
      </form>
    </div>
  )
}

// ─── active feature card ──────────────────────────────────────────────────────

function FeatureCard({
  icon,
  label,
  onClick,
}: {
  icon: React.ReactNode
  label: string
  onClick: () => void
}) {
  return (
    <button
      onClick={onClick}
      className="relative bg-white rounded-2xl p-5 border border-gray-100 shadow-sm cursor-pointer active:scale-95 transition-transform text-center w-full"
    >
      <div className="flex flex-col items-center gap-2">
        <div className="w-10 h-10 bg-amber-100 rounded-full flex items-center justify-center text-primary">
          {icon}
        </div>
        <span className="text-xs font-semibold text-gray-700">{label}</span>
      </div>
    </button>
  )
}

// ─── main dashboard ───────────────────────────────────────────────────────────

export default function DashboardPage() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const { user } = useAuthContext()
  const [payGiftOpen, setPayGiftOpen] = useState(false)

  if (!user) return null

  const isNameSet = Boolean(user.full_name)

  return (
    <>
    {payGiftOpen && <PayGiftModal onClose={() => setPayGiftOpen(false)} />}
    <div className="min-h-dvh pb-24 bg-paper flex flex-col" dir="rtl">
      {/* header — avatar at the right (RTL start edge), brand block (name / tagline / description) centered */}
      <header className="bg-white border-b border-gray-100 px-5 pt-4 pb-3 grid grid-cols-3 items-center">
        <AccountMenu />
        <div className="flex flex-col items-center text-center gap-0.5">
          <AeinoLockup variant="on-light" height={40} alt={t('app.name')} />
          <span className="text-[11px] font-medium text-amber-500 leading-none">{t('landing.tagline')}</span>
          <span className="text-[10px] text-gray-400 leading-snug max-w-[200px]">{t('landing.description')}</span>
        </div>
        <div />
      </header>

      {/* greeting */}
      <div className="px-5 pt-6 pb-2 max-w-lg mx-auto w-full">
        <h1 className="text-2xl font-bold text-gray-900">
          {isNameSet
            ? t('dashboard.greeting', { name: user.full_name })
            : t('dashboard.greeting_no_name')}
        </h1>
        <p className="text-base font-medium text-gray-500 mt-0.5">{t('dashboard.greeting_welcome')}</p>
        {!isNameSet && (
          <p className="text-sm text-gray-400 mt-0.5 tabular-nums" dir="ltr">
            {formatPhoneForDisplay(user.phone)}
          </p>
        )}
      </div>

      {/* body */}
      <main className="flex-1 px-5 py-4 max-w-lg mx-auto w-full flex flex-col gap-4">
        {/* Name still missing: show inline form to set it. */}
        {!isNameSet && <ProfileCompletionCard />}

        {/* feature grid */}
        <div className="grid grid-cols-2 gap-3">
          {/* Pay Gift is available to all logged-in users regardless of identity state */}
          <FeatureCard
            icon={<Gift size={20} />}
            label={t('dashboard.pay_gift_btn')}
            onClick={() => setPayGiftOpen(true)}
          />

          {/* my_ceremonies/my_profile/my_gifts/wallet all live in the AccountMenu drawer now — no need to duplicate them here regardless of unlock state */}
          <FeatureCard
            icon={<Plus size={20} />}
            label={t('dashboard.new_ceremony')}
            onClick={() => navigate('/ceremonies/new')}
          />
        </div>
      </main>
    </div>
    </>
  )
}
