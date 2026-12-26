import { NumberInput } from "@shared/components/NumberInput";
import { Card, Table, Tag, Typography, Space, Button } from "antd";
import { ReloadOutlined } from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { useCallback, useMemo, useState } from "react";

import { api, endpoints } from "@api";
import type { LoginEvent, LoginEventList } from "@shared/types/models";
import { JalaliRangePicker } from "@shared/components/JalaliRangePicker";
import { FitTableCard } from "@shared/components/FitTableCard";
import { formatJalaliDateTime } from "@shared/utils/format";
import {
  isoDateToEndInstant,
  isoDateToStartInstant,
  type IsoDateRange,
} from "@shared/utils/jalali";
import { useTableFilter } from "@shared/hooks/useTableFilter";
import { withColumnFilters, type ExportableColumn } from "@shared/hooks/withColumnFilters";
import { persianPagination } from "@shared/utils/pagination";

const { Text } = Typography;

const EVENT_TYPE_FA: Record<string, string> = {
  "host.login_verify_otp": "ورود OTP",
  "host.login_otp_fail": "OTP نادرست",
  "host.logout": "خروج",
  "admin.login_password_ok": "رمز عبور صحیح",
  "admin.login_password_fail": "رمز عبور نادرست",
  "admin.login_totp_ok": "TOTP صحیح",
  "admin.login_totp_fail": "TOTP نادرست",
  "admin.logout": "خروج ادمین",
  "admin.ip_mismatch": "IP نامتطابق",
  "admin.session_revoked": "نشست لغو شد",
};

function eventLabel(v: string): string {
  return EVENT_TYPE_FA[v] ?? v;
}

export default function LoginEventsPage() {
  const { t } = useTranslation();
  const [userId, setUserId] = useState<number | null>(null);
  const [range, setRange] = useState<IsoDateRange>([null, null]);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(50);

  // Server-side, because the list is paginated: filtering a login history by
  // date on the client would only ever search the page on screen, which for an
  // investigation ("was this account touched last Thursday?") is the wrong
  // answer rather than a partial one.
  const dateParams = useMemo(
    () => ({
      from_date: isoDateToStartInstant(range[0]),
      to_date: isoDateToEndInstant(range[1]),
    }),
    [range],
  );

  const q = useQuery({
    queryKey: ["audit", "login-events", userId, dateParams, page, pageSize],
    queryFn: () =>
      api.get<LoginEventList>(endpoints.audit.loginEvents, {
        user_id: userId ?? undefined,
        ...dateParams,
        page,
        page_size: pageSize,
      }),
  });

  const pageData = useMemo(() => q.data?.items ?? [], [q.data]);
  const tableFilter = useTableFilter(pageData);

  const handleRangeChange = useCallback((next: IsoDateRange) => {
    setRange(next);
    setPage(1);
  }, []);

  const handleUserIdChange = useCallback((v: number | null) => {
    setUserId(v);
    setPage(1);
  }, []);

  const handleRefetch = useCallback(() => {
    void q.refetch();
  }, [q]);

  const columnsDef = useMemo(
    (): ExportableColumn<LoginEvent>[] => [
      {
        key: "created_at",
        title: t("audit.createdAt"),
        dataIndex: "created_at",
        width: 175,
        render: (v: string) => <span dir="ltr">{formatJalaliDateTime(v)}</span>,
        renderText: (v) => formatJalaliDateTime(v as string),
      },
      {
        key: "phone",
        title: t("audit.actor"),
        dataIndex: "phone",
        width: 180,
        render: (_: string | null, r: LoginEvent) => {
          const identifier = r.email ?? r.phone;
          return identifier ? (
            <code dir="ltr">{identifier}</code>
          ) : (
            <Text type="secondary">#{r.user_id}</Text>
          );
        },
        renderText: (_: unknown, r: LoginEvent) => r.email ?? r.phone ?? `#${r.user_id}`,
      },
      {
        key: "event_type",
        title: t("loginEventsPage.colEvent"),
        dataIndex: "event_type",
        width: 160,
        render: (v: string, r: LoginEvent) => {
          const color = r.success ? (v.includes("admin") ? "blue" : "green") : "red";
          return <Tag color={color}>{eventLabel(v)}</Tag>;
        },
        renderText: (v) => eventLabel(String(v ?? "")),
      },
      {
        key: "success",
        title: t("loginEventsPage.colSuccess"),
        dataIndex: "success",
        width: 90,
        render: (v: boolean) =>
          v ? <Tag color="green">{t("common.yes")}</Tag> : <Tag color="red">{t("common.no")}</Tag>,
        renderText: (v) => (v ? t("common.yes") : t("common.no")),
      },
      {
        key: "ip_address",
        title: t("audit.ip"),
        dataIndex: "ip_address",
        width: 130,
        render: (v: string) => <span dir="ltr">{v}</span>,
        renderText: (v) => String(v ?? ""),
      },
      {
        key: "user_agent",
        title: t("audit.userAgent"),
        dataIndex: "user_agent",
        ellipsis: true,
        render: (v: string) => (
          <Text type="secondary" style={{ fontSize: 11 }}>
            {v ?? "—"}
          </Text>
        ),
        renderText: (v) => String(v ?? ""),
      },
    ],
    [t],
  );

  const { columns, ExportBar } = useMemo(
    () =>
      withColumnFilters(columnsDef, tableFilter, {
        export: { title: t("audit.loginEventsTitle") },
      }),
    [columnsDef, tableFilter, t],
  );

  return (
    <div className="fit-page">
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
          <div>
            <Text strong style={{ fontSize: 18 }}>
              {t("audit.loginEventsTitle")}
            </Text>
            <br />
            <Text type="secondary" style={{ fontSize: 12 }}>
              {t("loginEventsPage.description")}
            </Text>
          </div>
          <Space wrap>
            <JalaliRangePicker value={range} onChange={handleRangeChange} />
            {/* Kept as a server-side control rather than folded into the column
                filters: the actor column shows email/phone, so filtering it
                cannot answer "everything for user #42" across pages. */}
            <NumberInput grouping={false}
              min={1}
              value={userId}
              onChange={handleUserIdChange}
              placeholder={t("audit.filterByActor")}
              style={{ width: 150 }}
            />
            <Button icon={<ReloadOutlined />} onClick={handleRefetch} />
          </Space>
        </div>
      </Card>

      <FitTableCard toolbar={<ExportBar />}>
        {(scrollY) => (
          <Table<LoginEvent>
            rowKey="id"
            size="small"
            dataSource={tableFilter.filteredData}
            loading={q.isLoading}
            pagination={persianPagination({
              current: page,
              pageSize,
              total: q.data?.total ?? 0,
              position: ["topLeft"],
              pageSizeOptions: [25, 50, 100],
              showSizeChanger: true,
              onChange: (p, ps) => {
                setPage(p);
                setPageSize(ps);
              },
            })}
            columns={columns}
            scroll={{ x: 900, y: scrollY }}
          />
        )}
      </FitTableCard>
    </div>
  );
}
