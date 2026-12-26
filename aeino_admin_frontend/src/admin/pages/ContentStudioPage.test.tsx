import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, it, expect, vi, beforeEach } from "vitest";

import type {
  CeremonyPreviewSample,
  SiteContentItem,
  SiteContentList,
} from "@shared/types/models";

// ─── module mocks (hoisted) ─────────────────────────────────────────────────

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      opts ? `${key}::${JSON.stringify(opts)}` : key,
  }),
}));

const mockGet = vi.fn();
vi.mock("@api", async () => {
  const actual = await vi.importActual<typeof import("@api")>("@api");
  return {
    ...actual,
    api: {
      get: (...args: unknown[]) => mockGet(...args),
      patch: vi.fn(),
    },
    mapBackendError: () => "mapped-error",
  };
});

import { endpoints } from "@api";
import ContentStudioPage from "./ContentStudioPage";

// ─── fixtures ────────────────────────────────────────────────────────────────

function contentItem(page: string, key: string): SiteContentItem {
  return {
    key,
    page,
    section: "main",
    context: "inline",
    is_shared: false,
    label_fa: key,
    value_fa: "متن نمونه",
    sort_order: 0,
    updated_at: "2026-08-01T00:00:00Z",
  };
}

const CONTENT: SiteContentList = {
  // `landing` first so the panel opens on a page these tests navigate away
  // from explicitly — the other three all take a ceremony code, same as
  // `ceremony`, and share its exact active-ceremony logic (no per-page
  // special-casing in the component), which the tests below confirm.
  items: [
    contentItem("landing", "landing.tagline"),
    contentItem("ceremony", "ceremony.title"),
    contentItem("ceremony_confirm", "gift.acknowledgement_text"),
    contentItem("gift_form", "gift.page_title"),
  ],
  pages: ["landing", "ceremony", "ceremony_confirm", "gift_form"],
};

const SAMPLE: CeremonyPreviewSample = {
  short_code: "AB12CD",
  display_name: "عروسی سارا",
  ceremony_type_code: "wedding",
  ceremony_type_name_fa: "عروسی",
  status: "published",
  event_date: "2026-09-01",
};

function mockApi(samples: CeremonyPreviewSample[]) {
  mockGet.mockImplementation((url: string) => {
    if (url === endpoints.content.list) return Promise.resolve(CONTENT);
    if (url === endpoints.hostCeremonies.previewSamples) return Promise.resolve({ items: samples });
    return Promise.reject(new Error(`unexpected GET ${url}`));
  });
}

function renderPage() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  return render(
    <QueryClientProvider client={client}>
      <ContentStudioPage />
    </QueryClientProvider>,
  );
}

async function openPage(pageKey: string) {
  // The nav label goes through `t(key, fallback)`, which the mocked translator
  // echoes as `key::"fallback"` — match the key up to that boundary so
  // `ceremony` doesn't also match `ceremony_confirm`'s label.
  const label = await screen.findByText(new RegExp(`^contentStudio\\.pages\\.${pageKey}($|::)`));
  const item = label.closest("li");
  await userEvent.click(item ?? label);
}

const openCeremonyPage = () => openPage("ceremony");

describe("ContentStudioPage — ceremony preview target", () => {
  beforeEach(() => {
    mockGet.mockReset();
  });

  it("frames a real ceremony from the database instead of asking for a code", async () => {
    mockApi([SAMPLE]);
    renderPage();
    await openCeremonyPage();

    await waitFor(() => {
      const frame = document.querySelector("iframe");
      expect(frame?.getAttribute("src")).toContain("/ceremony/AB12CD");
      expect(frame?.getAttribute("src")).toContain("__contentEdit=1");
    });
  });

  it("says nothing is published rather than asking for a code that cannot exist", async () => {
    mockApi([]);
    renderPage();
    await openCeremonyPage();

    await waitFor(() =>
      expect(screen.getByText("contentStudio.noCeremonyYet")).toBeInTheDocument(),
    );
    expect(document.querySelector("iframe")).toBeNull();
  });

  it("never falls back to a closed ceremony just because it is the only sample", async () => {
    // A closed ceremony would render the "gifts are closed" notice instead of
    // the page actually being edited — previewing it silently would be worse
    // than saying plainly that there is nothing active to preview.
    mockApi([{ ...SAMPLE, status: "closed" }]);
    renderPage();
    await openCeremonyPage();

    await waitFor(() =>
      expect(screen.getByText("contentStudio.noCeremonyYet")).toBeInTheDocument(),
    );
    expect(document.querySelector("iframe")).toBeNull();
  });

  it("picks the published ceremony over other samples ranked ahead of it", async () => {
    mockApi([
      { ...SAMPLE, short_code: "CLOSED1", status: "closed" },
      { ...SAMPLE, short_code: "LIVE001", status: "published" },
    ]);
    renderPage();
    await openCeremonyPage();

    await waitFor(() => {
      const frame = document.querySelector("iframe");
      expect(frame?.getAttribute("src")).toContain("/ceremony/LIVE001");
    });
  });
});

// The active-ceremony logic (`activeCeremony`/`activeCode`) is shared by every
// entry in `CEREMONY_ROUTES` — there is no per-page special-casing in the
// component — so the same behaviour proven above for `ceremony` has to hold
// for its two siblings too. One assertion per page is enough to catch a
// regression that reintroduces a page-specific branch.
describe.each([
  { page: "ceremony_confirm", path: "/ceremony/AB12CD" },
  { page: "gift_form", path: "/gift/new/AB12CD" },
])("ContentStudioPage — $page shares the ceremony page's active-ceremony logic", ({
  page,
  path,
}) => {
  beforeEach(() => {
    mockGet.mockReset();
  });

  it("frames the active ceremony", async () => {
    mockApi([SAMPLE]);
    renderPage();
    await openPage(page);

    await waitFor(() => {
      const frame = document.querySelector("iframe");
      expect(frame?.getAttribute("src")).toContain(path);
    });
  });

  it("says nothing is active rather than falling back to a closed ceremony", async () => {
    mockApi([{ ...SAMPLE, status: "closed" }]);
    renderPage();
    await openPage(page);

    await waitFor(() =>
      expect(screen.getByText("contentStudio.noCeremonyYet")).toBeInTheDocument(),
    );
    expect(document.querySelector("iframe")).toBeNull();
  });
});
