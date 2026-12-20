import { createFileRoute } from "@tanstack/react-router";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { format } from "date-fns";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip as ChartTooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  Activity,
  AlertTriangle,
  BarChart3,
  Building2,
  CheckCircle2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  ChevronsLeft,
  ChevronsRight,
  Clock,
  Copy,
  Download,
  Filter,
  Gauge,
  Globe,
  RefreshCw,
  Search,
  Server,
  ServerCrash,
  Terminal,
  Trash2,
  User as UserIcon,
  Users,
  X,
} from "lucide-react";
import { AdminGuard } from "@/features/admin/admin-guard";
import { AdminLayout } from "@/features/admin/admin-layout";
import {
  clearApiLogs,
  deleteApiLog,
  exportApiLogs,
  fetchApiLog,
  fetchApiLogConfig,
  fetchApiLogFilterOptions,
  fetchApiLogs,
  fetchApiLogStats,
  type ApiLogDetail,
  type ApiLogEndpointStat,
  type ApiLogFilters,
  type ApiLogItem,
  type ApiLogSortField,
  type ApiLogStats,
  type ApiLogUpstream,
} from "@/lib/admin-api";
import { useSettings } from "@/lib/settings";
import { useIsMobile } from "@/hooks/use-mobile";
import { cn } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";

export const Route = createFileRoute("/admin/api-logs")({
  component: AdminApiLogsPage,
});

type T = ReturnType<typeof useSettings>["t"];
type Period = "15m" | "1h" | "24h" | "7d" | "30d" | "all" | "custom";
type ClearMode = "filtered" | "older" | "all";

const PERIOD_MINUTES: Partial<Record<Period, number>> = {
  "15m": 15,
  "1h": 60,
  "24h": 24 * 60,
  "7d": 7 * 24 * 60,
  "30d": 30 * 24 * 60,
};
const PERIOD_LABELS = {
  "15m": "apiLogsLast15m",
  "1h": "apiLogsLast1h",
  "24h": "apiLogsLast24h",
  "7d": "apiLogsLast7d",
  "30d": "apiLogsLast30d",
  all: "apiLogsAllTime",
  custom: "apiLogsPeriod",
} as const;
const DEFAULT_PERIOD: Period = "24h";
const METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE"];
const STATUS_CLASSES = ["2xx", "3xx", "4xx", "5xx"];
const AUTO_REFRESH_OPTIONS = [0, 5000, 15000, 30000, 60000];
const PAGE_SIZES = [25, 50, 100, 200];

const PAGE_SIZE_KEY = "admin_api_logs_page_size";
const AUTO_REFRESH_KEY = "admin_api_logs_auto_refresh";
const SHOW_STATS_KEY = "admin_api_logs_show_stats";

function readStored<V>(key: string, fallback: V, parse: (raw: string) => V): V {
  try {
    const raw = localStorage.getItem(key);
    return raw === null ? fallback : parse(raw);
  } catch {
    return fallback;
  }
}

function writeStored(key: string, value: string) {
  try {
    localStorage.setItem(key, value);
  } catch {}
}

function useDebounced<V>(value: V, delay = 400): V {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const id = setTimeout(() => setDebounced(value), delay);
    return () => clearTimeout(id);
  }, [value, delay]);
  return debounced;
}

function formatDateTime(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

function formatMs(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return "—";
  return ms >= 1000 ? `${(ms / 1000).toFixed(2)} s` : `${Math.round(ms)} ms`;
}

function formatBytes(bytes: number | null | undefined): string {
  if (!bytes) return "0 B";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  return `${(bytes / 1024 / 1024 / 1024).toFixed(2)} GB`;
}

function formatBucket(bucket: string, unit: ApiLogStats["timeline_unit"]): string {
  const date = new Date(bucket);
  if (Number.isNaN(date.getTime())) return bucket;
  return format(date, unit === "minute" || unit === "hour" ? "dd.MM HH:mm" : "dd.MM.yyyy");
}

function prettyBody(body: string | null): string {
  if (!body) return "";
  try {
    return JSON.stringify(JSON.parse(body), null, 2);
  } catch {
    return body;
  }
}

function methodClass(method: string): string {
  switch (method) {
    case "GET":
      return "border-sky-500/30 bg-sky-500/10 text-sky-600 dark:text-sky-400";
    case "POST":
      return "border-emerald-500/30 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400";
    case "PUT":
    case "PATCH":
      return "border-amber-500/30 bg-amber-500/10 text-amber-600 dark:text-amber-400";
    case "DELETE":
      return "border-red-500/30 bg-red-500/10 text-red-600 dark:text-red-400";
    default:
      return "border-border bg-muted text-muted-foreground";
  }
}

function statusClass(code: number): string {
  if (code >= 500) return "border-red-500/30 bg-red-500/10 text-red-600 dark:text-red-400";
  if (code >= 400) return "border-amber-500/30 bg-amber-500/10 text-amber-600 dark:text-amber-400";
  if (code >= 300) return "border-sky-500/30 bg-sky-500/10 text-sky-600 dark:text-sky-400";
  return "border-emerald-500/30 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400";
}

function durationClass(ms: number): string {
  if (ms >= 1000) return "text-red-600 dark:text-red-400 font-medium";
  if (ms >= 300) return "text-amber-600 dark:text-amber-400";
  return "text-muted-foreground";
}

function shellQuote(value: string): string {
  return `'${value.replace(/'/g, `'\\''`)}'`;
}

function buildCurl(log: ApiLogDetail): string {
  const url = `${window.location.origin}${log.path}${log.query_string ? `?${log.query_string}` : ""}`;
  const parts = [`curl -X ${log.method} ${shellQuote(url)}`];
  const skip = new Set(["host", "content-length", "connection", "accept-encoding"]);
  for (const [name, value] of Object.entries(log.request_headers ?? {})) {
    if (!skip.has(name)) parts.push(`-H ${shellQuote(`${name}: ${value}`)}`);
  }
  if (log.request_body && !log.request_body.startsWith("[")) {
    parts.push(`--data-raw ${shellQuote(log.request_body)}`);
  }
  return parts.join(" \\\n  ");
}

function buildOneCCurl(log: ApiLogDetail, up: ApiLogUpstream): string {
  const parts = [`curl -X ${up.method} ${shellQuote(up.url)}`];
  if (up.login) parts.push(`-u ${shellQuote(`${up.login}:${up.password ?? "PAROL"}`)}`);
  const skip = new Set(["host", "content-length", "connection", "accept-encoding", "authorization", "cookie"]);
  for (const [name, value] of Object.entries(up.request_headers ?? {})) {
    if (!skip.has(name)) parts.push(`-H ${shellQuote(`${name}: ${value}`)}`);
  }
  if (up.sends_body && log.request_body && !log.request_body.startsWith("[")) {
    parts.push(`--data-raw ${shellQuote(log.request_body)}`);
  }
  // 1C qancha vaqtda javob berishini o'lchash uchun.
  parts.push(`-w ${shellQuote("\\n%{http_code} %{time_total}s\\n")}`);
  return parts.join(" \\\n  ");
}

async function copyText(text: string, t: T, message?: string) {
  try {
    await navigator.clipboard.writeText(text);
    toast.success(message ?? t("apiLogsCopied"));
  } catch {
    toast.error("Clipboard error");
  }
}

function MethodBadge({ method }: { method: string }) {
  return (
    <Badge variant="outline" className={cn("font-mono text-[11px] px-1.5", methodClass(method))}>
      {method}
    </Badge>
  );
}

function StatusBadge({ code }: { code: number }) {
  return (
    <Badge variant="outline" className={cn("font-mono text-[11px] px-1.5", statusClass(code))}>
      {code}
    </Badge>
  );
}

function OneCCell({ log, t }: { log: ApiLogItem; t: T }) {
  if (!log.upstream_url) return <span className="text-muted-foreground">—</span>;
  if (log.upstream_cache === "HIT") {
    return (
      <Badge variant="outline" className="text-[11px] px-1.5" title={log.upstream_url}>
        {t("apiLogsOneCCached")}
      </Badge>
    );
  }
  return (
    <span className="inline-flex items-center justify-end gap-1.5" title={log.upstream_url}>
      {log.upstream_error ? (
        <Badge variant="outline" className={cn("font-mono text-[11px] px-1.5", statusClass(500))}>
          ERR
        </Badge>
      ) : (
        log.upstream_status !== null && <StatusBadge code={log.upstream_status} />
      )}
      {log.upstream_duration_ms !== null && (
        <span className={cn("text-xs tabular-nums", durationClass(log.upstream_duration_ms))}>
          {formatMs(log.upstream_duration_ms)}
        </span>
      )}
      {log.upstream_cache === "STALE" && (
        <Badge variant="outline" className={cn("text-[10px] px-1", statusClass(400))}>
          STALE
        </Badge>
      )}
    </span>
  );
}

function StatCard({
  icon,
  label,
  value,
  hint,
  tone,
}: {
  icon: ReactNode;
  label: string;
  value: string;
  hint?: string;
  tone?: "danger" | "warning" | "success";
}) {
  return (
    <Card>
      <CardContent className="p-4">
        <div className="flex items-center justify-between gap-2">
          <p className="text-xs text-muted-foreground">{label}</p>
          <span
            className={cn(
              "text-muted-foreground",
              tone === "danger" && "text-red-500",
              tone === "warning" && "text-amber-500",
              tone === "success" && "text-emerald-500",
            )}
          >
            {icon}
          </span>
        </div>
        <p className="mt-1 text-2xl font-semibold tabular-nums">{value}</p>
        {hint && <p className="mt-0.5 text-xs text-muted-foreground">{hint}</p>}
      </CardContent>
    </Card>
  );
}

function EndpointList({
  items,
  metric,
  onSelect,
  t,
}: {
  items: ApiLogEndpointStat[];
  metric: "count" | "avg" | "errors";
  onSelect: (item: ApiLogEndpointStat) => void;
  t: T;
}) {
  if (!items.length) {
    return <p className="py-6 text-center text-sm text-muted-foreground">{t("noData")}</p>;
  }
  return (
    <div className="divide-y">
      {items.map((item) => (
        <button
          key={`${item.method} ${item.endpoint}`}
          type="button"
          onClick={() => onSelect(item)}
          className="flex w-full items-center gap-3 px-1 py-2 text-left hover:bg-muted/50 rounded"
        >
          <MethodBadge method={item.method} />
          <span className="flex-1 truncate font-mono text-xs" title={item.endpoint}>
            {item.endpoint}
          </span>
          <span className="text-xs tabular-nums text-muted-foreground w-16 text-right">
            {item.count.toLocaleString()}
          </span>
          <span className={cn("text-xs tabular-nums w-20 text-right", durationClass(item.avg_duration_ms))}>
            {formatMs(item.avg_duration_ms)}
          </span>
          <span
            className={cn(
              "text-xs tabular-nums w-12 text-right",
              item.error_count ? "text-red-600 dark:text-red-400" : "text-muted-foreground",
              metric === "errors" && "font-semibold",
            )}
          >
            {item.error_count}
          </span>
        </button>
      ))}
    </div>
  );
}

function CodeBlock({ content, empty }: { content: string; empty: string }) {
  if (!content) return <p className="text-sm text-muted-foreground">{empty}</p>;
  return (
    <pre className="max-h-[420px] overflow-auto rounded-lg border bg-muted/40 p-3 text-xs leading-relaxed whitespace-pre-wrap break-all font-mono">
      {content}
    </pre>
  );
}

function KeyValueTable({ data, empty }: { data: Record<string, string> | null; empty: string }) {
  const entries = Object.entries(data ?? {});
  if (!entries.length) return <p className="text-sm text-muted-foreground">{empty}</p>;
  return (
    <div className="rounded-lg border divide-y text-xs">
      {entries.map(([key, value]) => (
        <div key={key} className="grid grid-cols-[minmax(110px,180px)_1fr] gap-3 px-3 py-1.5">
          <span className="font-mono text-muted-foreground break-all">{key}</span>
          <span className="font-mono break-all">{value}</span>
        </div>
      ))}
    </div>
  );
}

function queryParams(query: string | null): Record<string, string> | null {
  if (!query) return null;
  const result: Record<string, string> = {};
  new URLSearchParams(query).forEach((value, key) => {
    result[key] = key in result ? `${result[key]}, ${value}` : value;
  });
  return result;
}

function DetailField({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="space-y-0.5">
      <p className="text-xs text-muted-foreground">{label}</p>
      <div className="text-sm break-all">{children}</div>
    </div>
  );
}

function CopyValue({ value, t }: { value: string | null | undefined; t: T }) {
  if (!value) return <span className="text-muted-foreground">—</span>;
  return (
    <span className="inline-flex items-center gap-1.5">
      <span className="font-mono text-xs break-all">{value}</span>
      <Button size="icon" variant="ghost" className="h-6 w-6 shrink-0" onClick={() => copyText(value, t)}>
        <Copy className="h-3.5 w-3.5" />
      </Button>
    </span>
  );
}

function OneCView({ log, up, t }: { log: ApiLogDetail; up: ApiLogUpstream; t: T }) {
  const notSent = up.cache === "HIT";
  const cacheText =
    up.cache === "HIT" ? t("apiLogsOneCHit") : up.cache === "STALE" ? t("apiLogsOneCStale") : t("apiLogsOneCMiss");
  const responseSize =
    up.response_size ?? (up.via === "proxy-1c" && up.status_code !== null ? log.response_size : null);
  const muted = (text: string) => <p className="text-sm text-muted-foreground">{text}</p>;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-2">
        <Button
          size="sm"
          variant="outline"
          onClick={() =>
            copyText(buildOneCCurl(log, up), t, up.password === null && up.login ? t("apiLogsOneCCurlHint") : undefined)
          }
        >
          <Terminal className="h-4 w-4 mr-1.5" />
          {t("apiLogsOneCCopyCurl")}
        </Button>
        <Button size="sm" variant="outline" onClick={() => copyText(up.url, t)}>
          <Copy className="h-4 w-4 mr-1.5" />
          {t("apiLogsOneCUrl")}
        </Button>
      </div>

      <div
        className={cn(
          "flex items-start gap-2 rounded-lg border px-3 py-2 text-sm",
          up.cache === "STALE"
            ? "border-amber-500/30 bg-amber-500/10 text-amber-700 dark:text-amber-400"
            : "bg-muted/40",
        )}
      >
        <Server className="h-4 w-4 mt-0.5 shrink-0" />
        {cacheText}
      </div>

      {up.error && (
        <div className="rounded-lg border border-red-500/30 bg-red-500/10 px-3 py-2 text-sm text-red-700 dark:text-red-400">
          <p className="font-medium">{t("apiLogsOneCError")}</p>
          <p className="mt-1 font-mono text-xs break-all">{up.error}</p>
        </div>
      )}

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <div className="sm:col-span-2">
          <DetailField label={t("apiLogsOneCUrl")}>
            <span className="inline-flex flex-wrap items-center gap-2">
              <MethodBadge method={up.method} />
              <span className="font-mono text-xs break-all">{up.url}</span>
            </span>
          </DetailField>
        </div>
        <DetailField label={t("apiLogsOneCLogin")}>
          <CopyValue value={up.login} t={t} />
        </DetailField>
        <DetailField label={t("apiLogsOneCPassword")}>
          <CopyValue value={up.password} t={t} />
        </DetailField>
        <div className="sm:col-span-2">
          <DetailField label={t("apiLogsOneCBasicAuth")}>
            <CopyValue value={up.authorization} t={t} />
          </DetailField>
        </div>
        <DetailField label={t("apiLogsOneCVia")}>
          <span className="font-mono text-xs">{up.via === "bridge" ? "/api/v1/bridge/onec" : "/proxy-1c"}</span>
        </DetailField>
        <DetailField label={t("apiLogsOneCCache")}>
          {up.cache ? (
            <Badge variant="outline" className="font-mono text-[11px]">
              {up.cache}
            </Badge>
          ) : (
            "—"
          )}
        </DetailField>
        <DetailField label={t("apiLogsOneCStatus")}>
          {up.status_code !== null ? (
            <StatusBadge code={up.status_code} />
          ) : notSent ? (
            "—"
          ) : (
            <span className="text-red-600 dark:text-red-400">{t("apiLogsOneCNoResponse")}</span>
          )}
        </DetailField>
        <DetailField label={t("apiLogsOneCDuration")}>
          {up.duration_ms !== null ? (
            <span>
              <span className={durationClass(up.duration_ms)}>{formatMs(up.duration_ms)}</span>
              {up.via === "proxy-1c" && (
                <span className="text-muted-foreground"> ({t("apiLogsOneCToHeaders")})</span>
              )}
            </span>
          ) : (
            "—"
          )}
        </DetailField>
        <DetailField label={t("apiLogsOneCTimeout")}>
          {up.timeout_s} s · {t("apiLogsOneCConnect")} {up.connect_timeout_s} s
        </DetailField>
        <DetailField label={t("apiLogsOneCSize")}>{responseSize !== null ? formatBytes(responseSize) : "—"}</DetailField>
      </div>

      <div className="space-y-2">
        <h4 className="text-sm font-medium">{t("apiLogsOneCRequestHeaders")}</h4>
        {notSent ? muted(t("apiLogsOneCNotSent")) : <KeyValueTable data={up.request_headers} empty="—" />}
      </div>

      <div className="space-y-2">
        <h4 className="text-sm font-medium">{t("apiLogsOneCRequestBody")}</h4>
        {up.sends_body && !notSent ? (
          <CodeBlock content={prettyBody(log.request_body)} empty={t("apiLogsNoBody")} />
        ) : (
          muted(t("apiLogsOneCNoBody"))
        )}
      </div>

      {!notSent && (
        <>
          <div className="space-y-2">
            <h4 className="text-sm font-medium">{t("apiLogsOneCResponseHeaders")}</h4>
            <KeyValueTable data={up.response_headers} empty={t("apiLogsOneCNoResponse")} />
          </div>
          <div className="space-y-2">
            <h4 className="text-sm font-medium">{t("apiLogsOneCResponseBody")}</h4>
            {up.response_body ? (
              <CodeBlock content={prettyBody(up.response_body)} empty="" />
            ) : up.status_code !== null ? (
              muted(t("apiLogsOneCPassThrough"))
            ) : (
              muted(t("apiLogsOneCNoResponse"))
            )}
          </div>
        </>
      )}
    </div>
  );
}

function LogDetailView({
  log,
  t,
  canDelete,
  onDelete,
  onFilter,
}: {
  log: ApiLogDetail;
  t: T;
  canDelete: boolean;
  onDelete: () => void;
  onFilter: (kind: "user" | "endpoint" | "ip" | "company") => void;
}) {
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-2">
        <Button size="sm" variant="outline" onClick={() => copyText(buildCurl(log), t)}>
          <Terminal className="h-4 w-4 mr-1.5" />
          {t("apiLogsCopyCurl")}
        </Button>
        <Button size="sm" variant="outline" onClick={() => copyText(JSON.stringify(log, null, 2), t)}>
          <Copy className="h-4 w-4 mr-1.5" />
          {t("apiLogsCopyJson")}
        </Button>
        {canDelete && (
          <Button size="sm" variant="outline" className="text-red-600 hover:text-red-600" onClick={onDelete}>
            <Trash2 className="h-4 w-4 mr-1.5" />
            {t("apiLogsDeleteOne")}
          </Button>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-2 text-xs">
        <span className="text-muted-foreground">{t("apiLogsFilterBy")}:</span>
        {(log.user_id !== null || log.username) && (
          <Button size="sm" variant="secondary" className="h-7" onClick={() => onFilter("user")}>
            <UserIcon className="h-3.5 w-3.5 mr-1" />
            {t("apiLogsFilterByUser")}
          </Button>
        )}
        <Button size="sm" variant="secondary" className="h-7" onClick={() => onFilter("endpoint")}>
          <Activity className="h-3.5 w-3.5 mr-1" />
          {t("apiLogsFilterByEndpoint")}
        </Button>
        {log.ip && (
          <Button size="sm" variant="secondary" className="h-7" onClick={() => onFilter("ip")}>
            <Globe className="h-3.5 w-3.5 mr-1" />
            {t("apiLogsFilterByIp")}
          </Button>
        )}
        {log.company_id !== null && (
          <Button size="sm" variant="secondary" className="h-7" onClick={() => onFilter("company")}>
            <Building2 className="h-3.5 w-3.5 mr-1" />
            {t("apiLogsFilterByCompany")}
          </Button>
        )}
      </div>

      <Tabs
        key={log.id}
        defaultValue={
          log.upstream && (log.upstream.error || (log.upstream.status_code ?? 0) >= 500)
            ? "onec"
            : log.error
              ? "error"
              : "overview"
        }
      >
        <TabsList className="flex-wrap h-auto">
          <TabsTrigger value="overview">{t("apiLogsOverview")}</TabsTrigger>
          <TabsTrigger value="request">{t("apiLogsRequest")}</TabsTrigger>
          <TabsTrigger value="response">{t("apiLogsResponse")}</TabsTrigger>
          {log.upstream && (
            <TabsTrigger value="onec">
              <Server className="h-3.5 w-3.5 mr-1" />
              {t("apiLogsOneCTab")}
            </TabsTrigger>
          )}
          {log.error && (
            <TabsTrigger value="error" className="text-red-600">
              {t("apiLogsErrorTab")}
            </TabsTrigger>
          )}
        </TabsList>

        <TabsContent value="overview" className="mt-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <DetailField label="ID">#{log.id}</DetailField>
            <DetailField label={t("apiLogsTime")}>{formatDateTime(log.created_at)}</DetailField>
            <DetailField label={t("apiLogsStatus")}>
              <StatusBadge code={log.status_code} />
            </DetailField>
            <DetailField label={t("apiLogsDurationCol")}>
              <span className={durationClass(log.duration_ms)}>{formatMs(log.duration_ms)}</span>
            </DetailField>
            <DetailField label={t("apiLogsRoute")}>
              <span className="font-mono text-xs">{log.route ?? "—"}</span>
            </DetailField>
            <DetailField label={t("apiLogsIp")}>
              <span className="font-mono text-xs">{log.ip ?? "—"}</span>
            </DetailField>
            <DetailField label={t("apiLogsUser")}>
              {log.username ? (
                <span>
                  {log.username}
                  {log.user_id !== null && <span className="text-muted-foreground"> · #{log.user_id}</span>}
                  {log.user_type && <span className="text-muted-foreground"> · {log.user_type}</span>}
                </span>
              ) : (
                <span className="text-muted-foreground">{t("apiLogsAnonymousUser")}</span>
              )}
            </DetailField>
            <DetailField label={t("apiLogsCompany")}>
              {log.company_name ?? (log.company_id !== null ? `#${log.company_id}` : "—")}
            </DetailField>
            <DetailField label={t("apiLogsBranch")}>
              {log.branch_name ?? (log.branch_id !== null ? `#${log.branch_id}` : "—")}
            </DetailField>
            <DetailField label={t("apiLogsSize")}>
              ↑ {formatBytes(log.request_size)} · ↓ {formatBytes(log.response_size)}
            </DetailField>
            <div className="sm:col-span-2">
              <DetailField label={t("apiLogsUserAgent")}>
                <span className="font-mono text-xs">{log.user_agent ?? "—"}</span>
              </DetailField>
            </div>
          </div>
        </TabsContent>

        <TabsContent value="request" className="mt-4 space-y-4">
          <div className="space-y-2">
            <h4 className="text-sm font-medium">{t("apiLogsQuery")}</h4>
            <KeyValueTable data={queryParams(log.query_string)} empty="—" />
          </div>
          <div className="space-y-2">
            <h4 className="text-sm font-medium">{t("apiLogsHeaders")}</h4>
            <KeyValueTable data={log.request_headers} empty="—" />
          </div>
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <h4 className="text-sm font-medium">{t("apiLogsBody")}</h4>
              {log.request_body && (
                <Button size="sm" variant="ghost" className="h-7" onClick={() => copyText(log.request_body ?? "", t)}>
                  <Copy className="h-3.5 w-3.5" />
                </Button>
              )}
            </div>
            <CodeBlock content={prettyBody(log.request_body)} empty={t("apiLogsNoBody")} />
          </div>
        </TabsContent>

        <TabsContent value="response" className="mt-4 space-y-4">
          <div className="space-y-2">
            <h4 className="text-sm font-medium">{t("apiLogsHeaders")}</h4>
            <KeyValueTable data={log.response_headers} empty="—" />
          </div>
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <h4 className="text-sm font-medium">{t("apiLogsBody")}</h4>
              {log.response_body && (
                <Button size="sm" variant="ghost" className="h-7" onClick={() => copyText(log.response_body ?? "", t)}>
                  <Copy className="h-3.5 w-3.5" />
                </Button>
              )}
            </div>
            <CodeBlock content={prettyBody(log.response_body)} empty={t("apiLogsNoBody")} />
          </div>
        </TabsContent>

        {log.upstream && (
          <TabsContent value="onec" className="mt-4">
            <OneCView log={log} up={log.upstream} t={t} />
          </TabsContent>
        )}

        {log.error && (
          <TabsContent value="error" className="mt-4">
            <CodeBlock content={log.error} empty="—" />
          </TabsContent>
        )}
      </Tabs>
    </div>
  );
}

function AdminApiLogsPage() {
  const { t } = useSettings();
  const isMobile = useIsMobile();
  const queryClient = useQueryClient();

  // ---- filter holati ----
  const [search, setSearch] = useState("");
  const [path, setPath] = useState("");
  const [ip, setIp] = useState("");
  const [username, setUsername] = useState("");
  const [bodySearch, setBodySearch] = useState("");
  const [minDuration, setMinDuration] = useState("");
  const [maxDuration, setMaxDuration] = useState("");
  const [companyId, setCompanyId] = useState("all");
  const [branchId, setBranchId] = useState("all");
  const [userId, setUserId] = useState("all");
  const [userType, setUserType] = useState("all");
  const [route, setRoute] = useState("all");
  const [methods, setMethods] = useState<string[]>([]);
  const [statusClasses, setStatusClasses] = useState<string[]>([]);
  const [statusCode, setStatusCode] = useState("all");
  const [errorsOnly, setErrorsOnly] = useState(false);
  const [auth, setAuth] = useState<"all" | "yes" | "no">("all");
  const [upstreamOnly, setUpstreamOnly] = useState(false);
  const [upstreamErrors, setUpstreamErrors] = useState(false);
  const [period, setPeriod] = useState<Period>(DEFAULT_PERIOD);
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");

  // ---- ko'rinish holati ----
  const [sortBy, setSortBy] = useState<ApiLogSortField>("created_at");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(() =>
    readStored(PAGE_SIZE_KEY, 50, (raw) => (PAGE_SIZES.includes(Number(raw)) ? Number(raw) : 50)),
  );
  const [autoRefresh, setAutoRefresh] = useState(() =>
    readStored(AUTO_REFRESH_KEY, 0, (raw) => (AUTO_REFRESH_OPTIONS.includes(Number(raw)) ? Number(raw) : 0)),
  );
  const [showStats, setShowStats] = useState(() => readStored(SHOW_STATS_KEY, true, (raw) => raw === "true"));
  const [showFilters, setShowFilters] = useState(false);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [clearOpen, setClearOpen] = useState(false);
  const [clearMode, setClearMode] = useState<ClearMode>("older");
  const [clearDays, setClearDays] = useState("7");
  const [exporting, setExporting] = useState(false);

  useEffect(() => writeStored(PAGE_SIZE_KEY, String(pageSize)), [pageSize]);
  useEffect(() => writeStored(AUTO_REFRESH_KEY, String(autoRefresh)), [autoRefresh]);
  useEffect(() => writeStored(SHOW_STATS_KEY, String(showStats)), [showStats]);

  const dSearch = useDebounced(search.trim());
  const dPath = useDebounced(path.trim());
  const dIp = useDebounced(ip.trim());
  const dUsername = useDebounced(username.trim());
  const dBodySearch = useDebounced(bodySearch.trim());
  const dMinDuration = useDebounced(minDuration);
  const dMaxDuration = useDebounced(maxDuration);

  const filters: ApiLogFilters = useMemo(
    () => ({
      search: dSearch || undefined,
      path: dPath || undefined,
      ip: dIp || undefined,
      username: dUsername || undefined,
      body_search: dBodySearch || undefined,
      min_duration: dMinDuration !== "" ? Number(dMinDuration) : undefined,
      max_duration: dMaxDuration !== "" ? Number(dMaxDuration) : undefined,
      company_id: companyId !== "all" ? Number(companyId) : undefined,
      branch_id: branchId !== "all" ? Number(branchId) : undefined,
      user_id: userId !== "all" ? Number(userId) : undefined,
      user_type: userType !== "all" ? [userType] : undefined,
      route: route !== "all" ? route : undefined,
      method: methods.length ? methods : undefined,
      status_class: statusClasses.length ? statusClasses : undefined,
      status_code: statusCode !== "all" ? [Number(statusCode)] : undefined,
      errors_only: errorsOnly || undefined,
      authenticated: auth === "all" ? undefined : auth === "yes",
      upstream_only: upstreamOnly || undefined,
      upstream_errors: upstreamErrors || undefined,
      since_minutes: PERIOD_MINUTES[period],
      date_from: period === "custom" && dateFrom ? dateFrom : undefined,
      date_to: period === "custom" && dateTo ? dateTo : undefined,
    }),
    [
      dSearch, dPath, dIp, dUsername, dBodySearch, dMinDuration, dMaxDuration, companyId, branchId,
      userId, userType, route, methods, statusClasses, statusCode, errorsOnly, auth, upstreamOnly, upstreamErrors,
      period, dateFrom, dateTo,
    ],
  );

  const activeFilterCount = useMemo(
    () =>
      Object.entries(filters).filter(
        ([key, value]) => value !== undefined && !["since_minutes", "date_from", "date_to"].includes(key),
      ).length,
    [filters],
  );
  const hasAnyFilter = useMemo(() => Object.values(filters).some((v) => v !== undefined), [filters]);

  useEffect(() => setPage(1), [filters, pageSize, sortBy, sortDir]);

  const refetchInterval = autoRefresh > 0 ? autoRefresh : false;

  const { data: config } = useQuery({
    queryKey: ["api-logs-config"],
    queryFn: fetchApiLogConfig,
    refetchInterval,
  });
  const { data: options } = useQuery({
    queryKey: ["api-logs-filter-options"],
    queryFn: fetchApiLogFilterOptions,
    staleTime: 60_000,
  });

  const listQuery = { ...filters, page, page_size: pageSize, sort_by: sortBy, sort_dir: sortDir };
  const {
    data: logsPage,
    isLoading,
    isFetching,
    isError,
    refetch,
  } = useQuery({
    queryKey: ["api-logs", listQuery],
    queryFn: () => fetchApiLogs(listQuery),
    placeholderData: keepPreviousData,
    refetchInterval,
  });
  const { data: stats, refetch: refetchStats } = useQuery({
    queryKey: ["api-logs-stats", filters],
    queryFn: () => fetchApiLogStats(filters),
    enabled: showStats,
    placeholderData: keepPreviousData,
    refetchInterval: showStats ? refetchInterval : false,
  });
  const { data: detail, isLoading: isDetailLoading } = useQuery({
    queryKey: ["api-log", selectedId],
    queryFn: () => fetchApiLog(selectedId as number),
    enabled: selectedId !== null,
  });

  const invalidateAll = () => {
    for (const key of ["api-logs", "api-logs-stats", "api-logs-filter-options", "api-logs-config"]) {
      queryClient.invalidateQueries({ queryKey: [key] });
    }
  };

  const clearMutation = useMutation({
    mutationFn: () => {
      if (clearMode === "filtered") return clearApiLogs(filters);
      if (clearMode === "older") return clearApiLogs({}, { older_than_days: Math.max(0, Number(clearDays) || 0) });
      return clearApiLogs({}, { confirm_all: true });
    },
    onSuccess: (result) => {
      toast.success(`${result.deleted.toLocaleString()} ${t("apiLogsClearedCount")}`);
      setClearOpen(false);
      invalidateAll();
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const deleteMutation = useMutation({
    mutationFn: (id: number) => deleteApiLog(id),
    onSuccess: () => {
      toast.success(t("apiLogsDeleted"));
      setSelectedId(null);
      invalidateAll();
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const canClear = !!config?.can_clear;
  const isCompanyScoped = config?.scope_company_id !== null && config?.scope_company_id !== undefined;

  const branchOptions = useMemo(
    () =>
      (options?.branches ?? []).filter(
        (b) => companyId === "all" || companyId === "0" || b.company_id === Number(companyId),
      ),
    [options?.branches, companyId],
  );
  const userOptions = useMemo(
    () =>
      (options?.users ?? []).filter(
        (u) => u.id !== null && (companyId === "all" || companyId === "0" || u.company_id === Number(companyId)),
      ),
    [options?.users, companyId],
  );
  const methodOptions = useMemo(
    () => Array.from(new Set([...METHODS, ...(options?.methods ?? [])])),
    [options?.methods],
  );

  const resetFilters = () => {
    setSearch("");
    setPath("");
    setIp("");
    setUsername("");
    setBodySearch("");
    setMinDuration("");
    setMaxDuration("");
    setCompanyId("all");
    setBranchId("all");
    setUserId("all");
    setUserType("all");
    setRoute("all");
    setMethods([]);
    setStatusClasses([]);
    setStatusCode("all");
    setErrorsOnly(false);
    setAuth("all");
    setUpstreamOnly(false);
    setUpstreamErrors(false);
    setPeriod(DEFAULT_PERIOD);
    setDateFrom("");
    setDateTo("");
  };

  const applyEndpointFilter = (endpoint: string, method?: string) => {
    if ((options?.routes ?? []).includes(endpoint)) {
      setRoute(endpoint);
      setPath("");
    } else {
      setRoute("all");
      setPath(endpoint);
    }
    if (method) setMethods([method]);
  };

  const applyDetailFilter = (log: ApiLogDetail, kind: "user" | "endpoint" | "ip" | "company") => {
    if (kind === "user") {
      if (log.user_id !== null) {
        setUserId(String(log.user_id));
        setUsername("");
      } else {
        setUsername(log.username ?? "");
      }
    } else if (kind === "endpoint") {
      applyEndpointFilter(log.route ?? log.path, log.method);
    } else if (kind === "ip") {
      setIp(log.ip ?? "");
    } else if (kind === "company" && log.company_id !== null) {
      setCompanyId(String(log.company_id));
      setBranchId("all");
    }
    setShowFilters(true);
    setSelectedId(null);
  };

  const handleSort = (field: ApiLogSortField) => {
    if (sortBy === field) {
      setSortDir(sortDir === "asc" ? "desc" : "asc");
    } else {
      setSortBy(field);
      setSortDir(
        ["created_at", "duration_ms", "response_size", "upstream_duration"].includes(field) ? "desc" : "asc",
      );
    }
  };

  const handleRefresh = () => {
    refetch();
    if (showStats) refetchStats();
    queryClient.invalidateQueries({ queryKey: ["api-logs-filter-options"] });
  };

  const handleExport = async () => {
    setExporting(true);
    try {
      const blob = await exportApiLogs({ ...filters, sort_by: sortBy, sort_dir: sortDir, limit: 100_000 });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `api-logs-${format(new Date(), "yyyyMMdd-HHmmss")}.csv`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      toast.success(t("apiLogsExported"));
    } catch (err) {
      toast.error(err instanceof Error ? err.message : String(err));
    } finally {
      setExporting(false);
    }
  };

  const items = logsPage?.items ?? [];
  const total = logsPage?.total ?? 0;
  const pages = logsPage?.pages ?? 1;

  const chartData = useMemo(
    () =>
      (stats?.timeline ?? []).map((point) => ({
        label: formatBucket(point.bucket, stats?.timeline_unit ?? "hour"),
        total: point.total,
        errors: point.errors,
      })),
    [stats?.timeline, stats?.timeline_unit],
  );

  const successRate = stats && stats.total ? ((stats.success + stats.redirects) / stats.total) * 100 : 0;

  const sortHead = (field: ApiLogSortField, label: string, className?: string) => (
    <TableHead className={className}>
      <button
        type="button"
        onClick={() => handleSort(field)}
        className="inline-flex items-center gap-0.5 font-medium hover:text-foreground"
      >
        {label}
        {sortBy === field &&
          (sortDir === "asc" ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />)}
      </button>
    </TableHead>
  );

  const rowTone = (code: number) =>
    code >= 500 ? "bg-red-500/[0.04]" : code >= 400 ? "bg-amber-500/[0.04]" : undefined;

  return (
    <AdminGuard>
      <AdminLayout title={t("adminApiLogs")} subtitle={t("adminApiLogsSubtitle")}>
        <div className="space-y-4">
          {config && !config.enabled && (
            <div className="flex items-center gap-2 rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-sm text-amber-700 dark:text-amber-400">
              <AlertTriangle className="h-4 w-4 shrink-0" />
              {t("apiLogsDisabled")}
            </div>
          )}

          {/* ---- asosiy panel ---- */}
          <div className="flex flex-col gap-3 lg:flex-row lg:items-center">
            <div className="relative flex-1 min-w-0">
              <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
              <Input
                placeholder={t("apiLogsSearch")}
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                className="pl-9 pr-8"
              />
              {search && (
                <button
                  type="button"
                  onClick={() => setSearch("")}
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                >
                  <X className="h-4 w-4" />
                </button>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <Select value={period} onValueChange={(v) => setPeriod(v as Period)}>
                <SelectTrigger className="w-[150px]">
                  <Clock className="h-4 w-4 mr-1.5 text-muted-foreground" />
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {(Object.keys(PERIOD_LABELS) as Period[]).map((p) => (
                    <SelectItem key={p} value={p}>
                      {p === "custom" ? `${t("apiLogsPeriod")}…` : t(PERIOD_LABELS[p])}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>

              <Select value={String(autoRefresh)} onValueChange={(v) => setAutoRefresh(Number(v))}>
                <SelectTrigger className="w-[150px]" title={t("apiLogsAutoRefresh")}>
                  <RefreshCw className={cn("h-4 w-4 mr-1.5 text-muted-foreground", autoRefresh > 0 && "text-primary")} />
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {AUTO_REFRESH_OPTIONS.map((ms) => (
                    <SelectItem key={ms} value={String(ms)}>
                      {ms === 0 ? t("apiLogsOff") : `${ms / 1000} s`}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>

              <Button variant="outline" size="icon" onClick={handleRefresh} title={t("refresh")}>
                <RefreshCw className={cn("h-4 w-4", isFetching && "animate-spin")} />
              </Button>

              <Button
                variant={showFilters ? "secondary" : "outline"}
                onClick={() => setShowFilters((v) => !v)}
              >
                <Filter className="h-4 w-4 mr-1.5" />
                {t("apiLogsFilters")}
                {activeFilterCount > 0 && (
                  <Badge className="ml-1.5 h-5 min-w-5 px-1.5 text-[11px]">{activeFilterCount}</Badge>
                )}
              </Button>

              <Button
                variant={showStats ? "secondary" : "outline"}
                size="icon"
                onClick={() => setShowStats((v) => !v)}
                title={t("apiLogsTimeline")}
              >
                <BarChart3 className="h-4 w-4" />
              </Button>

              <Button variant="outline" onClick={handleExport} disabled={exporting || total === 0}>
                <Download className="h-4 w-4 mr-1.5" />
                {t("apiLogsExport")}
              </Button>

              {canClear && (
                <Button
                  variant="outline"
                  className="text-red-600 hover:text-red-600"
                  onClick={() => {
                    setClearMode(hasAnyFilter ? "filtered" : "older");
                    setClearOpen(true);
                  }}
                >
                  <Trash2 className="h-4 w-4 mr-1.5" />
                  {t("apiLogsClear")}
                </Button>
              )}
            </div>
          </div>

          {period === "custom" && (
            <div className="flex flex-wrap items-center gap-2">
              <Input
                type="datetime-local"
                value={dateFrom}
                onChange={(e) => setDateFrom(e.target.value)}
                className="w-[210px] h-9 text-sm"
              />
              <span className="text-sm text-muted-foreground">—</span>
              <Input
                type="datetime-local"
                value={dateTo}
                onChange={(e) => setDateTo(e.target.value)}
                className="w-[210px] h-9 text-sm"
              />
            </div>
          )}

          {/* ---- kengaytirilgan filtrlar ---- */}
          {showFilters && (
            <Card>
              <CardContent className="p-4 space-y-4">
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
                  {!isCompanyScoped && (
                    <div className="space-y-1.5">
                      <Label className="text-xs">{t("apiLogsCompany")}</Label>
                      <Select
                        value={companyId}
                        onValueChange={(v) => {
                          setCompanyId(v);
                          setBranchId("all");
                          setUserId("all");
                        }}
                      >
                        <SelectTrigger>
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="all">{t("apiLogsAllCompanies")}</SelectItem>
                          <SelectItem value="0">{t("apiLogsNoCompany")}</SelectItem>
                          {(options?.companies ?? []).map((c) => (
                            <SelectItem key={c.id} value={String(c.id)}>
                              {c.name ?? `#${c.id}`} ({c.count.toLocaleString()})
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </div>
                  )}

                  <div className="space-y-1.5">
                    <Label className="text-xs">{t("apiLogsBranch")}</Label>
                    <Select value={branchId} onValueChange={setBranchId}>
                      <SelectTrigger>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="all">{t("apiLogsAllBranches")}</SelectItem>
                        <SelectItem value="0">{t("apiLogsNoBranch")}</SelectItem>
                        {branchOptions.map((b) => (
                          <SelectItem key={b.id} value={String(b.id)}>
                            {b.name ?? `#${b.id}`} ({b.count.toLocaleString()})
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>

                  <div className="space-y-1.5">
                    <Label className="text-xs">{t("apiLogsUser")}</Label>
                    <Select value={userId} onValueChange={setUserId}>
                      <SelectTrigger>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="all">{t("apiLogsAllUsers")}</SelectItem>
                        {userOptions.map((u) => (
                          <SelectItem key={u.id} value={String(u.id)}>
                            {u.name ?? `#${u.id}`} ({u.count.toLocaleString()})
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>

                  <div className="space-y-1.5">
                    <Label className="text-xs">{t("apiLogsUserType")}</Label>
                    <Select value={userType} onValueChange={setUserType}>
                      <SelectTrigger>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="all">{t("apiLogsAllUserTypes")}</SelectItem>
                        {(options?.user_types ?? []).map((type) => (
                          <SelectItem key={type} value={type}>
                            {type}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>

                  <div className="space-y-1.5 sm:col-span-2">
                    <Label className="text-xs">{t("apiLogsEndpoint")}</Label>
                    <Select value={route} onValueChange={setRoute}>
                      <SelectTrigger>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="all">{t("apiLogsAllEndpoints")}</SelectItem>
                        {(options?.routes ?? []).map((r) => (
                          <SelectItem key={r} value={r} className="font-mono text-xs">
                            {r}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>

                  <div className="space-y-1.5">
                    <Label className="text-xs">{t("apiLogsStatus")}</Label>
                    <Select value={statusCode} onValueChange={setStatusCode}>
                      <SelectTrigger>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="all">{t("all")}</SelectItem>
                        {(options?.status_codes ?? []).map((code) => (
                          <SelectItem key={code} value={String(code)}>
                            {code}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>

                  <div className="space-y-1.5">
                    <Label className="text-xs">{t("apiLogsAuth")}</Label>
                    <Select value={auth} onValueChange={(v) => setAuth(v as "all" | "yes" | "no")}>
                      <SelectTrigger>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="all">{t("all")}</SelectItem>
                        <SelectItem value="yes">{t("apiLogsAuthOnly")}</SelectItem>
                        <SelectItem value="no">{t("apiLogsAnonymous")}</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>

                  <div className="space-y-1.5">
                    <Label className="text-xs">{t("apiLogsPath")}</Label>
                    <Input value={path} onChange={(e) => setPath(e.target.value)} placeholder="/api/v1/..." />
                  </div>

                  <div className="space-y-1.5">
                    <Label className="text-xs">{t("apiLogsIp")}</Label>
                    <Input value={ip} onChange={(e) => setIp(e.target.value)} placeholder="192.168." />
                  </div>

                  <div className="space-y-1.5">
                    <Label className="text-xs">Username</Label>
                    <Input value={username} onChange={(e) => setUsername(e.target.value)} />
                  </div>

                  <div className="space-y-1.5">
                    <Label className="text-xs">{t("apiLogsBodySearch")}</Label>
                    <Input value={bodySearch} onChange={(e) => setBodySearch(e.target.value)} />
                  </div>

                  <div className="space-y-1.5">
                    <Label className="text-xs">{t("apiLogsDuration")}</Label>
                    <div className="flex items-center gap-1.5">
                      <Input
                        type="number"
                        min={0}
                        value={minDuration}
                        onChange={(e) => setMinDuration(e.target.value)}
                        placeholder="min"
                      />
                      <span className="text-muted-foreground">—</span>
                      <Input
                        type="number"
                        min={0}
                        value={maxDuration}
                        onChange={(e) => setMaxDuration(e.target.value)}
                        placeholder="max"
                      />
                    </div>
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
                  <div className="flex items-center gap-2">
                    <span className="text-xs text-muted-foreground">{t("apiLogsMethod")}</span>
                    <ToggleGroup type="multiple" value={methods} onValueChange={setMethods} className="flex-wrap">
                      {methodOptions.map((m) => (
                        <ToggleGroupItem key={m} value={m} size="sm" className="font-mono text-xs h-7 px-2">
                          {m}
                        </ToggleGroupItem>
                      ))}
                    </ToggleGroup>
                  </div>

                  <div className="flex items-center gap-2">
                    <span className="text-xs text-muted-foreground">{t("apiLogsStatus")}</span>
                    <ToggleGroup type="multiple" value={statusClasses} onValueChange={setStatusClasses}>
                      {STATUS_CLASSES.map((c) => (
                        <ToggleGroupItem key={c} value={c} size="sm" className="font-mono text-xs h-7 px-2">
                          {c}
                        </ToggleGroupItem>
                      ))}
                    </ToggleGroup>
                  </div>

                  <label className="flex items-center gap-2 text-sm">
                    <Switch checked={errorsOnly} onCheckedChange={setErrorsOnly} />
                    {t("apiLogsErrorsOnly")}
                  </label>

                  <label className="flex items-center gap-2 text-sm">
                    <Switch checked={upstreamOnly} onCheckedChange={setUpstreamOnly} />
                    {t("apiLogsOneCOnly")}
                  </label>

                  <label className="flex items-center gap-2 text-sm">
                    <Switch checked={upstreamErrors} onCheckedChange={setUpstreamErrors} />
                    {t("apiLogsOneCErrors")}
                  </label>

                  <Button variant="ghost" size="sm" onClick={resetFilters} className="ml-auto">
                    <X className="h-4 w-4 mr-1" />
                    {t("apiLogsResetFilters")}
                  </Button>
                </div>
              </CardContent>
            </Card>
          )}

          {isCompanyScoped && (
            <p className="text-xs text-muted-foreground">{t("apiLogsScopeCompany")}</p>
          )}

          {/* ---- statistika ---- */}
          {showStats && stats && (
            <div className="space-y-4">
              <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                <StatCard
                  icon={<Activity className="h-4 w-4" />}
                  label={t("apiLogsTotal")}
                  value={stats.total.toLocaleString()}
                  hint={formatBytes(stats.total_response_bytes)}
                />
                <StatCard
                  icon={<CheckCircle2 className="h-4 w-4" />}
                  label={t("apiLogsSuccessRate")}
                  value={`${successRate.toFixed(1)}%`}
                  hint={`${(stats.success + stats.redirects).toLocaleString()}`}
                  tone="success"
                />
                <StatCard
                  icon={<AlertTriangle className="h-4 w-4" />}
                  label={t("apiLogsClientErrors")}
                  value={stats.client_errors.toLocaleString()}
                  tone="warning"
                />
                <StatCard
                  icon={<ServerCrash className="h-4 w-4" />}
                  label={t("apiLogsServerErrors")}
                  value={stats.server_errors.toLocaleString()}
                  tone="danger"
                />
                <StatCard
                  icon={<Clock className="h-4 w-4" />}
                  label={t("apiLogsAvgDuration")}
                  value={formatMs(stats.avg_duration_ms)}
                  hint={`max ${formatMs(stats.max_duration_ms)}`}
                />
                <StatCard
                  icon={<Gauge className="h-4 w-4" />}
                  label={t("apiLogsP95")}
                  value={formatMs(stats.p95_duration_ms)}
                />
                <StatCard
                  icon={<Users className="h-4 w-4" />}
                  label={t("apiLogsUniqueUsers")}
                  value={stats.unique_users.toLocaleString()}
                />
                <StatCard
                  icon={<Globe className="h-4 w-4" />}
                  label={t("apiLogsUniqueIps")}
                  value={stats.unique_ips.toLocaleString()}
                />
              </div>

              <div className="grid grid-cols-1 xl:grid-cols-5 gap-4">
                <Card className="xl:col-span-3">
                  <CardHeader className="pb-2">
                    <CardTitle className="text-base">{t("apiLogsTimeline")}</CardTitle>
                  </CardHeader>
                  <CardContent>
                    <div className="h-[240px]">
                      {chartData.length ? (
                        <ResponsiveContainer width="100%" height="100%">
                          <AreaChart data={chartData}>
                            <defs>
                              <linearGradient id="apiLogsTotalGradient" x1="0" y1="0" x2="0" y2="1">
                                <stop offset="5%" stopColor="var(--primary)" stopOpacity={0.3} />
                                <stop offset="95%" stopColor="var(--primary)" stopOpacity={0} />
                              </linearGradient>
                              <linearGradient id="apiLogsErrorGradient" x1="0" y1="0" x2="0" y2="1">
                                <stop offset="5%" stopColor="#ef4444" stopOpacity={0.3} />
                                <stop offset="95%" stopColor="#ef4444" stopOpacity={0} />
                              </linearGradient>
                            </defs>
                            <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" vertical={false} />
                            <XAxis
                              dataKey="label"
                              stroke="var(--muted-foreground)"
                              fontSize={11}
                              tickLine={false}
                              axisLine={false}
                              minTickGap={24}
                            />
                            <YAxis
                              stroke="var(--muted-foreground)"
                              fontSize={11}
                              tickLine={false}
                              axisLine={false}
                              allowDecimals={false}
                              width={40}
                            />
                            <ChartTooltip
                              contentStyle={{
                                background: "var(--card)",
                                border: "1px solid var(--border)",
                                borderRadius: 8,
                                color: "var(--foreground)",
                              }}
                            />
                            <Area
                              type="monotone"
                              dataKey="total"
                              name={t("apiLogsRequests")}
                              stroke="var(--primary)"
                              fill="url(#apiLogsTotalGradient)"
                              strokeWidth={2}
                            />
                            <Area
                              type="monotone"
                              dataKey="errors"
                              name={t("apiLogsErrors")}
                              stroke="#ef4444"
                              fill="url(#apiLogsErrorGradient)"
                              strokeWidth={2}
                            />
                          </AreaChart>
                        </ResponsiveContainer>
                      ) : (
                        <div className="flex h-full items-center justify-center text-sm text-muted-foreground">
                          {t("noData")}
                        </div>
                      )}
                    </div>
                  </CardContent>
                </Card>

                <Card className="xl:col-span-2">
                  <CardContent className="pt-4">
                    <Tabs defaultValue="top">
                      <TabsList className="flex-wrap h-auto w-full justify-start">
                        <TabsTrigger value="top">{t("apiLogsTopEndpoints")}</TabsTrigger>
                        <TabsTrigger value="slow">{t("apiLogsSlowest")}</TabsTrigger>
                        <TabsTrigger value="errors">{t("apiLogsErrorEndpoints")}</TabsTrigger>
                        <TabsTrigger value="users">{t("apiLogsTopUsers")}</TabsTrigger>
                        {!isCompanyScoped && <TabsTrigger value="companies">{t("apiLogsTopCompanies")}</TabsTrigger>}
                      </TabsList>
                      <TabsContent value="top" className="mt-3">
                        <EndpointList
                          items={stats.top_endpoints}
                          metric="count"
                          onSelect={(item) => applyEndpointFilter(item.endpoint, item.method)}
                          t={t}
                        />
                      </TabsContent>
                      <TabsContent value="slow" className="mt-3">
                        <EndpointList
                          items={stats.slowest_endpoints}
                          metric="avg"
                          onSelect={(item) => applyEndpointFilter(item.endpoint, item.method)}
                          t={t}
                        />
                      </TabsContent>
                      <TabsContent value="errors" className="mt-3">
                        <EndpointList
                          items={stats.error_endpoints}
                          metric="errors"
                          onSelect={(item) => {
                            applyEndpointFilter(item.endpoint, item.method);
                            setErrorsOnly(true);
                          }}
                          t={t}
                        />
                      </TabsContent>
                      <TabsContent value="users" className="mt-3">
                        {stats.top_users.length ? (
                          <div className="divide-y">
                            {stats.top_users.map((u) => (
                              <button
                                key={`${u.user_id}-${u.username}`}
                                type="button"
                                className="flex w-full items-center gap-3 px-1 py-2 text-left hover:bg-muted/50 rounded"
                                onClick={() => {
                                  if (u.user_id !== null) setUserId(String(u.user_id));
                                  else setUsername(u.username ?? "");
                                }}
                              >
                                <UserIcon className="h-4 w-4 text-muted-foreground shrink-0" />
                                <span className="flex-1 truncate text-sm">{u.username}</span>
                                {u.user_type && (
                                  <Badge variant="outline" className="text-[10px]">
                                    {u.user_type}
                                  </Badge>
                                )}
                                <span className="w-16 text-right text-xs tabular-nums text-muted-foreground">
                                  {u.count.toLocaleString()}
                                </span>
                                <span
                                  className={cn(
                                    "w-10 text-right text-xs tabular-nums",
                                    u.error_count ? "text-red-600 dark:text-red-400" : "text-muted-foreground",
                                  )}
                                >
                                  {u.error_count}
                                </span>
                              </button>
                            ))}
                          </div>
                        ) : (
                          <p className="py-6 text-center text-sm text-muted-foreground">{t("noData")}</p>
                        )}
                      </TabsContent>
                      {!isCompanyScoped && (
                        <TabsContent value="companies" className="mt-3">
                          {stats.top_companies.length ? (
                            <div className="divide-y">
                              {stats.top_companies.map((c) => (
                                <button
                                  key={`${c.company_id}`}
                                  type="button"
                                  className="flex w-full items-center gap-3 px-1 py-2 text-left hover:bg-muted/50 rounded"
                                  onClick={() => {
                                    setCompanyId(c.company_id === null ? "0" : String(c.company_id));
                                    setBranchId("all");
                                  }}
                                >
                                  <Building2 className="h-4 w-4 text-muted-foreground shrink-0" />
                                  <span className="flex-1 truncate text-sm">
                                    {c.company_name ?? (c.company_id === null ? t("apiLogsNoCompany") : `#${c.company_id}`)}
                                  </span>
                                  <span className="w-16 text-right text-xs tabular-nums text-muted-foreground">
                                    {c.count.toLocaleString()}
                                  </span>
                                  <span
                                    className={cn(
                                      "w-10 text-right text-xs tabular-nums",
                                      c.error_count ? "text-red-600 dark:text-red-400" : "text-muted-foreground",
                                    )}
                                  >
                                    {c.error_count}
                                  </span>
                                </button>
                              ))}
                            </div>
                          ) : (
                            <p className="py-6 text-center text-sm text-muted-foreground">{t("noData")}</p>
                          )}
                        </TabsContent>
                      )}
                    </Tabs>
                  </CardContent>
                </Card>
              </div>
            </div>
          )}

          {/* ---- loglar ro'yxati ---- */}
          <Card>
            <CardContent className="p-0">
              {isLoading ? (
                <div className="flex items-center justify-center p-12">
                  <div className="h-8 w-8 animate-spin rounded-full border-4 border-primary border-t-transparent" />
                </div>
              ) : isError ? (
                <div className="flex items-center justify-center gap-2 p-12 text-sm text-red-600">
                  <AlertTriangle className="h-4 w-4" />
                  {t("apiLogsLoadError")}
                </div>
              ) : !items.length ? (
                <div className="p-12 text-center text-sm text-muted-foreground">{t("apiLogsEmpty")}</div>
              ) : isMobile ? (
                <div className="divide-y">
                  {items.map((log) => (
                    <button
                      key={log.id}
                      type="button"
                      onClick={() => setSelectedId(log.id)}
                      className={cn("w-full space-y-1.5 p-4 text-left hover:bg-muted/50", rowTone(log.status_code))}
                    >
                      <div className="flex items-center gap-2">
                        <MethodBadge method={log.method} />
                        <StatusBadge code={log.status_code} />
                        <span className={cn("ml-auto text-xs tabular-nums", durationClass(log.duration_ms))}>
                          {formatMs(log.duration_ms)}
                        </span>
                      </div>
                      <p className="font-mono text-xs break-all">{log.path}</p>
                      <div className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-muted-foreground">
                        <span>{formatDateTime(log.created_at)}</span>
                        <span>{log.username ?? t("apiLogsAnonymousUser")}</span>
                        {log.company_name && <span>{log.company_name}</span>}
                        {log.ip && <span className="font-mono">{log.ip}</span>}
                        {log.upstream_url && (
                          <span className="inline-flex items-center gap-1">
                            <Server className="h-3 w-3" />
                            1C <OneCCell log={log} t={t} />
                          </span>
                        )}
                      </div>
                    </button>
                  ))}
                </div>
              ) : (
                <Table>
                  <TableHeader>
                    <TableRow>
                      {sortHead("created_at", t("apiLogsTime"), "w-[170px]")}
                      {sortHead("method", t("apiLogsMethod"), "w-[80px]")}
                      {sortHead("path", t("apiLogsPath"))}
                      {sortHead("status_code", t("apiLogsStatus"), "w-[80px]")}
                      {sortHead("duration_ms", t("apiLogsDurationCol"), "w-[100px] text-right")}
                      {sortHead("upstream_duration", "1C", "text-right")}
                      {sortHead("username", t("apiLogsUser"))}
                      {!isCompanyScoped && sortHead("company", t("apiLogsCompany"))}
                      {sortHead("branch", t("apiLogsBranch"))}
                      {sortHead("ip", t("apiLogsIp"))}
                      {sortHead("response_size", t("apiLogsSize"), "text-right")}
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {items.map((log: ApiLogItem) => (
                      <TableRow
                        key={log.id}
                        onClick={() => setSelectedId(log.id)}
                        className={cn("cursor-pointer", rowTone(log.status_code))}
                      >
                        <TableCell className="whitespace-nowrap text-xs tabular-nums">
                          {formatDateTime(log.created_at)}
                        </TableCell>
                        <TableCell>
                          <MethodBadge method={log.method} />
                        </TableCell>
                        <TableCell className="max-w-[420px]">
                          <div className="flex items-center gap-1.5">
                            {log.has_error && <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-red-500" />}
                            <span className="truncate font-mono text-xs" title={log.path}>
                              {log.path}
                            </span>
                          </div>
                          {log.query_string && (
                            <p className="truncate font-mono text-[11px] text-muted-foreground" title={log.query_string}>
                              ?{log.query_string}
                            </p>
                          )}
                        </TableCell>
                        <TableCell>
                          <StatusBadge code={log.status_code} />
                        </TableCell>
                        <TableCell className={cn("text-right text-xs tabular-nums", durationClass(log.duration_ms))}>
                          {formatMs(log.duration_ms)}
                        </TableCell>
                        <TableCell className="text-right whitespace-nowrap">
                          <OneCCell log={log} t={t} />
                        </TableCell>
                        <TableCell className="text-xs">
                          {log.username ? (
                            <div>
                              <p className="truncate max-w-[160px]">{log.username}</p>
                              {log.user_type && <p className="text-[11px] text-muted-foreground">{log.user_type}</p>}
                            </div>
                          ) : (
                            <span className="text-muted-foreground">{t("apiLogsAnonymousUser")}</span>
                          )}
                        </TableCell>
                        {!isCompanyScoped && (
                          <TableCell className="text-xs truncate max-w-[160px]">
                            {log.company_name ?? (log.company_id !== null ? `#${log.company_id}` : "—")}
                          </TableCell>
                        )}
                        <TableCell className="text-xs truncate max-w-[140px]">
                          {log.branch_name ?? (log.branch_id !== null ? `#${log.branch_id}` : "—")}
                        </TableCell>
                        <TableCell className="font-mono text-xs">{log.ip ?? "—"}</TableCell>
                        <TableCell className="text-right text-xs tabular-nums text-muted-foreground">
                          {formatBytes(log.response_size)}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
            </CardContent>

            {/* ---- sahifalash ---- */}
            <div className="flex flex-col gap-3 border-t px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
              <div className="flex flex-wrap items-center gap-3 text-sm text-muted-foreground">
                <span>
                  {t("total")}: <span className="font-medium text-foreground">{total.toLocaleString()}</span>
                </span>
                {config && (
                  <span className="text-xs">
                    {t("apiLogsRetention")}:{" "}
                    {config.retention_days > 0 ? `${config.retention_days} ${t("apiLogsDays")}` : t("apiLogsUnlimited")}
                    {config.dropped > 0 && ` · ${config.dropped.toLocaleString()} ${t("apiLogsDropped")}`}
                  </span>
                )}
              </div>
              <div className="flex items-center gap-2">
                <span className="text-xs text-muted-foreground">{t("apiLogsPageSize")}</span>
                <Select value={String(pageSize)} onValueChange={(v) => setPageSize(Number(v))}>
                  <SelectTrigger className="h-8 w-[76px]">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {PAGE_SIZES.map((size) => (
                      <SelectItem key={size} value={String(size)}>
                        {size}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
                <Button variant="outline" size="icon" className="h-8 w-8" disabled={page <= 1} onClick={() => setPage(1)}>
                  <ChevronsLeft className="h-4 w-4" />
                </Button>
                <Button
                  variant="outline"
                  size="icon"
                  className="h-8 w-8"
                  disabled={page <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                >
                  <ChevronLeft className="h-4 w-4" />
                </Button>
                <span className="min-w-[72px] text-center text-sm tabular-nums">
                  {page} / {pages}
                </span>
                <Button
                  variant="outline"
                  size="icon"
                  className="h-8 w-8"
                  disabled={page >= pages}
                  onClick={() => setPage((p) => Math.min(pages, p + 1))}
                >
                  <ChevronRight className="h-4 w-4" />
                </Button>
                <Button
                  variant="outline"
                  size="icon"
                  className="h-8 w-8"
                  disabled={page >= pages}
                  onClick={() => setPage(pages)}
                >
                  <ChevronsRight className="h-4 w-4" />
                </Button>
              </div>
            </div>
          </Card>
        </div>

        {/* ---- bitta log tafsilotlari ---- */}
        <Sheet open={selectedId !== null} onOpenChange={(open) => !open && setSelectedId(null)}>
          <SheetContent side="right" className="w-full sm:max-w-3xl overflow-y-auto">
            <SheetHeader className="mb-4">
              <SheetTitle className="flex flex-wrap items-center gap-2 text-base">
                {detail ? (
                  <>
                    <MethodBadge method={detail.method} />
                    <span className="font-mono text-sm break-all">{detail.path}</span>
                    <StatusBadge code={detail.status_code} />
                  </>
                ) : (
                  t("apiLogsDetail")
                )}
              </SheetTitle>
              <SheetDescription>{detail ? formatDateTime(detail.created_at) : t("loading")}</SheetDescription>
            </SheetHeader>
            {isDetailLoading || !detail ? (
              <div className="flex items-center justify-center p-12">
                <div className="h-8 w-8 animate-spin rounded-full border-4 border-primary border-t-transparent" />
              </div>
            ) : (
              <LogDetailView
                log={detail}
                t={t}
                canDelete={canClear}
                onDelete={() => deleteMutation.mutate(detail.id)}
                onFilter={(kind) => applyDetailFilter(detail, kind)}
              />
            )}
          </SheetContent>
        </Sheet>

        {/* ---- tozalash dialogi ---- */}
        <Dialog open={clearOpen} onOpenChange={setClearOpen}>
          <DialogContent>
            <DialogHeader>
              <DialogTitle>{t("apiLogsClearTitle")}</DialogTitle>
              <DialogDescription>{t("apiLogsClearDesc")}</DialogDescription>
            </DialogHeader>
            <RadioGroup value={clearMode} onValueChange={(v) => setClearMode(v as ClearMode)} className="space-y-2">
              <label
                className={cn(
                  "flex items-start gap-3 rounded-lg border p-3",
                  hasAnyFilter ? "cursor-pointer" : "opacity-60",
                )}
              >
                <RadioGroupItem value="filtered" disabled={!hasAnyFilter} className="mt-0.5" />
                <div>
                  <p className="text-sm font-medium">{t("apiLogsClearFiltered")}</p>
                  <p className="text-xs text-muted-foreground">
                    {hasAnyFilter ? `${total.toLocaleString()} ${t("apiLogsRequests").toLowerCase()}` : t("apiLogsClearNoFilters")}
                  </p>
                </div>
              </label>
              <label className="flex items-start gap-3 rounded-lg border p-3 cursor-pointer">
                <RadioGroupItem value="older" className="mt-0.5" />
                <div className="flex-1 space-y-2">
                  <p className="text-sm font-medium">{t("apiLogsClearOlder")}</p>
                  <div className="flex items-center gap-2">
                    <Input
                      type="number"
                      min={0}
                      value={clearDays}
                      onChange={(e) => setClearDays(e.target.value)}
                      onFocus={() => setClearMode("older")}
                      className="h-8 w-24"
                    />
                    <span className="text-sm text-muted-foreground">{t("apiLogsDays")}</span>
                  </div>
                </div>
              </label>
              <label className="flex items-start gap-3 rounded-lg border border-red-500/30 p-3 cursor-pointer">
                <RadioGroupItem value="all" className="mt-0.5" />
                <p className="text-sm font-medium text-red-600 dark:text-red-400">{t("apiLogsClearAll")}</p>
              </label>
            </RadioGroup>
            <DialogFooter>
              <Button variant="outline" onClick={() => setClearOpen(false)}>
                {t("cancel")}
              </Button>
              <Button
                variant="destructive"
                disabled={clearMutation.isPending || (clearMode === "filtered" && !hasAnyFilter)}
                onClick={() => clearMutation.mutate()}
              >
                <Trash2 className="h-4 w-4 mr-1.5" />
                {t("apiLogsClear")}
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      </AdminLayout>
    </AdminGuard>
  );
}
