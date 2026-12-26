import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, it, expect, vi, beforeEach } from "vitest";

import type {
  HostUserDetail,
  HostUserListItem,
  UserBankCardItem,
  UserBankCardListOut,
} from "@shared/types/models";

// ─── module mocks (hoisted) ─────────────────────────────────────────────────

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      opts ? `${key}::${JSON.stringify(opts)}` : key,
  }),
}));

const mockNavigate = vi.fn();
vi.mock("react-router-dom", async () => {
  const actual = await vi.importActual<typeof import("react-router-dom")>("react-router-dom");
  return { ...actual, useNavigate: () => mockNavigate };
});

const mockGet = vi.fn();
const mockPost = vi.fn();
const mockPut = vi.fn();
const mockMapBackendError = vi.fn((..._args: unknown[]) => "mapped-error");
vi.mock("@api", async () => {
  const actual = await vi.importActual<typeof import("@api")>("@api");
  return {
    ...actual,
    api: {
      get: (...args: unknown[]) => mockGet(...args),
      post: (...args: unknown[]) => mockPost(...args),
      put: (...args: unknown[]) => mockPut(...args),
    },
    mapBackendError: (...args: unknown[]) => mockMapBackendError(...args),
  };
});

import { endpoints } from "@api";
import HostUsersPage from "./HostUsersPage";

// ─── fixtures ────────────────────────────────────────────────────────────────

const activeUser: HostUserListItem = {
  id: 11,
  phone: "09120000011",
  full_name: "علی رضایی",
  role: "host",
  kyc_status: "verified",
  bank_verified: true,
  is_active: true,
  suspended_at: null,
  ceremony_count: 2,
  created_at: "2026-05-01T00:00:00Z",
};

const suspendedUser: HostUserListItem = {
  id: 12,
  phone: "09120000012",
  full_name: null,
  role: "host",
  kyc_status: "pending",
  bank_verified: false,
  is_active: true,
  suspended_at: "2026-06-01T00:00:00Z",
  ceremony_count: 0,
  created_at: "2026-05-02T00:00:00Z",
};

function listResponse(items: HostUserListItem[]) {
  return { items, total: items.length, page: 1, page_size: 20 };
}

function detailFor(row: HostUserListItem, extra: Partial<HostUserDetail> = {}): HostUserDetail {
  return {
    id: row.id,
    phone: row.phone,
    full_name: row.full_name,
    role: row.role,
    kyc_status: row.kyc_status,
    bank_verified: row.bank_verified,
    is_active: row.is_active,
    suspended_at: row.suspended_at,
    suspended_reason: null,
    national_id: null,
    birth_date: null,
    iban: null,
    bank_account_name: null,
    created_at: row.created_at,
    ceremony_count: row.ceremony_count,
    gift_count_as_payer: 3,
    gift_total_paid_rial: 1_500_000,
    recent_ceremonies: [],
    ...extra,
  };
}

const bankCard: UserBankCardItem = {
  bank_card_id: 501,
  card_last_4: "1234",
  sheba_masked: "IR**********0001",
  holder_name: "علی رضایی",
  is_default: true,
  verified_at: "2026-05-10T00:00:00Z",
  sheba_owner_verified_at: null,
  created_at: "2026-05-01T00:00:00Z",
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

function renderHostUsersPage(client: QueryClient = makeQueryClient()) {
  return render(
    <QueryClientProvider client={client}>
      <HostUsersPage />
    </QueryClientProvider>,
  );
}

function mockListOnly(items: HostUserListItem[]) {
  mockGet.mockImplementation((url: string) => {
    if (url === endpoints.hostUsers.search) return Promise.resolve(listResponse(items));
    return Promise.reject(new Error(`unexpected GET ${url}`));
  });
}

async function waitForListLoaded() {
  await waitFor(() => expect(mockGet).toHaveBeenCalledWith(endpoints.hostUsers.search, expect.anything()));
}

// ─── tests ───────────────────────────────────────────────────────────────────

describe("HostUsersPage", () => {
  beforeEach(() => {
    mockGet.mockReset();
    mockPost.mockReset();
    mockPut.mockReset();
    mockMapBackendError.mockReset().mockReturnValue("mapped-error");
  });

  it("loads and renders the host user search results", async () => {
    mockListOnly([activeUser, suspendedUser]);
    renderHostUsersPage();

    await waitForListLoaded();

    expect(await screen.findByText("علی رضایی")).toBeInTheDocument();
    expect(screen.getByText("09120000012")).toBeInTheDocument();
    expect(screen.getByText("hostUsers.suspended")).toBeInTheDocument();
    expect(mockGet).toHaveBeenCalledWith(endpoints.hostUsers.search, {
      q: undefined,
      page: 1,
      page_size: 20,
    });
  });

  it("searches by query and resets to page 1", async () => {
    mockListOnly([activeUser]);
    renderHostUsersPage();
    await waitForListLoaded();
    await screen.findByText("علی رضایی");

    mockGet.mockClear();
    mockListOnly([]);

    await userEvent.type(
      screen.getByPlaceholderText("hostUsers.searchPlaceholder"),
      "0912{enter}",
    );

    await waitFor(() =>
      expect(mockGet).toHaveBeenCalledWith(endpoints.hostUsers.search, {
        q: "0912",
        page: 1,
        page_size: 20,
      }),
    );
  });

  it("opens the detail drawer with fetched host detail", async () => {
    mockGet.mockImplementation((url: string) => {
      if (url === endpoints.hostUsers.search) return Promise.resolve(listResponse([activeUser]));
      if (url === endpoints.hostUsers.detail)
        return Promise.resolve(
          detailFor(activeUser, {
            national_id: "0012345678",
            recent_ceremonies: [
              { id: 90, display_name: "عروسی علی و سارا", status: "active", event_date: "2026-08-01", created_at: "2026-05-01T00:00:00Z" },
            ],
          }),
        );
      return Promise.reject(new Error(`unexpected GET ${url}`));
    });
    renderHostUsersPage();
    await waitForListLoaded();
    await screen.findByText("علی رضایی");

    await userEvent.click(screen.getByText("common.details"));

    await waitFor(() =>
      expect(mockGet).toHaveBeenCalledWith(endpoints.hostUsers.detail, { id: activeUser.id }),
    );
    const drawer = await screen.findByRole("dialog");
    expect(within(drawer).getByText("0012345678")).toBeInTheDocument();
    expect(within(drawer).getByText("عروسی علی و سارا")).toBeInTheDocument();
  });

  it("requires a suspend reason of at least 5 characters before the confirmation control appears", async () => {
    mockListOnly([activeUser]);
    renderHostUsersPage();
    await waitForListLoaded();
    await screen.findByText("علی رضایی");

    await userEvent.click(screen.getByText("hostUsers.suspend"));
    const dialog = await screen.findByRole("dialog");

    const reasonInput = within(dialog).getByRole("textbox");
    await userEvent.type(reasonInput, "کم");
    expect(within(dialog).queryByPlaceholderText(activeUser.phone)).not.toBeInTheDocument();

    await userEvent.type(reasonInput, "بود بد");
    expect(await within(dialog).findByPlaceholderText(activeUser.phone)).toBeInTheDocument();
  });

  it("gates the suspend confirmation on typing the exact phone, then submits and refreshes the list", async () => {
    mockListOnly([activeUser]);
    mockPost.mockResolvedValueOnce({ ok: true });
    renderHostUsersPage();
    await waitForListLoaded();
    await screen.findByText("علی رضایی");

    await userEvent.click(screen.getByText("hostUsers.suspend"));
    const dialog = await screen.findByRole("dialog");
    const reasonInput = within(dialog).getByRole("textbox");
    await userEvent.type(reasonInput, "تخلف در پرداخت");

    const confirmInput = await within(dialog).findByPlaceholderText(activeUser.phone);
    const confirmButton = within(dialog).getByRole("button", { name: "hostUsers.suspend" });
    expect(confirmButton).toBeDisabled();

    await userEvent.type(confirmInput, "0000");
    expect(confirmButton).toBeDisabled();

    await userEvent.clear(confirmInput);
    await userEvent.type(confirmInput, activeUser.phone);
    expect(confirmButton).toBeEnabled();

    mockGet.mockClear();
    mockListOnly([]);
    await userEvent.click(confirmButton);

    await waitFor(() =>
      expect(mockPost).toHaveBeenCalledWith(
        endpoints.hostUsers.suspend,
        { reason: "تخلف در پرداخت" },
        { id: activeUser.id },
      ),
    );
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    await waitFor(() =>
      expect(mockGet).toHaveBeenCalledWith(endpoints.hostUsers.search, expect.anything()),
    );
  });

  it("unsuspends a suspended user after Popconfirm", async () => {
    mockListOnly([suspendedUser]);
    mockPost.mockResolvedValueOnce({ ok: true });
    renderHostUsersPage();
    await waitForListLoaded();
    await screen.findByText("09120000012");

    await userEvent.click(screen.getByText("hostUsers.unsuspend"));
    const confirmButton = await screen.findByRole("button", { name: "OK" });

    mockGet.mockClear();
    mockListOnly([]);
    await userEvent.click(confirmButton);

    await waitFor(() =>
      expect(mockPost).toHaveBeenCalledWith(endpoints.hostUsers.unsuspend, {}, { id: suspendedUser.id }),
    );
    await waitFor(() =>
      expect(mockGet).toHaveBeenCalledWith(endpoints.hostUsers.search, expect.anything()),
    );
  });

  it("shows an empty state in the bank verification modal when the user has no bank cards", async () => {
    mockGet.mockImplementation((url: string) => {
      if (url === endpoints.hostUsers.search) return Promise.resolve(listResponse([activeUser]));
      if (url === endpoints.verifications.userBankCards)
        return Promise.resolve({ user_id: activeUser.id, items: [] } as UserBankCardListOut);
      return Promise.reject(new Error(`unexpected GET ${url}`));
    });
    renderHostUsersPage();
    await waitForListLoaded();
    await screen.findByText("علی رضایی");

    await userEvent.click(screen.getByText("hostUsers.verifyBank"));

    await waitFor(() =>
      expect(mockGet).toHaveBeenCalledWith(endpoints.verifications.userBankCards, {
        user_id: activeUser.id,
      }),
    );
    expect(await screen.findByText("hostUsers.bankNoCards")).toBeInTheDocument();
  });

  it("gates bank-card approval on a reason of at least 4 characters, then approves", async () => {
    mockGet.mockImplementation((url: string) => {
      if (url === endpoints.hostUsers.search) return Promise.resolve(listResponse([activeUser]));
      if (url === endpoints.verifications.userBankCards)
        return Promise.resolve({ user_id: activeUser.id, items: [bankCard] } as UserBankCardListOut);
      return Promise.reject(new Error(`unexpected GET ${url}`));
    });
    mockPut.mockResolvedValueOnce({ target_type: "bank_card", target_id: bankCard.bank_card_id, verified_at: "2026-06-01T00:00:00Z", already_verified: false });
    renderHostUsersPage();
    await waitForListLoaded();
    await screen.findByText("علی رضایی");

    await userEvent.click(screen.getByText("hostUsers.verifyBank"));
    const dialog = await screen.findByRole("dialog");
    await screen.findByText("****1234");

    // the reason field opens pre-filled with a default reason (>= 4 chars) -> starts enabled
    const approveButton = within(dialog).getByRole("button", { name: /hostUsers.bankApprove/ });
    expect(approveButton).toBeEnabled();

    const reasonInput = within(dialog).getByRole("textbox");
    await userEvent.clear(reasonInput);
    await userEvent.type(reasonInput, "کم");
    expect(approveButton).toBeDisabled();

    await userEvent.clear(reasonInput);
    await userEvent.type(reasonInput, "تایید دستی");
    expect(approveButton).toBeEnabled();

    await userEvent.click(approveButton);
    const confirmButton = await screen.findByRole("button", { name: "OK" });
    await userEvent.click(confirmButton);

    await waitFor(() =>
      expect(mockPut).toHaveBeenCalledWith(
        endpoints.verifications.approveShebaOwner,
        { reason: "تایید دستی" },
        { id: bankCard.bank_card_id },
      ),
    );
  });
});
