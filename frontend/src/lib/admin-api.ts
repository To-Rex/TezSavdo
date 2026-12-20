import { API } from "./api";

export type ApiUserType =
  | "USER"
  | "SUPERADMIN"
  | "ADMIN"
  | "MANAGER"
  | "SUPERVISOR"
  | "AGENT"
  | "DELIVERER"
  | "VENDOR_AGENT"
  | "CLIENT"
  | "DEALER"
  | "FACTORY"
  | "CEO"
  | "FINANCIST"
  | "WAREHOUSE"
  | "SALESMAN"
  | "CASHIER"
  | "HR"
  | "MARKETING"
  | "EXTERNAL_SELLER"
  | "MERCHANDISER";
export type ApiUserStatus = "ACTIVE" | "INACTIVE" | "PENDING" | "BLOCKED";

export type ApiBranch = {
  id: number;
  name: string;
  company_id: number;
  created_at: string;
};

export type ApiCompany = {
  id: number;
  name: string;
  inn: string;
  base_url: string;
  asl_belgi_token: string;
  created_at?: string;
  branches?: ApiBranch[];
};

export type ApiSecurityKey = {
  id: number;
  key: string;
  company_id: number;
};

export type ApiUser = {
  id: number;
  username: string;
  email: string;
  first_name: string;
  last_name: string;
  phone_number: string;
  photo: string | null;
  user_type: ApiUserType;
  company_id: number | null;
  company_rel: ApiCompany | null;
  manager: {
    id: number;
    username: string;
    email: string;
    first_name: string;
    last_name: string;
    phone_number: string;
    photo: string | null;
    user_type: string;
    company_rel: ApiCompany | null;
    created_at: string;
  } | null;
  manager_id: number | null;
  branch_id: number | null;
  branch_rel: ApiBranch | null;
  user_1c_id: number | null;
  user_1c_login: string | null;
  user_1c_password: string | null;
  created_at: string;
  user_status: ApiUserStatus;
};

export type ApiNotification = {
  id: number;
  company_id: number;
  user_1c_id: number;
  created_at: string;
  title: string;
  message: string;
  status: {
    id: number;
    is_read: boolean;
    read_at: string | null;
  } | null;
  author: string;
};

export type ApiApp = {
  id: number;
  name: string;
  tag: string;
  created_at: string;
};

export type ApiAppVersion = {
  id: number;
  version: string;
  build_number: number;
  force_update: boolean;
  update_url: string;
  message: string;
  title: string;
  app_id: number;
  created_at: string;
};

export type ApiDevice = {
  id: number;
  name: string;
  device_uuid: string;
  platform: string | null;
  model: string | null;
  os_version: string | null;
  app_version: string | null;
  is_active: boolean;
  last_seen: string | null;
  user_id: number;
  created_at: string;
};

export type ApiWorkingSession = {
  id: number;
  session: string;
  device_name: string;
  app: string;
  is_testing: boolean;
  created_at: string;
};

const MAIN_AUTH_KEY = "distr.admin.auth";

type StoredSession = {
  access_token: string;
  expires_in: string;
  user_id: number;
};

export function getAdminToken(): string | null {
  try {
    const raw = localStorage.getItem(MAIN_AUTH_KEY);
    if (!raw) return null;
    const session: StoredSession = JSON.parse(raw);
    return session.access_token || null;
  } catch {
    return null;
  }
}

export class AdminApiError extends Error {
  status: number;
  raw?: unknown;

  constructor(message: string, status: number, raw?: unknown) {
    super(message);
    this.name = "AdminApiError";
    this.status = status;
    this.raw = raw;
  }
}

function parseApiError(text: string, status: number, fallbackPrefix = "API xatoligi"): AdminApiError {
  const fallback = `${fallbackPrefix}: ${status}`;
  const trimmed = text.trim();
  if (!trimmed) {
    return new AdminApiError(fallback, status);
  }

  try {
    const parsed = JSON.parse(trimmed);
    if (typeof parsed === "string" && parsed.trim()) {
      return new AdminApiError(parsed.trim(), status, parsed);
    }
    if (parsed && typeof parsed === "object") {
      const detail = (parsed as Record<string, unknown>).detail;
      if (typeof detail === "string" && detail.trim()) {
        return new AdminApiError(detail.trim(), status, parsed);
      }
      if (Array.isArray(detail) && detail.length > 0) {
        const parts = detail
          .map((item) => {
            if (typeof item === "string") return item;
            if (item && typeof item === "object") {
              const rec = item as Record<string, unknown>;
              const loc = Array.isArray(rec.loc)
                ? rec.loc.filter((seg) => seg !== "body").join(".")
                : "";
              const msg = typeof rec.msg === "string" ? rec.msg : "";
              return loc && msg ? `${loc}: ${msg}` : msg || loc;
            }
            return "";
          })
          .filter(Boolean);
        if (parts.length > 0) {
          return new AdminApiError(parts.join("; "), status, parsed);
        }
      }
      const message =
        (parsed as Record<string, unknown>).message ??
        (parsed as Record<string, unknown>).error;
      if (typeof message === "string" && message.trim()) {
        return new AdminApiError(message.trim(), status, parsed);
      }
    }
  } catch {
    // Plain-text error body
  }

  return new AdminApiError(trimmed, status);
}

async function adminFetch<T>(url: string, options?: RequestInit): Promise<T> {
  const token = getAdminToken();
  const headers: Record<string, string> = {
    Accept: "application/json",
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  };

  if (options?.body && !(options.body instanceof FormData)) {
    headers["Content-Type"] = "application/json";
  }

  const res = await fetch(url, {
    ...options,
    headers: { ...headers, ...((options?.headers as Record<string, string>) || {}) },
  });

  if (!res.ok) {
    const text = await res.text().catch(() => "");
    throw parseApiError(text, res.status);
  }

  if (res.status === 204) return null as unknown as T;
  return res.json();
}

export async function fetchUsers(userType?: string): Promise<ApiUser[]> {
  const url = userType ? `${API.userManager}?user_type=${userType}` : API.userManager;
  return adminFetch<ApiUser[]>(url);
}

export async function fetchUser(userId: number): Promise<ApiUser> {
  return adminFetch<ApiUser>(API.userManagerById(userId));
}

export type CreateUserPayload = {
  username: string;
  password: string;
  email?: string;
  first_name?: string;
  last_name?: string;
  phone_number?: string;
  photo?: string;
  user_type?: ApiUserType;
  company_id?: number;
  manager_id?: number;
  branch_id?: number;
  user_1c_id?: number;
  user_1c_login?: string;
  user_1c_password?: string;
};

export async function createUser(data: CreateUserPayload): Promise<ApiUser> {
  return adminFetch<ApiUser>(API.userManagerCreate, {
    method: "POST",
    body: JSON.stringify(data),
  });
}

export type UpdateUserPayload = {
  username?: string;
  password?: string;
  email?: string;
  first_name?: string;
  last_name?: string;
  phone_number?: string;
  photo?: string;
  user_type?: ApiUserType;
  user_status?: ApiUserStatus;
  company_id?: number;
  manager_id?: number;
  branch_id?: number;
  user_1c_id?: number;
  user_1c_login?: string;
  user_1c_password?: string;
};

export async function updateUser(userId: number, data: UpdateUserPayload): Promise<ApiUser> {
  return adminFetch<ApiUser>(API.userManagerById(userId), {
    method: "PATCH",
    body: JSON.stringify(data),
  });
}

export async function deleteUser(userId: number): Promise<void> {
  return adminFetch<void>(API.userManagerById(userId), { method: "DELETE" });
}

export async function fetchCompanies(skip?: number, limit?: number): Promise<ApiCompany[]> {
  const params = new URLSearchParams();
  if (skip !== undefined) params.set("skip", String(skip));
  if (limit !== undefined) params.set("limit", String(limit));
  const qs = params.toString();
  return adminFetch<ApiCompany[]>(qs ? `${API.companies}?${qs}` : API.companies);
}

export async function fetchCompany(companyId: number): Promise<ApiCompany> {
  return adminFetch<ApiCompany>(API.companyById(companyId));
}

export type ActivityItem = {
  id: number;
  action: string;
  message: string;
  created_at: string;
};

export type ActivityResponse = {
  success: boolean;
  data: ActivityItem[];
};

export async function fetchActivity(lang: string): Promise<ActivityItem[]> {
  const res = await adminFetch<ActivityResponse>(API.activity(lang));
  return res.data;
}

export type CreateCompanyPayload = {
  name: string;
  inn?: string;
  base_url?: string;
  asl_belgi_token?: string;
};

export async function createCompany(data: CreateCompanyPayload): Promise<ApiCompany> {
  return adminFetch<ApiCompany>(API.companies, {
    method: "POST",
    body: JSON.stringify(data),
  });
}

export type UpdateCompanyPayload = {
  name?: string;
  inn?: string;
  base_url?: string;
  asl_belgi_token?: string;
};

export async function updateCompany(
  companyId: number,
  data: UpdateCompanyPayload,
): Promise<ApiCompany> {
  return adminFetch<ApiCompany>(API.companyById(companyId), {
    method: "PUT",
    body: JSON.stringify(data),
  });
}

export async function deleteCompany(companyId: number): Promise<void> {
  return adminFetch<void>(API.companyById(companyId), { method: "DELETE" });
}

export type CreateBranchPayload = {
  name: string;
  company_id: number;
};

export async function fetchBranches(skip?: number, limit?: number): Promise<ApiBranch[]> {
  const params = new URLSearchParams();
  if (skip !== undefined) params.set("skip", String(skip));
  if (limit !== undefined) params.set("limit", String(limit));
  const qs = params.toString();
  return adminFetch<ApiBranch[]>(qs ? `${API.branches}?${qs}` : API.branches);
}

export async function createBranch(data: CreateBranchPayload): Promise<ApiBranch> {
  return adminFetch<ApiBranch>(API.branches, {
    method: "POST",
    body: JSON.stringify(data),
  });
}

export async function updateBranch(
  branchId: number,
  data: { name?: string; company_id?: number },
): Promise<ApiBranch> {
  return adminFetch<ApiBranch>(API.branchById(branchId), {
    method: "PUT",
    body: JSON.stringify(data),
  });
}

export async function deleteBranch(branchId: number): Promise<void> {
  return adminFetch<void>(API.branchById(branchId), { method: "DELETE" });
}

export async function fetchSecurityKeys(companyId: number): Promise<ApiSecurityKey[]> {
  return adminFetch<ApiSecurityKey[]>(API.companySecurityKeys(companyId));
}

export type CreateSecurityKeyPayload = {
  key: string;
  company_id: number;
};

export async function createSecurityKey(
  companyId: number,
  data: CreateSecurityKeyPayload,
): Promise<ApiSecurityKey> {
  return adminFetch<ApiSecurityKey>(API.companySecurityKeys(companyId), {
    method: "POST",
    body: JSON.stringify(data),
  });
}

export async function updateSecurityKey(
  keyId: number,
  data: { key?: string },
): Promise<ApiSecurityKey> {
  return adminFetch<ApiSecurityKey>(API.securityKeyById(keyId), {
    method: "PUT",
    body: JSON.stringify(data),
  });
}

export async function deleteSecurityKey(keyId: number): Promise<void> {
  return adminFetch<void>(API.securityKeyById(keyId), { method: "DELETE" });
}

export async function fetchNotifications(
  companyId?: number,
  user1cId?: number,
): Promise<ApiNotification[]> {
  const params = new URLSearchParams();
  if (companyId !== undefined) params.set("company_id", String(companyId));
  if (user1cId !== undefined) params.set("user_1c_id", String(user1cId));
  const qs = params.toString();
  return adminFetch<ApiNotification[]>(qs ? `${API.notifications}?${qs}` : API.notifications);
}

export type CreateNotificationPayload = {
  title: string;
  message?: string;
  date?: string;
  author?: string;
  user_type?: string;
  user_1c_id?: number;
  company_id?: number;
  security_key?: string;
};

export async function createNotification(
  data: CreateNotificationPayload,
): Promise<ApiNotification> {
  return adminFetch<ApiNotification>(API.notificationsCreate, {
    method: "POST",
    body: JSON.stringify(data),
  });
}

export async function fetchNotificationById(notificationId: number): Promise<ApiNotification> {
  return adminFetch<ApiNotification>(API.notificationById(notificationId));
}

export async function deleteNotification(notificationId: number): Promise<void> {
  return adminFetch<void>(API.notificationById(notificationId), { method: "DELETE" });
}

export async function markNotificationRead(notificationId: number): Promise<{
  id: number;
  is_read: boolean;
  read_at: string;
  notification_id: number;
  user_id: number;
}> {
  return adminFetch(API.notificationRead(notificationId), { method: "POST" });
}

export async function markNotificationsReadMultiple(ids: number[]): Promise<{ message: string }> {
  return adminFetch(API.notificationsReadMultiple, {
    method: "POST",
    body: JSON.stringify(ids),
  });
}

export async function fetchUnreadCount(): Promise<{ unread_count: number }> {
  return adminFetch(API.notificationsUnreadCount);
}

export async function fetchApps(): Promise<ApiApp[]> {
  return adminFetch<ApiApp[]>(API.apps);
}

export async function fetchApp(appId: number): Promise<ApiApp> {
  return adminFetch<ApiApp>(API.appById(appId));
}

export type CreateAppPayload = {
  name: string;
  tag: string;
};

export async function createApp(data: CreateAppPayload): Promise<ApiApp> {
  return adminFetch<ApiApp>(API.apps, {
    method: "POST",
    body: JSON.stringify(data),
  });
}

export async function updateApp(appId: number, data: { name?: string }): Promise<ApiApp> {
  return adminFetch<ApiApp>(API.appById(appId), {
    method: "PUT",
    body: JSON.stringify(data),
  });
}

export async function deleteApp(appId: number): Promise<void> {
  return adminFetch<void>(API.appById(appId), { method: "DELETE" });
}

export async function fetchAppVersions(appId: number): Promise<ApiAppVersion[]> {
  return adminFetch<ApiAppVersion[]>(API.appVersions(appId));
}

export type CreateVersionPayload = {
  version: string;
  build_number: number;
  force_update: boolean;
  update_url?: string;
  message?: string;
  title?: string;
  app_id: number;
};

export async function createVersion(
  appId: number,
  data: CreateVersionPayload,
): Promise<ApiAppVersion> {
  return adminFetch<ApiAppVersion>(API.appVersions(appId), {
    method: "POST",
    body: JSON.stringify(data),
  });
}

export async function updateVersion(
  versionId: number,
  data: {
    version?: string;
    build_number: number;
    force_update: boolean;
    update_url?: string;
    message?: string;
    title?: string;
  },
): Promise<ApiAppVersion> {
  return adminFetch<ApiAppVersion>(API.versionById(versionId), {
    method: "PUT",
    body: JSON.stringify(data),
  });
}

export async function deleteVersion(versionId: number): Promise<void> {
  return adminFetch<void>(API.versionById(versionId), { method: "DELETE" });
}

export async function fetchLatestVersion(appType: string): Promise<ApiAppVersion> {
  return adminFetch<ApiAppVersion>(API.latestVersion(appType));
}

export async function uploadApk(
  file: File,
): Promise<{ filename: string; url: string; size: number }> {
  const token = getAdminToken();
  const formData = new FormData();
  formData.append("file", file);

  const headers: Record<string, string> = {};
  if (token) headers["Authorization"] = `Bearer ${token}`;

  const res = await fetch(API.uploadApk, {
    method: "POST",
    headers,
    body: formData,
  });

  if (!res.ok) {
    const text = await res.text().catch(() => "");
    throw parseApiError(text, res.status, "Yuklashda xatolik");
  }

  return res.json();
}

export async function fetchDevices(params?: {
  is_active?: boolean;
  user_id?: number;
  skip?: number;
  limit?: number;
}): Promise<ApiDevice[]> {
  const searchParams = new URLSearchParams();
  if (params?.is_active !== undefined) searchParams.set("is_active", String(params.is_active));
  if (params?.user_id !== undefined) searchParams.set("user_id", String(params.user_id));
  if (params?.skip !== undefined) searchParams.set("skip", String(params.skip));
  if (params?.limit !== undefined) searchParams.set("limit", String(params.limit));
  const qs = searchParams.toString();
  return adminFetch<ApiDevice[]>(qs ? `${API.devices}?${qs}` : API.devices);
}

export async function fetchWorkingSessions(): Promise<ApiWorkingSession[]> {
  return adminFetch<ApiWorkingSession[]>(API.workingSessions);
}

export async function fetchUserWorkingSessions(userId: number): Promise<ApiWorkingSession[]> {
  return adminFetch<ApiWorkingSession[]>(API.workingSessionsByUser(userId));
}

export const USER_TYPE_LABELS: Record<ApiUserType, string> = {
  USER: "Foydalanuvchi",
  SUPERADMIN: "Super Admin",
  ADMIN: "Admin",
  MANAGER: "Menejer",
  SUPERVISOR: "Supervizor",
  AGENT: "Agent",
  DELIVERER: "Yetkazib beruvchi",
  VENDOR_AGENT: "Agent Vansel",
  CLIENT: "Klient",
  DEALER: "Dealer",
  FACTORY: "Fabrika",
  CEO: "Bosh direktor",
  FINANCIST: "Buhgalter",
  WAREHOUSE: "Ombor",
  SALESMAN: "Sotuvchi",
  CASHIER: "Kassir",
  HR: "HR",
  MARKETING: "Marketing",
  EXTERNAL_SELLER: "Tashqi sotuvchi",
  MERCHANDISER: "Merchandiser",
};

export const USER_STATUS_LABELS: Record<ApiUserStatus, string> = {
  ACTIVE: "Faol",
  INACTIVE: "Faol emas",
  PENDING: "Kutilmoqda",
  BLOCKED: "Block",
};

export function getUserTypeLabel(type: ApiUserType): string {
  return USER_TYPE_LABELS[type] || type;
}

export function getUserStatusLabel(status: ApiUserStatus): string {
  return USER_STATUS_LABELS[status] || status;
}

export function getUserFullName(user: ApiUser): string {
  return `${user.first_name || ""} ${user.last_name || ""}`.trim() || user.username;
}

export async function fetchProfile(): Promise<ApiUser> {
  return adminFetch<ApiUser>(API.profile);
}

export async function logoutApi(): Promise<void> {
  try {
    await adminFetch<void>(API.logout, { method: "GET" });
  } catch (error) {
    console.error(error);
  }
}

export type SystemMonitorData = {
  system: {
    hostname: string;
    os_name: string;
    os_version: string;
    architecture: string;
    processor: string;
    python_version: string;
    boot_time: number;
    uptime_seconds: number;
  };
  cpu: {
    physical_cores: number;
    total_cores: number;
    percent_usage: number;
    per_core_percent: number[];
    frequency_current: number | null;
    frequency_min: number | null;
    frequency_max: number | null;
  };
  memory: {
    total: number;
    available: number;
    used: number;
    percent: number;
    swap_total: number;
    swap_used: number;
    swap_free: number;
    swap_percent: number;
  };
  disks: {
    total: number;
    used: number;
    free: number;
    percent: number;
  }[];
  partitions: {
    device: string;
    mountpoint: string;
    fstype: string;
    opts: string;
  }[];
  network: {
    name: string;
    bytes_sent: number;
    bytes_recv: number;
    packets_sent: number;
    packets_recv: number;
  }[];
  top_processes: {
    pid: number;
    name: string;
    cpu_percent: number;
    memory_percent: number;
    status: string;
  }[];
};

export async function fetchSystemMonitor(): Promise<SystemMonitorData> {
  return adminFetch<SystemMonitorData>(API.systemMonitor);
}

export type ApiLocationHistory = {
  id: number;
  user_id: number;
  latitude: number;
  longitude: number;
  accuracy: number | null;
  bearing: number | null;
  speed: number | null;
  altitude: number | null;
  created_at: string;
};

export type ApiAlembicVersion = {
  version_num: string;
};

export async function fetchAlembicVersions(): Promise<ApiAlembicVersion[]> {
  return adminFetch<ApiAlembicVersion[]>(API.alembicVersionList);
}

export async function deleteAlembicVersion(versionNum: string): Promise<void> {
  return adminFetch<void>(API.alembicVersionDelete(versionNum), { method: "DELETE" });
}

export type CreateAlembicVersionPayload = {
  version_num: string;
};

export async function createAlembicVersion(data: CreateAlembicVersionPayload): Promise<ApiAlembicVersion> {
  return adminFetch<ApiAlembicVersion>(API.alembicVersionCreate, {
    method: "POST",
    body: JSON.stringify(data),
  });
}

export async function fetchUserLocationHistory(userId: number): Promise<ApiLocationHistory[]> {
  return adminFetch<ApiLocationHistory[]>(API.userHistory(userId));
}

export type DatabaseInfoData = {
  database_name: string;
  database_size: string;
  database_size_bytes: number;
  server_version: string;
  server_uptime: string;
  server_uptime_seconds: number;
  active_connections: number;
  max_connections: number;
  current_transactions: number;
  cache_hit_ratio: number;
  total_tables: number;
  connections: {
    pid: number;
    username: string | null;
    application_name: string;
    client_address: string | null;
    state: string | null;
    query: string;
    connected_seconds: number | null;
  }[];
  tables: {
    table_name: string;
    row_count: number;
    total_size: string;
    table_size: string;
    index_size: string;
  }[];
};

export type AiQueryPayload = {
  question: string;
};

export type AiQueryResponse = {
  sql: string;
  answer: string;
  formatted: string;
  format: string;
  count: number;
  data: Record<string, unknown>[];
};

export async function sendAiQuery(payload: AiQueryPayload): Promise<AiQueryResponse> {
  return adminFetch<AiQueryResponse>(API.aiQuery, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function fetchDatabaseInfo(): Promise<DatabaseInfoData> {
  return adminFetch<DatabaseInfoData>(API.databaseInfo);
}

export async function importDatabase(file: File): Promise<{ message: string }> {
  const token = getAdminToken();
  const formData = new FormData();
  formData.append("file", file);

  const headers: Record<string, string> = {};
  if (token) headers["Authorization"] = `Bearer ${token}`;

  const res = await fetch(API.databaseImport, {
    method: "POST",
    headers,
    body: formData,
  });

  if (!res.ok) {
    const text = await res.text().catch(() => "");
    throw parseApiError(text, res.status, "Import xatoligi");
  }

  return res.json();
}

export async function exportDatabase(): Promise<Blob> {
  const token = getAdminToken();
  const headers: Record<string, string> = {};
  if (token) headers["Authorization"] = `Bearer ${token}`;

  const res = await fetch(API.databaseExport, {
    method: "GET",
    headers,
  });

  if (!res.ok) {
    const text = await res.text().catch(() => "");
    throw parseApiError(text, res.status, "Eksport xatoligi");
  }

  return res.blob();
}

// ---- API logs (/api/v1/api-logs) ----

export type ApiLogSortField =
  | "created_at"
  | "duration_ms"
  | "status_code"
  | "method"
  | "path"
  | "route"
  | "username"
  | "user_type"
  | "company"
  | "branch"
  | "ip"
  | "response_size"
  | "upstream_duration";

export type ApiLogFilters = {
  company_id?: number;
  branch_id?: number;
  user_id?: number;
  username?: string;
  user_type?: string[];
  method?: string[];
  status_class?: string[];
  status_code?: number[];
  route?: string;
  path?: string;
  ip?: string;
  search?: string;
  body_search?: string;
  date_from?: string;
  date_to?: string;
  since_minutes?: number;
  min_duration?: number;
  max_duration?: number;
  errors_only?: boolean;
  authenticated?: boolean;
  upstream_only?: boolean;
  upstream_errors?: boolean;
};

export type ApiLogQuery = ApiLogFilters & {
  page?: number;
  page_size?: number;
  sort_by?: ApiLogSortField;
  sort_dir?: "asc" | "desc";
};

export type ApiLogItem = {
  id: number;
  created_at: string;
  method: string;
  path: string;
  route: string | null;
  query_string: string | null;
  status_code: number;
  duration_ms: number;
  ip: string | null;
  user_agent: string | null;
  user_id: number | null;
  username: string | null;
  user_type: string | null;
  company_id: number | null;
  company_name: string | null;
  branch_id: number | null;
  branch_name: string | null;
  request_size: number | null;
  response_size: number | null;
  has_error: boolean;
  upstream_url: string | null;
  upstream_status: number | null;
  upstream_duration_ms: number | null;
  upstream_cache: ApiLogUpstreamCache | null;
  upstream_error: boolean | null;
};

export type ApiLogUpstreamCache = "HIT" | "MISS" | "STALE";

/** 1C ga yuborilgan so'rov va uning javobi (bridge, proxy-1c). */
export type ApiLogUpstream = {
  service: string;
  via: "bridge" | "proxy-1c";
  method: string;
  url: string;
  login: string | null;
  password: string | null;
  authorization: string | null;
  sends_body: boolean;
  cache: ApiLogUpstreamCache | null;
  timeout_s: number;
  connect_timeout_s: number;
  request_headers: Record<string, string> | null;
  status_code: number | null;
  duration_ms: number | null;
  response_headers: Record<string, string> | null;
  response_size: number | null;
  response_body: string | null;
  error: string | null;
};

export type ApiLogDetail = ApiLogItem & {
  request_headers: Record<string, string> | null;
  request_body: string | null;
  response_headers: Record<string, string> | null;
  response_body: string | null;
  error: string | null;
  upstream: ApiLogUpstream | null;
};

export type ApiLogPage = {
  items: ApiLogItem[];
  total: number;
  page: number;
  page_size: number;
  pages: number;
};

export type ApiLogEndpointStat = {
  method: string;
  endpoint: string;
  count: number;
  avg_duration_ms: number;
  max_duration_ms: number;
  error_count: number;
};

export type ApiLogStats = {
  total: number;
  success: number;
  redirects: number;
  client_errors: number;
  server_errors: number;
  avg_duration_ms: number;
  p95_duration_ms: number;
  max_duration_ms: number;
  unique_users: number;
  unique_ips: number;
  total_response_bytes: number;
  first_at: string | null;
  last_at: string | null;
  by_method: Record<string, number>;
  by_status: Record<string, number>;
  timeline_unit: "minute" | "hour" | "day" | "week";
  timeline: { bucket: string; total: number; errors: number; avg_duration_ms: number }[];
  top_endpoints: ApiLogEndpointStat[];
  slowest_endpoints: ApiLogEndpointStat[];
  error_endpoints: ApiLogEndpointStat[];
  top_users: {
    user_id: number | null;
    username: string | null;
    user_type: string | null;
    count: number;
    error_count: number;
  }[];
  top_companies: {
    company_id: number | null;
    company_name: string | null;
    count: number;
    error_count: number;
  }[];
};

export type ApiLogFilterOption = {
  id: number | null;
  name: string | null;
  company_id?: number | null;
  count: number;
};

export type ApiLogFilterOptions = {
  methods: string[];
  status_codes: number[];
  user_types: string[];
  routes: string[];
  companies: ApiLogFilterOption[];
  branches: ApiLogFilterOption[];
  users: ApiLogFilterOption[];
};

export type ApiLogConfig = {
  enabled: boolean;
  retention_days: number;
  body_limit: number;
  logged_prefixes: string[];
  excluded_prefixes: string[];
  queue_size: number;
  written: number;
  dropped: number;
  can_clear: boolean;
  scope_company_id: number | null;
};

function apiLogParams(query: ApiLogQuery & Record<string, unknown>): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value === undefined || value === null || value === "") continue;
    if (Array.isArray(value)) {
      value.forEach((v) => params.append(key, String(v)));
    } else {
      params.set(key, String(value));
    }
  }
  return params.toString();
}

function withQuery(url: string, qs: string): string {
  return qs ? `${url}?${qs}` : url;
}

export async function fetchApiLogs(query: ApiLogQuery): Promise<ApiLogPage> {
  return adminFetch<ApiLogPage>(withQuery(API.apiLogs, apiLogParams(query)));
}

export async function fetchApiLog(id: number): Promise<ApiLogDetail> {
  return adminFetch<ApiLogDetail>(API.apiLogById(id));
}

export async function fetchApiLogStats(filters: ApiLogFilters): Promise<ApiLogStats> {
  return adminFetch<ApiLogStats>(withQuery(API.apiLogsStats, apiLogParams(filters)));
}

export async function fetchApiLogFilterOptions(): Promise<ApiLogFilterOptions> {
  return adminFetch<ApiLogFilterOptions>(API.apiLogsFilters);
}

export async function fetchApiLogConfig(): Promise<ApiLogConfig> {
  return adminFetch<ApiLogConfig>(API.apiLogsConfig);
}

export async function clearApiLogs(
  filters: ApiLogFilters,
  options: { older_than_days?: number; confirm_all?: boolean } = {},
): Promise<{ deleted: number }> {
  const qs = apiLogParams({ ...filters, ...options });
  return adminFetch<{ deleted: number }>(withQuery(API.apiLogs, qs), { method: "DELETE" });
}

export async function deleteApiLog(id: number): Promise<{ deleted: number }> {
  return adminFetch<{ deleted: number }>(API.apiLogById(id), { method: "DELETE" });
}

export async function exportApiLogs(
  query: ApiLogFilters & { sort_by?: ApiLogSortField; sort_dir?: "asc" | "desc"; limit?: number },
): Promise<Blob> {
  const token = getAdminToken();
  const headers: Record<string, string> = {};
  if (token) headers["Authorization"] = `Bearer ${token}`;

  const res = await fetch(withQuery(API.apiLogsExport, apiLogParams(query)), { headers });
  if (!res.ok) {
    const text = await res.text().catch(() => "");
    throw parseApiError(text, res.status, "Eksport xatoligi");
  }
  return res.blob();
}

// ---------- Device Errors (Real-time telemetry) ----------

export type DeviceErrorCategory =
  | "scan_not_found"
  | "out_of_stock"
  | "stock_limit"
  | "asl_belgi"
  | "sync"
  | "order"
  | "network"
  | "crash"
  | "other";

export type DeviceErrorSeverity = "warning" | "error" | "critical";

export type DeviceErrorItem = {
  id: number;
  uid: string;
  ts: number;
  created_at: string;
  category: DeviceErrorCategory;
  severity: DeviceErrorSeverity;
  code: string;
  message: string;
  barcode: string | null;
  product_name: string | null;
  screen: string | null;
  device_id: string | null;
  device_name: string | null;
  platform: string | null;
  os_version: string | null;
  app_version: string | null;
  app_name: string | null;
  user_id: number | null;
  username: string | null;
  user_type: string | null;
  company_id: number | null;
  company_name: string | null;
  branch_id: number | null;
  branch_name: string | null;
  ip: string | null;
  details: Record<string, unknown> | null;
};

export type DeviceErrorStats = {
  total: number;
  last_hour: number;
  critical_count: number;
  error_count: number;
  warning_count: number;
  unique_devices: number;
  by_category: Record<string, number>;
  top_devices: { device: string; count: number }[];
  top_barcodes: { barcode: string; count: number }[];
  active_ws_clients: number;
  storage: string;
  retention_days: number;
  max_entries: number;
  can_clear?: boolean;
};

export type DeviceErrorPage = {
  items: DeviceErrorItem[];
  total: number;
  page: number;
  page_size: number;
  pages: number;
  stats: DeviceErrorStats;
};

export type DeviceErrorQuery = {
  page?: number;
  page_size?: number;
  category?: string;
  severity?: string;
  device_id?: string;
  barcode?: string;
  search?: string;
  since_minutes?: number;
};

export async function fetchDeviceErrors(query: DeviceErrorQuery = {}): Promise<DeviceErrorPage> {
  const qs = apiLogParams(query as Record<string, unknown>);
  return adminFetch<DeviceErrorPage>(withQuery(API.deviceErrors, qs));
}

export async function deleteDeviceError(id: number | string): Promise<{ deleted: number }> {
  return adminFetch<{ deleted: number }>(API.deviceErrorById(id), { method: "DELETE" });
}

export async function clearDeviceErrors(
  params: { category?: string; device_id?: string } = {},
): Promise<{ deleted: number }> {
  const qs = apiLogParams(params as Record<string, unknown>);
  return adminFetch<{ deleted: number }>(withQuery(API.deviceErrors, qs), { method: "DELETE" });
}

export function getDeviceErrorsWsUrl(): string | null {
  const token = getAdminToken();
  if (!token) return null;
  return API.wsDeviceErrors(token);
}
