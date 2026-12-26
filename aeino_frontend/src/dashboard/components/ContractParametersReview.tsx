import { useTranslation } from 'react-i18next'
import { AlertTriangle, ClipboardCheck, PencilLine } from 'lucide-react'

import type {
  ContractParameterOut,
  ContractProblemOut,
} from '@shared/types/ceremony'

interface Props {
  parameters: ContractParameterOut[]
  problems: ContractProblemOut[]
  /** Send the host back to the ceremony-info step to correct a value. */
  onEdit: () => void
}

// Section order matches the backend catalogue: the parties first, then what
// they are contracting about, then the money and the signature.
const GROUP_ORDER = ['host', 'beneficiary', 'ceremony', 'contract'] as const

/**
 * The values this host's contract will carry, laid out for checking.
 *
 * A contract states facts about a person — their national ID, the date of their
 * ceremony, the hall they booked. The host is the only one who can tell a typo
 * from the truth, and the last moment they can act on it is before they pay.
 * So the resolved parameters are shown as a plain label/value list, and any the
 * backend flagged are called out with a way back to the form that owns them.
 *
 * Renders nothing when the contract has no parameters — a fixed-text agreement
 * has nothing to check, and an empty "check your details" card is just noise.
 */
export default function ContractParametersReview({
  parameters,
  problems,
  onEdit,
}: Props) {
  const { t } = useTranslation()
  if (parameters.length === 0) return null

  const problemByPlaceholder = new Map(problems.map((p) => [p.placeholder, p]))
  const groups = GROUP_ORDER.map((group) => ({
    group,
    items: parameters.filter((p) => p.group === group),
  })).filter((g) => g.items.length > 0)

  return (
    <div className="bg-white border border-gray-100 rounded-2xl p-4 space-y-3">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-sm font-bold text-gray-800">
          <ClipboardCheck size={16} className="text-primary" />
          <span>{t('ceremony.wizard.step3.contract_params_title')}</span>
        </div>
        <button
          type="button"
          onClick={onEdit}
          className="flex items-center gap-1 text-xs font-bold text-primary active:scale-95 transition-transform"
        >
          <PencilLine size={13} />
          {t('ceremony.wizard.step3.contract_params_edit')}
        </button>
      </div>

      <p className="text-xs text-gray-400 leading-relaxed">
        {t('ceremony.wizard.step3.contract_params_hint')}
      </p>

      {problems.length > 0 && (
        <div
          role="alert"
          className="bg-red-50 border border-red-200 rounded-xl px-3 py-2.5 space-y-1.5"
        >
          <p className="flex items-center gap-1.5 text-xs font-bold text-red-700">
            <AlertTriangle size={13} />
            {t('ceremony.wizard.step3.contract_params_problem_title')}
          </p>
          <ul className="space-y-1">
            {problems.map((problem) => (
              <li key={problem.placeholder} className="text-xs text-red-700 leading-relaxed">
                {t(`ceremony.wizard.step3.contract_problem.${problem.code}`, {
                  // The backend owns the field name so it matches the contract
                  // and the admin composer word for word.
                  field: problem.label,
                  defaultValue: problem.label,
                })}
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="space-y-3">
        {groups.map(({ group, items }) => (
          <div key={group}>
            <p className="text-[11px] font-bold text-gray-400 mb-1.5">
              {t(`ceremony.wizard.step3.contract_group.${group}`, {
                defaultValue: group,
              })}
            </p>
            <dl className="space-y-1.5">
              {items.map((item) => {
                const problem = problemByPlaceholder.get(item.placeholder)
                return (
                  <div
                    key={item.placeholder}
                    className="flex items-baseline justify-between gap-3 text-sm"
                  >
                    <dt className="text-gray-500 flex-shrink-0">{item.label}</dt>
                    <dd
                      className={`text-left truncate ${
                        problem
                          ? 'text-red-600 font-semibold'
                          : 'font-semibold text-gray-800'
                      }`}
                    >
                      {/* An empty value would render as a blank row that reads
                          as "nothing to see" rather than "you left this out". */}
                      {item.value.trim() ||
                        t('ceremony.wizard.step3.contract_params_empty')}
                    </dd>
                  </div>
                )
              })}
            </dl>
          </div>
        ))}
      </div>
    </div>
  )
}
