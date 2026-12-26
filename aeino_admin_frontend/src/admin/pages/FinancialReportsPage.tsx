import { useMemo, useState } from "react";
import { Card, Table, Tag, Typography, Space, Tabs, Select, Statistic, Row, Col } from "antd";
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import { api, endpoints } from "@api";
import type {
  AccAccount,
  AccountLedgerOut,
  AccountLedgerRow,
  BalanceSheetLine,
  BalanceSheetOut,
  IncomeStatementLine,
  IncomeStatementOut,
} from "@shared/types/models";
import { formatJalaliDate, formatRial, formatTomanInWords } from "@shared/utils/format";
import Money from "@shared/components/Money";
import { JalaliDatePicker } from "@shared/components/JalaliDatePicker";
import { JalaliRangePicker } from "@shared/components/JalaliRangePicker";
import { dateToIso, type IsoDateRange } from "@shared/utils/jalali";
import { persianPagination } from "@shared/utils/pagination";
import { STACKED_TABLE_BODY_HEIGHT } from "@shared/utils/tableLayout";

const { Title, Text } = Typography;

// ─────────────── Account Ledger (دفتر معین) ───────────────

function AccountLedgerTab() {
  const { t } = useTranslation();
  const [accountId, setAccountId] = useState<number | undefined>();
  const [range, setRange] = useState<IsoDateRange>([null, null]);
  const [from, to] = [range[0] ?? undefined, range[1] ?? undefined];

  const accountsQ = useQuery({
    queryKey: ["acc", "accounts"],
    queryFn: () => api.get<AccAccount[]>(endpoints.accounting.accounts),
  });
  const detailAccounts = (accountsQ.data ?? []).filter((a) => a.is_detail);

  const q = useQuery({
    queryKey: ["acc", "account-ledger", accountId, from, to],
    queryFn: () =>
      api.get<AccountLedgerOut>(endpoints.accounting.accountLedger, {
        account_id: accountId,
        from_date: from,
        to_date: to,
      }),
    enabled: !!accountId,
  });

  const columns = useMemo(
    () => [
      { title: t("accounting.entryNumber"), dataIndex: "entry_number", width: 90 },
      { title: t("accounting.entryDate"), dataIndex: "entry_date", width: 130, render: formatJalaliDate },
      { title: t("accounting.description"), dataIndex: "description" },
      { title: t("accounting.trialDebit"), dataIndex: "debit", width: 160, render: (v: number | string | null) => <Money rials={v} /> },
      { title: t("accounting.trialCredit"), dataIndex: "credit", width: 160, render: (v: number | string | null) => <Money rials={v} /> },
      { title: t("accounting.balance"), dataIndex: "balance", width: 170, render: (v: number | string | null) => <Money rials={v} /> },
    ],
    [t],
  );

  return (
    <Space direction="vertical" size="middle" style={{ width: "100%" }}>
      <Card>
        <Space wrap size="middle">
          <Select
            showSearch
            allowClear
            style={{ minWidth: 320 }}
            placeholder={t("accounting.selectAccount")}
            loading={accountsQ.isLoading}
            value={accountId}
            onChange={(v) => setAccountId(v)}
            optionFilterProp="label"
            options={detailAccounts.map((a) => ({
              value: a.id,
              label: `${a.code} — ${a.title_fa}`,
            }))}
          />
          <JalaliRangePicker value={range} onChange={setRange} />
        </Space>
      </Card>

      {q.data && (
        <Card>
          <Row gutter={16}>
            <Col span={6}>
              <Statistic title={t("accounting.openingBalance")} value={formatRial(q.data.opening_balance)} valueRender={(node) => <span title={formatTomanInWords(q.data.opening_balance) || undefined}>{node}</span>} />
            </Col>
            <Col span={6}>
              <Statistic title={t("accounting.trialDebit")} value={formatRial(q.data.total_debit)} valueRender={(node) => <span title={formatTomanInWords(q.data.total_debit) || undefined}>{node}</span>} />
            </Col>
            <Col span={6}>
              <Statistic title={t("accounting.trialCredit")} value={formatRial(q.data.total_credit)} valueRender={(node) => <span title={formatTomanInWords(q.data.total_credit) || undefined}>{node}</span>} />
            </Col>
            <Col span={6}>
              <Statistic title={t("accounting.closingBalance")} value={formatRial(q.data.closing_balance)} valueRender={(node) => <span title={formatTomanInWords(q.data.closing_balance) || undefined}>{node}</span>} />
            </Col>
          </Row>
        </Card>
      )}

      <Card>
        {/* The only long table on this page — the statement sections below are a
            handful of lines each and are meant to be read whole, so they keep
            their natural height. */}
        <Table<AccountLedgerRow>
          rowKey={(r) => `${r.entry_id}-${r.entry_number}-${r.balance}`}
          size="small"
          dataSource={q.data?.rows ?? []}
          loading={q.isFetching}
          pagination={persianPagination({ position: ["topLeft"], pageSize: 50 })}
          columns={columns}
          scroll={{ y: STACKED_TABLE_BODY_HEIGHT }}
          locale={{ emptyText: accountId ? t("common.noData") : t("accounting.selectAccountHint") }}
        />
      </Card>
    </Space>
  );
}

// ─────────────── Balance Sheet (ترازنامه) ───────────────

function BalanceSheetSection({ title, lines, total }: { title: string; lines: BalanceSheetLine[]; total: string }) {
  const { t } = useTranslation();
  return (
    <Card size="small" title={title} style={{ marginBottom: 16 }}>
      <Table<BalanceSheetLine>
        rowKey="account_id"
        dataSource={lines}
        pagination={false}
        size="small"
        columns={[
          { title: t("accounting.accountCode"), dataIndex: "account_code", width: 120, render: (v: string) => <code>{v}</code> },
          { title: t("accounting.accountTitle"), dataIndex: "account_title_fa" },
          { title: t("accounting.amount"), dataIndex: "amount", width: 180, render: (v: number | string | null) => <Money rials={v} /> },
        ]}
        summary={() => (
          <Table.Summary.Row>
            <Table.Summary.Cell index={0} colSpan={2}>
              <strong>{t("common.total")}</strong>
            </Table.Summary.Cell>
            <Table.Summary.Cell index={2}>
              <strong><Money rials={total} /></strong>
            </Table.Summary.Cell>
          </Table.Summary.Row>
        )}
      />
    </Card>
  );
}

function BalanceSheetTab() {
  const { t } = useTranslation();
  // dateToIso reads local Y/M/D; toISOString() here would name yesterday east of UTC.
  const [asOf, setAsOf] = useState<string>(dateToIso(new Date()));

  const q = useQuery({
    queryKey: ["acc", "balance-sheet", asOf],
    queryFn: () => api.get<BalanceSheetOut>(endpoints.accounting.balanceSheet, { as_of: asOf }),
  });

  return (
    <Space direction="vertical" size="middle" style={{ width: "100%" }}>
      <Card>
        <Space wrap size="middle" align="center">
          <Text>{t("accounting.asOf")}</Text>
          <JalaliDatePicker
            value={asOf}
            allowClear={false}
            onChange={(iso) => setAsOf(iso ?? asOf)}
          />
          {q.data && (
            <Tag color={q.data.is_balanced ? "green" : "red"} style={{ fontSize: 14 }}>
              {q.data.is_balanced ? t("accounting.balancedOk") : t("accounting.balancedNo")}
            </Tag>
          )}
        </Space>
      </Card>

      {q.data && (
        <Row gutter={16}>
          <Col xs={24} lg={12}>
            <BalanceSheetSection title={t("accounting.category.asset")} lines={q.data.assets} total={q.data.total_assets} />
          </Col>
          <Col xs={24} lg={12}>
            <BalanceSheetSection
              title={t("accounting.category.liability")}
              lines={q.data.liabilities}
              total={q.data.total_liabilities}
            />
            <Card size="small" title={t("accounting.category.equity")}>
              <Table<BalanceSheetLine>
                rowKey="account_id"
                dataSource={q.data.equity}
                pagination={false}
                size="small"
                columns={[
                  { title: t("accounting.accountCode"), dataIndex: "account_code", width: 120, render: (v: string) => <code>{v}</code> },
                  { title: t("accounting.accountTitle"), dataIndex: "account_title_fa" },
                  { title: t("accounting.amount"), dataIndex: "amount", width: 180, render: (v: number | string | null) => <Money rials={v} /> },
                ]}
                summary={() => (
                  <>
                    <Table.Summary.Row>
                      <Table.Summary.Cell index={0} colSpan={2}>
                        {t("accounting.netIncome")}
                      </Table.Summary.Cell>
                      <Table.Summary.Cell index={2}><Money rials={q.data!.net_income} /></Table.Summary.Cell>
                    </Table.Summary.Row>
                    <Table.Summary.Row>
                      <Table.Summary.Cell index={0} colSpan={2}>
                        <strong>{t("accounting.totalEquity")}</strong>
                      </Table.Summary.Cell>
                      <Table.Summary.Cell index={2}>
                        <strong><Money rials={q.data!.total_equity} /></strong>
                      </Table.Summary.Cell>
                    </Table.Summary.Row>
                  </>
                )}
              />
            </Card>
            <Card size="small" style={{ marginTop: 16 }}>
              <Statistic
                title={t("accounting.totalLiabilitiesAndEquity")}
                value={formatRial(q.data.total_liabilities_and_equity)} valueRender={(node) => <span title={formatTomanInWords(q.data.total_liabilities_and_equity) || undefined}>{node}</span>}
              />
            </Card>
          </Col>
        </Row>
      )}
    </Space>
  );
}

// ─────────────── Income Statement (صورت سود و زیان) ───────────────

function IncomeStatementSection({ title, lines, total }: { title: string; lines: IncomeStatementLine[]; total: string }) {
  const { t } = useTranslation();
  return (
    <Card size="small" title={title} style={{ marginBottom: 16 }}>
      <Table<IncomeStatementLine>
        rowKey="account_id"
        dataSource={lines}
        pagination={false}
        size="small"
        columns={[
          { title: t("accounting.accountCode"), dataIndex: "account_code", width: 120, render: (v: string) => <code>{v}</code> },
          { title: t("accounting.accountTitle"), dataIndex: "account_title_fa" },
          { title: t("accounting.amount"), dataIndex: "amount", width: 180, render: (v: number | string | null) => <Money rials={v} /> },
        ]}
        summary={() => (
          <Table.Summary.Row>
            <Table.Summary.Cell index={0} colSpan={2}>
              <strong>{t("common.total")}</strong>
            </Table.Summary.Cell>
            <Table.Summary.Cell index={2}>
              <strong><Money rials={total} /></strong>
            </Table.Summary.Cell>
          </Table.Summary.Row>
        )}
      />
    </Card>
  );
}

function IncomeStatementTab() {
  const { t } = useTranslation();
  const [range, setRange] = useState<IsoDateRange>([null, null]);
  const [from, to] = [range[0] ?? undefined, range[1] ?? undefined];

  const q = useQuery({
    queryKey: ["acc", "income-statement", from, to],
    queryFn: () =>
      api.get<IncomeStatementOut>(endpoints.accounting.incomeStatement, { from_date: from, to_date: to }),
  });

  const net = Number(q.data?.net_income ?? 0);

  return (
    <Space direction="vertical" size="middle" style={{ width: "100%" }}>
      <Card>
        <Space wrap size="middle" align="center">
          <Text>{t("accounting.reportPeriod")}</Text>
          <JalaliRangePicker value={range} onChange={setRange} />
        </Space>
      </Card>

      {q.data && (
        <>
          <IncomeStatementSection
            title={t("accounting.category.revenue")}
            lines={q.data.revenues}
            total={q.data.total_revenue}
          />
          <IncomeStatementSection
            title={t("accounting.category.expense")}
            lines={q.data.expenses}
            total={q.data.total_expense}
          />
          <Card>
            <Statistic
              title={t("accounting.netIncome")}
              value={formatRial(q.data.net_income)} valueRender={(node) => <span title={formatTomanInWords(q.data.net_income) || undefined}>{node}</span>}
              valueStyle={{ color: net >= 0 ? "#3f8600" : "#cf1322" }}
            />
          </Card>
        </>
      )}
    </Space>
  );
}

// ─────────────── Page ───────────────

export default function FinancialReportsPage() {
  const { t } = useTranslation();
  return (
    <Space direction="vertical" size="middle" style={{ width: "100%" }}>
      <Card>
        <Title level={3} style={{ margin: 0 }}>
          {t("accounting.reportsTitle")}
        </Title>
        <Text type="secondary">{t("accounting.trialPostedNote")}</Text>
      </Card>
      <Tabs
        items={[
          { key: "ledger", label: t("accounting.accountLedger"), children: <AccountLedgerTab /> },
          { key: "balance-sheet", label: t("accounting.balanceSheet"), children: <BalanceSheetTab /> },
          { key: "income-statement", label: t("accounting.incomeStatement"), children: <IncomeStatementTab /> },
        ]}
      />
    </Space>
  );
}
