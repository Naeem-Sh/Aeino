import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, it, expect, vi, beforeEach } from "vitest";

import type { ActivityFlags, AdminMe } from "@shared/types/models";

// The shell polls the ceremony-report alarm count. These tests are about the
// menu tree, so the call is stubbed to zero — a network error would only add
// noise, and an alarm badge would change the labels under assertion.
vi.mock("@api", () => ({
  api: { get: vi.fn().mockResolvedValue({ open_count: 0 }) },
  endpoints: {
    hostCeremonies: { openReportCount: "/api/admin/host-ceremonies/reports/open-count" },
  },
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: (key: string) => key }),
}));

const baseUser: AdminMe = {
  id: 1,
  email: "ops@aeino.ir",
  full_name: "کارشناس عملیات",
  role: "admin",
  permissions: {},
  is_super_admin: false,
  force_password_change: false,
};

let currentUser: AdminMe = baseUser;

vi.mock("@providers/AuthProvider", () => ({
  useAuth: () => ({
    user: currentUser,
    loading: false,
    refresh: vi.fn(),
    logout: vi.fn(),
    setUser: vi.fn(),
  }),
}));

import { AdminShell } from "./AdminShell";

const VIEW_ONLY: ActivityFlags = {
  can_view: true,
  can_create: false,
  can_edit: false,
  can_delete: false,
  can_print: false,
  can_export: false,
};

function renderShell(user: AdminMe) {
  currentUser = user;
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false, refetchInterval: false } },
  });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <AdminShell />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("AdminShell — money navigation", () => {
  beforeEach(() => {
    currentUser = baseUser;
  });

  it("puts settlements, refunds and the ledger under one group for a super admin", async () => {
    renderShell({ ...baseUser, role: "super_admin", is_super_admin: true });

    await userEvent.click(screen.getByText("nav.financeAccounting"));

    // Both sections, and the two screens that used to sit loose at top level.
    expect(screen.getByText("nav.financeOps")).toBeInTheDocument();
    expect(screen.getByText("nav.accountingLedger")).toBeInTheDocument();
    expect(screen.getByText("nav.settlements")).toBeInTheDocument();
    expect(screen.getByText("nav.refunds")).toBeInTheDocument();
    expect(screen.getByText("nav.accountingAccounts")).toBeInTheDocument();
  });

  it("files gateway health outside the money group", () => {
    renderShell({ ...baseUser, role: "super_admin", is_super_admin: true });
    // Top level now, so it is visible without opening anything.
    expect(screen.getByText("nav.gatewayStatus")).toBeInTheDocument();
  });

  it("hides the whole group from an admin with no money permissions", () => {
    renderShell(baseUser);
    expect(screen.queryByText("nav.financeAccounting")).not.toBeInTheDocument();
  });

  it("shows only the permitted screens inside the group", async () => {
    renderShell({ ...baseUser, permissions: { settlement: VIEW_ONLY } });

    await userEvent.click(screen.getByText("nav.financeAccounting"));

    expect(screen.getByText("nav.settlements")).toBeInTheDocument();
    expect(screen.queryByText("nav.refunds")).not.toBeInTheDocument();
    expect(screen.queryByText("nav.accountingAccounts")).not.toBeInTheDocument();
    // The ledger section title goes with its last child.
    expect(screen.queryByText("nav.accountingLedger")).not.toBeInTheDocument();
  });

  it("keeps reconciliation hidden without the extra reconcile grant", async () => {
    renderShell({ ...baseUser, permissions: { finance_dashboard: VIEW_ONLY } });

    await userEvent.click(screen.getByText("nav.financeAccounting"));

    expect(screen.getByText("nav.financeRevenue")).toBeInTheDocument();
    expect(screen.queryByText("nav.reconciliation")).not.toBeInTheDocument();
  });

  it("hides the audit submenu from an admin without the audit_log grant", () => {
    renderShell(baseUser);
    expect(screen.queryByText("nav.audit")).not.toBeInTheDocument();
  });
});

describe("AdminShell — investigation and configuration groups", () => {
  beforeEach(() => {
    currentUser = baseUser;
  });

  it("gathers the case file, suspicious profiles and the blocklist under امنیت", async () => {
    renderShell({ ...baseUser, role: "super_admin", is_super_admin: true });

    await userEvent.click(screen.getByText("nav.security"));

    expect(screen.getByText("nav.suspiciousProfiles")).toBeInTheDocument();
    expect(screen.getByText("nav.userJourney")).toBeInTheDocument();
    expect(screen.getByText("nav.ipBlocklist")).toBeInTheDocument();
  });

  it("keeps the case file reachable for a non-super admin holding user_journey", async () => {
    // The regression this guards: folding the case file into a submenu that was
    // super-admin-only as a whole would strip it from exactly the staff the
    // `user_journey` grant exists to serve.
    renderShell({ ...baseUser, permissions: { user_journey: VIEW_ONLY } });

    await userEvent.click(screen.getByText("nav.security"));

    expect(screen.getByText("nav.userJourney")).toBeInTheDocument();
    // The blocklist stays super-admin-only inside the same group.
    expect(screen.queryByText("nav.ipBlocklist")).not.toBeInTheDocument();
  });

  it("does not list an empty پشتیبانی group", () => {
    renderShell({ ...baseUser, role: "super_admin", is_super_admin: true });
    expect(screen.queryByText("nav.support")).not.toBeInTheDocument();
  });

  it("puts the three configuration editors behind one تنظیمات group", async () => {
    renderShell({ ...baseUser, role: "super_admin", is_super_admin: true });

    await userEvent.click(screen.getByText("nav.settingsGroup"));

    expect(screen.getByText("nav.settings")).toBeInTheDocument();
    expect(screen.getByText("nav.themeConfig")).toBeInTheDocument();
    expect(screen.getByText("nav.contentStudio")).toBeInTheDocument();
  });

  it("shows no configuration group at all to a non-super admin", () => {
    renderShell({ ...baseUser, permissions: { user_journey: VIEW_ONLY } });
    expect(screen.queryByText("nav.settingsGroup")).not.toBeInTheDocument();
    expect(screen.queryByText("nav.themeConfig")).not.toBeInTheDocument();
  });
});
