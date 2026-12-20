"""Kitchen v2 — mijoz qarzining HUJJAT (sotuv) kesimidagi ledgeri (review 2026-11-01: R1, R2, R3).

Muammo: `Customer.balance` — mijozning UMUMIY qarzi. Buyurtma qaytarilganda yoki filial hisobotida bizga aynan
SHU sotuvning qolgan qarzi va aynan shu sotuv uchun undirilgan pul (qaysi hisobga tushgani bilan) kerak.

Manba — mavjud `customer_transactions` jurnali (yangi jadval yo'q, hamma yo'l — kassa, admin, 1C, mobil — shu
jurnalga yozadi). Jurnal vaqt tartibida qayta o'ynatiladi (append-only, shuning uchun natija deterministik):

- `SALE` (sale_id bilan) — qarz hujjati; sotuv paytidagi to'lov (`POS to'lov` yozuvi — `create_sale_idempotent`
  o'zi yozadi, kassasiz/kassirsiz) hujjat summasidan **hovuz biriktirilishidan OLDIN** ayiriladi: qolgani —
  berilgan qarz (`issued`) (B03: oldindan to'lov hovuzi faqat sof qarzga sarflanadi, ortig'i hovuzda qoladi;
  POS to'lovi undirish sifatida qayta hisoblanmaydi).
- `PAYMENT` — undirish. `sale_id` ko'rsatilgan bo'lsa avval o'sha hujjatga; qolgani/`sale_id`siz — ochiq
  hujjatlarga FIFO: avval to'lov tushgan kassaning FILIALIDAGI hujjatlar (eng eskisidan), keyin qolganlari.
  Hujjatga biriktirilgan qism `Collection` — qaysi hisobga (to'lov turi, kassa) va qachon tushgani bilan.
  Ortib qolgani — oldindan to'lov «hovuzi», keyingi qarz hujjati ochilganda unga biriktiriladi.
- `RETURN`, `BONUS`, musbat `CORRECTION` — pulsiz kamaytirish (`reduced`): `sale_id` bilan — o'sha hujjat,
  aks holda FIFO; ortig'i pulsiz kredit hovuzida.
- Manfiy `CORRECTION` yoki `sale_id`siz `SALE` — alohida qarz hujjati (`("tx", id)`).
- Hisob (B02): undirishning hisobi — `payment_type` yoki, u bo'lmasa, kassaning turi (`cashboxes.type`); ikkalasi
  ham yo'q bo'lsa `UNKNOWN` — alohida, CASH deb olinmaydi va sotuv kassasiga biriktirilmaydi. Noma'lum undirish
  boshqa hisobning qaytarish chegarasini oshirmaydi; hisobotda «noma'lum hisob» qatori bo'lib chiqadi.

Natija: har hujjat uchun `issued − reduced − Σcollections = outstanding` (0 dan kam emas); Σ outstanding mijozning
joriy qarziga teng (jurnal balans bilan mos bo'lsa). Faqat o'qish — hech narsa yozilmaydi.

Valyuta (docs/MULTI_CURRENCY.md): jurnal HAR VALYUTADA ALOHIDA o'ynatiladi — dollardagi qarz va to'lov so'mdagi
hujjatlarga aralashmaydi (mijozning har valyutadagi balansi alohida: `customer_balances`). `load` standart holatda
so'mni (`UZS`) oladi — oshxona va eski chaqiruvchilar uchun avvalgi ma'no; boshqa valyuta `currency=` bilan so'raladi,
`sale_doc` sotuvning o'z valyutasini oladi.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime
from decimal import Decimal
from typing import Iterable, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.customer.models import CustomerTransaction
from apps.kitchen.v2.transport import q2
from apps.sale.models import Cashbox, Sale

ZERO = Decimal("0")
INITIAL_POS_NOTE = "POS to'lov"      # create_sale_idempotent / update_sale yozadigan sotuv paytidagi to'lov belgisi
UNKNOWN_ACCOUNT = "UNKNOWN"          # hisobi aniqlanmagan undirish (legacy: payment_type ham, kassa turi ham yo'q)
UNKNOWN_ACCOUNT_LABEL = "Noma'lum hisob (legacy)"


def _ptype(value) -> str:
    return str(getattr(value, "value", value))


def is_initial_pos_payment(tx) -> bool:
    """Sotuv yaratilganda server o'zi yozgan PAYMENT (to'langan qism) — undirish emas, pul `payments` jadvalida."""
    return (tx.sale_id is not None and tx.cashbox_id is None and getattr(tx, "cashier_id", None) is None
            and (tx.note or "").startswith(INITIAL_POS_NOTE))


@dataclass
class Collection:
    """Hujjatga biriktirilgan undirish bo'lagi."""
    tx_id: int
    at: datetime
    payment_type: Optional[str]
    cashbox_id: Optional[int]
    amount: Decimal

    def account(self, default_cashbox_id: Optional[int] = None) -> tuple[str, Optional[int]]:
        """(to'lov turi, kassa) — `finance.refundable_accounts` kaliti bilan bir xil qoida. `payment_type` replay'da
        kassa turidan to'ldirilgan bo'ladi; baribir yo'q bo'lsa UNKNOWN. Kassa taxmin qilinmaydi
        (`default_cashbox_id` moslik uchun qoldirilgan, ishlatilmaydi)."""
        return (self.payment_type or UNKNOWN_ACCOUNT).upper(), self.cashbox_id

    @property
    def unattributed(self) -> bool:
        return not self.payment_type


@dataclass
class DebtDoc:
    """Bitta qarz hujjati (odatda sotuv)."""
    key: tuple
    sale_id: Optional[int]
    branch_id: Optional[int]
    opened_at: datetime
    issued: Decimal = ZERO
    reduced: Decimal = ZERO
    collections: list[Collection] = field(default_factory=list)

    @property
    def collected(self) -> Decimal:
        return sum((c.amount for c in self.collections), ZERO)

    @property
    def collected_unattributed(self) -> Decimal:
        """Hisobi noma'lum (legacy) undirishlar — `collected` ichida; known + unattributed = collected."""
        return sum((c.amount for c in self.collections if c.unattributed), ZERO)

    @property
    def outstanding(self) -> Decimal:
        return max(ZERO, q2(self.issued) - q2(self.reduced) - q2(self.collected))

    def collected_by_account(self, default_cashbox_id: Optional[int] = None) -> dict[tuple[str, Optional[int]], Decimal]:
        out: dict[tuple[str, Optional[int]], Decimal] = {}
        for c in self.collections:
            k = c.account(default_cashbox_id)
            out[k] = out.get(k, ZERO) + q2(c.amount)
        return out

    def collected_between(self, start: Optional[datetime], end: Optional[datetime]) -> list[Collection]:
        return [c for c in self.collections if (start is None or c.at >= start) and (end is None or c.at < end)]


@dataclass
class Ledger:
    docs: dict[tuple, DebtDoc]
    pool: list[Collection]          # oldindan to'lov (hisob bilan), hali hujjatga biriktirilmagan
    pool_credit: Decimal            # pulsiz oldindan kredit

    def for_sale(self, sale_id: Optional[int]) -> Optional[DebtDoc]:
        return self.docs.get(("sale", sale_id)) if sale_id is not None else None

    @property
    def outstanding_total(self) -> Decimal:
        return sum((d.outstanding for d in self.docs.values()), ZERO)


# ---------- qayta o'ynatish (sof funksiya) ----------
def replay(txs: Iterable, sale_meta: dict[int, tuple[Optional[int], Optional[int]]], cashbox_branch: dict[int, int],
           until: Optional[datetime] = None, cashbox_type: Optional[dict[int, str]] = None) -> Ledger:
    """`txs` — mijoz tranzaksiyalari (istalgan tartibda; `id, transaction_type, amount, sale_id, cashbox_id,
    payment_type, note, cashier_id, created_at`). `sale_meta` — sale_id → (branch_id, cashbox_id). `until` —
    shu vaqtgacha bo'lgan yozuvlar (hisobot «davr oxiridagi» holati). `cashbox_type` — kassa → turi (CASH/CARD/…):
    `payment_type`siz undirishning hisobi shundan; bo'lmasa UNKNOWN. Tartib deterministik: (created_at, id)."""
    docs: dict[tuple, DebtDoc] = {}
    pool: list[Collection] = []
    credit = ZERO
    cashbox_type = cashbox_type or {}
    ordered = [t for t in sorted(txs, key=lambda t: (t.created_at, t.id)) if until is None or t.created_at < until]
    # B03: sotuv paytidagi POS to'lovi hujjat ochilganda — hovuz biriktirilishidan OLDIN — ayiriladi.
    # (Yozuv SALE bilan bir vaqtda, id bo'yicha keyin keladi; oldindan yig'ib qo'yamiz.)
    initial_pos: dict[int, Decimal] = {}
    for t in ordered:
        if _ptype(t.transaction_type) == "PAYMENT" and is_initial_pos_payment(t):
            initial_pos[t.sale_id] = initial_pos.get(t.sale_id, ZERO) + q2(t.amount)
    pos_applied: set[int] = set()

    def doc_for(tx, key: tuple) -> DebtDoc:
        d = docs.get(key)
        if d is None:
            sid = key[1] if key[0] == "sale" else None
            meta = sale_meta.get(sid) if sid is not None else None
            d = DebtDoc(key=key, sale_id=sid, branch_id=meta[0] if meta else None, opened_at=tx.created_at)
            docs[key] = d
        return d

    def open_docs(prefer_sale_id: Optional[int], branch_id: Optional[int]) -> list[DebtDoc]:
        """Biriktirish tartibi: ko'rsatilgan sotuv → shu filial hujjatlari (eskidan) → qolganlari (eskidan)."""
        rest = [d for d in docs.values() if d.outstanding > 0]
        rest.sort(key=lambda d: ((d.sale_id != prefer_sale_id) if prefer_sale_id is not None else True,
                                 (d.branch_id != branch_id) if branch_id is not None else False,
                                 d.opened_at, d.key[1]))
        return rest

    def allocate_money(col: Collection, prefer_sale_id: Optional[int]) -> Decimal:
        left = q2(col.amount)
        branch = cashbox_branch.get(col.cashbox_id) if col.cashbox_id is not None else None
        for d in open_docs(prefer_sale_id, branch):
            if left <= 0:
                break
            take = min(d.outstanding, left)
            if take > 0:
                d.collections.append(replace(col, amount=take))
                left -= take
        return left

    def allocate_credit(amount: Decimal, prefer_sale_id: Optional[int]) -> Decimal:
        left = q2(amount)
        for d in open_docs(prefer_sale_id, None):
            if left <= 0:
                break
            take = min(d.outstanding, left)
            if take > 0:
                d.reduced += take
                left -= take
        return left

    def absorb_pool(d: DebtDoc) -> None:
        nonlocal credit
        while d.outstanding > 0 and pool:
            take = min(d.outstanding, pool[0].amount)
            d.collections.append(replace(pool[0], amount=take))
            if pool[0].amount - take <= 0:
                pool.pop(0)
            else:
                pool[0] = replace(pool[0], amount=pool[0].amount - take)
        if d.outstanding > 0 and credit > 0:
            take = min(d.outstanding, credit)
            d.reduced += take
            credit -= take

    for tx in ordered:
        t = _ptype(tx.transaction_type)
        amt = q2(tx.amount)
        if t == "SALE" or (t == "CORRECTION" and amt < 0):
            key = ("sale", tx.sale_id) if tx.sale_id is not None else ("tx", tx.id)
            d = doc_for(tx, key)
            d.issued += abs(amt)
            if t == "SALE" and tx.sale_id is not None and tx.sale_id not in pos_applied and tx.sale_id in initial_pos:
                d.issued -= initial_pos[tx.sale_id]                   # sotuv paytida to'langan qism — qarz emas
                pos_applied.add(tx.sale_id)
            absorb_pool(d)
        elif t == "PAYMENT":
            if is_initial_pos_payment(tx):
                if tx.sale_id not in pos_applied:                      # SALE yozuvi yo'q/keyin — shu yerda ayiriladi
                    doc_for(tx, ("sale", tx.sale_id)).issued -= amt
                    pos_applied.add(tx.sale_id)
                continue
            ptype = (tx.payment_type or "").strip().upper() or None
            if ptype is None and tx.cashbox_id is not None:
                ptype = (cashbox_type.get(tx.cashbox_id) or "").strip().upper() or None
            col = Collection(tx_id=tx.id, at=tx.created_at, payment_type=ptype, cashbox_id=tx.cashbox_id, amount=amt)
            left = allocate_money(col, tx.sale_id)
            if left > 0:
                pool.append(replace(col, amount=left))
        elif t in ("RETURN", "BONUS", "CORRECTION"):
            credit += allocate_credit(amt, tx.sale_id)
    return Ledger(docs=docs, pool=pool, pool_credit=credit)


# ---------- yuklash ----------
BASE_CURRENCY = "UZS"


def tx_currency(tx) -> str:
    """Jurnal yozuvining valyutasi (bo'sh — so'm)."""
    return (getattr(tx, "currency", None) or BASE_CURRENCY).strip().upper() or BASE_CURRENCY


async def load(session: AsyncSession, customer_id: int, until: Optional[datetime] = None,
               currency: str = BASE_CURRENCY) -> Ledger:
    """Mijozning jurnali bo'yicha ledger (hujjatlar, undirishlar, hovuz) — BITTA valyutada (standart — so'm)."""
    currency = (currency or BASE_CURRENCY).strip().upper() or BASE_CURRENCY
    txs = [tx for tx in (await session.execute(
        select(CustomerTransaction).where(CustomerTransaction.customer_id == customer_id)
        .order_by(CustomerTransaction.created_at, CustomerTransaction.id))).scalars().all() if tx_currency(tx) == currency]
    sale_ids = {tx.sale_id for tx in txs if tx.sale_id is not None}
    sale_meta: dict[int, tuple[Optional[int], Optional[int]]] = {}
    if sale_ids:
        for sid, bid, cbid in (await session.execute(select(Sale.id, Sale.branch_id, Sale.cashbox_id).where(Sale.id.in_(sale_ids)))).all():
            sale_meta[sid] = (bid, cbid)
    cashbox_ids = {tx.cashbox_id for tx in txs if tx.cashbox_id is not None} | {m[1] for m in sale_meta.values() if m[1] is not None}
    cashbox_branch: dict[int, int] = {}
    cashbox_type: dict[int, str] = {}
    if cashbox_ids:
        for cid, bid, ctype in (await session.execute(
                select(Cashbox.id, Cashbox.branch_id, Cashbox.type).where(Cashbox.id.in_(cashbox_ids)))).all():
            if bid is not None:
                cashbox_branch[cid] = bid
            if ctype:
                cashbox_type[cid] = ctype
    return replay(txs, sale_meta, cashbox_branch, until=until, cashbox_type=cashbox_type)


async def sale_doc(session: AsyncSession, customer_id: Optional[int], sale_id: Optional[int],
                   until: Optional[datetime] = None) -> Optional[DebtDoc]:
    """Aynan shu sotuvning qarz hujjati (yo'q bo'lsa None — qarzsiz sotuv yoki mijozsiz)."""
    if customer_id is None or sale_id is None:
        return None
    # Hujjat sotuvning O'Z valyutasidagi jurnalda (valyutadagi sotuv qarzi shu valyutada yuradi)
    currency = (await session.execute(select(Sale.currency).where(Sale.id == sale_id))).scalar_one_or_none() or BASE_CURRENCY
    return (await load(session, customer_id, until=until, currency=currency)).for_sale(sale_id)
