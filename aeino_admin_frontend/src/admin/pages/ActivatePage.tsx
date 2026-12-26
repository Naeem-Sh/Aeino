import { useCallback, useState } from "react";
import { Card, Form, Input, Button, Typography, Alert, Result, Space } from "antd";
import { useTranslation } from "react-i18next";
import { useNavigate, useSearchParams } from "react-router-dom";

import { api, endpoints, mapBackendError } from "@api";

const { Title, Text } = Typography;

export function ActivatePage() {
  const { t } = useTranslation();
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const token = searchParams.get("token") ?? "";

  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);

  const onFinish = async (values: { new_password: string; confirm: string }) => {
    if (values.new_password !== values.confirm) {
      setError(t("activate.passwordMismatch"));
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      await api.post(endpoints.auth.activate, {
        token,
        new_password: values.new_password,
      });
      setDone(true);
    } catch (err) {
      setError(mapBackendError(err, t));
    } finally {
      setSubmitting(false);
    }
  };

  const handleLogin = useCallback(() => navigate("/login"), [navigate]);

  if (!token) {
    return (
      <Result status="error" title={t("activate.invalidLink")} subTitle={t("activate.invalidLinkSub")} />
    );
  }

  if (done) {
    return (
      <Result
        status="success"
        title={t("activate.success")}
        subTitle={t("activate.successSub")}
        extra={[
          <Button key="login" type="primary" onClick={handleLogin}>
            {t("activate.loginBtn")}
          </Button>,
        ]}
      />
    );
  }

  return (
    <div style={{ minHeight: "100vh", display: "grid", placeItems: "center", padding: 16 }}>
      <Card style={{ width: 420, maxWidth: "100%" }}>
        <Space direction="vertical" size="large" style={{ width: "100%" }}>
          <div style={{ textAlign: "center" }}>
            <Title level={3} style={{ marginBottom: 4 }}>
              {t("activate.title")}
            </Title>
            <Text type="secondary">{t("activate.subtitle")}</Text>
          </div>

          {error && <Alert type="error" message={error} showIcon />}

          <Form layout="vertical" onFinish={onFinish} requiredMark={false}>
            <Form.Item name="new_password" label={t("activate.newPassword")} rules={[{ required: true, min: 10 }]}>
              <Input.Password size="large" autoComplete="new-password" />
            </Form.Item>
            <Form.Item name="confirm" label={t("activate.confirmPassword")} rules={[{ required: true, min: 10 }]}>
              <Input.Password size="large" autoComplete="new-password" />
            </Form.Item>
            <Button block type="primary" size="large" htmlType="submit" loading={submitting}>
              {t("activate.submitBtn")}
            </Button>
          </Form>
        </Space>
      </Card>
    </div>
  );
}
