from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from apps.base.scoping import (
    company_ok,
    is_superadmin,
    scope_by_warehouse,
    scope_company,
    scope_products,
    scope_warehouses,
    scope_promotion_refs,
    user_branch_id,
    visible_product_ids,
)
from apps.customer.models import Customer
from apps.product.models import Product
from apps.promotion.models import Promotion
from apps.sale.services import create_return_idempotent, create_sale_idempotent
from apps.sync.models import SyncDirection, SyncLog, SyncQueue, SyncStatus
from apps.sync.schemas import (
    CatalogResponse,
    From1CRequest,
    From1CResponse,
    PosSyncRequest,
    PosSyncResponse,
    PosSyncResultItem,
    SyncLogResponse,
    SyncQueueResponse,
)
from apps.base.errors import explain, explain_sync_error
from apps.sync.services import apply_from_1c, correct_stocks
from apps.user.di import get_current_user_by_token
from apps.user.models import User, UserType
from apps.warehouse.models import Stock, Warehouse
from config.database import get_async_session

router = APIRouter(
    prefix="/sync",
    tags=["Sync"],
)

_ADMIN_ROLES = [UserType.SUPERADMIN, UserType.ADMIN]
_POS_ROLES = [
    UserType.SUPERADMIN,
    UserType.ADMIN,
    UserType.MANAGER,
    UserType.CASHIER,
    UserType.SALESMAN,
]


# ---------- POS -> Backend (TZ 9-10-bo'limlar) ----------
@router.post("/pos", response_model=PosSyncResponse)
async def pos_sync(
    data: PosSyncRequest,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """POS to'plagan offline operatsiyalarni qabul qilish.

    Har bir sotuv/qaytarish external_id bo'yicha idempotent — POS bir xil
    to'plamni qayta yuborsa dublikat yaratilmaydi (TZ 16-bo'lim).
    """
    if current_user.user_type not in _POS_ROLES:
        raise HTTPException(status_code=403, detail="Not enough permissions")

    # Xato elementdan keyin session.rollback() ORM obyektlarini eskirtiradi;
    # current_user ga keyingi murojaat async kontekstda sinxron yuklashga
    # urinib yiqiladi. Shuning uchun kerakli maydonlar oldindan olinadi.
    cashier_id = current_user.id
    company_id = current_user.company_id
    cashier_branch_id = current_user.branch_id

    sale_results: list[PosSyncResultItem] = []
    for sale_data in data.sales:
        try:
            sale, created = await create_sale_idempotent(
                session,
                sale_data,
                cashier_id=cashier_id,
                company_id=company_id,
                cashier_branch_id=cashier_branch_id,
            )
            await session.commit()
            sale_results.append(
                PosSyncResultItem(
                    external_id=sale_data.external_id,
                    status="created" if created else "duplicate",
                    id=sale.id,
                )
            )
        except IntegrityError:
            await session.rollback()
            sale_results.append(
                PosSyncResultItem(
                    external_id=sale_data.external_id, status="duplicate"
                )
            )
        except HTTPException as e:
            await session.rollback()
            msg, code = explain(e.detail, e.status_code)
            sale_results.append(
                PosSyncResultItem(
                    external_id=sale_data.external_id, status="error",
                    error=msg, error_raw=str(e.detail), code=code,
                )
            )
        except Exception as e:
            await session.rollback()
            sale_results.append(
                PosSyncResultItem(
                    external_id=sale_data.external_id, status="error",
                    error=f"Serverda kutilmagan xato: {type(e).__name__}: {str(e)[:300]}",
                    error_raw=str(e)[:500], code="INTERNAL_ERROR",
                )
            )

    return_results: list[PosSyncResultItem] = []
    for return_data in data.returns:
        try:
            sale_return, created = await create_return_idempotent(
                session,
                return_data,
                cashier_id=cashier_id,
                company_id=company_id,
            )
            await session.commit()
            return_results.append(
                PosSyncResultItem(
                    external_id=return_data.external_id,
                    status="created" if created else "duplicate",
                    id=sale_return.id,
                )
            )
        except IntegrityError:
            await session.rollback()
            return_results.append(
                PosSyncResultItem(
                    external_id=return_data.external_id, status="duplicate"
                )
            )
        except HTTPException as e:
            await session.rollback()
            msg, code = explain(e.detail, e.status_code)
            return_results.append(
                PosSyncResultItem(
                    external_id=return_data.external_id, status="error",
                    error=msg, error_raw=str(e.detail), code=code,
                )
            )
        except Exception as e:
            await session.rollback()
            return_results.append(
                PosSyncResultItem(
                    external_id=return_data.external_id, status="error",
                    error=f"Serverda kutilmagan xato: {type(e).__name__}: {str(e)[:300]}",
                    error_raw=str(e)[:500], code="INTERNAL_ERROR",
                )
            )

    session.add(
        SyncLog(
            entity_type="POS_BATCH",
            entity_id=data.device_uuid,
            direction=SyncDirection.FROM_POS,
            status="DONE",
            message=_log_message(
                f"sales={len(sale_results)}, returns={len(return_results)}, "
                f"errors={sum(1 for x in sale_results + return_results if x.status == 'error')}",
                [f"{x.external_id}: {x.error}" for x in sale_results + return_results if x.status == "error"],
            ),
            company_id=company_id,
        )
    )
    await session.commit()

    return PosSyncResponse(
        sales=sale_results, returns=return_results, server_time=datetime.now()
    )


# ---------- Backend -> POS katalog (TZ 13, 20-bo'limlar) ----------
@router.get("/catalog", response_model=CatalogResponse)
async def get_catalog(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    updated_after: datetime | None = None,
    warehouse_id: int | None = None,
    limit: int = Query(default=1000, ge=1, le=5000),
    offset: int = Query(default=0, ge=0),
    after_id: int | None = Query(default=None, ge=0),
):
    """POS lokal bazasi (SQLite yoki boshqa) uchun to'liq/inkremental katalog.

    - updated_after YO'Q (to'liq sync): faqat aktiv, o'chirilmagan yozuvlar.
    - updated_after BOR (delta sync): o'zgargan HAMMA yozuvlar — o'chirilgan
      (deleted_at != null) va noaktiv (is_active=false) ham qaytadi, POS ularni
      lokal bazadan olib tashlaydi/yashiradi (tombstone).
    - Pagination (id bo'yicha tartiblangan), 2 usul:
        * keyset (tavsiya, katta hajmda ham tez): has_more[k]=true bo'lsa
          keyingi so'rovda after_id=last_id[k] yuboriladi;
        * offset (moslik uchun): offset += limit.
      after_id berilsa offset e'tiborga olinmaydi.
    - server_time so'rov BOSHIDA olinadi va >= bilan solishtiriladi — so'rov
      paytida o'zgargan yozuv keyingi delta'da albatta keladi (yo'qolish yo'q,
      nari borsa takror keladi — POS upsert uchun zararsiz).
    """
    server_time = datetime.now()

    def _scoped(query, model, by_company: bool = True):
        # Kompaniya izolyatsiyasi: har kim faqat o'z kompaniyasi katalogini oladi
        if by_company:
            query = scope_company(query, model, current_user)
        if updated_after is not None:
            # Delta: o'zgargan hamma narsa, tombstone'lar bilan
            return query.where(
                (model.created_at >= updated_after)
                | (model.updated_at >= updated_after)
                | (model.deleted_at >= updated_after)
            )
        # To'liq sync: faqat tiriklar
        return query.where(model.deleted_at.is_(None))

    async def _page(query, model, name: str, results: dict, has_more: dict):
        # limit+1 olamiz: ortiqcha yozuv chiqsa — yana sahifa bor
        if after_id is not None:
            query = query.where(model.id > after_id)
            rows_result = await session.execute(
                query.order_by(model.id).limit(limit + 1)
            )
        else:
            rows_result = await session.execute(
                query.order_by(model.id).offset(offset).limit(limit + 1)
            )
        rows = rows_result.scalars().all()
        has_more[name] = len(rows) > limit
        page = rows[:limit]
        results[name] = page
        last_id[name] = page[-1].id if page else None

    results: dict = {}
    has_more: dict[str, bool] = {}
    last_id: dict[str, int | None] = {}

    # Tovarlar: kompaniya izolyatsiyasi + "narx kiritilmagan tovar ko'rinmaydi"
    # + prices[] da faqat o'z narx qatorlari (scope_products ichida)
    products_query = scope_products(
        _scoped(
            select(Product).options(
                selectinload(Product.barcodes), selectinload(Product.prices)
            ),
            Product,
            by_company=False,
        ),
        current_user,
        # Delta: narxsiz qolgan o'chirilgan/noaktiv yozuv ham tombstone bo'lib boradi
        include_tombstones=updated_after is not None,
    )
    if updated_after is None:
        products_query = products_query.where(Product.is_active == True)  # noqa: E712
    await _page(products_query, Product, "products", results, has_more)

    # Stock'da company_id yo'q — ombor egaligi orqali toraytiriladi;
    # ko'rinmaydigan (narxsiz) tovar qoldig'i ham yuborilmaydi
    stocks_query = scope_by_warehouse(
        _scoped(select(Stock), Stock, by_company=False), Stock, current_user
    )
    if not is_superadmin(current_user):
        stocks_query = stocks_query.where(
            Stock.product_id.in_(visible_product_ids(current_user))
        )
    if warehouse_id is not None:
        stocks_query = stocks_query.where(Stock.warehouse_id == warehouse_id)
    await _page(stocks_query, Stock, "stocks", results, has_more)

    # Ombor: kompaniya + filial qatlami (filialda ombor bo'lmasa kompaniya darajasi)
    await _page(
        scope_warehouses(_scoped(select(Warehouse), Warehouse, by_company=False), current_user),
        Warehouse, "warehouses", results, has_more,
    )
    await _page(_scoped(select(Customer), Customer), Customer, "customers", results, has_more)

    # Aksiya: o'z filialiniki va filialsiz (butun kompaniya bo'ylab) aksiyalar
    promotions_query = scope_promotion_refs(
        _scoped(select(Promotion).options(selectinload(Promotion.products)), Promotion),
        current_user,
    )
    branch_id = user_branch_id(current_user)
    if branch_id is not None and not is_superadmin(current_user):
        promotions_query = promotions_query.where(
            (Promotion.branch_id == branch_id) | Promotion.branch_id.is_(None)
        )
    if updated_after is None:
        promotions_query = promotions_query.where(Promotion.is_active == True)  # noqa: E712
    await _page(promotions_query, Promotion, "promotions", results, has_more)

    return CatalogResponse(
        products=results["products"],
        stocks=results["stocks"],
        warehouses=results["warehouses"],
        customers=results["customers"],
        promotions=results["promotions"],
        has_more=has_more,
        last_id=last_id,
        limit=limit,
        offset=offset,
        server_time=server_time,
    )


def _problems(errors: list[str], limit: int = 50) -> list[dict]:
    return [explain_sync_error(e) for e in errors[:limit]]


def _log_message(head: str, errors: list[str]) -> str:
    """sync_logs xabari: sonlar + birinchi sabablar (o'zbekcha), panelda ko'rinadi."""
    if not errors:
        return head
    reasons = [explain_sync_error(e)["message"] for e in errors[:3]]
    tail = f" (+{len(errors) - 3} ta)" if len(errors) > 3 else ""
    return f"{head}; sabablar: " + " | ".join(reasons) + tail



# ---------- 1C -> Backend (TZ 13-bo'lim) ----------
@router.post("/from-1c", response_model=From1CResponse, response_model_exclude_none=True)
async def sync_from_1c(
    data: From1CRequest,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """1C dan kelgan katalog ma'lumotlarini upsert qilish (universal API).

    Yozuvlar bearer token egasining kompaniyasiga avtomatik bog'lanadi.
    Token egasi kompaniyasiz bo'lsa (SUPERADMIN), item ichidagi company_id
    ishlatiladi (mavjudligi tekshiriladi — topilmasa element errors[] ga tushadi).
    """
    if current_user.user_type not in _ADMIN_ROLES:
        raise HTTPException(status_code=403, detail="Not enough permissions")

    try:
        result = await apply_from_1c(
            session,
            data.entity_type,
            data.items,
            default_company_id=current_user.company_id,
            default_branch_id=current_user.branch_id,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    session.add(
        SyncLog(
            entity_type=data.entity_type.upper(),
            entity_id=None,
            direction=SyncDirection.FROM_1C,
            status="DONE" if not result.errors else "PARTIAL",
            message=_log_message(
                f"processed={len(data.items)}, created={result.created}, "
                f"updated={result.updated}, errors={len(result.errors)}",
                result.errors,
            ),
            company_id=current_user.company_id,
        )
    )
    try:
        await session.commit()
    except IntegrityError as e:
        # Kutilmagan FK/unique xatosi 500 emas, tushunarli 400 bo'lib qaytsin
        await session.rollback()
        raise HTTPException(
            status_code=400,
            detail=f"Integrity error while saving {data.entity_type}: {str(e.orig)[:300]}",
        )

    return From1CResponse(
        entity_type=data.entity_type.upper(),
        processed=len(data.items),
        created=result.created,
        updated=result.updated,
        errors=[pr["message"] for pr in _problems(result.errors)],
        errors_raw=result.errors[:50],
        problems=_problems(result.errors),
        sales=result.sales or None,
    )


@router.patch("/from-1c", response_model=From1CResponse, response_model_exclude_none=True)
async def correct_from_1c(
    data: From1CRequest,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """1C yuborgan qoldiqni hujjat raqami bo'yicha tuzatish.

    Tana POST /from-1c bilan bir xil (`entity_type: "STOCK"`), faqat har
    item'da `document_id` majburiy. `quantity` — to'g'ri absolyut qoldiq.
    Yangi yozuv yaratilmaydi: hujjat topilmasa yoki undan keyin yana surat
    kelgan bo'lsa, element `errors[]` ga tushadi, qolganlari tuzatiladi.
    """
    if current_user.user_type not in _ADMIN_ROLES:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    entity = data.entity_type.upper()
    if entity not in ("STOCK", "PRICE", "STOCK_TRANSFER", "SALE_CANCEL", "SALE_UPDATE"):
        raise HTTPException(
            status_code=400,
            detail=f"PATCH supports only STOCK, PRICE, STOCK_TRANSFER, SALE_CANCEL or SALE_UPDATE, got '{data.entity_type}'",
        )

    if entity in ("PRICE", "STOCK_TRANSFER", "SALE_CANCEL", "SALE_UPDATE"):
        # Narx/slot, ko'chirish hujjati va sotuvni bekor qilish uchun
        # tahrirlash = qayta yuborish (idempotent: ikki marta yozilmaydi)
        result = await apply_from_1c(
            session, entity, data.items,
            default_company_id=current_user.company_id,
            default_branch_id=current_user.branch_id,
        )
    else:
        result = await correct_stocks(
            session,
            data.items,
            default_company_id=current_user.company_id,
            default_branch_id=current_user.branch_id,
        )

    session.add(
        SyncLog(
            entity_type=entity,
            entity_id=None,
            direction=SyncDirection.FROM_1C,
            status="DONE" if not result.errors else "PARTIAL",
            message=_log_message(
                f"correction: processed={len(data.items)}, "
                f"updated={result.updated}, errors={len(result.errors)}",
                result.errors,
            ),
            company_id=current_user.company_id,
        )
    )
    try:
        await session.commit()
    except IntegrityError as e:
        await session.rollback()
        raise HTTPException(
            status_code=400,
            detail=f"Integrity error while correcting STOCK: {str(e.orig)[:300]}",
        )

    return From1CResponse(
        entity_type=entity,
        processed=len(data.items),
        created=result.created,
        updated=result.updated,
        errors=[pr["message"] for pr in _problems(result.errors)],
        errors_raw=result.errors[:50],
        problems=_problems(result.errors),
        sales=result.sales or None,
    )


# ---------- Queue boshqaruvi ----------
@router.get("/queue", response_model=list[SyncQueueResponse])
async def list_sync_queue(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    queue_status: SyncStatus | None = None,
    skip: int = 0,
    limit: int = 200,
):
    if current_user.user_type not in _ADMIN_ROLES:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    query = select(SyncQueue).order_by(SyncQueue.id.desc())
    if not is_superadmin(current_user):
        query = query.where(
            (SyncQueue.company_id == current_user.company_id)
            | (SyncQueue.company_id.is_(None))
        )
    if queue_status is not None:
        query = query.where(SyncQueue.status == queue_status)
    result = await session.execute(query.offset(skip).limit(limit))
    return result.scalars().all()


@router.post("/queue/{queue_id}/retry", response_model=SyncQueueResponse)
async def retry_sync_queue_item(
    queue_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    if current_user.user_type not in _ADMIN_ROLES:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    result = await session.execute(select(SyncQueue).where(SyncQueue.id == queue_id))
    item = result.scalar_one_or_none()
    if not item or not company_ok(current_user, item.company_id):
        raise HTTPException(status_code=404, detail="Queue item not found")
    item.status = SyncStatus.PENDING
    item.error = None
    await session.commit()
    await session.refresh(item)
    return item


@router.get("/logs", response_model=list[SyncLogResponse])
async def list_sync_logs(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    direction: SyncDirection | None = None,
    skip: int = 0,
    limit: int = 200,
):
    if current_user.user_type not in _ADMIN_ROLES:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    query = select(SyncLog).order_by(SyncLog.id.desc())
    if not is_superadmin(current_user):
        query = query.where(
            (SyncLog.company_id == current_user.company_id)
            | (SyncLog.company_id.is_(None))
        )
    if direction is not None:
        query = query.where(SyncLog.direction == direction)
    result = await session.execute(query.offset(skip).limit(limit))
    return result.scalars().all()
