import { NumberInput } from "@shared/components/NumberInput";
import { useState, useCallback, useMemo } from "react";
import { Card, Tabs, Input, Tag, Button, Typography, Modal, Form, Switch, message, Empty } from "antd";
import { EditOutlined, SearchOutlined, LockOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import { api, endpoints, mapBackendError } from "@api";
import PricingCard from "@admin/components/PricingCard";
import InvitationPricingCard from "@admin/components/InvitationPricingCard";
import type { SystemSetting } from "@shared/types/models";
import type { FormInstance } from "antd";
import { formatNumber, formatTomanInWords } from "@shared/utils/format";

const { Title, Text } = Typography;

// ─── Category taxonomy (prefix-driven, order-sensitive) ──────────────────────
// `test` is evaluated top-to-bottom, so narrower buckets must precede the
// broader prefix buckets (e.g. `legal.` before `gift.`).
//
// Site copy (landing.*, gift.result_*, the guest confirmation text) used to have
// its own buckets here plus a client-side filter that dropped them again. Both
// are gone: those keys are withdrawn server-side now
// (_SUPERSEDED_BY_CONTENT_STUDIO in admin/system_setting/service.py), so
// GET /settings/list never returns them and the Content Studio is the single
// editor for copy. Do not re-add a client-side filter — it would be a second
// source of truth that silently drifts from the server's.
type CategoryDef = { id: string; labelKey: string; test: (key: string) => boolean };

//
// Pricing (commission.*, the gift amount bounds, the refund threshold) is not a
// bucket here either: those keys are withdrawn server-side too
// (_OWNED_BY_PRICING_CARD) because the «قیمت‌گذاری هدیه» tab edits them as one
// validated rule. A per-key modal cannot catch a min above a max. The four
// invitation pricing keys are withdrawn for the same reason
// (_OWNED_BY_INVITATION_PRICING_CARD) — the `invitation` bucket below holds
// only what the invitation pricing tab does not own.
const CATEGORIES: CategoryDef[] = [
  { id: "legal", labelKey: "settings.cat.legal", test: (k) => k.startsWith("legal.") },
  { id: "gift", labelKey: "settings.cat.gift", test: (k) => k.startsWith("gift.") },
  {
    id: "payment",
    labelKey: "settings.cat.payment",
    test: (k) => k.startsWith("payment.") || k.startsWith("mock_gateway."),
  },
  {
    id: "commission",
    labelKey: "settings.cat.commission",
    test: (k) => k.startsWith("commission.") || k.startsWith("refund."),
  },
  {
    id: "ceremony",
    labelKey: "settings.cat.ceremony",
    test: (k) => k.startsWith("ceremony.") || k.startsWith("host."),
  },
  // What is left of `invitation.*` after the four pricing keys are withdrawn
  // server-side (_OWNED_BY_INVITATION_PRICING_CARD): list caps, the SMS body
  // ceiling, the order TTL and the dispatch-queue knobs.
  { id: "invitation", labelKey: "settings.cat.invitation", test: (k) => k.startsWith("invitation.") },
  {
    id: "brand",
    labelKey: "settings.cat.brand",
    test: (k) => k.startsWith("brand.") || k.startsWith("sms.") || k === "aeino.base_url",
  },
  {
    id: "security",
    labelKey: "settings.cat.security",
    test: (k) => k.startsWith("stepup.") || k.startsWith("external."),
  },
  {
    id: "notification",
    labelKey: "settings.cat.notification",
    test: (k) =>
      k.startsWith("notification.") || k.startsWith("kyc.") || k.startsWith("balance_snapshot."),
  },
  { id: "theme", labelKey: "settings.cat.theme", test: (k) => k.startsWith("theme.") },
  { id: "accounting", labelKey: "settings.cat.accounting", test: (k) => k.startsWith("accounting.") },
];

const OTHER: CategoryDef = { id: "other", labelKey: "settings.cat.other", test: () => true };

function categoryOf(key: string): string {
  for (const c of CATEGORIES) if (c.test(key)) return c.id;
  return OTHER.id;
}

// A string setting counts as long text when it wraps or exceeds a line-ish
// length — it then gets a wide modal + autosizing textarea instead of a cramped
// single-line input. JSON is always multi-line.
function isLongText(s: SystemSetting): boolean {
  if (s.value_type === "json") return true;
  if (s.value_type !== "string") return false;
  const v = String(s.value ?? "");
  return v.length > 80 || v.includes("\n");
}

/**
 * Which SYSTEM_SETTING rows hold money. Amounts are stored in Rials
 * project-wide, and nothing in the row's own shape says "this is money" — the
 * key is the record of it, so the naming convention is the test.
 */
function isMoneySetting(key: string): boolean {
  return /(_rial|\.setup_fee|_fee$|_amount$|threshold)/.test(key);
}

/** Live Toman equivalent of the Rial amount currently typed in the value field. */
function MoneySettingHint({ form }: { form: FormInstance }) {
  const value = Form.useWatch("value", form);
  const n = Number(value);
  if (!Number.isFinite(n) || n <= 0) return null;
  return (
    <span>
      {`معادل ${formatNumber(Math.floor(n / 10))} تومان`}
      <span style={{ color: "#bfbfbf" }}> ({formatTomanInWords(n)})</span>
    </span>
  );
}

export default function SettingsPage() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [editing, setEditing] = useState<SystemSetting | null>(null);
  const [search, setSearch] = useState("");
  const [form] = Form.useForm();

  const q = useQuery({
    queryKey: ["settings"],
    queryFn: () => api.get<SystemSetting[]>(endpoints.settings.list),
  });

  const updateMut = useMutation({
    mutationFn: ({ key, value }: { key: string; value: unknown }) =>
      api.patch(endpoints.settings.update, { value }, { key }),
    onSuccess: () => {
      setEditing(null);
      qc.invalidateQueries({ queryKey: ["settings"] });
      message.success(t("settings.saveSuccess"));
    },
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const openEdit = useCallback(
    (s: SystemSetting) => {
      setEditing(s);
      form.setFieldsValue({ value: s.value_type === "json" ? JSON.stringify(s.value, null, 2) : s.value });
    },
    [form],
  );
  const closeEdit = useCallback(() => setEditing(null), []);
  const submitEdit = useCallback(() => form.submit(), [form]);

  const renderValuePreview = useCallback((s: SystemSetting) => {
    if (s.value_type === "bool") {
      return s.value ? <Tag color="green">true</Tag> : <Tag>false</Tag>;
    }
    const raw = s.value_type === "json" ? JSON.stringify(s.value) : String(s.value ?? "");
    const oneLine = raw.replace(/\s+/g, " ").trim();
    return (
      <Text
        type="secondary"
        style={{ fontSize: 12, display: "block", maxWidth: 640, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}
        title={raw}
      >
        {oneLine || "—"}
      </Text>
    );
  }, []);

  const renderInput = useCallback((s: SystemSetting) => {
    switch (s.value_type) {
      case "int":
        return (
          <NumberInput
            style={{ width: "100%", direction: "ltr" }}
            // A settings row that holds money says so against the box, the same
            // as every other amount field. Which rows those are is in the key —
            // the values are stored in Rials by convention (see the money rule
            // in CLAUDE.md), and the key is the only thing that records it.
            addonAfter={isMoneySetting(s.key) ? t("settings.rialUnit") : undefined}
          />
        );
      case "float":
        return <NumberInput style={{ width: "100%", direction: "ltr" }} step={0.01} />;
      case "bool":
        return <Switch />;
      case "json":
        // One of exactly two non-Vazir types in the product, kept deliberately
        // (product owner, 1405/05/17). This is a raw JSON editor, not UI copy:
        // bracket and quote alignment is what makes a malformed payload visible,
        // and that is what a proportional face destroys. The other exception is
        // the formula editor in PricingCard, for the same reason under a
        // security framing. Everything else — including the confirm field in
        // DangerousActionConfirm — is Vazir with `tabular-nums`.
        return <Input.TextArea autoSize={{ minRows: 4, maxRows: 22 }} style={{ fontFamily: "monospace", direction: "ltr" }} />;
      default:
        return isLongText(s) ? <Input.TextArea autoSize={{ minRows: 4, maxRows: 22 }} /> : <Input />;
    }
  }, []);

  // One reusable row — used both inside category tabs and in search results.
  const renderRow = useCallback(
    (s: SystemSetting) => (
      <div
        key={s.id}
        style={{
          display: "flex",
          alignItems: "flex-start",
          gap: 16,
          padding: "12px 4px",
          borderBottom: "1px solid #f0f0f0",
        }}
      >
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
            <Text strong>{s.label_fa}</Text>
            {s.is_super_admin_only && (
              <Tag color="gold" style={{ fontSize: 11, margin: 0 }}>
                {t("settings.superAdminOnly")}
              </Tag>
            )}
          </div>
          <code style={{ fontSize: 11, direction: "ltr", unicodeBidi: "embed", color: "#8c8c8c" }}>{s.key}</code>
          {s.description_fa && (
            <Text type="secondary" style={{ fontSize: 12, display: "block", marginTop: 2 }}>
              {s.description_fa}
            </Text>
          )}
          <div style={{ marginTop: 6 }}>
            <Text type="secondary" style={{ fontSize: 11 }}>
              {t("settings.currentValue")}:{" "}
            </Text>
            {renderValuePreview(s)}
          </div>
        </div>
        <div style={{ flexShrink: 0, paddingTop: 2 }}>
          {s.is_locked ? (
            <Tag icon={<LockOutlined />} color="red">
              {t("settings.lockedTag")}
            </Tag>
          ) : (
            <Button size="small" icon={<EditOutlined />} onClick={() => openEdit(s)}>
              {t("common.edit")}
            </Button>
          )}
        </div>
      </div>
    ),
    [t, openEdit, renderValuePreview],
  );

  // No filtering here: the server already withholds copy keys from this
  // endpoint (see the CATEGORIES note above).
  const all = useMemo(() => q.data ?? [], [q.data]);

  // Group settings by category, preserving the CATEGORIES ordering and dropping
  // empty buckets so the tab strip only shows categories that have content.
  const grouped = useMemo(() => {
    const map = new Map<string, SystemSetting[]>();
    for (const s of all) {
      const cid = categoryOf(s.key);
      const bucket = map.get(cid);
      if (bucket) bucket.push(s);
      else map.set(cid, [s]);
    }
    const ordered = [...CATEGORIES, OTHER].filter((c) => map.has(c.id));
    return ordered.map((c) => ({ def: c, items: map.get(c.id) ?? [] }));
  }, [all]);

  const searchResults = useMemo(() => {
    const term = search.trim().toLowerCase();
    if (!term) return null;
    return all.filter(
      (s) =>
        s.key.toLowerCase().includes(term) ||
        s.label_fa.toLowerCase().includes(term) ||
        (s.description_fa ?? "").toLowerCase().includes(term),
    );
  }, [all, search]);

  const categoryTabItems = useMemo(
    () =>
      grouped.map(({ def, items }) => ({
        key: def.id,
        // forceRender keeps every pane mounted (just hidden) — no re-fetch on
        // tab switch, and it keeps the whole settings set queryable.
        forceRender: true,
        label: (
          <span>
            {t(def.labelKey)} <Text type="secondary" style={{ fontSize: 12 }}>({items.length})</Text>
          </span>
        ),
        children: <div>{items.map(renderRow)}</div>,
      })),
    [grouped, t, renderRow],
  );

  // Three sections rather than one column. The two pricing editors are tall
  // forms, and stacking them above the settings table pushed the table itself
  // off the bottom of the screen — the page's main content became the part you
  // had to scroll past everything else to reach.
  //
  // The general table is first on purpose: it is what an operator opens this
  // page for, and the pricing cards are consulted deliberately. Antd mounts a
  // pane only once it is first activated, so landing here no longer fires the
  // pricing, preview and formula requests nobody asked for.
  const sectionTabItems = useMemo(
    () => [
      {
        key: "general",
        label: t("settings.tab.general"),
        children: (
          <Card>
            <Input
              allowClear
              prefix={<SearchOutlined />}
              placeholder={t("settings.searchPlaceholder")}
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              style={{ maxWidth: 420, marginBottom: 16 }}
            />

            {q.isLoading ? (
              <Card loading />
            ) : searchResults ? (
              searchResults.length ? (
                <div>{searchResults.map(renderRow)}</div>
              ) : (
                // The pricing keys are withheld from this endpoint, so a search
                // for one of them looks like the setting was deleted. Say where
                // it went instead of leaving the operator to conclude that.
                <Empty description={t("settings.noResults")}>
                  <Text type="secondary" style={{ fontSize: 12 }}>
                    {t("settings.noResultsPricingHint")}
                  </Text>
                </Empty>
              )
            ) : categoryTabItems.length ? (
              <Tabs tabPosition="left" items={categoryTabItems} />
            ) : (
              <Empty description={t("settings.noResults")} />
            )}
          </Card>
        ),
      },
      {
        key: "gift-pricing",
        label: t("settings.tab.giftPricing"),
        // A real form rather than rows in the table: the fields constrain each
        // other, and it decides what every guest is charged.
        children: <PricingCard />,
      },
      {
        key: "invitation-pricing",
        label: t("settings.tab.invitationPricing"),
        // Same reasoning for the invitation catalogue: the package rows
        // constrain each other (a duplicated size silently drops a package from
        // every host's basket), and a raw-JSON editor cannot catch that.
        children: <InvitationPricingCard />,
      },
    ],
    [t, search, q.isLoading, searchResults, categoryTabItems, renderRow],
  );

  const long = editing ? isLongText(editing) : false;

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <Card>
        <Title level={3} style={{ margin: 0 }}>
          {t("settings.title")}
        </Title>
        <Text type="secondary">{t("settings.subtitle")}</Text>
      </Card>

      <Tabs items={sectionTabItems} />

      <Modal
        title={editing ? editing.label_fa : t("settings.editTitle")}
        open={!!editing}
        onCancel={closeEdit}
        onOk={submitEdit}
        confirmLoading={updateMut.isPending}
        width={long ? 760 : 520}
        destroyOnClose
      >
        {editing && (
          <Form
            form={form}
            layout="vertical"
            onFinish={(v) => {
              let val: unknown = v.value;
              if (editing.value_type === "int") val = Number(v.value);
              else if (editing.value_type === "float") val = Number(v.value);
              else if (editing.value_type === "bool") val = Boolean(v.value);
              else if (editing.value_type === "json") {
                try {
                  val = JSON.parse(v.value);
                } catch {
                  message.error(t("settings.jsonInvalid"));
                  return;
                }
              }
              updateMut.mutate({ key: editing.key, value: val });
            }}
          >
            <code style={{ fontSize: 11, direction: "ltr", unicodeBidi: "embed", color: "#8c8c8c" }}>{editing.key}</code>
            {editing.description_fa && (
              <Text type="secondary" style={{ display: "block", marginTop: 8 }}>
                {editing.description_fa}
              </Text>
            )}
            <Form.Item
              name="value"
              label={t("settings.value")}
              style={{ marginTop: 16 }}
              valuePropName={editing.value_type === "bool" ? "checked" : "value"}
              // Rial in, Toman underneath — the operator should not be doing the
              // ÷10 in their head while editing a fee.
              extra={isMoneySetting(editing.key) ? <MoneySettingHint form={form} /> : undefined}
            >
              {renderInput(editing)}
            </Form.Item>
          </Form>
        )}
      </Modal>
    </div>
  );
}
