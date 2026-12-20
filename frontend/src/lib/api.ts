const BASE_URL = import.meta.env.VITE_API_BASE_URL as string;
//const BASE_URL = "http://distr-dev-backend-air5mc-f0f491-83-149-105-190.sslip.io/api";
//const BASE_URL = "https://distr.mxsoft.uz/api";

if (!BASE_URL) {
  throw new Error("VITE_API_BASE_URL is not defined");
}

// Nisbiy BASE_URL ("/api") — frontend backend bilan bitta domenda;
// WebSocket uchun joriy origin va protokol (ws/wss) dan to'liq URL yasaladi.
const WS_BASE =
  BASE_URL.startsWith("/") && typeof window !== "undefined"
    ? `${window.location.protocol === "https:" ? "wss" : "ws"}://${window.location.host}${BASE_URL}`
    : BASE_URL.replace(/^https?/, "wss");
const proxied1C = (baseUrl: string, path: string) =>
  `/proxy-1c?target=${encodeURIComponent(baseUrl)}&path=${encodeURIComponent(path)}`;

/**
 * 1C uchun Basic auth qiymati: `Authorization: Basic ${basicAuth(login, parol)}`.
 *
 * To'g'ridan-to'g'ri `btoa()` ishlatilmaydi: u faqat Latin-1 belgilarni qabul
 * qiladi va kirillcha login yoki parolda ("Менеджер") xato tashlab, butun
 * sahifani yiqitadi. Bu yerda matn avval UTF-8 baytlariga o'tkaziladi — backend
 * mobil ilovalar uchun 1C ga aynan shunday yuboradi (apps/bridge/routes.py,
 * `_basic_auth_header`). Lotincha login-parol uchun natija avvalgidek.
 */
export function basicAuth(login: string, password: string): string {
  const bytes = new TextEncoder().encode(`${login}:${password}`);
  let binary = "";
  for (let i = 0; i < bytes.length; i++) binary += String.fromCharCode(bytes[i]);
  return btoa(binary);
}

/**
 * 1C so'rovi xatosini foydalanuvchiga ko'rsatiladigan matnga aylantiradi.
 * 401 — 1C login-parolni rad etgan: "HTTP 401" o'rniga nima qilish kerakligi aytiladi.
 */
export function onecErrorText(error: Error, t: (key: "onecAuthRejected") => string): string {
  return error.message === "HTTP 401" ? t("onecAuthRejected") : error.message;
}

type ApiEndpoints = {
  login: string;
  profile: string;
  logout: string;
  wsLocations: (token: string) => string;
  userHistory: (userId: number) => string;
  workingSession: (userId: number, role?: string) => string;
  workingSessionStartTime: (userId: number) => string;
  clientLocations: (baseUrl: string) => string;
  clientInfo: (baseUrl: string, clientId: number) => string;
  clientVisitData: (baseUrl: string, clientId: number) => string;
  clientsByGroup: (baseUrl: string) => string;
  productsByGroup: (baseUrl: string) => string;
  employees: (baseUrl: string) => string;
  activationRequests: (baseUrl: string) => string;
  activationDevice: (baseUrl: string) => string;
  marksByGroup: (baseUrl: string) => string;
  invoiceMarksByGroup: (baseUrl: string) => string;
  userManager: string;
  userManagerStatus: (userId: number) => string;
  salesByCategory: (
    baseUrl: string,
    branchId: number,
    dateBegin: string,
    dateEnd: string,
  ) => string;
  reportByClient: (baseUrl: string, branchId: number, dateBegin: string, dateEnd: string) => string;
  financeOrders: (baseUrl: string, dateBegin: string, dateEnd: string) => string;
  ordersAll: (baseUrl: string, dateBegin: string, dateEnd: string) => string;
  aktSverka: (baseUrl: string, clientId: number, branchId: number, valyutaId: number, dateBegin: string, dateEnd: string) => string;
  companyById: (id: number) => string;
  companies: string;
  branches: string;
  branchById: (id: number) => string;
  companySecurityKeys: (id: number) => string;
  securityKeyById: (id: number) => string;
  notifications: string;
  notificationsUser: string;
  notificationsCreate: string;
  notificationById: (id: number) => string;
  notificationRead: (id: number) => string;
  notificationsReadMultiple: string;
  notificationsUnreadCount: string;
  apps: string;
  appById: (id: number) => string;
  appVersions: (id: number) => string;
  versionById: (id: number) => string;
  latestVersion: (appType: string) => string;
  uploadApk: string;
  devices: string;
  workingSessions: string;
  workingSessionsByUser: (userId: number) => string;
  userManagerCreate: string;
  userManagerById: (id: number) => string;
  systemMonitor: string;
  databaseInfo: string;
  alembicVersionList: string;
  alembicVersionCreate: string;
  alembicVersionDelete: (versionNum: string) => string;
  activity: (lang: string) => string;
  databaseImport: string;
  databaseExport: string;
  aiQuery: string;
  apiLogs: string;
  apiLogById: (id: number) => string;
  apiLogsStats: string;
  apiLogsFilters: string;
  apiLogsConfig: string;
  apiLogsExport: string;
  deviceErrors: string;
  deviceErrorById: (id: number | string) => string;
  deviceErrorsStats: string;
  wsDeviceErrors: (token: string) => string;
  photoReports: (baseUrl: string, dateBegin: string, dateEnd: string) => string;
  paymentsAll: (baseUrl: string, dateBegin: string, dateEnd: string) => string;
  rejectsAll: (baseUrl: string, dateBegin: string, dateEnd: string) => string;
};

export const API: ApiEndpoints = {
  login: `${BASE_URL}/v1/authentication/login`,
  logout: `${BASE_URL}/v1/authentication/logout`,
  profile: `${BASE_URL}/v1/authentication/profile`,
  wsLocations: (token: string) => `${WS_BASE}/v1/locations/ws/admvs?token=${token}`,
  userHistory: (userId: number) => `${BASE_URL}/v1/locations/user-history/${userId}`,
  workingSession: (userId: number, role?: string) => {
    const appRole = role
      ? role.toLowerCase() === "deliverer"
        ? "delivery"
        : role.toLowerCase()
      : "agent";
    return `${BASE_URL}/v1/working-sessions/user/${userId}?app=mx-${appRole}&is_testing=false`;
  },
  workingSessionStartTime: (userId: number) =>
    `${BASE_URL}/v1/working-sessions/user/${userId}/start-time`,
  clientLocations: (baseUrl: string) => proxied1C(baseUrl, "/hs/manager/api/get_location_all"),
  clientInfo: (baseUrl: string, clientId: number) =>
    proxied1C(baseUrl, `/hs/manager/api/get_client_info?client_id=${clientId}`),
  clientVisitData: (baseUrl: string, clientId: number) =>
    proxied1C(baseUrl, `/hs/manager/api/get_visit_data_by_client?client_id=${clientId}`),
  clientsByGroup: (baseUrl: string) => proxied1C(baseUrl, "/hs/manager/api/GetClientsbyGroup"),
  productsByGroup: (baseUrl: string) => proxied1C(baseUrl, "/hs/manager/api/Getproductsbygroup"),
  employees: (baseUrl: string) => proxied1C(baseUrl, "/hs/manager/api/get_employees"),
  activationRequests: (baseUrl: string) =>
    proxied1C(baseUrl, "/hs/manager/api/GetListQueryActivation"),
  activationDevice: (baseUrl: string) =>
    proxied1C(baseUrl, "/hs/manager/api/ActivationDevice"),
  marksByGroup: (baseUrl: string) =>
    proxied1C(baseUrl, "/hs/manager/api/Getmarksbygroup"),
  invoiceMarksByGroup: (baseUrl: string) =>
    proxied1C(baseUrl, "/hs/manager/api/GetInvoicemarksbygroup"),
  userManager: `${BASE_URL}/v1/user-manager`,
  userManagerStatus: (userId: number) => `${BASE_URL}/v1/user-manager/${userId}`,
  salesByCategory: (baseUrl: string, branchId: number, dateBegin: string, dateEnd: string) =>
    proxied1C(
      baseUrl,
      `/hs/manager/api/get_sales_by_category?branch_id=${branchId}&date_begin=${dateBegin}&date_end=${dateEnd}`,
    ),
  reportByClient: (baseUrl: string, branchId: number, dateBegin: string, dateEnd: string) =>
    proxied1C(
      baseUrl,
      `/hs/manager/api/get_report_by_client?branch_id=${branchId}&date_begin=${dateBegin}&date_end=${dateEnd}`,
    ),
  financeOrders: (baseUrl: string, dateBegin: string, dateEnd: string) =>
    proxied1C(
      baseUrl,
      `/hs/manager/api/GetlistordersAll?date_begin=${dateBegin}&date_end=${dateEnd}`,
    ),
  ordersAll: (baseUrl: string, dateBegin: string, dateEnd: string) =>
    proxied1C(
      baseUrl,
      `/hs/manager/api/GetlistordersAll?date_begin=${dateBegin}&date_end=${dateEnd}`,
    ),
  aktSverka: (baseUrl: string, clientId: number, branchId: number, valyutaId: number, dateBegin: string, dateEnd: string) =>
    proxied1C(
      baseUrl,
      `/hs/manager/api/akt_sverka?valyuta_id=${valyutaId}&branch_id=${branchId}&date_begin=${dateBegin}&date_end=${dateEnd}&client_id=${clientId}`,
    ),
  companyById: (id: number) => `${BASE_URL}/v1/companies/${id}`,
  companies: `${BASE_URL}/v1/companies/`,
  branches: `${BASE_URL}/v1/branches/`,
  branchById: (id: number) => `${BASE_URL}/v1/branches/${id}`,
  companySecurityKeys: (id: number) => `${BASE_URL}/v1/companies/${id}/security-keys`,
  securityKeyById: (id: number) => `${BASE_URL}/v1/companies/security-keys/${id}`,
  notifications: `${BASE_URL}/v1/notifications`,
  notificationsUser: `${BASE_URL}/v1/notifications/user`,
  notificationsCreate: `${BASE_URL}/v1/notifications/create`,
  notificationById: (id: number) => `${BASE_URL}/v1/notifications/${id}`,
  notificationRead: (id: number) => `${BASE_URL}/v1/notifications/${id}/read`,
  notificationsReadMultiple: `${BASE_URL}/v1/notifications/read-multiple`,
  notificationsUnreadCount: `${BASE_URL}/v1/notifications/unread-count`,
  apps: `${BASE_URL}/v1/apps/`,
  appById: (id: number) => `${BASE_URL}/v1/apps/${id}`,
  appVersions: (id: number) => `${BASE_URL}/v1/apps/${id}/versions`,
  versionById: (id: number) => `${BASE_URL}/v1/apps/versions/${id}`,
  latestVersion: (appType: string) => `${BASE_URL}/v1/apps/latest-version?app_type=${appType}`,
  uploadApk: `${BASE_URL}/v1/apps/upload-apk`,
  devices: `${BASE_URL}/v1/devices/`,
  workingSessions: `${BASE_URL}/v1/working-sessions`,
  workingSessionsByUser: (userId: number) => `${BASE_URL}/v1/working-sessions/user/${userId}`,
  userManagerCreate: `${BASE_URL}/v1/user-manager/create`,
  userManagerById: (id: number) => `${BASE_URL}/v1/user-manager/${id}`,
  systemMonitor: `${BASE_URL}/v1/system-monitor/`,
  databaseInfo: `${BASE_URL}/v1/system-monitor/database`,
  alembicVersionList: `${BASE_URL}/v1/admin/alembic-version/list`,
  alembicVersionCreate: `${BASE_URL}/v1/admin/alembic-version/create`,
  alembicVersionDelete: (versionNum: string) =>
    `${BASE_URL}/v1/admin/alembic-version/${versionNum}`,
  activity: (lang: string) => `${BASE_URL}/v1/activity?lang=${lang}`,
  databaseImport: `${BASE_URL}/v1/database/import`,
  databaseExport: `${BASE_URL}/v1/database/export`,
  aiQuery: `${BASE_URL}/v1/ai-query`,
  apiLogs: `${BASE_URL}/v1/api-logs`,
  apiLogById: (id: number) => `${BASE_URL}/v1/api-logs/${id}`,
  apiLogsStats: `${BASE_URL}/v1/api-logs/stats`,
  apiLogsFilters: `${BASE_URL}/v1/api-logs/filters`,
  apiLogsConfig: `${BASE_URL}/v1/api-logs/config`,
  apiLogsExport: `${BASE_URL}/v1/api-logs/export`,
  deviceErrors: `${BASE_URL}/v1/device-errors`,
  deviceErrorById: (id: number | string) => `${BASE_URL}/v1/device-errors/${id}`,
  deviceErrorsStats: `${BASE_URL}/v1/device-errors/stats`,
  wsDeviceErrors: (token: string) => `${WS_BASE}/v1/device-errors/ws?token=${encodeURIComponent(token)}`,
  photoReports: (baseUrl: string, dateBegin: string, dateEnd: string) =>
    proxied1C(
      baseUrl,
      `/hs/manager/api/GetlistPhotoAll?date_begin=${dateBegin}&date_end=${dateEnd}`,
    ),
  paymentsAll: (baseUrl: string, dateBegin: string, dateEnd: string) =>
    proxied1C(
      baseUrl,
      `/hs/manager/api/GetlistPaymentsAll?date_begin=${dateBegin}&date_end=${dateEnd}`,
    ),
  rejectsAll: (baseUrl: string, dateBegin: string, dateEnd: string) =>
    proxied1C(
      baseUrl,
      `/hs/manager/api/GetlistRejectedAll?date_begin=${dateBegin}&date_end=${dateEnd}`,
    ),
};

