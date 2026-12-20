"""API loglari va 3 kunlik xatolar ombori uchun to'liq REST API.

React admin panel (`frontend/src/routes/admin/api-logs.tsx`) va `/retail-admin/api-logs`
uchun yagona xizmat qatlami:
  - `GET    /api/v1/api-logs`         — filtrlangan, sahifalangan loglar (1500 bufer + 3 kunlik xatolar)
  - `GET    /api/v1/api-logs/errors`  — faqat alohida 3 kunlik xatolar
  - `GET    /api/v1/api-logs/stats`   — statistika, grafik (timeline), top/slowest/error endpointlar
  - `GET    /api/v1/api-logs/filters` — filtr variantlari (metod, status, route va h.k.)
  - `GET    /api/v1/api-logs/config`  — joriy log sozlamalari (1500 cap, 3 kunlik xato muddati)
  - `GET    /api/v1/api-logs/export`  — CSV eksport
  - `GET    /api/v1/api-logs/{id}`    — bitta logning to'liq tafsilotlari
  - `DELETE /api/v1/api-logs/{id}`    — bitta logni o'chirish (SUPERADMIN)
  - `DELETE /api/v1/api-logs`         — qo'lda tozalash (SUPERADMIN: `scope=all|logs|errors`, `confirm_all`, `older_than_days` yoki filtr bo'yicha)
"""

import csv
import io
import math
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse

from apps.api_log import service as api_log
from apps.api_log.middleware import SKIP_PREFIXES
from apps.user.di import get_current_user_by_token
from apps.user.models import User, UserType

router = APIRouter(prefix="/api-logs", tags=["API Logs"])

_STATUS_CLASSES = {"1xx": 100, "2xx": 200, "3xx": 300, "4xx": 400, "5xx": 500}


def _log_scope(user: User) -> Optional[int]:
    if user.user_type == UserType.SUPERADMIN:
        return None
    if user.user_type == UserType.ADMIN and user.company_id is not None:
        return user.company_id
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Only SUPERADMIN or company ADMIN can access API logs",
    )


def _require_superadmin(user: User) -> User:
    if user.user_type != UserType.SUPERADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only SUPERADMIN can delete API logs",
        )
    return user


def _as_int(val) -> int | None:
    if val is None or val == "":
        return None
    try:
        return int(val)
    except (TypeError, ValueError):
        return None


def _iso_from_ts(ts) -> str:
    if not ts:
        return datetime.now(timezone.utc).isoformat()
    try:
        return datetime.fromtimestamp(float(ts), tz=timezone.utc).isoformat()
    except Exception:
        return datetime.now(timezone.utc).isoformat()


def _parse_dt_ts(raw: Optional[str]) -> Optional[float]:
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except ValueError:
        return None


def _is_upstream_entry(r: dict) -> bool:
    return r.get("direction") == "out" or bool(r.get("upstream"))


def _upstream_dict(r: dict) -> Optional[dict]:
    if isinstance(r.get("upstream"), dict):
        return r["upstream"]
    if r.get("direction") != "out":
        return None
    return {
        "service": "1C" if (r.get("note") in ("bridge", "proxy-1c", "1c", "sync") or "/hs/" in (r.get("path") or "")) else "HTTP",
        "via": "proxy-1c" if r.get("note") == "proxy-1c" else "bridge",
        "method": r.get("method") or "GET",
        "url": r.get("full_url") or r.get("path") or "",
        "login": None,
        "password": None,
        "authorization": None,
        "sends_body": bool(r.get("request_body")),
        "cache": None,
        "timeout_s": 120,
        "connect_timeout_s": 10,
        "request_headers": r.get("headers"),
        "status_code": _as_int(r.get("status_code")),
        "duration_ms": r.get("duration_ms"),
        "response_headers": r.get("response_headers"),
        "response_size": _as_int(r.get("response_size")),
        "response_body": r.get("response_body"),
        "error": r.get("error"),
    }


def _to_api_item(r: dict) -> dict:
    up = _upstream_dict(r)
    seq_id = _as_int(r.get("seq_id"))
    if seq_id is None:
        # Eski (seq_id siz) yozuvlar uchun deterministik musbat son
        seq_id = abs(hash(str(r.get("id") or r.get("ts")))) % (10**12)
    status_code = _as_int(r.get("status_code"))
    has_err = api_log.is_error(r)
    return {
        "id": seq_id,
        "uid": r.get("id"),
        "created_at": _iso_from_ts(r.get("ts")),
        "method": (r.get("method") or "GET").upper(),
        "path": r.get("path") or "/",
        "route": r.get("route") or r.get("path"),
        "query_string": r.get("query"),
        "status_code": status_code if status_code is not None else 0,
        "duration_ms": float(r.get("duration_ms") or 0.0),
        "ip": r.get("client"),
        "user_agent": r.get("user_agent"),
        "user_id": _as_int(r.get("user_id")),
        "username": r.get("username"),
        "user_type": r.get("user_type") or r.get("source"),
        "company_id": _as_int(r.get("company_id")),
        "company_name": r.get("company_name"),
        "branch_id": _as_int(r.get("branch_id")),
        "branch_name": r.get("branch_name"),
        "request_size": _as_int(r.get("request_size")),
        "response_size": _as_int(r.get("response_size")),
        "has_error": has_err,
        "upstream_url": up["url"] if up else None,
        "upstream_status": up["status_code"] if up else None,
        "upstream_duration_ms": up["duration_ms"] if up else None,
        "upstream_cache": up["cache"] if up else None,
        "upstream_error": (bool(up["error"]) or (up["status_code"] is not None and up["status_code"] >= 400)) if up else None,
    }


def _to_api_detail(r: dict) -> dict:
    item = _to_api_item(r)
    err_parts = [p for p in (r.get("error"), r.get("traceback")) if p]
    item.update({
        "request_headers": r.get("headers"),
        "request_body": r.get("request_body"),
        "response_headers": r.get("response_headers"),
        "response_body": r.get("response_body"),
        "error": "\n\n".join(err_parts) if err_parts else r.get("summary"),
        "upstream": _upstream_dict(r),
    })
    return item


def filter_logs(
    rows: list[dict],
    *,
    direction: str = "",
    method: str = "",
    status_class: str = "",
    q: str = "",
    sort: str = "time",
    sort_dir: str = "desc",
) -> list[dict]:
    """Retail admin panel (/retail-admin/api-logs) uchun filtrlash va saralash."""
    if direction == "in_1c":
        rows = [r for r in rows if r.get("direction") == "in" and r.get("source") == "1c"]
    elif direction == "in_other":
        rows = [r for r in rows if r.get("direction") == "in" and r.get("source") != "1c"]
    elif direction in ("in", "out"):
        rows = [r for r in rows if r.get("direction") == direction]
    elif direction in ("desktop", "mobile", "web"):
        rows = [r for r in rows if r.get("direction") == "in" and r.get("source") == direction]

    method_up = (method or "").strip().upper()
    if method_up:
        rows = [r for r in rows if (r.get("method") or "").upper() == method_up]

    if status_class:
        def _match(r: dict) -> bool:
            code = r.get("status_code")
            if status_class == "err":
                return api_log.is_error(r)
            if status_class == "ok":
                return not api_log.is_error(r)
            if status_class == "4xx":
                return code is not None and 400 <= int(code) < 500
            if status_class == "5xx":
                return code is None or int(code) >= 500 or bool(r.get("error"))
            if status_class.isdigit():
                return code is not None and int(code) == int(status_class)
            return True

        rows = [r for r in rows if _match(r)]

    q_norm = (q or "").strip().lower()
    if q_norm:
        def _text_match(r: dict) -> bool:
            haystacks = (
                r.get("path"),
                r.get("full_url"),
                r.get("query"),
                r.get("request_body"),
                r.get("response_body"),
                r.get("note"),
                r.get("error"),
                r.get("summary"),
                r.get("request_id"),
                r.get("client"),
                r.get("user_agent"),
            )
            return any(q_norm in str(h).lower() for h in haystacks if h)

        rows = [r for r in rows if _text_match(r)]

    if sort not in ("time", "duration", "status", "path"):
        sort = "time"
    desc = (sort_dir or "desc").lower() != "asc"
    if sort == "duration":
        rows.sort(key=lambda r: r.get("duration_ms") or 0, reverse=desc)
    elif sort == "status":
        rows.sort(key=lambda r: r.get("status_code") or 0, reverse=desc)
    elif sort == "path":
        rows.sort(key=lambda r: (r.get("path") or ""), reverse=desc)
    else:
        rows.sort(key=lambda r: r.get("ts") or 0, reverse=desc)
    return rows


def _filter_react_logs(
    rows: list[dict],
    *,
    scope_company_id: Optional[int] = None,
    company_id: Optional[int] = None,
    branch_id: Optional[int] = None,
    user_id: Optional[int] = None,
    username: Optional[str] = None,
    user_type: Optional[list[str]] = None,
    method: Optional[list[str]] = None,
    status_class: Optional[list[str]] = None,
    status_code: Optional[list[int]] = None,
    route: Optional[str] = None,
    path: Optional[str] = None,
    ip: Optional[str] = None,
    search: Optional[str] = None,
    body_search: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    since_minutes: Optional[int] = None,
    min_duration: Optional[float] = None,
    max_duration: Optional[float] = None,
    errors_only: bool = False,
    authenticated: Optional[bool] = None,
    upstream_only: bool = False,
    upstream_errors: bool = False,
) -> list[dict]:
    out = rows
    if scope_company_id is not None:
        out = [r for r in out if _as_int(r.get("company_id")) == scope_company_id]
    elif company_id is not None:
        if company_id == 0:
            out = [r for r in out if _as_int(r.get("company_id")) is None]
        else:
            out = [r for r in out if _as_int(r.get("company_id")) == company_id]

    if branch_id is not None:
        out = [r for r in out if _as_int(r.get("branch_id")) == branch_id]
    if user_id is not None:
        out = [r for r in out if _as_int(r.get("user_id")) == user_id]
    if username:
        u_low = username.strip().lower()
        out = [r for r in out if u_low in str(r.get("username") or "").lower()]
    if user_type:
        ut_set = {u.lower() for u in user_type}
        out = [r for r in out if str(r.get("user_type") or r.get("source") or "").lower() in ut_set]
    if method:
        m_set = {m.upper() for m in method}
        out = [r for r in out if (r.get("method") or "").upper() in m_set]
    if status_code:
        sc_set = set(status_code)
        out = [r for r in out if _as_int(r.get("status_code")) in sc_set]
    if status_class:
        def _in_class(r: dict) -> bool:
            c = _as_int(r.get("status_code"))
            for sc in status_class:
                low = _STATUS_CLASSES.get(sc.lower())
                if low is not None and c is not None and low <= c < low + 100:
                    return True
                if sc.lower() == "5xx" and (c is None or r.get("error")):
                    return True
            return False
        out = [r for r in out if _in_class(r)]
    if route:
        r_low = route.strip().lower()
        out = [r for r in out if r_low in str(r.get("route") or r.get("path") or "").lower()]
    if path:
        p_low = path.strip().lower()
        out = [r for r in out if p_low in str(r.get("path") or "").lower()]
    if ip:
        ip_low = ip.strip().lower()
        out = [r for r in out if ip_low in str(r.get("client") or "").lower()]
    if search:
        q = search.strip().lower()
        out = [
            r for r in out
            if any(
                q in str(r.get(k) or "").lower()
                for k in ("path", "full_url", "query", "username", "client", "error", "summary", "note", "request_id", "user_agent")
            )
        ]
    if body_search:
        bq = body_search.strip().lower()
        out = [
            r for r in out
            if bq in str(r.get("request_body") or "").lower()
            or bq in str(r.get("response_body") or "").lower()
            or bq in str(r.get("error") or "").lower()
        ]
    if since_minutes is not None and since_minutes > 0:
        cutoff = time.time() - since_minutes * 60
        out = [r for r in out if float(r.get("ts") or 0) >= cutoff]
    ts_from = _parse_dt_ts(date_from)
    if ts_from is not None:
        out = [r for r in out if float(r.get("ts") or 0) >= ts_from]
    ts_to = _parse_dt_ts(date_to)
    if ts_to is not None:
        out = [r for r in out if float(r.get("ts") or 0) <= ts_to]
    if min_duration is not None:
        out = [r for r in out if float(r.get("duration_ms") or 0) >= min_duration]
    if max_duration is not None:
        out = [r for r in out if float(r.get("duration_ms") or 0) <= max_duration]
    if errors_only:
        out = [r for r in out if api_log.is_error(r)]
    if authenticated is True:
        out = [r for r in out if _as_int(r.get("user_id")) is not None]
    elif authenticated is False:
        out = [r for r in out if _as_int(r.get("user_id")) is None]
    if upstream_only:
        out = [r for r in out if _is_upstream_entry(r)]
    if upstream_errors:
        out = [r for r in out if _is_upstream_entry(r) and api_log.is_error(r)]
    return out


def _sort_react_logs(rows: list[dict], sort_by: str, sort_dir: str) -> list[dict]:
    desc = (sort_dir or "desc").lower() != "asc"
    key_map = {
        "created_at": lambda r: float(r.get("ts") or 0),
        "duration_ms": lambda r: float(r.get("duration_ms") or 0),
        "status_code": lambda r: _as_int(r.get("status_code")) or 0,
        "method": lambda r: str(r.get("method") or ""),
        "path": lambda r: str(r.get("path") or ""),
        "route": lambda r: str(r.get("route") or r.get("path") or ""),
        "username": lambda r: str(r.get("username") or ""),
        "user_type": lambda r: str(r.get("user_type") or r.get("source") or ""),
        "company": lambda r: str(r.get("company_name") or ""),
        "branch": lambda r: str(r.get("branch_name") or ""),
        "ip": lambda r: str(r.get("client") or ""),
        "response_size": lambda r: _as_int(r.get("response_size")) or 0,
        "upstream_duration": lambda r: float(r.get("duration_ms") or 0) if _is_upstream_entry(r) else -1.0,
    }
    return sorted(rows, key=key_map.get(sort_by, key_map["created_at"]), reverse=desc)


async def _load_source_rows(errors_only: bool = False) -> list[dict]:
    if errors_only:
        return await api_log.fetch_errors(limit=api_log.error_max_entries())
    return await api_log.fetch_combined()


@router.get("")
async def list_api_logs(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=500),
    sort_by: str = "created_at",
    sort_dir: str = "desc",
    company_id: Optional[int] = None,
    branch_id: Optional[int] = None,
    user_id: Optional[int] = None,
    username: Optional[str] = None,
    user_type: Optional[list[str]] = Query(None),
    method: Optional[list[str]] = Query(None),
    status_class: Optional[list[str]] = Query(None),
    status_code: Optional[list[int]] = Query(None),
    route: Optional[str] = None,
    path: Optional[str] = None,
    ip: Optional[str] = None,
    search: Optional[str] = None,
    body_search: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    since_minutes: Optional[int] = None,
    min_duration: Optional[float] = None,
    max_duration: Optional[float] = None,
    errors_only: bool = False,
    authenticated: Optional[bool] = None,
    upstream_only: bool = False,
    upstream_errors: bool = False,
    current_user: User = Depends(get_current_user_by_token),
):
    scope_cid = _log_scope(current_user)
    raw_rows = await _load_source_rows(errors_only=errors_only)
    filtered = _filter_react_logs(
        raw_rows,
        scope_company_id=scope_cid,
        company_id=company_id,
        branch_id=branch_id,
        user_id=user_id,
        username=username,
        user_type=user_type,
        method=method,
        status_class=status_class,
        status_code=status_code,
        route=route,
        path=path,
        ip=ip,
        search=search,
        body_search=body_search,
        date_from=date_from,
        date_to=date_to,
        since_minutes=since_minutes,
        min_duration=min_duration,
        max_duration=max_duration,
        errors_only=errors_only,
        authenticated=authenticated,
        upstream_only=upstream_only,
        upstream_errors=upstream_errors,
    )
    ordered = _sort_react_logs(filtered, sort_by, sort_dir)
    total = len(ordered)
    pages = max(1, math.ceil(total / page_size)) if total else 0
    start = (page - 1) * page_size
    items = [_to_api_item(r) for r in ordered[start : start + page_size]]
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": pages,
        "total_logs": await api_log.count(),
        "max_logs": api_log.max_entries(),
        "total_errors": await api_log.count_errors(),
        "error_ttl_days": round(api_log.error_ttl_seconds() / 86400, 1),
        "storage": await api_log.storage_name(),
    }


@router.get("/errors")
async def list_error_logs(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=500),
    sort_by: str = "created_at",
    sort_dir: str = "desc",
    search: Optional[str] = None,
    current_user: User = Depends(get_current_user_by_token),
):
    return await list_api_logs(
        page=page,
        page_size=page_size,
        sort_by=sort_by,
        sort_dir=sort_dir,
        search=search,
        errors_only=True,
        current_user=current_user,
    )


@router.get("/stats")
async def get_api_log_stats(
    company_id: Optional[int] = None,
    branch_id: Optional[int] = None,
    user_id: Optional[int] = None,
    username: Optional[str] = None,
    user_type: Optional[list[str]] = Query(None),
    method: Optional[list[str]] = Query(None),
    status_class: Optional[list[str]] = Query(None),
    status_code: Optional[list[int]] = Query(None),
    route: Optional[str] = None,
    path: Optional[str] = None,
    ip: Optional[str] = None,
    search: Optional[str] = None,
    body_search: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    since_minutes: Optional[int] = None,
    min_duration: Optional[float] = None,
    max_duration: Optional[float] = None,
    errors_only: bool = False,
    authenticated: Optional[bool] = None,
    upstream_only: bool = False,
    upstream_errors: bool = False,
    current_user: User = Depends(get_current_user_by_token),
):
    scope_cid = _log_scope(current_user)
    raw_rows = await _load_source_rows(errors_only=errors_only)
    rows = _filter_react_logs(
        raw_rows,
        scope_company_id=scope_cid,
        company_id=company_id,
        branch_id=branch_id,
        user_id=user_id,
        username=username,
        user_type=user_type,
        method=method,
        status_class=status_class,
        status_code=status_code,
        route=route,
        path=path,
        ip=ip,
        search=search,
        body_search=body_search,
        date_from=date_from,
        date_to=date_to,
        since_minutes=since_minutes,
        min_duration=min_duration,
        max_duration=max_duration,
        errors_only=errors_only,
        authenticated=authenticated,
        upstream_only=upstream_only,
        upstream_errors=upstream_errors,
    )
    total = len(rows)
    success = redirects = client_errors = server_errors = 0
    durations: list[float] = []
    users_set: set = set()
    ips_set: set = set()
    total_resp_bytes = 0
    by_method: Counter = Counter()
    by_status: Counter = Counter()
    ep_agg: dict[tuple[str, str], dict] = defaultdict(lambda: {"count": 0, "sum_d": 0.0, "max_d": 0.0, "errors": 0})
    user_agg: dict[tuple, dict] = defaultdict(lambda: {"count": 0, "errors": 0})
    comp_agg: dict[tuple, dict] = defaultdict(lambda: {"count": 0, "errors": 0})
    timestamps: list[float] = []

    for r in rows:
        code = _as_int(r.get("status_code"))
        is_err = api_log.is_error(r)
        if code is None or code >= 500 or (is_err and (code is None or code < 400)):
            server_errors += 1
        elif code >= 400:
            client_errors += 1
        elif code >= 300:
            redirects += 1
        else:
            success += 1

        d = float(r.get("duration_ms") or 0.0)
        durations.append(d)
        if r.get("ts"):
            timestamps.append(float(r["ts"]))
        if r.get("username") or r.get("user_id") is not None:
            users_set.add((r.get("user_id"), r.get("username")))
        if r.get("client"):
            ips_set.add(r["client"])
        total_resp_bytes += _as_int(r.get("response_size")) or 0

        m = (r.get("method") or "GET").upper()
        by_method[m] += 1
        by_status[str(code if code is not None else 500)] += 1

        ep_key = (m, str(r.get("route") or r.get("path") or "/"))
        ep = ep_agg[ep_key]
        ep["count"] += 1
        ep["sum_d"] += d
        ep["max_d"] = max(ep["max_d"], d)
        if is_err:
            ep["errors"] += 1

        if r.get("username") or r.get("user_id") is not None:
            ukey = (_as_int(r.get("user_id")), r.get("username"), r.get("user_type"))
            user_agg[ukey]["count"] += 1
            if is_err:
                user_agg[ukey]["errors"] += 1

        if r.get("company_id") is not None or r.get("company_name"):
            ckey = (_as_int(r.get("company_id")), r.get("company_name"))
            comp_agg[ckey]["count"] += 1
            if is_err:
                comp_agg[ckey]["errors"] += 1

    durations.sort()
    avg_d = round(sum(durations) / total, 2) if total else 0.0
    p95_d = round(durations[min(total - 1, int(total * 0.95))], 2) if total else 0.0
    max_d = round(durations[-1], 2) if total else 0.0

    # Timeline buckets
    span = (max(timestamps) - min(timestamps)) if len(timestamps) >= 2 else 0
    if span <= 3600 * 3:
        unit, step = "minute", 60
    elif span <= 86400 * 3:
        unit, step = "hour", 3600
    else:
        unit, step = "day", 86400

    buckets: dict[int, dict] = defaultdict(lambda: {"total": 0, "errors": 0, "sum_d": 0.0})
    for r in rows:
        ts = float(r.get("ts") or 0)
        if ts <= 0:
            continue
        b = int(ts // step) * step
        buckets[b]["total"] += 1
        buckets[b]["sum_d"] += float(r.get("duration_ms") or 0.0)
        if api_log.is_error(r):
            buckets[b]["errors"] += 1

    timeline = [
        {
            "bucket": _iso_from_ts(b),
            "total": v["total"],
            "errors": v["errors"],
            "avg_duration_ms": round(v["sum_d"] / v["total"], 1) if v["total"] else 0.0,
        }
        for b, v in sorted(buckets.items())
    ]

    def _ep_rows(items):
        return [
            {
                "method": m,
                "endpoint": ep,
                "count": v["count"],
                "avg_duration_ms": round(v["sum_d"] / v["count"], 1),
                "max_duration_ms": round(v["max_d"], 1),
                "error_count": v["errors"],
            }
            for (m, ep), v in items
        ]

    ep_items = list(ep_agg.items())
    top_endpoints = _ep_rows(sorted(ep_items, key=lambda kv: kv[1]["count"], reverse=True)[:10])
    slowest_endpoints = _ep_rows(sorted(ep_items, key=lambda kv: kv[1]["sum_d"] / kv[1]["count"], reverse=True)[:10])
    error_endpoints = _ep_rows(
        sorted([kv for kv in ep_items if kv[1]["errors"] > 0], key=lambda kv: kv[1]["errors"], reverse=True)[:10]
    )

    top_users = [
        {"user_id": uid, "username": uname, "user_type": utype, "count": v["count"], "error_count": v["errors"]}
        for (uid, uname, utype), v in sorted(user_agg.items(), key=lambda kv: kv[1]["count"], reverse=True)[:10]
    ]
    top_companies = [
        {"company_id": cid, "company_name": cname, "count": v["count"], "error_count": v["errors"]}
        for (cid, cname), v in sorted(comp_agg.items(), key=lambda kv: kv[1]["count"], reverse=True)[:10]
    ]

    return {
        "total": total,
        "success": success,
        "redirects": redirects,
        "client_errors": client_errors,
        "server_errors": server_errors,
        "avg_duration_ms": avg_d,
        "p95_duration_ms": p95_d,
        "max_duration_ms": max_d,
        "unique_users": len(users_set),
        "unique_ips": len(ips_set),
        "total_response_bytes": total_resp_bytes,
        "first_at": _iso_from_ts(min(timestamps)) if timestamps else None,
        "last_at": _iso_from_ts(max(timestamps)) if timestamps else None,
        "by_method": dict(by_method),
        "by_status": dict(by_status),
        "timeline_unit": unit,
        "timeline": timeline,
        "top_endpoints": top_endpoints,
        "slowest_endpoints": slowest_endpoints,
        "error_endpoints": error_endpoints,
        "top_users": top_users,
        "top_companies": top_companies,
    }


@router.get("/filters")
async def get_api_log_filters(
    current_user: User = Depends(get_current_user_by_token),
):
    scope_cid = _log_scope(current_user)
    rows = await api_log.fetch_combined()
    if scope_cid is not None:
        rows = [r for r in rows if _as_int(r.get("company_id")) == scope_cid]

    methods = sorted({(r.get("method") or "GET").upper() for r in rows})
    status_codes = sorted({c for r in rows if (c := _as_int(r.get("status_code"))) is not None})
    user_types = sorted({str(r.get("user_type") or r.get("source")) for r in rows if r.get("user_type") or r.get("source")})
    route_counts = Counter(str(r.get("route") or r.get("path") or "/") for r in rows)
    routes = [ep for ep, _ in route_counts.most_common(100)]

    comp_counts: Counter = Counter()
    branch_counts: Counter = Counter()
    user_counts: Counter = Counter()
    for r in rows:
        if r.get("company_id") is not None or r.get("company_name"):
            comp_counts[(_as_int(r.get("company_id")), r.get("company_name"))] += 1
        if r.get("branch_id") is not None or r.get("branch_name"):
            branch_counts[(_as_int(r.get("branch_id")), r.get("branch_name"), _as_int(r.get("company_id")))] += 1
        if r.get("user_id") is not None or r.get("username"):
            user_counts[(_as_int(r.get("user_id")), r.get("username"), _as_int(r.get("company_id")))] += 1

    return {
        "methods": methods,
        "status_codes": status_codes,
        "user_types": user_types,
        "routes": routes,
        "companies": [{"id": cid, "name": name, "count": cnt} for (cid, name), cnt in comp_counts.most_common(50)],
        "branches": [{"id": bid, "name": name, "company_id": cid, "count": cnt} for (bid, name, cid), cnt in branch_counts.most_common(50)],
        "users": [{"id": uid, "name": name, "company_id": cid, "count": cnt} for (uid, name, cid), cnt in user_counts.most_common(50)],
    }


@router.get("/config")
async def get_api_log_config(
    current_user: User = Depends(get_current_user_by_token),
):
    scope_cid = _log_scope(current_user)
    return {
        "enabled": api_log.enabled(),
        "retention_days": max(1, round(api_log.error_ttl_seconds() / 86400)),
        "body_limit": api_log.body_limit(),
        "logged_prefixes": ["/api/v1", "/appstore", "/proxy-1c", "/retail-admin"],
        "excluded_prefixes": list(SKIP_PREFIXES),
        "queue_size": 0,
        "written": api_log.written_count(),
        "dropped": 0,
        "can_clear": current_user.user_type == UserType.SUPERADMIN,
        "scope_company_id": scope_cid,
        "max_logs": api_log.max_entries(),
        "total_logs": await api_log.count(),
        "total_errors": await api_log.count_errors(),
        "storage": await api_log.storage_name(),
    }


@router.get("/export")
async def export_api_logs(
    sort_by: str = "created_at",
    sort_dir: str = "desc",
    limit: int = Query(1500, ge=1, le=5000),
    company_id: Optional[int] = None,
    branch_id: Optional[int] = None,
    user_id: Optional[int] = None,
    username: Optional[str] = None,
    user_type: Optional[list[str]] = Query(None),
    method: Optional[list[str]] = Query(None),
    status_class: Optional[list[str]] = Query(None),
    status_code: Optional[list[int]] = Query(None),
    route: Optional[str] = None,
    path: Optional[str] = None,
    ip: Optional[str] = None,
    search: Optional[str] = None,
    body_search: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    since_minutes: Optional[int] = None,
    min_duration: Optional[float] = None,
    max_duration: Optional[float] = None,
    errors_only: bool = False,
    authenticated: Optional[bool] = None,
    upstream_only: bool = False,
    upstream_errors: bool = False,
    current_user: User = Depends(get_current_user_by_token),
):
    scope_cid = _log_scope(current_user)
    raw_rows = await _load_source_rows(errors_only=errors_only)
    filtered = _filter_react_logs(
        raw_rows,
        scope_company_id=scope_cid,
        company_id=company_id,
        branch_id=branch_id,
        user_id=user_id,
        username=username,
        user_type=user_type,
        method=method,
        status_class=status_class,
        status_code=status_code,
        route=route,
        path=path,
        ip=ip,
        search=search,
        body_search=body_search,
        date_from=date_from,
        date_to=date_to,
        since_minutes=since_minutes,
        min_duration=min_duration,
        max_duration=max_duration,
        errors_only=errors_only,
        authenticated=authenticated,
        upstream_only=upstream_only,
        upstream_errors=upstream_errors,
    )
    ordered = _sort_react_logs(filtered, sort_by, sort_dir)[:limit]

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "id", "created_at", "direction", "source", "method", "path", "query",
        "status_code", "duration_ms", "ip", "response_size", "summary", "error",
    ])
    for r in ordered:
        writer.writerow([
            r.get("seq_id") or r.get("id") or "",
            _iso_from_ts(r.get("ts")),
            r.get("direction") or "",
            r.get("source") or "",
            r.get("method") or "",
            r.get("path") or "",
            r.get("query") or "",
            r.get("status_code") if r.get("status_code") is not None else "",
            r.get("duration_ms") or 0,
            r.get("client") or "",
            r.get("response_size") or "",
            r.get("summary") or "",
            r.get("error") or "",
        ])
    buf.seek(0)
    filename = f"api-logs-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}.csv"
    return StreamingResponse(
        iter([buf.getvalue().encode("utf-8-sig")]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/{log_id}")
async def get_api_log_detail(
    log_id: str,
    current_user: User = Depends(get_current_user_by_token),
):
    scope_cid = _log_scope(current_user)
    item = await api_log.get_by_id(log_id)
    if item is None:
        raise HTTPException(status_code=404, detail="API log not found")
    if scope_cid is not None and _as_int(item.get("company_id")) != scope_cid:
        raise HTTPException(status_code=404, detail="API log not found")
    return _to_api_detail(item)


@router.delete("/{log_id}")
async def delete_api_log_entry(
    log_id: str,
    current_user: User = Depends(get_current_user_by_token),
):
    _require_superadmin(current_user)
    deleted = await api_log.delete_by_id(log_id)
    if deleted == 0:
        raise HTTPException(status_code=404, detail="API log not found")
    return {"deleted": deleted}


@router.delete("")
async def clear_api_logs(
    scope: Optional[str] = Query(None, pattern="^(all|logs|errors)$"),
    confirm_all: bool = False,
    older_than_days: Optional[int] = Query(None, ge=0),
    company_id: Optional[int] = None,
    branch_id: Optional[int] = None,
    user_id: Optional[int] = None,
    username: Optional[str] = None,
    user_type: Optional[list[str]] = Query(None),
    method: Optional[list[str]] = Query(None),
    status_class: Optional[list[str]] = Query(None),
    status_code: Optional[list[int]] = Query(None),
    route: Optional[str] = None,
    path: Optional[str] = None,
    ip: Optional[str] = None,
    search: Optional[str] = None,
    body_search: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    since_minutes: Optional[int] = None,
    min_duration: Optional[float] = None,
    max_duration: Optional[float] = None,
    errors_only: bool = False,
    authenticated: Optional[bool] = None,
    upstream_only: bool = False,
    upstream_errors: bool = False,
    current_user: User = Depends(get_current_user_by_token),
):
    _require_superadmin(current_user)

    if scope is not None or confirm_all:
        target_scope = scope or "all"
        before_logs = await api_log.count()
        before_errs = await api_log.count_errors()
        await api_log.clear(scope=target_scope)
        deleted = (
            before_logs if target_scope == "logs"
            else before_errs if target_scope == "errors"
            else max(before_logs, before_errs)
        )
        return {
            "deleted": deleted,
            "cleared": target_scope,
            "total_logs": await api_log.count(),
            "total_errors": await api_log.count_errors(),
        }

    if older_than_days is not None:
        cutoff = time.time() - older_than_days * 86400
        deleted = await api_log.delete_matching(
            lambda r: float(r.get("ts") or 0) < cutoff,
            scope="all",
        )
        return {"deleted": deleted}

    # Filtr bo'yicha o'chirish
    raw_rows = await _load_source_rows(errors_only=errors_only)
    matched = _filter_react_logs(
        raw_rows,
        company_id=company_id,
        branch_id=branch_id,
        user_id=user_id,
        username=username,
        user_type=user_type,
        method=method,
        status_class=status_class,
        status_code=status_code,
        route=route,
        path=path,
        ip=ip,
        search=search,
        body_search=body_search,
        date_from=date_from,
        date_to=date_to,
        since_minutes=since_minutes,
        min_duration=min_duration,
        max_duration=max_duration,
        errors_only=errors_only,
        authenticated=authenticated,
        upstream_only=upstream_only,
        upstream_errors=upstream_errors,
    )
    matched_ids = {str(r.get("id") or r.get("seq_id")) for r in matched}
    if not matched_ids:
        return {"deleted": 0}
    deleted = await api_log.delete_matching(
        lambda r: str(r.get("id") or r.get("seq_id")) in matched_ids,
        scope="errors" if errors_only else "all",
    )
    return {"deleted": deleted}
