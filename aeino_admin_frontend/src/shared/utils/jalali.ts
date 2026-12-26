/**
 * Jalali ⇄ ISO conversion for the admin date filters.
 *
 * The panel picks dates on a Persian calendar but every API takes an ISO
 * calendar date (`YYYY-MM-DD`), so the conversion happens in exactly one place.
 *
 * ## Why not `toDate().toISOString().slice(0, 10)`
 *
 * That is the obvious one-liner and it is wrong east of UTC. `DateObject.toDate()`
 * returns **local** midnight; `toISOString()` then re-expresses it in UTC. In
 * Tehran (UTC+03:30) local midnight is 20:30 of the *previous* day in UTC, so the
 * slice yields the day before the one the operator clicked — every range silently
 * off by one, in the direction that hides the newest row. The formatting below
 * reads the local Y/M/D components instead and never crosses a timezone.
 */
import DateObject from "react-date-object";
import gregorian from "react-date-object/calendars/gregorian";
import persian from "react-date-object/calendars/persian";
import persian_fa from "react-date-object/locales/persian_fa";

/** An inclusive `[from, to]` range of ISO calendar dates; `null` means open-ended. */
export type IsoDateRange = [string | null, string | null];

function pad2(n: number): string {
  return String(n).padStart(2, "0");
}

/** ISO calendar date (`YYYY-MM-DD`) for a JS Date, read in local time. */
export function dateToIso(d: Date): string {
  return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`;
}

/** ISO calendar date for a value the Persian calendar handed back. */
export function toIsoDate(d: DateObject): string {
  return dateToIso(d.toDate());
}

/**
 * An ISO date as a JS Date at **local** midnight.
 *
 * `new Date("2026-08-08")` parses as UTC midnight — the same off-by-one in
 * reverse — so the parts are passed to the constructor individually.
 */
export function isoToLocalDate(iso: string | null | undefined): Date | null {
  if (!iso) return null;
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso);
  if (!m) return null;
  return new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
}

/** Persian-digit Jalali label (`۱۴۰۴/۰۵/۱۷`) for an ISO date. */
export function isoToJalaliLabel(iso: string | null | undefined): string {
  const d = isoToLocalDate(iso);
  if (!d) return "";
  return new DateObject({ date: d, calendar: gregorian })
    .convert(persian, persian_fa)
    .format("YYYY/MM/DD");
}

/**
 * The picked day as a UTC **instant**, for endpoints that compare against a
 * `timestamptz` column rather than a date.
 *
 * `toISOString()` is correct here and wrong in `toIsoDate` above, which reads
 * like a contradiction until you look at what each answers. A calendar date is a
 * label — "the 17th" must stay the 17th, so re-expressing it in another zone
 * corrupts it. A range bound is a moment on the clock, and local midnight in
 * Tehran genuinely *is* 20:30Z the day before; sending that instant is what makes
 * the comparison mean "from the start of the operator's day".
 *
 * The end bound is the last millisecond of the day because the backend filters
 * with `created_at <= to_date` — passing bare midnight would silently exclude
 * everything that happened on the day the operator selected.
 */
export function isoDateToStartInstant(iso: string | null | undefined): string | undefined {
  const d = isoToLocalDate(iso);
  return d ? d.toISOString() : undefined;
}

export function isoDateToEndInstant(iso: string | null | undefined): string | undefined {
  const d = isoToLocalDate(iso);
  if (!d) return undefined;
  d.setHours(23, 59, 59, 999);
  return d.toISOString();
}

/**
 * `[from, to]` covering the last `days` days, ending today (both inclusive).
 * Used by the quick-range shortcuts on the range picker.
 */
export function lastNDays(days: number): IsoDateRange {
  const to = new Date();
  const from = new Date();
  from.setDate(from.getDate() - (days - 1));
  return [dateToIso(from), dateToIso(to)];
}

/** `[from, to]` covering the current Jalali month, up to today. */
export function currentJalaliMonth(): IsoDateRange {
  const today = new DateObject({ date: new Date(), calendar: gregorian }).convert(persian);
  const first = new DateObject(today).set("day", 1);
  return [toIsoDate(first), dateToIso(new Date())];
}

/**
 * `[from, to]` covering the whole current Jalali month, first day to last.
 *
 * The default period on the finance dashboards. It used to be the *Gregorian*
 * month, which for staff reading ۱۴۰۴ figures straddled two Jalali months and
 * never matched the month they were reporting on.
 */
export function currentJalaliMonthFull(): IsoDateRange {
  const today = new DateObject({ date: new Date(), calendar: gregorian }).convert(persian);
  const first = new DateObject(today).set("day", 1);
  // month.length is the Jalali month's own day count (29/30/31 varies), so this
  // cannot drift the way a fixed 30 would.
  const last = new DateObject(first).set("day", first.month.length);
  return [toIsoDate(first), toIsoDate(last)];
}
