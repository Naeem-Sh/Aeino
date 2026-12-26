import { inflateRawSync } from "node:zlib";

import { describe, it, expect } from "vitest";

import { buildAgreementDocx } from "./agreementDocx";

/**
 * The bug this guards against: the download used to be HTML in a `.doc`
 * wrapper, which Word refuses to open. So the assertions here are about the
 * *bytes* — a real OOXML package — not about how the text looks.
 */

// FileReader rather than `blob.arrayBuffer()`: jsdom's Blob does not implement
// the latter, and the writer hands back whatever Blob the environment provides.
async function bytesOf(blob: Blob): Promise<Uint8Array> {
  const buffer = await new Promise<ArrayBuffer>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result as ArrayBuffer);
    reader.onerror = () => reject(reader.error);
    reader.readAsArrayBuffer(blob);
  });
  return new Uint8Array(buffer);
}

/** Filenames inside a zip are readable straight out of the local file headers. */
function zipEntryNames(bytes: Uint8Array): string[] {
  const names: string[] = [];
  const decoder = new TextDecoder();
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  for (let i = 0; i + 30 < bytes.length; i++) {
    if (view.getUint32(i, true) !== 0x04034b50) continue;
    const nameLength = view.getUint16(i + 26, true);
    names.push(decoder.decode(bytes.subarray(i + 30, i + 30 + nameLength)));
  }
  return names;
}

/**
 * Inflate one entry by walking to its local file header. zlib stops at the end
 * of the deflate stream by itself, so the trailing bytes of the archive can be
 * handed over without first parsing the central directory.
 */
function inflateEntry(bytes: Uint8Array, entry: string): string {
  const decoder = new TextDecoder();
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  for (let i = 0; i + 30 < bytes.length; i++) {
    if (view.getUint32(i, true) !== 0x04034b50) continue;
    const nameLength = view.getUint16(i + 26, true);
    const extraLength = view.getUint16(i + 28, true);
    const name = decoder.decode(bytes.subarray(i + 30, i + 30 + nameLength));
    if (name !== entry) continue;
    const start = i + 30 + nameLength + extraLength;
    return decoder.decode(inflateRawSync(bytes.subarray(start)));
  }
  throw new Error(`entry not found: ${entry}`);
}

const SAMPLE = [
  "<h1>ماده ۱ — موضوع</h1>",
  "<p>این <strong>توافق‌نامه</strong> میان طرفین منعقد می‌شود.</p>",
  "<ul><li>بند اول</li><li>بند دوم</li></ul>",
  "<ol><li>گام یک</li><li>گام دو</li></ol>",
  "<table><thead><tr><th>شرح</th><th>مبلغ</th></tr></thead>",
  "<tbody><tr><td>کارمزد</td><td>۱۰٬۰۰۰</td></tr></tbody></table>",
  "<blockquote><p>تبصره</p></blockquote>",
  '<p><a href="https://aeino.ir">آیینو</a></p>',
].join("");

describe("buildAgreementDocx", () => {
  it("produces a real OOXML package, not HTML in disguise", async () => {
    const bytes = await bytesOf(await buildAgreementDocx(SAMPLE, "توافق‌نامه"));

    // "PK\x03\x04" — the zip magic every .docx starts with. The old file began
    // with a UTF-8 BOM followed by "<!DOCTYPE html>", which is what Office
    // blocked.
    expect(Array.from(bytes.subarray(0, 4))).toEqual([0x50, 0x4b, 0x03, 0x04]);

    const names = zipEntryNames(bytes);
    expect(names).toContain("[Content_Types].xml");
    expect(names).toContain("word/document.xml");
    expect(names).toContain("_rels/.rels");
  });

  it("carries the agreement text, its structure and its table into document.xml", async () => {
    const bytes = await bytesOf(await buildAgreementDocx(SAMPLE, "توافق‌نامهٔ میزبانی"));
    const xml = inflateEntry(bytes, "word/document.xml");

    // Text survived, in Persian, un-mangled.
    expect(xml).toContain("ماده ۱ — موضوع");
    expect(xml).toContain("توافق‌نامه");
    expect(xml).toContain("بند دوم");

    // Structure survived: a heading, a numbered item, a table, a hyperlink.
    expect(xml).toContain("Heading1");
    expect(xml).toContain("<w:numPr>");
    expect(xml).toContain("<w:tbl>");
    expect(xml).toContain("کارمزد");
    expect(xml).toContain("hyperlink");

    // Persian needs the complex-script twins of bold and size, or Word renders
    // emphasis and heading sizes as plain body text.
    expect(xml).toContain("<w:bCs");
    expect(xml).toContain("<w:rtl");
    expect(xml).toContain("<w:bidi");
  });

  it("survives an empty body without throwing", async () => {
    const bytes = await bytesOf(await buildAgreementDocx("", "خالی"));
    expect(Array.from(bytes.subarray(0, 2))).toEqual([0x50, 0x4b]);
  });

  it("embeds a data-URI image (the code+QR addendum) as a real image part, not dropped text", async () => {
    // A 1x1 transparent PNG — same shape as what AgreementAcceptedSection
    // hands this writer via QRCodeCanvas.toDataURL('image/png').
    const PNG_1X1 =
      "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=";
    const html = `<p>کد مراسم: <strong>AB12CD</strong></p><p><img src="data:image/png;base64,${PNG_1X1}" alt="QR" width="150" height="150" /></p>`;

    const bytes = await bytesOf(await buildAgreementDocx(html, "پیوست"));
    const names = zipEntryNames(bytes);

    // A real embedded image part, not the `<img>` tag silently vanishing —
    // the exact failure mode this test guards against, since collectRuns'
    // default branch (text-only) drops any element with no text content.
    expect(names.some((n) => n.startsWith("word/media/"))).toBe(true);

    const xml = inflateEntry(bytes, "word/document.xml");
    expect(xml).toContain("<w:drawing>");
    expect(xml).toContain("AB12CD");
  });
});
