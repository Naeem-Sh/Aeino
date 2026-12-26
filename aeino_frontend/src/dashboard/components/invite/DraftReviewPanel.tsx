import { useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { AlertTriangle, Check, ChevronDown, Loader2, Trash2 } from 'lucide-react'

import type { DraftRecipient } from '@shared/types/invitation'
import { formatNumber } from '@shared/utils/format'
import type { DraftProblem, JudgedDraft } from './judgeDrafts'

// Rendering 500 editable rows at once is what makes a phone drop frames on an
// import. The ready rows are collapsed to a count by default, and expanding
// them reveals a bounded window — the problem rows, which are the ones a host
// must actually touch, are always rendered in full.
const PREVIEW_LIMIT = 50

interface Props {
  drafts: DraftRecipient[]
  judged: JudgedDraft[]
  submitting: boolean
  onChange: (key: string, patch: Partial<DraftRecipient>) => void
  onRemove: (key: string) => void
  onSubmit: () => void
  onCancel: () => void
  /** Rows dropped at parse time because the file exceeded the server cap. */
  truncated?: number
}

/**
 * The staging step between "a file was read" and "the guests were added".
 *
 * Imports are never applied blind: the host sees what was extracted, fixes what
 * the parser or their own file got wrong, and only then commits. That is also
 * what makes a wrong column guess recoverable rather than a 300-row mistake.
 */
export default function DraftReviewPanel({
  drafts,
  judged,
  submitting,
  onChange,
  onRemove,
  onSubmit,
  onCancel,
  truncated = 0,
}: Props) {
  const { t } = useTranslation()
  const [showAll, setShowAll] = useState(false)

  const problems = useMemo(() => judged.filter((j) => j.problem !== null), [judged])
  const ready = useMemo(() => judged.filter((j) => j.problem === null), [judged])
  const shown = showAll ? ready.slice(0, PREVIEW_LIMIT) : []

  if (drafts.length === 0) return null

  return (
    <section className="bg-white rounded-2xl border border-gray-100 overflow-hidden">
      <header className="px-4 py-3 border-b border-gray-100">
        <p className="text-sm font-bold text-gray-900">{t('invite.review.title')}</p>
        <p className="mt-1 text-xs text-gray-500 leading-relaxed">
          {t('invite.review.summary', {
            readyCount: formatNumber(ready.length),
            problemCount: formatNumber(problems.length),
          })}
        </p>
        {truncated > 0 && (
          <p className="mt-2 text-xs text-amber-700 bg-amber-50 border border-amber-200 rounded-xl px-3 py-2 leading-relaxed">
            {t('invite.review.truncated', { droppedCount: formatNumber(truncated) })}
          </p>
        )}
      </header>

      {problems.length > 0 && (
        <div className="px-4 py-3 space-y-3 border-b border-gray-100 bg-rose-50/40">
          <p className="flex items-center gap-1.5 text-xs font-bold text-rose-700">
            <AlertTriangle size={14} />
            {t('invite.review.fix_hint')}
          </p>
          {problems.map(({ draft, problem }) => (
            <DraftRow
              key={draft.key}
              draft={draft}
              problem={problem}
              onChange={onChange}
              onRemove={onRemove}
            />
          ))}
        </div>
      )}

      {ready.length > 0 && (
        <div className="px-4 py-3 border-b border-gray-100">
          <button
            type="button"
            onClick={() => setShowAll((v) => !v)}
            className="w-full flex items-center justify-between text-xs font-bold text-gray-600"
            aria-expanded={showAll}
          >
            <span className="flex items-center gap-1.5">
              <Check size={14} className="text-emerald-600" />
              {t('invite.review.ready_count', { readyCount: formatNumber(ready.length) })}
            </span>
            <ChevronDown
              size={16}
              className={`transition-transform ${showAll ? 'rotate-180' : ''}`}
            />
          </button>
          {showAll && (
            <ul className="mt-3 space-y-1.5">
              {shown.map(({ draft }) => (
                <li
                  key={draft.key}
                  className="flex items-center justify-between gap-3 text-xs text-gray-600 bg-gray-50 rounded-xl px-3 py-2"
                >
                  <span className="truncate">{draft.full_name}</span>
                  <span className="text-gray-400 tabular-nums shrink-0" dir="ltr">
                    {draft.phone}
                  </span>
                </li>
              ))}
              {ready.length > shown.length && (
                <li className="text-xs text-gray-400 text-center pt-1">
                  {t('invite.review.more_rows', {
                    moreCount: formatNumber(ready.length - shown.length),
                  })}
                </li>
              )}
            </ul>
          )}
        </div>
      )}

      <div className="px-4 py-3 flex items-center gap-2">
        <button
          type="button"
          onClick={onSubmit}
          disabled={submitting || ready.length === 0}
          className="flex-1 flex items-center justify-center gap-2 bg-primary text-primary-fg font-bold text-sm rounded-xl py-3 active:scale-[0.98] transition-transform disabled:opacity-40"
        >
          {submitting && <Loader2 size={16} className="animate-spin" />}
          {t('invite.review.confirm', { readyCount: formatNumber(ready.length) })}
        </button>
        <button
          type="button"
          onClick={onCancel}
          disabled={submitting}
          className="px-4 py-3 bg-gray-100 text-gray-700 font-bold text-sm rounded-xl active:scale-[0.98] transition-transform disabled:opacity-40"
        >
          {t('buttons.cancel')}
        </button>
      </div>
    </section>
  )
}

function DraftRow({
  draft,
  problem,
  onChange,
  onRemove,
}: {
  draft: DraftRecipient
  problem: DraftProblem | null
  onChange: (key: string, patch: Partial<DraftRecipient>) => void
  onRemove: (key: string) => void
}) {
  const { t } = useTranslation()
  return (
    <div className="bg-white border border-rose-200 rounded-xl p-2.5">
      <div className="flex items-center justify-between gap-2 mb-2">
        <p className="text-[11px] text-rose-700 font-bold">
          {problem ? t(`invite.problem.${problem}`) : ''}
          {draft.row !== undefined && (
            <span className="text-rose-400 font-normal">
              {' '}
              — {t('invite.review.row_label', { rowNumber: draft.row })}
            </span>
          )}
        </p>
        <button
          type="button"
          onClick={() => onRemove(draft.key)}
          className="w-7 h-7 flex items-center justify-center rounded-lg text-gray-400 hover:text-rose-600 hover:bg-rose-50"
          aria-label={t('invite.review.remove_row')}
        >
          <Trash2 size={14} />
        </button>
      </div>
      <div className="grid grid-cols-2 gap-2">
        <input
          value={draft.full_name}
          onChange={(e) => onChange(draft.key, { full_name: e.target.value })}
          placeholder={t('invite.manual.name_placeholder')}
          className="w-full bg-gray-50 border border-gray-200 rounded-lg px-2.5 py-2 text-xs focus:outline-none focus:border-primary"
        />
        <input
          value={draft.phone}
          onChange={(e) => onChange(draft.key, { phone: e.target.value })}
          placeholder={t('invite.manual.phone_placeholder')}
          inputMode="tel"
          dir="ltr"
          className="w-full bg-gray-50 border border-gray-200 rounded-lg px-2.5 py-2 text-xs text-right focus:outline-none focus:border-primary"
        />
      </div>
    </div>
  )
}
