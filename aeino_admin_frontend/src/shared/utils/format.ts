// Display formatters — currency, dates, percentages, digits.

const TZ = "Asia/Tehran";

const PERSIAN_DIGITS = "۰۱۲۳۴۵۶۷۸۹";
/** Persian thousands separator (U+066C) — what `Intl` with `fa-IR` emits. */
export const PERSIAN_GROUP_SEP = "٬";
/** Persian decimal separator (U+066B). */
export const PERSIAN_DECIMAL_SEP = "٫";

/** «1402» → «۱۴۰۲». Digits only; every other character is left alone. */
export function toPersianDigits(input: string | number): string {
  return String(input).replace(/[0-9]/g, (d) => PERSIAN_DIGITS[Number(d)]!);
}

/**
 * The inverse, tolerant of everything a Persian keyboard can produce: Persian
 * digits (۰-۹), the Arabic-Indic ones an Arabic layout emits (٠-٩), and both
 * separators. Grouping marks are dropped, the decimal mark becomes a dot — so
 * the result is always something `Number()` accepts.
 */
export function toLatinDigits(input: string): string {
  return input
    .replace(/[۰-۹]/g, (d) => String(d.charCodeAt(0) - 0x06f0))
    .replace(/[٠-٩]/g, (d) => String(d.charCodeAt(0) - 0x0660))
    .replace(new RegExp(`[${PERSIAN_GROUP_SEP},،]`, "g"), "")
    .replace(new RegExp(PERSIAN_DECIMAL_SEP, "g"), ".");
}

/**
 * Persian digits with **no** grouping — for numbers that are identifiers, not
 * quantities: row ids, document numbers, years, page numbers. «۱۴۰۲», never
 * «۱٬۴۰۲»; a separator inside an id reads as a different id.
 */
export function formatDigits(value: number | string | null | undefined): string {
  if (value === null || value === undefined || value === "") return "—";
  return toPersianDigits(value);
}

export function formatRial(value: number | string | null | undefined): string {
  if (value === null || value === undefined || value === "") return "—";
  const n = typeof value === "string" ? Number(value) : value;
  if (Number.isNaN(n)) return "—";
  return new Intl.NumberFormat("fa-IR").format(n) + " ریال";
}

export function formatNumber(value: number | string | null | undefined): string {
  if (value === null || value === undefined || value === "") return "—";
  const n = typeof value === "string" ? Number(value) : value;
  if (Number.isNaN(n)) return "—";
  return new Intl.NumberFormat("fa-IR").format(n);
}

/**
 * A ratio already expressed in percent (5.0 → «۵٪»).
 *
 * Trailing zeros are dropped to two decimals so a table column of rates stays
 * scannable — «۵٪» beside «۴٫۷۵٪» rather than «۵٫۰۰٪».
 */
export function formatPercent(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return (
    new Intl.NumberFormat("fa-IR", { maximumFractionDigits: 2 }).format(value) + "٪"
  );
}

export function formatJalaliDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleDateString("fa-IR", {
      timeZone: TZ,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
    });
  } catch {
    return iso;
  }
}

export function formatJalaliDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  try {
    const d = new Date(iso);
    const date = d.toLocaleDateString("fa-IR", {
      timeZone: TZ,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
    });
    const time = d.toLocaleTimeString("fa-IR", {
      timeZone: TZ,
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    });
    return `${date} ${time}`;
  } catch {
    return iso;
  }
}

export function statusColor(status: string): string {
  switch (status) {
    case "draft":
      return "default";
    case "confirmed":
      return "blue";
    case "posted":
      return "green";
    case "active":
      return "green";
    case "inactive":
      return "red";
    default:
      return "default";
  }
}

export function httpStatusColor(code: number): string {
  if (code >= 500) return "magenta";
  if (code >= 400) return "red";
  if (code >= 300) return "blue";
  if (code >= 200) return "green";
  return "default";
}

// ─── amount in words ──────────────────────────────────────────────────────────
// Duplicated from aeino_frontend by design: the two projects share no code
// (ADR 0012). Keep the two copies in step if either changes.

const PERSIAN_ONES = [
  "", "یک", "دو", "سه", "چهار", "پنج", "شش", "هفت", "هشت", "نه",
  "ده", "یازده", "دوازده", "سیزده", "چهارده", "پانزده", "شانزده", "هفده", "هجده", "نوزده",
];
const PERSIAN_TENS = ["", "", "بیست", "سی", "چهل", "پنجاه", "شصت", "هفتاد", "هشتاد", "نود"];
const PERSIAN_HUNDREDS = [
  "", "صد", "دویست", "سیصد", "چهارصد", "پانصد", "ششصد", "هفتصد", "هشتصد", "نهصد",
];
const PERSIAN_SCALES = ["", "هزار", "میلیون", "میلیارد", "بیلیون", "بیلیارد"];

function threeDigitsToPersianWords(num: number): string {
  if (num === 0) return "";
  const hundred = Math.floor(num / 100);
  const remainder = num % 100;
  const tens = Math.floor(remainder / 10);
  const ones = remainder % 10;
  const parts: string[] = [];
  if (hundred > 0) parts.push(PERSIAN_HUNDREDS[hundred] ?? "");
  if (remainder >= 20) {
    if (tens > 0) parts.push(PERSIAN_TENS[tens] ?? "");
    if (ones > 0) parts.push(PERSIAN_ONES[ones] ?? "");
  } else if (remainder > 0) {
    parts.push(PERSIAN_ONES[remainder] ?? "");
  }
  return parts.join(" و ");
}

/** Spell out a non-negative integer in Persian, e.g. `500000` → «پانصد هزار». */
export function numberToPersianWords(value: number): string {
  const n = Math.floor(Math.abs(value));
  if (n === 0) return "صفر";
  const groups: number[] = [];
  let rest = n;
  while (rest > 0) {
    groups.push(rest % 1000);
    rest = Math.floor(rest / 1000);
  }
  const parts: string[] = [];
  for (let i = groups.length - 1; i >= 0; i--) {
    const group = groups[i];
    if (!group) continue;
    const words = threeDigitsToPersianWords(group);
    const scale = PERSIAN_SCALES[i];
    parts.push(scale ? `${words} ${scale}` : words);
  }
  return parts.join(" و ");
}

/**
 * A rial amount as its Toman equivalent spelled out, e.g. `5000000` →
 * «پانصد هزار تومان». Empty for a non-positive/invalid input so callers can
 * skip rendering. Admin figures are quoted in Rial; this is the cross-check
 * that tells ۵٬۰۰۰٬۰۰۰ from ۵۰٬۰۰۰٬۰۰۰ without counting digits.
 */
export function formatTomanInWords(value: number | string | null | undefined): string {
  const n = typeof value === "string" ? Number(value) : value;
  if (n === null || n === undefined || !Number.isFinite(n) || n <= 0) return "";
  return `${numberToPersianWords(Math.floor(n / 10))} تومان`;
}
