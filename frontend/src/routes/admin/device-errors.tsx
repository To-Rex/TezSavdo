import { createFileRoute } from "@tanstack/react-router";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { format } from "date-fns";
import {
  Activity,
  AlertOctagon,
  AlertTriangle,
  Barcode,
  Bell,
  BellOff,
  Building2,
  ChevronLeft,
  ChevronRight,
  Clock,
  Copy,
  Eye,
  Pause,
  Play,
  Radio,
  RefreshCw,
  Search,
  Smartphone,
  Trash2,
  User as UserIcon,
  WifiOff,
  X,
} from "lucide-react";
import { AdminGuard } from "@/features/admin/admin-guard";
import { AdminLayout } from "@/features/admin/admin-layout";
import { useAdminAuth } from "@/features/admin/auth";
import {
  clearDeviceErrors,
  deleteDeviceError,
  fetchDeviceErrors,
  getDeviceErrorsWsUrl,
  type DeviceErrorCategory,
  type DeviceErrorItem,
  type DeviceErrorSeverity,
  type DeviceErrorStats,
} from "@/lib/admin-api";
import { useSettings } from "@/lib/settings";
import { cn } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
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

export const Route = createFileRoute("/admin/device-errors")({
  component: AdminDeviceErrorsPage,
});

const CATEGORY_META: Record<
  DeviceErrorCategory | "all",
  { label: string; badgeClass: string }
> = {
  all: { label: "Hammasi", badgeClass: "bg-secondary text-secondary-foreground" },
  scan_not_found: {
    label: "Skan topilmadi",
    badgeClass: "bg-red-500/15 text-red-700 dark:text-red-300 border-red-500/30",
  },
  out_of_stock: {
    label: "Qoldiq 0",
    badgeClass: "bg-amber-500/15 text-amber-700 dark:text-amber-300 border-amber-500/30",
  },
  stock_limit: {
    label: "Qoldiq limiti",
    badgeClass: "bg-orange-500/15 text-orange-700 dark:text-orange-300 border-orange-500/30",
  },
  asl_belgi: {
    label: "Asl Belgi QR",
    badgeClass: "bg-purple-500/15 text-purple-700 dark:text-purple-300 border-purple-500/30",
  },
  sync: {
    label: "Sinxronizatsiya",
    badgeClass: "bg-blue-500/15 text-blue-700 dark:text-blue-300 border-blue-500/30",
  },
  order: {
    label: "Buyurtma / Sotuv",
    badgeClass: "bg-rose-500/15 text-rose-700 dark:text-rose-300 border-rose-500/30",
  },
  network: {
    label: "Tarmoq",
    badgeClass: "bg-slate-500/15 text-slate-700 dark:text-slate-300 border-slate-500/30",
  },
  crash: {
    label: "Ilova xatosi (Crash)",
    badgeClass: "bg-red-600/20 text-red-700 dark:text-red-300 border-red-600/40 font-semibold",
  },
  other: {
    label: "Boshqa",
    badgeClass: "bg-muted text-muted-foreground",
  },
};

const SEVERITY_META: Record<DeviceErrorSeverity, { label: string; className: string }> = {
  critical: {
    label: "Kritik",
    className: "bg-red-600 text-white hover:bg-red-600",
  },
  error: {
    label: "Xato",
    className: "bg-red-500/15 text-red-700 dark:text-red-300 border-red-500/30",
  },
  warning: {
    label: "Ogohlantirish",
    className: "bg-amber-500/15 text-amber-700 dark:text-amber-300 border-amber-500/30",
  },
};

const CATEGORIES: (DeviceErrorCategory | "all")[] = [
  "all",
  "scan_not_found",
  "out_of_stock",
  "stock_limit",
  "asl_belgi",
  "sync",
  "order",
  "network",
  "crash",
  "other",
];

type WsState = "connecting" | "live" | "disconnected";

function fmtTime(iso: string): string {
  try {
    return format(new Date(iso), "dd.MM.yyyy HH:mm:ss");
  } catch {
    return iso;
  }
}

function fmtShortTime(iso: string): string {
  try {
    return format(new Date(iso), "HH:mm:ss");
  } catch {
    return iso;
  }
}

function barcodeOf(item: DeviceErrorItem): string | null {
  if (item.barcode && item.barcode.trim()) return item.barcode.trim();
  const raw = item.details?.barcode ?? item.details?.qr_code;
  if (typeof raw === "string" && raw.trim()) return raw.trim();
  return null;
}

function AdminDeviceErrorsPage() {
  const { t } = useSettings();
  const { session } = useAdminAuth();
  const qc = useQueryClient();

  const [category, setCategory] = useState<string>("all");
  const [severity, setSeverity] = useState<string>("all");
  const [sinceMinutes, setSinceMinutes] = useState<string>("4320"); // 3 kun
  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const pageSize = 50;

  const [wsState, setWsState] = useState<WsState>("connecting");
  const [paused, setPaused] = useState(false);
  const [alertsOn, setAlertsOn] = useState(true);
  const [liveItems, setLiveItems] = useState<DeviceErrorItem[]>([]);
  const [buffered, setBuffered] = useState<DeviceErrorItem[]>([]);
  const [freshIds, setFreshIds] = useState<Set<number>>(new Set());
  const [liveStatsOverride, setLiveStatsOverride] = useState<DeviceErrorStats | null>(null);
  const [selected, setSelected] = useState<DeviceErrorItem | null>(null);
  const [clearOpen, setClearOpen] = useState(false);

  const pausedRef = useRef(paused);
  const alertsRef = useRef(alertsOn);
  pausedRef.current = paused;
  alertsRef.current = alertsOn;

  useEffect(() => {
    const id = setTimeout(() => {
      setSearch(searchInput.trim());
      setPage(1);
    }, 250);
    return () => clearTimeout(id);
  }, [searchInput]);

  const queryParams = useMemo(
    () => ({
      page,
      page_size: pageSize,
      category: category === "all" ? undefined : category,
      severity: severity === "all" ? undefined : severity,
      search: search || undefined,
      since_minutes: sinceMinutes === "all" ? undefined : Number(sinceMinutes),
    }),
    [page, pageSize, category, severity, search, sinceMinutes],
  );

  const { data, isFetching, refetch } = useQuery({
    queryKey: ["admin-device-errors", queryParams],
    queryFn: () => fetchDeviceErrors(queryParams),
    placeholderData: keepPreviousData,
  });

  // Reset live prepend list whenever page/filters reload fresh server data
  useEffect(() => {
    if (data) {
      setLiveItems([]);
      setLiveStatsOverride(null);
    }
  }, [data]);

  const matchesCurrentFilters = useCallback(
    (item: DeviceErrorItem) => {
      if (category !== "all" && item.category !== category) return false;
      if (severity !== "all" && item.severity !== severity) return false;
      if (search) {
        const q = search.toLowerCase();
        const hay = [
          item.message,
          item.code,
          item.barcode,
          item.product_name,
          item.device_id,
          item.username,
          item.company_name,
          item.screen,
          item.ip,
        ]
          .filter(Boolean)
          .join(" ")
          .toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    },
    [category, severity, search],
  );

  const matchesRef = useRef(matchesCurrentFilters);
  matchesRef.current = matchesCurrentFilters;

  // Real-time WebSocket with auto-reconnect
  useEffect(() => {
    const url = getDeviceErrorsWsUrl();
    if (!url) {
      setWsState("disconnected");
      return;
    }

    let ws: WebSocket | null = null;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
    let pingTimer: ReturnType<typeof setInterval> | null = null;
    let closed = false;
    let attempt = 0;

    const connect = () => {
      if (closed) return;
      setWsState("connecting");
      ws = new WebSocket(url);

      ws.onopen = () => {
        attempt = 0;
        setWsState("live");
        pingTimer = setInterval(() => {
          if (ws && ws.readyState === WebSocket.OPEN) {
            ws.send("ping");
          }
        }, 25000);
      };

      ws.onmessage = (ev) => {
        if (ev.data === "pong") return;
        try {
          const msg = JSON.parse(ev.data);
          if (msg.type === "hello" && msg.stats) {
            setLiveStatsOverride(msg.stats);
          } else if (msg.type === "error" && msg.item) {
            const item = msg.item as DeviceErrorItem;
            setLiveStatsOverride((prev) => {
              const base = prev ?? data?.stats;
              if (!base) return prev;
              return {
                ...base,
                total: base.total + 1,
                last_hour: base.last_hour + 1,
                critical_count: base.critical_count + (item.severity === "critical" ? 1 : 0),
                error_count: base.error_count + (item.severity === "error" ? 1 : 0),
                warning_count: base.warning_count + (item.severity === "warning" ? 1 : 0),
                by_category: {
                  ...base.by_category,
                  [item.category]: (base.by_category[item.category] ?? 0) + 1,
                },
              };
            });

            if (alertsRef.current) {
              const meta = CATEGORY_META[item.category] ?? CATEGORY_META.other;
              const who = item.username || item.device_id || "Qurilma";
              const bc = item.barcode ? ` · ${item.barcode}` : "";
              toast.error(`${meta.label}: ${who}${bc}`, {
                description: item.message || item.code,
                duration: 4500,
              });
            }

            if (pausedRef.current) {
              setBuffered((prev) => [item, ...prev].slice(0, 200));
            } else if (matchesRef.current(item)) {
              setLiveItems((prev) => [item, ...prev.filter((x) => x.id !== item.id)].slice(0, 100));
              setFreshIds((prev) => {
                const next = new Set(prev);
                next.add(item.id);
                return next;
              });
              setTimeout(() => {
                setFreshIds((prev) => {
                  const next = new Set(prev);
                  next.delete(item.id);
                  return next;
                });
              }, 3500);
            }
          } else if (msg.type === "cleared" || msg.type === "deleted") {
            qc.invalidateQueries({ queryKey: ["admin-device-errors"] });
          }
        } catch {
          // ignore non-JSON frames
        }
      };

      ws.onclose = () => {
        if (pingTimer) clearInterval(pingTimer);
        if (closed) return;
        setWsState("disconnected");
        attempt += 1;
        const delay = Math.min(15000, 1000 * Math.pow(1.6, attempt));
        reconnectTimer = setTimeout(connect, delay);
      };

      ws.onerror = () => {
        ws?.close();
      };
    };

    connect();

    return () => {
      closed = true;
      if (pingTimer) clearInterval(pingTimer);
      if (reconnectTimer) clearTimeout(reconnectTimer);
      ws?.close();
    };
  }, [qc]);

  const handleTogglePause = () => {
    if (paused) {
      if (buffered.length > 0) {
        const matched = buffered.filter(matchesCurrentFilters);
        setLiveItems((prev) => {
          const seen = new Set(prev.map((x) => x.id));
          return [...matched.filter((x) => !seen.has(x.id)), ...prev].slice(0, 100);
        });
        setBuffered([]);
      }
      setPaused(false);
    } else {
      setPaused(true);
    }
  };

  const deleteMut = useMutation({
    mutationFn: (id: number) => deleteDeviceError(id),
    onSuccess: (_res, id) => {
      setLiveItems((prev) => prev.filter((x) => x.id !== id));
      if (selected?.id === id) setSelected(null);
      qc.invalidateQueries({ queryKey: ["admin-device-errors"] });
      toast.success("Xato o'chirildi");
    },
    onError: (e: Error) => toast.error(e.message),
  });

  const clearMut = useMutation({
    mutationFn: (onlyCategory: boolean) =>
      clearDeviceErrors(onlyCategory && category !== "all" ? { category } : {}),
    onSuccess: (res) => {
      setLiveItems([]);
      setBuffered([]);
      setSelected(null);
      setClearOpen(false);
      qc.invalidateQueries({ queryKey: ["admin-device-errors"] });
      toast.success(`${res.deleted} ta yozuv tozalandi`);
    },
    onError: (e: Error) => toast.error(e.message),
  });

  const displayedItems = useMemo(() => {
    const base = data?.items ?? [];
    if (page !== 1 || liveItems.length === 0) return base;
    const seen = new Set(liveItems.map((x) => x.id));
    return [...liveItems, ...base.filter((x) => !seen.has(x.id))].slice(0, pageSize);
  }, [data?.items, liveItems, page, pageSize]);

  const stats = liveStatsOverride ?? data?.stats;
  const isSuperadmin =
    session?.user_type?.toUpperCase() === "SUPERADMIN" || Boolean(stats?.can_clear);

  const copyVal = (text: string, label = "Nusxalandi") => {
    navigator.clipboard?.writeText(text).then(() => toast.success(label));
  };

  return (
    <AdminGuard>
      <AdminLayout
        title={t("adminDeviceErrors")}
        subtitle={t("adminDeviceErrorsSubtitle")}
      >
        <div className="space-y-4">
          {/* Top Realtime Control Bar */}
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border bg-card px-4 py-3">
            <div className="flex flex-wrap items-center gap-2.5">
              <span
                className={cn(
                  "inline-flex items-center gap-2 rounded-full border px-3 py-1 text-xs font-semibold",
                  wsState === "live"
                    ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                    : wsState === "connecting"
                      ? "border-amber-500/30 bg-amber-500/10 text-amber-700 dark:text-amber-300"
                      : "border-red-500/30 bg-red-500/10 text-red-700 dark:text-red-300",
                )}
              >
                {wsState === "live" ? (
                  <>
                    <span className="relative flex h-2 w-2">
                      <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-500 opacity-75" />
                      <span className="relative inline-flex h-2 w-2 rounded-full bg-emerald-500" />
                    </span>
                    Jonli (Real-time)
                  </>
                ) : wsState === "connecting" ? (
                  <>
                    <Radio className="h-3.5 w-3.5 animate-pulse" />
                    Ulanmoqda…
                  </>
                ) : (
                  <>
                    <WifiOff className="h-3.5 w-3.5" />
                    Qayta ulanmoqda…
                  </>
                )}
              </span>

              {stats && (
                <span className="text-xs text-muted-foreground">
                  Saqlash: <b>{stats.storage}</b> · {stats.retention_days} kun · maks {stats.max_entries} ta
                </span>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <Button
                variant={paused ? "default" : "outline"}
                size="sm"
                onClick={handleTogglePause}
                className="gap-1.5"
              >
                {paused ? <Play className="h-3.5 w-3.5" /> : <Pause className="h-3.5 w-3.5" />}
                {paused ? `Davom ettirish${buffered.length ? ` (+${buffered.length})` : ""}` : "Pauza"}
              </Button>

              <Button
                variant="outline"
                size="sm"
                onClick={() => setAlertsOn((v) => !v)}
                className="gap-1.5"
                title="Yangi xato kelganda bildirishnoma"
              >
                {alertsOn ? <Bell className="h-3.5 w-3.5 text-emerald-600" /> : <BellOff className="h-3.5 w-3.5 text-muted-foreground" />}
                {alertsOn ? "Signal yoqiq" : "Signal o'chiq"}
              </Button>

              <Button
                variant="outline"
                size="sm"
                onClick={() => refetch()}
                disabled={isFetching}
                className="gap-1.5"
              >
                <RefreshCw className={cn("h-3.5 w-3.5", isFetching && "animate-spin")} />
                Yangilash
              </Button>

              {isSuperadmin && (
                <Button
                  variant="destructive"
                  size="sm"
                  onClick={() => setClearOpen(true)}
                  className="gap-1.5"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  Tozalash
                </Button>
              )}
            </div>
          </div>

          {/* KPI Cards */}
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Card>
              <CardHeader className="flex flex-row items-center justify-between pb-1">
                <CardTitle className="text-xs font-medium text-muted-foreground">Jami xatolar (3 kun)</CardTitle>
                <AlertTriangle className="h-4 w-4 text-red-500" />
              </CardHeader>
              <CardContent>
                <div className="text-2xl font-bold tabular-nums">{stats?.total ?? 0}</div>
                <p className="text-xs text-muted-foreground">
                  Limit: {stats?.max_entries ?? 1500} ta yozuv
                </p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="flex flex-row items-center justify-between pb-1">
                <CardTitle className="text-xs font-medium text-muted-foreground">Oxirgi 1 soatda</CardTitle>
                <Activity className="h-4 w-4 text-amber-500" />
              </CardHeader>
              <CardContent>
                <div className="text-2xl font-bold tabular-nums">{stats?.last_hour ?? 0}</div>
                <p className="text-xs text-muted-foreground">
                  Kritik: {stats?.critical_count ?? 0} · Xato: {stats?.error_count ?? 0}
                </p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="flex flex-row items-center justify-between pb-1">
                <CardTitle className="text-xs font-medium text-muted-foreground">Muammoli qurilmalar</CardTitle>
                <Smartphone className="h-4 w-4 text-blue-500" />
              </CardHeader>
              <CardContent>
                <div className="text-2xl font-bold tabular-nums">{stats?.unique_devices ?? 0}</div>
                <p className="text-xs text-muted-foreground">
                  Ochiq kuzatuvchilar: {stats?.active_ws_clients ?? 1}
                </p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="flex flex-row items-center justify-between pb-1">
                <CardTitle className="text-xs font-medium text-muted-foreground">Skan muammolari</CardTitle>
                <Barcode className="h-4 w-4 text-purple-500" />
              </CardHeader>
              <CardContent>
                <div className="text-2xl font-bold tabular-nums">
                  {(stats?.by_category?.scan_not_found ?? 0) +
                    (stats?.by_category?.out_of_stock ?? 0) +
                    (stats?.by_category?.stock_limit ?? 0) +
                    (stats?.by_category?.asl_belgi ?? 0)}
                </div>
                <p className="text-xs text-muted-foreground">
                  Topilmadi: {stats?.by_category?.scan_not_found ?? 0} · Qoldiq 0: {stats?.by_category?.out_of_stock ?? 0}
                </p>
              </CardContent>
            </Card>
          </div>

          {/* Quick Top Barcodes / Devices bar */}
          {stats && (stats.top_barcodes.length > 0 || stats.top_devices.length > 0) && (
            <div className="grid gap-3 md:grid-cols-2">
              {stats.top_barcodes.length > 0 && (
                <Card>
                  <CardContent className="pt-4">
                    <div className="mb-2 text-xs font-semibold text-muted-foreground">
                      Eng ko‘p xato bergan shtrix-kodlar (bosib filtrlang)
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {stats.top_barcodes.map((b) => (
                        <button
                          key={b.barcode}
                          type="button"
                          onClick={() => {
                            setSearchInput(b.barcode);
                            setSearch(b.barcode);
                            setPage(1);
                          }}
                          className="inline-flex items-center gap-1.5 rounded-md border bg-muted/50 px-2 py-1 font-mono text-xs hover:bg-accent"
                        >
                          <span>{b.barcode}</span>
                          <Badge variant="secondary" className="h-4 px-1 text-[10px]">
                            {b.count}
                          </Badge>
                        </button>
                      ))}
                    </div>
                  </CardContent>
                </Card>
              )}

              {stats.top_devices.length > 0 && (
                <Card>
                  <CardContent className="pt-4">
                    <div className="mb-2 text-xs font-semibold text-muted-foreground">
                      Eng ko‘p xato yuborgan qurilmalar
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {stats.top_devices.map((d) => (
                        <button
                          key={d.device}
                          type="button"
                          onClick={() => {
                            setSearchInput(d.device);
                            setSearch(d.device);
                            setPage(1);
                          }}
                          className="inline-flex items-center gap-1.5 rounded-md border bg-muted/50 px-2 py-1 text-xs hover:bg-accent"
                        >
                          <Smartphone className="h-3 w-3 text-muted-foreground" />
                          <span className="font-mono">{d.device}</span>
                          <Badge variant="secondary" className="h-4 px-1 text-[10px]">
                            {d.count}
                          </Badge>
                        </button>
                      ))}
                    </div>
                  </CardContent>
                </Card>
              )}
            </div>
          )}

          {/* Filters */}
          <Card>
            <CardContent className="space-y-3 pt-4">
              <div className="flex flex-wrap gap-1.5">
                {CATEGORIES.map((cat) => {
                  const active = category === cat;
                  const count =
                    cat === "all" ? stats?.total ?? 0 : stats?.by_category?.[cat] ?? 0;
                  return (
                    <button
                      key={cat}
                      type="button"
                      onClick={() => {
                        setCategory(cat);
                        setPage(1);
                      }}
                      className={cn(
                        "inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-medium transition-colors",
                        active
                          ? "border-primary bg-primary text-primary-foreground"
                          : "bg-background text-muted-foreground hover:bg-accent hover:text-foreground",
                      )}
                    >
                      <span>{CATEGORY_META[cat].label}</span>
                      <span className={cn("text-[10px]", active ? "opacity-90" : "opacity-60")}>
                        {count}
                      </span>
                    </button>
                  );
                })}
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <div className="relative min-w-[240px] flex-1">
                  <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
                  <Input
                    value={searchInput}
                    onChange={(e) => setSearchInput(e.target.value)}
                    placeholder="Shtrix-kod, qurilma ID, foydalanuvchi, xato matni bo'yicha qidirish..."
                    className="pl-9 pr-8"
                  />
                  {searchInput && (
                    <button
                      type="button"
                      onClick={() => {
                        setSearchInput("");
                        setSearch("");
                      }}
                      className="absolute right-2.5 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                    >
                      <X className="h-4 w-4" />
                    </button>
                  )}
                </div>

                <Select
                  value={severity}
                  onValueChange={(v) => {
                    setSeverity(v);
                    setPage(1);
                  }}
                >
                  <SelectTrigger className="w-[165px]">
                    <SelectValue placeholder="Daraja" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="all">Daraja: hammasi</SelectItem>
                    <SelectItem value="critical">Kritik</SelectItem>
                    <SelectItem value="error">Xato</SelectItem>
                    <SelectItem value="warning">Ogohlantirish</SelectItem>
                  </SelectContent>
                </Select>

                <Select
                  value={sinceMinutes}
                  onValueChange={(v) => {
                    setSinceMinutes(v);
                    setPage(1);
                  }}
                >
                  <SelectTrigger className="w-[160px]">
                    <SelectValue placeholder="Davr" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="15">Oxirgi 15 daqiqa</SelectItem>
                    <SelectItem value="60">Oxirgi 1 soat</SelectItem>
                    <SelectItem value="1440">Oxirgi 24 soat</SelectItem>
                    <SelectItem value="4320">Oxirgi 3 kun</SelectItem>
                    <SelectItem value="all">Barchasi</SelectItem>
                  </SelectContent>
                </Select>

                {(category !== "all" || severity !== "all" || search) && (
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => {
                      setCategory("all");
                      setSeverity("all");
                      setSearchInput("");
                      setSearch("");
                      setPage(1);
                    }}
                  >
                    Filtrni tozalash
                  </Button>
                )}
              </div>
            </CardContent>
          </Card>

          {/* Realtime Feed Table */}
          <Card>
            <CardContent className="p-0">
              <div className="overflow-x-auto">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead className="w-[110px]">Vaqt</TableHead>
                      <TableHead className="w-[145px]">Kategoriya</TableHead>
                      <TableHead className="w-[105px]">Daraja</TableHead>
                      <TableHead className="w-[195px]">Shtrix-kod</TableHead>
                      <TableHead>Qurilma / Foydalanuvchi</TableHead>
                      <TableHead>Xabar / Tafsilot</TableHead>
                      <TableHead className="w-[90px] text-right">Amal</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {displayedItems.length === 0 ? (
                      <TableRow>
                        <TableCell colSpan={7} className="h-32 text-center text-muted-foreground">
                          <div className="flex flex-col items-center gap-1.5">
                            <AlertOctagon className="h-6 w-6 opacity-40" />
                            <span>Hozircha qurilma xatoliklari yo‘q</span>
                            <span className="text-xs">
                              Mobil ilovada skan yoki tizim muammosi chiqishi bilan shu yerda jonli ko‘rinadi
                            </span>
                          </div>
                        </TableCell>
                      </TableRow>
                    ) : (
                      displayedItems.map((item) => {
                        const catMeta = CATEGORY_META[item.category] ?? CATEGORY_META.other;
                        const sevMeta = SEVERITY_META[item.severity] ?? SEVERITY_META.error;
                        const isFresh = freshIds.has(item.id);
                        const barcode = barcodeOf(item);
                        return (
                          <TableRow
                            key={item.id}
                            onClick={() => setSelected(item)}
                            className={cn(
                              "cursor-pointer transition-colors",
                              isFresh && "bg-red-500/10 hover:bg-red-500/15",
                            )}
                          >
                            <TableCell className="whitespace-nowrap font-mono text-xs text-muted-foreground">
                              <div className="flex items-center gap-1">
                                <Clock className="h-3 w-3" />
                                {fmtShortTime(item.created_at)}
                              </div>
                              <div className="text-[10px] opacity-70">
                                {fmtTime(item.created_at).split(" ")[0]}
                              </div>
                            </TableCell>
                            <TableCell>
                              <Badge variant="outline" className={cn("whitespace-nowrap text-xs", catMeta.badgeClass)}>
                                {catMeta.label}
                              </Badge>
                            </TableCell>
                            <TableCell>
                              <Badge variant="outline" className={cn("text-[11px]", sevMeta.className)}>
                                {sevMeta.label}
                              </Badge>
                            </TableCell>
                            <TableCell onClick={(e) => e.stopPropagation()}>
                              {barcode ? (
                                <div className="flex items-center gap-1">
                                  <span
                                    title={barcode}
                                    className="inline-flex max-w-[165px] items-center gap-1 truncate rounded-md border bg-muted/70 px-2 py-0.5 font-mono text-xs font-semibold text-foreground"
                                  >
                                    <Barcode className="h-3.5 w-3.5 shrink-0 text-primary" />
                                    <span className="truncate">{barcode}</span>
                                  </span>
                                  <Button
                                    variant="ghost"
                                    size="icon"
                                    className="h-6 w-6 shrink-0"
                                    title="Shtrix-kodni nusxalash"
                                    onClick={() => copyVal(barcode, "Shtrix-kod nusxalandi")}
                                  >
                                    <Copy className="h-3 w-3" />
                                  </Button>
                                </div>
                              ) : (
                                <span className="font-mono text-xs text-muted-foreground">—</span>
                              )}
                              {item.product_name && (
                                <div className="mt-0.5 max-w-[190px] truncate text-[11px] text-muted-foreground">
                                  {item.product_name}
                                </div>
                              )}
                            </TableCell>
                            <TableCell>
                              <div className="flex items-center gap-1.5 text-xs font-medium">
                                <UserIcon className="h-3.5 w-3.5 text-muted-foreground" />
                                <span>{item.username || "—"}</span>
                                {item.company_name && (
                                  <span className="inline-flex items-center gap-1 text-muted-foreground">
                                    · <Building2 className="h-3 w-3" /> {item.company_name}
                                  </span>
                                )}
                              </div>
                              <div className="mt-0.5 flex items-center gap-1.5 font-mono text-[11px] text-muted-foreground">
                                <Smartphone className="h-3 w-3" />
                                <span>{item.device_id || "no-id"}</span>
                                {item.platform && <span>· {item.platform}</span>}
                                {item.app_version && <span>v{item.app_version}</span>}
                              </div>
                            </TableCell>
                            <TableCell className="max-w-[300px]">
                              <div className="truncate text-xs text-foreground">
                                {item.message || item.code}
                              </div>
                              {item.screen && (
                                <div className="font-mono text-[10px] text-muted-foreground">
                                  ekran: {item.screen}
                                </div>
                              )}
                            </TableCell>
                            <TableCell className="text-right" onClick={(e) => e.stopPropagation()}>
                              <div className="inline-flex items-center gap-1">
                                <Button
                                  variant="ghost"
                                  size="icon"
                                  className="h-7 w-7"
                                  onClick={() => setSelected(item)}
                                  title="Batafsil ko'rish"
                                >
                                  <Eye className="h-3.5 w-3.5" />
                                </Button>
                                {isSuperadmin && (
                                  <Button
                                    variant="ghost"
                                    size="icon"
                                    className="h-7 w-7 text-destructive hover:text-destructive"
                                    onClick={() => deleteMut.mutate(item.id)}
                                    title="O'chirish"
                                  >
                                    <Trash2 className="h-3.5 w-3.5" />
                                  </Button>
                                )}
                              </div>
                            </TableCell>
                          </TableRow>
                        );
                      })
                    )}
                  </TableBody>
                </Table>
              </div>

              {(data?.pages ?? 0) > 1 && (
                <div className="flex items-center justify-between border-t px-4 py-3 text-xs text-muted-foreground">
                  <span>
                    Sahifa {page} / {data?.pages ?? 1} · Jami {data?.total ?? 0} ta
                  </span>
                  <div className="flex items-center gap-1.5">
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={page <= 1}
                      onClick={() => setPage((p) => Math.max(1, p - 1))}
                    >
                      <ChevronLeft className="h-4 w-4" />
                    </Button>
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={page >= (data?.pages ?? 1)}
                      onClick={() => setPage((p) => p + 1)}
                    >
                      <ChevronRight className="h-4 w-4" />
                    </Button>
                  </div>
                </div>
              )}
            </CardContent>
          </Card>
        </div>

        {/* Full Detail Sheet */}
        <Sheet open={!!selected} onOpenChange={(open) => !open && setSelected(null)}>
          <SheetContent className="w-full overflow-y-auto sm:max-w-xl">
            {selected && (
              <>
                <SheetHeader>
                  <SheetTitle className="flex items-center gap-2">
                    <Badge
                      variant="outline"
                      className={(CATEGORY_META[selected.category] ?? CATEGORY_META.other).badgeClass}
                    >
                      {(CATEGORY_META[selected.category] ?? CATEGORY_META.other).label}
                    </Badge>
                    <Badge
                      variant="outline"
                      className={(SEVERITY_META[selected.severity] ?? SEVERITY_META.error).className}
                    >
                      {(SEVERITY_META[selected.severity] ?? SEVERITY_META.error).label}
                    </Badge>
                  </SheetTitle>
                  <SheetDescription className="font-mono text-xs">
                    ID: {selected.id} · {fmtTime(selected.created_at)}
                  </SheetDescription>
                </SheetHeader>

                <div className="mt-5 space-y-4 text-sm">
                  <div className="rounded-lg border bg-destructive/5 p-3">
                    <div className="text-xs font-semibold text-destructive">Xato xabari ({selected.code})</div>
                    <div className="mt-1 break-words text-sm">{selected.message || "—"}</div>
                  </div>

                  {barcodeOf(selected) && (
                    <div className="flex items-center justify-between rounded-lg border bg-muted/40 p-3">
                      <div>
                        <div className="text-xs text-muted-foreground">Skanerlangan shtrix-kod / QR</div>
                        <div className="mt-0.5 break-all font-mono text-sm font-semibold">
                          {barcodeOf(selected)}
                        </div>
                        {selected.product_name && (
                          <div className="text-xs text-muted-foreground">{selected.product_name}</div>
                        )}
                      </div>
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => copyVal(barcodeOf(selected)!, "Shtrix-kod nusxalandi")}
                      >
                        <Copy className="h-3.5 w-3.5" />
                      </Button>
                    </div>
                  )}

                  <div className="grid grid-cols-2 gap-2.5 rounded-lg border p-3 text-xs">
                    <div>
                      <span className="text-muted-foreground">Foydalanuvchi:</span>
                      <div className="font-medium">{selected.username || "—"} ({selected.user_type || "—"})</div>
                    </div>
                    <div>
                      <span className="text-muted-foreground">Kompaniya / Filial:</span>
                      <div className="font-medium">
                        {selected.company_name || "—"} {selected.branch_name ? `· ${selected.branch_name}` : ""}
                      </div>
                    </div>
                    <div>
                      <span className="text-muted-foreground">Qurilma ID:</span>
                      <div className="font-mono">{selected.device_id || "—"}</div>
                    </div>
                    <div>
                      <span className="text-muted-foreground">Platforma / OS:</span>
                      <div className="font-mono">
                        {selected.platform || "—"} {selected.os_version ? `(${selected.os_version})` : ""}
                      </div>
                    </div>
                    <div>
                      <span className="text-muted-foreground">Ilova:</span>
                      <div className="font-mono">
                        {selected.app_name || "—"} {selected.app_version ? `v${selected.app_version}` : ""}
                      </div>
                    </div>
                    <div>
                      <span className="text-muted-foreground">Ekran / IP:</span>
                      <div className="font-mono">
                        {selected.screen || "—"} · {selected.ip || "—"}
                      </div>
                    </div>
                  </div>

                  {selected.details && (
                    <div>
                      <div className="mb-1.5 flex items-center justify-between">
                        <span className="text-xs font-semibold text-muted-foreground">Qo‘shimcha tafsilotlar (JSON)</span>
                        <Button
                          variant="ghost"
                          size="sm"
                          className="h-7 gap-1 text-xs"
                          onClick={() => copyVal(JSON.stringify(selected.details, null, 2), "Tafsilotlar nusxalandi")}
                        >
                          <Copy className="h-3 w-3" /> Nusxalash
                        </Button>
                      </div>
                      <pre className="max-h-72 overflow-auto rounded-lg border bg-muted/50 p-3 font-mono text-xs whitespace-pre-wrap break-words">
                        {JSON.stringify(selected.details, null, 2)}
                      </pre>
                    </div>
                  )}

                  <div className="flex items-center justify-between border-t pt-3">
                    <Button
                      variant="outline"
                      size="sm"
                      className="gap-1.5"
                      onClick={() => copyVal(JSON.stringify(selected, null, 2), "To'liq JSON nusxalandi")}
                    >
                      <Copy className="h-3.5 w-3.5" /> To‘liq JSON nusxalash
                    </Button>
                    {isSuperadmin && (
                      <Button
                        variant="destructive"
                        size="sm"
                        className="gap-1.5"
                        onClick={() => deleteMut.mutate(selected.id)}
                      >
                        <Trash2 className="h-3.5 w-3.5" /> O‘chirish
                      </Button>
                    )}
                  </div>
                </div>
              </>
            )}
          </SheetContent>
        </Sheet>

        {/* Clear Confirmation Dialog */}
        <Dialog open={clearOpen} onOpenChange={setClearOpen}>
          <DialogContent>
            <DialogHeader>
              <DialogTitle>Qurilma xatoliklarini tozalash</DialogTitle>
              <DialogDescription>
                Saqlanayotgan qurilma xatoliklarini qo‘lda tozalash turini tanlang.
              </DialogDescription>
            </DialogHeader>
            <DialogFooter className="flex-col gap-2 sm:flex-row">
              <Button variant="outline" onClick={() => setClearOpen(false)}>
                Bekor qilish
              </Button>
              {category !== "all" && (
                <Button
                  variant="secondary"
                  disabled={clearMut.isPending}
                  onClick={() => clearMut.mutate(true)}
                >
                  Faqat «{CATEGORY_META[category as DeviceErrorCategory]?.label}» ni tozalash
                </Button>
              )}
              <Button
                variant="destructive"
                disabled={clearMut.isPending}
                onClick={() => clearMut.mutate(false)}
              >
                Hammasini tozalash
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      </AdminLayout>
    </AdminGuard>
  );
}
