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
from apps.product.models import Category, Product
from apps.promotion import rules
from apps.promotion.models import Promotion, PromotionCategory, PromotionProduct, PromotionTier
from apps.promotion.schemas import (
    PromotionCreate,
    PromotionResponse,
    PromotionUpdate,
)
from apps.user.di import get_current_user_by_token
from apps.user.models import User, UserType
from config.database import get_async_session
from config.limits import clamp_limit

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
        .options(selectinload(Promotion.products), selectinload(Promotion.categories),
                 selectinload(Promotion.tiers))
        .where(Promotion.deleted_at.is_(None))
    )


async def _save_tiers(session: AsyncSession, promotion: Promotion, tiers) -> None:
    """TIERED pog'onalarini almashtiradi (berilsa to'liq, tartib bilan). Chaqiruvchi commit qiladi.

    Pog'ona soni cheklangan (`rules.MAX_TIERS`); mantiq `validate_rule` da tekshirilgan.
    To'liq almashtirish — `promotion_products` bilan bir naqsh (`updated_at` touch ham o'sha joyda).
    """
    for link in list(promotion.tiers):
        await session.delete(link)
    await session.flush()
    for min_qty, price in rules.normalize_tiers(tiers):
        session.add(PromotionTier(promotion_id=promotion.id, min_qty=min_qty, price=price))


async def _validate_categories(session: AsyncSession, category_ids: list[int], current_user: User):
    if not category_ids:
        return
    query = select(Category.id, Category.company_id).where(Category.id.in_(category_ids), Category.deleted_at.is_(None))
    rows = (await session.execute(query)).all()
    found = {r[0] for r in rows if is_superadmin(current_user) or company_ok(current_user, r[1])}
    missing = set(category_ids) - found
    if missing:
        raise HTTPException(status_code=400, detail=f"Categories not found: {sorted(missing)}")


def _rule_ok(promotion: Promotion) -> None:
    """Saqlashdan oldin yig'ilgan qoida mantiqli bo'lishi shart (PATCH da maydonlar bo'lak-bo'lak keladi)."""
    err = rules.validate_rule(
        kind=promotion.kind, discount_type=promotion.discount_type.value, value=promotion.value,
        buy_qty=promotion.buy_qty, get_qty=promotion.get_qty, get_discount_percent=promotion.get_discount_percent,
        min_qty=promotion.min_qty, min_amount=promotion.min_amount, max_discount=promotion.max_discount,
        max_uses=promotion.max_uses, gift_product_id=promotion.gift_product_id, gift_qty=promotion.gift_qty,
        scope=promotion.scope, tiers=[(t.min_qty, t.price) for t in promotion.tiers],
    )
    if err:
        raise HTTPException(status_code=400, detail=err)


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
    category_ids = payload.pop("category_ids", [])
    tiers = payload.pop("tiers", []) or []
    for key in ("kind", "scope", "discount_type"):
        payload[key] = getattr(payload[key], "value", payload[key])
    await _validate_products(session, product_ids, current_user)
    await _validate_categories(session, category_ids, current_user)
    if payload.get("gift_product_id"):
        await _validate_products(session, [payload["gift_product_id"]], current_user)
    else:
        payload["gift_product_id"] = None

    promotion = Promotion(**payload)
    session.add(promotion)
    await session.flush()
    for product_id in set(product_ids):
        session.add(PromotionProduct(promotion_id=promotion.id, product_id=product_id))
    for category_id in set(category_ids):
        session.add(PromotionCategory(promotion_id=promotion.id, category_id=category_id))
    if promotion.kind == "TIERED":
        await _save_tiers(session, promotion, tiers)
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
    limit = clamp_limit(limit)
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
    category_ids = payload.pop("category_ids", None)
    tiers = payload.pop("tiers", None)
    for key in ("kind", "scope"):
        if key in payload and payload[key] is not None:
            payload[key] = getattr(payload[key], "value", payload[key])
    if "gift_product_id" in payload:
        if payload["gift_product_id"]:
            await _validate_products(session, [payload["gift_product_id"]], current_user)
        else:
            payload["gift_product_id"] = None
    for field, value in payload.items():
        setattr(promotion, field, value)
    _rule_ok(promotion)

    if product_ids is not None:
        await _validate_products(session, product_ids, current_user)
        for link in promotion.products:
            await session.delete(link)
        await session.flush()
        for product_id in set(product_ids):
            session.add(
                PromotionProduct(promotion_id=promotion.id, product_id=product_id)
            )
    if category_ids is not None:
        await _validate_categories(session, category_ids, current_user)
        for link in promotion.categories:
            await session.delete(link)
        await session.flush()
        for category_id in set(category_ids):
            session.add(PromotionCategory(promotion_id=promotion.id, category_id=category_id))
    if promotion.kind == "TIERED" and tiers is not None:
        await _save_tiers(session, promotion, tiers)
        promotion.updated_at = datetime.now()
    if product_ids is not None or category_ids is not None or (
            promotion.kind == "TIERED" and tiers is not None):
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
