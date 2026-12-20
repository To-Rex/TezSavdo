"""Ta'minotchi hisob-kitobi (egasining talabi 2026-12-08).

Ta'minotchi — oddiy `customers` qatori, `is_supplier = True` (mijozlar sahifasida belgilanadi). ALOHIDA jadval
YO'Q: hisob-kitob mavjud `customer_transactions` va `customers.balance` orqali yuritiladi — bu mijoz qarzi bilan
bir mexanizm, faqat **ma'nosi teskari**:

  * MIJOZ:      musbat balans = **mijoz qarzdor** (bizga pul berishi kerak);
  * TA'MINOTCHI: musbat balans = **kompaniya qarzdor** (biz ta'minotchiga pul berishimiz kerak).

Shu sabab `record_customer_transaction` yagona yo'l bo'lib qoladi (kassa, admin panel, 1C — hammasi bir xil).

Ikki amal:
  * **Kirim (qabul)** — ta'minotchidan tovar olindi: `CORRECTION` (musbat) — kompaniya qarzi oshadi;
    birga omborga kirim (`apply_stock_change(INCOME)`, tannarx / yaroqlilik bilan) — bitta tranzaksiyada;
  * **To'lov** — ta'minotchiga pul berildi: manfiy `CORRECTION` — qarz kamayadi. `PAYMENT` ATAYLAB ishlatilmaydi:
    `tx_balance_delta(PAYMENT)` balansni +amount qiladi (mijozda to'g'ri — qarz kamayadi), lekin ta'minotchida u
    qarzni OSHIRARDI (balans teskari) — bu xato test topgan, qaytarilmasin.

Yumshatma: ombor kirimi va qarz yozuvi BITTA tranzaksiyada (biri yiqilsa ikkalasi ham qaytadi); kirim miqdori yoki
summasi ≤ 0 — rad; ta'minotchi bo'lmagan mijozga bu amallar ishlamaydi; to'lov qarz qoldig'idan oshsa — qolgani
avans bo'lib qoladi (balans manfiy bo'ladi — «biz avans berganmiz»).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.customer.models import Customer, CustomerTransactionType
from apps.customer.services import record_customer_transaction
from apps.warehouse.models import MovementType, Warehouse


@dataclass
class SupplierReceipt:
    """Ta'minotchidan kirim natijasi."""
    movement_note: str
    quantity: Decimal
    total: Decimal
    balance_after: Decimal


async def is_supplier(session: AsyncSession, customer: Customer) -> bool:
    return bool(getattr(customer, "is_supplier", False))


async def _warehouse(session: AsyncSession, company_id: Optional[int], warehouse_id: Optional[int]) -> Warehouse:
    q = select(Warehouse).where(Warehouse.deleted_at.is_(None))
    if company_id is not None:
        q = q.where(Warehouse.company_id == company_id)
    if warehouse_id is not None:
        wh = (await session.execute(q.where(Warehouse.id == warehouse_id))).scalars().first()
    else:
        wh = (await session.execute(q.order_by(Warehouse.is_main.desc(), Warehouse.id))).scalars().first()
    if wh is None:
        raise ValueError("Ombor topilmadi — avval ombor yarating")
    return wh


async def receive_from_supplier(
    session: AsyncSession,
    *,
    customer: Customer,
    product_id: int,
    quantity: Decimal,
    cost_price: Optional[Decimal],
    warehouse_id: Optional[int] = None,
    expiry_date: Optional[date] = None,
    document_id: str = "",
    note: str = "",
    company_id: Optional[int] = None,
    username: str = "",
) -> SupplierReceipt:
    """Ta'minotchi qabuli: omborga kirim + ta'minotchiga qarz (bitta tranzaksiyada). Chaqiruvchi commit qiladi."""
    from apps.warehouse import lots as lot_svc
    from apps.warehouse.services import apply_stock_change

    from apps.sync import gate

    if not await is_supplier(session, customer):
        raise ValueError("Bu mijoz ta'minotchi emas — «Ta'minotchi» belgisini qo'ying")
    if await gate.is_enabled(session, company_id):
        # 1C qoldiqni butun raqam bilan yuboradi — qo'lda qabul keyingi sinxronda qaytarilardi.
        raise ValueError("1C yoqilgan — qoldiq 1C dan keladi; qabul faqat 1C o'chirilgan kompaniyada")
    qty = Decimal(quantity or 0)
    if qty <= 0:
        raise ValueError("Miqdor noldan katta bo'lishi kerak")
    cost = Decimal(cost_price or 0)
    if cost < 0:
        raise ValueError("Tannarx manfiy bo'lmaydi")
    total = (qty * cost).quantize(Decimal("0.01"))
    if total <= 0:
        raise ValueError("Tannarx kiritilishi kerak (qabul summasi 0 bo'lmasin)")
    wh = await _warehouse(session, company_id, warehouse_id)
    lot_svc.forget_enabled(session)
    await apply_stock_change(
        session, product_id=product_id, warehouse_id=wh.id, delta=qty,
        movement_type=MovementType.INCOME, document_type="SUPPLIER_INCOME",
        document_id=document_id or None,
        note=note or f"Ta'minotchi: {getattr(customer, 'name', '')}",
        lot_cost=cost, lot_expiry=expiry_date,
    )
    tx = await record_customer_transaction(
        session, customer,
        transaction_type=CustomerTransactionType.CORRECTION,
        amount=total, company_id=company_id,
        note=(note or f"Ta'minotchidan qabul: {qty:g} × {cost:g}")[:500],
    )
    balance = Decimal(getattr(customer, "balance", 0) or 0)
    return SupplierReceipt(
        movement_note=f"{wh.name}", quantity=qty, total=total,
        balance_after=Decimal(getattr(tx, "_balance_after", balance) or balance),
    )


async def pay_supplier(
    session: AsyncSession,
    *,
    customer: Customer,
    amount: Decimal,
    cashbox_id: Optional[int] = None,
    payment_type: str = "CASH",
    note: str = "",
    company_id: Optional[int] = None,
) -> Decimal:
    """Ta'minotchiga to'lov — manfiy `CORRECTION` (qarz kamayadi; balans teskari — sabab modul izohida)."""
    if not await is_supplier(session, customer):
        raise ValueError("Bu mijoz ta'minotchi emas")
    value = Decimal(amount or 0)
    if value <= 0:
        raise ValueError("To'lov summasi noldan katta bo'lishi kerak")
    # Ta'minotchi balansi TESKARI: qarz — musbat. `PAYMENT` mijozda +amount (qarzni kamaytiradi), lekin
    # ta'minotchida u balansni OSHIRARDI (`tx_balance_delta`). Shuning uchun to'lov — MANFIY `CORRECTION`
    # (`amount` ishorasi bilan yoziladi, `tx_balance_delta` CORRECTION da ishorani saqlaydi).
    fields: dict = {}
    if cashbox_id is not None:
        fields["cashbox_id"] = cashbox_id      # qaysi kassadan to'langani — tarix uchun
    tx = await record_customer_transaction(
        session, customer,
        transaction_type=CustomerTransactionType.CORRECTION,
        amount=-value, company_id=company_id,
        note=(note or f"Ta'minotchiga to'lov ({payment_type})")[:500], **fields,
    )
    await _payment_to_1c(session, customer, tx, value, payment_type, company_id)
    return Decimal(getattr(customer, "balance", 0) or 0)


async def _payment_to_1c(session: AsyncSession, customer: Customer, tx, value: Decimal, payment_type: str,
                         company_id: Optional[int]) -> None:
    """GIBRID rejim (egasining talabi 2026-12-19: qarzni 1C ham, dastur ham yuritadi): dasturda ta'minotchiga
    to'langan pul 1C ga ham boradi — navbat `SUPPLIER_PAYMENT`, raqami `SP-<tranzaksiya id>`. To'lov shu raqam bilan
    `supplier_documents` ga ham yoziladi: 1C uni qaytarib yuborsa (o'sha raqam) takror hisoblanmaydi.

    Boshqa rejimlarda hech narsa: «1C boshqaradi»da balansni 1C `balance` bilan o'zi yozadi (avvalgidek), «dastur
    boshqaradi»da 1C yo'q."""
    import json

    from apps.customer import supplier_docs
    from apps.customer.models import SupplierDocument
    from apps.customer.services import cashbox_external_id
    from apps.sync import gate
    from apps.sync.models import SyncEntityType, SyncOperation, SyncQueue, SyncStatus
    from apps.warehouse import lots as lot_svc

    owner = customer.company_id or company_id
    if not (await gate.may_enqueue(session, owner) and await lot_svc.enabled(session)):
        return
    document = f"SP-{tx.id}"
    session.add(SupplierDocument(
        kind=supplier_docs.PAYMENT, document_id=document, customer_id=customer.id, currency=tx.currency,
        amount=-value, total_amount=value, comment=tx.note, document_date=tx.created_at,
        source=supplier_docs.SOURCE_APP))
    session.add(SyncQueue(
        entity_type=SyncEntityType.SUPPLIER_PAYMENT, entity_id=tx.id, external_id=document,
        operation=SyncOperation.CREATE, status=SyncStatus.PENDING, company_id=owner,
        payload=json.dumps({
            "external_id": document,
            "supplier_id": customer.id,
            "supplier_external_id": customer.external_id,
            "supplier_name": customer.name,
            "amount": str(value),
            "currency": tx.currency,
            "payment_type": payment_type,
            "cashbox_id": tx.cashbox_id,
            "cashbox_external_id": await cashbox_external_id(session, tx.cashbox_id),
            "comment": tx.note,
            "paid_at": tx.created_at.isoformat() if tx.created_at else None,
        }, ensure_ascii=False)))


async def supplier_summary(session: AsyncSession, customer: Customer) -> dict:
    """Ta'minotchi kartasi uchun: qarz (musbat — kompaniya qarzdor), oxirgi harakat, jami qabul."""
    from sqlalchemy import func
    from apps.customer.models import CustomerTransaction

    agg = (await session.execute(
        select(
            func.coalesce(func.sum(CustomerTransaction.amount).filter(
                CustomerTransaction.transaction_type == CustomerTransactionType.CORRECTION,
                CustomerTransaction.amount > 0), 0),
            func.coalesce(-func.sum(CustomerTransaction.amount).filter(
                CustomerTransaction.transaction_type == CustomerTransactionType.CORRECTION,
                CustomerTransaction.amount < 0), 0),
            func.count(),
            func.max(CustomerTransaction.created_at),
        ).where(CustomerTransaction.customer_id == customer.id)
    )).first()
    received, paid, count, last = (agg or (0, 0, 0, None))
    return {
        "balance": Decimal(getattr(customer, "balance", 0) or 0),
        "received": Decimal(received or 0),
        "paid": Decimal(paid or 0),
        "count": int(count or 0),
        "last": last,
    }
