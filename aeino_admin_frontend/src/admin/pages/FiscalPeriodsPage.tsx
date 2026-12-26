import { NumberInput } from "@shared/components/NumberInput";
import { useState, useCallback, useMemo } from "react";
import {
  Card,
  Table,
  Tag,
  Button,
  Typography,
  Modal,
  Form,
  Select,
  Tooltip,
  message,
} from "antd";
import { PlusOutlined, LockOutlined, UnlockOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import { api, endpoints, mapBackendError } from "@api";
import type { FiscalPeriod } from "@shared/types/models";
import { DangerousActionConfirm } from "@shared/components/DangerousActionConfirm";
import { formatJalaliDateTime } from "@shared/utils/format";
import { useTableFilter } from "@shared/hooks/useTableFilter";
import { withColumnFilters, type ExportableColumn } from "@shared/hooks/withColumnFilters";
import { useAuth } from "@providers/AuthProvider";
import { persianPagination } from "@shared/utils/pagination";
import { FitTableCard } from "@shared/components/FitTableCard";

const { Title } = Typography;

type ActionMode = "close" | "reopen";

export default function FiscalPeriodsPage() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const { user } = useAuth();
  const isSuperAdmin = user?.role === "super_admin";

  const [createOpen, setCreateOpen] = useState(false);
  const [form, setForm] = useState<{ year: number; month: number }>({
    year: new Date().getFullYear(),
    month: 0,
  });
  const [action, setAction] = useState<{ mode: ActionMode; period: FiscalPeriod } | null>(null);

  const periodsQ = useQuery({
    queryKey: ["acc", "fiscal-periods"],
    queryFn: () => api.get<FiscalPeriod[]>(endpoints.accounting.fiscalPeriods),
  });

  const invalidate = useCallback(() => {
    qc.invalidateQueries({ queryKey: ["acc", "fiscal-periods"] });
    // a close generates + posts a closing entry; a reopen deletes it.
    qc.invalidateQueries({ queryKey: ["acc", "entries"] });
  }, [qc]);

  const createMut = useMutation({
    mutationFn: (body: { year: number; month: number }) =>
      api.post<FiscalPeriod>(endpoints.accounting.fiscalPeriods, body),
    onSuccess: () => {
      setCreateOpen(false);
      invalidate();
      message.success(t("accounting.periodCreateSuccess"));
    },
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const closeMut = useMutation({
    mutationFn: (id: number) =>
      api.post<FiscalPeriod>(endpoints.accounting.fiscalPeriodClose, undefined, { id }),
    onSuccess: () => {
      setAction(null);
      invalidate();
      message.success(t("accounting.periodCloseSuccess"));
    },
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const reopenMut = useMutation({
    mutationFn: (id: number) =>
      api.post<FiscalPeriod>(endpoints.accounting.fiscalPeriodReopen, undefined, { id }),
    onSuccess: () => {
      setAction(null);
      invalidate();
      message.success(t("accounting.periodReopenSuccess"));
    },
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const monthOptions = useMemo(
    () => [
      { value: 0, label: t("accounting.periodMonthAnnual") },
      ...Array.from({ length: 12 }, (_, i) => ({ value: i + 1, label: String(i + 1) })),
    ],
    [t],
  );

  const rows = useMemo(() => periodsQ.data ?? [], [periodsQ.data]);
  const tableFilter = useTableFilter(rows);

  const colsDef = useMemo(
    (): ExportableColumn<FiscalPeriod>[] => [
      { title: t("accounting.periodYear"), dataIndex: "year", width: 120 },
      {
        title: t("accounting.periodKind"),
        dataIndex: "month",
        width: 160,
        render: (m: number) =>
          m === 0 ? (
            <Tag color="gold">{t("accounting.periodKindAnnual")}</Tag>
          ) : (
            <Tag>{`${t("accounting.periodKindMonthly")} — ${m}`}</Tag>
          ),
      },
      {
        title: t("accounting.periodStatus"),
        dataIndex: "status",
        width: 120,
        render: (s: string) =>
          s === "closed" ? (
            <Tag color="red">{t("accounting.periodStatusClosed")}</Tag>
          ) : (
            <Tag color="green">{t("accounting.periodStatusOpen")}</Tag>
          ),
      },
      {
        title: t("accounting.periodClosedAt"),
        dataIndex: "closed_at",
        width: 180,
        render: (v: string | null) => formatJalaliDateTime(v),
      },
      {
        title: t("accounting.periodClosingEntry"),
        dataIndex: "closing_entry_id",
        width: 120,
        render: (v: number | null) => (v ? `#${v}` : "—"),
      },
      {
        title: "",
        width: 160,
        render: (_: unknown, r: FiscalPeriod) => {
          const btn =
            r.status === "open" ? (
              <Button
                size="small"
                danger
                icon={<LockOutlined />}
                disabled={!isSuperAdmin}
                onClick={() => setAction({ mode: "close", period: r })}
              >
                {t("accounting.periodClose")}
              </Button>
            ) : (
              <Button
                size="small"
                icon={<UnlockOutlined />}
                disabled={!isSuperAdmin}
                onClick={() => setAction({ mode: "reopen", period: r })}
              >
                {t("accounting.periodReopen")}
              </Button>
            );
          return isSuperAdmin ? (
            btn
          ) : (
            <Tooltip title={t("accounting.periodSuperAdminOnly")}>{btn}</Tooltip>
          );
        },
      },
    ],
    [t, isSuperAdmin],
  );

  const { columns, ExportBar } = useMemo(
    () =>
      withColumnFilters(colsDef, tableFilter, {
        export: { title: t("accounting.fiscalPeriodsTitle") },
      }),
    [colsDef, tableFilter, t],
  );

  const isAnnual = action?.period.month === 0;

  return (
    <div className="fit-page">
      <Card>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
          <Title level={3} style={{ margin: 0 }}>
            {t("accounting.fiscalPeriodsTitle")}
          </Title>
          <Button type="primary" icon={<PlusOutlined />} onClick={() => setCreateOpen(true)}>
            {t("accounting.periodNew")}
          </Button>
        </div>
      </Card>

      <FitTableCard toolbar={<ExportBar />}>
        {(scrollY) => (
          <Table<FiscalPeriod>
            rowKey="id"
            size="small"
            dataSource={tableFilter.filteredData}
            scroll={{ x: 1100, y: scrollY }}
            loading={periodsQ.isLoading}
            pagination={persianPagination({ pageSize: 50, position: ["topLeft"] })}
            columns={columns}
          />
        )}
      </FitTableCard>

      {/* Create period */}
      <Modal
        title={t("accounting.periodNew")}
        open={createOpen}
        onCancel={() => setCreateOpen(false)}
        onOk={() => createMut.mutate(form)}
        confirmLoading={createMut.isPending}
        okText={t("accounting.periodCreate")}
      >
        <Form layout="vertical">
          <Form.Item label={t("accounting.periodYear")}>
            <NumberInput grouping={false}
              value={form.year}
              min={2000}
              max={2100}
              style={{ width: "100%" }}
              onChange={(v) => setForm((f) => ({ ...f, year: Number(v) || f.year }))}
            />
          </Form.Item>
          <Form.Item label={t("accounting.periodMonth")}>
            <Select
              value={form.month}
              onChange={(v) => setForm((f) => ({ ...f, month: v }))}
              options={monthOptions}
            />
          </Form.Item>
        </Form>
      </Modal>

      {/* Close / reopen — typed-identifier confirmation */}
      <Modal
        title={
          action?.mode === "reopen"
            ? t("accounting.periodReopenTitle")
            : t("accounting.periodCloseTitle")
        }
        open={!!action}
        onCancel={() => setAction(null)}
        footer={null}
        destroyOnClose
      >
        {action && action.mode === "close" && (
          <DangerousActionConfirm
            expectedValue={String(action.period.year)}
            label={t("accounting.periodCloseConfirmLabel")}
            placeholder={String(action.period.year)}
            warningMessage={
              isAnnual
                ? t("accounting.periodCloseAnnualMsg")
                : t("accounting.periodCloseMonthlyMsg")
            }
            buttonText={t("accounting.periodClose")}
            onConfirm={() => closeMut.mutate(action.period.id)}
            loading={closeMut.isPending}
          />
        )}
        {action && action.mode === "reopen" && (
          <DangerousActionConfirm
            expectedValue={String(action.period.year)}
            label={t("accounting.periodReopenConfirmLabel")}
            placeholder={String(action.period.year)}
            warningMessage={t("accounting.periodReopenMsg")}
            buttonText={t("accounting.periodReopen")}
            onConfirm={() => reopenMut.mutate(action.period.id)}
            loading={reopenMut.isPending}
          />
        )}
      </Modal>
    </div>
  );
}
