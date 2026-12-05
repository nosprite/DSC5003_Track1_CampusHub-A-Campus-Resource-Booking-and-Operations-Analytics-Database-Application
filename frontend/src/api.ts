export type Role = "student" | "admin";
export interface User {
  id: number;
  email: string;
  name: string;
  role: Role;
}
export type ResourceKind = "study_room" | "meeting_room" | "equipment";
export interface Resource {
  id: number;
  name: string;
  kind: ResourceKind;
  location: string;
  capacity: number;
  description: string;
  status: string;
  version: number;
}
export interface Booking {
  id: number;
  resource_id: number;
  user_id: number;
  start_at: string;
  end_at: string;
  status: string;
  version: number;
  resource?: Resource;
  resource_name?: string;
  location?: string;
  kind?: ResourceKind;
}
export interface Waitlist {
  id: number;
  resource_id: number;
  start_at: string;
  end_at: string;
  status: string;
  position?: number;
  resource_name?: string;
}
export interface Notification {
  id: number;
  title?: string;
  kind?: string;
  message?: string;
  body?: string;
  read_at?: string | null;
  is_read?: boolean;
  created_at: string;
}
export interface AgentReply {
  reply: string;
  operation_id?: number;
  result?: unknown;
  action?: string;
  mode?: string;
  trace?: unknown;
}
export interface Operation {
  id: number;
  action?: string;
  status?: string;
  created_at?: string;
  rolled_back?: boolean;
  rollback_supported?: boolean;
  reversible?: boolean;
  result?: unknown;
  error?: string;
}
export interface Analytics {
  summary: Record<string, number>;
  daily: Record<string, unknown>[];
  by_kind: Record<string, unknown>[];
  popular: Record<string, unknown>[];
  hourly: Record<string, unknown>[];
}
export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}
export const API_BASE = import.meta.env.VITE_API_BASE || "/api";
let accessToken = sessionStorage.getItem("campushub_token") || "";
export function setToken(token: string) {
  accessToken = token;
  token
    ? sessionStorage.setItem("campushub_token", token)
    : sessionStorage.removeItem("campushub_token");
}
export function getToken() {
  return accessToken;
}
export async function request<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers: {
        "Content-Type": "application/json",
        ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
        ...init.headers,
      },
    });
  } catch {
    throw new ApiError("暂时无法连接服务，请确认后端已启动后重试。", 0);
  }
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    const detail = body.detail ?? body.message;
    const message =
      typeof detail === "string"
        ? detail
        : Array.isArray(detail)
          ? detail.map((v: { msg: string }) => v.msg).join("；")
          : detail?.message || "操作未成功，请稍后重试。";
    if (response.status === 401)
      window.dispatchEvent(new Event("campushub:unauthorized"));
    throw new ApiError(message, response.status);
  }
  return response.status === 204 ? (undefined as T) : response.json();
}
export function post<T>(path: string, body: unknown = {}) {
  return request<T>(path, { method: "POST", body: JSON.stringify(body) });
}
export function patch<T>(path: string, body: unknown = {}) {
  return request<T>(path, { method: "PATCH", body: JSON.stringify(body) });
}
export function list<T>(value: T[] | { items: T[] }): T[] {
  return Array.isArray(value) ? value : value.items;
}
export function formatDate(value: string) {
  return new Intl.DateTimeFormat("zh-CN", {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(new Date(value));
}
export function localInput(date = new Date()) {
  const d = new Date(date.getTime() - date.getTimezoneOffset() * 60000);
  return d.toISOString().slice(0, 16);
}
export function dateInterval(
  start: string,
  end: string,
): { start_at: string; end_at: string } {
  if (
    !start ||
    !end ||
    Number.isNaN(Date.parse(start)) ||
    Number.isNaN(Date.parse(end))
  )
    throw new Error("请选择完整有效的开始与结束时间。");
  if (new Date(start) <= new Date())
    throw new Error("开始时间必须晚于当前时间。");
  if (new Date(end) <= new Date(start))
    throw new Error("结束时间必须晚于开始时间。");
  return {
    start_at: new Date(start).toISOString(),
    end_at: new Date(end).toISOString(),
  };
}
export const kindLabels: Record<ResourceKind, string> = {
  study_room: "自习室",
  meeting_room: "会议室",
  equipment: "共享设备",
};
