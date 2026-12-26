import { describe, it, expect } from "vitest";

import { formatDigits, formatNumber, toLatinDigits, toPersianDigits } from "./format";
import { persianPagination } from "./pagination";

describe("digit helpers", () => {
  it("converts digits and leaves everything else alone", () => {
    expect(toPersianDigits("سند ۱۲ / 1402-05-18")).toBe("سند ۱۲ / ۱۴۰۲-۰۵-۱۸");
  });

  it("reads back Persian, Arabic-Indic and Latin alike", () => {
    expect(toLatinDigits("۱۲۳")).toBe("123");
    expect(toLatinDigits("٤٥٦")).toBe("456");
    expect(toLatinDigits("789")).toBe("789");
  });

  it("drops grouping marks and normalises the decimal mark", () => {
    // What a user pastes back out of a formatted field must survive the trip.
    expect(toLatinDigits("۱٬۲۳۴٫۵")).toBe("1234.5");
    expect(Number(toLatinDigits("۱٬۲۳۴٫۵"))).toBe(1234.5);
  });

  it("separates quantities but never identifiers", () => {
    expect(formatNumber(1234567)).toBe("۱٬۲۳۴٬۵۶۷");
    expect(formatDigits(1404)).toBe("۱۴۰۴");
  });

  it("renders an absent value as a dash rather than zero", () => {
    expect(formatNumber(null)).toBe("—");
    expect(formatDigits(undefined)).toBe("—");
    // Zero is a real figure and must survive.
    expect(formatNumber(0)).toBe("۰");
  });
});

describe("persianPagination", () => {
  it("renders page numbers in Persian and leaves the arrows alone", () => {
    const arrow = "next-arrow";
    const { itemRender } = persianPagination({ pageSize: 20 });

    expect(itemRender?.(12, "page", arrow)).toBe("۱۲");
    expect(itemRender?.(13, "next", arrow)).toBe(arrow);
  });

  it("keeps the caller's own config", () => {
    const config = persianPagination({ pageSize: 50, position: ["topLeft"] });
    expect(config.pageSize).toBe(50);
    expect(config.position).toEqual(["topLeft"]);
  });

  it("does not overwrite an itemRender the caller supplied", () => {
    const mine = () => "mine";
    expect(persianPagination({ itemRender: mine }).itemRender).toBe(mine);
  });
});
