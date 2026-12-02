/**
 * Typed fetch client for the AI Human Model Studio API (/api/v1).
 *
 * - Bearer access token + automatic single-flight refresh on 401 (refresh-token rotation).
 * - Active organization (X-Org-Id) and execution headers (X-Execution-Mode, X-Target-Device, X-Quality-Mode).
 * - JSON, multipart (FormData) and binary (Blob) responses.
 */
export type { paths, components } from "@ims/shared-types";

export type ExecutionMode = "auto" | "local" | "cloud" | "private";
export type QualityMode = "fast" | "balanced" | "max_identity";

export interface Tokens {
  accessToken: string;
  refreshToken: string;
}

export interface ClientContext {
  orgId?: string | null;
  executionMode?: ExecutionMode | null;
  targetDeviceId?: string | null;
  qualityMode?: QualityMode | null;
}

export interface ClientOptions {
  /** e.g. http://localhost:8000 — the /api/v1 prefix is added by the client. */
  baseUrl: () => string;
  getTokens: () => Tokens | null;
  setTokens: (tokens: Tokens | null) => void;
  getContext?: () => ClientContext;
  /** Called when refresh fails; the app should sign the user out. */
  onAuthFailure?: () => void;
  fetchImpl?: typeof fetch;
  apiPrefix?: string;
}

export type Query = Record<string, string | number | boolean | null | undefined | (string | number)[]>;

export interface RequestOptions {
  query?: Query;
  body?: unknown;
  form?: FormData;
  /** Return the raw Blob instead of parsing JSON. */
  blob?: boolean;
  /** Skip auth header (login/register). */
  anonymous?: boolean;
  signal?: AbortSignal;
  headers?: Record<string, string>;
}

export class ApiError extends Error {
  readonly status: number;
  readonly detail: unknown;

  constructor(status: number, detail: unknown, message?: string) {
    super(message ?? ApiError.describe(detail, status));
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }

  /** Content-policy rejections from moderation: {error: "content_policy", reasons: [...], message}. */
  get policyReasons(): string[] | null {
    const d = this.detail as { error?: string; reasons?: string[] } | undefined;
    return d && typeof d === "object" && d.error === "content_policy" ? (d.reasons ?? []) : null;
  }

  get code(): string | null {
    const d = this.detail as { error?: string } | undefined;
    return d && typeof d === "object" && typeof d.error === "string" ? d.error : null;
  }

  static describe(detail: unknown, status: number): string {
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) {
      // FastAPI validation errors
      return detail
        .map((e: { loc?: unknown[]; msg?: string }) => `${(e.loc ?? []).slice(1).join(".") || "request"}: ${e.msg ?? "invalid"}`)
        .join("; ");
    }
    if (detail && typeof detail === "object") {
      const d = detail as { message?: string; error?: string };
      return d.message ?? d.error ?? `Request failed (${status})`;
    }
    return `Request failed (${status})`;
  }
}

export function buildQuery(query?: Query): string {
  if (!query) return "";
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(query)) {
    if (v === undefined || v === null || v === "") continue;
    if (Array.isArray(v)) v.forEach((x) => p.append(k, String(x)));
    else p.append(k, String(v));
  }
  const s = p.toString();
  return s ? `?${s}` : "";
}

export interface ApiClient {
  request<T = unknown>(method: string, path: string, opts?: RequestOptions): Promise<T>;
  get<T = unknown>(path: string, query?: Query, opts?: RequestOptions): Promise<T>;
  post<T = unknown>(path: string, body?: unknown, opts?: RequestOptions): Promise<T>;
  patch<T = unknown>(path: string, body?: unknown, opts?: RequestOptions): Promise<T>;
  put<T = unknown>(path: string, body?: unknown, opts?: RequestOptions): Promise<T>;
  del<T = unknown>(path: string, opts?: RequestOptions): Promise<T>;
  upload<T = unknown>(path: string, form: FormData, opts?: RequestOptions): Promise<T>;
  /** Absolute URL for a relative API path (used for signed file URLs and WebSockets). */
  url(pathOrUrl: string | null | undefined): string;
  refresh(): Promise<boolean>;
}

export function createApiClient(options: ClientOptions): ApiClient {
  const prefix = options.apiPrefix ?? "/api/v1";
  const doFetch = options.fetchImpl ?? ((...a: Parameters<typeof fetch>) => fetch(...a));
  let refreshing: Promise<boolean> | null = null;

  const base = () => options.baseUrl().replace(/\/+$/, "");

  const url = (p: string | null | undefined): string => {
    if (!p) return "";
    if (/^(https?:|blob:|data:)/.test(p)) return p;
    if (p.startsWith(prefix)) return `${base()}${p}`;
    return `${base()}${prefix}${p.startsWith("/") ? p : `/${p}`}`;
  };

  const headersFor = (opts: RequestOptions): Record<string, string> => {
    const h: Record<string, string> = { Accept: "application/json", ...(opts.headers ?? {}) };
    if (!opts.anonymous) {
      const t = options.getTokens();
      if (t?.accessToken) h.Authorization = `Bearer ${t.accessToken}`;
      const ctx = options.getContext?.() ?? {};
      if (ctx.orgId) h["X-Org-Id"] = ctx.orgId;
      if (ctx.executionMode) h["X-Execution-Mode"] = ctx.executionMode;
      if (ctx.targetDeviceId) h["X-Target-Device"] = ctx.targetDeviceId;
      if (ctx.qualityMode) h["X-Quality-Mode"] = ctx.qualityMode;
    }
    if (opts.body !== undefined && !opts.form) h["Content-Type"] = "application/json";
    return h;
  };

  const refresh = async (): Promise<boolean> => {
    const t = options.getTokens();
    if (!t?.refreshToken) return false;
    if (!refreshing) {
      refreshing = (async () => {
        try {
          const res = await doFetch(`${base()}${prefix}/auth/refresh`, {
            method: "POST",
            headers: { "Content-Type": "application/json", Accept: "application/json" },
            body: JSON.stringify({ refresh_token: t.refreshToken }),
          });
          if (!res.ok) return false;
          const data = (await res.json()) as { access_token: string; refresh_token: string };
          options.setTokens({ accessToken: data.access_token, refreshToken: data.refresh_token });
          return true;
        } catch {
          return false;
        } finally {
          // allow later refreshes once this one settles
          setTimeout(() => {
            refreshing = null;
          }, 0);
        }
      })();
    }
    return refreshing;
  };

  async function request<T>(method: string, path: string, opts: RequestOptions = {}, retried = false): Promise<T> {
    const res = await doFetch(url(path) + buildQuery(opts.query), {
      method,
      headers: headersFor(opts),
      body: opts.form ?? (opts.body !== undefined ? JSON.stringify(opts.body) : undefined),
      signal: opts.signal,
    });
    if (res.status === 401 && !opts.anonymous && !retried) {
      const ok = await refresh();
      if (ok) return request<T>(method, path, opts, true);
      options.setTokens(null);
      options.onAuthFailure?.();
    }
    if (!res.ok) {
      let detail: unknown = res.statusText;
      try {
        const j = (await res.json()) as { detail?: unknown };
        detail = j.detail ?? j;
      } catch {
        /* non-JSON error body */
      }
      throw new ApiError(res.status, detail);
    }
    if (opts.blob) return (await res.blob()) as T;
    if (res.status === 204) return undefined as T;
    const text = await res.text();
    return (text ? JSON.parse(text) : undefined) as T;
  }

  return {
    request,
    get: (p, query, o) => request("GET", p, { ...o, query }),
    post: (p, body, o) => request("POST", p, { ...o, body }),
    patch: (p, body, o) => request("PATCH", p, { ...o, body }),
    put: (p, body, o) => request("PUT", p, { ...o, body }),
    del: (p, o) => request("DELETE", p, o),
    upload: (p, form, o) => request("POST", p, { ...o, form }),
    url,
    refresh,
  };
}

/** WebSocket URL for real-time job/notification updates. */
export function websocketUrl(client: ApiClient, accessToken: string, orgId?: string | null): string {
  const http = client.url("/ws");
  const ws = http.replace(/^http/, "ws");
  return `${ws}?token=${encodeURIComponent(accessToken)}${orgId ? `&org_id=${encodeURIComponent(orgId)}` : ""}`;
}
