import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { App as AntdApp, ConfigProvider } from "antd";
import type { AxiosError } from "axios";
import { describe, it, expect, vi, beforeEach } from "vitest";

import type { AgreementListItem } from "@shared/types/models";

/** Mirrors the real backend shape for a structured 400 (see client.test.ts). */
function makeAxiosError(data: unknown): AxiosError {
  return {
    isAxiosError: true,
    response: { status: 400, data, statusText: "", headers: {}, config: {} },
  } as unknown as AxiosError;
}

// ─── module mocks (hoisted) ─────────────────────────────────────────────────

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      opts ? `${key}::${JSON.stringify(opts)}` : key,
  }),
}));

const mockUser = { is_super_admin: true };
vi.mock("@providers/AuthProvider", () => ({
  useAuth: () => ({ user: mockUser }),
}));

const mockGet = vi.fn();
const mockPut = vi.fn();
const mockPost = vi.fn();
vi.mock("@api", async () => {
  const actual = await vi.importActual<typeof import("@api")>("@api");
  return {
    ...actual,
    api: {
      get: (...args: unknown[]) => mockGet(...args),
      put: (...args: unknown[]) => mockPut(...args),
      post: (...args: unknown[]) => mockPost(...args),
    },
    mapBackendError: () => "mapped-error",
  };
});

import { endpoints } from "@api";
import AgreementsPage from "./AgreementsPage";

// ─── fixtures ────────────────────────────────────────────────────────────────

const draft: AgreementListItem = {
  id: 11,
  document_key: "ceremony_hosting_agreement",
  version_number: 3,
  title: "پیش‌نویس",
  original_filename: "v3.md",
  status: "draft",
  published_at: null,
  created_by_admin_id: 1,
  created_at: "2026-07-01T10:00:00Z",
};

const published: AgreementListItem = {
  id: 10,
  document_key: "ceremony_hosting_agreement",
  version_number: 2,
  title: "نسخه فعال",
  original_filename: "v2.md",
  status: "published",
  published_at: "2026-06-01T10:00:00Z",
  created_by_admin_id: 1,
  created_at: "2026-05-20T10:00:00Z",
};

// ─── helpers ─────────────────────────────────────────────────────────────────

function makeQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: { retry: false, gcTime: 0 },
      mutations: { retry: false },
    },
  });
}

/**
 * Mirrors the real provider stack from `admin/App.tsx`. `<AntdApp>` is what makes
 * `App.useApp()` return working `modal`/`message` instances — antd's *static*
 * `Modal.confirm` is a no-op under React 19, which is exactly the regression
 * these tests guard.
 */
function renderPage() {
  return render(
    <ConfigProvider direction="rtl">
      <AntdApp>
        <QueryClientProvider client={makeQueryClient()}>
          <AgreementsPage />
        </QueryClientProvider>
      </AntdApp>
    </ConfigProvider>,
  );
}

function mockList(items: AgreementListItem[]) {
  mockGet.mockImplementation((url: string) => {
    if (url === endpoints.agreement.list) return Promise.resolve(items);
    return Promise.reject(new Error(`unexpected GET ${url}`));
  });
}

/**
 * antd buttons prefix their accessible name with the icon's `aria-label`
 * ("send agreements.publish"), so match on a substring rather than the exact label.
 */
function findButton(name: string) {
  return screen.findByRole("button", { name: new RegExp(name.replace(/\./g, "\\.")) });
}

function queryButton(name: string) {
  return screen.queryByRole("button", { name: new RegExp(name.replace(/\./g, "\\.")) });
}

// ─── tests ───────────────────────────────────────────────────────────────────

describe("AgreementsPage", () => {
  beforeEach(() => {
    mockGet.mockReset();
    mockPut.mockReset();
    mockPost.mockReset();
    mockUser.is_super_admin = true;
  });

  it("opens the confirm dialog and publishes the draft when a super admin confirms", async () => {
    mockList([draft]);
    mockPut.mockResolvedValueOnce({ ...draft, status: "published" });
    renderPage();

    await userEvent.click(await findButton("agreements.publish"));

    // The confirm dialog must actually render — a dead Modal.confirm made the
    // button look inert, with no dialog and no request.
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getAllByText("agreements.publishConfirmTitle").length).toBeGreaterThan(0);

    await userEvent.click(within(dialog).getByRole("button", { name: "agreements.publish" }));

    await waitFor(() =>
      expect(mockPut).toHaveBeenCalledWith(endpoints.agreement.publish, undefined, {
        id: draft.id,
      }),
    );
  });

  it("opens the confirm dialog and archives the published version when a super admin confirms", async () => {
    mockList([published]);
    mockPut.mockResolvedValueOnce({ ...published, status: "archived" });
    renderPage();

    await userEvent.click(await findButton("agreements.archive"));

    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getAllByText("agreements.archiveConfirmTitle").length).toBeGreaterThan(0);

    await userEvent.click(within(dialog).getByRole("button", { name: "agreements.archive" }));

    await waitFor(() =>
      expect(mockPut).toHaveBeenCalledWith(endpoints.agreement.archive, undefined, {
        id: published.id,
      }),
    );
  });

  it("surfaces the exact broken fragments when the backend refuses a placeholder mistake", async () => {
    mockList([draft]);
    mockPost.mockRejectedValueOnce(
      makeAxiosError({
        detail: {
          code: "agreement.placeholder_mistake",
          details: { mistakes: ["{{تاریخ روز}}"] },
        },
      }),
    );
    renderPage();

    await userEvent.click(await findButton("agreements.composeNew"));
    const dialog = await screen.findByRole("dialog");
    await userEvent.type(
      within(dialog).getByLabelText("agreements.body"),
      "تاریخ تنظیم: {{تاریخ روز}}",
    );
    await userEvent.click(within(dialog).getByRole("button", { name: "agreements.saveDraft" }));

    // The specific offending fragment is surfaced, not a generic error string —
    // this is the whole point of intercepting agreement.placeholder_mistake
    // instead of falling through to mapBackendError.
    await screen.findByText(
      `agreements.placeholderMistakesToast::${JSON.stringify({ fragments: "{{تاریخ روز}}" })}`,
    );
    expect(screen.queryByText("mapped-error")).not.toBeInTheDocument();
  });

  it("hides publish and archive from non-super admins", async () => {
    mockUser.is_super_admin = false;
    mockList([draft, published]);
    renderPage();

    await screen.findAllByText("agreements.preview");
    expect(queryButton("agreements.publish")).toBeNull();
    expect(queryButton("agreements.archive")).toBeNull();
  });
});
