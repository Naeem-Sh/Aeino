import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, it, expect, vi, beforeEach } from "vitest";

import type { SettlementAdminDetail, SettlementAdminListItem } from "@shared/types/models";

// ─── module mocks (hoisted) ─────────────────────────────────────────────────

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      opts ? `${key}::${JSON.stringify(opts)}` : key,
  }),
}));

const mockGet = vi.fn();
const mockPost = vi.fn();
const mockMapBackendError = vi.fn((..._args: unknown[]) => "mapped-error");
vi.mock("@api", async () => {
  const actual = await vi.importActual<typeof import("@api")>("@api");
  return {
    ...actual,
    api: {
      get: (...args: unknown[]) => mockGet(...args),
      post: (...args: unknown[]) => mockPost(...args),
    },
    mapBackendError: (...args: unknown[]) => mockMapBackendError(...args),
  };
});

import { endpoints } from "@api";
import SettlementAdminPage from "./SettlementAdminPage";

// ─── fixtures ────────────────────────────────────────────────────────────────

const requestedRow: SettlementAdminListItem = {
  id: 201,
  host_user_id: 1,
  host_name: "علی رضایی",
  host_phone: "09120000001",
  ceremony_id: 55,
  ceremony_title: "عروسی علی و سارا",
  status: "requested",
  amount: 5_000_000,
  iban_snapshot: "IR000000000000000000000001",
  created_at: "2026-06-01T10:00:00Z",
  paid_at: null,
  failed_at: null,
  failure_reason: null,
  admin_note: null,
  item_count: 3,
};

const processingRow: SettlementAdminListItem = {
  id: 202,
  host_user_id: 2,
  host_name: null,
  host_phone: "09120000002",
  ceremony_id: null,
  ceremony_title: null,
  status: "processing",
  amount: 1_200_000,
  iban_snapshot: "IR000000000000000000000002",
  created_at: "2026-06-02T10:00:00Z",
  paid_at: null,
  failed_at: null,
  failure_reason: null,
  admin_note: null,
  item_count: 1,
};

const paidRow: SettlementAdminListItem = {
  id: 203,
  host_user_id: 3,
  host_name: "مریم احمدی",
  host_phone: "09120000003",
  ceremony_id: 56,
  ceremony_title: "یادبود",
  status: "paid",
  amount: 800_000,
  iban_snapshot: "IR000000000000000000000003",
  created_at: "2026-06-03T10:00:00Z",
  paid_at: "2026-06-04T10:00:00Z",
  failed_at: null,
  failure_reason: null,
  admin_note: null,
  item_count: 2,
};

function listResponse(items: SettlementAdminListItem[]) {
  return { items, total: items.length, page: 1, page_size: 20 };
}

function detailFor(
  row: SettlementAdminListItem,
  extra: Partial<SettlementAdminDetail> = {},
): SettlementAdminDetail {
  return {
    id: row.id,
    host_user_id: row.host_user_id,
    host_name: row.host_name,
    host_phone: row.host_phone,
    ceremony_id: row.ceremony_id,
    ceremony_title: row.ceremony_title,
    status: row.status,
    amount: row.amount,
    iban_snapshot: row.iban_snapshot,
    bank_account_name_snapshot: null,
    processed_at: null,
    created_at: row.created_at,
    paid_at: row.paid_at,
    failed_at: row.failed_at,
    failure_reason: row.failure_reason,
    admin_note: row.admin_note,
    item_count: row.item_count,
    items: [],
    ...extra,
  };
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

function renderSettlementPage(client: QueryClient = makeQueryClient()) {
  return render(
    <QueryClientProvider client={client}>
      <SettlementAdminPage />
    </QueryClientProvider>,
  );
}

function mockListOnly(items: SettlementAdminListItem[]) {
  mockGet.mockImplementation((url: string) => {
    if (url === endpoints.settlementMgmt.list) return Promise.resolve(listResponse(items));
    return Promise.reject(new Error(`unexpected GET ${url}`));
  });
}

async function waitForListLoaded() {
  await waitFor(() =>
    expect(mockGet).toHaveBeenCalledWith(endpoints.settlementMgmt.list, expect.anything()),
  );
}

function findRowByText(text: string) {
  const rows = screen.getAllByRole("row");
  return rows.find((r) => within(r).queryByText(text));
}

// ─── tests ───────────────────────────────────────────────────────────────────

describe("SettlementAdminPage", () => {
  beforeEach(() => {
    mockGet.mockReset();
    mockPost.mockReset();
    mockMapBackendError.mockReset().mockReturnValue("mapped-error");
  });

  it("loads and renders the settlement list", async () => {
    mockListOnly([requestedRow, processingRow]);
    renderSettlementPage();

    await waitForListLoaded();

    expect(await screen.findByText("علی رضایی")).toBeInTheDocument();
    expect(screen.getByText("عروسی علی و سارا")).toBeInTheDocument();
    // wallet withdrawal (null ceremony_title) shows the fallback tag
    expect(screen.getByText("settlementMgmt.walletWithdrawal")).toBeInTheDocument();
    expect(mockGet).toHaveBeenCalledWith(endpoints.settlementMgmt.list, {
      status: undefined,
      page: 1,
      page_size: 20,
    });
  });

  it("shows the correct action buttons per status", async () => {
    mockListOnly([requestedRow, processingRow, paidRow]);
    renderSettlementPage();
    await waitForListLoaded();
    await screen.findByText("علی رضایی");

    const requestedRowEl = findRowByText("علی رضایی");
    const processingRowEl = findRowByText("09120000002");
    const paidRowEl = findRowByText("مریم احمدی");

    expect(requestedRowEl).toBeDefined();
    expect(processingRowEl).toBeDefined();
    expect(paidRowEl).toBeDefined();

    // requested: trigger + markFailed, no markPaid
    expect(within(requestedRowEl!).getByText("settlementMgmt.trigger")).toBeInTheDocument();
    expect(within(requestedRowEl!).getByText("settlementMgmt.markFailed")).toBeInTheDocument();
    expect(within(requestedRowEl!).queryByText("settlementMgmt.markPaid")).not.toBeInTheDocument();

    // processing: markPaid + markFailed, no trigger
    expect(within(processingRowEl!).getByText("settlementMgmt.markPaid")).toBeInTheDocument();
    expect(within(processingRowEl!).getByText("settlementMgmt.markFailed")).toBeInTheDocument();
    expect(within(processingRowEl!).queryByText("settlementMgmt.trigger")).not.toBeInTheDocument();

    // paid: no action buttons besides details
    expect(within(paidRowEl!).queryByText("settlementMgmt.trigger")).not.toBeInTheDocument();
    expect(within(paidRowEl!).queryByText("settlementMgmt.markPaid")).not.toBeInTheDocument();
    expect(within(paidRowEl!).queryByText("settlementMgmt.markFailed")).not.toBeInTheDocument();
  });

  it("re-queries the list with the selected status filter", async () => {
    mockListOnly([requestedRow]);
    renderSettlementPage();
    await waitForListLoaded();
    await screen.findByText("علی رضایی");

    mockGet.mockClear();
    mockListOnly([]);

    await userEvent.click(screen.getByRole("combobox"));
    const option = await screen.findByTitle("settlementMgmt.statuses.paid");
    await userEvent.click(option);

    await waitFor(() =>
      expect(mockGet).toHaveBeenCalledWith(endpoints.settlementMgmt.list, {
        status: "paid",
        page: 1,
        page_size: 20,
      }),
    );
  });

  it("opens the detail drawer with the fetched settlement detail", async () => {
    mockGet.mockImplementation((url: string) => {
      if (url === endpoints.settlementMgmt.list) return Promise.resolve(listResponse([requestedRow]));
      if (url === endpoints.settlementMgmt.detail)
        return Promise.resolve(detailFor(requestedRow, { admin_note: "یادداشت داخلی" }));
      return Promise.reject(new Error(`unexpected GET ${url}`));
    });
    renderSettlementPage();
    await waitForListLoaded();
    await screen.findByText("علی رضایی");

    await userEvent.click(screen.getByText("common.details"));

    await waitFor(() =>
      expect(mockGet).toHaveBeenCalledWith(endpoints.settlementMgmt.detail, { id: requestedRow.id }),
    );
    const drawer = await screen.findByRole("dialog");
    expect(await within(drawer).findByText("یادداشت داخلی")).toBeInTheDocument();
    expect(within(drawer).getByText(requestedRow.iban_snapshot)).toBeInTheDocument();
  });

  it("triggers a settlement after confirmation and refreshes the list", async () => {
    mockListOnly([requestedRow]);
    mockPost.mockResolvedValueOnce({ ok: true });
    renderSettlementPage();
    await waitForListLoaded();
    await screen.findByText("علی رضایی");

    await userEvent.click(screen.getByText("settlementMgmt.trigger"));

    // antd Popconfirm renders its own confirm button (no ConfigProvider locale in tests -> default "OK")
    const confirmButton = await screen.findByRole("button", { name: "OK" });

    mockGet.mockClear();
    mockListOnly([]);
    await userEvent.click(confirmButton);

    await waitFor(() =>
      expect(mockPost).toHaveBeenCalledWith(endpoints.settlementMgmt.trigger, {}, { id: requestedRow.id }),
    );
    await waitFor(() =>
      expect(mockGet).toHaveBeenCalledWith(endpoints.settlementMgmt.list, expect.anything()),
    );
  });

  it("submits mark-paid with an optional note and refreshes the list", async () => {
    mockListOnly([processingRow]);
    mockPost.mockResolvedValueOnce({ ok: true });
    renderSettlementPage();
    await waitForListLoaded();
    await screen.findByText("09120000002");

    await userEvent.click(screen.getByText("settlementMgmt.markPaid"));
    const dialog = await screen.findByRole("dialog");

    // confirm modal shows amount + IBAN so the operator verifies before releasing money
    expect(within(dialog).getByText(processingRow.iban_snapshot)).toBeInTheDocument();

    await userEvent.type(
      within(dialog).getByLabelText("settlementMgmt.markPaidNote"),
      "واریز دستی انجام شد",
    );

    mockGet.mockClear();
    mockListOnly([]);
    await userEvent.click(within(dialog).getByRole("button", { name: "settlementMgmt.markPaid" }));

    await waitFor(() =>
      expect(mockPost).toHaveBeenCalledWith(
        endpoints.settlementMgmt.markPaid,
        { note: "واریز دستی انجام شد" },
        { id: processingRow.id },
      ),
    );
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    await waitFor(() =>
      expect(mockGet).toHaveBeenCalledWith(endpoints.settlementMgmt.list, expect.anything()),
    );
  });

  it("submits mark-paid with no note as null", async () => {
    mockListOnly([processingRow]);
    mockPost.mockResolvedValueOnce({ ok: true });
    renderSettlementPage();
    await waitForListLoaded();
    await screen.findByText("09120000002");

    await userEvent.click(screen.getByText("settlementMgmt.markPaid"));
    const dialog = await screen.findByRole("dialog");
    await userEvent.click(within(dialog).getByRole("button", { name: "settlementMgmt.markPaid" }));

    await waitFor(() =>
      expect(mockPost).toHaveBeenCalledWith(
        endpoints.settlementMgmt.markPaid,
        { note: null },
        { id: processingRow.id },
      ),
    );
  });

  it("requires a mark-failed reason of at least 5 characters before submitting", async () => {
    mockListOnly([requestedRow]);
    renderSettlementPage();
    await waitForListLoaded();
    await screen.findByText("علی رضایی");

    await userEvent.click(screen.getByText("settlementMgmt.markFailed"));
    const dialog = await screen.findByRole("dialog");

    await userEvent.type(within(dialog).getByLabelText("settlementMgmt.markFailedReason"), "کم");
    await userEvent.click(within(dialog).getByRole("button", { name: "settlementMgmt.markFailed" }));

    await waitFor(() => expect(screen.getByText("settlementMgmt.minChars5")).toBeInTheDocument());
    expect(mockPost).not.toHaveBeenCalled();
  });

  it("submits mark-failed with a valid reason and refreshes the list", async () => {
    mockListOnly([requestedRow]);
    mockPost.mockResolvedValueOnce({ ok: true });
    renderSettlementPage();
    await waitForListLoaded();
    await screen.findByText("علی رضایی");

    await userEvent.click(screen.getByText("settlementMgmt.markFailed"));
    const dialog = await screen.findByRole("dialog");
    await userEvent.type(
      within(dialog).getByLabelText("settlementMgmt.markFailedReason"),
      "شبا نامعتبر بود",
    );

    mockGet.mockClear();
    mockListOnly([]);
    await userEvent.click(within(dialog).getByRole("button", { name: "settlementMgmt.markFailed" }));

    await waitFor(() =>
      expect(mockPost).toHaveBeenCalledWith(
        endpoints.settlementMgmt.markFailed,
        { reason: "شبا نامعتبر بود" },
        { id: requestedRow.id },
      ),
    );
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    await waitFor(() =>
      expect(mockGet).toHaveBeenCalledWith(endpoints.settlementMgmt.list, expect.anything()),
    );
  });
});
