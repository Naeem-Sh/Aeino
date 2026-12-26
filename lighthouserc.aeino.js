// Lighthouse CI for the public ceremony page, mobile profile.
// Run from aeino_frontend:  LHCI_URL=<page url> npm run lighthouse
// LHCI_URL has no default on purpose: the page under test is chosen per run, never baked in.
const url = process.env.LHCI_URL;
if (!url) {
  throw new Error("LHCI_URL is required (public ceremony page to audit)");
}

module.exports = {
  ci: {
    collect: {
      url: [url],
      numberOfRuns: Number(process.env.LHCI_RUNS ?? "3"),
      settings: {
        formFactor: "mobile",
        // Realistic Iranian 4G: 8 Mbps / 50 ms RTT (CLAUDE.md, Category F).
        throttlingMethod: "simulate",
        throttling: { rttMs: 50, throughputKbps: 8 * 1024, cpuSlowdownMultiplier: 4 },
      },
    },
    assert: {
      assertions: {
        "largest-contentful-paint": ["error", { maxNumericValue: 2000 }],
        "cumulative-layout-shift": ["error", { maxNumericValue: 0.1 }],
        "total-blocking-time": ["error", { maxNumericValue: 300 }],
        "server-response-time": ["error", { maxNumericValue: 600 }],
      },
    },
    upload: { target: "filesystem", outputDir: ".lighthouseci" },
  },
};
