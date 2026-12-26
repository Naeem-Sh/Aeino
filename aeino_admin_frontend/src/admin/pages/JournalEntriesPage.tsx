import { NumberInput } from "@shared/components/NumberInput";
import { useState, useCallback, useMemo } from "react";
import {
  Card,
  Table,
  Tag,
  Button,
  Space,
  Typography,
  Modal,
  Form,
  Input,
  Select,
  message,
  Popconfirm,
  Drawer,
  Descriptions,
} from "antd";
import {
  PlusOutlined,
  CheckOutlined,
  FileDoneOutlined,
  EditOutlined,
  DeleteOutlined,
  RollbackOutlined,
} from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import { api, endpoints, mapBackendError } from "@api";
import type { AccAccount, JournalEntry, JournalEntryListItem } from "@shared/types/models";
import { DangerousActionConfirm } from "@shared/components/DangerousActionConfirm";
import { formatJalaliDate, formatTomanInWords, statusColor, formatNumber, formatDigits } from "@shared/utils/format";
import Money from "@shared/components/Money";
import { JalaliDatePicker } from "@shared/components/JalaliDatePicker";
import { dateToIso } from "@shared/utils/jalali";
import { useTableFilter } from "@shared/hooks/useTableFilter";
import { withColumnFilters, type ExportableColumn } from "@shared/hooks/withColumnFilters";
import { persianPagination } from "@shared/utils/pagination";
import { NESTED_TABLE_BODY_HEIGHT } from "@shared/utils/tableLayout";
import { FitTableCard } from "@shared/components/FitTableCard";

const { Title, Text } = Typography;

interface FormLine {
  account_id: number | null;
  description?: string;
  debit: number;
  credit: number;
}

export default function JournalEntriesPage() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [createOpen, setCreateOpen] = useState(false);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [reverseOpen, setReverseOpen] = useState(false);
  const [detail, setDetail] = useState<JournalEntry | null>(null);
  const [lines, setLines] = useState<FormLine[]>([
    { account_id: null, debit: 0, credit: 0 },
    { account_id: null, debit: 0, credit: 0 },
  ]);
  const [header, setHeader] = useState<{ entry_date: string; description: string; journal_type: string }>({
    entry_date: dateToIso(new Date()),
    description: "",
    journal_type: "general",
  });

  const accountsQ = useQuery({
    queryKey: ["acc", "accounts", "details"],
    queryFn: () => api.get<AccAccount[]>(endpoints.accounting.accounts, { only_active: true }),
  });

  const entriesQ = useQuery({
    queryKey: ["acc", "entries"],
    queryFn: () =>
      api.get<{ items: JournalEntryListItem[]; total: number }>(endpoints.accounting.entries, { page: 1, page_size: 100 }),
  });

  const resetForm = useCallback(() => {
    setLines([
      { account_id: null, debit: 0, credit: 0 },
      { account_id: null, debit: 0, credit: 0 },
    ]);
    setHeader({ entry_date: dateToIso(new Date()), description: "", journal_type: "general" });
  }, []);

  const createMut = useMutation({
    mutationFn: (body: object) => api.post<JournalEntry>(endpoints.accounting.entries, body),
    onSuccess: () => {
      setCreateOpen(false);
      resetForm();
      qc.invalidateQueries({ queryKey: ["acc", "entries"] });
      message.success(t("common.create"));
    },
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const fetchDetail = useCallback(async (id: number) => {
    try {
      const e = await api.get<JournalEntry>(endpoints.accounting.entryDetail, { id });
      setDetail(e);
    } catch (err) {
      message.error(mapBackendError(err, t));
    }
  }, [t]);

  const confirmMut = useMutation({
    mutationFn: (id: number) => api.post(endpoints.accounting.confirmEntry, undefined, { id }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["acc", "entries"] });
      setDetail(null);
      message.success(t("accounting.confirmSuccess"));
    },
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const postMut = useMutation({
    mutationFn: (id: number) => api.post(endpoints.accounting.postEntry, undefined, { id }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["acc", "entries"] });
      setDetail(null);
      message.success(t("accounting.postSuccess"));
    },
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const updateMut = useMutation({
    mutationFn: ({ id, body }: { id: number; body: object }) =>
      api.patch<JournalEntry>(endpoints.accounting.entries, body, { id }),
    onSuccess: () => {
      setCreateOpen(false);
      setEditingId(null);
      resetForm();
      qc.invalidateQueries({ queryKey: ["acc", "entries"] });
      setDetail(null);
      message.success(t("accounting.editSuccess"));
    },
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const deleteMut = useMutation({
    mutationFn: (id: number) => api.delete(endpoints.accounting.entries, { id }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["acc", "entries"] });
      setDetail(null);
      message.success(t("accounting.deleteSuccess"));
    },
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const reverseMut = useMutation({
    mutationFn: (id: number) => api.post(endpoints.accounting.reverseEntry, undefined, { id }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["acc", "entries"] });
      setReverseOpen(false);
      setDetail(null);
      message.success(t("accounting.reverseSuccess"));
    },
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const detailAccounts = (accountsQ.data ?? []).filter((a) => a.is_detail);

  const totalDebit = lines.reduce((s, l) => s + (Number(l.debit) || 0), 0);
  const totalCredit = lines.reduce((s, l) => s + (Number(l.credit) || 0), 0);
  const balanced = totalDebit === totalCredit && totalDebit > 0;

  const updateLine = useCallback((idx: number, patch: Partial<FormLine>) => {
    setLines((prev) => prev.map((l, i) => (i === idx ? { ...l, ...patch } : l)));
  }, []);

  const submitCreate = useCallback(() => {
    const body = {
      entry_date: header.entry_date,
      description: header.description,
      journal_type: header.journal_type,
      lines: lines
        .filter((l) => l.account_id && (l.debit > 0 || l.credit > 0))
        .map((l) => ({
          account_id: l.account_id,
          description: l.description ?? null,
          debit: l.debit,
          credit: l.credit,
        })),
    };
    if (editingId != null) updateMut.mutate({ id: editingId, body });
    else createMut.mutate(body);
  }, [header, lines, createMut, updateMut, editingId]);

  const openCreate = useCallback(() => {
    setEditingId(null);
    resetForm();
    setCreateOpen(true);
  }, [resetForm]);

  const openEdit = useCallback((e: JournalEntry) => {
    setEditingId(e.id);
    setHeader({
      entry_date: e.entry_date.slice(0, 10),
      description: e.description,
      journal_type: e.journal_type,
    });
    setLines(
      e.lines.map((l) => ({
        account_id: l.account_id,
        description: l.description ?? undefined,
        debit: Number(l.debit),
        credit: Number(l.credit),
      })),
    );
    setDetail(null);
    setCreateOpen(true);
  }, []);

  const closeCreate = useCallback(() => {
    setCreateOpen(false);
    setEditingId(null);
  }, []);
  const closeDetail = useCallback(() => setDetail(null), []);

  const rows = useMemo(() => entriesQ.data?.items ?? [], [entriesQ.data]);
  const tableFilter = useTableFilter(rows);

  // entry_date is a YYYY-MM-DD column, so the standard table auto-detects it
  // as a date filter and offers a Persian from/to range on the column itself.
  const entriesColumns = useMemo((): ExportableColumn<JournalEntryListItem>[] => [
    { title: t("accounting.entryNumber"), dataIndex: "entry_number", width: 100 },
    {
      title: t("accounting.entryDate"),
      dataIndex: "entry_date",
      width: 130,
      render: formatJalaliDate,
      renderText: (v) => formatJalaliDate(v as string),
    },
    { title: t("accounting.entryDescription"), dataIndex: "description", ellipsis: true },
    {
      title: t("accounting.entryType"),
      dataIndex: "journal_type",
      width: 110,
      render: (v: string) => <Tag>{t(`accounting.type.${v}`, v)}</Tag>,
    },
    {
      title: t("accounting.entryStatus"),
      dataIndex: "status",
      width: 110,
      render: (v: string) => <Tag color={statusColor(v)}>{t(`accounting.status.${v}`)}</Tag>,
    },
    { title: t("accounting.totalDebit"), dataIndex: "total_debit", width: 150, render: (v: number | string | null) => <Money rials={v} />, align: "left" as const },
    { title: t("accounting.totalCredit"), dataIndex: "total_credit", width: 150, render: (v: number | string | null) => <Money rials={v} />, align: "left" as const },
    { title: t("accounting.lines"), dataIndex: "lines_count", width: 80, render: (v: number) => formatNumber(v), renderText: (v) => formatNumber(v as number) },
    {
      title: t("common.actions"),
      width: 100,
      render: (_: unknown, r: JournalEntryListItem) => (
        <Button size="small" onClick={() => fetchDetail(r.id)}>
          {t("common.details")}
        </Button>
      ),
    },
  ], [t, fetchDetail]);

  const { columns, ExportBar } = useMemo(
    () =>
      withColumnFilters(entriesColumns, tableFilter, {
        export: { title: t("accounting.journalTitle") },
      }),
    [entriesColumns, tableFilter, t],
  );

  return (
    <div className="fit-page">
      <Card>
        <div style={{ display: "flex", justifyContent: "space-between" }}>
          <Title level={3} style={{ margin: 0 }}>{t("accounting.journalTitle")}</Title>
          <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
            {t("accounting.newEntry")}
          </Button>
        </div>
      </Card>

      <FitTableCard toolbar={<ExportBar />}>
        {(scrollY) => (
          <Table<JournalEntryListItem>
            rowKey="id"
            size="small"
            dataSource={tableFilter.filteredData}
            loading={entriesQ.isLoading}
            pagination={persianPagination({ pageSize: 50, position: ["topLeft"] })}
            columns={columns}
            scroll={{ x: 1200, y: scrollY }}
          />
        )}
      </FitTableCard>

      {/* Create / edit modal */}
      <Modal
        title={editingId != null ? t("accounting.editEntry") : t("accounting.newEntry")}
        open={createOpen}
        onCancel={closeCreate}
        onOk={submitCreate}
        width={920}
        okButtonProps={{ disabled: !balanced || !header.description || lines.filter((l) => l.account_id).length < 2 }}
        confirmLoading={createMut.isPending || updateMut.isPending}
      >
        <Form layout="vertical">
          <Space size="middle" style={{ width: "100%", marginBottom: 16 }} wrap>
            <Form.Item label={t("accounting.entryDate")} style={{ marginBottom: 0 }}>
              <JalaliDatePicker
                value={header.entry_date}
                allowClear={false}
                onChange={(iso) =>
                  setHeader((h) => ({ ...h, entry_date: iso ?? h.entry_date }))
                }
                style={{ minWidth: 160 }}
              />
            </Form.Item>
            <Form.Item label={t("accounting.entryType")} style={{ marginBottom: 0, minWidth: 180 }}>
              <Select
                value={header.journal_type}
                onChange={(v) => setHeader((h) => ({ ...h, journal_type: v }))}
                options={[
                  "general",
                  "gift",
                  "ceremony_setup",
                  "invitation",
                  "refund",
                  "settlement",
                  "adjustment",
                  "opening",
                  "closing",
                ].map((v) => ({ value: v, label: t(`accounting.type.${v}`) }))}
              />
            </Form.Item>
            <Form.Item label={t("accounting.entryDescription")} style={{ marginBottom: 0, flex: 1 }}>
              <Input value={header.description} onChange={(e) => setHeader((h) => ({ ...h, description: e.target.value }))} />
            </Form.Item>
          </Space>
        </Form>

        {/* Scrolling body, so the footer — the add-line button and the running
            debit/credit totals an operator balances against — stays in view no
            matter how many lines the entry grows to. */}
        <Table<FormLine>
          rowKey={(_, i) => String(i)}
          dataSource={lines}
          pagination={false}
          size="small"
          scroll={{ y: NESTED_TABLE_BODY_HEIGHT }}
          columns={[
            { title: "#", width: 50, render: (_, __, i) => i + 1 },
            {
              title: t("accounting.accountTitle"),
              dataIndex: "account_id",
              render: (v, _, i) => (
                <Select
                  showSearch
                  optionFilterProp="label"
                  value={v}
                  onChange={(val) => updateLine(i, { account_id: val })}
                  options={detailAccounts.map((a) => ({ value: a.id, label: `${a.code} — ${a.title_fa}` }))}
                  style={{ width: "100%" }}
                />
              ),
            },
            {
              title: t("accounting.entryDescription"),
              dataIndex: "description",
              render: (v, _, i) => (
                <Input value={v} onChange={(e) => updateLine(i, { description: e.target.value })} />
              ),
            },
            {
              title: t("accounting.debit"),
              dataIndex: "debit",
              width: 160,
              render: (v, _, i) => (
                <NumberInput
                  value={v}
                  min={0}
                  style={{ width: "100%", direction: "ltr" }}
                  // Ledger figures are Rials; the operator sees the unit against
                  // the box and the Toman equivalent spelled out on hover, which
                  // is what catches a misplaced zero on a journal line.
                  addonAfter={t("accounting.rialUnit")}
                  title={formatTomanInWords(v) || undefined}
                  onChange={(val) => updateLine(i, { debit: Number(val) || 0, credit: Number(val) > 0 ? 0 : lines[i].credit })}
                  formatter={(value) => `${value}`.replace(/\B(?=(\d{3})+(?!\d))/g, ",")}
                />
              ),
            },
            {
              title: t("accounting.credit"),
              dataIndex: "credit",
              width: 160,
              render: (v, _, i) => (
                <NumberInput
                  value={v}
                  min={0}
                  style={{ width: "100%", direction: "ltr" }}
                  // Ledger figures are Rials; the operator sees the unit against
                  // the box and the Toman equivalent spelled out on hover, which
                  // is what catches a misplaced zero on a journal line.
                  addonAfter={t("accounting.rialUnit")}
                  title={formatTomanInWords(v) || undefined}
                  onChange={(val) => updateLine(i, { credit: Number(val) || 0, debit: Number(val) > 0 ? 0 : lines[i].debit })}
                  formatter={(value) => `${value}`.replace(/\B(?=(\d{3})+(?!\d))/g, ",")}
                />
              ),
            },
            {
              title: "",
              width: 60,
              render: (_, __, i) => (
                <Popconfirm title={t("accounting.removeLine")} onConfirm={() => setLines((p) => p.filter((_, j) => j !== i))}>
                  <Button danger size="small">−</Button>
                </Popconfirm>
              ),
            },
          ]}
          footer={() => (
            <Space style={{ width: "100%", justifyContent: "space-between" }}>
              <Button onClick={() => setLines((p) => [...p, { account_id: null, debit: 0, credit: 0 }])}>
                + {t("accounting.addLine")}
              </Button>
              <Space size="large">
                <Text>{t("accounting.totalDebit")}: <strong><Money rials={totalDebit} /></strong></Text>
                <Text>{t("accounting.totalCredit")}: <strong><Money rials={totalCredit} /></strong></Text>
                <Tag color={balanced ? "green" : "red"}>
                  {balanced ? t("accounting.balancedOk") : t("accounting.balancedNo")}
                </Tag>
              </Space>
            </Space>
          )}
        />
      </Modal>

      {/* Detail drawer */}
      <Drawer
        title={detail ? t("accounting.entryTitle", { num: formatDigits(detail.entry_number) }) : ""}
        width={780}
        open={!!detail}
        onClose={closeDetail}
        extra={
          detail && (
            <Space>
              {detail.status === "draft" && (
                <>
                  <Button icon={<EditOutlined />} onClick={() => openEdit(detail)}>
                    {t("accounting.edit")}
                  </Button>
                  <Popconfirm title={t("accounting.confirmConfirm")} onConfirm={() => confirmMut.mutate(detail.id)}>
                    <Button icon={<CheckOutlined />}>{t("accounting.confirm")}</Button>
                  </Popconfirm>
                  <Popconfirm
                    title={t("accounting.deleteConfirm")}
                    okButtonProps={{ danger: true }}
                    onConfirm={() => deleteMut.mutate(detail.id)}
                  >
                    <Button danger icon={<DeleteOutlined />}>{t("accounting.delete")}</Button>
                  </Popconfirm>
                </>
              )}
              {detail.status !== "posted" && (
                <Popconfirm title={t("accounting.confirmConfirm")} onConfirm={() => postMut.mutate(detail.id)}>
                  <Button type="primary" icon={<FileDoneOutlined />}>{t("accounting.post")}</Button>
                </Popconfirm>
              )}
              {detail.status === "posted" && (
                <Button danger icon={<RollbackOutlined />} onClick={() => setReverseOpen(true)}>
                  {t("accounting.reverse")}
                </Button>
              )}
            </Space>
          )
        }
      >
        {detail && (
          <Space direction="vertical" size="middle" style={{ width: "100%" }}>
            <Descriptions column={2} size="small" bordered>
              <Descriptions.Item label={t("accounting.entryNumber")}>{detail.entry_number}</Descriptions.Item>
              <Descriptions.Item label={t("accounting.entryDate")}>{formatJalaliDate(detail.entry_date)}</Descriptions.Item>
              <Descriptions.Item label={t("accounting.entryDescription")} span={2}>{detail.description}</Descriptions.Item>
              <Descriptions.Item label={t("accounting.entryType")}>
                <Tag>{t(`accounting.type.${detail.journal_type}`, detail.journal_type)}</Tag>
              </Descriptions.Item>
              <Descriptions.Item label={t("accounting.entryStatus")}>
                <Tag color={statusColor(detail.status)}>{t(`accounting.status.${detail.status}`)}</Tag>
              </Descriptions.Item>
              <Descriptions.Item label={t("accounting.totalDebit")}><Money rials={detail.total_debit} /></Descriptions.Item>
              <Descriptions.Item label={t("accounting.totalCredit")}><Money rials={detail.total_credit} /></Descriptions.Item>
            </Descriptions>

            <Table
              rowKey="id"
              size="small"
              dataSource={detail.lines}
              pagination={false}
              scroll={{ y: NESTED_TABLE_BODY_HEIGHT }}
              columns={[
                { title: "#", dataIndex: "line_number", width: 60 },
                { title: t("accounting.accountCode"), dataIndex: "account_code", width: 110, render: (v) => <code>{v}</code> },
                { title: t("accounting.accountTitle"), dataIndex: "account_title_fa" },
                { title: t("accounting.entryDescription"), dataIndex: "description" },
                { title: t("accounting.debit"), dataIndex: "debit", width: 130, render: (v: number | string | null) => <Money rials={v} /> },
                { title: t("accounting.credit"), dataIndex: "credit", width: 130, render: (v: number | string | null) => <Money rials={v} /> },
              ]}
            />
          </Space>
        )}
      </Drawer>

      {/* Reverse posted entry — typed-identifier confirmation */}
      <Modal
        title={t("accounting.reverseTitle")}
        open={reverseOpen}
        onCancel={() => setReverseOpen(false)}
        footer={null}
        destroyOnClose
      >
        {detail && (
          <DangerousActionConfirm
            expectedValue={String(detail.entry_number)}
            label={t("accounting.reverseConfirmLabel")}
            placeholder={String(detail.entry_number)}
            warningMessage={t("accounting.reverseConfirmMsg")}
            buttonText={t("accounting.reverse")}
            onConfirm={() => reverseMut.mutate(detail.id)}
            loading={reverseMut.isPending}
          />
        )}
      </Modal>
    </div>
  );
}
