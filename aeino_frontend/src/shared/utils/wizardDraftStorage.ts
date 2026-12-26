// Storage key for the ceremony-creation wizard draft (see
// @dashboard/hooks/useCeremonyWizard). Lives in @shared — not @dashboard —
// because logout also needs to clear it from the public-surface AccountMenu.
export const CEREMONY_WIZARD_STORAGE_KEY = 'aeino:ceremony_wizard:v1'

/**
 * Clears the persisted wizard draft (national IDs, host/beneficiary names,
 * location) without mounting the wizard hook — for use in logout handlers so
 * a second user on the same tab never inherits the first user's draft.
 */
export function clearCeremonyWizardStorage(): void {
  try {
    window.sessionStorage.removeItem(CEREMONY_WIZARD_STORAGE_KEY)
  } catch {
    // ignore
  }
}
