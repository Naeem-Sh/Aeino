import { useEffect } from "react";
import {
  Alert,
  Button,
  Checkbox,
  Divider,
  Form,
  Input,
  Modal,
  Space,
  Spin,
  Tag,
  Typography,
  message,
} from "antd";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import { api, endpoints, mapBackendError } from "@api";
import { formatJalaliDateTime } from "@shared/utils/format";
import type {
  CeremonySuspendPayload,
  CeremonySuspensionState,
  SuspensionApplied,
} from "@shared/types/models";

const { Text, Paragraph } = Typography;

interface FormValues extends CeremonySuspendPayload {
  confirm: string;
}

interface Props {
  ceremonyId: number | null;
  ceremonyName?: string;
  /** Typed back by the operator to arm the button — the ceremony's own code. */
  confirmToken?: string | null;
  onClose: () => void;
}

/**
 * The «تعلیق» dialog: three checkboxes, all ticked by default.
 *
 * Each box blocks a different re-entry route, which is why the default is all
 * three rather than the narrowest one. Blocking only the phone leaves a new SIM;
 * blocking only the host's national ID leaves the fabricated principal
 * characters free to reappear under someone else's account. Narrowing the
 * selection is a deliberate act the operator has to perform.
 *
 * Guarded by the typed-identifier pattern (CLAUDE.md § Admin Surface Security):
 * a suspension locks a real person out of the product, so a two-click confirm
 * is not enough.
 */
export function CeremonySuspendModal({
  ceremonyId,
  ceremonyName,
  confirmToken,
  onClose,
}: Props) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [msg, contextHolder] = message.useMessage();
  const [form] = Form.useForm<FormValues>();

  const stateQ = useQuery({
    queryKey: ["host-ceremonies", "suspension", ceremonyId],
    queryFn: () =>
      api.get<CeremonySuspensionState>(endpoints.hostCeremonies.suspension, {
        ceremony_id: ceremonyId,
      }),
    enabled: ceremonyId !== null,
    staleTime: 0,
  });

  useEffect(() => {
    if (ceremonyId !== null) {
      form.setFieldsValue({
        suspend_host_national_id: true,
        suspend_beneficiary_national_ids: true,
        suspend_host_phone: true,
        reason: "",
        confirm: "",
      });
    }
  }, [ceremonyId, form]);

  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ["host-ceremonies", "suspension", ceremonyId] });
    qc.invalidateQueries({ queryKey: ["host-ceremonies", "list"] });
    qc.invalidateQueries({ queryKey: ["host-ceremonies", "reports", ceremonyId] });
  };

  const suspendMut = useMutation({
    mutationFn: (values: FormValues) =>
      api.post<SuspensionApplied, CeremonySuspendPayload>(
        endpoints.hostCeremonies.suspend,
        {
          suspend_host_national_id: values.suspend_host_national_id,
          suspend_beneficiary_national_ids: values.suspend_beneficiary_national_ids,
          suspend_host_phone: values.suspend_host_phone,
          reason: values.reason,
        },
        { ceremony_id: ceremonyId },
      ),
    onSuccess: (res) => {
      if (res.created.length === 0) {
        // Every tick was a no-op. Saying "suspended" here would be a lie the
        // operator only discovers when the host logs in anyway.
        msg.warning(t("ceremonySuspend.nothingApplied"));
      } else {
        msg.success(
          t("ceremonySuspend.applied", {
            createdCount: res.created.length,
            reportsCount: res.reports_resolved,
          }),
        );
      }
      form.resetFields();
      invalidate();
      onClose();
    },
    onError: (err) => msg.error(mapBackendError(err, t)),
  });

  const liftMut = useMutation({
    mutationFn: (id: number) =>
      api.post(endpoints.hostCeremonies.liftSuspension, { reason: null }, { id }),
    onSuccess: () => {
      msg.success(t("ceremonySuspend.liftSuccess"));
      invalidate();
    },
    onError: (err) => msg.error(mapBackendError(err, t)),
  });

  const active = (stateQ.data?.items ?? []).filter((i) => i.lifted_at === null);
  const history = (stateQ.data?.items ?? []).filter((i) => i.lifted_at !== null);

  return (
    <Modal
      title={
        ceremonyName
          ? `${t("ceremonySuspend.title")} — ${ceremonyName}`
          : t("ceremonySuspend.title")
      }
      open={ceremonyId !== null}
      onCancel={onClose}
      footer={null}
      width={640}
      destroyOnClose
    >
      {contextHolder}

      {stateQ.isLoading ? (
        <div style={{ textAlign: "center", padding: 32 }}>
          <Spin />
        </div>
      ) : (
        <Space direction="vertical" size="middle" style={{ width: "100%" }}>
          <Alert type="warning" showIcon message={t("ceremonySuspend.warning")} />

          {active.length > 0 && (
            <Space direction="vertical" size={4} style={{ width: "100%" }}>
              <Text strong>{t("ceremonySuspend.activeTitle")}</Text>
              {active.map((s) => (
                <Space key={s.id} wrap>
                  <Tag color="red">
                    {t(`ceremonySuspend.origins.${s.origin}`, { defaultValue: s.origin })}
                  </Tag>
                  <Text style={{ direction: "ltr", unicodeBidi: "embed" }}>
                    {s.subject_value}
                  </Text>
                  <Text type="secondary">{formatJalaliDateTime(s.created_at)}</Text>
                  <Button
                    size="small"
                    loading={liftMut.isPending}
                    onClick={() => liftMut.mutate(s.id)}
                  >
                    {t("ceremonySuspend.lift")}
                  </Button>
                </Space>
              ))}
            </Space>
          )}

          <Form<FormValues>
            form={form}
            layout="vertical"
            onFinish={(values) => suspendMut.mutate(values)}
          >
            <Form.Item
              name="suspend_host_national_id"
              valuePropName="checked"
              style={{ marginBottom: 4 }}
            >
              <Checkbox disabled={stateQ.data?.host_national_id_suspended}>
                {t("ceremonySuspend.optionHostNationalId")}
                {stateQ.data?.host_national_id_suspended && (
                  <Text type="secondary"> — {t("ceremonySuspend.alreadySuspended")}</Text>
                )}
              </Checkbox>
            </Form.Item>

            <Form.Item
              name="suspend_beneficiary_national_ids"
              valuePropName="checked"
              style={{ marginBottom: 4 }}
            >
              <Checkbox disabled={stateQ.data?.beneficiary_national_ids_suspended}>
                {t("ceremonySuspend.optionBeneficiaryNationalIds")}
                {stateQ.data?.beneficiary_national_ids_suspended && (
                  <Text type="secondary"> — {t("ceremonySuspend.alreadySuspended")}</Text>
                )}
              </Checkbox>
            </Form.Item>

            <Form.Item name="suspend_host_phone" valuePropName="checked">
              <Checkbox disabled={stateQ.data?.host_phone_suspended}>
                {t("ceremonySuspend.optionHostPhone")}
                {stateQ.data?.host_phone_suspended && (
                  <Text type="secondary"> — {t("ceremonySuspend.alreadySuspended")}</Text>
                )}
              </Checkbox>
            </Form.Item>

            <Form.Item
              name="reason"
              label={t("ceremonySuspend.reasonLabel")}
              rules={[{ required: true, min: 3, message: t("ceremonySuspend.reasonRequired") }]}
            >
              <Input.TextArea
                rows={3}
                maxLength={2000}
                placeholder={t("ceremonySuspend.reasonPlaceholder")}
              />
            </Form.Item>

            {confirmToken && (
              <Form.Item
                name="confirm"
                label={t("ceremonySuspend.confirmLabel", { token: confirmToken })}
                rules={[
                  {
                    validator: (_, value: string) =>
                      value?.trim().toUpperCase() === confirmToken.toUpperCase()
                        ? Promise.resolve()
                        : Promise.reject(new Error(t("ceremonySuspend.confirmMismatch"))),
                  },
                ]}
              >
                <Input dir="ltr" autoComplete="off" />
              </Form.Item>
            )}

            <Space>
              <Button danger type="primary" htmlType="submit" loading={suspendMut.isPending}>
                {t("ceremonySuspend.submit")}
              </Button>
              <Button onClick={onClose}>{t("common.cancel")}</Button>
            </Space>
          </Form>

          {history.length > 0 && (
            <>
              <Divider style={{ margin: "8px 0" }} />
              <Text strong>{t("ceremonySuspend.historyTitle")}</Text>
              {history.map((s) => (
                <Paragraph key={s.id} type="secondary" style={{ marginBottom: 4 }}>
                  <Tag>
                    {t(`ceremonySuspend.origins.${s.origin}`, { defaultValue: s.origin })}
                  </Tag>
                  <span style={{ direction: "ltr", unicodeBidi: "embed" }}>{s.subject_value}</span>
                  {" — "}
                  {t("ceremonySuspend.liftedAt", {
                    date: formatJalaliDateTime(s.lifted_at),
                  })}
                </Paragraph>
              ))}
            </>
          )}
        </Space>
      )}
    </Modal>
  );
}

export default CeremonySuspendModal;
