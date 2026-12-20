"""«Tugayotgan» tovarlar: ro'yxat, Excel, umumiy chegaralar va tovar chegarasi — MXManager «Tugayotganlar»
sahifasi va xabarlari shu API'dan. Qoldiq chegaraga teng yoki kam bo'lsa tovar «kam qoldi», 0 va undan kam —
«tugagan». Chegara: tovarning o'z minimal qoldig'i (`products.min_stock`), bo'lmasa filialning umumiy chegarasi
(`low_stock` filial sozlamasi: dona / kg). Hech narsa o'chirilmaydi: chegaralar versiyalanadi.
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from apps.base.scoping import is_superadmin
from apps.branch.models import Branch
from apps.company.models import Company
from apps.low_stock import service
from apps.low_stock.export import XLSX_MEDIA_TYPE, build_workbook, export_filename
from apps.low_stock.schemas import (LowStockOut, LowStockThresholdsIn, LowStockThresholdsOut, MinStockIn,
                                    MinStockOut)
from apps.product.models import Product
from apps.realtime.bus import publish
from apps.receipt_template.routes import _resolve_branch
from apps.user.di import get_current_user_by_token
from apps.user.models import User, UserType
from config import tenancy
from config.database import get_async_session

router = APIRouter(prefix="/low-stock", tags=["Low stock"])

# Ko'radiganlar — do'kon xodimlari; chegarani o'zgartiradiganlar — rahbarlar, omborchi (MXManager hisobi),
# supervayzer, merchandayzer va asosiy kassir.
READ_TYPES = (UserType.SUPERADMIN, UserType.ADMIN, UserType.MANAGER, UserType.CEO, UserType.SUPERVISOR,
              UserType.WAREHOUSE, UserType.MERCHANDISER, UserType.FINANCIST, UserType.CASHIER, UserType.SALESMAN)
WRITE_TYPES = (UserType.SUPERADMIN, UserType.ADMIN, UserType.MANAGER, UserType.CEO, UserType.SUPERVISOR,
               UserType.WAREHOUSE, UserType.MERCHANDISER)
READ_DENIED = "Tugayotgan tovarlarni ko'rish huquqi yo'q"
WRITE_DENIED = "Chegarani faqat rahbar, omborchi, supervayzer yoki asosiy kassir o'zgartiradi"


def _can_read(user: User) -> bool:
    return user.user_type in READ_TYPES


def _can_write(user: User) -> bool:
    return user.user_type in WRITE_TYPES or bool(getattr(user, "is_main_cashier", False))


async def _branch(session: AsyncSession, user: User, branch_id: Optional[int], *, for_write: bool) -> Branch:
    bid = await _resolve_branch(session, user, branch_id, for_write=for_write)
    branch = await session.get(Branch, bid)
    if branch is None or branch.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Filial topilmadi")
    return branch


def _thresholds_out(branch_id: int, th: service.Thresholds) -> LowStockThresholdsOut:
    return LowStockThresholdsOut(branch_id=branch_id, piece=th.piece, weight=th.weight, version=th.version,
                                 updated_by=th.updated_by, updated_at=th.updated_at)


async def _compute(session, user, branch_id, warehouse_id, scope, only_selling, days, q):
    if not _can_read(user):
        raise HTTPException(status_code=403, detail=READ_DENIED)
    branch = await _branch(session, user, branch_id, for_write=False)
    if scope not in service.SCOPES:
        raise HTTPException(status_code=400, detail=f"scope: {', '.join(service.SCOPES)}")
    res = await service.compute(session, branch, warehouse_id=warehouse_id, scope=scope, only_selling=only_selling,
                                days=days, q=q or "")
    if warehouse_id is not None and not res.warehouse_ids:
        raise HTTPException(status_code=404, detail="Ombor bu filialniki emas")
    return branch, res


_PARAMS = dict(
    branch_id=Query(None, description="Filial; berilmasa — hisobning filiali (biriktirilmagan rahbar uchun shart)."),
    warehouse_id=Query(None, description="Ombor; berilmasa — filialning asosiy ombori, u ham bo'lmasa hamma ombori."),
    scope=Query("low", description="low — kam qolganlar (tugaganlar bilan), out — faqat tugaganlar, all — hamma tovarlar."),
    only_selling=Query(False, description="Faqat so'nggi `days` kunda sotilganlar."),
    days=Query(30, ge=1, le=365, description="Sotuv davri (kunlik o'rtacha va «necha kunga yetadi» uchun)."),
    q=Query(None, description="Qidiruv: nom, 1C kodi yoki shtrix-kod."),
)


@router.get("/", response_model=LowStockOut)
@router.get("", response_model=LowStockOut, include_in_schema=False)
async def list_low_stock(
    branch_id: Optional[int] = _PARAMS["branch_id"],
    warehouse_id: Optional[int] = _PARAMS["warehouse_id"],
    scope: str = _PARAMS["scope"],
    only_selling: bool = _PARAMS["only_selling"],
    days: int = _PARAMS["days"],
    q: Optional[str] = _PARAMS["q"],
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Tugayotgan tovarlar: qoldig'i chegaraga teng yoki kam (va tugagan) tovarlar — tugaganlar birinchi, keyin
    chegaraga nisbatan eng kam qolganlar. Har tovarda qoldiq, chegara (o'zi yoki umumiy), davrdagi sotuv, kunlik
    o'rtacha, necha kunga yetadi, narx. Faqat faol va shu omborlarda yuradigan tovarlar."""
    _branch_obj, res = await _compute(session, current_user, branch_id, warehouse_id, scope, only_selling, days, q)
    return LowStockOut(
        branch_id=res.branch_id, branch_name=res.branch_name, warehouses=res.warehouses, warehouse_ids=res.warehouse_ids,
        thresholds=_thresholds_out(res.branch_id, res.thresholds), days=res.days, scope=res.scope,
        only_selling=res.only_selling, counts=res.counts, generated_at=res.generated_at, items=res.items,
    )


@router.get("/export.xlsx")
async def export_low_stock(
    branch_id: Optional[int] = _PARAMS["branch_id"],
    warehouse_id: Optional[int] = _PARAMS["warehouse_id"],
    scope: str = _PARAMS["scope"],
    only_selling: bool = _PARAMS["only_selling"],
    days: int = _PARAMS["days"],
    q: Optional[str] = _PARAMS["q"],
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Ro'yxatning o'zi Excel'da (xlsx): «Tugayotganlar» va «Ma'lumot» varaqlari; filtrlar ro'yxat bilan bir xil."""
    branch, res = await _compute(session, current_user, branch_id, warehouse_id, scope, only_selling, days, q)
    company = ""
    if branch.company_id is not None:
        c = await session.get(Company, branch.company_id)
        company = c.name if c else ""
    data = await run_in_threadpool(build_workbook, res, company)
    return Response(content=data, media_type=XLSX_MEDIA_TYPE,
                    headers={"Content-Disposition": f'attachment; filename="{export_filename()}"'})


@router.get("/thresholds", response_model=LowStockThresholdsOut)
async def get_thresholds(
    branch_id: Optional[int] = Query(None),
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Filialning umumiy chegaralari (dona / kg); hali o'rnatilmagan bo'lsa sukut (5 va 2), `version: 0`."""
    if not _can_read(current_user):
        raise HTTPException(status_code=403, detail=READ_DENIED)
    branch = await _branch(session, current_user, branch_id, for_write=False)
    return _thresholds_out(branch.id, await service.load_thresholds(session, branch.id))


@router.put("/thresholds", response_model=LowStockThresholdsOut)
async def put_thresholds(
    payload: LowStockThresholdsIn,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Umumiy chegaralarni o'zgartirish: yangi versiya (eskilari qoladi), jonli kanalga `branch_setting` hodisasi —
    filialdagi MXManager'lar ro'yxatni darhol qayta tekshiradi."""
    if not _can_write(current_user):
        raise HTTPException(status_code=403, detail=WRITE_DENIED)
    branch = await _branch(session, current_user, payload.branch_id, for_write=True)
    row = await service.save_thresholds(session, branch.id, {"piece": payload.piece, "weight": payload.weight},
                                        current_user, payload.note)
    await session.commit()
    try:
        await publish(tenancy.effective_tenant_id(),
                      {"type": "branch_setting", "key": service.SETTING_KEY, "branch_id": branch.id, "version": row.version})
    except Exception:  # jonli kanal yo'q bo'lsa ham saqlangan
        pass
    return _thresholds_out(branch.id, await service.load_thresholds(session, branch.id))


@router.put("/min-stock", response_model=MinStockOut)
async def put_min_stock(
    payload: MinStockIn,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Tovarning o'z chegarasi (minimal qoldig'i): `min_stock` son — shu tovar uchun, null — umumiy chegaraga
    qaytadi. Tovar `product_id` yoki 1C kodi (`external_id`) bilan. Tovar kompaniya bo'yicha bitta, chegara ham
    hamma filialda amal qiladi. O'zgarish jonli kanalga ketadi (MXManager qayta tekshiradi)."""
    if not _can_write(current_user):
        raise HTTPException(status_code=403, detail=WRITE_DENIED)
    from apps.sync.services import _norm_code
    cid = None if is_superadmin(current_user) else current_user.company_id
    ids = [i.product_id for i in payload.items if i.product_id is not None]
    exts = [_norm_code(i.external_id) for i in payload.items if i.product_id is None and i.external_id]
    q = select(Product).where(Product.deleted_at.is_(None), or_(Product.id.in_(ids or [0]), Product.external_id.in_(exts or [""])))
    if cid is not None:
        q = q.where(or_(Product.company_id == cid, Product.company_id.is_(None)))
    found = (await session.execute(q)).scalars().all()
    by_id = {p.id: p for p in found}
    by_ext = {p.external_id: p for p in found if p.external_id}
    updated, missing = 0, []
    for it in payload.items:
        p = by_id.get(it.product_id) if it.product_id is not None else by_ext.get(_norm_code(it.external_id or ""))
        if p is None:
            missing.append(str(it.product_id if it.product_id is not None else it.external_id))
            continue
        if p.min_stock != it.min_stock:
            p.min_stock = it.min_stock
            updated += 1
    await session.commit()
    return MinStockOut(updated=updated, not_found=missing)
