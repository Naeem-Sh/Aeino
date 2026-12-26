import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";
import { VitePWA } from "vite-plugin-pwa";
import { resolve, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = dirname(fileURLToPath(import.meta.url));

// Debug build: source maps for a bug that only reproduces in a production build
// (VITE_DEBUG=true). A release ships none: maps publish the whole client source.
// loadEnv, not process.env: .env values are invisible to process.env in this file.
const isDebugBuild =
  loadEnv("production", __dirname, ["VITE_"]).VITE_DEBUG === "true";

// Aeino main frontend — single Vite project for public + dashboard surfaces
// Admin lives in a completely separate project (`aeino_admin_frontend/`) per ADR 0012.
export default defineConfig({
  plugins: [
    react(),
    VitePWA({
      registerType: "autoUpdate",
      // Only `public/icons/**` needs listing: the manifest references those by a
      // stable URL. Fonts and brand art are imported from `src/`, so Vite emits
      // them hashed into `dist/assets/` and workbox's globPatterns already picks
      // them up. Listing them here as well would precache them twice.
      includeAssets: ["icons/**"],
      manifest: {
        name: "آیینو",
        short_name: "آیینو",
        description: "هدیه دادن در مراسم، آسان و دیجیتال",
        theme_color: "#16a34a",
        background_color: "#ffffff",
        display: "standalone",
        orientation: "portrait",
        dir: "rtl",
        lang: "fa",
        start_url: "/",
        scope: "/",
        icons: [
          // The `any` icons are deliberately opaque (white plate). A disc on a
          // transparent square gets composited onto black by iOS and onto a
          // launcher-chosen colour by Android — both read as a dark frame
          // around the mark on the home screen.
          {
            src: "/icons/icon-192.png",
            sizes: "192x192",
            type: "image/png",
            purpose: "any",
          },
          {
            src: "/icons/icon-512.png",
            sizes: "512x512",
            type: "image/png",
            purpose: "any",
          },
          {
            src: "/icons/maskable-512.png",
            sizes: "512x512",
            type: "image/png",
            purpose: "maskable",
          },
        ],
      },
      workbox: {
        globPatterns: ["**/*.{js,css,html,ico,png,svg,woff2}"],
        // Force every refresh to take effect immediately on next page load.
        // Without these, a new SW sits in `waiting` state until ALL tabs of the
        // site are closed — which is essentially "never" for engaged users and
        // produces the "I deployed but everyone still sees the old version" bug.
        cleanupOutdatedCaches: true,
        clientsClaim: true,
        skipWaiting: true,
        runtimeCaching: [
          {
            urlPattern: ({ url }) => url.pathname.startsWith("/api/"),
            handler: "NetworkFirst",
            options: {
              cacheName: "api-cache",
              networkTimeoutSeconds: 10,
              expiration: { maxEntries: 50, maxAgeSeconds: 60 * 5 },
            },
          },
          {
            urlPattern: ({ request }) => request.destination === "font",
            handler: "CacheFirst",
            options: {
              cacheName: "font-cache",
              expiration: {
                maxEntries: 20,
                maxAgeSeconds: 60 * 60 * 24 * 365,
              },
            },
          },
        ],
        // SPA navigate fallback: serve index.html for any uncached route so
        // React Router handles navigation client-side. /offline.html was wrong
        // here — Workbox returned it for every non-precached URL even when online.
        navigateFallback: "/index.html",
        // Never intercept /api/* navigations (mock payment page, callbacks, etc.)
        // — let those go straight to the backend.
        navigateFallbackDenylist: [/^\/api\//],
      },
    }),
  ],
  resolve: {
    alias: {
      "@public": resolve(__dirname, "src/public"),
      "@dashboard": resolve(__dirname, "src/dashboard"),
      "@shared": resolve(__dirname, "src/shared"),
      "@form": resolve(__dirname, "src/form"),
      "@api": resolve(__dirname, "src/shared/api"),
      "@providers": resolve(__dirname, "src/shared/auth"),
    },
  },
  server: {
    // Dev port policy: main = 5176, admin = 5174. See memory `project_dev_ports`.
    port: 5176,
    strictPort: true,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8001',
        changeOrigin: true,
      },
    },
  },
  build: {
    outDir: "dist",
    sourcemap: isDebugBuild,
  },
});
