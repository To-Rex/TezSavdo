"""Mijoz harakatlari tarixi — sotuv, qaytarish va qarz to'lovi bitta ro'yxatda, yangisi birinchi.

Kassadagi «Xaridlar tarixi» shu yerdan oladi: mijoz nima olgan (va undan qanchasi
qaytarilgan), nimani qaytargan (qarzdan ayirilganmi, pul berilganmi) va qarzini
qachon to'lagan. Har tur o'z jadvalidan olinadi, keyin vaqt bo'yicha birlashtiriladi.
"""
from datetime import date, datetime
from decimal import Decimal
from typing import Callable, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from apps.customer.models import CustomerTransaction, CustomerTransactionType
from apps.product.models import Product
from apps.sale.models import RETURN_STATUS_CANCELLED, Cashbox, Payment, PaymentType, Sale, SaleReturn

KINDS = ("SALE", "RETURN", "PAYMENT")


class HistoryItem(BaseModel):
    """Tarixdagi tovar qatori — sotuvda ham, qaytarishda ham bir xil shakl."""

    product_id: int = Field(description="Tovar id.", examples=[1250])
    product_external_id: Optional[str] = Field(None, description="Tovarning 1C kodi.", examples=["76315"])
    quantity: Decimal = Field(description="Miqdor (3 xona kasr).", examples=[2])
    price: Decimal = Field(description="Bir birlik narxi (so'm).", examples=[20000])
    discount: Decimal = Field(Decimal("0"), description="Qator chegirmasi (so'm).", examples=[0])
    amount: Decimal = Field(description="Qator summasi (so'm).", examples=[40000])
    returned_quantity: Decimal = Field(
        Decimal("0"),
        description="Faqat SALE: shu qatordan keyin qaytarilgan miqdor (qaytarish hujjatlari bo'yicha).",
        examples=[0],
    )

    model_config = ConfigDict(from_attributes=True)


class HistoryPayment(BaseModel):
    """Tarixdagi to'lov qatori: sotuvda — qanday to'langan; qaytarishda — pul qaysi kassadan chiqqan
    (DEBT — pul berilmay qarz kamaytirilgan)."""

    payment_type: PaymentType = Field(description="CASH, CARD, TRANSFER, BONUS, DEBT, OTHER.", examples=["CASH"])
    amount: Decimal = Field(description="Summa (so'm).", examples=[40000])
    cashbox_id: Optional[int] = Field(None, examples=[1])
    cashbox_external_id: Optional[str] = Field(None, description="Kassaning 1C kodi.", examples=["K-01"])


class CustomerHistoryEntry(BaseModel):
    """Mijoz tarixidagi bitta harakat; `kind` ga qarab maydonlarning ma'nosi:

    - `SALE` — xarid: `total_amount` chek summasi, `debt_amount` qarzga qolgani, `paid_amount` to'langani,
      `status` (COMPLETED / PARTIAL_RETURN / RETURNED / CANCELLED), `items[].returned_quantity` — keyin qaytarilgani;
    - `RETURN` — qaytarish: `total_amount` qaytarilgan summa, `debt_amount` qarzdan ayirilgani (pul berilmagan),
      `paid_amount` pul bilan qaytarilgani, `sale_id`/`sale_external_id` — asl sotuv, `items[]` qaytgan tovarlar,
      `status` COMPLETED / CANCELLED (bekor qilingan qaytarish yig'indilarga kirmaydi);
    - `PAYMENT` — qarz to'lovi (sotuvsiz): `total_amount` = `paid_amount` to'lov summasi, `payment_type`,
      `cashbox_external_id` — pul qaysi kassaga tushgani, `external_id` = `TX-{id}`.
    """

    kind: Literal["SALE", "RETURN", "PAYMENT"] = Field(description="Harakat turi.", examples=["SALE"])
    id: int = Field(description="Yozuv id (o'z jadvalida).", examples=[8100])
    external_id: Optional[str] = Field(None, description="POS raqami (sotuv/qaytarish) yoki `TX-{id}` (to'lov).",
                                       examples=["S-1788933224242-4"])
    at: datetime = Field(description="Qachon: sold_at / returned_at / created_at.", examples=["2026-10-28T14:30:00"])
    total_amount: Decimal = Field(description="Harakat summasi (so'm).", examples=[100000])
    debt_amount: Decimal = Field(Decimal("0"), description="Qarzga tegishli qismi (yuqoriga qarang).", examples=[100000])
    paid_amount: Decimal = Field(Decimal("0"), description="Pul bilan bo'lgan qismi (yuqoriga qarang).", examples=[0])
    status: Optional[str] = Field(None, description="SALE: sotuv holati; RETURN: COMPLETED yoki CANCELLED (bekor qilingan "
                                                    "qaytarish — hisobga kirmaydi, tovar qayta chiqqan, qarz tiklangan).",
                                  examples=["PARTIAL_RETURN"])
    sale_id: Optional[int] = Field(None, description="Faqat RETURN: asl sotuv id.", examples=[8100])
    sale_external_id: Optional[str] = Field(None, description="Faqat RETURN: asl sotuv POS raqami.",
                                            examples=["S-1788933224242-4"])
    payment_type: Optional[str] = Field(None, description="Faqat PAYMENT: CASH / CARD / TRANSFER.", examples=["CASH"])
    cashbox_id: Optional[int] = Field(None, description="Faqat PAYMENT: pul tushgan kassa id.", examples=[1])
    cashbox_external_id: Optional[str] = Field(None, description="Faqat PAYMENT: kassaning 1C kodi.", examples=["K-01"])
    note: Optional[str] = Field(None, description="Izoh (qaytarish sababi / to'lov izohi).", examples=["Qisman to'lov"])
    items: list[HistoryItem] = Field(default_factory=list, description="Tovar qatorlari (SALE, RETURN).")
    payments: list[HistoryPayment] = Field(default_factory=list, description="To'lov qatorlari (SALE, RETURN).")


class CustomerSummary(BaseModel):
    """Mijoz haqida umumiy ma'lumot — kassadagi mijoz kartasining boshi: kim, aloqa, balans va
    hamma vaqt bo'yicha yig'indilar (xaridlar, qaytarishlar, qarz to'lovlari)."""

    id: int = Field(examples=[15])
    name: str = Field(examples=["Ali Valiyev"])
    external_id: Optional[str] = Field(None, description="1C kontragent kodi.", examples=["K-0001"])
    phone_number: Optional[str] = Field(None, examples=["+998901234567"])
    phone_number1: Optional[str] = Field(None, description="Qo'shimcha telefon.", examples=["+998901237567"])
    address: Optional[str] = Field(None, examples=["Toshkent, Chilonzor 5"])
    is_supplier: bool = Field(False, description="Ta'minotchi ham.")
    gender: Optional[str] = Field(None, description="Jinsi: MALE | FEMALE; null — ko'rsatilmagan.", examples=["MALE"])
    birth_date: Optional[date] = Field(None, description="Tug'ilgan sana.", examples=["1990-05-14"])
    age: Optional[int] = Field(None, description="Yosh (tug'ilgan sanadan).", examples=[36])
    is_corporate: bool = Field(False, description="Korporativ mijoz yoki uning xodimi.")
    role: Optional[str] = Field(None, description="Korporativ rol: HEAD / MANAGER / STAFF.", examples=["HEAD"])
    corporate_name: Optional[str] = Field(None, description="Xodim bo'lsa — korporativ mijoz nomi.")
    created_at: Optional[datetime] = Field(None, description="Mijoz yaratilgan vaqt.")
    balance: Decimal = Field(Decimal("0"), description="Balans (manfiy — qarzdor).", examples=[-100000])
    debt: Decimal = Field(Decimal("0"), description="Qarz (balans manfiy bo'lsa uning moduli).", examples=[100000])
    credit: Decimal = Field(Decimal("0"), description="Haqdorlik (balans musbat bo'lsa).", examples=[0])
    bonus_balance: Decimal = Field(Decimal("0"), description="Kashbek bonusi — hozir ishlatsa bo'ladigan summa (muddati o'tgani kirmaydi).", examples=[12500])
    bonus_expiring: Decimal = Field(Decimal("0"), description="Eng yaqin sanada kuyadigan bonus (so'm); 0 — kuyadigani yo'q yoki keshbek muddatsiz.", examples=[2500])
    bonus_valid_until: Optional[date] = Field(None, description="`bonus_expiring` shu kun oxirigacha amal qiladi (keyingi kun 00:00 da kuyadi).", examples=["2026-12-10"])
    bonus_expiry_label: Optional[str] = Field(None, description="Keshbek muddati qoidasi (qisqa matn); muddatsiz bo'lsa null.",
                                              examples=["Har bir kashbek olingan kunidan 30 kun saqlanadi, ishlatilmasa kuyadi"])
    sales_count: int = Field(0, description="Xaridlar soni (bekor qilinganlar hisobga olinmaydi).")
    sales_total: Decimal = Field(Decimal("0"), description="Xaridlar jami summasi.")
    sales_debt_total: Decimal = Field(Decimal("0"), description="Xaridlarda qarzga olingan jami (DEBT to'lovlar).")
    first_sale_at: Optional[datetime] = Field(None, description="Birinchi xarid.")
    last_sale_at: Optional[datetime] = Field(None, description="Oxirgi xarid.")
    returns_count: int = Field(0, description="Qaytarishlar soni.")
    returns_total: Decimal = Field(Decimal("0"), description="Qaytarilgan jami summa.")
    returns_debt_total: Decimal = Field(Decimal("0"), description="Qaytarishlarda qarzdan ayirilgan jami.")
    payments_count: int = Field(0, description="Qarz to'lovlari soni.")
    payments_total: Decimal = Field(Decimal("0"), description="Qarz to'lovlari jami.")
    last_payment_at: Optional[datetime] = Field(None, description="Oxirgi qarz to'lovi.")


async def customer_summary(session: AsyncSession, customer, *, scope_sale: Optional[Callable] = None) -> CustomerSummary:
    """Mijozning umumiy ko'rinishi: o'z maydonlari + sotuv/qaytarish/to'lov yig'indilari (uch so'rov)."""
    from apps.customer.schemas import CustomerResponse
    from apps.sale.models import SaleStatus

    base = CustomerResponse.model_validate(customer, from_attributes=True)
    sale_ids = select(Sale.id).where(Sale.customer_id == customer.id, Sale.status != SaleStatus.CANCELLED)
    if scope_sale is not None:
        sale_ids = scope_sale(sale_ids)
    sale_ids = sale_ids.scalar_subquery()

    s_count, s_total, s_first, s_last = (await session.execute(
        select(func.count(Sale.id), func.coalesce(func.sum(Sale.total_amount), 0),
               func.min(func.coalesce(Sale.sold_at, Sale.created_at)), func.max(func.coalesce(Sale.sold_at, Sale.created_at)))
        .where(Sale.id.in_(sale_ids)))).one()
    s_debt = (await session.execute(
        select(func.coalesce(func.sum(Payment.amount), 0))
        .where(Payment.sale_id.in_(sale_ids), Payment.payment_type == PaymentType.DEBT))).scalar_one()
    r_count, r_total, r_debt = (await session.execute(
        select(func.count(SaleReturn.id), func.coalesce(func.sum(SaleReturn.total_amount), 0),
               func.coalesce(func.sum(SaleReturn.debt_amount), 0))
        .where(SaleReturn.sale_id.in_(sale_ids), SaleReturn.status != RETURN_STATUS_CANCELLED))).one()
    p_count, p_total, p_last = (await session.execute(
        select(func.count(CustomerTransaction.id), func.coalesce(func.sum(CustomerTransaction.amount), 0),
               func.max(CustomerTransaction.created_at))
        .where(CustomerTransaction.customer_id == customer.id,
               CustomerTransaction.transaction_type == CustomerTransactionType.PAYMENT))).one()

    balance = Decimal(customer.balance or 0)
    # Keshbek: ishlatsa bo'ladigan qoldiq va eng yaqin kuyish (yozuvsiz — kuydirishni sotuv yo'li va fon vazifa qiladi)
    from apps.cashback import expiry
    bonus, burning, pol = await expiry.usable(session, customer)
    soon = burning[0] if burning else None
    return CustomerSummary(
        id=customer.id, name=customer.name, external_id=customer.external_id,
        phone_number=customer.phone_number, phone_number1=customer.phone_number1, address=customer.address,
        is_supplier=bool(customer.is_supplier), is_corporate=bool(getattr(base, "is_corporate", False)),
        gender=customer.gender, birth_date=customer.birth_date, age=customer.age,
        role=getattr(base, "role", None), corporate_name=getattr(base, "corporate_name", None),
        created_at=customer.created_at,
        balance=balance, debt=max(Decimal("0"), -balance), credit=max(Decimal("0"), balance),
        bonus_balance=bonus,
        bonus_expiring=soon["amount"] if soon else Decimal("0"), bonus_valid_until=soon["valid_until"] if soon else None,
        bonus_expiry_label=expiry.describe(pol) if pol.active else None,
        sales_count=int(s_count or 0), sales_total=Decimal(s_total or 0), sales_debt_total=Decimal(s_debt or 0),
        first_sale_at=s_first, last_sale_at=s_last,
        returns_count=int(r_count or 0), returns_total=Decimal(r_total or 0), returns_debt_total=Decimal(r_debt or 0),
        payments_count=int(p_count or 0), payments_total=Decimal(p_total or 0), last_payment_at=p_last,
    )


def parse_kinds(raw: Optional[str]) -> set[str]:
    """`kinds=SALE,RETURN` → {"SALE","RETURN"}; bo'sh — hammasi. Noma'lum tur — ValueError."""
    if not raw or not raw.strip():
        return set(KINDS)
    wanted = {k.strip().upper() for k in raw.split(",") if k.strip()}
    unknown = wanted - set(KINDS)
    if unknown:
        raise ValueError(f"Unknown kinds: {', '.join(sorted(unknown))}. Supported: {', '.join(KINDS)}")
    return wanted


async def _codes(session: AsyncSession, model, ids: set) -> dict:
    if not ids:
        return {}
    rows = (await session.execute(select(model.id, model.external_id).where(model.id.in_(ids)))).all()
    return dict(rows)


async def customer_history(
    session: AsyncSession,
    customer_id: int,
    *,
    kinds: set[str],
    has_debt: Optional[bool] = None,
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
    skip: int = 0,
    limit: int = 100,
    scope_sale: Optional[Callable] = None,
) -> list[CustomerHistoryEntry]:
    """Tanlangan turlardagi harakatlar, `at` bo'yicha yangisi birinchi, keyin `skip`/`limit`.

    Har tur o'z jadvalidan ko'pi bilan `skip+limit` ta olinadi (sana filtri bilan), keyin
    birlashtirilib kesiladi — sahifalash hamma turda birga to'g'ri ishlaydi.
    `scope_sale` — sotuv so'roviga kompaniya/filial chegarasini qo'yadigan funksiya (scope_sales).
    """
    from apps.sale.services import returned_by_sale_product

    take = skip + limit
    entries: list[CustomerHistoryEntry] = []

    sale_base = select(Sale).where(Sale.customer_id == customer_id)
    if scope_sale is not None:
        sale_base = scope_sale(sale_base)

    if "SALE" in kinds:
        q = sale_base.options(selectinload(Sale.items), selectinload(Sale.payments)).order_by(Sale.id.desc())
        if has_debt is not None:
            debt_exists = select(Payment.id).where(
                Payment.sale_id == Sale.id, Payment.payment_type == PaymentType.DEBT).exists()
            q = q.where(debt_exists if has_debt else ~debt_exists)
        if date_from is not None:
            q = q.where(Sale.created_at >= date_from)
        if date_to is not None:
            q = q.where(Sale.created_at <= date_to)
        sales = (await session.execute(q.limit(take))).scalars().all()
        returned = await returned_by_sale_product(session, [s.id for s in sales])
        products = await _codes(session, Product, {i.product_id for s in sales for i in s.items})
        cashboxes = await _codes(session, Cashbox, {p.cashbox_id for s in sales for p in s.payments if p.cashbox_id})
        for s in sales:
            debt = sum((Decimal(p.amount) for p in s.payments if p.payment_type == PaymentType.DEBT), Decimal("0"))
            paid = sum((Decimal(p.amount) for p in s.payments if p.payment_type != PaymentType.DEBT), Decimal("0"))
            entries.append(CustomerHistoryEntry(
                kind="SALE", id=s.id, external_id=s.external_id,
                at=getattr(s, "sold_at", None) or s.created_at,
                total_amount=s.total_amount, debt_amount=debt, paid_amount=paid,
                status=getattr(s.status, "value", s.status),
                items=[HistoryItem(
                    product_id=i.product_id, product_external_id=products.get(i.product_id),
                    quantity=i.quantity, price=i.price, discount=i.discount or Decimal("0"), amount=i.amount,
                    returned_quantity=returned.get((s.id, i.product_id), Decimal("0")),
                ) for i in s.items],
                payments=[HistoryPayment(
                    payment_type=p.payment_type, amount=p.amount, cashbox_id=p.cashbox_id,
                    cashbox_external_id=cashboxes.get(p.cashbox_id) if p.cashbox_id else None,
                ) for p in s.payments],
            ))

    if "RETURN" in kinds:
        sale_ids = sale_base.with_only_columns(Sale.id).scalar_subquery()
        when = func.coalesce(SaleReturn.returned_at, SaleReturn.created_at)
        q = (select(SaleReturn).options(selectinload(SaleReturn.items), selectinload(SaleReturn.payments))
             .where(SaleReturn.sale_id.in_(sale_ids)).order_by(SaleReturn.id.desc()))
        if date_from is not None:
            q = q.where(when >= date_from)
        if date_to is not None:
            q = q.where(when <= date_to)
        returns = (await session.execute(q.limit(take))).scalars().all()
        sales_by_id = await _codes(session, Sale, {r.sale_id for r in returns})
        products = await _codes(session, Product, {i.product_id for r in returns for i in r.items})
        cashboxes = await _codes(session, Cashbox, {p.cashbox_id for r in returns for p in r.payments if p.cashbox_id})
        for r in returns:
            entries.append(CustomerHistoryEntry(
                kind="RETURN", id=r.id, external_id=r.external_id,
                at=r.returned_at or r.created_at, status=r.status or "COMPLETED",
                total_amount=r.total_amount, debt_amount=r.debt_amount or Decimal("0"), paid_amount=r.paid_amount,
                sale_id=r.sale_id, sale_external_id=sales_by_id.get(r.sale_id), note=r.reason,
                items=[HistoryItem(
                    product_id=i.product_id, product_external_id=products.get(i.product_id),
                    quantity=i.quantity, price=i.price, discount=i.discount or Decimal("0"), amount=i.amount,
                ) for i in r.items],
                payments=[HistoryPayment(
                    payment_type=p.payment_type, amount=p.amount, cashbox_id=p.cashbox_id,
                    cashbox_external_id=cashboxes.get(p.cashbox_id) if p.cashbox_id else None,
                ) for p in r.payments],
            ))

    if "PAYMENT" in kinds:
        q = (select(CustomerTransaction)
             .where(CustomerTransaction.customer_id == customer_id,
                    CustomerTransaction.transaction_type == CustomerTransactionType.PAYMENT)
             .order_by(CustomerTransaction.id.desc()))
        if date_from is not None:
            q = q.where(CustomerTransaction.created_at >= date_from)
        if date_to is not None:
            q = q.where(CustomerTransaction.created_at <= date_to)
        payments = (await session.execute(q.limit(take))).scalars().all()
        cashboxes = await _codes(session, Cashbox, {t.cashbox_id for t in payments if t.cashbox_id})
        for t in payments:
            entries.append(CustomerHistoryEntry(
                kind="PAYMENT", id=t.id, external_id=f"TX-{t.id}", at=t.created_at,
                total_amount=t.amount, debt_amount=Decimal("0"), paid_amount=t.amount,
                payment_type=t.payment_type, cashbox_id=t.cashbox_id,
                cashbox_external_id=cashboxes.get(t.cashbox_id) if t.cashbox_id else None, note=t.note,
            ))

    entries.sort(key=lambda e: (e.at, e.id), reverse=True)
    return entries[skip:skip + limit]
