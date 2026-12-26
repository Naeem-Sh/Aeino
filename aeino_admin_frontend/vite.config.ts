import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";
import path from "node:path";

// Debug build: source maps for a bug that only reproduces in a production build
// (VITE_DEBUG=true). A release ships none: maps publish the whole client source.
// loadEnv, not process.env: .env values are invisible to process.env in this file.
const isDebugBuild =
  loadEnv("production", __dirname, ["VITE_"]).VITE_DEBUG === "true";

// Aeino admin frontend — completely separate project from the main frontend
// (per ADR 0012). Different domain (admin.aeino.ir), different bundle, different deps.
// Antd-only — no Tailwind.
export default defineConfig({
  plugins: [react()],
  // No `public/` dir: admin's only static asset is the brand mark, and that is
  // imported from `src/` so Vite content-hashes it. Anything dropped into
  // `public/` would be served under a stable URL and could be pinned by a cache
  // across releases — see docs/knowledge/static-asset-cache-busting.rtl.md.
  publicDir: false,
  resolve: {
    alias: {
      "@admin": path.resolve(__dirname, "src/admin"),
      "@shared": path.resolve(__dirname, "src/shared"),
      "@form": path.resolve(__dirname, "src/form"),
      "@api": path.resolve(__dirname, "src/shared/api"),
      "@providers": path.resolve(__dirname, "src/shared/auth"),
    },
  },
  server: {
    // Dev port policy: main = 5176, admin = 5174. See memory `project_dev_ports`.
    port: 5174,
    strictPort: true,
    proxy: {
      "/api": {
        // 127.0.0.1, never "localhost": Node >= 17 keeps the resolver's order, so
        // on Windows "localhost" is tried as ::1 first while the dev backend
        // (`uvicorn.run(host="0.0.0.0")` in main.py) listens on IPv4 only. The
        // proxy then fails to reach a perfectly healthy API and every /api call
        // dies at the dev server. aeino_frontend already pins the literal.
        target: "http://127.0.0.1:8001",
        changeOrigin: true,
      },
    },
  },
  build: {
    outDir: "dist",
    sourcemap: isDebugBuild,
  },
});
