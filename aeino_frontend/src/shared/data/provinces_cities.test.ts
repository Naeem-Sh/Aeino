import { describe, expect, it } from "vitest";

import {
  CITY_ALIASES,
  PROVINCES_CITIES,
  canonicalCity,
  canonicalProvince,
  citiesOf,
  isValidCity,
  isValidProvince,
  listProvinces,
  normalizeName,
} from "./provinces_cities";

/**
 * The dataset is generated (see aeino_backend/scripts/gen_provinces_cities.py),
 * so these tests guard the contract the wizard relies on rather than the data
 * itself: full province coverage, capital-first ordering, and lookups that
 * tolerate the spellings stored before the dataset was regenerated.
 */
describe("provinces_cities", () => {
  it("covers all 31 provinces", () => {
    expect(listProvinces()).toHaveLength(31);
  });

  it("lists the provincial capital first", () => {
    expect(citiesOf("تهران")[0]).toBe("تهران");
    expect(citiesOf("مرکزی")[0]).toBe("اراک");
    expect(citiesOf("البرز")[0]).toBe("کرج");
  });

  it("has no province with an empty city list", () => {
    for (const [province, cities] of Object.entries(PROVINCES_CITIES)) {
      expect(cities.length, province).toBeGreaterThan(0);
    }
  });

  it("has no duplicate city within a province", () => {
    for (const [province, cities] of Object.entries(PROVINCES_CITIES)) {
      const keys = cities.map(normalizeName);
      expect(new Set(keys).size, province).toBe(keys.length);
    }
  });

  it("includes smaller towns, not just capitals", () => {
    expect(isValidCity("گیلان", "ماسوله")).toBe(true);
    expect(isValidCity("مازندران", "کلاردشت")).toBe(true);
    expect(isValidCity("فارس", "زرقان")).toBe(true);
  });

  it("resolves spellings that differ by ZWNJ, spaces or Arabic letter forms", () => {
    expect(isValidCity("تهران", "اسلام‌شهر")).toBe(true);
    expect(isValidCity("لرستان", "خرم‌آباد")).toBe(true);
    expect(canonicalCity("هرمزگان", "بندرعباس")).toBe("بندر عباس");
    expect(canonicalProvince("سيستان و بلوچستان")).toBe("سیستان و بلوچستان");
  });

  it("resolves legacy names via the alias table", () => {
    expect(canonicalCity("گیلان", "تالش")).toBe("هشتپر تالش");
    expect(canonicalCity("کهگیلویه و بویراحمد", "گچساران")).toBe("دوگنبدان");
    expect(canonicalCity("گلستان", "علی‌آباد کتول")).toBe("علی آباد");
  });

  it("never offers an alias in the dropdown", () => {
    for (const [province, mapping] of Object.entries(CITY_ALIASES)) {
      const listed = new Set(citiesOf(province).map(normalizeName));
      for (const [alias, target] of Object.entries(mapping)) {
        expect(listed.has(normalizeName(alias)), alias).toBe(false);
        expect(listed.has(normalizeName(target)), target).toBe(true);
      }
    }
  });

  it("rejects unknown provinces and cities", () => {
    expect(isValidProvince("استان_نامعتبر")).toBe(false);
    expect(isValidCity("تهران", "شهر_نامعتبر")).toBe(false);
    expect(canonicalCity("تهران", "شیراز")).toBeUndefined();
    expect(citiesOf("استان_نامعتبر")).toEqual([]);
  });
});
