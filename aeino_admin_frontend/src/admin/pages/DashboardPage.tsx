import { useState } from "react";
import { Badge, Button, Card, Col, Row, Space, Statistic, Table, Tag, Typography } from "antd";
import { ReloadOutlined } from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import { api, endpoints } from "@api";
import type {
  AuditLog,
  AuditLogList,
  AuditStats,
  GatewayStatusOut,
  LoginEvent,
  LoginEventList,
  RevenueSummaryOut,
} from "@shared/types/models";
import { formatJalaliDateTime, httpStatusColor, formatNumber } from "@shared/utils/format";
import { JalaliRangePicker } from "@shared/components/JalaliRangePicker";
import { currentJalaliMonthFull, type IsoDateRange } from "@shared/utils/jalali";
import { NESTED_TABLE_BODY_HEIGHT } from "@shared/utils/tableLayout";
import { useAuth } from "@providers/AuthProvider";

const { Title, Text } = Typography;

const GATEWAY_STATUS_COLOR: Record<string, string> = {
  ok: "success",
  degraded: "warning",
  down: "error",
};

export default function DashboardPage() {
  const { t } = useTranslation();
  const { user } = useAuth();

  // Date range for finance dashboard — default: the current *Jalali* month.
  // It used to default to the Gregorian month, which straddles two Jalali
  // months and so never matched the period staff were reporting on.
  const [dateRange, setDateRange] = useState<IsoDateRange>(currentJalaliMonthFull());

  const stats = useQuery({
    queryKey: ["audit", "stats"],
    queryFn: () => api.get<AuditStats>(endpoints.audit.stats),
  });

  const revenue = useQuery({
    queryKey: ["finance", "revenue", dateRange[0], dateRange[1]],
    queryFn: () =>
      api.get<RevenueSummaryOut>(endpoints.finance.revenueSummary, {
        from: dateRange[0] ?? undefined,
        to: dateRange[1] ?? undefined,
      }),
  });

  const gatewayStatus = useQuery({
    queryKey: ["ops", "gateway-status"],
    queryFn: () => api.get<GatewayStatusOut>(endpoints.ops.gatewayStatus),
    staleTime: 30_000,
    refetchInterval: 60_000,
  });

  const recentLogs = useQuery({
    queryKey: ["audit", "logs", "recent"],
    queryFn: () =>
      api.get<AuditLogList>(endpoints.audit.logs, { page: 1, page_size: 12 }),
  });

  const recentLogins = useQuery({
    queryKey: ["audit", "login-events", "recent"],
    queryFn: () => api.get<LoginEventList>(endpoints.audit.loginEvents, { page: 1, page_size: 12 }),
  });

  // Rials in, Tomans out — the shared formatter owns the locale so the digits
  // match every other number on the page.
  const formatRial = (v: number) =>
    formatNumber(Math.round(v / 10)) + " " + t("dashboard.tomanAbbr");

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <div>
        <Title level={3} style={{ marginBottom: 4 }}>
          {t("dashboard.welcome", { name: user?.full_name ?? user?.email })}
        </Title>
        <Text type="secondary">{t("dashboard.title")}</Text>
      </div>

      {/* Audit stats row */}
      <Row gutter={[16, 16]}>
        <Col xs={24} sm={12} md={6}>
          <Card>
            <Statistic
              title={t("dashboard.totalEvents")}
              value={formatNumber(stats.data?.total_events ?? 0)}
              loading={stats.isLoading}
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} md={6}>
          <Card>
            <Statistic
              title={t("dashboard.errorEvents")}
              value={formatNumber(stats.data?.error_events ?? 0)}
              valueStyle={{ color: "#f7768e" }}
              loading={stats.isLoading}
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} md={6}>
          <Card>
            <Statistic
              title={t("dashboard.uniqueActors")}
              value={formatNumber(stats.data?.unique_actors ?? 0)}
              loading={stats.isLoading}
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} md={6}>
          <Card>
            <Statistic
              title={t("dashboard.lastEvent")}
              value={
                stats.data?.last_event_at
                  ? formatJalaliDateTime(stats.data.last_event_at)
                  : "—"
              }
              loading={stats.isLoading}
              valueStyle={{ fontSize: 16 }}
            />
          </Card>
        </Col>
      </Row>
      

      {/* Finance dashboard */}
      <Card
        title={t("dashboard.financeDashboard")}
        extra={
          <Space>
            <JalaliRangePicker
              value={dateRange}
              onChange={setDateRange}
              allowClear={false}
              size="small"
            />
          </Space>
        }
      >
        <Row gutter={[16, 16]}>
          <Col xs={24} sm={12} md={6}>
            <Statistic
              title={t("dashboard.setupFeeCard")}
              value={formatRial(revenue.data?.setup_fee_total ?? 0)}
              loading={revenue.isLoading}
              valueStyle={{ color: "#73d13d" }}
            />
          </Col>
          <Col xs={24} sm={12} md={6}>
            <Statistic
              title={t("dashboard.giftCommissionCard")}
              value={formatRial(revenue.data?.gift_commission_total ?? 0)}
              loading={revenue.isLoading}
              valueStyle={{ color: "#40a9ff" }}
            />
          </Col>
          <Col xs={24} sm={12} md={6}>
            <Statistic
              title={t("dashboard.giftCountCard")}
              value={revenue.data?.period_gift_count ?? 0}
              loading={revenue.isLoading}
            />
          </Col>
          <Col xs={24} sm={12} md={6}>
            <Statistic
              title={t("dashboard.activeCeremoniesCard")}
              value={revenue.data?.period_ceremony_count ?? 0}
              loading={revenue.isLoading}
            />
          </Col>
        </Row>
      </Card>
      

      {/* Gateway status */}
      <Card
        title={t("dashboard.gatewayStatusTitle")}
        extra={
          <Button
            size="small"
            icon={<ReloadOutlined />}
            onClick={() =>
              gatewayStatus.refetch()
            }
            loading={gatewayStatus.isFetching}
          >
            {t("dashboard.gatewayRecheck")}
          </Button>
        }
      >
        <Space wrap>
          {gatewayStatus.data?.gateways.map((gw) => (
            <Card key={gw.gateway_name} size="small" style={{ minWidth: 180 }}>
              <Space direction="vertical" size={4}>
                <Space>
                  <Badge status={GATEWAY_STATUS_COLOR[gw.status] as "success" | "warning" | "error"} />
                  <Text strong>{gw.gateway_name}</Text>
                  <Tag color={GATEWAY_STATUS_COLOR[gw.status]}>{gw.status}</Tag>
                </Space>
                {gw.latency_ms !== null && (
                  <Text type="secondary" style={{ fontSize: 12 }}>
                    {t("dashboard.gatewayLatency", { ms: formatNumber(gw.latency_ms) })}
                  </Text>
                )}
                <Text type="secondary" style={{ fontSize: 11 }}>
                  {formatJalaliDateTime(gw.last_checked)}
                </Text>
              </Space>
            </Card>
          ))}
          {gatewayStatus.isLoading && <Text type="secondary">{t("dashboard.gatewayChecking")}</Text>}
        </Space>
      </Card>
      

      {/* Recent activity tables */}
      <Row gutter={[16, 16]}>
        <Col xs={24} lg={14}>
          <Card title={t("dashboard.recentActivity")}>
            <Table<AuditLog>
              size="small"
              dataSource={recentLogs.data?.items ?? []}
              rowKey="id"
              loading={recentLogs.isLoading}
              pagination={false}
              scroll={{ y: NESTED_TABLE_BODY_HEIGHT }}
              columns={[
                {
                  title: t("audit.method"),
                  dataIndex: "request_method",
                  width: 70,
                  render: (v: string) => <Tag>{v}</Tag>,
                },
                {
                  title: t("audit.path"),
                  dataIndex: "request_path",
                  ellipsis: true,
                  render: (v: string) => <code style={{ fontSize: 12 }}>{v}</code>,
                },
                {
                  title: t("audit.status"),
                  dataIndex: "status_code",
                  width: 80,
                  render: (v: number) => <Tag color={httpStatusColor(v)}>{v}</Tag>,
                },
                {
                  title: t("audit.actor"),
                  dataIndex: "actor_role",
                  width: 90,
                  render: (v: string | null) =>
                    v ? (
                      <Tag color="cyan">{t(`roleLabel.${v}`, v)}</Tag>
                    ) : (
                      <Tag>{t("audit.anonymous")}</Tag>
                    ),
                },
                {
                  title: t("audit.createdAt"),
                  dataIndex: "created_at",
                  width: 160,
                  render: formatJalaliDateTime,
                },
              ]}
            />
          </Card>
        </Col>

        <Col xs={24} lg={10}>
          <Card title={t("dashboard.recentLogins")}>
            <Table<LoginEvent>
              size="small"
              dataSource={recentLogins.data?.items ?? []}
              rowKey="id"
              loading={recentLogins.isLoading}
              pagination={false}
              scroll={{ y: NESTED_TABLE_BODY_HEIGHT }}
              columns={[
                {
                  title: t("dashboard.loginEventType"),
                  dataIndex: "event_type",
                  render: (v: string) => (
                    <Tag color={v.includes("fail") ? "red" : "green"}>{v}</Tag>
                  ),
                },
                { title: "IP", dataIndex: "ip_address", width: 130 },
                {
                  title: t("audit.createdAt"),
                  dataIndex: "created_at",
                  width: 160,
                  render: formatJalaliDateTime,
                },
              ]}
            />
          </Card>
        </Col>
      </Row>
      
    </Space>
  );
}
