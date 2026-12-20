"""Qarz muddati — qarzga sotuvda mijoz qarzni qachon qaytarishi (`sales.debt_due_date`) va sotuv izohi (`sales.comment`).

Muddat SOTUV HUJJATIGA yoziladi: kassir sotuvda kiritadi (`SaleCreate.debt_due_date`), admin panelda o'zgartiriladi
(«Qarz muddatlari» sahifasi, sotuv sahifasi). Muddatning o'zi hisob-kitobga ta'sir qilmaydi — balans, 1C, kassa
hisobotlari avvalgidek.

Sotuvning HALI YOPILMAGAN qarzi — `apps/kitchen/v2/debt_ledger` (mijoz jurnali `customer_transactions` qayta
o'ynatiladi): mijoz qisman to'lasa pul avval eng eski qarzni yopadi, shu sababli «muddati o'tgan» faqat haqiqatan ochiq
qolgan hujjatga aytiladi va ochiq qarzlar yig'indisi mijoz balansiga teng. Sotuvsiz qarz (qo'lda yozilgan SALE /
manfiy CORRECTION) ham ro'yxatda — muddatsiz, «qo'lda yozilgan» bo'lib.

Holatlar (`STATES`): OVERDUE — muddat o'tgan, TODAY — bugun, SOON — `SOON_DAYS` kun ichida, LATER — keyinroq,
NONE — muddat kiritilmagan, CLOSED — qarz yopilgan.

Valyuta (docs/MULTI_CURRENCY.md): qarz sotuv valyutasida yuradi, shuning uchun jurnal har valyutada ALOHIDA o'ynatiladi
va har qatorda `currency` bor (`issued` / `outstanding` shu valyutada). So'mdagi qarzlar avvalgidek; yig'indida
(`summary`) `sum` — faqat so'm, boshqa valyutalar `by_currency` da (summalar aralashtirilmaydi).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Iterable, Optional

from sqlalchemy import Select, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.customer.models import Customer, CustomerBalance, CustomerTransaction
from apps.kitchen.v2 import debt_ledger
from apps.sale.models import Cashbox, Sale

ZERO = Decimal("0")
SOON_DAYS = 7
COMMENT_MAX = 500
CHUNK = 500                 # bir so'rovda shuncha mijozning jurnali

# kalit → (nomi, badge rangi) — tartibi: eng shoshilinchi birinchi
STATES: dict[str, tuple[str, str]] = {
    "OVERDUE": ("Muddati o'tgan", "b-bad"),
    "TODAY": ("Bugun", "b-warn"),
    "SOON": (f"{SOON_DAYS} kun ichida", "b-info"),
    "LATER": ("Keyinroq", "b-mute"),
    "NONE": ("Muddatsiz", "b-mute"),
    "CLOSED": ("Yopilgan", "b-ok"),
}
_RANK = {k: i for i, k in enumerate(STATES)}


def today() -> date:
    """Bugungi sana (server vaqti — admin panelning boshqa sahifalari kabi). Testlar almashtiradi."""
    return datetime.now().date()


def clean_comment(text: Optional[str]) -> Optional[str]:
    """Izoh: bo'shliqlar yig'ishtiriladi, `COMMENT_MAX` belgidan uzuni qisqartiriladi; bo'sh — None."""
    value = " ".join((text or "").split())
    return value[:COMMENT_MAX] or None


def state(due: Optional[date], outstanding: Decimal, on: Optional[date] = None) -> str:
    if outstanding <= 0:
        return "CLOSED"
    if due is None:
        return "NONE"
    days = (due - (on or today())).days
    if days < 0:
        return "OVERDUE"
    if days == 0:
        return "TODAY"
    return "SOON" if days <= SOON_DAYS else "LATER"


def days_text(due: Optional[date], outstanding: Decimal, on: Optional[date] = None) -> str:
    """Qisqa izoh: «3 kun o'tdi», «bugun», «2 kun qoldi», «muddatsiz», «yopilgan»."""
    return _days_text((due - (on or today())).days if due is not None else None, outstanding)


def _days_text(days: Optional[int], outstanding: Decimal) -> str:
    if outstanding <= 0:
        return "yopilgan"
    if days is None:
        return "muddatsiz"
    if days < 0:
        return f"{-days} kun o'tdi"
    return "bugun" if days == 0 else f"{days} kun qoldi"


@dataclass
class OpenDebt:
    """Bitta ochiq qarz hujjati (odatda sotuv) — ro'yxat qatori."""
    customer_id: int
    customer_name: str
    phone: Optional[str]
    sale_id: Optional[int]          # None — sotuvsiz (qo'lda yozilgan) qarz
    external_id: Optional[str]
    sold_at: Optional[datetime]
    branch_id: Optional[int]
    issued: Decimal                 # hujjat bo'yicha berilgan qarz
    outstanding: Decimal            # hali yopilmagani
    due: Optional[date]
    comment: Optional[str]
    state: str
    days: Optional[int]             # muddatgacha qolgan kun (manfiy — o'tgan); muddatsiz — None
    currency: str = "UZS"           # qarz valyutasi: `issued` / `outstanding` shu valyutada

    @property
    def label(self) -> str:
        return STATES[self.state][0]

    @property
    def badge(self) -> str:
        return STATES[self.state][1]

    @property
    def days_text(self) -> str:
        return _days_text(self.days, self.outstanding)


def sort_key(d: OpenDebt) -> tuple:
    """Eng shoshilinchi birinchi: holat, so'ng muddat (eskisi oldin), so'ng summa (kattasi oldin)."""
    return (_RANK[d.state], d.due or date.max, -d.outstanding, d.customer_name.lower(), d.sale_id or 0)


async def _ledgers(session: AsyncSession, customer_ids: list[int],
                   ) -> tuple[dict[tuple[int, str], debt_ledger.Ledger], dict[int, Sale]]:
    """Mijozlar ledgerlari — (mijoz, valyuta) bo'yicha — va ularda uchragan sotuvlar (bitta so'rovda jurnal, bitta —
    sotuvlar, bitta — kassalar). Har mijozda so'm ledgeri doim bor (bo'sh bo'lsa ham), boshqa valyuta — yozuvi bo'lsa."""
    ledgers: dict[tuple[int, str], debt_ledger.Ledger] = {}
    sales: dict[int, Sale] = {}
    for start in range(0, len(customer_ids), CHUNK):
        part = customer_ids[start:start + CHUNK]
        txs = (await session.execute(
            select(CustomerTransaction).where(CustomerTransaction.customer_id.in_(part))
            .order_by(CustomerTransaction.created_at, CustomerTransaction.id))).scalars().all()
        sale_ids = {t.sale_id for t in txs if t.sale_id is not None}
        rows = (await session.execute(select(Sale).where(Sale.id.in_(sale_ids)))).scalars().all() if sale_ids else []
        sales.update({s.id: s for s in rows})
        sale_meta = {s.id: (s.branch_id, s.cashbox_id) for s in rows}
        cashbox_ids = {t.cashbox_id for t in txs if t.cashbox_id is not None} | {s.cashbox_id for s in rows if s.cashbox_id}
        cashbox_branch: dict[int, int] = {}
        cashbox_type: dict[int, str] = {}
        if cashbox_ids:
            for cid, bid, ctype in (await session.execute(
                    select(Cashbox.id, Cashbox.branch_id, Cashbox.type).where(Cashbox.id.in_(cashbox_ids)))).all():
                if bid is not None:
                    cashbox_branch[cid] = bid
                if ctype:
                    cashbox_type[cid] = ctype
        by_customer: dict[tuple[int, str], list] = {}
        for t in txs:
            by_customer.setdefault((t.customer_id, debt_ledger.tx_currency(t)), []).append(t)
        for cid in part:
            by_customer.setdefault((cid, debt_ledger.BASE_CURRENCY), [])
        for key, rows_ in by_customer.items():
            ledgers[key] = debt_ledger.replay(rows_, sale_meta, cashbox_branch, cashbox_type=cashbox_type)
    return ledgers, sales


def _rows(customer: Customer, ledger: debt_ledger.Ledger, sales: dict[int, Sale], on: date,
          include_closed: bool = False, currency: str = "UZS") -> list[OpenDebt]:
    out: list[OpenDebt] = []
    for doc in ledger.docs.values():
        outstanding = debt_ledger.q2(doc.outstanding)
        if outstanding <= 0 and not include_closed:
            continue
        sale = sales.get(doc.sale_id) if doc.sale_id is not None else None
        due = sale.debt_due_date if sale is not None else None
        out.append(OpenDebt(
            customer_id=customer.id, customer_name=customer.name or f"Mijoz #{customer.id}",
            phone=customer.phone_number or getattr(customer, "phone_number1", None),
            sale_id=doc.sale_id, external_id=sale.external_id if sale is not None else None,
            sold_at=(sale.sold_at or sale.created_at) if sale is not None else doc.opened_at,
            branch_id=sale.branch_id if sale is not None else doc.branch_id,
            issued=debt_ledger.q2(doc.issued), outstanding=outstanding, due=due,
            comment=sale.comment if sale is not None else None,
            state=state(due, outstanding, on), days=(due - on).days if due is not None else None,
            currency=currency,
        ))
    return out


async def open_debts(session: AsyncSession, customers: Optional[Select] = None, *,
                     customer_ids: Optional[Iterable[int]] = None, on: Optional[date] = None) -> list[OpenDebt]:
    """Ochiq qarzlar (eng shoshilinchi birinchi). `customers` — mijozlar so'rovi (kompaniya doirasi — chaqiruvchida);
    berilmasa hamma mijoz. Faqat hozir qarzdor (balans manfiy) mijozlar ko'riladi — qolganlarida ochiq hujjat yo'q."""
    on = on or today()
    q = customers if customers is not None else select(Customer)
    # Qarzdor: so'm balansi manfiy YOKI biror valyutadagi balansi manfiy (valyutadagi qarz `customer_balances` da)
    q = q.where(or_(Customer.balance < 0,
                    Customer.id.in_(select(CustomerBalance.customer_id).where(CustomerBalance.amount < 0))),
                Customer.deleted_at.is_(None))
    if customer_ids is not None:
        q = q.where(Customer.id.in_(list(customer_ids)))
    people = {c.id: c for c in (await session.execute(q)).scalars().all()}
    if not people:
        return []
    ledgers, sales = await _ledgers(session, sorted(people))
    out: list[OpenDebt] = []
    for (cid, currency), ledger in ledgers.items():
        out.extend(_rows(people[cid], ledger, sales, on, currency=currency))
    out.sort(key=sort_key)
    return out


async def customer_debts(session: AsyncSession, customer: Customer, on: Optional[date] = None) -> list[OpenDebt]:
    """Bitta mijozning ochiq qarzlari (mijoz sahifasi uchun) — balansi musbat bo'lsa ham jurnal bo'yicha."""
    on = on or today()
    ledgers, sales = await _ledgers(session, [customer.id])
    rows: list[OpenDebt] = []
    for (_cid, currency), ledger in ledgers.items():
        rows.extend(_rows(customer, ledger, sales, on, currency=currency))
    rows.sort(key=sort_key)
    return rows


async def sale_debt(session: AsyncSession, sale: Sale) -> Optional[debt_ledger.DebtDoc]:
    """Shu sotuvning qarz hujjati (outstanding — hali yopilmagani); qarzsiz yoki mijozsiz sotuvda None."""
    return await debt_ledger.sale_doc(session, sale.customer_id, sale.id)


def summary(rows: list[OpenDebt]) -> dict[str, dict]:
    """Holat bo'yicha yig'indi: {holat: {"n": hujjatlar, "sum": qarz (SO'MDA), "customers": mijozlar soni,
    "by_currency": {valyuta: qarz}}} + "ALL". Valyutalar aralashtirilmaydi: `sum` — faqat so'mdagi qarzlar,
    boshqa valyutadagilari `by_currency` da (so'mdan boshqa valyuta bo'lmasa bo'sh)."""
    out: dict[str, dict] = {k: {"n": 0, "sum": ZERO, "customers": set(), "by_currency": {}} for k in [*STATES, "ALL"]}
    for r in rows:
        for key in (r.state, "ALL"):
            acc = out[key]
            acc["n"] += 1
            if r.currency == "UZS":
                acc["sum"] += r.outstanding
            else:
                acc["by_currency"][r.currency] = acc["by_currency"].get(r.currency, ZERO) + r.outstanding
            acc["customers"].add(r.customer_id)
    return {k: {"n": v["n"], "sum": v["sum"], "customers": len(v["customers"]),
                "by_currency": dict(sorted(v["by_currency"].items()))} for k, v in out.items()}


async def required(session: AsyncSession, company_id: Optional[int] = None) -> bool:
    """Kompaniya sozlamasi: qarzga sotuvda muddat majburiymi (standart — HA, egasining qarori 2026-11-15)."""
    from apps.company.models import Company

    q = select(Company.debt_due_required)
    if company_id is not None:
        q = q.where(Company.id == company_id)
    row = (await session.execute(q.order_by(Company.id).limit(1))).first()
    return bool(row[0]) if row is not None and row[0] is not None else True
