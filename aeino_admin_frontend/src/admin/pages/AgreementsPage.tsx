import { useCallback, useMemo, useState } from "react";
import {
  Alert,
  App,
  Button,
  Card,
  Collapse,
  Form,
  Input,
  Modal,
  Popconfirm,
  Space,
  Table,
  Tabs,
  Tag,
  Typography,
  Upload,
} from "antd";
import type { UploadFile } from "antd";
import {
  CloudUploadOutlined,
  DeleteOutlined,
  DownloadOutlined,
  EditOutlined,
  EyeOutlined,
  InboxOutlined,
  RollbackOutlined,
  SendOutlined,
} from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import { api, endpoints, extractBackendError, mapBackendError } from "@api";
import { useAuth } from "@providers/AuthProvider";
import { downloadBlob } from "@shared/utils/download";
import { formatJalaliDateTime } from "@shared/utils/format";
import { useTableFilter } from "@shared/hooks/useTableFilter";
import { withColumnFilters, type ExportableColumn } from "@shared/hooks/withColumnFilters";
import { NESTED_TABLE_BODY_HEIGHT } from "@shared/utils/tableLayout";
import { FitTableCard } from "@shared/components/FitTableCard";
import {
  AGREEMENT_DOCUMENT_KEYS,
  type AgreementDetail,
  type AgreementDocumentKey,
  type AgreementListItem,
  type ContractPlaceholder,
  type AgreementSource,
  type AgreementStatus,
} from "@shared/types/models";

const { Title, Text, Paragraph } = Typography;

const STATUS_COLOR: Record<AgreementStatus, string> = {
  published: "green",
  draft: "gold",
  archived: "default",
};

interface ComposeForm {
  title?: string;
  body_markdown: string;
}

/**
 * The `{token}` catalogue, collapsed beside the composer.
 *
 * Without it an author has no way to know a contract may name the host's own
 * ceremony date — the tokens are invisible in the rendered output by design, so
 * the only discovery path is this table. Served from the same module the
 * renderer substitutes from, so it cannot advertise a token that does not resolve.
 */
function ContractPlaceholderReference() {
  const { t } = useTranslation();
  const { data = [] } = useQuery<ContractPlaceholder[]>({
    queryKey: ["agreement", "placeholders"],
    queryFn: () => api.get<ContractPlaceholder[]>(endpoints.agreement.placeholders),
    staleTime: Infinity, // a compiled-in catalogue; it changes with a deploy
  });
  if (data.length === 0) return null;

  return (
    <Collapse
      size="small"
      style={{ marginBottom: 12 }}
      items={[
        {
          key: "placeholders",
          label: t("agreements.placeholdersTitle"),
          children: (
            <>
              <Alert
                type="warning"
                showIcon
                style={{ marginBottom: 8 }}
                message={t("agreements.placeholdersWarning")}
              />
              <Alert
                type="info"
                showIcon
                style={{ marginBottom: 8 }}
                message={t("agreements.placeholdersQrNote")}
              />
              <Table<ContractPlaceholder>
                size="small"
                rowKey="name"
                dataSource={data}
                pagination={false}
                scroll={{ y: NESTED_TABLE_BODY_HEIGHT }}
                columns={[
                  {
                    title: t("agreements.placeholderToken"),
                    dataIndex: "name",
                    render: (name: string) => (
                      <Typography.Text code copyable={{ text: `{${name}}` }}>
                        {`{${name}}`}
                      </Typography.Text>
                    ),
                  },
                  { title: t("agreements.placeholderGroup"), dataIndex: "group_label" },
                  { title: t("agreements.placeholderLabel"), dataIndex: "label" },
                  { title: t("agreements.placeholderSource"), dataIndex: "source" },
                  { title: t("agreements.placeholderSample"), dataIndex: "sample" },
                ]}
              />
            </>
          ),
        },
      ]}
    />
  );
}

export default function AgreementsPage() {
  const { t } = useTranslation();
  const { user } = useAuth();
  // Context-aware antd APIs — the static `Modal.confirm` / `message.*` are dead
  // under React 19 and would also render outside ConfigProvider (losing RTL + theme).
  const { message, modal } = App.useApp();
  const qc = useQueryClient();
  const [documentKey, setDocumentKey] = useState<AgreementDocumentKey>(AGREEMENT_DOCUMENT_KEYS[0]);
  const [preview, setPreview] = useState<AgreementDetail | null>(null);
  const [composeOpen, setComposeOpen] = useState(false);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [uploadFile, setUploadFile] = useState<UploadFile | null>(null);
  const [composeForm] = Form.useForm<ComposeForm>();
  const [uploadForm] = Form.useForm<{ title?: string }>();

  const isSuperAdmin = Boolean(user?.is_super_admin);

  const listQuery = useQuery({
    queryKey: ["agreements", documentKey],
    queryFn: () =>
      api.get<AgreementListItem[]>(endpoints.agreement.list, { document_key: documentKey }),
  });

  const invalidate = useCallback(() => {
    qc.invalidateQueries({ queryKey: ["agreements", documentKey] });
  }, [qc, documentKey]);

  const previewMut = useMutation({
    mutationFn: (id: number) => api.get<AgreementDetail>(endpoints.agreement.get, { id }),
    onSuccess: (row) => setPreview(row),
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  // The backend now refuses to create a draft at all when the body contains
  // placeholder-shaped text that will never substitute (e.g. `{{تاریخ روز}}`
  // for the real `{signed_at_date}}`) — agreement.placeholder_mistake, carrying
  // the exact offending fragments. Surface those verbatim instead of the
  // generic error text, so the author knows exactly what to fix without
  // having to guess from a translated one-liner.
  const reportError = useCallback(
    (err: unknown) => {
      const backendError = extractBackendError(err);
      if (backendError?.code === "agreement.placeholder_mistake") {
        const mistakes = backendError.details?.mistakes;
        if (Array.isArray(mistakes) && mistakes.length > 0) {
          message.error(
            t("agreements.placeholderMistakesToast", {
              fragments: mistakes.join("، "),
            }),
            10,
          );
          return;
        }
      }
      message.error(mapBackendError(err, t));
    },
    [message, t],
  );

  const composeMut = useMutation({
    mutationFn: (values: ComposeForm) =>
      api.post<AgreementDetail>(endpoints.agreement.compose, {
        document_key: documentKey,
        title: values.title?.trim() || null,
        body_markdown: values.body_markdown,
      }),
    onSuccess: () => {
      setComposeOpen(false);
      composeForm.resetFields();
      invalidate();
      message.success(t("agreements.draftCreated"));
    },
    onError: reportError,
  });

  const uploadMut = useMutation({
    mutationFn: (values: { title?: string }) => {
      const form = new FormData();
      form.append("file", uploadFile?.originFileObj as Blob, uploadFile?.name ?? "agreement.docx");
      form.append("document_key", documentKey);
      if (values.title?.trim()) form.append("title", values.title.trim());
      return api.postForm<AgreementDetail>(endpoints.agreement.upload, form);
    },
    onSuccess: () => {
      setUploadOpen(false);
      setUploadFile(null);
      uploadForm.resetFields();
      invalidate();
      message.success(t("agreements.draftCreated"));
    },
    onError: reportError,
  });

  const publishMut = useMutation({
    mutationFn: (id: number) =>
      api.put<AgreementDetail>(endpoints.agreement.publish, undefined, { id }),
    onSuccess: () => {
      invalidate();
      message.success(t("agreements.publishSuccess"));
    },
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const archiveMut = useMutation({
    mutationFn: (id: number) =>
      api.put<AgreementDetail>(endpoints.agreement.archive, undefined, { id }),
    onSuccess: () => {
      invalidate();
      message.success(t("agreements.archiveSuccess"));
    },
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const deleteMut = useMutation({
    mutationFn: (id: number) => api.delete(endpoints.agreement.draft, { id }),
    onSuccess: () => {
      invalidate();
      message.success(t("agreements.draftDeleted"));
    },
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const downloadMut = useMutation({
    mutationFn: (id: number) => api.getBlob(endpoints.agreement.downloadOriginal, { id }),
    onSuccess: ({ blob, filename }) => downloadBlob(blob, filename),
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  /** Start a new version pre-filled with an existing one's text. */
  const editFromMut = useMutation({
    mutationFn: (row: AgreementListItem) =>
      api.get<AgreementSource>(endpoints.agreement.source, { id: row.id }),
    onSuccess: (src) => {
      if (src.source_markdown === null) {
        message.warning(t("agreements.noTextSource"));
        return;
      }
      composeForm.setFieldsValue({
        title: src.title ?? undefined,
        body_markdown: src.source_markdown,
      });
      setComposeOpen(true);
    },
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const confirmPublish = useCallback(
    (row: AgreementListItem) => {
      modal.confirm({
        title: t("agreements.publishConfirmTitle"),
        content: t("agreements.publishConfirmBody", { version: row.version_number }),
        okText: t("agreements.publish"),
        cancelText: t("common.cancel"),
        okButtonProps: { danger: true },
        onOk: () => publishMut.mutateAsync(row.id),
      });
    },
    [t, modal, publishMut],
  );

  const confirmArchive = useCallback(
    (row: AgreementListItem) => {
      modal.confirm({
        title: t("agreements.archiveConfirmTitle"),
        content: t("agreements.archiveConfirmBody"),
        okText: t("agreements.archive"),
        cancelText: t("common.cancel"),
        okButtonProps: { danger: true },
        onOk: () => archiveMut.mutateAsync(row.id),
      });
    },
    [t, modal, archiveMut],
  );

  const agreementRows = useMemo(() => listQuery.data ?? [], [listQuery.data]);
  const tableFilter = useTableFilter(agreementRows);

  const agreementColumns = useMemo(
    (): ExportableColumn<AgreementListItem>[] => [
      {
        title: t("agreements.version"),
        dataIndex: "version_number",
        width: 90,
        render: (v: number) => <Text strong>{`v${v}`}</Text>,
      },
      {
        title: t("common.colTitle"),
        dataIndex: "title",
        render: (v: string | null) => v ?? <Text type="secondary">—</Text>,
      },
      {
        title: t("common.colStatus"),
        dataIndex: "status",
        width: 130,
        render: (v: AgreementStatus) => (
          <Tag color={STATUS_COLOR[v]}>{t(`agreements.status.${v}`)}</Tag>
        ),
      },
      {
        title: t("agreements.publishedAt"),
        dataIndex: "published_at",
        width: 170,
        render: (v: string | null) =>
          v ? formatJalaliDateTime(v) : <Text type="secondary">—</Text>,
      },
      {
        title: t("agreements.createdAt"),
        dataIndex: "created_at",
        width: 170,
        render: (v: string) => formatJalaliDateTime(v),
      },
      {
        title: t("common.actions"),
        width: 400,
        render: (_: unknown, row: AgreementListItem) => (
          <Space size="small" wrap>
            <Button size="small" icon={<EyeOutlined />} onClick={() => previewMut.mutate(row.id)}>
              {t("agreements.preview")}
            </Button>
            <Button size="small" icon={<EditOutlined />} onClick={() => editFromMut.mutate(row)}>
              {t("agreements.newFromThis")}
            </Button>
            <Button
              size="small"
              icon={<DownloadOutlined />}
              onClick={() => downloadMut.mutate(row.id)}
            >
              {t("agreements.downloadOriginal")}
            </Button>
            {row.status === "draft" && isSuperAdmin && (
              <Button
                size="small"
                type="primary"
                icon={<SendOutlined />}
                onClick={() => confirmPublish(row)}
              >
                {t("agreements.publish")}
              </Button>
            )}
            {row.status === "published" && isSuperAdmin && (
              <Button
                size="small"
                danger
                icon={<RollbackOutlined />}
                onClick={() => confirmArchive(row)}
              >
                {t("agreements.archive")}
              </Button>
            )}
            {row.status === "draft" && (
              <Popconfirm
                title={t("agreements.deleteDraftConfirm")}
                okText={t("common.delete")}
                cancelText={t("common.cancel")}
                onConfirm={() => deleteMut.mutate(row.id)}
              >
                <Button size="small" danger icon={<DeleteOutlined />}>
                  {t("common.delete")}
                </Button>
              </Popconfirm>
            )}
          </Space>
        ),
      },
    ],
    [
      t,
      isSuperAdmin,
      previewMut,
      editFromMut,
      downloadMut,
      deleteMut,
      confirmPublish,
      confirmArchive,
    ],
  );

  const { columns, ExportBar } = useMemo(
    () =>
      withColumnFilters(agreementColumns, tableFilter, {
        export: { title: t("agreements.title") },
      }),
    [agreementColumns, tableFilter, t],
  );

  const rows = listQuery.data ?? [];
  const active = rows.find((r) => r.status === "published") ?? null;

  return (
    <div className="fit-page">
      <Card>
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "flex-start",
            gap: 16,
          }}
        >
          <div>
            <Title level={3} style={{ margin: 0 }}>
              {t("agreements.title")}
            </Title>
            <Text type="secondary">{t("agreements.subtitle")}</Text>
          </div>
          <Space>
            <Button
              type="primary"
              icon={<EditOutlined />}
              onClick={() => {
                composeForm.resetFields();
                setComposeOpen(true);
              }}
            >
              {t("agreements.composeNew")}
            </Button>
            <Button icon={<CloudUploadOutlined />} onClick={() => setUploadOpen(true)}>
              {t("agreements.uploadNew")}
            </Button>
          </Space>
        </div>
      </Card>

      <Alert
        type="info"
        showIcon
        message={t("agreements.howItWorksTitle")}
        description={
          <Paragraph style={{ margin: 0, whiteSpace: "pre-line" }}>
            {t("agreements.howItWorksBody")}
          </Paragraph>
        }
      />

      <FitTableCard
        toolbar={
          <>
            <Tabs
              activeKey={documentKey}
              onChange={(k) => setDocumentKey(k as AgreementDocumentKey)}
              items={AGREEMENT_DOCUMENT_KEYS.map((key) => ({
                key,
                label: t(`agreements.doc.${key}`),
              }))}
            />

            {active ? (
              <Alert
                type="success"
                showIcon
                style={{ marginBottom: 16 }}
                message={t("agreements.activeBanner", {
                  version: active.version_number,
                  title: active.title ?? "—",
                })}
              />
            ) : (
              <Alert
                type="warning"
                showIcon
                style={{ marginBottom: 16 }}
                message={t("agreements.noActiveBanner")}
              />
            )}

            <ExportBar />
          </>
        }
      >
        {(scrollY) => (
          <Table<AgreementListItem>
            rowKey="id"
            size="small"
            dataSource={tableFilter.filteredData}
            loading={listQuery.isLoading}
            pagination={false}
            columns={columns}
            scroll={{ x: 1200, y: scrollY }}
          />
        )}
      </FitTableCard>

      {/* ─── preview ─── */}
      <Modal
        title={
          preview
            ? t("agreements.previewTitle", { version: preview.version_number })
            : t("agreements.preview")
        }
        open={!!preview}
        onCancel={() => setPreview(null)}
        footer={null}
        width={860}
      >
        {preview && (
          <Space direction="vertical" style={{ width: "100%" }}>
            <Text type="secondary" copyable={{ text: preview.content_hash }}>
              {t("agreements.contentHash")}: {preview.content_hash.slice(0, 16)}…
            </Text>
            {preview.placeholder_mistakes.length > 0 && (
              <Alert
                type="error"
                showIcon
                message={t("agreements.placeholderMistakesTitle")}
                description={
                  <Space direction="vertical" size={4}>
                    <Text>{t("agreements.placeholderMistakesBody")}</Text>
                    <Space wrap size={[4, 4]}>
                      {preview.placeholder_mistakes.map((fragment) => (
                        <Typography.Text key={fragment} code>
                          {fragment}
                        </Typography.Text>
                      ))}
                    </Space>
                  </Space>
                }
              />
            )}
            <Card
              size="small"
              style={{ maxHeight: "60vh", overflowY: "auto" }}
              styles={{ body: { direction: "rtl", textAlign: "right", lineHeight: 1.9 } }}
            >
              {/* Sanitized server-side with a hard nh3 allow-list (ADR 0026 / AG-1);
                  the trust boundary is the backend, so this is safe to render. */}
              <div dangerouslySetInnerHTML={{ __html: preview.content_html }} />
            </Card>
          </Space>
        )}
      </Modal>

      {/* ─── compose a new version from text ─── */}
      <Modal
        title={t("agreements.composeNew")}
        open={composeOpen}
        onCancel={() => setComposeOpen(false)}
        onOk={() => composeForm.submit()}
        confirmLoading={composeMut.isPending}
        okText={t("agreements.saveDraft")}
        cancelText={t("common.cancel")}
        width={860}
      >
        <Form form={composeForm} layout="vertical" onFinish={(v) => composeMut.mutate(v)}>
          <Alert
            type="info"
            showIcon
            style={{ marginBottom: 12 }}
            message={t("agreements.composeHint")}
          />
          <ContractPlaceholderReference />
          <Form.Item name="title" label={t("agreements.versionTitle")}>
            <Input placeholder={t("agreements.versionTitlePlaceholder")} maxLength={200} />
          </Form.Item>
          <Form.Item
            name="body_markdown"
            label={t("agreements.body")}
            rules={[{ required: true, message: t("agreements.bodyRequired") }]}
          >
            <Input.TextArea rows={18} style={{ fontFamily: "inherit", lineHeight: 1.9 }} />
          </Form.Item>
        </Form>
      </Modal>

      {/* ─── upload a .docx as a new version ─── */}
      <Modal
        title={t("agreements.uploadNew")}
        open={uploadOpen}
        onCancel={() => setUploadOpen(false)}
        onOk={() => uploadForm.submit()}
        confirmLoading={uploadMut.isPending}
        okButtonProps={{ disabled: !uploadFile }}
        okText={t("agreements.saveDraft")}
        cancelText={t("common.cancel")}
        width={640}
      >
        <Form form={uploadForm} layout="vertical" onFinish={(v) => uploadMut.mutate(v)}>
          <Form.Item name="title" label={t("agreements.versionTitle")}>
            <Input placeholder={t("agreements.versionTitlePlaceholder")} maxLength={200} />
          </Form.Item>
          <Upload.Dragger
            accept=".docx"
            maxCount={1}
            beforeUpload={() => false}
            fileList={uploadFile ? [uploadFile] : []}
            onChange={({ fileList }) => setUploadFile(fileList[0] ?? null)}
            onRemove={() => setUploadFile(null)}
          >
            <p className="ant-upload-drag-icon">
              <InboxOutlined />
            </p>
            <p className="ant-upload-text">{t("agreements.uploadHint")}</p>
            <p className="ant-upload-hint">{t("agreements.uploadFormatHint")}</p>
          </Upload.Dragger>
        </Form>
      </Modal>
    </div>
  );
}
