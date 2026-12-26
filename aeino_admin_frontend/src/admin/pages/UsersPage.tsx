import { useState, useCallback, useMemo } from "react";
import {
  Table,
  Tag,
  Button,
  Space,
  Typography,
  Modal,
  Form,
  Input,
  Select,
  Alert,
  message,
  Popconfirm,
  Card,
  Switch,
  Tooltip,
} from "antd";
import { PlusOutlined, UserOutlined, LockOutlined, SafetyOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import { api, endpoints, mapBackendError } from "@api";
import type { AccessGroup, AdminUser, AdminUserList } from "@shared/types/models";
import { useTableFilter } from "@shared/hooks/useTableFilter";
import { withColumnFilters, type ExportableColumn } from "@shared/hooks/withColumnFilters";
import { formatJalaliDateTime } from "@shared/utils/format";
import { persianPagination } from "@shared/utils/pagination";
import { FitTableCard } from "@shared/components/FitTableCard";

const { Title, Text } = Typography;

interface InviteResp {
  user_id: number;
  invitation_token: string;
  activation_url: string;
  expires_in_hours: number;
}

export default function UsersPage() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [createOpen, setCreateOpen] = useState(false);
  const [editingUser, setEditingUser] = useState<AdminUser | null>(null);
  const [inviteResult, setInviteResult] = useState<InviteResp | null>(null);
  const [form] = Form.useForm();
  const [editForm] = Form.useForm();

  const usersQ = useQuery({
    queryKey: ["users", "list"],
    queryFn: () => api.get<AdminUserList>(endpoints.users.list),
  });

  const groupsQ = useQuery({
    queryKey: ["rbac", "groups"],
    queryFn: () => api.get<AccessGroup[]>(endpoints.rbac.groups),
  });

  const inviteMut = useMutation({
    mutationFn: (body: {
      email: string;
      full_name: string;
      phone?: string;
      role: string;
      group_ids: number[];
    }) => api.post<InviteResp>(endpoints.users.invite, body),
    onSuccess: (data) => {
      setInviteResult(data);
      setCreateOpen(false);
      form.resetFields();
      qc.invalidateQueries({ queryKey: ["users", "list"] });
    },
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const updateMut = useMutation({
    mutationFn: ({
      id,
      body,
    }: {
      id: number;
      body: { full_name?: string; role?: string; is_active?: boolean; suspended_reason?: string; group_ids?: number[] };
    }) => api.patch(endpoints.users.update, body, { id }),
    onSuccess: () => {
      setEditingUser(null);
      qc.invalidateQueries({ queryKey: ["users", "list"] });
      message.success(t("common.save"));
    },
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const resetTotpMut = useMutation({
    mutationFn: (id: number) => api.post(endpoints.users.resetTotp, undefined, { id }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["users", "list"] });
      message.success(t("users.resetTotp"));
    },
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const resetPasswordMut = useMutation({
    mutationFn: (id: number) => api.post<InviteResp>(endpoints.users.resetPassword, undefined, { id }),
    onSuccess: (data) => {
      setInviteResult(data);
      qc.invalidateQueries({ queryKey: ["users", "list"] });
    },
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const openCreate = useCallback(() => setCreateOpen(true), []);
  const closeCreate = useCallback(() => setCreateOpen(false), []);
  const closeEdit = useCallback(() => setEditingUser(null), []);
  const closeInvite = useCallback(() => setInviteResult(null), []);
  const submitCreate = useCallback(() => form.submit(), [form]);
  const submitEdit = useCallback(() => editForm.submit(), [editForm]);

  const rows = useMemo(() => usersQ.data?.items ?? [], [usersQ.data]);
  const tableFilter = useTableFilter(rows);

  const usersColumns = useMemo((): ExportableColumn<AdminUser>[] => [
    { title: t("users.fullName"), dataIndex: "full_name", width: 150, ellipsis: true },
    {
      title: t("users.email"),
      dataIndex: "email",
      width: 200,
      ellipsis: true,
      render: (v: string) => <code>{v}</code>,
    },
    {
      title: t("users.role"),
      dataIndex: "role",
      width: 110,
      render: (v: string) => <Tag color={v === "super_admin" ? "gold" : v === "admin" ? "blue" : "cyan"}>{t(`roleLabel.${v}`)}</Tag>,
    },
    {
      title: t("users.isActive"),
      dataIndex: "is_active",
      width: 100,
      render: (v: boolean, row: AdminUser) =>
        row.suspended_at ? (
          <Tooltip title={row.suspended_reason ?? ""}>
            <Tag color="red">{t("users.suspended")}</Tag>
          </Tooltip>
        ) : v ? (
          <Tag color="green">{t("common.yes")}</Tag>
        ) : (
          <Tag>{t("common.no")}</Tag>
        ),
    },
    {
      title: t("users.totpEnabled"),
      dataIndex: "totp_enabled",
      width: 100,
      render: (v: boolean) => (v ? <Tag color="green">{t("common.yes")}</Tag> : <Tag color="orange">{t("common.no")}</Tag>),
    },
    {
      title: t("users.groups"),
      dataIndex: "groups",
      width: 170,
      render: (g: string[]) => g.map((n) => <Tag key={n}>{n}</Tag>),
    },
    {
      title: t("users.lastLogin"),
      dataIndex: "last_login_at",
      width: 150,
      render: formatJalaliDateTime,
    },
    { title: t("users.lastIp"), dataIndex: "last_login_ip", width: 130 },
    {
      title: t("common.actions"),
      width: 380,
      render: (_: unknown, row: AdminUser) => (
        <Space size="small" wrap>
          <Button size="small" icon={<UserOutlined />} onClick={() => {
            setEditingUser(row);
            editForm.setFieldsValue({
              full_name: row.full_name,
              role: row.role,
              is_active: row.is_active,
              suspended_reason: row.suspended_reason ?? undefined,
            });
          }}>
            {t("common.edit")}
          </Button>
          <Popconfirm title={t("users.confirmReset")} onConfirm={() => resetTotpMut.mutate(row.id)}>
            <Button size="small" icon={<SafetyOutlined />}>
              {t("users.resetTotp")}
            </Button>
          </Popconfirm>
          <Popconfirm title={t("users.confirmReset")} onConfirm={() => resetPasswordMut.mutate(row.id)}>
            <Button size="small" icon={<LockOutlined />}>
              {t("users.resetPassword")}
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ], [t, editForm, resetTotpMut, resetPasswordMut]);

  const { columns, ExportBar } = useMemo(
    () =>
      withColumnFilters(usersColumns, tableFilter, {
        export: { title: t("users.title") },
      }),
    [usersColumns, tableFilter, t],
  );

  return (
    <div className="fit-page">
      <Card>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 12 }}>
          <Title level={3} style={{ margin: 0 }}>
            {t("users.title")}
          </Title>
          <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
            {t("users.create")}
          </Button>
        </div>
      </Card>

      <FitTableCard toolbar={<ExportBar />}>
        {(scrollY) => (
          <Table<AdminUser>
            rowKey="id"
            size="small"
            dataSource={tableFilter.filteredData}
            loading={usersQ.isLoading}
            pagination={persianPagination({ pageSize: 20, position: ["topLeft"] })}
            columns={columns}
            scroll={{ x: 1490, y: scrollY }}
          />
        )}
      </FitTableCard>

      {/* Create modal */}
      <Modal
        title={t("users.createTitle")}
        open={createOpen}
        onCancel={closeCreate}
        onOk={submitCreate}
        confirmLoading={inviteMut.isPending}
        okText={t("users.createSubmit")}
      >
        <Form
          form={form}
          layout="vertical"
          onFinish={(v) =>
            inviteMut.mutate({
              email: v.email,
              full_name: v.full_name,
              phone: v.phone || undefined,
              role: v.role,
              group_ids: v.group_ids ?? [],
            })
          }
        >
          <Form.Item name="full_name" label={t("users.fullName")} rules={[{ required: true, min: 2 }]}>
            <Input />
          </Form.Item>
          <Form.Item name="email" label={t("users.email")} rules={[{ required: true, type: "email" }]}>
            <Input dir="ltr" />
          </Form.Item>
          <Form.Item name="phone" label={t("users.phone")}>
            <Input dir="ltr" />
          </Form.Item>
          <Form.Item name="role" label={t("users.role")} rules={[{ required: true }]} initialValue="admin">
            <Select
              options={[
                { value: "super_admin", label: t("users.rolesOption.super_admin") },
                { value: "admin", label: t("users.rolesOption.admin") },
                { value: "support", label: t("users.rolesOption.support") },
              ]}
            />
          </Form.Item>
          <Form.Item name="group_ids" label={t("users.groups")}>
            <Select
              mode="multiple"
              options={(groupsQ.data ?? []).map((g) => ({ value: g.id, label: g.name }))}
              loading={groupsQ.isLoading}
            />
          </Form.Item>
        </Form>
      </Modal>

      {/* Invite result modal */}
      <Modal
        title={t("users.createdTitle")}
        open={!!inviteResult}
        onCancel={closeInvite}
        onOk={closeInvite}
        cancelButtonProps={{ style: { display: "none" } }}
        okText={t("common.ok")}
      >
        {inviteResult && (
          <Space direction="vertical" size="middle" style={{ width: "100%" }}>
            <Alert
              type="success"
              showIcon
              message={t("users.inviteSuccess")}
            />
            <div>
              <Text strong>{t("users.activationLink")}:</Text>
              <Input.TextArea
                rows={3}
                readOnly
                value={inviteResult.activation_url}
                style={{ marginTop: 8 }}
              />
              <Button
                size="small"
                style={{ marginTop: 8 }}
                onClick={() => {
                  navigator.clipboard.writeText(inviteResult.activation_url);
                  message.success(t("users.linkCopied"));
                }}
              >
                {t("users.copyLink")}
              </Button>
            </div>
            <Text type="warning">{t("users.singleUseLink")}</Text>
          </Space>
        )}
      </Modal>

      {/* Edit modal */}
      <Modal
        title={editingUser?.email ?? ""}
        open={!!editingUser}
        onCancel={closeEdit}
        onOk={submitEdit}
        confirmLoading={updateMut.isPending}
      >
        <Form
          form={editForm}
          layout="vertical"
          onFinish={(v) => {
            if (!editingUser) return;
            updateMut.mutate({
              id: editingUser.id,
              body: {
                full_name: v.full_name,
                role: v.role,
                is_active: v.is_active,
                suspended_reason: v.is_active ? undefined : v.suspended_reason,
              },
            });
          }}
        >
          <Form.Item name="full_name" label={t("users.fullName")} rules={[{ required: true }]}>
            <Input />
          </Form.Item>
          <Form.Item name="role" label={t("users.role")} rules={[{ required: true }]}>
            <Select
              options={[
                { value: "super_admin", label: t("users.rolesOption.super_admin") },
                { value: "admin", label: t("users.rolesOption.admin") },
                { value: "support", label: t("users.rolesOption.support") },
              ]}
            />
          </Form.Item>
          <Form.Item name="is_active" label={t("users.isActive")} valuePropName="checked">
            <Switch />
          </Form.Item>
          <Form.Item name="suspended_reason" label={t("users.suspendReason")}>
            <Input.TextArea rows={2} />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}
