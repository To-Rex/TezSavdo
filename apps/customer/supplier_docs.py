"""Ta'minotchi hujjatlari — qarzni 1C ham, dastur ham yuritadi va IKKI MARTA HISOBLAMAYDI (egasining talabi 2026-12-19).

Qoida bitta: ta'minotchi balansini o'zgartiradigan har ish — o'z raqamli HUJJATI (`supplier_documents`: kirim /
ta'minotchiga qaytarish / to'lov). Hujjat balansga qancha ta'sir qilgani qatorda turadi (`amount`), shuning uchun:

  * qayta kelgan hujjat — faqat FARQ yoziladi (o'zgarmagan bo'lsa hech narsa);
  * summa, ta'minotchi yoki valyuta o'zgarsa — eskisi qaytariladi, yangisi yoziladi;
  * bekor qilinsa — ta'sir qaytariladi (`deleted_at`; o'sha raqam bilan qayta kelsa tiklanadi).

Balansning o'zi mavjud yagona yo'ldan (`record_customer_transaction`, `CORRECTION`) — mijoz kartasidagi harakatlar,
kassa katalogi va hisobotlar avvalgidek. Ishora (`apps/customer/debt.py`): musbat — kompaniya kontragentga qarzdor,
manfiy — kontragent kompaniyaga; shu sabab mijoz ham bo'lgan ta'minotchining ikki tomonlama hisobi bitta balansda
o'zaro yopiladi.

Faqat GIBRID rejimda ishlatiladi (chaqiruvchi tekshiradi — `sync.services._lots_on`): «1C boshqaradi» rejimida balansni
1C `balance` bilan to'liq yozadi — u yerda hujjat ham yozilsa qarz ikki marta chiqardi. Funksiyalar commit qilmaydi.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Iterable, Optional

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.customer.models import Customer, CustomerTransactionType, SupplierDocument
from apps.customer.services import DEFAULT_CURRENCY, record_customer_transaction

RECEIPT, RETURN, PAYMENT = "RECEIPT", "RETURN", "PAYMENT"
TITLES = {RECEIPT: "kirim", RETURN: "ta'minotchiga qaytarish", PAYMENT: "ta'minotchiga to'lov"}
SOURCE_1C, SOURCE_APP = "1C", "APP"
Q2 = Decimal("0.01")
ZERO = Decimal("0")


async def find(session: AsyncSession, kind: str, document_ids: Iterable[str]) -> dict[str, SupplierDocument]:
    """Shu turdagi hujjatlar raqami bo'yicha (o'chirilgani ham — qayta kelsa tiklanadi). Qatorlar qulflanadi:
    bir hujjat ikki so'rovda bir vaqtda kelsa farq ikki marta yozilmasin."""
    ids = sorted({d for d in document_ids if d})
    if not ids:
        return {}
    rows = (await session.execute(
        select(SupplierDocument).where(SupplierDocument.kind == kind, SupplierDocument.document_id.in_(ids))
        .order_by(SupplierDocument.document_id).with_for_update())).scalars().all()
    return {row.document_id: row for row in rows}


async def suppliers(session: AsyncSession, codes: Iterable[str], company_id: Optional[int] = None) -> dict[str, Customer]:
    """1C kodi → mijoz (ta'minotchi — oddiy mijoz qatori). O'chirilgan va boshqa kompaniyaniki topilmagan sanaladi."""
    wanted = sorted({c for c in codes if c})
    if not wanted:
        return {}
    query = select(Customer).where(Customer.external_id.in_(wanted), Customer.deleted_at.is_(None))
    if company_id is not None:
        query = query.where(or_(Customer.company_id == company_id, Customer.company_id.is_(None)))
    return {row.external_id: row for row in (await session.execute(query)).scalars().all()}


def mark_supplier(customer: Customer) -> bool:
    """Hujjatda ta'minotchi bo'lib kelgan mijozga «Ta'minotchi» belgisi (kartasida hisob-kitob bloki ochiladi).
    Qaytadi: belgi shu yerda qo'yildimi."""
    if customer.is_supplier:
        return False
    customer.is_supplier = True
    customer.updated_at = datetime.now()          # kassa katalogi deltasi
    return True


def note(kind: str, document_id: str, source: str = SOURCE_1C, *, state: str = "", comment: Optional[str] = None,
         document_date: Optional[datetime] = None) -> str:
    """Mijoz harakatlaridagi izoh: «1C kirim ПН-000126 · 15.12.2026 · izoh» / «… — bekor qilindi»."""
    text = f"{'1C' if source == SOURCE_1C else 'Dastur'} {TITLES[kind]} {document_id}"
    if state:
        return f"{text} — {state}"[:500]
    if document_date is not None:
        text += f" · {document_date.strftime('%d.%m.%Y')}"
    if comment:
        text += f" · {comment}"
    return text[:500]


async def _post(session: AsyncSession, customer: Customer, delta: Decimal, currency: str, text: str,
                company_id: Optional[int]) -> None:
    await record_customer_transaction(
        session, customer, transaction_type=CustomerTransactionType.CORRECTION, amount=delta, currency=currency,
        company_id=company_id, note=text)


def _fill(row: SupplierDocument, total, comment, document_date) -> None:
    if total is not None:
        row.total_amount = total
    if comment is not None:
        row.comment = comment
    if document_date is not None:
        row.document_date = document_date


async def describe(session: AsyncSession, row: Optional[SupplierDocument], *, kind: str, document_id: str,
                   total: Optional[Decimal] = None, comment: Optional[str] = None,
                   document_date: Optional[datetime] = None, currency: Optional[str] = None,
                   source: str = SOURCE_1C) -> SupplierDocument:
    """Sarlavha TA'MINOTCHISIZ keldi (faqat izoh / sana / nazorat summasi): ma'lumot saqlanadi, qarzga tegilmaydi —
    hujjatda avval ta'minotchi bo'lgan bo'lsa u va uning qarzi joyida qoladi."""
    if row is None:
        row = SupplierDocument(kind=kind, document_id=document_id, currency=currency or DEFAULT_CURRENCY,
                               amount=ZERO, source=source)
        session.add(row)
    row.deleted_at = None
    _fill(row, total, comment, document_date)
    return row


async def settle(session: AsyncSession, row: Optional[SupplierDocument], *, kind: str, document_id: str,
                 supplier: Customer, amount: Decimal, currency: Optional[str] = None,
                 total: Optional[Decimal] = None, comment: Optional[str] = None,
                 document_date: Optional[datetime] = None, source: str = SOURCE_1C,
                 company_id: Optional[int] = None) -> tuple[SupplierDocument, Decimal]:
    """Hujjatning ta'minotchi balansiga ta'sirini `amount` ga TENGLAYDI (ishorasi bilan: musbat — kompaniya qarzi
    oshadi). `row` — `find` dan (yo'q bo'lsa yaratiladi). Qaytaradi: (qator, shu chaqiruvda balansga yozilgan farq)."""
    code = (currency or DEFAULT_CURRENCY).strip().upper() or DEFAULT_CURRENCY
    target = Decimal(amount).quantize(Q2)
    if row is None:
        row = SupplierDocument(kind=kind, document_id=document_id, currency=code, amount=ZERO, source=source)
        session.add(row)
    posted = Decimal(row.amount or 0)
    if posted != 0 and (row.customer_id != supplier.id or row.currency != code):
        # hujjat boshqa ta'minotchiga / valyutaga o'tdi — avvalgisidan to'liq olinadi, yangisiga to'liq yoziladi
        holder = await session.get(Customer, row.customer_id) if row.customer_id else None
        if holder is not None:
            await _post(session, holder, -posted, row.currency,
                        note(kind, document_id, row.source, state="ta'minotchi / valyuta o'zgardi"), company_id)
        posted = ZERO
    row.customer_id, row.currency = supplier.id, code
    delta = target - posted
    if delta != 0:
        state = "" if posted == 0 else ("bekor qilindi" if target == 0 else "summasi tuzatildi")
        await _post(session, supplier, delta, code,
                    note(kind, document_id, row.source, state=state, comment=comment or row.comment,
                         document_date=document_date or row.document_date), company_id)
    row.amount = target
    row.deleted_at = None
    _fill(row, total, comment, document_date)
    return row, delta


async def cancel(session: AsyncSession, row: SupplierDocument, *, company_id: Optional[int] = None) -> Decimal:
    """Hujjat bekor qilindi: balansga yozilgan ta'sir qaytariladi, qator `deleted_at` bilan qoladi (tarix).
    Qaytaradi: qaytarilgan summa (ishorasi bilan)."""
    posted = Decimal(row.amount or 0)
    if posted != 0 and row.customer_id:
        holder = await session.get(Customer, row.customer_id)
        if holder is not None:
            await _post(session, holder, -posted, row.currency,
                        note(row.kind, row.document_id, row.source, state="bekor qilindi"), company_id)
    row.amount = ZERO
    row.deleted_at = datetime.now()
    return posted


async def names_of_receipts(session: AsyncSession, document_ids: Iterable[str]) -> dict[str, str]:
    """Kirim hujjati raqami → ta'minotchi nomi (sotuv sahifasidagi «Kirim izi» uchun; faqat o'qish)."""
    ids = sorted({d for d in document_ids if d})
    if not ids:
        return {}
    return dict((await session.execute(
        select(SupplierDocument.document_id, Customer.name)
        .join(Customer, Customer.id == SupplierDocument.customer_id)
        .where(SupplierDocument.kind == RECEIPT, SupplierDocument.document_id.in_(ids),
               SupplierDocument.deleted_at.is_(None)))).all())
