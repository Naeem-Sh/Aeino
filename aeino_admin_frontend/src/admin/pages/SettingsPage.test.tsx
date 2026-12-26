import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, it, expect, vi, beforeEach } from "vitest";

import type { SystemSetting } from "@shared/types/models";

// ─── module mocks (hoisted) ─────────────────────────────────────────────────

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      opts ? `${key}::${JSON.stringify(opts)}` : key,
  }),
}));

const mockGet = vi.fn();
const mockPatch = vi.fn();
const mockPost = vi.fn();
const mockMapBackendError = vi.fn((..._args: unknown[]) => "mapped-error");
vi.mock("@api", async () => {
  const actual = await vi.importActual<typeof import("@api")>("@api");
  return {
    ...actual,
    api: {
      get: (...args: unknown[]) => mockGet(...args),
      patch: (...args: unknown[]) => mockPatch(...args),
      post: (...args: unknown[]) => mockPost(...args),
    },
    mapBackendError: (...args: unknown[]) => mockMapBackendError(...args),
  };
});

import { endpoints } from "@api";
import SettingsPage from "./SettingsPage";

// ─── fixtures ────────────────────────────────────────────────────────────────

const stringSetting: SystemSetting = {
  id: 1,
  key: "notification.sms_sender_name",
  value: "Aeino",
  label_fa: "نام فرستنده پیامک",
  description_fa: "نامی که در پیامک‌ها نمایش داده می‌شود",
  value_type: "string",
  is_super_admin_only: false,
  is_locked: false,
  updated_at: "2026-06-01T00:00:00Z",
};

const boolSetting: SystemSetting = {
  id: 2,
  key: "mock_gateway.enabled",
  value: false,
  label_fa: "درگاه آزمایشی",
  description_fa: null,
  value_type: "bool",
  is_super_admin_only: true,
  is_locked: false,
  updated_at: "2026-06-01T00:00:00Z",
};

const jsonSetting: SystemSetting = {
  id: 3,
  key: "ceremony.allowed_types",
  value: { wedding: true },
  label_fa: "انواع مجاز مراسم",
  description_fa: null,
  value_type: "json",
  is_super_admin_only: false,
  is_locked: false,
  updated_at: "2026-06-01T00:00:00Z",
};

const lockedSetting: SystemSetting = {
  id: 4,
  key: "system.currency_unit",
  value: "rial",
  label_fa: "واحد پول",
  description_fa: null,
  value_type: "string",
  is_super_admin_only: true,
  is_locked: true,
  updated_at: "2026-06-01T00:00:00Z",
};

// ─── helpers ─────────────────────────────────────────────────────────────────

function makeQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: { retry: false, gcTime: 0 },
      mutations: { retry: false },
    },
  });
}

function renderSettingsPage(client: QueryClient = makeQueryClient()) {
  return render(
    <QueryClientProvider client={client}>
      <SettingsPage />
    </QueryClientProvider>,
  );
}

function mockListOnly(items: SystemSetting[]) {
  mockGet.mockImplementation((url: string) => {
    if (url === endpoints.settings.list) return Promise.resolve(items);
    return Promise.reject(new Error(`unexpected GET ${url}`));
  });
}

async function waitForListLoaded() {
  await waitFor(() => expect(mockGet).toHaveBeenCalledWith(endpoints.settings.list));
}

// ─── tests ───────────────────────────────────────────────────────────────────

describe("SettingsPage", () => {
  beforeEach(() => {
    mockGet.mockReset();
    mockPatch.mockReset();
    mockPost.mockReset();
    mockMapBackendError.mockReset().mockReturnValue("mapped-error");
  });

  it("loads and renders the settings list, with locked settings showing a lock tag instead of an edit button", async () => {
    mockListOnly([stringSetting, lockedSetting]);
    renderSettingsPage();

    await waitForListLoaded();

    expect(await screen.findByText("notification.sms_sender_name")).toBeInTheDocument();
    expect(screen.getByText("system.currency_unit")).toBeInTheDocument();
    expect(screen.getByText("settings.lockedTag")).toBeInTheDocument();
    // only one editable row -> one edit button
    expect(screen.getAllByText("common.edit")).toHaveLength(1);
  });

  it("edits a string setting and saves the new value", async () => {
    mockListOnly([stringSetting]);
    mockPatch.mockResolvedValueOnce({ ok: true });
    renderSettingsPage();
    await waitForListLoaded();
    await screen.findByText("notification.sms_sender_name");

    await userEvent.click(screen.getByText("common.edit"));
    const valueInput = await screen.findByLabelText("settings.value");
    expect(valueInput).toHaveValue("Aeino");

    await userEvent.clear(valueInput);
    await userEvent.type(valueInput, "AeinoGifts");

    mockGet.mockClear();
    mockListOnly([]);
    await userEvent.click(screen.getByRole("button", { name: "OK" }));

    await waitFor(() =>
      expect(mockPatch).toHaveBeenCalledWith(
        endpoints.settings.update,
        { value: "AeinoGifts" },
        { key: stringSetting.key },
      ),
    );
    await waitFor(() => expect(mockGet).toHaveBeenCalledWith(endpoints.settings.list));
  });

  it("casts the edited value to boolean for a bool setting", async () => {
    mockListOnly([boolSetting]);
    mockPatch.mockResolvedValueOnce({ ok: true });
    renderSettingsPage();
    await waitForListLoaded();
    await screen.findByText("mock_gateway.enabled");

    await userEvent.click(screen.getByText("common.edit"));
    const toggle = await screen.findByRole("switch");
    expect(toggle).toHaveAttribute("aria-checked", "false");

    await userEvent.click(toggle);
    await userEvent.click(screen.getByRole("button", { name: "OK" }));

    await waitFor(() =>
      expect(mockPatch).toHaveBeenCalledWith(
        endpoints.settings.update,
        { value: true },
        { key: boolSetting.key },
      ),
    );
  });

  it("parses and saves a valid JSON value", async () => {
    mockListOnly([jsonSetting]);
    mockPatch.mockResolvedValueOnce({ ok: true });
    renderSettingsPage();
    await waitForListLoaded();
    await screen.findByText("ceremony.allowed_types");

    await userEvent.click(screen.getByText("common.edit"));
    const textarea = await screen.findByLabelText("settings.value");
    fireEvent.change(textarea, { target: { value: '{"wedding":true,"funeral":true}' } });

    await userEvent.click(screen.getByRole("button", { name: "OK" }));

    await waitFor(() =>
      expect(mockPatch).toHaveBeenCalledWith(
        endpoints.settings.update,
        { value: { wedding: true, funeral: true } },
        { key: jsonSetting.key },
      ),
    );
  });

  // ─── section tabs ──────────────────────────────────────────────────────────

  it("lands on the general settings tab without loading either pricing editor", async () => {
    // The point of splitting the page: the two pricing forms are tall, and
    // stacking them above the table pushed the table off the screen. Landing
    // must also not pay for editors nobody opened — `mockListOnly` rejects any
    // other URL, so a stray fetch shows up as a call here.
    mockListOnly([stringSetting]);
    renderSettingsPage();

    await waitForListLoaded();
    await screen.findByText("notification.sms_sender_name");

    expect(mockGet.mock.calls.map((c) => c[0])).toEqual([endpoints.settings.list]);
    expect(mockPost).not.toHaveBeenCalled();
  });

  it("loads the invitation pricing editor only once its tab is opened", async () => {
    mockGet.mockImplementation((url: string) => {
      if (url === endpoints.settings.list) return Promise.resolve([stringSetting]);
      if (url === endpoints.invitationPricing.base)
        return Promise.resolve({
          base_fee_rial: 100_000,
          packages: [{ size: 10, price_rial: 50_000 }],
          max_package_qty: 10,
          max_attempts: 3,
          formula_active: false,
          formula_expression: null,
        });
      if (url === endpoints.formulas.templates) return Promise.resolve([]);
      return Promise.reject(new Error(`unexpected GET ${url}`));
    });
    mockPost.mockResolvedValue({
      recipient_count: 80,
      attempts: 3,
      credits_needed: 240,
      credits_purchased: 240,
      lines: [{ size: 10, qty: 4, unit_price_rial: 50_000 }],
      base_fee_rial: 100_000,
      packages_fee_rial: 200_000,
      total_fee_rial: 300_000,
      covered: true,
      source: "simple",
    });
    renderSettingsPage();
    await waitForListLoaded();

    await userEvent.click(screen.getByText("settings.tab.invitationPricing"));

    await waitFor(() =>
      expect(mockGet).toHaveBeenCalledWith(endpoints.invitationPricing.base),
    );
    expect(await screen.findByText("invitationPricing.title")).toBeInTheDocument();
  });

  it("says where the pricing keys went when a search for one finds nothing", async () => {
    // They are withheld server-side, so without this the operator concludes the
    // setting was deleted rather than moved to its own tab.
    mockListOnly([stringSetting]);
    renderSettingsPage();
    await waitForListLoaded();
    await screen.findByText("notification.sms_sender_name");

    await userEvent.type(screen.getByPlaceholderText("settings.searchPlaceholder"), "commission");

    expect(await screen.findByText("settings.noResultsPricingHint")).toBeInTheDocument();
  });

  it("does not submit an invalid JSON value", async () => {
    mockListOnly([jsonSetting]);
    renderSettingsPage();
    await waitForListLoaded();
    await screen.findByText("ceremony.allowed_types");

    await userEvent.click(screen.getByText("common.edit"));
    const textarea = await screen.findByLabelText("settings.value");
    fireEvent.change(textarea, { target: { value: "{not valid json" } });

    await userEvent.click(screen.getByRole("button", { name: "OK" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).toBeInTheDocument());
    expect(mockPatch).not.toHaveBeenCalled();
  });
});
