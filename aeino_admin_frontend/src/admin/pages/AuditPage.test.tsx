import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, it, expect, vi, beforeEach } from "vitest";

import type { AuditLog, AuditLogList } from "@shared/types/models";
import { isoDateToEndInstant, isoDateToStartInstant, lastNDays } from "@shared/utils/jalali";

// ─── module mocks (hoisted) ─────────────────────────────────────────────────

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      opts ? `${key}::${JSON.stringify(opts)}` : key,
  }),
}));

const mockDownloadBlob = vi.fn();
vi.mock("@shared/utils/download", () => ({
  downloadBlob: (...args: unknown[]) => mockDownloadBlob(...args),
}));

const mockGet = vi.fn();
const mockGetBlob = vi.fn();
const mockMapBackendError = vi.fn((..._args: unknown[]) => "mapped-error");
vi.mock("@api", async () => {
  const actual = await vi.importActual<typeof import("@api")>("@api");
  return {
    ...actual,
    api: {
      get: (...args: unknown[]) => mockGet(...args),
      getBlob: (...args: unknown[]) => mockGetBlob(...args),
    },
    mapBackendError: (...args: unknown[]) => mockMapBackendError(...args),
  };
});

import { endpoints } from "@api";
import AuditPage from "./AuditPage";

// ─── fixtures ────────────────────────────────────────────────────────────────

const logRow: AuditLog = {
  id: 1,
  actor_user_id: 5,
  actor_role: "super_admin",
  actor_email: "admin@aeino.ir",
  actor_phone: null,
  action: "update",
  resource_type: "settlement",
  resource_id: 9,
  request_method: "POST",
  request_path: "/api/admin/settlement-mgmt/trigger",
  query_string: null,
  ip_address: "10.0.0.1",
  user_agent: "Mozilla/5.0",
  request_id: "req-1",
  status_code: 200,
  duration_ms: 42,
  request_body: { id: 9 },
  response_summary: null,
  error_code: null,
  created_at: "2026-06-01T10:00:00Z",
};

const anonRow: AuditLog = {
  ...logRow,
  id: 2,
  actor_user_id: null,
  actor_role: null,
  actor_email: null,
  request_method: "GET",
  request_path: "/api/admin/audit/logs",
  status_code: 500,
  error_code: "INTERNAL_ERROR",
  created_at: "2026-06-02T10:00:00Z",
};

function listResponse(items: AuditLog[]): AuditLogList {
  return { items, total: items.length, page: 1, page_size: 50 };
}

// ─── helpers ─────────────────────────────────────────────────────────────────

function makeQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: { retry: false, gcTime: 0 },
      mutations: { retry: false },
    },
  });
}

function renderAuditPage(client: QueryClient = makeQueryClient()) {
  return render(
    <QueryClientProvider client={client}>
      <AuditPage />
    </QueryClientProvider>,
  );
}

function mockListOnly(items: AuditLog[]) {
  mockGet.mockImplementation((url: string) => {
    if (url === endpoints.audit.logs) return Promise.resolve(listResponse(items));
    return Promise.reject(new Error(`unexpected GET ${url}`));
  });
}

async function waitForListLoaded() {
  await waitFor(() =>
    expect(mockGet).toHaveBeenCalledWith(endpoints.audit.logs, expect.anything()),
  );
}

// ─── tests ───────────────────────────────────────────────────────────────────

describe("AuditPage", () => {
  beforeEach(() => {
    mockGet.mockReset();
    mockGetBlob.mockReset();
    mockDownloadBlob.mockReset();
    mockMapBackendError.mockReset().mockReturnValue("mapped-error");
  });

  it("loads and renders the audit log list", async () => {
    mockListOnly([logRow, anonRow]);
    renderAuditPage();

    await waitForListLoaded();

    expect(await screen.findByText("admin@aeino.ir")).toBeInTheDocument();
    expect(screen.getByText("/api/admin/settlement-mgmt/trigger")).toBeInTheDocument();
    // anonymous actor row
    expect(screen.getByText("audit.anonymous")).toBeInTheDocument();
    expect(mockGet).toHaveBeenCalledWith(endpoints.audit.logs, {
      page: 1,
      page_size: 50,
    });
  });

  it("no longer duplicates the column filters as a second search form", async () => {
    // Actor / path / method / status / IP each have a filter on their own
    // column. Having them a second time above the table meant two controls for
    // one thing that disagreed whenever both were used.
    mockListOnly([logRow]);
    renderAuditPage();
    await waitForListLoaded();
    await screen.findByText("admin@aeino.ir");

    expect(screen.queryByLabelText("audit.filterByPath")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("audit.filterByIp")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("audit.filterByActor")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("audit.filterByStatus")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("audit.filterByMethod")).not.toBeInTheDocument();
  });

  it("narrows the query server-side to the picked date range", async () => {
    // Date is the one axis a column filter cannot serve here: the table is
    // server-paginated, so a client-side filter would only ever see the page in
    // front of it and silently report a partial answer.
    mockListOnly([logRow]);
    renderAuditPage();
    await waitForListLoaded();
    await screen.findByText("admin@aeino.ir");

    mockGet.mockClear();
    mockListOnly([]);

    await userEvent.click(screen.getByRole("button", { name: /dateRange.placeholder/ }));
    await userEvent.click(await screen.findByRole("button", { name: "dateRange.last7" }));

    const [from, to] = lastNDays(7);
    await waitFor(() =>
      expect(mockGet).toHaveBeenCalledWith(endpoints.audit.logs, {
        from_date: isoDateToStartInstant(from),
        to_date: isoDateToEndInstant(to),
        page: 1,
        page_size: 50,
      }),
    );
  });

  it("clears the range back to an unfiltered query", async () => {
    mockListOnly([logRow]);
    renderAuditPage();
    await waitForListLoaded();
    await screen.findByText("admin@aeino.ir");

    await userEvent.click(screen.getByRole("button", { name: /dateRange.placeholder/ }));
    await userEvent.click(await screen.findByRole("button", { name: "dateRange.last7" }));
    await waitFor(() =>
      expect(mockGet).toHaveBeenCalledWith(
        endpoints.audit.logs,
        expect.objectContaining({ from_date: expect.any(String) }),
      ),
    );

    mockGet.mockClear();
    mockListOnly([]);
    await userEvent.click(screen.getByLabelText("dateRange.clear"));

    await waitFor(() =>
      expect(mockGet).toHaveBeenCalledWith(endpoints.audit.logs, {
        page: 1,
        page_size: 50,
      }),
    );
  });

  it("exports the same slice the table is showing", async () => {
    // An export that ignored the range would hand back the whole log and read
    // as the filter having failed.
    mockListOnly([logRow]);
    mockGetBlob.mockResolvedValue({
      blob: new Blob(["x"]),
      filename: "audit.csv",
      truncated: false,
    });
    renderAuditPage();
    await waitForListLoaded();
    await screen.findByText("admin@aeino.ir");

    await userEvent.click(screen.getByRole("button", { name: /dateRange.placeholder/ }));
    await userEvent.click(await screen.findByRole("button", { name: "dateRange.last7" }));
    await userEvent.click(screen.getByRole("button", { name: /audit.export/ }));

    const [from, to] = lastNDays(7);
    await waitFor(() =>
      expect(mockGetBlob).toHaveBeenCalledWith(endpoints.audit.export, {
        from_date: isoDateToStartInstant(from),
        to_date: isoDateToEndInstant(to),
      }),
    );
  });

  it("opens the detail drawer when a row is clicked", async () => {
    mockListOnly([logRow]);
    renderAuditPage();
    await waitForListLoaded();

    await userEvent.click(await screen.findByText("admin@aeino.ir"));

    const drawer = await screen.findByRole("dialog");
    expect(within(drawer).getByText("req-1")).toBeInTheDocument();
    expect(within(drawer).getByText(/"id": 9/)).toBeInTheDocument();
  });

  it("exports the current filters and triggers a browser download", async () => {
    mockListOnly([logRow]);
    mockGetBlob.mockResolvedValueOnce({
      blob: new Blob(["a,b"], { type: "text/csv" }),
      filename: "audit-export.csv",
      truncated: false,
    });
    renderAuditPage();
    await waitForListLoaded();

    await userEvent.click(screen.getByText("audit.export"));

    await waitFor(() =>
      expect(mockGetBlob).toHaveBeenCalledWith(endpoints.audit.export, {
        actor_user_id: undefined,
        request_path: undefined,
        request_method: undefined,
        status_code: undefined,
        ip_address: undefined,
      }),
    );
    await waitFor(() =>
      expect(mockDownloadBlob).toHaveBeenCalledWith(expect.any(Blob), "audit-export.csv"),
    );
  });

  it("shows a mapped error when export fails", async () => {
    mockListOnly([logRow]);
    mockGetBlob.mockRejectedValueOnce(new Error("boom"));
    renderAuditPage();
    await waitForListLoaded();

    await userEvent.click(screen.getByText("audit.export"));

    await waitFor(() => expect(mockMapBackendError).toHaveBeenCalled());
    expect(mockDownloadBlob).not.toHaveBeenCalled();
  });
});
