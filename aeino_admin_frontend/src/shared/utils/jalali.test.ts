import { describe, it, expect } from "vitest";
import DateObject from "react-date-object";
import gregorian from "react-date-object/calendars/gregorian";
import persian from "react-date-object/calendars/persian";

import { dateToIso, isoToJalaliLabel, isoToLocalDate, lastNDays, toIsoDate } from "./jalali";

describe("jalali ⇄ ISO conversion", () => {
  it("keeps the day the operator actually picked", () => {
    // The regression this exists for: `toDate().toISOString().slice(0, 10)`
    // re-expresses local midnight as UTC, so anywhere east of UTC it returns
    // the previous day. Asserted against a DateObject built on the Persian
    // calendar, which is what the picker hands back.
    const picked = new DateObject({ calendar: persian, year: 1404, month: 5, day: 17 });
    const iso = toIsoDate(picked);

    const asLocal = picked.toDate();
    expect(iso).toBe(
      `${asLocal.getFullYear()}-${String(asLocal.getMonth() + 1).padStart(2, "0")}-${String(
        asLocal.getDate(),
      ).padStart(2, "0")}`,
    );
    // And it is the Gregorian day that Persian date really maps to.
    expect(iso).toBe("2025-08-08");
  });

  it("round-trips an ISO date back to the same Jalali label", () => {
    expect(isoToJalaliLabel("2025-08-08")).toBe("۱۴۰۴/۰۵/۱۷");
  });

  it("parses an ISO date at local midnight, not UTC midnight", () => {
    // `new Date("2026-03-21")` is UTC midnight — west of UTC that renders as
    // the 20th. The parts-based constructor cannot drift.
    const d = isoToLocalDate("2026-03-21");
    expect(d).not.toBeNull();
    expect(d!.getFullYear()).toBe(2026);
    expect(d!.getMonth()).toBe(2);
    expect(d!.getDate()).toBe(21);
    expect(d!.getHours()).toBe(0);
  });

  it("returns null for a missing or malformed date", () => {
    expect(isoToLocalDate(null)).toBeNull();
    expect(isoToLocalDate("")).toBeNull();
    expect(isoToLocalDate("not-a-date")).toBeNull();
    expect(isoToJalaliLabel(null)).toBe("");
  });

  it("builds an inclusive last-N-days range", () => {
    const [from, to] = lastNDays(7);
    expect(to).toBe(dateToIso(new Date()));

    // Inclusive on both ends: 7 days back from today is a 6-day offset.
    const expectedFrom = new Date();
    expectedFrom.setDate(expectedFrom.getDate() - 6);
    expect(from).toBe(dateToIso(expectedFrom));
  });

  it("agrees with the Gregorian calendar on a leap-adjacent Nowruz boundary", () => {
    // 1 Farvardin 1405 — a date where an off-by-one lands in the previous year,
    // which is the most confusing possible way for a filter to be wrong.
    const nowruz = new DateObject({ calendar: persian, year: 1405, month: 1, day: 1 });
    expect(toIsoDate(nowruz)).toBe("2026-03-21");
    expect(
      new DateObject({ date: isoToLocalDate("2026-03-21")!, calendar: gregorian })
        .convert(persian)
        .format("YYYY/MM/DD"),
    ).toBe("1405/01/01");
  });
});
