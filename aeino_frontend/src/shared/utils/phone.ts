function toAsciiDigit(ch: string): string {
  const code = ch.codePointAt(0) ?? 0
  if (code >= 0x06f0 && code <= 0x06f9) return String(code - 0x06f0)
  if (code >= 0x0660 && code <= 0x0669) return String(code - 0x0660)
  return ch
}

export function normalizePhone(raw: string): string {
  const digits = raw.split('').map(toAsciiDigit).join('').replace(/\D/g, '')
  if (digits.startsWith('0098')) return '+98' + digits.slice(4)
  if (digits.startsWith('98') && digits.length === 12) return '+' + digits
  if (digits.startsWith('09') && digits.length === 11) return '+98' + digits.slice(1)
  if (digits.startsWith('9') && digits.length === 10) return '+98' + digits
  return digits
}

export function isValidIranianPhone(raw: string): boolean {
  const normalized = normalizePhone(raw)
  return /^\+989[0-9]{9}$/.test(normalized)
}

// Left-to-Right Isolate / Pop Directional Isolate — keeps digit groups in
// visual order when this string is dropped into RTL text (e.g. i18next
// interpolation into a Persian sentence), where the bidi algorithm would
// otherwise reorder the groups around the neutral separators (spaces, `***`).
const LRI = '⁦'
const PDI = '⁩'

export function formatPhoneForDisplay(e164: string): string {
  const local = e164.replace(/^\+98/, '0')
  if (local.length !== 11) return `${LRI}${e164}${PDI}`
  return `${LRI}${local.slice(0, 4)} ${local.slice(4, 7)} ${local.slice(7)}${PDI}`
}

export function maskPhone(e164: string): string {
  const local = e164.replace(/^\+98/, '0')
  return `${LRI}${local.slice(0, 4)}***${local.slice(-4)}${PDI}`
}
