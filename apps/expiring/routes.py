"""Yaroqlilik muddati: muddati o'tgan va N kun ichida tugaydigan tovarlar — kassa
(NaqdSavdoMobile) va MXManager «Yaroqlilik» sahifasi/xabarlari shu API'dan foydalanadi.
Sanalar `product_expiry` jadvalida: filial → kompaniya → umumiy kaskadi (narx kabi).
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from apps.expiring import service
from apps.user.di import get_current_user_by_token
from apps.user.models import User, UserType
from config.database import get_async_session

router = APIRouter(prefix="/expiring", tags=["Expiring"])

# Ko'radiganlar — do'kon xodimlari (low-stock bilan bir xil doira)
READ_TYPES = (UserType.SUPERADMIN, UserType.ADMIN, UserType.MANAGER, UserType.CEO, UserType.SUPERVISOR,
              UserType.WAREHOUSE, UserType.MERCHANDISER, UserType.FINANCIST, UserType.CASHIER, UserType.SALESMAN)
SCOPES = ("expired", "soon", "all")


@router.get("/")
@router.get("", include_in_schema=False)
async def list_expiring(
    scope: str = Query("all", description="expired — muddati o'tganlar (end_date < bugun), soon — N kun ichida "
                                          "tugaydiganlar (bugundan N kun ichida), all — sanasi kiritilgan hammasi."),
    days: int = Query(7, ge=1, le=365, description="«soon» oralig'i (kun)."),
    branch_id: Optional[int] = Query(None, description="Filial: sana kaskadi filial → kompaniya → umumiy. "
                                                       "Berilmasa — hisobning filiali (token)."),
    q: Optional[str] = Query(None, description="Qidiruv: nom, 1C kodi yoki shtrix-kod."),
    limit: int = Query(2000, ge=1, le=10000, description="Maksimal qatorlar."),
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Yaroqlilik muddati bo'yicha tovarlar: muddati o'tganlar birinchi, keyin tugash sanasi yaqinlari.
    Har tovarda `days_left` (manfiy — muddati o'tgan) va `status` (`expired` / `soon` / `ok`).
    Filial qatori bo'lmasa kompaniya/umumiy sanasi ishlatiladi (narx bilan bir xil qoida)."""
    if current_user.user_type not in READ_TYPES:
        raise HTTPException(status_code=403, detail="Yaroqlilik ro'yxatini ko'rish huquqi yo'q")
    norm = (scope or "all").strip().lower()
    if norm not in SCOPES:
        raise HTTPException(status_code=400, detail=f"scope: {', '.join(SCOPES)}")
    bid = branch_id if branch_id and branch_id > 0 else None
    if bid is None:
        bid = getattr(current_user, "branch_id", None)
    return await service.list_items(session, company_id=current_user.company_id, branch_id=bid,
                                    scope=norm, days=days, q=q or "", limit=limit)
