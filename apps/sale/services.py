import json
import os
from datetime import datetime, timedelta
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from apps.branch.models import Branch
from apps.customer.models import Customer, CustomerTransaction, CustomerTransactionType
from apps.customer.services import apply_customer_balance
from apps.fiscal.models import FiscalReceipt, FiscalReceiptStatus
from apps.marking.models import MarkingCode, MarkingCodeStatus
from apps.product.models import Product
from apps.sale.models import (
    Cashbox,
    FiscalStatus,
    Payment,
    PaymentStatus,
    PaymentType,
    ReturnPayment,
    Sale,
    SaleItem,
    SaleReturn,
    SaleReturnItem,
    SaleRevision,
    SaleStatus,
)
from apps.sale.schemas import ReturnCreate, SaleCreate
from apps.sync.models import SyncEntityType, SyncOperation, SyncQueue, SyncStatus
from apps.warehouse.models import MovementType, Warehouse
from apps.warehouse.services import apply_stock_change

FISCAL_ENABLED = os.getenv("FISCAL_ENABLED", "false").lower() in ("1", "true", "yes")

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
) -> tuple[int | None, int | None]:
    """POS filial/omborni yubormagan bo'lsa — xavfsiz avtomatik bog'lash.

    Qoidalar:
    - POS aniq yuborgan qiymat HAR DOIM ustun (fallback faqat bo'sh maydonga);
    - filial: kassir tokenidagi filial;
    - ombor: taxmin qilinmaydi — faqat nomzod YAGONA bo'lsa olinadi
      (avval filial omborlari, filial bo'lmasa kompaniya omborlari).
    """
    branch_id = data_branch_id if data_branch_id is not None else cashier_branch_id

    warehouse_id = data_warehouse_id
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
) -> str:
    # 1C o'z katalogiga moslashtirishi uchun ichki id bilan birga
    # external_id (1C identifikatorlari) ham yuboriladi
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
            "sold_at": sale.sold_at.isoformat() if sale.sold_at else None,
            "items": [
                {
                    "product_id": item.product_id,
                    "product_external_id": product_ext.get(item.product_id),
                    "quantity": str(item.quantity),
                    "price": str(item.price),
                    "discount": str(item.discount),
                    "amount": str(item.amount),
                }
                for item in data.items
            ],
            "payments": [
                {
                    "payment_type": p.payment_type.value,
                    "amount": str(p.amount),
                    "cashbox_id": p.cashbox_id or sale.cashbox_id,
                    "cashbox_external_id": cashbox_codes.get(
                        p.cashbox_id or sale.cashbox_id
                    ),
                }
                for p in data.payments
            ],
            "marking_codes": data.marking_codes,
        },
        ensure_ascii=False,
    )


async def create_sale_idempotent(
    session: AsyncSession,
    data: SaleCreate,
    cashier_id: int | None,
    company_id: int | None,
    cashier_branch_id: int | None = None,
) -> tuple[Sale, bool]:
    """Sotuvni idempotent yaratadi. external_id avval qabul qilingan bo'lsa,
    mavjud sotuvni qaytaradi (TZ 16-bo'lim: dublikatdan himoya).

    POS branch_id/warehouse_id yubormagan bo'lsa — kassir filialidan
    avtomatik olinadi (_resolve_sale_context), 1C sotuvni filialga
    ajrata olishi uchun. Yuborilgan qiymat har doim ustun.

    Qaytaradi: (sale, created). Chaqiruvchi session.commit() qiladi.
    """
    existing = await get_sale_by_external_id(session, data.external_id)
    if existing:
        return existing, False

    product_ids = {item.product_id for item in data.items}
    product_ext = await _product_external_ids(session, product_ids)
    missing = product_ids - set(product_ext)
    if missing:
        raise HTTPException(
            status_code=400, detail=f"Products not found: {sorted(missing)}"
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
        session, data.branch_id, data.warehouse_id, cashier_branch_id, company_id
    )

    # Kassalar (sotuvniki + to'lovlardagi) mavjudligini oldindan tekshiramiz —
    # aks holda FK xatosi "dublikat" deb noto'g'ri talqin qilinishi mumkin
    cashbox_ids = {c for c in (
        [data.cashbox_id] + [p.cashbox_id for p in data.payments]
    ) if c is not None}
    cashbox_codes = await _cashbox_code_map(session, cashbox_ids)
    missing_cashboxes = sorted(cashbox_ids - set(cashbox_codes))
    if missing_cashboxes:
        raise HTTPException(
            status_code=400, detail=f"Cashboxes not found: {missing_cashboxes}"
        )
    # Sotuv kassasi va to'lov kassalari sotuv filialiniki bo'lishi shart
    await _check_cashbox_branch(session, cashbox_ids, branch_id, what="sale")

    sale = Sale(
        external_id=data.external_id,
        branch_id=branch_id,
        warehouse_id=warehouse_id,
        cashbox_id=data.cashbox_id,
        cashier_id=cashier_id,
        customer_id=data.customer_id,
        total_amount=data.total_amount,
        discount_amount=data.discount_amount,
        status=SaleStatus.COMPLETED,
        fiscal_status=FiscalStatus.PENDING if FISCAL_ENABLED else FiscalStatus.NOT_REQUIRED,
        sold_at=data.sold_at or datetime.now(),
    )
    session.add(sale)
    await session.flush()

    for item in data.items:
        session.add(
            SaleItem(
                sale_id=sale.id,
                product_id=item.product_id,
                quantity=item.quantity,
                price=item.price,
                discount=item.discount,
                amount=item.amount,
            )
        )

    for payment in data.payments:
        session.add(
            Payment(
                sale_id=sale.id,
                payment_type=payment.payment_type,
                amount=payment.amount,
                # POS kassa ko'rsatmasa — sotuv kassasi
                cashbox_id=payment.cashbox_id or data.cashbox_id,
            )
        )

    # Ombor qoldig'i va tarix (TZ 11-12-bo'limlar)
    if warehouse_id is not None:
        for item in data.items:
            await apply_stock_change(
                session,
                product_id=item.product_id,
                warehouse_id=warehouse_id,
                delta=-item.quantity,
                movement_type=MovementType.SALE,
                document_type="SALE",
                document_id=data.external_id,
            )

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

        paid = sum(
            (p.amount for p in data.payments if p.payment_type != PaymentType.DEBT),
            Decimal("0"),
        )
        paid = min(paid, data.total_amount)

        session.add(
            CustomerTransaction(
                customer_id=customer.id,
                transaction_type=CustomerTransactionType.SALE,
                amount=data.total_amount,
                sale_id=sale.id,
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
                )
            )
        # Balans yagona joydan yangilanadi (UZS + multivalyuta jadvali)
        await apply_customer_balance(session, customer, paid - data.total_amount)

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

    # Fiskalizatsiya statusi (integratsiya keyinroq qo'shiladi)
    if FISCAL_ENABLED:
        session.add(
            FiscalReceipt(sale_id=sale.id, status=FiscalReceiptStatus.PENDING)
        )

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
                cashbox_codes, cashier_1c_id, cashier_name,
            ),
            status=SyncStatus.PENDING,
            company_id=company_id,
        )
    )

    return sale, True


async def create_return_idempotent(
    session: AsyncSession,
    data: ReturnCreate,
    cashier_id: int | None,
    company_id: int | None,
) -> tuple[SaleReturn, bool]:
    """Qaytarishni idempotent yaratadi. Chaqiruvchi session.commit() qiladi."""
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

    sale_product_ids = {item.product_id for item in sale.items}
    for item in data.items:
        if item.product_id not in sale_product_ids:
            raise HTTPException(
                status_code=400,
                detail=f"Product {item.product_id} is not in the original sale",
            )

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

    sale_return = SaleReturn(
        external_id=data.external_id,
        sale_id=sale.id,
        total_amount=data.total_amount,
        discount_amount=data.discount_amount,
        reason=data.reason,
        cashier_id=cashier_id,
        returned_at=data.returned_at or datetime.now(),
    )
    session.add(sale_return)
    await session.flush()

    for item in data.items:
        session.add(
            SaleReturnItem(
                return_id=sale_return.id,
                product_id=item.product_id,
                quantity=item.quantity,
                price=item.price,
                discount=item.discount,
                amount=item.amount,
            )
        )

    for payment in data.payments:
        session.add(
            ReturnPayment(
                return_id=sale_return.id,
                payment_type=payment.payment_type,
                amount=payment.amount,
                # POS kassa ko'rsatmasa — sotuv kassasi
                cashbox_id=payment.cashbox_id or sale.cashbox_id,
            )
        )

    if sale.warehouse_id is not None:
        for item in data.items:
            await apply_stock_change(
                session,
                product_id=item.product_id,
                warehouse_id=sale.warehouse_id,
                delta=item.quantity,
                movement_type=MovementType.RETURN,
                document_type="RETURN",
                document_id=data.external_id,
            )

    # Klient balansi: qaytarish faqat shu sotuvdan qolgan QARZNI yopadi.
    # To'langan qism kassir tomonidan naqd qaytariladi — balansga tegilmaydi.
    customer_external_id: str | None = None
    if sale.customer_id is not None:
        customer_result = await session.execute(
            select(Customer).where(Customer.id == sale.customer_id).with_for_update()
        )
        customer = customer_result.scalar_one_or_none()
        if customer:
            customer_external_id = customer.external_id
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

            credit = min(data.total_amount, outstanding) if outstanding > 0 else Decimal("0")
            if credit > 0:
                session.add(
                    CustomerTransaction(
                        customer_id=customer.id,
                        transaction_type=CustomerTransactionType.RETURN,
                        amount=credit,
                        sale_id=sale.id,
                        note=f"Qaytarish {data.external_id}",
                    )
                )
                await apply_customer_balance(session, customer, credit)

    # Sotuv holatini yangilash
    total_sold = sum((Decimal(i.quantity) for i in sale.items), Decimal("0"))
    prev_returns_result = await session.execute(
        select(SaleReturnItem.quantity)
        .join(SaleReturn, SaleReturn.id == SaleReturnItem.return_id)
        .where(SaleReturn.sale_id == sale.id)
    )
    total_returned = sum(
        (Decimal(row[0]) for row in prev_returns_result.all()), Decimal("0")
    )
    if total_returned >= total_sold:
        sale.status = SaleStatus.RETURNED
    else:
        sale.status = SaleStatus.PARTIAL_RETURN

    return_product_ext = await _product_external_ids(
        session, {item.product_id for item in data.items}
    )
    warehouse_external_id = await _warehouse_external_id(session, sale.warehouse_id)
    return_branch_external_id = await _branch_external_id(session, sale.branch_id)
    return_cashbox_external_id = await _cashbox_external_id(session, sale.cashbox_id)
    return_cashier_1c_id, return_cashier_name = await _cashier_ref(session, cashier_id)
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
                        }
                        for item in data.items
                    ],
                    "payments": [
                        {
                            "payment_type": p.payment_type.value,
                            "amount": str(p.amount),
                            "cashbox_id": p.cashbox_id or sale.cashbox_id,
                            "cashbox_external_id": return_cashbox_codes.get(
                                p.cashbox_id
                            ) or (return_cashbox_external_id if p.cashbox_id is None else None),
                        }
                        for p in data.payments
                    ],
                },
                ensure_ascii=False,
            ),
            status=SyncStatus.PENDING,
            company_id=company_id,
        )
    )

    return sale_return, True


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
                  debt_reversed: Decimal) -> dict:
        return {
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
        }

    if sale.status == SaleStatus.CANCELLED:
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
    if sale.warehouse_id is not None:
        for item in sale.items:
            stock = await apply_stock_change(
                session,
                product_id=item.product_id,
                warehouse_id=sale.warehouse_id,
                delta=Decimal(item.quantity),
                movement_type=MovementType.SALE_CANCEL,
                document_type="SALE_CANCEL",
                document_id=sale.external_id,
                note=reason or None,
            )
            restored.append({
                "product_id": item.product_id,
                "product_external_id": product_ext.get(item.product_id),
                "warehouse_id": sale.warehouse_id,
                "warehouse_external_id": warehouse_external_id,
                "quantity": Decimal(item.quantity),
                "new_quantity": Decimal(stock.quantity),
            })

    # 2) To'lovlar: naqd/karta qismi kassir qaytaradi — ro'yxatda ko'rsatamiz,
    #    qatorlar CANCELLED bo'ladi (o'chirilmaydi)
    reversed_payments: list[dict] = []
    for p in sale.payments:
        if p.payment_type != PaymentType.DEBT:
            reversed_payments.append({
                "payment_type": p.payment_type,
                "amount": Decimal(p.amount),
                "cashbox_id": p.cashbox_id,
                "cashbox_external_id": cashbox_codes.get(p.cashbox_id),
            })
        p.status = PaymentStatus.CANCELLED

    # 3) Mijoz qarzi: shu sotuvdan qolgan qarz yopiladi
    debt_reversed = Decimal("0")
    customer_external_id: str | None = None
    if sale.customer_id is not None:
        customer_result = await session.execute(
            select(Customer).where(Customer.id == sale.customer_id).with_for_update()
        )
        customer = customer_result.scalar_one_or_none()
        if customer:
            customer_external_id = customer.external_id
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
                debt_reversed = outstanding
                session.add(
                    CustomerTransaction(
                        customer_id=customer.id,
                        transaction_type=CustomerTransactionType.CORRECTION,
                        amount=outstanding,
                        sale_id=sale.id,
                        note=f"Sotuv bekor qilindi {sale.external_id}"
                        + (f": {reason}" if reason else ""),
                    )
                )
                await apply_customer_balance(session, customer, outstanding)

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

    # 6) 1C dan kelmagan bekor qilish — 1C ga CANCEL bo'lib boradi
    if sale.cancelled_by != CANCELLED_BY_1C:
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

    return _snapshot(False, restored, reversed_payments, debt_reversed)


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
            try:
                qty = _q3(item.get("quantity"))
                price = _d(item.get("price"))
                discount = _d(item.get("discount") or 0)
            except Exception:
                raise SaleUpdateError(f"{sale.external_id}: tovar {product.external_id or product.id}: quantity/price/discount son bo'lishi kerak")
            if qty <= 0:
                raise SaleUpdateError(f"{sale.external_id}: tovar {product.external_id or product.id}: miqdor 0 dan katta bo'lishi kerak")
            if price < 0 or discount < 0:
                raise SaleUpdateError(f"{sale.external_id}: tovar {product.external_id or product.id}: narx/chegirma manfiy bo'lmasligi kerak")
            amount = _d(item["amount"]) if item.get("amount") is not None else _d(qty * price - discount)
            if amount < 0:
                raise SaleUpdateError(f"{sale.external_id}: tovar {product.external_id or product.id}: summa manfiy")
            new_items.append({"product_id": product.id, "product_external_id": product.external_id,
                              "quantity": qty, "price": price, "discount": discount, "amount": amount})
        seen = {}
        for it in new_items:  # bir tovar ikki qatorda kelsa — birlashtiramiz
            key = it["product_id"]
            if key in seen:
                seen[key]["quantity"] += it["quantity"]; seen[key]["discount"] += it["discount"]; seen[key]["amount"] += it["amount"]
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
            new_payments.append({"payment_type": ptype, "amount": amount, "cashbox_id": cb})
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
        for pid, dq in qty_delta.items():
            stock = await apply_stock_change(
                session, product_id=pid, warehouse_id=sale.warehouse_id, delta=-dq,
                movement_type=MovementType.SALE_EDIT, document_type="SALE_EDIT",
                document_id=sale.external_id, note=note,
            )
            ext = (new_by_pid[pid]["product_external_id"] if pid in new_by_pid else old_product_ext.get(pid))
            stock_changes.append({"product_id": pid, "product_external_id": ext, "warehouse_id": sale.warehouse_id,
                                  "warehouse_external_id": wh_ext, "delta": -dq, "new_quantity": Decimal(stock.quantity)})

    # 2) qatorlar va to'lovlar (tarix before/after da)
    if new_items is not None:
        for row in list(sale.items):
            sale.items.remove(row)
        for it in new_items:
            sale.items.append(SaleItem(product_id=it["product_id"], quantity=it["quantity"], price=it["price"],
                                       discount=it["discount"], amount=it["amount"]))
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
    if source != SOURCE_1C:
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
