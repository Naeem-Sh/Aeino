import { NumberInput } from "@shared/components/NumberInput";
import { useCallback, useMemo, useRef, useState } from "react";
import {
  Button,
  Card,
  Col,
  Collapse,
  Descriptions,
  Input,
  Row,
  Space,
  Statistic,
  Table,
  Tag,
  Typography,
} from "antd";
import { PrinterOutlined, SearchOutlined } from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { api, endpoints } from "@api";
import { formatJalaliDate, formatJalaliDateTime, formatNumber } from "@shared/utils/format";
import { useTableFilter } from "@shared/hooks/useTableFilter";
import { withColumnFilters, type ExportableColumn } from "@shared/hooks/withColumnFilters";
import type {
  JudicialCeremonyItem,
  JudicialGiftItem,
  JudicialReportOut,
  JudicialSettlementItem,
} from "@shared/types/models";

const { Title, Text } = Typography;

const KYC_COLOR: Record<string, string> = {
  verified: "green",
  submitted: "blue",
  rejected: "red",
  none: "default",
};

const GIFT_STATUS_COLOR: Record<string, string> = {
  paid: "green",
  refunded: "orange",
  failed: "red",
  pending: "default",
};

const SETTLEMENT_STATUS_COLOR: Record<string, string> = {
  paid: "green",
  processing: "blue",
  requested: "default",
  failed: "red",
};

function GiftTable({ gifts }: { gifts: JudicialGiftItem[] }) {
  const { t } = useTranslation();
  const tableFilter = useTableFilter(gifts);

  const cols = useMemo<ExportableColumn<JudicialGiftItem>[]>(() => [
    { title: t("judicialReport.colId"), dataIndex: "gift_id", key: "gift_id", width: 70 },
    {
      title: t("judicialReport.colAmountRial"),
      dataIndex: "amount",
      key: "amount",
      render: (v: number) => formatNumber(v),
    },
    {
      title: t("judicialReport.colCommission"),
      dataIndex: "commission_amount",
      key: "commission_amount",
      render: (v: number) => formatNumber(v),
    },
    {
      title: t("judicialReport.colHonoreeName"),
      dataIndex: "honoree_name",
      key: "honoree_name",
    },
    {
      title: t("judicialReport.colStatus"),
      dataIndex: "status",
      key: "status",
      render: (v: string) => <Tag color={GIFT_STATUS_COLOR[v] ?? "default"}>{v}</Tag>,
    },
    {
      title: t("judicialReport.colPaidAt"),
      dataIndex: "paid_at",
      key: "paid_at",
      render: (v: string | null) => formatJalaliDate(v),
    },
  ], [t]);

  const { columns, ExportBar } = useMemo(
    () =>
      withColumnFilters(cols, tableFilter, {
        export: { title: t("judicialReport.gifts") },
      }),
    [cols, tableFilter, t],
  );
  return (
    <>
      <ExportBar style={{ marginBottom: 8 }} />
      {/* Deliberately *not* given a scrolling body, unlike every other table in
          the panel: this page is printed via `window.print()` as a judicial
          record, and a scrolling body prints only the rows that happen to be in
          view. It sits inside a collapsed panel, so it cannot stretch the page
          until an operator opens it. */}
      <Table<JudicialGiftItem>
        dataSource={tableFilter.filteredData}
        columns={columns}
        rowKey="gift_id"
        size="small"
        pagination={false}
        scroll={{ x: 1000 }}
      />
    </>
  );
}

function SettlementTable({ settlements }: { settlements: JudicialSettlementItem[] }) {
  const { t } = useTranslation();
  const tableFilter = useTableFilter(settlements);

  const cols = useMemo<ExportableColumn<JudicialSettlementItem>[]>(() => [
    { title: t("judicialReport.colId"), dataIndex: "settlement_id", key: "settlement_id", width: 70 },
    {
      title: t("judicialReport.colAmountRial"),
      dataIndex: "amount",
      key: "amount",
      render: (v: number) => formatNumber(v),
    },
    {
      title: t("judicialReport.colStatus"),
      dataIndex: "status",
      key: "status",
      render: (v: string) => <Tag color={SETTLEMENT_STATUS_COLOR[v] ?? "default"}>{v}</Tag>,
    },
    { title: "IBAN", dataIndex: "iban_snapshot", key: "iban_snapshot" },
    {
      title: t("judicialReport.colRequestedAt"),
      dataIndex: "created_at",
      key: "created_at",
      render: (v: string) => formatJalaliDate(v),
    },
    {
      title: t("judicialReport.colProcessedAt"),
      dataIndex: "processed_at",
      key: "processed_at",
      render: (v: string | null) => formatJalaliDate(v),
    },
  ], [t]);

  const { columns, ExportBar } = useMemo(
    () =>
      withColumnFilters(cols, tableFilter, {
        export: { title: t("judicialReport.settlements") },
      }),
    [cols, tableFilter, t],
  );
  return (
    <>
      <ExportBar style={{ marginBottom: 8 }} />
      <Table<JudicialSettlementItem>
        dataSource={tableFilter.filteredData}
        columns={columns}
        rowKey="settlement_id"
        size="small"
        pagination={false}
        scroll={{ x: 1000 }}
      />
    </>
  );
}

export default function JudicialReportPage() {
  const { t } = useTranslation();
  const printRef = useRef<HTMLDivElement>(null);

  const [phoneInput, setPhoneInput] = useState("");
  const [userIdInput, setUserIdInput] = useState<number | null>(null);
  const [ceremonyIdInput, setCeremonyIdInput] = useState<number | null>(null);
  const [query, setQuery] = useState<{
    phone?: string;
    user_id?: number;
    ceremony_id?: number;
  } | null>(null);

  const { data, isLoading, isError } = useQuery<JudicialReportOut>({
    queryKey: ["admin", "judicialReport", query],
    queryFn: () => {
      const params: Record<string, string | number> = {};
      if (query?.phone) params.phone = query.phone;
      if (query?.user_id) params.user_id = query.user_id;
      if (query?.ceremony_id) params.ceremony_id = query.ceremony_id;
      return api.get<JudicialReportOut>(endpoints.legal.judicialReport, params);
    },
    enabled: !!query,
    staleTime: 0,
  });

  const handlePhoneChange = useCallback((e: React.ChangeEvent<HTMLInputElement>) => setPhoneInput(e.target.value), []);
  const handleUserIdChange = useCallback((v: number | null) => setUserIdInput(v), []);
  const handleCeremonyIdChange = useCallback((v: number | null) => setCeremonyIdInput(v), []);

  function handleSearch() {
    if (!phoneInput && !userIdInput && !ceremonyIdInput) return;
    const q: NonNullable<typeof query> = {};
    if (phoneInput) q.phone = phoneInput.trim();
    if (userIdInput) q.user_id = userIdInput;
    if (ceremonyIdInput) q.ceremony_id = ceremonyIdInput;
    setQuery(q);
  }

  function handlePrint() {
    window.print();
  }

  return (
    <div>
      <Title level={4}>{t("judicialReport.pageTitle")}</Title>

      {/* Search */}
      <Card style={{ marginBottom: 20 }}>
        <Text type="secondary" style={{ display: "block", marginBottom: 12 }}>
          {t("judicialReport.searchHint")}
        </Text>
        <Row gutter={12} align="middle">
          <Col flex="auto">
            <Input
              placeholder={t("judicialReport.phone")}
              value={phoneInput}
              onChange={handlePhoneChange}
              onPressEnter={handleSearch}
              allowClear
            />
          </Col>
          <Col>
            <NumberInput grouping={false}
              placeholder={t("judicialReport.userId")}
              value={userIdInput}
              onChange={handleUserIdChange}
              style={{ width: 140 }}
              min={1}
            />
          </Col>
          <Col>
            <NumberInput grouping={false}
              placeholder={t("judicialReport.ceremonyId")}
              value={ceremonyIdInput}
              onChange={handleCeremonyIdChange}
              style={{ width: 150 }}
              min={1}
            />
          </Col>
          <Col>
            <Space>
              <Button
                type="primary"
                icon={<SearchOutlined />}
                onClick={handleSearch}
                loading={isLoading}
              >
                {t("judicialReport.generateBtn")}
              </Button>
              {data && (
                <Button icon={<PrinterOutlined />} onClick={handlePrint}>
                  {t("judicialReport.printBtn")}
                </Button>
              )}
            </Space>
          </Col>
        </Row>
      </Card>

      {isError && (
        <Card>
          <Text type="danger">{t("judicialReport.noData")}</Text>
        </Card>
      )}

      {data && (
        <div ref={printRef}>
          {/* Report header */}
          <Card
            style={{ marginBottom: 16 }}
            title={
              <Space>
                <span>{t("judicialReport.pageTitle")}</span>
                <Tag>{t(`judicialReport.reportTypes.${data.report_type}`)}</Tag>
              </Space>
            }
            extra={
              <Text type="secondary" style={{ fontSize: 12 }}>
                {t("judicialReport.generatedAt")}:{" "}
                {formatJalaliDateTime(data.generated_at)}
              </Text>
            }
          >
            {/* Identity */}
            <Descriptions
              column={3}
              size="small"
              bordered
              title={t("judicialReport.identity")}
              style={{ marginBottom: 16 }}
            >
              <Descriptions.Item label={t("judicialReport.name")}>
                {data.full_name ?? "—"}
              </Descriptions.Item>
              <Descriptions.Item label={t("judicialReport.phone")}>
                <Text style={{ direction: "ltr", unicodeBidi: "embed" }}>{data.phone}</Text>
              </Descriptions.Item>
              <Descriptions.Item label={t("judicialReport.nationalId")}>
                {data.national_id ?? "—"}
              </Descriptions.Item>
              <Descriptions.Item label={t("judicialReport.birthDate")}>
                {data.birth_date ?? "—"}
              </Descriptions.Item>
              <Descriptions.Item label={t("judicialReport.kyc")}>
                <Tag color={KYC_COLOR[data.kyc_status] ?? "default"}>{data.kyc_status}</Tag>
              </Descriptions.Item>
              <Descriptions.Item label={t("judicialReport.iban")}>
                {data.iban ?? "—"}
              </Descriptions.Item>
              <Descriptions.Item label={t("judicialReport.bankName")}>
                {data.bank_account_name ?? "—"}
              </Descriptions.Item>
              <Descriptions.Item label={t("judicialReport.accountSince")}>
                {formatJalaliDate(data.account_created_at)}
              </Descriptions.Item>
            </Descriptions>

            {/* Summary */}
            <Card type="inner" title={t("judicialReport.summary")} style={{ marginBottom: 16 }}>
              <Row gutter={16}>
                <Col span={4}>
                  <Statistic
                    title={t("judicialReport.totalGiftsPaid")}
                    value={formatNumber(data.summary_total_gifts_paid)}
                    suffix={t("judicialReport.suffixCount")}
                  />
                </Col>
                <Col span={5}>
                  <Statistic
                    title={t("judicialReport.totalGiftAmount")}
                    value={formatNumber(data.summary_total_gift_amount)}
                    suffix={t("common.unit_rial")}
                  />
                </Col>
                <Col span={5}>
                  <Statistic
                    title={t("judicialReport.totalCommission")}
                    value={formatNumber(data.summary_total_commission)}
                    suffix={t("common.unit_rial")}
                  />
                </Col>
                <Col span={5}>
                  <Statistic
                    title={t("judicialReport.totalSettled")}
                    value={formatNumber(data.summary_total_settled)}
                    suffix={t("common.unit_rial")}
                  />
                </Col>
                <Col span={5}>
                  <Statistic
                    title={t("judicialReport.totalCeremoniesLabel")}
                    value={formatNumber(data.summary_total_ceremonies)}
                    suffix={t("judicialReport.suffixCeremonies")}
                  />
                </Col>
              </Row>
            </Card>
          </Card>

          {/* Ceremonies */}
          <Card title={t("judicialReport.ceremonies")}>
            <Collapse>
              {data.ceremonies.map((c: JudicialCeremonyItem) => (
                <Collapse.Panel
                  key={c.ceremony_id}
                  header={
                    <Space>
                      <Text strong>{c.display_name}</Text>
                      <Tag>{c.status}</Tag>
                      <Text type="secondary">{c.event_date}</Text>
                      <Text type="secondary">
                        {t("judicialReport.ceremonyGiftsSummary", { gifts: formatNumber(c.total_gifts), amount: formatNumber(c.total_paid_amount) })}
                      </Text>
                    </Space>
                  }
                >
                  <Descriptions column={2} size="small" style={{ marginBottom: 12 }}>
                    {c.slug && <Descriptions.Item label="Slug">{c.slug}</Descriptions.Item>}
                    {c.beneficiary_primary_name && (
                      <Descriptions.Item label={t("judicialReport.primaryBeneficiary")}>
                        {c.beneficiary_primary_name} — {c.beneficiary_primary_national_id}
                      </Descriptions.Item>
                    )}
                    {c.beneficiary_secondary_name && (
                      <Descriptions.Item label={t("judicialReport.secondaryBeneficiary")}>
                        {c.beneficiary_secondary_name}
                      </Descriptions.Item>
                    )}
                  </Descriptions>

                  <Typography.Paragraph strong style={{ marginBottom: 8 }}>
                    {t("judicialReport.gifts")}
                  </Typography.Paragraph>
                  <GiftTable gifts={c.gifts} />

                  {c.settlements.length > 0 && (
                    <>
                      <Typography.Paragraph
                        strong
                        style={{ marginTop: 16, marginBottom: 8 }}
                      >
                        {t("judicialReport.settlements")}
                      </Typography.Paragraph>
                      <SettlementTable settlements={c.settlements} />
                    </>
                  )}
                </Collapse.Panel>
              ))}
            </Collapse>
          </Card>
        </div>
      )}
    </div>
  );
}
