"""Filial 1C kodi (external_id) orqali ma'lumot o'qish.

Har bir so'rov **bearer token** talab qiladi (`Authorization: Bearer ...`) —
1C uchun panelda ochilgan, kompaniyaga biriktirilgan ADMIN foydalanuvchi
tokeni. Token qaysi kompaniyaniki bo'lsa, faqat **o'sha kompaniyaning**
filiallarini ochish mumkin; begona filial kodi 404 qaytaradi (kod bor-yo'qligi
ham oshkor bo'lmaydi). SUPERADMIN hamma filialni ko'radi.

Yo'lning ma'nosi: bitta filial kesimidagi hamma narsani — sotuvlar,
qaytarishlar, qoldiqlar, omborlar, kassalar, narxli tovarlar, mijozlar va
aksiyalarni — bitta joydan olish. Faqat o'qish (GET).
"""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload, with_loader_criteria

from apps.branch.models import Branch
from apps.customer.models import Customer
from apps.customer.schemas import CustomerResponse
from apps.product.models import Price, Product
from apps.product.schemas import PriceResponse, ProductResponse
from apps.promotion.models import Promotion
from apps.promotion.schemas import PromotionResponse
from apps.sale.models import (
    Cashbox,
    Payment,
    PaymentType,
    Sale,
    SaleReturn,
    SaleStatus,
)
from apps.sale.schemas import CashboxResponse, ReturnResponse, SaleResponse
from apps.base.scoping import company_ok
from apps.sync.services import _norm_code
from apps.user.di import get_current_user_by_token
from apps.user.models import User
from apps.warehouse.models import Stock, StockMovement, Warehouse
from apps.warehouse.schemas import StockMovementResponse, StockResponse, WarehouseResponse
from config.database import get_async_session

router = APIRouter(
    prefix="/branch-data",
    tags=["Branch Data"],
)


async def _get_branch(
    session: AsyncSession, code: str, current_user: User
) -> Branch:
    """Kod bo'yicha filial. Token egasining kompaniyasiga tegishli
    bo'lmasa — 404 (mavjudligini ham oshkor qilmaymiz)."""
    norm = _norm_code(code)
    if not norm:
        raise HTTPException(status_code=404, detail="Branch not found")
    branch = (await session.execute(
        select(Branch).where(Branch.external_id == norm)
    )).scalar_one_or_none()
    if branch is None or not company_ok(current_user, branch.company_id):
        raise HTTPException(
            status_code=404, detail=f"Branch with external_id '{norm}' not found"
        )
    return branch


def _branch_warehouse_ids(branch: Branch):
    return (
        select(Warehouse.id)
        .where(Warehouse.branch_id == branch.id, Warehouse.deleted_at.is_(None))
        .scalar_subquery()
    )


def _visible_price_cond(branch: Branch):
    """Filialga ko'rinadigan narxlar: filial narxi, kompaniya narxi yoki umumiy."""
    return Price.deleted_at.is_(None) & (
        (Price.branch_id == branch.id)
        | ((Price.company_id == branch.company_id) & Price.branch_id.is_(None))
        | (Price.company_id.is_(None) & Price.branch_id.is_(None))
    )


# ---------- Filial haqida ----------
@router.get("/{code}/info")
async def branch_info(
    code: str,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    branch = await _get_branch(session, code, current_user)
    return {
        "id": branch.id,
        "external_id": branch.external_id,
        "name": branch.name,
        "company_id": branch.company_id,
        "created_at": branch.created_at,
    }


# ---------- Sotuvlar ----------
@router.get("/{code}/sales", response_model=list[SaleResponse])
async def branch_sales(
    code: str,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    sale_status: SaleStatus | None = None,
    synced_to_1c: bool | None = None,
    has_debt: bool | None = None,
    customer_id: int | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    skip: int = 0,
    limit: int = Query(default=100, ge=1, le=1000),
):
    branch = await _get_branch(session, code, current_user)
    query = (
        select(Sale)
        .options(selectinload(Sale.items), selectinload(Sale.payments))
        .where(Sale.branch_id == branch.id)
        .order_by(Sale.id.desc())
    )
    if customer_id is not None:
        query = query.where(Sale.customer_id == customer_id)
    if has_debt is not None:
        debt_exists = (
            select(Payment.id)
            .where(Payment.sale_id == Sale.id, Payment.payment_type == PaymentType.DEBT)
            .exists()
        )
        query = query.where(debt_exists if has_debt else ~debt_exists)
    if sale_status is not None:
        query = query.where(Sale.status == sale_status)
    if synced_to_1c is not None:
        query = query.where(Sale.synced_to_1c == synced_to_1c)
    if date_from is not None:
        query = query.where(Sale.created_at >= date_from)
    if date_to is not None:
        query = query.where(Sale.created_at <= date_to)
    result = await session.execute(query.offset(skip).limit(limit))
    return result.scalars().all()


# ---------- Qaytarishlar ----------
@router.get("/{code}/returns", response_model=list[ReturnResponse])
async def branch_returns(
    code: str,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    skip: int = 0,
    limit: int = Query(default=100, ge=1, le=1000),
):
    branch = await _get_branch(session, code, current_user)
    branch_sale_ids = select(Sale.id).where(Sale.branch_id == branch.id).scalar_subquery()
    query = (
        select(SaleReturn)
        .options(selectinload(SaleReturn.items), selectinload(SaleReturn.payments))
        .where(SaleReturn.sale_id.in_(branch_sale_ids))
        .order_by(SaleReturn.id.desc())
    )
    result = await session.execute(query.offset(skip).limit(limit))
    return result.scalars().all()


# ---------- Omborlar ----------
@router.get("/{code}/warehouses", response_model=list[WarehouseResponse])
async def branch_warehouses(
    code: str,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    skip: int = 0,
    limit: int = Query(default=100, ge=1, le=1000),
):
    branch = await _get_branch(session, code, current_user)
    query = (
        select(Warehouse)
        .where(Warehouse.branch_id == branch.id, Warehouse.deleted_at.is_(None))
        .order_by(Warehouse.id)
    )
    result = await session.execute(query.offset(skip).limit(limit))
    return result.scalars().all()


# ---------- Qoldiqlar ----------
@router.get("/{code}/stocks", response_model=list[StockResponse])
async def branch_stocks(
    code: str,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    skip: int = 0,
    limit: int = Query(default=500, ge=1, le=2000),
):
    branch = await _get_branch(session, code, current_user)
    query = (
        select(Stock)
        .where(Stock.warehouse_id.in_(_branch_warehouse_ids(branch)))
        .order_by(Stock.id)
    )
    result = await session.execute(query.offset(skip).limit(limit))
    return result.scalars().all()


# ---------- Qoldiq harakatlari tarixi ----------
@router.get("/{code}/stock-movements", response_model=list[StockMovementResponse])
async def branch_stock_movements(
    code: str,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    product_id: int | None = None,
    skip: int = 0,
    limit: int = Query(default=500, ge=1, le=2000),
):
    branch = await _get_branch(session, code, current_user)
    query = (
        select(StockMovement)
        .where(StockMovement.warehouse_id.in_(_branch_warehouse_ids(branch)))
        .order_by(StockMovement.id.desc())
    )
    if product_id is not None:
        query = query.where(StockMovement.product_id == product_id)
    result = await session.execute(query.offset(skip).limit(limit))
    return result.scalars().all()


# ---------- Kassalar ----------
@router.get("/{code}/cashboxes", response_model=list[CashboxResponse])
async def branch_cashboxes(
    code: str,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    skip: int = 0,
    limit: int = Query(default=100, ge=1, le=1000),
):
    branch = await _get_branch(session, code, current_user)
    query = (
        select(Cashbox)
        .where(Cashbox.branch_id == branch.id, Cashbox.deleted_at.is_(None))
        .order_by(Cashbox.id)
    )
    result = await session.execute(query.offset(skip).limit(limit))
    return result.scalars().all()


# ---------- Tovarlar (filialga narxi kiritilganlar) ----------
@router.get("/{code}/products", response_model=list[ProductResponse])
async def branch_products(
    code: str,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    search: str | None = None,
    skip: int = 0,
    limit: int = Query(default=100, ge=1, le=1000),
):
    branch = await _get_branch(session, code, current_user)
    price_cond = _visible_price_cond(branch)
    visible_ids = select(Price.product_id).where(price_cond).scalar_subquery()
    query = (
        select(Product)
        .options(
            selectinload(Product.barcodes),
            selectinload(Product.prices),
            # nested prices[] da faqat filialga ko'rinadigan narxlar
            with_loader_criteria(Price, price_cond, include_aliases=True),
        )
        .where(Product.deleted_at.is_(None), Product.id.in_(visible_ids))
        .order_by(Product.id)
    )
    if search:
        query = query.where(Product.name.ilike(f"%{search}%"))
    result = await session.execute(query.offset(skip).limit(limit))
    return result.scalars().all()


# ---------- Narxlar ----------
@router.get("/{code}/prices", response_model=list[PriceResponse])
async def branch_prices(
    code: str,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    product_id: int | None = None,
    skip: int = 0,
    limit: int = Query(default=500, ge=1, le=2000),
):
    branch = await _get_branch(session, code, current_user)
    query = select(Price).where(_visible_price_cond(branch)).order_by(Price.id)
    if product_id is not None:
        query = query.where(Price.product_id == product_id)
    result = await session.execute(query.offset(skip).limit(limit))
    return result.scalars().all()


# ---------- Mijozlar (kompaniya darajasida) ----------
@router.get("/{code}/customers", response_model=list[CustomerResponse])
async def branch_customers(
    code: str,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    search: str | None = None,
    skip: int = 0,
    limit: int = Query(default=100, ge=1, le=1000),
):
    branch = await _get_branch(session, code, current_user)
    # Mijozlar filialga emas, kompaniyaga tegishli (+ umumiy)
    query = (
        select(Customer)
        .where(
            Customer.deleted_at.is_(None),
            (Customer.company_id == branch.company_id) | (Customer.company_id.is_(None)),
        )
        .order_by(Customer.id)
    )
    if search:
        query = query.where(Customer.name.ilike(f"%{search}%"))
    result = await session.execute(query.offset(skip).limit(limit))
    return result.scalars().all()


# ---------- Aksiyalar ----------
@router.get("/{code}/promotions", response_model=list[PromotionResponse])
async def branch_promotions(
    code: str,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    is_active: bool | None = None,
    skip: int = 0,
    limit: int = Query(default=100, ge=1, le=1000),
):
    branch = await _get_branch(session, code, current_user)
    query = (
        select(Promotion)
        .options(selectinload(Promotion.products))
        .where(
            Promotion.deleted_at.is_(None),
            (Promotion.company_id == branch.company_id) | (Promotion.company_id.is_(None)),
            (Promotion.branch_id == branch.id) | (Promotion.branch_id.is_(None)),
        )
        .order_by(Promotion.id)
    )
    if is_active is not None:
        query = query.where(Promotion.is_active == is_active)
    result = await session.execute(query.offset(skip).limit(limit))
    return result.scalars().all()
