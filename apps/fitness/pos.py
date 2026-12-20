"""Fitnes POS — mahsulot sotuvi (`FUNKSIONALLIK` §9, §17 invariantlar).

**Mavjud yo'l bilan yozadi:** har sotuv `create_sale_idempotent` orqali oddiy `sales` hujjati
(ombor harakati, qarz, fiskal, 1C navbati, keshbek — hammasi mavjud kod). Fitnes faqat ustiga
qo'shadi: smenaga bog'lash (`fitness_shift_id`), dirеktor bekor qilishi, qoldiq tekshiruvi.

Muayyan qoidalar (§9, §17 dan):
  * savat bo'sh — rad;
  * ochiq smena shart (`no_shift`);
  * tovar faol (`product_inactive`);
  * **qoldiq atomar**: bitta tovar yetmasa BUTUN sotuv bloklanadi (qismiy sotuv YO'Q) — `out_of_stock`;
  * `sum(splits) == total` (±1) — summasi mos (`amount_mismatch`);
  * chegirma «Sotuv (POS) chegirma chegarasi» dan oshsa bloklanadi (tasdiqqa YUBORILMAYDI — §9); administrator
    (`DIRECTOR_ROLES`: ADMIN / SUPERADMIN) chegaradan ozod;
  * bekor qilish faqat dirеktor, sabab majburiy, ombor qaytariladi.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.fitness import rules as rl
from apps.fitness import service as fsvc
from apps.fitness.models import FitnessShift
from apps.product.models import Product
from apps.warehouse.models import Stock, Warehouse

ZERO = Decimal("0")

#: Chegirma chegarasidan ozod va sotuvni bekor qila oladigan rollar (`users.user_type`). `UserType` da `DIRECTOR`
#: YO'Q — avvalgi `role != "DIRECTOR"` sharti hech qachon bajarilmay, administrator ham chegaradan (standart 10%)
#: oshira olmasdi (2026-12-04 topildi). Abonement chegirmasiga bu tegmaydi — u cheklanmagan (`docs/FITNESS.md` 8).
DIRECTOR_ROLES = frozenset({"ADMIN", "SUPERADMIN"})


def is_director(role: Optional[str]) -> bool:
    return str(role or "").upper() in DIRECTOR_ROLES


class PosError(Exception):
    """POS biznes-xatosi: `code` (o'zgarmas), matn, HTTP status."""

    def __init__(self, code: str, message: str, status: int = 422):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


@dataclass
class CartLine:
    product_id: int
    quantity: Decimal


@dataclass
class PosLine:
    product_id: int
    name: str
    quantity: Decimal
    price: Decimal
    cost: Decimal
    stock: Decimal
    line_total: Decimal


async def _stock_on_hand(session: AsyncSession, product_id: int) -> Decimal:
    """Tovarning jami qoldig'i (barcha omborlar) — POS tekshiruvi uchun."""
    total = (await session.execute(
        select(Stock.quantity).where(Stock.product_id == product_id)
    )).scalars().all()
    return sum((Decimal(q or 0) for q in total), ZERO)


async def prepare_cart(
    session: AsyncSession,
    lines: list[CartLine],
    *,
    discount_amount: Decimal = ZERO,
    role: str = "reception",
) -> tuple[list[PosLine], Decimal, Decimal, Decimal]:
    """Savatni tekshiradi va hisoblaydi — HECH NARSA YOZMAYDI.

    Qaytaradi: (qatorlar, subtotal, chegirma, jami). Xato — `PosError`:
      `empty_cart` · `invalid_quantity` · `not_found` · `product_inactive` ·
      `out_of_stock` (QISMIY SOTUV YO'Q) · `discount_limit`.
    """
    if not lines:
        raise PosError("empty_cart", "Savat bo'sh", 400)

    merged: dict[int, Decimal] = {}
    for line in lines:
        if line.quantity is None or Decimal(line.quantity) <= 0:
            raise PosError("invalid_quantity", "Miqdor 0 dan katta bo'lishi kerak", 400)
        merged[line.product_id] = merged.get(line.product_id, ZERO) + Decimal(line.quantity)

    rules = await fsvc.rules_for(session)
    from sqlalchemy.orm import selectinload
    rows = (await session.execute(
        select(Product).options(selectinload(Product.prices)).where(Product.id.in_(list(merged.keys())))
    )).scalars().all()
    by_id = {p.id: p for p in rows}

    out: list[PosLine] = []
    subtotal = ZERO
    for product_id, qty in merged.items():
        product = by_id.get(product_id)
        if product is None or product.deleted_at is not None:
            raise PosError("not_found", f"Tovar topilmadi (#{product_id})", 404)
        if not product.is_active:
            raise PosError("product_inactive", f"«{product.name}» nofaol — sotilmaydi", 409)
        price = Decimal(_price_of(product))
        if price <= ZERO:
            raise PosError("pricing", f"«{product.name}» narxi kiritilmagan", 422)
        on_hand = await _stock_on_hand(session, product.id)
        # QISMIY SOTUV YO'Q: bitta tovar yetmasa butun sotuv bloklanadi
        if on_hand < qty:
            raise PosError("out_of_stock",
                           f"«{product.name}»: omborda {_fmt(on_hand)} dona qoldi ({_fmt(qty)} so'ralgan)",
                           409)
        line_total = (price * qty).quantize(Decimal("1"))
        subtotal += line_total
        out.append(PosLine(
            product_id=product.id, name=product.name or "", quantity=qty, price=price,
            cost=Decimal(product.cost_price or 0), stock=on_hand, line_total=line_total,
        ))

    discount = max(ZERO, min(Decimal(discount_amount or 0), subtotal))
    if not is_director(role) and subtotal > ZERO:
        percent = (discount * Decimal("100") / subtotal).quantize(Decimal("0.01"))
        if percent > Decimal(rules.reception_discount_limit):
            raise PosError(
                "discount_limit",
                f"Chegirma {rules.reception_discount_limit}% dan oshmasin (kiritildi: {percent}%)",
                422,
            )
    return out, subtotal, discount, subtotal - discount


def _price_of(product: Product) -> Decimal:
    prices = getattr(product, "prices", None) or []
    for p in prices:
        if getattr(p, "price", None):
            return Decimal(p.price)
    return ZERO


def _fmt(value: Decimal) -> str:
    return f"{Decimal(value or 0):,.0f}".replace(",", " ")


async def checkout(
    session: AsyncSession,
    *,
    lines: list[CartLine],
    splits: list[tuple[str, Decimal]],
    user,
    branch_id: Optional[int],
    customer_id: Optional[int] = None,
    discount_amount: Decimal = ZERO,
    note: Optional[str] = None,
    warehouse_id: Optional[int] = None,
    cash_given: Optional[Decimal] = None,
    client_ref: Optional[str] = None,
    debt_due_date: Optional[date] = None,
) -> tuple[object, list[PosLine]]:
    """Sotuvni yaratadi — `create_sale_idempotent` orqali (ombor, fiskal, 1C, keshbek).

    To'lov qatorlari (`splits`): `cash` · `terminal` · `p2p` va (veb-kassa, 2026-12-04) `debt` — nasiya, `bonus` —
    keshbek. Ikkalasi ham mijozsiz rad etiladi; qarzga sotuvda kompaniya sozlamasi `debt_due_required` yoqilgan
    bo'lsa qaytarish sanasi shart (kassa dasturi qoidasi). `cash_given` — mijoz bergan naqd (qaytim chekda
    ko'rinadi; to'lov qatorida sof summa). `client_ref` — sahifa har sotuvga beradigan kalit: tugma ikki marta
    bosilsa yoki tarmoq uzilib qayta yuborilsa ikkinchi sotuv yaratilmaydi (`create_sale_idempotent`).

    Xato: `no_shift` (ochiq smena yo'q) · `amount_mismatch` (±1) · `customer_required` · `due_date_required` va
    `prepare_cart` xatolari. Commit — chaqiruvchi qiladi.
    """
    shift = await fsvc.current_shift(session, branch_id)
    if shift is None:
        raise PosError("no_shift", "Smena ochilmagan — avval kassada smena oching", 422)
    ref = "".join(ch for ch in str(client_ref or "") if ch.isalnum() or ch in "-_")[:40]
    if ref:
        # takroriy yuborish (ikki marta bosildi / javob yetib kelmadi) — mavjud sotuv qaytadi. Qoldiq tekshiruvidan
        # OLDIN: aks holda birinchi sotuv qoldiqni olgan bo'lsa takror «omborda yo'q» deb rad etilardi
        existing = await _sale_by_external(session, f"FITPOS-{shift.id}-{ref}")
        if existing is not None:
            return existing, await _lines_of(session, existing)

    role = str(getattr(getattr(user, "user_type", None), "value", "") or "").upper()
    prepared, subtotal, discount, total = await prepare_cart(
        session, lines, discount_amount=discount_amount, role=role
    )

    paid = sum((Decimal(amount) for _t, amount in splits), ZERO)
    if abs(paid - total) > 1:
        raise PosError("amount_mismatch",
                       f"To'lov summasi mos emas: jami {_fmt(total)}, to'langan {_fmt(paid)}", 422)
    kinds = {_payment_type(method) for method, amount in splits if Decimal(amount) > 0}
    if kinds & {"DEBT", "BONUS"} and not customer_id:
        raise PosError("customer_required", "Nasiya yoki keshbek uchun mijozni tanlang", 422)
    debt = sum((Decimal(a) for m, a in splits if _payment_type(m) == "DEBT"), ZERO)
    if debt > 0 and debt_due_date is None and await _debt_due_required(session, getattr(user, "company_id", None)):
        raise PosError("due_date_required", "Qarzni qaytarish sanasini tanlang", 422)
    cash = sum((Decimal(a) for m, a in splits if _payment_type(m) == "CASH"), ZERO)
    given = Decimal(cash_given) if cash_given is not None and Decimal(cash_given) >= cash else None
    if given is not None and given - cash > 0 and cash <= 0:
        raise PosError("change_without_cash", "Qaytim faqat naqd puldan beriladi", 422)

    # Ombor — bitta ombor tanlansa shu, aks holda filialning asosiy ombori
    if warehouse_id is None:
        warehouse_id = (await session.execute(
            select(Warehouse.id).where(
                Warehouse.deleted_at.is_(None),
                (Warehouse.branch_id == branch_id) if branch_id else True,  # noqa: SIM210
            ).order_by(Warehouse.id).limit(1)
        )).scalar_one_or_none()

    from apps.sale.schemas import PaymentCreate, SaleCreate, SaleItemCreate
    from apps.sale.services import create_sale_idempotent

    item_payload = [
        SaleItemCreate(
            product_id=line.product_id, quantity=line.quantity, price=line.price,
            discount=ZERO, amount=line.line_total,
        )
        for line in prepared
    ]
    # Chegirma — sotuv darajasida (`discount_amount`); qatorlar yig'indisi total_amount ga mos
    payment_payload = [
        PaymentCreate(payment_type=_payment_type(method), amount=Decimal(amount))
        for method, amount in splits if Decimal(amount) > 0
    ]
    import time as _time
    external_id =f"FITPOS-{shift.id}-{ref}" if ref else f"FITPOS-{shift.id}-{int(_time.time() * 1000)}"
    data = SaleCreate(
        external_id=external_id,
        branch_id=branch_id,
        warehouse_id=warehouse_id,
        customer_id=customer_id,
        total_amount=total,
        discount_amount=discount,
        # chekdagi «To'landi» / «Qaytim»: mijoz bergan naqd va qaytgani (to'lov qatorlari — sof summa)
        cash_received=(paid - cash + given) if given is not None else paid,
        change_amount=(given - cash) if given is not None else max(ZERO, paid - total),
        items=item_payload,
        payments=payment_payload,
        comment=(note or None),
        origin="FITNESS",
        debt_due_date=debt_due_date if debt > 0 else None,
    )
    sale, created = await create_sale_idempotent(
        session, data, cashier_id=getattr(user, "id", None), company_id=getattr(user, "company_id", None),
        cashier_branch_id=branch_id, origin="FITNESS",
    )
    sale.fitness_shift_id = shift.id
    # To'lov qatorlarini ham smenaga bog'laymiz (kutilgan naqd shundan hisoblanadi).
    # `sale.payments` lazy — hali yuklanmagan bo'lsa so'rov bilan olamiz (async lazy-load yo'q).
    from sqlalchemy import update as sa_update

    from apps.sale.models import Payment

    await session.execute(
        sa_update(Payment).where(Payment.sale_id == sale.id).values(cash_shift_id=shift.id)
    )
    await session.flush()
    return sale, prepared


_PAYMENT_MAP = {
    "cash": "CASH", "naqd": "CASH",
    "terminal": "CARD", "card": "CARD", "karta": "CARD",
    "p2p": "TRANSFER", "transfer": "TRANSFER", "o'tkazma": "TRANSFER",
    # veb-kassa (2026-12-04): nasiya va keshbek — ikkalasi ham faqat mijoz bilan (`checkout` tekshiradi)
    "debt": "DEBT", "nasiya": "DEBT",
    "bonus": "BONUS", "keshbek": "BONUS",
}

#: veb-kassa qabul qiladigan to'lov kalitlari (sahifa shu tartibda chizadi)
SPLIT_KEYS = ("cash", "terminal", "p2p", "bonus", "debt")


def _payment_type(method: str) -> str:
    return _PAYMENT_MAP.get((method or "").strip().lower(), "CASH")


async def _sale_by_external(session: AsyncSession, external_id: str):
    from apps.sale.models import Sale

    return (await session.execute(select(Sale).where(Sale.external_id == external_id))).scalar_one_or_none()


async def _lines_of(session: AsyncSession, sale) -> list[PosLine]:
    """Mavjud sotuv qatorlari — takroriy yuborishga chek ko'rinishi uchun."""
    from apps.sale.models import SaleItem

    items = (await session.execute(select(SaleItem).where(SaleItem.sale_id == sale.id).order_by(SaleItem.id))
             ).scalars().all()
    return [PosLine(product_id=i.product_id, name=i.product_name or f"#{i.product_id}", quantity=Decimal(i.quantity),
                    price=Decimal(i.price), cost=Decimal(i.cost_price or 0), stock=ZERO,
                    line_total=Decimal(i.amount)) for i in items]


async def _debt_due_required(session: AsyncSession, company_id: Optional[int]) -> bool:
    """Kompaniya sozlamasi «qarzga sotuvda sana majburiy» (standart yoqilgan — kassa bilan bir qoida)."""
    from apps.company.models import Company
    from config import tenancy

    cid = company_id or tenancy.current_tenant_id()
    if cid is None:
        return True
    value = (await session.execute(select(Company.debt_due_required).where(Company.id == cid))).scalar_one_or_none()
    return True if value is None else bool(value)


async def void_sale(session: AsyncSession, *, sale, reason: str, user) -> None:
    """Sotuvni bekor qilish — FAQAT dirектор, sabab majburiy, ombor qaytariladi.

    `sales.status` o'zgarmaydi `cancel_sale` orqali (mavjud storno yo'li — ombor, qarz, 1C, fiskal).
    """
    role = str(getattr(getattr(user, "user_type", None), "value", "") or "").upper()
    if not is_director(role):
        raise PosError("forbidden", "Sotuvni faqat administrator bekor qiladi", 403)
    if not (reason or "").strip():
        raise PosError("reason_required", "Bekor qilish sababi majburiy", 400)
    from apps.sale.services import cancel_sale

    await cancel_sale(session, sale, reason=reason.strip(),
                      cancelled_by=(getattr(user, "username", None) or f"#{getattr(user, 'id', '')}"))


async def selly_stats(session: AsyncSession, *, day: date) -> dict:
    """Bugungi POS ko'rsatkichlari — sotuv soni, summa, foyda, kam qoldiq."""
    from datetime import datetime, time as _t

    from sqlalchemy import func

    from apps.sale.models import Payment, Sale, SaleItem, SaleStatus

    start = datetime.combine(day, _t.min)
    end = datetime.combine(date.fromordinal(day.toordinal() + 1), _t.min)
    rows = (await session.execute(
        select(func.count(func.distinct(Sale.id)), func.coalesce(func.sum(Sale.total_amount), 0))
        .where(Sale.origin == "FITNESS", Sale.status == SaleStatus.COMPLETED,
               Sale.created_at >= start, Sale.created_at < end)
    )).one()
    cost = (await session.execute(
        select(func.coalesce(func.sum(SaleItem.amount), 0)).join(Sale, Sale.id == SaleItem.sale_id)
        .where(Sale.origin == "FITNESS", Sale.status == SaleStatus.COMPLETED,
               Sale.created_at >= start, Sale.created_at < end)
    )).scalar() or 0
    return {"count": int(rows[0] or 0), "total": Decimal(rows[1] or 0), "cost": Decimal(cost)}
