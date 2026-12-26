import { NumberInput } from "@shared/components/NumberInput";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Col,
  Divider,
  Form,
  Input,
  List,
  Radio,
  Row,
  Space,
  Statistic,
  Tag,
  Tooltip,
  Typography,
  message,
} from "antd";
import { CheckCircleOutlined, PlayCircleOutlined, SaveOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import { api, endpoints, mapBackendError } from "@api";
import { formatJalaliDateTime, formatRial, formatTomanInWords } from "@shared/utils/format";
import type {
  CommissionMode,
  FormulaPreviewOut,
  FormulaTemplate,
  FormulaVersion,
  Pricing,
  PricingPreview,
} from "@shared/types/models";

const { Title, Text, Paragraph } = Typography;

/** The one template the commission path evaluates — mirrors COMMISSION_FORMULA_CODE. */
const COMMISSION_FORMULA_CODE = "commission.gift";

/** Sample amount for the live preview, in rials (= 500,000 toman). */
const PREVIEW_AMOUNT_RIAL = 5_000_000;

interface FormValues {
  commission_mode: CommissionMode;
  commission_fixed_rial: number;
  commission_percent: number;
  commission_min_rial: number;
  commission_max_rial: number;
  gift_min_amount_rial: number;
  gift_max_amount_rial: number;
  refund_auto_approval_threshold_rial: number;
}

/**
 * The single editor for every number a gift costs.
 *
 * These values used to be spread across the generic settings table, the
 * Formulas page and a hardcoded constant in the guest UI, which is how the
 * displayed fee and the charged fee drifted apart. The keys are `is_hidden`
 * server-side so this card is the only way to change them.
 */
export default function PricingCard() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [form] = Form.useForm<FormValues>();
  const [mode, setMode] = useState<CommissionMode>("simple");
  const [expression, setExpression] = useState("");
  const [notes, setNotes] = useState("");

  const pricingQ = useQuery({
    queryKey: ["pricing"],
    queryFn: () => api.get<Pricing>(endpoints.pricing.base),
  });

  // Formula plumbing is only fetched when the advanced mode is in play — most
  // operators never open it.
  const templatesQ = useQuery({
    queryKey: ["formulas", "templates"],
    queryFn: () => api.get<FormulaTemplate[]>(endpoints.formulas.templates),
    enabled: mode === "formula",
  });
  const template = (templatesQ.data ?? []).find((x) => x.code === COMMISSION_FORMULA_CODE) ?? null;

  const versionsQ = useQuery({
    queryKey: ["formulas", "versions", template?.id],
    queryFn: () =>
      api.get<FormulaVersion[]>(endpoints.formulas.versions, { template_id: template?.id ?? 0 }),
    enabled: !!template,
  });

  useEffect(() => {
    const p = pricingQ.data;
    if (!p) return;
    form.setFieldsValue({
      commission_mode: p.commission_mode,
      commission_fixed_rial: p.commission_fixed_rial,
      commission_percent: p.commission_percent,
      commission_min_rial: p.commission_min_rial,
      commission_max_rial: p.commission_max_rial,
      gift_min_amount_rial: p.gift_min_amount_rial,
      gift_max_amount_rial: p.gift_max_amount_rial,
      refund_auto_approval_threshold_rial: p.refund_auto_approval_threshold_rial,
    });
    setMode(p.commission_mode);
    setExpression(p.formula_expression ?? "");
  }, [pricingQ.data, form]);

  const previewQ = useQuery({
    queryKey: ["pricing", "preview", pricingQ.dataUpdatedAt],
    queryFn: () =>
      api.post<PricingPreview>(endpoints.pricing.preview, { amount_rial: PREVIEW_AMOUNT_RIAL }),
    enabled: !!pricingQ.data,
  });

  const saveMut = useMutation({
    mutationFn: (values: FormValues) => api.put<Pricing>(endpoints.pricing.base, values),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["pricing"] });
      // The generic settings table renders the same underlying rows.
      qc.invalidateQueries({ queryKey: ["settings"] });
      message.success(t("pricing.saveSuccess"));
    },
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const formulaPreviewMut = useMutation({
    mutationFn: () =>
      api.post<FormulaPreviewOut>(endpoints.formulas.preview, {
        expression,
        template_code: COMMISSION_FORMULA_CODE,
        variables: { amount: PREVIEW_AMOUNT_RIAL },
      }),
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const publishMut = useMutation({
    mutationFn: () =>
      api.post<FormulaVersion>(
        endpoints.formulas.versions,
        { expression, notes, activate_immediately: true },
        { template_id: template?.id ?? 0 },
      ),
    onSuccess: () => {
      setNotes("");
      qc.invalidateQueries({ queryKey: ["formulas"] });
      qc.invalidateQueries({ queryKey: ["pricing"] });
      message.success(t("pricing.formulaPublished"));
    },
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const activateMut = useMutation({
    mutationFn: (versionId: number) =>
      api.post(endpoints.formulas.activate, undefined, {
        template_id: template?.id ?? 0,
        version_id: versionId,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["formulas"] });
      qc.invalidateQueries({ queryKey: ["pricing"] });
      message.success(t("pricing.formulaActivated"));
    },
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const submit = useCallback(() => form.submit(), [form]);

  const previewNote = useMemo(() => {
    const p = previewQ.data;
    if (!p) return null;
    if (p.source === "formula_fallback") return t("pricing.previewFallbackNote");
    if (p.source === "formula") return t("pricing.previewFormulaNote");
    return null;
  }, [previewQ.data, t]);

  const rialSuffix = t("common.unit_rial");

  return (
    <Card loading={pricingQ.isLoading}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 16 }}>
        <div>
          <Title level={4} style={{ margin: 0 }}>
            {t("pricing.title")}
          </Title>
          <Text type="secondary">{t("pricing.subtitle")}</Text>
        </div>
        <Button
          type="primary"
          icon={<SaveOutlined />}
          loading={saveMut.isPending}
          onClick={submit}
        >
          {t("common.save")}
        </Button>
      </div>

      <Divider style={{ margin: "16px 0" }} />

      <Form<FormValues>
        form={form}
        layout="vertical"
        onFinish={(v) => saveMut.mutate(v)}
        onValuesChange={(changed) => {
          if (changed.commission_mode) setMode(changed.commission_mode as CommissionMode);
        }}
      >
        <Form.Item name="commission_mode" label={t("pricing.mode")}>
          <Radio.Group optionType="button" buttonStyle="solid">
            <Radio.Button value="simple">{t("pricing.modeSimple")}</Radio.Button>
            <Radio.Button value="formula">{t("pricing.modeFormula")}</Radio.Button>
          </Radio.Group>
        </Form.Item>

        <Row gutter={16}>
          <Col xs={24} md={6}>
            <Form.Item
              name="commission_fixed_rial"
              label={t("pricing.fixed")}
              tooltip={t("pricing.fixedHint")}
            >
              <NumberInput style={{ width: "100%" }} min={0} step={1000} addonAfter={rialSuffix} />
            </Form.Item>
          </Col>
          <Col xs={24} md={6}>
            <Form.Item
              name="commission_percent"
              label={t("pricing.percent")}
              tooltip={t("pricing.percentHint")}
            >
              <NumberInput style={{ width: "100%" }} min={0} max={20} step={0.1} addonAfter="٪" />
            </Form.Item>
          </Col>
          <Col xs={24} md={6}>
            <Form.Item name="commission_min_rial" label={t("pricing.min")}>
              <NumberInput style={{ width: "100%" }} min={0} step={1000} addonAfter={rialSuffix} />
            </Form.Item>
          </Col>
          <Col xs={24} md={6}>
            <Form.Item
              name="commission_max_rial"
              label={t("pricing.max")}
              tooltip={t("pricing.maxHint")}
            >
              <NumberInput style={{ width: "100%" }} min={0} step={1000} addonAfter={rialSuffix} />
            </Form.Item>
          </Col>
        </Row>

        {mode === "simple" && (
          <Alert
            type="info"
            showIcon
            style={{ marginBottom: 16 }}
            message={t("pricing.simpleExplainer")}
          />
        )}

        <Card size="small" style={{ marginBottom: 16 }}>
          <Row gutter={16} align="middle">
            <Col xs={24} md={8}>
              <Statistic
                title={t("pricing.previewAmount")}
                value={formatRial(PREVIEW_AMOUNT_RIAL)} valueRender={(node) => <span title={formatTomanInWords(PREVIEW_AMOUNT_RIAL) || undefined}>{node}</span>}
                valueStyle={{ fontSize: 18 }}
              />
            </Col>
            <Col xs={24} md={8}>
              <Statistic
                title={t("pricing.previewCommission")}
                value={previewQ.data ? formatRial(previewQ.data.commission_rial) : "—"}
                valueStyle={{ fontSize: 18 }}
              />
            </Col>
            <Col xs={24} md={8}>
              <Statistic
                title={t("pricing.previewTotal")}
                value={previewQ.data ? formatRial(previewQ.data.total_rial) : "—"}
                valueStyle={{ fontSize: 18 }}
              />
            </Col>
          </Row>
          <Text type="secondary" style={{ fontSize: 12 }}>
            {t("pricing.previewSavedNote")}
          </Text>
          {previewNote && (
            <Alert
              type={previewQ.data?.source === "formula_fallback" ? "warning" : "info"}
              showIcon
              style={{ marginTop: 8 }}
              message={previewNote}
            />
          )}
        </Card>

        <Divider orientation="left" plain>
          {t("pricing.giftBoundsSection")}
        </Divider>
        <Row gutter={16}>
          <Col xs={24} md={8}>
            <Form.Item
              name="gift_min_amount_rial"
              label={t("pricing.giftMin")}
              tooltip={t("pricing.giftMinHint")}
            >
              <NumberInput style={{ width: "100%" }} min={1} step={10000} addonAfter={rialSuffix} />
            </Form.Item>
          </Col>
          <Col xs={24} md={8}>
            <Form.Item
              name="gift_max_amount_rial"
              label={t("pricing.giftMax")}
              tooltip={t("pricing.giftMaxHint")}
            >
              <NumberInput style={{ width: "100%" }} min={1} step={10000} addonAfter={rialSuffix} />
            </Form.Item>
          </Col>
          <Col xs={24} md={8}>
            <Form.Item
              name="refund_auto_approval_threshold_rial"
              label={t("pricing.refundThreshold")}
              tooltip={t("pricing.refundThresholdHint")}
            >
              <NumberInput style={{ width: "100%" }} min={0} step={100000} addonAfter={rialSuffix} />
            </Form.Item>
          </Col>
        </Row>
      </Form>

      {mode === "formula" && (
        <>
          <Divider orientation="left" plain>
            {t("pricing.formulaSection")}
          </Divider>

          {pricingQ.data && !pricingQ.data.formula_active && (
            <Alert
              type="warning"
              showIcon
              style={{ marginBottom: 12 }}
              message={t("pricing.formulaInactiveWarning")}
            />
          )}

          <Paragraph type="secondary" style={{ fontSize: 12 }}>
            {t("pricing.formulaVariables")}: <code>amount</code>, <code>ceremony_type</code>,{" "}
            <code>host_tier</code>, <code>gift_count_today</code>, <code>is_proxy_gift</code>
          </Paragraph>

          {/*
            monospace, deliberately — one of the two sanctioned exceptions to the
            Vazir-only rule (§ Font Policy), and this one is a security control,
            not a preference.

            What is typed here is an expression the backend evaluates to price a
            gift, so a reviewer reading it has to be able to trust what they see.
            A proportional face hides exactly the substitutions that matter in an
            expression: `1` against `l`, `0` against `O`, a run of spaces against
            one, a trailing character pushed past a wrap. Monospace gives every
            glyph the same cell, so a tampered formula does not read as the
            formula it is impersonating.
          */}
          <Input.TextArea
            rows={3}
            value={expression}
            onChange={(e) => setExpression(e.target.value)}
            placeholder="max(5000, round(amount * 0.02))"
            style={{ fontFamily: "monospace", direction: "ltr", textAlign: "left" }}
          />

          <Space style={{ marginTop: 8 }} wrap>
            <Button
              icon={<PlayCircleOutlined />}
              onClick={() => formulaPreviewMut.mutate()}
              loading={formulaPreviewMut.isPending}
            >
              {t("pricing.testFormula")}
            </Button>
            <Input
              placeholder={t("pricing.formulaNotes")}
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              style={{ width: 260 }}
            />
            <Button
              type="primary"
              disabled={!expression.trim() || !template}
              loading={publishMut.isPending}
              onClick={() => publishMut.mutate()}
            >
              {t("pricing.publishFormula")}
            </Button>
          </Space>

          {formulaPreviewMut.data && (
            <Alert
              style={{ marginTop: 12 }}
              type={formulaPreviewMut.data.ok ? "success" : "error"}
              showIcon
              message={
                formulaPreviewMut.data.ok
                  ? t("pricing.formulaTestOk", {
                      amount: formatRial(PREVIEW_AMOUNT_RIAL),
                      result: String(formulaPreviewMut.data.result),
                    })
                  : (formulaPreviewMut.data.error_detail ?? formulaPreviewMut.data.error_code ?? "")
              }
            />
          )}

          <List
            style={{ marginTop: 16 }}
            size="small"
            header={<Text strong>{t("pricing.formulaVersions")}</Text>}
            dataSource={versionsQ.data ?? []}
            locale={{ emptyText: t("common.noData") }}
            renderItem={(v) => (
              <List.Item
                actions={[
                  v.is_current ? (
                    <Tag key="cur" color="green" icon={<CheckCircleOutlined />}>
                      {t("pricing.formulaCurrent")}
                    </Tag>
                  ) : (
                    <Button key="act" size="small" onClick={() => activateMut.mutate(v.id)}>
                      {t("pricing.formulaActivate")}
                    </Button>
                  ),
                ]}
              >
                <List.Item.Meta
                  title={
                    <Space>
                      <Text strong>v{v.version_number}</Text>
                      <Tooltip title={v.expression}>
                        <code style={{ direction: "ltr", unicodeBidi: "embed" }}>
                          {v.expression}
                        </code>
                      </Tooltip>
                    </Space>
                  }
                  description={
                    <Text type="secondary" style={{ fontSize: 12 }}>
                      {formatJalaliDateTime(v.created_at)}
                      {v.notes ? ` — ${v.notes}` : ""}
                    </Text>
                  }
                />
              </List.Item>
            )}
          />
        </>
      )}
    </Card>
  );
}
