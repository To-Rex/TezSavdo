"""sync_queue -> 1C worker (TZ 14-15-bo'limlar).

PENDING yozuvlarni olib, 1C ning universal qabul API'siga yuboradi.
Sozlanmagan bo'lsa (ONEC_SYNC_URL bo'sh) navbat PENDING holida qoladi —
hech narsa yo'qolmaydi, 1C ulanganda yuborib olinadi.

.env:
    ONEC_SYNC_URL      — 1C HTTP xizmati manzili (masalan http://1c-host/api/sync)
    ONEC_SYNC_LOGIN    — Basic auth login (ixtiyoriy)
    ONEC_SYNC_PASSWORD — Basic auth parol (ixtiyoriy)
    ONEC_SYNC_INTERVAL — tekshirish oralig'i, sekund (default 15)
"""

import asyncio
import base64
import json
import os
import time
from datetime import datetime, timedelta

from httpx import AsyncClient
from sqlalchemy import and_, or_, select

from apps.api_log import service as api_log

# Barcha modellarning FK grafi to'liq registratsiya bo'lishi uchun —
# worker app'dan tashqarida (skript/cron) ishga tushirilganda ham kerak
import apps.routes  # noqa: F401

from apps.sale.models import Sale, SaleReturn
from apps.sync.models import (
    SyncDirection,
    SyncEntityType,
    SyncLog,
    SyncQueue,
    SyncStatus,
)
from config.database import async_session_maker

MAX_ATTEMPTS = 10
BATCH_SIZE = 50
# Worker o'lib qolsa PROCESSING da tiqilib qolgan yozuvlar shu vaqtdan
# keyin qayta olinadi (crash recovery)
STALE_PROCESSING_MINUTES = 5

_worker_task: asyncio.Task | None = None
_not_configured_logged = False


def _config() -> tuple[str, dict]:
    url = os.getenv("ONEC_SYNC_URL", "").strip()
    headers = {"Content-Type": "application/json"}
    login = os.getenv("ONEC_SYNC_LOGIN", "")
    password = os.getenv("ONEC_SYNC_PASSWORD", "")
    if login:
        credentials = base64.b64encode(f"{login}:{password}".encode()).decode()
        headers["Authorization"] = f"Basic {credentials}"
    return url, headers


async def _mark_entity_synced(session, item: SyncQueue, onec_document_id: str | None):
    if item.entity_type == SyncEntityType.SALE:
        result = await session.execute(select(Sale).where(Sale.id == item.entity_id))
        sale = result.scalar_one_or_none()
        if sale:
            sale.synced_to_1c = True
            if onec_document_id:
                sale.onec_document_id = onec_document_id
    elif item.entity_type == SyncEntityType.RETURN:
        result = await session.execute(
            select(SaleReturn).where(SaleReturn.id == item.entity_id)
        )
        sale_return = result.scalar_one_or_none()
        if sale_return:
            sale_return.synced_to_1c = True
            if onec_document_id:
                sale_return.onec_document_id = onec_document_id


async def process_pending_once() -> int:
    """PENDING navbatni bir marta qayta ishlaydi. Yuborilganlar sonini qaytaradi."""
    global _not_configured_logged
    url, headers = _config()
    if not url:
        if not _not_configured_logged:
            print("[!] ONEC_SYNC_URL not set — 1C sync worker idle (queue stays PENDING)")
            _not_configured_logged = True
        return 0

    sent = 0
    async with async_session_maker() as session:
        stale_cutoff = datetime.now() - timedelta(minutes=STALE_PROCESSING_MINUTES)
        result = await session.execute(
            select(SyncQueue)
            .where(
                or_(
                    SyncQueue.status == SyncStatus.PENDING,
                    and_(
                        SyncQueue.status == SyncStatus.PROCESSING,
                        or_(
                            SyncQueue.updated_at.is_(None),
                            SyncQueue.updated_at < stale_cutoff,
                        ),
                    ),
                ),
                SyncQueue.attempts < MAX_ATTEMPTS,
            )
            .order_by(SyncQueue.id)
            .limit(BATCH_SIZE)
            .with_for_update(skip_locked=True)
        )
        items = result.scalars().all()
        if not items:
            return 0

        now = datetime.now()
        for item in items:
            item.status = SyncStatus.PROCESSING
            item.updated_at = now
        await session.commit()

        async with AsyncClient(timeout=30) as client:
            for item in items:
                body = {
                    "entity_type": item.entity_type.value,
                    "operation": item.operation.value,
                    "external_id": item.external_id,
                    "data": json.loads(item.payload) if item.payload else None,
                }
                started = time.perf_counter()
                try:
                    response = await client.post(url, json=body, headers=headers)
                    asyncio.create_task(api_log.log_outgoing(
                        method="POST", url=url, status_code=response.status_code,
                        duration_ms=(time.perf_counter() - started) * 1000,
                        request_body=body, response_body=response.text,
                        note=f"{item.entity_type.value} {item.external_id or item.entity_id}",
                    ))
                    if response.status_code in (200, 201):
                        onec_document_id = None
                        try:
                            onec_document_id = response.json().get("document_id")
                        except Exception:
                            pass
                        item.status = SyncStatus.DONE
                        item.error = None
                        item.processed_at = datetime.now()
                        await _mark_entity_synced(session, item, onec_document_id)
                        session.add(
                            SyncLog(
                                entity_type=item.entity_type.value,
                                entity_id=item.external_id or str(item.entity_id),
                                direction=SyncDirection.TO_1C,
                                status="DONE",
                                message=f"1C accepted (HTTP {response.status_code})",
                                company_id=item.company_id,
                            )
                        )
                        sent += 1
                    else:
                        raise RuntimeError(
                            f"1C returned HTTP {response.status_code}: {response.text[:500]}"
                        )
                except Exception as e:
                    asyncio.create_task(api_log.log_outgoing(
                        method="POST", url=url, status_code=None,
                        duration_ms=(time.perf_counter() - started) * 1000,
                        request_body=body, error=str(e)[:300],
                        note=f"{item.entity_type.value} {item.external_id or item.entity_id}",
                    ))
                    item.attempts += 1
                    item.error = str(e)[:2000]
                    item.status = (
                        SyncStatus.FAILED
                        if item.attempts >= MAX_ATTEMPTS
                        else SyncStatus.PENDING
                    )
                    session.add(
                        SyncLog(
                            entity_type=item.entity_type.value,
                            entity_id=item.external_id or str(item.entity_id),
                            direction=SyncDirection.TO_1C,
                            status="ERROR",
                            message=str(e)[:2000],
                            company_id=item.company_id,
                        )
                    )
                await session.commit()

    return sent


async def sync_worker_loop():
    interval = int(os.getenv("ONEC_SYNC_INTERVAL", "15"))
    print(f"[+] 1C sync worker started (interval={interval}s)")
    while True:
        try:
            await process_pending_once()
        except asyncio.CancelledError:
            print("[+] 1C sync worker stopped")
            raise
        except Exception as e:
            print(f"[!] 1C sync worker error: {e}")
        await asyncio.sleep(interval)


def start_sync_worker() -> asyncio.Task:
    global _worker_task
    if _worker_task is None or _worker_task.done():
        _worker_task = asyncio.create_task(sync_worker_loop())
    return _worker_task


def stop_sync_worker():
    global _worker_task
    if _worker_task is not None and not _worker_task.done():
        _worker_task.cancel()
    _worker_task = None
