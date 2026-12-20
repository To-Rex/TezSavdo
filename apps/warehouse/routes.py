from decimal import Decimal
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from apps.base.scoping import (
    bind_company,
    check_company_field,
    company_ok,
    is_superadmin,
    scope_by_warehouse,
    scope_company,
    visible_warehouse_ids,
)
from apps.product.models import Product
from apps.sync.services import _norm_code
from apps.user.di import get_current_user_by_token
from apps.user.models import User, UserType
from apps.warehouse.models import Stock, StockMovement, Warehouse
from apps.sync.models import SyncDirection, SyncLog
from apps.sync.services import apply_stock_transfer
from apps.warehouse.schemas import (
    StockAdjust,
    StockAdjustBatch,
    StockAdjustBatchResponse,
    StockAdjustProblem,
    StockAdjustResponse,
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
from config.limits import clamp_limit

router = APIRouter(
    prefix="/warehouses",
    tags=["Warehouses"],
)

_WRITE_ROLES = [UserType.SUPERADMIN, UserType.ADMIN, UserType.MANAGER, UserType.WAREHOUSE]


def _require_write(current_user: User):
    if current_user.user_type not in _WRITE_ROLES:
        raise HTTPException(status_code=403, detail="Not enough permissions")


# ---------- Stocks ----------
_STOCK_DATE_FROM_DOC = (
    "Davr boshi (shu vaqt ham kiradi): faqat shu davrda o'zgargan qoldiqlar — oxirgi o'zgarish vaqti "
    "(`updated_at`; hali o'zgarmagan yozuvda — yaratilgan vaqt) bo'yicha. Vaqt zonasiz — server "
    "(Toshkent) vaqti; zonali qiymat shunga o'giriladi. `quantity` — JORIY qoldiq, o'sha sanadagisi emas."
)
_STOCK_DATE_TO_DOC = "Davr oxiri (shu vaqt kirmaydi), oxirgi o'zgarish vaqti bo'yicha. Vaqt zonasiz — server vaqti."
_STOCK_WAREHOUSE_CODE_DOC = (
    "Ombor 1C kodi bo'yicha (`warehouse_id` o'rniga): faqat shu ombor qoldiqlari. Bo'sh joylar e'tiborsiz "
    "(\"0 03\" = \"003\"). Token egasiga ko'rinadigan faol omborlarda bunday kod yo'q bo'lsa — 404."
)


def _naive(value: datetime | None) -> datetime | None:
    """Vaqt zonali qiymat server vaqtiga o'tkazilib zonasiz qilinadi — qoldiq vaqtlari zonasiz saqlanadi."""
    if value is None or value.tzinfo is None:
        return value
    return value.astimezone().replace(tzinfo=None)


@router.get("/stocks", response_model=list[StockResponse])
async def list_stocks(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    warehouse_id: int | None = None,
    product_id: int | None = None,
    warehouse_external_id: str | None = Query(None, description=_STOCK_WAREHOUSE_CODE_DOC),
    date_from: datetime | None = Query(None, description=_STOCK_DATE_FROM_DOC),
    date_to: datetime | None = Query(None, description=_STOCK_DATE_TO_DOC),
    skip: int = 0,
    limit: int = 500,
):
    """Qoldiqlar ro'yxati (token egasiga ko'rinadigan omborlar bo'yicha).

    `warehouse_id` / `product_id` — ombor / tovar bo'yicha filtr; `warehouse_external_id` — ombor 1C kodi
    bo'yicha (masalan `?warehouse_external_id=003`). `date_from` / `date_to` — faqat shu
    davrda o'zgargan qoldiqlar (masalan 1C oxirgi so'rovidan beri o'zgarganlarini oladi:
    `?date_from=2026-10-10T09:00:00`); berilmasa avvalgidek hammasi. Tartib — yozuv id bo'yicha, shuning
    uchun `skip`/`limit` sahifalari bir-birini takrorlamaydi va qator tushib qolmaydi.
    """
    limit = clamp_limit(limit)
    query = scope_by_warehouse(select(Stock), Stock, current_user)
    if warehouse_id is not None:
        query = query.where(Stock.warehouse_id == warehouse_id)
    if product_id is not None:
        query = query.where(Stock.product_id == product_id)
    code = _norm_code(warehouse_external_id)
    if code is not None:
        # Kod — token egasiga ko'rinadigan faol omborlar ichida; topilmasa jim bo'sh ro'yxat emas,
        # 404: 1C noto'g'ri kodni «o'zgarish yo'q» deb qabul qilmasin.
        found = select(Warehouse.id).where(Warehouse.external_id == code, Warehouse.deleted_at.is_(None))
        if not is_superadmin(current_user):
            found = found.where(Warehouse.id.in_(visible_warehouse_ids(current_user)))
        ids = (await session.execute(found)).scalars().all()
        if not ids:
            raise HTTPException(status_code=404, detail=f"Warehouse with external_id '{warehouse_external_id}' not found")
        query = query.where(Stock.warehouse_id.in_(ids))
    # Oxirgi o'zgarish: har bir qoldiq o'zgarishi updated_at ni yangilaydi (ORM onupdate,
    # 1C upsertlari va filial tiklash SQL i ham); hali o'zgarmagan yozuvda u bo'sh — yaratilgan vaqt.
    changed_at = func.coalesce(Stock.updated_at, Stock.created_at)
    if date_from is not None:
        query = query.where(changed_at >= _naive(date_from))
    if date_to is not None:
        query = query.where(changed_at < _naive(date_to))
    result = await session.execute(query.order_by(Stock.id).offset(skip).limit(limit))
    return result.scalars().all()


async def _resolve_adjust_refs(session: AsyncSession, data: StockAdjust, current_user: User) -> tuple[Product, Warehouse]:
    """Tovar va omborni id yoki 1C kodi bo'yicha topish; kompaniya tekshiruvi; arxivlangan ombor rad."""
    product = None
    if data.product_id is not None:
        product = (await session.execute(select(Product).where(Product.id == data.product_id))).scalar_one_or_none()
        if not product or not company_ok(current_user, product.company_id):
            raise HTTPException(status_code=400, detail="Product not found")
    elif data.product_external_id:
        code = _norm_code(data.product_external_id)
        product = (await session.execute(
            select(Product).where(Product.external_id == code, Product.deleted_at.is_(None)))).scalar_one_or_none()
        if not product or not company_ok(current_user, product.company_id):
            raise HTTPException(status_code=404, detail=f"Product with external_id '{data.product_external_id}' not found")
    else:
        raise HTTPException(status_code=400, detail="product_id or product_external_id required")

    warehouse = None
    if data.warehouse_id is not None:
        warehouse = (await session.execute(select(Warehouse).where(Warehouse.id == data.warehouse_id))).scalar_one_or_none()
        if not warehouse or not company_ok(current_user, warehouse.company_id):
            raise HTTPException(status_code=400, detail="Warehouse not found")
    elif data.warehouse_external_id:
        code = _norm_code(data.warehouse_external_id)
        warehouse = (await session.execute(
            select(Warehouse).where(Warehouse.external_id == code, Warehouse.deleted_at.is_(None)))).scalar_one_or_none()
        if not warehouse or not company_ok(current_user, warehouse.company_id):
            raise HTTPException(status_code=404, detail=f"Warehouse with external_id '{data.warehouse_external_id}' not found")
    else:
        raise HTTPException(status_code=400, detail="warehouse_id or warehouse_external_id required")
    if warehouse.deleted_at is not None:
        raise HTTPException(status_code=400, detail=f"Warehouse {warehouse.external_id or warehouse.id} is archived")
    return product, warehouse


async def _adjust_one(session: AsyncSession, data: StockAdjust, current_user: User) -> StockAdjustResponse:
    """Bitta tuzatish. `quantity` — farq; `absolute_quantity` — tenglash; `document_id` bo'lsa
    hujjat takrori ikki marta qo'llanmaydi (faqat o'zgargan farq). Commit chaqiruvchida."""
    if data.quantity is None and data.absolute_quantity is None:
        raise HTTPException(status_code=400, detail="quantity or absolute_quantity required")
    product, warehouse = await _resolve_adjust_refs(session, data, current_user)

    current = (await session.execute(
        select(Stock).where(Stock.product_id == product.id, Stock.warehouse_id == warehouse.id).with_for_update()
    )).scalar_one_or_none()
    current_qty = Decimal(current.quantity) if current is not None else Decimal("0")

    if data.absolute_quantity is not None:
        to_apply = Decimal(data.absolute_quantity) - current_qty
    elif data.document_id:
        # Hujjat: shu hujjat bo'yicha avval qo'llangan yig'indi — faqat farq qo'llanadi
        prev = (await session.execute(
            select(func.coalesce(func.sum(StockMovement.quantity), 0)).where(
                StockMovement.product_id == product.id,
                StockMovement.warehouse_id == warehouse.id,
                StockMovement.document_id == data.document_id,
                StockMovement.document_type.is_not_distinct_from(data.document_type),
            )
        )).scalar() or Decimal("0")
        to_apply = Decimal(data.quantity) - Decimal(prev)
    else:
        to_apply = Decimal(data.quantity)

    already = False
    if to_apply == 0:
        already = bool(data.document_id) or data.absolute_quantity is not None
        stock = current
        if stock is None:
            stock = Stock(product_id=product.id, warehouse_id=warehouse.id, quantity=Decimal("0"))
            session.add(stock)
            await session.flush()
    else:
        stock = await apply_stock_change(
            session,
            product_id=product.id,
            warehouse_id=warehouse.id,
            delta=to_apply,
            movement_type=data.movement_type,
            document_type=data.document_type,
            document_id=data.document_id,
            note=data.note,
        )
    await session.flush()
    await session.refresh(stock)
    base = StockResponse.model_validate(stock, from_attributes=True)
    return StockAdjustResponse(**base.model_dump(), applied_delta=to_apply, already_applied=already,
                               document_id=data.document_id)


@router.post("/stocks/adjust", response_model=StockAdjustResponse)
async def adjust_stock(
    data: StockAdjust,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Qoldiqni tuzatish: farq (`quantity`) yoki tenglash (`absolute_quantity`); tovar/ombor id yoki 1C kodi
    bilan; `document_id` berilsa takror so'rov ikki marta qo'llanmaydi. Tarix `stock_movements` da."""
    _require_write(current_user)
    result = await _adjust_one(session, data, current_user)
    await session.commit()
    return result


@router.post("/stocks/adjust/batch", response_model=StockAdjustBatchResponse)
async def adjust_stock_batch(
    data: StockAdjustBatch,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Bir nechta tuzatish bitta so'rovda (1C uchun). Har element alohida: xatolisi `errors[]`/`problems[]` ga,
    qolganlari qo'llanadi (`stop_on_error=true` — birinchi xatoda to'xtaydi)."""
    from apps.base.errors import explain

    _require_write(current_user)
    out = StockAdjustBatchResponse(processed=0, applied=0, already_applied=0, failed=0, errors=[], problems=[], stocks=[])
    for i, item in enumerate(data.items):
        out.processed += 1
        try:
            async with session.begin_nested():
                res = await _adjust_one(session, item, current_user)
        except HTTPException as e:
            message, code = explain(e.detail, e.status_code)
            out.failed += 1
            out.errors.append(f"items[{i}]: {message}")
            out.problems.append(StockAdjustProblem(
                index=i, product=item.product_external_id or (str(item.product_id) if item.product_id else None),
                warehouse=item.warehouse_external_id or (str(item.warehouse_id) if item.warehouse_id else None),
                code=code, message=message))
            if data.stop_on_error:
                break
            continue
        out.stocks.append(res)
        if res.already_applied:
            out.already_applied += 1
        elif res.applied_delta != 0:
            out.applied += 1
        else:
            out.already_applied += 1
    await session.commit()
    return out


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

    `document_date` (ixtiyoriy) — kechikkan hujjatni o'tgan sana bilan
    yuborish uchun (1C backdating). Qoldiq baribir joriy holatga qo'llanadi;
    sana hisobotlar kesimi uchun saqlanadi va `is_backdated` bilan
    kechiktirilgan kiritish ko'rinadi (`created_at` — qachon kiritilgani —
    o'zgarmaydi).
    """
    _require_write(current_user)
    result = await apply_stock_transfer(
        session, data.model_dump(mode="json"), default_company_id=current_user.company_id,
    )
    if result.errors:
        await session.rollback()
        raise HTTPException(status_code=400, detail={"document_id": data.document_id,
                                                     "errors": result.errors})
    backdated = ""
    if result.is_backdated and result.document_date is not None:
        backdated = f", backdated {result.document_date.date().isoformat()}"
    session.add(SyncLog(
        entity_type="STOCK_TRANSFER", entity_id=result.document_id,
        direction=SyncDirection.FROM_1C, status="DONE",
        message=(f"{result.from_warehouse_external_id} -> {result.to_warehouse_external_id}: "
                 f"{result.moved} products, by {current_user.username}{backdated}"),
        company_id=current_user.company_id,
    ))
    await session.commit()
    return StockTransferResponse(
        document_id=result.document_id,
        document_date=(result.document_date.date() if result.document_date is not None else None),
        is_backdated=result.is_backdated,
        from_warehouse_external_id=result.from_warehouse_external_id,
        to_warehouse_external_id=result.to_warehouse_external_id,
        moved=result.moved, cancelled=result.cancelled, errors=[],
        warnings=result.warnings or None, stocks=result.stocks,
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
    limit = clamp_limit(limit)
    query = scope_by_warehouse(
        select(StockMovement).where(StockMovement.deleted_at.is_(None)).order_by(StockMovement.id.desc()),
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
async def make_main(session: AsyncSession, warehouse: Warehouse) -> None:
    """Shu omborni filialning asosiysi qilish: o'sha filial (yoki filialsizlar) ichida qolganlari false."""
    from sqlalchemy import update as sa_update
    same_branch = Warehouse.branch_id == warehouse.branch_id if warehouse.branch_id is not None else Warehouse.branch_id.is_(None)
    await session.execute(
        sa_update(Warehouse).where(same_branch, Warehouse.id != warehouse.id, Warehouse.is_main.is_(True))
        .values(is_main=False)
    )
    warehouse.is_main = True


@router.post("/", response_model=WarehouseResponse, status_code=status.HTTP_201_CREATED)
async def create_warehouse(
    data: WarehouseCreate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    _require_write(current_user)
    payload = data.model_dump()
    payload["company_id"] = bind_company(current_user, payload.get("company_id"))
    main = bool(payload.pop("is_main", False))
    warehouse = Warehouse(**payload)
    session.add(warehouse)
    await session.flush()
    if main:
        await make_main(session, warehouse)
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
    limit = clamp_limit(limit)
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
    main = payload.pop("is_main", None)
    for field, value in payload.items():
        setattr(warehouse, field, value)
    if main is True:
        await make_main(session, warehouse)
    elif main is False:
        warehouse.is_main = False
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
