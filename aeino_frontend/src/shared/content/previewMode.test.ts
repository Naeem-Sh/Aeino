import { beforeEach, describe, expect, it, vi } from "vitest";

/**
 * The flag is latched at module load (see previewMode.ts), so each case has to
 * set the URL first and then import a fresh copy of the module.
 */
async function loadWithSearch(search: string) {
  vi.resetModules();
  window.history.replaceState({}, "", `/ceremony/AB12CD${search}`);
  return import("./previewMode");
}

describe("content preview mode", () => {
  beforeEach(() => {
    window.history.replaceState({}, "", "/");
  });

  it("is off for an ordinary visitor", async () => {
    const m = await loadWithSearch("");
    expect(m.isContentEditMode()).toBe(false);
    expect(m.contentParentOrigin()).toBeNull();
  });

  it("is on when the Studio framed the page", async () => {
    const m = await loadWithSearch("?__contentEdit=1&__contentParent=https%3A%2F%2Fadmin.aeino.ir");
    expect(m.isContentEditMode()).toBe(true);
    expect(m.contentParentOrigin()).toBe("https://admin.aeino.ir");
  });

  it("stays on after the framed page navigates away from the params", async () => {
    // A button inside the frame navigates client-side and drops the query
    // string. Preview mode must survive that — otherwise the editor dies the
    // first time the operator clicks anything on the page they are editing.
    const m = await loadWithSearch("?__contentEdit=1");
    window.history.replaceState({}, "", "/gift/new/AB12CD");
    expect(m.isContentEditMode()).toBe(true);
  });

  it("reports no parent origin when the param is not a URL", async () => {
    // Fails closed: the overlay then keeps its permissive fallback rather than
    // addressing a window it cannot name.
    const m = await loadWithSearch("?__contentEdit=1&__contentParent=not-a-url");
    expect(m.isContentEditMode()).toBe(true);
    expect(m.contentParentOrigin()).toBeNull();
  });
});
