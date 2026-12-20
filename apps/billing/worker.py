"""Kunlik billing tekshiruvi: muddati o‘tgan kompaniyalarni bloklaydi.

Boshqa process ishlayotgan bo‘lsa ham amal idempotent: allaqachon billing
sababli bloklangan kompaniya qayta bloklanmaydi. SUPERADMIN qo‘lda bloklagan
kompaniya avtomatik blokdan chiqarilmaydi.
"""
from __future__ import annotations

import asyncio
import os
from datetime import date, datetime

from sqlalchemy import select

from apps.billing.models import TenantBilling, TenantBillingAudit
from apps.billing.service import billing_state
from apps.company.models import Company
from apps.user.di import invalidate_tenant_sessions
from config import tenancy

BILLING_INTERVAL = max(300, int(os.getenv("BILLING_INTERVAL_SECONDS", "900") or 900))
_task: asyncio.Task | None = None


async def _audit(cs, tenant_id: int, action: str, details: dict, actor: str = "billing-worker"):
    cs.add(TenantBillingAudit(
        tenant_id=tenant_id, action=action, actor=actor, details=details,
    ))
    await cs.commit()


async def billing_cycle_once() -> dict:
    """Bir marta tekshiradi. Statistika qaytaradi."""
    today = date.today()
    async with tenancy.control_session() as cs:
        rows = (await cs.execute(
            select(TenantBilling).where(
                TenantBilling.monthly_price.isnot(None),
                TenantBilling.monthly_price > 0,
            )
        )).scalars().all()

    blocked = unblocked = 0
    for billing in rows:
        state = billing_state(billing.monthly_price, billing.next_due_date,
                              billing.grace_days, today)
        should_be_blocked = bool(state["should_block"])
        async with tenancy.tenant_session(billing.tenant_id) as ts:
            company = (await ts.execute(
                select(Company).where(Company.id == billing.tenant_id)
            )).scalar_one_or_none()
            if company is None:
                continue
            source = getattr(company, "block_source", None)
            if should_be_blocked:
                # Qo'lda bloklangan kompaniya — sababini o'zgartirmaymiz.
                if company.is_blocked and source != "billing":
                    continue
                if company.is_blocked and source == "billing":
                    continue
                company.is_blocked = True
                company.block_source = "billing"
                company.blocked_at = datetime.now()
                company.blocked_by = "billing"
                await ts.commit()
                await invalidate_tenant_sessions(ts, billing.tenant_id)
                blocked += 1
                async with tenancy.control_session() as cs:
                    await _audit(cs, billing.tenant_id, "billing_auto_block", {
                        "due_date": str(billing.next_due_date),
                        "grace_end": str(state.get("grace_end")),
                    })
            else:
                # To‘lov uzaytirilgan/o‘chirilgan bo‘lsa billing blokini ochamiz.
                if company.is_blocked and source == "billing":
                    company.is_blocked = False
                    company.block_source = None
                    company.blocked_at = None
                    company.blocked_by = None
                    await ts.commit()
                    await invalidate_tenant_sessions(ts, billing.tenant_id)
                    unblocked += 1
                    async with tenancy.control_session() as cs:
                        await _audit(cs, billing.tenant_id, "billing_auto_unblock", {
                            "due_date": str(billing.next_due_date),
                        })
    return {"blocked": blocked, "unblocked": unblocked}


async def billing_worker_loop():
    while True:
        try:
            result = await billing_cycle_once()
            if result["blocked"] or result["unblocked"]:
                print(f"[billing] auto-block={result['blocked']} auto-unblock={result['unblocked']}")
        except Exception as e:  # noqa: BLE001
            print(f"[!] billing worker: {e}")
        await asyncio.sleep(BILLING_INTERVAL)


def start_billing_worker() -> asyncio.Task:
    global _task
    if _task is None or _task.done():
        _task = asyncio.create_task(billing_worker_loop())
    return _task


def stop_billing_worker():
    global _task
    if _task is not None and not _task.done():
        _task.cancel()
    _task = None
