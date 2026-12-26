import { Form, Space, Typography } from "antd";

const { Text } = Typography;

/**
 * One colour swatch + its hex, used by both the global brand editor and the
 * ceremony-palette editor.
 *
 * A native `<input type="color">` rather than an Antd ColorPicker on purpose:
 * the value that reaches the API has to be an opaque `#RRGGBB` (the contrast
 * guard has no single luminance to measure for a translucent colour), and the
 * native control cannot produce anything else.
 */
export function ColorField({
  label,
  value,
  onChange,
  hint,
  invalid,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  hint?: string;
  invalid?: boolean;
}) {
  return (
    <Form.Item
      label={label}
      extra={hint}
      validateStatus={invalid ? "error" : undefined}
      style={{ marginBottom: 12 }}
    >
      <Space>
        <input
          type="color"
          value={value}
          onChange={(e) => onChange(e.target.value.toUpperCase())}
          aria-label={label}
          style={{
            width: 48,
            height: 32,
            border: invalid ? "2px solid #ff4d4f" : "none",
            cursor: "pointer",
            padding: 0,
          }}
        />
        <Text code style={{ fontSize: 13 }}>
          {value}
        </Text>
      </Space>
    </Form.Item>
  );
}

export default ColorField;
