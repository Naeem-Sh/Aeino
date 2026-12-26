/**
 * Validation helpers mirrored from aeino_backend/operations/auth/utils.py.
 *
 * Keep in sync with the backend versions — these are used for instant
 * client-side validation before the wizard hits the server. The server is
 * the source of truth; client checks are a UX optimization only.
 */

function toAsciiDigit(ch: string): string {
  const code = ch.codePointAt(0) ?? 0
  if (code >= 0x06f0 && code <= 0x06f9) return String(code - 0x06f0)
  if (code >= 0x0660 && code <= 0x0669) return String(code - 0x0660)
  return ch
}

export function normalizeDigits(raw: string): string {
  return raw.split('').map(toAsciiDigit).join('').replace(/\D/g, '')
}

export function isValidIranianNationalId(nid: string): boolean {
  if (typeof nid !== 'string' || nid.length !== 10 || !/^\d{10}$/.test(nid)) return false
  if (new Set(nid).size === 1) return false
  const digits = nid.split('').map(Number) as number[]
  const control = digits[9] ?? -1
  let weighted = 0
  for (let i = 0; i < 9; i++) {
    weighted += (digits[i] ?? 0) * (10 - i)
  }
  const remainder = weighted % 11
  const expected = remainder < 2 ? remainder : 11 - remainder
  return control === expected
}

export function isValidCardPan(pan: string): boolean {
  if (typeof pan !== 'string' || pan.length !== 16 || !/^\d{16}$/.test(pan)) return false
  const digits = pan.split('').map(Number) as number[]
  let sum = 0
  for (let i = 0; i < 16; i++) {
    const fromRight = 15 - i
    let d = digits[fromRight] ?? 0
    if (i % 2 === 1) {
      d *= 2
      if (d > 9) d -= 9
    }
    sum += d
  }
  return sum % 10 === 0
}

export function isValidIbanIr(iban: string): boolean {
  if (typeof iban !== 'string' || iban.length !== 26 || !iban.startsWith('IR')) return false
  const body = iban.slice(4)
  if (!/^\d{22}$/.test(body)) return false
  const rotated = body + '1827' + iban.slice(2, 4)
  let remainder = 0
  for (const ch of rotated) {
    const d = ch.charCodeAt(0) - 48
    remainder = (remainder * 10 + d) % 97
  }
  return remainder === 1
}

export function ageInYears(birthIso: string, today: Date = new Date()): number {
  const [y, m, d] = birthIso.split('-').map(Number) as [number, number, number]
  const t = today
  let years = t.getFullYear() - y
  const tm = t.getMonth() + 1
  const td = t.getDate()
  if (tm < m || (tm === m && td < d)) years -= 1
  return years
}
