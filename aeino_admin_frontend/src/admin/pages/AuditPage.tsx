import { useCallback, useMemo, useState } from "react";
import {
  Button,
  Card,
  Descriptions,
  Drawer,
  message,
  Space,
  Table,
  Tag,
  Typography,
} from "antd";
import { DownloadOutlined, ReloadOutlined } from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import { api, endpoints, mapBackendError } from "@api";
import type { AuditLog, AuditLogList } from "@shared/types/models";
import { JalaliRangePicker } from "@shared/components/JalaliRangePicker";
import { downloadBlob } from "@shared/utils/download";
import { formatJalaliDateTime, httpStatusColor } from "@shared/utils/format";
import {
  isoDateToEndInstant,
  isoDateToStartInstant,
  type IsoDateRange,
} from "@shared/utils/jalali";
import { useTableFilter } from "@shared/hooks/useTableFilter";
import { withColumnFilters, type ExportableColumn } from "@shared/hooks/withColumnFilters";
import { persianPagination } from "@shared/utils/pagination";
import { FitTableCard } from "@shared/components/FitTableCard";

const { Title, Text } = Typography;

export default function AuditPage() {
  const { t } = useTranslation();
  // Actor / path / method / status / IP used to be a second search form above the
  // table. Every one of them is already a filter on its own column, so the form
  // was a duplicate set of controls that disagreed with the column filters
  // whenever the two were used together. Date is the one axis the columns cannot
  // serve, because the table is server-paginated: a column filter only ever sees
  // the page in front of it, so narrowing by date has to happen server-side.
  const [range, setRange] = useState<IsoDateRange>([null, null]);
  const [appliedRange, setAppliedRange] = useState<IsoDateRange>([null, null]);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(50);
  const [detail, setDetail] = useState<AuditLog | null>(null);
  const [exporting, setExporting] = useState(false);

  const dateParams = useMemo(
    () => ({
      from_date: isoDateToStartInstant(appliedRange[0]),
      to_date: isoDateToEndInstant(appliedRange[1]),
    }),
    [appliedRange],
  );

  const q = useQuery({
    queryKey: ["audit", "logs", dateParams, page, pageSize],
    queryFn: () =>
      api.get<AuditLogList>(endpoints.audit.logs, {
        ...dateParams,
        page,
        page_size: pageSize,
      }),
  });

  const pageData = q.data?.items ?? [];
  const tableFilter = useTableFilter(pageData);

  const columnsDef = useMemo(
    (): ExportableColumn<AuditLog>[] => [
      {
        key: "created_at",
        title: t("audit.createdAt"),
        dataIndex: "created_at",
        width: 160,
        render: (v: string) => <span dir="ltr">{formatJalaliDateTime(v)}</span>,
        renderText: (v) => formatJalaliDateTime(v as string),
      },
      {
        key: "actor_user_id",
        title: t("audit.actor"),
        dataIndex: "actor_user_id",
        width: 200,
        render: (_: unknown, r: AuditLog) => {
          if (!r.actor_user_id) return <Tag>{t("audit.anonymous")}</Tag>;
          const identifier = r.actor_email ?? r.actor_phone ?? `#${r.actor_user_id}`;
          return (
            <Space size={4}>
              <Tag color="cyan">{r.actor_role ?? "?"}</Tag>
              <code style={{ direction: "ltr", unicodeBidi: "embed" }}>{identifier}</code>
            </Space>
          );
        },
        renderText: (_: unknown, r: AuditLog) =>
          r.actor_user_id
            ? `${r.actor_role ?? ""} ${r.actor_email ?? r.actor_phone ?? `#${r.actor_user_id}`}`.trim()
            : t("audit.anonymous"),
      },
      {
        key: "request_method",
        title: t("audit.method"),
        dataIndex: "request_method",
        width: 80,
        render: (v: string) => <Tag>{v}</Tag>,
        renderText: (v) => String(v ?? ""),
      },
      {
        key: "status_code",
        title: t("audit.status"),
        dataIndex: "status_code",
        width: 80,
        render: (v: number) => <Tag color={httpStatusColor(v)}>{v}</Tag>,
        renderText: (v) => String(v ?? ""),
      },
      {
        key: "request_path",
        title: t("audit.path"),
        dataIndex: "request_path",
        align: "left" as const,
        ellipsis: true,
        render: (v: string) => (
          <code style={{ fontSize: 12, direction: "ltr", unicodeBidi: "embed" }}>{v}</code>
        ),
        renderText: (v) => String(v ?? ""),
      },
      {
        key: "ip_address",
        title: t("audit.ip"),
        dataIndex: "ip_address",
        width: 130,
        renderText: (v) => String(v ?? ""),
      },
      {
        key: "duration_ms",
        title: t("audit.duration"),
        dataIndex: "duration_ms",
        width: 100,
        render: (v: number) => `${v} ms`,
        renderText: (v) => `${String(v ?? 0)} ms`,
      },
    ],
    [t]
  );

  const { columns, ExportBar } = useMemo(
    () =>
      withColumnFilters(columnsDef, tableFilter, {
        export: { title: t("audit.title") },
      }),
    [columnsDef, tableFilter, t]
  );

  // Applied on pick rather than behind a search button: the range is the only
  // control left, so a button would be one extra click for every use of it.
  const handleRangeChange = useCallback((next: IsoDateRange) => {
    setRange(next);
    setAppliedRange(next);
    setPage(1);
  }, []);

  const handleRefetch = useCallback(() => {
    void q.refetch();
  }, [q]);

  const closeDetail = useCallback(() => setDetail(null), []);

  const handleExport = useCallback(async () => {
    setExporting(true);
    try {
      // Export the same slice the table is showing — an export that ignored the
      // range would hand back the whole log and look like the filter failed.
      const { blob, filename, truncated } = await api.getBlob(endpoints.audit.export, {
        ...dateParams,
      });
      downloadBlob(blob, filename);
      if (truncated) {
        void message.warning(t("audit.exportTruncated"));
      } else {
        void message.success(t("audit.exportSuccess"));
      }
    } catch (err) {
      void message.error(mapBackendError(err, t));
    } finally {
      setExporting(false);
    }
  }, [dateParams, t]);

  return (
    // `.fit-page` fills the Content area and stacks its children; only the table
    // card grows, and it scrolls internally so the header stays anchored.
    <div className="fit-page">
      {/* ── Header Card — never scrolls away ── */}
      <Card>
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            flexWrap: "wrap",
            gap: 12,
          }}
        >
          <Space wrap>
            <Title level={3} style={{ margin: 0 }}>
              {t("audit.title")}
            </Title>
            <JalaliRangePicker value={range} onChange={handleRangeChange} />
          </Space>
          <Space>
            <Button icon={<ReloadOutlined />} onClick={handleRefetch} />
            <Button
              icon={<DownloadOutlined />}
              loading={exporting}
              onClick={() => void handleExport()}
              title={t("audit.exportHint")}
            >
              {t("audit.export")}
            </Button>
          </Space>
        </div>
      </Card>

      {/* ── Table Card — fills remaining space, clips overflow so Content can't scroll ── */}
      <FitTableCard toolbar={<ExportBar />}>
        {(scrollY) => (
          <Table<AuditLog>
            rowKey="id"
            size="small"
            dataSource={tableFilter.filteredData}
            loading={q.isLoading}
            pagination={persianPagination({
              current: page,
              pageSize,
              total: q.data?.total ?? 0,
              position: ["topLeft"],
              pageSizeOptions: [25, 50, 100, 200],
              showSizeChanger: true,
              onChange: (p, ps) => {
                setPage(p);
                setPageSize(ps);
              },
            })}
            onRow={(row) => ({
              onClick: () => setDetail(row),
              style: { cursor: "pointer" },
            })}
            columns={columns}
            scroll={{ x: 900, y: scrollY }}
            locale={{ emptyText: t("audit.noLogs") }}
          />
        )}
      </FitTableCard>

      {/* ── Detail Drawer ── */}
      <Drawer
        title={t("audit.details")}
        open={!!detail}
        onClose={closeDetail}
        width={640}
        destroyOnClose
      >
        {detail && (
          <Descriptions column={1} size="small" bordered>
            <Descriptions.Item label={t("audit.createdAt")}>
              <span dir="ltr">{formatJalaliDateTime(detail.created_at)}</span>
            </Descriptions.Item>
            <Descriptions.Item label={t("audit.actor")}>
              {detail.actor_user_id ? (
                <Space size={4}>
                  <Tag color="cyan">{detail.actor_role ?? "?"}</Tag>
                  <code style={{ direction: "ltr", unicodeBidi: "embed" }}>
                    {detail.actor_email ?? detail.actor_phone ?? `#${detail.actor_user_id}`}
                  </code>
                </Space>
              ) : (
                t("audit.anonymous")
              )}
            </Descriptions.Item>
            <Descriptions.Item label={t("audit.method")}>
              {detail.request_method}
            </Descriptions.Item>
            <Descriptions.Item label={t("audit.path")}>
              <code style={{ direction: "ltr", unicodeBidi: "embed" }}>{detail.request_path}</code>
            </Descriptions.Item>
            <Descriptions.Item label={t("audit.queryString")}>
              {detail.query_string || "—"}
            </Descriptions.Item>
            <Descriptions.Item label={t("audit.status")}>
              <Tag color={httpStatusColor(detail.status_code)}>{detail.status_code}</Tag>
            </Descriptions.Item>
            <Descriptions.Item label={t("audit.duration")}>
              {detail.duration_ms} ms
            </Descriptions.Item>
            <Descriptions.Item label={t("audit.ip")}>
              {detail.ip_address}
            </Descriptions.Item>
            <Descriptions.Item label={t("audit.userAgent")}>
              <Text style={{ wordBreak: "break-word" }}>{detail.user_agent ?? "—"}</Text>
            </Descriptions.Item>
            <Descriptions.Item label={t("audit.requestId")}>
              <code>{detail.request_id ?? "—"}</code>
            </Descriptions.Item>
            {detail.error_code && (
              <Descriptions.Item label={t("audit.errorCode")}>
                <Tag color="red">{detail.error_code}</Tag>
              </Descriptions.Item>
            )}
            <Descriptions.Item label={t("audit.requestBody")}>
              <pre
                style={{
                  direction: "ltr",
                  margin: 0,
                  maxHeight: 320,
                  overflow: "auto",
                  fontSize: 12,
                }}
              >
                {detail.request_body ? JSON.stringify(detail.request_body, null, 2) : "—"}
              </pre>
            </Descriptions.Item>
          </Descriptions>
        )}
      </Drawer>
    </div>
  );
}
