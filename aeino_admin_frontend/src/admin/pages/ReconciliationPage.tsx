import { formatNumber } from "@shared/utils/format";
import { useState, useCallback, useMemo } from "react";
import {
  Alert,
  Button,
  Card,
  Col,
  Descriptions,
  Row,
  Table,
  Tag,
  Typography,
} from "antd";
import { BarChartOutlined } from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import { api, endpoints } from "@api";
import type { ReconciliationDiscrepancyItem, ReconciliationOut } from "@shared/types/models";
import { JalaliRangePicker } from "@shared/components/JalaliRangePicker";
import { type IsoDateRange } from "@shared/utils/jalali";
import { useTableFilter } from "@shared/hooks/useTableFilter";
import { withColumnFilters, type ExportableColumn } from "@shared/hooks/withColumnFilters";
import { persianPagination } from "@shared/utils/pagination";
import { STACKED_TABLE_BODY_HEIGHT } from "@shared/utils/tableLayout";

const { Title, Text } = Typography;

const DISCREPANCY_COLOR: Record<string, string> = {
  missing_txn: "red",
  amount_mismatch: "orange",
  unmatched_txn: "volcano",
};

export default function ReconciliationPage() {
  const { t } = useTranslation();
  const [dateRange, setDateRange] = useState<IsoDateRange>([null, null]);
  const [query, setQuery] = useState<{ from: string; to: string } | null>(null);

  const { data, isLoading, isError } = useQuery<ReconciliationOut>({
    queryKey: ["admin", "reconciliation", query],
    queryFn: () =>
      api.get<ReconciliationOut>(endpoints.finance.reconcile, {
        from: query?.from ?? "",
        to: query?.to ?? "",
      }),
    enabled: !!query,
    staleTime: 0,
  });

  const handleDateChange = useCallback((v: IsoDateRange) => setDateRange(v), []);

  const rangeReady = !!dateRange[0] && !!dateRange[1];

  function handleRun() {
    const [from, to] = dateRange;
    if (!from || !to) return;
    setQuery({ from, to });
  }

  const discrepancyRows = useMemo(() => data?.suspicious_items ?? [], [data]);
  const tableFilter = useTableFilter(discrepancyRows);

  const suspiciousColumns = useMemo<ExportableColumn<ReconciliationDiscrepancyItem>[]>(() => [
    {
      title: t("reconciliation.cols.giftId"),
      dataIndex: "gift_id",
      key: "gift_id",
      width: 90,
    },
    {
      title: t("reconciliation.cols.giftAmount"),
      dataIndex: "gift_amount_rial",
      key: "gift_amount_rial",
      render: (v: number) => formatNumber(v),
    },
    {
      title: t("reconciliation.cols.giftStatus"),
      dataIndex: "gift_status",
      key: "gift_status",
      render: (v: string) => <Tag>{v}</Tag>,
    },
    {
      title: t("reconciliation.cols.txnId"),
      dataIndex: "txn_id",
      key: "txn_id",
      render: (v: number | null) => v ?? "—",
    },
    {
      title: t("reconciliation.cols.txnAmount"),
      dataIndex: "txn_amount",
      key: "txn_amount",
      render: (v: number | null) => (v != null ? formatNumber(v) : "—"),
    },
    {
      title: t("reconciliation.cols.discrepancyType"),
      dataIndex: "discrepancy_type",
      key: "discrepancy_type",
      render: (v: string) => (
        <Tag color={DISCREPANCY_COLOR[v] ?? "default"}>
          {t(`reconciliation.discrepancyTypes.${v}`, { defaultValue: v })}
        </Tag>
      ),
    },
  ], [t]);

  const { columns, ExportBar } = useMemo(
    () =>
      withColumnFilters(suspiciousColumns, tableFilter, {
        export: { title: t("reconciliation.suspiciousTitle") },
      }),
    [suspiciousColumns, tableFilter, t],
  );

  function MetricRow({
    label,
    dbCount,
    dbTotal,
    txnCount,
    txnTotal,
    discrepancy,
  }: {
    label: string;
    dbCount: number;
    dbTotal: number;
    txnCount: number;
    txnTotal: number;
    discrepancy: number;
  }) {
    const discrepancyColor = discrepancy === 0 ? "green" : "red";
    return (
      <Descriptions column={5} size="small" bordered style={{ marginBottom: 12 }}>
        <Descriptions.Item label={t("reconciliation.sectionLabel")} span={5}>
          <Text strong>{label}</Text>
        </Descriptions.Item>
        <Descriptions.Item label={t("reconciliation.paidGiftsCount")}>
          {formatNumber(dbCount)}
        </Descriptions.Item>
        <Descriptions.Item label={t("reconciliation.paidGiftsTotal")}>
          {formatNumber(dbTotal)} {t("reconciliation.unitRial")}
        </Descriptions.Item>
        <Descriptions.Item label={t("reconciliation.verifiedTxnsCount")}>
          {formatNumber(txnCount)}
        </Descriptions.Item>
        <Descriptions.Item label={t("reconciliation.verifiedTxnsTotal")}>
          {formatNumber(txnTotal)} {t("reconciliation.unitRial")}
        </Descriptions.Item>
        <Descriptions.Item label={t("reconciliation.discrepancy")}>
          <Text style={{ color: discrepancyColor }}>
            {formatNumber(discrepancy)} {t("reconciliation.unitRial")}
          </Text>
        </Descriptions.Item>
      </Descriptions>
    );
  }

  return (
    <div>
      <Title level={4}>{t("reconciliation.pageTitle")}</Title>
      <Text type="secondary" style={{ display: "block", marginBottom: 20 }}>
        {t("reconciliation.subtitle")}
      </Text>

      {/* Date range + run */}
      <Card style={{ marginBottom: 20 }}>
        <Row gutter={12} align="middle">
          <Col>
            <JalaliRangePicker
              value={dateRange}
              onChange={handleDateChange}
              style={{ width: 280 }}
            />
          </Col>
          <Col>
            <Button
              type="primary"
              icon={<BarChartOutlined />}
              onClick={handleRun}
              loading={isLoading}
              disabled={!rangeReady}
            >
              {t("reconciliation.runBtn")}
            </Button>
          </Col>
        </Row>
      </Card>

      {isError && (
        <Alert type="error" message={t("reconciliation.error")} style={{ marginBottom: 16 }} />
      )}

      {data && (
        <>
          {/* Gift side */}
          <Card title={t("reconciliation.giftSide")} style={{ marginBottom: 16 }}>
            <MetricRow
              label={t("reconciliation.giftSide")}
              dbCount={data.paid_gifts_count}
              dbTotal={data.paid_gifts_db_total}
              txnCount={data.verified_gift_txns_count}
              txnTotal={data.verified_gift_txns_total}
              discrepancy={data.gift_discrepancy}
            />
          </Card>

          {/* Setup fee side */}
          <Card title={t("reconciliation.setupFeeSide")} style={{ marginBottom: 16 }}>
            <MetricRow
              label={t("reconciliation.setupFeeSide")}
              dbCount={data.setup_fee_db_count}
              dbTotal={data.setup_fee_db_total}
              txnCount={data.setup_fee_txns_count}
              txnTotal={data.setup_fee_txns_total}
              discrepancy={data.setup_fee_discrepancy}
            />
          </Card>

          {/* Suspicious items */}
          <Card title={t("reconciliation.suspiciousTitle")}>
            {data.suspicious_items.length === 0 ? (
              <Alert type="success" message={t("reconciliation.noDiscrepancy")} />
            ) : (
              <>
                <ExportBar style={{ marginBottom: 8 }} />
                <Table<ReconciliationDiscrepancyItem>
                  dataSource={tableFilter.filteredData}
                  columns={columns}
                  rowKey={(r) => `${r.gift_id}-${r.discrepancy_type}`}
                  size="small"
                  pagination={persianPagination({ pageSize: 20, position: ["topLeft"] })}
                  scroll={{ x: 1100, y: STACKED_TABLE_BODY_HEIGHT }}
                />
              </>
            )}
          </Card>
        </>
      )}
    </div>
  );
}
