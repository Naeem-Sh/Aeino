import { useCallback, useMemo, useState } from "react";
import { Alert, Button, Card, Col, Divider, Form, Row, Space, Table, Tag, Typography } from "antd";
import { useTranslation } from "react-i18next";

import { MIN_CONTRAST_AA, contrastRatio } from "@shared/utils/contrast";

import { ColorField } from "./ColorField";
import {
  CONTRAST_RULES,
  PALETTE_DEFAULTS,
  PALETTE_GROUPS,
  PALETTE_TOKENS,
  type CeremonyPalette,
  type PaletteMode,
  type PaletteToken,
} from "./paletteTokens";

const { Title } = Typography;

interface ContrastRow {
  key: string;
  foreground: PaletteToken;
  background: PaletteToken;
  ratio: number | null;
}

/**
 * Editor for one ceremony palette (festive or somber).
 *
 * The contrast table is the reason this screen is safe to hand to a
 * non-developer. Every pair the guest surface actually paints is measured live
 * as the operator drags a swatch, and Save stays disabled while any of them is
 * below WCAG AA — so the failure is visible next to the colour that caused it
 * instead of arriving as a 422 after everything else was already re-picked.
 * The server re-checks the same rules and is still the authority.
 */
export function CeremonyPaletteEditor({
  mode,
  serverValues,
  onSave,
  onReset,
  saving,
  resetting,
}: {
  mode: PaletteMode;
  serverValues: CeremonyPalette;
  onSave: (values: CeremonyPalette) => void;
  onReset: () => void;
  saving: boolean;
  resetting: boolean;
}) {
  const { t } = useTranslation();
  const [local, setLocal] = useState<CeremonyPalette | null>(null);
  const values = local ?? serverValues;

  const setToken = useCallback(
    (token: PaletteToken, value: string) => {
      setLocal((prev) => ({ ...(prev ?? serverValues), [token]: value }));
    },
    [serverValues],
  );

  const contrastRows: ContrastRow[] = useMemo(
    () =>
      CONTRAST_RULES.map(([foreground, background]) => ({
        key: `${foreground}-${background}`,
        foreground,
        background,
        ratio: contrastRatio(values[foreground], values[background]),
      })),
    [values],
  );

  const failing = contrastRows.filter((row) => row.ratio === null || row.ratio < MIN_CONTRAST_AA);
  // A token is flagged in the form when it takes part in a failing pair — the
  // operator should not have to read the table to find which swatch to move.
  const failingTokens = new Set<PaletteToken>(
    failing.flatMap((row) => [row.foreground, row.background]),
  );

  const isDirty = local !== null && PALETTE_TOKENS.some((tk) => local[tk] !== serverValues[tk]);
  const isDefault = PALETTE_TOKENS.every((tk) => values[tk] === PALETTE_DEFAULTS[mode][tk]);

  return (
    <Row gutter={24}>
      {/* ── Controls ── */}
      <Col xs={24} lg={13}>
        <Card title={t("theme.palette.colorsSection")}>
          <Form layout="vertical">
            {PALETTE_GROUPS.map((group, index) => (
              <div key={group.key}>
                {index > 0 && <Divider style={{ margin: "8px 0 16px" }} />}
                <Title level={5} style={{ marginTop: 0 }}>
                  {t(`theme.palette.groups.${group.key}`)}
                </Title>
                {group.tokens.map((token) => (
                  <ColorField
                    key={token}
                    label={t(`theme.palette.tokens.${token}`)}
                    hint={t(`theme.palette.hints.${token}`)}
                    value={values[token]}
                    invalid={failingTokens.has(token)}
                    onChange={(v) => setToken(token, v)}
                  />
                ))}
              </div>
            ))}
          </Form>

          <Divider />

          {failing.length > 0 && (
            <Alert
              type="error"
              showIcon
              style={{ marginBottom: 16 }}
              message={t("theme.palette.contrastBlockedTitle")}
              description={t("theme.palette.contrastBlockedDesc", {
                min: MIN_CONTRAST_AA,
              })}
            />
          )}

          <Space>
            <Button
              type="primary"
              onClick={() => local && onSave(local)}
              loading={saving}
              disabled={!isDirty || failing.length > 0}
            >
              {t("theme.saveBtn")}
            </Button>
            <Button onClick={() => setLocal(null)} disabled={!isDirty}>
              {t("theme.discardBtn")}
            </Button>
            <Button
              danger
              onClick={() => {
                setLocal(null);
                onReset();
              }}
              loading={resetting}
              disabled={isDefault && !isDirty}
            >
              {t("theme.resetBtn")}
            </Button>
          </Space>
        </Card>
      </Col>

      {/* ── Preview + contrast report ── */}
      <Col xs={24} lg={11}>
        <Space direction="vertical" size={16} style={{ width: "100%" }}>
          <Card title={t("theme.palette.previewSection")}>
            <CeremonyPagePreview values={values} />
          </Card>
          <Card title={t("theme.palette.contrastSection")}>
            <ContrastReport rows={contrastRows} />
          </Card>
        </Space>
      </Col>
    </Row>
  );
}

// ── Contrast report ─────────────────────────────────────────────────────────

function ContrastReport({ rows }: { rows: ContrastRow[] }) {
  const { t } = useTranslation();

  return (
    <Table<ContrastRow>
      dataSource={rows}
      size="small"
      pagination={false}
      columns={[
        {
          title: t("theme.palette.contrastPair"),
          key: "pair",
          render: (_, row) =>
            t("theme.palette.contrastPairLabel", {
              foreground: t(`theme.palette.tokens.${row.foreground}`),
              background: t(`theme.palette.tokens.${row.background}`),
            }),
        },
        {
          title: t("theme.palette.contrastRatio"),
          key: "ratio",
          width: 130,
          align: "center",
          render: (_, row) => {
            const passes = row.ratio !== null && row.ratio >= MIN_CONTRAST_AA;
            return (
              // Colour never carries the state on its own — the ratio and the
              // AA / «کم» word say it too.
              <Tag color={passes ? "green" : "red"}>
                {row.ratio === null ? "—" : `${row.ratio.toFixed(2)}:1`}{" "}
                {passes ? t("theme.palette.contrastPass") : t("theme.palette.contrastFail")}
              </Tag>
            );
          },
        },
      ]}
    />
  );
}

// ── Guest-page preview ──────────────────────────────────────────────────────

/**
 * A miniature of the surface these tokens actually paint: the ceremony header,
 * a gift card, a form field and the gift CTA. Deliberately not a swatch grid —
 * an operator judges a palette by whether the page reads, not by whether the
 * colours look nice side by side.
 */
function CeremonyPagePreview({ values }: { values: CeremonyPalette }) {
  const { t } = useTranslation();

  return (
    <div
      style={{
        background: values.bg_page,
        borderRadius: 12,
        overflow: "hidden",
        border: `1px solid ${values.border}`,
        direction: "rtl",
        fontFamily: "Vazir, Vazirmatn, IRANSans, Tahoma, sans-serif",
      }}
    >
      <div
        style={{
          background: `linear-gradient(to left, ${values.header_from}, ${values.header_to})`,
          color: values.header_fg,
          padding: "20px 16px",
        }}
      >
        <div style={{ fontWeight: 700, fontSize: 16 }}>{t("theme.palette.previewHeader")}</div>
        <div style={{ fontSize: 13, opacity: 0.9 }}>{t("theme.palette.previewHeaderSub")}</div>
      </div>

      <div style={{ padding: 16, display: "grid", gap: 12 }}>
        <div
          style={{
            background: values.bg_card,
            border: `1px solid ${values.border}`,
            borderRadius: 10,
            padding: 14,
          }}
        >
          <div style={{ color: values.text_primary, fontWeight: 700, marginBottom: 6 }}>
            {t("theme.palette.previewCardTitle")}
          </div>
          <div style={{ color: values.text_secondary, fontSize: 13, marginBottom: 12 }}>
            {t("theme.palette.previewCardBody")}
          </div>
          <div
            style={{
              background: values.bg_field,
              border: `1px solid ${values.ring}`,
              borderRadius: 8,
              padding: "10px 12px",
              color: values.text_primary,
              fontSize: 13,
              marginBottom: 12,
            }}
          >
            {t("theme.palette.previewField")}
          </div>
          <button
            type="button"
            style={{
              background: values.cta_bg,
              color: values.cta_text,
              border: "none",
              borderRadius: 8,
              padding: "10px 18px",
              width: "100%",
              cursor: "pointer",
              fontFamily: "inherit",
              fontWeight: 700,
            }}
          >
            {t("theme.palette.previewCta")}
          </button>
        </div>

        <div
          style={{
            background: values.tint,
            borderRadius: 10,
            padding: 12,
            color: values.text_primary,
            fontSize: 13,
          }}
        >
          {t("theme.palette.previewTint")}{" "}
          <span style={{ color: values.accent_strong, fontWeight: 700 }}>
            {t("theme.palette.previewAccentLink")}
          </span>
        </div>
      </div>
    </div>
  );
}

export default CeremonyPaletteEditor;
