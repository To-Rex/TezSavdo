"""Kitchen v2 — to'lovdan keyingi pul harakatlari (spec v2 U05–U07): qaytarish (E45) va to'lovdan keyingi
reversal uchun umumiy hisob-kitob. Review 2026-11-01 (R1, R2, R5) bo'yicha qarz va hisob chegarasi HUJJAT kesimida.

- **Qator qiymati** settle paytida muzlaydi: `item.amount` (chegirmadan keyin) + `item.service_amount`
  (xizmat haqi ulushi), `item.settled_qty` — to'langan miqdor. Qisman qaytarish kumulyativ hisoblanadi:
  `q2(total × (qaytarilgan + q) / settled) − avval qaytarilgan summa`, har qadamda 0 ≤ summa ≤ qolgan qiymat;
  oxirgi qism qolganini oladi — yig'indi hech qachon qator qiymatidan oshmaydi va aynan unga teng tugaydi (R5).
  `settled_qty` bo'lmagan (eski) buyurtmada avvalgidek `miqdor × narx`.
- **Qarz-birinchi, lekin faqat SHU buyurtma qarzi** (R1): qaytariladigan summa avval shu sotuv hujjatining
  haqiqiy qolgan qarzidan ayiriladi — `debt_ledger` (sotuv kesimidagi jurnal: berilgan qarz − shu sotuvga
  biriktirilgan undirishlar − avvalgi qaytarishlar). Mijozning boshqa buyurtmadagi qarzi hisobga olinmaydi:
  A buyurtma qarzi undirilgan bo'lsa, A dan qaytarish B qarzini kamaytirmaydi — pul bilan qaytariladi.
- **Hisob (kassa) chegarasi** (R2): har bir to'lov hisobi bo'yicha qaytarish ≤ shu sotuvga tushgan pul
  + aynan shu sotuv qarzi uchun SHU hisobga undirilgan pul − avvalgi pulli qaytarishlar. Umumiy «hovuz» yo'q:
  naqd undirilgan qarz karta hisobidan qaytarilmaydi; boshqa buyurtma puli aralashmaydi.
- **Ombor**: retail omborga faqat RESTOCK (va tayyorlanmagan RELEASE) miqdori qaytadi; WASTE/NO_RESTOCK
  omborni oshirmaydi (`create_return_idempotent(restock=...)`).
"""
from __future__ import annotations

from decimal import Decimal
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.kitchen.models import KitchenOrder, KitchenOrderItem
from apps.kitchen.v2 import debt_ledger as L
from apps.kitchen.v2 import errors as E
from apps.kitchen.v2.models import KitchenOrderReturn
from apps.kitchen.v2.transport import Ctx, money_str, q2, q3
from apps.sale.models import RETURN_STATUS_CANCELLED, Payment, PaymentType, ReturnPayment, Sale, SaleReturn
from apps.sale.schemas import ReturnCreate, ReturnItemCreate, ReturnPaymentCreate
from apps.sale.services import create_return_idempotent

ZERO = Decimal("0")
MONEY_TYPES = ("CASH", "CARD", "TRANSFER", "OTHER")


def _ptype(value) -> str:
    return str(getattr(value, "value", value))


# ---------- qator qiymati ----------
async def paid_refunds_by_item(session: AsyncSession, order_id: int) -> dict[int, tuple[Decimal, Decimal]]:
    """To'lovdan keyingi qaytarishlar (SaleReturn bilan) — qator bo'yicha (miqdor, summa)."""
    out: dict[int, tuple[Decimal, Decimal]] = {}
    rows = (await session.execute(select(KitchenOrderReturn).where(
        KitchenOrderReturn.order_id == order_id, KitchenOrderReturn.sale_return_id.is_not(None)))).scalars().all()
    for r in rows:
        for line in r.items or []:
            iid = int(line.get("item_id") or 0)
            qty, amt = out.get(iid, (ZERO, ZERO))
            out[iid] = (qty + q3(line.get("quantity") or 0), amt + q2(line.get("amount") or 0))
    return out


def line_total(item: KitchenOrderItem) -> Decimal:
    """Qatorning to'langan qiymati: chegirmadan keyingi summa + xizmat haqi ulushi."""
    return q2(item.amount) + q2(getattr(item, "service_amount", 0) or 0)


def refund_value(item: KitchenOrderItem, qty: Decimal, refunded: tuple[Decimal, Decimal]) -> Decimal:
    """`qty` birlikning to'langan qiymati. Oxirgi qism qolgan summani oladi (yig'indi aynan teng)."""
    settled = getattr(item, "settled_qty", None)
    if settled is None or q3(settled) <= 0:
        return q2(q3(qty) * q2(item.price))               # eski (settled_qty siz) buyurtma — avvalgidek
    done_qty, done_amt = q3(refunded[0]), q2(refunded[1])
    total = line_total(item)
    left_qty = q3(settled) - done_qty
    left_amt = max(ZERO, total - done_amt)
    if q3(qty) > left_qty:
        raise E.conflict("QTY_EXCEEDS_BUCKET", "Qaytarish to'langan miqdordan ko'p",
                         {"item_id": item.id, "bucket": "PAID", "available": str(left_qty), "requested": str(q3(qty))})
    if q3(qty) == left_qty:
        return left_amt                                      # oxirgi qism — qolgan summa (yig'indi aynan teng)
    # Kumulyativ nishon: shu paytgacha qaytarilgan miqdor uchun qancha bo'lishi kerak edi − allaqachon qaytarilgani.
    # Har qadam 0 dan qolgan qiymatgacha — ketma-ket qisman qaytarishlar yaxlitlash bilan ham oshib ketmaydi (R5).
    target = q2(total * (done_qty + q3(qty)) / q3(settled))
    return min(left_amt, max(ZERO, target - done_amt))


# ---------- qarz (sotuv hujjati kesimida — R1) ----------
async def debt_doc(session: AsyncSession, order: KitchenOrder) -> Optional[L.DebtDoc]:
    """Shu buyurtma sotuvining qarz hujjati (`debt_ledger`): berilgan qarz, undirishlar (hisob bilan), qolgani."""
    return await L.sale_doc(session, order.customer_id, order.sale_id)


async def debt_state(session: AsyncSession, order: KitchenOrder) -> tuple[Decimal, Decimal]:
    """(shu sotuvdan QOLGAN qarz, qaytarishda qarzdan ayirsa bo'ladigan qism) — ikkalasi bir xil: hujjatning haqiqiy
    qoldig'i. Mijozning boshqa buyurtmalardagi qarzi yoki umumiy balansi hisobga olinmaydi (R1)."""
    doc = await debt_doc(session, order)
    left = doc.outstanding if doc is not None else ZERO
    return left, left


async def debt_capacity(session: AsyncSession, order: KitchenOrder) -> Decimal:
    """Shu buyurtma sotuvidan hali yopilmagan qarz."""
    return (await debt_state(session, order))[1]


# ---------- to'lov hisoblari ----------
def _key(payment_type, cashbox_id, sale: Sale) -> tuple[str, Optional[int]]:
    return _ptype(payment_type), (cashbox_id if cashbox_id is not None else sale.cashbox_id)


async def refundable_accounts(session: AsyncSession, sale: Sale, doc: Optional[L.DebtDoc] = None,
                              ) -> dict[tuple[str, Optional[int]], Decimal]:
    """(to'lov turi, kassa) → shu sotuvga tushgan pul + shu sotuv qarzi uchun shu hisobga undirilgan pul −
    avvalgi pulli qaytarishlar (R2). Qarz undirishlari — `debt_ledger` hujjatidan (`doc`)."""
    out: dict[tuple[str, Optional[int]], Decimal] = {}
    for p in (await session.execute(select(Payment).where(Payment.sale_id == sale.id))).scalars().all():
        if _ptype(p.payment_type) in ("DEBT", "BONUS"):
            continue
        k = _key(p.payment_type, p.cashbox_id, sale)
        out[k] = out.get(k, ZERO) + q2(p.amount)
    if doc is not None:
        for k, amount in doc.collected_by_account(sale.cashbox_id).items():
            out[k] = out.get(k, ZERO) + q2(amount)
    rows = (await session.execute(select(ReturnPayment).join(SaleReturn, SaleReturn.id == ReturnPayment.return_id)
                                  .where(SaleReturn.sale_id == sale.id, SaleReturn.status != RETURN_STATUS_CANCELLED))).scalars().all()
    for rp in rows:
        if _ptype(rp.payment_type) in ("DEBT", "BONUS"):
            continue
        k = _key(rp.payment_type, rp.cashbox_id, sale)
        out[k] = out.get(k, ZERO) - q2(rp.amount)
    return out


def check_allocations(allocations: list, sale: Sale, remaining: dict[tuple[str, Optional[int]], Decimal]) -> None:
    """Har hisob bo'yicha qat'iy chegara: so'ralgan ≤ shu hisobdagi qoldiq (`refundable_accounts`), aks holda
    400 REFUND_ACCOUNT_LIMIT. Hisoblar orasida «hovuz» yo'q — boshqa hisobdan tushgan pul bu hisobdan qaytmaydi (R2)."""
    asked: dict[tuple[str, Optional[int]], Decimal] = {}
    for a in allocations:
        k = _key(a.payment_type, a.cashbox_id, sale)
        asked[k] = asked.get(k, ZERO) + q2(a.amount)
    for k, amount in asked.items():
        cap = max(ZERO, remaining.get(k, ZERO))
        if amount > cap:
            raise E.bad("REFUND_ACCOUNT_LIMIT", "Bu hisob bo'yicha qaytarish shu sotuvga tushgan (va shu sotuv uchun undirilgan) puldan oshadi",
                        {"payment_type": k[0], "cashbox_id": k[1], "refundable": money_str(cap), "requested": money_str(amount)})


# ---------- to'langan buyurtmadan pul qaytarish ----------
async def paid_refund(session: AsyncSession, ctx: Ctx, order: KitchenOrder, *, op: str, total: Decimal,
                      per_product: dict[int, dict], restock: dict[int, Decimal], allocations: list,
                      reason: str) -> tuple[SaleReturn, Decimal, Decimal]:
    """SaleReturn (qarz-birinchi) — (qaytarish, qarzdan ayirilgan, pul bilan qaytarilgan)."""
    if order.sale_id is None:
        raise E.conflict("SALE_MISSING", "Buyurtma to'langan, lekin sotuv bog'lanmagan")
    sale = (await session.execute(select(Sale).where(Sale.id == order.sale_id))).scalar_one_or_none()
    if sale is None:
        raise E.conflict("SALE_MISSING", "Buyurtma sotuvi topilmadi")
    doc = await debt_doc(session, order)
    capacity = doc.outstanding if doc is not None else ZERO        # faqat SHU sotuvning qolgan qarzi (R1)
    debt_part = min(capacity, q2(total))
    money_part = q2(total - debt_part)
    alloc = sum((q2(a.amount) for a in allocations), ZERO)
    if money_part > 0 and not allocations:
        raise E.bad("REFUND_ALLOCATION_REQUIRED", "Pul bilan qaytariladigan qism uchun `refund_allocations` bering",
                    {"refund_due": money_str(money_part), "debt_reduced": money_str(debt_part)})
    if alloc != money_part:
        raise E.bad("REFUND_ALLOCATION_MISMATCH", "refund_allocations yig'indisi pul qismiga teng emas",
                    {"refund_due": money_str(money_part), "allocated": money_str(alloc)})
    if allocations:
        check_allocations(allocations, sale, await refundable_accounts(session, sale, doc))
    payments = [ReturnPaymentCreate(payment_type=PaymentType(a.payment_type), amount=q2(a.amount), cashbox_id=a.cashbox_id)
                for a in allocations if q2(a.amount) > 0]
    if debt_part > 0:
        payments.append(ReturnPaymentCreate(payment_type=PaymentType.DEBT, amount=debt_part))
    data = ReturnCreate(
        external_id=f"KR-{op}"[:100], sale_id=sale.id, total_amount=q2(total), discount_amount=ZERO, debt_amount=debt_part,
        reason=reason,
        items=[ReturnItemCreate(product_id=pid, quantity=a["quantity"], price=a["price"], discount=ZERO, amount=q2(a["amount"]))
               for pid, a in per_product.items()],
        payments=payments,
    )
    sale_return, _created = await create_return_idempotent(session, data, cashier_id=ctx.user_id, company_id=ctx.company_id,
                                                           restock=restock)
    return sale_return, debt_part, money_part


async def refund_status(session: AsyncSession, order: KitchenOrder) -> str:
    """NONE | PARTIALLY_REFUNDED | REFUNDED — to'lovdan keyingi qaytarishlar summasi bo'yicha (moliya PAID qoladi)."""
    if order.financial_status != "PAID":
        return "NONE"
    done = (await session.execute(select(func.coalesce(func.sum(KitchenOrderReturn.total_amount), 0)).where(
        KitchenOrderReturn.order_id == order.id, KitchenOrderReturn.sale_return_id.is_not(None)))).scalar()
    done = q2(done)
    if done <= 0:
        return "NONE"
    return "REFUNDED" if done >= q2(order.total_amount) else "PARTIALLY_REFUNDED"


async def refund_shares(session: AsyncSession, order: KitchenOrder, total: Decimal) -> tuple[Decimal, Decimal]:
    """Shu qaytarishdagi xizmat haqi ulushi va kamayadigan ofitsiant komissiyasi (avvalgi qaytarishlar hisobga olinadi;
    to'liq qaytgan buyurtmada qolgani olinadi)."""
    from apps.kitchen.v2 import pricing

    row = (await session.execute(select(
        func.coalesce(func.sum(KitchenOrderReturn.total_amount), 0), func.coalesce(func.sum(KitchenOrderReturn.service_amount), 0),
        func.coalesce(func.sum(KitchenOrderReturn.commission_amount), 0),
    ).where(KitchenOrderReturn.order_id == order.id, KitchenOrderReturn.sale_return_id.is_not(None)))).first()
    done_total, done_service, done_commission = q2(row[0]), q2(row[1]), q2(row[2])
    final = done_total + q2(total) >= q2(order.total_amount)
    return pricing.refund_shares(order, q2(total), done_service, done_commission, final=final)

