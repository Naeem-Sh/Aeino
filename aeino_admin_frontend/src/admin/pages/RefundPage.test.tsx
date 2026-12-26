import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, it, expect, vi, beforeEach } from "vitest";

import type { RefundListItem, RefundRequestOut } from "@shared/types/models";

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
import RefundPage from "./RefundPage";

// ─── fixtures ────────────────────────────────────────────────────────────────

const pendingRow: RefundListItem = {
  id: 101,
  gift_id: 5001,
  amount_snapshot: 250000,
  status: "pending_approval",
  reason: "درخواست بازگشت به دلیل انصراف مهمان",
  requested_by_admin_id: 1,
  created_at: "2026-06-01T10:00:00Z",
  approved_at: null,
  rejected_at: null,
};

const approvedRow: RefundListItem = {
  id: 102,
  gift_id: 5002,
  amount_snapshot: 100000,
  status: "approved",
  reason: "قبلا تایید شده",
  requested_by_admin_id: 1,
  created_at: "2026-06-02T10:00:00Z",
  approved_at: "2026-06-03T10:00:00Z",
  rejected_at: null,
};

function listResponse(items: RefundListItem[]) {
  return { items, total: items.length, page: 1, page_size: 20 };
}

function detailFor(row: RefundListItem, extra: Partial<RefundRequestOut> = {}): RefundRequestOut {
  return {
    id: row.id,
    gift_id: row.gift_id,
    amount_snapshot: row.amount_snapshot,
    status: row.status,
    reason: row.reason,
    requested_by_admin_id: row.requested_by_admin_id,
    approved_by_admin_id: null,
    approved_at: row.approved_at,
    rejected_at: row.rejected_at,
    admin_note: null,
    created_at: row.created_at,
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

function renderRefundPage(client: QueryClient = makeQueryClient()) {
  return render(
    <QueryClientProvider client={client}>
      <RefundPage />
    </QueryClientProvider>,
  );
}

function mockListOnly(items: RefundListItem[]) {
  mockGet.mockImplementation((url: string) => {
    if (url === endpoints.refund.list) return Promise.resolve(listResponse(items));
    return Promise.reject(new Error(`unexpected GET ${url}`));
  });
}

async function waitForListLoaded() {
  await waitFor(() => expect(mockGet).toHaveBeenCalledWith(endpoints.refund.list, expect.anything()));
}

// ─── tests ───────────────────────────────────────────────────────────────────

describe("RefundPage", () => {
  beforeEach(() => {
    mockGet.mockReset();
    mockPost.mockReset();
    mockMapBackendError.mockReset().mockReturnValue("mapped-error");
  });

  it("loads and renders the refund list", async () => {
    mockListOnly([pendingRow, approvedRow]);
    renderRefundPage();

    await waitForListLoaded();

    expect(await screen.findByText("5001")).toBeInTheDocument();
    expect(screen.getByText("5002")).toBeInTheDocument();
    expect(mockGet).toHaveBeenCalledWith(endpoints.refund.list, {
      status: undefined,
      page: 1,
      page_size: 20,
    });
  });

  it("shows approve/reject actions only for pending_approval rows", async () => {
    mockListOnly([pendingRow, approvedRow]);
    renderRefundPage();
    await waitForListLoaded();
    await screen.findByText("5001");

    const rows = screen.getAllByRole("row");
    // rows[0] is the header row; data rows follow in source order.
    const pendingRowEl = rows.find((r) => within(r).queryByText("5001"));
    const approvedRowEl = rows.find((r) => within(r).queryByText("5002"));

    expect(pendingRowEl).toBeDefined();
    expect(approvedRowEl).toBeDefined();
    expect(within(pendingRowEl!).getByText("refund.approve")).toBeInTheDocument();
    expect(within(pendingRowEl!).getByText("refund.reject")).toBeInTheDocument();
    expect(within(approvedRowEl!).queryByText("refund.approve")).not.toBeInTheDocument();
    expect(within(approvedRowEl!).queryByText("refund.reject")).not.toBeInTheDocument();
  });

  it("re-queries the list with the selected status filter", async () => {
    mockListOnly([pendingRow]);
    renderRefundPage();
    await waitForListLoaded();
    await screen.findByText("5001");

    mockGet.mockClear();
    mockListOnly([]);

    await userEvent.click(screen.getByRole("combobox"));
    const option = await screen.findByTitle("refund.statuses.rejected");
    await userEvent.click(option);

    await waitFor(() =>
      expect(mockGet).toHaveBeenCalledWith(endpoints.refund.list, {
        status: "rejected",
        page: 1,
        page_size: 20,
      }),
    );
  });

  it("opens the detail drawer with the fetched refund detail", async () => {
    mockGet.mockImplementation((url: string) => {
      if (url === endpoints.refund.list) return Promise.resolve(listResponse([pendingRow]));
      if (url === endpoints.refund.detail)
        return Promise.resolve(detailFor(pendingRow, { admin_note: "یادداشت داخلی" }));
      return Promise.reject(new Error(`unexpected GET ${url}`));
    });
    renderRefundPage();
    await waitForListLoaded();
    await screen.findByText("5001");

    await userEvent.click(screen.getByText("common.details"));

    await waitFor(() =>
      expect(mockGet).toHaveBeenCalledWith(endpoints.refund.detail, { id: pendingRow.id }),
    );
    const drawer = await screen.findByRole("dialog");
    expect(await within(drawer).findByText("یادداشت داخلی")).toBeInTheDocument();
    expect(within(drawer).getByText(pendingRow.reason)).toBeInTheDocument();
  });

  it("submits a new refund initiation and refreshes the list on success", async () => {
    mockListOnly([]);
    mockPost.mockResolvedValueOnce(detailFor(pendingRow));
    renderRefundPage();
    await waitForListLoaded();

    await userEvent.click(screen.getByText("refund.initiate"));

    const dialog = await screen.findByRole("dialog");
    await userEvent.type(within(dialog).getByLabelText("refund.giftId"), "5001");
    await userEvent.type(within(dialog).getByLabelText("refund.reason"), "دلیل انصراف مهمان");

    mockGet.mockClear();
    mockListOnly([pendingRow]);

    await userEvent.click(within(dialog).getByRole("button", { name: "refund.initiate" }));

    await waitFor(() =>
      expect(mockPost).toHaveBeenCalledWith(
        endpoints.refund.initiate,
        { reason: "دلیل انصراف مهمان" },
        { gift_id: 5001 },
      ),
    );
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    // list invalidated -> refetched
    await waitFor(() => expect(mockGet).toHaveBeenCalledWith(endpoints.refund.list, expect.anything()));
  });

  it("shows a mapped error and keeps the modal open when initiation fails", async () => {
    mockListOnly([]);
    mockPost.mockRejectedValueOnce(new Error("boom"));
    renderRefundPage();
    await waitForListLoaded();

    await userEvent.click(screen.getByText("refund.initiate"));
    const dialog = await screen.findByRole("dialog");
    await userEvent.type(within(dialog).getByLabelText("refund.giftId"), "5001");
    await userEvent.type(within(dialog).getByLabelText("refund.reason"), "دلیل انصراف مهمان");
    await userEvent.click(within(dialog).getByRole("button", { name: "refund.initiate" }));

    await waitFor(() => expect(mockMapBackendError).toHaveBeenCalled());
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });

  it("gates the approve confirmation on typing the exact refund id, then submits", async () => {
    mockListOnly([pendingRow]);
    mockPost.mockResolvedValueOnce({ ok: true });
    renderRefundPage();
    await waitForListLoaded();
    await screen.findByText("5001");

    await userEvent.click(screen.getByText("refund.approve"));
    const dialog = await screen.findByRole("dialog");

    const confirmButton = within(dialog).getByRole("button", { name: "refund.approve" });
    expect(confirmButton).toBeDisabled();

    const confirmInput = within(dialog).getByPlaceholderText(String(pendingRow.id));
    await userEvent.type(confirmInput, "999");
    expect(confirmButton).toBeDisabled();

    await userEvent.clear(confirmInput);
    await userEvent.type(confirmInput, String(pendingRow.id));
    expect(confirmButton).toBeEnabled();

    mockGet.mockClear();
    mockListOnly([]);
    await userEvent.click(confirmButton);

    await waitFor(() =>
      expect(mockPost).toHaveBeenCalledWith(
        endpoints.refund.approve,
        { note: null },
        { id: pendingRow.id },
      ),
    );
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });

  it("requires a rejection note of at least 5 characters before submitting", async () => {
    mockListOnly([pendingRow]);
    renderRefundPage();
    await waitForListLoaded();
    await screen.findByText("5001");

    await userEvent.click(screen.getByText("refund.reject"));
    const dialog = await screen.findByRole("dialog");

    await userEvent.type(within(dialog).getByLabelText("refund.rejectNote"), "کم");
    await userEvent.click(within(dialog).getByRole("button", { name: "refund.reject" }));

    await waitFor(() => expect(screen.getByText("refund.minChars5")).toBeInTheDocument());
    expect(mockPost).not.toHaveBeenCalled();
  });

  it("submits a rejection with a valid note and refreshes the list", async () => {
    mockListOnly([pendingRow]);
    mockPost.mockResolvedValueOnce({ ok: true });
    renderRefundPage();
    await waitForListLoaded();
    await screen.findByText("5001");

    await userEvent.click(screen.getByText("refund.reject"));
    const dialog = await screen.findByRole("dialog");
    await userEvent.type(within(dialog).getByLabelText("refund.rejectNote"), "دلیل رد کافی");

    mockGet.mockClear();
    mockListOnly([]);
    await userEvent.click(within(dialog).getByRole("button", { name: "refund.reject" }));

    await waitFor(() =>
      expect(mockPost).toHaveBeenCalledWith(
        endpoints.refund.reject,
        { note: "دلیل رد کافی" },
        { id: pendingRow.id },
      ),
    );
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });
});
