/**
 * Single-date Jalali control — the one-ended sibling of {@link JalaliRangePicker}.
 *
 * Same reasoning: Antd's `DatePicker` is a Gregorian dayjs control, so an
 * as-of-date or an expiry picked there was chosen on a 2026 calendar by staff
 * who think in ۱۴۰۴. Value is an ISO `YYYY-MM-DD` string.
 */
import { useCallback, useMemo, useState } from "react";
import { Button, Popover, Space, Typography } from "antd";
import { CalendarOutlined, CloseCircleFilled } from "@ant-design/icons";
import { Calendar } from "react-multi-date-picker";
import TimePicker from "react-multi-date-picker/plugins/time_picker";
import type DateObject from "react-date-object";
import persian from "react-date-object/calendars/persian";
import persian_fa from "react-date-object/locales/persian_fa";
import { useTranslation } from "react-i18next";

import { isoToJalaliLabel, isoToLocalDate, toIsoDate } from "@shared/utils/jalali";

const { Text } = Typography;

export interface JalaliDatePickerProps {
  /**
   * ISO date (`YYYY-MM-DD`), or a full ISO instant when `showTime` is set.
   *
   * Optional together with `onChange` so the component can also be dropped
   * straight inside an Antd `<Form.Item name="…">`, which injects both.
   */
  value?: string | null;
  onChange?: (iso: string | null) => void;
  placeholder?: string;
  allowClear?: boolean;
  disabled?: boolean;
  size?: "small" | "middle" | "large";
  /** Reject dates before this ISO date (e.g. "no expiry in the past"). */
  minDate?: string | null;
  /**
   * Pick an hour and minute too, and emit a full ISO instant instead of a
   * calendar date. For values where the time of day carries meaning — an IP
   * block that lifts at 18:00 is not the same as one that lifts at midnight.
   */
  showTime?: boolean;
  style?: React.CSSProperties;
}

export function JalaliDatePicker({
  value = null,
  onChange,
  placeholder,
  allowClear = true,
  disabled = false,
  size = "middle",
  minDate = null,
  showTime = false,
  style,
}: JalaliDatePickerProps) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);

  const calValue = useMemo(() => {
    if (!value) return undefined;
    // A full instant round-trips through Date; a bare calendar date must not,
    // because Date would read it as UTC midnight and shift the day.
    const asInstant = showTime ? new Date(value) : null;
    if (asInstant && !Number.isNaN(asInstant.getTime())) return asInstant;
    return isoToLocalDate(value) ?? undefined;
  }, [value, showTime]);
  const min = useMemo(() => isoToLocalDate(minDate) ?? undefined, [minDate]);
  const label = useMemo(() => {
    if (!value) return "";
    const base = isoToJalaliLabel(showTime ? value.slice(0, 10) : value);
    if (!showTime || !base) return base;
    const d = new Date(value);
    if (Number.isNaN(d.getTime())) return base;
    return `${base} ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
  }, [value, showTime]);

  const handleChange = useCallback(
    (d: DateObject | null) => {
      if (!d) {
        onChange?.(null);
        setOpen(false);
        return;
      }
      onChange?.(showTime ? d.toDate().toISOString() : toIsoDate(d));
      // With a time picker the calendar stays open — the operator still has to
      // set the hour, and closing on the date click would make that impossible.
      if (!showTime) setOpen(false);
    },
    [onChange, showTime],
  );

  const clear = useCallback(
    (e: React.MouseEvent) => {
      e.stopPropagation();
      onChange?.(null);
    },
    [onChange],
  );

  return (
    <Popover
      open={disabled ? false : open}
      onOpenChange={setOpen}
      trigger="click"
      placement="bottomLeft"
      content={
        <Calendar
          calendar={persian}
          locale={persian_fa}
          className="bg-dark"
          value={calValue}
          minDate={min}
          onChange={handleChange}
          format={showTime ? "YYYY/MM/DD HH:mm" : "YYYY/MM/DD"}
          plugins={showTime ? [<TimePicker key="time" position="bottom" hideSeconds />] : []}
        />
      }
    >
      <Button
        icon={<CalendarOutlined />}
        size={size}
        disabled={disabled}
        style={{ minWidth: 170, justifyContent: "flex-start", ...style }}
      >
        <Space size={6}>
          {label ? (
            <span dir="ltr">{label}</span>
          ) : (
            <Text type="secondary">{placeholder ?? t("dateRange.placeholder")}</Text>
          )}
          {allowClear && label && (
            <CloseCircleFilled
              onClick={clear}
              style={{ opacity: 0.45, fontSize: 12 }}
              aria-label={t("dateRange.clear")}
            />
          )}
        </Space>
      </Button>
    </Popover>
  );
}

export default JalaliDatePicker;
