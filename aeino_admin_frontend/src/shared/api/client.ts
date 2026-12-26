import axios, { AxiosError, AxiosInstance } from "axios";

const ADMIN_SESSION_COOKIE_CSRF = "aeino_adm_csrf";

function readCookie(name: string): string | null {
  const m = document.cookie.match(new RegExp("(?:^|; )" + name.replace(/[.$?*|{}()[\]\\/+^]/g, "\\$&") + "=([^;]*)"));
  return m ? decodeURIComponent(m[1]) : null;
}

export class AdminApiClient {
  private readonly http: AxiosInstance;

  constructor(baseURL: string = "") {
    this.http = axios.create({
      baseURL,
      withCredentials: true,
      timeout: 30_000,
      headers: { "Content-Type": "application/json" },
    });

    this.http.interceptors.request.use((cfg) => {
      const method = (cfg.method || "get").toUpperCase();
      if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
        const csrf = readCookie(ADMIN_SESSION_COOKIE_CSRF);
        if (csrf) cfg.headers["X-CSRF-Token"] = csrf;
      }
      return cfg;
    });
  }

  async get<T>(url: string, params?: Record<string, unknown>): Promise<T> {
    const res = await this.http.get<T>(url, { params });
    return res.data;
  }

  /**
   * GET a binary payload (e.g. CSV export). Returns the blob plus metadata
   * parsed from the response headers: the server-suggested filename and the
   * truncation signal (X-Export-Truncated="1" means the cap was hit and the
   * file is partial — surfaced to the user, never silent).
   */
  async getBlob(
    url: string,
    params?: Record<string, unknown>,
  ): Promise<{ blob: Blob; filename: string; truncated: boolean }> {
    const res = await this.http.get(url, { params, responseType: "blob" });
    const cd = (res.headers["content-disposition"] as string | undefined) ?? "";
    const m = cd.match(/filename="?([^"]+)"?/);
    const filename = m ? m[1] : "export.csv";
    const truncated = (res.headers["x-export-truncated"] as string | undefined) === "1";
    return { blob: res.data as Blob, filename, truncated };
  }

  async post<T, B = unknown>(url: string, body?: B, params?: Record<string, unknown>): Promise<T> {
    const res = await this.http.post<T>(url, body, { params });
    return res.data;
  }

  /**
   * POST multipart/form-data (file upload). The Content-Type header is dropped
   * so the browser can add the multipart boundary itself — setting it manually
   * produces a body the server cannot parse.
   */
  async postForm<T>(url: string, form: FormData): Promise<T> {
    const res = await this.http.post<T>(url, form, { headers: { "Content-Type": undefined } });
    return res.data;
  }

  async patch<T, B = unknown>(url: string, body?: B, params?: Record<string, unknown>): Promise<T> {
    const res = await this.http.patch<T>(url, body, { params });
    return res.data;
  }

  async put<T, B = unknown>(url: string, body?: B, params?: Record<string, unknown>): Promise<T> {
    const res = await this.http.put<T>(url, body, { params });
    return res.data;
  }

  async delete<T>(url: string, params?: Record<string, unknown>): Promise<T> {
    const res = await this.http.delete<T>(url, { params });
    return res.data;
  }
}

export const api = new AdminApiClient();

// ─────────────── Error mapping ───────────────

export interface BackendErrorPayload {
  code?: string;
  details?: Record<string, unknown>;
}

export function extractBackendError(err: unknown): BackendErrorPayload | null {
  if (axios.isAxiosError(err)) {
    const e = err as AxiosError<{ detail?: BackendErrorPayload | string }>;
    const detail = e.response?.data?.detail;
    if (typeof detail === "object" && detail) return detail;
    if (typeof detail === "string") return { code: detail };
  }
  return null;
}

export function mapBackendError(err: unknown, t: (k: string, d?: Record<string, unknown>) => string): string {
  const p = extractBackendError(err);
  if (p?.code) {
    const key = `errors.${p.code}`;
    const translated = t(key);
    if (translated && translated !== key) return translated;
    return p.code;
  }
  if (axios.isAxiosError(err)) {
    if (err.code === "ECONNABORTED") return t("errors.network.timeout");
    if (!err.response) return t("errors.network.unreachable");
  }
  return t("errors.generic");
}
