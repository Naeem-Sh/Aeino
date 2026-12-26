import type { DraftRecipient } from '@shared/types/invitation'
import { isValidIranianPhone, normalizePhone } from '@shared/utils/phone'

/** Why a staged row cannot be sent yet, decided entirely in the browser. */
export type DraftProblem = 'invalid_phone' | 'invalid_name' | 'duplicate' | 'already_added'

export interface JudgedDraft {
  draft: DraftRecipient
  problem: DraftProblem | null
}

/**
 * Client-side triage of staged rows.
 *
 * Every check here is re-run server-side — this exists so a host fixing a
 * 300-row import sees the four bad numbers *before* the round trip, next to an
 * input they can correct, rather than in a rejection list afterwards. The
 * reasons deliberately mirror the backend's `RejectReason` values so both ends
 * of the flow explain a problem with the same words.
 */
export function judgeDrafts(drafts: DraftRecipient[], existingPhones: Set<string>): JudgedDraft[] {
  const seen = new Set<string>()
  return drafts.map((draft) => {
    const phone = normalizePhone(draft.phone)
    let problem: DraftProblem | null = null
    if (draft.full_name.trim() === '') problem = 'invalid_name'
    else if (!isValidIranianPhone(draft.phone)) problem = 'invalid_phone'
    else if (seen.has(phone)) problem = 'duplicate'
    else if (existingPhones.has(phone)) problem = 'already_added'
    if (problem === null) seen.add(phone)
    return { draft, problem }
  })
}
