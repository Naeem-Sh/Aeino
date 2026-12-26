import { formatNumber } from "@shared/utils/format";
import { useEffect, useState, useCallback, useMemo } from "react";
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
  Switch,
  Drawer,
  message,
  Popconfirm,
  Checkbox,
} from "antd";
import { PlusOutlined, EditOutlined, DeleteOutlined, SafetyOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import { api, endpoints, mapBackendError } from "@api";
import type { AccessGroup, PermissionRow } from "@shared/types/models";
import { useTableFilter } from "@shared/hooks/useTableFilter";
import { withColumnFilters, type ExportableColumn } from "@shared/hooks/withColumnFilters";
import { NESTED_TABLE_BODY_HEIGHT } from "@shared/utils/tableLayout";
import { FitTableCard } from "@shared/components/FitTableCard";

const { Title, Text } = Typography;

const ACTIVITIES = ["can_view", "can_create", "can_edit", "can_delete", "can_print", "can_export"] as const;
type ActivityKey = (typeof ACTIVITIES)[number];

export default function GroupsPage() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [createOpen, setCreateOpen] = useState(false);
  const [editingGroup, setEditingGroup] = useState<AccessGroup | null>(null);
  const [permGroup, setPermGroup] = useState<AccessGroup | null>(null);
  const [permsState, setPermsState] = useState<PermissionRow[]>([]);
  const [createForm] = Form.useForm();
  const [editForm] = Form.useForm();

  const groupsQ = useQuery({
    queryKey: ["rbac", "groups"],
    queryFn: () => api.get<AccessGroup[]>(endpoints.rbac.groups),
  });

  const permsQ = useQuery({
    queryKey: ["rbac", "perms", permGroup?.id],
    queryFn: () =>
      api.get<PermissionRow[]>(endpoints.rbac.permissions, { group_id: permGroup?.id ?? 0 }),
    enabled: !!permGroup,
  });

  useEffect(() => {
    if (permsQ.data) setPermsState(permsQ.data);
  }, [permsQ.data]);

  const createMut = useMutation({
    mutationFn: (body: { name: string; description?: string }) => api.post(endpoints.rbac.groups, body),
    onSuccess: () => {
      setCreateOpen(false);
      createForm.resetFields();
      qc.invalidateQueries({ queryKey: ["rbac", "groups"] });
      message.success(t("common.create"));
    },
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const updateMut = useMutation({
    mutationFn: ({
      id,
      body,
    }: {
      id: number;
      body: { name?: string; description?: string; is_active?: boolean };
    }) => api.patch(endpoints.rbac.groups, body, { id }),
    onSuccess: () => {
      setEditingGroup(null);
      qc.invalidateQueries({ queryKey: ["rbac", "groups"] });
      message.success(t("common.save"));
    },
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const deleteMut = useMutation({
    mutationFn: (id: number) => api.delete(endpoints.rbac.groups, { id }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["rbac", "groups"] });
      message.success(t("common.delete"));
    },
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const savePermsMut = useMutation({
    mutationFn: () =>
      api.post(endpoints.rbac.permissionsBulk, {
        group_id: permGroup?.id ?? 0,
        permissions: permsState.map((p) => ({
          entity_id: p.entity_id,
          can_view: p.can_view,
          can_create: p.can_create,
          can_edit: p.can_edit,
          can_delete: p.can_delete,
          can_print: p.can_print,
          can_export: p.can_export,
        })),
      }),
    onSuccess: () => message.success(t("rbac.permissionsSaved")),
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const togglePerm = useCallback((entityId: number, activity: ActivityKey, value: boolean) => {
    setPermsState((prev) =>
      prev.map((p) => (p.entity_id === entityId ? { ...p, [activity]: value } : p)),
    );
  }, []);

  const toggleAllForRow = useCallback((entityId: number, value: boolean) => {
    setPermsState((prev) =>
      prev.map((p) =>
        p.entity_id === entityId
          ? { ...p, can_view: value, can_create: value, can_edit: value, can_delete: value, can_print: value, can_export: value }
          : p,
      ),
    );
  }, []);

  const openCreate = useCallback(() => setCreateOpen(true), []);
  const closeCreate = useCallback(() => setCreateOpen(false), []);
  const closeEdit = useCallback(() => setEditingGroup(null), []);
  const closePerms = useCallback(() => setPermGroup(null), []);
  const submitCreate = useCallback(() => createForm.submit(), [createForm]);
  const submitEdit = useCallback(() => editForm.submit(), [editForm]);
  const savePerms = useCallback(() => savePermsMut.mutate(), [savePermsMut]);

  const rows = useMemo(() => groupsQ.data ?? [], [groupsQ.data]);
  const tableFilter = useTableFilter(rows);

  const groupsColumns = useMemo((): ExportableColumn<AccessGroup>[] => [
    {
      title: t("rbac.groupName"),
      dataIndex: "name",
      width: 200,
      render: (v: string, r: AccessGroup) => (
        <Space wrap>
          <Text strong>{v}</Text>
          {r.is_system && <Tag color="gold">{t("rbac.systemGroup")}</Tag>}
        </Space>
      ),
    },
    { title: t("rbac.groupDescription"), dataIndex: "description", width: 260, ellipsis: true },
    { title: t("rbac.memberCount"), dataIndex: "member_count", width: 100, align: "center" as const, render: (v: number) => formatNumber(v), renderText: (v) => formatNumber(v as number) },
    {
      title: t("users.isActive"),
      dataIndex: "is_active",
      width: 90,
      align: "center" as const,
      render: (v: boolean) => (v ? <Tag color="green">{t("common.yes")}</Tag> : <Tag>{t("common.no")}</Tag>),
    },
    {
      title: t("common.actions"),
      width: 380,
      render: (_: unknown, row: AccessGroup) => (
        <Space size="small" wrap>
          <Button
            size="small"
            icon={<SafetyOutlined />}
            onClick={() => setPermGroup(row)}
          >
            {t("rbac.permissionsTitle")}
          </Button>
          <Button
            size="small"
            icon={<EditOutlined />}
            onClick={() => {
              setEditingGroup(row);
              editForm.setFieldsValue(row);
            }}
          >
            {t("common.edit")}
          </Button>
          <Popconfirm
            title={t("common.delete")}
            onConfirm={() => deleteMut.mutate(row.id)}
            disabled={row.is_system}
          >
            <Button danger size="small" icon={<DeleteOutlined />} disabled={row.is_system}>
              {t("common.delete")}
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ], [t, editForm, deleteMut]);

  const { columns, ExportBar } = useMemo(
    () =>
      withColumnFilters(groupsColumns, tableFilter, {
        export: { title: t("rbac.groupsTitle") },
      }),
    [groupsColumns, tableFilter, t],
  );

  const permsColumns = useMemo(() => [
    { title: t("rbac.entityLabel"), dataIndex: "entity_label_fa", width: 180, ellipsis: true },
    {
      title: t("rbac.entityKey"),
      dataIndex: "entity_key",
      width: 200,
      ellipsis: true,
      render: (v: string) => <code>{v}</code>,
    },
    ...ACTIVITIES.map((a) => ({
      title: t(`rbac.permission.${a}`),
      dataIndex: a,
      width: 80,
      align: "center" as const,
      render: (v: boolean, r: PermissionRow) => (
        <Checkbox checked={v} onChange={(e) => togglePerm(r.entity_id, a, e.target.checked)} />
      ),
    })),
    {
      title: t("common.all"),
      width: 90,
      align: "center" as const,
      render: (_: unknown, r: PermissionRow) => (
        <Space size={4}>
          <Button size="small" onClick={() => toggleAllForRow(r.entity_id, true)}>+</Button>
          <Button size="small" onClick={() => toggleAllForRow(r.entity_id, false)}>−</Button>
        </Space>
      ),
    },
  ], [t, togglePerm, toggleAllForRow]);

  return (
    <div className="fit-page">
      <Card>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 12 }}>
          <Title level={3} style={{ margin: 0 }}>{t("rbac.groupsTitle")}</Title>
          <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
            {t("common.create")}
          </Button>
        </div>
      </Card>

      <FitTableCard toolbar={<ExportBar />}>
        {(scrollY) => (
          <Table<AccessGroup>
            rowKey="id"
            size="small"
            dataSource={tableFilter.filteredData}
            loading={groupsQ.isLoading}
            pagination={false}
            columns={columns}
            scroll={{ x: 1030, y: scrollY }}
          />
        )}
      </FitTableCard>

      {/* Create */}
      <Modal
        title={t("common.create")}
        open={createOpen}
        onCancel={closeCreate}
        onOk={submitCreate}
        confirmLoading={createMut.isPending}
      >
        <Form form={createForm} layout="vertical" onFinish={(v) => createMut.mutate(v)}>
          <Form.Item name="name" label={t("rbac.groupName")} rules={[{ required: true }]}>
            <Input />
          </Form.Item>
          <Form.Item name="description" label={t("rbac.groupDescription")}>
            <Input.TextArea rows={3} />
          </Form.Item>
        </Form>
      </Modal>

      {/* Edit */}
      <Modal
        title={editingGroup?.name ?? ""}
        open={!!editingGroup}
        onCancel={closeEdit}
        onOk={submitEdit}
        confirmLoading={updateMut.isPending}
      >
        <Form
          form={editForm}
          layout="vertical"
          onFinish={(v) => editingGroup && updateMut.mutate({ id: editingGroup.id, body: v })}
        >
          <Form.Item name="name" label={t("rbac.groupName")} rules={[{ required: true }]}>
            <Input />
          </Form.Item>
          <Form.Item name="description" label={t("rbac.groupDescription")}>
            <Input.TextArea rows={3} />
          </Form.Item>
          <Form.Item name="is_active" label={t("users.isActive")} valuePropName="checked">
            <Switch />
          </Form.Item>
        </Form>
      </Modal>

      {/* Permissions drawer */}
      <Drawer
        title={`${t("rbac.permissionsTitle")} — ${permGroup?.name ?? ""}`}
        open={!!permGroup}
        onClose={closePerms}
        width="min(960px, 100vw)"
        extra={
          <Button type="primary" onClick={savePerms} loading={savePermsMut.isPending}>
            {t("rbac.savePermissions")}
          </Button>
        }
      >
        <Text type="secondary">{t("rbac.permissionsHint")}</Text>
        <Table<PermissionRow>
          dataSource={permsState}
          rowKey="entity_id"
          pagination={false}
          size="small"
          style={{ marginTop: 16 }}
          columns={permsColumns}
          scroll={{ x: 950, y: NESTED_TABLE_BODY_HEIGHT }}
        />
      </Drawer>
    </div>
  );
}
