import type { LucideIcon } from 'lucide-react'

interface Props {
  Icon: LucideIcon
  /** One short line naming what is missing. */
  title: string
  /** Why it's empty, or what will fill it. Optional but strongly preferred. */
  description?: string
  /** The single next action. Omit only when the user genuinely cannot act. */
  action?: { label: string; onClick: () => void }
  /** `page` centres in the viewport, `inline` sits inside a card. */
  variant?: 'page' | 'inline'
}

/**
 * The one empty state.
 *
 * Every list in the product used to invent its own: one had icon + title +
 * description + CTA, three had an icon and a grey line, one was a bare
 * `text-xs` sentence. A user hitting two of them in a row could not tell
 * whether the second screen was empty or broken.
 *
 * Rule (project UI/UX standard): never a blank screen — illustration, one
 * line, and a clear next action.
 */
export default function EmptyState({
  Icon,
  title,
  description,
  action,
  variant = 'inline',
}: Props) {
  return (
    <div
      className={`flex flex-col items-center text-center ${
        variant === 'page' ? 'py-16 px-6' : 'py-10 px-4'
      }`}
    >
      <div className="w-14 h-14 rounded-2xl bg-gray-100 flex items-center justify-center mb-3">
        <Icon size={26} strokeWidth={1.75} className="text-gray-400" />
      </div>
      <p className="text-sm font-bold text-gray-800">{title}</p>
      {description && (
        <p className="mt-1.5 text-xs text-gray-500 leading-relaxed max-w-[16rem]">{description}</p>
      )}
      {action && (
        <button
          type="button"
          onClick={action.onClick}
          className="mt-4 bg-primary text-primary-fg text-sm font-bold rounded-xl px-5 py-2.5 active:scale-[0.98] transition-transform"
        >
          {action.label}
        </button>
      )}
    </div>
  )
}
