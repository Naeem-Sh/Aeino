import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, it, expect, vi, beforeEach } from "vitest";

import type {
  AdminMe,
  AuditLogList,
  AuditStats,
  GatewayStatusOut,
  LoginEventList,
  RevenueSummaryOut,
} from "@shared/types/models";

// ─── module mocks (hoisted) ─────────────────────────────────────────────────

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      opts ? `${key}::${JSON.stringify(opts)}` : key,
  }),
}));

const adminUser: AdminMe = {
  id: 1,
  email: "admin@aeino.ir",
  full_name: "مدیر سیستم",
  role: "super_admin",
  permissions: {},
  is_super_admin: true,
  force_password_change: false,
};

const mockUseAuth = vi.fn(() => ({
  user: adminUser,
  loading: false,
  refresh: vi.fn(),
  logout: vi.fn(),
  setUser: vi.fn(),
}));
vi.mock("@providers/AuthProvider", () => ({
  useAuth: () => mockUseAuth(),
}));

const mockGet = vi.fn();
vi.mock("@api", async () => {
  const actual = await vi.importActual<typeof import("@api")>("@api");
  return {
    ...actual,
    api: {
      get: (...args: unknown[]) => mockGet(...args),
    },
  };
});

import { endpoints } from "@api";
import DashboardPage from "./DashboardPage";

// ─── fixtures ────────────────────────────────────────────────────────────────

const stats: AuditStats = {
  total_events: 120,
  error_events: 4,
  unique_actors: 15,
  last_event_at: "2026-06-10T08:00:00Z",
};

const revenue: RevenueSummaryOut = {
  from_date: "2026-06-01",
  to_date: "2026-06-30",
  setup_fee_total: 5_000_000,
  gift_commission_total: 3_000_000,
  period_gift_count: 42,
  period_ceremony_count: 7,
};

const gatewayStatus: GatewayStatusOut = {
  gateways: [
    {
      gateway_name: "zarinpal",
      status: "ok",
      latency_ms: 120,
      last_checked: "2026-06-10T08:00:00Z",
    },
  ],
};

const recentLogs: AuditLogList = {
  items: [
    {
      id: 1,
      actor_user_id: 1,
      actor_role: "super_admin",
      actor_email: "admin@aeino.ir",
      actor_phone: null,
      action: null,
      resource_type: null,
      resource_id: null,
      request_method: "POST",
      request_path: "/api/admin/settlement-mgmt/trigger",
      query_string: null,
      ip_address: "10.0.0.1",
      user_agent: null,
      request_id: null,
      status_code: 200,
      duration_ms: 30,
      request_body: null,
      response_summary: null,
      error_code: null,
      created_at: "2026-06-10T08:00:00Z",
    },
  ],
  total: 1,
  page: 1,
  page_size: 12,
};

const recentLogins: LoginEventList = {
  items: [
    {
      id: 1,
      user_id: 1,
      phone: "09120000001",
      email: null,
      event_type: "login_success",
      success: true,
      ip_address: "10.0.0.5",
      user_agent: null,
      created_at: "2026-06-10T08:00:00Z",
    },
  ],
  total: 1,
  page: 1,
  page_size: 12,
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

function mockAllQueries() {
  mockGet.mockImplementation((url: string) => {
    if (url === endpoints.audit.stats) return Promise.resolve(stats);
    if (url === endpoints.finance.revenueSummary) return Promise.resolve(revenue);
    if (url === endpoints.ops.gatewayStatus) return Promise.resolve(gatewayStatus);
    if (url === endpoints.audit.loginEvents) return Promise.resolve(recentLogins);
    if (url === endpoints.audit.logs) return Promise.resolve(recentLogs);
    return Promise.reject(new Error(`unexpected GET ${url}`));
  });
}

function renderDashboardPage(client: QueryClient = makeQueryClient()) {
  return render(
    <QueryClientProvider client={client}>
      <DashboardPage />
    </QueryClientProvider>,
  );
}

// ─── tests ───────────────────────────────────────────────────────────────────

describe("DashboardPage", () => {
  beforeEach(() => {
    mockGet.mockReset();
    mockUseAuth.mockReturnValue({
      user: adminUser,
      loading: false,
      refresh: vi.fn(),
      logout: vi.fn(),
      setUser: vi.fn(),
    });
  });

  it("greets the logged-in admin and renders the audit stat cards", async () => {
    mockAllQueries();
    renderDashboardPage();

    expect(await screen.findByText('dashboard.welcome::{"name":"مدیر سیستم"}')).toBeInTheDocument();

    // Persian digits, not Latin — the panel is Persian-only, and a stat card is
    // the one place a stray «120» beside «۱۲۰» would be read as two numbers.
    await waitFor(() => expect(screen.getByText("۱۲۰")).toBeInTheDocument());
    expect(screen.getByText("۴")).toBeInTheDocument();
    expect(screen.getByText("۱۵")).toBeInTheDocument();
  });

  it("renders the finance dashboard gift/ceremony counts for the selected period", async () => {
    mockAllQueries();
    renderDashboardPage();

    await waitFor(() => expect(screen.getByText("42")).toBeInTheDocument());
    expect(screen.getByText("7")).toBeInTheDocument();
    expect(mockGet).toHaveBeenCalledWith(endpoints.finance.revenueSummary, {
      from: expect.any(String),
      to: expect.any(String),
    });
  });

  it("renders gateway status and lets the operator re-check it", async () => {
    mockAllQueries();
    renderDashboardPage();

    expect(await screen.findByText("zarinpal")).toBeInTheDocument();
    expect(screen.getByText("ok")).toBeInTheDocument();
    // The latency reaches i18n already formatted — a raw 120 would interpolate
    // Latin digits into an otherwise Persian sentence.
    expect(screen.getByText('dashboard.gatewayLatency::{"ms":"۱۲۰"}')).toBeInTheDocument();

    mockGet.mockClear();
    mockAllQueries();
    await userEvent.click(screen.getByRole("button", { name: /dashboard.gatewayRecheck/ }));

    await waitFor(() => expect(mockGet).toHaveBeenCalledWith(endpoints.ops.gatewayStatus));
  });

  it("renders recent audit logs and recent login events", async () => {
    mockAllQueries();
    renderDashboardPage();

    expect(await screen.findByText("/api/admin/settlement-mgmt/trigger")).toBeInTheDocument();
    expect(screen.getByText("login_success")).toBeInTheDocument();
    expect(screen.getByText("10.0.0.5")).toBeInTheDocument();
  });
});
