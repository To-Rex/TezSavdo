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
from config import tenancy
from config.tasks import spawn

MAX_ATTEMPTS = 10
BATCH_SIZE = 50
# Worker o'lib qolsa PROCESSING da tiqilib qolgan yozuvlar shu vaqtdan
# keyin qayta olinadi (crash recovery)
STALE_PROCESSING_MINUTES = 5
# Bir vaqtda nechta kompaniya navbati yuboriladi
TENANT_CONCURRENCY = int(os.getenv("ONEC_SYNC_TENANT_CONCURRENCY", "4") or 4)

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
    elif item.entity_type == SyncEntityType.BONUS:
        from apps.cashback.models import CustomerBonusTransaction

        bonus = (await session.execute(
            select(CustomerBonusTransaction).where(CustomerBonusTransaction.id == item.entity_id)
        )).scalar_one_or_none()
        if bonus:
            bonus.synced_to_1c = True
            if onec_document_id:
                bonus.onec_document_id = onec_document_id
    elif item.entity_type in (SyncEntityType.PAYMENT, SyncEntityType.SUPPLIER_PAYMENT):
        # Qarz to'lovi (va ta'minotchiga to'lov) ham sotuv/qaytarish kabi belgilanadi — 1C pull rejimida qayta chiqmasin
        from apps.customer.models import CustomerTransaction

        result = await session.execute(
            select(CustomerTransaction).where(CustomerTransaction.id == item.entity_id)
        )
        tx = result.scalar_one_or_none()
        if tx:
            tx.synced_to_1c = True
            if onec_document_id:
                tx.onec_document_id = onec_document_id
    elif item.entity_type == SyncEntityType.INSTALLMENT:
        from apps.nasiya.models import InstallmentContract

        contract = (await session.execute(
            select(InstallmentContract).where(InstallmentContract.id == item.entity_id)
        )).scalar_one_or_none()
        if contract:
            contract.synced_to_1c = True
            if onec_document_id:
                contract.onec_document_id = onec_document_id
    elif item.entity_type == SyncEntityType.INSTALLMENT_PAYMENT:
        from apps.nasiya.models import InstallmentPayment

        payment = (await session.execute(
            select(InstallmentPayment).where(InstallmentPayment.id == item.entity_id)
        )).scalar_one_or_none()
        if payment:
            payment.synced_to_1c = True
            if onec_document_id:
                payment.onec_document_id = onec_document_id


async def process_pending_once() -> int:
    """PENDING navbatni bir marta qayta ishlaydi. Yuborilganlar sonini qaytaradi."""
    global _not_configured_logged
    url, headers = _config()
    if not url:
        if not _not_configured_logged:
            print("[!] ONEC_SYNC_URL not set — 1C sync worker idle (queue stays PENDING)")
            _not_configured_logged = True
        return 0

    # Har kompaniya bazasidagi navbat alohida, YONMA-YON qayta ishlanadi (bir vaqtda
    # TENANT_CONCURRENCY tasi): bitta sekin 1C boshqa kompaniyalarni kutdirmaydi.
    # Har tenant o'z Task'ida — contextvar (joriy tenant) aralashmaydi.
    slots = asyncio.Semaphore(max(1, TENANT_CONCURRENCY))

    async def one(tenant) -> int:
        # 1C o'chirilgan kompaniya navbati UMUMAN o'qilmaydi (ikkinchi himoya qatlami:
        # bayroq yoqilgan paytda qolib ketgan PENDING qatorlar keyin o'chirilsa ham yuborilmasin).
        if not bool(getattr(tenant, "onec_enabled", True)):
            return 0
        async with slots:
            try:
                async with tenancy.tenant_session(tenant.id):
                    return await _process_tenant_once(url, headers, tenant_id=tenant.id)
            except Exception as e:  # noqa: BLE001 — bitta tenant xatosi boshqalarini to'xtatmasin
                print(f"[!] 1C sync worker tenant {tenant.id}: {e}")
                return 0

    tenants = list(await tenancy.list_tenants())
    if not tenants:
        return 0
    results = await asyncio.gather(*(one(t) for t in tenants))
    return sum(results)


async def _process_tenant_once(url: str, headers: dict, tenant_id: int | None = None) -> int:
    sent = 0
    async with async_session_maker() as session:
        # Bazadan ANIQ tekshiruv (kesh eskirgan bo'lishi mumkin): yoqilgan paytda qolgan
        # PENDING qatorlar bayroq o'chirilgandan keyin ham yuborilmasin.
        if tenant_id is not None:
            from apps.sync import gate as _gate
            if not await _gate.is_enabled(session, tenant_id):
                return 0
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
                    spawn(api_log.log_outgoing(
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
                    spawn(api_log.log_outgoing(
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
