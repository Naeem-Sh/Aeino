import { theme, type ThemeConfig } from "antd";

import { VAZIR_FONT_STACK } from "@shared/assets/fonts";

// Dark by default for admin — see ADR 0014 + ADMIN_GUIDE: "staff spend hours here".
export const adminTheme: ThemeConfig = {
  algorithm: theme.darkAlgorithm,
  token: {
    colorPrimary: "#d4af37", // muted Aeino gold
    colorInfo: "#7aa2f7",
    colorSuccess: "#9ece6a",
    colorWarning: "#e0af68",
    colorError: "#f7768e",
    // Vazir, matching the host app exactly — see project CLAUDE.md § Font Policy.
    // Antd puts this on every component it renders, so this token is what makes
    // the whole panel Vazir. The faces are declared in src/index.css.
    fontFamily: VAZIR_FONT_STACK,
    borderRadius: 6,
    fontSize: 14,
    colorBgLayout: "#0f1115",
    colorBgContainer: "#161a20",
    colorBgElevated: "#1c2128",
  },
  components: {
    Layout: {
      headerBg: "#0f1115",
      siderBg: "#0f1115",
      bodyBg: "#0a0c10",
      headerHeight: 56,
    },
    Menu: {
      darkItemBg: "transparent",
      darkSubMenuItemBg: "transparent",
      darkItemSelectedBg: "rgba(212, 175, 55, 0.15)",
      darkItemSelectedColor: "#d4af37",
      itemMarginInline: 8,
      itemBorderRadius: 4,
    },
    Card: {
      borderRadiusLG: 8,
    },
    Table: {
      headerBg: "#1c2128",
      cellPaddingBlock: 12,
    },
    Button: {
      controlHeight: 36,
    },
  },
};

export function envBannerColor(env: string): { bg: string; text: string; label: string } {
  switch (env) {
    case "prod":
      return { bg: "#3a1217", text: "#f7768e", label: "PRODUCTION" };
    case "staging":
      return { bg: "#3a2412", text: "#e0af68", label: "STAGING" };
    case "dev":
    default:
      return { bg: "#0e2e0e", text: "#9ece6a", label: "DEV" };
  }
}
