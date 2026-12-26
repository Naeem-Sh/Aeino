import { NumberInput } from "@shared/components/NumberInput";
import { useCallback, useEffect } from "react";
import { Alert, Button, Card, Col, Divider, Form, Row, Typography, message } from "antd";
import { SaveOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import { api, endpoints, mapBackendError } from "@api";
import type { InvitationPricing } from "@shared/types/models";

const { Title, Text } = Typography;

/** Mirrors the server-side guard in the update schema. */
const MAX_ATTEMPTS_CEILING = 10;

interface FormValues {
  per_recipient_fee_rial: number;
  max_attempts: number;
}

/**
 * The single editor for what a host pays to send guest invitations.
 *
 * Reworked 1405/06/01: the price is a flat amount per recipient, so this card
 * is one money field plus the internal retry cap. Both drive
 * `operations/admin/invitation_pricing` and become the numbers the host's send
 * screen charges.
 */
export default function InvitationPricingCard() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [form] = Form.useForm<FormValues>();

  const pricingQ = useQuery({
    queryKey: ["invitationPricing"],
    queryFn: () => api.get<InvitationPricing>(endpoints.invitationPricing.base),
  });

  useEffect(() => {
    const p = pricingQ.data;
    if (!p) return;
    form.setFieldsValue({
      per_recipient_fee_rial: p.per_recipient_fee_rial,
      max_attempts: p.max_attempts,
    });
  }, [pricingQ.data, form]);

  const saveMut = useMutation({
    mutationFn: (values: FormValues) =>
      api.put<InvitationPricing>(endpoints.invitationPricing.base, values),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["invitationPricing"] });
      // The generic settings table renders the same underlying rows.
      qc.invalidateQueries({ queryKey: ["settings"] });
      message.success(t("invitationPricing.saveSuccess"));
    },
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const submit = useCallback(() => form.submit(), [form]);
  const rialSuffix = t("common.unit_rial");

  return (
    <Card loading={pricingQ.isLoading}>
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "flex-start",
          gap: 16,
        }}
      >
        <div>
          <Title level={4} style={{ margin: 0 }}>
            {t("invitationPricing.title")}
          </Title>
          <Text type="secondary">{t("invitationPricing.subtitle")}</Text>
        </div>
        <Button type="primary" icon={<SaveOutlined />} loading={saveMut.isPending} onClick={submit}>
          {t("common.save")}
        </Button>
      </div>

      <Divider style={{ margin: "16px 0" }} />

      <Form<FormValues> form={form} layout="vertical" onFinish={(v) => saveMut.mutate(v)}>
        <Row gutter={16}>
          <Col xs={24} md={12}>
            <Form.Item
              name="per_recipient_fee_rial"
              label={t("invitationPricing.perRecipientFee")}
              tooltip={t("invitationPricing.perRecipientFeeHint")}
              rules={[{ required: true }]}
            >
              <NumberInput style={{ width: "100%" }} min={0} step={10000} addonAfter={rialSuffix} />
            </Form.Item>
          </Col>
          <Col xs={24} md={12}>
            <Form.Item
              name="max_attempts"
              label={t("invitationPricing.maxAttempts")}
              tooltip={t("invitationPricing.maxAttemptsHint")}
              rules={[{ required: true }]}
            >
              <NumberInput style={{ width: "100%" }} min={1} max={MAX_ATTEMPTS_CEILING} />
            </Form.Item>
          </Col>
        </Row>
      </Form>

      {saveMut.isError && (
        <Alert
          type="error"
          showIcon
          style={{ marginTop: 12 }}
          message={mapBackendError(saveMut.error, t)}
        />
      )}
    </Card>
  );
}
