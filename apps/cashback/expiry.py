"""Keshbek muddati — bonus qancha saqlanadi va qachon kuyadi (bitta joydan).

Kompaniya sozlamasi (`companies.bonus_expiry_*`, admin «Kashbek» sahifasi) — uch usul:

- `NONE`    — muddatsiz: keshbek ishlatilmaguncha turadi (standart, avvalgidek);
- `ROLLING` — har bir keshbek O'Z muddati bilan: olingan kunidan `value` kun yoki oy. 10-noyabrda olingan
  1 000 so'm (1 oy) 10-dekabr kuni oxirigacha amal qiladi, 12-noyabrdagi 2 000 so'm — 12-dekabrgacha;
- `PERIOD`  — davr oxirida kuyadi: davr `value` kun (sozlama yoqilgan kundan ketma-ket) yoki `value` kalendar oy.
  Davr ichida qaysi kuni olingan bo'lmasin, davr tugaganda ishlatilmagan hammasi kuyadi (1 oy — oy oxiri).

Qanday ishlaydi:

- har bir kirim — **partiya** (`customer_bonus_lots`): summa, qoldiq, `expires_at`. `expires_at` — shu ONDAN
  boshlab ishlatib bo'lmaydigan payt, har doim kun boshi (00:00): «10.12 gacha» = 10-dekabr kuni ham ishlaydi,
  11-dekabr 00:00 da kuyadi;
- sarf (`take`) eng avval kuyadigan partiyadan (muddatsizlar oxirida), `customer_bonus_lot_uses` da iz qoladi;
- qaytish (`restore`: sotuv storno, qaytarishning BONUS qatori) — bonus yechilgan O'SHA partiyalarga, o'sha
  muddati bilan qaytadi; partiya kuyib bo'lgan bo'lsa — `GRACE_DAYS` kunlik yangi partiya;
- kuyish (`settle` → EXPIRE harakati, manfiy, `CBE-<partiya>`; balans kamayadi; 1C navbatiga `BONUS`): har sarf va
  kirimdan OLDIN mijoz qulfi ostida (kechikkan fon vazifa pulga ta'sir qilmaydi) va fon vazifada (`sweep_tenant`,
  `expiry_worker.py`);
- `customers.bonus_balance` = ochiq partiyalar qoldig'i. Farq chiqsa (eski balans, tozalash, qo'lda SQL) —
  `settle` o'zi tuzatadi: ortig'iga OPENING partiya ochadi, kamiga eng eski partiyalardan yechadi;
- sozlama o'zgarsa (`apply_policy`) — shu paytgacha yig'ilgan hamma keshbek muddati o'zgarish kunidan yangi qoida
  bo'yicha qayta sanaladi (NONE — muddatsiz bo'ladi): hech kimning keshbeki birdan kuyib ketmaydi.

Funksiyalar commit qilmaydi (chaqiruvchi qiladi) — `sweep_tenant` dan tashqari (har mijoz alohida tranzaksiya).
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Iterable, Optional

from sqlalchemy import func, select, text, update as sa_update
from sqlalchemy.ext.asyncio import AsyncSession

from apps.cashback.models import CustomerBonusLot, CustomerBonusLotUse, CustomerBonusTransaction
from apps.customer.models import Customer

NONE, ROLLING, PERIOD = "NONE", "ROLLING", "PERIOD"
MODES = (NONE, ROLLING, PERIOD)
DAY, MONTH = "DAY", "MONTH"
UNITS = (DAY, MONTH)
MAX_VALUE = {DAY: 3650, MONTH: 120}
MODE_LABELS = {NONE: "Muddatsiz", ROLLING: "Har bir keshbek o'z muddati bilan", PERIOD: "Davr oxirida kuyadi"}
UNIT_LABELS = {DAY: "kun", MONTH: "oy"}
# Qaytgan bonusning asl partiyasi kuyib bo'lgan bo'lsa — shuncha kun beriladi (bugundan tashqari)
GRACE_DAYS = 7

_TWO = Decimal("0.01")
_ZERO = Decimal("0")


def money(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(_TWO, ROUND_HALF_UP)


def current_time() -> datetime:
    """Hozirgi (ilova zonasidagi) vaqt — muddat hisobining yagona soati; testlar shuni almashtiradi."""
    return datetime.now()


@dataclass(frozen=True)
class Policy:
    mode: str = NONE
    value: int = 0
    unit: str = DAY
    since: Optional[datetime] = None

    @property
    def active(self) -> bool:
        return self.mode in (ROLLING, PERIOD) and self.value > 0

    def as_dict(self) -> dict:
        return {"mode": self.mode if self.active else NONE, "value": self.value if self.active else 0,
                "unit": self.unit, "label": describe(self)}


def normalize(mode, value, unit) -> tuple[str, int, str]:
    """Forma/API qiymatlarini tekshiradi → (mode, value, unit). Xato — ValueError (o'zbekcha matn)."""
    mode = str(mode or NONE).strip().upper()
    if mode not in MODES:
        raise ValueError("Keshbek muddati usuli noto'g'ri")
    unit = str(unit or DAY).strip().upper()
    if unit not in UNITS:
        raise ValueError("Muddat birligi kun yoki oy bo'lishi kerak")
    if mode == NONE:
        return NONE, 0, unit
    try:
        value = int(str(value).strip())
    except (TypeError, ValueError):
        raise ValueError("Muddat butun son bo'lishi kerak") from None
    if value < 1 or value > MAX_VALUE[unit]:
        raise ValueError(f"Muddat 1 dan {MAX_VALUE[unit]} {UNIT_LABELS[unit]}gacha bo'lishi kerak")
    return mode, value, unit


def add_months(day: date, months: int) -> date:
    """Kalendar oy qo'shish; oy oxiridan oshsa oxirgi kun (31-yanvar + 1 oy = 28/29-fevral)."""
    index = day.year * 12 + (day.month - 1) + months
    year, month = divmod(index, 12)
    return date(year, month + 1, min(day.day, calendar.monthrange(year, month + 1)[1]))


def _midnight(day: date) -> datetime:
    return datetime.combine(day, time.min)


def period_bounds(pol: Policy, moment: datetime) -> Optional[tuple[date, date]]:
    """PERIOD usulida `moment` tushgan davr: (birinchi kun, oxirgi kun). Boshqa usulda None."""
    if not pol.active or pol.mode != PERIOD:
        return None
    day = moment.date()
    anchor = (pol.since or moment).date()
    if pol.unit == DAY:
        if day < anchor:
            anchor = day
        start = anchor + timedelta(days=((day - anchor).days // pol.value) * pol.value)
        return start, start + timedelta(days=pol.value - 1)
    first = anchor.replace(day=1)
    months = (day.year - first.year) * 12 + (day.month - first.month)
    if months < 0:
        first, months = day.replace(day=1), 0
    start = add_months(first, (months // pol.value) * pol.value)
    return start, add_months(start, pol.value) - timedelta(days=1)


def expires_at(pol: Policy, earned: datetime) -> Optional[datetime]:
    """`earned` paytda olingan keshbek qachon kuyadi (kun boshi); muddatsiz — None."""
    if not pol.active:
        return None
    if pol.mode == ROLLING:
        day = earned.date()
        last = day + timedelta(days=pol.value) if pol.unit == DAY else add_months(day, pol.value)
        return _midnight(last + timedelta(days=1))
    return _midnight(period_bounds(pol, earned)[1] + timedelta(days=1))


def grace_expires_at(pol: Policy, now: datetime) -> Optional[datetime]:
    """Asl partiyasi kuyib bo'lgan bonus qaytganda beriladigan qisqa muddat."""
    return _midnight(now.date() + timedelta(days=GRACE_DAYS + 1)) if pol.active else None


def valid_until(moment: Optional[datetime]) -> Optional[date]:
    """`expires_at` → oxirgi amal qiladigan kun («… gacha»)."""
    return (moment - timedelta(seconds=1)).date() if moment is not None else None


def days_left(moment: Optional[datetime], now: Optional[datetime] = None) -> Optional[int]:
    """Bugun ham hisobda: bugun oxirgi kun bo'lsa 0."""
    if moment is None:
        return None
    return max(0, (valid_until(moment) - (now or current_time()).date()).days)


def describe(pol: Policy) -> str:
    """Mijozga/kassirga ko'rsatiladigan qisqa qoida matni."""
    if not pol.active:
        return "Kashbek muddatsiz saqlanadi"
    unit = UNIT_LABELS[pol.unit]
    if pol.mode == ROLLING:
        return f"Har bir kashbek olingan kunidan {pol.value} {unit} saqlanadi, ishlatilmasa kuyadi"
    if pol.unit == MONTH and pol.value == 1:
        return "Har oy oxirida ishlatilmagan kashbek kuyadi"
    return f"Har {pol.value} {unit}lik davr oxirida ishlatilmagan kashbek kuyadi"


async def policy(session: AsyncSession, company_id: Optional[int] = None) -> Policy:
    """Kompaniya sozlamasi. Tenant bazasida bitta kompaniya — `company_id` berilmasa (yoki topilmasa) birinchi qator."""
    from apps.company.models import Company

    cols = (Company.bonus_expiry_mode, Company.bonus_expiry_value, Company.bonus_expiry_unit, Company.bonus_expiry_since)
    row = None
    if company_id is not None:
        row = (await session.execute(select(*cols).where(Company.id == company_id))).first()
    if row is None:
        row = (await session.execute(select(*cols).order_by(Company.id).limit(1))).first()
    if row is None:
        return Policy()
    mode, value, unit, since = row
    mode = (mode or NONE).upper()
    unit = (unit or DAY).upper()
    if mode not in MODES or unit not in UNITS or int(value or 0) < 1:
        return Policy(unit=unit if unit in UNITS else DAY)
    return Policy(mode=mode, value=int(value), unit=unit, since=since)


# ---------- partiyalar (mijoz qulfi ostida) ----------
def _open_lots(customer_id: int):
    return (select(CustomerBonusLot)
            .where(CustomerBonusLot.customer_id == customer_id, CustomerBonusLot.remaining > 0)
            .order_by(CustomerBonusLot.expires_at.asc().nulls_last(), CustomerBonusLot.earned_at, CustomerBonusLot.id))


async def _take(session: AsyncSession, customer_id: int, amount: Decimal, tx: Optional[CustomerBonusTransaction] = None,
                prefer_tx_ids: Iterable[int] = ()) -> Decimal:
    """Ochiq partiyalardan `amount` yechadi: avval `prefer_tx_ids` ochgan partiyalar, keyin eng avval kuyadigani.
    `tx` berilsa sarf izi yoziladi. Qaytaradi: haqiqatan yechilgan summa (partiyalar yetmasa kamroq)."""
    left = money(amount)
    if left <= 0:
        return _ZERO
    lots = list((await session.execute(_open_lots(customer_id))).scalars().all())
    prefer = {i for i in prefer_tx_ids if i is not None}
    if prefer:
        lots.sort(key=lambda lot: 0 if lot.tx_id in prefer else 1)   # barqaror: ichki tartib saqlanadi
    for lot in lots:
        if left <= 0:
            break
        part = min(money(lot.remaining), left)
        lot.remaining = money(lot.remaining) - part
        left -= part
        if tx is not None:
            session.add(CustomerBonusLotUse(lot_id=lot.id, tx_id=tx.id, amount=part))
    await session.flush()
    return money(amount) - left


async def _reconcile(session: AsyncSession, customer: Customer, pol: Policy, now: datetime) -> None:
    """Balans = ochiq partiyalar qoldig'i bo'lsin: ortiqcha balansga OPENING partiya, kamiga — eng eskidan yechish."""
    lots_sum = money(await session.scalar(
        select(func.coalesce(func.sum(CustomerBonusLot.remaining), 0))
        .where(CustomerBonusLot.customer_id == customer.id, CustomerBonusLot.remaining > 0)))
    diff = money(customer.bonus_balance) - lots_sum
    if diff > 0:
        session.add(CustomerBonusLot(customer_id=customer.id, tx_id=None, source="OPENING", amount=diff, remaining=diff,
                                     earned_at=now, expires_at=expires_at(pol, now)))
        await session.flush()
    elif diff < 0:
        await _take(session, customer.id, -diff)


async def _expire_due(session: AsyncSession, customer: Customer, pol: Policy, now: datetime) -> Decimal:
    """Muddati o'tgan partiyalarni kuydiradi: har kuyish sanasiga bitta EXPIRE harakati. Qaytaradi: kuygan summa."""
    if not pol.active:
        return _ZERO
    from apps.cashback.service import queue_for_1c

    due = (await session.execute(
        select(CustomerBonusLot)
        .where(CustomerBonusLot.customer_id == customer.id, CustomerBonusLot.remaining > 0,
               CustomerBonusLot.expires_at.is_not(None), CustomerBonusLot.expires_at <= now)
        .order_by(CustomerBonusLot.expires_at, CustomerBonusLot.id))).scalars().all()
    groups: dict[datetime, list[CustomerBonusLot]] = {}
    for lot in due:
        groups.setdefault(lot.expires_at, []).append(lot)
    burned = _ZERO
    for moment, lots in groups.items():
        total = min(money(sum((money(lot.remaining) for lot in lots), _ZERO)), max(_ZERO, money(customer.bonus_balance)))
        for lot in lots:
            lot.expired = money(lot.expired) + money(lot.remaining)
            lot.remaining = _ZERO
            lot.expired_at = now
        if total <= 0:
            continue
        tx = CustomerBonusTransaction(
            customer_id=customer.id, sale_id=None, external_id=f"CBE-{lots[0].id}", kind="EXPIRE", amount=-total,
            note=f"Kashbek muddati tugadi ({valid_until(moment):%d.%m.%Y} gacha edi)")
        session.add(tx)
        customer.bonus_balance = money(customer.bonus_balance) - total
        await session.flush()
        await queue_for_1c(session, tx)
        burned += total
    await session.flush()
    return burned


async def settle(session: AsyncSession, customer: Customer, *, pol: Optional[Policy] = None,
                 now: Optional[datetime] = None) -> Decimal:
    """Bonusga tegadigan har amaldan OLDIN: mijoz qatori qulflanadi (allaqachon qulflangan bo'lsa — o'sha), balans
    bazadan qayta o'qiladi, partiyalar balansga tenglashtiriladi va muddati o'tgani kuydiriladi. Shundan keyin
    `customer.bonus_balance` — haqiqatan ishlatsa bo'ladigan summa. Qaytaradi: hozir kuygan summa."""
    now = now or current_time()
    if pol is None:
        pol = await policy(session, getattr(customer, "company_id", None))
    await session.flush()
    await session.refresh(customer, attribute_names=["bonus_balance"], with_for_update=True)
    await _reconcile(session, customer, pol, now)
    return await _expire_due(session, customer, pol, now)


async def credit(session: AsyncSession, customer: Customer, tx: CustomerBonusTransaction, amount: Decimal, *,
                 pol: Policy, now: Optional[datetime] = None, source: str = "ACCRUAL") -> Optional[CustomerBonusLot]:
    """Yangi kirim — yangi partiya, muddati hozirgi qoida bo'yicha. Balansni chaqiruvchi o'zgartiradi."""
    amount = money(amount)
    if amount <= 0:
        return None
    now = now or current_time()
    lot = CustomerBonusLot(customer_id=customer.id, tx_id=tx.id, source=source, amount=amount, remaining=amount,
                           earned_at=now, expires_at=expires_at(pol, now))
    session.add(lot)
    await session.flush()
    return lot


async def consume(session: AsyncSession, customer: Customer, tx: CustomerBonusTransaction, amount: Decimal, *,
                  prefer_tx_ids: Iterable[int] = ()) -> None:
    """Sarf (SPEND, manfiy tuzatish): partiyalardan yechadi va izini yozadi. Balansni chaqiruvchi o'zgartiradi."""
    await _take(session, customer.id, amount, tx, prefer_tx_ids)


async def restore(session: AsyncSession, customer: Customer, tx: CustomerBonusTransaction, amount: Decimal, *,
                  spend_tx_ids: Iterable[int] = (), pol: Optional[Policy] = None, now: Optional[datetime] = None) -> None:
    """Qaytgan bonus (storno, qaytarish): `spend_tx_ids` sarflari yechgan partiyalarga qaytadi — eng uzoq
    yashaydiganidan boshlab, o'sha muddati bilan. Partiya kuyib bo'lgan bo'lsa — `GRACE_DAYS` kunlik yangi partiya;
    izi topilmagan qism (eski sarflar) — hozirgi qoida bo'yicha yangi partiya. Balansni chaqiruvchi o'zgartiradi."""
    left = money(amount)
    if left <= 0:
        return
    now = now or current_time()
    if pol is None:
        pol = await policy(session, getattr(customer, "company_id", None))
    ids = [i for i in spend_tx_ids if i is not None]
    grace = _ZERO
    if ids:
        rows = (await session.execute(
            select(CustomerBonusLotUse, CustomerBonusLot)
            .join(CustomerBonusLot, CustomerBonusLot.id == CustomerBonusLotUse.lot_id)
            .where(CustomerBonusLotUse.tx_id.in_(ids), CustomerBonusLotUse.amount > CustomerBonusLotUse.returned,
                   CustomerBonusLot.customer_id == customer.id)
            .order_by(CustomerBonusLot.expires_at.desc().nulls_first(), CustomerBonusLotUse.id.desc()))).all()
        for use, lot in rows:
            if left <= 0:
                break
            part = min(money(use.amount) - money(use.returned), left)
            use.returned = money(use.returned) + part
            left -= part
            if not pol.active:
                lot.expires_at = None
            elif lot.expires_at is None:
                # Partiya muddatsiz paytda yopilgan, qoida keyin yoqilgan — hozirgi qoida bo'yicha muddat oladi
                lot.expires_at = expires_at(pol, max(lot.earned_at, pol.since or lot.earned_at))
            if lot.expires_at is None or lot.expires_at > now:
                lot.remaining = money(lot.remaining) + part
            else:
                grace += part
    if grace > 0:
        session.add(CustomerBonusLot(customer_id=customer.id, tx_id=tx.id, source="REFUND", amount=grace, remaining=grace,
                                     earned_at=now, expires_at=grace_expires_at(pol, now)))
    if left > 0:
        session.add(CustomerBonusLot(customer_id=customer.id, tx_id=tx.id, source="REFUND", amount=left, remaining=left,
                                     earned_at=now, expires_at=expires_at(pol, now)))
    await session.flush()


async def burned_of(session: AsyncSession, tx_ids: Iterable[int]) -> Decimal:
    """Shu harakatlar ochgan partiyalardan qanchasi kuyib bo'lgan (qayta yechib olinmaydi)."""
    ids = [i for i in tx_ids if i is not None]
    if not ids:
        return _ZERO
    return money(await session.scalar(
        select(func.coalesce(func.sum(CustomerBonusLot.expired), 0)).where(CustomerBonusLot.tx_id.in_(ids))))


async def burned_after_restore(session: AsyncSession, spend_tx_ids: Iterable[int]) -> Decimal:
    """Shu sarflardan O'Z partiyasiga qaytarilgan bonusning keyin (ishlatilmay) kuyib ketgan qismi: partiya kuygan
    summasi va unga qaytarilgan summaning kichigi. Qaytarish bekor qilinganda bu qism qayta yechilmaydi."""
    ids = [i for i in spend_tx_ids if i is not None]
    if not ids:
        return _ZERO
    rows = (await session.execute(
        select(CustomerBonusLot.expired, func.sum(CustomerBonusLotUse.returned))
        .join(CustomerBonusLotUse, CustomerBonusLotUse.lot_id == CustomerBonusLot.id)
        .where(CustomerBonusLotUse.tx_id.in_(ids), CustomerBonusLotUse.returned > 0, CustomerBonusLot.expired > 0)
        .group_by(CustomerBonusLot.id, CustomerBonusLot.expired))).all()
    return money(sum((min(money(expired), money(returned)) for expired, returned in rows), _ZERO))


# ---------- o'qish (yozuvsiz) ----------
async def due_unswept(session: AsyncSession, customer_id: int, pol: Policy, now: Optional[datetime] = None) -> Decimal:
    """Muddati o'tgan, lekin hali kuydirilmagan qoldiq (fon vazifa yetib kelmagan) — ko'rsatiladigan balansdan ayiriladi."""
    if not pol.active:
        return _ZERO
    return money(await session.scalar(
        select(func.coalesce(func.sum(CustomerBonusLot.remaining), 0))
        .where(CustomerBonusLot.customer_id == customer_id, CustomerBonusLot.remaining > 0,
               CustomerBonusLot.expires_at.is_not(None), CustomerBonusLot.expires_at <= (now or current_time()))))


async def upcoming(session: AsyncSession, customer_id: int, pol: Policy, now: Optional[datetime] = None,
                   limit: int = 12) -> list[dict]:
    """Yaqinda kuyadigan summalar, sana bo'yicha (eng yaqini birinchi): amount, expires_at, valid_until, days_left."""
    if not pol.active:
        return []
    now = now or current_time()
    rows = (await session.execute(
        select(CustomerBonusLot.expires_at, func.sum(CustomerBonusLot.remaining))
        .where(CustomerBonusLot.customer_id == customer_id, CustomerBonusLot.remaining > 0,
               CustomerBonusLot.expires_at.is_not(None), CustomerBonusLot.expires_at > now)
        .group_by(CustomerBonusLot.expires_at).order_by(CustomerBonusLot.expires_at).limit(limit))).all()
    return [{"amount": money(total), "expires_at": moment, "valid_until": valid_until(moment),
             "days_left": days_left(moment, now)} for moment, total in rows]


async def usable(session: AsyncSession, customer: Customer, pol: Optional[Policy] = None,
                 now: Optional[datetime] = None) -> tuple[Decimal, list[dict], Policy]:
    """Ko'rsatish uchun: (ishlatsa bo'ladigan balans, yaqin kuyishlar, qoida) — hech narsa yozmaydi."""
    now = now or current_time()
    if pol is None:
        pol = await policy(session, getattr(customer, "company_id", None))
    balance = money(customer.bonus_balance)
    if not pol.active:
        return balance, [], pol
    balance = max(_ZERO, balance - await due_unswept(session, customer.id, pol, now))
    return balance, await upcoming(session, customer.id, pol, now), pol


def upcoming_json(rows: list[dict]) -> list[dict]:
    return [{"amount": float(r["amount"]), "valid_until": r["valid_until"].isoformat(),
             "expires_at": r["expires_at"].isoformat(), "days_left": r["days_left"]} for r in rows]


async def lots_by_tx(session: AsyncSession, tx_ids: Iterable[int]) -> dict[int, CustomerBonusLot]:
    """Harakat → u ochgan partiya (bir nechta bo'lsa eng avval kuyadigani) — ro'yxatlarda muddatni ko'rsatish uchun."""
    ids = [i for i in tx_ids if i is not None]
    if not ids:
        return {}
    out: dict[int, CustomerBonusLot] = {}
    for lot in (await session.execute(
            select(CustomerBonusLot).where(CustomerBonusLot.tx_id.in_(ids))
            .order_by(CustomerBonusLot.expires_at.asc().nulls_last(), CustomerBonusLot.id))).scalars().all():
        out.setdefault(lot.tx_id, lot)
    return out


# ---------- butun kompaniya bo'yicha ----------
_OPEN_MISSING_SQL = text(
    "INSERT INTO customer_bonus_lots (customer_id, tx_id, source, amount, remaining, expired, earned_at, expires_at, created_at) "
    "SELECT c.id, NULL, 'OPENING', c.bonus_balance - coalesce(l.total, 0), c.bonus_balance - coalesce(l.total, 0), 0, "
    "       CAST(:now AS timestamp), CAST(:expires AS timestamp), CAST(:now AS timestamp) "
    "FROM customers c LEFT JOIN (SELECT customer_id, sum(remaining) AS total FROM customer_bonus_lots "
    "                            WHERE remaining > 0 GROUP BY customer_id) l ON l.customer_id = c.id "
    "WHERE c.bonus_balance > 0 AND c.bonus_balance - coalesce(l.total, 0) > 0 "
    "FOR UPDATE OF c SKIP LOCKED")


async def open_missing_lots(session: AsyncSession, pol: Policy, now: datetime) -> int:
    """Partiyasiz qolgan balanslarga (eski ma'lumot) bitta so'rovda OPENING partiya ochadi. Shu paytda band
    (qulflangan) mijozlar o'tkazib yuboriladi — ularni o'z amali (`settle`) yoki keyingi aylanish tuzatadi."""
    result = await session.execute(_OPEN_MISSING_SQL, {"now": now, "expires": expires_at(pol, now)})
    return int(result.rowcount or 0)


async def apply_policy(session: AsyncSession, company, mode, value, unit, now: Optional[datetime] = None) -> bool:
    """Sozlamani saqlaydi. O'zgarmagan bo'lsa — False, hech narsaga tegilmaydi. O'zgargan bo'lsa: eski qoida bo'yicha
    muddati o'tib bo'lganlar avval kuydiriladi, keyin shu paytgacha yig'ilgan HAMMA keshbek (partiyasiz eski
    balanslar ham) muddati shu kundan yangi qoida bo'yicha qayta sanaladi (NONE — muddatsiz). Chaqiruvchi commit qiladi."""
    mode, value, unit = normalize(mode, value, unit)
    current = ((company.bonus_expiry_mode or NONE).upper(), int(company.bonus_expiry_value or 0),
               (company.bonus_expiry_unit or DAY).upper())
    if current[0] == NONE and mode == NONE:
        company.bonus_expiry_unit = unit
        return False
    if current == (mode, value, unit):
        return False
    now = now or current_time()
    old = Policy(mode=current[0], value=current[1], unit=current[2], since=company.bonus_expiry_since)
    if old.active:
        await _sweep_due(session, old, now, commit=False)
    company.bonus_expiry_mode, company.bonus_expiry_value, company.bonus_expiry_unit = mode, value, unit
    company.bonus_expiry_since = now
    new = Policy(mode=mode, value=value, unit=unit, since=now)
    await session.flush()
    await open_missing_lots(session, new, now)
    await session.execute(sa_update(CustomerBonusLot).where(CustomerBonusLot.remaining > 0)
                          .values(expires_at=expires_at(new, now)).execution_options(synchronize_session=False))
    return True


async def _sweep_due(session: AsyncSession, pol: Policy, now: datetime, *, commit: bool, batch: int = 500) -> tuple[int, Decimal]:
    """Muddati o'tgan partiyasi bor mijozlarni birma-bir (qulf ostida) kuydiradi."""
    customers = 0
    burned = _ZERO
    seen: set[int] = set()
    while True:
        ids = [i for i in (await session.execute(
            select(CustomerBonusLot.customer_id)
            .where(CustomerBonusLot.remaining > 0, CustomerBonusLot.expires_at.is_not(None),
                   CustomerBonusLot.expires_at <= now)
            .group_by(CustomerBonusLot.customer_id).order_by(CustomerBonusLot.customer_id).limit(batch))).scalars().all()
               if i not in seen]
        if not ids:
            break
        for customer_id in ids:
            seen.add(customer_id)
            try:
                customer = (await session.execute(
                    select(Customer).where(Customer.id == customer_id).with_for_update())).scalar_one_or_none()
                if customer is None:
                    continue
                amount = await settle(session, customer, pol=pol, now=now)
                if commit:
                    await session.commit()
                if amount > 0:
                    customers += 1
                    burned += amount
            except Exception as exc:  # noqa: BLE001 — bitta mijoz xatosi qolganlarini to'xtatmasin
                if not commit:
                    raise
                await session.rollback()
                print(f"[!] kashbek muddati: mijoz {customer_id} kuydirilmadi: {exc}")
    return customers, burned


async def sweep_tenant(session: AsyncSession, now: Optional[datetime] = None) -> dict:
    """Fon vazifaning bitta kompaniya uchun aylanishi (o'zi commit qiladi): partiyasiz balanslarga partiya, muddatsiz
    qolib ketgan partiyalarga muddat, keyin muddati o'tganlarni kuydirish. Muddat o'chirilgan kompaniyada — hech narsa."""
    now = now or current_time()
    pol = await policy(session)
    if not pol.active:
        return {"active": False, "opened": 0, "customers": 0, "expired": _ZERO}
    opened = await open_missing_lots(session, pol, now)
    await session.execute(sa_update(CustomerBonusLot)
                          .where(CustomerBonusLot.remaining > 0, CustomerBonusLot.expires_at.is_(None))
                          .values(expires_at=expires_at(pol, now)).execution_options(synchronize_session=False))
    await session.commit()
    customers, burned = await _sweep_due(session, pol, now, commit=True)
    return {"active": True, "opened": opened, "customers": customers, "expired": burned}


async def stats(session: AsyncSession, pol: Optional[Policy] = None, now: Optional[datetime] = None, soon_days: int = 7) -> dict:
    """Admin sahifa KPI'lari: jami va shu oyda kuygan, yaqin `soon_days` kunda kuyadigan summa va mijozlar soni."""
    now = now or current_time()
    if pol is None:
        pol = await policy(session)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    total = abs(money(await session.scalar(
        select(func.coalesce(func.sum(CustomerBonusTransaction.amount), 0)).where(CustomerBonusTransaction.kind == "EXPIRE"))))
    month = abs(money(await session.scalar(
        select(func.coalesce(func.sum(CustomerBonusTransaction.amount), 0))
        .where(CustomerBonusTransaction.kind == "EXPIRE", CustomerBonusTransaction.created_at >= month_start))))
    soon_amount, soon_customers = _ZERO, 0
    if pol.active:
        edge = _midnight(now.date() + timedelta(days=soon_days + 1))
        row = (await session.execute(
            select(func.coalesce(func.sum(CustomerBonusLot.remaining), 0), func.count(func.distinct(CustomerBonusLot.customer_id)))
            .where(CustomerBonusLot.remaining > 0, CustomerBonusLot.expires_at.is_not(None),
                   CustomerBonusLot.expires_at <= edge))).one()
        soon_amount, soon_customers = money(row[0]), int(row[1] or 0)
    return {"expired_total": total, "expired_month": month, "soon_amount": soon_amount, "soon_customers": soon_customers,
            "soon_days": soon_days}
