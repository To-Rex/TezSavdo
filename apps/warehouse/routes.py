from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.base.scoping import (
    bind_company,
    check_company_field,
    company_ok,
    scope_by_warehouse,
    scope_company,
)
from apps.product.models import Product
from apps.user.di import get_current_user_by_token
from apps.user.models import User, UserType
from apps.warehouse.models import Stock, StockMovement, Warehouse
from apps.sync.models import SyncDirection, SyncLog
from apps.sync.services import apply_stock_transfer
from apps.warehouse.schemas import (
    StockAdjust,
    StockMovementResponse,
    StockResponse,
    StockTransferRequest,
    StockTransferResponse,
    WarehouseCreate,
    WarehouseResponse,
    WarehouseUpdate,
)
from apps.warehouse.services import apply_stock_change
from config.database import get_async_session

router = APIRouter(
    prefix="/warehouses",
    tags=["Warehouses"],
)

_WRITE_ROLES = [UserType.SUPERADMIN, UserType.ADMIN, UserType.MANAGER, UserType.WAREHOUSE]


def _require_write(current_user: User):
    if current_user.user_type not in _WRITE_ROLES:
        raise HTTPException(status_code=403, detail="Not enough permissions")


# ---------- Stocks ----------
@router.get("/stocks", response_model=list[StockResponse])
async def list_stocks(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    warehouse_id: int | None = None,
    product_id: int | None = None,
    skip: int = 0,
    limit: int = 500,
):
    query = scope_by_warehouse(select(Stock), Stock, current_user)
    if warehouse_id is not None:
        query = query.where(Stock.warehouse_id == warehouse_id)
    if product_id is not None:
        query = query.where(Stock.product_id == product_id)
    result = await session.execute(query.offset(skip).limit(limit))
    return result.scalars().all()


@router.post("/stocks/adjust", response_model=StockResponse)
async def adjust_stock(
    data: StockAdjust,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    _require_write(current_user)

    product_result = await session.execute(
        select(Product).where(Product.id == data.product_id)
    )
    product = product_result.scalar_one_or_none()
    if not product or not company_ok(current_user, product.company_id):
        raise HTTPException(status_code=400, detail="Product not found")
    warehouse_result = await session.execute(
        select(Warehouse).where(Warehouse.id == data.warehouse_id)
    )
    warehouse = warehouse_result.scalar_one_or_none()
    if not warehouse or not company_ok(current_user, warehouse.company_id):
        raise HTTPException(status_code=400, detail="Warehouse not found")

    stock = await apply_stock_change(
        session,
        product_id=data.product_id,
        warehouse_id=data.warehouse_id,
        delta=data.quantity,
        movement_type=data.movement_type,
        document_type=data.document_type,
        document_id=data.document_id,
        note=data.note,
    )
    await session.commit()
    await session.refresh(stock)
    return stock


@router.post("/stocks/transfer", response_model=StockTransferResponse)
@router.patch("/stocks/transfer", response_model=StockTransferResponse)
async def transfer_stock(
    data: StockTransferRequest,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Ombordan omborga ko'chirish — bitta hujjat, bitta tranzaksiya.

    Manba omborga `TRANSFER_OUT`, qabul qiluvchiga `TRANSFER_IN` yoziladi,
    ikkalasi `document_id` bilan. Biror qatorda qoldiq yetmasa yoki tovar
    topilmasa — butun hujjat rad etiladi (400), hech narsa o'zgarmaydi.
    O'sha `document_id` qayta kelsa (POST yoki PATCH — farqi yo'q) —
    almashtiriladi: farq qo'llanadi, ikki marta ko'chirilmaydi.
    """
    _require_write(current_user)
    result = await apply_stock_transfer(
        session, data.model_dump(mode="json"), default_company_id=current_user.company_id,
    )
    if result.errors:
        await session.rollback()
        raise HTTPException(status_code=400, detail={"document_id": data.document_id,
                                                     "errors": result.errors})
    session.add(SyncLog(
        entity_type="STOCK_TRANSFER", entity_id=result.document_id,
        direction=SyncDirection.FROM_1C, status="DONE",
        message=(f"{result.from_warehouse_external_id} -> {result.to_warehouse_external_id}: "
                 f"{result.moved} products, by {current_user.username}"),
        company_id=current_user.company_id,
    ))
    await session.commit()
    return StockTransferResponse(
        document_id=result.document_id,
        from_warehouse_external_id=result.from_warehouse_external_id,
        to_warehouse_external_id=result.to_warehouse_external_id,
        moved=result.moved, errors=[], stocks=result.stocks,
    )


@router.get("/stock-movements", response_model=list[StockMovementResponse])
async def list_stock_movements(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    warehouse_id: int | None = None,
    product_id: int | None = None,
    document_id: str | None = None,
    skip: int = 0,
    limit: int = 500,
):
    query = scope_by_warehouse(
        select(StockMovement).order_by(StockMovement.id.desc()),
        StockMovement,
        current_user,
    )
    if warehouse_id is not None:
        query = query.where(StockMovement.warehouse_id == warehouse_id)
    if product_id is not None:
        query = query.where(StockMovement.product_id == product_id)
    if document_id is not None:
        query = query.where(StockMovement.document_id == document_id)
    result = await session.execute(query.offset(skip).limit(limit))
    return result.scalars().all()


# ---------- Warehouses ----------
@router.post("/", response_model=WarehouseResponse, status_code=status.HTTP_201_CREATED)
async def create_warehouse(
    data: WarehouseCreate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    _require_write(current_user)
    payload = data.model_dump()
    payload["company_id"] = bind_company(current_user, payload.get("company_id"))
    warehouse = Warehouse(**payload)
    session.add(warehouse)
    await session.commit()
    await session.refresh(warehouse)
    return warehouse


@router.get("/", response_model=list[WarehouseResponse])
async def list_warehouses(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    branch_id: int | None = None,
    skip: int = 0,
    limit: int = 100,
):
    query = scope_company(
        select(Warehouse).where(Warehouse.deleted_at.is_(None)), Warehouse, current_user
    )
    if branch_id is not None:
        query = query.where(Warehouse.branch_id == branch_id)
    result = await session.execute(query.offset(skip).limit(limit))
    return result.scalars().all()


@router.get("/{warehouse_id}", response_model=WarehouseResponse)
async def get_warehouse(
    warehouse_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    result = await session.execute(select(Warehouse).where(Warehouse.id == warehouse_id))
    warehouse = result.scalar_one_or_none()
    if not warehouse or not company_ok(current_user, warehouse.company_id):
        raise HTTPException(status_code=404, detail="Warehouse not found")
    return warehouse


@router.put("/{warehouse_id}", response_model=WarehouseResponse)
async def update_warehouse(
    warehouse_id: int,
    data: WarehouseUpdate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    _require_write(current_user)
    result = await session.execute(select(Warehouse).where(Warehouse.id == warehouse_id))
    warehouse = result.scalar_one_or_none()
    if not warehouse or not company_ok(current_user, warehouse.company_id):
        raise HTTPException(status_code=404, detail="Warehouse not found")
    payload = data.model_dump(exclude_unset=True)
    check_company_field(current_user, payload)
    for field, value in payload.items():
        setattr(warehouse, field, value)
    await session.commit()
    await session.refresh(warehouse)
    return warehouse


@router.delete("/{warehouse_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_warehouse(
    warehouse_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    if current_user.user_type != UserType.SUPERADMIN:
        raise HTTPException(status_code=403, detail="Only superadmin can delete warehouses")
    result = await session.execute(select(Warehouse).where(Warehouse.id == warehouse_id))
    warehouse = result.scalar_one_or_none()
    if not warehouse:
        raise HTTPException(status_code=404, detail="Warehouse not found")
    # Soft delete — POS delta sync'da tombstone sifatida oladi
    warehouse.deleted_at = datetime.now()
    await session.commit()
