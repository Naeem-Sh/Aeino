import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, it, expect, vi, beforeEach } from "vitest";

import type { IpBlocklistItem, IpBlocklistList } from "@shared/types/models";

// ─── module mocks (hoisted) ─────────────────────────────────────────────────

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      opts ? `${key}::${JSON.stringify(opts)}` : key,
  }),
}));

const mockGet = vi.fn();
const mockPost = vi.fn();
const mockDelete = vi.fn();
const mockMapBackendError = vi.fn((..._args: unknown[]) => "mapped-error");
vi.mock("@api", async () => {
  const actual = await vi.importActual<typeof import("@api")>("@api");
  return {
    ...actual,
    api: {
      get: (...args: unknown[]) => mockGet(...args),
      post: (...args: unknown[]) => mockPost(...args),
      delete: (...args: unknown[]) => mockDelete(...args),
    },
    mapBackendError: (...args: unknown[]) => mockMapBackendError(...args),
  };
});

import { endpoints } from "@api";
import IpBlocklistPage from "./IpBlocklistPage";

// ─── fixtures ────────────────────────────────────────────────────────────────

const permanentRow: IpBlocklistItem = {
  ip: "1.2.3.4",
  reason: "spam ثبت‌نام مکرر",
  blocked_at: "2026-06-01T00:00:00Z",
  blocked_by_user_id: 1,
  expires_at: null,
};

const expiringRow: IpBlocklistItem = {
  ip: "5.6.7.8",
  reason: "brute force ورود",
  blocked_at: "2026-06-02T00:00:00Z",
  blocked_by_user_id: 1,
  expires_at: "2030-01-01T00:00:00Z",
};

function listResponse(items: IpBlocklistItem[]): IpBlocklistList {
  return { items, total: items.length, page: 1, page_size: 50 };
}

// ─── helpers ─────────────────────────────────────────────────────────────────

function makeQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: { retry: false, gcTime: 0 },
      mutations: { retry: false },
    },
  });
}

function renderIpBlocklistPage(client: QueryClient = makeQueryClient()) {
  return render(
    <QueryClientProvider client={client}>
      <IpBlocklistPage />
    </QueryClientProvider>,
  );
}

function mockListOnly(items: IpBlocklistItem[]) {
  mockGet.mockImplementation((url: string) => {
    if (url === endpoints.security.blockedIps) return Promise.resolve(listResponse(items));
    return Promise.reject(new Error(`unexpected GET ${url}`));
  });
}

async function waitForListLoaded() {
  await waitFor(() =>
    expect(mockGet).toHaveBeenCalledWith(endpoints.security.blockedIps, expect.anything()),
  );
}

// ─── tests ───────────────────────────────────────────────────────────────────

describe("IpBlocklistPage", () => {
  beforeEach(() => {
    mockGet.mockReset();
    mockPost.mockReset();
    mockDelete.mockReset();
    mockMapBackendError.mockReset().mockReturnValue("mapped-error");
  });

  it("loads and renders the blocklist, tagging permanent vs. expiring entries", async () => {
    mockListOnly([permanentRow, expiringRow]);
    renderIpBlocklistPage();

    await waitForListLoaded();

    expect(await screen.findByText("1.2.3.4")).toBeInTheDocument();
    expect(screen.getByText("5.6.7.8")).toBeInTheDocument();
    expect(screen.getByText("ipBlocklist.permanent")).toBeInTheDocument();
  });

  it("shows validation errors and does not submit when ip and reason are empty", async () => {
    mockListOnly([]);
    renderIpBlocklistPage();
    await waitForListLoaded();

    await userEvent.click(screen.getByRole("button", { name: /ipBlocklist.blockBtn/ }));

    expect(await screen.findByText("ipBlocklist.ipRequired")).toBeInTheDocument();
    expect(screen.getByText("ipBlocklist.reasonRequired")).toBeInTheDocument();
    expect(mockPost).not.toHaveBeenCalled();
  });

  it("shows a min-length error when the reason is too short", async () => {
    mockListOnly([]);
    renderIpBlocklistPage();
    await waitForListLoaded();

    await userEvent.type(screen.getByPlaceholderText("ipBlocklist.ipPlaceholder"), "9.9.9.9");
    await userEvent.type(screen.getByPlaceholderText("ipBlocklist.reasonPlaceholder"), "کم");
    await userEvent.click(screen.getByRole("button", { name: /ipBlocklist.blockBtn/ }));

    expect(await screen.findByText("ipBlocklist.reasonMinLen")).toBeInTheDocument();
    expect(mockPost).not.toHaveBeenCalled();
  });

  it("blocks a new IP with no expiry and refreshes the list", async () => {
    mockListOnly([]);
    mockPost.mockResolvedValueOnce({ ok: true });
    renderIpBlocklistPage();
    await waitForListLoaded();

    await userEvent.type(screen.getByPlaceholderText("ipBlocklist.ipPlaceholder"), "9.9.9.9");
    await userEvent.type(
      screen.getByPlaceholderText("ipBlocklist.reasonPlaceholder"),
      "تلاش مکرر برای ورود",
    );

    mockGet.mockClear();
    mockListOnly([permanentRow]);
    await userEvent.click(screen.getByRole("button", { name: /ipBlocklist.blockBtn/ }));

    await waitFor(() =>
      expect(mockPost).toHaveBeenCalledWith(endpoints.security.blockIp, {
        ip: "9.9.9.9",
        reason: "تلاش مکرر برای ورود",
        expires_at: null,
      }),
    );
    await waitFor(() =>
      expect(mockGet).toHaveBeenCalledWith(endpoints.security.blockedIps, expect.anything()),
    );
  });

  it("unblocks an IP after Popconfirm and refreshes the list", async () => {
    mockListOnly([permanentRow]);
    mockDelete.mockResolvedValueOnce({ ok: true });
    renderIpBlocklistPage();
    await waitForListLoaded();
    await screen.findByText("1.2.3.4");

    await userEvent.click(screen.getByText("ipBlocklist.unblockBtn"));
    const confirmButton = await screen.findByText("ipBlocklist.unblockOk");

    mockGet.mockClear();
    mockListOnly([]);
    await userEvent.click(confirmButton);

    await waitFor(() =>
      expect(mockDelete).toHaveBeenCalledWith(endpoints.security.blockIp, { ip: permanentRow.ip }),
    );
    await waitFor(() =>
      expect(mockGet).toHaveBeenCalledWith(endpoints.security.blockedIps, expect.anything()),
    );
  });
});
