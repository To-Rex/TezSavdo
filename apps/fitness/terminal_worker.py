"""Fon ishchi: belgilarni bajarish, muddatlarni tekshirish, eski hodisalarni tozalash (B18, B17).

Ishlar (`app.py` dagi boshqa ishchilar qatorida):

  * **belgilar** — `fitness_access_marks` (o'zgarish commit bo'lgan zahoti `kick` bilan darhol,
    server o'chib qolgan bo'lsa ham keyingi tsiklda — o'zgarish yo'qolmaydi, B17);
  * **`next_check_at`** — muddati kelgan qatorlar (abonement tugashi, boshlanish kuni, vaqt oynasi,
    yopiq odamning kunlik qayta bahosi);
  * **tozalash** — `face_event_days` dan eski hodisalar, terminaldan olib tashlangan qatorlar (B18),
    `PENDING` ko'priklar TTL (B59), muddati o'tgan buyruqlar (B62).

Faqat FITNES kompaniyalari ko'riladi: magazin va oshxona bazalariga bu ishchi umuman ulanmaydi (Q1).
Yuz terminali o'chiq fitnes kompaniyasida — faqat belgilar (o'chirilganda odamlar terminaldan ketishi
uchun); muddat tekshiruvi va tozalash faqat yoqilganda.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta

from sqlalchemy import delete, select

from apps.fitness import access as acc
from apps.fitness import bridge_service as bs
from apps.fitness import bridge_sync as bsync
from apps.fitness import event_photos
from apps.fitness import settings as fs
from apps.fitness.models import FitnessAccessMark, FitnessTerminal, FitnessTerminalEvent, FitnessTerminalPerson
from config import tenancy
from config.tasks import spawn

log = logging.getLogger(__name__)

TICK_SECONDS = 30                   # tsikl oralig'i (fon ish — so'rov yo'lida emas)
CLEANUP_EVERY = 6 * 3600            # hodisalarni tozalash — olti soatda bir marta
TENANT_LIST_EVERY = 300             # fitnes kompaniyalari ro'yxati — besh daqiqada bir yangilanadi
_worker: asyncio.Task | None = None
_last_cleanup: dict[int, datetime] = {}
_locks: dict[int, asyncio.Lock] = {}
_again: set[int] = set()
_fitness: list[int] = []
_fitness_at: list[float] = [0.0]


def _lock(tid: int) -> asyncio.Lock:
    lock = _locks.get(tid)
    if lock is None:
        lock = _locks[tid] = asyncio.Lock()
    return lock


async def run_marks(session) -> int:
    """Belgilarni o'qib, a'zolarni qayta hisoblaydi (B17). Commit shu yerda."""
    ids, every, staff_ids = await bsync.take_marks(session)
    if not every and not ids and not staff_ids:
        await session.commit()
        return 0
    changed = await bsync.refresh_all(session, customer_ids=None if every else ids,
                                      staff_ids=None if every else staff_ids)
    await session.commit()
    return changed


async def run_due(session, *, now: datetime | None = None) -> int:
    """`next_check_at` o'tgan qatorlar — ularning a'zolarini qayta hisoblaydi."""
    now = now or datetime.now()
    # faqat faol terminal qatorlari (o'chirilgan terminal qatori qayta hisoblanmaydi — aks holda u
    # har tsiklda qaytib, haqiqiy navbatdagilarni siqib chiqarardi); eng eskisi birinchi
    rows = (await session.execute(
        select(FitnessTerminalPerson.customer_id, FitnessTerminalPerson.user_id)
        .join(FitnessTerminal, FitnessTerminal.id == FitnessTerminalPerson.terminal_id)
        .where(FitnessTerminal.is_active.is_(True), FitnessTerminal.leaving_at.is_(None),
               FitnessTerminalPerson.next_check_at.is_not(None),
               FitnessTerminalPerson.next_check_at <= now)
        .order_by(FitnessTerminalPerson.next_check_at)
        .limit(2000))).all()
    # a'zo va xodim qatorlari aralash (xodimda `customer_id` bo'sh — 2026-12-04)
    ids = sorted({int(c) for c, _u in rows if c is not None})
    staff_ids = sorted({int(u) for c, u in rows if c is None and u is not None})
    if not ids and not staff_ids:
        return 0
    changed = await bsync.refresh_all(session, customer_ids=ids, staff_ids=staff_ids, now=now)
    # qayta hisoblanganda vaqt o'zgarmagan bo'lsa ham `next_check_at` kelajakka suriladi
    # (`next_check` faqat kelajakni qaytaradi) — tsikl qayta-qayta shu qatorlarga qaytmaydi
    await session.commit()
    return changed


async def cleanup(session, *, now: datetime | None = None) -> int:
    """Eski hodisalarni o'chiradi (`face_event_days`) va terminaldan HAQIQATAN olib tashlangan
    uzoq yopiq qatorlarni tozalaydi (ko'prik o'chirishni tasdiqlamaguncha qator qoladi)."""
    now = now or datetime.now()
    values = await bsync._setting_values(session)          # noqa: SLF001 — faqat o'qish
    days = int(values.get("face_event_days", 90) or 90)
    keep = int(values.get("face_keep_days", 30) or 30)
    # hodisa suratlari: muddati o'tgani o'chadi (hodisa qoladi), o'chiriladigan hodisaning surati ham
    photos_gone = await event_photos.purge(session, now=now, days=fs.normalize(values)["event_photo_days"])
    old_events = FitnessTerminalEvent.happened_at < now - timedelta(days=days)
    photos_gone += await event_photos.drop_for_events(session, old_events)
    result = await session.execute(delete(FitnessTerminalEvent).where(old_events))
    gone = await session.execute(
        delete(FitnessTerminalPerson).where(FitnessTerminalPerson.state == acc.ABSENT,
                                            FitnessTerminalPerson.applied_rev >= FitnessTerminalPerson.rev,
                                            FitnessTerminalPerson.closed_since.is_not(None),
                                            FitnessTerminalPerson.closed_since <= acc.forget_date(now.date(), keep)))
    await session.commit()
    return int((result.rowcount or 0) + (gone.rowcount or 0) + photos_gone)


async def sweep_tenant(tid: int, *, now: datetime | None = None) -> int:
    """Bitta fitnes kompaniyasi: belgilar → muddatlar → (vaqti kelganda) tozalash."""
    now = now or datetime.now()
    async with _lock(tid):
        async with tenancy.tenant_session(tid) as session:
            enabled = await bsync.effective_enabled(session)
            has_marks = (await session.execute(select(FitnessAccessMark.id).limit(1))).first() is not None
            total = await run_marks(session) if has_marks else 0
            if not enabled:
                return total
            total += await run_due(session, now=now)
            last = _last_cleanup.get(tid)
            if last is None or (now - last) > timedelta(seconds=CLEANUP_EVERY):
                total += await cleanup(session, now=now)
                _last_cleanup[tid] = now
    return total


def kick(tid: int) -> None:
    """Commit bo'lgan o'zgarishni darhol hisoblash (`access_hooks`). Ishlayotgan bo'lsa — yana bir marta.

    So'rov kutmaydi: hisob fonda. Ishchi o'chirilgan bo'lsa (`FITNESS_TERMINAL_WORKER=0`) ham ishlaydi —
    bu tsikl emas, bir martalik hisob.
    """
    if _lock(tid).locked():
        _again.add(tid)
        return
    spawn(_kick(tid), name=f"fitness-terminal-kick-{tid}")


async def _kick(tid: int) -> None:
    for _ in range(5):                       # ko'pi bilan 5 marta ketma-ket (cheksiz aylanmasin)
        _again.discard(tid)
        try:
            await sweep_tenant(tid)
        except Exception as e:  # noqa: BLE001
            log.warning("terminal ishchisi (kompaniya %s, darhol): %s", tid, str(e).splitlines()[0][:160])
            return
        if tid not in _again:
            return


async def fitness_tenants(*, force: bool = False) -> list[int]:
    """Faol FITNES kompaniyalari. Ro'yxat besh daqiqada bir yangilanadi (har tsiklda markaziy bazaga emas)."""
    loop = asyncio.get_running_loop()
    if force or not _fitness_at[0] or loop.time() - _fitness_at[0] > TENANT_LIST_EVERY:
        tenants = await tenancy.refresh_tenants(force=True)
        _fitness[:] = [t.id for t in tenants.values()
                       if t.status == "active" and str(getattr(t, "business_type", "") or "").upper() == "FITNESS"]
        _fitness_at[0] = loop.time()
    return list(_fitness)


async def sweep_once(*, now: datetime | None = None) -> int:
    """Hamma fitnes kompaniyasi. Bitta kompaniyadagi xato qolganlariga ta'sir qilmaydi."""
    now = now or datetime.now()
    done = 0
    try:
        async with tenancy.control_session() as control:
            changed = await bs.expire_pending(control, now=now)      # PENDING ko'priklar TTL (B59)
            changed += await bs.expire_commands(control, now=now)    # javobsiz buyruqlar (B62)
            changed += await bs.purge_commands(control, now=now)     # eski buyruqlar (audit 30 kun)
            if changed:
                await control.commit()
    except Exception as e:  # noqa: BLE001
        log.debug("markaziy tozalash bo'lmadi: %s", e)
    try:
        tenants = await fitness_tenants()
    except Exception as e:  # noqa: BLE001
        log.warning("terminal ishchisi: kompaniyalar o'qilmadi — %s", e)
        return done
    for tid in tenants:
        try:
            done += await sweep_tenant(tid, now=now)
        except Exception as e:  # noqa: BLE001
            log.warning("terminal ishchisi (kompaniya %s): %s", tid, str(e).splitlines()[0][:160])
    return done


async def _loop() -> None:
    while True:
        try:
            await asyncio.sleep(TICK_SECONDS)
            await sweep_once()
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001
            log.warning("terminal ishchisi: %s", e)


def start() -> None:
    """Fon ishchi (`app.py` lifespan). `FITNESS_TERMINAL_WORKER=0` — o'chiradi."""
    global _worker
    import os

    if os.environ.get("FITNESS_TERMINAL_WORKER", "").strip() in ("0", "false", "off"):
        return
    if _worker is None or _worker.done():
        _worker = spawn(_loop(), name="fitness-terminal-worker")


async def stop() -> None:
    global _worker
    if _worker is not None:
        _worker.cancel()
        try:
            await _worker
        except (asyncio.CancelledError, Exception):  # noqa: BLE001
            pass
        _worker = None
