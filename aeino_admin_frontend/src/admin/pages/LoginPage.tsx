import { useCallback, useState } from "react";
import { Card, Form, Input, Button, Typography, Alert, Space, Steps, QRCode, theme as antdTheme } from "antd";
import { LockOutlined, MailOutlined, SafetyOutlined } from "@ant-design/icons";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router-dom";

import { api, endpoints, mapBackendError } from "@api";
import type { AdminLoginStep1Out, AdminLoginStep2Out, AdminTotpEnrollStartOut } from "@shared/types/models";
import { useAuth } from "@providers/AuthProvider";
import AeinoLogo from "@shared/components/AeinoLogo";
import { toLatinDigits } from "@shared/utils/format";

const { Title, Text, Paragraph } = Typography;

export function LoginPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { refresh } = useAuth();
  const { token } = antdTheme.useToken();

  const [step, setStep] = useState<0 | 1>(0);
  const [preAuthToken, setPreAuthToken] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [requiresEnroll, setRequiresEnroll] = useState(false);
  const [enrollLoading, setEnrollLoading] = useState(false);
  const [enrollData, setEnrollData] = useState<AdminTotpEnrollStartOut | null>(null);
  const [enrollFailed, setEnrollFailed] = useState(false);

  const onStep1 = useCallback(async (values: { email: string; password: string }) => {
    setSubmitting(true);
    setError(null);
    try {
      const out = await api.post<AdminLoginStep1Out>(endpoints.auth.loginStep1, values);
      setPreAuthToken(out.pre_auth_token);
      setRequiresEnroll(out.requires_totp_enroll);
      setStep(1);

      if (out.requires_totp_enroll) {
        setEnrollData(null);
        setEnrollFailed(false);
        setEnrollLoading(true);
        try {
          const started = await api.post<AdminTotpEnrollStartOut>(endpoints.auth.loginTotpEnrollStart, {
            pre_auth_token: out.pre_auth_token,
          });
          setEnrollData(started);
        } catch (enrollErr) {
          setEnrollFailed(true);
          setError(mapBackendError(enrollErr, t));
        } finally {
          setEnrollLoading(false);
        }
      }
    } catch (err) {
      setError(mapBackendError(err, t));
    } finally {
      setSubmitting(false);
    }
  }, [t]);

  const onStep2 = useCallback(async (values: { code: string }) => {
    if (!preAuthToken) return;
    setSubmitting(true);
    setError(null);
    try {
      await api.post<AdminLoginStep2Out>(endpoints.auth.loginStep2, {
        pre_auth_token: preAuthToken,
        code: toLatinDigits(values.code).replace(/\D/g, ""),
      });
      await refresh();
      navigate("/", { replace: true });
    } catch (err) {
      setError(mapBackendError(err, t));
    } finally {
      setSubmitting(false);
    }
  }, [preAuthToken, refresh, navigate, t]);

  const onEnrollFinish = useCallback(async (values: { code: string }) => {
    if (!preAuthToken) return;
    setSubmitting(true);
    setError(null);
    try {
      await api.post<AdminLoginStep2Out>(endpoints.auth.loginTotpEnrollFinish, {
        pre_auth_token: preAuthToken,
        code: toLatinDigits(values.code).replace(/\D/g, ""),
      });
      await refresh();
      navigate("/", { replace: true });
    } catch (err) {
      setError(mapBackendError(err, t));
    } finally {
      setSubmitting(false);
    }
  }, [preAuthToken, refresh, navigate, t]);

  const handleClearError = useCallback(() => setError(null), []);
  const handleBackToStep0 = useCallback(() => {
    setStep(0);
    setEnrollData(null);
    setEnrollFailed(false);
    setError(null);
  }, []);

  return (
    <div
      style={{
        minHeight: "100vh",
        display: "grid",
        placeItems: "center",
        background: token.colorBgLayout,
        padding: 16,
      }}
    >
      <Card style={{ width: 420, maxWidth: "100%", borderColor: token.colorBorderSecondary }}>
        <Space direction="vertical" size="large" style={{ width: "100%" }}>
          <div style={{ textAlign: "center" }}>
            <Title
              level={3}
              style={{
                marginBottom: 4,
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                gap: 10,
              }}
            >
              <AeinoLogo size={32} />
              {t("auth.loginTitle")}
            </Title>
            <Text type="secondary">{t("auth.loginSubtitle")}</Text>
          </div>

          <Steps
            size="small"
            current={step}
            items={[
              { title: t("auth.password"), icon: <LockOutlined /> },
              { title: t("auth.totpCode"), icon: <SafetyOutlined /> },
            ]}
          />

          {error && <Alert type="error" message={error} showIcon closable onClose={handleClearError} />}

          {step === 0 && (
            <Form layout="vertical" onFinish={onStep1} requiredMark={false}>
              <Form.Item
                name="email"
                label={t("auth.email")}
                rules={[
                  { required: true, message: t("auth.email") },
                  { type: "email" },
                ]}
              >
                <Input prefix={<MailOutlined />} size="large" autoComplete="username" dir="ltr" />
              </Form.Item>
              <Form.Item
                name="password"
                label={t("auth.password")}
                rules={[{ required: true, message: t("auth.password") }]}
              >
                <Input.Password prefix={<LockOutlined />} size="large" autoComplete="current-password" />
              </Form.Item>
              <Button block type="primary" size="large" htmlType="submit" loading={submitting}>
                {t("auth.submit")}
              </Button>
            </Form>
          )}

          {step === 1 && !requiresEnroll && (
            <Form layout="vertical" onFinish={onStep2} requiredMark={false}>
              <Title level={5} style={{ marginBottom: 0 }}>
                {t("auth.totpTitle")}
              </Title>
              <Text type="secondary" style={{ display: "block", marginBottom: 16 }}>
                {t("auth.totpSubtitle")}
              </Text>
              <Form.Item name="code" label={t("auth.totpCode")} rules={[{ required: true, min: 6 }]}>
                <Input
                  prefix={<SafetyOutlined />}
                  size="large"
                  autoComplete="one-time-code"
                  maxLength={10}
                  dir="ltr"
                />
              </Form.Item>
              <Space direction="vertical" size="small" style={{ width: "100%" }}>
                <Button block type="primary" size="large" htmlType="submit" loading={submitting}>
                  {t("auth.totpSubmit")}
                </Button>
                <Button block type="default" onClick={handleBackToStep0}>
                  {t("auth.back")}
                </Button>
              </Space>
              <Text type="secondary" style={{ display: "block", marginTop: 12, fontSize: 12 }}>
                {t("auth.totpHint")}
              </Text>
            </Form>
          )}

          {step === 1 && requiresEnroll && (
            <Space direction="vertical" size="middle" style={{ width: "100%" }}>
              <div>
                <Title level={5} style={{ marginBottom: 0 }}>
                  {t("auth.totpEnrollTitle")}
                </Title>
                <Text type="secondary">{t("auth.totpEnrollIntro")}</Text>
              </div>

              {enrollLoading && <Text type="secondary">{t("common.loading")}</Text>}

              {!enrollLoading && enrollFailed && (
                <Alert type="error" showIcon message={t("auth.totpEnrollRequired")} />
              )}

              {!enrollLoading && enrollData && (
                <>
                  <div style={{ textAlign: "center" }}>
                    <QRCode value={enrollData.provisioning_uri} size={176} type="svg" />
                  </div>
                  <div>
                    <Text type="secondary" style={{ fontSize: 12 }}>
                      {t("auth.totpEnrollManualLabel")}
                    </Text>
                    <Paragraph
                      copyable
                      style={{ fontVariantNumeric: "tabular-nums", wordBreak: "break-all" }}
                      dir="ltr"
                    >
                      {enrollData.secret}
                    </Paragraph>
                  </div>
                  <div>
                    <Text type="secondary" style={{ fontSize: 12 }}>
                      {t("auth.totpEnrollRecoveryLabel")}
                    </Text>
                    <div dir="ltr" style={{ fontVariantNumeric: "tabular-nums" }}>
                      {enrollData.recovery_codes.map((rc) => (
                        <div key={rc}>{rc}</div>
                      ))}
                    </div>
                    <Text type="warning" style={{ fontSize: 12, display: "block", marginTop: 4 }}>
                      {t("auth.totpEnrollRecoveryWarning")}
                    </Text>
                  </div>

                  <Form layout="vertical" onFinish={onEnrollFinish} requiredMark={false}>
                    <Form.Item name="code" label={t("auth.totpCode")} rules={[{ required: true, min: 6 }]}>
                      <Input
                        prefix={<SafetyOutlined />}
                        size="large"
                        autoComplete="one-time-code"
                        maxLength={10}
                        dir="ltr"
                      />
                    </Form.Item>
                    <Space direction="vertical" size="small" style={{ width: "100%" }}>
                      <Button block type="primary" size="large" htmlType="submit" loading={submitting}>
                        {t("auth.totpEnrollSubmit")}
                      </Button>
                      <Button block type="default" onClick={handleBackToStep0}>
                        {t("auth.back")}
                      </Button>
                    </Space>
                  </Form>
                </>
              )}
            </Space>
          )}
        </Space>
      </Card>
    </div>
  );
}
