// Browser file-download helpers.

/**
 * Trigger a browser download for an in-memory blob (e.g. a CSV export).
 * Creates a temporary object URL, clicks a hidden anchor, then revokes the URL.
 */
export function downloadBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
