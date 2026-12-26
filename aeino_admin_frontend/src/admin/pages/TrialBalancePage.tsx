import { useMemo } from "react";
import { Card, Table, Tag, Typography } from "antd";
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import { api, endpoints } from "@api";
import type { TrialBalanceRow } from "@shared/types/models";
import Money from "@shared/components/Money";
import { FitTableCard } from "@shared/components/FitTableCard";

const { Title, Text } = Typography;

export default function TrialBalancePage() {
  const { t } = useTranslation();

  const q = useQuery({
    queryKey: ["acc", "trial-balance"],
    queryFn: () => api.get<TrialBalanceRow[]>(endpoints.accounting.trialBalance),
  });

  const totals = (q.data ?? []).reduce(
    (acc, r) => ({
      debit: acc.debit + Number(r.debit_sum),
      credit: acc.credit + Number(r.credit_sum),
    }),
    { debit: 0, credit: 0 },
  );

  const trialBalanceColumns = useMemo(() => [
    { title: t("accounting.accountCode"), dataIndex: "account_code", width: 130, render: (v: string) => <code>{v}</code> },
    { title: t("accounting.accountTitle"), dataIndex: "account_title_fa" },
    {
      title: t("accounting.accountCategory"),
      dataIndex: "category",
      width: 120,
      render: (v: string) => <Tag>{t(`accounting.category.${v}`)}</Tag>,
    },
    { title: t("accounting.trialDebit"), dataIndex: "debit_sum", width: 180, render: (v: number | string | null) => <Money rials={v} /> },
    { title: t("accounting.trialCredit"), dataIndex: "credit_sum", width: 180, render: (v: number | string | null) => <Money rials={v} /> },
    {
      title: t("accounting.balance"),
      dataIndex: "balance",
      width: 180,
      render: (v: string) => {
        const n = Number(v);
        return (
          <Tag color={n > 0 ? "geekblue" : n < 0 ? "purple" : "default"}>
            <Money rials={Math.abs(n)} /> {n > 0 ? t("accounting.debitAbbr") : n < 0 ? t("accounting.creditAbbr") : ""}
          </Tag>
        );
      },
    },
  ], [t]);

  return (
    <div className="fit-page">
      <Card>
        <Title level={3} style={{ margin: 0 }}>{t("accounting.trialBalanceTitle")}</Title>
        <Text type="secondary">{t("accounting.trialPostedNote")}</Text>
      </Card>

      {/* `Table.Summary fixed="bottom"` only actually sticks once the body has its
          own scroll — before this the totals row sat at the end of a page-long
          table and scrolled away from the numbers it totals. */}
      <FitTableCard>
        {(scrollY) => (
          <Table<TrialBalanceRow>
            rowKey="account_id"
            size="small"
            dataSource={q.data ?? []}
            loading={q.isLoading}
            pagination={false}
            scroll={{ x: 1000, y: scrollY }}
            summary={() => (
              <Table.Summary fixed="bottom">
                <Table.Summary.Row>
                  <Table.Summary.Cell index={0} colSpan={3}>
                    <strong>{t("common.total")}</strong>
                  </Table.Summary.Cell>
                  <Table.Summary.Cell index={3}><strong><Money rials={totals.debit} /></strong></Table.Summary.Cell>
                  <Table.Summary.Cell index={4}><strong><Money rials={totals.credit} /></strong></Table.Summary.Cell>
                  <Table.Summary.Cell index={5}>
                    <Tag color={totals.debit === totals.credit ? "green" : "red"}>
                      {totals.debit === totals.credit ? t("accounting.balancedOk") : t("accounting.balancedNo")}
                    </Tag>
                  </Table.Summary.Cell>
                </Table.Summary.Row>
              </Table.Summary>
            )}
            columns={trialBalanceColumns}
          />
        )}
      </FitTableCard>
    </div>
  );
}
