import { NumberInput } from "@shared/components/NumberInput";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  Button,
  Card,
  Col,
  Descriptions,
  Input,
  Row,
  Statistic,
  Table,
  Tag,
  Typography,
} from "antd";
import { SearchOutlined } from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { api, endpoints } from "@api";
import { formatJalaliDate, formatJalaliDateTime, formatNumber } from "@shared/utils/format";
import type { JourneyEvent, UserJourneyOut } from "@shared/types/models";
import { useTableFilter } from "@shared/hooks/useTableFilter";
import { withColumnFilters, type ExportableColumn } from "@shared/hooks/withColumnFilters";
import { persianPagination } from "@shared/utils/pagination";
import { STACKED_TABLE_BODY_HEIGHT } from "@shared/utils/tableLayout";

const { Title, Text } = Typography;

const EVENT_TYPE_TAG_COLOR: Record<string, string> = {
  "ceremony.created": "purple",
  "ceremony.published": "green",
  "payment.setup_fee.paid": "gold",
  "gift.received": "cyan",
  "gift.refunded": "red",
  "settlement.requested": "blue",
  "settlement.paid": "green",
  "settlement.failed": "red",
};

export default function UserJourneyPage() {
  const { t } = useTranslation();
  const [searchParams] = useSearchParams();
  const [phoneInput, setPhoneInput] = useState("");
  const [userIdInput, setUserIdInput] = useState<number | null>(null);
  const [query, setQuery] = useState<{ phone?: string; user_id?: number } | null>(null);

  // Deep-link support: /support/user-journey?user_id=X or ?phone=Y auto-searches.
  useEffect(() => {
    const uid = searchParams.get("user_id");
    const phone = searchParams.get("phone");
    if (uid) {
      const n = Number(uid);
      if (Number.isFinite(n) && n > 0) {
        setUserIdInput(n);
        setQuery({ user_id: n });
      }
    } else if (phone) {
      setPhoneInput(phone);
      setQuery({ phone });
    }
    // Run once on mount for the initial URL; manual search takes over after.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const { data, isLoading, isError } = useQuery<UserJourneyOut>({
    queryKey: ["admin", "userJourney", query],
    queryFn: () => {
      const params: Record<string, string | number> = {};
      if (query?.phone) params.phone = query.phone;
      if (query?.user_id) params.user_id = query.user_id;
      return api.get<UserJourneyOut>(endpoints.support.userJourney, params);
    },
    enabled: !!query,
    staleTime: 0,
  });

  function handleSearch() {
    if (!phoneInput && !userIdInput) return;
    const q: { phone?: string; user_id?: number } = {};
    if (phoneInput) q.phone = phoneInput.trim();
    if (userIdInput) q.user_id = userIdInput;
    setQuery(q);
  }

  const handlePhoneChange = useCallback((e: React.ChangeEvent<HTMLInputElement>) => setPhoneInput(e.target.value), []);
  const handleUserIdChange = useCallback((v: number | null) => setUserIdInput(v), []);

  // The hook has to run on every render, so the source is read defensively —
  // the table itself only mounts once `data` resolves.
  const eventRows = useMemo(() => data?.events ?? [], [data]);
  const tableFilter = useTableFilter(eventRows);

  const journeyColumns = useMemo<ExportableColumn<JourneyEvent>[]>(() => [
    {
      title: t("userJourney.eventTime"),
      dataIndex: "timestamp",
      key: "timestamp",
      width: 180,
      render: (v: string) => formatJalaliDateTime(v),
      sorter: (a, b) => a.timestamp.localeCompare(b.timestamp),
    },
    {
      title: t("userJourney.eventType"),
      dataIndex: "event_type",
      key: "event_type",
      width: 200,
      render: (v: string) => (
        <Tag color={EVENT_TYPE_TAG_COLOR[v] ?? "default"}>
          {t(`userJourney.eventTypes.${v}`, { defaultValue: v })}
        </Tag>
      ),
      filters: Object.keys(EVENT_TYPE_TAG_COLOR).map((k) => ({
        text: t(`userJourney.eventTypes.${k}`, { defaultValue: k }),
        value: k,
      })),
      onFilter: (value, record) => record.event_type === value,
    },
    {
      title: t("userJourney.eventCeremony"),
      dataIndex: "ceremony_title",
      key: "ceremony_title",
      ellipsis: true,
    },
    {
      title: t("userJourney.eventAmount"),
      dataIndex: "amount",
      key: "amount",
      width: 140,
      align: "left",
      render: (v: number | null) =>
        v != null ? (
          <Text style={{ direction: "ltr", unicodeBidi: "embed" }}>
            {formatNumber(v)} {t("userJourney_ext.unitRial")}
          </Text>
        ) : (
          "—"
        ),
    },
    {
      title: t("userJourney_ext.descriptionCol"),
      dataIndex: "label",
      key: "label",
      ellipsis: true,
    },
  ], [t]);

  const { columns, ExportBar } = useMemo(
    () =>
      withColumnFilters(journeyColumns, tableFilter, {
        export: { title: t("userJourney.pageTitle") },
      }),
    [journeyColumns, tableFilter, t],
  );

  return (
    <div>
      <Title level={4}>{t("userJourney.pageTitle")}</Title>

      {/* Search bar */}
      <Card style={{ marginBottom: 20 }}>
        <Row gutter={12} align="middle">
          <Col flex="auto">
            <Input
              placeholder={t("userJourney.searchByPhone")}
              value={phoneInput}
              onChange={handlePhoneChange}
              onPressEnter={handleSearch}
              allowClear
            />
          </Col>
          <Col>
            <NumberInput grouping={false}
              placeholder={t("userJourney.searchByUserId")}
              value={userIdInput}
              onChange={handleUserIdChange}
              style={{ width: 160 }}
              min={1}
            />
          </Col>
          <Col>
            <Button
              type="primary"
              icon={<SearchOutlined />}
              onClick={handleSearch}
              loading={isLoading}
            >
              {t("userJourney.searchBtn")}
            </Button>
          </Col>
        </Row>
      </Card>

      {isError && (
        <Card style={{ marginBottom: 20 }}>
          <Text type="danger">{t("userJourney.noResult")}</Text>
        </Card>
      )}

      {data && (
        <>
          {/* User identity summary */}
          <Card style={{ marginBottom: 16 }}>
            <Descriptions column={3} size="small" bordered>
              <Descriptions.Item label={t("judicialReport.name")}>
                {data.full_name ?? "—"}
              </Descriptions.Item>
              <Descriptions.Item label={t("userJourney_ext.phoneLabel")}>
                <Text style={{ direction: "ltr", unicodeBidi: "embed" }}>{data.phone}</Text>
              </Descriptions.Item>
              <Descriptions.Item label={t("judicialReport.nationalId")}>
                {data.national_id ?? "—"}
              </Descriptions.Item>
              <Descriptions.Item label={t("userJourney_ext.kycStatusLabel")}>
                <Tag
                  color={
                    data.kyc_status === "verified"
                      ? "green"
                      : data.kyc_status === "rejected"
                      ? "red"
                      : "default"
                  }
                >
                  {data.kyc_status}
                </Tag>
              </Descriptions.Item>
              <Descriptions.Item label={t("userJourney_ext.accountStatus")}>
                <Tag color={data.is_active ? "green" : "red"}>
                  {data.is_active ? t("hostUsers.active") : t("common.deactivate")}
                </Tag>
              </Descriptions.Item>
              {data.suspended_at && (
                <Descriptions.Item label={t("userJourney_ext.suspendedAt")}>
                  {formatJalaliDate(data.suspended_at)}
                </Descriptions.Item>
              )}
            </Descriptions>
          </Card>

          {/* Summary statistics */}
          <Card title={t("userJourney.summary")} style={{ marginBottom: 16 }}>
            <Row gutter={16}>
              <Col span={6}>
                <Statistic title={t("userJourney.totalCeremonies")} value={formatNumber(data.total_ceremonies)} />
              </Col>
              <Col span={6}>
                <Statistic
                  title={t("userJourney.totalGiftsReceived")}
                  value={formatNumber(data.total_gifts_received)}
                />
              </Col>
              <Col span={6}>
                <Statistic
                  title={t("userJourney.totalGiftsAmount")}
                  value={formatNumber(data.total_gifts_received_amount)}
                  suffix={t("userJourney_ext.unitRial")}
                />
              </Col>
              <Col span={6}>
                <Statistic
                  title={t("userJourney.totalSettledAmount")}
                  value={formatNumber(data.total_settlements_paid_amount)}
                  suffix={t("userJourney_ext.unitRial")}
                />
              </Col>
            </Row>
          </Card>

          {/* Timeline */}
          <Card title={t("userJourney.timeline")}>
            <ExportBar style={{ marginBottom: 8 }} />
            <Table<JourneyEvent>
              dataSource={tableFilter.filteredData}
              columns={columns}
              rowKey={(r) => `${r.event_type}-${r.timestamp}`}
              pagination={persianPagination({ pageSize: 20, position: ["topLeft"] })}
              size="small"
              scroll={{ x: 900, y: STACKED_TABLE_BODY_HEIGHT }}
            />
          </Card>
        </>
      )}
    </div>
  );
}
