import { useState, useCallback, useMemo } from "react";
import { Card, Table, Tag, Button, Typography, Modal, Form, Input, Select, Switch, message } from "antd";
import { PlusOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import { api, endpoints, mapBackendError } from "@api";
import type { AccAccount } from "@shared/types/models";
import { useTableFilter } from "@shared/hooks/useTableFilter";
import { withColumnFilters, type ExportableColumn } from "@shared/hooks/withColumnFilters";
import { persianPagination } from "@shared/utils/pagination";
import { FitTableCard } from "@shared/components/FitTableCard";

const { Title } = Typography;

export default function AccountsPage() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [createOpen, setCreateOpen] = useState(false);
  const [form] = Form.useForm();

  const q = useQuery({
    queryKey: ["acc", "accounts"],
    queryFn: () => api.get<AccAccount[]>(endpoints.accounting.accounts),
  });

  const createMut = useMutation({
    mutationFn: (body: Record<string, unknown>) => api.post(endpoints.accounting.accounts, body),
    onSuccess: () => {
      setCreateOpen(false);
      form.resetFields();
      qc.invalidateQueries({ queryKey: ["acc", "accounts"] });
      message.success(t("common.create"));
    },
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const openCreate = useCallback(() => setCreateOpen(true), []);
  const closeCreate = useCallback(() => setCreateOpen(false), []);
  const submitCreate = useCallback(() => form.submit(), [form]);

  const rows = useMemo(() => q.data ?? [], [q.data]);
  const tableFilter = useTableFilter(rows);

  const accountsColumns = useMemo((): ExportableColumn<AccAccount>[] => [
    { title: t("accounting.accountCode"), dataIndex: "code", width: 120, render: (v: string) => <code>{v}</code> },
    {
      title: t("accounting.accountTitle"),
      dataIndex: "title_fa",
      render: (v: string, r: AccAccount) => <span style={{ paddingInlineStart: r.level * 12 }}>{v}</span>,
    },
    {
      title: t("accounting.accountCategory"),
      dataIndex: "category",
      width: 100,
      render: (v: string) => <Tag>{t(`accounting.category.${v}`)}</Tag>,
    },
    {
      title: t("accounting.accountNature"),
      dataIndex: "nature",
      width: 100,
      render: (v: string) => (
        <Tag color={v === "debtor" ? "geekblue" : v === "creditor" ? "purple" : "default"}>
          {t(`accounting.nature.${v}`)}
        </Tag>
      ),
    },
    {
      title: t("accounting.accountIsDetail"),
      dataIndex: "is_detail",
      width: 90,
      render: (v: boolean) => v ? <Tag color="green">{t("common.yes")}</Tag> : <Tag>{t("common.no")}</Tag>,
    },
    {
      title: t("accounting.accountIsActive"),
      dataIndex: "is_active",
      width: 90,
      render: (v: boolean) => v ? <Tag color="green">{t("common.yes")}</Tag> : <Tag color="red">{t("common.no")}</Tag>,
    },
  ], [t]);

  const { columns, ExportBar } = useMemo(
    () =>
      withColumnFilters(accountsColumns, tableFilter, {
        export: { title: t("accounting.accountsTitle") },
      }),
    [accountsColumns, tableFilter, t],
  );

  return (
    <div className="fit-page">
      <Card>
        <div style={{ display: "flex", justifyContent: "space-between" }}>
          <Title level={3} style={{ margin: 0 }}>{t("accounting.accountsTitle")}</Title>
          <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
            {t("accounting.createAccount")}
          </Button>
        </div>
      </Card>

      <FitTableCard toolbar={<ExportBar />}>
        {(scrollY) => (
          <Table<AccAccount>
            rowKey="id"
            size="small"
            dataSource={tableFilter.filteredData}
            loading={q.isLoading}
            pagination={persianPagination({ pageSize: 50, position: ["topLeft"] })}
            columns={columns}
            scroll={{ x: 900, y: scrollY }}
          />
        )}
      </FitTableCard>

      <Modal
        title={t("accounting.createAccount")}
        open={createOpen}
        onCancel={closeCreate}
        onOk={submitCreate}
        confirmLoading={createMut.isPending}
      >
        <Form form={form} layout="vertical" onFinish={(v) => createMut.mutate(v)}>
          <Form.Item name="code" label={t("accounting.accountCode")} rules={[{ required: true }]}>
            <Input dir="ltr" />
          </Form.Item>
          <Form.Item name="title_fa" label={t("accounting.accountTitle")} rules={[{ required: true }]}>
            <Input />
          </Form.Item>
          <Form.Item name="title_en" label={t("accounting.accountTitleEn")}>
            <Input dir="ltr" />
          </Form.Item>
          <Form.Item name="category" label={t("accounting.accountCategory")} rules={[{ required: true }]} initialValue="asset">
            <Select
              options={[
                { value: "asset", label: t("accounting.category.asset") },
                { value: "liability", label: t("accounting.category.liability") },
                { value: "equity", label: t("accounting.category.equity") },
                { value: "revenue", label: t("accounting.category.revenue") },
                { value: "expense", label: t("accounting.category.expense") },
              ]}
            />
          </Form.Item>
          <Form.Item name="nature" label={t("accounting.accountNature")} rules={[{ required: true }]} initialValue="debtor">
            <Select
              options={[
                { value: "debtor", label: t("accounting.nature.debtor") },
                { value: "creditor", label: t("accounting.nature.creditor") },
                { value: "both", label: t("accounting.nature.both") },
              ]}
            />
          </Form.Item>
          <Form.Item name="parent_id" label={t("accounting.accountParent")}>
            <Select
              allowClear
              showSearch
              optionFilterProp="label"
              options={(q.data ?? []).filter((a) => !a.is_detail).map((a) => ({ value: a.id, label: `${a.code} — ${a.title_fa}` }))}
            />
          </Form.Item>
          <Form.Item name="is_detail" label={t("accounting.accountIsDetail")} valuePropName="checked" initialValue={true}>
            <Switch />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}
