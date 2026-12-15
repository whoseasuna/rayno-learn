export type Json = Record<string, any>;

const STUDENT_TOKEN_KEY = "rayno_token";
const ADMIN_TOKEN_KEY = "rayno_admin_token";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export const tokens = {
  student: () => localStorage.getItem(STUDENT_TOKEN_KEY),
  setStudent: (token: string) => localStorage.setItem(STUDENT_TOKEN_KEY, token),
  clearStudent: () => localStorage.removeItem(STUDENT_TOKEN_KEY),
  admin: () => localStorage.getItem(ADMIN_TOKEN_KEY),
  setAdmin: (token: string) => localStorage.setItem(ADMIN_TOKEN_KEY, token),
  clearAdmin: () => localStorage.removeItem(ADMIN_TOKEN_KEY),
};

async function request<T>(path: string, options: RequestInit & { admin?: boolean } = {}): Promise<T> {
  const { admin, ...rest } = options;
  const token = admin ? tokens.admin() : tokens.student();
  const headers: Record<string, string> = {
    ...(rest.headers as Record<string, string>),
  };
  if (!(rest.body instanceof FormData)) headers["Content-Type"] = "application/json";
  if (token) headers.Authorization = `Bearer ${token}`;

  const response = await fetch(`/api/v1${path}`, { ...rest, headers });
  if (response.status === 401) {
    if (admin) tokens.clearAdmin();
    throw new ApiError(401, "Session expired. Please sign in again.");
  }
  const text = await response.text();
  const data = text ? JSON.parse(text) : null;
  if (!response.ok) {
    const detail = data?.detail;
    const message = Array.isArray(detail)
      ? detail.map((item: Json) => item.msg).join(", ")
      : detail || `Request failed (${response.status})`;
    throw new ApiError(response.status, message);
  }
  return data as T;
}

export const api = {
  get: <T = Json>(path: string) => request<T>(path),
  post: <T = Json>(path: string, body?: Json) =>
    request<T>(path, { method: "POST", body: body ? JSON.stringify(body) : undefined }),
  patch: <T = Json>(path: string, body?: Json) =>
    request<T>(path, { method: "PATCH", body: body ? JSON.stringify(body) : undefined }),
  del: <T = Json>(path: string) => request<T>(path, { method: "DELETE" }),
  upload: <T = Json>(path: string, form: FormData) =>
    request<T>(path, { method: "POST", body: form }),
};

export const adminApi = {
  get: <T = Json>(path: string) => request<T>(path, { admin: true }),
  post: <T = Json>(path: string, body?: Json) =>
    request<T>(path, { method: "POST", admin: true, body: body ? JSON.stringify(body) : undefined }),
  patch: <T = Json>(path: string, body?: Json) =>
    request<T>(path, { method: "PATCH", admin: true, body: body ? JSON.stringify(body) : undefined }),
  upload: <T = Json>(path: string, form: FormData) =>
    request<T>(path, { method: "POST", admin: true, body: form }),
};

export function formatSeconds(total?: number | null): string {
  if (total == null) return "--:--";
  const seconds = Math.max(0, Math.floor(total));
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  const rest = seconds % 60;
  const pad = (value: number) => String(value).padStart(2, "0");
  return hours > 0 ? `${pad(hours)}:${pad(minutes)}:${pad(rest)}` : `${pad(minutes)}:${pad(rest)}`;
}

export function formatDuration(total?: number | null): string {
  if (!total) return "0m";
  const minutes = Math.round(total / 60);
  if (minutes < 60) return `${minutes}m`;
  const hours = Math.floor(minutes / 60);
  return `${hours}h ${minutes % 60}m`;
}

export function money(cents: number, currency = "INR"): string {
  const symbol = currency === "INR" ? "₹" : currency === "USD" ? "$" : "";
  return `${symbol}${(cents / 100).toLocaleString()}`;
}

export function dayLabel(iso?: string | null): string {
  if (!iso) return "";
  const date = new Date(iso);
  return date.toLocaleDateString(undefined, { day: "numeric", month: "short" });
}
