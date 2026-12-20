"""Etiketka so'rovlari API.

Kassa (omborchi) yig'ilgan ro'yxatni `POST /label-requests/` bilan yuboradi; MXManager
`GET /label-requests/?status=NEW` bilan oladi («Kelganlar»), chop etgach
`POST /label-requests/{id}/printed` qiladi. Delta: `since` (server_time) yoki `after_id`.
Hech qanday qoldiq/sotuv/harakat yozilmaydi — faqat ro'yxat.
"""
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.label_request.models import LabelRequest, LabelRequestStatus
from apps.label_request.schemas import (
    LabelRequestCreate,
    LabelRequestListResponse,
    LabelRequestResponse,
)
from apps.realtime.bus import publish
from apps.user.di import get_current_user_by_token
from apps.user.models import User, UserType
from config import tenancy
from config.database import get_async_session

router = APIRouter(prefix="/label-requests", tags=["Label Requests"])

# Kassada yuboradiganlar va MXManager'da oladiganlar — bir xil ro'yxat
_ROLES = (UserType.SUPERADMIN, UserType.ADMIN, UserType.MANAGER, UserType.WAREHOUSE,
          UserType.CASHIER, UserType.SALESMAN)
_STATUSES = ("NEW", "PRINTED", "ALL")


def _require(current_user: User):
    if current_user.user_type not in _ROLES:
        raise HTTPException(status_code=403, detail="Not enough permissions")


def _serialize(r: LabelRequest) -> LabelRequestResponse:
    return LabelRequestResponse.model_validate(r)


async def _get(session: AsyncSession, request_id: int) -> LabelRequest:
    r = (await session.execute(select(LabelRequest).where(LabelRequest.id == request_id))).scalar_one_or_none()
    if r is None:
        raise HTTPException(status_code=404, detail="Label request not found")
    return r


@router.post("/", response_model=LabelRequestResponse, status_code=status.HTTP_201_CREATED)
async def create_label_request(
    data: LabelRequestCreate,
    response: Response,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Kassadan «Yuborish». Ro'yxat saqlanadi, filial — yuboruvchining filiali.
    O'sha `document_id` qayta kelsa — mavjud yozuv 200 bilan qaytadi."""
    _require(current_user)
    existing = (await session.execute(
        select(LabelRequest).where(LabelRequest.document_id == data.document_id)
    )).scalar_one_or_none()
    if existing is not None:
        response.status_code = status.HTTP_200_OK
        return _serialize(existing)
    items = [it.model_dump(mode="json") for it in data.items]
    r = LabelRequest(
        document_id=data.document_id,
        branch_id=current_user.branch_id,
        warehouse_id=data.warehouse_id,
        user_id=current_user.id,
        username=current_user.username,
        device_id=data.device_id,
        note=data.note,
        status=LabelRequestStatus.NEW,
        item_count=len(items),
        items=items,
    )
    session.add(r)
    await session.commit()
    await session.refresh(r)
    await _announce(r)
    return _serialize(r)


@router.get("/", response_model=LabelRequestListResponse)
async def list_label_requests(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    status_filter: str = Query("NEW", alias="status", description="NEW (default) | PRINTED | ALL"),
    branch_id: Optional[int] = Query(None, description="Filial; berilmasa — hisobning filiali (filialsiz hisob: hammasi); 0 — hammasi."),
    since: Optional[datetime] = Query(None, description="Shu vaqtdan keyin yaratilgan/o'zgargan yozuvlar (oldingi javobdagi server_time)."),
    after_id: Optional[int] = Query(None, ge=0, description="Shu id dan kattalari (keyset)."),
    limit: int = Query(100, ge=1, le=500),
):
    """MXManager «Kelganlar»: chop etilmaganlar (yoki hammasi), id bo'yicha o'sib boruvchi tartibda."""
    _require(current_user)
    st = (status_filter or "NEW").upper()
    if st not in _STATUSES:
        raise HTTPException(status_code=400, detail="status must be NEW, PRINTED or ALL")
    if branch_id is None:
        branch_id = current_user.branch_id
    scope = []
    if branch_id:
        scope.append(LabelRequest.branch_id == branch_id)
    query = select(LabelRequest).where(*scope)
    if st != "ALL":
        query = query.where(LabelRequest.status == st)
    if since is not None:
        query = query.where(func.coalesce(LabelRequest.updated_at, LabelRequest.created_at) >= since)
    if after_id:
        query = query.where(LabelRequest.id > after_id)
    rows = (await session.execute(query.order_by(LabelRequest.id.asc()).limit(limit + 1))).scalars().all()
    has_more = len(rows) > limit
    rows = rows[:limit]
    new_count = (await session.execute(
        select(func.count(LabelRequest.id)).where(*scope, LabelRequest.status == LabelRequestStatus.NEW)
    )).scalar() or 0
    return LabelRequestListResponse(
        requests=[_serialize(r) for r in rows],
        server_time=datetime.now().replace(microsecond=0).isoformat(),
        last_id=rows[-1].id if rows else None,
        has_more=has_more,
        new_count=int(new_count),
    )


@router.get("/{request_id}", response_model=LabelRequestResponse)
async def get_label_request(
    request_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    _require(current_user)
    return _serialize(await _get(session, request_id))


@router.post("/{request_id}/printed", response_model=LabelRequestResponse)
async def mark_label_request_printed(
    request_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """MXManager chop etdi. Qayta chaqirilsa ham xato emas."""
    _require(current_user)
    r = await _get(session, request_id)
    if r.status != LabelRequestStatus.PRINTED:
        r.status = LabelRequestStatus.PRINTED
        r.printed_at = datetime.now()
        r.printed_by = current_user.username
        await session.commit()
        await session.refresh(r)
        await _announce(r)
    return _serialize(r)


@router.post("/{request_id}/reopen", response_model=LabelRequestResponse)
async def reopen_label_request(
    request_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Qayta chop etish uchun «Kelganlar»ga qaytarish."""
    _require(current_user)
    r = await _get(session, request_id)
    if r.status != LabelRequestStatus.NEW:
        r.status = LabelRequestStatus.NEW
        r.printed_at = None
        r.printed_by = None
        await session.commit()
        await session.refresh(r)
        await _announce(r)
    return _serialize(r)


async def _announce(r: LabelRequest) -> None:
    """Jonli hodisa: MXManager «Kelganlar»ni shu zahoti yangilaydi (yangi ro'yxat, chop etildi,
    qayta ochildi). Xato bo'lsa so'rov to'xtamaydi."""
    try:
        await publish(tenancy.effective_tenant_id(), {
            "type": "label_request", "id": r.id, "status": str(getattr(r.status, "value", r.status)),
            "branch_id": r.branch_id, "document_id": r.document_id, "item_count": r.item_count,
        })
    except Exception:  # pragma: no cover
        pass
