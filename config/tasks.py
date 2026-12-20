"""Fon vazifalari: `asyncio.create_task` natijasi saqlab qo'yiladi.

CPython hujjati ogohlantiradi: havolasi saqlanmagan Task'ni GC yarim yo'lda
yig'ib ketishi mumkin — jurnal yozuvi, kesh yangilanishi yoki fon yuklash
sezilmay yo'qoladi. `spawn` shu havolani vazifa tugaguncha ushlab turadi.
"""
from __future__ import annotations

import asyncio
from typing import Any, Coroutine

_tasks: set[asyncio.Task] = set()


def spawn(coro: Coroutine[Any, Any, Any], *, name: str | None = None) -> asyncio.Task:
    """`asyncio.create_task` kabi, lekin vazifa tugaguncha havolasi saqlanadi."""
    task = asyncio.create_task(coro, name=name)
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return task


def pending() -> int:
    return len(_tasks)
