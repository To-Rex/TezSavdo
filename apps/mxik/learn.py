"""Takliflar uchun o'rganish: (tovar nomi → MXIK) juftliklarini markaziy `mxik_choices` ga yozadi.

Manbalari: admin tanlagichida tanlangan kod (hits +1), 1C'dan kelgan tayyor `mxik_code`
(hits kamida 1), mavjud tovarlardan «o'rganish» (startup'da fonda hamma kompaniya bo'yicha,
yoki tovarlar sahifasidagi tugma). Hech qachon so'rovni to'xtatmaydi: xatosi jurnalga
yoziladi. Faqat nom va kod saqlanadi — kompaniya, narx, qoldiq yo'q."""
from __future__ import annotations

import asyncio
import re
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from apps.mxik.models import MxikChoice
from config import tenancy
from config.tasks import spawn

CODE_RE = re.compile(r"^\d{17}$")
CHUNK = 1000


def _canon(text: str) -> str:
    from apps.mxik.suggest import canon  # aylanma importdan qochish uchun shu yerda
    return canon(text)[:200]


def _rows(pairs) -> list[dict]:
    """(nom, kod) → yozuvlar: kod 17 raqam, nom bo'sh emas; takrorlar birlashtiriladi."""
    now = datetime.now()
    out: dict[tuple[str, str], dict] = {}
    for name, code in pairs or []:
        code = (code or "").strip()
        name = (name or "").strip()
        if not name or not CODE_RE.match(code):
            continue
        key = (_canon(name), code)
        if not key[0]:
            continue
        out[key] = {"canon_name": key[0], "code": code, "name": name[:500], "hits": 1, "updated_at": now}
    return list(out.values())


async def remember_in(session: AsyncSession, pairs, confirmed: bool = True) -> int:
    """Berilgan markaziy sessiyada yozadi (commit chaqiruvchida). `confirmed` — odam tanlagan
    (hits +1); aks holda (1C, o'rganish) hits kamida 1 bo'lib qoladi."""
    rows = _rows(pairs)
    for i in range(0, len(rows), CHUNK):
        stmt = pg_insert(MxikChoice).values(rows[i:i + CHUNK])
        stmt = stmt.on_conflict_do_update(
            index_elements=["canon_name", "code"],
            set_={
                "hits": (MxikChoice.hits + 1) if confirmed else func.greatest(MxikChoice.hits, 1),
                "name": stmt.excluded.name,
                "updated_at": stmt.excluded.updated_at,
            },
        )
        await session.execute(stmt)
    return len(rows)


async def remember(pairs, confirmed: bool = True) -> int:
    """O'z markaziy sessiyasida yozadi va commit qiladi; xatoda 0 (jurnalga yozib)."""
    rows = _rows(pairs)
    if not rows:
        return 0
    try:
        async with tenancy.control_session() as s:
            n = await remember_in(s, pairs, confirmed)
            await s.commit()
    except Exception as e:  # noqa: BLE001 — o'rganish asosiy ishni to'xtatmaydi
        print(f"[!] MXIK tanlovini eslab qolib bo'lmadi: {e}")
        return 0
    try:
        from apps.mxik import suggest
        suggest.invalidate_cache()
    except Exception:  # noqa: BLE001
        pass
    return n


async def backfill_session(tenant_session: AsyncSession) -> int:
    """Shu kompaniyaning MXIK kodi bor tovarlaridan o'rganadi (hits oshmaydi)."""
    from apps.product.models import Product
    rows = (await tenant_session.execute(
        select(Product.name, Product.mxik_code)
        .where(Product.mxik_code.isnot(None), Product.deleted_at.is_(None))
    )).all()
    return await remember([(n, c) for n, c in rows], confirmed=False)


LOCK_KEY = 85014404766542  # pg_try_advisory_lock: o'rganishni bir vaqtda bitta jarayon qiladi


async def backfill_all() -> int:
    from sqlalchemy import text
    total = 0
    async with tenancy.control_engine.connect() as lock_conn:
        lock_conn = await lock_conn.execution_options(isolation_level="AUTOCOMMIT")
        got = bool((await lock_conn.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": LOCK_KEY})).scalar())
        if not got:
            print("[+] MXIK o'rganish: boshqa jarayon bajarmoqda")
            return 0
        try:
            for t in await tenancy.list_tenants():
                try:
                    async with tenancy.tenant_session(t.id) as s:
                        total += await backfill_session(s)
                except Exception as e:  # noqa: BLE001 — bitta kompaniya bazasi ochilmasa qolganlari davom etadi
                    print(f"[!] MXIK o'rganish, kompaniya {t.id}: {e}")
        finally:
            try:
                await lock_conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": LOCK_KEY})
            except Exception:  # noqa: BLE001
                pass
    return total


async def _run_backfill_logged() -> None:
    try:
        n = await backfill_all()
        print(f"[+] MXIK takliflari mavjud tovarlardan o'rgandi: {n} ta nom→kod")
    except Exception as e:  # noqa: BLE001
        print(f"[!] MXIK o'rganish bajarilmadi: {e}")


def schedule_backfill() -> "asyncio.Task[None]":
    return spawn(_run_backfill_logged())


async def count_choices(session: AsyncSession) -> int:
    return int((await session.execute(select(func.count()).select_from(MxikChoice))).scalar() or 0)
