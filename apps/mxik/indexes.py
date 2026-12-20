"""Tasnif (`mxik_codes`) qidiruv indekslari — 440 ming qatorda `ILIKE '%so'z%'` butun jadvalni
o'qimasligi uchun. Startup'da FONDA, `CONCURRENTLY` (jadval qulflanmaydi, import/qidiruv to'xtamaydi),
bor bo'lsa hech narsa qilmaydi:

- `pg_trgm` kengaytmasi + GIN trigram indekslari name / brand_name / position_name / subposition_name
  (Postgres `ILIKE` va `LIKE` ni shu indeksdan bajaradi — lotin ham, kirill ham);
- `code varchar_pattern_ops` — `code LIKE '00201%'` (en_US collation'da oddiy btree buni ishlatmaydi);
- `ltrim(barcode,'0')` ifoda indeksi — shtrix-kod bosh nolsiz solishtirish (suggest, fill);
- to'liq matnli (tsvector, 'simple') GIN indeks — takliflar so'z/prefiks bo'yicha nomzod topadi;
- `mxik_choices.canon_name` trigram indeksi — o'rganilgan tanlovlarni o'xshash nom bo'yicha topish.

Kengaytma yoki indeks yaratib bo'lmasa (ruxsat yo'q, eski Postgres) — jurnalga yoziladi, qidiruv
indekssiz (sekinroq) ishlayveradi. Yarim qolgan (INVALID) indeks qayta quriladi."""
from __future__ import annotations

import asyncio
import time

from sqlalchemy import text

from config import tenancy
from config.tasks import spawn

INDEXES: list[tuple[str, str]] = [
    ("ix_mxik_name_trgm", "CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_mxik_name_trgm ON mxik_codes USING gin (name gin_trgm_ops)"),
    ("ix_mxik_brand_trgm", "CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_mxik_brand_trgm ON mxik_codes USING gin (brand_name gin_trgm_ops)"),
    ("ix_mxik_position_trgm", "CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_mxik_position_trgm ON mxik_codes USING gin (position_name gin_trgm_ops)"),
    ("ix_mxik_subposition_trgm", "CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_mxik_subposition_trgm ON mxik_codes USING gin (subposition_name gin_trgm_ops)"),
    ("ix_mxik_code_pattern", "CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_mxik_code_pattern ON mxik_codes (code varchar_pattern_ops)"),
    ("ix_mxik_barcode_bare", "CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_mxik_barcode_bare ON mxik_codes (ltrim(barcode, '0')) WHERE barcode IS NOT NULL"),
    # To'liq matnli qidiruv (so'z darajasida, prefiks bilan) — takliflar uchun nomzodlar
    ("ix_mxik_fts", "CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_mxik_fts ON mxik_codes USING gin "
                    "(to_tsvector('simple', coalesce(name,'') || ' ' || coalesce(brand_name,'') || ' ' || coalesce(position_name,'') || ' ' || coalesce(subposition_name,'')))"),
    # O'rganilgan tanlovlar — o'xshash nom bo'yicha (trigram)
    ("ix_mxik_choices_trgm", "CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_mxik_choices_trgm ON mxik_choices USING gin (canon_name gin_trgm_ops)"),
]
TRGM_INDEXES = {n for n, _ in INDEXES if n.endswith("_trgm")}

# Oxirgi natija (admin/diagnostika uchun): {nom: "ok 1.2s" | "bor" | "xato: …"}
STATUS: dict[str, str] = {}
LOCK_KEY = 85014404766541  # pg_try_advisory_lock: bir nechta worker jarayoni bir vaqtda qurmasin


async def ensure_search_indexes() -> dict[str, str]:
    """Kengaytma va indekslarni (bo'lmasa) yaratadi; har qadam natijasi STATUS ga yoziladi."""
    STATUS.clear()
    engine = tenancy.control_engine
    async with engine.connect() as conn:
        conn = await conn.execution_options(isolation_level="AUTOCOMMIT")  # CONCURRENTLY tranzaksiyasiz bo'ladi
        got = bool((await conn.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": LOCK_KEY})).scalar())
        if not got:
            STATUS["lock"] = "boshqa jarayon qurmoqda"
            return dict(STATUS)
        try:
            await conn.execute(text("SET statement_timeout = 0"))  # gin indeks 440 ming qatorda daqiqalar olishi mumkin
            return await _ensure_on(conn)
        finally:
            try:
                await conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": LOCK_KEY})
            except Exception:  # noqa: BLE001 — ulanish yopilsa qulf o'zi bo'shaydi
                pass


async def _ensure_on(conn) -> dict[str, str]:
    try:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
        trgm_ok = True
        STATUS["pg_trgm"] = "ok"
    except Exception as e:  # noqa: BLE001 — ruxsat yo'q / kengaytma yo'q
        trgm_ok = False
        STATUS["pg_trgm"] = f"xato: {str(e).splitlines()[0][:140]}"
    # Yarim qolgan (INVALID) indekslar — o'chirib qayta quriladi, aks holda IF NOT EXISTS ularni o'tkazib yuboradi
    rows = (await conn.execute(text(
        "SELECT c.relname, i.indisvalid FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid "
        "WHERE c.relname = ANY(:names)"), {"names": [n for n, _ in INDEXES]})).all()
    existing = {r[0]: bool(r[1]) for r in rows}
    for name, sql in INDEXES:
        if name in TRGM_INDEXES and not trgm_ok:
            STATUS[name] = "o'tkazildi (pg_trgm yo'q)"
            continue
        if existing.get(name) is True:
            STATUS[name] = "bor"
            continue
        t0 = time.monotonic()
        try:
            if existing.get(name) is False:
                await conn.execute(text(f"DROP INDEX CONCURRENTLY IF EXISTS {name}"))
            await conn.execute(text(sql))
            STATUS[name] = f"ok {time.monotonic() - t0:.1f}s"
        except Exception as e:  # noqa: BLE001
            STATUS[name] = f"xato: {str(e).splitlines()[0][:140]}"
    return dict(STATUS)

async def _run_logged() -> None:
    try:
        res = await ensure_search_indexes()
        built = [f"{k} {v}" for k, v in res.items() if v.startswith("ok ")]
        bad = [f"{k}: {v}" for k, v in res.items() if v.startswith("xato")]
        if built:
            print(f"[+] Tasnif qidiruv indekslari qurildi: {', '.join(built)}")
        else:
            print("[+] Tasnif qidiruv indekslari joyida")
        if bad:
            print(f"[!] Tasnif indekslari: {'; '.join(bad)}")
    except Exception as e:  # noqa: BLE001 — startup'ni to'xtatmaydi
        STATUS["error"] = str(e)[:200]
        print(f"[!] Tasnif qidiruv indekslarini qurib bo'lmadi: {e}")


def schedule() -> "asyncio.Task[None]":
    """Fonda ishga tushiradi — ilova darhol xizmat qiladi, indekslar bir necha o'n soniyada tayyor bo'ladi."""
    return spawn(_run_logged())
