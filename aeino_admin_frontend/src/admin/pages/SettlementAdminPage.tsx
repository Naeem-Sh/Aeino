import { persianPagination } from "@shared/utils/pagination";
import { NESTED_TABLE_BODY_HEIGHT } from "@shared/utils/tableLayout";
import { FitTableCard } from "@shared/components/FitTableCard";
import { useState, useCallback, useMemo } from "react";
import {
  Alert,
  Button,
  Card,
  Descriptions,
  Drawer,
  Form,
  Input,
  message,
  Modal,
  Popconfirm,
  Select,
  Space,
  Spin,
  Table,
  Tag,
  Typography,
} from "antd";
import { CheckCircleOutlined, CloseCircleOutlined, EyeOutlined, PlayCircleOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import { api, endpoints, mapBackendError } from "@api";
import { formatJalaliDateTime, formatNumber } from "@shared/utils/format";
import Money from "@shared/components/Money";
import { useTableFilter } from "@shared/hooks/useTableFilter";
import { withColumnFilters, type ExportableColumn } from "@shared/hooks/withColumnFilters";
import type {
  SettlementAdminDetail,
  SettlementAdminListItem,
  SettlementItemOut,
} from "@shared/types/models";

const { Title, Text } = Typography;
const { Option } = Select;

const STATUS_COLORS: Record<string, string> = {
  requested: "blue",
  processing: "orange",
  paid: "green",
  failed: "red",
};

// Must mirror the backend state machine: requested → processing → paid | failed.
const STATUSES = ["requested", "processing", "paid", "failed"] as const;

export default function SettlementAdminPage() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [statusFilter, setStatusFilter] = useState<string | undefined>(undefined);
  const [page, setPage] = useState(1);
  const pageSize = 20;
  const [detailId, setDetailId] = useState<number | null>(null);
  const [failedTarget, setFailedTarget] = useState<number | null>(null);
  const [failedForm] = Form.useForm<{ reason: string }>();
  // Full row (not just id): the confirm modal must show amount + IBAN so the
  // operator verifies against the actual bank transfer before releasing money.
  const [paidTarget, setPaidTarget] = useState<SettlementAdminListItem | null>(null);
  const [paidForm] = Form.useForm<{ note: string }>();

  const listQ = useQuery({
    queryKey: ["settlement-mgmt", "list", statusFilter, page, pageSize],
    queryFn: () =>
      api.get<{ items: SettlementAdminListItem[]; total: number; page: number; page_size: number }>(
        endpoints.settlementMgmt.list,
        { status: statusFilter || undefined, page, page_size: pageSize }
      ),
  });

  const detailQ = useQuery({
    queryKey: ["settlement-mgmt", "detail", detailId],
    queryFn: () => api.get<SettlementAdminDetail>(endpoints.settlementMgmt.detail, { id: detailId }),
    enabled: detailId !== null,
    staleTime: 0,
    refetchOnMount: "always" as const,
  });

  const triggerMut = useMutation({
    mutationFn: (id: number) =>
      api.post<{ ok: boolean }>(endpoints.settlementMgmt.trigger, {}, { id }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["settlement-mgmt"] });
      message.success(t("settlementMgmt.triggerSuccess"));
    },
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const markPaidMut = useMutation({
    mutationFn: ({ id, note }: { id: number; note?: string }) =>
      api.post<{ ok: boolean }>(endpoints.settlementMgmt.markPaid, { note: note ?? null }, { id }),
    onSuccess: () => {
      setPaidTarget(null);
      paidForm.resetFields();
      qc.invalidateQueries({ queryKey: ["settlement-mgmt"] });
      message.success(t("settlementMgmt.markPaidSuccess"));
    },
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const markFailedMut = useMutation({
    mutationFn: ({ id, reason }: { id: number; reason: string }) =>
      api.post<{ ok: boolean }>(endpoints.settlementMgmt.markFailed, { reason }, { id }),
    onSuccess: () => {
      setFailedTarget(null);
      failedForm.resetFields();
      qc.invalidateQueries({ queryKey: ["settlement-mgmt"] });
      message.success(t("settlementMgmt.markFailedSuccess"));
    },
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const handleStatusChange = useCallback((v: string | undefined) => {
    setStatusFilter(v);
    setPage(1);
  }, []);

  const closeDetail = useCallback(() => setDetailId(null), []);
  const closePaid = useCallback(() => { setPaidTarget(null); paidForm.resetFields(); }, [paidForm]);
  const submitPaid = useCallback(() => paidForm.submit(), [paidForm]);
  const closeFailed = useCallback(() => { setFailedTarget(null); failedForm.resetFields(); }, [failedForm]);
  const submitFailed = useCallback(() => failedForm.submit(), [failedForm]);

  const rows = useMemo(() => listQ.data?.items ?? [], [listQ.data]);
  const tableFilter = useTableFilter(rows);

  const settlementColumns = useMemo((): ExportableColumn<SettlementAdminListItem>[] => [
    { title: "ID", dataIndex: "id", width: 70 },
    {
      title: t("settlementMgmt.hostName"),
      render: (_: unknown, r: SettlementAdminListItem) => (
        <Space direction="vertical" size={0}>
          <Text>{r.host_name ?? "—"}</Text>
          <Text code style={{ fontSize: 11 }}>
            {r.host_phone}
          </Text>
        </Space>
      ),
    },
    {
      title: t("settlementMgmt.ceremonyTitle"),
      dataIndex: "ceremony_title",
      render: (v: string | null) =>
        v ?? <Tag color="purple">{t("settlementMgmt.walletWithdrawal")}</Tag>,
    },
    {
      title: t("settlementMgmt.requestedAt"),
      dataIndex: "created_at",
      width: 150,
      render: (v: string) => formatJalaliDateTime(v),
    },
    {
      title: t("settlementMgmt.status"),
      dataIndex: "status",
      width: 140,
      render: (v: string) => (
        <Tag color={STATUS_COLORS[v] ?? "default"}>
          {t(`settlementMgmt.statuses.${v}`)}
        </Tag>
      ),
    },
    {
      title: t("settlementMgmt.amount"),
      dataIndex: "amount",
      width: 140,
      align: "end" as const,
      render: (v: number) => formatNumber(v),
    },
    {
      title: t("settlementMgmt.itemCount"),
      dataIndex: "item_count",
      width: 90,
      align: "center" as const,
      render: (v: number) => formatNumber(v),
      renderText: (v) => formatNumber(v as number),
    },
    {
      title: t("common.actions"),
      width: 230,
      render: (_: unknown, r: SettlementAdminListItem) => (
        <Space size="small">
          <Button
            size="small"
            icon={<EyeOutlined />}
            onClick={() => setDetailId(r.id)}
          >
            {t("common.details")}
          </Button>
          {r.status === "requested" && (
            <Popconfirm
              title={t("settlementMgmt.triggerConfirm")}
              onConfirm={() => triggerMut.mutate(r.id)}
            >
              <Button size="small" type="primary" icon={<PlayCircleOutlined />}>
                {t("settlementMgmt.trigger")}
              </Button>
            </Popconfirm>
          )}
          {r.status === "processing" && (
            <Button
              size="small"
              type="primary"
              icon={<CheckCircleOutlined />}
              onClick={() => setPaidTarget(r)}
            >
              {t("settlementMgmt.markPaid")}
            </Button>
          )}
          {(r.status === "requested" || r.status === "processing") && (
            <Button
              danger
              size="small"
              icon={<CloseCircleOutlined />}
              onClick={() => setFailedTarget(r.id)}
            >
              {t("settlementMgmt.markFailed")}
            </Button>
          )}
        </Space>
      ),
    },
  ], [t, triggerMut]);

  const { columns, ExportBar } = useMemo(
    () =>
      withColumnFilters(settlementColumns, tableFilter, {
        export: { title: t("nav.settlements") },
      }),
    [settlementColumns, tableFilter, t],
  );

  // The gifts inside one settlement — a data list in its own right, and the
  // one an admin actually scans when a payout total looks wrong.
  const settlementItemRows = useMemo(() => detailQ.data?.items ?? [], [detailQ.data]);
  const settlementItemFilter = useTableFilter(settlementItemRows);

  const settlementItemColumns = useMemo(
    (): ExportableColumn<SettlementItemOut>[] => [
      { title: "ID", dataIndex: "id", width: 70 },
      {
        title: t("settlementMgmt.giftId"),
        dataIndex: "gift_id",
        width: 90,
        render: (v: number) => <Text code>{v}</Text>,
      },
      {
        title: t("settlementMgmt.amount"),
        dataIndex: "amount",
        align: "end" as const,
        render: (v: number) => formatNumber(v),
      },
    ],
    [t],
  );

  const { columns: itemCols, ExportBar: ItemExportBar } = useMemo(
    () =>
      withColumnFilters(settlementItemColumns, settlementItemFilter, {
        export: { title: t("settlementMgmt.settlementItems") },
      }),
    [settlementItemColumns, settlementItemFilter, t],
  );

  return (
    <div className="fit-page">
      <Card>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
          <Title level={3} style={{ margin: 0 }}>
            {t("settlementMgmt.title")}
          </Title>
          <Select
            placeholder={t("settlementMgmt.filterStatus")}
            allowClear
            style={{ width: 200 }}
            value={statusFilter}
            onChange={handleStatusChange}
          >
            {STATUSES.map((s) => (
              <Option key={s} value={s}>
                {t(`settlementMgmt.statuses.${s}`)}
              </Option>
            ))}
          </Select>
        </div>
      </Card>

      <FitTableCard toolbar={<ExportBar />}>
        {(scrollY) => (
          <Table<SettlementAdminListItem>
            rowKey="id"
            size="small"
            dataSource={tableFilter.filteredData}
            loading={listQ.isLoading}
            pagination={persianPagination({
              current: page,
              pageSize,
              total: listQ.data?.total ?? 0,
              onChange: setPage,
              position: ["topLeft"],
            })}
            columns={columns}
            scroll={{ x: 820, y: scrollY }}
          />
        )}
      </FitTableCard>

      {/* Detail Drawer */}
      <Drawer
        title={`${t("settlementMgmt.detail")} #${detailId ?? ""}`}
        open={detailId !== null}
        onClose={closeDetail}
        width={640}
      >
        {detailQ.isLoading && (
          <div style={{ textAlign: "center", padding: 40 }}>
            <Spin size="large" />
          </div>
        )}
        {detailQ.data && (
          <Space direction="vertical" size="middle" style={{ width: "100%" }}>
            <Descriptions column={2} bordered size="small">
              <Descriptions.Item label={t("settlementMgmt.hostName")} span={2}>
                {detailQ.data.host_name ?? "—"}{" "}
                <Text code style={{ fontSize: 12 }}>
                  {detailQ.data.host_phone}
                </Text>
              </Descriptions.Item>
              <Descriptions.Item label={t("settlementMgmt.ceremonyTitle")} span={2}>
                {detailQ.data.ceremony_title ?? (
                  <Tag color="purple">{t("settlementMgmt.walletWithdrawal")}</Tag>
                )}
              </Descriptions.Item>
              <Descriptions.Item label={t("settlementMgmt.status")}>
                <Tag color={STATUS_COLORS[detailQ.data.status] ?? "default"}>
                  {t(`settlementMgmt.statuses.${detailQ.data.status}`)}
                </Tag>
              </Descriptions.Item>
              <Descriptions.Item label={t("settlementMgmt.amount")}>
                {formatNumber(detailQ.data.amount)}
              </Descriptions.Item>
              <Descriptions.Item label={t("settlementMgmt.requestedAt")} span={2}>
                {formatJalaliDateTime(detailQ.data.created_at)}
              </Descriptions.Item>
              <Descriptions.Item label={t("settlementMgmt.ibanSnapshot")} span={2}>
                <Text code style={{ fontSize: 12 }}>
                  {detailQ.data.iban_snapshot}
                </Text>
              </Descriptions.Item>
              {detailQ.data.bank_account_name_snapshot && (
                <Descriptions.Item label={t("settlementMgmt.bankAccountName")} span={2}>
                  {detailQ.data.bank_account_name_snapshot}
                </Descriptions.Item>
              )}
              {detailQ.data.processed_at && (
                <Descriptions.Item label={t("settlementMgmt.processedAt")}>
                  {formatJalaliDateTime(detailQ.data.processed_at)}
                </Descriptions.Item>
              )}
              {detailQ.data.paid_at && (
                <Descriptions.Item label={t("settlementMgmt.paidAt")}>
                  {formatJalaliDateTime(detailQ.data.paid_at)}
                </Descriptions.Item>
              )}
              {detailQ.data.failed_at && (
                <Descriptions.Item label={t("settlementMgmt.failedAt")}>
                  {formatJalaliDateTime(detailQ.data.failed_at)}
                </Descriptions.Item>
              )}
              {detailQ.data.failure_reason && (
                <Descriptions.Item label={t("settlementMgmt.failureReason")} span={2}>
                  {detailQ.data.failure_reason}
                </Descriptions.Item>
              )}
              {detailQ.data.admin_note && (
                <Descriptions.Item label={t("settlementMgmt.adminNote")} span={2}>
                  {detailQ.data.admin_note}
                </Descriptions.Item>
              )}
            </Descriptions>

            {detailQ.data.items.length > 0 && (
              <Card size="small" title={t("settlementMgmt.settlementItems")}>
                <ItemExportBar style={{ marginBottom: 8 }} />
                <Table<SettlementItemOut>
                  size="small"
                  rowKey="id"
                  dataSource={settlementItemFilter.filteredData}
                  pagination={false}
                  columns={itemCols}
                  scroll={{ x: 900, y: NESTED_TABLE_BODY_HEIGHT }}
                />
              </Card>
            )}
          </Space>
        )}
      </Drawer>

      {/* Mark Paid Modal */}
      <Modal
        title={t("settlementMgmt.markPaid")}
        open={paidTarget !== null}
        onCancel={closePaid}
        onOk={submitPaid}
        confirmLoading={markPaidMut.isPending}
        okText={t("settlementMgmt.markPaid")}
        destroyOnClose
      >
        <Space direction="vertical" size="middle" style={{ width: "100%" }}>
          <Alert
            type="success"
            showIcon
            message={t("settlementMgmt.paidConfirmMsg", { id: paidTarget?.id ?? "" })}
          />
          {paidTarget && (
            <Descriptions column={1} bordered size="small">
              <Descriptions.Item label={t("settlementMgmt.hostName")}>
                {paidTarget.host_name ?? "—"}{" "}
                <Text code style={{ fontSize: 12 }}>
                  {paidTarget.host_phone}
                </Text>
              </Descriptions.Item>
              <Descriptions.Item label={t("settlementMgmt.amount")}>
                <Text strong><Money rials={paidTarget.amount} /></Text>
              </Descriptions.Item>
              <Descriptions.Item label={t("settlementMgmt.ibanSnapshot")}>
                <Text code style={{ fontSize: 12 }}>
                  {paidTarget.iban_snapshot}
                </Text>
              </Descriptions.Item>
            </Descriptions>
          )}
          <Form
            form={paidForm}
            layout="vertical"
            onFinish={(values) => {
              if (paidTarget !== null) {
                markPaidMut.mutate({ id: paidTarget.id, note: values.note || undefined });
              }
            }}
          >
            <Form.Item
              name="note"
              label={t("settlementMgmt.markPaidNote")}
            >
              <Input.TextArea rows={3} maxLength={500} showCount placeholder={t("settlementMgmt.markPaidNotePlaceholder")} />
            </Form.Item>
          </Form>
        </Space>
      </Modal>

      {/* Mark Failed Modal */}
      <Modal
        title={t("settlementMgmt.markFailed")}
        open={failedTarget !== null}
        onCancel={closeFailed}
        onOk={submitFailed}
        confirmLoading={markFailedMut.isPending}
        okButtonProps={{ danger: true }}
        okText={t("settlementMgmt.markFailed")}
        destroyOnClose
      >
        <Space direction="vertical" size="middle" style={{ width: "100%" }}>
          <Alert
            type="warning"
            showIcon
            message={t("settlementMgmt.failedConfirmMsg", { id: failedTarget ?? "" })}
          />
          <Form
            form={failedForm}
            layout="vertical"
            onFinish={(values) => {
              if (failedTarget !== null) {
                markFailedMut.mutate({ id: failedTarget, reason: values.reason });
              }
            }}
          >
            <Form.Item
              name="reason"
              label={t("settlementMgmt.markFailedReason")}
              rules={[
                { required: true, message: t("settlementMgmt.reasonRequired") },
                { min: 5, message: t("settlementMgmt.minChars5") },
                { max: 500, message: t("settlementMgmt.maxChars500") },
              ]}
            >
              <Input.TextArea rows={3} maxLength={500} showCount />
            </Form.Item>
          </Form>
        </Space>
      </Modal>
    </div>
  );
}
