import { useState, useCallback, useMemo } from "react";
import {
  Badge,
  Button,
  Card,
  Descriptions,
  Drawer,
  Input,
  Space,
  Spin,
  Table,
  Tag,
  Tooltip,
  Typography,
} from "antd";
import { LinkOutlined, StopOutlined, WarningFilled } from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import { api, endpoints } from "@api";
import type {
  AdminCeremonyListItem,
  AdminCeremonyListOut,
  AdminCeremonyDetail,
  CeremonyGiftAdminItem,
} from "@shared/types/models";
import { useTableFilter } from "@shared/hooks/useTableFilter";
import { withColumnFilters, type ExportableColumn } from "@shared/hooks/withColumnFilters";
import { formatJalaliDate, formatNumber } from "@shared/utils/format";
import Money from "@shared/components/Money";
import { persianPagination } from "@shared/utils/pagination";
import { NESTED_TABLE_BODY_HEIGHT } from "@shared/utils/tableLayout";
import { FitTableCard } from "@shared/components/FitTableCard";
import CeremonyReportsDrawer from "@admin/components/CeremonyReportsDrawer";
import CeremonySuspendModal from "@admin/components/CeremonySuspendModal";

const { Title, Text } = Typography;
const { Search } = Input;

/** The row a report drawer or suspend dialog is currently pointed at. */
interface CeremonyTarget {
  id: number;
  name: string;
  /**
   * What the operator types back to arm the suspend button. The short code
   * when there is one; a draft has none (ADR 0020 mints it at publish), so it
   * falls back to the row id — still a deliberate transcription, which is the
   * whole point of the pattern.
   */
  confirmToken: string;
}

function toTarget(r: AdminCeremonyListItem): CeremonyTarget {
  return {
    id: r.id,
    name: r.display_name,
    confirmToken: r.short_code ?? String(r.id),
  };
}

export default function HostCeremoniesPage() {
  const { t } = useTranslation();
  const [searchQ, setSearchQ] = useState("");
  const [detailId, setDetailId] = useState<number | null>(null);
  const [reportsTarget, setReportsTarget] = useState<CeremonyTarget | null>(null);
  const [suspendTarget, setSuspendTarget] = useState<CeremonyTarget | null>(null);

  // ── main list ──────────────────────────────────────────────────────────────
  const listQ = useQuery({
    queryKey: ["host-ceremonies", "list", searchQ],
    queryFn: () =>
      api.get<AdminCeremonyListOut>(endpoints.hostCeremonies.list, {
        q: searchQ || undefined,
      }),
    staleTime: 30_000,
  });

  const listData = listQ.data?.items ?? [];
  const listFilter = useTableFilter(listData);

  const listColsDef = useMemo(
    (): ExportableColumn<AdminCeremonyListItem>[] => [
      {
        key: "title",
        title: t("hostCeremonies.colTitle"),
        dataIndex: "title",
        width: 220,
        ellipsis: true,
        render: (_: string, r: AdminCeremonyListItem) => (
          <Space size={4}>
            {/* The alarm. Colour alone never carries state here (CLAUDE.md
                § UI/UX): the icon shape and the numeric badge both say it. */}
            {r.open_report_count > 0 && (
              <Tooltip title={t("hostCeremonies.reportedTooltip", { count: r.open_report_count })}>
                <Badge count={r.open_report_count} size="small" offset={[-2, 2]}>
                  <WarningFilled style={{ color: "#cf1322", fontSize: 16 }} />
                </Badge>
              </Tooltip>
            )}
            {r.active_suspension_count > 0 && (
              <Tooltip title={t("hostCeremonies.suspendedTooltip")}>
                <StopOutlined style={{ color: "#8c8c8c", fontSize: 15 }} />
              </Tooltip>
            )}
            <Button
              type="link"
              size="small"
              icon={<LinkOutlined />}
              style={{ padding: 0, height: "auto" }}
              onClick={() => setDetailId(r.id)}
            >
              {r.display_name}
            </Button>
          </Space>
        ),
        renderText: (v) => String(v ?? ""),
        noExport: false,
      },
      {
        key: "ceremony_type_name_fa",
        title: t("hostCeremonies.colCeremonyType"),
        dataIndex: "ceremony_type_name_fa",
        width: 130,
        ellipsis: true,
      },
      {
        key: "event_date",
        title: t("hostCeremonies.colEventDate"),
        dataIndex: "event_date",
        width: 130,
        render: (v: string) => formatJalaliDate(v),
        renderText: (v) => formatJalaliDate(v as string),
      },
      {
        key: "location_display",
        title: t("hostCeremonies.colLocation"),
        dataIndex: "location_display",
        width: 160,
        ellipsis: true,
        render: (v: string | null) => v ?? "—",
        renderText: (v) => (v as string | null) ?? "—",
      },
      {
        key: "host_name",
        title: t("hostCeremonies.colHostName"),
        dataIndex: "host_name",
        width: 160,
        ellipsis: true,
        render: (v: string | null) => v ?? "—",
        renderText: (v) => (v as string | null) ?? "—",
      },
      {
        key: "paid_gift_count",
        title: t("hostCeremonies.colPaidGiftCount"),
        dataIndex: "paid_gift_count",
        width: 120,
        align: "center" as const,
        renderText: (v) => String(v ?? 0),
      },
      {
        key: "total_paid_gift_amount",
        title: t("hostCeremonies.colTotalPaid"),
        dataIndex: "total_paid_gift_amount",
        width: 150,
        align: "left" as const,
        render: (v: number) => <Money rials={v} />,
        renderText: (v) => String(v ?? 0),
      },
      {
        key: "actions",
        title: t("hostCeremonies.colActions"),
        dataIndex: "id",
        width: 210,
        align: "center" as const,
        // Buttons do not survive a CSV round-trip, and a column of empty cells
        // in an export is worse than no column.
        noExport: true,
        render: (_: number, r: AdminCeremonyListItem) => (
          <Space size={4}>
            {/* Shown only where there is something to read. Every ceremony
                that was ever reported keeps the button, so a resolved case is
                still reachable after its alarm goes out. */}
            {r.report_count > 0 && (
              <Button
                size="small"
                danger={r.open_report_count > 0}
                icon={<WarningFilled />}
                onClick={() => setReportsTarget(toTarget(r))}
              >
                {t("hostCeremonies.viewReports")}
              </Button>
            )}
            <Button
              size="small"
              icon={<StopOutlined />}
              onClick={() => setSuspendTarget(toTarget(r))}
            >
              {t("hostCeremonies.suspend")}
            </Button>
          </Space>
        ),
      },
    ],
    [t]
  );

  const { columns: listColumns, ExportBar: ListExportBar } = useMemo(
    () =>
      withColumnFilters(listColsDef, listFilter, {
        export: { title: t("hostCeremonies.exportTitleList") },
        exclude: [],
      }),
    [listColsDef, listFilter, t]
  );

  const handleSearch = useCallback((v: string) => setSearchQ(v), []);
  const closeDetail = useCallback(() => setDetailId(null), []);

  // ── detail (ceremony + gifts) ──────────────────────────────────────────────
  const detailQ = useQuery({
    queryKey: ["host-ceremonies", "detail", detailId],
    queryFn: () =>
      api.get<AdminCeremonyDetail>(endpoints.hostCeremonies.detail, {
        id: detailId,
      }),
    enabled: detailId !== null,
    staleTime: 0,
  });

  const giftData = detailQ.data?.gifts ?? [];
  const giftFilter = useTableFilter(giftData);

  const giftColsDef = useMemo(
    (): ExportableColumn<CeremonyGiftAdminItem>[] => [
      {
        key: "honoree_name",
        title: t("hostCeremonies.colHonoreeName"),
        dataIndex: "honoree_name",
        width: 160,
        ellipsis: true,
      },
      {
        key: "payer_phone",
        title: t("hostCeremonies.colPayerPhone"),
        dataIndex: "payer_phone",
        width: 130,
        render: (v: string) => (
          <Text code style={{ direction: "ltr", unicodeBidi: "embed", fontSize: 12 }}>
            {v}
          </Text>
        ),
        renderText: (v) => String(v ?? ""),
      },
      {
        key: "amount",
        title: t("hostCeremonies.colAmount"),
        dataIndex: "amount",
        width: 130,
        align: "left" as const,
        render: (v: number) => <Money rials={v} />,
        renderText: (v) => String(v ?? 0),
      },
      {
        key: "commission_amount",
        title: t("hostCeremonies.colCommission"),
        dataIndex: "commission_amount",
        width: 130,
        align: "left" as const,
        render: (v: number) => <Money rials={v} />,
        renderText: (v) => String(v ?? 0),
      },
      {
        key: "total_paid",
        title: t("hostCeremonies.colTotalPaidGift"),
        dataIndex: "total_paid",
        width: 150,
        align: "left" as const,
        render: (v: number) => <Money rials={v} />,
        renderText: (v) => String(v ?? 0),
      },
      {
        key: "status",
        title: t("hostCeremonies.colGiftStatus"),
        dataIndex: "status",
        width: 110,
        render: (v: string) => {
          const colorMap: Record<string, string> = {
            paid: "success",
            pending: "processing",
            failed: "error",
            refunded: "warning",
          };
          const label = t(`hostCeremonies.giftStatuses.${v}`, { defaultValue: v });
          return <Tag color={colorMap[v] ?? "default"}>{label}</Tag>;
        },
        renderText: (v) =>
          t(`hostCeremonies.giftStatuses.${v}`, { defaultValue: v as string }),
      },
      {
        key: "is_proxy_gift",
        title: t("hostCeremonies.colIsProxy"),
        dataIndex: "is_proxy_gift",
        width: 80,
        align: "center" as const,
        render: (v: boolean) => (v ? t("common.yes") : "—"),
        renderText: (v) => ((v as boolean) ? t("common.yes") : "—"),
      },
      {
        key: "paid_at",
        title: t("hostCeremonies.colPaidAt"),
        dataIndex: "paid_at",
        width: 120,
        render: (v: string | null) => formatJalaliDate(v),
        renderText: (v) => formatJalaliDate(v as string | null),
      },
    ],
    [t]
  );

  const { columns: giftColumns, ExportBar: GiftExportBar } = useMemo(
    () =>
      withColumnFilters(giftColsDef, giftFilter, {
        export: {
          title: detailQ.data
            ? `${t("hostCeremonies.exportTitleGifts")} — ${detailQ.data.display_name}`
            : t("hostCeremonies.exportTitleGifts"),
        },
      }),
    [giftColsDef, giftFilter, t, detailQ.data?.display_name]
  );

  // ── render ─────────────────────────────────────────────────────────────────
  return (
    <div className="fit-page">
      <Card>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
          <Space>
            <Title level={3} style={{ margin: 0 }}>
              {t("hostCeremonies.title")}
            </Title>
            {/* The tally is global, not filtered — see svc_list_ceremonies. */}
            {(listQ.data?.open_report_count ?? 0) > 0 && (
              <Tag color="error" icon={<WarningFilled />}>
                {t("hostCeremonies.openReportsBanner", {
                  reportCount: formatNumber(listQ.data?.open_report_count ?? 0),
                })}
              </Tag>
            )}
          </Space>
          <Search
            placeholder={t("hostCeremonies.searchPlaceholder")}
            onSearch={handleSearch}
            allowClear
            style={{ width: 320 }}
          />
        </div>
      </Card>

      <FitTableCard toolbar={<ListExportBar />}>
        {(scrollY) => (
          <Table<AdminCeremonyListItem>
            rowKey="id"
            dataSource={listFilter.filteredData}
            loading={listQ.isLoading}
            pagination={persianPagination({ pageSize: 20, showSizeChanger: false, position: ["topLeft"] })}
            columns={listColumns}
            scroll={{ x: 1100, y: scrollY }}
            size="middle"
          />
        )}
      </FitTableCard>

      {/* ── Detail Drawer ──────────────────────────────────────────────────── */}
      <Drawer
        title={t("hostCeremonies.detailTitle")}
        open={detailId !== null}
        onClose={closeDetail}
        width={860}
        destroyOnClose
      >
        {detailQ.isLoading && (
          <div style={{ textAlign: "center", padding: 48 }}>
            <Spin size="large" />
          </div>
        )}

        {detailQ.data && (
          <Space direction="vertical" size="large" style={{ width: "100%" }}>
            {/* Ceremony metadata */}
            <Descriptions column={2} bordered size="small">
              <Descriptions.Item label={t("hostCeremonies.colTitle")} span={2}>
                <Text strong>{detailQ.data.display_name}</Text>
              </Descriptions.Item>

              <Descriptions.Item label={t("hostCeremonies.colCeremonyType")}>
                {detailQ.data.ceremony_type_name_fa}
              </Descriptions.Item>

              <Descriptions.Item label={t("hostCeremonies.colStatus")}>
                {(() => {
                  // Backend vocabulary (operations/ceremony/models.py). The
                  // previous map named states the server never emits, so a
                  // published or archived ceremony fell through to the default
                  // tag and printed its status in raw English.
                  const colorMap: Record<string, string> = {
                    pending_payment: "processing",
                    published: "success",
                    closed: "purple",
                    archived: "default",
                    expired: "error",
                    draft: "default",
                    active: "success",
                  };
                  const label = t(
                    `hostCeremonies.statuses.${detailQ.data.status}`,
                    { defaultValue: detailQ.data.status }
                  );
                  return (
                    <Tag color={colorMap[detailQ.data.status] ?? "default"}>
                      {label}
                    </Tag>
                  );
                })()}
              </Descriptions.Item>

              <Descriptions.Item label={t("hostCeremonies.colEventDate")}>
                {formatJalaliDate(detailQ.data.event_date)}
              </Descriptions.Item>

              <Descriptions.Item label={t("hostCeremonies.colLocation")}>
                {detailQ.data.location_display ?? "—"}
              </Descriptions.Item>

              <Descriptions.Item label={t("hostCeremonies.colHostName")}>
                {detailQ.data.host_name ?? "—"}
              </Descriptions.Item>

              <Descriptions.Item label={t("hostCeremonies.colHostPhone")}>
                <Text code style={{ direction: "ltr", unicodeBidi: "embed" }}>
                  {detailQ.data.host_phone}
                </Text>
              </Descriptions.Item>

              {detailQ.data.slug && (
                <Descriptions.Item label={t("hostCeremonies.slug")}>
                  <Text code>{detailQ.data.slug}</Text>
                </Descriptions.Item>
              )}

              {detailQ.data.short_code && (
                <Descriptions.Item label={t("hostCeremonies.shortCode")}>
                  <Text code>{detailQ.data.short_code}</Text>
                </Descriptions.Item>
              )}

              {detailQ.data.beneficiary_primary_name && (
                <Descriptions.Item label={t("hostCeremonies.beneficiaryPrimary")}>
                  {detailQ.data.beneficiary_primary_name}
                </Descriptions.Item>
              )}

              {detailQ.data.beneficiary_secondary_name && (
                <Descriptions.Item label={t("hostCeremonies.beneficiarySecondary")}>
                  {detailQ.data.beneficiary_secondary_name}
                </Descriptions.Item>
              )}

              <Descriptions.Item label={t("hostCeremonies.colPaidGiftCount")}>
                {formatNumber(detailQ.data.paid_gift_count)}
              </Descriptions.Item>

              <Descriptions.Item label={t("hostCeremonies.colTotalPaid")}>
                <Money rials={detailQ.data.total_paid_gift_amount} />
              </Descriptions.Item>

              {detailQ.data.published_at && (
                <Descriptions.Item label={t("hostCeremonies.publishedAt")}>
                  {formatJalaliDate(detailQ.data.published_at)}
                </Descriptions.Item>
              )}

              <Descriptions.Item label={t("hostCeremonies.colCreatedAt")}>
                {formatJalaliDate(detailQ.data.created_at)}
              </Descriptions.Item>
            </Descriptions>

            {/* Gifts table */}
            <div>
              <Title level={5} style={{ marginBottom: 8 }}>
                {t("hostCeremonies.giftsSection")}
              </Title>
              <GiftExportBar style={{ marginBottom: 8 }} />
              <Table<CeremonyGiftAdminItem>
                rowKey="id"
                size="small"
                dataSource={giftFilter.filteredData}
                pagination={persianPagination({ pageSize: 15, showSizeChanger: false, position: ["topLeft"] })}
                columns={giftColumns}
                scroll={{ x: 1000, y: NESTED_TABLE_BODY_HEIGHT }}
                locale={{ emptyText: t("table.noData") }}
              />
            </div>
          </Space>
        )}
      </Drawer>

      <CeremonyReportsDrawer
        ceremonyId={reportsTarget?.id ?? null}
        ceremonyName={reportsTarget?.name}
        onClose={() => setReportsTarget(null)}
      />

      <CeremonySuspendModal
        ceremonyId={suspendTarget?.id ?? null}
        ceremonyName={suspendTarget?.name}
        confirmToken={suspendTarget?.confirmToken}
        onClose={() => setSuspendTarget(null)}
      />
    </div>
  );
}
