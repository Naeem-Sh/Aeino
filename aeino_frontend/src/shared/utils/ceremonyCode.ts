import { z } from 'zod'

/**
 * Ceremony short-code — the single source of truth for both entry points
 * (the public /join page and the dashboard "pay a gift" modal).
 *
 * ADR 0021 § P6. The alphabet excludes O/I/L/0/1 to avoid OCR and visual
 * collisions when a guest reads the code off a printed card.
 *
 * Length is a range, not a constant: codes are minted at 6 characters and
 * retry at 8 on collision, so both lengths are legitimately in circulation.
 */
export const CEREMONY_CODE_MIN_LENGTH = 6
export const CEREMONY_CODE_MAX_LENGTH = 8
export const CEREMONY_CODE_RE = /^[A-HJ-NP-Z2-9]{6,8}$/

/** Uppercase + strip surrounding whitespace, as typed codes arrive either way. */
export function normalizeCeremonyCode(raw: string): string {
  return raw.trim().toUpperCase()
}

/**
 * Shared zod schema. Both call sites validate identically — they used to
 * disagree (4–8 vs 6–8), so a 4-character code passed the dashboard modal and
 * then 404'd on the ceremony route.
 */
export const ceremonyCodeSchema = z.object({
  code: z
    .string()
    .min(1, 'ceremony_code_required')
    .transform(normalizeCeremonyCode)
    .refine((v) => CEREMONY_CODE_RE.test(v), { message: 'ceremony_code_min' }),
})

export type CeremonyCodeForm = z.infer<typeof ceremonyCodeSchema>
