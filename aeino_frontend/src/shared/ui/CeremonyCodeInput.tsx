import { forwardRef } from 'react'
import { useTranslation } from 'react-i18next'

import { CEREMONY_CODE_MAX_LENGTH } from '@shared/utils/ceremonyCode'

interface Props extends React.InputHTMLAttributes<HTMLInputElement> {
  /** i18n key suffix under `errors.*`, as produced by the shared zod schema. */
  errorKey?: string
  /** Rendered under the field when there is no error. */
  showHint?: boolean
}

/**
 * The one ceremony short-code field.
 *
 * Both entry points render this: the public /join page and the dashboard
 * "pay a gift" modal. They used to be two hand-rolled inputs with different
 * typography, different focus colours and different validation, which made the
 * same task look like two different features.
 */
const CeremonyCodeInput = forwardRef<HTMLInputElement, Props>(
  ({ errorKey, showHint = true, id = 'ceremony-code', ...rest }, ref) => {
    const { t } = useTranslation()

    return (
      <div>
        <label htmlFor={id} className="block text-sm font-medium text-gray-700 mb-1.5">
          {t('join.code_label')}
        </label>
        <input
          id={id}
          ref={ref}
          type="text"
          autoCapitalize="characters"
          autoComplete="off"
          dir="ltr"
          maxLength={CEREMONY_CODE_MAX_LENGTH}
          placeholder={t('join.code_placeholder')}
          aria-invalid={errorKey ? true : undefined}
          className="w-full border-2 border-gray-200 rounded-xl px-4 py-3 text-center text-xl font-bold tracking-widest uppercase tabular-nums focus:outline-none focus:border-primary transition-colors placeholder:normal-case placeholder:font-normal placeholder:text-base placeholder:tracking-normal"
          {...rest}
        />
        {errorKey ? (
          <p className="mt-1 text-xs text-red-500 text-center">{t(`errors.${errorKey}`)}</p>
        ) : (
          showHint && (
            <p className="mt-1.5 text-[11px] text-gray-400 text-center leading-relaxed">
              {t('join.code_hint')}
            </p>
          )
        )}
      </div>
    )
  },
)

CeremonyCodeInput.displayName = 'CeremonyCodeInput'

export default CeremonyCodeInput
