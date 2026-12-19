import type {
  Acceptance,
  AuditPage,
  AuditVerification,
  AuthStatus,
  AuthUser,
  BackupSchedule,
  DataPage,
  DiskGuard,
  Dump,
  Fingerprint,
  HealthSnapshot,
  Job,
  LogPayload,
  MonitorAlertsResponse,
  MonitorAlert,
  MonitorCollectionStatus,
  MonitorConnectionsResponse,
  MonitorHistoryResponse,
  MonitorInvalidObjectsResponse,
  MonitorLongQueriesResponse,
  MonitorOverview,
  MonitorResourcesResponse,
  MonitorSessionsResponse,
  MonitorSettingsResponse,
  MonitorTablespacesResponse,
  PingResult,
  QueryHistory,
  RestoreLog,
  RetentionApply,
  RetentionPreview,
  SchedulePayload,
  SchedulerState,
  SettingsInfo,
  SqlResult,
  Status,
  TableDetail,
  TableInfo,
} from "./types";

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, {
    ...init,
    credentials: "same-origin",
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
  });
  const text = await response.text();
  let body: unknown = null;
  try {
    body = text ? JSON.parse(text) : null;
  } catch {
    body = text;
  }
  if (!response.ok) {
    const basePath = path.split("?")[0];
    if (
      response.status === 401 &&
      basePath !== "/auth/login" &&
      basePath !== "/auth/me" &&
      basePath !== "/auth/status"
    ) {
      window.dispatchEvent(new Event("studio:unauthorized"));
    }
    const detail =
      body && typeof body === "object" && "detail" in body
        ? (body as { detail: unknown }).detail
        : response.statusText;
    const message = Array.isArray(detail)
      ? detail.map((item) => (item as { msg?: string }).msg ?? JSON.stringify(item)).join("; ")
      : String(detail);
    throw new ApiError(message, response.status);
  }
  return body as T;
}

export const api = {
  authStatus: () => request<AuthStatus>("/auth/status"),
  login: (username: string, password: string) =>
    request<AuthUser>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    }),
  logout: () => request<{ ok: boolean }>("/auth/logout", { method: "POST", body: "{}" }),
  me: () => request<AuthUser>("/auth/me"),

  status: () => request<Status>("/status"),
  health: (force = false) => request<HealthSnapshot>(`/health${force ? "?force=true" : ""}`),
  fingerprint: (force = false) =>
    request<Fingerprint>(`/fingerprint${force ? "?force=true" : ""}`),
  audit: (limit = 20) => request<AuditPage>(`/audit?limit=${limit}`),
  auditQuery: (params: {
    limit?: number;
    offset?: number;
    action?: string;
    status?: string;
    since?: string;
  } = {}) => {
    const search = new URLSearchParams();
    if (params.limit !== undefined) search.set("limit", String(params.limit));
    if (params.offset !== undefined) search.set("offset", String(params.offset));
    if (params.action) search.set("action", params.action);
    if (params.status) search.set("status", params.status);
    if (params.since) search.set("since", params.since);
    return request<AuditPage>(`/audit?${search.toString()}`);
  },
  auditVerify: () => request<AuditVerification>("/audit/verify"),
  auditKey: () =>
    request<{
      key_id: string;
      fingerprint: string;
      algorithm: string;
      public_pem: string;
      signed_from: number | null;
      created_at: string;
      signing_available: boolean;
      signing_error: string | null;
    }>("/audit/key"),
  auditExportUrl: () => "/api/audit/export",

  acceptance: () => request<Acceptance>("/acceptance"),
  schemaTables: () => request<{ tables: TableInfo[] }>("/schema/tables"),
  schemaTable: (table: string) =>
    request<TableDetail>(`/schema/tables/${encodeURIComponent(table)}`),
  data: (table: string, params: { page: number; pageSize: number; orderBy?: string; orderDir?: string }) => {
    const search = new URLSearchParams({
      page: String(params.page),
      page_size: String(params.pageSize),
      order_dir: params.orderDir ?? "asc",
    });
    if (params.orderBy) search.set("order_by", params.orderBy);
    return request<DataPage>(`/data/${encodeURIComponent(table)}?${search.toString()}`);
  },
  runSql: (sql: string, maxRows: number) =>
    request<SqlResult>("/sql", {
      method: "POST",
      body: JSON.stringify({ sql, max_rows: maxRows }),
    }),
  history: (limit = 20) => request<{ queries: QueryHistory[] }>(`/sql/history?limit=${limit}`),
  jobs: (limit = 20) => request<{ jobs: Job[] }>(`/jobs?limit=${limit}`),
  job: (id: string) => request<{ job: Job }>(`/jobs/${id}`),
  cancelJob: (id: string) => request<{ job: Job }>(`/jobs/${id}/cancel`, { method: "POST" }),
  runAction: (action: string, confirm?: string) =>
    request<{ job: Job }>(`/ops/${action}`, {
      method: "POST",
      body: JSON.stringify(confirm ? { confirm } : {}),
    }),
  runTests: (mode: "safe" | "full", confirm?: string) =>
    request<{ job: Job }>("/tests/run", {
      method: "POST",
      body: JSON.stringify({ mode, confirm }),
    }),
  backups: () => request<{ dumps: Dump[]; restore_logs: RestoreLog[] }>("/backups"),
  backupSchedules: () =>
    request<{
      schedules: BackupSchedule[];
      scheduler: SchedulerState;
      disk: DiskGuard;
    }>("/backups/schedules"),
  createBackupSchedule: (payload: SchedulePayload) =>
    request<{ schedule: BackupSchedule; scheduler: SchedulerState }>(
      "/backups/schedules",
      { method: "POST", body: JSON.stringify(payload) },
    ),
  updateBackupSchedule: (id: number, payload: SchedulePayload) =>
    request<{ schedule: BackupSchedule; scheduler: SchedulerState }>(
      `/backups/schedules/${id}`,
      { method: "PUT", body: JSON.stringify(payload) },
    ),
  deleteBackupSchedule: (id: number) =>
    request<{ deleted: number; scheduler: SchedulerState }>(
      `/backups/schedules/${id}`,
      { method: "DELETE" },
    ),
  runScheduledBackup: (id: number) =>
    request<{ job: Job; schedule: BackupSchedule; scheduler: SchedulerState }>(
      `/backups/schedules/${id}/run`,
      { method: "POST" },
    ),
  skipScheduledBackup: (id: number) =>
    request<{ schedule: BackupSchedule; scheduler: SchedulerState }>(
      `/backups/schedules/${id}/skip`,
      { method: "POST" },
    ),
  retentionPreview: (keep: number, historyKeep?: number | null) =>
    request<{ retention: RetentionPreview }>("/backups/retention/preview", {
      method: "POST",
      body: JSON.stringify({ keep, history_keep: historyKeep ?? null }),
    }),
  retentionApply: (keep: number, historyKeep?: number | null) =>
    request<{ retention: RetentionApply }>("/backups/retention/apply", {
      method: "POST",
      body: JSON.stringify({
        keep,
        history_keep: historyKeep ?? null,
        confirm: "PRUNE",
      }),
    }),
  runBackup: () => request<{ job: Job }>("/backups/run", { method: "POST" }),
  restore: (dump: string | undefined, confirm: string) =>
    request<{ job: Job }>("/backups/restore", {
      method: "POST",
      body: JSON.stringify({ dump, confirm }),
    }),
  restoreLog: (name: string, tail = 300) =>
    request<LogPayload>(`/backups/logs?name=${encodeURIComponent(name)}&tail=${tail}`),
  logs: (source: string, tail: number, name?: string) => {
    const search = new URLSearchParams({ source, tail: String(tail) });
    if (name) search.set("name", name);
    return request<LogPayload>(`/logs?${search.toString()}`);
  },
  settings: () => request<SettingsInfo>("/settings"),
  testConnection: () =>
    request<PingResult>("/settings/test-connection", { method: "POST" }),

  // Database Observability Center
  monitorOverview: () => request<MonitorOverview>("/monitoring/overview"),
  monitorTablespaces: () => request<MonitorTablespacesResponse>("/monitoring/tablespaces"),
  monitorResources: () => request<MonitorResourcesResponse>("/monitoring/resources"),
  monitorSessions: (params: Record<string, string | number | boolean | undefined> = {}) => {
    const search = new URLSearchParams();
    for (const [key, value] of Object.entries(params)) {
      if (value !== undefined && value !== "") search.set(key, String(value));
    }
    const suffix = search.toString();
    return request<MonitorSessionsResponse>(`/monitoring/sessions${suffix ? `?${suffix}` : ""}`);
  },
  monitorSession: (sid: number, serial?: number) =>
    request<{ session: Record<string, unknown>; collected_at: string | null; stale: boolean }>(
      `/monitoring/sessions/${sid}${serial !== undefined ? `?serial=${serial}` : ""}`,
    ),
  monitorInvalidObjects: (params: Record<string, string | number | undefined> = {}) => {
    const search = new URLSearchParams();
    for (const [key, value] of Object.entries(params)) {
      if (value !== undefined && value !== "") search.set(key, String(value));
    }
    const suffix = search.toString();
    return request<MonitorInvalidObjectsResponse>(`/monitoring/invalid-objects${suffix ? `?${suffix}` : ""}`);
  },
  monitorLongQueries: (params: Record<string, string | number | undefined> = {}) => {
    const search = new URLSearchParams();
    for (const [key, value] of Object.entries(params)) {
      if (value !== undefined && value !== "") search.set(key, String(value));
    }
    const suffix = search.toString();
    return request<MonitorLongQueriesResponse>(`/monitoring/long-queries${suffix ? `?${suffix}` : ""}`);
  },
  monitorConnections: () => request<MonitorConnectionsResponse>("/monitoring/connections"),
  monitorAlerts: (params: Record<string, string | number | undefined> = {}) => {
    const search = new URLSearchParams();
    for (const [key, value] of Object.entries(params)) {
      if (value !== undefined && value !== "") search.set(key, String(value));
    }
    const suffix = search.toString();
    return request<MonitorAlertsResponse>(`/monitoring/alerts${suffix ? `?${suffix}` : ""}`);
  },
  monitorAlert: (id: number) => request<MonitorAlert>(`/monitoring/alerts/${id}`),
  monitorAcknowledgeAlert: (id: number) =>
    request<MonitorAlert>(`/monitoring/alerts/${id}/acknowledge`, { method: "POST", body: "{}" }),
  monitorCollectionStatus: () => request<MonitorCollectionStatus>("/monitoring/collection-status"),
  monitorHistory: (module: string, metric?: string, since?: string, limit = 1000) => {
    const search = new URLSearchParams({ module, limit: String(limit) });
    if (metric) search.set("metric", metric);
    if (since) search.set("since", since);
    return request<MonitorHistoryResponse>(`/monitoring/history?${search.toString()}`);
  },
  monitorSettings: () => request<MonitorSettingsResponse>("/monitoring/settings"),
  monitorPatchSettings: (patch: { intervals?: Record<string, number>; thresholds?: Record<string, number>; retention_days?: number }) =>
    request<{ values: Record<string, number> }>("/monitoring/settings", {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),
};
