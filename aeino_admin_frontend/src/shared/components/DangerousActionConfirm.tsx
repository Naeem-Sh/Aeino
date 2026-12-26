import { useState } from "react";
import { Input, Button, Space, Typography, Alert } from "antd";
import { WarningOutlined } from "@ant-design/icons";
import { useTranslation } from "react-i18next";

const { Text } = Typography;

interface DangerousActionConfirmProps {
  expectedValue: string;
  label: string;
  placeholder?: string;
  warningMessage?: string;
  buttonText: string;
  onConfirm: () => void | Promise<void>;
  loading?: boolean;
  danger?: boolean;
}

export function DangerousActionConfirm({
  expectedValue,
  label,
  placeholder,
  warningMessage,
  buttonText,
  onConfirm,
  loading = false,
  danger = true,
}: DangerousActionConfirmProps) {
  const { t } = useTranslation();
  const [typed, setTyped] = useState("");
  const isMatch = typed === expectedValue;

  return (
    <Space direction="vertical" style={{ width: "100%" }}>
      {warningMessage && (
        <Alert type="warning" icon={<WarningOutlined />} showIcon message={warningMessage} />
      )}
      <Text type="secondary">{label}</Text>
      <Input
        value={typed}
        onChange={(e) => setTyped(e.target.value)}
        placeholder={placeholder ?? expectedValue}
        status={typed.length > 0 && !isMatch ? "error" : undefined}
        // Vazir with tabular figures, not monospace. The value being typed here
        // is a phone number or a slug, and what the check actually needs is
        // digits of equal width so a transposition is visible against the
        // expected value — `tabular-nums` gives that without a second typeface.
        style={{ direction: "ltr", fontVariantNumeric: "tabular-nums" }}
        autoComplete="off"
      />
      <Button
        type="primary"
        danger={danger}
        disabled={!isMatch}
        loading={loading}
        onClick={onConfirm}
        style={{ width: "100%" }}
      >
        {buttonText}
      </Button>
      {typed.length > 0 && !isMatch && (
        <Text type="danger" style={{ fontSize: 12 }}>
          {t("dangerousConfirm.noMatch", { expected: expectedValue })}
        </Text>
      )}
    </Space>
  );
}
