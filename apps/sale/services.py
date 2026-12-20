from typing import Any
import json
import logging
import os
from datetime import datetime, timedelta
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from apps.branch.models import Branch
from apps.cashback import payment as bonus_pay
from apps.customer import debt_due
from apps.customer.models import Customer, CustomerTransaction, CustomerTransactionType
from apps.customer.services import apply_customer_balance
from apps.fiscal.models import FiscalReceipt, FiscalReceiptStatus
from apps.marking.models import MarkingCode, MarkingCodeStatus
from apps.product.models import Product
from apps.station.models import PosStation
from apps.sale.models import (
    Cashbox,
    FiscalStatus,
    Payment,
    PaymentStatus,
    PaymentType,
    RETURN_STATUS_CANCELLED,
    ReturnPayment,
    Sale,
    SaleItem,
    SaleReturn,
    SaleReturnItem,
    SaleRevision,
    SaleStatus,
)
from apps.sale import currency as sale_currency
from apps.sale.schemas import ReturnCreate, SaleCreate
from apps.sync.models import SyncEntityType, SyncOperation, SyncQueue, SyncStatus
from apps.user import supervisor
from apps.user.models import UserWarehouse
from apps.warehouse.models import MovementType, Stock, Warehouse
from apps.sync import gate
from apps.warehouse.services import apply_stock_change
from apps.product import bundles as product_bundles

FISCAL_ENABLED = os.getenv("FISCAL_ENABLED", "false").lower() in ("1", "true", "yes")

log = logging.getLogger("sale")

# Kassir o'z sotuvini shu muddat ichida bekor qila oladi (daqiqa);
# menejer/admin uchun cheklov yo'q
SALE_CANCEL_WINDOW_MINUTES = int(os.getenv("SALE_CANCEL_WINDOW_MINUTES", "30"))
CANCELLED_BY_1C = "1C"


def _sale_query():
    return select(Sale).options(
        selectinload(Sale.items), selectinload(Sale.payments)
    )


def _return_query():
    return select(SaleReturn).options(
        selectinload(SaleReturn.items), selectinload(SaleReturn.payments)
    )


async def _branch_fiscal_configured(session: AsyncSession, branch_id: int | None) -> bool:
    """Filialda fiskal modul sozlanganmi — manzil va token to'ldirilgan bo'lsa."""
    if branch_id is None:
        return False
    row = (await session.execute(
        select(Branch.fiscal_base_url, Branch.fiscal_token).where(Branch.id == branch_id)
    )).first()
    return bool(row and (row[0] or "").strip() and (row[1] or "").strip())


async def get_sale_by_external_id(session: AsyncSession, external_id: str) -> Sale | None:
    result = await session.execute(
        _sale_query().where(Sale.external_id == external_id)
    )
    return result.scalar_one_or_none()


async def _warehouse_external_id(
    session: AsyncSession, warehouse_id: int | None
) -> str | None:
    if warehouse_id is None:
        return None
    result = await session.execute(
        select(Warehouse.external_id).where(Warehouse.id == warehouse_id)
    )
    row = result.first()
    return row[0] if row else None


async def _cashier_ref(
    session: AsyncSession, cashier_id: int | None
) -> tuple[int | None, str | None]:
    """Sotuvchining 1C kodi va ismi — 1C hujjatda kim sotganini ko'rsatishi uchun."""
    if cashier_id is None:
        return None, None
    from apps.user.models import User

    row = (await session.execute(
        select(User.user_1c_id, User.first_name, User.last_name, User.username)
        .where(User.id == cashier_id)
    )).first()
    if row is None:
        return None, None
    one_c, first, last, username = row
    name = " ".join(p for p in (first, last) if p and p.strip()).strip()
    return one_c, (name or username)


async def _branch_external_id(
    session: AsyncSession, branch_id: int | None
) -> str | None:
    if branch_id is None:
        return None
    result = await session.execute(
        select(Branch.external_id).where(Branch.id == branch_id)
    )
    row = result.first()
    return row[0] if row else None


async def _cashbox_external_id(
    session: AsyncSession, cashbox_id: int | None
) -> str | None:
    if cashbox_id is None:
        return None
    result = await session.execute(
        select(Cashbox.external_id).where(Cashbox.id == cashbox_id)
    )
    row = result.first()
    return row[0] if row else None


async def _cashbox_code_map(
    session: AsyncSession, cashbox_ids: set[int]
) -> dict[int, str | None]:
    """Kassa id -> 1C kodi (bitta so'rovda). Mavjud bo'lmaganlar tushmaydi."""
    if not cashbox_ids:
        return {}
    result = await session.execute(
        select(Cashbox.id, Cashbox.external_id).where(Cashbox.id.in_(cashbox_ids))
    )
    return {row[0]: row[1] for row in result.all()}


async def _check_cashbox_branch(
    session: AsyncSession,
    cashbox_ids: set[int],
    branch_id: int | None,
    what: str = "sale",
) -> None:
    """Qo'riqchi: kassa hujjat filialiga tegishli bo'lishi shart.

    Kassir filialiga tegishli bo'lmagan kassa (masalan, Oqtepa kassiri
    Асосий filialning «Naqd pul» kassasi bilan) kelgan sotuv/qaytarish
    400 bilan rad etiladi — pul boshqa filial kassasiga tushib qolmasin.
    Filialsiz (kompaniya darajasidagi, branch_id NULL) kassa hamma filial
    uchun ochiq. Hujjat filiali noma'lum bo'lsa tekshirib bo'lmaydi.
    """
    if branch_id is None or not cashbox_ids:
        return
    rows = (await session.execute(
        select(Cashbox.id, Cashbox.name, Cashbox.branch_id).where(Cashbox.id.in_(cashbox_ids))
    )).all()
    foreign = [(cid, name, b) for cid, name, b in rows if b is not None and b != branch_id]
    if not foreign:
        return
    wanted_ids = {branch_id, *[b for _, _, b in foreign]}
    branches = {
        r[0]: (r[1], r[2]) for r in (await session.execute(
            select(Branch.id, Branch.name, Branch.external_id).where(Branch.id.in_(wanted_ids))
        )).all()
    }

    def _label(bid: int) -> str:
        name, ext = branches.get(bid, (None, None))
        return f"{ext or bid} ({name})" if name else str(bid)

    problems = "; ".join(
        f"cashbox {cid} ({name}) belongs to branch {_label(b)}" for cid, name, b in foreign
    )
    raise HTTPException(
        status_code=400,
        detail=f"{problems}, but the {what} is for branch {_label(branch_id)}. "
               f"Use a cashbox of the {what}'s own branch.",
    )


async def _resolve_sale_context(
    session: AsyncSession,
    data_branch_id: int | None,
    data_warehouse_id: int | None,
    cashier_branch_id: int | None,
    company_id: int | None,
    cashier_id: int | None = None,
) -> tuple[int | None, int | None]:
    """POS filial/omborni yubormagan bo'lsa — xavfsiz avtomatik bog'lash.

    Qoidalar:
    - POS aniq yuborgan qiymat HAR DOIM ustun (fallback faqat bo'sh maydonga);
    - filial: kassir tokenidagi filial;
    - ombor: avval kassirga biriktirilgan omborlar (user_warehouses): «asosiy»
      belgilangani, bo'lmasa bittagina biriktirilgani; keyin — taxmin
      qilinmaydi: faqat nomzod YAGONA bo'lsa olinadi (avval filial omborlari,
      filial bo'lmasa kompaniya omborlari).
    """
    branch_id = data_branch_id if data_branch_id is not None else cashier_branch_id

    warehouse_id = data_warehouse_id
    if warehouse_id is None and cashier_id is not None:
        aw_query = (
            select(UserWarehouse.warehouse_id, UserWarehouse.is_default)
            .join(Warehouse, Warehouse.id == UserWarehouse.warehouse_id)
            .where(UserWarehouse.user_id == cashier_id, Warehouse.deleted_at.is_(None))
            .order_by(UserWarehouse.is_default.desc(), UserWarehouse.id)
        )
        if branch_id is not None:
            aw_query = aw_query.where(Warehouse.branch_id == branch_id)
        assigned = (await session.execute(aw_query)).all()
        defaults = [r[0] for r in assigned if r[1]]
        if defaults:
            warehouse_id = defaults[0]
        elif len(assigned) == 1:
            warehouse_id = assigned[0][0]
    if warehouse_id is None:
        candidates: list[int] = []
        if branch_id is not None:
            candidates = [
                r[0] for r in (await session.execute(
                    select(Warehouse.id).where(
                        Warehouse.branch_id == branch_id,
                        Warehouse.deleted_at.is_(None),
                    ).limit(2)
                )).all()
            ]
        if not candidates and company_id is not None:
            candidates = [
                r[0] for r in (await session.execute(
                    select(Warehouse.id).where(
                        Warehouse.company_id == company_id,
                        Warehouse.deleted_at.is_(None),
                    ).limit(2)
                )).all()
            ]
        if len(candidates) == 1:
            warehouse_id = candidates[0]

    return branch_id, warehouse_id


async def _product_external_ids(
    session: AsyncSession, product_ids: set[int]
) -> dict[int, str | None]:
    if not product_ids:
        return {}
    result = await session.execute(
        select(Product.id, Product.external_id).where(Product.id.in_(product_ids))
    )
    return {row[0]: row[1] for row in result.all()}


def _leaves_debt(data: SaleCreate) -> bool:
    """Sotuvdan mijozga qarz qoladimi: mijozli va DEBT bo'lmagan to'lovlar jamidan kam."""
    if data.customer_id is None:
        return False
    paid = sum((p.amount for p in data.payments if p.payment_type != PaymentType.DEBT), Decimal("0"))
    return paid < data.total_amount


def _sale_payload_for_1c(
    sale: Sale,
    data: SaleCreate,
    product_ext: dict[int, str | None],
    customer_external_id: str | None,
    warehouse_external_id: str | None,
    cashbox_external_id: str | None,
    branch_external_id: str | None,
    cashbox_codes: dict[int, str | None],
    cashier_1c_id: int | None,
    cashier_name: str | None,
    sale_money: "sale_currency.SaleMoney | None" = None,
    bundle_snaps: dict[int, dict] | None = None,
) -> str:
    # 1C o'z katalogiga moslashtirishi uchun ichki id bilan birga
    # external_id (1C identifikatorlari) ham yuboriladi
    # Valyuta (docs/MULTI_CURRENCY.md): maydonlar FAQAT valyuta ishlatilgan sotuvda qo'shiladi — oddiy (so'mdagi)
    # sotuvning payload'i aynan avvalgidek qoladi. To'lov qatorlari ham o'sha: so'mdagi sotuvda `rows` = payments.
    sale_money = sale_money or sale_currency.resolve_sale(data)
    with_currency = sale_money.involved
    # To'plam (apps/product/bundles.py): `is_bundle` + `bundle_items` FAQAT to'plam qatorida — oddiy qator avvalgidek
    bundle_snaps = bundle_snaps or {}
    return json.dumps(
        {
            "external_id": sale.external_id,
            "branch_id": sale.branch_id,
            "branch_external_id": branch_external_id,
            "warehouse_id": sale.warehouse_id,
            "warehouse_external_id": warehouse_external_id,
            "cashbox_id": sale.cashbox_id,
            "cashbox_external_id": cashbox_external_id,
            "cashier_id": sale.cashier_id,
            "cashier_1c_id": cashier_1c_id,
            "cashier_name": cashier_name,
            "customer_id": sale.customer_id,
            "customer_external_id": customer_external_id,
            "total_amount": str(sale.total_amount),
            "discount_amount": str(sale.discount_amount),
            "promo_discount": str(getattr(sale, "promo_discount", None) or Decimal("0")),
            "sold_at": sale.sold_at.isoformat() if sale.sold_at else None,
            "items": [
                {
                    "product_id": item.product_id,
                    "product_external_id": product_ext.get(item.product_id),
                    "quantity": str(item.quantity),
                    "price": str(item.price),
                    "discount": str(item.discount),
                    "amount": str(item.amount),
                    # aksiya (bo'lsa): qaysi aksiya, chekdagi matni, discount ning aksiya qismi
                    "promotion_id": getattr(item, "promotion_id", None),
                    "promotion_name": getattr(item, "promotion_name", None) or None,
                    "promo_discount": str(getattr(item, "promo_discount", None) or Decimal("0")),
                    **sale_currency.item_1c_extra(item, sale_money),
                    **product_bundles.for_1c(bundle_snaps.get(index), item.quantity),
                }
                for index, item in enumerate(data.items)
            ],
            "payments": [
                {
                    "payment_type": p.payment_type.value,
                    "amount": str(p.amount),
                    # BONUS — mijoz bonus balansidan, pul emas: kassasiz
                    "cashbox_id": None if p.payment_type == PaymentType.BONUS else (p.cashbox_id or sale.cashbox_id),
                    "cashbox_external_id": None if p.payment_type == PaymentType.BONUS else cashbox_codes.get(
                        p.cashbox_id or sale.cashbox_id
                    ),
                    # valyuta, kurs, o'z valyutasidagi summa; `is_change` — boshqa valyutada berilgan qaytim (manfiy)
                    **({**p.for_1c(), "is_change": p.is_change} if with_currency else {}),
                }
                for p in sale_money.rows
            ],
            # Bonus bilan to'langan qism (payments[] dagi BONUS yig'indisi) — 1C qulay o'qisin
            "bonus_paid": str(bonus_pay.bonus_total(data.payments)),
            "marking_codes": data.marking_codes,
            # Qarz muddati va kassir izohi — faqat bor bo'lsa (ularsiz sotuvning payload'i avvalgidek)
            **({"debt_due_date": sale.debt_due_date.isoformat()} if getattr(sale, "debt_due_date", None) else {}),
            **({"comment": sale.comment} if getattr(sale, "comment", None) else {}),
            # Valyuta: `currency`, `currency_rate`, valyutadagi sotuvda `total_amount_cur` — faqat valyuta ishlatilganda
            **sale_currency.sale_1c_extra(sale_money),
        },
        ensure_ascii=False,
    )


async def create_sale_idempotent(
    session: AsyncSession,
    data: SaleCreate,
    cashier_id: int | None,
    company_id: int | None,
    cashier_branch_id: int | None = None,
    *,
    apply_stock: bool = True,
    enqueue_sync: bool = True,
    require_fiscal: bool | None = None,
    emit_negative_event: bool = True,
    origin: str = "POS",
) -> tuple[Sale, bool]:
    """Sotuvni idempotent yaratadi. external_id avval qabul qilingan bo'lsa,
    mavjud sotuvni qaytaradi (TZ 16-bo'lim: dublikatdan himoya).

    POS branch_id/warehouse_id yubormagan bo'lsa — kassir filialidan
    avtomatik olinadi (_resolve_sale_context), 1C sotuvni filialga
    ajrata olishi uchun. Yuborilgan qiymat har doim ustun.

    Standart qiymatlar POS xatti-harakatini o'zgartirmaydi; faqat 1C
    importi (`SALE` entity) boshqacha sozlaydi:
    - `apply_stock=False` — qoldiqqa tegilmaydi (1C STOCK'ni alohida yuboradi);
    - `enqueue_sync=False` — 1C navbatiga qo'yilmaydi, `synced_to_1c=True`;
    - `require_fiscal=False` — fiskal chek kutilmaydi (tarixiy sotuv);
    - `emit_negative_event=False` — minusga sotish hodisasi chiqmaydi;
    - `origin="1C"` — manba belgisi: admin panelda sotuv «1C import» bo'lib
      ko'rinadi (POS sotuvda standart "POS" qoladi).

    Qaytaradi: (sale, created). Chaqiruvchi session.commit() qiladi.
    """
    existing = await get_sale_by_external_id(session, data.external_id)
    if existing:
        return existing, False

    # A DEBT line is the explicit "sell on credit" marker. Without a
    # customer there is nobody to owe it, so the payment row would be
    # recorded while no balance/transaction is opened. Reject before any
    # sale, stock or balance side effect.
    if data.customer_id is None and any(
        payment.payment_type == PaymentType.DEBT for payment in data.payments
    ):
        raise HTTPException(
            status_code=400,
            detail="DEBT payment requires customer_id",
        )
    # Valyuta (docs/MULTI_CURRENCY.md): sotuv valyutasi, kursi va saqlanadigan to'lov qatorlari (boshqa valyutadagi
    # qaytim ham). Valyuta maydonlari yuborilmagan sotuvda — UZS, 1, qatorlar aynan kelgandek. Noto'g'ri kod / kurs — 400.
    sale_money = sale_currency.resolve_sale(data)
    # BONUS qatori — mijoz bonus balansidan to'lov (apps/cashback/payment.py): mijoz shart, kompaniyada yoqilgan,
    # chekdan va foiz chegarasidan oshmasin. 1C importida bonus hisobiga tegilmaydi — 1C o'zi yuritadi.
    bonus_amount = await bonus_pay.validate(session, data, company_id) if origin != "1C" else Decimal("0")

    product_ids = {item.product_id for item in data.items}
    # Sotuvda tekshirish uchun kerakli meta bitta so'rovda olinadi — qo'shimcha
    # DB so'rovi yo'q. Sotuv faqat narxga bog'liq: qoldiq tarixi tekshirilmaydi.
    product_rows = (await session.execute(
        select(
            Product.id,
            Product.external_id,
            Product.name,
            Product.unit,
        ).where(Product.id.in_(product_ids))
    )).all()
    product_ext = {row.id: row.external_id for row in product_rows}
    # Chek qatoriga sotuv paytidagi nom/birlik yoziladi (snapshot) — tovar keyin o'zgarsa chek buzilmaydi
    product_snapshot = {row.id: ((row.name or "")[:255] or None, (row.unit or "")[:50] or None) for row in product_rows}
    missing = product_ids - set(product_ext)
    if missing:
        raise HTTPException(
            status_code=400, detail=f"Products not found: {sorted(missing)}"
        )
    # To'plam qatorlari (apps/product/bundles.py): sotuv paytidagi tarkib surati — «to'plam sotuvi» tamg'asi.
    # Oddiy sotuvda (to'plam yo'q) `bundle_snaps` bo'sh — hech narsa o'zgarmaydi.
    bundle_snaps: dict[int, dict] = {}
    set_ids = await product_bundles.bundle_ids(session, product_ids)
    if set_ids:
        set_parts = await product_bundles.parts(session, set_ids)
        for index, item in enumerate(data.items):
            if item.product_id in set_ids:
                bundle_snaps[index] = product_bundles.snapshot(
                    set_parts.get(item.product_id, []), getattr(item, "bundle_items", None))

    # Faqat narx yuklanmagan tovar sotilmaydi. Qoldiq miqdori ham, kirim
    # tarixi ham tekshirilmaydi: narxi belgilangan tovar qoldiq 0 yoki minus
    # bo'lsa ham avvalgidek sotilaveradi.
    no_price = sorted({
        item.product_id
        for item in data.items
        if _price_missing(item.price)
    })
    if no_price:
        names = {row.id: (row.name or f"#{row.id}") for row in product_rows}

        def _label(pid: int) -> str:
            return f"{names.get(pid, '#' + str(pid))} (#{pid})"

        def _some(ids: list[int]) -> str:
            return ", ".join(_label(pid) for pid in ids[:4]) + (
                f" +{len(ids) - 4} ta" if len(ids) > 4 else ""
            )

        raise HTTPException(
            status_code=400,
            detail="Sotuv rad etildi — narx yuklanmagan: " + _some(no_price),
        )

    items_total = sum((item.amount for item in data.items), Decimal("0"))
    if data.total_amount != items_total - data.discount_amount:
        # POS hisobiga ishonamiz, lekin farq katta bo'lsa rad etamiz
        if abs(data.total_amount - (items_total - data.discount_amount)) > Decimal("0.01"):
            raise HTTPException(
                status_code=400,
                detail="total_amount does not match sum of items minus discount",
            )

    branch_id, warehouse_id = await _resolve_sale_context(
        session, data.branch_id, data.warehouse_id, cashier_branch_id, company_id,
        cashier_id=cashier_id,
    )
    # To'plam: kassa bo'linishni yubormagan qatorga (veb-kassa, 1C importi) server o'zi hisoblab yozadi — ichidagi har
    # tovarning `price` / `discount` / `amount` har to'plam sotuvida bo'lsin. Xatosi sotuvni rad etmaydi.
    if bundle_snaps:
        await product_bundles.fill_split(session, bundle_snaps, data.items, company_id=company_id, branch_id=branch_id)
    # Fiskal chek kutiladimi: filialda fiskal modul sozlangan bo'lsa (manzil +
    # token) — kassa chekni Communicator orqali beradi va natijani yozadi;
    # FISCAL_ENABLED muhit bayrog'i avvalgidek hammasiga majbur qiladi.
    fiscal_required = (
        require_fiscal
        if require_fiscal is not None
        else (FISCAL_ENABLED or await _branch_fiscal_configured(session, branch_id))
    )

    # Kassalar (sotuvniki + to'lovlardagi) mavjudligini oldindan tekshiramiz —
    # aks holda FK xatosi "dublikat" deb noto'g'ri talqin qilinishi mumkin
    cashbox_ids = {c for c in (
        [data.cashbox_id] + [p.cashbox_id for p in sale_money.rows]
    ) if c is not None}
    cashbox_codes = await _cashbox_code_map(session, cashbox_ids)
    missing_cashboxes = sorted(cashbox_ids - set(cashbox_codes))
    if missing_cashboxes:
        raise HTTPException(
            status_code=400, detail=f"Cashboxes not found: {missing_cashboxes}"
        )
    # Sotuv kassasi va to'lov kassalari sotuv filialiniki bo'lishi shart
    await _check_cashbox_branch(session, cashbox_ids, branch_id, what="sale")
    # Sotuv nuqtasi: bor, faol va shu filialniki (yoki umumiy) bo'lsin
    if data.station_id is not None:
        st = await session.get(PosStation, data.station_id)
        if st is None or st.deleted_at is not None:
            raise HTTPException(status_code=400, detail=f"Sotuv nuqtasi topilmadi: {data.station_id}")
        if not st.is_active:
            raise HTTPException(status_code=400, detail=f"Sotuv nuqtasi «{st.name}» nofaol")
        if st.branch_id is not None and branch_id is not None and st.branch_id != branch_id:
            raise HTTPException(status_code=400, detail=f"Sotuv nuqtasi «{st.name}» boshqa filialniki")

    sale = Sale(
        external_id=data.external_id,
        branch_id=branch_id,
        warehouse_id=warehouse_id,
        cashbox_id=data.cashbox_id,
        cashier_id=cashier_id,
        customer_id=data.customer_id,
        total_amount=data.total_amount,
        discount_amount=data.discount_amount,
        # Aksiyalardan kelgan qismi — qatorlar aytmasa, sotuv darajasidagi raqam
        promo_discount=(data.promo_discount if data.promo_discount
                        else sum((getattr(i, "promo_discount", 0) or 0 for i in data.items), Decimal("0"))),
        # Faqat chek uchun ma'lumot — hisob-kitobga va 1C payload'iga kirmaydi
        cash_received=data.cash_received,
        change_amount=data.change_amount,
        station_id=data.station_id,
        status=SaleStatus.COMPLETED,
        fiscal_status=FiscalStatus.PENDING if fiscal_required else FiscalStatus.NOT_REQUIRED,
        sold_at=data.sold_at or datetime.now(),
        origin=origin,
        # Qarz muddati — faqat qarz qolgan sotuvda (mijozli, to'lov jamidan kam); izoh — har qanday sotuvda
        debt_due_date=data.debt_due_date if sale_money.leaves_debt(data.total_amount, data.customer_id is not None) else None,
        comment=debt_due.clean_comment(data.comment),
        # Sotuv valyutasi (so'mdagi sotuvda UZS / 1 / bo'sh — ustun standartlari)
        currency=sale_money.currency,
        currency_rate=sale_money.rate,
        total_amount_cur=sale_money.total_cur,
    )
    session.add(sale)
    await session.flush()

    sale_rows: list[SaleItem] = []          # chekdagi tartibda — tannarx surati shu qatorlarga yoziladi
    for index, item in enumerate(data.items):
        price_cur, amount_cur = sale_currency.item_cur(item, sale_money)
        sale_rows.append(
            SaleItem(
                sale_id=sale.id,
                product_id=item.product_id,
                quantity=item.quantity,
                price=item.price,
                discount=item.discount,
                amount=item.amount,
                promotion_id=getattr(item, "promotion_id", None),
                promotion_name=(getattr(item, "promotion_name", None) or None),
                promo_discount=getattr(item, "promo_discount", None) or Decimal("0"),
                product_name=product_snapshot.get(item.product_id, (None, None))[0],
                unit=product_snapshot.get(item.product_id, (None, None))[1],
                price_cur=price_cur,
                amount_cur=amount_cur,
                bundle=bundle_snaps.get(index),
            )
        )
        session.add(sale_rows[-1])

    # To'lov qatorlari: kelgan tartibda, keyin boshqa valyutada berilgan qaytim (manfiy, `is_change`).
    # So'mdagi oddiy sotuvda qatorlar aynan `data.payments` (valyuta ustunlari — standart qiymatlar).
    for payment in sale_money.rows:
        session.add(
            Payment(
                sale_id=sale.id,
                payment_type=payment.payment_type,
                amount=payment.amount,
                # POS kassa ko'rsatmasa — sotuv kassasi; BONUS pul emas — kassasiz (kassa hisobotiga tushmaydi)
                cashbox_id=None if payment.payment_type == PaymentType.BONUS else (payment.cashbox_id or data.cashbox_id),
                is_change=payment.is_change,
                **payment.fields(),
            )
        )

    # Ombor qoldig'i va tarix (TZ 11-12-bo'limlar)
    negative: list[tuple[Any, Decimal]] = []   # qoldiqni 0 dan pastga tushirgan qatorlar (yangi qoldiq bilan)
    # apply_stock=False (1C import) — qoldiq harakati yozilmaydi
    if warehouse_id is not None and apply_stock:
        # To'plam ichidagi «ayir» tovarlari ham shu sotuv bilan ombordan chiqadi (band shunga yarasha o'zi bo'shaydi);
        # «qo'sh» tovarlariga tegilmaydi. Hammasi BITTA product_id tartibida — ikki kassa bir xil tovarlarni teskari
        # tartibda sotsa deadlock bo'lmasin (to'plam ichidagi tovar boshqa chekda oddiy qator bo'lishi mumkin).
        # Har qadam o'z chek qatorini biladi (`line`): partiya tannarxi (FIFO) aynan o'sha qatorga yoziladi — bir tovar
        # ikki qatorda bo'lsa ham (tarozi tovarining ikki etiketkasi), to'plam ichidagi tovar ham to'plam qatoriga.
        steps: list[tuple[int, Decimal, Any, str | None, int]] = [
            (item.product_id, Decimal(item.quantity), item, None, index) for index, item in enumerate(data.items)]
        for index, snap in bundle_snaps.items():
            line = data.items[index]
            set_name = product_snapshot.get(line.product_id, (None, None))[0] or f"#{line.product_id}"
            for part_id, part_qty in product_bundles.moves(snap, line.quantity).items():
                steps.append((part_id, part_qty, None, f"To'plam ichida: {set_name}"[:255], index))
        line_cost: dict[int, Decimal] = {}
        for product_id, quantity, item, note, line_index in sorted(steps, key=lambda step: step[0]):
            stock = await apply_stock_change(
                session,
                product_id=product_id,
                warehouse_id=warehouse_id,
                delta=-quantity,
                movement_type=MovementType.SALE,
                document_type="SALE",
                document_id=data.external_id,
                note=note,
            )
            after = Decimal(str(stock.quantity))
            if after < 0 and item is not None:
                negative.append((item, after))
            cost = session.info.pop("stock_lot_last_cost", None)
            # To'plam qatorining tannarxi — ichidagi tovarlarniki (to'plamning o'z «partiyasi» shartli, hisobga olinmaydi)
            if cost is not None and not (item is not None and line_index in bundle_snaps):
                line_cost[line_index] = line_cost.get(line_index, Decimal("0")) + Decimal(cost)
        # Sotuv paytidagi tannarx (FIFO) — har qatorga bir dona tannarxi bo'lib yoziladi (foyda hisoboti). Partiya
        # hisobi o'chiq bo'lsa bo'sh — hisobot `products.cost_price` ga qaytadi.
        if line_cost:
            await _add_set_add_parts_cost(session, data.items, bundle_snaps, line_cost)
            for line_index, total_cost in line_cost.items():
                qty = Decimal(data.items[line_index].quantity or 0)
                if qty > 0:
                    sale_rows[line_index].cost_price = (total_cost / qty).quantize(Decimal("0.0001"))
    # Minusga sotilgan qatorlar — MXManager (Telegram) uchun jonli hodisa; route commitdan keyin nashr qiladi
    sale._negative_event = (await _negative_sale_event(session, sale, negative, warehouse_id, cashier_id)
                            if (negative and emit_negative_event) else None)

    # Klient balansi: faqat TO'LANMAGAN qoldiq qarz bo'lib yoziladi.
    # To'liq naqd/karta to'langan sotuv balansni o'zgartirmaydi.
    customer_external_id: str | None = None
    if data.customer_id is not None:
        customer_result = await session.execute(
            select(Customer).where(Customer.id == data.customer_id).with_for_update()
        )
        customer = customer_result.scalar_one_or_none()
        if not customer:
            raise HTTPException(status_code=400, detail="Customer not found")
        customer_external_id = customer.external_id

        # Bonus bilan to'langan qism — mijoz qulfi ostida: balans yetmasa 409, sotuv yozilmaydi
        if bonus_amount > 0:
            await bonus_pay.spend(session, sale, customer, bonus_amount)

        # Jurnal SOTUV VALYUTASIDA: so'mdagi sotuvda avvalgidek (jami, DEBT bo'lmagan to'lovlar — jamidan oshmaydi);
        # valyutadagi sotuvda jami va to'langan shu valyutada, qarz — faqat aniq DEBT qatori (mijoz qarzi shu
        # valyutada yuradi: `customer_balances`, so'm balansiga tegilmaydi).
        ledger_total, paid = sale_money.ledger(data.total_amount)
        ledger_currency = {"currency": sale_money.currency} if sale_money.foreign else {}

        session.add(
            CustomerTransaction(
                customer_id=customer.id,
                transaction_type=CustomerTransactionType.SALE,
                amount=ledger_total,
                sale_id=sale.id,
                # Kassir izohi mijoz tarixida («Mijoz to'lovlari», mijoz sahifasi) ham ko'rinsin
                note=sale.comment,
                **ledger_currency,
            )
        )
        if paid > 0:
            session.add(
                CustomerTransaction(
                    customer_id=customer.id,
                    transaction_type=CustomerTransactionType.PAYMENT,
                    amount=paid,
                    sale_id=sale.id,
                    note="POS to'lov",
                    **ledger_currency,
                )
            )
        # Balans yagona joydan yangilanadi (UZS + multivalyuta jadvali)
        await apply_customer_balance(session, customer, paid - ledger_total, **ledger_currency)

    # Markirovka kodlari holati (ASL integratsiyasi keyinroq — hozircha holat)
    if data.marking_codes:
        codes_result = await session.execute(
            select(MarkingCode).where(MarkingCode.code.in_(data.marking_codes))
        )
        existing_codes = {mc.code: mc for mc in codes_result.scalars().all()}
        now = datetime.now()
        for code in data.marking_codes:
            marking = existing_codes.get(code)
            if marking is None:
                marking = MarkingCode(code=code, warehouse_id=warehouse_id)
                session.add(marking)
            marking.status = MarkingCodeStatus.SOLD
            marking.sale_id = sale.id
            marking.sold_at = now

    # Fiskal chek yozuvi: kassa fiskal modulidan natija kelguncha PENDING
    if fiscal_required:
        session.add(
            FiscalReceipt(sale_id=sale.id, status=FiscalReceiptStatus.PENDING)
        )

    if enqueue_sync and await gate.may_enqueue(session, company_id):
        # 1C sinxronizatsiya navbati (TZ 14-15-bo'limlar)
        warehouse_external_id = await _warehouse_external_id(session, warehouse_id)
        cashbox_external_id = cashbox_codes.get(data.cashbox_id)
        branch_external_id = await _branch_external_id(session, branch_id)
        cashier_1c_id, cashier_name = await _cashier_ref(session, cashier_id)
        session.add(
            SyncQueue(
                entity_type=SyncEntityType.SALE,
                entity_id=sale.id,
                external_id=sale.external_id,
                operation=SyncOperation.CREATE,
                payload=_sale_payload_for_1c(
                    sale, data, product_ext, customer_external_id,
                    warehouse_external_id, cashbox_external_id, branch_external_id,
                    cashbox_codes, cashier_1c_id, cashier_name, sale_money, bundle_snaps,
                ),
                status=SyncStatus.PENDING,
                company_id=company_id,
            )
        )
    else:
        # 1C'dan import qilingan sotuv: navbatga qo'yilmaydi — 1C'da allaqachon bor
        sale.synced_to_1c = True

    return sale, True


async def _add_set_add_parts_cost(session: AsyncSession, items, bundle_snaps: dict[int, dict],
                                  line_cost: dict[int, Decimal]) -> None:
    """To'plamdagi «qo'sh» (ADD) tovarlari qoldiqdan chiqmaydi — partiya tannarxi yo'q; ularning tannarxi tovarning
    `cost_price` idan to'plam qatoriga qo'shiladi (foyda hisobi to'liq bo'lsin)."""
    wanted: dict[int, list[tuple[int, Decimal]]] = {}
    for index, snap in bundle_snaps.items():
        if index not in line_cost:
            continue
        for row in (snap or {}).get("items") or ():
            if row.get("mode") != product_bundles.ADD:
                continue
            try:
                qty = Decimal(str(row["quantity"])) * Decimal(items[index].quantity)
                wanted.setdefault(int(row["product_id"]), []).append((index, qty))
            except Exception:  # noqa: BLE001 — buzuq surat sotuvni yiqitmasin
                continue
    if not wanted:
        return
    costs = dict((await session.execute(
        select(Product.id, Product.cost_price).where(Product.id.in_(list(wanted))))).all())
    for pid, uses in wanted.items():
        unit = Decimal(costs.get(pid) or 0)
        for index, qty in uses:
            line_cost[index] = line_cost.get(index, Decimal("0")) + unit * qty


async def _negative_sale_event(session: AsyncSession, sale: Sale, negative: list, warehouse_id: int | None,
                               cashier_id: int | None) -> dict[str, Any]:
    """`negative_sale` hodisasi: sotuvning qaysi qatorlari qoldiqni 0 dan pastga tushirdi — tovarning barcha
    ma'lumoti (nomi, 1C kodi, shtrix-kodlar, birlik, kategoriya, MXIK), sotilgan miqdor, narx/summa, qoldiq
    oldin → keyin, chek, kassir, sotuv nuqtasi, ombor, vaqt. MXManager uni Telegram botga yuboradi."""
    from apps.product.models import Category, Product, ProductBarcode
    from apps.station.models import PosStation
    from apps.user.models import User
    from apps.warehouse.models import Warehouse
    ids = {it.product_id for it, _ in negative}
    prows = (await session.execute(
        select(Product, Category.name).outerjoin(Category, Category.id == Product.category_id).where(Product.id.in_(ids))
    )).all()
    info = {p.id: (p, cat) for p, cat in prows}
    codes: dict[int, list[str]] = {}
    for pid, code in (await session.execute(
            select(ProductBarcode.product_id, ProductBarcode.barcode).where(ProductBarcode.product_id.in_(ids)))).all():
        codes.setdefault(pid, []).append(code)
    wh = await session.get(Warehouse, warehouse_id) if warehouse_id is not None else None
    cashier = await session.get(User, cashier_id) if cashier_id is not None else None
    station = await session.get(PosStation, sale.station_id) if sale.station_id is not None else None
    cashier_name = ""
    if cashier is not None:
        cashier_name = " ".join(x for x in (cashier.first_name, cashier.last_name) if x).strip() or cashier.username
    lines = []
    for item, after in negative:
        p, cat = info.get(item.product_id, (None, None))
        qty = Decimal(str(item.quantity))
        price = Decimal(str(item.price)) if getattr(item, "price", None) is not None else None
        amount = getattr(item, "amount", None)
        lines.append({
            "product_id": item.product_id,
            "external_id": p.external_id if p else None,
            "name": p.name if p else f"№{item.product_id}",
            "unit": (p.unit if p else None) or "dona",
            "is_weighted": bool(p.is_weighted) if p else False,
            "barcode": (codes.get(item.product_id) or [None])[0],
            "barcodes": codes.get(item.product_id) or [],
            "category": cat,
            "mxik_code": p.mxik_code if p else None,
            "quantity": str(qty),
            "price": str(price) if price is not None else None,
            "amount": str(amount) if amount is not None else (str(price * qty) if price is not None else None),
            "stock_before": str(after + qty),
            "stock_after": str(after),
        })
    return {
        "type": "negative_sale",
        "sale": {"id": sale.id, "external_id": sale.external_id, "branch_id": sale.branch_id,
                 "warehouse_id": warehouse_id, "warehouse": wh.name if wh else None,
                 "cashier_id": cashier_id, "cashier": cashier_name, "station": station.name if station else None,
                 "sold_at": (sale.sold_at or datetime.now()).isoformat(timespec="seconds"),
                 "total_amount": str(sale.total_amount)},
        "lines": lines,
    }


async def publish_negative_sale(sale: Sale) -> None:
    """Commitdan keyin: qoldiqni minusga tushirgan sotuv hodisasi (bo'lsa) jonli kanalga. Xato — so'rovni
    to'xtatmaydi (bus o'zi log qiladi)."""
    event = getattr(sale, "_negative_event", None)
    if not event:
        return
    sale._negative_event = None
    from apps.realtime.bus import publish
    from config import tenancy
    await publish(tenancy.effective_tenant_id(), event)


# Faol (bekor qilinmagan) qaytarish sharti — hisobotlar, "sotilganidan ko'p qaytarib bo'lmaydi"
# tekshiruvi va sotuv holati shu qaytarishlargagina qaraydi. Bekor qilingan (storno) qaytarish
# yozuvi saqlanadi, lekin hisobga kirmaydi.
RETURN_ACTIVE = SaleReturn.status != RETURN_STATUS_CANCELLED


def _sale_event(session: AsyncSession, sale: Sale, kind: str, **extra) -> None:
    """`sale.changed` outbox qatori (kitchen v2 events / kassir WebSocket) — sotuv yaratilishi/bekori/tahriri
    `apps/realtime/emitter.py` da avtomatik; qaytarish uchun shu yerdan (filial sotuvniki). Xato sotuvni buzmaydi."""
    try:
        from apps.kitchen.v2.events import outbox
        outbox(session, "sale.changed", branch_id=sale.branch_id,
               payload={"sale_id": sale.id, "external_id": sale.external_id, "kind": kind,
                        "status": str(getattr(sale.status, "value", sale.status) or ""), "customer_id": sale.customer_id,
                        "sales_station_id": sale.station_id, **extra},
               dedupe_key=f"sale:{sale.id}:{kind}:{extra.get('return_id')}")
    except Exception as e:  # noqa: BLE001
        log.debug("sale.changed outbox skipped: %s", e)


async def returned_by_product(session: AsyncSession, sale_id: int) -> dict[int, Decimal]:
    """Chek bo'yicha allaqachon qaytarilgan miqdorlar: product_id → qaytarilgan (faol qaytarishlar)."""
    rows = (await session.execute(
        select(SaleReturnItem.product_id, func.coalesce(func.sum(SaleReturnItem.quantity), 0))
        .join(SaleReturn, SaleReturn.id == SaleReturnItem.return_id)
        .where(SaleReturn.sale_id == sale_id, RETURN_ACTIVE)
        .group_by(SaleReturnItem.product_id)
    )).all()
    return {pid: Decimal(str(q)) for pid, q in rows}


async def returned_by_sale_product(session: AsyncSession, sale_ids: list[int]) -> dict[tuple[int, int], Decimal]:
    """Bir nechta chek uchun: (sale_id, product_id) → qaytarilgan (faol qaytarishlar)."""
    if not sale_ids:
        return {}
    rows = (await session.execute(
        select(SaleReturn.sale_id, SaleReturnItem.product_id, func.coalesce(func.sum(SaleReturnItem.quantity), 0))
        .join(SaleReturnItem, SaleReturnItem.return_id == SaleReturn.id)
        .where(SaleReturn.sale_id.in_(sale_ids), RETURN_ACTIVE)
        .group_by(SaleReturn.sale_id, SaleReturnItem.product_id)
    )).all()
    return {(sid, pid): Decimal(str(q)) for sid, pid, q in rows}


async def refresh_sale_return_status(session: AsyncSession, sale: Sale) -> None:
    """Sotuv holatini faol qaytarishlar bo'yicha qayta hisoblaydi: hammasi qaytgan — RETURNED,
    qismi — PARTIAL_RETURN, faol qaytarish qolmagan — COMPLETED. Bekor qilingan sotuvga tegilmaydi."""
    if sale.status == SaleStatus.CANCELLED:
        return
    total_sold = sum((Decimal(i.quantity) for i in sale.items), Decimal("0"))
    total_returned = (await session.execute(
        select(func.coalesce(func.sum(SaleReturnItem.quantity), 0))
        .join(SaleReturn, SaleReturn.id == SaleReturnItem.return_id)
        .where(SaleReturn.sale_id == sale.id, RETURN_ACTIVE)
    )).scalar_one()
    total_returned = Decimal(str(total_returned))
    if total_returned <= 0:
        sale.status = SaleStatus.COMPLETED
    elif total_returned >= total_sold:
        sale.status = SaleStatus.RETURNED
    else:
        sale.status = SaleStatus.PARTIAL_RETURN


def portions_to_weight(sale: Sale, items: list) -> list[tuple[int, Decimal, Decimal]]:
    """Tarozi (kasr miqdorli) qatorni eski kassa "1 porsiya" qilib qaytaradi: quantity=1,
    price=amount=qatorning puli. Sotuv esa kg da (0.224) — bunday so'rov rad etilardi
    (qolgan 0.224, so'ralgan 1), 1 kg dan og'ir qatorda esa 1 kg qaytgan deb noto'g'ri
    yozilardi. Shunday qatorni sotuvdagi o'z qatoriga qaytarib, haqiqiy og'irlik va kg
    narxini qo'yadi (joyida). Faqat aniq mos kelganda: sotuvda shu tovarning kasr miqdorli
    qatori bor, quantity 1, price == amount va summa o'sha qatorning sof summasiga
    (amount − discount) ±1 so'm teng. Shu tovarning butun miqdorli qatori ham shu narxda
    bo'lsa (qaysi biri ekani noaniq) — tegilmaydi. Yangi kassa kg ni o'zi yuboradi, unga
    ham, oddiy dona qatorlarga ham ta'sir yo'q. Qaytadi: (product_id, eski, yangi) ro'yxati."""
    fractional = [line for line in sale.items if Decimal(line.quantity) % 1 != 0]
    if not fractional:
        return []
    healed: list[tuple[int, Decimal, Decimal]] = []
    used: set[int] = set()
    for item in items:
        amount = Decimal(item.amount)
        if Decimal(item.quantity) != 1 or Decimal(item.price) != amount or amount <= 0:
            continue
        ambiguous = any(
            line.product_id == item.product_id
            and Decimal(line.quantity) > 0
            and Decimal(line.quantity) % 1 == 0
            and abs((Decimal(line.amount) - Decimal(line.discount or 0)) / Decimal(line.quantity) - amount) <= 1
            for line in sale.items
        )
        if ambiguous:
            continue
        for index, line in enumerate(fractional):
            if index in used or line.product_id != item.product_id:
                continue
            discount = Decimal(line.discount or 0)
            if abs(Decimal(line.amount) - discount - amount) > 1:
                continue
            used.add(index)
            weight = Decimal(line.quantity)
            healed.append((item.product_id, Decimal(item.quantity), weight))
            item.quantity = weight
            # chegirmasiz qatorda — sotuvdagi kg narxi; chegirmalisida — kg uchun to'langan pul
            item.price = Decimal(line.price) if discount == 0 else (amount / weight).quantize(Decimal("1"))
            break
    return healed


async def _return_debt_credit(
    session: AsyncSession, sale: Sale, customer: Customer | None, data: ReturnCreate,
) -> tuple[Decimal, bool]:
    """Qaytarishning mijoz QARZIDAN ayiriladigan qismi (pul berilmaydi) va rejim aniqmi.

    - ANIQ rejim — kassir tanlagan: `debt_amount` berilgan yoki payments[] da DEBT qatori bor.
      Aynan shu summa qarzdan ayiriladi (0 — hammasi pul bilan qaytarildi). Mijozning joriy
      qarzidan va total_amount dan oshmasin, mijozsiz sotuvda bo'lmasin; payments[] berilgan
      bo'lsa yig'indi (pul qatorlari + qarz) total_amount ga teng bo'lsin — aks holda 400,
      hech narsa yozilmaydi.
    - AVTOMATIK rejim — eski kassa / API (hech biri yo'q): avvalgidek faqat shu sotuvdan qolgan
      qarz yopiladi (ko'pi bilan total_amount), to'langan qism kassir naqd qaytaradi.
    """
    debt_lines = [Decimal(p.amount) for p in data.payments if p.payment_type == PaymentType.DEBT]
    paid_lines = sum((Decimal(p.amount) for p in data.payments if p.payment_type != PaymentType.DEBT), Decimal("0"))
    total = Decimal(data.total_amount)

    if data.debt_amount is None and not debt_lines:
        if customer is None:
            return Decimal("0"), False
        tx_result = await session.execute(
            select(CustomerTransaction).where(
                CustomerTransaction.sale_id == sale.id,
                CustomerTransaction.customer_id == customer.id,
            )
        )
        outstanding = Decimal("0")
        for tx in tx_result.scalars().all():
            if tx.transaction_type == CustomerTransactionType.SALE:
                outstanding += Decimal(tx.amount)
            else:
                outstanding -= Decimal(tx.amount)
        return (min(total, outstanding) if outstanding > 0 else Decimal("0")), False

    lines_total = sum(debt_lines, Decimal("0"))
    debt = Decimal(data.debt_amount) if data.debt_amount is not None else lines_total
    if debt_lines and data.debt_amount is not None and lines_total != debt:
        raise HTTPException(status_code=400, detail=f"debt_amount {debt:f} does not match DEBT payments {lines_total:f}")
    if debt > total:
        raise HTTPException(status_code=400, detail=f"debt_amount {debt:f} exceeds total_amount {total:f}")
    if data.payments and paid_lines + debt != total:
        raise HTTPException(
            status_code=400, detail=f"return payments {paid_lines + debt:f} do not match total_amount {total:f}")
    if debt > 0:
        if customer is None:
            raise HTTPException(status_code=400, detail="DEBT return requires a customer")
        customer_debt = max(Decimal("0"), -Decimal(customer.balance or 0))
        if debt > customer_debt:
            raise HTTPException(status_code=400, detail=f"debt_amount {debt:f} exceeds customer debt {customer_debt:f}")
    return debt, True


async def _return_debt_credit_cur(
    session: AsyncSession, sale: Sale, customer: Customer | None, data: ReturnCreate,
    ret: "sale_currency.ReturnMoney",
) -> tuple[Decimal, bool]:
    """`_return_debt_credit` ning valyutali ko'rinishi (valyutadagi sotuv qaytarishi yoki pul valyutada qaytarilgan).
    Qoidalar o'sha, lekin summa JURNAL VALYUTASIDA (sotuv valyutasi): mijozning shu valyutadagi qarzi bilan
    solishtiriladi. So'mdagi yig'indi tekshiruvida kurs yaxlitlashi uchun farqqa ruxsat bor (`ret.slack`)."""
    from apps.currency import money as currency_money
    from apps.customer.services import customer_balance_in

    total = Decimal(ret.total_cur) if ret.foreign else Decimal(data.total_amount)
    debt_lines = [ret.in_ledger(r) for r in ret.rows if r.payment_type == PaymentType.DEBT]
    explicit = ret.debt_cur is not None or data.debt_amount is not None or bool(debt_lines)

    if not explicit:
        if customer is None:
            return Decimal("0"), False
        outstanding = Decimal("0")
        for tx in (await session.execute(select(CustomerTransaction).where(
                CustomerTransaction.sale_id == sale.id, CustomerTransaction.customer_id == customer.id))).scalars().all():
            outstanding += Decimal(tx.amount) if tx.transaction_type == CustomerTransactionType.SALE else -Decimal(tx.amount)
        return (min(total, outstanding) if outstanding > 0 else Decimal("0")), False

    lines_total = sum(debt_lines, Decimal("0"))
    if ret.debt_cur is not None:
        debt = Decimal(ret.debt_cur)
    elif data.debt_amount is not None:
        debt = currency_money.from_base(data.debt_amount, ret.rate) if ret.foreign else Decimal(data.debt_amount)
    else:
        debt = lines_total
    cent = Decimal("0.01")
    if debt_lines and (ret.debt_cur is not None or data.debt_amount is not None) and abs(lines_total - debt) > cent:
        raise HTTPException(status_code=400, detail=f"debt_amount {debt:f} does not match DEBT payments {lines_total:f}")
    if debt > total + cent:
        raise HTTPException(status_code=400, detail=f"debt_amount {debt:f} exceeds total_amount {total:f}")
    debt = min(debt, total)
    if data.payments:
        paid_base = sum((r.amount for r in ret.rows if r.payment_type != PaymentType.DEBT), Decimal("0"))
        refunded = paid_base + ret.to_base(debt)
        if abs(refunded - Decimal(data.total_amount)) > ret.slack() + cent:
            raise HTTPException(
                status_code=400, detail=f"return payments {refunded:f} do not match total_amount {Decimal(data.total_amount):f}")
    if debt > 0:
        if customer is None:
            raise HTTPException(status_code=400, detail="DEBT return requires a customer")
        customer_debt = max(Decimal("0"), -await customer_balance_in(session, customer, ret.currency))
        if debt > customer_debt + cent:
            raise HTTPException(status_code=400, detail=f"debt_amount {debt:f} exceeds customer debt {customer_debt:f}")
    return debt, True


def _return_rows_cur(ret: "sale_currency.ReturnMoney", sale: Sale, credit: Decimal, explicit_debt: bool,
                     ) -> list["sale_currency.Row"]:
    """`_return_payment_rows` ning valyutali ko'rinishi: qatorlar o'z valyutasi bilan; `credit` — jurnal valyutasida.
    Avtomatik rejimda (eski kassa) pul qatorlari qarzdan ayirilgan summaga qisqaradi, DEBT qatori qo'shiladi."""
    from dataclasses import replace

    from apps.currency import money as currency_money

    rows = [replace(r, cashbox_id=r.cashbox_id or sale.cashbox_id) for r in ret.rows]
    if credit <= 0 or any(r.payment_type == PaymentType.DEBT for r in rows):
        return rows
    credit_base = ret.to_base(credit)
    if not explicit_debt:
        remaining = Decimal(credit_base)
        trimmed = []
        for r in reversed(rows):
            take = min(Decimal(r.amount), remaining)
            remaining -= take
            left = Decimal(r.amount) - take
            if left > 0:
                trimmed.append(replace(r, amount=left,
                                       amount_cur=currency_money.from_base(left, r.rate) if r.foreign else None))
        rows = list(reversed(trimmed))
    rows.append(sale_currency.Row(PaymentType.DEBT, credit_base, None, ret.currency, ret.rate,
                                  Decimal(credit) if ret.foreign else None))
    return rows


def _return_payment_rows(data: ReturnCreate, sale: Sale, credit: Decimal, explicit_debt: bool,
                         ) -> list[tuple[PaymentType, Decimal, int | None]]:
    """Qaytarishning saqlanadigan to'lov qatorlari — HAR DOIM haqiqatga mos:
    qarzdan ayirilgan qism (`credit`) DEBT qatori, pul bilan qaytarilgani — pul qatorlari.

    - Aniq rejim (yangi kassa): kassa nimani yuborsa shu; DEBT qatori yo'q bo'lsa qo'shiladi.
    - Avtomatik rejim (eski kassa): kassa butun summani «kassadan qaytarildi» deb yuboradi, server
      esa qarzni yopadi — ikkisi zid bo'lmasin: pul qatorlari qarzdan ayirilgan summaga teng
      qisqartiriladi (oxirgi qatordan boshlab), nolga tushgani tashlanadi, DEBT qatori qo'shiladi.
      Shunda 1C, admin va smena hisoboti «pul berildi» deb o'qimaydi (2026-10-28, #895: 2 800
      qarzdan ayirilgan, kassa esa TRANSFER 2 800 deb yozgan edi).
    """
    rows: list[tuple[PaymentType, Decimal, int | None]] = [
        (p.payment_type, Decimal(p.amount), p.cashbox_id or sale.cashbox_id) for p in data.payments
    ]
    if credit <= 0 or any(t == PaymentType.DEBT for t, _, _ in rows):
        return rows
    if not explicit_debt:
        remaining = Decimal(credit)
        trimmed: list[tuple[PaymentType, Decimal, int | None]] = []
        for payment_type, amount, cashbox_id in reversed(rows):
            take = min(amount, remaining)
            remaining -= take
            if amount - take > 0:
                trimmed.append((payment_type, amount - take, cashbox_id))
        rows = list(reversed(trimmed))
    rows.append((PaymentType.DEBT, Decimal(credit), None))
    return rows


async def create_return_idempotent(
    session: AsyncSession,
    data: ReturnCreate,
    cashier_id: int | None,
    company_id: int | None,
    approval: dict | None = None,
    restock: dict[int, Decimal] | None = None,
) -> tuple[SaleReturn, bool]:
    """Qaytarishni idempotent yaratadi. Chaqiruvchi session.commit() qiladi.

    `restock` — faqat oshxona (kitchen v2) uchun: tovar → omborga qaytadigan miqdor. Berilmasa (magazin,
    kassa, 1C — hamma mavjud yo'llar) avvalgidek qaytarilgan hamma miqdor omborga kirim qilinadi.
    Oshxonada yo'q qilingan (WASTE/NO_RESTOCK) taom omborni oshirmasligi uchun shu xarita beriladi.

    `approval` — oddiy kassirning qaytarishi uchun rahbar tasdig'i (o'qilgan grant): kim tasdiqlagani
    qaytarishga yoziladi va bir martalik grant shu qaytarish bilan birga ishlatilgan deb belgilanadi
    (qaytarish yaratilmasa — kuyib ketmaydi; takror yuborilgan qaytarish uni qayta ishlatmaydi)."""
    existing_result = await session.execute(
        _return_query().where(SaleReturn.external_id == data.external_id)
    )
    existing = existing_result.scalar_one_or_none()
    if existing:
        return existing, False

    sale = None
    if data.sale_id is not None:
        result = await session.execute(_sale_query().where(Sale.id == data.sale_id))
        sale = result.scalar_one_or_none()
    elif data.sale_external_id:
        sale = await get_sale_by_external_id(session, data.sale_external_id)
    if not sale:
        raise HTTPException(status_code=404, detail="Sale not found")

    if sale.status == SaleStatus.CANCELLED:
        raise HTTPException(status_code=400, detail="Bekor qilingan chekdan qaytarib bo'lmaydi")
    sale_product_ids = {item.product_id for item in sale.items}
    for item in data.items:
        if item.product_id not in sale_product_ids:
            raise HTTPException(
                status_code=400,
                detail=f"Product {item.product_id} is not in the original sale",
            )
    # Eski kassa tarozi qatorini "1 porsiya" qilib yuborgan bo'lsa — haqiqiy og'irlikka qaytariladi
    for pid, was, weight in portions_to_weight(sale, data.items):
        log.info("return %s: product %s portion %s -> %s kg (old till payload)", data.external_id, pid, was, weight)
    # Bir tovardan sotilganidan ko'p qaytarib bo'lmaydi (avvalgi qaytarishlar hisobga olinadi)
    sold: dict[int, Decimal] = {}
    for item in sale.items:
        sold[item.product_id] = sold.get(item.product_id, Decimal("0")) + Decimal(item.quantity)
    returned = await returned_by_product(session, sale.id)
    asked: dict[int, Decimal] = {}
    for item in data.items:
        asked[item.product_id] = asked.get(item.product_id, Decimal("0")) + Decimal(item.quantity)
    for pid, qty in asked.items():
        left = sold.get(pid, Decimal("0")) - returned.get(pid, Decimal("0"))
        if qty > left:
            raise HTTPException(
                status_code=400,
                detail=f"Tovar {pid}: sotilganidan ko'p qaytarib bo'lmaydi (qolgan {left:f}, so'ralgan {qty:f})",
            )
    # To'plam (apps/product/bundles.py) FAQAT BUTUNLIGICHA qaytariladi: ichidagi tovar chekda alohida qator emas,
    # shuning uchun qism bo'lib qaytmaydi; qator miqdori — butun son (nechta to'plam). Ombor — sotuvdagi surat bo'yicha.
    bundle_snaps = {item.product_id: item.bundle for item in sale.items if getattr(item, "bundle", None)}
    for item in data.items:
        if item.product_id in bundle_snaps and Decimal(item.quantity) != Decimal(item.quantity).to_integral_value():
            raise HTTPException(status_code=400, detail={
                "code": "BUNDLE_RETURN_WHOLE",
                "message": f"Tovar {item.product_id} — to'plam: faqat butunligicha qaytariladi (miqdor butun son bo'lsin)"})
    # Qaytarish qatorining surati: tarkib sotuvdagi, pul — shu qatorda qaytgan summa ichidagi tovarlarga bo'lingan
    return_snaps = {
        index: product_bundles.for_return(bundle_snaps[item.product_id], Decimal(item.amount) - Decimal(item.discount or 0))
        for index, item in enumerate(data.items) if item.product_id in bundle_snaps}

    # Qaytarish to'lovlaridagi kassalar mavjudligini oldindan tekshiramiz
    return_cashbox_ids = {
        p.cashbox_id for p in data.payments if p.cashbox_id is not None
    }
    return_cashbox_codes = await _cashbox_code_map(session, return_cashbox_ids)
    missing_return_cashboxes = sorted(return_cashbox_ids - set(return_cashbox_codes))
    if missing_return_cashboxes:
        raise HTTPException(
            status_code=400, detail=f"Cashboxes not found: {missing_return_cashboxes}"
        )
    # Qaytarish puli chiqadigan kassa ham sotuv filialiniki bo'lishi shart
    await _check_cashbox_branch(session, return_cashbox_ids, sale.branch_id, what="return")

    # Mijoz qarzi bilan hisob-kitob — hali hech narsa yozilmagan paytda tekshiriladi
    # (xato bo'lsa rahbar tasdig'i ham kuymaydi). Tafsilot: _return_debt_credit.
    customer: Customer | None = None
    if sale.customer_id is not None:
        customer = (await session.execute(
            select(Customer).where(Customer.id == sale.customer_id).with_for_update()
        )).scalar_one_or_none()
    # Valyuta (docs/MULTI_CURRENCY.md): qaytarish valyutasi va kursi — sotuvniki. `credit` — JURNAL valyutasida
    # (so'mdagi oddiy qaytarishda so'm — avvalgi yo'lning o'zi, hech narsa o'zgarmagan).
    ret_money = sale_currency.resolve_return(data, sale)
    if ret_money.involved:
        credit, explicit_debt = await _return_debt_credit_cur(session, sale, customer, data, ret_money)
    else:
        credit, explicit_debt = await _return_debt_credit(session, sale, customer, data)

    if approval is not None:
        await supervisor.use_grant(session, approval, cashier_id=cashier_id, used_for=f"return:{data.external_id}")
    sale_return = SaleReturn(
        external_id=data.external_id,
        sale_id=sale.id,
        total_amount=data.total_amount,
        discount_amount=data.discount_amount,
        reason=data.reason,
        cashier_id=cashier_id,
        approved_by=supervisor.approver_id(approval) if approval else None,
        approved_by_name=(supervisor.approver_name(approval) or None) if approval else None,
        returned_at=data.returned_at or datetime.now(),
        currency=ret_money.currency,
        currency_rate=ret_money.rate,
        total_amount_cur=ret_money.total_cur,
    )
    session.add(sale_return)
    await session.flush()

    # Qaytarilgan markirovkali donalar: shu sotuvning kodlari RETURNED
    # bo'ladi — boshqa sotuvniki yoki noma'lum kod indamay o'tkaziladi.
    if data.marking_codes:
        codes_q = await session.execute(
            select(MarkingCode).where(
                MarkingCode.sale_id == sale.id, MarkingCode.code.in_(data.marking_codes)
            )
        )
        for marking in codes_q.scalars().all():
            marking.status = MarkingCodeStatus.RETURNED

    for index, item in enumerate(data.items):
        price_cur, amount_cur = sale_currency.return_item_cur(item, ret_money)
        session.add(
            SaleReturnItem(
                return_id=sale_return.id,
                product_id=item.product_id,
                quantity=item.quantity,
                price=item.price,
                discount=item.discount,
                amount=item.amount,
                price_cur=price_cur,
                amount_cur=amount_cur,
                bundle=return_snaps.get(index),
            )
        )

    # To'lov qatorlari haqiqatga mos yoziladi: qarzdan ayirilgan qism — DEBT, pul — qolgani,
    # BONUS — pul berilmaydi, mijoz bonus balansiga qaytadi (kassasiz qator).
    bonus_back = Decimal("0")
    if ret_money.involved:
        return_rows = _return_rows_cur(ret_money, sale, credit, explicit_debt)
    else:
        return_rows = [sale_currency.Row(t, a, c) for t, a, c in _return_payment_rows(data, sale, credit, explicit_debt)]
    for row in return_rows:
        payment_type, amount, cashbox_id = row.payment_type, row.amount, row.cashbox_id
        if payment_type == PaymentType.BONUS:
            if customer is None:
                raise HTTPException(status_code=400, detail={
                    "code": "BONUS_NEEDS_CUSTOMER", "message": "Bonusga qaytarish uchun sotuvda mijoz bo'lishi kerak"})
            bonus_back += Decimal(amount)
            cashbox_id = None
        session.add(ReturnPayment(return_id=sale_return.id, payment_type=payment_type,
                                  amount=amount, cashbox_id=cashbox_id, **row.fields()))
    if bonus_back > 0:
        await bonus_pay.credit_for_return(session, sale_return, sale, customer, bonus_back)

    if sale.warehouse_id is not None:
        restock_left = None if restock is None else {pid: Decimal(q) for pid, q in restock.items()}
        # Qaytgan to'plam bilan birga ichidagi «ayir» tovarlari ham omborga qaytadi (band o'zi tiklanadi) — hammasi
        # bitta product_id tartibida (deadlock bo'lmasin). Harakatlar shu qaytarish hujjatiga yoziladi: qaytarish
        # bekor qilinsa (`cancel_return`) ular ham o'zi teskari yoziladi.
        steps: list[tuple[int, Decimal, bool, str | None]] = []
        for item in data.items:
            steps.append((item.product_id, Decimal(item.quantity), True, None))
            for part_id, part_qty in product_bundles.moves(bundle_snaps.get(item.product_id), item.quantity).items():
                steps.append((part_id, part_qty, False, "To'plam ichida qaytdi"))
        for product_id, delta, is_line, note in sorted(steps, key=lambda step: step[0]):
            if is_line and restock_left is not None:
                delta = min(delta, max(Decimal("0"), restock_left.get(product_id, Decimal("0"))))
                restock_left[product_id] = restock_left.get(product_id, Decimal("0")) - delta
                if delta <= 0:
                    continue
            await apply_stock_change(
                session,
                product_id=product_id,
                warehouse_id=sale.warehouse_id,
                delta=delta,
                movement_type=MovementType.RETURN,
                document_type="RETURN",
                document_id=data.external_id,
                note=note,
                # partiya (FIFO): tovar aynan shu sotuvda olingan partiyalarga qaytadi
                source_document_id=sale.external_id,
            )

    # Klient balansi: `credit` — qaytarishning qarzdan ayirilgan qismi (pul berilmagan);
    # qolgani kassir pul bilan qaytaradi — balansga tegilmaydi.
    customer_external_id: str | None = customer.external_id if customer else None
    ledger_currency = {"currency": ret_money.currency} if ret_money.foreign else {}
    if credit > 0:
        session.add(
            CustomerTransaction(
                customer_id=customer.id,
                transaction_type=CustomerTransactionType.RETURN,
                amount=credit,
                sale_id=sale.id,
                note=f"Qaytarish {data.external_id}",
                **ledger_currency,
            )
        )
        await apply_customer_balance(session, customer, credit, **ledger_currency)
    # `debt_amount` — so'mda (hisobotlar uchun); valyutadagi sotuvda asl qiymat `debt_amount_cur` da
    sale_return.debt_amount = ret_money.to_base(credit)
    sale_return.debt_amount_cur = credit if ret_money.foreign else None

    # Sotuv holatini yangilash (faol qaytarishlar bo'yicha; shu qaytarish allaqachon flush qilingan)
    await refresh_sale_return_status(session, sale)
    # Kassir ekranlari uchun durable signal (kitchen v2 events / WebSocket): qaytarish — sotuv o'zgardi
    _sale_event(session, sale, "returned", return_id=sale_return.id)

    return_product_ext = await _product_external_ids(
        session, {item.product_id for item in data.items}
    ) if await gate.may_enqueue(session, company_id) else {}
    warehouse_external_id = await _warehouse_external_id(session, sale.warehouse_id)
    return_branch_external_id = await _branch_external_id(session, sale.branch_id)
    return_cashbox_external_id = await _cashbox_external_id(session, sale.cashbox_id)
    return_cashier_1c_id, return_cashier_name = await _cashier_ref(session, cashier_id)
    if await gate.may_enqueue(session, company_id):
        session.add(
            SyncQueue(
                entity_type=SyncEntityType.RETURN,
                entity_id=sale_return.id,
                external_id=sale_return.external_id,
                operation=SyncOperation.CREATE,
                payload=json.dumps(
                    {
                        "external_id": sale_return.external_id,
                        "sale_external_id": sale.external_id,
                        "customer_external_id": customer_external_id,
                        "branch_id": sale.branch_id,
                        "branch_external_id": return_branch_external_id,
                        "warehouse_external_id": warehouse_external_id,
                        "cashbox_external_id": return_cashbox_external_id,
                        "cashier_id": sale_return.cashier_id,
                        "cashier_1c_id": return_cashier_1c_id,
                        "cashier_name": return_cashier_name,
                        "total_amount": str(sale_return.total_amount),
                        # Qarzdan ayirilgani / pul bilan qaytarilgani — 1C taxmin qilmasin
                        "debt_amount": str(sale_return.debt_amount),
                        "paid_amount": str(sale_return.paid_amount),
                        "discount_amount": str(sale_return.discount_amount),
                        "reason": sale_return.reason,
                        "returned_at": sale_return.returned_at.isoformat()
                        if sale_return.returned_at
                        else None,
                        "items": [
                            {
                                "product_id": item.product_id,
                                "product_external_id": return_product_ext.get(item.product_id),
                                "quantity": str(item.quantity),
                                "price": str(item.price),
                                "discount": str(item.discount),
                                "amount": str(item.amount),
                                **_return_item_1c_extra(item, ret_money),
                                **product_bundles.for_1c(return_snaps.get(index), item.quantity),
                            }
                            for index, item in enumerate(data.items)
                        ],
                        "payments": [
                            {
                                "payment_type": p.payment_type.value,
                                "amount": str(p.amount),
                                "cashbox_id": p.cashbox_id or sale.cashbox_id,
                                "cashbox_external_id": return_cashbox_codes.get(
                                    p.cashbox_id
                                ) or (return_cashbox_external_id if p.cashbox_id is None else None),
                                **(row.for_1c() if ret_money.involved else {}),
                            }
                            for p, row in zip(data.payments, ret_money.rows)
                        ],
                        # Valyuta — faqat valyuta ishlatilgan qaytarishda (oddiy qaytarish payload'i avvalgidek)
                        **_return_1c_extra(sale_return, ret_money),
                    },
                    ensure_ascii=False,
                ),
                status=SyncStatus.PENDING,
                company_id=company_id,
            )
        )

    return sale_return, True


def _return_1c_extra(sale_return: SaleReturn, ret: "sale_currency.ReturnMoney") -> dict:
    from apps.currency import money as currency_money
    if not ret.involved:
        return {}
    extra: dict = {"currency": ret.currency, "currency_rate": currency_money.trim(ret.rate)}
    if ret.foreign:
        extra["total_amount_cur"] = str(ret.total_cur)
        extra["debt_amount_cur"] = str(sale_return.debt_amount_cur or Decimal("0"))
    return extra


def _return_item_1c_extra(item, ret: "sale_currency.ReturnMoney") -> dict:
    from apps.currency import money as currency_money
    if not ret.foreign:
        return {}
    price_cur, amount_cur = sale_currency.return_item_cur(item, ret)
    return {"price_cur": currency_money.trim(price_cur), "amount_cur": str(amount_cur)}


def has_currency(sale: Sale) -> bool:
    """Sotuvda valyuta ishlatilganmi: so'mdan boshqa valyutada sotilgan, to'lov qatori boshqa valyutada yoki boshqa
    valyutada qaytim berilgan (docs/MULTI_CURRENCY.md)."""
    if (getattr(sale, "currency", None) or "UZS") != "UZS":
        return True
    return any((getattr(p, "currency", None) or "UZS") != "UZS" or bool(getattr(p, "is_change", False))
               for p in (sale.payments or []))


def _ledger_currency(sale: Sale) -> dict:
    """Valyutadagi sotuvning mijoz jurnali yozuvlari uchun `{"currency": kod}`; so'mdagi sotuvda bo'sh (avvalgidek)."""
    from apps.currency import money as currency_money
    code = (getattr(sale, "currency", None) or currency_money.BASE).strip().upper()
    return {} if code == currency_money.BASE else {"currency": code}


def _debt_base(sale, amount: Decimal) -> Decimal:
    """Sotuv valyutasidagi qarz summasi → so'm (sotuv kursi bilan); so'mdagi sotuvda o'zi."""
    from apps.currency import money as currency_money
    if not _ledger_currency(sale):
        return Decimal(amount)
    return currency_money.to_base(amount, getattr(sale, "currency_rate", None) or currency_money.ONE)


# ---------- Sotuvni bekor qilish (storno) ----------
class SaleCancelError(Exception):
    """Bekor qilib bo'lmaydi — sabab matnda (400 uchun)."""


async def _sale_for_cancel(session: AsyncSession, sale_id: int) -> Sale | None:
    result = await session.execute(
        select(Sale)
        .options(selectinload(Sale.items), selectinload(Sale.payments))
        .where(Sale.id == sale_id)
        .with_for_update(of=Sale)
    )
    return result.scalar_one_or_none()


async def _cancel_linked_kitchen_order(session: AsyncSession, sale: Sale, reason: str) -> None:
    """Oshxona buyurtmasi shu sotuvdan yopilgan bo'lsa (`kitchen_orders.sale_id`), uning moliyasini CANCELLED qiladi —
    restoran hisobotlari (faqat `financial_status == 'PAID'`) va kunlik hisobotdan chiqadi. Xatosi stornoni buzmaydi."""
    try:
        from apps.kitchen.models import KitchenOrder
        from apps.kitchen.v2.events import outbox

        order = (await session.execute(
            select(KitchenOrder).where(KitchenOrder.sale_id == sale.id).with_for_update()
        )).scalars().first()
        if order is None or order.financial_status == "CANCELLED":
            return
        order.financial_status = "CANCELLED"
        order.cancel_reason = (reason or f"Sotuv bekor qilindi: {sale.external_id}")[:500]
        order.version = int(getattr(order, "version", 0) or 0) + 1
        outbox(session, "order.changed", branch_id=order.branch_id, order_id=order.id, version=order.version,
               payload={"financial_status": "CANCELLED", "sale_id": sale.id,
                        "sale_cancelled": True, "reason": reason})
    except Exception as e:  # noqa: BLE001 — hisobot sinxroni sotuv stornosini to'xtatmasin
        log.debug("linked kitchen order cancel skipped: %s", e)


async def cancel_sale(
    session: AsyncSession,
    sale: Sale,
    *,
    cancelled_by: str,
    reason: str = "",
    cancelled_at: datetime | None = None,
    onec_document_id: str | None = None,
    company_id: int | None = None,
) -> dict:
    """Sotuvni bekor qiladi (storno). Chaqiruvchi session.commit() qiladi.

    - sotuv o'chirilmaydi: status CANCELLED, qachon/kim/nega yoziladi;
    - har tovar omborga qaytadi (stock_movements: SALE_CANCEL, hujjat —
      sotuv raqami), kassalar yangi qoldiqni delta sinxronizatsiyada oladi;
    - mijozning shu sotuvdan qolgan qarzi yopiladi (CORRECTION qatori);
      naqd/karta qismi kassir tomonidan qaytariladi — javobda
      `reversed_payments` sifatida ko'rsatiladi;
    - markirovka kodlari yana IN_STOCK bo'ladi;
    - 1C dan kelmagan bekor qilish 1C navbatiga `CANCEL` bo'lib tushadi.

    Qayta chaqirilsa (allaqachon bekor qilingan) — hech narsa o'zgarmaydi,
    `already_cancelled=True` qaytadi (idempotent). Qaytarish hujjati bor
    sotuv bekor qilinmaydi — SaleCancelError.
    """
    # Yangilangan holatni qulf bilan o'qiymiz — parallel ikki bekor qilish
    # ikki marta qoldiq qaytarmasin
    locked = await _sale_for_cancel(session, sale.id)
    if locked is None:
        raise SaleCancelError("sale not found")
    sale = locked

    product_ext = await _product_external_ids(
        session, {item.product_id for item in sale.items}
    )
    warehouse_external_id = await _warehouse_external_id(session, sale.warehouse_id)
    cashbox_ids = {p.cashbox_id for p in sale.payments if p.cashbox_id is not None}
    cashbox_codes = await _cashbox_code_map(session, cashbox_ids)

    def _snapshot(already: bool, restored: list[dict], reversed_payments: list[dict],
                  debt_reversed: Decimal, bonus_refunded: Decimal = Decimal("0"),
                  bonus_revoked: Decimal = Decimal("0"), debt_reversed_cur: Decimal | None = None) -> dict:
        return {
            # Valyutadagi sotuvda yopilgan qarz shu valyutada (`customer_debt_reversed` — so'mdagi qiymati)
            "currency": getattr(sale, "currency", None) or "UZS",
            "customer_debt_reversed_cur": debt_reversed_cur,
            "id": sale.id,
            "external_id": sale.external_id,
            "status": sale.status,
            "cancelled_at": sale.cancelled_at,
            "cancelled_by": sale.cancelled_by,
            "cancel_reason": sale.cancel_reason,
            "fiscal_status": sale.fiscal_status,
            "onec_document_id": sale.onec_document_id,
            "already_cancelled": already,
            "restored_stocks": restored,
            "reversed_payments": reversed_payments,
            "customer_debt_reversed": debt_reversed,
            "bonus_refunded": bonus_refunded,
            "bonus_revoked": bonus_revoked,
        }

    if sale.status == SaleStatus.CANCELLED:
        await _cancel_linked_kitchen_order(session, sale, (reason or sale.cancel_reason or "").strip())
        return _snapshot(True, [], [], Decimal("0"))
    if sale.status in (SaleStatus.RETURNED, SaleStatus.PARTIAL_RETURN):
        raise SaleCancelError(
            f"{sale.external_id}: qaytarish hujjati bor ({sale.status.value}), "
            "bekor qilib bo'lmaydi"
        )

    when = cancelled_at or datetime.now()
    reason = (reason or "").strip()[:500]

    # 1) Tovar omborga qaytadi
    restored: list[dict] = []
    restored_at: dict[int, dict] = {}
    if sale.warehouse_id is not None:
        # qulflash product_id tartibida, ro'yxat esa chekdagi tartibda qoladi. To'plam qatori bilan birga ichidagi
        # «ayir» tovarlari ham qaytadi (sotuvdagi surat bo'yicha) — ro'yxat oxirida, chek qatorlaridan keyin.
        steps: list[tuple[int, Decimal, int, bool]] = [
            (item.product_id, Decimal(item.quantity), pos, True) for pos, item in enumerate(sale.items)]
        extra = len(sale.items)
        for item in sale.items:
            for part_id, part_qty in product_bundles.moves(getattr(item, "bundle", None), item.quantity).items():
                steps.append((part_id, part_qty, extra, False))
                extra += 1
        part_ext = await _product_external_ids(
            session, {pid for pid, _q, _pos, is_line in steps if not is_line} - set(product_ext))
        for product_id, quantity, pos, _is_line in sorted(steps, key=lambda step: step[0]):
            stock = await apply_stock_change(
                session,
                product_id=product_id,
                warehouse_id=sale.warehouse_id,
                delta=quantity,
                movement_type=MovementType.SALE_CANCEL,
                document_type="SALE_CANCEL",
                document_id=sale.external_id,
                note=reason or None,
            )
            restored_at[pos] = {
                "product_id": product_id,
                "product_external_id": product_ext.get(product_id, part_ext.get(product_id)),
                "warehouse_id": sale.warehouse_id,
                "warehouse_external_id": warehouse_external_id,
                "quantity": quantity,
                "new_quantity": Decimal(stock.quantity),
            }
        restored = [restored_at[i] for i in sorted(restored_at)]

    # 2) To'lovlar: naqd/karta qismi kassir qaytaradi — ro'yxatda ko'rsatamiz,
    #    qatorlar CANCELLED bo'ladi (o'chirilmaydi). BONUS qatori ham ro'yxatda —
    #    u kassirdan emas, mijoz bonus balansiga avtomatik qaytadi (3-qadam).
    reversed_payments: list[dict] = []
    for p in sale.payments:
        if p.payment_type != PaymentType.DEBT:
            reversed_payments.append({
                "payment_type": p.payment_type,
                "amount": Decimal(p.amount),
                "cashbox_id": p.cashbox_id,
                "cashbox_external_id": cashbox_codes.get(p.cashbox_id),
                # qator valyutasi; `is_change` — boshqa valyutada berilgan qaytim (manfiy: kassaga QAYTIB kiradi)
                "currency": getattr(p, "currency", None) or "UZS",
                "amount_cur": p.amount_cur,
                "is_change": bool(getattr(p, "is_change", False)),
            })
        p.status = PaymentStatus.CANCELLED

    # 3) Mijoz qarzi: shu sotuvdan qolgan qarz yopiladi; bonus: ishlatilgani qaytadi, hisoblangani qaytarib olinadi
    debt_reversed = Decimal("0")
    debt_reversed_cur: Decimal | None = None
    bonus_refunded = bonus_revoked = Decimal("0")
    customer_external_id: str | None = None
    if sale.customer_id is not None:
        customer_result = await session.execute(
            select(Customer).where(Customer.id == sale.customer_id).with_for_update()
        )
        customer = customer_result.scalar_one_or_none()
        if customer:
            customer_external_id = customer.external_id
            bonus_refunded, bonus_revoked = await bonus_pay.refund_for_cancel(session, sale, customer, reason)
            tx_result = await session.execute(
                select(CustomerTransaction).where(
                    CustomerTransaction.sale_id == sale.id,
                    CustomerTransaction.customer_id == customer.id,
                )
            )
            outstanding = Decimal("0")
            for tx in tx_result.scalars().all():
                if tx.transaction_type == CustomerTransactionType.SALE:
                    outstanding += Decimal(tx.amount)
                else:
                    outstanding -= Decimal(tx.amount)
            if outstanding > 0:
                # Jurnal sotuv valyutasida (valyutadagi sotuvda qarz shu valyutada yopiladi); javobdagi summa — so'mda
                ledger_currency = _ledger_currency(sale)
                debt_reversed = _debt_base(sale, outstanding)
                debt_reversed_cur = outstanding if ledger_currency else None
                session.add(
                    CustomerTransaction(
                        customer_id=customer.id,
                        transaction_type=CustomerTransactionType.CORRECTION,
                        amount=outstanding,
                        sale_id=sale.id,
                        note=f"Sotuv bekor qilindi {sale.external_id}"
                        + (f": {reason}" if reason else ""),
                        **ledger_currency,
                    )
                )
                await apply_customer_balance(session, customer, outstanding, **ledger_currency)

    # 4) Markirovka kodlari yana omborda
    codes_result = await session.execute(
        select(MarkingCode).where(
            MarkingCode.sale_id == sale.id, MarkingCode.status == MarkingCodeStatus.SOLD
        )
    )
    for marking in codes_result.scalars().all():
        marking.status = MarkingCodeStatus.IN_STOCK
        marking.sold_at = None

    # 5) Sotuvning o'zi
    sale.status = SaleStatus.CANCELLED
    sale.cancelled_at = when
    sale.cancelled_by = (cancelled_by or "").strip()[:100] or None
    sale.cancel_reason = reason or None
    if onec_document_id:
        sale.onec_document_id = onec_document_id.strip()[:100]
    # 5b) Bog'langan oshxona buyurtmasi ham bekor (moliyasi CANCELLED) — restoran hisobotidan chiqadi
    await _cancel_linked_kitchen_order(session, sale, reason)

    # 6) 1C dan kelmagan bekor qilish — 1C ga CANCEL bo'lib boradi
    if sale.cancelled_by != CANCELLED_BY_1C and await gate.may_enqueue(session, company_id):
        branch_external_id = await _branch_external_id(session, sale.branch_id)
        session.add(
            SyncQueue(
                entity_type=SyncEntityType.SALE,
                entity_id=sale.id,
                external_id=sale.external_id,
                operation=SyncOperation.CANCEL,
                payload=json.dumps(
                    {
                        "external_id": sale.external_id,
                        "status": SaleStatus.CANCELLED.value,
                        "branch_id": sale.branch_id,
                        "branch_external_id": branch_external_id,
                        "warehouse_external_id": warehouse_external_id,
                        "customer_external_id": customer_external_id,
                        "total_amount": str(sale.total_amount),
                        "cancelled_at": when.isoformat(),
                        "cancelled_by": sale.cancelled_by,
                        "reason": reason,
                        # Bonus: ishlatilgani mijozga qaytdi / hisoblangani qaytarib olindi (BONUS navbatida ham bor)
                        "bonus_refunded": str(bonus_refunded),
                        "bonus_revoked": str(bonus_revoked),
                        "items": [
                            {
                                "product_id": item.product_id,
                                "product_external_id": product_ext.get(item.product_id),
                                "quantity": str(item.quantity),
                            }
                            for item in sale.items
                        ],
                    },
                    ensure_ascii=False,
                ),
                status=SyncStatus.PENDING,
                company_id=company_id,
            )
        )

    return _snapshot(False, restored, reversed_payments, debt_reversed, bonus_refunded, bonus_revoked, debt_reversed_cur)


# ---------- Sotuvni o'chirish ----------
class SaleDeleteError(Exception):
    """Sotuvni o'chirib bo'lmaydi — sabab matnda (400 uchun)."""


async def delete_sale(
    session: AsyncSession,
    sale: Sale,
    *,
    deleted_by: str,
    reason: str = "",
    deleted_at: datetime | None = None,
    onec_document_id: str | None = None,
    company_id: int | None = None,
    with_returns: bool = False,
) -> dict:
    """Sotuvni o'chiradi (egasining talabi 2026-12-08) — stornodan ALOHIDA amal. Chaqiruvchi session.commit() qiladi.

    O'chirish = storno + «O'chirilgan» belgisi, bazadan HECH NARSA yo'qolmaydi:

    - hali bekor qilinmagan sotuv avval `cancel_sale` dan o'tadi (tovar omborga qaytadi, to'lovlar va mijoz qarzi
      qaytariladi, bonus tuzatiladi, 1C ga `CANCEL`) — yangi qoida yo'q, o'sha yo'l;
    - allaqachon bekor qilingan sotuv ham o'chiriladi — ombor va pul ikkinchi marta QAYTMAYDI, faqat belgi qo'yiladi;
    - `removed_at` / `removed_by` / `remove_reason` yoziladi; holat `CANCELLED` bo'lib qoladi (kassa va 1C yangi
      holatni tanimaydi — ular uchun bu bekor qilingan sotuv), ro'yxatda «O'chirilgan» bo'lib ko'rinadi;
    - 1C dan kelmagan o'chirish 1C navbatiga `DELETE` bo'lib tushadi (stornodan keyin).

    Qayta chaqirilsa — hech narsa o'zgarmaydi, `already_deleted=True`.

    Qaytarish hujjati bor sotuv: standart holatda o'chirilmaydi (panel, `POST /sales/{id}/delete` — administrator
    qaytarishni avval o'zi bekor qiladi). `with_returns=True` (egasining talabi 2026-12-08, 1C yo'llari) — faol
    qaytarishlar AVVAL shu amalning o'zida bekor qilinadi (`cancel_return` ning o'zi, yangi qoida yo'q), keyin sotuv
    o'chiriladi; javobda `cancelled_returns`. Yo hammasi, yo hech narsa: bitta qaytarish bekor bo'lmasa (fiskal
    cheki chiqqan, bonus yetmaydi) sotuv ham, boshqa qaytarishlar ham O'ZGARMAYDI — bu tartibni yumshatma.
    """
    locked = await _sale_for_cancel(session, sale.id)       # qulf — parallel ikki o'chirish ikki marta yozmasin
    if locked is None:
        raise SaleDeleteError("sale not found")
    sale = locked
    returns: list[SaleReturn] = []
    if sale.removed_at is None and sale.status in (SaleStatus.RETURNED, SaleStatus.PARTIAL_RETURN):
        if not with_returns:
            raise SaleDeleteError(
                f"{sale.external_id}: qaytarish hujjati bor ({sale.status.value}), o'chirib bo'lmaydi — "
                "avval qaytarishni bekor qiling")
        returns = list((await session.execute(
            select(SaleReturn).where(SaleReturn.sale_id == sale.id, RETURN_ACTIVE).order_by(SaleReturn.id)
        )).scalars().all())
        # Fiskal qaytarish chekini TezSavdo ortga qaytara olmaydi — hech narsaga tegmasdan OLDIN rad etamiz
        fiscal = [r.external_id for r in returns if (r.fiscal_status or "NOT_REQUIRED") == "DONE"]
        if fiscal:
            raise SaleDeleteError(
                f"{sale.external_id}: qaytarishning fiskal cheki chiqarilgan ({', '.join(fiscal)}) — "
                "sotuvni o'chirib bo'lmaydi")
    already = sale.removed_at is not None
    when = deleted_at or datetime.now()
    reason = (reason or "").strip()[:500]
    who = (deleted_by or "").strip()[:100] or None
    # Storno (allaqachon bekor qilingan / o'chirilgan sotuvda hech narsa qilmaydi — `already_cancelled`). Ombor
    # harakati va mijoz jurnalidagi izoh «O'chirildi» deb yoziladi — tarixda storno emas, o'chirish ekani ko'rinsin.
    async def void() -> dict:
        return await cancel_sale(
            session, sale, cancelled_by=who or "", reason=("O'chirildi" + (f": {reason}" if reason else ""))[:500],
            cancelled_at=when, onec_document_id=onec_document_id, company_id=company_id)

    cancelled_returns: list[dict] = []
    try:
        if returns:
            if sale.warehouse_id is not None:
                # Qaytarishni bekor qilish va storno ikkalasi ham qoldiqni qulflaydi — hammasini OLDINDAN, bitta
                # `product_id` tartibida olamiz (aks holda parallel sotuv bilan deadlock).
                ids = {i.product_id for i in sale.items}
                for item in sale.items:
                    ids |= set(product_bundles.moves(getattr(item, "bundle", None), item.quantity))
                await session.execute(
                    select(Stock.id).where(Stock.warehouse_id == sale.warehouse_id, Stock.product_id.in_(ids))
                    .order_by(Stock.product_id).with_for_update())
            async with session.begin_nested():      # yo hammasi, yo hech narsa
                for ret in returns:
                    cancelled_returns.append(await cancel_return(
                        session, ret, cancelled_by=who or "",
                        reason=("Sotuv o'chirildi" + (f": {reason}" if reason else ""))[:500],
                        cancelled_at=when, company_id=company_id))
                snap = await void()
        else:
            snap = await void()
    except (SaleCancelError, ReturnCancelError) as e:
        raise SaleDeleteError(str(e)) from e
    if not already:
        sale.removed_at = when
        sale.removed_by = who
        sale.remove_reason = reason or None
        if onec_document_id:
            sale.onec_document_id = onec_document_id.strip()[:100]
        if who != CANCELLED_BY_1C and await gate.may_enqueue(session, company_id):
            session.add(SyncQueue(
                entity_type=SyncEntityType.SALE, entity_id=sale.id, external_id=sale.external_id,
                operation=SyncOperation.DELETE,
                payload=json.dumps({
                    "external_id": sale.external_id,
                    "status": SaleStatus.CANCELLED.value,
                    "removed": True,
                    "branch_id": sale.branch_id,
                    "branch_external_id": await _branch_external_id(session, sale.branch_id),
                    "total_amount": str(sale.total_amount),
                    "removed_at": when.isoformat(),
                    "removed_by": who,
                    "reason": reason,
                }, ensure_ascii=False),
                status=SyncStatus.PENDING, company_id=company_id))
    return {**snap, "onec_document_id": sale.onec_document_id, "already_deleted": already,
            "removed_at": sale.removed_at, "removed_by": sale.removed_by, "remove_reason": sale.remove_reason,
            # qaytarish natijasidagi `sale_status` — amal OXIRIDAGI holat (sotuv endi bekor qilingan)
            "cancelled_returns": [{**r, "sale_status": sale.status} for r in cancelled_returns]}


# ---------- Qaytarishni bekor qilish (storno) ----------
class ReturnCancelError(Exception):
    """Qaytarishni bekor qilib bo'lmaydi — sabab matnda (400 uchun)."""


async def _return_for_cancel(session: AsyncSession, return_id: int) -> SaleReturn | None:
    result = await session.execute(
        _return_query().where(SaleReturn.id == return_id).with_for_update(of=SaleReturn)
    )
    return result.scalar_one_or_none()


async def cancel_return(
    session: AsyncSession,
    sale_return: SaleReturn,
    *,
    cancelled_by: str,
    reason: str = "",
    cancelled_at: datetime | None = None,
    onec_document_id: str | None = None,
    company_id: int | None = None,
) -> dict:
    """Qaytarishni bekor qiladi (storno) — adashib qaytarilgan chek uchun. Chaqiruvchi session.commit() qiladi.

    Qaytarish o'chirilmaydi: `status = CANCELLED`, qachon/kim/nega yoziladi; hisobotlar, "sotilganidan ko'p
    qaytarib bo'lmaydi" tekshiruvi va sotuv holati bunday qaytarishga qaramaydi.
    - tovar ombordan QAYTA CHIQADI — aynan shu qaytarish bo'yicha omborga kirgan harakatlar (stock_movements
      RETURN, hujjat — qaytarish raqami) teskari yoziladi (RETURN_CANCEL, minus). Qisman kirim qilingan (oshxona)
      qaytarishda ham faqat kirgani chiqadi; ombori yo'q sotuvda harakat yo'q;
    - mijoz qarzi: qaytarishda qarzdan ayirilgan qism (`debt_amount`) yana qarz bo'lib qaytadi (CORRECTION,
      manfiy — shu sotuv hujjatiga). Pul bilan qaytarilgan qismni (`paid_amount`) kassir mijozdan qaytarib
      oladi — javobda `reclaimed_payments`; qatorlar CANCELLED bo'ladi (o'chirilmaydi);
    - markirovka: sotuvda boshqa faol qaytarish qolmasa RETURNED kodlar yana SOLD bo'ladi;
    - sotuv holati qayta hisoblanadi (COMPLETED / PARTIAL_RETURN / RETURNED) — faol qaytarish qolmasa sotuvni
      storno qilish ham mumkin bo'ladi;
    - 1C dan kelmagan bekor qilish 1C navbatiga RETURN + `CANCEL` bo'lib tushadi.

    Fiskal cheki chiqarilgan (`fiscal_status = DONE`) qaytarish bekor qilinmaydi — ReturnCancelError: fiskal
    moduldagi qaytarish chekini TezSavdo qaytara olmaydi, bunday holatda tovar yangi chek bilan qayta sotiladi.
    Qayta chaqirilsa (allaqachon bekor qilingan) — hech narsa o'zgarmaydi, `already_cancelled=True` (idempotent).
    """
    from apps.warehouse.models import StockMovement

    locked = await _return_for_cancel(session, sale_return.id)
    if locked is None:
        raise ReturnCancelError("return not found")
    sale_return = locked
    sale = (await session.execute(
        _sale_query().where(Sale.id == sale_return.sale_id).with_for_update(of=Sale)
    )).scalar_one_or_none()
    if sale is None:
        raise ReturnCancelError("sale not found")

    product_ext = await _product_external_ids(session, {i.product_id for i in sale_return.items})
    warehouse_external_id = await _warehouse_external_id(session, sale.warehouse_id)
    cashbox_ids = {p.cashbox_id for p in sale_return.payments if p.cashbox_id is not None}
    cashbox_codes = await _cashbox_code_map(session, cashbox_ids)

    def _snapshot(already: bool, removed: list[dict], reclaimed: list[dict], debt_restored: Decimal,
                  bonus_reclaimed: Decimal = Decimal("0")) -> dict:
        return {
            "id": sale_return.id,
            "external_id": sale_return.external_id,
            "sale_id": sale.id,
            "sale_external_id": sale.external_id,
            "sale_status": sale.status,
            "status": sale_return.status,
            "cancelled_at": sale_return.cancelled_at,
            "cancelled_by": sale_return.cancelled_by,
            "cancel_reason": sale_return.cancel_reason,
            "fiscal_status": sale_return.fiscal_status or "NOT_REQUIRED",
            "onec_document_id": sale_return.onec_document_id,
            "already_cancelled": already,
            "total_amount": Decimal(sale_return.total_amount),
            "removed_stocks": removed,
            "reclaimed_payments": reclaimed,
            "customer_debt_restored": debt_restored,
            "bonus_reclaimed": bonus_reclaimed,
            # Valyutadagi sotuv qaytarishida tiklangan qarz shu valyutada (`customer_debt_restored` — so'mdagi qiymati)
            "currency": getattr(sale_return, "currency", None) or "UZS",
            "customer_debt_restored_cur": (Decimal(sale_return.debt_amount_cur or 0)
                                           if (debt_restored > 0 and (getattr(sale_return, "currency", None) or "UZS") != "UZS")
                                           else None),
        }

    if sale_return.is_cancelled:
        return _snapshot(True, [], [], Decimal("0"))
    if (sale_return.fiscal_status or "NOT_REQUIRED") == "DONE":
        raise ReturnCancelError(
            f"{sale_return.external_id}: fiskal qaytarish cheki chiqarilgan — bekor qilib bo'lmaydi, "
            "tovarni yangi chek bilan qayta soting"
        )

    when = cancelled_at or datetime.now()
    reason = (reason or "").strip()[:500]

    # 1) Tovar ombordan qayta chiqadi — aynan shu qaytarishning kirim harakatlari teskari yoziladi
    removed: list[dict] = []
    moves = (await session.execute(
        select(StockMovement.product_id, StockMovement.warehouse_id, func.coalesce(func.sum(StockMovement.quantity), 0))
        .where(StockMovement.document_type == "RETURN", StockMovement.document_id == sale_return.external_id,
               StockMovement.movement_type == MovementType.RETURN, StockMovement.deleted_at.is_(None))
        .group_by(StockMovement.product_id, StockMovement.warehouse_id)
    )).all()
    for product_id, warehouse_id, qty in sorted(moves, key=lambda m: (m[0], m[1])):
        qty = Decimal(str(qty))
        if qty <= 0:
            continue
        stock = await apply_stock_change(
            session,
            product_id=product_id,
            warehouse_id=warehouse_id,
            delta=-qty,
            movement_type=MovementType.RETURN_CANCEL,
            document_type="RETURN_CANCEL",
            document_id=sale_return.external_id,
            note=reason or None,
        )
        removed.append({
            "product_id": product_id,
            "product_external_id": product_ext.get(product_id),
            "warehouse_id": warehouse_id,
            "warehouse_external_id": warehouse_external_id if warehouse_id == sale.warehouse_id
            else await _warehouse_external_id(session, warehouse_id),
            "quantity": qty,
            "new_quantity": Decimal(stock.quantity),
        })

    # 2) To'lovlar: pul bilan qaytarilgan qismni kassir mijozdan qaytarib oladi — ro'yxatda; qatorlar CANCELLED
    reclaimed: list[dict] = []
    for p in sale_return.payments:
        if p.payment_type != PaymentType.DEBT:
            reclaimed.append({
                "payment_type": p.payment_type,
                "amount": Decimal(p.amount),
                "cashbox_id": p.cashbox_id,
                "cashbox_external_id": cashbox_codes.get(p.cashbox_id),
                "currency": getattr(p, "currency", None) or "UZS",
                "amount_cur": p.amount_cur,
            })
        p.status = PaymentStatus.CANCELLED

    # 3) Mijoz qarzi: qaytarishda qarzdan ayirilgan qism yana qarz bo'ladi; bonusga qaytarilgani yana yechiladi
    debt_restored = Decimal("0")
    bonus_reclaimed = Decimal("0")
    customer_external_id: str | None = None
    # Qarz qismi JURNAL valyutasida: valyutadagi sotuv qaytarishida `debt_amount_cur` (qarz o'sha valyutada tiklanadi)
    return_currency = _ledger_currency(sale_return)
    debt_part = Decimal((sale_return.debt_amount_cur if return_currency else sale_return.debt_amount) or 0)
    bonus_part = sum((Decimal(p.amount) for p in sale_return.payments if p.payment_type == PaymentType.BONUS), Decimal("0"))
    if sale.customer_id is not None:
        customer = (await session.execute(
            select(Customer).where(Customer.id == sale.customer_id).with_for_update()
        )).scalar_one_or_none()
        if customer:
            customer_external_id = customer.external_id
            if bonus_part > 0:
                try:
                    bonus_reclaimed = await bonus_pay.reclaim_for_return_cancel(session, sale_return, sale, customer, bonus_part)
                except ValueError as e:
                    raise ReturnCancelError(str(e)) from e
            if debt_part > 0:
                debt_restored = Decimal(sale_return.debt_amount or 0) if return_currency else debt_part   # javobda — so'mda
                session.add(
                    CustomerTransaction(
                        customer_id=customer.id,
                        transaction_type=CustomerTransactionType.CORRECTION,
                        amount=-debt_part,
                        sale_id=sale.id,
                        note=f"Qaytarish bekor qilindi {sale_return.external_id}"
                        + (f": {reason}" if reason else ""),
                        **return_currency,
                    )
                )
                await apply_customer_balance(session, customer, -debt_part, **return_currency)

    # 4) Qaytarishning o'zi
    sale_return.status = RETURN_STATUS_CANCELLED
    sale_return.cancelled_at = when
    sale_return.cancelled_by = (cancelled_by or "").strip()[:100] or None
    sale_return.cancel_reason = reason or None
    if onec_document_id:
        sale_return.onec_document_id = onec_document_id.strip()[:100]
    await session.flush()

    # 5) Sotuv holati — faol qaytarishlar bo'yicha; faol qaytarish qolmasa markirovka kodlari yana SOLD
    await refresh_sale_return_status(session, sale)
    _sale_event(session, sale, "return_cancelled", return_id=sale_return.id)
    if sale.status == SaleStatus.COMPLETED:
        codes_result = await session.execute(
            select(MarkingCode).where(MarkingCode.sale_id == sale.id, MarkingCode.status == MarkingCodeStatus.RETURNED)
        )
        for marking in codes_result.scalars().all():
            marking.status = MarkingCodeStatus.SOLD

    # 6) 1C dan kelmagan bekor qilish — 1C ga RETURN/CANCEL bo'lib boradi
    if sale_return.cancelled_by != CANCELLED_BY_1C and await gate.may_enqueue(session, company_id):
        branch_external_id = await _branch_external_id(session, sale.branch_id)
        session.add(
            SyncQueue(
                entity_type=SyncEntityType.RETURN,
                entity_id=sale_return.id,
                external_id=sale_return.external_id,
                operation=SyncOperation.CANCEL,
                payload=json.dumps(
                    {
                        "external_id": sale_return.external_id,
                        "sale_external_id": sale.external_id,
                        "status": RETURN_STATUS_CANCELLED,
                        "branch_id": sale.branch_id,
                        "branch_external_id": branch_external_id,
                        "warehouse_external_id": warehouse_external_id,
                        "customer_external_id": customer_external_id,
                        "total_amount": str(sale_return.total_amount),
                        "debt_amount": str(sale_return.debt_amount or 0),
                        "paid_amount": str(sale_return.paid_amount),
                        "bonus_reclaimed": str(bonus_reclaimed),
                        "cancelled_at": when.isoformat(),
                        "cancelled_by": sale_return.cancelled_by,
                        "reason": reason,
                        "items": [
                            {
                                "product_id": item.product_id,
                                "product_external_id": product_ext.get(item.product_id),
                                "quantity": str(item.quantity),
                            }
                            for item in sale_return.items
                        ],
                        "payments": [
                            {
                                "payment_type": p.payment_type.value,
                                "amount": str(p.amount),
                                "cashbox_id": p.cashbox_id,
                                "cashbox_external_id": cashbox_codes.get(p.cashbox_id),
                            }
                            for p in sale_return.payments
                        ],
                    },
                    ensure_ascii=False,
                ),
                status=SyncStatus.PENDING,
                company_id=company_id,
            )
        )

    return _snapshot(False, removed, reclaimed, debt_restored, bonus_reclaimed)


def cashier_may_cancel(sale: Sale, user_id: int | None, now: datetime | None = None) -> str | None:
    """Kassir/sotuvchi uchun cheklov: faqat o'z sotuvi, SALE_CANCEL_WINDOW_MINUTES
    ichida. Ruxsat bo'lsa None, aks holda sabab matni."""
    if sale.cashier_id != user_id:
        return "faqat o'z sotuvingizni bekor qila olasiz"
    sold_at = sale.sold_at or sale.created_at
    now = now or datetime.now()
    if sold_at and now - sold_at > timedelta(minutes=SALE_CANCEL_WINDOW_MINUTES):
        return (
            f"sotuvdan {SALE_CANCEL_WINDOW_MINUTES} daqiqa o'tgan — "
            "bekor qilish/tahrirlashni menejer/admin qiladi"
        )
    return None


# ---------- Sotuvni tahrirlash (tarix bilan) ----------
class SaleUpdateError(Exception):
    """Tahrirlab bo'lmaydi — sabab matnda (400 uchun)."""


SOURCE_1C = "1C"
_TWO = Decimal("0.01")


def _d(value) -> Decimal:
    return Decimal(str(value)).quantize(_TWO)


def _price_missing(value) -> bool:
    """Narx yo'q, 0, manfiy yoki cheksiz/NaN — sotuvga yaroqsiz."""
    if value is None:
        return True
    try:
        price = Decimal(value)
        return (not price.is_finite()) or price <= 0
    except Exception:
        return True


def _q3(value) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.001"))


async def _sale_outstanding(session: AsyncSession, sale_id: int, customer_id: int) -> Decimal:
    """Mijozning shu sotuvdan qolgan qarzi: ΣSALE − Σ(PAYMENT, RETURN, CORRECTION)."""
    rows = (await session.execute(
        select(CustomerTransaction.transaction_type, CustomerTransaction.amount).where(
            CustomerTransaction.sale_id == sale_id,
            CustomerTransaction.customer_id == customer_id,
        )
    )).all()
    total = Decimal("0")
    for ttype, amount in rows:
        total += Decimal(amount) if ttype == CustomerTransactionType.SALE else -Decimal(amount)
    return total


def _sale_snapshot(sale: Sale, product_ext: dict, cashbox_codes: dict, customer_external_id: str | None) -> dict:
    """Sotuvning to'liq holati (tarix uchun) — JSON ga tayyor."""
    return {
        "external_id": sale.external_id,
        "branch_id": sale.branch_id,
        "warehouse_id": sale.warehouse_id,
        "cashbox_id": sale.cashbox_id,
        "cashbox_external_id": cashbox_codes.get(sale.cashbox_id),
        "customer_id": sale.customer_id,
        "customer_external_id": customer_external_id,
        "total_amount": str(_d(sale.total_amount)),
        "discount_amount": str(_d(sale.discount_amount)),
        "sold_at": sale.sold_at.isoformat() if sale.sold_at else None,
        "status": sale.status.value,
        "revision": sale.revision or 0,
        "items": [
            {
                "product_id": i.product_id,
                "product_external_id": product_ext.get(i.product_id),
                "quantity": str(_q3(i.quantity)),
                "price": str(_d(i.price)),
                "discount": str(_d(i.discount)),
                "amount": str(_d(i.amount)),
                # to'plam qatorida — `is_bundle` + `bundle_items` (sotuv hujjatidagi kabi); oddiy qatorda hech narsa
                **product_bundles.for_1c(getattr(i, "bundle", None), i.quantity),
            }
            for i in sorted(sale.items, key=lambda x: (x.product_id, x.id or 0))
        ],
        "payments": [
            {
                "payment_type": p.payment_type.value,
                "amount": str(_d(p.amount)),
                "cashbox_id": p.cashbox_id,
                "cashbox_external_id": cashbox_codes.get(p.cashbox_id),
            }
            for p in sorted(sale.payments, key=lambda x: (x.payment_type.value, str(x.amount), x.cashbox_id or 0))
        ],
    }


async def update_sale(
    session: AsyncSession,
    sale: Sale,
    changes: dict,
    *,
    changed_by: str,
    source: str,
    reason: str = "",
    expected_revision: int | None = None,
    company_id: int | None = None,
) -> dict:
    """Sotuvni tahrirlaydi; oldingi holat sale_revisions ga yoziladi.

    `changes` — faqat yuborilgan kalitlar: customer_id | customer_external_id |
    clear_customer, sold_at, discount_amount, total_amount, items[], payments[],
    onec_document_id. items/payments to'liq almashtiriladi.

    - qoldiq: har tovar bo'yicha farq (`SALE_EDIT` harakati, hujjat — sotuv raqami);
    - mijoz qarzi: shu sotuvdan qolgan qarz yangi holatga keltiriladi; mijoz
      almashsa eskisining qarzi yopiladi, yangisiga ochiladi;
    - bekor qilingan yoki qaytarish hujjati bor sotuv tahrirlanmaydi;
    - to'plam (sovg'a to'plami) qatori: SONI (butun son), narxi, chegirmasi o'zgaradi yoki qator olib tashlanadi —
      ichidagi «ayir» tovarlari ham farq qadar ombordan chiqadi / qaytadi, puli qayta bo'linadi
      (`bundles.for_edit`). TARKIB tahrirlanmaydi — u sotuv paytidagi suratdan (`sale_items.bundle`); chekda
      bo'lmagan to'plam tahrir bilan qo'shilmaydi;
    - `expected_revision` berilsa va mos kelmasa — rad (parallel tahrirdan himoya);
    - hech narsa o'zgarmasa — yozilmaydi, `no_change=True` (idempotent);
    - 1C dan kelmagan tahrir 1C navbatiga `UPDATE` bo'lib tushadi.
    Chaqiruvchi session.commit() qiladi.
    """
    locked = await _sale_for_cancel(session, sale.id)
    if locked is None:
        raise SaleUpdateError("sotuv topilmadi")
    sale = locked
    reason = (reason or "").strip()[:500]

    if sale.status == SaleStatus.CANCELLED:
        raise SaleUpdateError(f"{sale.external_id}: bekor qilingan sotuvni tahrirlab bo'lmaydi")
    if sale.status in (SaleStatus.RETURNED, SaleStatus.PARTIAL_RETURN):
        raise SaleUpdateError(
            f"{sale.external_id}: qaytarish hujjati bor ({sale.status.value}), tahrirlab bo'lmaydi — "
            "avval qaytarishni hisobga oling")
    if expected_revision is not None and int(expected_revision) != int(sale.revision or 0):
        raise SaleUpdateError(
            f"{sale.external_id}: sotuv allaqachon o'zgargan (joriy versiya {sale.revision or 0}, "
            f"siz {expected_revision} deb yubordingiz) — yangi holatni GET bilan olib qayta yuboring")
    # Valyuta ishlatilgan sotuv (valyutadagi sotuv, valyutadagi to'lov yoki boshqa valyutadagi qaytim) tahrirlanmaydi:
    # tahrir summalar va qarzni so'mda qayta hisoblaydi — valyutadagi qarz va kassa harakatlari buzilardi. Bunday
    # sotuv bekor qilinadi (storno) va qaytadan sotiladi; qaytarish ham ishlaydi. Oddiy sotuv — avvalgidek.
    if has_currency(sale):
        raise SaleUpdateError(
            f"{sale.external_id}: valyuta ishlatilgan sotuvni tahrirlab bo'lmaydi — bekor qilib (storno), qaytadan soting")
    # To'plam qatorlari (egasining talabi 2026-12-08: to'plamli chek ham tahrirlanadi — masalan 10 ta o'rniga 100 ta
    # urilgan): qatorning soni / narxi / chegirmasi o'zgaradi, TARKIB esa sotuv paytidagi suratdan olinadi
    # (`sale_items.bundle`) — so'rovdan ham, joriy katalogdan ham emas. Qator to'plammi — shu surat hal qiladi.
    old_sets = {item.product_id: item for item in sale.items if getattr(item, "bundle", None)}

    # ---- joriy holat ----
    old_customer_id = sale.customer_id
    old_customer_ext = None
    if old_customer_id is not None:
        old_customer_ext = await session.scalar(select(Customer.external_id).where(Customer.id == old_customer_id))
    old_product_ext = await _product_external_ids(session, {i.product_id for i in sale.items})
    old_cashbox_ids = {p.cashbox_id for p in sale.payments if p.cashbox_id is not None} | ({sale.cashbox_id} if sale.cashbox_id else set())
    cashbox_codes = await _cashbox_code_map(session, old_cashbox_ids)
    before = _sale_snapshot(sale, old_product_ext, cashbox_codes, old_customer_ext)

    # ---- mijoz ----
    new_customer_id = old_customer_id
    new_customer = None
    if changes.get("clear_customer"):
        new_customer_id = None
    elif changes.get("customer_external_id"):
        ext = str(changes["customer_external_id"]).strip()
        query = select(Customer).where(Customer.external_id == ext, Customer.deleted_at.is_(None))
        if company_id is not None:
            query = query.where(Customer.company_id == company_id)
        new_customer = (await session.execute(query.limit(1))).scalar_one_or_none()
        if new_customer is None:
            raise SaleUpdateError(f"{sale.external_id}: '{ext}' kodli mijoz topilmadi")
        new_customer_id = new_customer.id
    elif "customer_id" in changes and changes["customer_id"] is not None:
        new_customer = (await session.execute(
            select(Customer).where(Customer.id == int(changes["customer_id"]), Customer.deleted_at.is_(None))
        )).scalar_one_or_none()
        if new_customer is None:
            raise SaleUpdateError(f"{sale.external_id}: mijoz {changes['customer_id']} topilmadi")
        if company_id is not None and new_customer.company_id not in (None, company_id):
            raise SaleUpdateError(f"{sale.external_id}: mijoz {changes['customer_id']} boshqa kompaniyaniki")
        new_customer_id = new_customer.id

    # ---- tovar qatorlari ----
    new_items: list[dict] | None = None
    if changes.get("items") is not None:
        raw_items = changes["items"]
        if not isinstance(raw_items, list) or not raw_items:
            raise SaleUpdateError(f"{sale.external_id}: items bo'sh bo'lmasligi kerak")
        new_items = []
        for raw in raw_items:
            item = raw if isinstance(raw, dict) else raw.model_dump()
            pid = item.get("product_id")
            pext = item.get("product_external_id")
            product = None
            if pext not in (None, ""):
                product = (await session.execute(
                    select(Product).where(Product.external_id == str(pext).strip()).limit(1)
                )).scalar_one_or_none()
                if product is None:
                    raise SaleUpdateError(f"{sale.external_id}: '{pext}' kodli tovar topilmadi")
            elif pid is not None:
                product = (await session.execute(select(Product).where(Product.id == int(pid)))).scalar_one_or_none()
                if product is None:
                    raise SaleUpdateError(f"{sale.external_id}: tovar {pid} topilmadi")
            else:
                raise SaleUpdateError(f"{sale.external_id}: items[] da product_external_id yoki product_id kerak")
            if getattr(product, "is_bundle", False) and product.id not in old_sets:
                raise SaleUpdateError(
                    f"{sale.external_id}: tovar {product.external_id or product.id} — to'plam; tahrir bilan chekka "
                    "qo'shilmaydi (ichidagi tovarlar ombordan chiqmay qolardi) — kassada soting")
            try:
                qty = _q3(item.get("quantity"))
                price = _d(item.get("price"))
                discount = _d(item.get("discount") or 0)
            except Exception:
                raise SaleUpdateError(f"{sale.external_id}: tovar {product.external_id or product.id}: quantity/price/discount son bo'lishi kerak")
            if qty <= 0:
                raise SaleUpdateError(f"{sale.external_id}: tovar {product.external_id or product.id}: miqdor 0 dan katta bo'lishi kerak")
            if (product.id in old_sets and qty != qty.to_integral_value()
                    and qty != _q3(old_sets[product.id].quantity)):
                raise SaleUpdateError(
                    f"{sale.external_id}: tovar {product.external_id or product.id} — to'plam; soni butun son bo'lishi "
                    f"kerak ({qty:f} emas) — to'plam faqat butunligicha sotiladi")
            if _price_missing(price):
                raise SaleUpdateError(
                    f"{sale.external_id}: tovar {product.external_id or product.id}: narx 0 dan katta "
                    "bo'lishi kerak (narx yuklanmagan)"
                )
            if discount < 0:
                raise SaleUpdateError(f"{sale.external_id}: tovar {product.external_id or product.id}: chegirma manfiy bo'lmasligi kerak")
            amount = _d(item["amount"]) if item.get("amount") is not None else _d(qty * price - discount)
            if amount < 0:
                raise SaleUpdateError(f"{sale.external_id}: tovar {product.external_id or product.id}: summa manfiy")
            # Chegirmasiz summa (to'plam puli shundan bo'linadi): yuborilgan `amount` — sotuvdagi kabi chegirmasiz;
            # yuborilmasa yuqorida chegirma ayirib hisoblangan — bu yerda ayirilmagani olinadi
            gross = amount if item.get("amount") is not None else _d(qty * price)
            promo_id = item.get("promotion_id")
            new_items.append({"product_id": product.id, "product_external_id": product.external_id,
                              "product_name": (product.name or "")[:255] or None, "unit": (product.unit or "")[:50] or None,
                              "quantity": qty, "price": price, "discount": discount, "amount": amount, "gross": gross,
                              "promotion_id": int(promo_id) if str(promo_id or "").isdigit() else None,
                              "promotion_name": (str(item.get("promotion_name") or "").strip()[:200] or None),
                              "promo_discount": _d(item.get("promo_discount") or 0)})
        seen = {}
        for it in new_items:  # bir tovar ikki qatorda kelsa — birlashtiramiz
            key = it["product_id"]
            if key in seen:
                seen[key]["quantity"] += it["quantity"]; seen[key]["discount"] += it["discount"]; seen[key]["amount"] += it["amount"]
                seen[key]["promo_discount"] += it["promo_discount"]; seen[key]["gross"] += it["gross"]
            else:
                seen[key] = it
        new_items = list(seen.values())

    items_total = sum((it["amount"] for it in new_items), Decimal("0")) if new_items is not None \
        else sum((Decimal(i.amount) for i in sale.items), Decimal("0"))
    new_discount = _d(changes["discount_amount"]) if changes.get("discount_amount") is not None else _d(sale.discount_amount)
    if new_discount < 0:
        raise SaleUpdateError(f"{sale.external_id}: chegirma manfiy bo'lmasligi kerak")
    if changes.get("total_amount") is not None:
        new_total = _d(changes["total_amount"])
        if abs(new_total - (items_total - new_discount)) > Decimal("0.01"):
            raise SaleUpdateError(
                f"{sale.external_id}: total_amount ({new_total}) tovarlar summasi ({items_total}) minus chegirma "
                f"({new_discount}) ga teng emas")
    else:
        new_total = _d(items_total - new_discount)
    if new_total < 0:
        raise SaleUpdateError(f"{sale.external_id}: jami summa manfiy chiqdi — chegirmani tekshiring")

    # ---- to'lovlar ----
    new_payments: list[dict] | None = None
    if changes.get("payments") is not None:
        raw_pays = changes["payments"]
        if not isinstance(raw_pays, list):
            raise SaleUpdateError(f"{sale.external_id}: payments ro'yxat bo'lishi kerak")
        wanted_ext = {str(p.get("cashbox_external_id")).strip() for p in
                      (x if isinstance(x, dict) else x.model_dump() for x in raw_pays) if p.get("cashbox_external_id")}
        ext_map = {}
        if wanted_ext:
            ext_map = dict((await session.execute(
                select(Cashbox.external_id, Cashbox.id).where(Cashbox.external_id.in_(wanted_ext))
            )).all())
        new_payments = []
        for raw in raw_pays:
            pay = raw if isinstance(raw, dict) else raw.model_dump()
            try:
                ptype = PaymentType(str(pay.get("payment_type")).upper())
            except Exception:
                raise SaleUpdateError(f"{sale.external_id}: payment_type noto'g'ri: {pay.get('payment_type')} "
                                      f"(mumkin: {', '.join(t.value for t in PaymentType)})")
            try:
                amount = _d(pay.get("amount"))
            except Exception:
                raise SaleUpdateError(f"{sale.external_id}: to'lov summasi son bo'lishi kerak: {pay.get('amount')}")
            if amount <= 0:
                raise SaleUpdateError(f"{sale.external_id}: to'lov summasi 0 dan katta bo'lishi kerak")
            cb = None
            if pay.get("cashbox_external_id"):
                cb = ext_map.get(str(pay["cashbox_external_id"]).strip())
                if cb is None:
                    raise SaleUpdateError(f"{sale.external_id}: '{pay['cashbox_external_id']}' kodli kassa topilmadi")
            elif pay.get("cashbox_id") is not None:
                cb = int(pay["cashbox_id"])
            else:
                cb = sale.cashbox_id
            new_payments.append({"payment_type": ptype, "amount": amount,
                                 "cashbox_id": None if ptype == PaymentType.BONUS else cb})
        # Bonus qatori tahrirda o'zgarmaydi — bonus balansi sotuvda yechilgan; boshqacha kerak bo'lsa storno + qayta sotuv
        old_bonus = sum((_d(p.amount) for p in sale.payments if p.payment_type == PaymentType.BONUS), Decimal("0"))
        new_bonus = sum((p["amount"] for p in new_payments if p["payment_type"] == PaymentType.BONUS), Decimal("0"))
        if old_bonus != new_bonus:
            raise SaleUpdateError(f"{sale.external_id}: BONUS to'lovi tahrirlanmaydi ({old_bonus:f} → {new_bonus:f}) — "
                                  "sotuvni bekor qilib qayta soting")
        cashbox_ids = {p["cashbox_id"] for p in new_payments if p["cashbox_id"] is not None}
        codes = await _cashbox_code_map(session, cashbox_ids)
        missing = sorted(cashbox_ids - set(codes))
        if missing:
            raise SaleUpdateError(f"{sale.external_id}: kassalar topilmadi: {missing}")
        cashbox_codes.update(codes)
        await _check_cashbox_branch(session, cashbox_ids, sale.branch_id, what="sale")
    elif new_total != _d(sale.total_amount):
        # Jami o'zgardi, to'lovlar yuborilmadi: yagona to'lov bo'lsa o'zi moslashadi
        if len(sale.payments) == 1:
            p0 = sale.payments[0]
            new_payments = [{"payment_type": p0.payment_type, "amount": new_total, "cashbox_id": p0.cashbox_id}]
        else:
            raise SaleUpdateError(
                f"{sale.external_id}: jami summa {_d(sale.total_amount)} → {new_total} ga o'zgardi, "
                f"to'lovlar {len(sale.payments)} ta — payments[] ni ham yuboring")
    pay_rows = new_payments if new_payments is not None else [
        {"payment_type": p.payment_type, "amount": _d(p.amount), "cashbox_id": p.cashbox_id} for p in sale.payments]
    # Naqd yaxlitlash: 0,495 kg × 44 900 = 22 225,50, kassa esa butun so'm
    # oladi (to'lov 22 226). 1C to'lovlarni o'zgartirmay, jami summani aniq
    # yuborganda farq 1 so'mdan kam bo'ladi — bu haqiqiy nomuvofiqlik emas,
    # qaytim. Bitta qatorga (avval qarz, keyin naqd, oxirida oxirgi qator)
    # tuzatamiz va qaytimni yozamiz; 1 so'mdan katta farq avvalgidek rad.
    if new_payments is not None:
        pay_sum = sum((p["amount"] for p in pay_rows), Decimal("0"))
        gap = pay_sum - new_total
        if abs(gap) > Decimal("0.01"):
            if abs(gap) > Decimal("0.99"):
                raise SaleUpdateError(
                    f"{sale.external_id}: to'lovlar yig'indisi ({pay_sum}) jami summaga ({new_total}) teng emas")
            index = next((i for i, p in enumerate(pay_rows) if p["payment_type"] == PaymentType.DEBT), None)
            if index is None:
                index = next((i for i in range(len(pay_rows) - 1, -1, -1)
                              if pay_rows[i]["payment_type"] == PaymentType.CASH), len(pay_rows) - 1)
            adjusted = _d(pay_rows[index]["amount"]) - gap
            if adjusted <= 0:
                raise SaleUpdateError(
                    f"{sale.external_id}: to'lovlar yig'indisi ({pay_sum}) jami summaga ({new_total}) teng emas")
            pay_rows[index]["amount"] = adjusted
            if gap > 0:
                # Mijoz ortiq bergan summa: naqd qabul qilingan va qaytim.
                sale.cash_received = pay_sum
                sale.change_amount = gap
    debt_rows = [row for row in pay_rows if row["payment_type"] == PaymentType.DEBT]
    if (new_payments is not None or new_customer_id != old_customer_id) and new_customer_id is None and debt_rows:
        # Qarzni kimga yozish noma'lum — mijozsiz DEBT qabul qilinmaydi. Xabar o'zbekcha va to'liq:
        # qancha qarz, qaysi to'lov turlari bor va nima qilish kerak (1C dasturchisi shu matnni ko'radi).
        debt_sum = sum((row["amount"] for row in debt_rows), Decimal("0"))
        kinds = ", ".join(sorted({str(row["payment_type"]) for row in pay_rows}))
        raise SaleUpdateError(
            f"{sale.external_id}: qarzga sotish uchun mijoz kerak — payments[] da DEBT (qarz) to'lovi "
            f"{debt_sum:g} so'm, sotuvda esa mijoz yo'q (to'lov turlari: {kinds}). "
            "customer_id yoki customer_external_id (1C kodi) yuboring — qarz shu mijozga yoziladi; "
            "yoki DEBT qatorini naqd/karta (CASH/CARD/P2P) ga almashtiring; "
            "yoki o'sha qatorni payments[] dan olib tashlang")
    # Yig'indi faqat to'lovlar o'zgarganda tekshiriladi — eski, nomukammal
    # sotuvni boshqa maydoni bo'yicha tahrirlash to'sib qo'yilmasin
    if new_payments is not None:
        pay_sum = sum((p["amount"] for p in pay_rows), Decimal("0"))
        if abs(pay_sum - new_total) > Decimal("0.01"):
            raise SaleUpdateError(
                f"{sale.external_id}: to'lovlar yig'indisi ({pay_sum}) jami summaga ({new_total}) teng emas")

    new_sold_at = sale.sold_at
    if changes.get("sold_at") is not None:
        v = changes["sold_at"]
        if isinstance(v, str):
            try:
                v = datetime.fromisoformat(v.strip().replace("Z", "+00:00")).replace(tzinfo=None)
            except ValueError:
                raise SaleUpdateError(f"{sale.external_id}: sold_at noto'g'ri format: {changes['sold_at']!r} (ISO 8601 kutiladi)")
        new_sold_at = v

    # ---- farq ----
    changed: list[str] = []
    diff: dict = {"fields": {}, "items": [], "payments": None}
    if new_customer_id != old_customer_id:
        changed.append("customer")
        diff["fields"]["customer"] = {"from": old_customer_ext or old_customer_id,
                                     "to": (new_customer.external_id if new_customer else None) or new_customer_id}
    if new_sold_at != sale.sold_at:
        changed.append("sold_at")
        diff["fields"]["sold_at"] = {"from": sale.sold_at.isoformat() if sale.sold_at else None,
                                    "to": new_sold_at.isoformat() if new_sold_at else None}
    if new_discount != _d(sale.discount_amount):
        changed.append("discount_amount")
        diff["fields"]["discount_amount"] = {"from": str(_d(sale.discount_amount)), "to": str(new_discount)}
    if new_total != _d(sale.total_amount):
        changed.append("total_amount")
        diff["fields"]["total_amount"] = {"from": str(_d(sale.total_amount)), "to": str(new_total)}

    old_by_pid = {i.product_id: i for i in sale.items}
    qty_delta: dict[int, Decimal] = {}
    if new_items is not None:
        new_by_pid = {it["product_id"]: it for it in new_items}
        for pid in sorted(set(old_by_pid) | set(new_by_pid)):
            o, n = old_by_pid.get(pid), new_by_pid.get(pid)
            oq = _q3(o.quantity) if o else Decimal("0")
            nq = n["quantity"] if n else Decimal("0")
            same = (o is not None and n is not None and oq == nq and _d(o.price) == n["price"]
                    and _d(o.discount) == n["discount"] and _d(o.amount) == n["amount"])
            if same:
                continue
            ext = (n["product_external_id"] if n else old_product_ext.get(pid))
            diff["items"].append({
                "product_id": pid, "product_external_id": ext,
                "from": {"quantity": str(oq), "price": str(_d(o.price)), "discount": str(_d(o.discount)), "amount": str(_d(o.amount))} if o else None,
                "to": {"quantity": str(nq), "price": str(n["price"]), "discount": str(n["discount"]), "amount": str(n["amount"])} if n else None,
            })
            if nq != oq:
                qty_delta[pid] = nq - oq
        if diff["items"]:
            changed.append("items")
    if new_payments is not None:
        old_pays = sorted((p.payment_type.value, str(_d(p.amount)), p.cashbox_id) for p in sale.payments)
        new_pays = sorted((p["payment_type"].value, str(p["amount"]), p["cashbox_id"]) for p in new_payments)
        if old_pays != new_pays:
            changed.append("payments")
            diff["payments"] = {
                "from": [{"payment_type": t, "amount": a, "cashbox_id": c} for t, a, c in old_pays],
                "to": [{"payment_type": t, "amount": a, "cashbox_id": c} for t, a, c in new_pays],
            }
    onec_doc = (str(changes["onec_document_id"]).strip()[:100] if changes.get("onec_document_id") else None)
    if onec_doc and onec_doc != sale.onec_document_id:
        changed.append("onec_document_id")
        diff["fields"]["onec_document_id"] = {"from": sale.onec_document_id, "to": onec_doc}

    def _result(no_change: bool, stock_changes: list, debt_delta: Decimal, closed: Decimal, customer_ext) -> dict:
        paid = sum((Decimal(p["amount"]) for p in pay_rows if p["payment_type"] != PaymentType.DEBT), Decimal("0"))
        paid = min(paid, new_total)
        return {
            "id": sale.id, "external_id": sale.external_id, "revision": sale.revision or 0,
            "no_change": no_change, "changed": changed,
            "edited_at": sale.edited_at, "edited_by": sale.edited_by,
            "total_amount": new_total, "discount_amount": new_discount,
            "debt_amount": new_total - paid, "paid_amount": paid,
            "customer_id": sale.customer_id, "customer_external_id": customer_ext,
            "stock_changes": stock_changes, "customer_debt_delta": debt_delta,
            "previous_customer_debt_closed": closed,
        }

    if not changed:
        return _result(True, [], Decimal("0"), Decimal("0"), old_customer_ext)

    now = datetime.now()
    new_rev = int(sale.revision or 0) + 1
    note = f"tahrir rev {new_rev}" + (f": {reason}" if reason else "")

    # 1) qoldiq: farq qadar
    stock_changes: list[dict] = []
    if qty_delta and sale.warehouse_id is not None:
        wh_ext = await _warehouse_external_id(session, sale.warehouse_id)
        steps: list[tuple[int, Decimal, str, str | None]] = [
            (pid, dq, note, new_by_pid[pid]["product_external_id"] if pid in new_by_pid else old_product_ext.get(pid))
            for pid, dq in qty_delta.items()]
        # To'plam soni o'zgarsa ichidagi «ayir» tovarlari ham shu farq qadar chiqadi / qaytadi — sotuv paytidagi
        # suratdan (tarkib keyin o'zgargan bo'lsa ham). Hammasi BITTA product_id tartibida (deadlock bo'lmasin).
        for pid, dq in qty_delta.items():
            if pid not in old_sets:
                continue
            row = old_sets[pid]
            set_name = (new_by_pid.get(pid) or {}).get("product_name") or row.product_name or f"#{pid}"
            part_ext = {int(part["product_id"]): part.get("external_id") for part in row.bundle.get("items") or ()
                        if isinstance(part, dict) and str(part.get("product_id") or "").isdigit()}
            for part_id, part_dq in product_bundles.moves(row.bundle, dq).items():
                steps.append((part_id, part_dq, f"To'plam ichida: {set_name} ({note})"[:255], part_ext.get(part_id)))
        for pid, dq, step_note, ext in sorted(steps, key=lambda step: step[0]):
            stock = await apply_stock_change(
                session, product_id=pid, warehouse_id=sale.warehouse_id, delta=-dq,
                movement_type=MovementType.SALE_EDIT, document_type="SALE_EDIT",
                document_id=sale.external_id, note=step_note,
            )
            stock_changes.append({"product_id": pid, "product_external_id": ext, "warehouse_id": sale.warehouse_id,
                                  "warehouse_external_id": wh_ext, "delta": -dq, "new_quantity": Decimal(stock.quantity)})

    # 2) qatorlar va to'lovlar (tarix before/after da)
    if new_items is not None:
        # Tannarx surati (partiya hisobi): qayta yaratilgan qatorlar sotuv + tahrir izlaridan; partiya hisobi o'chiq
        # yoki iz yo'q bo'lsa — eski qatorning tannarxi saqlanadi (bo'lmasa bo'sh, hisobot tovar tannarxiga qaytadi)
        old_costs = {row.product_id: row.cost_price for row in sale.items if getattr(row, "cost_price", None) is not None}
        from apps.warehouse import lots as lot_svc
        lot_costs = (await lot_svc.document_unit_costs(session, sale.external_id)
                     if await lot_svc.enabled(session) else {})
        for row in list(sale.items):
            sale.items.remove(row)
        for it in new_items:
            pid = it["product_id"]
            was = old_sets.get(pid)
            stamp = None
            if was is not None:
                # Qator o'zgarmagan bo'lsa surat ham AYNAN o'sha (kassa yuborgan fiskal bo'linishga tegilmaydi);
                # soni / summasi / chegirmasi o'zgargan bo'lsa pul yangi summaga qayta bo'linadi, tarkib o'sha
                same = (_q3(was.quantity) == it["quantity"] and _d(was.amount) == it["amount"]
                        and _d(was.discount) == it["discount"])
                stamp = was.bundle if same else product_bundles.for_edit(
                    was.bundle, old_quantity=was.quantity, quantity=it["quantity"], amount=it["gross"],
                    discount=it["discount"])
            sale.items.append(SaleItem(product_id=pid, quantity=it["quantity"], price=it["price"],
                                       discount=it["discount"], amount=it["amount"],
                                       promotion_id=it.get("promotion_id"), promotion_name=it.get("promotion_name") or None,
                                       promo_discount=it.get("promo_discount") or Decimal("0"),
                                       product_name=it.get("product_name"), unit=it.get("unit"), bundle=stamp,
                                       # to'plam qatorining tannarxi — ichidagi tovarlarniki (bir to'plamga), sotuvda
                                       # hisoblangan; to'plamning o'z «partiyasi» shartli — undan olinmaydi
                                       cost_price=old_costs.get(pid) if was is not None
                                       else lot_costs.get(pid, old_costs.get(pid))))
    if new_payments is not None:
        for row in list(sale.payments):
            sale.payments.remove(row)
        for pr in new_payments:
            sale.payments.append(Payment(payment_type=pr["payment_type"], amount=pr["amount"],
                                         cashbox_id=pr["cashbox_id"], status=PaymentStatus.COMPLETED))

    # 3) mijoz qarzi
    paid_new = min(sum((p["amount"] for p in pay_rows if p["payment_type"] != PaymentType.DEBT), Decimal("0")), new_total)
    debt_new = new_total - paid_new
    debt_delta = Decimal("0")
    closed = Decimal("0")
    new_customer_ext = old_customer_ext
    if new_customer_id == old_customer_id:
        if old_customer_id is not None:
            customer = (await session.execute(
                select(Customer).where(Customer.id == old_customer_id).with_for_update())).scalar_one_or_none()
            if customer is not None:
                outstanding = await _sale_outstanding(session, sale.id, customer.id)
                delta = debt_new - outstanding
                if delta > 0:
                    session.add(CustomerTransaction(customer_id=customer.id, transaction_type=CustomerTransactionType.SALE,
                                                    amount=delta, sale_id=sale.id, note=f"Sotuv tahriri {sale.external_id} ({note})"))
                    await apply_customer_balance(session, customer, -delta)
                elif delta < 0:
                    session.add(CustomerTransaction(customer_id=customer.id, transaction_type=CustomerTransactionType.CORRECTION,
                                                    amount=-delta, sale_id=sale.id, note=f"Sotuv tahriri {sale.external_id} ({note})"))
                    await apply_customer_balance(session, customer, -delta)
                debt_delta = delta
    else:
        if old_customer_id is not None:
            old_c = (await session.execute(
                select(Customer).where(Customer.id == old_customer_id).with_for_update())).scalar_one_or_none()
            if old_c is not None:
                outstanding = await _sale_outstanding(session, sale.id, old_c.id)
                if outstanding > 0:
                    session.add(CustomerTransaction(customer_id=old_c.id, transaction_type=CustomerTransactionType.CORRECTION,
                                                    amount=outstanding, sale_id=sale.id,
                                                    note=f"Sotuv boshqa mijozga o'tkazildi {sale.external_id} ({note})"))
                    await apply_customer_balance(session, old_c, outstanding)
                    closed = outstanding
        if new_customer_id is not None:
            new_c = (await session.execute(
                select(Customer).where(Customer.id == new_customer_id).with_for_update())).scalar_one_or_none()
            if new_c is not None:
                new_customer_ext = new_c.external_id
                session.add(CustomerTransaction(customer_id=new_c.id, transaction_type=CustomerTransactionType.SALE,
                                                amount=new_total, sale_id=sale.id, note=f"Sotuv tahriri {sale.external_id} ({note})"))
                if paid_new > 0:
                    session.add(CustomerTransaction(customer_id=new_c.id, transaction_type=CustomerTransactionType.PAYMENT,
                                                    amount=paid_new, sale_id=sale.id, note="POS to'lov (tahrir)"))
                await apply_customer_balance(session, new_c, paid_new - new_total)
                debt_delta = debt_new
        else:
            new_customer_ext = None

    # 4) sotuv sarlavhasi
    sale.customer_id = new_customer_id
    sale.sold_at = new_sold_at
    sale.discount_amount = new_discount
    sale.total_amount = new_total
    sale.revision = new_rev
    sale.edited_at = now
    sale.edited_by = (changed_by or "").strip()[:100] or None
    if onec_doc:
        sale.onec_document_id = onec_doc
    await session.flush()

    # 5) tarix
    all_pids = {i.product_id for i in sale.items} | set(old_by_pid)
    product_ext = await _product_external_ids(session, all_pids)
    after = _sale_snapshot(sale, product_ext, cashbox_codes, new_customer_ext)
    session.add(SaleRevision(
        sale_id=sale.id, revision=new_rev, changed_at=now, changed_by=sale.edited_by,
        source=source, reason=reason or None, before=before, after=after,
        diff={**diff, "changed": changed, "stock_changes": [
            {**sc, "delta": str(sc["delta"]), "new_quantity": str(sc["new_quantity"])} for sc in stock_changes],
            "customer_debt_delta": str(debt_delta), "previous_customer_debt_closed": str(closed)},
    ))

    # 6) 1C ga UPDATE (1C o'zi tahrirlagan bo'lsa qaytarilmaydi)
    if source != SOURCE_1C and await gate.may_enqueue(session, company_id):
        branch_external_id = await _branch_external_id(session, sale.branch_id)
        warehouse_external_id = await _warehouse_external_id(session, sale.warehouse_id)
        cashier_1c_id, cashier_name = await _cashier_ref(session, sale.cashier_id)
        session.add(SyncQueue(
            entity_type=SyncEntityType.SALE, entity_id=sale.id, external_id=sale.external_id,
            operation=SyncOperation.UPDATE,
            payload=json.dumps({
                **after,
                "branch_external_id": branch_external_id,
                "warehouse_external_id": warehouse_external_id,
                "cashier_id": sale.cashier_id, "cashier_1c_id": cashier_1c_id, "cashier_name": cashier_name,
                "revision": new_rev, "edited_at": now.isoformat(), "edited_by": sale.edited_by,
                "reason": reason, "changed": changed,
            }, ensure_ascii=False),
            status=SyncStatus.PENDING, company_id=company_id,
        ))

    return _result(False, stock_changes, debt_delta, closed, new_customer_ext)


def cashier_may_edit(sale: Sale, user_id: int | None, now: datetime | None = None) -> str | None:
    """Kassir/sotuvchi uchun tahrir cheklovi — bekor qilish bilan bir xil."""
    return cashier_may_cancel(sale, user_id, now)
