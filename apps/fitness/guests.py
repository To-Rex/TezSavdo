"""Bir martalik (kunlik) mijoz — egasining talabi (2026-12-04).

«Bir kun keladi, shug'ullanadi, ketadi»: ro'yxatdan o'tkazilmaydi (mijoz bazasiga qator YO'Q), abonement
biriktirilmaydi, lekin:

  * belgilangan summani to'laydi — narxlar sozlamada (`fitness_settings.values.guest_prices`, kassir summani
    o'zi yozmaydi: hisobot to'g'ri, «kam olib qoldim» bo'lmaydi);
  * pul MAVJUD sotuv yo'li bilan yoziladi (`create_sale_idempotent`, xizmat tovari `__FITNESS_GUEST__`) va ochiq
    smenaga bog'lanadi — kassa smenasining kutilgan naqdi, hisobotlar, 1C / keshbek qoidalari avvalgidek;
  * yuz terminali uni NOTANISH (STRANGER) deb suratga oladi — o'sha hodisa shu yozuvga avtomatik bog'lanadi
    (`on_stranger`; to'lovdan keyingi birinchi bog'lanmagan notanish), kerak bo'lsa qo'lda boshqasini tanlash
    mumkin (`link_photo`). Surat alohida saqlanmaydi — hodisaning o'zida (`event_photos`, o'sha muddat va
    o'sha ko'rish ruxsati).

Service funksiyalar commit qilmaydi — chaqiruvchi qiladi.
"""
from __future__ import annotations

import time as _time
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Optional

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from apps.fitness import service as fsvc
from apps.fitness import settings as fs
from apps.fitness.models import FitnessGuestVisit, FitnessTerminal, FitnessTerminalEvent

ZERO = Decimal("0")
GUEST_PRODUCT = "__FITNESS_GUEST__"
#: kassir tanlaydigan to'lov turi → `payments.payment_type`
PAYMENT_TYPES = {"cash": "CASH", "card": "CARD", "transfer": "TRANSFER"}
PAYMENT_LABELS = {"CASH": "Naqd", "CARD": "Karta", "TRANSFER": "O'tkazma"}
#: notanish hodisa qaysi to'lovga bog'lanadi: to'lovdan keyin shu vaqt ichida (mehmon eshikka boradi) …
LINK_AFTER = timedelta(minutes=20)
#: … yoki to'lovdan biroz OLDIN (mehmon avval terminalga urinib ko'rgan, keyin to'lagan)
LINK_BEFORE = timedelta(minutes=10)
#: qo'lda tanlash uchun ko'rsatiladigan notanish suratlar oralig'i
CHOOSE_WINDOW = timedelta(minutes=90)
#: eshikni masofadan ochish — faqat ochiq (hali ketmagan) tashrifga, shu muddat ichida
DOOR_WINDOW = timedelta(hours=12)


class GuestError(Exception):
    """Biznes-xato: `code` barqaror, `message` — odam tilida."""

    def __init__(self, code: str, message: str, status: int = 422):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


@dataclass
class DayStats:
    count: int
    total: Decimal
    by_type: dict[str, Decimal]
    inside: int


# --------------------------------------------------------------------------- narxlar


async def prices(session: AsyncSession) -> list[dict]:
    row = await fsvc.get_setting(session)
    return fs.guest_prices(row.values)


async def save_prices(session: AsyncSession, items: list[dict]) -> list[dict]:
    """Narxlarni saqlaydi (tozalangan). Boshqa sozlamalarga tegmaydi."""
    clean = fs.guest_prices({fs.GUEST_KEY: items})
    row = await fsvc.get_setting(session)
    values = dict(row.values or {})
    values[fs.GUEST_KEY] = clean
    row.values = values
    await session.flush()
    return clean


# --------------------------------------------------------------------------- sotuv


async def _guest_product(session: AsyncSession) -> int:
    """Bir martalik tashrif uchun «xizmat» tovari — omborga tegmaydi, kassa katalogida ko'rinmaydi (nofaol).
    Kompaniyada bitta (abonement tovari `__FITNESS_SUBSCRIPTION__` naqshi)."""
    from apps.product.models import Product

    pid = (await session.execute(select(Product.id).where(Product.external_id == GUEST_PRODUCT))).scalar_one_or_none()
    if pid is not None:
        return pid
    product = Product(name="Bir martalik tashrif", external_id=GUEST_PRODUCT, unit="dona", vat_rate=Decimal("0"),
                      is_active=False, is_weighted=False)
    session.add(product)
    await session.flush()
    return product.id


def _clean(value, limit: int) -> Optional[str]:
    text = " ".join(str(value or "").split())[:limit]
    return text or None


async def sell(session: AsyncSession, *, user, price_index: int, payment: str, name: str = "",
               phone: str = "", note: str = "", now: Optional[datetime] = None) -> FitnessGuestVisit:
    """Bir martalik tashrifni sotadi: sotuv (ochiq smenada) + yozuv. Commit — chaqiruvchida.

    Xato (`GuestError`): `no_prices` · `price_not_found` · `payment_invalid` · `no_shift`.
    """
    now = now or datetime.now()
    options = await prices(session)
    if not options:
        raise GuestError("no_prices", "Bir martalik tashrif narxi kiritilmagan — avval narx qo'shing", 409)
    try:
        chosen = options[int(price_index)]
    except (TypeError, ValueError, IndexError):
        raise GuestError("price_not_found", "Narx topilmadi — sahifani yangilang", 404) from None
    ptype = PAYMENT_TYPES.get(str(payment or "").strip().lower())
    if ptype is None:
        raise GuestError("payment_invalid", "To'lov turini tanlang: naqd, karta yoki o'tkazma", 400)
    branch_id = getattr(user, "branch_id", None) or None
    shift = await fsvc.current_shift(session, branch_id)
    if shift is None:
        raise GuestError("no_shift", "Smena ochilmagan — avval «Kassa · smena» sahifasida smena oching", 409)

    from sqlalchemy import update as sa_update

    from apps.sale.models import Payment
    from apps.sale.schemas import PaymentCreate, SaleCreate, SaleItemCreate
    from apps.sale.services import create_sale_idempotent

    amount = Decimal(chosen["price"])
    guest_name = _clean(name, 120)
    data = SaleCreate(
        external_id=f"FITG-{shift.id}-{int(_time.time() * 1000)}",
        branch_id=branch_id,
        total_amount=amount,
        discount_amount=ZERO,
        cash_received=amount,
        change_amount=ZERO,
        items=[SaleItemCreate(product_id=await _guest_product(session), quantity=Decimal("1"),
                              price=amount, discount=ZERO, amount=amount)],
        payments=[PaymentCreate(payment_type=ptype, amount=amount)],
        comment=f"Bir martalik tashrif: {chosen['name']}" + (f" — {guest_name}" if guest_name else ""),
        origin="FITNESS",
    )
    sale, _created = await create_sale_idempotent(
        session, data, cashier_id=getattr(user, "id", None), company_id=getattr(user, "company_id", None),
        cashier_branch_id=branch_id, origin="FITNESS",
    )
    sale.fitness_shift_id = shift.id
    await session.execute(sa_update(Payment).where(Payment.sale_id == sale.id).values(cash_shift_id=shift.id))
    guest = FitnessGuestVisit(
        visited_at=now, branch_id=branch_id, price_name=chosen["name"][:80], amount=amount, payment_type=ptype,
        sale_id=sale.id, shift_id=shift.id, name=guest_name, phone=_clean(phone, 30), note=_clean(note, 300),
        sold_by=getattr(user, "id", None),
        sold_by_name=(getattr(user, "username", None) or "")[:100] or None,
    )
    session.add(guest)
    await session.flush()
    # to'lovdan OLDIN kelgan notanish (mehmon avval eshikka urinib ko'rgan) — darhol bog'lanadi
    await _link_recent(session, guest)
    return guest


async def cancel(session: AsyncSession, guest: FitnessGuestVisit, *, user, reason: str,
                 now: Optional[datetime] = None) -> None:
    """Bekor qilish — FAQAT administrator (POS bekor qilish qoidasi), sabab majburiy; pul sotuvni bekor qilish
    (`cancel_sale` — mavjud storno yo'li) bilan qaytadi."""
    from apps.fitness import pos as fitpos

    role = str(getattr(getattr(user, "user_type", None), "value", "") or "").upper()
    if not fitpos.is_director(role):
        raise GuestError("forbidden", "Bir martalik tashrifni faqat administrator bekor qiladi", 403)
    reason = " ".join(str(reason or "").split())
    if len(reason) < 3:
        raise GuestError("reason_required", "Bekor qilish sababini yozing", 400)
    if guest.is_cancelled:
        raise GuestError("already_cancelled", "Bu tashrif allaqachon bekor qilingan", 409)
    if guest.sale_id:
        from apps.sale.models import Sale, SaleStatus
        from apps.sale.services import cancel_sale

        sale = (await session.execute(select(Sale).where(Sale.id == guest.sale_id))).scalar_one_or_none()
        if sale is not None and sale.status == SaleStatus.COMPLETED:
            await cancel_sale(session, sale, reason=reason[:300],
                              cancelled_by=(getattr(user, "username", None) or f"#{getattr(user, 'id', '')}"))
    guest.is_cancelled = True
    guest.cancelled_at = now or datetime.now()
    guest.cancelled_by_name = (getattr(user, "username", None) or "")[:100] or None
    guest.cancel_reason = reason[:300]
    await session.flush()


def checkout(guest: FitnessGuestVisit, *, now: Optional[datetime] = None) -> None:
    if guest.is_cancelled:
        raise GuestError("cancelled", "Tashrif bekor qilingan", 409)
    if guest.checked_out_at is not None:
        raise GuestError("already_out", "Mehmon allaqachon chiqib ketgan", 409)
    guest.checked_out_at = now or datetime.now()


def may_open_door(guest: FitnessGuestVisit, *, now: Optional[datetime] = None) -> Optional[str]:
    """Eshikni shu mehmon uchun ochish mumkinmi — `None` (mumkin) yoki sabab matni."""
    now = now or datetime.now()
    if guest.is_cancelled:
        return "Tashrif bekor qilingan"
    if guest.checked_out_at is not None:
        return "Mehmon chiqib ketgan"
    if now - guest.visited_at > DOOR_WINDOW:
        return "Tashrif eskirgan — eshik faqat bugungi ochiq tashrif uchun ochiladi"
    return None


# --------------------------------------------------------------------------- terminal surati


def _branch_matches(terminal: Optional[FitnessTerminal]):
    """Terminal filialga biriktirilgan bo'lsa — faqat o'sha filial (yoki filialsiz) mehmonlari."""
    if terminal is None or terminal.branch_id is None:
        return FitnessGuestVisit.id.is_not(None)
    return or_(FitnessGuestVisit.branch_id.is_(None), FitnessGuestVisit.branch_id == terminal.branch_id)


async def on_stranger(session: AsyncSession, event: FitnessTerminalEvent,
                      terminal: Optional[FitnessTerminal]) -> Optional[FitnessGuestVisit]:
    """Terminaldan notanish (STRANGER) hodisa keldi — shu paytda to'lagan, surati hali bog'lanmagan eng eski
    mehmonga bog'lanadi. Qaytadi: bog'langan mehmon yoki `None`."""
    happened = event.happened_at
    if (await session.execute(select(FitnessGuestVisit.id).where(
            FitnessGuestVisit.terminal_event_id == event.id).limit(1))).first() is not None:
        return None                               # bu surat allaqachon kimgadir bog'langan
    guest = (await session.execute(
        select(FitnessGuestVisit).where(
            FitnessGuestVisit.is_cancelled.is_(False),
            FitnessGuestVisit.terminal_event_id.is_(None),
            FitnessGuestVisit.visited_at >= happened - LINK_AFTER,
            FitnessGuestVisit.visited_at <= happened + LINK_BEFORE,
            _branch_matches(terminal))
        .order_by(FitnessGuestVisit.visited_at, FitnessGuestVisit.id).limit(1)
        .with_for_update(skip_locked=True))).scalar_one_or_none()
    if guest is None:
        return None
    guest.terminal_event_id, guest.photo_linked = event.id, "AUTO"
    await session.flush()
    return guest


async def _link_recent(session: AsyncSession, guest: FitnessGuestVisit) -> None:
    """Mehmon to'lovdan oldin terminalga urinib ko'rgan bo'lsa — o'sha notanish hodisani darhol bog'laydi."""
    taken = select(FitnessGuestVisit.terminal_event_id).where(FitnessGuestVisit.terminal_event_id.is_not(None))
    event_id = (await session.execute(
        select(FitnessTerminalEvent.id).where(
            FitnessTerminalEvent.kind == "STRANGER",
            FitnessTerminalEvent.customer_id.is_(None), FitnessTerminalEvent.user_id.is_(None),
            FitnessTerminalEvent.happened_at >= guest.visited_at - LINK_BEFORE,
            FitnessTerminalEvent.happened_at <= guest.visited_at,
            FitnessTerminalEvent.id.not_in(taken))
        .order_by(FitnessTerminalEvent.happened_at.desc()).limit(1))).scalar_one_or_none()
    if event_id is not None:
        guest.terminal_event_id, guest.photo_linked = int(event_id), "AUTO"
        await session.flush()


async def photo_choices(session: AsyncSession, guest: FitnessGuestVisit) -> list[dict]:
    """Qo'lda tanlash uchun: to'lov atrofidagi notanish suratlar (eng yaqini birinchi) va kimga bog'langani."""
    start, end = guest.visited_at - CHOOSE_WINDOW, guest.visited_at + CHOOSE_WINDOW
    rows = (await session.execute(
        select(FitnessTerminalEvent).where(
            FitnessTerminalEvent.kind == "STRANGER", FitnessTerminalEvent.customer_id.is_(None),
            FitnessTerminalEvent.user_id.is_(None), FitnessTerminalEvent.photo_key.is_not(None),
            FitnessTerminalEvent.happened_at >= start, FitnessTerminalEvent.happened_at <= end)
        .order_by(FitnessTerminalEvent.happened_at).limit(60))).scalars().all()
    owners = dict((await session.execute(
        select(FitnessGuestVisit.terminal_event_id, FitnessGuestVisit.id).where(
            FitnessGuestVisit.terminal_event_id.in_([r.id for r in rows])))).all()) if rows else {}
    out = [{"event_id": r.id, "time": r.happened_at.strftime("%H:%M:%S"),
            "delta_min": int((r.happened_at - guest.visited_at).total_seconds() // 60),
            "guest_id": owners.get(r.id), "mine": owners.get(r.id) == guest.id} for r in rows]
    out.sort(key=lambda x: abs(x["delta_min"]))
    return out[:24]


async def link_photo(session: AsyncSession, guest: FitnessGuestVisit, event_id: Optional[int]) -> None:
    """Qo'lda bog'lash (`event_id=None` — bog'lanishni olib tashlash). Faqat notanish hodisa, to'lov atrofida;
    boshqa mehmonga bog'langan bo'lsa — undan olinadi (bitta surat — bitta mehmon)."""
    if not event_id:
        guest.terminal_event_id, guest.photo_linked = None, None
        await session.flush()
        return
    event = (await session.execute(
        select(FitnessTerminalEvent).where(FitnessTerminalEvent.id == int(event_id)))).scalar_one_or_none()
    if event is None or event.kind != "STRANGER" or event.customer_id is not None or event.user_id is not None:
        raise GuestError("photo_not_found", "Bu surat notanish odamniki emas yoki o'chirilgan", 404)
    if abs(event.happened_at - guest.visited_at) > CHOOSE_WINDOW:
        raise GuestError("photo_far", "Surat bu tashrif vaqtidan juda uzoq", 409)
    await session.execute(update(FitnessGuestVisit)
                          .where(FitnessGuestVisit.terminal_event_id == event.id, FitnessGuestVisit.id != guest.id)
                          .values(terminal_event_id=None, photo_linked=None))
    guest.terminal_event_id, guest.photo_linked = event.id, "MANUAL"
    await session.flush()


# --------------------------------------------------------------------------- hisobot


def day_bounds(day: date) -> tuple[datetime, datetime]:
    start = datetime.combine(day, time.min)
    return start, start + timedelta(days=1)


async def stats(session: AsyncSession, start: datetime, end: datetime, *,
                branch_id: Optional[int] = None, now: Optional[datetime] = None) -> DayStats:
    """Davr ko'rsatkichlari — bekor qilinganlarsiz: soni, summasi, to'lov turi bo'yicha, hozir zalda."""
    now = now or datetime.now()
    cond = [FitnessGuestVisit.is_cancelled.is_(False), FitnessGuestVisit.visited_at >= start,
            FitnessGuestVisit.visited_at < end]
    if branch_id is not None:
        cond.append(FitnessGuestVisit.branch_id == branch_id)
    rows = (await session.execute(
        select(FitnessGuestVisit.payment_type, func.count(FitnessGuestVisit.id),
               func.coalesce(func.sum(FitnessGuestVisit.amount), 0))
        .where(*cond).group_by(FitnessGuestVisit.payment_type))).all()
    by_type = {str(t): Decimal(s or 0) for t, _c, s in rows}
    rules = await fsvc.rules_for(session)
    inside = int((await session.execute(
        select(func.count(FitnessGuestVisit.id)).where(
            *cond, FitnessGuestVisit.checked_out_at.is_(None),
            FitnessGuestVisit.visited_at >= now - timedelta(hours=rules.auto_checkout_hours)))).scalar() or 0)
    return DayStats(count=sum(int(c or 0) for _t, c, _s in rows), total=sum(by_type.values(), ZERO),
                    by_type=by_type, inside=inside)


async def list_between(session: AsyncSession, start: datetime, end: datetime, *, limit: int = 500,
                       branch_id: Optional[int] = None) -> list[FitnessGuestVisit]:
    query = select(FitnessGuestVisit).where(and_(FitnessGuestVisit.visited_at >= start,
                                                FitnessGuestVisit.visited_at < end))
    if branch_id is not None:
        query = query.where(FitnessGuestVisit.branch_id == branch_id)
    return list((await session.execute(
        query.order_by(FitnessGuestVisit.visited_at.desc(), FitnessGuestVisit.id.desc()).limit(limit)
    )).scalars().all())
