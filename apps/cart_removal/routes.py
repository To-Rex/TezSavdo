"""Savatdan o'chirilganlar: kassa dasturi savatdan sotilmasdan chiqib ketgan har tovarni yozadi va shu yerga
yuboradi (`POST /cart-removals/`); asosiy kassir va rahbarlar ko'radi (`GET /cart-removals/`) — chek bo'yicha,
kassir, sotuv nuqtasi, tovar, davr bo'yicha. Hech narsa o'chirilmaydi."""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from apps.base.scoping import scope_sales
from apps.cart_removal.models import CartRemoval
from apps.cart_removal.schemas import CartRemovalBatch, CartRemovalBatchResult, CartRemovalOut
from apps.sale.models import Sale
from apps.station.models import PosStation
from apps.user.di import get_current_user_by_token
from apps.user.models import User, UserType
from config.database import get_async_session
from config.limits import clamp_limit

router = APIRouter(prefix="/cart-removals", tags=["Cart removals"])

# Kassa dasturidan yozadiganlar (sotuv qila oladigan rollar)
_POS_ROLES = (UserType.SUPERADMIN, UserType.ADMIN, UserType.MANAGER, UserType.CASHIER, UserType.SALESMAN, UserType.CEO)
# Ko'radiganlar: rahbarlar — kompaniya bo'yicha; asosiy kassir — o'z filiali
_MANAGE = (UserType.SUPERADMIN, UserType.ADMIN, UserType.MANAGER, UserType.CEO)
READ_DENIED = "Savatdan o'chirilganlarni faqat asosiy kassir yoki rahbar ko'radi"


def _naive(value: Optional[datetime]) -> Optional[datetime]:
    """Zonali vaqt server vaqtiga o'tkazilib zonasiz qilinadi — kassa vaqti zonasiz saqlanadi."""
    if value is None or value.tzinfo is None:
        return value
    return value.astimezone().replace(tzinfo=None)


@router.post("/", response_model=CartRemovalBatchResult)
async def push_cart_removals(
    data: CartRemovalBatch,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Kassa yig'ib qo'ygan «savatdan o'chirilgan» yozuvlarni qabul qiladi. `external_id` bo'yicha idempotent:
    yangi — yoziladi; bor — faqat `sale_external_id` (savat sotilgach) va `undone` yangilanadi. Kassir —
    yozuvdagi foydalanuvchi (shu kompaniyada bo'lsa), aks holda so'rov egasi; filial — sotuv nuqtasiniki,
    bo'lmasa kassirniki."""
    if current_user.user_type not in _POS_ROLES:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    me_id, my_branch = current_user.id, current_user.branch_id
    # Bitta to'plamda bir raqam ikki marta kelsa — oxirgisi
    latest = {i.external_id: i for i in data.items}
    good = [i for i in latest.values() if i.kind_ok()]
    rejected = [i.external_id for i in latest.values() if not i.kind_ok()]
    if not good:
        return CartRemovalBatchResult(accepted=0, external_ids=[], rejected=rejected)

    station_ids = {i.station_id for i in good if i.station_id}
    branches = dict((await session.execute(
        select(PosStation.id, PosStation.branch_id).where(PosStation.id.in_(station_ids))
    )).all()) if station_ids else {}
    cashier_ids = {i.cashier_id for i in good if i.cashier_id}
    known = set((await session.execute(select(User.id).where(User.id.in_(cashier_ids)))).scalars().all()) if cashier_ids else set()

    async def apply() -> None:
        existing = {r.external_id: r for r in (await session.execute(
            select(CartRemoval).where(CartRemoval.external_id.in_([i.external_id for i in good]))
        )).scalars().all()}
        for i in good:
            row = existing.get(i.external_id)
            if row is not None:
                if i.sale_external_id:
                    row.sale_external_id = i.sale_external_id
                row.undone = i.undone
                continue
            cashier = i.cashier_id if i.cashier_id in known else me_id
            session.add(CartRemoval(
                external_id=i.external_id, kind=i.kind, product_id=i.product_id, product_name=i.product_name or "",
                barcode=i.barcode, quantity=i.quantity, price=i.price, amount=i.amount,
                cashier_id=cashier, cashier_name=i.cashier_name, station_id=i.station_id,
                branch_id=branches.get(i.station_id) or my_branch, device_uuid=data.device_uuid,
                cart_id=i.cart_id or "", sale_external_id=i.sale_external_id,
                happened_at=_naive(i.happened_at), undone=i.undone,
            ))
        await session.commit()

    try:
        await apply()
    except IntegrityError:
        # Shu raqamlarni parallel so'rov yozib ulgurdi — endi ular «bor», yangilash yo'li bilan
        await session.rollback()
        await apply()
    return CartRemovalBatchResult(accepted=len(good), external_ids=[i.external_id for i in good], rejected=rejected)


@router.get("/", response_model=list[CartRemovalOut])
async def list_cart_removals(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    sale_id: Optional[int] = Query(None, description="Shu chekning savatidan o'chirilganlar (TezSavdo id)."),
    sale_external_id: Optional[str] = Query(None, description="…yoki chekning POS raqami bo'yicha."),
    cashier_id: Optional[int] = None,
    station_id: Optional[int] = None,
    branch_id: Optional[int] = Query(None, description="Filial (rahbar uchun); asosiy kassirda doim o'z filiali."),
    product_id: Optional[int] = None,
    kind: Optional[str] = Query(None, description="REMOVE, DECREASE, CLEAR, TAB_CLOSE, RESET."),
    date_from: Optional[datetime] = Query(None, description="Davr boshi (kiradi), kassa vaqti."),
    date_to: Optional[datetime] = Query(None, description="Davr oxiri (kirmaydi), kassa vaqti."),
    q: Optional[str] = Query(None, description="Tovar nomi, shtrix-kodi yoki chek raqami bo'yicha qidiruv."),
    include_undone: bool = Query(False, description="Bekor qilingan o'chirishlar ham."),
    skip: int = 0,
    limit: int = 200,
):
    """Savatdan sotilmasdan chiqib ketgan tovarlar (yangi → eski): aynan qaysi tovar, qancha, qancha pulga,
    kim, qaysi sotuv nuqtasida, qachon va (savat sotilgan bo'lsa) qaysi chekdan. Rahbar — kompaniya bo'yicha
    (`branch_id` bilan filial); asosiy kassir — faqat o'z filiali; boshqalar — 403."""
    query = select(CartRemoval)
    if current_user.user_type in _MANAGE:
        if branch_id is not None:
            query = query.where(CartRemoval.branch_id == branch_id)
    else:
        from apps.sale.routes import is_main_cashier
        if not is_main_cashier(current_user) or current_user.branch_id is None:
            raise HTTPException(status_code=403, detail=READ_DENIED)
        query = query.where(CartRemoval.branch_id == current_user.branch_id)
    if sale_id is not None:
        ext = (await session.execute(scope_sales(select(Sale.external_id).where(Sale.id == sale_id), current_user))).scalar_one_or_none()
        if ext is None:
            return []
        query = query.where(CartRemoval.sale_external_id == ext)
    if sale_external_id:
        query = query.where(CartRemoval.sale_external_id == sale_external_id)
    if cashier_id is not None:
        query = query.where(CartRemoval.cashier_id == cashier_id)
    if station_id is not None:
        query = query.where(CartRemoval.station_id == station_id)
    if product_id is not None:
        query = query.where(CartRemoval.product_id == product_id)
    if kind:
        query = query.where(CartRemoval.kind == kind.upper())
    if date_from is not None:
        query = query.where(CartRemoval.happened_at >= _naive(date_from))
    if date_to is not None:
        query = query.where(CartRemoval.happened_at < _naive(date_to))
    if q and q.strip():
        like = f"%{q.strip()}%"
        query = query.where(or_(CartRemoval.product_name.ilike(like), CartRemoval.barcode.ilike(like), CartRemoval.sale_external_id.ilike(like)))
    if not include_undone:
        query = query.where(CartRemoval.undone.is_(False))
    rows = (await session.execute(
        query.order_by(CartRemoval.happened_at.desc(), CartRemoval.id.desc()).offset(max(skip, 0)).limit(clamp_limit(limit))
    )).scalars().all()
    return await describe(session, rows)


async def describe(session: AsyncSession, rows) -> list[CartRemovalOut]:
    """Yozuvlarga sotuv nuqtasi nomi, chekning TezSavdo id si va kassirning hozirgi ismi qo'shiladi."""
    station_ids = {r.station_id for r in rows if r.station_id}
    stations = dict((await session.execute(
        select(PosStation.id, PosStation.name).where(PosStation.id.in_(station_ids))
    )).all()) if station_ids else {}
    exts = {r.sale_external_id for r in rows if r.sale_external_id}
    sales = dict((await session.execute(
        select(Sale.external_id, Sale.id).where(Sale.external_id.in_(exts))
    )).all()) if exts else {}
    user_ids = {r.cashier_id for r in rows if r.cashier_id}
    users = {u.id: u for u in (await session.execute(select(User).where(User.id.in_(user_ids)))).scalars().all()} if user_ids else {}
    out = []
    for r in rows:
        item = CartRemovalOut.model_validate(r)
        item.station_name = stations.get(r.station_id)
        item.sale_id = sales.get(r.sale_external_id)
        item.cashier_name = cashier_name(users.get(r.cashier_id), r.cashier_name, r.cashier_id)
        out.append(item)
    return out


def cashier_name(user: Optional[User], stored: Optional[str], cashier_id: Optional[int]) -> str:
    if user is not None:
        full = " ".join(p for p in ((user.first_name or "").strip(), (user.last_name or "").strip()) if p)
        return full or user.username
    return stored or (f"#{cashier_id}" if cashier_id else "—")
