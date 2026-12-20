from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.base.scoping import company_ok, scope_by_product
from apps.marking.models import MarkingCode, MarkingCodeStatus
from apps.product.models import Product
from apps.warehouse.models import Warehouse
from apps.marking.schemas import (
    MarkingCodeReceive,
    MarkingCodeResponse,
    MarkingCodeUpdate,
)
from apps.user.di import get_current_user_by_token
from apps.user.models import User, UserType
from config.database import get_async_session
from config.limits import clamp_limit

router = APIRouter(
    prefix="/marking",
    tags=["Marking"],
)

_WRITE_ROLES = [
    UserType.SUPERADMIN,
    UserType.ADMIN,
    UserType.MANAGER,
    UserType.WAREHOUSE,
    UserType.CASHIER,
]


def _require_write(current_user: User):
    if current_user.user_type not in _WRITE_ROLES:
        raise HTTPException(status_code=403, detail="Not enough permissions")


@router.post("/receive", response_model=list[MarkingCodeResponse], status_code=status.HTTP_201_CREATED)
async def receive_marking_codes(
    data: MarkingCodeReceive,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Kirim qilingan markirovka kodlarini qabul qilish (IN_STOCK)."""
    _require_write(current_user)
    if not data.codes:
        raise HTTPException(status_code=400, detail="codes is empty")

    if data.product_id is not None:
        product = await session.scalar(select(Product).where(Product.id == data.product_id))
        if not product or not company_ok(current_user, product.company_id):
            raise HTTPException(status_code=404, detail="Product not found")
    if data.warehouse_id is not None:
        warehouse = await session.scalar(
            select(Warehouse).where(Warehouse.id == data.warehouse_id)
        )
        if not warehouse or not company_ok(current_user, warehouse.company_id):
            raise HTTPException(status_code=404, detail="Warehouse not found")

    existing_result = await session.execute(
        select(MarkingCode).where(MarkingCode.code.in_(data.codes))
    )
    existing = {mc.code: mc for mc in existing_result.scalars().all()}

    now = datetime.now()
    saved: list[MarkingCode] = []
    for code in dict.fromkeys(data.codes):  # tartibni saqlagan holda unikallash
        marking = existing.get(code)
        if marking is None:
            marking = MarkingCode(
                code=code,
                gtin=data.gtin,
                product_id=data.product_id,
                warehouse_id=data.warehouse_id,
                status=MarkingCodeStatus.IN_STOCK,
                received_at=now,
            )
            session.add(marking)
        else:
            marking.status = MarkingCodeStatus.IN_STOCK
            marking.gtin = data.gtin or marking.gtin
            marking.product_id = data.product_id or marking.product_id
            marking.warehouse_id = data.warehouse_id or marking.warehouse_id
            marking.received_at = now
        saved.append(marking)

    await session.commit()
    for marking in saved:
        await session.refresh(marking)
    return saved


@router.get("/", response_model=list[MarkingCodeResponse])
async def list_marking_codes(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    marking_status: MarkingCodeStatus | None = None,
    product_id: int | None = None,
    sale_id: int | None = None,
    skip: int = 0,
    limit: int = 200,
):
    limit = clamp_limit(limit)
    query = scope_by_product(
        select(MarkingCode).order_by(MarkingCode.id.desc()), MarkingCode, current_user
    )
    if marking_status is not None:
        query = query.where(MarkingCode.status == marking_status)
    if product_id is not None:
        query = query.where(MarkingCode.product_id == product_id)
    if sale_id is not None:
        query = query.where(MarkingCode.sale_id == sale_id)
    result = await session.execute(query.offset(skip).limit(limit))
    return result.scalars().all()


@router.get("/by-code", response_model=MarkingCodeResponse)
async def get_marking_code(
    code: str,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    result = await session.execute(
        scope_by_product(
            select(MarkingCode).where(MarkingCode.code == code), MarkingCode, current_user
        )
    )
    marking = result.scalar_one_or_none()
    if not marking:
        raise HTTPException(status_code=404, detail="Marking code not found")
    return marking


@router.put("/{marking_id}", response_model=MarkingCodeResponse)
async def update_marking_code(
    marking_id: int,
    data: MarkingCodeUpdate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    _require_write(current_user)
    result = await session.execute(
        scope_by_product(
            select(MarkingCode).where(MarkingCode.id == marking_id),
            MarkingCode,
            current_user,
        )
    )
    marking = result.scalar_one_or_none()
    if not marking:
        raise HTTPException(status_code=404, detail="Marking code not found")
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(marking, field, value)
    await session.commit()
    await session.refresh(marking)
    return marking
