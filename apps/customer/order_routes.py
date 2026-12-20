"""Xodimlar uchun buyurtma boshqaruvi: qabul qilish (sotuv + DEBT), rad etish,
kompaniya kesimidagi ro'yxat. Buyurtmalar global bazada, lekin sotuv xodim
kompaniyasining bazasiga yoziladi.

Kassa «Buyurtmalar» sahifasi (2026-10-31): `GET /orders/desk` (guruhlab, filial bo'yicha, hisoblagichlar bilan),
`GET /orders/desk/{id}` (tafsilot), `POST /orders/{id}/status` (READY — «Tayyor», DELIVERED — «Mijoz olib ketdi»).

Yetkazish fotohisoboti (2026-11-06, `apps/telegram_courier/photos.py`): desk javoblarida `delivery_report`;
`GET /orders/delivery-reports` (ro'yxat — omborchi, supervisor, menejer va boshqa rahbar rollar; o'z kompaniyasi va
filiali), `GET /orders/delivery-photos/{id}` (rasm, token bilan)."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.customer import picking_service as svc
from apps.customer.control_models import CustomerAccount, CustomerOrder, CustomerOrderItem
from apps.customer.order_service import accept_order
from apps.customer.paging import cut_page, page_limit
from apps.telegram_courier import photos as delivery_photos
from apps.user.di import get_current_user_by_token
from apps.user.models import User
from config import tenancy
from config.database import get_async_session
from config.database import get_control_session

router = APIRouter(prefix="/orders", tags=["Customer Orders"])

_WRITE_ROLES = {"SUPERADMIN", "ADMIN", "MANAGER", "CASHIER", "SALESMAN"}


def _require_staff(user: User):
    if getattr(user.user_type, "value", None) not in _WRITE_ROLES:
        raise HTTPException(status_code=403, detail="Not enough permissions")


async def _order_for_tenant(
    control: AsyncSession, order_id: int, tenant_id: Optional[int]
) -> CustomerOrder:
    order = await control.get(CustomerOrder, order_id)
    if order is None or (tenant_id is not None and order.tenant_id != tenant_id):
        raise HTTPException(status_code=404, detail="Buyurtma topilmadi")
    return order


@router.get("/")
async def list_tenant_orders(
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_current_user_by_token),
):
    _require_staff(user)
    tid = tenancy.current_tenant_id()
    orders = (await control.execute(
        select(CustomerOrder)
        .where(CustomerOrder.tenant_id == tid)
        .order_by(CustomerOrder.id.desc())
        .limit(200)
    )).scalars().all()
    return {
        "orders": [
            {
                "id": order.id,
                "status": order.status,
                "branch_id": order.branch_id,
                "total_amount": float(order.total_amount),
                "picked_total": float(order.picked_total) if order.picked_total is not None else None,
                "picker_id": order.picker_id,
                "picker_name": order.picker_name,
                "picked_at": order.picked_at.isoformat() if order.picked_at else None,
                "note": order.note,
                "address": order.address,
                "sale_external_id": order.sale_external_id,
                "created_at": order.created_at.isoformat() if order.created_at else None,
            }
            for order in orders
        ]
    }


@router.post("/{order_id}/accept")
async def accept_order_endpoint(
    order_id: int,
    session: AsyncSession = Depends(get_async_session),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_current_user_by_token),
):
    """Buyurtmani qabul qilish: kompaniya bazasida sotuv yoziladi, to'lov —
    DEBT (mijoz qarzi). Idempotent: MO-{order_id} external_id bilan."""
    _require_staff(user)
    from apps.sale.routes import ensure_can_sell
    ensure_can_sell(user)                  # qabul — sotuv (DEBT); sotish huquqi o'chirilgan kassir qabul qilmaydi
    tid = tenancy.current_tenant_id()
    result = await accept_order(
        control, session, order_id, tid,
        cashier_id=user.id, company_id=user.company_id, cashier_branch_id=user.branch_id,
    )
    order, sale = result["order"], result["sale"]
    return {
        "ok": True,
        "order_id": order.id,
        "sale_id": sale.id,
        "sale_external_id": sale.external_id,
        "status": order.status,
    }


@router.post("/{order_id}/reject")
async def reject_order(
    order_id: int,
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_current_user_by_token),
):
    _require_staff(user)
    tid = tenancy.current_tenant_id()
    order = await _order_for_tenant(control, order_id, tid)
    if order.status not in ("NEW", "PICKING", "PICKED"):
        raise HTTPException(status_code=400, detail="Buyurtmani endi bekor qilib bo'lmaydi")
    order.status = "CANCELLED"
    await control.commit()
    from apps.customer.picking_service import notify
    await notify(order.tenant_id, "cancelled", order)
    return {"ok": True, "status": order.status}


# ---------- kassa «Buyurtmalar» sahifasi ----------
DESK_GROUPS = {
    "NEW": ("NEW", "PICKING", "PICKED"),       # qabul kutilmoqda (yig'ilayotgani ham shu yerda)
    "ACCEPTED": ("ACCEPTED",),                 # qabul qilingan — tayyorlanmoqda
    "READY": ("READY", "COURIER"),             # tayyor — mijoz olib ketadi yoki kuryerda
    "DONE": ("DELIVERED", "CANCELLED"),        # yakunlangan
}
FIFO_GROUPS = ("NEW", "ACCEPTED", "READY")      # ish navbati — eskisi birinchi; DONE/ALL — yangisi birinchi, sahifalab


class DeskStatusIn(BaseModel):
    status: str = Field(description="READY — «Tayyor» (ACCEPTED dan; Telegram kuryerlariga taklif ketadi) | "
                                    "DELIVERED — «Mijoz olib ketdi» (READY dan)", examples=["READY"])


def _desk_scope(user: User, tid: Optional[int]):
    """Kassir filiali buyurtmalari (filialsiz buyurtmalar ham); filialsiz xodim — kompaniyadagi hammasi."""
    q = select(CustomerOrder).where(CustomerOrder.tenant_id == tid)
    own = getattr(user, "branch_id", None)
    if own is not None:
        q = q.where((CustomerOrder.branch_id == own) | CustomerOrder.branch_id.is_(None))
    return q


def _desk_out(order: CustomerOrder, items: list[CustomerOrderItem], account: Optional[CustomerAccount],
              info: Optional[dict] = None, *, with_items: bool = True) -> dict:
    out = svc.order_out(order, items, info, account, with_items=with_items)
    out.update({
        "sale_external_id": order.sale_external_id, "courier_name": order.courier_name,
        "delivered_at": order.delivered_at.isoformat() if order.delivered_at else None,
        "customer_confirmed_at": order.customer_confirmed_at.isoformat() if order.customer_confirmed_at else None,
        "updated_at": order.updated_at.isoformat() if order.updated_at else None,
        "lat": float(order.lat) if order.lat is not None else None,
        "lng": float(order.lng) if order.lng is not None else None,
        # Yetkazish fotohisoboti: holat va rasm soni (rasmlar ro'yxati — tafsilotda)
        "delivery_report": delivery_photos.report_out(order),
    })
    return out


async def _desk_summary(control: AsyncSession, user: User, tid: Optional[int]) -> dict:
    base = _desk_scope(user, tid).subquery()
    counts = dict((await control.execute(select(base.c.status, func.count()).group_by(base.c.status)
                                         .where(base.c.status.in_(("NEW", "PICKING", "PICKED", "ACCEPTED", "READY", "COURIER"))))).all())
    today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    done_today = (await control.execute(select(func.count()).select_from(base).where(or_(
        (base.c.status == "DELIVERED") & (base.c.delivered_at >= today),
        (base.c.status == "CANCELLED") & (func.coalesce(base.c.updated_at, base.c.created_at) >= today),
    )))).scalar() or 0
    c = {k: int(counts.get(k, 0)) for k in ("NEW", "PICKING", "PICKED", "ACCEPTED", "READY", "COURIER")}
    return {
        "waiting": c["NEW"] + c["PICKED"], "new": c["NEW"], "picking": c["PICKING"], "picked": c["PICKED"],
        "accepted": c["ACCEPTED"], "ready": c["READY"], "courier": c["COURIER"], "done_today": int(done_today),
        "groups": {"NEW": c["NEW"] + c["PICKING"] + c["PICKED"], "ACCEPTED": c["ACCEPTED"], "READY": c["READY"] + c["COURIER"],
                   "DONE": int(done_today)},
    }


@router.get("/desk")
async def desk_orders(
    group: Annotated[str, Query(description="NEW (yangi + yig'ilmoqda + yig'ildi) | ACCEPTED | READY (tayyor + kuryerda) | DONE (yetkazildi + bekor) | ALL")] = "NEW",
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    before_id: Annotated[Optional[int], Query(description="DONE/ALL sahifalash: oldingi javobdagi `last_id`")] = None,
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_current_user_by_token),
):
    """Kassa «Buyurtmalar» sahifasi: mijoz ilovasidan kelgan buyurtmalar — kassir filiali bo'yicha, guruhlab.
    Ish guruhlari (NEW/ACCEPTED/READY) eskisi birinchi; DONE/ALL yangisi birinchi (`before_id` bilan). `summary`:
    `waiting` (qabul kutayotgan: yangi + yig'ilgan — nishon), har holat soni, `groups` (tab hisoblagichlari)."""
    _require_staff(user)
    tid = tenancy.current_tenant_id()
    g = (group or "NEW").upper()
    if g != "ALL" and g not in DESK_GROUPS:
        raise HTTPException(status_code=400, detail="group: NEW | ACCEPTED | READY | DONE | ALL")
    limit = page_limit(limit, 100, 200)
    q = _desk_scope(user, tid)
    if g != "ALL":
        q = q.where(CustomerOrder.status.in_(DESK_GROUPS[g]))
    fifo = g in FIFO_GROUPS
    if before_id and not fifo:
        q = q.where(CustomerOrder.id < before_id)
    q = q.order_by(CustomerOrder.id.asc() if fifo else CustomerOrder.id.desc()).limit(limit + 1)
    orders, has_more = cut_page((await control.execute(q)).scalars().all(), limit)
    ids = [o.id for o in orders]
    items_by: dict[int, list[CustomerOrderItem]] = {i: [] for i in ids}
    if ids:
        for it in (await control.execute(select(CustomerOrderItem).where(CustomerOrderItem.order_id.in_(ids)).order_by(CustomerOrderItem.id))).scalars().all():
            items_by[it.order_id].append(it)
    accs = {o.account_id for o in orders}
    accounts = {a.id: a for a in (await control.execute(select(CustomerAccount).where(CustomerAccount.id.in_(accs)))).scalars().all()} if accs else {}
    return {
        "orders": [_desk_out(o, items_by[o.id], accounts.get(o.account_id), with_items=False) for o in orders],
        "summary": await _desk_summary(control, user, tid),
        "has_more": has_more,
        "last_id": orders[-1].id if orders else None,
    }


@router.get("/desk/{order_id}")
async def desk_order_detail(
    order_id: int,
    session: AsyncSession = Depends(get_async_session),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_current_user_by_token),
):
    """Tafsilot: qatorlar (yig'ish natijasi, tovar rasmi), mijoz, manzil, kuryer, vaqtlar. Boshqa filial — 404."""
    _require_staff(user)
    tid = tenancy.current_tenant_id()
    order = await svc.order_in_scope(control, order_id, tid, user)
    items = await svc.items_of(control, order.id)
    info = await svc.product_info(session, order.tenant_id, order.branch_id, items)
    out = _desk_out(order, items, await control.get(CustomerAccount, order.account_id), info)
    shots = (await delivery_photos.photos_of(control, [order.id]))[order.id]
    out["delivery_report"] = delivery_photos.report_out(order, shots, delivery_photos.api_url)
    return out


# ---------- yetkazish fotohisobotlari ----------
def _require_report_viewer(user: User):
    if not delivery_photos.can_view(user):
        raise HTTPException(status_code=403, detail="Not enough permissions")


def _day(value: Optional[str], name: str) -> Optional[datetime]:
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        raise HTTPException(status_code=400, detail=f"{name}: YYYY-MM-DD")


@router.get("/delivery-reports")
async def delivery_reports(
    status: Annotated[str, Query(description="ALL | DONE (fotohisobot bor) | PENDING (kutilmoqda) | NONE (so'ralmagan)")] = "ALL",
    date_from: Annotated[Optional[str], Query(description="Yetkazilgan sana (shu kundan), YYYY-MM-DD")] = None,
    date_to: Annotated[Optional[str], Query(description="Yetkazilgan sana (shu kungacha, kiradi), YYYY-MM-DD")] = None,
    branch_id: Annotated[Optional[int], Query(description="Filial (filialli xodim baribir faqat o'z filialini ko'radi)")] = None,
    courier_user_id: Annotated[Optional[int], Query(description="Kuryer (xodim id)")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    before_id: Annotated[Optional[int], Query(description="Sahifalash: oldingi javobdagi `last_id`")] = None,
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_current_user_by_token),
):
    """Kuryer (Telegram bot) yetkazgan buyurtmalar va ularning fotohisobotlari — yangisi birinchi.

    Ko'radi: ADMIN, MANAGER, CEO, SUPERVISOR, WAREHOUSE (omborchi), FINANCIST, CASHIER, SALESMAN, SUPERADMIN. Doira:
    o'z kompaniyasi; filialga biriktirilgan xodim — o'z filiali (va filialsiz) buyurtmalari. Har buyurtmada
    `delivery_report`: `status`, `count`, `reported_at`, `photos[]` (`url`, `thumb_url` — shu token bilan olinadi).
    `summary` — joriy filtr bo'yicha: yetkazilgan, fotohisobotli, kutilayotgan, rasmlar soni."""
    _require_report_viewer(user)
    tid = tenancy.current_tenant_id()
    st = (status or "ALL").upper()
    if st not in ("ALL", "DONE", "PENDING", "NONE"):
        raise HTTPException(status_code=400, detail="status: ALL | DONE | PENDING | NONE")
    limit = page_limit(limit, 30, 100)
    q = delivery_photos.scope_orders(select(CustomerOrder), user, tid).where(
        CustomerOrder.status == "DELIVERED", CustomerOrder.courier_user_id.is_not(None))
    start, end = _day(date_from, "date_from"), _day(date_to, "date_to")
    if start is not None:
        q = q.where(CustomerOrder.delivered_at >= start)
    if end is not None:
        q = q.where(CustomerOrder.delivered_at < end.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1))
    if branch_id is not None:
        q = q.where(CustomerOrder.branch_id == branch_id)
    if courier_user_id is not None:
        q = q.where(CustomerOrder.courier_user_id == courier_user_id)
    base = q.subquery()
    row = (await control.execute(select(
        func.count(), func.count().filter(base.c.photo_report == "DONE"), func.count().filter(base.c.photo_report == "PENDING"),
        func.coalesce(func.sum(base.c.photo_count), 0)).select_from(base))).one()
    if st == "NONE":
        q = q.where(CustomerOrder.photo_report.is_(None))
    elif st != "ALL":
        q = q.where(CustomerOrder.photo_report == st)
    if before_id:
        q = q.where(CustomerOrder.id < before_id)
    orders, has_more = cut_page((await control.execute(q.order_by(CustomerOrder.id.desc()).limit(limit + 1))).scalars().all(), limit)
    shots = await delivery_photos.photos_of(control, [o.id for o in orders])
    accs = {o.account_id for o in orders}
    accounts = {a.id: a for a in (await control.execute(select(CustomerAccount).where(CustomerAccount.id.in_(accs)))).scalars().all()} if accs else {}

    def out(o: CustomerOrder) -> dict:
        a = accounts.get(o.account_id)
        return {
            "id": o.id, "status": o.status, "branch_id": o.branch_id, "total_amount": float(o.total_amount or 0),
            "address": o.address, "lat": float(o.lat) if o.lat is not None else None, "lng": float(o.lng) if o.lng is not None else None,
            "courier_user_id": o.courier_user_id, "courier_name": o.courier_name,
            "delivered_at": o.delivered_at.isoformat() if o.delivered_at else None,
            "customer_confirmed_at": o.customer_confirmed_at.isoformat() if o.customer_confirmed_at else None,
            "customer": {"name": a.name if a else None, "phone": a.phone if a else None},
            "delivery_report": delivery_photos.report_out(o, shots.get(o.id, []), delivery_photos.api_url),
        }

    return {
        "orders": [out(o) for o in orders],
        "summary": {"delivered": int(row[0] or 0), "with_report": int(row[1] or 0), "pending": int(row[2] or 0), "photos": int(row[3] or 0)},
        "has_more": has_more, "last_id": orders[-1].id if orders else None,
    }


@router.get("/delivery-photos/{photo_id}", response_class=Response,
            responses={200: {"content": {"image/webp": {}}, "description": "Rasm (WEBP)"}})
async def delivery_photo(
    photo_id: int,
    size: Annotated[str, Query(description="large (≤1600 px) | thumb (≤480 px)")] = "large",
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_current_user_by_token),
):
    """Fotohisobot rasmi (WEBP). Token shart; boshqa kompaniya yoki boshqa filial rasmi — 404."""
    if not (delivery_photos.can_view(user) or getattr(user.user_type, "value", None) in _WRITE_ROLES):
        raise HTTPException(status_code=403, detail="Not enough permissions")
    photo = await delivery_photos.photo_in_scope(control, photo_id, user, tenancy.current_tenant_id())
    data = await delivery_photos.photo_bytes(control, photo, size)
    if not data:
        raise HTTPException(status_code=404, detail="Rasm hozircha mavjud emas")
    return Response(content=data, media_type="image/webp", headers={"Cache-Control": "private, max-age=86400"})


@router.post("/{order_id}/status")
async def desk_order_status(
    order_id: int,
    body: DeskStatusIn,
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_current_user_by_token),
):
    """Kassadan holat: `READY` — «Tayyor» (faqat ACCEPTED dan; Telegram bot yoqilgan bo'lsa filial kuryerlariga taklif
    ketadi), `DELIVERED` — «Mijoz olib ketdi» (faqat READY dan; kuryerdagi buyurtmani kuryer yakunlaydi). Takror
    chaqirish — o'sha holat. Javob — buyurtma (ro'yxatdagi ko'rinishda)."""
    _require_staff(user)
    tid = tenancy.current_tenant_id()
    order = await svc.order_in_scope(control, order_id, tid, user)
    target = (body.status or "").upper()
    if target not in ("READY", "DELIVERED"):
        raise HTTPException(status_code=400, detail="status: READY yoki DELIVERED")
    if order.status != target:
        if target == "READY" and order.status != "ACCEPTED":
            raise HTTPException(status_code=400, detail="Avval buyurtmani qabul qiling" if order.status in ("NEW", "PICKING", "PICKED")
                                else "«Tayyor» faqat qabul qilingan buyurtmaga qo'yiladi")
        if target == "DELIVERED" and order.status != "READY":
            raise HTTPException(status_code=400, detail="Buyurtma kuryerda — uni kuryer yakunlaydi" if order.status == "COURIER"
                                else "«Mijoz olib ketdi» faqat tayyor buyurtmaga qo'yiladi")
        order.status = target
        if target == "DELIVERED" and order.delivered_at is None:
            order.delivered_at = datetime.now()
        await control.commit()
        await svc.notify(order.tenant_id, "ready" if target == "READY" else "delivered", order)
        if target == "READY":
            from apps.telegram_courier.service import offer_order_safe
            await offer_order_safe(order.id)
    items = await svc.items_of(control, order.id)
    return _desk_out(order, items, await control.get(CustomerAccount, order.account_id), with_items=False)
