/**
 * Thin wrapper over the Contact Picker API (`navigator.contacts.select`).
 *
 * The API is deliberately narrow by design: the browser — not this code —
 * renders the picker, and the page only ever receives the entries the user
 * ticked. There is no way to enumerate the address book, and no permission is
 * persisted, so every import is an explicit, per-use choice by the host.
 *
 * Availability is narrow too: Chromium on Android, a secure context, and a
 * top-level browsing context (it throws inside an iframe). Everything else —
 * desktop, iOS Safari, Firefox — has no equivalent, which is why the invite
 * page keeps manual entry and file import as first-class siblings rather than
 * treating this as the primary path.
 */

import { normalizePhone } from './phone'

interface ContactInfo {
  name?: string[]
  tel?: string[]
  email?: string[]
}

interface ContactsManagerLike {
  select(properties: string[], options?: { multiple?: boolean }): Promise<ContactInfo[]>
  getProperties?(): Promise<string[]>
}

interface NavigatorWithContacts extends Navigator {
  contacts?: ContactsManagerLike
}

/** One address-book entry reduced to the two fields the guest list needs. */
export interface PickedContact {
  full_name: string
  /** Raw `tel` value as the device reported it — normalization happens later. */
  phone: string
}

function contactsManager(): ContactsManagerLike | null {
  if (typeof navigator === 'undefined' || typeof window === 'undefined') return null
  const nav = navigator as NavigatorWithContacts
  // `ContactsManager` on window is the documented feature-detect; `contacts` on
  // navigator alone is also present on some older builds without `select`.
  if (!nav.contacts || typeof nav.contacts.select !== 'function') return null
  if (!('ContactsManager' in window)) return null
  return nav.contacts
}

/**
 * True when this browser can show the native contact picker.
 *
 * Also requires a top-level context: inside an iframe `select()` rejects with a
 * SecurityError, and a button that always fails is worse than no button.
 */
export function isContactPickerSupported(): boolean {
  if (contactsManager() === null) return false
  if (!window.isSecureContext) return false
  return window.top === window.self
}

/** Distinguishes "the user closed the picker" from a real failure. */
export class ContactPickerCancelled extends Error {
  constructor() {
    super('contact picker dismissed')
    this.name = 'ContactPickerCancelled'
  }
}

/**
 * Open the native picker and return the chosen entries.
 *
 * MUST be called synchronously from a user gesture (a click handler) — the
 * browser rejects a `select()` that is not user-activated.
 *
 * A contact with several numbers contributes the first one that looks like an
 * Iranian mobile; if none does, its first number is returned anyway so the row
 * shows up in the preview as invalid rather than vanishing without explanation.
 */
export async function pickContacts(): Promise<PickedContact[]> {
  const manager = contactsManager()
  if (manager === null) return []

  let selected: ContactInfo[]
  try {
    selected = await manager.select(['name', 'tel'], { multiple: true })
  } catch (err) {
    // The spec rejects with AbortError when the sheet is dismissed. Chrome has
    // also been observed to resolve with [] instead, which the caller handles.
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw new ContactPickerCancelled()
    }
    throw err
  }

  return selected
    .map((contact) => {
      const tels = contact.tel ?? []
      const mobile = tels.find((tel) => /^\+989\d{9}$/.test(normalizePhone(tel)))
      const phone = mobile ?? tels[0] ?? ''
      return {
        full_name: (contact.name ?? []).join(' ').trim(),
        phone: phone.trim(),
      }
    })
    .filter((c) => c.full_name !== '' || c.phone !== '')
}
