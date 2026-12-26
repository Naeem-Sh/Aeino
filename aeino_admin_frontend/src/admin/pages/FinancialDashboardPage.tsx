import { persianPagination } from "@shared/utils/pagination";
import {
  NESTED_TABLE_BODY_HEIGHT,
  STACKED_TABLE_BODY_HEIGHT,
} from "@shared/utils/tableLayout";
import { useCallback, useMemo, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Col,
  Empty,
  Input,
  Modal,
  Row,
  Space,
  Spin,
  Statistic,
  Table,
  Tag,
  Typography,
  message,
} from "antd";
import {
  BankOutlined,
  PercentageOutlined,
  GiftOutlined,
  CalendarOutlined,
  MailOutlined,
  UnorderedListOutlined,
} from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import { api, endpoints, mapBackendError } from "@api";
import {
  formatJalaliDate,
  formatJalaliDateTime,
  formatNumber,
  formatPercent,
} from "@shared/utils/format";
import { useTableFilter } from "@shared/hooks/useTableFilter";
import { withColumnFilters, type ExportableColumn } from "@shared/hooks/withColumnFilters";
import Money from "@shared/components/Money";
import { JalaliRangePicker } from "@shared/components/JalaliRangePicker";
import { currentJalaliMonthFull, type IsoDateRange } from "@shared/utils/jalali";
import type {
  CeremonyRevenue,
  CeremonyRevenueItem,
  RevenueBreakdown,
  RevenueBreakdownItem,
} from "@shared/types/models";

const { Title, Text } = Typography;

interface RevenueSummary {
  from_date: string;
  to_date: string;
  setup_fee_total: number;
  gift_commission_total: number;
  invitation_fee_total: number;
  period_gift_count: number;
  period_ceremony_count: number;
}

type BreakdownKind = "setup_fee" | "gift_commission" | "invitation_fee";

/** The tile heading a drill-down was opened from — its modal title and the
 *  name its export takes, so a downloaded file says which figure it backs. */
const BREAKDOWN_TITLE_KEY: Record<BreakdownKind, string> = {
  setup_fee: "finance.setupFeeTotal",
  gift_commission: "finance.giftCommissionTotal",
  invitation_fee: "finance.invitationFeeTotal",
};

/**
 * The individual payments behind one revenue tile.
 *
 * A total on its own cannot be checked — «کارمزد ثبت مراسم: ۴٬۰۰۰٬۰۰۰» is
 * either right or wrong and an admin has no way to tell which. The list names
 * the ceremony and the date behind every rial of it, and repeats the period
 * total in the header so the two can be read against each other.
 */
function BreakdownModal({
  kind,
  range,
  onClose,
}: {
  kind: BreakdownKind | null;
  range: [string, string];
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const [page, setPage] = useState(1);
  const pageSize = 20;

  const q = useQuery({
    queryKey: ["admin-finance", "revenue-breakdown", kind, range[0], range[1], page],
    queryFn: () =>
      api.get<RevenueBreakdown>(endpoints.finance.revenueBreakdown, {
        kind: kind as string,
        from: range[0],
        to: range[1],
        page,
        page_size: pageSize,
      }),
    enabled: !!kind,
    staleTime: 60_000,
  });

  const breakdownRows = useMemo(() => q.data?.items ?? [], [q.data]);
  const tableFilter = useTableFilter(breakdownRows);
  const title = kind ? t(BREAKDOWN_TITLE_KEY[kind]) : "";

  const columnsDef: ExportableColumn<RevenueBreakdownItem>[] = [
    {
      title: t("finance.breakdownCeremony"),
      dataIndex: "ceremony_title",
      render: (_: unknown, r: RevenueBreakdownItem) => (
        <Space direction="vertical" size={0}>
          <Text>{r.ceremony_title ?? t("finance.breakdownNoCeremony")}</Text>
          {r.ceremony_short_code && (
            <Text type="secondary" style={{ fontSize: 11 }}>
              <code>{r.ceremony_short_code}</code>
            </Text>
          )}
        </Space>
      ),
    },
    {
      title:
        kind === "gift_commission"
          ? t("finance.breakdownPayer")
          : t("finance.breakdownHost"),
      dataIndex: "payer_name",
      width: 180,
      render: (v: string | null) => v ?? "—",
    },
    {
      title: t("finance.breakdownAmount"),
      dataIndex: "amount",
      width: 160,
      align: "left" as const,
      render: (v: number) => (
        <Text strong style={{ direction: "ltr", display: "inline-block" }}>
          {formatNumber(v)}
        </Text>
      ),
    },
    {
      title: t("finance.breakdownDate"),
      dataIndex: "occurred_at",
      width: 170,
      render: (v: string) => formatJalaliDateTime(v),
      renderText: (v) => formatJalaliDateTime(v as string),
    },
  ];

  const { columns, ExportBar } = withColumnFilters(columnsDef, tableFilter, {
    // Named after the tile that was clicked, matching the modal title — an
    // export called just "breakdown" would not say which figure it backs.
    export: { title },
  });

  return (
    <Modal
      open={!!kind}
      onCancel={onClose}
      footer={null}
      width={900}
      title={title}
      afterClose={() => setPage(1)}
    >
      <Space direction="vertical" size="middle" style={{ width: "100%" }}>
        {/* The tile's own figure, repeated so the rows below can be checked
            against the number that was clicked. */}
        <Space wrap>
          <Tag color="blue">
            {t("finance.breakdownPeriodTotal", {
              amount: formatNumber(q.data?.total_amount ?? 0),
              unit: t("finance.unit"),
            })}
          </Tag>
          <Tag>
            {t("finance.breakdownCount", {
              // Not `count`: i18next reserves it for numeric pluralization and
              // rejects a pre-formatted Persian-digit string.
              itemCount: formatNumber(q.data?.total ?? 0),
            })}
          </Tag>
        </Space>
        <ExportBar style={{ marginBottom: 8 }} />
        <Table<RevenueBreakdownItem>
          rowKey="id"
          size="small"
          loading={q.isLoading}
          dataSource={tableFilter.filteredData}
          columns={columns}
          scroll={{ x: 900, y: NESTED_TABLE_BODY_HEIGHT }}
          locale={{ emptyText: <Empty description={t("finance.noData")} /> }}
          pagination={persianPagination({
            current: page,
            pageSize,
            total: q.data?.total ?? 0,
            onChange: setPage,
            showSizeChanger: false,
            position: ["topLeft"],
          })}
        />
      </Space>
    </Modal>
  );
}

/** Backend ceremony statuses (operations/ceremony/models.py) → Antd tag tone. */
const CEREMONY_STATUS_COLOR: Record<string, string> = {
  pending_payment: "processing",
  published: "success",
  closed: "purple",
  archived: "default",
  expired: "error",
  // legacy spellings still present on pre-ADR-0020 rows
  draft: "default",
  active: "success",
};

/**
 * Revenue for the period, one row per ceremony.
 *
 * The tiles above say how much Aeino earned; this says off which ceremonies.
 * It shares their date range for exactly that reason — the money columns sum
 * to the tiles, so an admin can read one against the other instead of taking
 * the totals on faith.
 *
 * Unpaginated on the wire and paginated in the browser (the same shape as the
 * ceremony-management table): the column filters, the sorting and the Excel
 * export all operate on the whole period, which a page-at-a-time fetch would
 * silently reduce to the current page.
 */
function CeremonyRevenueTable({ range }: { range: [string, string] }) {
  const { t } = useTranslation();
  const [searchQ, setSearchQ] = useState("");

  const q = useQuery({
    queryKey: ["admin-finance", "ceremony-revenue", range[0], range[1], searchQ],
    queryFn: () =>
      api.get<CeremonyRevenue>(endpoints.finance.ceremonyRevenue, {
        from: range[0],
        to: range[1],
        q: searchQ || undefined,
      }),
    staleTime: 60_000,
  });

  const rows = useMemo(() => q.data?.items ?? [], [q.data]);
  const filter = useTableFilter(rows);

  const colsDef = useMemo(
    (): ExportableColumn<CeremonyRevenueItem>[] => [
      {
        key: "ceremony_title",
        title: t("finance.colCeremony"),
        dataIndex: "ceremony_title",
        width: 210,
        ellipsis: true,
        fixed: "right" as const,
        render: (v: string | null, r: CeremonyRevenueItem) => (
          <Space direction="vertical" size={0}>
            <Text>{v ?? t("finance.breakdownNoCeremony")}</Text>
            {r.ceremony_short_code && (
              <Text type="secondary" style={{ fontSize: 11 }}>
                <code>{r.ceremony_short_code}</code>
              </Text>
            )}
          </Space>
        ),
        renderText: (v) => String(v ?? ""),
      },
      {
        key: "ceremony_type_name_fa",
        title: t("finance.colCeremonyType"),
        dataIndex: "ceremony_type_name_fa",
        width: 110,
        ellipsis: true,
        render: (v: string | null) => v ?? "—",
        renderText: (v) => (v as string | null) ?? "—",
      },
      {
        key: "host_name",
        title: t("finance.colHost"),
        dataIndex: "host_name",
        width: 170,
        ellipsis: true,
        render: (v: string | null, r: CeremonyRevenueItem) => (
          <Space direction="vertical" size={0}>
            <Text>{v ?? "—"}</Text>
            {r.host_phone && (
              <Text
                type="secondary"
                style={{ fontSize: 11, direction: "ltr", unicodeBidi: "embed" }}
              >
                {r.host_phone}
              </Text>
            )}
          </Space>
        ),
        renderText: (v) => (v as string | null) ?? "—",
      },
      {
        key: "event_date",
        title: t("finance.colEventDate"),
        dataIndex: "event_date",
        width: 120,
        render: (v: string | null) => formatJalaliDate(v),
        renderText: (v) => formatJalaliDate(v as string | null),
      },
      {
        key: "status",
        title: t("finance.colStatus"),
        dataIndex: "status",
        width: 120,
        render: (v: string) => (
          <Tag color={CEREMONY_STATUS_COLOR[v] ?? "default"}>
            {t(`hostCeremonies.statuses.${v}`, { defaultValue: v })}
          </Tag>
        ),
        renderText: (v) =>
          t(`hostCeremonies.statuses.${v}`, { defaultValue: v as string }),
      },

      // ── the revenue columns this table exists for ───────────────────────
      {
        key: "setup_fee_amount",
        title: t("finance.colSetupFee"),
        dataIndex: "setup_fee_amount",
        width: 150,
        align: "left" as const,
        render: (v: number) => <Money rials={v} />,
        renderText: (v) => String(v ?? 0),
      },
      {
        key: "gift_commission_amount",
        title: t("finance.colGiftCommission"),
        dataIndex: "gift_commission_amount",
        width: 150,
        align: "left" as const,
        render: (v: number) => <Money rials={v} />,
        renderText: (v) => String(v ?? 0),
      },
      {
        key: "invitation_fee_amount",
        title: t("finance.colInvitationFee"),
        dataIndex: "invitation_fee_amount",
        width: 150,
        align: "left" as const,
        // The order count rides along under the amount rather than taking its
        // own column: «۲ سفارش» is what tells an admin whether a large figure
        // is one big send or several, and the table is already wide.
        render: (v: number, r: CeremonyRevenueItem) =>
          v > 0 ? (
            <Space direction="vertical" size={0}>
              <Money rials={v} />
              <Text type="secondary" style={{ fontSize: 11 }}>
                {t("finance.invitationOrderCount", {
                  itemCount: formatNumber(r.invitation_order_count),
                })}
              </Text>
            </Space>
          ) : (
            "—"
          ),
        renderText: (v) => String(v ?? 0),
      },
      {
        key: "total_revenue",
        title: t("finance.colTotalRevenue"),
        dataIndex: "total_revenue",
        width: 160,
        align: "left" as const,
        render: (v: number) => (
          <Text strong>
            <Money rials={v} />
          </Text>
        ),
        renderText: (v) => String(v ?? 0),
      },
      {
        key: "revenue_share_pct",
        title: t("finance.colRevenueShare"),
        dataIndex: "revenue_share_pct",
        width: 120,
        align: "left" as const,
        render: (v: number) => formatPercent(v),
        renderText: (v) => formatPercent(v as number),
      },
      {
        key: "effective_commission_rate",
        title: t("finance.colEffectiveRate"),
        dataIndex: "effective_commission_rate",
        width: 130,
        align: "left" as const,
        // Null means no gift was paid, so the rate has no base. Printing ۰٪
        // there would read as «this ceremony was free», which is a different
        // claim entirely.
        render: (v: number | null) =>
          v === null ? (
            <Text type="secondary" style={{ fontSize: 11 }}>
              {t("finance.noRateHint")}
            </Text>
          ) : (
            formatPercent(v)
          ),
        renderText: (v) =>
          v === null ? t("finance.noRateHint") : formatPercent(v as number),
      },

      // ── volume behind the commission ────────────────────────────────────
      {
        key: "paid_gift_count",
        title: t("finance.colPaidGiftCount"),
        dataIndex: "paid_gift_count",
        width: 110,
        align: "center" as const,
        render: (v: number) => formatNumber(v),
        renderText: (v) => String(v ?? 0),
      },
      {
        key: "gift_amount_total",
        title: t("finance.colGiftAmountTotal"),
        dataIndex: "gift_amount_total",
        width: 160,
        align: "left" as const,
        render: (v: number) => <Money rials={v} />,
        renderText: (v) => String(v ?? 0),
      },
      {
        key: "avg_gift_amount",
        title: t("finance.colAvgGift"),
        dataIndex: "avg_gift_amount",
        width: 150,
        align: "left" as const,
        render: (v: number) => <Money rials={v} />,
        renderText: (v) => String(v ?? 0),
      },

      // ── revenue that was reversed ───────────────────────────────────────
      {
        key: "refunded_gift_count",
        title: t("finance.colRefundedCount"),
        dataIndex: "refunded_gift_count",
        width: 110,
        align: "center" as const,
        render: (v: number) =>
          v > 0 ? <Text type="warning">{formatNumber(v)}</Text> : "—",
        renderText: (v) => String(v ?? 0),
      },
      {
        key: "refunded_commission_amount",
        title: t("finance.colRefundedCommission"),
        dataIndex: "refunded_commission_amount",
        width: 150,
        align: "left" as const,
        render: (v: number) =>
          v > 0 ? (
            <Text type="warning">
              <Money rials={v} />
            </Text>
          ) : (
            "—"
          ),
        renderText: (v) => String(v ?? 0),
      },
      {
        key: "last_revenue_at",
        title: t("finance.colLastRevenue"),
        dataIndex: "last_revenue_at",
        width: 165,
        render: (v: string | null) => formatJalaliDateTime(v),
        renderText: (v) => formatJalaliDateTime(v as string | null),
      },
    ],
    [t],
  );

  const { columns, ExportBar } = useMemo(
    () =>
      withColumnFilters(colsDef, filter, {
        export: { title: t("finance.ceremonyExportTitle") },
      }),
    [colsDef, filter, t],
  );

  const d = q.data;

  return (
    <Card>
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "flex-start",
          flexWrap: "wrap",
          gap: 16,
          marginBottom: 12,
        }}
      >
        <div>
          <Title level={4} style={{ margin: 0 }}>
            {t("finance.ceremonyTableTitle")}
          </Title>
          <Text type="secondary">{t("finance.ceremonyTableSubtitle")}</Text>
        </div>
        <Input.Search
          placeholder={t("finance.ceremonySearchPlaceholder")}
          onSearch={setSearchQ}
          allowClear
          style={{ width: 320 }}
        />
      </div>

      {d?.truncated && (
        <Alert
          type="warning"
          showIcon
          style={{ marginBottom: 12 }}
          message={t("finance.truncatedWarning", {
            shown: formatNumber(d.items.length),
          })}
        />
      )}

      {!!d?.unattributed_revenue && (
        <Alert
          type="warning"
          showIcon
          style={{ marginBottom: 12 }}
          message={t("finance.unattributedWarning", {
            amount: formatNumber(d.unattributed_revenue),
            unit: t("finance.unit"),
          })}
        />
      )}

      <Space wrap style={{ marginBottom: 8 }}>
        <Tag>
          {t("finance.ceremonyCount", {
            itemCount: formatNumber(d?.total ?? 0),
          })}
        </Tag>
      </Space>

      <ExportBar style={{ marginBottom: 8 }} />
      <Table<CeremonyRevenueItem>
        rowKey="ceremony_id"
        size="middle"
        loading={q.isLoading}
        dataSource={filter.filteredData}
        columns={columns}
        scroll={{ x: 2150, y: STACKED_TABLE_BODY_HEIGHT }}
        pagination={persianPagination({ pageSize: 20, showSizeChanger: false, position: ["topLeft"] })}
        locale={{ emptyText: <Empty description={t("finance.noData")} /> }}
        summary={(pageRows) => {
          // Sums the rows currently visible (page + active filters), not the
          // period: a footer that ignored the filter would contradict the
          // column it sits under. The period figure lives in the tiles above.
          const sum = (pick: (r: CeremonyRevenueItem) => number) =>
            pageRows.reduce((acc, r) => acc + pick(r), 0);
          return (
            <Table.Summary fixed>
              <Table.Summary.Row>
                <Table.Summary.Cell index={0} colSpan={5}>
                  <Text strong>{t("finance.summaryRow")}</Text>
                </Table.Summary.Cell>
                <Table.Summary.Cell index={5} align="left">
                  <Text strong>
                    <Money rials={sum((r) => r.setup_fee_amount)} />
                  </Text>
                </Table.Summary.Cell>
                <Table.Summary.Cell index={6} align="left">
                  <Text strong>
                    <Money rials={sum((r) => r.gift_commission_amount)} />
                  </Text>
                </Table.Summary.Cell>
                <Table.Summary.Cell index={7} align="left">
                  <Text strong>
                    <Money rials={sum((r) => r.invitation_fee_amount)} />
                  </Text>
                </Table.Summary.Cell>
                <Table.Summary.Cell index={8} align="left">
                  <Text strong>
                    <Money rials={sum((r) => r.total_revenue)} />
                  </Text>
                </Table.Summary.Cell>
                <Table.Summary.Cell index={9} colSpan={10} />
              </Table.Summary.Row>
            </Table.Summary>
          );
        }}
      />
    </Card>
  );
}

export default function FinancialDashboardPage() {
  const { t } = useTranslation();

  // Defaults to the current *Jalali* month; the Gregorian month it used to
  // default to straddles two Jalali months, so the figures never lined up with
  // the month being reported on.
  const defaultRange = useMemo(() => currentJalaliMonthFull(), []);
  const [range, setRange] = useState<IsoDateRange>(defaultRange);
  const [breakdown, setBreakdown] = useState<BreakdownKind | null>(null);
  const [queryRange, setQueryRange] = useState<[string, string]>([
    defaultRange[0] ?? "",
    defaultRange[1] ?? "",
  ]);

  const summaryQ = useQuery({
    queryKey: ["admin-finance", "revenue-summary", queryRange[0], queryRange[1]],
    queryFn: () =>
      api.get<RevenueSummary>(endpoints.finance.revenueSummary, {
        from: queryRange[0],
        to: queryRange[1],
      }),
    staleTime: 60_000,
  });

  const handleRangeChange = useCallback((v: IsoDateRange) => {
    if (v[0] && v[1]) setRange(v);
  }, []);

  const handleSearch = () => {
    const [from, to] = range;
    if (from && to) setQueryRange([from, to]);
  };

  if (summaryQ.isError) {
    void message.error(mapBackendError(summaryQ.error, t));
  }

  const d = summaryQ.data;

  const cards = d
    ? [
        {
          key: "setup",
          icon: <BankOutlined style={{ fontSize: 24, color: "#1677ff" }} />,
          label: t("finance.setupFeeTotal"),
          value: formatNumber(d.setup_fee_total),
          suffix: t("finance.unit"),
          drillDown: "setup_fee" as BreakdownKind,
        },
        {
          key: "commission",
          icon: <PercentageOutlined style={{ fontSize: 24, color: "#52c41a" }} />,
          label: t("finance.giftCommissionTotal"),
          value: formatNumber(d.gift_commission_total),
          suffix: t("finance.unit"),
          drillDown: "gift_commission" as BreakdownKind,
        },
        {
          key: "invitation",
          icon: <MailOutlined style={{ fontSize: 24, color: "#eb2f96" }} />,
          label: t("finance.invitationFeeTotal"),
          value: formatNumber(d.invitation_fee_total),
          suffix: t("finance.unit"),
          drillDown: "invitation_fee" as BreakdownKind,
        },
        {
          key: "gifts",
          icon: <GiftOutlined style={{ fontSize: 24, color: "#fa8c16" }} />,
          label: t("finance.periodGiftCount"),
          value: formatNumber(d.period_gift_count),
          suffix: "",
          drillDown: null,
        },
        {
          key: "ceremonies",
          icon: <CalendarOutlined style={{ fontSize: 24, color: "#722ed1" }} />,
          label: t("finance.periodCeremonyCount"),
          value: formatNumber(d.period_ceremony_count),
          suffix: "",
          drillDown: null,
        },
      ]
    : [];

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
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
              {t("finance.title")}
            </Title>
            <Text type="secondary">{t("finance.subtitle")}</Text>
          </div>
          <Space wrap>
            <JalaliRangePicker
              value={range}
              onChange={handleRangeChange}
              allowClear={false}
            />
            <Button
              type="primary"
              loading={summaryQ.isFetching}
              onClick={handleSearch}
            >
              {t("finance.search")}
            </Button>
          </Space>
        </div>
      </Card>

      {summaryQ.isLoading && (
        <Card>
          <div style={{ textAlign: "center", padding: 40 }}>
            <Spin size="large" />
          </div>
        </Card>
      )}

      {d && (
        <Row gutter={[16, 16]}>
          {/* Five tiles do not divide 24 columns, so the breakpoints step
              1 → 2 → 3 → 5 rather than leaving a lone tile stranded on a
              second row at every width above tablet. */}
          {cards.map((c) => (
            <Col key={c.key} xs={24} sm={12} lg={8} xxl={4}>
              <Card
                hoverable={!!c.drillDown}
                onClick={c.drillDown ? () => setBreakdown(c.drillDown) : undefined}
                role={c.drillDown ? "button" : undefined}
                tabIndex={c.drillDown ? 0 : undefined}
                onKeyDown={
                  c.drillDown
                    ? (e) => {
                        if (e.key === "Enter" || e.key === " ") {
                          e.preventDefault();
                          setBreakdown(c.drillDown);
                        }
                      }
                    : undefined
                }
                style={c.drillDown ? { cursor: "pointer" } : undefined}
              >
                <div style={{ display: "flex", alignItems: "center", gap: 16 }}>
                  {c.icon}
                  <Statistic
                    title={
                      c.drillDown ? (
                        // Underlined so the tile reads as a link before it is
                        // hovered — hover alone is invisible on touch.
                        <Space size={4}>
                          <a onClick={(e) => e.preventDefault()}>{c.label}</a>
                          <UnorderedListOutlined style={{ fontSize: 12, opacity: 0.65 }} />
                        </Space>
                      ) : (
                        c.label
                      )
                    }
                    value={c.value}
                    suffix={c.suffix || undefined}
                    formatter={(v) => String(v)}
                  />
                </div>
              </Card>
            </Col>
          ))}
        </Row>
      )}

      {!summaryQ.isLoading && !d && !summaryQ.isError && (
        <Card>
          <Empty description={t("finance.noData")} />
        </Card>
      )}

      <CeremonyRevenueTable range={queryRange} />


      <BreakdownModal
        kind={breakdown}
        range={queryRange}
        onClose={() => setBreakdown(null)}
      />
    </Space>
  );
}
