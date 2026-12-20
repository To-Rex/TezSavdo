from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from apps.base.scoping import (
    bind_company,
    check_company_field,
    company_ok,
    company_product_ids,
    is_superadmin,
    scope_company,
    scope_promotion_refs,
)
from apps.product.models import Product
from apps.promotion.models import Promotion, PromotionProduct
from apps.promotion.schemas import (
    PromotionCreate,
    PromotionResponse,
    PromotionUpdate,
)
from apps.user.di import get_current_user_by_token
from apps.user.models import User, UserType
from config.database import get_async_session

router = APIRouter(
    prefix="/promotions",
    tags=["Promotions"],
)

_WRITE_ROLES = [UserType.SUPERADMIN, UserType.ADMIN, UserType.MANAGER, UserType.MARKETING]


def _require_write(current_user: User):
    if current_user.user_type not in _WRITE_ROLES:
        raise HTTPException(status_code=403, detail="Not enough permissions")


def _promotion_query():
    return (
        select(Promotion)
        .options(selectinload(Promotion.products))
        .where(Promotion.deleted_at.is_(None))
    )


async def _validate_products(
    session: AsyncSession, product_ids: list[int], current_user: User
):
    if not product_ids:
        return
    query = select(Product.id).where(Product.id.in_(product_ids))
    if not is_superadmin(current_user):
        query = query.where(Product.id.in_(company_product_ids(current_user)))
    result = await session.execute(query)
    found = {row[0] for row in result.all()}
    missing = set(product_ids) - found
    if missing:
        raise HTTPException(
            status_code=400, detail=f"Products not found: {sorted(missing)}"
        )


@router.post("/", response_model=PromotionResponse, status_code=status.HTTP_201_CREATED)
async def create_promotion(
    data: PromotionCreate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    _require_write(current_user)
    payload = data.model_dump()
    payload["company_id"] = bind_company(current_user, payload.get("company_id"))
    product_ids = payload.pop("product_ids", [])
    await _validate_products(session, product_ids, current_user)

    promotion = Promotion(**payload)
    session.add(promotion)
    await session.flush()
    for product_id in set(product_ids):
        session.add(PromotionProduct(promotion_id=promotion.id, product_id=product_id))
    await session.commit()

    result = await session.execute(_promotion_query().where(Promotion.id == promotion.id))
    return result.scalar_one()


@router.get("/", response_model=list[PromotionResponse])
async def list_promotions(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    is_active: bool | None = None,
    branch_id: int | None = None,
    skip: int = 0,
    limit: int = 100,
):
    query = scope_promotion_refs(
        scope_company(_promotion_query(), Promotion, current_user), current_user
    )
    if is_active is not None:
        query = query.where(Promotion.is_active == is_active)
    if branch_id is not None:
        query = query.where(Promotion.branch_id == branch_id)
    result = await session.execute(query.offset(skip).limit(limit))
    return result.scalars().all()


@router.get("/{promotion_id}", response_model=PromotionResponse)
async def get_promotion(
    promotion_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    result = await session.execute(
        scope_promotion_refs(
            _promotion_query().where(Promotion.id == promotion_id), current_user
        )
    )
    promotion = result.scalar_one_or_none()
    if not promotion or not company_ok(current_user, promotion.company_id):
        raise HTTPException(status_code=404, detail="Promotion not found")
    return promotion


@router.put("/{promotion_id}", response_model=PromotionResponse)
async def update_promotion(
    promotion_id: int,
    data: PromotionUpdate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    _require_write(current_user)
    result = await session.execute(_promotion_query().where(Promotion.id == promotion_id))
    promotion = result.scalar_one_or_none()
    if not promotion or not company_ok(current_user, promotion.company_id):
        raise HTTPException(status_code=404, detail="Promotion not found")

    payload = data.model_dump(exclude_unset=True)
    check_company_field(current_user, payload)
    product_ids = payload.pop("product_ids", None)
    for field, value in payload.items():
        setattr(promotion, field, value)

    if product_ids is not None:
        await _validate_products(session, product_ids, current_user)
        for link in promotion.products:
            await session.delete(link)
        await session.flush()
        for product_id in set(product_ids):
            session.add(
                PromotionProduct(promotion_id=promotion.id, product_id=product_id)
            )
        # Tarkib o'zgarishi POS delta sync'ga tushishi uchun ota yozuvni touch qilamiz
        promotion.updated_at = datetime.now()

    await session.commit()
    result = await session.execute(_promotion_query().where(Promotion.id == promotion_id))
    return result.scalar_one()


@router.delete("/{promotion_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_promotion(
    promotion_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    if current_user.user_type not in [UserType.SUPERADMIN, UserType.ADMIN]:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    result = await session.execute(_promotion_query().where(Promotion.id == promotion_id))
    promotion = result.scalar_one_or_none()
    if not promotion or not company_ok(current_user, promotion.company_id):
        raise HTTPException(status_code=404, detail="Promotion not found")
    # Soft delete — POS delta sync'da tombstone sifatida oladi
    promotion.deleted_at = datetime.now()
    await session.commit()
