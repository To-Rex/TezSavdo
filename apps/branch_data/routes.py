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
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload, with_loader_criteria

from apps.branch.models import Branch
from apps.customer.models import Customer, CustomerTransaction, CustomerTransactionType
from apps.customer.schemas import CustomerResponse, CustomerTransactionResponse
from apps.product.models import Price, Product, ProductBarcode
from apps.product.schemas import PriceResponse, ProductMxikResponse, ProductResponse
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
from apps.sale.schemas import CashboxResponse, Return1CResponse, Sale1CResponse, SaleResponse
from apps.base.scoping import company_ok
from apps.sync.models import SyncDirection, SyncEntityType, SyncLog, SyncQueue, SyncStatus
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


def _ids_suffix(items: list[str], cap: int = 50) -> str:
    """Jurnal xabariga ID'larni qo'shadi — keyin «bu yozuv qayerda?» deb qidirish uchun.

    Arzon: ID'lar xotirada; qo'shimcha so'rov yo'q. 50 tadan keyin qisqartiriladi."""
    if not items:
        return ""
    shown = items[:cap]
    more = f" … (+{len(items) - cap})" if len(items) > cap else ""
    return "; ID: " + ", ".join(shown) + more


async def _mark_pulled_as_synced(
    session: AsyncSession,
    *,
    model,
    entity_type: SyncEntityType,
    rows: list,
    branch: Branch,
    current_user: User,
    label: str,
) -> None:
    """1C `synced_to_1c=false` bilan tortib olgan yozuvlar shu zahoti sinxronlangan
    deb belgilanadi (pull rejimi): `synced_to_1c = true`, navbatdagi PENDING
    yozuvlari DONE (worker yana yubormasin), jurnalga bitta qator. Javobda esa
    tortib olingan holat (false) qaytadi — 1C uchun «yangi» belgisi.
    Jurnal xabariga yozuvlarning external_id'lari ham qo'shiladi (keyin qidirish uchun)."""
    ids = [r.id for r in rows]
    if not ids:
        return
    await session.execute(
        update(model).where(model.id.in_(ids)).values(synced_to_1c=True)
    )
    queued = await session.execute(
        update(SyncQueue)
        .where(
            SyncQueue.entity_type == entity_type,
            SyncQueue.entity_id.in_(ids),
            SyncQueue.status == SyncStatus.PENDING,
        )
        .values(status=SyncStatus.DONE, error="1C tortib oldi (branch-data)", processed_at=datetime.now())
    )
    session.add(SyncLog(
        entity_type=f"{entity_type.value}_PULL",
        entity_id=branch.external_id or str(branch.id),
        direction=SyncDirection.TO_1C,
        status="DONE",
        message=(
            f"1C tortib oldi ({current_user.username}, filial {branch.external_id or branch.id}): "
            f"{len(ids)} {label} → synced_to_1c=true; navbat: {queued.rowcount} yozuv DONE"
            + _ids_suffix([getattr(r, "external_id", None) or f"id:{r.id}" for r in rows])
        ),
        company_id=branch.company_id,
    ))
    await session.commit()


# ---------- Sotuvlar ----------
@router.get("/{code}/sales", response_model=list[Sale1CResponse])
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
    mark_synced: bool = Query(
        default=True,
        description="`synced_to_1c=false` bilan tortib olinganlar shu zahoti sinxronlangan deb belgilansin "
        "(1C pull rejimi). false — faqat ko'rish, belgi o'zgarmaydi.",
    ),
):
    """Filial sotuvlari. `synced_to_1c=false` bilan so'ralsa — 1C hali olmaganlari; javob
    qaytarilgach ular avtomatik `synced_to_1c=true` bo'ladi (mark_synced=false bo'lmasa)."""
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
    sales = result.scalars().all()
    # Har qatorga `returned_quantity` (qaytarish hujjatlari bo'yicha) — avval bu yo'lda hisoblanmay doim 0 kelardi
    # (2026-12-05): 1C to'liq qaytarilgan chekda ham «qaytarilgan 0» ko'rardi. `/sales/` dagi o'sha hisob.
    from apps.sale.routes import _attach_returned
    await _attach_returned(session, list(sales))
    if synced_to_1c is False and mark_synced and sales:
        # Avval javob (tortib olingan holat: synced_to_1c=false), keyin belgilash
        payload = [Sale1CResponse.model_validate(s, from_attributes=True) for s in sales]
        await _mark_pulled_as_synced(
            session, model=Sale, entity_type=SyncEntityType.SALE, rows=sales,
            branch=branch, current_user=current_user, label="sotuv",
        )
        return payload
    return sales


# ---------- Qaytarishlar ----------
@router.get("/{code}/returns", response_model=list[Return1CResponse])
async def branch_returns(
    code: str,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    synced_to_1c: bool | None = None,
    skip: int = 0,
    limit: int = Query(default=100, ge=1, le=1000),
    mark_synced: bool = Query(
        default=True,
        description="`synced_to_1c=false` bilan tortib olinganlar shu zahoti sinxronlangan deb belgilansin.",
    ),
):
    """Filial qaytarishlari. `synced_to_1c=false` — 1C hali olmaganlari; javobdan keyin
    avtomatik `synced_to_1c=true` (mark_synced=false bo'lmasa). Filtrsiz — avvalgidek hammasi."""
    branch = await _get_branch(session, code, current_user)
    branch_sale_ids = select(Sale.id).where(Sale.branch_id == branch.id).scalar_subquery()
    query = (
        select(SaleReturn)
        .options(selectinload(SaleReturn.items), selectinload(SaleReturn.payments))
        .where(SaleReturn.sale_id.in_(branch_sale_ids))
        .order_by(SaleReturn.id.desc())
    )
    if synced_to_1c is not None:
        query = query.where(SaleReturn.synced_to_1c == synced_to_1c)
    result = await session.execute(query.offset(skip).limit(limit))
    returns = result.scalars().all()
    if synced_to_1c is False and mark_synced and returns:
        payload = [Return1CResponse.model_validate(r, from_attributes=True) for r in returns]
        await _mark_pulled_as_synced(
            session, model=SaleReturn, entity_type=SyncEntityType.RETURN, rows=returns,
            branch=branch, current_user=current_user, label="qaytarish",
        )
        return payload
    return returns


# ---------- Qarz to'lovlari ----------
async def _payment_responses(session: AsyncSession, rows: list) -> list[CustomerTransactionResponse]:
    """Javob 1C kodlari bilan: mijoz, kassa va bog'liq sotuv — uchta xarita, qatorlar bo'yicha so'rov yo'q."""
    if not rows:
        return []
    customer_ids = {r.customer_id for r in rows}
    cashbox_ids = {r.cashbox_id for r in rows if r.cashbox_id is not None}
    sale_ids = {r.sale_id for r in rows if r.sale_id is not None}
    customers = dict((await session.execute(
        select(Customer.id, Customer.external_id).where(Customer.id.in_(customer_ids)))).all())
    cashboxes = dict((await session.execute(
        select(Cashbox.id, Cashbox.external_id).where(Cashbox.id.in_(cashbox_ids)))).all()) if cashbox_ids else {}
    sales = dict((await session.execute(
        select(Sale.id, Sale.external_id).where(Sale.id.in_(sale_ids)))).all()) if sale_ids else {}
    return [
        CustomerTransactionResponse(
            id=r.id, external_id=r.external_id, customer_id=r.customer_id,
            customer_external_id=customers.get(r.customer_id),
            sale_id=r.sale_id, sale_external_id=sales.get(r.sale_id) if r.sale_id is not None else None,
            currency=r.currency, cashbox_id=r.cashbox_id,
            cashbox_external_id=cashboxes.get(r.cashbox_id) if r.cashbox_id is not None else None,
            payment_type=r.payment_type, transaction_type=r.transaction_type, amount=r.amount,
            note=r.note, created_at=r.created_at, synced_to_1c=r.synced_to_1c, onec_document_id=r.onec_document_id,
            received_currency=r.received_currency, received_amount=r.received_amount, received_rate=r.received_rate,
        )
        for r in rows
    ]


@router.get("/{code}/payments", response_model=list[CustomerTransactionResponse])
async def branch_payments(
    code: str,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    synced_to_1c: bool | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    skip: int = 0,
    limit: int = Query(default=100, ge=1, le=1000),
    mark_synced: bool = Query(
        default=True,
        description="`synced_to_1c=false` bilan tortib olinganlar shu zahoti sinxronlangan deb belgilansin.",
    ),
):
    """Filialdagi mijoz **qarz to'lovlari** (`PAYMENT` — sotuvsiz, alohida to'lov; 1C ga `TX-{id}` bo'lib
    boradigan hujjat). Filial — pul tushgan kassa (`cashbox_id`) orqali; kassasiz to'lov filialga bog'lanmaydi.
    Sotuv ichidagi qarz (`SALE`) va qaytarishdagi qarzdan ayirish (`RETURN.debt_amount`) bu yerga kirmaydi —
    ular o'z hujjatlari bilan boradi. `synced_to_1c=false` — 1C hali olmaganlari; javobdan keyin avtomatik
    `synced_to_1c=true` (mark_synced=false bo'lmasa) va navbatdagi PENDING yozuvi DONE — worker qayta
    yubormaydi. Sotuv/qaytarish pull rejimi bilan bir xil."""
    branch = await _get_branch(session, code, current_user)
    branch_cashbox_ids = select(Cashbox.id).where(Cashbox.branch_id == branch.id).scalar_subquery()
    query = (
        select(CustomerTransaction)
        .where(
            CustomerTransaction.transaction_type == CustomerTransactionType.PAYMENT,
            CustomerTransaction.cashbox_id.in_(branch_cashbox_ids),
        )
        .order_by(CustomerTransaction.id.desc())
    )
    if synced_to_1c is not None:
        query = query.where(CustomerTransaction.synced_to_1c == synced_to_1c)
    if date_from is not None:
        query = query.where(CustomerTransaction.created_at >= date_from)
    if date_to is not None:
        query = query.where(CustomerTransaction.created_at <= date_to)
    rows = (await session.execute(query.offset(skip).limit(limit))).scalars().all()
    # Avval javob (tortib olingan holat: synced_to_1c=false), keyin belgilash
    payload = await _payment_responses(session, rows)
    if synced_to_1c is False and mark_synced and rows:
        await _mark_pulled_as_synced(
            session, model=CustomerTransaction, entity_type=SyncEntityType.PAYMENT, rows=rows,
            branch=branch, current_user=current_user, label="qarz to'lovi",
        )
    return payload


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
        .where(StockMovement.warehouse_id.in_(_branch_warehouse_ids(branch)), StockMovement.deleted_at.is_(None))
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


# ---------- MXIK kodlari (1C uchun yengil eksport) ----------
def _filled(col):
    """Ustun to'ldirilgan: null emas va bo'sh satr emas."""
    return col.is_not(None) & (col != "")


@router.get("/{code}/mxik", response_model=list[ProductMxikResponse])
async def branch_mxik(
    code: str,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    updated_after: datetime | None = Query(
        default=None,
        description="Delta: faqat shu vaqtdan KEYIN o'zgargan tovarlar (javobdagi eng katta `updated_at` ni keyingi so'rovga berish kifoya).",
    ),
    only_filled: bool = Query(default=True, description="true — faqat MXIK (yoki o'ram) kodi to'ldirilganlar; false — hammasi (bo'shlari ham, kodi yo'q tovarlarni topish uchun)."),
    external_id: str | None = Query(default=None, description="Aniq tovar(lar): 1C kodi, vergul bilan bir nechta (`A-1,A-2`)."),
    barcode: str | None = Query(default=None, description="Shtrix-kod bo'yicha bitta tovar."),
    search: str | None = Query(default=None, description="Nom bo'yicha qidiruv (qism)."),
    with_names: bool = Query(default=False, description="true — `mxik_name` (Tasnif ma'lumotnomasidan) ham qo'shiladi."),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=500, ge=1, le=2000),
):
    """**1C → MXIK kodlarini olish.** 1C da tovarlarda МХИК bo'lmasa, omborchi admin panelda to'ldirgan
    kodlarni shu yerdan tortib oladi. Javob yengil: tovar identifikatsiyasi (1C kodi, shtrix-kodlar) va
    fiskal kodlar (`mxik_code`, `package_code`, `gtin`, `is_marked`) — narx/kategoriya/rasm yo'q.

    Qamrov — filial kompaniyasining **barcha** tovarlari (umumiy spravochnikdan filialga narx kiritilganlar
    bilan birga), narxi bo'lmasa ham; 1C kodi (`external_id`) bo'lmagan tovar chiqmaydi — 1C uni
    moslashtira olmaydi. Tartib: `updated_at, id` — delta va sahifalash barqaror. To'liq yuklash:
    `?only_filled=true&limit=2000&skip=0,2000,…`; keyin har safar `?updated_after=<oxirgi updated_at>`.
    """
    branch = await _get_branch(session, code, current_user)
    visible_ids = select(Price.product_id).where(_visible_price_cond(branch)).scalar_subquery()
    changed_at = func.coalesce(Product.updated_at, Product.created_at)   # yangi tovar hali tahrirlanmagan — created_at
    query = (
        select(Product)
        .options(selectinload(Product.barcodes))
        .where(
            Product.deleted_at.is_(None),
            _filled(Product.external_id),
            (Product.company_id == branch.company_id) | Product.id.in_(visible_ids),
        )
        .order_by(changed_at, Product.id)
    )
    if only_filled:
        query = query.where(_filled(Product.mxik_code) | _filled(Product.package_code))
    if updated_after is not None:
        query = query.where(changed_at > updated_after.replace(tzinfo=None))
    if external_id:
        codes = [c for c in (_norm_code(x) for x in external_id.split(",")) if c]
        if not codes:
            return []
        query = query.where(Product.external_id.in_(codes))
    if barcode:
        bc = barcode.strip()
        query = query.where(Product.id.in_(select(ProductBarcode.product_id).where(ProductBarcode.barcode == bc).scalar_subquery()))
    if search:
        query = query.where(Product.name.ilike(f"%{search.strip()}%"))
    products = (await session.execute(query.offset(skip).limit(limit))).scalars().all()

    names: dict[str, str] = {}
    if with_names:
        wanted = {p.mxik_code for p in products if p.mxik_code}
        if wanted:
            from apps.mxik.models import MxikCode
            from config.tenancy import control_session

            async with control_session() as control:
                rows = (await control.execute(select(MxikCode.code, MxikCode.name).where(MxikCode.code.in_(wanted)))).all()
            names = {c: n for c, n in rows}

    def _item(p: Product) -> ProductMxikResponse:
        codes = [b.barcode for b in sorted(p.barcodes, key=lambda b: b.id)]   # kiritilish tartibida
        return ProductMxikResponse(
            id=p.id, external_id=p.external_id, name=p.name, sku=p.sku, unit=p.unit,
            barcode=codes[0] if codes else None, barcodes=codes,
            mxik_code=p.mxik_code or None, mxik_name=names.get(p.mxik_code or ""),
            package_code=p.package_code or None, gtin=p.gtin or None,
            is_marked=bool(p.is_marked), is_active=bool(p.is_active), updated_at=p.updated_at or p.created_at,
        )

    return [_item(p) for p in products]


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


@router.get("/{code}/cashback")
async def branch_cashback(
    code: str,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    synced_to_1c: bool | None = None,
    kind: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    skip: int = 0,
    limit: int = Query(default=100, ge=1, le=1000),
    mark_synced: bool = Query(
        default=True,
        description="`synced_to_1c=false` bilan tortib olinganlar shu zahoti sinxronlangan deb belgilansin.",
    ),
):
    """Filialdagi **kashbek harakatlari** (`customer_bonus_transactions`: sotuvdan hisoblangan ACCRUAL, SPEND, EXPIRE,
    CORRECTION; 1C ga `BONUS` / `CB-<sotuv>` bo'lib boradi). Filial — bonus hisoblangan sotuv orqali; sotuvsiz
    harakat (admin tuzatishi) filialga bog'lanmaydi — uni `GET /api/v1/cashback/transactions` beradi.
    `synced_to_1c=false` — 1C hali olmaganlari; javobdan keyin avtomatik `synced_to_1c=true` (mark_synced=false
    bo'lmasa) va navbatdagi PENDING yozuvi DONE. Sotuv/qaytarish/qarz to'lovi pull rejimi bilan bir xil."""
    from apps.cashback.models import KINDS, CustomerBonusTransaction
    from apps.cashback.routes import bonus_responses, mark_bonus_pulled

    branch = await _get_branch(session, code, current_user)
    branch_sale_ids = select(Sale.id).where(Sale.branch_id == branch.id).scalar_subquery()
    query = (select(CustomerBonusTransaction)
             .where(CustomerBonusTransaction.sale_id.in_(branch_sale_ids))
             .order_by(CustomerBonusTransaction.id.desc()))
    if synced_to_1c is not None:
        query = query.where(CustomerBonusTransaction.synced_to_1c == synced_to_1c)
    if kind:
        k = kind.strip().upper()
        if k not in KINDS:
            raise HTTPException(status_code=400, detail=f"kind must be one of {', '.join(KINDS)}")
        query = query.where(CustomerBonusTransaction.kind == k)
    if date_from is not None:
        query = query.where(CustomerBonusTransaction.created_at >= date_from)
    if date_to is not None:
        query = query.where(CustomerBonusTransaction.created_at <= date_to)
    rows = (await session.execute(query.offset(skip).limit(limit))).scalars().all()
    payload = await bonus_responses(session, rows)
    if synced_to_1c is False and mark_synced and rows:
        await mark_bonus_pulled(session, list(rows), current_user, label=f"branch-data {branch.external_id or branch.id}")
    return payload
