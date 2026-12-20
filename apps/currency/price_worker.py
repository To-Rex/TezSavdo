"""Valyutadagi narx — fon vazifa: kelajak sanali kurs kuchga kirganda so'mdagi narxni qayta hisoblaydi.

Kurs yozilganda (1C `CURRENCY_RATE`, admin «Valyuta kurslari») narxlar o'sha tranzaksiyada darhol qayta hisoblanadi
(`apps/currency/prices.reprice`). Bu vazifa faqat vaqt o'tishi bilan o'zgaradigan holat uchun: `valid_from` i kelajakda
bo'lgan kurs o'z vaqtida amal qila boshlaganda kassa / MXManager yangi so'mdagi narxni olsin. Har aylanishda har
kompaniya bazasida bitta kichik so'rov (valyutadagi narx yo'q bo'lsa shu bilan tugaydi); narx o'zgarmasa hech narsa
yozilmaydi. Bir nechta jarayon bir vaqtda ishlasa ham xavfsiz — natija bir xil.

.env:
    PRICE_RATE_INTERVAL — aylanish oralig'i, sekund (standart 120; 0 — vazifa o'chiq)
"""
from __future__ import annotations

import asyncio
import os

from config import tenancy

TENANT_CONCURRENCY = 4
_task: asyncio.Task | None = None


def _interval() -> int:
    try:
        return int(os.getenv("PRICE_RATE_INTERVAL", "120") or 0)
    except ValueError:
        return 120


async def sweep_once() -> dict:
    """Hamma faol kompaniya bo'yicha bitta aylanish. Qaytaradi: {tenants, prices} — narxi o'zgargan bazalar va qatorlar."""
    from apps.currency import prices

    gate = asyncio.Semaphore(TENANT_CONCURRENCY)

    async def one(tenant) -> int:
        async with gate:
            try:
                async with tenancy.tenant_session(tenant.id) as session:
                    moved = await prices.reprice(session)
                    if moved:
                        await session.commit()
                    return moved
            except Exception as e:  # noqa: BLE001 — bitta kompaniya xatosi boshqalarini to'xtatmasin
                print(f"[!] valyutadagi narx: tenant {tenant.id}: {str(e).splitlines()[0][:200]}")
                return 0

    tenants = list(await tenancy.list_tenants())
    moved = [m for m in await asyncio.gather(*(one(t) for t in tenants)) if m]
    return {"tenants": len(moved), "prices": sum(moved)}


async def price_worker_loop():
    interval = _interval()
    print(f"[+] price currency worker started (interval={interval}s)")
    await asyncio.sleep(min(60, interval))   # startup'ni band qilmaslik uchun birinchi aylanish biroz kechikadi
    while True:
        try:
            result = await sweep_once()
            if result["prices"]:
                print(f"[currency] valyutadagi narx qayta hisoblandi: {result['prices']} ta ({result['tenants']} baza)")
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001
            print(f"[!] price currency worker: {e}")
        await asyncio.sleep(interval)


def start_price_worker() -> asyncio.Task | None:
    global _task
    if _interval() <= 0:
        print("[!] price currency worker disabled (PRICE_RATE_INTERVAL=0)")
        return None
    if _task is None or _task.done():
        _task = asyncio.create_task(price_worker_loop())
    return _task


def stop_price_worker():
    global _task
    if _task is not None and not _task.done():
        _task.cancel()
    _task = None
