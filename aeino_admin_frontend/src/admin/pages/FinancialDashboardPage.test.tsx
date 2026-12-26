import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, it, expect, vi, beforeEach } from "vitest";

// ─── module mocks (hoisted) ─────────────────────────────────────────────────

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      opts ? `${key}::${JSON.stringify(opts)}` : key,
  }),
}));

const mockGet = vi.fn();
const mockMapBackendError = vi.fn((..._args: unknown[]) => "mapped-error");
vi.mock("@api", async () => {
  const actual = await vi.importActual<typeof import("@api")>("@api");
  return {
    ...actual,
    api: {
      get: (...args: unknown[]) => mockGet(...args),
    },
    mapBackendError: (...args: unknown[]) => mockMapBackendError(...args),
  };
});

import { endpoints } from "@api";
import FinancialDashboardPage from "./FinancialDashboardPage";

// ─── fixtures ────────────────────────────────────────────────────────────────

const revenueSummary = {
  from_date: "2026-06-01",
  to_date: "2026-06-30",
  setup_fee_total: 5_000_000,
  gift_commission_total: 3_000_000,
  invitation_fee_total: 620_000,
  period_gift_count: 12,
  period_ceremony_count: 3,
};

const ceremonyRevenue = {
  from_date: "2026-06-01",
  to_date: "2026-06-30",
  items: [
    {
      ceremony_id: 7,
      ceremony_title: "عروسی علی و سارا",
      ceremony_short_code: "AB12CD",
      ceremony_type_name_fa: "عروسی",
      host_name: "علی محمدی",
      host_phone: "+989120000001",
      event_date: "2026-06-10",
      status: "published",
      paid_gift_count: 8,
      gift_amount_total: 40_000_000,
      avg_gift_amount: 5_000_000,
      setup_fee_amount: 2_000_000,
      gift_commission_amount: 2_000_000,
      invitation_fee_amount: 620_000,
      invitation_order_count: 2,
      total_revenue: 4_620_000,
      effective_commission_rate: 5,
      revenue_share_pct: 50,
      refunded_gift_count: 1,
      refunded_commission_amount: 250_000,
      last_revenue_at: "2026-06-12T09:00:00Z",
    },
    {
      ceremony_id: 8,
      ceremony_title: "ترحیم شادروان رضایی",
      ceremony_short_code: "EF34GH",
      ceremony_type_name_fa: "ترحیم",
      host_name: "مریم رضایی",
      host_phone: "+989120000002",
      event_date: "2026-06-20",
      status: "closed",
      paid_gift_count: 0,
      gift_amount_total: 0,
      avg_gift_amount: 0,
      setup_fee_amount: 2_000_000,
      gift_commission_amount: 0,
      invitation_fee_amount: 0,
      invitation_order_count: 0,
      total_revenue: 2_000_000,
      effective_commission_rate: null,
      revenue_share_pct: 25,
      refunded_gift_count: 0,
      refunded_commission_amount: 0,
      last_revenue_at: "2026-06-02T09:00:00Z",
    },
  ],
  total: 2,
  setup_fee_total: 5_000_000,
  gift_commission_total: 3_000_000,
  invitation_fee_total: 620_000,
  total_revenue: 8_620_000,
  unattributed_revenue: 0,
  truncated: false,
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

function renderFinancialDashboardPage(client: QueryClient = makeQueryClient()) {
  return render(
    <QueryClientProvider client={client}>
      <FinancialDashboardPage />
    </QueryClientProvider>,
  );
}

/**
 * Dispatch by endpoint, never by call order.
 *
 * The page fires the summary and the per-ceremony revenue table concurrently,
 * so a `mockResolvedValueOnce` queue hands whichever query happens to run
 * first the answer meant for the other one.
 */
function mockEndpoints(overrides: Record<string, unknown> = {}) {
  mockGet.mockImplementation((url: string) => {
    if (url in overrides) {
      const v = overrides[url];
      return v instanceof Error ? Promise.reject(v) : Promise.resolve(v);
    }
    if (url === endpoints.finance.revenueSummary) return Promise.resolve(revenueSummary);
    if (url === endpoints.finance.ceremonyRevenue) return Promise.resolve(ceremonyRevenue);
    return Promise.resolve(null);
  });
}

async function waitForRevenueQueried() {
  await waitFor(() =>
    expect(mockGet).toHaveBeenCalledWith(endpoints.finance.revenueSummary, {
      from: expect.any(String),
      to: expect.any(String),
    }),
  );
}

// ─── tests ───────────────────────────────────────────────────────────────────

describe("FinancialDashboardPage", () => {
  beforeEach(() => {
    mockGet.mockReset();
    mockMapBackendError.mockReset().mockReturnValue("mapped-error");
  });

  it("loads and renders the revenue summary cards for the current month", async () => {
    mockEndpoints();
    renderFinancialDashboardPage();

    await waitForRevenueQueried();

    expect(await screen.findByText("finance.setupFeeTotal")).toBeInTheDocument();
    expect(screen.getByText((5_000_000).toLocaleString("fa-IR"))).toBeInTheDocument();
    expect(screen.getByText((3_000_000).toLocaleString("fa-IR"))).toBeInTheDocument();
    expect(screen.getByText((12).toLocaleString("fa-IR"))).toBeInTheDocument();
    expect(screen.getByText((3).toLocaleString("fa-IR"))).toBeInTheDocument();
    // The third fee Aeino charges. Without its own tile the period's revenue
    // is read off two cards that do not add up to what the books took in.
    expect(screen.getByText("finance.invitationFeeTotal")).toBeInTheDocument();
    expect(screen.getByText((620_000).toLocaleString("fa-IR"))).toBeInTheDocument();
  });

  it("shows an empty state when the summary has no data", async () => {
    mockEndpoints({
      [endpoints.finance.revenueSummary]: null,
      [endpoints.finance.ceremonyRevenue]: { ...ceremonyRevenue, items: [], total: 0 },
    });
    renderFinancialDashboardPage();

    await waitForRevenueQueried();

    expect(await screen.findByText("finance.noData")).toBeInTheDocument();
  });

  it("shows a mapped error message when the query fails", async () => {
    mockEndpoints({ [endpoints.finance.revenueSummary]: new Error("boom") });
    renderFinancialDashboardPage();

    await waitForRevenueQueried();

    await waitFor(() => expect(mockMapBackendError).toHaveBeenCalled());
  });
});


// ─── revenue drill-down ──────────────────────────────────────────────────────

const setupBreakdown = {
  kind: "setup_fee",
  from_date: "2026-06-01",
  to_date: "2026-06-30",
  items: [
    {
      id: 51,
      ceremony_id: 7,
      ceremony_title: "عروسی علی و سارا",
      ceremony_short_code: "AB12CD",
      host_name: "علی محمدی",
      payer_name: "علی محمدی",
      amount: 2_000_000,
      occurred_at: "2026-08-05T09:00:00Z",
    },
  ],
  total: 2,
  total_amount: 4_000_000,
  page: 1,
  page_size: 20,
};

describe("FinancialDashboardPage — revenue drill-down", () => {
  beforeEach(() => {
    mockGet.mockReset();
    mockMapBackendError.mockReset().mockReturnValue("mapped-error");
    mockEndpoints({
      [endpoints.finance.revenueBreakdown]: setupBreakdown,
      // Empty the per-ceremony table for these tests: it names the same
      // ceremonies as the drill-down, and two copies of «عروسی علی و سارا» on
      // screen would make the assertions below ambiguous rather than wrong.
      [endpoints.finance.ceremonyRevenue]: { ...ceremonyRevenue, items: [], total: 0 },
    });
  });

  it("opens the detail for the setup-fee tile and names the ceremony and date", async () => {
    renderFinancialDashboardPage();
    await userEvent.click(await screen.findByText("finance.setupFeeTotal"));

    expect(await screen.findByText("عروسی علی و سارا")).toBeInTheDocument();
    expect(screen.getByText("AB12CD")).toBeInTheDocument();
    // Jalali, like every other date the product shows.
    expect(screen.getByText(/۱۴۰۵\/۰۵\/۱۴/)).toBeInTheDocument();
  });

  it("asks the backend for the kind that was clicked, over the shown period", async () => {
    renderFinancialDashboardPage();
    await userEvent.click(await screen.findByText("finance.giftCommissionTotal"));

    await waitFor(() =>
      expect(mockGet).toHaveBeenCalledWith(
        endpoints.finance.revenueBreakdown,
        expect.objectContaining({ kind: "gift_commission" }),
      ),
    );
    const call = mockGet.mock.calls.find(
      (c) => c[0] === endpoints.finance.revenueBreakdown,
    );
    // The same window the tile was computed over — a drill-down on a different
    // period would silently disagree with the number that was clicked.
    expect(call?.[1]).toMatchObject({ from: expect.any(String), to: expect.any(String) });
  });

  it("repeats the period total, so the rows can be checked against the tile", async () => {
    renderFinancialDashboardPage();
    await userEvent.click(await screen.findByText("finance.setupFeeTotal"));

    expect(
      await screen.findByText(/finance\.breakdownPeriodTotal.*۴٬۰۰۰٬۰۰۰/),
    ).toBeInTheDocument();
  });

  it("leaves the count tiles alone — there is nothing to drill into", async () => {
    // Only the three money tiles are links; making all five clickable would
    // promise detail that does not exist behind the counts.
    renderFinancialDashboardPage();
    await screen.findByText("finance.setupFeeTotal");
    await userEvent.click(screen.getByText("finance.periodGiftCount"));

    await waitFor(() =>
      expect(
        mockGet.mock.calls.some((c) => c[0] === endpoints.finance.revenueBreakdown),
      ).toBe(false),
    );
  });
});


// ─── per-ceremony revenue table ──────────────────────────────────────────────

describe("FinancialDashboardPage — per-ceremony revenue table", () => {
  beforeEach(() => {
    mockGet.mockReset();
    mockMapBackendError.mockReset().mockReturnValue("mapped-error");
  });

  it("queries the same period the tiles were computed over", async () => {
    // A table under the tiles that answered for a different window would
    // disagree with the numbers above it and look like a bug in the totals.
    mockEndpoints();
    renderFinancialDashboardPage();

    await waitFor(() =>
      expect(mockGet).toHaveBeenCalledWith(
        endpoints.finance.ceremonyRevenue,
        expect.objectContaining({ from: expect.any(String), to: expect.any(String) }),
      ),
    );
    const summaryCall = mockGet.mock.calls.find(
      (c) => c[0] === endpoints.finance.revenueSummary,
    );
    const tableCall = mockGet.mock.calls.find(
      (c) => c[0] === endpoints.finance.ceremonyRevenue,
    );
    expect(tableCall?.[1]).toMatchObject({
      from: summaryCall?.[1]?.from,
      to: summaryCall?.[1]?.to,
    });
  });

  it("puts each ceremony's three revenue streams and their total on one row", async () => {
    mockEndpoints();
    renderFinancialDashboardPage();

    expect(await screen.findByText("عروسی علی و سارا")).toBeInTheDocument();
    expect(screen.getByText("AB12CD")).toBeInTheDocument();
    expect(screen.getByText("ترحیم شادروان رضایی")).toBeInTheDocument();

    // Every money column heading the table exists for.
    for (const heading of [
      "finance.colSetupFee",
      "finance.colGiftCommission",
      "finance.colInvitationFee",
      "finance.colTotalRevenue",
      "finance.colEffectiveRate",
      "finance.colRevenueShare",
    ]) {
      expect(screen.getAllByText(heading).length).toBeGreaterThan(0);
    }

    // The order count under the amount: a large invitation figure is either
    // one big send or several, and the column is unreadable without knowing.
    expect(
      screen.getByText(/finance\.invitationOrderCount.*۲/),
    ).toBeInTheDocument();
  });

  it("drills into the invitation-fee tile like any other revenue tile", async () => {
    mockEndpoints({
      [endpoints.finance.revenueBreakdown]: { ...setupBreakdown, kind: "invitation_fee" },
      [endpoints.finance.ceremonyRevenue]: { ...ceremonyRevenue, items: [], total: 0 },
    });
    renderFinancialDashboardPage();
    await userEvent.click(await screen.findByText("finance.invitationFeeTotal"));

    await waitFor(() =>
      expect(mockGet).toHaveBeenCalledWith(
        endpoints.finance.revenueBreakdown,
        expect.objectContaining({ kind: "invitation_fee" }),
      ),
    );
  });

  it("says «no gifts» rather than ۰٪ when a ceremony has no commission base", async () => {
    // 0٪ would read as «this ceremony was charged nothing», which is a claim
    // about the price list. The truth is there was nothing to charge on.
    mockEndpoints();
    renderFinancialDashboardPage();

    expect(await screen.findByText("finance.noRateHint")).toBeInTheDocument();
  });

  it("warns when revenue in the period belongs to no ceremony row", async () => {
    // Silence here would leave an admin comparing the column sum to the tile
    // and hunting for rials the table was never going to show.
    mockEndpoints({
      [endpoints.finance.ceremonyRevenue]: {
        ...ceremonyRevenue,
        unattributed_revenue: 750_000,
      },
    });
    renderFinancialDashboardPage();

    expect(
      await screen.findByText(/finance\.unattributedWarning.*۷۵۰٬۰۰۰/),
    ).toBeInTheDocument();
  });

  it("warns when the row cap trimmed the period instead of silently cutting it", async () => {
    mockEndpoints({
      [endpoints.finance.ceremonyRevenue]: {
        ...ceremonyRevenue,
        total: 1500,
        truncated: true,
      },
    });
    renderFinancialDashboardPage();

    expect(await screen.findByText(/finance\.truncatedWarning/)).toBeInTheDocument();
  });

  it("passes the search term to the backend so it filters the whole period", async () => {
    // Client-side filtering could only search rows already fetched, which the
    // row cap may have trimmed — the search has to reach the query.
    mockEndpoints();
    renderFinancialDashboardPage();
    await screen.findByText("عروسی علی و سارا");

    const box = screen.getByPlaceholderText("finance.ceremonySearchPlaceholder");
    await userEvent.type(box, "رضایی{enter}");

    await waitFor(() =>
      expect(mockGet).toHaveBeenCalledWith(
        endpoints.finance.ceremonyRevenue,
        expect.objectContaining({ q: "رضایی" }),
      ),
    );
  });
});
