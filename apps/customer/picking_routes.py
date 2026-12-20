"""Yig'uvchi (PICKER) API — `/api/v1/orders/picking` (xodim tokeni; kassa ilovasi, Android).

Navbat (filial bo'yicha) → olish (claim) → qatorlarni skaner/qo'lda belgilash → tayyor (complete).
Ruxsat: PICKER, CASHIER, SALESMAN, MANAGER, ADMIN, SUPERADMIN. Yig'uvchi faqat o'z filiali
(`users.branch_id`) buyurtmalarini ko'radi; filialsiz xodim — kompaniyadagi hammasini.
Boshqa yig'uvchining buyurtmasini faqat menejer bo'shatadi. Qabul (sotuv + qarz) — avvalgidek
`POST /api/v1/orders/{id}/accept` (kassir), PICKED bo'lsa yig'ilgan miqdor bilan.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.customer import picking_service as svc
from apps.customer.control_models import CustomerAccount, CustomerOrder, CustomerOrderItem
from apps.customer.paging import cut_page, page_limit
from apps.user.di import get_current_user_by_token
from apps.user.models import User
from config import tenancy
from config.database import get_async_session, get_control_session

router = APIRouter(prefix="/orders/picking", tags=["Customer Picking"])


class PickItemIn(BaseModel):
    status: str = Field(description="FOUND | PARTIAL | MISSING | SUBSTITUTED | PENDING (bekor)", examples=["FOUND"])
    picked_quantity: Optional[Decimal] = Field(None, gt=0, description="Yig'ilgan miqdor; FOUND da bo'sh — buyurtmadagi miqdor.", examples=[2])
    substitute_external_id: Optional[str] = Field(None, max_length=100, description="SUBSTITUTED: o'rniga tovar kodi (katalog).")
    note: Optional[str] = Field(None, max_length=300)


class ScanIn(BaseModel):
    barcode: str = Field(min_length=1, max_length=100)
    quantity: Decimal = Field(Decimal("1"), gt=0, description="Bir skanerda qo'shiladigan miqdor (vaznlida kasr).")


class NoteIn(BaseModel):
    note: Optional[str] = Field(None, max_length=500)


def _scope_q(user: User, tid: Optional[int]):
    q = select(CustomerOrder).where(CustomerOrder.tenant_id == tid)
    own = getattr(user, "branch_id", None)
    if own is not None:
        q = q.where((CustomerOrder.branch_id == own) | CustomerOrder.branch_id.is_(None))
    return q


async def _accounts(control: AsyncSession, orders) -> dict[int, CustomerAccount]:
    ids = {o.account_id for o in orders}
    if not ids:
        return {}
    return {a.id: a for a in (await control.execute(select(CustomerAccount).where(CustomerAccount.id.in_(ids)))).scalars().all()}


@router.get("/products/search")
async def search_substitutes(
    q: str = Query(..., min_length=2, description="Tovar nomi yoki shtrix-kod"),
    branch_id: Optional[int] = Query(None, description="Narx shu filial kaskadi bo'yicha (bo'sh — xodim filiali)"),
    limit: int = Query(20, ge=1, le=50),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_current_user_by_token),
):
    """O'rniga tovar tanlash uchun katalog qidiruvi (faqat narxi bor faol tovarlar)."""
    svc.require_picker(user)
    tid = tenancy.current_tenant_id()
    return {"products": await svc.search_products(session, tid, branch_id if branch_id else getattr(user, "branch_id", None), q, limit)}


@router.get("")
async def picking_queue(
    status: str = Query("ACTIVE", description="ACTIVE (yangi + mening yig'ayotganlarim) | NEW | PICKING | PICKED | ALL"),
    limit: int = 100,
    before_id: Optional[int] = Query(None, description="Sahifalash: oldingi javobdagi `last_id`"),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_current_user_by_token),
):
    """Yig'ish navbati — filial bo'yicha, eskisi birinchi (FIFO). `summary`: yangi, mening yig'ayotganlarim,
    bugun yig'ganlarim. Boshqa yig'uvchi olgan buyurtma ACTIVE da ko'rinmaydi (menejerga ko'rinadi)."""
    svc.require_picker(user)
    tid = tenancy.current_tenant_id()
    limit = page_limit(limit, 100, 500)
    st = (status or "ACTIVE").upper()
    manage = svc.role_of(user) in svc.MANAGE_ROLES
    q = _scope_q(user, tid)
    if st == "ACTIVE":
        cond = (CustomerOrder.status == "NEW") | ((CustomerOrder.status == "PICKING") & (CustomerOrder.picker_id == user.id))
        if manage:
            cond = CustomerOrder.status.in_(("NEW", "PICKING"))
        q = q.where(cond)
    elif st == "PICKING":
        q = q.where(CustomerOrder.status == "PICKING")
        if not manage:
            q = q.where(CustomerOrder.picker_id == user.id)
    elif st == "PICKED":
        q = q.where(CustomerOrder.status == "PICKED")
        if not manage:
            q = q.where(CustomerOrder.picker_id == user.id)
    elif st != "ALL":
        q = q.where(CustomerOrder.status == st)
    if before_id:
        q = q.where(CustomerOrder.id < before_id)
    order_by = CustomerOrder.id.asc() if st in ("ACTIVE", "NEW", "PICKING") else CustomerOrder.id.desc()
    orders, has_more = cut_page((await control.execute(q.order_by(order_by).limit(limit + 1))).scalars().all(), limit)
    ids = [o.id for o in orders]
    items_by: dict[int, list[CustomerOrderItem]] = {i: [] for i in ids}
    if ids:
        for it in (await control.execute(select(CustomerOrderItem).where(CustomerOrderItem.order_id.in_(ids)).order_by(CustomerOrderItem.id))).scalars().all():
            items_by[it.order_id].append(it)
    accounts = await _accounts(control, orders)
    base = _scope_q(user, tid)
    today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    summary = {
        "new": int((await control.execute(select(func.count()).select_from(base.where(CustomerOrder.status == "NEW").subquery()))).scalar() or 0),
        "picking_mine": int((await control.execute(select(func.count()).select_from(
            base.where(CustomerOrder.status == "PICKING", CustomerOrder.picker_id == user.id).subquery()))).scalar() or 0),
        "picked_today_mine": int((await control.execute(select(func.count()).select_from(
            base.where(CustomerOrder.picker_id == user.id, CustomerOrder.picked_at >= today, CustomerOrder.picked_at < today + timedelta(days=1)).subquery()))).scalar() or 0),
    }
    return {
        "has_more": has_more, "last_id": orders[-1].id if orders else None, "summary": summary,
        "orders": [svc.order_out(o, items_by[o.id], None, accounts.get(o.account_id)) for o in orders],
    }


@router.get("/{order_id}")
async def picking_detail(
    order_id: int,
    session: AsyncSession = Depends(get_async_session),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_current_user_by_token),
):
    """Buyurtma tafsiloti: qatorlar + tovar ma'lumoti (shtrix-kodlar, rasm, joriy narx), mijoz, yig'ish holati."""
    svc.require_picker(user)
    tid = tenancy.current_tenant_id()
    order = await svc.order_in_scope(control, order_id, tid, user)
    items = await svc.items_of(control, order.id)
    info = await svc.product_info(session, order.tenant_id, order.branch_id, items)
    account = await control.get(CustomerAccount, order.account_id)
    return svc.order_out(order, items, info, account)


@router.post("/{order_id}/claim")
async def claim_order(
    order_id: int,
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_current_user_by_token),
):
    """Buyurtmani olish: NEW → PICKING (atomar; boshqa yig'uvchi olgan bo'lsa 409). O'zi qayta chaqirsa — o'sha holat."""
    svc.require_picker(user)
    tid = tenancy.current_tenant_id()
    order = await svc.order_in_scope(control, order_id, tid, user)
    await svc.claim(control, order, user)
    await control.commit()
    await svc.notify(order.tenant_id, "picking", order)
    items = await svc.items_of(control, order.id)
    return svc.order_out(order, items, None, await control.get(CustomerAccount, order.account_id))


@router.post("/{order_id}/release")
async def release_order(
    order_id: int,
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_current_user_by_token),
):
    """Buyurtmani navbatga qaytarish: PICKING → NEW (qator belgilari tozalanadi). Boshqa yig'uvchiniki — faqat menejer."""
    svc.require_picker(user)
    tid = tenancy.current_tenant_id()
    order = await svc.order_in_scope(control, order_id, tid, user)
    await svc.release(control, order, user)
    await control.commit()
    await svc.notify(order.tenant_id, "released", order)
    return {"ok": True, "status": order.status}


@router.patch("/{order_id}/items/{item_id}")
async def set_item(
    order_id: int,
    item_id: int,
    data: PickItemIn,
    session: AsyncSession = Depends(get_async_session),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_current_user_by_token),
):
    """Qatorni qo'lda belgilash: FOUND / PARTIAL (miqdor) / MISSING / SUBSTITUTED (o'rniga tovar kodi, narx katalogdan) / PENDING."""
    svc.require_picker(user)
    tid = tenancy.current_tenant_id()
    order = await svc.order_in_scope(control, order_id, tid, user)
    item = await control.get(CustomerOrderItem, item_id)
    if item is None or item.order_id != order.id:
        raise HTTPException(status_code=404, detail="Qator topilmadi")
    await svc.set_item(control, session, order, item, user, status=data.status.upper(), picked_quantity=data.picked_quantity,
                       substitute_external_id=data.substitute_external_id, note=data.note)
    await control.commit()
    await svc.notify(order.tenant_id, "item", order, item_id=item.id)
    items = await svc.items_of(control, order.id)
    info = await svc.product_info(session, order.tenant_id, order.branch_id, items)
    return {"item": svc.item_out(item, info), "picked_total": float(order.picked_total or 0),
            "pending_count": sum(1 for it in items if (it.pick_status or "PENDING") == "PENDING")}


@router.post("/{order_id}/scan")
async def scan_barcode(
    order_id: int,
    data: ScanIn,
    session: AsyncSession = Depends(get_async_session),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_current_user_by_token),
):
    """Skaner: shtrix-kod → buyurtma qatori → yig'ilgan +quantity. Buyurtmada yo'q tovar — 404 `ITEM_NOT_IN_ORDER`
    (javobda tovar — o'rniga qo'shish uchun `PATCH …/items/{id}` SUBSTITUTED)."""
    svc.require_picker(user)
    tid = tenancy.current_tenant_id()
    order = await svc.order_in_scope(control, order_id, tid, user)
    res = await svc.scan(control, session, order, user, data.barcode, data.quantity)
    await control.commit()
    await svc.notify(order.tenant_id, "item", order, item_id=res["item"].id)
    items = await svc.items_of(control, order.id)
    info = await svc.product_info(session, order.tenant_id, order.branch_id, items)
    return {"item": svc.item_out(res["item"], info), "product": res["product"], "line_complete": res["complete"],
            "picked_total": float(order.picked_total or 0), "pending_count": sum(1 for it in items if (it.pick_status or "PENDING") == "PENDING")}


@router.post("/{order_id}/complete")
async def complete_order(
    order_id: int,
    data: Optional[NoteIn] = None,
    session: AsyncSession = Depends(get_async_session),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_current_user_by_token),
):
    """Yig'ish yakuni → PICKED. Hamma qator belgilangan bo'lsin (400 `ITEMS_PENDING` + qatorlar). Yig'ilgan jami
    buyurtma summasiga yoziladi; kassir keyin qabul qiladi (sotuv + qarz shu miqdor bilan)."""
    svc.require_picker(user)
    tid = tenancy.current_tenant_id()
    order = await svc.order_in_scope(control, order_id, tid, user)
    await svc.complete(control, order, user, data.note if data else None)
    await control.commit()
    await svc.notify(order.tenant_id, "picked", order)
    items = await svc.items_of(control, order.id)
    info = await svc.product_info(session, order.tenant_id, order.branch_id, items)
    return svc.order_out(order, items, info, await control.get(CustomerAccount, order.account_id))
