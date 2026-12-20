"""Kashbek bonusi bilan to'lash (to'lov turi `BONUS`) — bitta joydan.

Kassa chekning bir qismini (yoki hammasini) mijozning bonus balansidan yopadi: `payments[]` da `BONUS` qatori.
Bu pul emas — kassaga tushmaydi (qator kassasiz saqlanadi), fiskal chekka kirmaydi, smena hisobotida alohida.
Hamma yo'l (`POST /sales/`, `/sync/pos`, buyurtma qabuli, oshxona) `create_sale_idempotent` orqali o'tadi — shu
modul u yerdan chaqiriladi:

- `validate(data, settings)` — sotuvdan OLDIN: mijoz bo'lishi, kompaniyada yoqilgan bo'lishi, chekdan va foiz
  chegarasidan oshmasligi (400, tuzilgan `detail`: code/message/details);
- `spend(session, sale, customer, amount)` — mijoz qulflangan holda: balans yetarlimi (409 BONUS_INSUFFICIENT),
  `SPEND` harakati (manfiy), `bonus_balance` kamayadi, 1C navbatiga `BONUS` bo'lib tushadi;
- `refund_for_cancel(...)` — sotuv storno: ishlatilgan bonus qaytadi, shu sotuvdan hisoblangan kashbek qaytarib
  olinadi (balansdan oshmagan qismi);
- `credit_for_return(...)` / `reclaim_for_return_cancel(...)` — qaytarishda `BONUS` qatori: pul emas, bonus
  balansiga qaytadi; qaytarish bekor qilinsa yana yechiladi.

Harakatlar ishorali: ACCRUAL (+), SPEND (−), EXPIRE (−), CORRECTION (±) — `customers.bonus_balance` ularning yig'indisi.
Keshbek muddati (`apps/cashback/expiry.py`): har amal oldidan `expiry.settle` — muddati o'tgan bonus kuyadi (to'lovga
yaramaydi); sarf eng avval kuyadigan partiyadan; qaytgan bonus o'z partiyasiga (o'sha muddat bilan) qaytadi.
Kashbek hisoblash (`service.accrue_for_sale`) bonus bilan to'langan qismga bonus bermaydi.
"""
from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Iterable, Optional

from fastapi import HTTPException
from sqlalchemy import func, select, update as sa_update
from sqlalchemy.ext.asyncio import AsyncSession

from apps.cashback import expiry
from apps.cashback.models import CustomerBonusTransaction
from apps.customer.models import Customer

_TWO = Decimal("0.01")
BONUS = "BONUS"


def money(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(_TWO, ROUND_HALF_UP)


def _ptype(payment) -> str:
    t = getattr(payment, "payment_type", payment)
    return str(getattr(t, "value", t) or "").upper()


def bonus_total(payments: Iterable) -> Decimal:
    """`payments[]` dagi BONUS qatorlar yig'indisi (so'm)."""
    return money(sum((Decimal(str(p.amount)) for p in payments if _ptype(p) == BONUS), Decimal("0")))


# ---------- sozlamalar ----------
async def settings(session: AsyncSession, company_id: Optional[int] = None) -> dict:
    """Kompaniya sozlamalari: `{"enabled": bool, "max_percent": int}`. Kompaniya qatori topilmasa — standart
    (yoqilgan, chegarasiz). Tenant bazasida bitta kompaniya — `company_id` berilmasa birinchi qator."""
    from apps.company.models import Company

    q = select(Company.bonus_pay_enabled, Company.bonus_pay_max_percent)
    if company_id is not None:
        q = q.where(Company.id == company_id)
    row = (await session.execute(q.order_by(Company.id).limit(1))).first()
    if row is None:
        return {"enabled": True, "max_percent": 0}
    enabled, max_percent = row
    return {"enabled": bool(enabled) if enabled is not None else True,
            "max_percent": max(0, min(100, int(max_percent or 0)))}


def max_bonus_for(total: Decimal, max_percent: int) -> Decimal:
    """Chekning bonus bilan yopilishi mumkin bo'lgan eng katta qismi (0 — chegara yo'q → butun chek)."""
    total = money(total)
    if not max_percent or max_percent >= 100:
        return total
    return money(total * Decimal(max_percent) / Decimal("100"))


def _err(status: int, code: str, message: str, **details) -> HTTPException:
    return HTTPException(status_code=status, detail={
        "code": code, "message": message,
        "details": {k: (str(v) if isinstance(v, Decimal) else v) for k, v in details.items()}})


# ---------- sotuv ----------
async def validate(session: AsyncSession, data, company_id: Optional[int]) -> Decimal:
    """Sotuvdan oldin BONUS qatorlarini tekshiradi; bonus yig'indisini qaytaradi (0 — bonus yo'q).
    Hech narsa yozilmagan payt — xato bo'lsa sotuvning hech qanday izi qolmaydi."""
    bonus = bonus_total(data.payments)
    if bonus <= 0:
        return Decimal("0")
    if data.customer_id is None:
        raise _err(400, "BONUS_NEEDS_CUSTOMER", "Bonus bilan to'lash uchun mijoz tanlanishi kerak")
    conf = await settings(session, company_id)
    if not conf["enabled"]:
        raise _err(400, "BONUS_PAY_DISABLED", "Bonus bilan to'lash bu kompaniyada o'chirilgan")
    total = money(data.total_amount)
    if bonus > total:
        raise _err(400, "BONUS_EXCEEDS_TOTAL",
                   f"Bonus ({bonus:f}) chek summasidan ({total:f}) oshib ketdi", bonus=bonus, total=total)
    limit = max_bonus_for(total, conf["max_percent"])
    if bonus > limit:
        raise _err(400, "BONUS_LIMIT_EXCEEDED",
                   f"Bonus bilan chekning ko'pi bilan {conf['max_percent']}% ({limit:f} so'm) yopiladi, so'ralgan {bonus:f}",
                   bonus=bonus, limit=limit, max_percent=conf["max_percent"], total=total)
    return bonus


async def spend(session: AsyncSession, sale, customer: Customer, amount: Decimal) -> Optional[CustomerBonusTransaction]:
    """Mijoz bonusidan `amount` yechadi — `SPEND` (manfiy) harakati, balans, 1C navbati. Mijoz qatori chaqiruvchi
    tomonidan `FOR UPDATE` bilan o'qilgan bo'lishi kerak (poyga: ikki kassa bir bonusni ikki marta ishlatmasin).
    Idempotent: `CBS-<sotuv>` allaqachon bo'lsa hech narsa qilmaydi."""
    from apps.cashback.service import queue_for_1c

    amount = money(amount)
    if amount <= 0:
        return None
    ext = f"CBS-{sale.external_id}"
    if (await session.execute(select(CustomerBonusTransaction.id).where(CustomerBonusTransaction.external_id == ext))).first():
        return None
    # Muddati o'tgan bonus shu yerda kuyadi — to'lovga faqat amaldagi qoldiq yaraydi
    await expiry.settle(session, customer)
    balance = money(customer.bonus_balance)
    if balance < amount:
        raise _err(409, "BONUS_INSUFFICIENT",
                   f"Mijoz bonusi yetarli emas: balans {balance:f}, so'ralgan {amount:f}",
                   balance=balance, requested=amount, customer_id=customer.id)
    tx = CustomerBonusTransaction(
        customer_id=customer.id, sale_id=sale.id, external_id=ext, kind="SPEND", amount=-amount,
        note=f"Bonus bilan to'lov: sotuv {sale.external_id}",
    )
    session.add(tx)
    await session.execute(sa_update(Customer).where(Customer.id == customer.id)
                          .values(bonus_balance=Customer.bonus_balance - amount))
    customer.bonus_balance = balance - amount
    await session.flush()
    await expiry.consume(session, customer, tx, amount)
    await queue_for_1c(session, tx)
    return tx


async def paid_with_bonus(session: AsyncSession, sale_id: int) -> Decimal:
    """Sotuvda bonus bilan to'langan summa (faol BONUS to'lov qatorlari)."""
    from apps.sale.models import Payment, PaymentStatus, PaymentType

    value = await session.scalar(
        select(func.coalesce(func.sum(Payment.amount), 0))
        .where(Payment.sale_id == sale_id, Payment.payment_type == PaymentType.BONUS,
               Payment.status == PaymentStatus.COMPLETED))
    return money(value)


# ---------- storno / qaytarish ----------
async def _correction(session: AsyncSession, customer: Customer, sale_id: Optional[int], ext: str,
                      amount: Decimal, note: str, *, restore_from: Iterable[int] = (),
                      prefer: Iterable[int] = ()) -> Optional[CustomerBonusTransaction]:
    """CORRECTION (±) harakati + balans + partiyalar + 1C navbati; `ext` bo'yicha idempotent. Chaqiruvchi avval
    `expiry.settle` qilgan bo'ladi. Musbat — `restore_from` sarflari yechgan partiyalarga qaytadi; manfiy — avval
    `prefer` harakatlari ochgan partiyalardan, keyin eng avval kuyadiganidan yechiladi."""
    from apps.cashback.service import queue_for_1c

    amount = money(amount)
    if amount == 0:
        return None
    if (await session.execute(select(CustomerBonusTransaction.id).where(CustomerBonusTransaction.external_id == ext))).first():
        return None
    tx = CustomerBonusTransaction(customer_id=customer.id, sale_id=sale_id, external_id=ext,
                                  kind="CORRECTION", amount=amount, note=note[:255])
    session.add(tx)
    # Balans UPDATE dan OLDIN o'qiladi: ORM `synchronize_session` ifodani obyektga ham qo'llaydi,
    # keyin o'qilsa ikki marta qo'shilib ketadi
    before = money(customer.bonus_balance)
    await session.execute(sa_update(Customer).where(Customer.id == customer.id)
                          .values(bonus_balance=Customer.bonus_balance + amount))
    customer.bonus_balance = before + amount
    await session.flush()
    if amount > 0:
        await expiry.restore(session, customer, tx, amount, spend_tx_ids=restore_from)
    else:
        await expiry.consume(session, customer, tx, -amount, prefer_tx_ids=prefer)
    await queue_for_1c(session, tx)
    return tx


async def refund_for_cancel(session: AsyncSession, sale, customer: Customer, reason: str = "") -> tuple[Decimal, Decimal]:
    """Sotuv storno: (qaytarilgan bonus, qaytarib olingan kashbek).
    - shu sotuvda ishlatilgan bonus (SPEND) mijozga to'liq qaytadi;
    - shu sotuvdan hisoblangan kashbek (ACCRUAL) qaytarib olinadi — mijoz uni allaqachon sarflagan bo'lsa,
      balansdagi qismi (balans manfiyga tushmaydi); muddati tugab kuyib bo'lgan qismi ikkinchi marta olinmaydi.
    Ishlatilgan bonus o'z partiyalariga, o'sha muddati bilan qaytadi (kuyib bo'lgani — qisqa qo'shimcha muddat)."""
    await expiry.settle(session, customer)
    rows = (await session.execute(
        select(CustomerBonusTransaction).where(CustomerBonusTransaction.sale_id == sale.id,
                                               CustomerBonusTransaction.customer_id == customer.id,
                                               CustomerBonusTransaction.kind.in_(("SPEND", "ACCRUAL")))
        .order_by(CustomerBonusTransaction.id))).scalars().all()
    spent = money(sum((-Decimal(r.amount) for r in rows if r.kind == "SPEND"), Decimal("0")))
    accrued = money(sum((Decimal(r.amount) for r in rows if r.kind == "ACCRUAL"), Decimal("0")))
    tail = f": {reason}" if reason else ""
    refunded = Decimal("0")
    if spent > 0:
        tx = await _correction(session, customer, sale.id, f"CBX-{sale.external_id}", spent,
                               f"Sotuv bekor qilindi {sale.external_id} — bonus qaytarildi{tail}",
                               restore_from=[r.id for r in rows if r.kind == "SPEND"])
        refunded = spent if tx is not None else Decimal("0")
    revoked = Decimal("0")
    if accrued > 0:
        accrual_ids = [r.id for r in rows if r.kind == "ACCRUAL"]
        take = min(accrued - await expiry.burned_of(session, accrual_ids), money(customer.bonus_balance))
        if take > 0:
            tx = await _correction(session, customer, sale.id, f"CBV-{sale.external_id}", -take,
                                   f"Sotuv bekor qilindi {sale.external_id} — kashbek qaytarib olindi{tail}",
                                   prefer=accrual_ids)
            revoked = take if tx is not None else Decimal("0")
    return refunded, revoked


async def credit_for_return(session: AsyncSession, sale_return, sale, customer: Customer, amount: Decimal) -> Decimal:
    """Qaytarishning BONUS qatori: pul berilmaydi — mijoz bonus balansiga qaytadi (shu sotuvda bonus yechilgan
    partiyalarga, o'sha muddati bilan)."""
    await expiry.settle(session, customer)
    spend_ids = (await session.execute(
        select(CustomerBonusTransaction.id).where(CustomerBonusTransaction.sale_id == sale.id,
                                                  CustomerBonusTransaction.customer_id == customer.id,
                                                  CustomerBonusTransaction.kind == "SPEND"))).scalars().all()
    tx = await _correction(session, customer, sale.id, f"CBR-{sale_return.external_id}", amount,
                           f"Qaytarish {sale_return.external_id} — bonusga qaytarildi", restore_from=spend_ids)
    return money(amount) if tx is not None else Decimal("0")


async def reclaim_for_return_cancel(session: AsyncSession, sale_return, sale, customer: Customer, amount: Decimal) -> Decimal:
    """Qaytarish storno: bonusga qaytarilgan summa yana yechiladi. Balans yetmasa — ValueError (chaqiruvchi
    ReturnCancelError ga aylantiradi): mijoz bonusni allaqachon ishlatgan, bekor qilib bo'lmaydi. Qaytarilgan
    bonusning muddati tugab kuyib bo'lgan qismi qayta yechilmaydi (u allaqachon yo'q)."""
    amount = money(amount)
    if amount <= 0:
        return Decimal("0")
    ext = f"CBRX-{sale_return.external_id}"
    if (await session.execute(select(CustomerBonusTransaction.id).where(CustomerBonusTransaction.external_id == ext))).first():
        return Decimal("0")
    await expiry.settle(session, customer)
    credit_ids = (await session.execute(
        select(CustomerBonusTransaction.id).where(CustomerBonusTransaction.external_id == f"CBR-{sale_return.external_id}")
    )).scalars().all()
    spend_ids = (await session.execute(
        select(CustomerBonusTransaction.id).where(CustomerBonusTransaction.sale_id == sale.id,
                                                  CustomerBonusTransaction.customer_id == customer.id,
                                                  CustomerBonusTransaction.kind == "SPEND"))).scalars().all()
    burned = await expiry.burned_of(session, credit_ids) + await expiry.burned_after_restore(session, spend_ids)
    amount = max(Decimal("0"), amount - burned)
    if amount <= 0:
        return Decimal("0")
    if money(customer.bonus_balance) < amount:
        raise ValueError(
            f"{sale_return.external_id}: qaytarishda bonusga {amount:f} so'm qaytarilgan edi, mijoz balansida "
            f"{money(customer.bonus_balance):f} qoldi — bekor qilib bo'lmaydi")
    tx = await _correction(session, customer, sale.id, ext, -amount,
                           f"Qaytarish bekor qilindi {sale_return.external_id} — bonus qayta yechildi", prefer=credit_ids)
    return amount if tx is not None else Decimal("0")
