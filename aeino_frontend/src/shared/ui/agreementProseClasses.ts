/**
 * Shared prose styling for rendering server-sanitized agreement HTML
 * (nh3 allow-list, ADR 0026 / AG-1). Used by both the on-screen scroll
 * viewer (`AgreementViewer`) and the offscreen A4 PDF pages
 * (`AgreementPdfDocument`) so identical markup measures and renders
 * identically in both places — a drift here would either clip text in the
 * exported PDF or leave gaps that don't match what the host reviewed.
 */
export const AGREEMENT_PROSE_CLASSES =
  '[&_h1]:text-sm [&_h1]:font-bold [&_h1]:text-gray-900 [&_h1]:mt-3 [&_h1]:mb-1.5 ' +
  '[&_h2]:text-sm [&_h2]:font-bold [&_h2]:text-gray-900 [&_h2]:mt-3 [&_h2]:mb-1.5 ' +
  '[&_h3]:font-bold [&_h3]:text-gray-800 [&_h3]:mt-2 [&_h3]:mb-1 [&_p]:mb-2 ' +
  '[&_ul]:list-disc [&_ul]:pr-5 [&_ul]:mb-2 [&_ol]:list-decimal [&_ol]:pr-5 [&_ol]:mb-2 ' +
  '[&_li]:mb-1 [&_a]:text-primary [&_a]:underline [&_strong]:font-bold'
