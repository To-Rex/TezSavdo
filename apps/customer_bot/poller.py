"""Mijoz boti — polling rejimi (ommaviy URL bo'lmagan serverda bot yangilanishlarni o'zi so'rab turadi). Kuryer
botidagi (`apps/telegram_courier/poller.py`) bilan bir xil; vazifalar alohida ro'yxatda."""
from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Optional

from sqlalchemy import select

from config import tenancy

_tasks: dict[int, asyncio.Task] = {}


def ensure(tid: int) -> None:
    t = _tasks.get(tid)
    if t is not None and not t.done():
        return
    try:
        _tasks[tid] = asyncio.get_running_loop().create_task(_loop(tid), name=f"customer-bot-poll-{tid}")
    except RuntimeError:
        pass


def stop(tid: int) -> None:
    t = _tasks.pop(tid, None)
    if t is not None and not t.done():
        t.cancel()


def is_running(tid: int) -> bool:
    t = _tasks.get(tid)
    return t is not None and not t.done()


async def start_all() -> int:
    from apps.customer_bot.control_models import CustomerBot

    try:
        async with tenancy.control_session() as control:
            rows = (await control.execute(select(CustomerBot.tenant_id).where(CustomerBot.status == "RUNNING",
                                                                              CustomerBot.mode == "POLLING"))).scalars().all()
    except Exception as e:  # noqa: BLE001
        print(f"[!] customer bot poller: botlar o'qilmadi: {e}")
        return 0
    for tid in rows:
        ensure(int(tid))
    return len(rows)


def stop_all() -> None:
    for tid in list(_tasks):
        stop(tid)


async def _loop(tid: int) -> None:
    from apps.customer_bot import bot as handler
    from apps.customer_bot import service
    from apps.telegram_courier import api as tg

    backoff = 2
    while True:
        try:
            async with tenancy.control_session() as control:
                row = await service.get_bot(control, tid)
                if row is None or row.status != "RUNNING" or row.mode != "POLLING":
                    return
                token, offset = service.token_of(row), row.last_update_id
            updates = await tg.api_for(token).get_updates((offset + 1) if offset is not None else None, timeout=25)
            last: Optional[int] = None
            for upd in updates:
                uid = upd.get("update_id")
                if isinstance(uid, int):
                    last = uid if last is None else max(last, uid)
                await handler.handle_update(tid, upd)
            if last is not None:
                async with tenancy.control_session() as control:
                    row = await service.get_bot(control, tid)
                    if row is not None:
                        row.last_update_id, row.last_event_at = last, datetime.now()
                        await control.commit()
            backoff = 2
        except asyncio.CancelledError:
            return
        except Exception as e:  # noqa: BLE001
            try:
                async with tenancy.control_session() as control:
                    row = await service.get_bot(control, tid)
                    if row is not None:
                        row.last_error = str(e)[:500]
                        await control.commit()
            except Exception:  # noqa: BLE001
                pass
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 60)
