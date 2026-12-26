import { useState, useCallback, useMemo } from "react";
import { Card, Table, Button, Space, Typography, Modal, Form, Input, Popconfirm, message } from "antd";
import { PlusOutlined, EditOutlined, DeleteOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import { api, endpoints, mapBackendError } from "@api";
import type { AccessEntity } from "@shared/types/models";
import { useTableFilter } from "@shared/hooks/useTableFilter";
import { withColumnFilters, type ExportableColumn } from "@shared/hooks/withColumnFilters";
import { FitTableCard } from "@shared/components/FitTableCard";

const { Title } = Typography;

export default function EntitiesPage() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [createOpen, setCreateOpen] = useState(false);
  const [editing, setEditing] = useState<AccessEntity | null>(null);
  const [form] = Form.useForm();
  const [editForm] = Form.useForm();

  const q = useQuery({
    queryKey: ["rbac", "entities"],
    queryFn: () => api.get<AccessEntity[]>(endpoints.rbac.entities),
  });

  const createMut = useMutation({
    mutationFn: (body: { key: string; label_fa: string; description_fa?: string }) =>
      api.post(endpoints.rbac.entities, body),
    onSuccess: () => {
      setCreateOpen(false);
      form.resetFields();
      qc.invalidateQueries({ queryKey: ["rbac", "entities"] });
      message.success(t("common.create"));
    },
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const updateMut = useMutation({
    mutationFn: ({ id, body }: { id: number; body: { label_fa?: string; description_fa?: string } }) =>
      api.patch(endpoints.rbac.entities, body, { id }),
    onSuccess: () => {
      setEditing(null);
      qc.invalidateQueries({ queryKey: ["rbac", "entities"] });
    },
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const deleteMut = useMutation({
    mutationFn: (id: number) => api.delete(endpoints.rbac.entities, { id }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["rbac", "entities"] }),
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const openCreate = useCallback(() => setCreateOpen(true), []);
  const closeCreate = useCallback(() => setCreateOpen(false), []);
  const closeEdit = useCallback(() => setEditing(null), []);
  const submitCreate = useCallback(() => form.submit(), [form]);
  const submitEdit = useCallback(() => editForm.submit(), [editForm]);

  const rows = useMemo(() => q.data ?? [], [q.data]);
  const tableFilter = useTableFilter(rows);

  const entitiesColumns = useMemo((): ExportableColumn<AccessEntity>[] => [
    {
      key: "key",
      title: t("rbac.entityKey"),
      dataIndex: "key",
      render: (v: string) => <code>{v}</code>,
      renderText: (v) => String(v ?? ""),
      width: 200,
    },
    {
      key: "label_fa",
      title: t("rbac.entityLabel"),
      dataIndex: "label_fa",
      renderText: (v) => String(v ?? ""),
    },
    {
      key: "description_fa",
      title: t("rbac.entityDescription"),
      dataIndex: "description_fa",
      ellipsis: true,
      renderText: (v) => String(v ?? ""),
    },
    {
      key: "actions",
      title: t("common.actions"),
      width: 200,
      render: (_: unknown, row: AccessEntity) => (
        <Space size="small" wrap>
          <Button size="small" icon={<EditOutlined />} onClick={() => {
            setEditing(row);
            editForm.setFieldsValue(row);
          }}>
            {t("common.edit")}
          </Button>
          <Popconfirm title={t("common.delete")} onConfirm={() => deleteMut.mutate(row.id)}>
            <Button danger size="small" icon={<DeleteOutlined />}>{t("common.delete")}</Button>
          </Popconfirm>
        </Space>
      ),
    },
  ], [t, editForm, deleteMut]);

  const { columns, ExportBar } = useMemo(
    () =>
      withColumnFilters(entitiesColumns, tableFilter, {
        export: { title: t("rbac.entitiesTitle") },
      }),
    [entitiesColumns, tableFilter, t],
  );

  return (
    <div className="fit-page">
      <Card>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 12 }}>
          <Title level={3} style={{ margin: 0 }}>{t("rbac.entitiesTitle")}</Title>
          <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
            {t("common.create")}
          </Button>
        </div>
      </Card>

      <FitTableCard toolbar={<ExportBar />}>
        {(scrollY) => (
          <Table<AccessEntity>
            rowKey="id"
            size="small"
            dataSource={tableFilter.filteredData}
            loading={q.isLoading}
            pagination={false}
            columns={columns}
            scroll={{ x: 900, y: scrollY }}
          />
        )}
      </FitTableCard>

      <Modal title={t("common.create")} open={createOpen} onCancel={closeCreate} onOk={submitCreate} confirmLoading={createMut.isPending}>
        <Form form={form} layout="vertical" onFinish={(v) => createMut.mutate(v)}>
          <Form.Item name="key" label={t("rbac.entityKey")} rules={[{ required: true, pattern: /^[a-z][a-z0-9_.]*$/, message: "lowercase letters/numbers/_." }]}>
            <Input dir="ltr" />
          </Form.Item>
          <Form.Item name="label_fa" label={t("rbac.entityLabel")} rules={[{ required: true }]}>
            <Input />
          </Form.Item>
          <Form.Item name="description_fa" label={t("rbac.entityDescription")}>
            <Input.TextArea rows={2} />
          </Form.Item>
        </Form>
      </Modal>

      <Modal title={editing?.key ?? ""} open={!!editing} onCancel={closeEdit} onOk={submitEdit} confirmLoading={updateMut.isPending}>
        <Form form={editForm} layout="vertical" onFinish={(v) => editing && updateMut.mutate({ id: editing.id, body: v })}>
          <Form.Item name="label_fa" label={t("rbac.entityLabel")} rules={[{ required: true }]}>
            <Input />
          </Form.Item>
          <Form.Item name="description_fa" label={t("rbac.entityDescription")}>
            <Input.TextArea rows={2} />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}
