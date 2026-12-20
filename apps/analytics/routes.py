"""Manager analytics API — menejer (va admin/CEO) uchun hisobotlar: umumiy ko'rsatkichlar, eng ko'p /
eng kam sotilganlar, mavsumiylik (oy / hafta kuni / soat / kun / yil), qoldiq holati va olib kelish tavsiyalari.
Faqat o'qiydi; kompaniya bazasi + ixtiyoriy filial kesimi. Omborchi (WAREHOUSE — MXManager'ning filial
hisobi) ham so'ray oladi, faqat o'z filiali bo'yicha: `branch_id` e'tiborga olinmaydi."""
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from apps.analytics import service
from apps.analytics.schemas import (OverviewResponse, ProductsResponse, RecommendationsResponse,
                                    SeasonalityResponse, StockResponse, TopProductsResponse)
from apps.user.di import get_current_user_by_token
from apps.user.models import User, UserType
from config.database import get_async_session

router = APIRouter(prefix="/analytics", tags=["Manager Analytics"])

_ROLES = (UserType.SUPERADMIN, UserType.ADMIN, UserType.MANAGER, UserType.CEO, UserType.WAREHOUSE)
# the branch account cannot look across the company: its own branch, whatever `branch_id` says
_OWN_BRANCH_ONLY = (UserType.WAREHOUSE,)


def _require(current_user: User) -> None:
    if current_user.user_type not in _ROLES:
        raise HTTPException(status_code=403, detail="Not enough permissions")


def _scope(current_user: User, branch_id: Optional[int]) -> Optional[int]:
    """Branch filter: explicit `branch_id` (0 = whole company), else the account's own branch.
    A branch account (storekeeper) always gets its own branch."""
    if current_user.user_type in _OWN_BRANCH_ONLY:
        return current_user.branch_id or None
    if branch_id is None:
        return current_user.branch_id or None
    return branch_id or None


def _period(from_: Optional[datetime], to: Optional[datetime], default_days: int = 30) -> tuple[datetime, datetime]:
    to = to or datetime.now()
    from_ = from_ or (to - timedelta(days=default_days))
    if from_ >= to:
        raise HTTPException(status_code=400, detail="'from' must be before 'to'")
    if (to - from_).days > 800:
        raise HTTPException(status_code=400, detail="period too long (max 800 days)")
    return from_, to


def _period_dict(from_: datetime, to: datetime) -> dict:
    return {"from": from_, "to": to, "days": max(1, -(-int((to - from_).total_seconds()) // 86400))}


@router.get("/overview", response_model=OverviewResponse, response_model_by_alias=True)
async def analytics_overview(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    from_: Optional[datetime] = Query(None, alias="from", description="Davr boshi (default: 30 kun oldin)."),
    to: Optional[datetime] = Query(None, description="Davr oxiri (default: hozir)."),
    branch_id: Optional[int] = Query(None, description="Filial; berilmasa hisob filiali; 0 — butun kompaniya."),
):
    """Umumiy ko'rsatkichlar: tushum, cheklar, birliklar, o'rtacha chek, oldingi davr bilan solishtirish, top-5,
    kam qolgan / tugagan tovarlar soni, tavsiyalar soni."""
    _require(current_user)
    f, t = _period(from_, to)
    return await service.overview(session, _scope(current_user, branch_id), f, t)


_QUICK_PICK_ROLES = _ROLES + (UserType.CASHIER, UserType.SALESMAN)


@router.get("/top-products", response_model=TopProductsResponse, response_model_by_alias=True)
async def analytics_top_products(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    days: int = Query(30, ge=1, le=365, description="Oxirgi necha kun."),
    limit: int = Query(10, ge=1, le=50, description="Nechta tovar."),
    branch_id: Optional[int] = Query(None, description="Filial (0 — butun kompaniya). Kassir/sotuvchi uchun e'tiborga olinmaydi — faqat o'z filiali."),
):
    """Kassa tez tanlovi: davrda eng ko'p chekda uchragan tovarlar (keyin miqdor bo'yicha).
    Kassir va sotuvchi ham so'ray oladi — faqat o'z filiali va pulsiz (tushum, ulush yo'q)."""
    if current_user.user_type not in _QUICK_PICK_ROLES:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    if current_user.user_type in (UserType.CASHIER, UserType.SALESMAN):
        scope = current_user.branch_id or None
    else:
        scope = _scope(current_user, branch_id)
    # The till stamps sold_at in its own local time while this server may
    # run in UTC — a receipt rung up minutes ago can read hours ahead of
    # now(). The window closes a day past now so today's sales count.
    now = datetime.now()
    f = now - timedelta(days=days)
    to = now + timedelta(days=1)
    rows = await service.top_products(session, scope, f, to, limit)
    return {"period": _period_dict(f, now), "branch_id": scope, "rows": rows}


@router.get("/products", response_model=ProductsResponse, response_model_by_alias=True)
async def analytics_products(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    from_: Optional[datetime] = Query(None, alias="from"),
    to: Optional[datetime] = Query(None),
    branch_id: Optional[int] = Query(None),
    mode: str = Query("top", description="top — eng ko'p (tushum bo'yicha); bottom — eng kam sotilganlar; dead — qoldig'i bor, umuman sotilmaganlar."),
    q: str = Query("", description="Nomi bo'yicha qidirish."),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    _require(current_user)
    if mode not in ("top", "bottom", "dead"):
        raise HTTPException(status_code=400, detail="mode must be top, bottom or dead")
    f, t = _period(from_, to)
    rows, total, total_revenue = await service.product_rows(session, _scope(current_user, branch_id), f, t, mode, limit, offset, q)
    return {"period": _period_dict(f, t), "mode": mode, "total": total, "total_revenue": total_revenue, "rows": rows}


@router.get("/seasonality", response_model=SeasonalityResponse, response_model_by_alias=True)
async def analytics_seasonality(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    from_: Optional[datetime] = Query(None, alias="from"),
    to: Optional[datetime] = Query(None),
    branch_id: Optional[int] = Query(None),
    group: str = Query("weekday", description="month | weekday | hour | day | year"),
    product_id: Optional[int] = Query(None, description="Bitta tovar kesimi; berilmasa butun do'kon."),
):
    """Qaysi oy / hafta kuni / soat / kunda yaxshi sotiladi — butun do'kon yoki bitta tovar uchun."""
    _require(current_user)
    if group not in ("month", "weekday", "hour", "day", "year"):
        raise HTTPException(status_code=400, detail="group must be month, weekday, hour or day")
    f, t = _period(from_, to, 365 if group == "month" else 30)
    data = await service.seasonality(session, _scope(current_user, branch_id), f, t, group, product_id)
    return {"period": _period_dict(f, t), **data}


@router.get("/stock", response_model=StockResponse)
async def analytics_stock(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
    days: int = Query(30, ge=7, le=365, description="Sotuv tezligi hisoblanadigan kunlar."),
    threshold_days: int = Query(7, ge=1, le=90, description="Shu kundan kam yetsa — kam qolgan."),
    mode: str = Query("low", description="low — kam qolgan va tugagan; out — tugagan; idle — sotilmayotgan; all — hammasi."),
):
    """Qoldiq holati: hozirgi qoldiq, kunlik o'rtacha sotuv, necha kunga yetadi."""
    _require(current_user)
    if mode not in ("low", "out", "idle", "all"):
        raise HTTPException(status_code=400, detail="mode must be low, out, idle or all")
    return await service.stock_report(session, _scope(current_user, branch_id), days, threshold_days, mode)


@router.get("/recommendations", response_model=RecommendationsResponse)
async def analytics_recommendations(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
    horizon_days: int = Query(7, ge=1, le=60, description="Necha kun oldinga."),
    history_days: int = Query(56, ge=14, le=365, description="Hafta kunlari profili uchun tarix."),
    safety_pct: int = Query(15, ge=0, le=100, description="Zaxira, %."),
):
    """Olib kelish tavsiyalari: hafta kunlari bo'yicha kutilayotgan sotuv qoldiqdan ko'p bo'lsa — qancha kerak."""
    _require(current_user)
    return await service.recommendations(session, _scope(current_user, branch_id), horizon_days, history_days, safety_pct)
