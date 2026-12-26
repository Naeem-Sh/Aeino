import { formatNumber } from "@shared/utils/format";
import { useState, useCallback, useMemo } from "react";
import {
  Alert,
  Card,
  Table,
  Tabs,
  Tag,
  Button,
  Space,
  Typography,
  Modal,
  Form,
  Input,
  Select,
  Segmented,
  message,
  Popconfirm,
} from "antd";
import {
  PlusOutlined,
  EditOutlined,
  DeleteOutlined,
  EyeOutlined,
  MessageOutlined,
  MobileOutlined,
  DesktopOutlined,
  NotificationOutlined,
} from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import { api, endpoints, mapBackendError } from "@api";
import type {
  CeremonyType,
  MessageTemplate,
  MessageTemplateList,
  PlaceholderCatalogue,
  TemplatePlaceholder,
  TriggerDoc,
} from "@shared/types/models";
import { useTableFilter } from "@shared/hooks/useTableFilter";
import { withColumnFilters, type ExportableColumn } from "@shared/hooks/withColumnFilters";
import {
  NESTED_TABLE_BODY_HEIGHT,
  STACKED_TABLE_BODY_HEIGHT,
} from "@shared/utils/tableLayout";

const { Title, Text, Paragraph } = Typography;

// Grouping/label metadata ONLY. Membership is the backend catalogue's decision
// (`phQ.data.triggers`, from ADMIN_EDITABLE_TRIGGERS): a code here but not there
// is dropped, and a code there but in no group below lands under "other" rather
// than vanishing.
//
// That last half used to be missing, and it cost a whole template. The backend
// had shipped `invitation.guest` fully admin-editable — in the catalogue, in the
// placeholder table, in TRIGGER_DOCS, with its own length validation and its own
// mapped 422 — but this list never learned the code, and the dropdown was built
// as the *intersection*, so the one message Aeino sends in bulk was the one
// message no operator could write. Its text came from the shipped fallback
// instead, which is to say changing it needed a deploy.
const TRIGGER_GROUPS = [
  {
    labelKey: "messageTemplates.triggerGroupGift",
    codes: [
      "gift_paid.payer",
      "gift_paid.host",
      "gift_paid.honoree",
      "gift_failed.payer",
      "gift_refunded.payer",
    ],
  },
  {
    labelKey: "messageTemplates.triggerGroupCeremony",
    codes: [
      "ceremony.registration_start.host",
      "ceremony.published.host",
      "ceremony.invitation_offer.host",
    ],
  },
  {
    labelKey: "messageTemplates.triggerGroupInvitation",
    codes: ["invitation.guest"],
  },
  {
    labelKey: "messageTemplates.triggerGroupSettlement",
    codes: ["settlement_paid.host", "settlement_failed.host"],
  },
];

const GROUPED_CODES = new Set(TRIGGER_GROUPS.flatMap((g) => g.codes));

// Channel drives the badge beside every trigger. `in_app` is the one that earns
// its place: those bodies never reach a phone, and an author who assumes SMS
// writes 70-character copy for what is actually a page banner.
const CHANNEL_META: Record<string, { color: string; icon: React.ReactNode }> = {
  sms: { color: "blue", icon: <MessageOutlined /> },
  in_app: { color: "purple", icon: <DesktopOutlined /> },
  sms_in_app: { color: "geekblue", icon: <MobileOutlined /> },
  sms_push: { color: "cyan", icon: <NotificationOutlined /> },
};

// The panel is split by surface, not by domain: an SMS body is costed per
// 70-character segment and an in-app body is not, which is the one distinction
// an author has to get right before writing a word.
type ChannelTab = "sms" | "in_app";

// Which channels each tab shows. `sms_in_app` is deliberately in BOTH — it is a
// single body that dispatches to a phone *and* renders on the ceremony page, so
// hiding it from either tab would mean an admin reviewing that surface never
// sees the copy it actually shows. Splitting it into two rows is not an option
// either: the two surfaces are kept in lock-step by design (see the notification
// router's /rendered-message).
const TAB_CHANNELS: Record<ChannelTab, readonly string[]> = {
  sms: ["sms", "sms_push", "sms_in_app"],
  in_app: ["in_app", "sms_in_app"],
};

function ChannelTag({ channel }: { channel: string }) {
  const { t } = useTranslation();
  const meta = CHANNEL_META[channel];
  return (
    <Tag color={meta?.color} icon={meta?.icon} style={{ marginInlineEnd: 0 }}>
      {t(`messageTemplates.channel.${channel}`, { defaultValue: channel })}
    </Tag>
  );
}

/**
 * When this message goes out, to whom, and on what channel.
 *
 * The catalogue is compiled beside the trigger constants in the backend, so it
 * cannot drift from the code that dispatches them. A trigger with no entry
 * renders nothing rather than a guess — visibly incomplete beats confidently wrong.
 */
function TriggerHint({ doc, compact }: { doc?: TriggerDoc; compact?: boolean }) {
  const { t } = useTranslation();
  if (!doc) return null;
  return (
    <Space direction="vertical" size={2} style={{ width: "100%" }}>
      <Space size={4} wrap>
        <ChannelTag channel={doc.channel} />
        <Text type="secondary" style={{ fontSize: compact ? 11 : 12 }}>
          {t("messageTemplates.hintRecipient", { recipient: doc.recipient })}
        </Text>
      </Space>
      <Text type="secondary" style={{ fontSize: compact ? 11 : 12, lineHeight: 1.8 }}>
        {doc.when}
      </Text>
    </Space>
  );
}

export default function MessageTemplatesPage() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState<MessageTemplate | null>(null);
  const [previewOpen, setPreviewOpen] = useState<MessageTemplate | null>(null);
  const [previewRendered, setPreviewRendered] = useState<string>("");
  // Which ceremony type's sample data the preview renders against. A template
  // scoped to a type is pinned to it; a global one is previewable as either,
  // because its single body has to read correctly at both a wedding and a ترحیم.
  const [previewTypeId, setPreviewTypeId] = useState<number | null>(null);
  const [createTrigger, setCreateTrigger] = useState<string | undefined>();
  const [tab, setTab] = useState<ChannelTab>("sms");
  const [form] = Form.useForm();
  const [editForm] = Form.useForm();

  const q = useQuery({
    queryKey: ["message-templates"],
    queryFn: () => api.get<MessageTemplateList>(endpoints.messageTemplates.list),
  });

  const ctQ = useQuery({
    queryKey: ["ceremony-types"],
    queryFn: () => api.get<CeremonyType[]>(endpoints.messageTemplates.ceremonyTypes),
  });

  // Placeholder reference + the valid trigger codes. Static server-side, so a
  // long staleTime is safe; it only changes when the backend ships a new token.
  const phQ = useQuery({
    queryKey: ["message-template-placeholders"],
    queryFn: () => api.get<PlaceholderCatalogue>(endpoints.messageTemplates.placeholders),
    staleTime: 60 * 60_000,
  });

  const docByCode = useMemo(
    () => new Map((phQ.data?.trigger_docs ?? []).map((d) => [d.code, d])),
    [phQ.data],
  );

  const createMut = useMutation({
    mutationFn: (body: Record<string, unknown>) => api.post(endpoints.messageTemplates.base, body),
    onSuccess: () => {
      setOpen(false);
      setCreateTrigger(undefined);
      form.resetFields();
      qc.invalidateQueries({ queryKey: ["message-templates"] });
      message.success(t("common.create"));
    },
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const updateMut = useMutation({
    mutationFn: ({ id, body }: { id: number; body: Record<string, unknown> }) =>
      api.patch(endpoints.messageTemplates.base, body, { id }),
    onSuccess: () => {
      setEditing(null);
      qc.invalidateQueries({ queryKey: ["message-templates"] });
    },
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const deleteMut = useMutation({
    mutationFn: (id: number) => api.delete(endpoints.messageTemplates.base, { id }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["message-templates"] }),
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const previewMut = useMutation({
    mutationFn: (vars: { body_fa: string; ceremony_type_id: number | null }) =>
      api.post<{
        rendered: string;
        variables_used: Record<string, string>;
        ceremony_type_code: string | null;
      }>(endpoints.messageTemplates.preview, vars),
    onSuccess: (out) => setPreviewRendered(out.rendered),
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const ctMap = useMemo(
    () => new Map((ctQ.data ?? []).map((c) => [c.id, c.name_fa])),
    [ctQ.data],
  );

  // A trigger the catalogue does not document has no known channel, so it is
  // shown under both tabs rather than filtered out of both. Same reasoning as
  // TriggerHint rendering nothing instead of guessing: a row that silently
  // disappears is the one failure this split must not introduce.
  const inTab = useCallback(
    (triggerCode: string, which: ChannelTab) => {
      const channel = docByCode.get(triggerCode)?.channel;
      if (!channel) return true;
      return TAB_CHANNELS[which].includes(channel);
    },
    [docByCode],
  );

  const visibleTemplates = useMemo(
    () => (q.data?.items ?? []).filter((it) => inTab(it.trigger_code, tab)),
    [q.data, tab, inTab],
  );

  // Every trigger the backend will accept, in this tab, grouped for reading.
  // Built from the catalogue outward rather than from TRIGGER_GROUPS inward, so
  // a trigger the backend adds is offered the day it ships — under "other" until
  // someone gives it a home — instead of waiting for this file to catch up.
  const triggerOptions = useMemo(() => {
    const toOption = (v: string) => ({
      value: v,
      label: t(`messageTemplates.trigger.${v}`, { defaultValue: v }),
    });
    const catalogue = (phQ.data?.triggers ?? []).filter((v) => inTab(v, tab));
    const groups = TRIGGER_GROUPS.map((g) => ({
      label: t(g.labelKey),
      options: g.codes.filter((v) => catalogue.includes(v)).map(toOption),
    }));
    const ungrouped = catalogue.filter((v) => !GROUPED_CODES.has(v));
    if (ungrouped.length > 0) {
      groups.push({
        label: t("messageTemplates.triggerGroupOther"),
        options: ungrouped.map(toOption),
      });
    }
    // A group left with no options is dropped rather than rendered as a bare
    // header.
    return groups.filter((g) => g.options.length > 0);
  }, [phQ.data, tab, inTab, t]);

  const tabCounts = useMemo(() => {
    const items = q.data?.items ?? [];
    return {
      sms: items.filter((it) => inTab(it.trigger_code, "sms")).length,
      in_app: items.filter((it) => inTab(it.trigger_code, "in_app")).length,
    };
  }, [q.data, inTab]);

  const openCreate = useCallback(() => setOpen(true), []);
  const closeCreate = useCallback(() => {
    setOpen(false);
    setCreateTrigger(undefined);
  }, []);
  const closeEdit = useCallback(() => setEditing(null), []);
  const closePreview = useCallback(() => setPreviewOpen(null), []);

  const openPreview = useCallback(
    (r: MessageTemplate) => {
      // A global template has no type of its own, so it gets previewed as the
      // first one and the admin can switch. A scoped one only ever renders as
      // its own type — that is the whole point of it being scoped.
      const typeId = r.ceremony_type_id ?? ctQ.data?.[0]?.id ?? null;
      setPreviewOpen(r);
      setPreviewTypeId(typeId);
      setPreviewRendered("");
      previewMut.mutate({ body_fa: r.body_fa, ceremony_type_id: typeId });
    },
    [ctQ.data, previewMut],
  );

  const changePreviewType = useCallback(
    (typeId: number) => {
      if (!previewOpen) return;
      setPreviewTypeId(typeId);
      previewMut.mutate({ body_fa: previewOpen.body_fa, ceremony_type_id: typeId });
    },
    [previewOpen, previewMut],
  );
  const submitCreate = useCallback(() => form.submit(), [form]);
  const submitEdit = useCallback(() => editForm.submit(), [editForm]);

  const tableFilter = useTableFilter(visibleTemplates);

  const templatesColumns = useMemo((): ExportableColumn<MessageTemplate>[] => [
    {
      title: t("messageTemplates.ceremonyType"),
      dataIndex: "ceremony_type_id",
      width: 200,
      render: (v: number | null) =>
        v == null ? (
          <Tag>{t("messageTemplates.defaultGlobal")}</Tag>
        ) : (
          <Tag color="blue">{ctMap.get(v) ?? `#${v}`}</Tag>
        ),
    },
    {
      title: t("messageTemplates.triggerCode"),
      dataIndex: "trigger_code",
      width: 360,
      render: (v: string) => (
        <Space direction="vertical" size={2} style={{ width: "100%" }}>
          <Text strong>{t(`messageTemplates.trigger.${v}`, { defaultValue: v })}</Text>
          <Text type="secondary" style={{ fontSize: 11 }}><code>{v}</code></Text>
          <TriggerHint doc={docByCode.get(v)} compact />
        </Space>
      ),
    },
    { title: t("messageTemplates.body"), dataIndex: "body_fa", width: 320, ellipsis: true },
    {
      title: t("users.isActive"),
      dataIndex: "is_active",
      width: 100,
      align: "center" as const,
      render: (v: boolean) => v ? <Tag color="green">{t("common.yes")}</Tag> : <Tag>{t("common.no")}</Tag>,
    },
    {
      title: t("common.actions"),
      width: 320,
      render: (_: unknown, r: MessageTemplate) => (
        <Space size="small" wrap>
          <Button size="small" icon={<EyeOutlined />} onClick={() => openPreview(r)}>
            {t("messageTemplates.preview")}
          </Button>
          <Button size="small" icon={<EditOutlined />} onClick={() => {
            setEditing(r);
            editForm.setFieldsValue(r);
          }}>
            {t("common.edit")}
          </Button>
          <Popconfirm title={t("common.delete")} onConfirm={() => deleteMut.mutate(r.id)}>
            <Button danger size="small" icon={<DeleteOutlined />}>{t("common.delete")}</Button>
          </Popconfirm>
        </Space>
      ),
    },
  ], [t, ctMap, editForm, deleteMut, openPreview, docByCode]);

  const { columns, ExportBar } = useMemo(
    () =>
      withColumnFilters(templatesColumns, tableFilter, {
        export: { title: t("messageTemplates.title") },
      }),
    [templatesColumns, tableFilter, t],
  );

  const placeholderColumns = useMemo(() => [
    {
      title: t("messageTemplates.phName"),
      dataIndex: "name",
      width: 200,
      render: (v: string) => <code>{`{${v}}`}</code>,
    },
    {
      title: t("messageTemplates.phTriggers"),
      dataIndex: "triggers",
      width: 340,
      render: (v: string[]) => (
        <Space size={[4, 4]} wrap>
          {v.map((code) => <Tag key={code} style={{ marginInlineEnd: 0 }}>{code}</Tag>)}
        </Space>
      ),
    },
    { title: t("messageTemplates.phSource"), dataIndex: "source" },
  ], [t]);

  return (
    <Space direction="vertical" size="middle" style={{ width: "100%" }}>
      <Card>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 12 }}>
          <Title level={3} style={{ margin: 0 }}>{t("messageTemplates.title")}</Title>
          <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
            {t("messageTemplates.createNew")}
          </Button>
        </div>
      </Card>

      <Card>
        <Tabs
          activeKey={tab}
          onChange={(k) => setTab(k as ChannelTab)}
          items={[
            {
              key: "sms",
              label: (
                <Space size={6}>
                  <MessageOutlined />
                  {t("messageTemplates.tabSms")}
                  <Tag style={{ marginInlineEnd: 0 }}>{formatNumber(tabCounts.sms)}</Tag>
                </Space>
              ),
            },
            {
              key: "in_app",
              label: (
                <Space size={6}>
                  <DesktopOutlined />
                  {t("messageTemplates.tabInApp")}
                  <Tag style={{ marginInlineEnd: 0 }}>{formatNumber(tabCounts.in_app)}</Tag>
                </Space>
              ),
            },
          ]}
        />
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 16 }}
          message={
            tab === "sms" ? t("messageTemplates.tabSmsHint") : t("messageTemplates.tabInAppHint")
          }
        />
        <ExportBar style={{ marginBottom: 8 }} />
        <Table<MessageTemplate>
          rowKey="id"
          size="small"
          dataSource={tableFilter.filteredData}
          loading={q.isLoading}
          pagination={false}
          columns={columns}
          scroll={{ x: 1300, y: STACKED_TABLE_BODY_HEIGHT }}
        />
      </Card>

      <Card title={t("messageTemplates.phTitle")}>
        <Paragraph type="secondary" style={{ marginBottom: 16 }}>
          {t("messageTemplates.phIntro")}
        </Paragraph>
        <Table<TemplatePlaceholder>
          rowKey="name"
          dataSource={phQ.data?.placeholders ?? []}
          loading={phQ.isLoading}
          pagination={false}
          size="small"
          columns={placeholderColumns}
          scroll={{ y: NESTED_TABLE_BODY_HEIGHT }}
        />
      </Card>

      <Modal title={t("messageTemplates.createNew")} open={open} onCancel={closeCreate} onOk={submitCreate} confirmLoading={createMut.isPending} width={640}>
        <Form form={form} layout="vertical" onFinish={(v) => createMut.mutate(v)}>
          <Form.Item name="ceremony_type_id" label={t("messageTemplates.ceremonyType")}>
            <Select
              allowClear
              placeholder={t("messageTemplates.defaultGlobal")}
              options={(ctQ.data ?? []).map((c) => ({ value: c.id, label: c.name_fa }))}
            />
          </Form.Item>
          <Form.Item name="trigger_code" label={t("messageTemplates.triggerCode")} rules={[{ required: true }]}>
            <Select
              showSearch
              optionFilterProp="label"
              loading={phQ.isLoading}
              onChange={(v: string) => setCreateTrigger(v)}
              // Scoped to the open tab, so an author on the in-app tab cannot
              // start writing 70-character SMS copy by picking the wrong
              // trigger. Nothing becomes unreachable: dual-channel and
              // undocumented triggers are offered under both tabs.
              options={triggerOptions}
            />
          </Form.Item>
          {/* Shown before the body box, so the author knows what they are
              writing for rather than discovering it after saving. */}
          {createTrigger && (
            <div style={{ marginBottom: 16 }}>
              <TriggerHint doc={docByCode.get(createTrigger)} />
            </div>
          )}
          <Form.Item name="body_fa" label={t("messageTemplates.body")} rules={[{ required: true }]}>
            <Input.TextArea rows={5} placeholder={t("messageTemplates.bodyPlaceholder")} />
          </Form.Item>
        </Form>
      </Modal>

      <Modal title={t("messageTemplates.editTitle")} open={!!editing} onCancel={closeEdit} onOk={submitEdit} confirmLoading={updateMut.isPending} width={640}>
        <Form form={editForm} layout="vertical" onFinish={(v) => editing && updateMut.mutate({ id: editing.id, body: v })}>
          {editing && (
            <Card size="small" style={{ marginBottom: 16 }}>
              <Space direction="vertical" size={4} style={{ width: "100%" }}>
                <Text strong>
                  {t(`messageTemplates.trigger.${editing.trigger_code}`, {
                    defaultValue: editing.trigger_code,
                  })}
                </Text>
                <TriggerHint doc={docByCode.get(editing.trigger_code)} />
              </Space>
            </Card>
          )}
          <Form.Item name="body_fa" label={t("messageTemplates.body")} rules={[{ required: true }]}>
            <Input.TextArea rows={5} />
          </Form.Item>
        </Form>
      </Modal>

      <Modal title={t("messageTemplates.previewTitle")} open={!!previewOpen} onCancel={closePreview} footer={null} width={520}>
        {previewOpen && (
          <Space direction="vertical" style={{ width: "100%" }}>
            <Text type="secondary">{t("messageTemplates.previewBody")}</Text>
            <Card size="small"><Text style={{ whiteSpace: "pre-wrap" }}>{previewOpen.body_fa}</Text></Card>

            {/* Which ceremony the sample data comes from. Without this the
                preview of a ترحیم body rendered a wedding's names into it. */}
            <Text type="secondary">{t("messageTemplates.previewSampleType")}</Text>
            {previewOpen.ceremony_type_id != null ? (
              <div>
                <Tag color="blue">
                  {ctMap.get(previewOpen.ceremony_type_id) ?? `#${previewOpen.ceremony_type_id}`}
                </Tag>
                <Text type="secondary" style={{ fontSize: 12 }}>
                  {t("messageTemplates.previewSampleTypePinned")}
                </Text>
              </div>
            ) : (
              <Space direction="vertical" size={4} style={{ width: "100%" }}>
                <Segmented<number>
                  value={previewTypeId ?? undefined}
                  onChange={changePreviewType}
                  options={(ctQ.data ?? []).map((c) => ({ value: c.id, label: c.name_fa }))}
                />
                <Text type="secondary" style={{ fontSize: 12 }}>
                  {t("messageTemplates.previewSampleTypeGlobal")}
                </Text>
              </Space>
            )}

            <Text type="secondary">{t("messageTemplates.previewSampleData")}</Text>
            <Card size="small" style={{ background: "#1c2128" }} loading={previewMut.isPending}>
              <Text strong style={{ whiteSpace: "pre-wrap" }}>{previewRendered || previewOpen.body_fa}</Text>
            </Card>
          </Space>
        )}
      </Modal>
    </Space>
  );
}
