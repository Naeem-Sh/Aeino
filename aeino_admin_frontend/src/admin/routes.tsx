import { Navigate, RouteObject } from "react-router-dom";
import { lazy, Suspense } from "react";
import { Spin } from "antd";

import { AdminShell } from "./components/AdminShell";
import { AdminGuard } from "@providers/AdminGuard";
import { LoginPage } from "./pages/LoginPage";
import { ActivatePage } from "./pages/ActivatePage";

const DashboardPage = lazy(() => import("./pages/DashboardPage"));
const HostUsersPage = lazy(() => import("./pages/HostUsersPage"));
const HostCeremoniesPage = lazy(() => import("./pages/HostCeremoniesPage"));
const SettlementAdminPage = lazy(() => import("./pages/SettlementAdminPage"));
const UsersPage = lazy(() => import("./pages/UsersPage"));
const GroupsPage = lazy(() => import("./pages/GroupsPage"));
const EntitiesPage = lazy(() => import("./pages/EntitiesPage"));
const AuditPage = lazy(() => import("./pages/AuditPage"));
const LoginEventsPage = lazy(() => import("./pages/LoginEventsPage"));
const AccountsPage = lazy(() => import("./pages/AccountsPage"));
const JournalEntriesPage = lazy(() => import("./pages/JournalEntriesPage"));
const TrialBalancePage = lazy(() => import("./pages/TrialBalancePage"));
const FinancialReportsPage = lazy(() => import("./pages/FinancialReportsPage"));
const FiscalPeriodsPage = lazy(() => import("./pages/FiscalPeriodsPage"));
const SettingsPage = lazy(() => import("./pages/SettingsPage"));
const ContentStudioPage = lazy(() => import("./pages/ContentStudioPage"));
const MessageTemplatesPage = lazy(() => import("./pages/MessageTemplatesPage"));
const IpBlocklistPage = lazy(() => import("./pages/IpBlocklistPage"));
const SuspiciousProfilesPage = lazy(() => import("./pages/SuspiciousProfilesPage"));
const FinancialDashboardPage = lazy(() => import("./pages/FinancialDashboardPage"));
const GatewayStatusPage = lazy(() => import("./pages/GatewayStatusPage"));
const ThemeConfigPage = lazy(() => import("./pages/ThemeConfigPage"));
const RefundPage = lazy(() => import("./pages/RefundPage"));
const UserJourneyPage = lazy(() => import("./pages/UserJourneyPage"));
const JudicialReportPage = lazy(() => import("./pages/JudicialReportPage"));
const AgreementsPage = lazy(() => import("./pages/AgreementsPage"));
const ReconciliationPage = lazy(() => import("./pages/ReconciliationPage"));

const fallback = (
  <div style={{ minHeight: 240, display: "grid", placeItems: "center" }}>
    <Spin size="large" />
  </div>
);

function withSuspense(node: React.ReactNode) {
  return <Suspense fallback={fallback}>{node}</Suspense>;
}

export const routes: RouteObject[] = [
  { path: "/login", element: <LoginPage /> },
  { path: "/activate", element: <ActivatePage /> },
  {
    path: "/",
    element: (
      <AdminGuard>
        <AdminShell />
      </AdminGuard>
    ),
    children: [
      { index: true, element: withSuspense(<DashboardPage />) },
      {
        path: "users",
        element: <AdminGuard requireSuper>{withSuspense(<UsersPage />)}</AdminGuard>,
      },
      {
        path: "groups",
        element: <AdminGuard requireSuper>{withSuspense(<GroupsPage />)}</AdminGuard>,
      },
      {
        path: "entities",
        element: <AdminGuard requireSuper>{withSuspense(<EntitiesPage />)}</AdminGuard>,
      },
      { path: "audit", element: withSuspense(<AuditPage />) },
      { path: "login-events", element: withSuspense(<LoginEventsPage />) },
      { path: "accounting/accounts", element: withSuspense(<AccountsPage />) },
      { path: "accounting/journal", element: withSuspense(<JournalEntriesPage />) },
      { path: "accounting/trial-balance", element: withSuspense(<TrialBalancePage />) },
      { path: "accounting/reports", element: withSuspense(<FinancialReportsPage />) },
      { path: "accounting/fiscal-periods", element: withSuspense(<FiscalPeriodsPage />) },
      // Super-admin screens, as the nav already treats them: the pricing cards
      // and Content Studio read endpoints that refuse a plain admin, so a deep
      // link would otherwise land on a page of 403s.
      {
        path: "settings",
        element: <AdminGuard requireSuper>{withSuspense(<SettingsPage />)}</AdminGuard>,
      },
      {
        path: "content-studio",
        element: <AdminGuard requireSuper>{withSuspense(<ContentStudioPage />)}</AdminGuard>,
      },
      { path: "message-templates", element: withSuspense(<MessageTemplatesPage />) },
      { path: "host-users", element: withSuspense(<HostUsersPage />) },
      { path: "host-ceremonies", element: withSuspense(<HostCeremoniesPage />) },
      { path: "settlements", element: withSuspense(<SettlementAdminPage />) },
      { path: "security/ip-blocklist", element: withSuspense(<IpBlocklistPage />) },
      {
        path: "security/suspicious-profiles",
        element: withSuspense(<SuspiciousProfilesPage />),
      },
      { path: "finance/revenue", element: withSuspense(<FinancialDashboardPage />) },
      { path: "ops/gateway", element: withSuspense(<GatewayStatusPage />) },
      { path: "theme-config", element: withSuspense(<ThemeConfigPage />) },
      { path: "refunds", element: withSuspense(<RefundPage />) },
      { path: "support/user-journey", element: withSuspense(<UserJourneyPage />) },
      { path: "legal/judicial-report", element: withSuspense(<JudicialReportPage />) },
      { path: "legal/agreements", element: withSuspense(<AgreementsPage />) },
      { path: "finance/reconciliation", element: withSuspense(<ReconciliationPage />) },
      { path: "*", element: <Navigate to="/" replace /> },
    ],
  },
];
