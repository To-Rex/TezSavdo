import base64
from datetime import datetime
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Query, status
from sqlalchemy import Date, and_, cast, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlalchemy.orm.attributes import set_committed_value

from apps.base.scoping import (
    is_superadmin,
    scope_by_branch,
    scope_returns,
    scope_sales,
)
from apps.branch.models import Branch
from apps.cashback.service import accrue_after_sale
from apps.product.models import Product
from apps.sale.models import (
    RETURN_STATUS_CANCELLED,
    Cashbox,
    Payment,
    PaymentStatus,
    PaymentType,
    ReturnPayment,
    Sale,
    SaleReturn,
    SaleStatus,
    SaleRevision,
)
from apps.sale.schemas import (
    CashboxCreate,
    CashboxReorder,
    CashboxResponse,
    CashboxUpdate,
    ReturnCancelRequest,
    ReturnCancelResponse,
    ReturnCreate,
    ReturnResponse,
    SaleCancelRequest,
    SaleCancelResponse,
    SaleCreate,
    SaleDeleteRequest,
    SaleDeleteResponse,
    SalePage,
    SaleResponse,
    SaleRevisionResponse,
    SaleUpdateRequest,
    SaleUpdateResponse,
)
from apps.sale.services import (
    ReturnCancelError,
    SaleCancelError,
    SaleDeleteError,
    SaleUpdateError,
    cancel_return,
    cancel_sale,
    cashier_may_cancel,
    cashier_may_edit,
    delete_sale,
    update_sale,
    create_return_idempotent,
    create_sale_idempotent, publish_negative_sale,
    get_sale_by_external_id,
)
from apps.sync.models import SyncDirection, SyncEntityType, SyncLog, SyncQueue, SyncStatus
from apps.sync.services import _norm_code
from apps.user import supervisor
from apps.user.di import get_current_user_by_token
from apps.user.models import User, UserType
from config.database import get_async_session
from config.limits import clamp_limit

router = APIRouter(
    prefix="/sales",
    tags=["Sales"],
)

returns_router = APIRouter(
    prefix="/returns",
    tags=["Returns"],
)

cashbox_router = APIRouter(
    prefix="/cashboxes",
    tags=["Cashboxes"],
)

_SALE_ROLES = [
    UserType.SUPERADMIN,
    UserType.ADMIN,
    UserType.MANAGER,
    UserType.CASHIER,
    UserType.SALESMAN,
]


def _require_sale_role(current_user: User):
    if current_user.user_type not in _SALE_ROLES:
        raise HTTPException(status_code=403, detail="Not enough permissions")


# Sotish huquqi (`users.can_sell`) faqat shu rollarga tegadi — kassada «sotuvchi» (`roleForUserType`)
SELL_GATED_TYPES = (UserType.CASHIER, UserType.SALESMAN, UserType.EXTERNAL_SELLER)
SALE_NOT_ALLOWED = "Sizda sotish huquqi o'chirilgan — sotuv qila olmaysiz (mijozni biriktirish mumkin). Administratorga murojaat qiling."


def may_sell(user: User) -> bool:
    """Kassir / sotuvchi sotuv qila oladimi (`users.can_sell`, standart HA). Boshqa rollar — doim HA."""
    if getattr(user, "user_type", None) in SELL_GATED_TYPES:
        return bool(getattr(user, "can_sell", True))
    return True


def ensure_can_sell(user: User) -> None:
    """ONLAYN sotuv yo'llari (`POST /sales/`, oshxona hisobini yopish, mijoz buyurtmasini qabul qilish): huquqi
    o'chirilgan kassir — 403 `SALE_NOT_ALLOWED`. Kassaning offline navbati (`/sync/pos`) bu yerdan o'tmaydi —
    allaqachon bo'lib o'tgan sotuv yo'qolmasin (`apps/sync/routes.py`)."""
    if not may_sell(user):
        raise HTTPException(status_code=403, detail={"code": "SALE_NOT_ALLOWED", "message": SALE_NOT_ALLOWED})


def is_main_cashier(user: User) -> bool:
    """Kassir/sotuvchi uchun qaytarish va chekni bekor qilish huquqi — `users.is_main_cashier`.
    Menejer, admin, CEO va superadmin uchun doim True."""
    if user.user_type in (UserType.CASHIER, UserType.SALESMAN):
        return bool(getattr(user, "is_main_cashier", False))
    return user.user_type in (UserType.SUPERADMIN, UserType.ADMIN, UserType.MANAGER, UserType.CEO)


MAIN_CASHIER_ONLY = "Qaytarish va chekni bekor qilish faqat asosiy kassir uchun — menejer yoki admin belgilaydi"


async def _attach_returned(session: AsyncSession, sales: list) -> None:
    """Har qatorga `returned_quantity` (qaytarish hujjatlari bo'yicha) qo'yadi — kassa qolgan
    qaytariladigan miqdorni shundan hisoblaydi. Snapshotsiz eski qatorlarga (`product_name` null)
    joriy tovar nomi/birligi bitta so'rovda to'ldiriladi — klient har qator uchun tovar so'ramaydi."""
    from apps.sale.services import returned_by_sale_product

    sales = [s for s in sales if s is not None]
    if not sales:
        return
    returned = await returned_by_sale_product(session, [s.id for s in sales])
    for sale in sales:
        for item in sale.items:
            item.returned_quantity = returned.get((sale.id, item.product_id), Decimal("0"))
    await _fill_item_names(session, [item for sale in sales for item in sale.items])
    await _attach_kitchen_fields(session, sales)


async def _attach_kitchen_fields(session: AsyncSession, sales: list) -> None:
    """Sotuvga oshxona buyurtmasi (`order_id`) va oxirgi `SALE_RECEIPT` chop ishi (`sale_receipt_job_id`) ni qo'yadi —
    o'qish uchun, bazaga yozilmaydi. 1C javobida bu maydonlar chiqmaydi (`Sale1CResponse`)."""
    from apps.kitchen.models import KitchenOrder
    from apps.kitchen.v2.models import KitchenPrintJob
    from apps.kitchen.v2.printing import DOC_RECEIPT

    ids = [s.id for s in sales if s is not None]
    if not ids:
        return
    order_rows = (await session.execute(
        select(KitchenOrder.sale_id, func.max(KitchenOrder.id))
        .where(KitchenOrder.sale_id.in_(ids)).group_by(KitchenOrder.sale_id)
    )).all()
    order_by_sale = {sid: int(oid) for sid, oid in order_rows if sid is not None}
    job_rows = (await session.execute(
        select(KitchenPrintJob.source_id, func.max(KitchenPrintJob.id))
        .where(KitchenPrintJob.document_type == DOC_RECEIPT, KitchenPrintJob.source_id.in_(ids))
        .group_by(KitchenPrintJob.source_id)
    )).all()
    job_by_sale = {sid: int(jid) for sid, jid in job_rows if sid is not None}
    for sale in sales:
        if sale is None:
            continue
        # ORM ustuni emas — faqat javob uchun (Pydantic `from_attributes` o'qiydi)
        setattr(sale, "order_id", order_by_sale.get(sale.id))
        setattr(sale, "sale_receipt_job_id", job_by_sale.get(sale.id))


async def _fill_item_names(session: AsyncSession, items: list) -> None:
    """`product_name`/`unit` bo'sh qatorlarga joriy tovar ma'lumotini qo'yadi (bitta IN so'rovi).
    Faqat javob uchun — bazaga yozilmaydi (o'qish yo'llari commit qilmaydi)."""
    missing = {item.product_id for item in items if not item.product_name or not item.unit}
    if not missing:
        return
    rows = (await session.execute(
        select(Product.id, Product.name, Product.unit).where(Product.id.in_(missing))
    )).all()
    current = {row.id: (row.name, row.unit) for row in rows}
    for item in items:
        name, unit = current.get(item.product_id, (None, None))
        # set_committed_value — ORM obyektini «o'zgargan» deb belgilamaydi, bazaga yozilmaydi
        if not item.product_name:
            set_committed_value(item, "product_name", name)
        if not item.unit:
            set_committed_value(item, "unit", unit)


# ---- Kursorli sahifalash (GET /sales/page): (sotuv vaqti, id) juftligi base64url'da ----
def _encode_cursor(sale: Sale) -> str:
    ts = sale.sold_at or sale.created_at
    raw = f"{ts.isoformat()}|{sale.id}".encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _decode_cursor(cursor: str) -> tuple[datetime, int]:
    try:
        padded = cursor.strip() + "=" * (-len(cursor.strip()) % 4)
        ts_text, sid = base64.urlsafe_b64decode(padded.encode()).decode().rsplit("|", 1)
        return datetime.fromisoformat(ts_text), int(sid)
    except Exception:  # noqa: BLE001 — har qanday buzuq kursor bitta xato
        raise HTTPException(status_code=400, detail="Cursor invalid")


def _sale_query():
    return select(Sale).options(selectinload(Sale.items), selectinload(Sale.payments))


def _debt_exists():
    """Sotuvda nasiya (DEBT) qatori bormi — 'qarzga olingan' belgisi."""
    return (
        select(Payment.id)
        .where(Payment.sale_id == Sale.id, Payment.payment_type == PaymentType.DEBT)
        .exists()
    )


def _return_query():
    return select(SaleReturn).options(
        selectinload(SaleReturn.items), selectinload(SaleReturn.payments)
    )


async def _check_cashbox_branch(session: AsyncSession, current_user: User, branch_id):
    """Kassani faqat o'z kompaniyasi filialiga biriktirish mumkin."""
    if branch_id is None or is_superadmin(current_user):
        return
    branch = await session.scalar(
        select(Branch).where(
            Branch.id == branch_id, Branch.company_id == current_user.company_id
        )
    )
    if branch is None:
        raise HTTPException(status_code=404, detail="Branch not found")


# ---------- Sales ----------
@router.post("/", response_model=SaleResponse, status_code=status.HTTP_201_CREATED)
async def create_sale(
    data: SaleCreate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    _require_sale_role(current_user)
    ensure_can_sell(current_user)
    try:
        sale, created = await create_sale_idempotent(
            session,
            data,
            cashier_id=current_user.id,
            company_id=current_user.company_id,
            cashier_branch_id=current_user.branch_id,
        )
        if created:
            await session.commit()
            await publish_negative_sale(sale)   # minusga sotilgan qatorlar — MXManager / Telegram
            await accrue_after_sale(session, sale)  # kashbek — alohida tranzaksiyada
    except IntegrityError:
        # Parallel POS so'rovi bir xil external_id bilan — mavjudini qaytaramiz
        await session.rollback()
        sale = await get_sale_by_external_id(session, data.external_id)
        if not sale:
            raise HTTPException(status_code=409, detail="Duplicate sale conflict")

    result = await session.execute(_sale_query().where(Sale.id == sale.id))
    return result.scalar_one()


# Sotuv vaqti: kassa yozgan sold_at, bo'lmasa server created_at (hisobotlar ham shunday o'qiydi)
_SALE_TS = func.coalesce(Sale.sold_at, Sale.created_at)
# Tushum hisoblanadigan holatlar — hisobotlar (sotuv nuqtalari, analitika) bilan bir xil
_SOLD = (SaleStatus.COMPLETED, SaleStatus.PARTIAL_RETURN)

_DATE_FROM_DOC = "Davr boshi (shu vaqt ham kiradi), sotuv vaqti (sold_at, bo'lmasa created_at) bo'yicha. Vaqt zonasiz — kassa vaqti."
_DATE_TO_DOC = "Davr oxiri (shu vaqt kirmaydi), sotuv vaqti bo'yicha. Vaqt zonasiz — kassa vaqti."


def _naive(value: datetime | None) -> datetime | None:
    """Vaqt zonali qiymat server vaqtiga o'tkazilib zonasiz qilinadi — sold_at zonasiz saqlanadi."""
    if value is None or value.tzinfo is None:
        return value
    return value.astimezone().replace(tzinfo=None)


def _filter_sales(query, current_user: User, *, branch_id=None, cashbox_id=None, customer_id=None,
                  sale_status=None, synced_to_1c=None, has_debt=None, cashier_id=None, mine=None,
                  date_from=None, date_to=None):
    """Sotuvlar ro'yxati va uning yig'indisi uchun bitta filtr — ikkalasi har doim bir xil cheklarni oladi."""
    query = scope_sales(query, current_user)
    # Sotuvlar oynasi (ro'yxat + jami) — FILIAL miqyosida: filialga biriktirilgan
    # foydalanuvchi faqat o'z filiali sotuvlarini va o'zi sotgan cheklarni ko'radi;
    # boshqa filiallar ma'lumoti ko'rinmaydi. SUPERADMIN — cheklanmagan; filialsiz
    # foydalanuvchi — avvalgidek kompaniya miqyosida. Chekni raqam bo'yicha topish
    # (lookup) va bitta chek operatsiyalari kompaniya miqyosida qoladi.
    if not is_superadmin(current_user) and current_user.branch_id is not None:
        query = query.where(
            (Sale.branch_id == current_user.branch_id) | (Sale.cashier_id == current_user.id)
        )
    if mine:
        query = query.where(Sale.cashier_id == current_user.id)
    elif cashier_id is not None:
        query = query.where(Sale.cashier_id == cashier_id)
    if has_debt is not None:
        query = query.where(_debt_exists() if has_debt else ~_debt_exists())
    if branch_id is not None:
        query = query.where(Sale.branch_id == branch_id)
    if cashbox_id is not None:
        query = query.where(Sale.cashbox_id == cashbox_id)
    if customer_id is not None:
        query = query.where(Sale.customer_id == customer_id)
    if sale_status is not None:
        query = query.where(Sale.status == sale_status)
    if synced_to_1c is not None:
        query = query.where(Sale.synced_to_1c == synced_to_1c)
    if date_from is not None:
        query = query.where(_SALE_TS >= _naive(date_from))
    if date_to is not None:
        query = query.where(_SALE_TS < _naive(date_to))
    return query


@router.get("/", response_model=list[SaleResponse])
async def list_sales(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    branch_id: int | None = None,
    cashbox_id: int | None = None,
    customer_id: int | None = None,
    sale_status: SaleStatus | None = None,
    synced_to_1c: bool | None = None,
    has_debt: bool | None = None,
    cashier_id: int | None = None,
    mine: bool | None = None,
    date_from: datetime | None = Query(None, description=_DATE_FROM_DOC),
    date_to: datetime | None = Query(None, description=_DATE_TO_DOC),
    skip: int = 0,
    limit: int = 100,
):
    """Sotuvlar (yangi → eski). Ro'yxat va jami **filial miqyosida**: filialga
    biriktirilgan foydalanuvchi faqat o'z filiali sotuvlarini (va o'zi sotgan
    cheklarni) ko'radi — boshqa filiallar ma'lumoti ko'rinmaydi; SUPERADMIN —
    cheklanmagan, filialsiz foydalanuvchi — kompaniya miqyosida.
    `mine=true` — faqat token egasi (kassir) sotgan cheklar; `cashier_id` —
    ma'lum bir kassirniki (kassa dasturidagi Sotuvlar oynasi: kassir avval
    o'zinikini ko'radi, asosiy kassir/menejer o'z filialidagilarni filtrlab oladi).
    `date_from` / `date_to` — davr (sotuv vaqti bo'yicha); berilmasa avvalgidek hamma davr.
    Davrning jami summasi — `GET /sales/summary` (xuddi shu filtrlar).
    Chekni raqami bo'yicha topish (`GET /sales/lookup/{n}`) bu filtrlarga bog'liq emas —
    kompaniyadagi istalgan kassa cheki topiladi."""
    limit = clamp_limit(limit)
    query = _filter_sales(
        _sale_query().order_by(Sale.id.desc()), current_user, branch_id=branch_id, cashbox_id=cashbox_id,
        customer_id=customer_id, sale_status=sale_status, synced_to_1c=synced_to_1c, has_debt=has_debt,
        cashier_id=cashier_id, mine=mine, date_from=date_from, date_to=date_to,
    )
    result = await session.execute(query.offset(skip).limit(limit))
    rows = result.scalars().all()
    await _attach_returned(session, list(rows))
    return rows


@router.get("/page", response_model=SalePage)
async def list_sales_page(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    branch_id: int | None = None,
    cashbox_id: int | None = None,
    customer_id: int | None = None,
    sale_status: SaleStatus | None = None,
    synced_to_1c: bool | None = None,
    has_debt: bool | None = None,
    cashier_id: int | None = None,
    mine: bool | None = None,
    date_from: datetime | None = Query(None, description=_DATE_FROM_DOC),
    date_to: datetime | None = Query(None, description=_DATE_TO_DOC),
    cursor: str | None = Query(None, description="Oldingi javobdagi `next_cursor` (o'zgartirmasdan); birinchi sahifa — bermang."),
    with_total: bool = Query(False, description="true — `total` (filtrga mos cheklar soni) ham hisoblanadi; qo'shimcha COUNT so'rovi."),
    limit: int = Query(50, ge=1, description="Sahifa hajmi (server chegarasi bilan kesiladi)."),
):
    """`GET /sales/` ning kursorli varianti (MX Food): xuddi shu filtrlar va ko'rinish qoidasi
    (filial miqyosi, `mine`, `cashier_id`, davr), lekin `skip` o'rniga `cursor` — ikki so'rov
    orasida yangi savdo kelsa ham takror yoki tushib qolgan chek bo'lmaydi.

    Tartib: sotuv vaqti (`sold_at`, bo'lmasa `created_at`) kamayish, teng vaqtda `id` kamayish.
    Javob: `items`, `has_more`, `next_cursor` (oxirgi sahifada null), `total` (faqat `with_total=true`),
    `limit`. Buzuq kursor — 400 CURSOR_INVALID. Eski `GET /sales/` (ro'yxat) o'zgarmagan."""
    limit = clamp_limit(limit)
    filters = dict(
        branch_id=branch_id, cashbox_id=cashbox_id, customer_id=customer_id, sale_status=sale_status,
        synced_to_1c=synced_to_1c, has_debt=has_debt, cashier_id=cashier_id, mine=mine,
        date_from=date_from, date_to=date_to,
    )
    query = _filter_sales(_sale_query(), current_user, **filters)
    if cursor:
        after_ts, after_id = _decode_cursor(cursor)
        # Keyset: kursordan «eskiroq» yozuvlar — vaqti kichik, yoki vaqti teng-u id kichik
        query = query.where(or_(_SALE_TS < after_ts, and_(_SALE_TS == after_ts, Sale.id < after_id)))
    rows = list((await session.execute(
        query.order_by(_SALE_TS.desc(), Sale.id.desc()).limit(limit + 1)
    )).scalars().all())
    has_more = len(rows) > limit
    rows = rows[:limit]
    await _attach_returned(session, rows)
    total = None
    if with_total:
        total = int(await session.scalar(_filter_sales(select(func.count(Sale.id)), current_user, **filters)) or 0)
    return {
        "items": rows,
        "has_more": has_more,
        "next_cursor": _encode_cursor(rows[-1]) if has_more and rows else None,
        "total": total,
        "limit": limit,
    }


@router.get("/summary")
async def sales_summary(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    branch_id: int | None = None,
    cashbox_id: int | None = None,
    customer_id: int | None = None,
    synced_to_1c: bool | None = None,
    has_debt: bool | None = None,
    cashier_id: int | None = None,
    mine: bool | None = None,
    date_from: datetime | None = Query(None, description=_DATE_FROM_DOC),
    date_to: datetime | None = Query(None, description=_DATE_TO_DOC),
):
    """`GET /sales/` ro'yxatining (xuddi shu filtrlar) to'liq yig'indisi — sahifalashsiz, server hisoblaydi.
    Kassa dasturidagi Sotuvlar oynasi sarlavhasi shundan oladi, ro'yxat qisqartirilgan bo'lsa ham to'g'ri.

    - `receipts` — ro'yxatdagi hamma cheklar soni (holatidan qat'i nazar);
    - `sales`, `revenue`, `debt` — tushum: faqat COMPLETED va PARTIAL_RETURN cheklar, o'chirilganlarsiz
      (Profil → «Sotuv nuqtalari va xodimlar» va analitika hisobotlari bilan bir xil qoida); `debt` — ulardagi
      nasiya (DEBT) qismi;
    - `cancelled` / `cancelled_amount` — bekor qilingan cheklar; `returned` / `returned_amount` — to'liq
      qaytarilgan cheklar (ikkalasi ham tushumga kirmaydi);
    - `by_day` — tushum kunlar bo'yicha (sotuv vaqtining sanasi), yangi kun birinchi."""
    def filtered(query):
        return _filter_sales(
            query, current_user, branch_id=branch_id, cashbox_id=cashbox_id, customer_id=customer_id,
            synced_to_1c=synced_to_1c, has_debt=has_debt, cashier_id=cashier_id, mine=mine,
            date_from=date_from, date_to=date_to,
        )

    receipts = await session.scalar(filtered(select(func.count(Sale.id))))
    live = Sale.deleted_at.is_(None)
    by_status = {
        st: (int(n or 0), Decimal(str(total or 0)))
        for st, n, total in (await session.execute(
            filtered(select(Sale.status, func.count(Sale.id), func.coalesce(func.sum(Sale.total_amount), 0)))
            .where(live).group_by(Sale.status)
        )).all()
    }
    debt = await session.scalar(
        filtered(select(func.coalesce(func.sum(Payment.amount), 0)).select_from(Payment).join(Sale, Sale.id == Payment.sale_id))
        .where(live, Sale.status.in_(_SOLD), Payment.payment_type == PaymentType.DEBT)
    )
    day = func.date(_SALE_TS)
    days = (await session.execute(
        filtered(select(day, func.count(Sale.id), func.coalesce(func.sum(Sale.total_amount), 0)))
        .where(live, Sale.status.in_(_SOLD)).group_by(day).order_by(day.desc())
    )).all()
    zero = (0, Decimal("0"))
    sold = [by_status.get(st, zero) for st in _SOLD]
    cancelled = by_status.get(SaleStatus.CANCELLED, zero)
    returned = by_status.get(SaleStatus.RETURNED, zero)
    return {
        "receipts": int(receipts or 0),
        "sales": sum(n for n, _ in sold),
        "revenue": str(sum((t for _, t in sold), Decimal("0")).quantize(Decimal("0.01"))),
        "debt": str(Decimal(str(debt or 0)).quantize(Decimal("0.01"))),
        "cancelled": cancelled[0],
        "cancelled_amount": str(cancelled[1].quantize(Decimal("0.01"))),
        "returned": returned[0],
        "returned_amount": str(returned[1].quantize(Decimal("0.01"))),
        "by_day": [
            {"date": d.isoformat(), "sales": int(n or 0), "revenue": str(Decimal(str(t or 0)).quantize(Decimal("0.01")))}
            for d, n, t in days
        ],
        "date_from": _naive(date_from),
        "date_to": _naive(date_to),
    }


@router.get("/by-external-id/{external_id}", response_model=SaleResponse)
async def get_sale_by_external(
    external_id: str,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    result = await session.execute(
        scope_sales(_sale_query().where(Sale.external_id == external_id), current_user)
    )
    sale = result.scalar_one_or_none()
    if not sale:
        raise HTTPException(status_code=404, detail="Sale not found")
    await _attach_returned(session, [sale])
    return sale


@router.get("/lookup/{number}", response_model=SaleResponse)
async def lookup_sale(
    number: str,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Chekni raqami bo'yicha topish (kassadagi «chek raqami bilan qaytarish»): TezSavdo id,
    POS bergan external_id yoki 1C hujjat raqami — qaysi biri mos kelsa. Har qatorda
    `returned_quantity` bor, shuning uchun kassa qancha qaytarish mumkinligini biladi."""
    number = number.strip()
    if not number:
        raise HTTPException(status_code=404, detail="Sale not found")
    conds = [Sale.external_id == number, Sale.onec_document_id == number]
    if number.isdigit():
        conds.append(Sale.id == int(number))
    result = await session.execute(
        scope_sales(_sale_query().where(or_(*conds)), current_user).order_by(Sale.id.desc()).limit(1)
    )
    sale = result.scalars().first()
    if not sale:
        raise HTTPException(status_code=404, detail="Sale not found")
    await _attach_returned(session, [sale])
    return sale


@router.get("/{sale_id}", response_model=SaleResponse)
async def get_sale(
    sale_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    result = await session.execute(
        scope_sales(_sale_query().where(Sale.id == sale_id), current_user)
    )
    sale = result.scalar_one_or_none()
    if not sale:
        raise HTTPException(status_code=404, detail="Sale not found")
    await _attach_returned(session, [sale])
    return sale


@router.post("/{sale_id}/cancel", response_model=SaleCancelResponse)
async def cancel_sale_endpoint(
    sale_id: int,
    data: SaleCancelRequest | None = Body(default=None),
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Sotuvni bekor qilish (storno). Sotuv o'chirilmaydi: status CANCELLED,
    tovar omborga qaytadi, mijoz qarzi yopiladi, 1C ga CANCEL boradi.

    Kassir/sotuvchi — faqat o'z sotuvini, SALE_CANCEL_WINDOW_MINUTES ichida;
    menejer/admin — kompaniyasidagi istalgan sotuvni. Qaytarish hujjati bor
    sotuv bekor qilinmaydi (400). Qayta chaqirilsa — o'zgarish yo'q,
    `already_cancelled: true`.
    """
    _require_sale_role(current_user)
    data = data or SaleCancelRequest()
    result = await session.execute(
        scope_sales(_sale_query().where(Sale.id == sale_id), current_user)
    )
    sale = result.scalar_one_or_none()
    if not sale:
        raise HTTPException(status_code=404, detail="Sale not found")
    # Oddiy kassir: avvalgidek faqat o'z cheki, 30 daqiqa ichida (xato chekni storno qilish).
    # Asosiy kassir: filialdagi istalgan chek, muddatsiz — menejer/admin kabi.
    if current_user.user_type in (UserType.CASHIER, UserType.SALESMAN) and not is_main_cashier(current_user):
        why = cashier_may_cancel(sale, current_user.id)
        if why and sale.status != SaleStatus.CANCELLED:
            raise HTTPException(status_code=403, detail=why)
    try:
        snapshot = await cancel_sale(
            session,
            sale,
            cancelled_by=current_user.username or f"user:{current_user.id}",
            reason=data.reason,
            cancelled_at=data.cancelled_at,
            onec_document_id=data.onec_document_id,
            company_id=current_user.company_id,
        )
    except SaleCancelError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not snapshot["already_cancelled"]:
        session.add(
            SyncLog(
                entity_type="SALE_CANCEL",
                entity_id=str(sale.id),
                direction=SyncDirection.TO_1C,
                status="DONE",
                message=(
                    f"{current_user.username} bekor qildi {sale.external_id}"
                    + (f": {data.reason.strip()}" if data.reason.strip() else "")
                ),
                company_id=current_user.company_id,
            )
        )
    await session.commit()
    return snapshot


#: Sotuvni o'chira oladigan rollar (egasi tasdiqlamagan — mening standartim): faqat administrator
SALE_DELETE_ROLES = (UserType.SUPERADMIN, UserType.ADMIN)


@router.post("/{sale_id}/delete", response_model=SaleDeleteResponse)
async def delete_sale_endpoint(
    sale_id: int,
    data: SaleDeleteRequest | None = Body(default=None),
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Sotuvni o'chirish — stornodan alohida amal. Bazadan hech narsa yo'qolmaydi: sotuv bekor qilinadi (tovar
    omborga qaytadi, to'lovlar va mijoz qarzi qaytariladi — `/cancel` bilan bir xil) va «O'chirilgan» deb belgilanadi
    (`removed_at`, `removed_by`, `remove_reason`); `status` CANCELLED bo'lib qoladi. 1C ga CANCEL, keyin DELETE boradi.

    Faqat ADMIN / SUPERADMIN. Avval bekor qilingan sotuvni ham o'chirish mumkin (ombor ikkinchi marta qaytmaydi).
    Qaytarish hujjati bor sotuv o'chirilmaydi (400). Qayta chaqirilsa — o'zgarish yo'q, `already_deleted: true`.
    """
    if current_user.user_type not in SALE_DELETE_ROLES:
        raise HTTPException(status_code=403, detail="Sotuvni faqat administrator o'chira oladi")
    data = data or SaleDeleteRequest()
    sale = (await session.execute(
        scope_sales(_sale_query().where(Sale.id == sale_id), current_user))).scalar_one_or_none()
    if not sale:
        raise HTTPException(status_code=404, detail="Sale not found")
    try:
        snapshot = await delete_sale(
            session, sale, deleted_by=current_user.username or f"user:{current_user.id}", reason=data.reason,
            deleted_at=data.removed_at, onec_document_id=data.onec_document_id, company_id=current_user.company_id)
    except SaleDeleteError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not snapshot["already_deleted"]:
        session.add(SyncLog(
            entity_type="SALE_DELETE", entity_id=str(sale.id), direction=SyncDirection.TO_1C, status="DONE",
            message=(f"{current_user.username} o'chirdi {sale.external_id}"
                     + (f": {data.reason.strip()}" if data.reason.strip() else "")),
            company_id=current_user.company_id))
    await session.commit()
    return snapshot


@router.patch("/{sale_id}", response_model=SaleUpdateResponse)
async def update_sale_endpoint(
    sale_id: int,
    data: SaleUpdateRequest,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Sotuvni tahrirlash. Faqat yuborilgan maydonlar o'zgaradi; items/payments
    berilsa to'liq almashadi (farq qoldiq va qarzga qo'llanadi). Oldingi holat
    sale_revisions da saqlanadi (GET /sales/{id}/history). 1C ga UPDATE boradi.

    Kassir/sotuvchi — faqat o'z sotuvini, SALE_CANCEL_WINDOW_MINUTES ichida;
    menejer/admin — istalganini. Bekor qilingan yoki qaytarish hujjati bor
    sotuv tahrirlanmaydi. `revision` berilsa joriy versiya bilan solishtiriladi.
    """
    _require_sale_role(current_user)
    result = await session.execute(
        scope_sales(_sale_query().where(Sale.id == sale_id), current_user)
    )
    sale = result.scalar_one_or_none()
    if not sale:
        raise HTTPException(status_code=404, detail="Sale not found")
    if current_user.user_type in (UserType.CASHIER, UserType.SALESMAN):
        why = cashier_may_edit(sale, current_user.id)
        if why:
            raise HTTPException(status_code=403, detail=why)
    changes = data.model_dump(exclude_unset=True, exclude={"reason", "revision"})
    try:
        snapshot = await update_sale(
            session, sale, changes,
            changed_by=current_user.username or f"user:{current_user.id}",
            source="api", reason=data.reason, expected_revision=data.revision,
            company_id=current_user.company_id,
        )
    except SaleUpdateError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not snapshot["no_change"]:
        session.add(
            SyncLog(
                entity_type="SALE_UPDATE",
                entity_id=str(sale.id),
                direction=SyncDirection.TO_1C,
                status="DONE",
                message=(f"{current_user.username} tahrirladi {sale.external_id} → rev {snapshot['revision']}: "
                         + ", ".join(snapshot["changed"])
                         + (f" ({data.reason.strip()})" if data.reason.strip() else "")),
                company_id=current_user.company_id,
            )
        )
    await session.commit()
    return snapshot


@router.get("/{sale_id}/history", response_model=list[SaleRevisionResponse])
async def sale_history(
    sale_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Sotuvning tahrir tarixi: har versiya uchun kim, qachon, nega, nima o'zgargani
    va oldingi/keyingi to'liq holat. Eng eskisi birinchi."""
    allowed = (await session.execute(
        scope_sales(select(Sale.id).where(Sale.id == sale_id), current_user)
    )).first()
    if not allowed:
        raise HTTPException(status_code=404, detail="Sale not found")
    rows = (await session.execute(
        select(SaleRevision).where(SaleRevision.sale_id == sale_id).order_by(SaleRevision.revision)
    )).scalars().all()
    return rows


# ---------- Returns ----------
@returns_router.post("/", response_model=ReturnResponse, status_code=status.HTTP_201_CREATED)
async def create_return(
    data: ReturnCreate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    x_supervisor_grant: Optional[str] = Header(None, alias="X-Supervisor-Grant"),
):
    """Qaytarish. Asosiy kassir va rahbarlar o'zi; oddiy kassir — bir martalik rahbar tasdig'i bilan
    (`supervisor_grant` maydoni yoki `X-Supervisor-Grant`: verify-supervisor `action: "return"`)."""
    _require_sale_role(current_user)
    approval = None
    if not is_main_cashier(current_user):
        grant = data.supervisor_grant or x_supervisor_grant
        if not grant:
            raise HTTPException(status_code=403, detail=MAIN_CASHIER_ONLY)
        approval = supervisor.read_grant(grant, actions=(supervisor.ACTION_RETURN,), legacy=False)
    try:
        sale_return, created = await create_return_idempotent(
            session,
            data,
            cashier_id=current_user.id,
            company_id=current_user.company_id,
            approval=approval,
        )
        if created:
            await session.commit()
    except IntegrityError:
        await session.rollback()
        result = await session.execute(
            _return_query().where(SaleReturn.external_id == data.external_id)
        )
        sale_return = result.scalar_one_or_none()
        if not sale_return:
            raise HTTPException(status_code=409, detail="Duplicate return conflict")

    result = await session.execute(_return_query().where(SaleReturn.id == sale_return.id))
    return result.scalar_one()


async def _mark_returns_pulled(session: AsyncSession, rows: list, current_user: User) -> None:
    """1C `synced_to_1c=false` bilan tortib olgan qaytarishlar shu zahoti sinxronlangan deb
    belgilanadi (pull rejimi, sotuvlardagi kabi): `synced_to_1c = true`, navbatdagi PENDING
    yozuvlari DONE (worker yana yubormasin), jurnalga bitta RETURN_PULL qatori. Javobda esa
    tortib olingan holat (false) qaytadi — 1C uchun «yangi» belgisi."""
    ids = [r.id for r in rows]
    if not ids:
        return
    await session.execute(update(SaleReturn).where(SaleReturn.id.in_(ids)).values(synced_to_1c=True))
    queued = await session.execute(
        update(SyncQueue)
        .where(
            SyncQueue.entity_type == SyncEntityType.RETURN,
            SyncQueue.entity_id.in_(ids),
            SyncQueue.status == SyncStatus.PENDING,
        )
        .values(status=SyncStatus.DONE, error="1C tortib oldi (returns)", processed_at=datetime.now())
    )
    session.add(SyncLog(
        entity_type="RETURN_PULL",
        entity_id=str(current_user.branch_id) if current_user.branch_id is not None else "all",
        direction=SyncDirection.TO_1C,
        status="DONE",
        message=(
            f"1C tortib oldi ({current_user.username}): {len(ids)} qaytarish → synced_to_1c=true; "
            f"navbat: {queued.rowcount} yozuv DONE"
        ),
        company_id=current_user.company_id,
    ))
    await session.commit()


@returns_router.get("/", response_model=list[ReturnResponse])
async def list_returns(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    sale_id: int | None = None,
    synced_to_1c: bool | None = Query(None, description="`false` — 1C hali olmagan qaytarishlar; `true` — olinganlar; berilmasa hammasi."),
    mark_synced: bool = Query(
        default=True,
        description="`synced_to_1c=false` bilan tortib olinganlar shu zahoti sinxronlangan deb belgilansin "
        "(keyingi so'rovda chiqmaydi, B navbatidagi yozuvlari DONE). `false` — faqat ko'rish, belgi o'zgarmaydi.",
    ),
    skip: int = 0,
    limit: int = 100,
):
    """Qaytarishlar ro'yxati (yangisi birinchi). `synced_to_1c=false` bilan so'ralsa — 1C hali
    olmaganlari; javobdan keyin avtomatik `synced_to_1c=true` (mark_synced=false bo'lmasa) —
    sotuvlar (`GET /sales/`) va filial (`GET /branch-data/{kod}/returns`) bilan bir xil pull rejimi.
    Filtrsiz — avvalgidek hammasi; `sale_id` — bitta sotuvning qaytarishlari."""
    limit = clamp_limit(limit)
    query = scope_returns(_return_query().order_by(SaleReturn.id.desc()), current_user)
    if sale_id is not None:
        query = query.where(SaleReturn.sale_id == sale_id)
    if synced_to_1c is not None:
        query = query.where(SaleReturn.synced_to_1c == synced_to_1c)
    result = await session.execute(query.offset(skip).limit(limit))
    rows = result.scalars().all()
    if synced_to_1c is False and mark_synced and rows:
        # Serialize first: the response must carry the pulled state (false).
        payload = [ReturnResponse.model_validate(r, from_attributes=True) for r in rows]
        await _mark_returns_pulled(session, list(rows), current_user)
        return payload
    return rows


@returns_router.get("/{return_id}", response_model=ReturnResponse)
async def get_return(
    return_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    result = await session.execute(
        scope_returns(_return_query().where(SaleReturn.id == return_id), current_user)
    )
    sale_return = result.scalar_one_or_none()
    if not sale_return:
        raise HTTPException(status_code=404, detail="Return not found")
    return sale_return


@returns_router.post("/{return_id}/cancel", response_model=ReturnCancelResponse)
async def cancel_return_endpoint(
    return_id: int,
    data: ReturnCancelRequest | None = Body(default=None),
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    x_supervisor_grant: Optional[str] = Header(None, alias="X-Supervisor-Grant"),
):
    """Qaytarishni bekor qilish (storno) — adashib qaytarilgan chek uchun. Qaytarish o'chirilmaydi:
    status CANCELLED, tovar ombordan qayta chiqadi, mijozning qaytarishda yopilgan qarzi tiklanadi,
    pul bilan qaytarilgan qismni kassir mijozdan qaytarib oladi (`reclaimed_payments`), 1C ga
    RETURN/CANCEL boradi. Sotuv holati qayta hisoblanadi (faol qaytarish qolmasa COMPLETED).

    Huquq — qaytarish yaratishdagi kabi: asosiy kassir va rahbarlar o'zi; oddiy kassir — bir martalik
    rahbar tasdig'i bilan (`supervisor_grant` / `X-Supervisor-Grant`, `action: "return"`). Fiskal cheki
    chiqarilgan (DONE) qaytarish bekor qilinmaydi (400). Qayta chaqirilsa — `already_cancelled: true`.
    """
    _require_sale_role(current_user)
    data = data or ReturnCancelRequest()
    approval = None
    if not is_main_cashier(current_user):
        grant = data.supervisor_grant or x_supervisor_grant
        if not grant:
            raise HTTPException(status_code=403, detail=MAIN_CASHIER_ONLY)
        approval = supervisor.read_grant(grant, actions=(supervisor.ACTION_RETURN,), legacy=False)
    result = await session.execute(
        scope_returns(_return_query().where(SaleReturn.id == return_id), current_user)
    )
    sale_return = result.scalar_one_or_none()
    if not sale_return:
        raise HTTPException(status_code=404, detail="Return not found")
    try:
        snapshot = await cancel_return(
            session,
            sale_return,
            cancelled_by=current_user.username or f"user:{current_user.id}",
            reason=data.reason,
            cancelled_at=data.cancelled_at,
            onec_document_id=data.onec_document_id,
            company_id=current_user.company_id,
        )
    except ReturnCancelError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not snapshot["already_cancelled"]:
        if approval is not None:
            await supervisor.use_grant(session, approval, cashier_id=current_user.id,
                                       used_for=f"return_cancel:{sale_return.external_id}")
        session.add(
            SyncLog(
                entity_type="RETURN_CANCEL",
                entity_id=str(sale_return.id),
                direction=SyncDirection.TO_1C,
                status="DONE",
                message=(
                    f"{current_user.username} qaytarishni bekor qildi {sale_return.external_id}"
                    + (f": {data.reason.strip()}" if data.reason.strip() else "")
                ),
                company_id=current_user.company_id,
            )
        )
    await session.commit()
    return snapshot


# ---------- Cashboxes ----------
@cashbox_router.post("/", response_model=CashboxResponse, status_code=status.HTTP_201_CREATED)
async def create_cashbox(
    data: CashboxCreate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    if current_user.user_type not in [UserType.SUPERADMIN, UserType.ADMIN, UserType.MANAGER]:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    payload = data.model_dump()
    await _check_cashbox_branch(session, current_user, payload.get("branch_id"))
    cashbox = Cashbox(**payload)
    session.add(cashbox)
    await session.commit()
    await session.refresh(cashbox)
    return cashbox


@cashbox_router.get("/", response_model=list[CashboxResponse])
async def list_cashboxes(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    branch_id: int | None = None,
    is_active: bool | None = None,
    skip: int = 0,
    limit: int = 100,
):
    limit = clamp_limit(limit)
    query = scope_by_branch(
        select(Cashbox).where(Cashbox.deleted_at.is_(None)), Cashbox, current_user
    )
    if branch_id is not None:
        query = query.where(Cashbox.branch_id == branch_id)
    if is_active is not None:
        query = query.where(Cashbox.is_active == is_active)
    # Belgilangan o'rin, teng bo'lsa id — kassa dasturi shu tartibda ko'rsatadi
    result = await session.execute(
        query.order_by(Cashbox.sort_order, Cashbox.id).offset(skip).limit(limit)
    )
    return result.scalars().all()


_CASHBOX_REPORT_TYPES = ("CASH", "CARD", "TRANSFER", "BONUS", "DEBT", "OTHER")


@cashbox_router.get("/report")
async def cashbox_report(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    cashbox_id: int | None = None,
    cashbox_external_id: str | None = Query(None, description="Kassa 1C kodi (masalan ?cashbox_external_id=K-01)."),
    branch_id: int | None = None,
    date_from: datetime | None = Query(None, description="Boshlanish vaqti (ISO 8601)."),
    date_to: datetime | None = Query(None, description="Tugash vaqti (ISO 8601)."),
    group_by: str = Query("period", pattern="^(period|day)$"),
):
    """Kassalar bo'yicha hisobot: davr ichida har kassaga tushgan pullar
    (to'lov turlari bo'yicha alohida), cheklar va qaytarishlar soni.

    `group_by=day` — kunlik qatorlar, `group_by=period` (standart) — butun
    davr bitta qator. `total_amount` — qaytarishlar ayrilgan sof aylanma.
    1C uchun: `?cashbox_external_id=K-01&date_from=…&date_to=…`.
    Ko'rinish: token egasining filial/kompaniya kassalari (scope_by_branch)."""
    if date_from and date_to and date_from > date_to:
        raise HTTPException(status_code=400, detail="date_from date_to dan keyin")

    visible = scope_by_branch(
        select(Cashbox).where(Cashbox.deleted_at.is_(None)), Cashbox, current_user
    )
    if branch_id is not None:
        visible = visible.where(Cashbox.branch_id == branch_id)
    if cashbox_id is not None:
        visible = visible.where(Cashbox.id == cashbox_id)
    code = _norm_code(cashbox_external_id) if cashbox_external_id else None
    if code is not None:
        visible = visible.where(Cashbox.external_id == code)
    boxes = (await session.execute(visible.order_by(Cashbox.id))).scalars().all()
    if code is not None and not boxes:
        raise HTTPException(status_code=404, detail=f"Kassa topilmadi: {code}")
    ids = [b.id for b in boxes]
    if not ids:
        return []

    sale_cond = [
        Payment.cashbox_id.in_(ids),
        Payment.status == PaymentStatus.COMPLETED,
        Sale.status != SaleStatus.CANCELLED,
    ]
    ret_cond = [
        ReturnPayment.cashbox_id.in_(ids),
        ReturnPayment.status == PaymentStatus.COMPLETED,
        SaleReturn.status != RETURN_STATUS_CANCELLED,
    ]
    if date_from:
        sale_cond.append(Sale.sold_at >= date_from)
        ret_cond.append(SaleReturn.returned_at >= date_from)
    if date_to:
        sale_cond.append(Sale.sold_at <= date_to)
        ret_cond.append(SaleReturn.returned_at <= date_to)

    day = cast(Sale.sold_at, Date)
    # Sotuv tomoni: to'lov summalari (kassa + kun + tur bo'yicha)
    sale_rows = (await session.execute(
        select(
            Payment.cashbox_id,
            day.label("day"),
            Payment.payment_type,
            func.sum(Payment.amount),
        )
        .join(Sale, Sale.id == Payment.sale_id)
        .where(*sale_cond)
        .group_by(Payment.cashbox_id, day, Payment.payment_type)
    )).all()
    # Cheklar soni — to'lov turlariga bo'linmasdan
    sale_counts = (await session.execute(
        select(
            Payment.cashbox_id,
            day.label("day"),
            func.count(func.distinct(Payment.sale_id)),
        )
        .join(Sale, Sale.id == Payment.sale_id)
        .where(*sale_cond)
        .group_by(Payment.cashbox_id, day)
    )).all()
    # Qaytarish tomoni
    ret_rows = (await session.execute(
        select(
            ReturnPayment.cashbox_id,
            cast(SaleReturn.returned_at, Date).label("day"),
            ReturnPayment.payment_type,
            func.sum(ReturnPayment.amount),
        )
        .join(SaleReturn, SaleReturn.id == ReturnPayment.return_id)
        .where(*ret_cond)
        .group_by(ReturnPayment.cashbox_id, cast(SaleReturn.returned_at, Date), ReturnPayment.payment_type)
    )).all()
    ret_counts = (await session.execute(
        select(
            ReturnPayment.cashbox_id,
            cast(SaleReturn.returned_at, Date).label("day"),
            func.count(func.distinct(ReturnPayment.return_id)),
        )
        .join(SaleReturn, SaleReturn.id == ReturnPayment.return_id)
        .where(*ret_cond)
        .group_by(ReturnPayment.cashbox_id, cast(SaleReturn.returned_at, Date))
    )).all()

    def empty() -> dict:
        return {"sales_count": 0, "returns_count": 0,
                "total_amount": Decimal("0"), **{t.lower(): Decimal("0") for t in _CASHBOX_REPORT_TYPES}}

    by_key: dict[tuple, dict] = {}
    for cb_id, d, ptype, total in sale_rows:
        key = (cb_id, d if group_by == "day" else None)
        row = by_key.setdefault(key, empty())
        row["total_amount"] += Decimal(total or 0)
        t = str(getattr(ptype, "value", ptype)).lower()
        if t in row:
            row[t] += Decimal(total or 0)
    for cb_id, d, cnt in sale_counts:
        key = (cb_id, d if group_by == "day" else None)
        by_key.setdefault(key, empty())["sales_count"] += int(cnt or 0)
    for cb_id, d, ptype, total in ret_rows:
        key = (cb_id, d if group_by == "day" else None)
        row = by_key.setdefault(key, empty())
        row["total_amount"] -= Decimal(total or 0)
        t = str(getattr(ptype, "value", ptype)).lower()
        if t in row:
            row[t] -= Decimal(total or 0)
    for cb_id, d, cnt in ret_counts:
        key = (cb_id, d if group_by == "day" else None)
        by_key.setdefault(key, empty())["returns_count"] += int(cnt or 0)

    names = {b.id: b for b in boxes}
    branch_ext = {b.id: b.external_id for b in (await session.execute(
        select(Branch.id, Branch.external_id).where(Branch.id.in_({b.branch_id for b in boxes if b.branch_id}))
    )).all()}
    out = []
    for (cb_id, d), row in sorted(by_key.items(), key=lambda kv: (kv[0][0], kv[0][1] is not None, kv[0][1] or "")):
        box = names[cb_id]
        item = {
            "cashbox_id": cb_id,
            "cashbox_external_id": box.external_id,
            "cashbox_name": box.name,
            "branch_id": box.branch_id,
            "branch_external_id": branch_ext.get(box.branch_id) if box.branch_id else None,
        }
        if d is not None:
            item["date"] = d.isoformat()
        item.update({
            "sales_count": row["sales_count"],
            "returns_count": row["returns_count"],
            "total_amount": float(row["total_amount"]),
            **{t.lower(): float(row[t.lower()]) for t in _CASHBOX_REPORT_TYPES},
        })
        out.append(item)
    return out


@cashbox_router.post("/reorder", response_model=list[CashboxResponse])
async def reorder_cashboxes(
    data: CashboxReorder,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Kassalarni berilgan tartibda joylash: ids[0] — birinchi o'rin. Ro'yxatda
    yo'q, lekin ko'rinadigan kassalar avvalgi tartibda oxiriga qo'shiladi.
    Huquq: SUPERADMIN, ADMIN, MANAGER (menejer o'z filiali kassalarini)."""
    if current_user.user_type not in [UserType.SUPERADMIN, UserType.ADMIN, UserType.MANAGER]:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    visible = (await session.execute(
        scope_by_branch(select(Cashbox).where(Cashbox.deleted_at.is_(None)), Cashbox, current_user)
        .order_by(Cashbox.sort_order, Cashbox.id)
    )).scalars().all()
    by_id = {c.id: c for c in visible}
    unknown = sorted({i for i in data.ids if i not in by_id})
    if unknown:
        raise HTTPException(status_code=400, detail=f"Cashboxes not found: {unknown}")
    ordered: list[Cashbox] = []
    seen: set[int] = set()
    for cid in data.ids:
        if cid not in seen:
            seen.add(cid)
            ordered.append(by_id[cid])
    ordered.extend(c for c in visible if c.id not in seen)
    for position, cashbox in enumerate(ordered):
        cashbox.sort_order = position
    await session.commit()
    for cashbox in ordered:
        await session.refresh(cashbox)
    return ordered


@cashbox_router.put("/{cashbox_id}", response_model=CashboxResponse)
async def update_cashbox(
    cashbox_id: int,
    data: CashboxUpdate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    if current_user.user_type not in [UserType.SUPERADMIN, UserType.ADMIN, UserType.MANAGER]:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    result = await session.execute(
        scope_by_branch(select(Cashbox).where(Cashbox.id == cashbox_id), Cashbox, current_user)
    )
    cashbox = result.scalar_one_or_none()
    if not cashbox:
        raise HTTPException(status_code=404, detail="Cashbox not found")
    payload = data.model_dump(exclude_unset=True)
    if "branch_id" in payload:
        await _check_cashbox_branch(session, current_user, payload["branch_id"])
    for field, value in payload.items():
        setattr(cashbox, field, value)
    await session.commit()
    await session.refresh(cashbox)
    return cashbox


@cashbox_router.delete("/{cashbox_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_cashbox(
    cashbox_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    if current_user.user_type != UserType.SUPERADMIN:
        raise HTTPException(status_code=403, detail="Only superadmin can delete cashboxes")
    result = await session.execute(select(Cashbox).where(Cashbox.id == cashbox_id))
    cashbox = result.scalar_one_or_none()
    if not cashbox:
        raise HTTPException(status_code=404, detail="Cashbox not found")
    cashbox.deleted_at = datetime.now()
    await session.commit()
