import js from "@eslint/js";
import globals from "globals";
import tsParser from "@typescript-eslint/parser";
import tsPlugin from "@typescript-eslint/eslint-plugin";
import reactHooks from "eslint-plugin-react-hooks";
import reactRefresh from "eslint-plugin-react-refresh";

// Aeino main frontend ESLint config.
// Surface separation rules (CLAUDE.md): public/ may not import from antd, @form, @print, @common.
export default [
  { ignores: ["dist", "node_modules"] },
  {
    files: ["**/*.{ts,tsx}"],
    languageOptions: {
      parser: tsParser,
      ecmaVersion: 2022,
      sourceType: "module",
      globals: {
        ...globals.browser,
        ...globals.es2022,
      },
    },
    plugins: {
      "@typescript-eslint": tsPlugin,
      "react-hooks": reactHooks,
      "react-refresh": reactRefresh,
    },
    rules: {
      ...js.configs.recommended.rules,
      ...tsPlugin.configs.recommended.rules,
      ...reactHooks.configs.recommended.rules,
      // TypeScript's own type-checker handles undefined-variable detection; the
      // base no-undef rule causes false positives on React namespace, DOM globals,
      // and ambient module types in .d.ts files.
      "no-undef": "off",
      "react-refresh/only-export-components": ["warn", { allowConstantExport: true }],
      "@typescript-eslint/no-unused-vars": ["error", { argsIgnorePattern: "^_" }],
    },
  },
  {
    // Surface separation: public/ MUST be Tailwind-only — no Antd imports.
    files: ["src/public/**/*.{ts,tsx}"],
    rules: {
      "no-restricted-imports": [
        "error",
        {
          paths: [
            { name: "antd", message: "public surface must not import from antd (Tailwind only)" },
            { name: "@form", message: "public surface must not import from @form (Antd-coupled)" },
          ],
          patterns: [
            { group: ["antd/*"], message: "public surface must not import from antd" },
            { group: ["@dashboard/*"], message: "public must not import from dashboard" },
          ],
        },
      ],
    },
  },
  {
    // Dashboard — Tailwind + shadcn/ui only (per CLAUDE.md). antd is forbidden:
    // the entire aeino_frontend project carries no antd dependency.
    files: ["src/dashboard/**/*.{ts,tsx}"],
    rules: {
      "no-restricted-imports": [
        "error",
        {
          paths: [
            { name: "antd", message: "aeino_frontend has no antd dependency (admin uses antd in aeino_admin_frontend)" },
            { name: "@ant-design/icons", message: "use lucide-react icons in aeino_frontend" },
          ],
          patterns: [
            { group: ["antd/*"], message: "aeino_frontend has no antd dependency" },
            { group: ["@public/*"], message: "dashboard must not import from public" },
          ],
        },
      ],
    },
  },
  {
    // Shared — framework-agnostic, must not pull in any UI library.
    files: ["src/shared/**/*.{ts,tsx}"],
    rules: {
      "no-restricted-imports": [
        "error",
        {
          paths: [
            { name: "antd", message: "@shared must remain UI-agnostic" },
            { name: "@ant-design/icons", message: "@shared must remain UI-agnostic" },
          ],
          patterns: [
            { group: ["antd/*"], message: "@shared must remain UI-agnostic" },
            { group: ["@public/*"], message: "@shared cannot depend on surface-specific code" },
            { group: ["@dashboard/*"], message: "@shared cannot depend on surface-specific code" },
          ],
        },
      ],
    },
  },
];
