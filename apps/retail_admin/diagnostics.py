"""Admin bosh sahifasidagi diagnostika: baza, Redis, MinIO, 1C worker, Firebase, pg_dump, MXIK,
API jurnali, fon vazifalari, server va tizim resurslari.

Har tekshiruv o'z vaqt chegarasi bilan (DIAG_TIMEOUT_S, standart 5 s) yonma-yon bajariladi —
birortasi osilsa ham sahifa javob oladi. Faqat o'qiydi; URL'lardan login/parol olib
tashlanadi, hech qanday sir qaytmaydi.
"""
from __future__ import annotations

import asyncio
import os
import platform
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Awaitable, Callable
from urllib.parse import urlparse

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from config import tenancy

STARTED_AT = time.time()  # modul ilova bilan birga yuklanadi ≈ jarayon boshlanishi

OK, WARN, FAIL, OFF = "ok", "warn", "fail", "off"
_RANK = {OK: 0, OFF: 1, WARN: 2, FAIL: 3}


@dataclass
class Check:
    key: str
    title: str
    status: str = OK
    summary: str = ""
    details: list[str] = field(default_factory=list)
    ms: int = 0
    hint: str = ""


def _timeout() -> float:
    try:
        return max(1.0, float(os.getenv("DIAG_TIMEOUT_S", "5") or 5))
    except ValueError:
        return 5.0


def host_of(url: str | None) -> str:
    """`scheme://user:pass@host:port/db` → `host:port/db` (login/parolsiz)."""
    if not url:
        return ""
    try:
        p = urlparse(url if "://" in url else "//" + url)
        host = p.hostname or ""
        if p.port:
            host += f":{p.port}"
        return host + (p.path if p.path and p.path != "/" else "")
    except Exception:  # noqa: BLE001
        return "?"


def _fmt_uptime(seconds: float) -> str:
    s = int(seconds)
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m, _ = divmod(s, 60)
    return (f"{d} kun " if d else "") + f"{h:02d}:{m:02d}"


def _pool_text(engine) -> str:
    try:
        pool = engine.pool
        return f"pool: band {pool.checkedout()} / bo'sh {pool.checkedin()} / overflow {pool.overflow()}"
    except Exception:  # noqa: BLE001
        return ""


# --------------------------------------------------------------------------- checks

async def check_control_db() -> Check:
    c = Check("control_db", "Markaziy baza (PostgreSQL)")
    url = tenancy.CONTROL_DATABASE_URL
    c.details.append(f"manzil: {host_of(url)}")
    async with tenancy.control_engine.connect() as conn:
        row = (await conn.execute(text("SELECT version(), current_database(), now()"))).first()
    ver = str(row[0]).split(",")[0] if row else "?"
    tenants = tenancy.cached_tenants()
    active = sum(1 for t in tenants.values() if getattr(t, "status", "active") == "active")
    c.summary = f"ulandi · {ver} · {active} ta kompaniya"
    c.details.append(f"kompaniyalar: {active} faol / {len(tenants)} jami (kesh)")
    pt = _pool_text(tenancy.control_engine)
    if pt:
        c.details.append(pt)
    return c


async def check_tenant_db(session: AsyncSession, tenant_id: int | None) -> Check:
    c = Check("tenant_db", "Kompaniya bazasi")
    if tenant_id is None:
        c.status, c.summary = OFF, "tanlangan kompaniya yo'q (SUPERADMIN)"
        return c
    db = (await session.execute(text("SELECT current_database()"))).scalar()
    versions = {r[0] for r in (await session.execute(text("SELECT version_num FROM alembic_version"))).all()}
    head = tenancy.alembic_head()
    st = (await session.execute(text("SHOW statement_timeout"))).scalar()
    conns = (await session.execute(text("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()"))).scalar()
    c.details.append(f"baza: {db}")
    c.details.append(f"migratsiya: {', '.join(sorted(versions)) or '—'} (kod: {head or '?'})")
    c.details.append(f"statement_timeout: {st} · ulanishlar: {conns}")
    eng = tenancy._engines.get(tenant_id)
    if eng is not None:
        pt = _pool_text(eng)
        if pt:
            c.details.append(pt)
    if head and not tenancy.schema_at_head(versions):
        c.status, c.summary = WARN, f"{db} · migratsiya mos emas ({', '.join(sorted(versions)) or '—'} ≠ {head})"
        c.hint = "Ilova qayta ishga tushganda migratsiya qo'llanadi; bo'lmasa loglarni tekshiring."
    else:
        c.summary = f"{db} · sxema joyida"
    return c


async def check_redis(tenant_id: int | None) -> Check:
    from config.redis import REDIS_URL, get_redis
    c = Check("redis", "Redis (kesh, jonli kanal, API jurnali)")
    c.details.append(f"manzil: {host_of(REDIS_URL)}")
    r = await get_redis()
    if r is None:
        c.status, c.summary = FAIL, "mijoz yaratilmadi"
        c.hint = "REDIS_URL noto'g'ri. Kesh va jonli kanal xotira rejimida ishlaydi."
        return c
    t0 = time.perf_counter()
    await r.ping()
    lat = (time.perf_counter() - t0) * 1000
    try:
        info = await r.info("default")
        c.details.append(f"versiya {info.get('redis_version', '?')} · xotira {info.get('used_memory_human', '?')} · mijozlar {info.get('connected_clients', '?')}")
    except Exception:  # noqa: BLE001 — info ruxsati bo'lmasa ham ping yetarli
        pass
    if tenant_id is not None:
        try:
            from apps.realtime import bus
            c.details.append(f"jonli kanal oqimi: oxirgi id {await bus.last_id(tenant_id)}")
        except Exception:  # noqa: BLE001
            pass
    c.summary = f"ulandi · {lat:.0f} ms"
    return c


async def check_minio() -> Check:
    from config.minio import MINIO_BUCKET, MINIO_ENDPOINT, MINIO_SECURE
    from services import minio_storage
    c = Check("minio", "MinIO (rasmlar, relizlar, baza nusxalari)")
    c.details.append(f"manzil: {'https' if MINIO_SECURE else 'http'}://{host_of(MINIO_ENDPOINT)} · bucket: {MINIO_BUCKET}")

    def probe() -> bool:
        return bool(minio_storage._get_client().bucket_exists(MINIO_BUCKET))

    t0 = time.perf_counter()
    exists = await asyncio.to_thread(probe)
    lat = (time.perf_counter() - t0) * 1000
    if exists:
        c.summary = f"ulandi · bucket bor · {lat:.0f} ms"
    else:
        c.status, c.summary = WARN, f"ulandi, lekin «{MINIO_BUCKET}» bucket yo'q"
    return c


async def check_sync_worker(session: AsyncSession, tenant_id: int | None) -> Check:
    from apps.sync import worker
    from apps.sync.models import SyncLog, SyncQueue, SyncStatus
    c = Check("sync_worker", "1C sinxronizatsiya (worker va navbat)")
    url = (os.getenv("ONEC_SYNC_URL") or "").strip()
    task = worker._worker_task
    alive = task is not None and not task.done()
    interval = os.getenv("ONEC_SYNC_INTERVAL", "15")
    c.details.append(f"1C manzili: {host_of(url) if url else '— (ONEC_SYNC_URL yo‘q)'} · oraliq {interval} s · bir vaqtda {worker.TENANT_CONCURRENCY} kompaniya")
    if tenant_id is not None:
        rows = (await session.execute(
            select(SyncQueue.status, func.count()).group_by(SyncQueue.status))).all()
        counts = {(k.value if hasattr(k, "value") else str(k)): int(v) for k, v in rows}
        last = (await session.execute(select(func.max(SyncLog.created_at)))).scalar()
        c.details.append("navbat: " + ", ".join(f"{k} {counts.get(k, 0)}" for k in ("PENDING", "PROCESSING", "DONE", "FAILED")))
        c.details.append(f"oxirgi jurnal: {last.strftime('%d.%m %H:%M:%S') if last else '—'}")
    else:
        counts = {}
    if not url:
        c.status, c.summary = OFF, "1C manzili sozlanmagan — navbat PENDING da qoladi"
        c.hint = "Dokploy env: ONEC_SYNC_URL, ONEC_SYNC_LOGIN, ONEC_SYNC_PASSWORD."
    elif not alive:
        c.status, c.summary = FAIL, "worker ishlamayapti"
        c.hint = "Ilovani qayta ishga tushiring; loglarda «1C sync worker» xatosini qidiring."
    elif counts.get("FAILED", 0):
        c.status, c.summary = WARN, f"worker ishlayapti · {counts['FAILED']} ta FAILED"
        c.hint = "Sinxronizatsiya sahifasida xato sababini ko'ring (retry mumkin)."
    elif counts.get("PENDING", 0) > 200:
        c.status, c.summary = WARN, f"worker ishlayapti · navbatda {counts['PENDING']} ta kutmoqda"
    else:
        c.summary = "worker ishlayapti" + (f" · PENDING {counts.get('PENDING', 0)}" if counts else "")
    return c


async def check_firebase() -> Check:
    import firebase_admin
    c = Check("firebase", "Firebase (push bildirishnomalar)")
    project = os.getenv("FIREBASE_PROJECT_ID") or ""
    if firebase_admin._apps:
        c.summary = f"sozlangan · loyiha {project or '?'}"
    elif project:
        c.status, c.summary = WARN, "env bor, lekin ishga tushmagan"
        c.hint = "FIREBASE_PRIVATE_KEY formatini tekshiring (\\n belgilar)."
    else:
        c.status, c.summary = OFF, "sozlanmagan — push o'chiq"
    return c


async def check_pg_tools() -> Check:
    from apps.database_backup import pg_tools
    c = Check("pg_tools", "PostgreSQL asboblari (pg_dump / pg_restore)")
    found = {n: await asyncio.to_thread(pg_tools.find_tool, n) for n in ("pg_dump", "pg_restore")}
    have = [n for n, p in found.items() if p]
    for n, p in found.items():
        c.details.append(f"{n}: {p or 'yo‘q'}")
    if len(have) == 2:
        c.summary = "bor — baza nusxasi va import ishlaydi"
    elif have:
        c.status, c.summary = WARN, f"faqat {', '.join(have)}"
    else:
        c.status, c.summary = WARN, "yo'q — baza nusxasi/import vaqtincha ishlamaydi"
        c.hint = "docs/DEPLOY.md «PostgreSQL mijoz asboblari»."
    return c


async def check_mxik(control: AsyncSession) -> Check:
    from apps.mxik import indexes as mxik_indexes
    from apps.mxik import service as mxik_service
    c = Check("mxik", "MXIK (Tasnif) ma'lumotnomasi")
    try:
        n = await mxik_service.count_codes(control)
    except Exception as e:  # noqa: BLE001
        c.status, c.summary = WARN, "jadval o'qilmadi"
        c.details.append(str(e).splitlines()[0][:160])
        return c
    status = dict(mxik_indexes.STATUS)
    bad = [f"{k}: {v}" for k, v in status.items() if str(v).startswith("xato")]
    built = sum(1 for v in status.values() if str(v) == "bor" or str(v).startswith("ok"))
    c.details.append(f"kodlar: {n:,}".replace(",", " "))
    if status:
        c.details.append(f"qidiruv indekslari: {built} tayyor" + (f", {len(bad)} xato" if bad else "") + (f" · {status.get('lock')}" if status.get("lock") else ""))
    c.details.extend(bad[:4])
    if n == 0:
        c.status, c.summary = WARN, "ma'lumotnoma bo'sh — Excel shablonidan yuklang"
    elif bad:
        c.status, c.summary = WARN, f"{n:,} kod · indeks xatosi".replace(",", " ")
    else:
        c.summary = f"{n:,} ta kod".replace(",", " ")
    return c


async def check_logins() -> Check:
    c = Check("logins", "Loginlar (butun tizimda noyoblik)")
    res = await tenancy.rebuild_user_index()
    async with tenancy.control_session() as s:
        from sqlalchemy import func as _f
        indexed = (await s.execute(select(_f.count()).select_from(tenancy.UserIndex))).scalar() or 0
    c.details.append(f"foydalanuvchilar: {res['users']} · indeks: {indexed} yozuv · yangi qo'shildi: {res['indexed']}")
    if res["dup"]:
        c.status = WARN
        c.summary = f"{len(res['dup'])} ta takror — bir nom bir nechta kompaniyada"
        c.details.extend(f"{k} → kompaniyalar {', '.join(str(x) for x in sorted(set(v)))}" for k, v in list(res["dup"].items())[:10])
        c.hint = "Takror login bilan faqat indeks ko'rsatgan kompaniyaga kirib bo'ladi — birini qayta nomlang. Yangi takror endi yaratilmaydi."
    else:
        c.summary = "takror yo'q — har login bitta kompaniyada"
    return c


async def check_api_log() -> Check:
    from apps.api_log import service as api_log
    c = Check("api_log", "API jurnali")
    if not api_log.enabled():
        c.status, c.summary = OFF, "o'chirilgan"
        return c
    n = await api_log.count()
    c.summary = f"yoqilgan · {n} yozuv (chegara {api_log.max_entries()})"
    return c


async def check_background() -> Check:
    from config import tasks
    c = Check("background", "Fon vazifalari")
    vt = tenancy.verify_task
    parts = [f"faol vazifalar: {tasks.pending()}"]
    if vt is not None:
        if vt.done():
            err = vt.exception() if not vt.cancelled() else None
            parts.append("tenant tekshiruvi: tugadi" + (f" (xato: {err})" if err else ""))
        else:
            parts.append("tenant tekshiruvi: ketmoqda")
    c.details.extend(parts)
    c.summary = parts[0]
    if vt is not None and vt.done() and not vt.cancelled() and vt.exception():
        c.status = WARN
    return c


async def check_server() -> Check:
    from config.timezone import APP_TIMEZONE, DB_STATEMENT_TIMEOUT_MS
    c = Check("server", "Ilova va server")
    workers = os.getenv("WEB_CONCURRENCY", "1")
    c.summary = f"ish vaqti {_fmt_uptime(time.time() - STARTED_AT)} · Python {platform.python_version()} · {workers} worker"
    c.details.append(f"host: {platform.node()} · {platform.system()} {platform.release()}")
    c.details.append(f"port: {os.getenv('PORT', '8002')} · vaqt zonasi: {APP_TIMEZONE} · statement_timeout: {DB_STATEMENT_TIMEOUT_MS} ms")
    c.details.append(f"server vaqti: {datetime.now().strftime('%d.%m.%Y %H:%M:%S')} · boshlangan: {datetime.fromtimestamp(STARTED_AT).strftime('%d.%m %H:%M:%S')}")
    c.details.append(f"reload: {'yoqiq' if os.getenv('UVICORN_RELOAD', '').lower() in ('1', 'true', 'yes', 'on') else 'yo‘q'} · asyncio: {type(asyncio.get_running_loop()).__module__.split('.')[0]}")
    return c


async def check_system() -> Check:
    import psutil
    c = Check("system", "Tizim resurslari (konteyner)")

    def snap() -> dict[str, Any]:
        vm = psutil.virtual_memory()
        try:
            du = psutil.disk_usage("/")
            disk = f"{du.percent:.0f}% band ({du.free // (1024 ** 3)} GB bo'sh)"
            disk_pct = du.percent
        except Exception:  # noqa: BLE001
            disk, disk_pct = "?", 0
        return {"cpu": psutil.cpu_percent(interval=None), "cores": psutil.cpu_count() or 0,
                "mem": vm.percent, "mem_free": vm.available // (1024 ** 2), "disk": disk, "disk_pct": disk_pct,
                "load": os.getloadavg() if hasattr(os, "getloadavg") else None}

    s = await asyncio.to_thread(snap)
    c.summary = f"CPU {s['cpu']:.0f}% · RAM {s['mem']:.0f}% · disk {s['disk']}"
    c.details.append(f"yadrolar: {s['cores']} · load: {', '.join(f'{x:.2f}' for x in s['load']) if s['load'] else '?'}")
    c.details.append(f"bo'sh RAM: {s['mem_free']} MB")
    if s["mem"] >= 92 or s["disk_pct"] >= 92:
        c.status, c.hint = FAIL, "Xotira/disk deyarli to'lgan — ilova to'xtab qolishi mumkin."
    elif s["mem"] >= 80 or s["disk_pct"] >= 80 or s["cpu"] >= 90:
        c.status = WARN
    return c


async def check_desktop(control: AsyncSession) -> Check:
    """Har dastur (kassa, MXManager, MX Food, MXBridge) uchun joriy reliz."""
    from apps.desktop_update.models import APP_KINDS, APP_TITLES, DesktopAppVersion
    c = Check("desktop", "Dastur relizlari (kassa, MXManager, MX Food, MXBridge)")
    rows: dict[str, DesktopAppVersion | None] = {}
    try:
        for app in APP_KINDS:
            rows[app] = (await control.execute(
                select(DesktopAppVersion)
                .where(DesktopAppVersion.deleted_at.is_(None), DesktopAppVersion.app == app)
                .order_by(DesktopAppVersion.id.desc()).limit(1))).scalar_one_or_none()
    except Exception as e:  # noqa: BLE001 — markaziy jadval yo'q bo'lsa xato emas, ogohlantirish
        c.status, c.summary = WARN, "relizlar jadvali o'qilmadi"
        c.details.append(str(e).splitlines()[0][:160])
        return c
    if not any(rows.values()):
        c.status, c.summary = OFF, "reliz e'lon qilinmagan"
        return c
    parts = []
    for app in APP_KINDS:
        row = rows.get(app)
        title = APP_TITLES.get(app, app)
        if row is None:
            parts.append(f"{title}: yo'q")
            continue
        parts.append(f"{title} {row.version}" + (" · majburiy" if getattr(row, "mandatory", False) else ""))
        c.details.append(f"{title}: {row.object_key} · {row.created_at.strftime('%d.%m.%Y %H:%M') if row.created_at else ''}")
    c.summary = " · ".join(parts)
    return c


# --------------------------------------------------------------------------- runner

async def _run(name: str, title: str, fn: Callable[[], Awaitable[Check]], timeout: float) -> Check:
    t0 = time.perf_counter()
    try:
        c = await asyncio.wait_for(fn(), timeout=timeout)
    except asyncio.TimeoutError:
        c = Check(name, title, FAIL, f"{timeout:.0f} s ichida javob bermadi")
        c.hint = "Tarmoq/firewall yoki xizmat to'xtagan. Ilova bu tekshiruvga bog'liq holda kutmaydi."
    except Exception as e:  # noqa: BLE001
        msg = str(e).splitlines()[0] if str(e) else type(e).__name__
        c = Check(name, title, FAIL, msg[:200])
    c.ms = int((time.perf_counter() - t0) * 1000)
    return c


async def run_all(session: AsyncSession, control: AsyncSession, tenant_id: int | None) -> dict:
    """Hamma tekshiruv yonma-yon; natija bosh sahifa kartasi uchun JSON."""
    timeout = _timeout()
    plan: list[tuple[str, str, Callable[[], Awaitable[Check]]]] = [
        ("control_db", "Markaziy baza (PostgreSQL)", check_control_db),
        ("tenant_db", "Kompaniya bazasi", lambda: check_tenant_db(session, tenant_id)),
        ("redis", "Redis (kesh, jonli kanal, API jurnali)", lambda: check_redis(tenant_id)),
        ("minio", "MinIO (rasmlar, relizlar, baza nusxalari)", check_minio),
        ("sync_worker", "1C sinxronizatsiya (worker va navbat)", lambda: check_sync_worker(session, tenant_id)),
        ("firebase", "Firebase (push bildirishnomalar)", check_firebase),
        ("pg_tools", "PostgreSQL asboblari (pg_dump / pg_restore)", check_pg_tools),
        ("mxik", "MXIK (Tasnif) ma'lumotnomasi", lambda: check_mxik(control)),
        ("desktop", "Kassa dasturi relizi", lambda: check_desktop(control)),
        ("logins", "Loginlar (butun tizimda noyoblik)", check_logins),
        ("api_log", "API jurnali", check_api_log),
        ("background", "Fon vazifalari", check_background),
        ("server", "Ilova va server", check_server),
        ("system", "Tizim resurslari (konteyner)", check_system),
    ]
    # Baza sessiyalari bitta ulanishda navbat bilan ishlaydi (bir sessiyani ikki task bir vaqtda
    # ishlata olmaydi): tenant/control tekshiruvlari ketma-ket, qolganlari yonma-yon.
    uses_session = {"tenant_db", "sync_worker"}
    uses_control = {"mxik", "desktop"}

    async def serial(keys: set[str], sess: AsyncSession) -> list[Check]:
        out = []
        for name, title, fn in plan:
            if name in keys:
                out.append(await _run(name, title, fn, timeout))
                try:
                    await sess.rollback()  # xato qolgan tranzaksiya keyingi tekshiruvni buzmasin
                except Exception:  # noqa: BLE001
                    pass
        return out

    parallel = [_run(n, t, f, timeout) for n, t, f in plan if n not in uses_session | uses_control]
    groups = await asyncio.gather(serial(uses_session, session), serial(uses_control, control), *parallel)
    checks: list[Check] = []
    for g in groups:
        checks.extend(g if isinstance(g, list) else [g])
    order = {n: i for i, (n, _t, _f) in enumerate(plan)}
    checks.sort(key=lambda c: order.get(c.key, 99))
    overall = max((c.status for c in checks), key=lambda s: _RANK.get(s, 0), default=OK)
    return {
        "checked_at": datetime.now().isoformat(timespec="seconds"),
        "overall": overall,
        "counts": {s: sum(1 for c in checks if c.status == s) for s in (OK, WARN, FAIL, OFF)},
        "checks": [asdict(c) for c in checks],
    }
