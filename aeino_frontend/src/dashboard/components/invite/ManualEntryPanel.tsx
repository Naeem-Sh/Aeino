import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { useTranslation } from 'react-i18next'
import { Loader2, UserPlus } from 'lucide-react'
import { z } from 'zod'

import { isValidIranianPhone } from '@shared/utils/phone'

const manualSchema = z.object({
  full_name: z
    .string()
    .transform((v) => v.trim())
    .pipe(z.string().min(2, 'invite.name_too_short').max(100, 'invite.name_too_long')),
  phone: z
    .string()
    .transform((v) => v.trim())
    .refine(isValidIranianPhone, 'invite.phone_invalid'),
})

export type ManualForm = z.infer<typeof manualSchema>

interface Props {
  disabled: boolean
  submitting: boolean
  onAdd: (values: ManualForm) => Promise<boolean>
}

/**
 * One guest at a time.
 *
 * The path a host takes for the handful of people they remember after the
 * import — so it stays on screen with the list rather than behind a modal, and
 * clears itself on success to invite the next entry.
 */
export default function ManualEntryPanel({ disabled, submitting, onAdd }: Props) {
  const { t } = useTranslation()
  const {
    register,
    handleSubmit,
    reset,
    setFocus,
    formState: { errors },
  } = useForm<ManualForm>({
    resolver: zodResolver(manualSchema),
    defaultValues: { full_name: '', phone: '' },
    mode: 'onBlur',
  })

  async function submit(values: ManualForm) {
    const ok = await onAdd(values)
    if (ok) {
      reset()
      setFocus('full_name')
    }
  }

  return (
    <form onSubmit={handleSubmit(submit)} noValidate className="space-y-3">
      <div>
        <label
          htmlFor="invite-manual-name"
          className="block text-xs font-medium text-gray-400 mb-1"
        >
          {t('invite.manual.name_label')}
        </label>
        <input
          id="invite-manual-name"
          {...register('full_name')}
          type="text"
          disabled={disabled}
          placeholder={t('invite.manual.name_placeholder')}
          className="w-full bg-white border border-gray-200 rounded-xl px-4 py-3 text-sm focus:outline-none focus:border-primary transition-colors disabled:bg-gray-50"
        />
        {errors.full_name && (
          <p className="mt-1 text-xs text-red-500">{t(`errors.${errors.full_name.message}`)}</p>
        )}
      </div>

      <div>
        <label
          htmlFor="invite-manual-phone"
          className="block text-xs font-medium text-gray-400 mb-1"
        >
          {t('invite.manual.phone_label')}
        </label>
        <input
          id="invite-manual-phone"
          {...register('phone')}
          type="tel"
          inputMode="tel"
          dir="ltr"
          disabled={disabled}
          placeholder={t('invite.manual.phone_placeholder')}
          className="w-full bg-white border border-gray-200 rounded-xl px-4 py-3 text-sm text-right focus:outline-none focus:border-primary transition-colors disabled:bg-gray-50"
        />
        {errors.phone && (
          <p className="mt-1 text-xs text-red-500">{t(`errors.${errors.phone.message}`)}</p>
        )}
      </div>

      <button
        type="submit"
        disabled={disabled || submitting}
        className="w-full flex items-center justify-center gap-2 bg-primary text-primary-fg font-bold text-sm rounded-xl py-3 active:scale-[0.98] transition-transform disabled:opacity-40"
      >
        {submitting ? <Loader2 size={16} className="animate-spin" /> : <UserPlus size={16} />}
        {t('invite.manual.submit')}
      </button>
    </form>
  )
}
