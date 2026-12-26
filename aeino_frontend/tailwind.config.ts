import type { Config } from "tailwindcss";

// Tailwind for the public surface only.
// `preflight` disabled to avoid clashing with Antd in the dashboard surface
// (see CLAUDE.md § Tailwind Setup for Public Surface).
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  corePlugins: {
    preflight: true,
  },
  theme: {
    extend: {
      fontFamily: {
        // Vazir is the brand face (locked 1405/05, superseding Mikhak).
        // Self-hosted — see project CLAUDE.md § Font Policy.
        sans: ["Vazir", "Vazirmatn", "IRANSans", "Tahoma", "sans-serif"],
      },
      colors: {
        // Brand tokens — paired with .theme-festive / .theme-somber CSS classes on <html>
        // All values come from CSS variables set by /api/theme.css (admin-configurable).
        // Hardcoded fallbacks match index.css :root defaults for FOUC safety.
        ink: "var(--brand-ink, #2C2520)",
        paper: "var(--brand-paper, #FDFBF7)",
        accent: "var(--brand-accent, #8B5E3C)",
        primary: "var(--brand-primary, #C49A3C)",
        "primary-dark": "var(--brand-primary-dark, #A07A2A)",
        "primary-fg": "var(--brand-primary-fg, #FFFFFF)",
        surface: "var(--brand-surface, #FFFFFF)",
        border: "var(--brand-border, #E5E0D8)",

        // Ceremony-theme tokens — festive (gold) vs somber (slate), switched by
        // the `.theme-festive` / `.theme-somber` class useCeremonyTheme puts on
        // <html>. Values live in src/index.css; a guest-facing surface should
        // reach for these rather than a literal Tailwind grey, so re-colouring a
        // ceremony type stays a CSS-variable edit instead of a component sweep.
        // Fallbacks mirror the :root neutrals for FOUC safety.
        theme: {
          page: "var(--theme-bg-page, #FDFBF7)",
          card: "var(--theme-bg-card, #FFFFFF)",
          field: "var(--theme-bg-field, #F5F5F4)",
          tint: "var(--theme-tint, #FAFAF9)",
          text: "var(--theme-text-primary, #2C2520)",
          muted: "var(--theme-text-secondary, #78716C)",
          border: "var(--theme-border, #E5E0D8)",
          // `cta` is a fill — pair it with `cta-fg` on top. For coloured text
          // on a light surface use `accent` instead: festive gold on white is
          // 2.1:1. See the contrast note in src/index.css.
          cta: "var(--theme-cta-bg, #C49A3C)",
          "cta-fg": "var(--theme-cta-text, #FFFFFF)",
          accent: "var(--theme-accent-strong, #7A5E1B)",
          ring: "var(--theme-ring, #E5E0D8)",
          "header-from": "var(--theme-header-from, #C49A3C)",
          "header-to": "var(--theme-header-to, #A07A2A)",
          "header-fg": "var(--theme-header-fg, #FFFFFF)",
        },
      },
    },
  },
  plugins: [],
} satisfies Config;
