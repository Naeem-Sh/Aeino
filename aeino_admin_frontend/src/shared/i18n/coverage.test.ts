/**
 * Every key the panel renders must exist in the bundle i18n actually loads.
 *
 * `index.ts` loads exactly one file — `fa.json`. Nothing enforced that, and it
 * drifted: the ceremony-palette editor's 63 strings and a `buttons.*` namespace
 * were written into `src/shared/i18n/locales/`, a directory no import ever
 * reached. With `returnNull: false`, i18next answers a missing key with the key
 * itself, so the palette editor shipped rendering «theme.palette.tokens.primary»
 * where a Persian label belonged — visible on screen, invisible to tsc, eslint
 * and every other test. The same gap left the typed-identifier confirmation on
 * destructive actions showing «dangerousConfirm.noMatch» as its error text.
 *
 * Persian-only is locked (no language switcher), so there is no second bundle
 * to diff against. The comparison that matters is source-against-bundle.
 *
 * The tree is walked with `node:fs`, not `import.meta.glob`. The glob was tried
 * first and quietly returned only `src/admin/**` — it never reached
 * `src/shared/**`, where the `dangerousConfirm` gap lives. A coverage test that
 * skips half the source is worse than none, so `types` is pulled in for this
 * file alone rather than widened to all of `src` in tsconfig.
 */
/// <reference types="node" />
import { readFileSync, readdirSync, statSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, it, expect } from "vitest";

import fa from "./fa.json";

const HERE = dirname(fileURLToPath(import.meta.url));
const SRC = join(HERE, "..", "..");

function sourceFiles(dir: string): string[] {
  return readdirSync(dir).flatMap((entry: string) => {
    const full = join(dir, entry);
    if (statSync(full).isDirectory()) return sourceFiles(full);
    return /\.tsx?$/.test(entry) && !/\.test\.tsx?$/.test(entry) ? [full] : [];
  });
}

const FILES = sourceFiles(SRC);
const SOURCE = FILES.map((f) => readFileSync(f, "utf-8")).join("\n");
const INDEX_TS = readFileSync(join(HERE, "index.ts"), "utf-8");

function flatten(value: unknown, prefix = ""): string[] {
  if (typeof value !== "object" || value === null) return [prefix];
  return Object.entries(value as Record<string, unknown>).flatMap(([k, v]) =>
    flatten(v, prefix ? `${prefix}.${k}` : k),
  );
}

const BUNDLE = new Set(flatten(fa));

/** `t("a.b.c")` — a key written out in full. */
const LITERAL = /\bt\(\s*["'`]([a-zA-Z0-9_.]+)["'`]/g;
/** ``t(`a.b.${x}`)`` — only the static prefix is knowable here. */
const DYNAMIC = /\bt\(\s*`([a-zA-Z0-9_.]+)\.\$\{/g;
/** `t("x", { defaultValue: … })` — deliberately allowed to be absent. */
const WITH_DEFAULT = /\bt\(\s*["'`]([a-zA-Z0-9_.]+)["'`]\s*,\s*\{[^}]*defaultValue/g;

describe("i18n bundle coverage", () => {
  it("reads both source trees it is meant to check", () => {
    // Pinned because the first attempt at this test read only half the tree and
    // still passed everything — every assertion below is vacuous if the walk
    // misses a directory.
    expect(FILES.some((f) => f.includes(`${join("src", "admin")}`))).toBe(true);
    expect(FILES.some((f) => f.includes(`${join("src", "shared")}`))).toBe(true);
    expect(SOURCE).toContain("useTranslation");
  });

  it("has every literal key the source renders", () => {
    const used = new Set(Array.from(SOURCE.matchAll(LITERAL), (m) => m[1]!));
    // A key passed with an explicit defaultValue is allowed to be absent — that
    // is the deliberate "degrade visibly" pattern, e.g. an unknown trigger code.
    const excused = new Set(Array.from(SOURCE.matchAll(WITH_DEFAULT), (m) => m[1]!));

    const missing = [...used].filter((k) => !BUNDLE.has(k) && !excused.has(k)).sort();

    expect(missing, `keys rendered but absent from fa.json:\n  ${missing.join("\n  ")}`).toEqual([]);
  });

  it("has at least one key under every dynamic prefix the source builds", () => {
    // ``t(`theme.palette.tokens.${token}`)`` cannot be checked key-by-key, but
    // an entirely absent prefix means every one of them renders as a raw key —
    // which is exactly how the palette editor broke.
    const prefixes = new Set(Array.from(SOURCE.matchAll(DYNAMIC), (m) => m[1]!));
    const empty = [...prefixes].filter((p) => ![...BUNDLE].some((k) => k.startsWith(`${p}.`)));

    expect(empty, `dynamic prefixes with no keys in fa.json: ${empty.join(", ")}`).toEqual([]);
  });

  it("loads exactly one bundle, so there is nowhere else to write a key", () => {
    // The orphaned `locales/` directory is why this test exists. If a second
    // resource bundle is ever added on purpose, extend this test rather than
    // deleting it — the failure mode it guards is silent.
    expect(INDEX_TS.match(/^import .*\.json";$/gm)).toEqual(['import fa from "./fa.json";']);
  });
});
