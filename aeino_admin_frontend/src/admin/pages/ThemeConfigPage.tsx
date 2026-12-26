import { useCallback, useState } from "react";
import {
  App,
  Button,
  Card,
  Col,
  Divider,
  Form,
  Row,
  Select,
  Slider,
  Space,
  Tabs,
  Typography,
} from "antd";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import { api, endpoints, extractBackendError, mapBackendError } from "@api";

import { ColorField } from "@admin/components/theme/ColorField";
import { CeremonyPaletteEditor } from "@admin/components/theme/CeremonyPaletteEditor";
import {
  PALETTE_DEFAULTS,
  PALETTE_MODES,
  type CeremonyPalette,
  type CeremonyPalettes,
  type PaletteMode,
} from "@admin/components/theme/paletteTokens";

const { Title, Text } = Typography;

// ── Types ──────────────────────────────────────────────────────────────────

interface ThemeValues {
  color_primary: string;
  color_primary_fg: string;
  color_accent: string;
  color_bg: string;
  color_surface: string;
  color_border: string;
  color_text: string;
  font_body: string;
  radius: string;
}

const DEFAULTS: ThemeValues = {
  color_primary: "#C49A3C",
  color_primary_fg: "#FFFFFF",
  color_accent: "#8B5E3C",
  color_bg: "#FDFBF7",
  color_surface: "#FFFFFF",
  color_border: "#E5E0D8",
  color_text: "#2C2520",
  font_body: "Vazir",
  radius: "8px",
};

/**
 * Mirrors `_FONT_ALLOWLIST` in `aeino_backend/operations/admin/theme/validators.py`.
 *
 * Offering a font the backend rejects turns a save into a 422 the operator
 * cannot act on, so the two lists must move together.
 *
 * One entry by design (locked 1405/05/17): Vazir is the only face either bundle
 * self-hosts, so the other options never really applied a font — they handed the
 * page to whatever the visitor's device had under that name. See the backend
 * comment for the full reasoning. Adding an entry means vendoring its woff2 into
 * both frontends first.
 */
const FONT_OPTIONS = ["Vazir"];

/**
 * Re-request the served stylesheet after any save.
 *
 * `/api/theme.css` is cached for 60 s server-side and by the browser, so
 * without the cache-busting query an operator sees no change and saves again.
 */
function reloadThemeCss() {
  const existing = document.querySelector<HTMLLinkElement>('link[href*="api/theme.css"]');
  if (existing) {
    existing.href = `/api/theme.css?t=${Date.now()}`;
  }
}

// ── Preview card (global brand) ─────────────────────────────────────────────

function PreviewCard({ values }: { values: ThemeValues }) {
  const { t } = useTranslation();
  const radius = parseInt(values.radius) || 8;
  return (
    <div
      style={{
        background: values.color_bg,
        padding: 24,
        borderRadius: radius,
        border: `1px solid ${values.color_border}`,
        // Selected face first, then the canonical chain — the same order the
        // backend writes into /api/theme.css, so this preview cannot show a
        // different fallback than the live site.
        fontFamily: `${values.font_body}, Vazirmatn, IRANSans, Tahoma, sans-serif`,
        direction: "rtl",
      }}
    >
      <div
        style={{
          background: values.color_surface,
          border: `1px solid ${values.color_border}`,
          borderRadius: radius,
          padding: 16,
          marginBottom: 16,
        }}
      >
        <div style={{ color: values.color_text, fontWeight: 700, marginBottom: 8 }}>
          {t("theme.previewCardTitle")}
        </div>
        <div style={{ color: values.color_text, opacity: 0.7, fontSize: 13 }}>
          {t("theme.previewCardBody")}
        </div>
      </div>
      <div style={{ display: "flex", gap: 8 }}>
        <button
          style={{
            background: values.color_primary,
            color: values.color_primary_fg,
            border: "none",
            borderRadius: radius,
            padding: "8px 20px",
            cursor: "pointer",
            fontFamily: "inherit",
            fontWeight: 600,
          }}
        >
          {t("theme.previewPrimaryBtn")}
        </button>
        <button
          style={{
            background: "transparent",
            color: values.color_accent,
            border: `1px solid ${values.color_accent}`,
            borderRadius: radius,
            padding: "8px 20px",
            cursor: "pointer",
            fontFamily: "inherit",
          }}
        >
          {t("theme.previewAccentBtn")}
        </button>
      </div>
    </div>
  );
}

// ── Global brand tab ────────────────────────────────────────────────────────

function GlobalBrandTab() {
  const { t } = useTranslation();
  // Context-aware antd APIs — see the note in main.tsx on React 19 + static antd calls.
  const { message, modal } = App.useApp();
  const qc = useQueryClient();

  const q = useQuery({
    queryKey: ["theme", "preview"],
    queryFn: () => api.get<ThemeValues>(endpoints.theme.preview),
  });

  const currentValues: ThemeValues = q.data ?? DEFAULTS;
  const [local, setLocal] = useState<ThemeValues | null>(null);
  const values = local ?? currentValues;

  const setField = <K extends keyof ThemeValues>(key: K, val: ThemeValues[K]) => {
    setLocal((prev) => ({ ...(prev ?? currentValues), [key]: val }));
  };

  const saveMut = useMutation({
    mutationFn: (patch: Partial<ThemeValues>) => api.patch(endpoints.theme.patch, patch),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["theme"] });
      setLocal(null);
      message.success(t("theme.saveSuccess"));
      reloadThemeCss();
    },
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const resetMut = useMutation({
    mutationFn: () => api.patch(endpoints.theme.patch, DEFAULTS),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["theme"] });
      setLocal(null);
      message.success(t("theme.resetSuccess"));
      reloadThemeCss();
    },
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const handleSave = useCallback(() => {
    if (!local) return;
    saveMut.mutate(local);
  }, [local, saveMut]);

  const handleReset = useCallback(() => {
    modal.confirm({
      title: t("theme.resetConfirmTitle"),
      content: t("theme.resetConfirmDesc"),
      okText: t("theme.resetConfirmOk"),
      cancelText: t("common.cancel"),
      okType: "danger",
      onOk: () => resetMut.mutate(),
    });
  }, [modal, resetMut, t]);

  const handleDiscard = useCallback(() => setLocal(null), []);

  const radiusNum = parseInt(values.radius) || 8;

  return (
    <Row gutter={24}>
      {/* ── Controls ── */}
      <Col xs={24} lg={14}>
        <Card title={t("theme.colorsSection")}>
          <Form layout="vertical">
            <ColorField
              label={t("theme.color_primary")}
              value={values.color_primary}
              onChange={(v) => setField("color_primary", v)}
            />
            <ColorField
              label={t("theme.color_primary_fg")}
              value={values.color_primary_fg}
              onChange={(v) => setField("color_primary_fg", v)}
            />
            <ColorField
              label={t("theme.color_accent")}
              value={values.color_accent}
              onChange={(v) => setField("color_accent", v)}
            />
            <ColorField
              label={t("theme.color_bg")}
              value={values.color_bg}
              onChange={(v) => setField("color_bg", v)}
            />
            <ColorField
              label={t("theme.color_surface")}
              value={values.color_surface}
              onChange={(v) => setField("color_surface", v)}
            />
            <ColorField
              label={t("theme.color_border")}
              value={values.color_border}
              onChange={(v) => setField("color_border", v)}
            />
            <ColorField
              label={t("theme.color_text")}
              value={values.color_text}
              onChange={(v) => setField("color_text", v)}
            />

            <Divider />

            <Form.Item label={t("theme.font_body")} style={{ marginBottom: 12 }}>
              <Select
                value={values.font_body}
                onChange={(v) => setField("font_body", v)}
                options={FONT_OPTIONS.map((f) => ({ value: f, label: f }))}
                style={{ width: 200 }}
              />
            </Form.Item>

            <Form.Item
              label={`${t("theme.radius")} — ${values.radius}`}
              style={{ marginBottom: 12 }}
            >
              <Slider
                min={0}
                max={24}
                value={radiusNum}
                onChange={(v) => setField("radius", `${v}px`)}
                style={{ maxWidth: 300 }}
              />
            </Form.Item>
          </Form>

          <Divider />

          <Space>
            <Button
              type="primary"
              onClick={handleSave}
              loading={saveMut.isPending}
              disabled={!local}
            >
              {t("theme.saveBtn")}
            </Button>
            <Button onClick={handleDiscard} disabled={!local}>
              {t("theme.discardBtn")}
            </Button>
            <Button danger onClick={handleReset} loading={resetMut.isPending}>
              {t("theme.resetBtn")}
            </Button>
          </Space>
        </Card>
      </Col>

      {/* ── Preview ── */}
      <Col xs={24} lg={10}>
        <Card title={t("theme.previewSection")} style={{ position: "sticky", top: 80 }}>
          <PreviewCard values={values} />
        </Card>
      </Col>
    </Row>
  );
}

// ── Ceremony palette tab ────────────────────────────────────────────────────

function CeremonyPaletteTab({ mode }: { mode: PaletteMode }) {
  const { t } = useTranslation();
  const { message, modal } = App.useApp();
  const qc = useQueryClient();

  const q = useQuery({
    queryKey: ["theme", "palettes"],
    queryFn: () => api.get<CeremonyPalettes>(endpoints.theme.palettes),
  });

  const serverValues = q.data?.[mode] ?? PALETTE_DEFAULTS[mode];

  /**
   * A contrast rejection is the one error worth spelling out: the generic
   * mapper would say "invalid value" and leave the operator staring at 17
   * colour pickers. The backend sends back which pair failed and by how much.
   */
  const onError = useCallback(
    (err: unknown) => {
      const payload = extractBackendError(err);
      if (payload?.code === "theme.contrast_too_low" && payload.details) {
        const { foreground, background, ratio } = payload.details as Record<string, unknown>;
        message.error(
          t("theme.palette.contrastRejected", {
            foreground: t(`theme.palette.tokens.${String(foreground)}`),
            background: t(`theme.palette.tokens.${String(background)}`),
            ratio: String(ratio),
          }),
        );
        return;
      }
      message.error(mapBackendError(err, t));
    },
    [message, t],
  );

  const saveMut = useMutation({
    mutationFn: (values: CeremonyPalette) =>
      api.patch(endpoints.theme.patchPalette, { mode, ...values }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["theme", "palettes"] });
      message.success(t("theme.saveSuccess"));
      reloadThemeCss();
    },
    onError,
  });

  const resetMut = useMutation({
    mutationFn: () => api.patch(endpoints.theme.patchPalette, { mode, ...PALETTE_DEFAULTS[mode] }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["theme", "palettes"] });
      message.success(t("theme.resetSuccess"));
      reloadThemeCss();
    },
    onError,
  });

  const handleReset = useCallback(() => {
    modal.confirm({
      title: t("theme.palette.resetConfirmTitle"),
      content: t("theme.palette.resetConfirmDesc", { mode: t(`theme.palette.modes.${mode}`) }),
      okText: t("theme.resetConfirmOk"),
      cancelText: t("common.cancel"),
      okType: "danger",
      onOk: () => resetMut.mutate(),
    });
  }, [modal, mode, resetMut, t]);

  return (
    <CeremonyPaletteEditor
      mode={mode}
      serverValues={serverValues}
      onSave={(values) => saveMut.mutate(values)}
      onReset={handleReset}
      saving={saveMut.isPending}
      resetting={resetMut.isPending}
    />
  );
}

// ── Main page ───────────────────────────────────────────────────────────────

export default function ThemeConfigPage() {
  const { t } = useTranslation();

  return (
    <div style={{ padding: 24 }}>
      <Title level={3} style={{ marginBottom: 4 }}>
        {t("theme.pageTitle")}
      </Title>
      <Text type="secondary">{t("theme.pageDesc")}</Text>

      <Tabs
        defaultActiveKey="brand"
        style={{ marginTop: 16 }}
        items={[
          { key: "brand", label: t("theme.tabs.brand"), children: <GlobalBrandTab /> },
          ...PALETTE_MODES.map((mode) => ({
            key: mode,
            label: t(`theme.palette.modes.${mode}`),
            children: <CeremonyPaletteTab mode={mode} />,
          })),
        ]}
      />
    </div>
  );
}
