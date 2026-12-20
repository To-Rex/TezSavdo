"""Chop (print jobs) yadrosi: yo'nalish (bo'lim → printer, filial → PREBILL/SALE_RECEIPT printer),
hujjat snapshot (immutable JSON + SHA-256) va navbat yozuvi. Agent protokoli — routes_print.

Job unikal: (printer, hujjat turi, manba, hujjat versiyasi) — outbox qayta yetkazsa dublikat chiqmaydi.
Printer sozlanmagan bo'lsa job yaratilmaydi (ticket telefonda ko'rinadi, oshxona bloklanmaydi).
"""
from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.kitchen.v2.models import KitchenPrintAgent, KitchenPrintJob, KitchenPrintRoute, KitchenPrinter
from apps.kitchen.v2.transport import Ctx, emit, iso, money_str, now_utc, q2, q3, qty_str

DOC_TICKET = "KITCHEN_TICKET"
DOC_CANCEL = "KITCHEN_CANCEL"
DOC_PREBILL = "PREBILL"
DOC_RECEIPT = "SALE_RECEIPT"
SCHEMA_VERSION = 1


def canonical_bytes(document: dict) -> bytes:
    return json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def sha256_of(document: dict) -> str:
    return hashlib.sha256(canonical_bytes(document)).hexdigest()


async def route_for(session: AsyncSession, branch_id: int, document_type: str, station_id: Optional[int] = None) -> Optional[KitchenPrintRoute]:
    q = select(KitchenPrintRoute).where(KitchenPrintRoute.branch_id == branch_id, KitchenPrintRoute.document_type == document_type)
    q = q.where(KitchenPrintRoute.station_id == station_id) if station_id is not None else q.where(KitchenPrintRoute.station_id.is_(None))
    return (await session.execute(q)).scalar_one_or_none()


async def active_printer(session: AsyncSession, branch_id: int, printer_id: Optional[int]) -> Optional[KitchenPrinter]:
    if printer_id is None:
        return None
    p = (await session.execute(select(KitchenPrinter).where(KitchenPrinter.id == printer_id, KitchenPrinter.branch_id == branch_id,
                                                           KitchenPrinter.deleted_at.is_(None)))).scalar_one_or_none()
    return p if (p is not None and p.is_active) else None


async def enqueue(session: AsyncSession, ctx: Ctx, *, branch_id: int, document_type: str, source_id: int, document_version: int,
                  document: dict, station_id: Optional[int] = None, order_id: Optional[int] = None) -> list[KitchenPrintJob]:
    """Yo'nalish yoqilgan va printer faol bo'lsa job(lar) yaratadi (copies). Yo'q bo'lsa — [].
    KITCHEN_CANCEL uchun alohida yo'nalish bo'lmasa bo'limning KITCHEN_TICKET yo'nalishi (printeri) ishlatiladi."""
    route = await route_for(session, branch_id, document_type, station_id)
    if route is None and document_type == DOC_CANCEL:
        route = await route_for(session, branch_id, DOC_TICKET, station_id)
    if route is None or not route.enabled:
        return []
    printer = await active_printer(session, branch_id, route.printer_id)
    if printer is None:
        return []
    # Printerga bog'langan agent tirik emas (token muddati tugagan / uzilgan) bo'lsa — javobda ogohlantirish.
    agent = await session.get(KitchenPrintAgent, printer.agent_id)
    agent_offline = bool(agent is None or agent.status != "ACTIVE" or agent.token_expires_at <= now_utc())
    doc = {"schema_version": SCHEMA_VERSION, "document_type": document_type, "paper_width_mm": printer.paper_width_mm, **document}
    jobs: list[KitchenPrintJob] = []
    existing = (await session.execute(select(KitchenPrintJob).where(
        KitchenPrintJob.printer_id == printer.id, KitchenPrintJob.document_type == document_type,
        KitchenPrintJob.source_id == source_id, KitchenPrintJob.document_version == document_version,
        KitchenPrintJob.copy_of.is_(None)))).scalars().all()
    if existing:
        for job in existing:
            setattr(job, "agent_offline", agent_offline)
        return list(existing)
    copies = max(1, min(int(route.copies or 1), 3))
    for i in range(copies):
        d = {**doc, "copy": i > 0}
        job = KitchenPrintJob(branch_id=branch_id, printer_id=printer.id, document_type=document_type, source_id=source_id,
                              document_version=document_version if i == 0 else document_version * 100 + i,
                              document=d, document_sha256=sha256_of(d), status="PENDING", attempt=0,
                              requested_by=ctx.user_id, order_id=order_id, version=1)
        session.add(job)
        jobs.append(job)
    await session.flush()
    for job in jobs:
        setattr(job, "agent_offline", agent_offline)
        emit(ctx, session, "print.job.changed", branch_id=branch_id, station_id=station_id, order_id=order_id,
             payload={"job_id": job.id, "status": job.status, "document_type": document_type})
    return jobs


def job_out(j: KitchenPrintJob) -> dict:
    return {"id": j.id, "branch_id": j.branch_id, "printer_id": j.printer_id, "document_type": j.document_type,
            "source_id": j.source_id, "document_version": j.document_version, "status": j.status, "attempt": j.attempt,
            "created_at": iso(j.created_at), "copy_of": j.copy_of, "version": j.version,
            "agent_offline": bool(getattr(j, "agent_offline", False))}


# ---------- hujjatlar ----------
def unit_of(item, units: Optional[dict]) -> str:
    """Qator birligi: qatorga yozilgan snapshot (taom qo'shilgan paytdagi `products.unit`); yo'q bo'lsa (eski qator) —
    katalogdagi joriy birlik (`units`, `orders.print_extras`)."""
    snap = getattr(item, "unit", None)
    if snap is not None:
        return snap
    return (units or {}).get(item.product_id) or ""


def _components_out(item, components: Optional[dict], qty: Decimal, *, financial: bool) -> Optional[list[dict]]:
    """Tarkibli taom qatorining tarkibi (CR10): bitta porsiya uchun miqdor va jami (qator miqdori × porsiya miqdori)."""
    rows = (components or {}).get(item.id)
    if not rows:
        return None
    out = []
    for c in rows:
        d = {"name": c.name, "group_name": c.group_name, "unit": c.unit or "", "per_unit_quantity": qty_str(c.quantity),
             "quantity": qty_str(q3(qty * Decimal(str(c.quantity))))}
        if financial:
            d.update({"unit_price": money_str(c.unit_price), "amount": money_str(q2(Decimal(str(c.amount)) * qty))})
        out.append(d)
    return out


def ticket_document(order, ticket, items, *, station_name: Optional[str], place_name: Optional[str],
                    units: Optional[dict] = None, components: Optional[dict] = None,
                    added_ids: Optional[set] = None) -> dict:
    """Oshxona qog'ozi. `added_ids` berilsa (CR3 — ochiq ticketga qo'shildi) hujjat yangilangan ticket: hamma faol qatorlar,
    yangilari `added: true`, `revision` — ticket hujjat versiyasi."""
    lines = []
    for i in items:
        qty = Decimal(str(i.quantity)) - Decimal(str(i.cancelled_qty or 0))
        if added_ids is not None and qty <= 0:
            continue
        line = {"product_name": i.product_name, "quantity": qty_str(i.quantity if added_ids is None else qty), "note": i.note}
        if units is not None:
            line["unit"] = unit_of(i, units)
        comps = _components_out(i, components, Decimal(str(i.quantity)) if added_ids is None else qty, financial=False)
        if comps is not None:
            line["components"] = comps
        if added_ids is not None:
            line["added"] = i.id in added_ids
        lines.append(line)
    doc = {
        "order_id": order.id, "ticket_id": ticket.id, "course": ticket.course, "station_name": station_name or "",
        "place_name": place_name or "", "waiter_name": order.waiter_name or "", "copy": False, "lines": lines,
        "note": getattr(order, "note", None),
    }
    if added_ids is not None:
        doc.update({"update": True, "revision": int(ticket.document_version or 1)})
    return doc


def cancel_document(order, item, *, station_name: Optional[str], place_name: Optional[str],
                    cancelled_quantity: Decimal, remaining_quantity: Decimal, reason: str,
                    units: Optional[dict] = None, cancelled_at=None) -> dict:
    """Bekor qilingan taom cheki (`KITCHEN_CANCEL`): sarlavha «BEKOR QILINDI», stol/buyurtma/ofitsiant/vaqt,
    taom nomi, bekor qilingan miqdor va qolgani, sabab. Faqat kutilmoqda/tayyorlanmoqda bosqichidan bekor qilinganda."""
    q = qty_str(Decimal(str(cancelled_quantity)))
    rem = qty_str(Decimal(str(remaining_quantity)))
    unit = unit_of(item, units)
    line = {
        "item_id": item.id, "product_id": item.product_id, "product_name": item.product_name,
        "unit": unit, "quantity": q, "cancelled_quantity": q, "remaining_quantity": rem,
        "note": item.note, "reason": reason,
    }
    when = iso(cancelled_at or now_utc())
    return {
        "order_id": order.id, "external_id": order.external_id, "ticket_id": item.ticket_id,
        "station_name": station_name or "", "place_name": place_name or "", "waiter_name": order.waiter_name or "",
        "title": "BEKOR QILINDI", "cancelled_at": when, "reason": reason, "copy": False,
        "product_name": item.product_name, "unit": unit,
        "cancelled_quantity": q, "remaining_quantity": rem, "lines": [line],
    }


def bill_document(order, items, *, place_name: Optional[str], paid: Decimal, debt: Decimal, title: str,
                  units: Optional[dict] = None, components: Optional[dict] = None) -> dict:
    """Prebill/chek hujjati. `subtotal` — chegirmagacha; `discount`, `service` (xizmat haqi), `total` — server hisobi.
    CR7: qatorda `unit` (qatorning birlik snapshot'i; eski qatorda — katalogdagi joriy birlik), ildizda buyurtmaga muzlagan `service_rate` (foiz; 0 — foizsiz);
    tarkibli taom qatorida `components`; o'ziga xizmat buyurtmasida `self_service: true` (soxta ofitsiant nomi yo'q)."""
    subtotal = sum((Decimal(str(i.amount or 0)) + Decimal(str(i.discount or 0)) for i in items), Decimal("0"))
    discount = Decimal(str(order.discount_amount or 0))
    service = Decimal(str(getattr(order, "service_amount", 0) or 0))
    total = Decimal(str(order.total_amount or 0))
    rate = q2(getattr(order, "service_rate", None) or 0)
    lines = []
    for i in items:
        qty = Decimal(str(i.quantity)) - Decimal(str(i.cancelled_qty or 0))
        if qty <= 0:
            continue
        line = {
            "product_name": i.product_name, "quantity": qty_str(qty), "unit": unit_of(i, units),
            "unit_price": money_str(i.price), "amount": money_str(i.amount),
            "returned_quantity": qty_str(i.returned_qty or 0), "strike_through": bool((i.returned_qty or 0) > 0),
        }
        comps = _components_out(i, components, qty, financial=True)
        if comps is not None:
            line["components"] = comps
            line["base_price"] = money_str(getattr(i, "base_price", None) or 0)
        lines.append(line)
    mode = getattr(order, "service_mode", None) or "STANDARD"
    return {
        "order_id": order.id, "external_id": order.external_id, "title": title, "place_name": place_name or "",
        "waiter_name": order.waiter_name or "", "copy": False, "printed_at": iso(now_utc()),
        "service_rate": money_str(rate), "service_rate_percent": str(rate),
        "service_mode": mode, "self_service": mode == "SELF_SERVICE", "cashier_name": order.closed_by_name or "",
        "lines": lines,
        "totals": {"subtotal": money_str(subtotal), "discount": money_str(discount), "service": money_str(service),
                   "total": money_str(total), "paid": money_str(paid), "debt": money_str(debt)},
    }
