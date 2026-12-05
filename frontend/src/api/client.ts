import { HTTP_ERRORS, NETWORK_ERROR, UNKNOWN_ERROR } from "../i18n/fa";
import { tokens } from "./tokens";

const BASE = "/api/v1";

export class ApiError extends Error {
  status: number;
  code: string;
  fieldErrors: Record<string, string>;
  constructor(status: number, code: string, message: string, fieldErrors: Record<string, string> = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.fieldErrors = fieldErrors;
  }
}

type Json = Record<string, unknown> | unknown[];
export interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: Json;
  query?: Record<string, string | number | boolean | null | undefined>;
  /** برای endpointهای ورود/نوسازی که نباید توکن بفرستند یا دوباره نوسازی شوند */
  skipAuth?: boolean;
}

let onUnauthorized: (() => void) | null = null;
export function setUnauthorizedHandler(fn: (() => void) | null) {
  onUnauthorized = fn;
}

function buildUrl(path: string, query?: RequestOptions["query"]) {
  const qs = new URLSearchParams();
  Object.entries(query ?? {}).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== "") qs.set(k, String(v));
  });
  const s = qs.toString();
  return `${BASE}${path}${s ? `?${s}` : ""}`;
}

/** خطای سرور {code, message} یا خطای اعتبارسنجی FastAPI → ApiError فارسی */
export async function toApiError(res: Response): Promise<ApiError> {
  let data: any = null;
  try {
    data = await res.json();
  } catch {
    /* بدنه JSON نیست */
  }
  const fieldErrors: Record<string, string> = {};
  if (Array.isArray(data?.detail)) {
    for (const item of data.detail) {
      const field = Array.isArray(item.loc) ? String(item.loc[item.loc.length - 1]) : "";
      if (field) fieldErrors[field] = typeof item.msg === "string" ? item.msg : HTTP_ERRORS[422];
    }
  }
  if (Array.isArray(data?.details)) {
    for (const d of data.details) {
      if (d && typeof d.field === "string" && d.field) fieldErrors[d.field.split(".").pop() as string] = String(d.message ?? HTTP_ERRORS[422]);
    }
  }
  const serverMessage =
    typeof data?.message === "string" ? data.message : typeof data?.detail === "string" ? data.detail : null;
  const message = serverMessage ?? HTTP_ERRORS[res.status] ?? UNKNOWN_ERROR;
  return new ApiError(res.status, typeof data?.code === "string" ? data.code : `http_${res.status}`, message, fieldErrors);
}

async function rawFetch(path: string, opts: RequestOptions, withAuth: boolean): Promise<Response> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (opts.body !== undefined) headers["Content-Type"] = "application/json";
  const access = tokens.getAccess();
  if (withAuth && access) headers.Authorization = `Bearer ${access}`;
  try {
    return await fetch(buildUrl(path, opts.query), {
      method: opts.method ?? "GET",
      headers,
      body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
    });
  } catch {
    throw new ApiError(0, "network_error", NETWORK_ERROR);
  }
}

let refreshing: Promise<boolean> | null = null;

/** نوسازی توکن؛ هم‌زمان فقط یک درخواست refresh ارسال می‌شود. */
export function refreshSession(): Promise<boolean> {
  if (refreshing) return refreshing;
  const refresh = tokens.getRefresh();
  if (!refresh) return Promise.resolve(false);
  refreshing = (async () => {
    try {
      const res = await rawFetch("/auth/refresh", { method: "POST", body: { refresh_token: refresh } }, false);
      if (!res.ok) return false;
      const data = await res.json();
      tokens.set(data.access_token, data.refresh_token);
      return true;
    } catch {
      return false;
    } finally {
      refreshing = null;
    }
  })();
  return refreshing;
}

export async function api<T = unknown>(path: string, opts: RequestOptions = {}): Promise<T> {
  let res = await rawFetch(path, opts, !opts.skipAuth);
  if (res.status === 401 && !opts.skipAuth) {
    if (await refreshSession()) {
      res = await rawFetch(path, opts, true);
    }
    if (res.status === 401) {
      tokens.clear();
      onUnauthorized?.();
    }
  }
  if (!res.ok) throw await toApiError(res);
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export function errorMessage(e: unknown): string {
  if (e instanceof ApiError) return e.message;
  return UNKNOWN_ERROR;
}

/** دانلود فایل (Excel/CSV) با همان احراز هویت؛ خطای سرور به ApiError فارسی تبدیل می‌شود. */
export async function downloadFile(path: string, query: RequestOptions["query"], fallbackName: string): Promise<void> {
  const opts: RequestOptions = { query };
  let res = await rawFetch(path, opts, true);
  if (res.status === 401 && (await refreshSession())) res = await rawFetch(path, opts, true);
  if (!res.ok) throw await toApiError(res);
  const blob = await res.blob();
  const match = /filename="?([^";]+)"?/.exec(res.headers.get("Content-Disposition") ?? "");
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = match?.[1] ?? fallbackName;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
