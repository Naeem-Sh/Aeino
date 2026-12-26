/**
 * Jalali date-range control for the admin panel.
 *
 * Antd's own `RangePicker` is a dayjs/Gregorian control, so every page that used
 * it asked staff to pick ۱۴۰۴ dates on a 2026 calendar. This wraps the Persian
 * calendar the in-table date filter already uses (`react-multi-date-picker` +
 * `persian`/`persian_fa`) in an Antd trigger, so it inherits the dark theme, RTL
 * and sizing without a second CSS theme to maintain.
 *
 * The value is an ISO `[from, to]` pair — what every endpoint takes — and never a
 * `DateObject`, so no caller has to know a calendar library exists.
 */
import { useCallback, useMemo, useState } from "react";
import { Button, Popover, Space, Typography } from "antd";
import { CalendarOutlined, CloseCircleFilled } from "@ant-design/icons";
import { Calendar } from "react-multi-date-picker";
import type DateObject from "react-date-object";
import persian from "react-date-object/calendars/persian";
import persian_fa from "react-date-object/locales/persian_fa";
import { useTranslation } from "react-i18next";

import {
  isoToJalaliLabel,
  isoToLocalDate,
  lastNDays,
  currentJalaliMonth,
  toIsoDate,
  type IsoDateRange,
} from "@shared/utils/jalali";

const { Text } = Typography;

export interface JalaliRangePickerProps {
  value: IsoDateRange;
  onChange: (range: IsoDateRange) => void;
  /** Hide the "last 7 days / last 30 days / this month" shortcuts. */
  hideShortcuts?: boolean;
  allowClear?: boolean;
  disabled?: boolean;
  size?: "small" | "middle" | "large";
  style?: React.CSSProperties;
}

export function JalaliRangePicker({
  value,
  onChange,
  hideShortcuts = false,
  allowClear = true,
  disabled = false,
  size = "middle",
  style,
}: JalaliRangePickerProps) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);

  const [from, to] = value;

  // The calendar takes JS Dates; both conversions go through the local-midnight
  // helpers so a range never shifts a day (see utils/jalali.ts).
  const calValue = useMemo(() => {
    const f = isoToLocalDate(from);
    const s = isoToLocalDate(to);
    if (!f) return undefined;
    return s ? [f, s] : [f];
  }, [from, to]);

  const label = useMemo(() => {
    if (!from && !to) return null;
    const a = isoToJalaliLabel(from);
    const b = isoToJalaliLabel(to);
    if (a && b) return `${a} — ${b}`;
    return a || b;
  }, [from, to]);

  const handleCalendarChange = useCallback(
    (dates: DateObject[]) => {
      const d0 = dates[0];
      const d1 = dates[1];
      const next: IsoDateRange = [d0 ? toIsoDate(d0) : null, d1 ? toIsoDate(d1) : null];
      onChange(next);
      // Close only once both ends are picked — closing on the first click would
      // make a range impossible to select.
      if (next[0] && next[1]) setOpen(false);
    },
    [onChange],
  );

  const clear = useCallback(
    (e: React.MouseEvent) => {
      e.stopPropagation();
      onChange([null, null]);
    },
    [onChange],
  );

  const applyShortcut = useCallback(
    (range: IsoDateRange) => {
      onChange(range);
      setOpen(false);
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
        <Space direction="vertical" size={8}>
          {!hideShortcuts && (
            <Space size={4} wrap>
              <Button size="small" onClick={() => applyShortcut(lastNDays(7))}>
                {t("dateRange.last7")}
              </Button>
              <Button size="small" onClick={() => applyShortcut(lastNDays(30))}>
                {t("dateRange.last30")}
              </Button>
              <Button size="small" onClick={() => applyShortcut(currentJalaliMonth())}>
                {t("dateRange.thisMonth")}
              </Button>
            </Space>
          )}
          <Calendar<false, true>
            range
            calendar={persian}
            locale={persian_fa}
            className="bg-dark"
            value={calValue}
            onChange={handleCalendarChange}
          />
        </Space>
      }
    >
      <Button
        icon={<CalendarOutlined />}
        size={size}
        disabled={disabled}
        style={{ minWidth: 240, justifyContent: "flex-start", ...style }}
      >
        <Space size={6}>
          {label ? (
            <span dir="ltr">{label}</span>
          ) : (
            <Text type="secondary">{t("dateRange.placeholder")}</Text>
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

export default JalaliRangePicker;
