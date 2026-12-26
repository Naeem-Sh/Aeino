import { NumberInput } from "@shared/components/NumberInput";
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
  Select,
  Space,
  Spin,
  Table,
  Tag,
  Typography,
} from "antd";
import {
  CheckCircleOutlined,
  CloseCircleOutlined,
  EyeOutlined,
  PlusOutlined,
} from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import { api, endpoints, mapBackendError } from "@api";
import type { RefundListItem, RefundRequestOut } from "@shared/types/models";
import { useTableFilter } from "@shared/hooks/useTableFilter";
import { withColumnFilters, type ExportableColumn } from "@shared/hooks/withColumnFilters";
import { DangerousActionConfirm } from "@shared/components/DangerousActionConfirm";
import { formatJalaliDate, formatNumber } from "@shared/utils/format";
import { persianPagination } from "@shared/utils/pagination";
import { FitTableCard } from "@shared/components/FitTableCard";

const { Title, Text } = Typography;
const { Option } = Select;

const STATUS_COLORS: Record<string, string> = {
  pending_approval: "orange",
  auto_approved: "green",
  approved: "green",
  rejected: "red",
};

const STATUSES = ["pending_approval", "auto_approved", "approved", "rejected"] as const;

export default function RefundPage() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [statusFilter, setStatusFilter] = useState<string | undefined>(undefined);
  const [page, setPage] = useState(1);
  const pageSize = 20;
  const [detailId, setDetailId] = useState<number | null>(null);

  const [initiateOpen, setInitiateOpen] = useState(false);
  const [initiateForm] = Form.useForm<{ gift_id: number; reason: string }>();

  const [approveTarget, setApproveTarget] = useState<RefundListItem | null>(null);
  const [approveNote, setApproveNote] = useState("");

  const [rejectTarget, setRejectTarget] = useState<number | null>(null);
  const [rejectForm] = Form.useForm<{ note: string }>();

  const listQ = useQuery({
    queryKey: ["refund", "list", statusFilter, page, pageSize],
    queryFn: () =>
      api.get<{ items: RefundListItem[]; total: number; page: number; page_size: number }>(
        endpoints.refund.list,
        { status: statusFilter || undefined, page, page_size: pageSize }
      ),
  });

  const detailQ = useQuery({
    queryKey: ["refund", "detail", detailId],
    queryFn: () => api.get<RefundRequestOut>(endpoints.refund.detail, { id: detailId }),
    enabled: detailId !== null,
    staleTime: 0,
  });

  const initiateMut = useMutation({
    mutationFn: ({ gift_id, reason }: { gift_id: number; reason: string }) =>
      api.post<RefundRequestOut>(endpoints.refund.initiate, { reason }, { gift_id }),
    onSuccess: () => {
      setInitiateOpen(false);
      initiateForm.resetFields();
      qc.invalidateQueries({ queryKey: ["refund"] });
      message.success(t("refund.initiateSuccess"));
    },
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const approveMut = useMutation({
    mutationFn: ({ id, note }: { id: number; note?: string }) =>
      api.post<{ ok: boolean }>(endpoints.refund.approve, { note: note ?? null }, { id }),
    onSuccess: () => {
      setApproveTarget(null);
      setApproveNote("");
      qc.invalidateQueries({ queryKey: ["refund"] });
      message.success(t("refund.approveSuccess"));
    },
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const rejectMut = useMutation({
    mutationFn: ({ id, note }: { id: number; note: string }) =>
      api.post<{ ok: boolean }>(endpoints.refund.reject, { note }, { id }),
    onSuccess: () => {
      setRejectTarget(null);
      rejectForm.resetFields();
      qc.invalidateQueries({ queryKey: ["refund"] });
      message.success(t("refund.rejectSuccess"));
    },
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const handleStatusChange = useCallback((v: string | undefined) => {
    setStatusFilter(v);
    setPage(1);
  }, []);

  const openInitiate = useCallback(() => setInitiateOpen(true), []);
  const closeDetail = useCallback(() => setDetailId(null), []);
  const closeInitiate = useCallback(() => { setInitiateOpen(false); initiateForm.resetFields(); }, [initiateForm]);
  const submitInitiate = useCallback(() => initiateForm.submit(), [initiateForm]);
  const closeApprove = useCallback(() => { setApproveTarget(null); setApproveNote(""); }, []);
  const closeReject = useCallback(() => { setRejectTarget(null); rejectForm.resetFields(); }, [rejectForm]);
  const submitReject = useCallback(() => rejectForm.submit(), [rejectForm]);

  const rows = useMemo(() => listQ.data?.items ?? [], [listQ.data]);
  const tableFilter = useTableFilter(rows);

  const refundColumns = useMemo((): ExportableColumn<RefundListItem>[] => [
    { title: "ID", dataIndex: "id", width: 70 },
    {
      title: t("refund.giftId"),
      dataIndex: "gift_id",
      width: 100,
      render: (v: number) => <Text code>{v}</Text>,
    },
    {
      title: t("refund.amount"),
      dataIndex: "amount_snapshot",
      width: 150,
      align: "end" as const,
      render: (v: number) => formatNumber(v),
    },
    {
      title: t("refund.status"),
      dataIndex: "status",
      width: 150,
      render: (v: string) => (
        <Tag color={STATUS_COLORS[v] ?? "default"}>
          {t(`refund.statuses.${v}`)}
        </Tag>
      ),
    },
    {
      title: t("refund.reason"),
      dataIndex: "reason",
      ellipsis: true,
    },
    {
      title: t("refund.createdAt"),
      dataIndex: "created_at",
      width: 160,
      render: (v: string) => formatJalaliDate(v),
    },
    {
      title: t("common.actions"),
      width: 220,
      render: (_: unknown, r: RefundListItem) => (
        <Space size="small">
          <Button
            size="small"
            icon={<EyeOutlined />}
            onClick={() => setDetailId(r.id)}
          >
            {t("common.details")}
          </Button>
          {r.status === "pending_approval" && (
            <>
              <Button
                size="small"
                type="primary"
                icon={<CheckCircleOutlined />}
                onClick={() => {
                  setApproveTarget(r);
                  setApproveNote("");
                }}
              >
                {t("refund.approve")}
              </Button>
              <Button
                danger
                size="small"
                icon={<CloseCircleOutlined />}
                onClick={() => setRejectTarget(r.id)}
              >
                {t("refund.reject")}
              </Button>
            </>
          )}
        </Space>
      ),
    },
  ], [t]);

  const { columns, ExportBar } = useMemo(
    () =>
      withColumnFilters(refundColumns, tableFilter, {
        export: { title: t("refund.title") },
      }),
    [refundColumns, tableFilter, t],
  );

  return (
    <div className="fit-page">
      <Card>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
          <Title level={3} style={{ margin: 0 }}>
            {t("refund.title")}
          </Title>
          <Space>
            <Select
              placeholder={t("refund.filterStatus")}
              allowClear
              style={{ width: 200 }}
              value={statusFilter}
              onChange={handleStatusChange}
            >
              {STATUSES.map((s) => (
                <Option key={s} value={s}>
                  {t(`refund.statuses.${s}`)}
                </Option>
              ))}
            </Select>
            <Button
              type="primary"
              icon={<PlusOutlined />}
              onClick={openInitiate}
            >
              {t("refund.initiate")}
            </Button>
          </Space>
        </div>
      </Card>

      <FitTableCard toolbar={<ExportBar />}>
        {(scrollY) => (
          <Table<RefundListItem>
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
            scroll={{ x: 850, y: scrollY }}
          />
        )}
      </FitTableCard>

      {/* Detail Drawer */}
      <Drawer
        title={`${t("refund.detailTitle")} #${detailId ?? ""}`}
        open={detailId !== null}
        onClose={closeDetail}
        width={520}
      >
        {detailQ.isLoading && (
          <div style={{ textAlign: "center", padding: 40 }}>
            <Spin size="large" />
          </div>
        )}
        {detailQ.data && (
          <Space direction="vertical" size="middle" style={{ width: "100%" }}>
            <Descriptions column={1} bordered size="small">
              <Descriptions.Item label={t("refund.giftId")}>
                <Text code>{detailQ.data.gift_id}</Text>
              </Descriptions.Item>
              <Descriptions.Item label={t("refund.amount")}>
                {formatNumber(detailQ.data.amount_snapshot)}
              </Descriptions.Item>
              <Descriptions.Item label={t("refund.status")}>
                <Tag color={STATUS_COLORS[detailQ.data.status] ?? "default"}>
                  {t(`refund.statuses.${detailQ.data.status}`)}
                </Tag>
              </Descriptions.Item>
              <Descriptions.Item label={t("refund.reason")}>
                {detailQ.data.reason}
              </Descriptions.Item>
              {detailQ.data.admin_note && (
                <Descriptions.Item label={t("refund.adminNote")}>
                  {detailQ.data.admin_note}
                </Descriptions.Item>
              )}
              {detailQ.data.approved_at && (
                <Descriptions.Item label={t("refund.approvedAt")}>
                  {formatJalaliDate(detailQ.data.approved_at)}
                </Descriptions.Item>
              )}
              {detailQ.data.rejected_at && (
                <Descriptions.Item label={t("refund.rejectedAt")}>
                  {formatJalaliDate(detailQ.data.rejected_at)}
                </Descriptions.Item>
              )}
              <Descriptions.Item label={t("refund.createdAt")}>
                {formatJalaliDate(detailQ.data.created_at)}
              </Descriptions.Item>
            </Descriptions>
          </Space>
        )}
      </Drawer>

      {/* Initiate Refund Modal */}
      <Modal
        title={t("refund.initiate")}
        open={initiateOpen}
        onCancel={closeInitiate}
        onOk={submitInitiate}
        confirmLoading={initiateMut.isPending}
        okText={t("refund.initiate")}
        destroyOnClose
      >
        <Form
          form={initiateForm}
          layout="vertical"
          onFinish={(values) => {
            initiateMut.mutate({ gift_id: values.gift_id, reason: values.reason });
          }}
        >
          <Form.Item
            name="gift_id"
            label={t("refund.giftId")}
            rules={[{ required: true, message: t("refund.giftIdRequired") }]}
          >
            <NumberInput style={{ width: "100%" }} min={1} precision={0} />
          </Form.Item>
          <Form.Item
            name="reason"
            label={t("refund.reason")}
            rules={[
              { required: true, message: t("refund.reasonRequired") },
              { min: 5, message: t("refund.minChars5") },
              { max: 1000, message: t("refund.maxChars1000") },
            ]}
          >
            <Input.TextArea rows={4} maxLength={1000} showCount />
          </Form.Item>
        </Form>
      </Modal>

      {/* Approve Modal */}
      <Modal
        title={t("refund.approve")}
        open={approveTarget !== null}
        onCancel={closeApprove}
        footer={null}
        destroyOnClose
      >
        {approveTarget && (
          <Space direction="vertical" size="middle" style={{ width: "100%" }}>
            <Descriptions column={1} bordered size="small">
              <Descriptions.Item label={t("refund.giftId")}>
                <Text code>{approveTarget.gift_id}</Text>
              </Descriptions.Item>
              <Descriptions.Item label={t("refund.amount")}>
                <Text strong>{formatNumber(approveTarget.amount_snapshot)} {t("refund.unitRial")}</Text>
              </Descriptions.Item>
              <Descriptions.Item label={t("refund.reason")}>
                {approveTarget.reason}
              </Descriptions.Item>
            </Descriptions>
            <Form layout="vertical">
              <Form.Item label={t("refund.adminNote")}>
                <Input.TextArea
                  rows={3}
                  maxLength={500}
                  showCount
                  value={approveNote}
                  onChange={(e) => setApproveNote(e.target.value)}
                />
              </Form.Item>
            </Form>
            <DangerousActionConfirm
              expectedValue={String(approveTarget.id)}
              label={t("refund.approveConfirmLabel")}
              buttonText={t("refund.approve")}
              loading={approveMut.isPending}
              onConfirm={() => {
                approveMut.mutate({
                  id: approveTarget.id,
                  note: approveNote || undefined,
                });
              }}
            />
          </Space>
        )}
      </Modal>

      {/* Reject Modal */}
      <Modal
        title={t("refund.reject")}
        open={rejectTarget !== null}
        onCancel={closeReject}
        onOk={submitReject}
        confirmLoading={rejectMut.isPending}
        okButtonProps={{ danger: true }}
        okText={t("refund.reject")}
        destroyOnClose
      >
        <Space direction="vertical" size="middle" style={{ width: "100%" }}>
          <Alert
            type="warning"
            showIcon
            message={t("refund.rejectConfirmMsg", { id: rejectTarget ?? "" })}
          />
          <Form
            form={rejectForm}
            layout="vertical"
            onFinish={(values) => {
              if (rejectTarget !== null) {
                rejectMut.mutate({ id: rejectTarget, note: values.note });
              }
            }}
          >
            <Form.Item
              name="note"
              label={t("refund.rejectNote")}
              rules={[
                { required: true, message: t("refund.rejectNoteRequired") },
                { min: 5, message: t("refund.minChars5") },
                { max: 500, message: t("refund.maxChars500") },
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
