"""Retail admin — API loglari (router: `common.router`)."""
from __future__ import annotations

from apps.retail_admin.common import *  # noqa: F401,F403

@router.get("/api-logs", response_class=HTMLResponse)
async def api_logs_page(
    request: Request,
    user: User = Depends(get_admin_user),
):
    """So'nggi so'rovlar: kiruvchi (backendga) va chiquvchi (1C ga).

    Loglar bazada emas, Redis'da cheklangan halqa buferida turadi —
    shuning uchun shishmaydi va so'rov tezligiga ta'sir qilmaydi.
    """
    if not is_superadmin(user):
        return _redirect("/", err="API loglari faqat SUPERADMIN uchun")

    qp = request.query_params
    direction = qp.get("direction", "")
    status_class = qp.get("status", "")
    q_text = qp.get("q", "").strip().lower()
    method = qp.get("method", "")
    tenant_filter = qp.get("tenant", "").strip()  # '' — hammasi (standart), '<id>' — bitta kompaniya, 'none' — kompaniyasiz

    rows = await api_log.fetch(limit=api_log.max_entries())
    # Yo'nalish: 'in' — barcha kiruvchi, 'in_1c' — faqat 1C dan kelgan,
    # 'in_other' — 1C dan boshqa (kassa, mobil, brauzer), 'out' — 1C ga
    if direction == "in_1c":
        rows = [r for r in rows if r.get("direction") == "in" and r.get("source") == "1c"]
    elif direction == "in_other":
        rows = [r for r in rows if r.get("direction") == "in" and r.get("source") != "1c"]
    elif direction:
        rows = [r for r in rows if r.get("direction") == direction]
    # metodlar soni (Postman kabi rangli tez filtr) — metod filtridan OLDIN, tanlovda har birining soni ko'rinsin
    method_counts: dict[str, int] = {}
    for r in rows:
        m = (r.get("method") or "").upper()
        method_counts[m] = method_counts.get(m, 0) + 1
    if method:
        rows = [r for r in rows if (r.get("method") or "") == method]
    if status_class:
        def _match(r):
            code = r.get("status_code")
            if status_class == "err":
                return code is None or code >= 400 or bool(r.get("error"))
            if status_class == "ok":
                return code is not None and code < 400
            return True
        rows = [r for r in rows if _match(r)]
    speed = qp.get("speed", "")
    if speed == "slow":                                   # sekin so'rovlar — 1 soniyadan uzoq
        rows = [r for r in rows if (r.get("duration_ms") or 0) >= SLOW_MS]
    if q_text:
        rows = [
            r for r in rows
            if q_text in (r.get("path") or "").lower()
            or q_text in (r.get("request_body") or "").lower()
            or q_text in (r.get("response_body") or "").lower()
            or q_text in (r.get("note") or "").lower()
        ]

    # Kompaniya: har yozuvda `tenant` (so'rov qaysi kompaniya bazasiga borgani — token/cookie'dagi
    # tid; 1C worker'ning chiquvchi so'rovlarida — o'sha kompaniya). Hisoblar boshqa filtrlardan
    # KEYIN, kompaniya filtridan OLDIN — tanlovda har kompaniyaning joriy soni ko'rinsin.
    tenant_names = {tid: (t.name or f"#{tid}") for tid, t in tenancy.cached_tenants().items()}
    tenant_counts: dict[str, int] = {}
    for r in rows:
        key = str(r.get("tenant")) if r.get("tenant") is not None else "none"
        tenant_counts[key] = tenant_counts.get(key, 0) + 1
    if tenant_filter == "none":
        rows = [r for r in rows if r.get("tenant") is None]
    elif tenant_filter.isdigit():
        rows = [r for r in rows if str(r.get("tenant")) == tenant_filter]
    tenant_options = sorted(
        ({"id": str(tid), "name": name, "count": tenant_counts.get(str(tid), 0)} for tid, name in tenant_names.items()),
        key=lambda o: (-o["count"], o["name"].lower()))
    # loglarda bor, lekin reestrda yo'q (o'chirilgan) kompaniyalar ham tanlanadigan bo'lsin
    for key, n in tenant_counts.items():
        if key != "none" and int(key) not in tenant_names:
            tenant_options.append({"id": key, "name": f"#{key}", "count": n})

    # Saralash: loglar xotirada, shuning uchun bu yerda tez va bazaga tegmaydi
    sort = qp.get("sort", "time")
    if sort not in ("time", "duration", "status", "path"):
        sort = "time"
    desc = qp.get("dir", "desc") != "asc"
    if sort == "duration":
        rows.sort(key=lambda r: r.get("duration_ms") or 0, reverse=desc)
    elif sort == "status":
        rows.sort(key=lambda r: r.get("status_code") or 0, reverse=desc)
    elif sort == "path":
        rows.sort(key=lambda r: (r.get("path") or ""), reverse=desc)
    else:
        rows.sort(key=lambda r: r.get("ts") or 0, reverse=desc)

    for r in rows:
        ts = r.get("ts")
        r["_time"] = (
            datetime.fromtimestamp(ts).strftime("%d.%m %H:%M:%S") if ts else "—"
        )
        tid = r.get("tenant")
        r["_tenant"] = (tenant_names.get(tid) or f"#{tid}") if tid is not None else ""
        r["_headers_text"] = "\n".join(
            f"{k}: {v}" for k, v in (r.get("headers") or {}).items()
        )

    # qisqa statistika — joriy filtr bo'yicha (bufer xotirada, hisob arzon)
    durations = sorted(r.get("duration_ms") or 0 for r in rows)
    stats = {
        "count": len(rows),
        "errors": sum(1 for r in rows if (r.get("status_code") or 0) >= 400 or r.get("error")),
        "slow": sum(1 for d in durations if d >= SLOW_MS),
        "avg": round(sum(durations) / len(durations)) if durations else 0,
        "p95": round(durations[min(len(durations) - 1, int(len(durations) * 0.95))]) if durations else 0,
        "onec": sum(1 for r in rows if r.get("direction") == "out" or r.get("source") == "1c"),
    }
    if qp.get("part") == "rows":
        # «Jonli» rejim: sahifa har necha soniyada faqat qatorlarni yangilaydi (tanalarsiz — ro'yxat yengil)
        html = templates.get_template("retail_admin/_api_log_rows.html").render(rows=rows[:300], qs=_qs(request))
        return JSONResponse({"html": html, "stats": stats, "total": await api_log.count()})

    return _render(
        request, "api_logs.html", user,
        rows=rows[:300], stats=stats, speed=speed, slow_ms=SLOW_MS, body_limit=api_log.body_limit(),
        method_counts=method_counts,
        total=await api_log.count(),
        cap=api_log.max_entries(),
        ttl_hours=round(api_log.ttl_seconds() / 3600, 1),
        log_enabled=api_log.enabled(),
        storage=await api_log.storage_name(),
        direction=direction, status_class=status_class, q_text=qp.get("q", ""),
        method=method, sort=sort, dir="desc" if desc else "asc", qs=_qs(request),
        tenant_filter=tenant_filter, tenant_options=tenant_options,
        tenant_none_count=tenant_counts.get("none", 0),
    )

@router.get("/api-logs/entry/{entry_id}")
async def api_log_entry(entry_id: str, user: User = Depends(get_admin_user)):
    """Bitta log yozuvining tanalari — «Ko'rish» bosilganda yuklanadi. Ro'yxat sahifasi tanalarni o'zida
    olib yurmaydi: katta tananing boshi ham saqlanadi (`API_LOG_BODY_LIMIT` gacha), 300 qatorda bu sahifani
    o'nlab megabaytga yetkazardi."""
    if not is_superadmin(user):
        return JSONResponse({"error": "API loglari faqat SUPERADMIN uchun"}, status_code=403)
    row = await api_log.get_entry(entry_id)
    if row is None:
        return JSONResponse({"error": "Yozuv topilmadi — eskirgan yoki tozalangan"}, status_code=404)
    return JSONResponse({
        "id": row.get("id"), "request_body": row.get("request_body"), "response_body": row.get("response_body"),
        "response_size": row.get("response_size"),
        "request_truncated": api_log.is_truncated(row.get("request_body")),
        "response_truncated": api_log.is_truncated(row.get("response_body")),
        # tana yo'q bo'lsa — sababi (GET, fayl, HTML sahifa, bo'sh javob …), «-» o'rniga ko'rsatiladi
        "request_note": api_log.body_note(row, "request"), "response_note": api_log.body_note(row, "response"),
        "request_type": row.get("request_type"), "response_type": row.get("response_type"),
        "request_size": api_log.human_size(row.get("request_size")),
        "response_size_text": api_log.human_size(row.get("response_size")),
    })

@router.post("/api-logs/clear")
async def api_logs_clear(user: User = Depends(get_admin_user)):
    if not is_superadmin(user):
        return _redirect("/api-logs", err="Faqat SUPERADMIN tozalay oladi")
    await api_log.clear()
    return _redirect("/api-logs", msg="Loglar tozalandi")

__all__ = ['api_logs_page', 'api_log_entry', 'api_logs_clear']
