import * as Popover from '@radix-ui/react-popover'
import { Info, X } from 'lucide-react'
import { useTranslation } from 'react-i18next'

interface Props {
  /** Visible link label, e.g. «سلب مسئولیت». */
  label: string
  /** Disclaimer body. Admin-editable (SYSTEM_SETTING `gift.disclaimer_text`). */
  text: string
  /**
   * Fired the first time the note is actually opened. The confirmation screen
   * uses it to unlock its acknowledgement checkbox — a guest must have seen the
   * text before they can attest to having read it.
   */
  onOpened?: () => void
}

/**
 * Inline "سلب مسئولیت" link that reveals a disclaimer note on tap.
 *
 * Tap-triggered, never hover-triggered: this renders on the public guest
 * surface which is mobile-first, and a hover tooltip is unreachable on touch.
 * Radix supplies focus return, Escape, outside-press dismissal and collision
 * flipping, so the note stays fully on screen at 375px.
 *
 * Deliberately NOT themed festive/somber — a legal notice should read the same
 * at a wedding and at a funeral, so its surface is neutral in both. That
 * neutral is plain white with near-black text: the note sits inside a white
 * page and an inverted card read as a different application. There is no style
 * setting behind these colours; they are fixed here on purpose.
 */
export default function DisclaimerPopover({ label, text, onOpened }: Props) {
  const { t } = useTranslation()

  return (
    <Popover.Root
      onOpenChange={(open) => {
        if (open) onOpened?.()
      }}
    >
      <Popover.Trigger asChild>
        <button
          type="button"
          // disclaimer-pulse (index.css): a slow color oscillation within the
          // red spectrum to draw the eye. It self-disables on somber ceremonies
          // and for prefers-reduced-motion — see the rule's comment.
          className="disclaimer-pulse inline-flex items-center gap-1 align-baseline font-bold underline underline-offset-4 decoration-dotted py-1 rounded focus:outline-none focus-visible:ring-2 focus-visible:ring-offset-1 focus-visible:ring-gray-400"
          // Fixed, not themed: on somber ceremonies --brand-primary is a dull
          // slate that made a legal link easy to miss. A legal-notice trigger
          // needs to stand out in both festive and somber contexts alike.
          style={{ color: '#B91C1C' }}
        >
          {label}
          <Info size={13} aria-hidden="true" />
        </button>
      </Popover.Trigger>

      <Popover.Portal>
        {/* Portaled out of the RTL page root, so direction is re-declared here. */}
        <Popover.Content
          dir="rtl"
          side="top"
          align="center"
          sideOffset={8}
          collisionPadding={16}
          className="z-50 w-[min(20rem,calc(100vw-2rem))] rounded-2xl border border-gray-200 bg-white p-4 shadow-xl"
        >
          <div className="mb-2 flex items-start justify-between gap-2">
            <span className="text-xs font-bold text-gray-900">{label}</span>
            <Popover.Close
              aria-label={t('buttons.close')}
              className="-mt-1 -ml-1 flex h-7 w-7 flex-shrink-0 items-center justify-center rounded-lg text-gray-400 transition-colors hover:bg-gray-100 hover:text-gray-900"
            >
              <X size={14} />
            </Popover.Close>
          </div>
          <p className="whitespace-pre-line text-xs leading-relaxed text-gray-900">{text}</p>
          {/* The arrow is a filled triangle with no border of its own, so it
              reads as a seamless continuation of the white surface. */}
          <Popover.Arrow className="fill-white" width={12} height={6} />
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  )
}
