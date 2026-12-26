import { useCallback, useMemo } from "react";
import {
  Badge,
  Button,
  Card,
  Space,
  Table,
  Tag,
  Typography,
} from "antd";
import { ApiOutlined, ReloadOutlined } from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import { api, endpoints, mapBackendError } from "@api";
import { message } from "antd";
import { formatJalaliDateTime } from "@shared/utils/format";
import { useTableFilter } from "@shared/hooks/useTableFilter";
import { withColumnFilters, type ExportableColumn } from "@shared/hooks/withColumnFilters";
import { FitTableCard } from "@shared/components/FitTableCard";

const { Title, Text } = Typography;

interface GatewayHealthResult {
  gateway_name: string;
  status: "ok" | "degraded" | "down";
  latency_ms: number;
  last_checked: string;
}

interface GatewayStatusOut {
  gateways: GatewayHealthResult[];
}

const STATUS_BADGE: Record<string, "success" | "warning" | "error"> = {
  ok: "success",
  degraded: "warning",
  down: "error",
};

const STATUS_TAG_COLOR: Record<string, string> = {
  ok: "green",
  degraded: "orange",
  down: "red",
};

export default function GatewayStatusPage() {
  const { t } = useTranslation();

  const statusQ = useQuery({
    queryKey: ["admin-ops", "gateway-status"],
    queryFn: () => api.get<GatewayStatusOut>(endpoints.ops.gatewayStatus),
    staleTime: 30_000,
    refetchOnWindowFocus: true,
  });

  if (statusQ.isError) {
    void message.error(mapBackendError(statusQ.error, t));
  }

  const gateways = statusQ.data?.gateways ?? [];

  const handleRefetch = useCallback(() => { void statusQ.refetch(); }, [statusQ]);

  const tableFilter = useTableFilter(gateways);

  const gatewayColumns = useMemo((): ExportableColumn<GatewayHealthResult>[] => [
    {
      title: t("ops.gatewayName"),
      dataIndex: "gateway_name",
      render: (v: string) => (
        <Space>
          <ApiOutlined />
          <Text strong>{v}</Text>
        </Space>
      ),
    },
    {
      title: t("ops.status"),
      dataIndex: "status",
      width: 160,
      render: (v: string) => (
        <Space>
          <Badge status={STATUS_BADGE[v] ?? "default"} />
          <Tag color={STATUS_TAG_COLOR[v] ?? "default"}>
            {t(`ops.status${v.charAt(0).toUpperCase()}${v.slice(1)}`)}
          </Tag>
        </Space>
      ),
    },
    {
      title: t("ops.latencyMs"),
      dataIndex: "latency_ms",
      width: 160,
      align: "end" as const,
      render: (v: number) => `${v} ms`,
    },
    {
      title: t("ops.lastChecked"),
      dataIndex: "last_checked",
      render: (v: string) => formatJalaliDateTime(v),
    },
  ], [t]);

  const { columns, ExportBar } = useMemo(
    () =>
      withColumnFilters(gatewayColumns, tableFilter, {
        export: { title: t("nav.gatewayStatus") },
      }),
    [gatewayColumns, tableFilter, t],
  );

  return (
    <div className="fit-page">
      <Card>
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "flex-start",
            flexWrap: "wrap",
            gap: 16,
          }}
        >
          <div>
            <Title level={3} style={{ margin: 0 }}>
              {t("ops.title")}
            </Title>
            <Text type="secondary">{t("ops.subtitle")}</Text>
          </div>
          <Button
            icon={<ReloadOutlined />}
            loading={statusQ.isFetching}
            onClick={handleRefetch}
          >
            {t("ops.refresh")}
          </Button>
        </div>
      </Card>

      <FitTableCard toolbar={<ExportBar />}>
        {(scrollY) => (
          <Table<GatewayHealthResult>
            rowKey="gateway_name"
            size="small"
            dataSource={tableFilter.filteredData}
            loading={statusQ.isLoading}
            pagination={false}
            columns={columns}
            scroll={{ x: 900, y: scrollY }}
          />
        )}
      </FitTableCard>
    </div>
  );
}
