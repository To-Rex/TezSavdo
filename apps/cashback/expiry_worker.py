"""Keshbek muddati — fon vazifa: muddati o'tgan bonusni kuydiradi (har kompaniya bazasida).

Pul yo'li bunga bog'liq emas: har to'lov / hisoblash oldidan `expiry.settle` mijoz qulfi ostida o'zi kuydiradi,
o'qish yo'llari (kassa mijoz kartasi, mijoz ilovasi) muddati o'tganini balansdan ayirib ko'rsatadi. Bu vazifa
kuyishni o'z vaqtida yozuvga aylantiradi: EXPIRE harakati, `customers.bonus_balance` (kassa katalogi), 1C navbati.

Muddat o'chirilgan (NONE) kompaniyada bitta kichik so'rov bilan tugaydi. Bir nechta jarayon (worker) bir vaqtda
ishlasa ham xavfsiz: har mijoz `FOR UPDATE` ostida, kuygan partiya ikkinchi marta kuymaydi.

.env:
    BONUS_EXPIRY_INTERVAL — aylanish oralig'i, sekund (standart 300; 0 — vazifa o'chiq)
"""
from __future__ import annotations

import asyncio
import os

from config import tenancy

TENANT_CONCURRENCY = 4
_task: asyncio.Task | None = None


def _interval() -> int:
    try:
        return int(os.getenv("BONUS_EXPIRY_INTERVAL", "300") or 0)
    except ValueError:
        return 300


async def sweep_once() -> dict:
    """Hamma faol kompaniya bo'yicha bitta aylanish. Qaytaradi: {tenants, customers, expired}."""
    from apps.cashback import expiry

    gate = asyncio.Semaphore(TENANT_CONCURRENCY)

    async def one(tenant) -> dict | None:
        async with gate:
            try:
                async with tenancy.tenant_session(tenant.id) as session:
                    return await expiry.sweep_tenant(session)
            except Exception as e:  # noqa: BLE001 — bitta kompaniya xatosi boshqalarini to'xtatmasin
                print(f"[!] kashbek muddati: tenant {tenant.id}: {str(e).splitlines()[0][:200]}")
                return None

    tenants = list(await tenancy.list_tenants())
    results = [r for r in await asyncio.gather(*(one(t) for t in tenants)) if r and r["active"]]
    return {"tenants": len(results), "customers": sum(r["customers"] for r in results),
            "expired": sum((r["expired"] for r in results), 0)}


async def expiry_worker_loop():
    interval = _interval()
    print(f"[+] cashback expiry worker started (interval={interval}s)")
    await asyncio.sleep(min(60, interval))   # startup'ni band qilmaslik uchun birinchi aylanish biroz kechikadi
    while True:
        try:
            result = await sweep_once()
            if result["customers"]:
                print(f"[cashback] muddati tugagan kashbek: {result['customers']} mijoz, {result['expired']} so'm")
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001
            print(f"[!] cashback expiry worker: {e}")
        await asyncio.sleep(interval)


def start_expiry_worker() -> asyncio.Task | None:
    global _task
    if _interval() <= 0:
        print("[!] cashback expiry worker disabled (BONUS_EXPIRY_INTERVAL=0)")
        return None
    if _task is None or _task.done():
        _task = asyncio.create_task(expiry_worker_loop())
    return _task


def stop_expiry_worker():
    global _task
    if _task is not None and not _task.done():
        _task.cancel()
    _task = None
