import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { BookUser, Info, Loader2 } from 'lucide-react'

import type { DraftRecipient } from '@shared/types/invitation'
import {
  ContactPickerCancelled,
  isContactPickerSupported,
  pickContacts,
} from '@shared/utils/contactPicker'
import { toDrafts } from '@shared/utils/recipientImport'

interface Props {
  disabled: boolean
  onPicked: (drafts: DraftRecipient[]) => void
  onError: (message: string) => void
}

/**
 * Import guests straight from the phone's address book.
 *
 * The browser owns the picker: this code never sees a contact the host did not
 * tick, and nothing is stored between uses. Support is limited to Chromium on
 * Android over HTTPS, so on every other device the panel explains *why* the
 * button is missing and points at the two methods that do work — a greyed-out
 * button with no reason is the thing hosts file support tickets about.
 */
export default function ContactPickerPanel({ disabled, onPicked, onError }: Props) {
  const { t } = useTranslation()
  const [picking, setPicking] = useState(false)
  // Evaluated once per mount: support cannot change under a live page, and
  // calling it during render on every keystroke is wasted work.
  const [supported] = useState(isContactPickerSupported)

  async function handlePick() {
    setPicking(true)
    try {
      const contacts = await pickContacts()
      if (contacts.length === 0) return
      onPicked(toDrafts(contacts))
    } catch (err) {
      // Dismissing the sheet is a normal outcome, not an error to shout about.
      if (err instanceof ContactPickerCancelled) return
      onError(t('invite.contacts.failed'))
    } finally {
      setPicking(false)
    }
  }

  if (!supported) {
    return (
      <div className="bg-gray-50 border border-gray-200 rounded-xl p-4">
        <p className="flex items-center gap-1.5 text-xs font-bold text-gray-700 mb-1.5">
          <Info size={14} className="text-gray-400" />
          {t('invite.contacts.unsupported_title')}
        </p>
        <p className="text-xs text-gray-500 leading-relaxed">
          {t('invite.contacts.unsupported_body')}
        </p>
      </div>
    )
  }

  return (
    <div className="space-y-3">
      <p className="text-xs text-gray-500 leading-relaxed">{t('invite.contacts.hint')}</p>
      <button
        type="button"
        onClick={() => void handlePick()}
        disabled={disabled || picking}
        className="w-full flex items-center justify-center gap-2 bg-primary text-primary-fg font-bold text-sm rounded-xl py-3 active:scale-[0.98] transition-transform disabled:opacity-40"
      >
        {picking ? <Loader2 size={16} className="animate-spin" /> : <BookUser size={16} />}
        {t('invite.contacts.open')}
      </button>
      <p className="text-[11px] text-gray-400 leading-relaxed">
        {t('invite.contacts.privacy_note')}
      </p>
    </div>
  )
}
