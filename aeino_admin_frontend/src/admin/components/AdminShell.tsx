import { Layout, Menu, Dropdown, Avatar, Tag, Typography, Badge, theme as antdTheme } from "antd";
import {
  UserOutlined,
  DashboardOutlined,
  LogoutOutlined,
  FileDoneOutlined,
  FileProtectOutlined,
  ApartmentOutlined,
  ApiOutlined,
  ReconciliationOutlined,
  BankOutlined,
  RollbackOutlined,
  TransactionOutlined,
  MessageOutlined,
  CalendarOutlined,
  CalculatorOutlined,
  BarsOutlined,
  AccountBookOutlined,
  HistoryOutlined,
  AuditOutlined,
  KeyOutlined,
  TeamOutlined,
  SafetyOutlined,
  LockOutlined,
  BgColorsOutlined,
  FileTextOutlined,
  SettingOutlined,
  WarningOutlined,
} from "@ant-design/icons";
import { Outlet, useLocation, useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { useQuery } from "@tanstack/react-query";

import { api, endpoints } from "@api";
import { useAuth } from "@providers/AuthProvider";
import { envBannerColor } from "@shared/theme";
import AeinoLogo from "@shared/components/AeinoLogo";
import { AdminErrorBoundary } from "./AdminErrorBoundary";

/**
 * How often the ceremony-report alarm re-checks itself.
 *
 * A report is not a payment: the operator finding out a minute late costs
 * nothing, and a tighter poll would put a query on every admin screen for a
 * number that is zero almost all the time.
 */
const REPORT_ALARM_POLL_MS = 60_000;

const { Header, Sider, Content } = Layout;
const { Text } = Typography;

const ENV = (import.meta.env.VITE_ENV ?? "dev") as "dev" | "staging" | "prod";

/**
 * RBAC entity keys a destination needs `can_view` on before it is worth listing.
 *
 * Mirrors the router-level gates in `aeino_backend/operations/admin/*` — a path
 * absent here is reachable by every authenticated admin. Without this the menu
 * advertised pages that answer 403 on click: a `support` admin saw the whole
 * accounting tree. super_admin bypasses every check server-side, so it does
 * here too.
 */
const NAV_PERMISSIONS: Record<string, readonly string[]> = {
  "/audit": ["audit_log"],
  "/login-events": ["audit_log"],
  "/message-templates": ["message_template"],
  "/settlements": ["settlement"],
  "/refunds": ["refund"],
  "/finance/revenue": ["finance_dashboard"],
  // Reconciliation carries its own gate *on top of* the finance router's one.
  "/finance/reconciliation": ["finance_dashboard", "finance_reconcile"],
  // Every accounting screen reads through the router-level `acc_account` gate;
  // `acc_journal` only governs writing entries, so it must not hide the page.
  "/accounting/accounts": ["acc_account"],
  "/accounting/journal": ["acc_account"],
  "/accounting/trial-balance": ["acc_account"],
  "/accounting/reports": ["acc_account"],
  "/accounting/fiscal-periods": ["acc_account"],
  "/support/user-journey": ["user_journey"],
  "/legal/agreements": ["ceremony_agreement"],
  "/legal/judicial-report": ["judicial_report"],
};

interface MenuNode {
  key: string;
  label: React.ReactNode;
  icon?: React.ReactNode;
  type?: "group";
  children?: MenuNode[];
}

export function AdminShell() {
  const { t } = useTranslation();
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const { token } = antdTheme.useToken();

  // Guest-filed ceremony reports awaiting review. Hooks run before the early
  // return below, so this must sit above it — `enabled` keeps it from firing
  // on the login screen where there is no session yet.
  const openReportsQ = useQuery({
    queryKey: ["host-ceremonies", "open-report-count"],
    queryFn: () => api.get<{ open_count: number }>(endpoints.hostCeremonies.openReportCount),
    enabled: !!user,
    refetchInterval: REPORT_ALARM_POLL_MS,
    staleTime: REPORT_ALARM_POLL_MS,
  });
  const openReports = openReportsQ.data?.open_count ?? 0;

  if (!user) return null;
  const banner = envBannerColor(ENV);

  const allowed = (path: string): boolean =>
    user.is_super_admin ||
    (NAV_PERMISSIONS[path] ?? []).every((key) => user.permissions[key]?.can_view === true);

  /** A destination, dropped when the admin cannot view it. */
  const leaf = (key: string, icon: React.ReactNode, labelKey: string): MenuNode | null =>
    allowed(key) ? { key, icon, label: t(labelKey) } : null;

  const kept = (children: (MenuNode | null)[]): MenuNode[] =>
    children.filter((c): c is MenuNode => c !== null);

  /** A collapsible submenu, dropped once every child under it is gone. */
  const branch = (
    key: string,
    icon: React.ReactNode,
    labelKey: string,
    children: (MenuNode | null)[],
  ): MenuNode | null => {
    const kids = kept(children);
    return kids.length ? { key, icon, label: t(labelKey), children: kids } : null;
  };

  /** A titled band *inside* a submenu — groups without adding a third click level. */
  const section = (
    key: string,
    labelKey: string,
    children: (MenuNode | null)[],
  ): MenuNode | null => {
    const kids = kept(children);
    return kids.length ? { key, type: "group", label: t(labelKey), children: kids } : null;
  };

  const superOnly = <T,>(node: T): T | null => (user.is_super_admin ? node : null);

  const items = kept([
    { key: "/", icon: <DashboardOutlined />, label: t("nav.dashboard") },

    superOnly({ key: "/users", icon: <UserOutlined />, label: t("nav.users") }),
    // Entities before groups: an access group is built by picking entities and
    // ticking activities on them, so the menu reads in the order the work is
    // actually done — define what can be governed, then who governs it.
    superOnly({ key: "/entities", icon: <KeyOutlined />, label: t("nav.entities") }),
    superOnly({ key: "/groups", icon: <TeamOutlined />, label: t("nav.groups") }),

    branch("audit-group", <AuditOutlined />, "nav.audit", [
      leaf("/audit", <BarsOutlined />, "nav.audit"),
      leaf("/login-events", <HistoryOutlined />, "nav.loginEvents"),
    ]),

    leaf("/host-users", <UserOutlined />, "nav.hostUsers"),
    // The ceremony menu item carries the alarm: a guest-filed report has no
    // other route into the operator's attention, and the ceremony surface is
    // where it is acted on. The count is the label, not just a dot — «۳
    // گزارش باز» is actionable in a way a dot is not.
    (() => {
      const node = leaf("/host-ceremonies", <UserOutlined />, "nav.hostCeremonies");
      if (node && openReports > 0) {
        node.icon = (
          <Badge dot offset={[-2, 2]}>
            <WarningOutlined style={{ color: token.colorError }} />
          </Badge>
        );
        node.label = (
          <span style={{ display: "flex", alignItems: "center", gap: 6 }}>
            {t("nav.hostCeremonies")}
            <Badge
              count={openReports}
              overflowCount={99}
              style={{ backgroundColor: token.colorError }}
            />
          </span>
        );
      }
      return node;
    })(),

    // One home for money. The split that matters is day-to-day cash movement
    // versus the double-entry books — not the near-synonyms «مالی» and
    // «حسابداری», which sent staff hunting for «گزارش‌های مالی» under the wrong
    // one of the two. Settlements and refunds were loose at top level despite
    // being the most-used money screens.
    branch("finance-group", <AccountBookOutlined />, "nav.financeAccounting", [
      section("finance-ops-section", "nav.financeOps", [
        leaf("/finance/revenue", <BankOutlined />, "nav.financeRevenue"),
        leaf("/settlements", <TransactionOutlined />, "nav.settlements"),
        leaf("/refunds", <RollbackOutlined />, "nav.refunds"),
        leaf("/finance/reconciliation", <ReconciliationOutlined />, "nav.reconciliation"),
      ]),
      section("accounting-ledger-section", "nav.accountingLedger", [
        leaf("/accounting/accounts", <BarsOutlined />, "nav.accountingAccounts"),
        leaf("/accounting/journal", <FileDoneOutlined />, "nav.accountingJournal"),
        leaf("/accounting/trial-balance", <CalculatorOutlined />, "nav.accountingTrialBalance"),
        leaf("/accounting/reports", <CalculatorOutlined />, "nav.accountingReports"),
        leaf("/accounting/fiscal-periods", <CalendarOutlined />, "nav.accountingFiscalPeriods"),
      ]),
    ]),

    // Health of the payment gateways — an ops signal, which is what its
    // `/ops/gateway` route always said, even while the menu filed it under مالی.
    leaf("/ops/gateway", <ApiOutlined />, "nav.gatewayStatus"),

    leaf("/message-templates", <MessageOutlined />, "nav.messageTemplates"),

    // The three screens an operator reaches when someone is behaving badly:
    // who looks wrong, what one person actually did, and who is shut out. The
    // first two were loose at top level and under a «پشتیبانی» group of one —
    // and both routes already said `/security/…` and «a case file», which is
    // investigation work, not day-to-day support.
    //
    // The group is no longer super-admin-only as a whole: the case file is
    // gated by `user_journey`, so wrapping the group would have taken it from
    // the very staff the permission exists to grant it to. Only the blocklist
    // is super-admin.
    branch("security-group", <SafetyOutlined />, "nav.security", [
      leaf("/security/suspicious-profiles", <WarningOutlined />, "nav.suspiciousProfiles"),
      leaf("/support/user-journey", <ApartmentOutlined />, "nav.userJourney"),
      superOnly(leaf("/security/ip-blocklist", <LockOutlined />, "nav.ipBlocklist")),
    ]),

    // `nav.support` is kept in the bundle on purpose: the support group comes
    // back the moment the first ticket screen lands. An empty submenu is worse
    // than none, so it is not listed while it would hold nothing.

    branch("legal-group", <FileProtectOutlined />, "nav.legal", [
      leaf("/legal/agreements", <FileProtectOutlined />, "nav.agreements"),
      leaf("/legal/judicial-report", <FileDoneOutlined />, "nav.judicialReport"),
    ]),

    // Three separate top-level buttons for what is one job — configuring the
    // product. They also overlapped: the nine brand keys were editable both in
    // the generic settings table and, with validators and a live preview, on
    // the theme page. The overlap is gone (the keys are withdrawn server-side);
    // this puts the three editors that remain in one place.
    superOnly(
      branch("settings-group", <SettingOutlined />, "nav.settingsGroup", [
        { key: "/settings", icon: <SettingOutlined />, label: t("nav.settings") },
        { key: "/theme-config", icon: <BgColorsOutlined />, label: t("nav.themeConfig") },
        { key: "/content-studio", icon: <FileTextOutlined />, label: t("nav.contentStudio") },
      ]),
    ),
  ]);

  // Deep-linking into a nested page used to land on a collapsed menu with no
  // visible clue where the page sits. Only the initial open state — reopening
  // a submenu the operator closed by hand would be worse than not opening one.
  const openKey = items.find((item) =>
    item.children?.some(
      (child) =>
        child.key === location.pathname ||
        child.children?.some((grandchild) => grandchild.key === location.pathname),
    ),
  )?.key;

  const profileMenu = {
    items: [
      {
        key: "logout",
        icon: <LogoutOutlined />,
        label: t("nav.logout"),
        onClick: async () => {
          await logout();
          navigate("/login", { replace: true });
        },
      },
    ],
  };

  return (
    <Layout style={{ height: "100vh", overflow: "hidden" }}>
      {/* Env banner */}
      <div
        style={{
          background: banner.bg,
          color: banner.text,
          textAlign: "center",
          padding: "4px 12px",
          fontWeight: 600,
          fontSize: 12,
          letterSpacing: 1,
          borderBottom: `1px solid ${banner.text}`,
        }}
      >
        {banner.label} — {t(`app.env.${ENV}`)} — {user.email} — {t(`roleLabel.${user.role}`)}
      </div>

      <Layout style={{ flex: 1, minHeight: 0 }}>
        <Sider
          width={240}
          theme="dark"
          style={{ height: "100%", display: "flex", flexDirection: "column", overflow: "hidden" }}
        >
          <div
            style={{
              flex: "0 0 auto",
              padding: "16px 20px",
              color: token.colorPrimary,
              fontSize: 18,
              fontWeight: 700,
              borderBottom: `1px solid ${token.colorBorderSecondary}`,
            }}
          >
            <span style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <AeinoLogo size={26} />
              {t("app.sidebarTitle")}
            </span>
          </div>
          {/* Independent scroll: the menu scrolls when it overflows, title stays put. */}
          <div style={{ flex: 1, minHeight: 0, overflowY: "auto" }}>
            <Menu
              mode="inline"
              theme="dark"
              selectedKeys={[location.pathname]}
              defaultOpenKeys={openKey ? [openKey] : undefined}
              onClick={({ key }) => navigate(key)}
              items={items as never}
              style={{ borderInlineEnd: "none", paddingTop: 8 }}
            />
          </div>
        </Sider>

        <Layout style={{ overflow: "hidden", minHeight: 0 }}>
          <Header
            style={{
              flex: "0 0 auto",
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              padding: "0 24px",
              borderBottom: `1px solid ${token.colorBorderSecondary}`,
            }}
          >
            <Text style={{ fontSize: 16, fontWeight: 600, display: "flex", alignItems: "center", gap: 8 }}>
              <AeinoLogo size={22} />
              {t("app.title")}
            </Text>
            <Dropdown menu={profileMenu}>
              <div style={{ display: "flex", alignItems: "center", gap: 8, cursor: "pointer" }}>
                <Avatar
                  style={{ background: token.colorPrimary, color: "#000" }}
                  icon={<UserOutlined />}
                />
                <div style={{ display: "flex", flexDirection: "column", lineHeight: 1.2 }}>
                  <Text strong>{user.full_name ?? user.email}</Text>
                  <Tag
                    color={user.is_super_admin ? "gold" : "blue"}
                    style={{ marginInlineEnd: 0, marginTop: 2 }}
                  >
                    {t(`roleLabel.${user.role}`)}
                  </Tag>
                </div>
                {user.force_password_change && (
                  <Badge dot offset={[-4, 4]}>
                    <Tag color="red">{t("auth.changePassword")}</Tag>
                  </Badge>
                )}
              </div>
            </Dropdown>
          </Header>

          <Content style={{ padding: 24, overflowY: "auto", minHeight: 0 }}>
            {/* Below the shell on purpose: a page that throws (or a lazy chunk
                that fails to load) must not blank the menu and the environment
                banner along with itself. */}
            <AdminErrorBoundary resetKey={location.pathname}>
              <Outlet />
            </AdminErrorBoundary>
          </Content>
        </Layout>
      </Layout>
    </Layout>
  );
}
