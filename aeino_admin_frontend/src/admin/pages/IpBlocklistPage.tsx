import { useMemo, useState } from "react";
import {
  Button,
  Card,
  Form,
  Input,
  message,
  Popconfirm,
  Table,
  Tag,
  Typography,
} from "antd";
import { DeleteOutlined, LockOutlined, PlusOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import dayjs from "dayjs";

import { api, endpoints, mapBackendError } from "@api";
import { formatJalaliDateTime } from "@shared/utils/format";
import type { IpBlocklistItem, IpBlocklistList } from "@shared/types/models";
import { JalaliDatePicker } from "@shared/components/JalaliDatePicker";
import { useTableFilter } from "@shared/hooks/useTableFilter";
import { withColumnFilters, type ExportableColumn } from "@shared/hooks/withColumnFilters";
import { persianPagination } from "@shared/utils/pagination";
import { FitTableCard } from "@shared/components/FitTableCard";

const { Title, Text } = Typography;

type BlockFormValues = {
  ip: string;
  reason: string;
  expires_at?: string | null;
};

export default function IpBlocklistPage() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [msg, contextHolder] = message.useMessage();
  const [form] = Form.useForm<BlockFormValues>();
  const [page, setPage] = useState(1);
  const pageSize = 50;

  const listQ = useQuery({
    queryKey: ["ip-blocklist", page],
    queryFn: () =>
      api.get<IpBlocklistList>(endpoints.security.blockedIps, {
        page,
        page_size: pageSize,
      }),
  });

  const blockMut = useMutation({
    mutationFn: (values: BlockFormValues) =>
      api.post(endpoints.security.blockIp, {
        ip: values.ip,
        reason: values.reason,
        expires_at: values.expires_at ?? null,
      }),
    onSuccess: () => {
      msg.success(t("ipBlocklist.blockSuccess"));
      form.resetFields();
      qc.invalidateQueries({ queryKey: ["ip-blocklist"] });
    },
    onError: (err) => msg.error(mapBackendError(err, t)),
  });

  const unblockMut = useMutation({
    mutationFn: (ip: string) =>
      api.delete(endpoints.security.blockIp, { ip }),
    onSuccess: () => {
      msg.success(t("ipBlocklist.unblockSuccess"));
      qc.invalidateQueries({ queryKey: ["ip-blocklist"] });
    },
    onError: (err) => msg.error(mapBackendError(err, t)),
  });

  const rows = useMemo(() => listQ.data?.items ?? [], [listQ.data]);
  const tableFilter = useTableFilter(rows);

  const colsDef = useMemo((): ExportableColumn<IpBlocklistItem>[] => [
    {
      title: t("ipBlocklist.colIp"),
      dataIndex: "ip",
      render: (ip: string) => <code>{ip}</code>,
    },
    {
      title: t("ipBlocklist.colReason"),
      dataIndex: "reason",
      ellipsis: true,
    },
    {
      title: t("ipBlocklist.colBlockedAt"),
      dataIndex: "blocked_at",
      width: 180,
      render: (v: string) => formatJalaliDateTime(v),
    },
    {
      title: t("ipBlocklist.colExpiry"),
      dataIndex: "expires_at",
      width: 180,
      render: (v: string | null) =>
        v ? (
          <Tag color={dayjs(v).isBefore(dayjs()) ? "default" : "orange"}>
            {formatJalaliDateTime(v)}
          </Tag>
        ) : (
          <Tag color="red">{t("ipBlocklist.permanent")}</Tag>
        ),
    },
    {
      title: t("ipBlocklist.colActions"),
      key: "actions",
      width: 100,
      render: (_: unknown, record: IpBlocklistItem) => (
        <Popconfirm
          title={t("ipBlocklist.unblockConfirm", { ip: record.ip })}
          onConfirm={() => unblockMut.mutate(record.ip)}
          okText={t("ipBlocklist.unblockOk")}
          cancelText={t("ipBlocklist.unblockCancel")}
        >
          <Button
            size="small"
            danger
            icon={<DeleteOutlined />}
            loading={unblockMut.isPending}
          >
            {t("ipBlocklist.unblockBtn")}
          </Button>
        </Popconfirm>
      ),
    },
  ], [t, unblockMut]);

  const { columns, ExportBar } = useMemo(
    () =>
      withColumnFilters(colsDef, tableFilter, {
        export: { title: t("ipBlocklist.title") },
      }),
    [colsDef, tableFilter, t],
  );

  return (
    <div className="fit-page">
      {contextHolder}
      <div>
        <Title level={3} style={{ marginBottom: 4 }}>
          <LockOutlined style={{ marginInlineEnd: 8 }} />
          {t("ipBlocklist.title")}
        </Title>
        <Text type="secondary">
          {t("ipBlocklist.description")}
        </Text>
      </div>

      <Card title={t("ipBlocklist.blockCard")}>
        <Form
          form={form}
          layout="inline"
          onFinish={(values) => blockMut.mutate(values)}
          style={{ flexWrap: "wrap", gap: 8 }}
        >
          <Form.Item
            name="ip"
            rules={[{ required: true, message: t("ipBlocklist.ipRequired") }]}
          >
            <Input
              placeholder={t("ipBlocklist.ipPlaceholder")}
              style={{ width: 220 }}
              prefix={<LockOutlined />}
            />
          </Form.Item>
          <Form.Item
            name="reason"
            rules={[
              { required: true, message: t("ipBlocklist.reasonRequired") },
              { min: 4, message: t("ipBlocklist.reasonMinLen") },
            ]}
          >
            <Input placeholder={t("ipBlocklist.reasonPlaceholder")} style={{ width: 300 }} />
          </Form.Item>
          <Form.Item name="expires_at">
            {/* Date *and* time: a block that lifts at 18:00 is not the same
                as one that lifts at midnight, so the hour is not decoration. */}
            <JalaliDatePicker
              showTime
              placeholder={t("ipBlocklist.expiryPlaceholder")}
              style={{ width: 220 }}
            />
          </Form.Item>
          <Form.Item>
            <Button
              type="primary"
              htmlType="submit"
              icon={<PlusOutlined />}
              loading={blockMut.isPending}
              danger
            >
              {t("ipBlocklist.blockBtn")}
            </Button>
          </Form.Item>
        </Form>
      </Card>

      <FitTableCard
        title={t("ipBlocklist.listTitle", { count: listQ.data?.total ?? 0 })}
        toolbar={<ExportBar />}
      >
        {(scrollY) => (
          <Table<IpBlocklistItem>
            dataSource={tableFilter.filteredData}
            scroll={{ x: 1100, y: scrollY }}
            rowKey="ip"
            columns={columns}
            loading={listQ.isLoading}
            pagination={persianPagination({
              current: page,
              pageSize,
              total: listQ.data?.total ?? 0,
              onChange: setPage,
              position: ["topLeft"],
            })}
            size="small"
          />
        )}
      </FitTableCard>
    </div>
  );
}
