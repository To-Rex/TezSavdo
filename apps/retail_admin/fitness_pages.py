"""Fitnes zal admin sahifalari (`/retail-admin/fitness/...`) — MARKET va oshxonaga tegilmaydi.

Har sahifa `fitness_app` dependency'si bilan boshlanadi: u kompaniya turi FITNES bo'lmasa 404
qaytaradi — magazin/oshxona bu modulni hech qachon ko'rmaydi. Ruxsat bo'limlar orqali (mavjud
`can_write` / `access_of`), a'zo = mavjud `customers`, to'lov = mavjud `sale`/`payments`.

Sahifalar (`docs/FitnesSpecification/FUNKSIONALLIK.md`):
  * Bosh sahifa — kunlik ko'rsatkichlar, bugungi tashriflar, tugayotgan/qarzdorlar
  * Check-in — qidiruv (karta/telefon/ism), baholash, tashrif yozish, override (direktor PIN)
  * A'zolar — ro'yxat, filtrlar, detal (abonement/to'lov/tashrif/muzlatish)
  * Tariflar — CRUD (o'chirilmaydi, nofaol qilinadi)
  * Sotuv (abonement) — `create_sale_idempotent` orqali, chegirma tasdiqsiz (2026-12-04)
  * Kassa/smena — smena ochish/yopish, bugungi to'lovlar
  * Ilovadan so'rovlar — a'zo ilovasidan kelgan tarif so'rovlari (sotish / rad etish)
  * Jadval — shablon, davomat, trener scope
  * Trenerlar — CRUD, maosh hisoblash/to'lash
  * Xarajatlar — QRUD (maosh xarajati o'chirilmaydi)
  * Hisobotlar — summary/debtors/expiring, Excel
  * Sozlamalar — 12 biznes-qoida
"""
from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.customer.models import Customer
from apps.fitness import debts as fdebts
from apps.fitness import pos as fitpos
from apps.fitness import rules as rl
from apps.fitness import service as fsvc
from apps.fitness import settings as fs
from apps.fitness.models import (
    AttendanceStatus, FitnessAttendance, FitnessExpense,
    FitnessFreeze, FitnessMember, FitnessSalary, FitnessSchedule, FitnessSession, FitnessSetting, FitnessShift,
    FitnessTerminal, FitnessTerminalPerson,
    FitnessSubscription, FitnessTariff, FitnessTariffRequest, FitnessTrainer, FitnessVisit, SalaryStatus,
    SessionStatus, SubscriptionStatus, TariffType, TrainerPayModel, VisitResult,
)
from apps.retail_admin.di import can_write, get_admin_user, is_superadmin, role_value
from apps.retail_admin.routes import _cid, _redirect, _render
from apps.user.models import User
from config import tenancy
from config.database import get_async_session, get_control_session

log = logging.getLogger(__name__)

router = APIRouter(prefix="/retail-admin/fitness", tags=["Fitnes zal"], include_in_schema=False)


# ---------------------------------------------------------------------------
# Darvoza: faqat FITNES kompaniyasida
# ---------------------------------------------------------------------------

async def fitness_app(
    request: Request,
    user: User = Depends(get_admin_user),
) -> User:
    """Kompaniya turi FITNES bo'lmasa 404 — magazin va oshxona bu modulni ko'rmaydi."""
    tid = tenancy.current_tenant_id()
    tenant = tenancy.cached_tenants().get(tid) if tid else None
    btype = (getattr(tenant, "business_type", None) or "RETAIL").strip().upper()
    if btype != "FITNESS":
        raise HTTPException(status_code=404, detail="Bu bo'lim faqat fitnes zal kompaniyasida")
    return user


def _today() -> date:
    return date.today()


def _now() -> datetime:
    return datetime.now()


def _dec(value, default: str = "0") -> Decimal:
    try:
        return Decimal(str(value).replace(" ", "").replace(",", ".")) if str(value or "").strip() else Decimal(default)
    except Exception:  # noqa: BLE001
        return Decimal(default)


def _int(value, default: int = 0) -> int:
    try:
        return int(str(value).strip())
    except Exception:  # noqa: BLE001
        return default


def _parse_date(value: str | None, default: date | None = None) -> date | None:
    try:
        return date.fromisoformat((value or "").strip()) if value else default
    except ValueError:
        return default


def _parse_time(value: str | None) -> time | None:
    v = (value or "").strip()
    if not v:
        return None
    try:
        parts = v.split(":")
        return time(int(parts[0]), int(parts[1]) if len(parts) > 1 else 0)
    except (ValueError, IndexError):
        return None


def _scope_customers(user: User, query):
    """A'zo qidiruvi — faqat o'z kompaniyasi (mavjud `customers.company_id`)."""
    if _cid(user) is not None:
        query = query.where(Customer.company_id == _cid(user))
    return query.where(Customer.deleted_at.is_(None))


STATUS_LABELS = {
    SubscriptionStatus.ACTIVE: "Amalda", SubscriptionStatus.PENDING: "Kutilmoqda",
    SubscriptionStatus.FROZEN: "Muzlatilgan", SubscriptionStatus.EXHAUSTED: "Tashrif tugagan",
    SubscriptionStatus.EXPIRED: "Muddati o'tgan", SubscriptionStatus.CANCELLED: "Bekor qilingan",
    # ro'yxat holatlari (kichik harf — `rules.member_list_status`)
    "active": "Amalda", "pending": "Kutilmoqda", "frozen": "Muzlatilgan", "exhausted": "Tashrif tugagan",
    "expired": "Muddati o'tgan", "cancelled": "Bekor qilingan",
    "expiring": "Tugayotgan", "debtor": "Qarzdor", "no_sub": "Abonementsiz",
}
#: a'zoni o'chirishga to'sqinlik qiladigan abonement holatlari (`member_delete`; holat avval qayta hisoblanadi)
OPEN_SUBSCRIPTION = frozenset({SubscriptionStatus.ACTIVE, SubscriptionStatus.PENDING, SubscriptionStatus.FROZEN})
RESULT_LABELS = {VisitResult.GREEN: "Ruxsat", VisitResult.YELLOW: "Qarz bor", VisitResult.RED: "Bloklangan"}
# Kirish usuli (B41) — tashrif qanday yozilgani
METHOD_LABELS = {"FACE": "Yuz bilan", "CARD": "Karta bilan", "PHONE": "Telefon bilan",
                 "NAME": "Ism bilan", "MANUAL": "Qo‘lda"}
PAY_MODELS = {"FIXED": "Oylik", "PER_SESSION": "Dars bo'yicha", "PERCENT": "Foiz"}
EXPENSE_CATEGORIES = {"rent": "Ijara", "utilities": "Kommunal", "salary": "Maosh", "equipment": "Jihoz",
                      "cleaning": "Tozalash", "marketing": "Marketing", "other": "Boshqa"}


def _ctx(request: Request, user: User, name: str, **extra):
    return _render(request, name, user,
                   status_labels=STATUS_LABELS, result_labels=RESULT_LABELS,
                   pay_models=PAY_MODELS, expense_categories=EXPENSE_CATEGORIES,
                   today=_today(), writable=can_write(user, "fitness"), **extra)


# ---------------------------------------------------------------------------
# Bosh sahifa
# ---------------------------------------------------------------------------

@router.get("", response_class=HTMLResponse)
@router.get("/", response_class=HTMLResponse)
async def fitness_home(
    request: Request,
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    today = _today()
    await fsvc.auto_checkout(session, now=_now())
    schedule_ready = False
    try:
        await _materialize_sessions(session, today, today + timedelta(days=13))
        schedule_ready = True
    except Exception:  # noqa: BLE001 — jadval hali bo'sh bo'lishi mumkin
        pass
    await session.commit()

    from apps.sale.models import Payment, Sale, SaleStatus
    from apps.sale.models import PaymentType

    today_start = datetime.combine(today, time.min)
    tomorrow = datetime.combine(today + timedelta(days=1), time.min)

    # Bugungi tashriflar
    visits_today = (await session.execute(
        select(FitnessVisit).where(
            FitnessVisit.checked_in_at >= today_start,
            FitnessVisit.checked_in_at < tomorrow,
            FitnessVisit.is_cancelled.is_(False),
        ).order_by(FitnessVisit.checked_in_at.desc()).limit(30)
    )).scalars().all()
    visit_names = await _customer_names(session, [v.customer_id for v in visits_today])

    # Bugungi pul
    paid_today = (await session.execute(
        select(func.coalesce(func.sum(Payment.amount), 0)).join(Sale, Sale.id == Payment.sale_id)
        .where(Sale.status == SaleStatus.COMPLETED, Sale.created_at >= today_start, Sale.created_at < tomorrow)
    )).scalar() or 0

    members_total = (await session.execute(
        _scope_customers(user, select(func.count(Customer.id)))
    )).scalar() or 0
    active_subs = (await session.execute(
        select(func.count(FitnessSubscription.id)).where(
            FitnessSubscription.status == SubscriptionStatus.ACTIVE)
    )).scalar() or 0
    # a'zo ilovasidan kelgan yangi tarif so'rovlari — «Ilovadan so'rovlar» sahifasida
    pending_requests = (await session.execute(
        select(func.count(FitnessTariffRequest.id)).where(FitnessTariffRequest.status == "NEW"))).scalar() or 0
    shift = await fsvc.current_shift(session, None)

    rules = await fsvc.rules_for(session)
    # Tugayotgan va qarzdorlar (tez ko'rinish)
    subs = (await session.execute(
        select(FitnessSubscription).where(
            FitnessSubscription.status.in_([SubscriptionStatus.ACTIVE, SubscriptionStatus.PENDING])
        )
    )).scalars().all()
    expiring_ids, debtor_ids = [], []
    for s in subs:
        st = fsvc.refresh_status(s, today)
        days_left = (s.end_date - today).days if s.end_date else None
        debt = Decimal(s.total_price or 0) - Decimal(s.paid_amount or 0)
        if st == "active" and (
            (days_left is not None and days_left <= rules.expiring_days)
            or (s.visits_left is not None and s.visits_left <= rules.expiring_visits)
        ):
            expiring_ids.append(s.customer_id)
        if debt > 0:
            debtor_ids.append((s.customer_id, debt))
    expiring_names = await _customer_names(session, expiring_ids[:8])
    debtor_names = await _customer_names(session, [x[0] for x in debtor_ids[:8]])

    # «Hozir zalda» (2026-12-04): chiqmagan tashriflar (avtomatik chiqish muddati ichida) va bir martalik mehmonlar
    from apps.fitness import guests as fguests

    now = _now()
    inside_since = now - timedelta(hours=rules.auto_checkout_hours)
    inside = [v for v in visits_today if v.checked_out_at is None and v.checked_in_at >= inside_since
              and v.result != VisitResult.RED]
    inside_names = await _customer_names(session, [v.customer_id for v in inside])
    guest_stats = await fguests.stats(session, today_start, tomorrow, now=now)
    guests_inside = [g for g in await fguests.list_between(session, today_start, tomorrow, limit=50)
                     if not g.is_cancelled and g.checked_out_at is None and g.visited_at >= inside_since]
    guest_prices = await fguests.prices(session)
    await session.commit()

    return _ctx(request, user, "fitness/home.html",
                visits_today=visits_today, visit_names=visit_names,
                paid_today=paid_today, members_total=members_total,
                active_subs=active_subs,
                pending_requests=pending_requests,
                shift=shift, expiring=expiring_names, debtors=debtor_names,
                rules=rules, schedule_ready=schedule_ready,
                inside=inside, inside_names=inside_names, now=now,
                guest_stats=guest_stats, guests_inside=guests_inside, guest_prices=guest_prices)


async def _customer_names(session: AsyncSession, ids: list[int]) -> dict[int, str]:
    ids = [i for i in set(ids) if i]
    if not ids:
        return {}
    rows = (await session.execute(select(Customer.id, Customer.name).where(Customer.id.in_(ids)))).all()
    return {cid: name for cid, name in rows}


# ---------------------------------------------------------------------------
# Check-in
# ---------------------------------------------------------------------------

@router.get("/checkin", response_class=HTMLResponse)
async def checkin_page(
    request: Request,
    term: str = Query(default=""),
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    """Qidiruv: karta UID → telefon (oxirgi 4/7+) → ism. Baholash darhol ko'rsatiladi."""
    today, now = _today(), _now()
    results = []
    term = (term or "").strip()
    if term:
        q = _scope_customers(user, select(Customer))
        # karta UID
        card_ids = select(FitnessMember.customer_id).where(FitnessMember.card_uid == term)
        cond = [Customer.id.in_(card_ids), Customer.external_id == term,
                Customer.card_number == term]
        digits = "".join(ch for ch in term if ch.isdigit())
        if len(digits) >= 4:
            cond.append(Customer.phone_number.like(f"%{digits[-9:]}"))
        if len(term) >= 2:
            cond.append(Customer.name.ilike(f"%{term}%"))
        q = q.where(or_(*cond)).limit(8)
        members = (await session.execute(q)).scalars().all()
        for m in members:
            ev, sub = await fsvc.evaluate(session, m, now=now, today=today)
            results.append({"member": m, "eval": ev, "sub": sub})
        await session.commit()

    return _ctx(request, user, "fitness/checkin.html", term=term, results=results)


@router.post("/checkin")
async def checkin_create(
    member_id: int = Form(...),
    override_reason: str = Form(""),
    pin: str = Form(""),
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    today, now = _today(), _now()
    member = (await session.execute(_scope_customers(user, select(Customer).where(Customer.id == member_id)))).scalar_one_or_none()
    if member is None:
        return _redirect("/fitness/checkin", err="A'zo topilmadi")
    ev, sub = await fsvc.evaluate(session, member, now=now, today=today)
    override_by = None
    if ev.blocks_entry:
        if not override_reason.strip():
            await session.commit()
            return _redirect(f"/fitness/checkin?term={member.name}", err=f"Kirish bloklangan: {ev.reason_code}")
        # Direktor PIN — SOZLAMADA xesh bilan (`fitness_settings.override_pin_hash`), urinish chegarasi
        # va audit bilan. PIN o'rnatilmagan bo'lsa override UMUMAN yopiq; kodda qotib qolgan raqam YO'Q.
        from apps.fitness import safety
        ok, why = await fsvc.check_override_pin(session, pin, now=now)
        await session.commit()
        if not ok:
            msg = {
                "pin_not_set": "Override PIN o'rnatilmagan — administratordan «Fitnes sozlamalari»da PIN qo'yishni so'rang",
                "pin_locked": f"PIN qulflangan ({safety.PIN_LOCK_MINUTES} daqiqa) — juda ko'p xato urinish",
                "invalid_pin": "Direktor PIN noto'g'ri",
            }.get(why, "Direktor PIN noto'g'ri")
            return _redirect(f"/fitness/checkin?term={member.name}", err=msg)
        override_by = getattr(user, "username", None) or f"#{getattr(user, 'id', '')}"
        ev.result = "red"
        ev.visit_deducted = False
    visit = await fsvc.record_visit(session, member, ev, sub, now=now, method="MANUAL",
                                    override_by=override_by, override_reason=(override_reason or None))
    await session.commit()
    return _redirect("/fitness/checkin", msg=f"{member.name}: {RESULT_LABELS.get(VisitResult(ev.result.upper()), ev.result)}")


@router.post("/checkin/{visit_id}/checkout")
async def checkin_checkout(
    visit_id: int,
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    visit = (await session.execute(select(FitnessVisit).where(FitnessVisit.id == visit_id))).scalar_one_or_none()
    if visit is None or visit.checked_out_at is not None:
        return _redirect("/fitness/checkin", err="Tashrif topilmadi yoki allaqachon yopilgan")
    visit.checked_out_at = _now()
    await session.commit()
    return _redirect("/fitness/checkin", msg="Tashrif yopildi")


@router.post("/checkin/{visit_id}/cancel")
async def checkin_cancel(
    visit_id: int,
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    """Tashrifni bekor qilish: limit ayirilgan bo'lsagina qaytariladi."""
    visit = (await session.execute(select(FitnessVisit).where(FitnessVisit.id == visit_id))).scalar_one_or_none()
    if visit is None or visit.is_cancelled:
        return _redirect("/fitness/checkin", err="Tashrif topilmadi")
    if visit.visit_deducted and visit.subscription_id:
        sub = (await session.execute(
            select(FitnessSubscription).where(FitnessSubscription.id == visit.subscription_id))).scalar_one_or_none()
        if sub is not None and sub.visits_left is not None:
            sub.visits_left = int(sub.visits_left) + 1
    visit.is_cancelled = True
    await session.commit()
    return _redirect("/fitness/checkin", msg="Tashrif bekor qilindi")


# ---------------------------------------------------------------------------
# A'zolar
# ---------------------------------------------------------------------------

@router.get("/members", response_class=HTMLResponse)
async def members_list(
    request: Request,
    q: str = Query(default=""),
    status: str = Query(default=""),
    face: str = Query(default=""),          # B40: «rasmi yo‘q» / «terminalda xato»
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    today = _today()
    query = _scope_customers(user, select(Customer))
    if q.strip():
        digits = "".join(ch for ch in q if ch.isdigit())
        like = f"%{q.strip()}%"
        cond = [Customer.name.ilike(like), Customer.external_id.ilike(like)]
        if len(digits) >= 3:
            cond.append(Customer.phone_number.like(f"%{digits[-9:]}%"))
        query = query.where(or_(*cond))
    customers = (await session.execute(query.order_by(Customer.name).limit(200))).scalars().all()

    ids = [c.id for c in customers]
    cards = {r.customer_id: r for r in (await session.execute(
        select(FitnessMember).where(FitnessMember.customer_id.in_(ids))
    )).scalars().all()} if ids else {}
    subs = {}
    if ids:
        rows = (await session.execute(
            select(FitnessSubscription).where(FitnessSubscription.customer_id.in_(ids))
            .order_by(FitnessSubscription.created_at.desc())
        )).scalars().all()
        for s in rows:
            subs.setdefault(s.customer_id, s)

    rows = []
    rules = await fsvc.rules_for(session)
    for c in customers:
        sub = subs.get(c.id)
        debt = max(Decimal("0"), -Decimal(c.balance or 0))
        if sub is not None:
            st = fsvc.refresh_status(sub, today)
            days_left = (sub.end_date - today).days if sub.end_date else None
            st = rl.member_list_status(sub_status=st, days_left=days_left, visits_left=sub.visits_left,
                                       debt=debt, rules=rules, has_subscription=True)
        else:
            st = "no_sub"
            days_left = None
        if status and st != status:
            continue
        if face == "no_photo":
            # B40 — rasmi yo'q a'zo (kartasi bo'lmasa ham rasm yo'q hisoblanadi)
            card = cards.get(c.id)
            if card is not None and card.photo_key:
                continue
        rows.append({"member": c, "sub": sub, "status": st, "days_left": days_left,
                     "debt": debt, "card": cards.get(c.id)})
    # B40 — «terminalda xato» filtri: yozuvi XATO holatda bo'lgan a'zolar
    if face == "error" and ids:
        broken = {int(cid) for (cid,) in (await session.execute(
            select(FitnessTerminalPerson.customer_id).where(
                FitnessTerminalPerson.customer_id.in_(ids),
                FitnessTerminalPerson.sync_state == "ERROR").distinct())).all()}
        rows = [r for r in rows if r["member"].id in broken]
    await session.commit()
    # «Yangi a'zo» formasidagi tarif tanlovi (2026-12-03): faol tariflar + ochiq smena holati.
    # Smena ochiq bo'lmasa — to'lov talab qiladigan tarif sotilmaydi; forma buni oldindan aytadi.
    tariffs = (await session.execute(
        select(FitnessTariff).where(FitnessTariff.is_active.is_(True))
        .order_by(FitnessTariff.price, FitnessTariff.name))).scalars().all()
    shift = await fsvc.current_shift(session, getattr(user, "branch_id", None) or None)
    await session.commit()
    role = str(getattr(getattr(user, "user_type", None), "value", "") or "").upper()
    return _ctx(request, user, "fitness/members.html", rows=rows, q=q, status=status, face=face,
                tariffs=tariffs, has_shift=shift is not None,
                can_delete=role in ("ADMIN", "SUPERADMIN"))


@router.get("/members/{member_id}/visits")
async def member_visits(
    member_id: int,
    limit: int = Query(default=60),
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    """A'zoning kirish/chiqish tarixi — ro'yxatdagi «Tashriflar» oynasi uchun (JSON).

    Har qator: qachon kirgan, qachon chiqqan, zalda qancha turgan, natija,
    qaysi usulda (yuz / karta / qo'lda), tashrif limitidan ayirilganmi.
    Bekor qilingan tashriflar `cancelled` bilan belgilanadi (yashirilmaydi — tarix).
    """
    from apps.fitness.models import FitnessVisit, VisitResult
    from apps.fitness.roster import reason_label

    member = (await session.execute(
        _scope_customers(user, select(Customer).where(
            Customer.id == member_id, Customer.deleted_at.is_(None))))).scalar_one_or_none()
    if member is None:
        return JSONResponse({"ok": False, "error": "A'zo topilmadi"}, status_code=404)

    limit = max(1, min(int(limit or 60), 300))
    rows = (await session.execute(
        select(FitnessVisit).where(FitnessVisit.customer_id == member_id)
        .order_by(FitnessVisit.checked_in_at.desc(), FitnessVisit.id.desc()).limit(limit)
    )).scalars().all()

    # Zalda hozir turganmi — eng yangi ochiq tashrif
    inside_since = None
    for v in rows:
        if v.checked_out_at is None and not v.is_cancelled:
            inside_since = v.checked_in_at
            break

    items = []
    for v in rows:
        stayed = None
        if v.checked_out_at and v.checked_in_at:
            # Manfiy bo'lmasin — chiqish kirishdan oldin yozilgan bo'lsa (vaqt tuzatilgan)
            stayed = max(0, int((v.checked_out_at - v.checked_in_at).total_seconds() // 60))
        items.append({
            "id": v.id,
            "in": v.checked_in_at.strftime("%d.%m.%Y %H:%M") if v.checked_in_at else "",
            "out": v.checked_out_at.strftime("%d.%m.%Y %H:%M") if v.checked_out_at else "",
            "in_day": v.checked_in_at.strftime("%d.%m") if v.checked_in_at else "",
            "in_time": v.checked_in_at.strftime("%H:%M") if v.checked_in_at else "",
            "out_time": v.checked_out_at.strftime("%H:%M") if v.checked_out_at else "",
            "stayed": stayed,                      # daqiqa; None — hali chiqmagan
            "open": v.checked_out_at is None and not v.is_cancelled,
            "cancelled": bool(v.is_cancelled),
            "result": v.result.value if v.result else "",
            "result_label": RESULT_LABELS.get(v.result, v.result.value if v.result else ""),
            "method": v.method or "",
            "method_label": METHOD_LABELS.get(v.method, v.method or ""),
            "deducted": bool(v.visit_deducted),
            "visits_left": v.visits_left_after,
            "reason": reason_label(v.reason_code) if v.reason_code else "",
            "override": bool(v.override_by),
            "override_by": v.override_by or "",
            "override_reason": v.override_reason or "",
            "terminal": bool(v.terminal_id),
        })
    await session.commit()
    return JSONResponse({
        "ok": True,
        "member": {"id": member.id, "name": member.name or ""},
        "inside": inside_since.strftime("%H:%M") if inside_since else "",
        "total": len(items),
        "items": items,
    })


@router.get("/members/{member_id}", response_class=HTMLResponse)
async def member_detail(
    member_id: int,
    request: Request,
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    today = _today()
    member = (await session.execute(
        _scope_customers(user, select(Customer).where(Customer.id == member_id)))).scalar_one_or_none()
    if member is None:
        raise HTTPException(404, "A'zo topilmadi")
    card = (await session.execute(
        select(FitnessMember).where(FitnessMember.customer_id == member.id))).scalar_one_or_none()
    subs = (await session.execute(
        select(FitnessSubscription).where(FitnessSubscription.customer_id == member.id)
        .order_by(FitnessSubscription.created_at.desc())
    )).scalars().all()
    for s in subs:
        fsvc.refresh_status(s, today)
    visits = (await session.execute(
        select(FitnessVisit).where(FitnessVisit.customer_id == member.id, FitnessVisit.is_cancelled.is_(False))
        .order_by(FitnessVisit.checked_in_at.desc()).limit(40)
    )).scalars().all()
    freezes = (await session.execute(
        select(FitnessFreeze).where(FitnessFreeze.subscription_id.in_([s.id for s in subs]))
        .order_by(FitnessFreeze.start_date.desc())
    )).scalars().all() if subs else []
    trainers = (await session.execute(
        select(FitnessTrainer).where(FitnessTrainer.is_active.is_(True)).order_by(FitnessTrainer.full_name)
    )).scalars().all()
    tariffs = (await session.execute(
        select(FitnessTariff).where(FitnessTariff.is_active.is_(True)).order_by(FitnessTariff.name)
    )).scalars().all()

    from apps.sale.models import Sale, SaleStatus
    payments = []
    sale_ids = [s.sale_id for s in subs if s.sale_id]
    if sale_ids:
        payments = (await session.execute(
            select(Sale).where(Sale.id.in_(sale_ids)).order_by(Sale.created_at.desc())
        )).scalars().all()

    debt = max(Decimal("0"), -Decimal(member.balance or 0))
    # qarzni to'lash (2026-12-03): faol kassalar, ochiq smena, oxirgi to'lovlar
    from apps.sale.models import Cashbox
    cashboxes = (await session.execute(
        select(Cashbox).where(Cashbox.is_active.is_(True), Cashbox.deleted_at.is_(None))
        .order_by(Cashbox.sort_order, Cashbox.id))).scalars().all()
    has_shift = await fsvc.current_shift(session, getattr(user, "branch_id", None) or None) is not None
    debt_payments = await fdebts.recent_payments(session, member.id)
    # a'zo ilovasidan kelgan, hali ko'rilmagan tarif so'rovlari — kartada eslatma va «Sotish» shu tarif bilan
    tariff_requests = (await session.execute(
        select(FitnessTariffRequest).where(FitnessTariffRequest.customer_id == member.id,
                                           FitnessTariffRequest.status == "NEW")
        .order_by(FitnessTariffRequest.created_at.desc()))).scalars().all()
    sell_tariff = _int(request.query_params.get("tariff"), 0)
    sell_start = "first_visit" if request.query_params.get("start") == "first_visit" else "today"
    await session.commit()
    # Yuz terminali kartasi (docs/FITNESS_FACE_TERMINAL.md, B38) — faqat yoqilgan kompaniyada
    from apps.fitness import bridge_sync as _bsync
    face_on = await _bsync.effective_enabled(session)
    face_terminals = []
    if face_on:
        face_terminals = (await session.execute(
            select(FitnessTerminal).where(FitnessTerminal.is_active.is_(True)).order_by(FitnessTerminal.id)
        )).scalars().all()
    return _ctx(request, user, "fitness/member_detail.html", member=member, card=card, subs=subs,
                visits=visits, freezes=freezes, trainers=trainers, tariffs=tariffs, payments=payments,
                debt=debt, rules=await fsvc.rules_for(session),
                cashboxes=cashboxes, has_shift=has_shift, debt_payments=debt_payments,
                tariff_requests=tariff_requests, sell_tariff=sell_tariff, sell_start=sell_start,
                face_on=face_on, face_terminals=face_terminals,
                face_edit=role_value(user) in ("SUPERADMIN", "ADMIN", "MANAGER"))


@router.post("/members/create")
async def member_create(
    name: str = Form(...),
    phone: str = Form(""),
    gender: str = Form(""),
    card_uid: str = Form(""),
    trainer_id: str = Form(""),
    notes: str = Form(""),
    # --- tarif (ixtiyoriy): tanlansa, abonement BITTA tranzaksiyada sotiladi (egasining talabi 2026-12-03)
    tariff_id: str = Form(""),
    start_mode: str = Form("today"),
    paid_now: str = Form("0"),
    discount_percent: str = Form("0"),
    discount_amount: str = Form("0"),
    discount_reason: str = Form(""),
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    """Yangi a'zo (va ixtiyoriy — darhol abonement).

    Tarif tanlansa, a'zo va abonement **bitta tranzaksiyada** yoziladi: abonement sotilmasa
    (smena yo'q, tarif nofaol, chegirma / to'lov noto'g'ri) — a'zo ham YARATILMAYDI. Bu ataylab:
    yarim qolgan holat (a'zo bor, to'lovi yo'q) keyin chalkashlik tug'diradi.

    Tarif tanlanmasa — avvalgidek oddiy a'zo (abonement keyin kartochkadan sotiladi).
    """
    if not can_write(user, "fitness"):
        return _redirect("/fitness/members", err="Ruxsat yo'q")
    digits = "".join(ch for ch in phone if ch.isdigit())
    if not name.strip():
        return _redirect("/fitness/members", err="Ism majburiy")
    if digits:
        dup = (await session.execute(
            _scope_customers(user, select(Customer.id).where(Customer.phone_number.like(f"%{digits[-9:]}%")))
        )).scalar_one_or_none()
        if dup is not None:
            return _redirect("/fitness/members", err="Bu telefon bilan a'zo allaqachon bor")

    chosen = _int(tariff_id) if (tariff_id or "").strip() else None
    if chosen is not None:
        # tarifni oldindan tekshiramiz — a'zo yaratib, keyin bekor qilish kerak bo'lmasin
        tariff = (await session.execute(
            select(FitnessTariff).where(FitnessTariff.id == chosen))).scalar_one_or_none()
        if tariff is None or not tariff.is_active:
            return _redirect("/fitness/members", err="Tarif topilmadi yoki nofaol")

    member = Customer(name=name.strip(), phone_number=(phone.strip() or None),
                      gender=(gender or None), company_id=_cid(user))
    session.add(member)
    await session.flush()
    session.add(FitnessMember(
        customer_id=member.id,
        card_uid=(card_uid.strip() or None),
        trainer_id=_int(trainer_id) if trainer_id.strip() else None,
        notes=(notes.strip() or None),
    ))
    await session.flush()

    if chosen is None:
        await session.commit()
        return _redirect(f"/fitness/members/{member.id}", msg="A'zo qo'shildi")

    # --- darhol abonement: sotuv yo'li o'zgarmaydi (create_sale_idempotent), faqat bitta tranzaksiyada
    try:
        await subscribe_member(
            session, member=member, tariff_id=chosen, user=user, start_mode=start_mode,
            discount_percent=discount_percent, discount_amount=discount_amount,
            discount_reason=discount_reason, paid_now=paid_now, note="",
        )
    except SubscribeError as e:
        await session.rollback()          # a'zo ham yaratilmaydi — yarim holat qolmasin
        return _redirect("/fitness/members", err=f"A'zo qo'shilmadi: {e.message}")
    await session.commit()
    return _redirect(f"/fitness/members/{member.id}", msg="A'zo qo'shildi va abonement sotildi")


@router.post("/members/{member_id}/delete")
async def member_delete(
    member_id: int,
    reason: str = Form(""),
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
    control: AsyncSession = Depends(get_control_session),
):
    """A'zoni o'chirish (soft-delete) — faqat ADMIN / SUPERADMIN (egasining talabi 2026-12-03).

    Nega kerak: adashib yaratilgan yozuv. Mijoz **butunlay yo'qolmaydi** — `deleted_at` qo'yiladi,
    tarix (sotuv, qarz, tashrif, 1C kodi) saqlanadi va hisobotlar buzilmaydi.

    Xavfsizlik qoidalari (yumshatma):

      * faqat ADMIN / SUPERADMIN — resepshn o'chira olmaydi (tarix tasodifan yo'qolmasin);
      * **to'lovi yoki qarzi bo'lsa rad etiladi** — avval hisob-kitob qilinadi (qarz yoki pul
        qolgan mijozni o'chirib bo'lmaydi: keyin uni topib bo'lmaydi);
      * ochiq abonement (`ACTIVE` / `PENDING` / `FROZEN` — holat avval qayta hisoblanadi) bo'lsa rad etiladi;
      * 1C kodi bo'lsa — avval 1C da o'chiriladi (mavjud `delete_client` yo'li), keyin lokal.
    """
    role = str(getattr(getattr(user, "user_type", None), "value", "") or "").upper()
    if role not in ("ADMIN", "SUPERADMIN"):
        return _redirect("/fitness/members", err="A'zoni faqat administrator o'chiradi")
    member = (await session.execute(
        _scope_customers(user, select(Customer).where(
            Customer.id == member_id, Customer.deleted_at.is_(None))))).scalar_one_or_none()
    if member is None:
        return _redirect("/fitness/members", err="A'zo topilmadi")

    # 1) ochiq abonement bo'lmasin. Holat ustuni — faqat kesh: avval HOZIRGI holat hisoblanadi (2026-12-04 topildi:
    #    muddati o'tgani keshda ACTIVE turib o'chirishni bekorga rad etardi, muzlatilgani esa hisobga olinmay
    #    to'langan abonementli a'zo o'chib ketardi). Ochiq = amalda, boshlanmagan yoki muzlatilgan.
    from apps.fitness.models import FitnessSubscription, SubscriptionStatus
    today = _today()
    subs = (await session.execute(
        select(FitnessSubscription).where(
            FitnessSubscription.customer_id == member.id,
            FitnessSubscription.status != SubscriptionStatus.CANCELLED))).scalars().all()
    for sub in subs:
        await fsvc.refresh_status_for(session, sub, today)
    open_subs = [s for s in subs if s.status in OPEN_SUBSCRIPTION]
    if open_subs:
        kinds = ", ".join(sorted({STATUS_LABELS[s.status].lower() for s in open_subs}))
        return _redirect("/fitness/members",
                         err=f"Ochiq abonementi bor ({kinds}) — avval abonementni bekor qiling")

    # 2) qarz yoki qoldiq bo'lmasin (hisob-kitob tugagan bo'lsin)
    debt = await fsvc.customer_debt(session, member.id)
    balance = Decimal(member.balance or 0)
    if debt > Decimal("0") or balance > Decimal("0"):
        return _redirect("/fitness/members",
                         err=f"Hisob-kitob tugamagan: qarz {debt:,.0f} so'm, balans {balance:,.0f} so'm")

    # 3) 1C da ham o'chirish (sozlangan bo'lsa) — mavjud yo'l, qayta yozilmaydi
    tid = tenancy.current_tenant_id()
    if member.external_id and tid:
        from apps.company.models import Company
        from apps.customer.routes import delete_client_in_1c, onec_configured
        company = await session.get(Company, tid)
        if company is not None and onec_configured(user, company):
            try:
                await delete_client_in_1c(user, external_id=member.external_id, company=company)
            except HTTPException as e:
                return _redirect("/fitness/members", err=f"1C: {e.detail}")
            except Exception as e:  # noqa: BLE001
                return _redirect("/fitness/members", err=f"1C: {str(e)[:120]}")

    name = member.name
    member.deleted_at = datetime.now()
    # a'zo kartochkasiga sabab yoziladi (Customer da `notes` yo'q — karta o'z izohini saqlaydi)
    note = (reason or "").strip()
    card = (await session.execute(
        select(FitnessMember).where(FitnessMember.customer_id == member.id))).scalar_one_or_none()
    if card is not None and note:
        card.notes = (((card.notes or "").strip() + f" [o'chirildi: {note}]").strip())[:1000]
    from apps.fitness import bridge_sync as _bsync
    await _bsync.mark(session, customer_id=member.id, reason="deleted")   # terminaldan ham olib tashlanadi
    await session.commit()

    # mobil ilova bog'lanishini yopamiz (oddiy mijoz o'chirish yo'li bilan bir xil).
    # Markaziy jadval bo'lmasa (sinov / faqat 1C bilan ishlaydigan kompaniya) — jim o'tamiz:
    # o'chirish allaqachon bajarilgan, faqat bog'lanish yangilanmaydi.
    if tid is not None:
        try:
            from apps.customer.control_models import CustomerCompanyLink
            from sqlalchemy import text as _text

            exists = (await control.execute(_text(
                "SELECT to_regclass('public.customer_company_links') IS NOT NULL"))).scalar()
            if exists:
                links = (await control.execute(
                    select(CustomerCompanyLink).where(
                        CustomerCompanyLink.tenant_id == tid,
                        CustomerCompanyLink.customer_id == member.id))).scalars().all()
                for link in links:
                    if link.status != "INACTIVE":
                        link.status = "INACTIVE"
                await control.commit()
        except Exception as e:  # noqa: BLE001 — bog'lanish yangilanmasa ham o'chirish bajarilgan
            await control.rollback()
            log.info("mijoz bog'lanishi yangilanmadi (%s): %s", member.id, e)
    log.info("a'zo o'chirildi: %s (kim: %s)", name, user.username)
    return _redirect("/fitness/members", msg=f"A'zo o'chirildi: {name}")


@router.post("/members/{member_id}/update")
async def member_update(
    member_id: int,
    name: str = Form(...),
    phone: str = Form(""),
    gender: str = Form(""),
    card_uid: str = Form(""),
    trainer_id: str = Form(""),
    notes: str = Form(""),
    is_blocked: str = Form(""),
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    if not can_write(user, "fitness"):
        return _redirect(f"/fitness/members/{member_id}", err="Ruxsat yo'q")
    member = (await session.execute(
        _scope_customers(user, select(Customer).where(Customer.id == member_id)))).scalar_one_or_none()
    if member is None:
        return _redirect("/fitness/members", err="A'zo topilmadi")
    member.name = name.strip() or member.name
    member.phone_number = phone.strip() or None
    member.gender = gender or None
    card = (await session.execute(
        select(FitnessMember).where(FitnessMember.customer_id == member.id))).scalar_one_or_none()
    if card is None:
        card = FitnessMember(customer_id=member.id)
        session.add(card)
    card.card_uid = card_uid.strip() or None
    card.trainer_id = _int(trainer_id) if trainer_id.strip() else None
    card.notes = notes.strip() or None
    card.is_blocked = bool(is_blocked)
    await session.commit()
    return _redirect(f"/fitness/members/{member_id}", msg="Saqlandi")


# ---------------------------------------------------------------------------
# Tariflar
# ---------------------------------------------------------------------------

@router.get("/tariffs", response_class=HTMLResponse)
async def tariffs_list(
    request: Request,
    include_inactive: int = Query(default=0),
    deleted: int = Query(default=0),
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    # O'chirilgan tarif (`deleted_at`) hech kimga ko'rinmaydi; SUPERADMIN `?deleted=1` bilan ularni alohida ko'radi —
    # tiklash yoki to'liq o'chirish uchun (egasining talabi 2026-12-04)
    sa = is_superadmin(user)
    show_deleted = bool(deleted) and sa
    q = select(FitnessTariff).order_by(FitnessTariff.name)
    if show_deleted:
        q = q.where(FitnessTariff.deleted_at.is_not(None))
    else:
        q = q.where(FitnessTariff.deleted_at.is_(None))
        if not include_inactive:
            q = q.where(FitnessTariff.is_active.is_(True))
    tariffs = (await session.execute(q)).scalars().all()
    deleted_count = int((await session.execute(
        select(func.count(FitnessTariff.id)).where(FitnessTariff.deleted_at.is_not(None)))).scalar() or 0) if sa else 0
    stats = {}
    if tariffs:
        rows = (await session.execute(
            select(FitnessSubscription.tariff_id, func.count(FitnessSubscription.id))
            .where(FitnessSubscription.tariff_id.in_([t.id for t in tariffs]))
            .group_by(FitnessSubscription.tariff_id)
        )).all()
        stats = {tid: cnt for tid, cnt in rows}
    return _ctx(request, user, "fitness/tariffs.html", tariffs=tariffs, stats=stats,
                include_inactive=include_inactive, tariff_types=TariffType,
                superadmin=sa, show_deleted=show_deleted, deleted_count=deleted_count)


@router.post("/tariffs/create")
async def tariff_create(
    name: str = Form(...),
    type: str = Form("DAYS"),
    duration_days: str = Form(""),
    visits_limit: str = Form(""),
    price: str = Form("0"),
    allowed_from: str = Form(""),
    allowed_to: str = Form(""),
    comment: str = Form(""),
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    if not can_write(user, "fitness"):
        return _redirect("/fitness/tariffs", err="Ruxsat yo'q")
    ttype = type if type in ("DAYS", "VISITS", "COMBINED") else "DAYS"
    if ttype in ("DAYS", "COMBINED") and _int(duration_days) <= 0:
        return _redirect("/fitness/tariffs", err="Kun bo'yicha tarifga davomiylik kerak")
    if ttype in ("VISITS", "COMBINED") and _int(visits_limit) <= 0:
        return _redirect("/fitness/tariffs", err="Tashrif bo'yicha tarifga limit kerak")
    session.add(FitnessTariff(
        name=name.strip(), type=TariffType(ttype),
        duration_days=_int(duration_days) or None, visits_limit=_int(visits_limit) or None,
        price=_dec(price), allowed_from=_parse_time(allowed_from), allowed_to=_parse_time(allowed_to),
        comment=(comment.strip() or None),
    ))
    await session.commit()
    return _redirect("/fitness/tariffs", msg="Tarif qo'shildi")


@router.post("/tariffs/{tariff_id}/update")
async def tariff_update(
    tariff_id: int,
    name: str = Form(...),
    type: str = Form("DAYS"),
    duration_days: str = Form(""),
    visits_limit: str = Form(""),
    price: str = Form("0"),
    allowed_from: str = Form(""),
    allowed_to: str = Form(""),
    comment: str = Form(""),
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    if not can_write(user, "fitness"):
        return _redirect("/fitness/tariffs", err="Ruxsat yo'q")
    tariff = (await session.execute(select(FitnessTariff).where(FitnessTariff.id == tariff_id))).scalar_one_or_none()
    if tariff is None:
        return _redirect("/fitness/tariffs", err="Tarif topilmadi")
    tariff.name = name.strip() or tariff.name
    tariff.type = TariffType(type if type in ("DAYS", "VISITS", "COMBINED") else tariff.type.value)
    tariff.duration_days = _int(duration_days) or None
    tariff.visits_limit = _int(visits_limit) or None
    tariff.price = _dec(price)
    tariff.allowed_from = _parse_time(allowed_from)
    tariff.allowed_to = _parse_time(allowed_to)
    tariff.comment = comment.strip() or None
    await session.commit()
    return _redirect("/fitness/tariffs", msg="Saqlandi")


@router.post("/tariffs/{tariff_id}/toggle")
async def tariff_toggle(
    tariff_id: int,
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    if not can_write(user, "fitness"):
        return _redirect("/fitness/tariffs", err="Ruxsat yo'q")
    tariff = (await session.execute(select(FitnessTariff).where(FitnessTariff.id == tariff_id))).scalar_one_or_none()
    if tariff is not None and tariff.deleted_at is not None:
        return _redirect("/fitness/tariffs", err="Tarif o'chirilgan — avval SUPERADMIN tiklashi kerak")
    if tariff is not None:
        tariff.is_active = not tariff.is_active
        await session.commit()
    return _redirect("/fitness/tariffs", msg="O'zgartirildi")


@router.post("/tariffs/{tariff_id}/delete")
async def tariff_delete(
    tariff_id: int,
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    """O'chirish (administrator): tarif nofaol va ro'yxatda ko'rinmaydi. Sotilgan abonementlar, ularning tarixi va
    hisobotlar o'zgarmaydi — abonement tarif nomini o'zida saqlaydi. SUPERADMIN tiklashi yoki to'liq o'chirishi mumkin."""
    if not can_write(user, "fitness"):
        return _redirect("/fitness/tariffs", err="Ruxsat yo'q")
    tariff = (await session.execute(select(FitnessTariff).where(FitnessTariff.id == tariff_id))).scalar_one_or_none()
    if tariff is None or tariff.deleted_at is not None:
        return _redirect("/fitness/tariffs", err="Tarif topilmadi")
    tariff.is_active = False
    tariff.deleted_at = datetime.now()
    await session.commit()
    return _redirect("/fitness/tariffs", msg=f"«{tariff.name}» tarifi o'chirildi")


@router.post("/tariffs/{tariff_id}/restore")
async def tariff_restore(
    tariff_id: int,
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    """O'chirilgan tarifni tiklash — faqat SUPERADMIN; nofaol holda qaytadi (sotuvga administrator yoqadi)."""
    if not is_superadmin(user):
        return _redirect("/fitness/tariffs", err="Faqat SUPERADMIN")
    tariff = (await session.execute(select(FitnessTariff).where(FitnessTariff.id == tariff_id))).scalar_one_or_none()
    if tariff is None or tariff.deleted_at is None:
        return _redirect("/fitness/tariffs?deleted=1", err="Tarif topilmadi")
    tariff.deleted_at = None
    await session.commit()
    return _redirect("/fitness/tariffs", msg=f"«{tariff.name}» tiklandi (nofaol) — sotish uchun «Yoqish» ni bosing")


@router.post("/tariffs/{tariff_id}/purge")
async def tariff_purge(
    tariff_id: int,
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    """To'liq o'chirish — faqat SUPERADMIN, bazadan butunlay. Shu tarif bilan abonement sotilgan bo'lsa RAD: a'zolarning
    abonementi va tashrif qoidasi (ruxsat vaqti) tarifga tayanadi — tarix buzilmasin. A'zo ilovasidan kelgan so'rovlar
    (`fitness_tariff_requests`) tarif bilan birga o'chadi."""
    if not is_superadmin(user):
        return _redirect("/fitness/tariffs", err="Tarifni bazadan butunlay faqat SUPERADMIN o'chiradi")
    tariff = (await session.execute(select(FitnessTariff).where(FitnessTariff.id == tariff_id))).scalar_one_or_none()
    if tariff is None:
        return _redirect("/fitness/tariffs", err="Tarif topilmadi")
    back = "/fitness/tariffs?deleted=1" if tariff.deleted_at is not None else "/fitness/tariffs"
    sold = int((await session.execute(
        select(func.count(FitnessSubscription.id)).where(FitnessSubscription.tariff_id == tariff.id))).scalar() or 0)
    if sold:
        return _redirect(back, err=f"«{tariff.name}» bilan {sold} ta abonement sotilgan — a'zolar tarixi buzilmasligi "
                                   f"uchun bazadan o'chirib bo'lmaydi. U o'chirilgan (yashirin) holatda qoladi.")
    from sqlalchemy import delete as sa_delete
    await session.execute(sa_delete(FitnessTariffRequest).where(FitnessTariffRequest.tariff_id == tariff.id))
    name = tariff.name
    await session.delete(tariff)
    await session.commit()
    log.info("fitnes tarif bazadan o'chirildi: id=%s «%s» (kim: %s)", tariff_id, name, user.username)
    return _redirect(back, msg=f"«{name}» bazadan butunlay o'chirildi")


# ---------------------------------------------------------------------------
# Abonement sotish (mavjud sotuv orqali)
# ---------------------------------------------------------------------------

async def _materialize_sessions(session: AsyncSession, start: date, end: date) -> int:
    """Shablondan aniq darslar — idempotent (shablon|sana|vaqt bo'yicha); takroriy yaratilmaydi."""
    schedules = (await session.execute(
        select(FitnessSchedule).where(FitnessSchedule.is_active.is_(True))
    )).scalars().all()
    created = 0
    existing = {
        (r.schedule_id, r.session_date, r.start_time)
        for r in (await session.execute(
            select(FitnessSession).where(FitnessSession.session_date >= start, FitnessSession.session_date <= end)
        )).scalars().all()
    }
    day = start
    while day <= end:
        dow = day.isoweekday()
        for sch in schedules:
            if sch.day_of_week != dow:
                continue
            key = (sch.id, day, sch.start_time)
            if key in existing:
                continue
            session.add(FitnessSession(
                schedule_id=sch.id, trainer_id=sch.trainer_id, title=sch.title,
                session_date=day, start_time=sch.start_time, duration_min=sch.duration_min,
                capacity=sch.capacity, status=SessionStatus.SCHEDULED,
            ))
            created += 1
        day += timedelta(days=1)
    return created


class SubscribeError(Exception):
    """Abonement sotilmadi — sabab matni (`err`) bilan."""

    def __init__(self, message: str, code: str = "SUBSCRIBE_FAILED") -> None:
        super().__init__(message)
        self.message = message
        self.code = code


async def subscribe_member(
    session: AsyncSession, *, member: Customer, tariff_id: int, user: User,
    start_mode: str = "today", discount_percent: str = "0", discount_amount: str = "0",
    discount_reason: str = "", paid_now: str = "0", note: str = "",
) -> tuple[FitnessSubscription, rl.SaleQuote]:
    """Abonement sotish — `create_sale_idempotent` orqali ODDIY SOTUV (keshbek, qarz, fiskal, 1C).

    **Commit qilmaydi** — chaqiruvchi commit qiladi. Shu sabab yangi a'zo yaratish bilan **bitta
    tranzaksiyada** ishlatiladi («Yangi a'zo» formasida tarif tanlansa): a'zo saqlanmasa, abonement
    ham saqlanmaydi.

    Chegirma TASDIQSIZ (egasining qarori 2026-12-04): istalgan rol bergan chegirma bilan abonement darhol
    sotiladi, sabab ixtiyoriy (kiritilsa abonementda saqlanadi). Manfiy chegirma / 100% dan katta foiz / manfiy
    to'lov RAD ETILADI (`DISCOUNT_INVALID`, `PAYMENT_INVALID`) — chegirma narxni oshirmasin (2026-12-04 topildi).

    Xato — `SubscribeError` (chaqiruvchi o'z tiliga o'giradi).
    """
    today = _today()
    tariff = (await session.execute(
        select(FitnessTariff).where(FitnessTariff.id == tariff_id))).scalar_one_or_none()
    if tariff is None or not tariff.is_active:
        raise SubscribeError("Tarif topilmadi yoki nofaol", "TARIFF_NOT_FOUND")

    percent, amount, paid = _dec(discount_percent), _dec(discount_amount), _dec(paid_now)
    if percent < 0 or percent > 100:
        raise SubscribeError("Chegirma foizi 0 dan 100 gacha bo'lsin", "DISCOUNT_INVALID")
    if amount < 0:
        raise SubscribeError("Chegirma summasi manfiy bo'lishi mumkin emas", "DISCOUNT_INVALID")
    if paid < 0:
        raise SubscribeError("To'lanayotgan summa manfiy bo'lishi mumkin emas", "PAYMENT_INVALID")

    rules = await fsvc.rules_for(session)
    quote = rl.quote_subscription(
        price=Decimal(tariff.price or 0), duration_days=tariff.duration_days,
        visits_limit=tariff.visits_limit, discount_percent=percent,
        discount_amount=amount, paid_now=paid,
        start_mode=start_mode, today=today, rules=rules,
    )
    # Ochiq smena — to'lov bo'lsa shart
    shift = None
    if quote.paid_amount > 0:
        shift = await fsvc.current_shift(session, getattr(user, "branch_id", None) or None)
        if shift is None:
            raise SubscribeError("To'lov faqat ochiq smenada — kassada smena oching", "SHIFT_REQUIRED")

    # Abonement yozuvi (sale hali yo'q — sotuv yaratilgach bog'lanadi)
    existing = (await session.execute(
        select(FitnessSubscription)
        .where(FitnessSubscription.customer_id == member.id,
               FitnessSubscription.status.in_([SubscriptionStatus.ACTIVE, SubscriptionStatus.PENDING]))
        .order_by(FitnessSubscription.end_date.desc().nullslast())
    )).scalars().all()
    last_end = max((s.end_date for s in existing if s.end_date), default=None)
    start_date = rl.next_subscription_start(last_end, today) if start_mode == "today" else None
    end_date = (start_date + timedelta(days=int(tariff.duration_days))) if (start_date and tariff.duration_days) else None

    sub = FitnessSubscription(
        customer_id=member.id, tariff_id=tariff.id, tariff_name=tariff.name,
        price_snapshot=Decimal(tariff.price or 0),
        discount_amount=quote.discount_value,
        discount_percent=quote.discount_percent,
        discount_reason=(discount_reason.strip() or None),
        total_price=quote.total_price, paid_amount=quote.paid_amount,
        start_date=start_date, end_date=end_date, visits_total=tariff.visits_limit,
        visits_left=tariff.visits_limit,
        status=SubscriptionStatus.PENDING if start_date is None else SubscriptionStatus.ACTIVE,
        awaiting_discount_approval=False,
        note=(note.strip() or None),
    )
    session.add(sub)
    await session.flush()

    # To'lov — HAR DOIM mavjud sotuv yo'li bilan (0 to'lovda ham: qolgani DEBT qatori bo'lib
    # mijoz balansiga tushadi). Eski xato: `paid_amount > 0` sharti 0 to'lovda qarzni YO'QOTARDI.
    await _create_subscription_sale(
        session, member=member, sub=sub, tariff=tariff, quote=quote,
        user=user, shift=shift,
    )
    return sub, quote


@router.post("/members/{member_id}/pay-debt")
async def member_pay_debt(
    member_id: int,
    amount: str = Form(...),
    cashbox_id: str = Form(""),
    note: str = Form(""),
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    """A'zo qarzini to'lash (egasining talabi 2026-12-03) — `fitness/debts.py`: mavjud qarz undirish qoidalari,
    ochiq smenaga bog'lanadi. Summa qolgan qarzdan oshmaydi."""
    if not can_write(user, "fitness"):
        return _redirect(f"/fitness/members/{member_id}", err="Ruxsat yo'q")
    member = (await session.execute(
        _scope_customers(user, select(Customer).where(Customer.id == member_id)))).scalar_one_or_none()
    if member is None:
        return _redirect("/fitness/members", err="A'zo topilmadi")
    shift = await fsvc.current_shift(session, getattr(user, "branch_id", None) or None)
    value = _dec(amount)
    try:
        await fdebts.pay_debt(session, customer_id=member.id, amount=value,
                              cashbox_id=int(cashbox_id) if cashbox_id.strip().isdigit() else None,
                              shift=shift, user=user, note=note)
    except fsvc.FitnessError as e:
        await session.rollback()
        return _redirect(f"/fitness/members/{member_id}", err=e.message)
    await session.commit()
    return _redirect(f"/fitness/members/{member_id}", msg=f"Qarz to'lovi qabul qilindi: {value:,.0f} so'm")


@router.post("/subscribe")
async def subscription_sell(
    member_id: int = Form(...),
    tariff_id: int = Form(...),
    start_mode: str = Form("today"),
    discount_percent: str = Form("0"),
    discount_amount: str = Form("0"),
    discount_reason: str = Form(""),
    paid_now: str = Form("0"),
    note: str = Form(""),
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    """Kartochkadan abonement sotish (`subscribe_member` — bitta manba)."""
    if not can_write(user, "fitness"):
        return _redirect(f"/fitness/members/{member_id}", err="Ruxsat yo'q")
    member = (await session.execute(
        _scope_customers(user, select(Customer).where(Customer.id == member_id)))).scalar_one_or_none()
    if member is None:
        return _redirect("/fitness/members", err="A'zo topilmadi")
    try:
        await subscribe_member(
            session, member=member, tariff_id=tariff_id, user=user, start_mode=start_mode,
            discount_percent=discount_percent, discount_amount=discount_amount,
            discount_reason=discount_reason, paid_now=paid_now, note=note,
        )
    except SubscribeError as e:
        return _redirect(f"/fitness/members/{member_id}", err=e.message)
    await session.commit()
    return _redirect(f"/fitness/members/{member_id}", msg="Abonement sotildi")


async def _create_subscription_sale(
    session: AsyncSession, *, member: Customer, sub: FitnessSubscription, tariff: FitnessTariff,
    quote: rl.SaleQuote, user: User, shift: Optional[FitnessShift],
):
    """Abonement to'lovini MAVJUD sotuv yo'li bilan yozadi — `create_sale_idempotent`.

    Avvalgi kod `Sale` ni to'g'ridan-to'g'ri yaratardi: natijada `customer_transactions` jurnali,
    `customer_balances` va `customers.balance` **yangilanmasdi** — qarz umuman yozilmasdi
    (2026-12-01 topilgan xato). Endi bitta yo'l: sotuv + DEBT qatori + balans + 1C navbati — hammasi
    mavjud kod bilan. Fitnes faqat ustiga `sale_id`, smena va `debt_due_date` yozadi.
    """
    from apps.sale.models import Cashbox
    from apps.sale.schemas import PaymentCreate, SaleCreate, SaleItemCreate
    from apps.sale.services import create_sale_idempotent

    cashbox_id = (await session.execute(
        select(Cashbox.id).where(Cashbox.is_active.is_(True)).order_by(Cashbox.sort_order).limit(1)
    )).scalar_one_or_none()

    # Qator summasi = narx surati (chegirmasiz); chegirma qatorda (`discount`), `total_amount` = chegirmadan keyin.
    # Server tekshiruvi: Σ items[].amount − discount_amount = total_amount.
    service_product_id = await _subscription_service_product(session)
    item_payload = [SaleItemCreate(
        product_id=service_product_id, quantity=Decimal("1"),
        price=quote.price, discount=quote.discount_value, amount=quote.price,
    )]
    # To'lov qatorlari: to'langan qism + QARZ (`DEBT` — balans shu yerdan yoziladi)
    payments: list[PaymentCreate] = []
    if quote.paid_amount > 0:
        ptype = await _cashbox_type(session, cashbox_id)
        payments.append(PaymentCreate(payment_type=ptype, amount=quote.paid_amount))
    debt = quote.total_price - quote.paid_amount
    if debt > 0:
        payments.append(PaymentCreate(payment_type="DEBT", amount=debt))

    external_id = f"FIT-{sub.id}-{int(datetime.now().timestamp() * 1000)}"
    data = SaleCreate(
        external_id=external_id,
        branch_id=getattr(user, "branch_id", None),
        customer_id=member.id,
        total_amount=quote.total_price,
        discount_amount=quote.discount_value,
        cash_received=quote.paid_amount,
        change_amount=Decimal("0"),
        items=item_payload,
        payments=payments,
        comment=f"Abonement: {tariff.name}",
    )
    sale, _created = await create_sale_idempotent(
        session, data, cashier_id=getattr(user, "id", None),
        company_id=getattr(user, "company_id", None),
        cashier_branch_id=getattr(user, "branch_id", None), origin="FITNESS",
    )
    # Smenaga bog'lash (kutilgan naqd shundan hisoblanadi)
    if shift is not None:
        from sqlalchemy import update as sa_update

        from apps.sale.models import Payment

        sale.fitness_shift_id = shift.id
        await session.execute(sa_update(Payment).where(Payment.sale_id == sale.id)
                              .values(cash_shift_id=shift.id))
    if debt > 0:
        sub.debt_due_date = _today() + timedelta(days=(await fsvc.rules_for(session)).debt_term_days)
    sub.sale_id = sale.id
    # a'zo ilovadan shu tarifni so'ragan bo'lsa — so'rov bajarildi («Ilovadan so'rovlar»)
    from sqlalchemy import update as sa_update2

    await session.execute(
        sa_update2(FitnessTariffRequest)
        .where(FitnessTariffRequest.customer_id == member.id, FitnessTariffRequest.tariff_id == tariff.id,
               FitnessTariffRequest.status == "NEW")
        .values(status="ACCEPTED", handled_by=getattr(user, "id", None), handled_at=_now()))
    await session.flush()
    return sale


async def _subscription_service_product(session: AsyncSession) -> int:
    """Abonement qatorlari uchun "xizmat" tovari (`products`) — omborga tegmaydi, keshbekka kirmaydi.

    Bitta kompaniya uchun bitta tovar (external_id `__FITNESS_SUBSCRIPTION__`). Kassa katalogida ko'rinmasligi
    uchun `is_active=False` — sotuv qatorida `product_name` baribir "Abonement: …" bo'lib yoziladi.
    """
    from apps.product.models import Product

    ext = "__FITNESS_SUBSCRIPTION__"
    pid = (await session.execute(select(Product.id).where(Product.external_id == ext))).scalar_one_or_none()
    if pid is not None:
        return pid
    product = Product(name="Abonement", external_id=ext, unit="dona", vat_rate=Decimal("0"),
                      is_active=False, is_weighted=False)
    session.add(product)
    await session.flush()
    return product.id


def _cashbox_type_name(cb_type) -> str:
    return str(getattr(cb_type, "value", cb_type) or "CASH").upper()


async def _cashbox_type(session: AsyncSession, cashbox_id) -> "PaymentType":
    from apps.sale.models import Cashbox, PaymentType
    if cashbox_id is None:
        return PaymentType.CASH
    name = (await session.execute(select(Cashbox.name).where(Cashbox.id == cashbox_id))).scalar_one_or_none() or ""
    low = name.lower()
    if any(w in low for w in ("bonus", "бонус", "cashback", "кешбэк")):
        return PaymentType.BONUS
    if any(w in low for w in ("click", "payme", "uzum", "humo", "uzcard", "karta", "card", "terminal", "visa", "master")):
        return PaymentType.CARD
    if any(w in low for w in ("перечис", "o'tkaz", "otkaz", "transfer", "bank")):
        return PaymentType.TRANSFER
    return PaymentType.CASH


# ---------------------------------------------------------------------------
# Kassa / smena
# ---------------------------------------------------------------------------

@router.get("/cashbox", response_class=HTMLResponse)
async def cashbox_page(
    request: Request,
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    shift = await fsvc.current_shift(session, getattr(user, "branch_id", None) or None)
    shift_info = None
    if shift is not None:
        payments, sales, refunds = await fsvc.shift_cash_totals(session, shift.id)
        expected = rl.expected_cash(opening_cash=Decimal(shift.opening_cash or 0),
                                    cash_payments=payments, cash_sales=sales,
                                    cash_refunds_other_shift=refunds)
        from apps.fitness.debts import shift_debt_totals

        debt_cash, debt_all = await shift_debt_totals(session, shift.id)
        shift_info = {"shift": shift, "payments": payments, "sales": sales, "expected": expected,
                      "debt_cash": debt_cash, "debt_all": debt_all}
    history = (await session.execute(
        select(FitnessShift).where(FitnessShift.is_open.is_(False))
        .order_by(FitnessShift.closed_at.desc()).limit(20)
    )).scalars().all()
    return _ctx(request, user, "fitness/cashbox.html", shift=shift, shift_info=shift_info, history=history)


@router.post("/cashbox/open")
async def cashbox_open(
    opening_cash: str = Form("0"),
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    if not can_write(user, "fitness"):
        return _redirect("/fitness/cashbox", err="Ruxsat yo'q")
    try:
        await fsvc.open_shift(session, branch_id=getattr(user, "branch_id", None) or None,
                              user=user, opening_cash=_dec(opening_cash), now=_now())
        await session.commit()
    except fsvc.FitnessError as exc:
        await session.rollback()
        return _redirect("/fitness/cashbox", err=exc.message)
    return _redirect("/fitness/cashbox", msg="Smena ochildi")


@router.post("/cashbox/close")
async def cashbox_close(
    actual_cash: str = Form("0"),
    comment: str = Form(""),
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    if not can_write(user, "fitness"):
        return _redirect("/fitness/cashbox", err="Ruxsat yo'q")
    shift = await fsvc.current_shift(session, getattr(user, "branch_id", None) or None)
    if shift is None:
        return _redirect("/fitness/cashbox", err="Ochiq smena yo'q")
    try:
        await fsvc.close_shift(session, shift, actual_cash=_dec(actual_cash), user=user, now=_now(),
                               comment=(comment.strip() or None))
        await session.commit()
    except fsvc.FitnessError as exc:
        await session.rollback()
        return _redirect("/fitness/cashbox", err=exc.message)
    return _redirect("/fitness/cashbox", msg="Smena yopildi")


# ---------------------------------------------------------------------------
# Ilovadan so'rovlar (a'zo ilovasidan tarif so'rovlari)
# ---------------------------------------------------------------------------

#: a'zo ilovasidan kelgan tarif so'rovi holatlari (`fitness_tariff_requests.status`)
REQUEST_STATUS_LABELS = {"NEW": "Yangi", "ACCEPTED": "Sotildi", "DECLINED": "Rad etildi"}


@router.get("/approvals")
async def approvals_moved(request: Request, user: User = Depends(fitness_app)):
    """Eski «Tasdiqlar» manzili — tasdiqlash olib tashlangan (egasining qarori 2026-12-04), sahifa endi
    «Ilovadan so'rovlar». Saqlangan havolalar ishlayversin."""
    from fastapi.responses import RedirectResponse

    query = request.url.query
    return RedirectResponse("/retail-admin/fitness/requests" + (f"?{query}" if query else ""), status_code=307)


@router.get("/requests", response_class=HTMLResponse)
async def requests_page(
    request: Request,
    req: str = Query(default="NEW"),
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    """«Ilovadan so'rovlar» — a'zo ilovada tarif tanlab yuborgan so'rovlar (`fitness_tariff_requests`)."""
    rq = (select(FitnessTariffRequest).order_by(FitnessTariffRequest.created_at.desc(), FitnessTariffRequest.id.desc())
          .limit(300))
    if req in REQUEST_STATUS_LABELS:
        rq = rq.where(FitnessTariffRequest.status == req)
    requests = (await session.execute(rq)).scalars().all()
    counts = dict((await session.execute(
        select(FitnessTariffRequest.status, func.count(FitnessTariffRequest.id))
        .group_by(FitnessTariffRequest.status))).all())
    tariffs = {t.id: t for t in (await session.execute(select(FitnessTariff))).scalars().all()}
    return _ctx(request, user, "fitness/requests.html", requests=requests, req=req,
                counts={k: int(counts.get(k, 0)) for k in REQUEST_STATUS_LABELS},
                request_labels=REQUEST_STATUS_LABELS, tariff_map=tariffs)


@router.post("/requests/{request_id}/decline")
async def tariff_request_decline(
    request_id: int,
    note: str = Form(""),
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    """A'zo ilovasidan kelgan tarif so'rovini rad etish (sotish — a'zo kartasida, so'rov o'zi «Sotildi» bo'ladi)."""
    if not can_write(user, "fitness"):
        return _redirect("/fitness/requests?req=NEW", err="Ruxsat yo'q")
    row = (await session.execute(
        select(FitnessTariffRequest).where(FitnessTariffRequest.id == request_id))).scalar_one_or_none()
    if row is None:
        return _redirect("/fitness/requests?req=NEW", err="So'rov topilmadi")
    if row.status != "NEW":
        return _redirect("/fitness/requests?req=NEW", err="Bu so'rov allaqachon ko'rib chiqilgan")
    row.status, row.handled_by, row.handled_at = "DECLINED", getattr(user, "id", None), _now()
    reason = note.strip()[:300]
    if reason:
        row.note = ((row.note or "").strip() + f"\nRad etish sababi: {reason}").strip()[:500]
    await session.commit()
    return _redirect("/fitness/requests?req=NEW", msg="So'rov rad etildi")


# ---------------------------------------------------------------------------
# Jadval va davomat
# ---------------------------------------------------------------------------

@router.get("/schedule", response_class=HTMLResponse)
async def schedule_page(
    request: Request,
    date_from: str = Query(default=""),
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    today = _today()
    start = _parse_date(date_from, today) or today
    end = start + timedelta(days=6)
    await _materialize_sessions(session, start, end)
    await session.commit()
    sessions = (await session.execute(
        select(FitnessSession).where(FitnessSession.session_date >= start, FitnessSession.session_date <= end)
        .order_by(FitnessSession.session_date, FitnessSession.start_time)
    )).scalars().all()
    trainers = {t.id: t for t in (await session.execute(select(FitnessTrainer))).scalars().all()}
    # scope: trener faqat o'z darslari
    my_trainer = await _my_trainer_id(session, user)
    if my_trainer is not None:
        sessions = [s for s in sessions if s.trainer_id == my_trainer]
    schedules = (await session.execute(
        select(FitnessSchedule).where(FitnessSchedule.is_active.is_(True)).order_by(FitnessSchedule.day_of_week)
    )).scalars().all()
    counts = {}
    if sessions:
        rows = (await session.execute(
            select(FitnessAttendance.session_id, func.count(FitnessAttendance.id))
            .where(FitnessAttendance.session_id.in_([s.id for s in sessions]))
            .group_by(FitnessAttendance.session_id)
        )).all()
        counts = {sid: n for sid, n in rows}
    return _ctx(request, user, "fitness/schedule.html", sessions=sessions, trainers=trainers,
                schedules=schedules, start=start, end=end, counts=counts, my_trainer=my_trainer)


async def _my_trainer_id(session: AsyncSession, user: User) -> Optional[int]:
    """Trener foydalanuvchisi bo'lsa — uning `fitness_trainers` qatori; aks holda None."""
    return (await session.execute(
        select(FitnessTrainer.id).where(FitnessTrainer.user_id == getattr(user, "id", None))
    )).scalar_one_or_none()


@router.post("/schedule/create")
async def schedule_create(
    trainer_id: int = Form(...),
    title: str = Form(...),
    day_of_week: int = Form(...),
    start_time: str = Form(...),
    duration_min: str = Form("60"),
    capacity: str = Form("15"),
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    if not can_write(user, "fitness"):
        return _redirect("/fitness/schedule", err="Ruxsat yo'q")
    st = _parse_time(start_time)
    if st is None or not (1 <= day_of_week <= 7):
        return _redirect("/fitness/schedule", err="Vaqt yoki hafta kuni xato")
    session.add(FitnessSchedule(trainer_id=trainer_id, title=title.strip(), day_of_week=day_of_week,
                                start_time=st, duration_min=_int(duration_min) or 60,
                                capacity=_int(capacity) or 15))
    await session.commit()
    return _redirect("/fitness/schedule", msg="Dars qo'shildi")


@router.post("/schedule/{schedule_id}/toggle")
async def schedule_toggle(
    schedule_id: int,
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    if not can_write(user, "fitness"):
        return _redirect("/fitness/schedule", err="Ruxsat yo'q")
    sch = (await session.execute(
        select(FitnessSchedule).where(FitnessSchedule.id == schedule_id))).scalar_one_or_none()
    if sch is not None:
        sch.is_active = not sch.is_active
        await session.commit()
    return _redirect("/fitness/schedule", msg="O'zgartirildi")


@router.get("/session/{session_id}", response_class=HTMLResponse)
async def session_page(
    session_id: int,
    request: Request,
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    sess = (await session.execute(
        select(FitnessSession).where(FitnessSession.id == session_id))).scalar_one_or_none()
    if sess is None:
        raise HTTPException(404, "Dars topilmadi")
    attendance = (await session.execute(
        select(FitnessAttendance).where(FitnessAttendance.session_id == sess.id))).scalars().all()
    # yozish mumkin bo'lgan a'zolar — trenerning mijozlari (boshqa trener begona darsiga yozmaydi)
    my_trainer = await _my_trainer_id(session, user)
    if my_trainer is not None and sess.trainer_id != my_trainer:
        raise HTTPException(403, "Bu dars sizniki emas")
    q = _scope_customers(user, select(Customer))
    if my_trainer is not None:
        q = q.where(Customer.id.in_(
            select(FitnessMember.customer_id).where(FitnessMember.trainer_id == my_trainer)))
    members = (await session.execute(q.order_by(Customer.name).limit(300))).scalars().all()
    enrolled = {a.customer_id for a in attendance}
    return _ctx(request, user, "fitness/session.html", sess=sess, attendance=attendance,
                members=members, enrolled=enrolled, trainer=(await session.execute(
                    select(FitnessTrainer).where(FitnessTrainer.id == sess.trainer_id))).scalar_one_or_none())


@router.post("/session/{session_id}/attendance")
async def session_attendance(
    session_id: int,
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
    request: Request = None,
):
    if not can_write(user, "fitness"):
        return _redirect("/fitness/schedule", err="Ruxsat yo'q")
    sess = (await session.execute(
        select(FitnessSession).where(FitnessSession.id == session_id))).scalar_one_or_none()
    if sess is None:
        return _redirect("/fitness/schedule", err="Dars topilmadi")
    form = await request.form()
    existing = {a.customer_id: a for a in (await session.execute(
        select(FitnessAttendance).where(FitnessAttendance.session_id == sess.id))).scalars().all()}
    names = await _customer_names(session, [_int(k.split("_")[-1]) for k in form.keys() if k.startswith("att_")])
    capacity = int(sess.capacity or 0)
    present_count = 0
    for key, value in form.items():
        if not key.startswith("att_"):
            continue
        cid = _int(key[4:])
        if not cid:
            continue
        status_val = str(value).upper()
        if status_val not in ("PRESENT", "LATE", "ABSENT", ""):
            continue
        row = existing.get(cid)
        if status_val == "":
            if row is not None:
                await session.delete(row)
            continue
        if status_val in ("PRESENT", "LATE"):
            present_count += 1
        if row is None:
            if capacity and present_count > capacity and status_val != "ABSENT":
                continue  # sig'im to'lgan
            session.add(FitnessAttendance(session_id=sess.id, customer_id=cid,
                                          customer_name=names.get(cid) or str(cid),
                                          status=AttendanceStatus(status_val)))
        else:
            row.status = AttendanceStatus(status_val)
    await session.commit()
    return _redirect(f"/fitness/session/{session_id}", msg="Davomat saqlandi")


@router.post("/session/{session_id}/status")
async def session_status(
    session_id: int,
    status: str = Form(...),
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    if not can_write(user, "fitness"):
        return _redirect("/fitness/schedule", err="Ruxsat yo'q")
    sess = (await session.execute(
        select(FitnessSession).where(FitnessSession.id == session_id))).scalar_one_or_none()
    if sess is not None and status in ("SCHEDULED", "COMPLETED", "CANCELLED"):
        sess.status = SessionStatus(status)
        await session.commit()
    return _redirect(f"/fitness/session/{session_id}", msg="Holat o'zgardi")


# ---------------------------------------------------------------------------
# Trenerlar va maosh
# ---------------------------------------------------------------------------

@router.get("/trainers", response_class=HTMLResponse)
async def trainers_page(
    request: Request,
    include_inactive: int = Query(default=0),
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    q = select(FitnessTrainer).order_by(FitnessTrainer.full_name)
    if not include_inactive:
        q = q.where(FitnessTrainer.is_active.is_(True))
    trainers = (await session.execute(q)).scalars().all()
    salaries = (await session.execute(
        select(FitnessSalary).order_by(FitnessSalary.period_to.desc(), FitnessSalary.id.desc()).limit(50)
    )).scalars().all()
    names = {t.id: t.full_name for t in (await session.execute(select(FitnessTrainer))).scalars().all()}
    counts = {}
    if trainers:
        rows = (await session.execute(
            select(FitnessMember.trainer_id, func.count(FitnessMember.id))
            .where(FitnessMember.trainer_id.in_([t.id for t in trainers]))
            .group_by(FitnessMember.trainer_id)
        )).all()
        counts = {tid: n for tid, n in rows}
    return _ctx(request, user, "fitness/trainers.html", trainers=trainers, salaries=salaries,
                names=names, counts=counts, include_inactive=include_inactive)


@router.post("/trainers/create")
async def trainer_create(
    full_name: str = Form(...),
    phone: str = Form(""),
    specialty: str = Form(""),
    pay_model: str = Form("FIXED"),
    pay_rate: str = Form("0"),
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    if not can_write(user, "fitness"):
        return _redirect("/fitness/trainers", err="Ruxsat yo'q")
    model = pay_model if pay_model in ("FIXED", "PER_SESSION", "PERCENT") else "FIXED"
    session.add(FitnessTrainer(full_name=full_name.strip(), phone=(phone.strip() or None),
                               specialty=(specialty.strip() or None),
                               pay_model=TrainerPayModel(model), pay_rate=_dec(pay_rate)))
    await session.commit()
    return _redirect("/fitness/trainers", msg="Trener qo'shildi")


@router.post("/trainers/{trainer_id}/update")
async def trainer_update(
    trainer_id: int,
    full_name: str = Form(...),
    phone: str = Form(""),
    specialty: str = Form(""),
    pay_model: str = Form("FIXED"),
    pay_rate: str = Form("0"),
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    if not can_write(user, "fitness"):
        return _redirect("/fitness/trainers", err="Ruxsat yo'q")
    t = (await session.execute(select(FitnessTrainer).where(FitnessTrainer.id == trainer_id))).scalar_one_or_none()
    if t is None:
        return _redirect("/fitness/trainers", err="Trener topilmadi")
    t.full_name = full_name.strip() or t.full_name
    t.phone = phone.strip() or None
    t.specialty = specialty.strip() or None
    t.pay_model = TrainerPayModel(pay_model if pay_model in ("FIXED", "PER_SESSION", "PERCENT") else "FIXED")
    t.pay_rate = _dec(pay_rate)
    await session.commit()
    return _redirect("/fitness/trainers", msg="Saqlandi")


@router.post("/trainers/{trainer_id}/toggle")
async def trainer_toggle(
    trainer_id: int,
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    if not can_write(user, "fitness"):
        return _redirect("/fitness/trainers", err="Ruxsat yo'q")
    t = (await session.execute(select(FitnessTrainer).where(FitnessTrainer.id == trainer_id))).scalar_one_or_none()
    if t is not None:
        t.is_active = not t.is_active
        await session.commit()
    return _redirect("/fitness/trainers", msg="O'zgartirildi")


@router.post("/trainers/salary/calculate")
async def salary_calculate(
    trainer_id: int = Form(...),
    period_from: str = Form(...),
    period_to: str = Form(...),
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    if not can_write(user, "fitness"):
        return _redirect("/fitness/trainers", err="Ruxsat yo'q")
    pfrom = _parse_date(period_from)
    pto = _parse_date(period_to)
    if not pfrom or not pto or pfrom > pto:
        return _redirect("/fitness/trainers", err="Davr xato")
    trainer = (await session.execute(
        select(FitnessTrainer).where(FitnessTrainer.id == trainer_id))).scalar_one_or_none()
    if trainer is None:
        return _redirect("/fitness/trainers", err="Trener topilmadi")
    dup = (await session.execute(
        select(FitnessSalary.id).where(
            FitnessSalary.trainer_id == trainer_id,
            FitnessSalary.period_from == pfrom, FitnessSalary.period_to == pto)
    )).scalar_one_or_none()
    if dup is not None:
        return _redirect("/fitness/trainers", err="Bu davr uchun maosh allaqachon hisoblangan")

    sessions_count = (await session.execute(
        select(func.count(FitnessSession.id)).where(
            FitnessSession.trainer_id == trainer.id,
            FitnessSession.session_date >= pfrom, FitnessSession.session_date <= pto,
            FitnessSession.status == SessionStatus.COMPLETED)
    )).scalar() or 0
    member_payments = Decimal("0")
    if str(trainer.pay_model.value) == "PERCENT":
        from apps.sale.models import Payment, Sale, SaleStatus
        member_ids = select(FitnessMember.customer_id).where(FitnessMember.trainer_id == trainer.id)
        member_payments = Decimal((await session.execute(
            select(func.coalesce(func.sum(Payment.amount), 0))
            .join(Sale, Sale.id == Payment.sale_id)
            .where(Sale.customer_id.in_(member_ids), Sale.status == SaleStatus.COMPLETED,
                   func.date(Sale.created_at) >= pfrom, func.date(Sale.created_at) <= pto)
        )).scalar() or 0)
    amount = rl.salary_amount(pay_model=str(trainer.pay_model.value), pay_rate=Decimal(trainer.pay_rate or 0),
                              sessions_count=sessions_count, member_payments=member_payments)
    session.add(FitnessSalary(trainer_id=trainer.id, period_from=pfrom, period_to=pto,
                              sessions_count=sessions_count, base_amount=Decimal(trainer.pay_rate or 0),
                              amount=amount, status=SalaryStatus.PENDING))
    await session.commit()
    return _redirect("/fitness/trainers", msg=f"Maosh hisoblandi: {amount:,.0f} so'm")


@router.post("/trainers/salary/{salary_id}/pay")
async def salary_pay(
    salary_id: int,
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    if not can_write(user, "fitness"):
        return _redirect("/fitness/trainers", err="Ruxsat yo'q")
    sal = (await session.execute(select(FitnessSalary).where(FitnessSalary.id == salary_id))).scalar_one_or_none()
    if sal is None or sal.status == SalaryStatus.PAID:
        return _redirect("/fitness/trainers", err="Maosh topilmadi yoki to'langan")
    exp = FitnessExpense(category="salary", amount=sal.amount, expense_date=sal.period_to,
                         comment=f"Trener maoshi #{sal.id}", source="SALARY",
                         created_by=getattr(user, "id", None))
    session.add(exp)
    await session.flush()
    sal.expense_id = exp.id
    sal.status = SalaryStatus.PAID
    sal.paid_at = _now()
    sal.paid_by = getattr(user, "id", None)
    await session.commit()
    return _redirect("/fitness/trainers", msg="Maosh to'landi")


# ---------------------------------------------------------------------------
# Xarajatlar
# ---------------------------------------------------------------------------

@router.get("/expenses", response_class=HTMLResponse)
async def expenses_page(
    request: Request,
    date_from: str = Query(default=""),
    date_to: str = Query(default=""),
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    today = _today()
    dfrom = _parse_date(date_from, today.replace(day=1)) or today.replace(day=1)
    dto = _parse_date(date_to, today) or today
    rows = (await session.execute(
        select(FitnessExpense).where(FitnessExpense.expense_date >= dfrom, FitnessExpense.expense_date <= dto)
        .order_by(FitnessExpense.expense_date.desc(), FitnessExpense.id.desc()).limit(300)
    )).scalars().all()
    total = sum((Decimal(r.amount or 0) for r in rows), Decimal("0"))
    by_cat = {}
    for r in rows:
        by_cat[r.category] = by_cat.get(r.category, Decimal("0")) + Decimal(r.amount or 0)
    return _ctx(request, user, "fitness/expenses.html", rows=rows, dfrom=dfrom, dto=dto,
                total=total, by_cat=by_cat)


@router.post("/expenses/create")
async def expense_create(
    category: str = Form(...),
    amount: str = Form("0"),
    expense_date: str = Form(""),
    comment: str = Form(""),
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    if not can_write(user, "fitness"):
        return _redirect("/fitness/expenses", err="Ruxsat yo'q")
    if category not in EXPENSE_CATEGORIES:
        return _redirect("/fitness/expenses", err="Kategoriya xato")
    amt = _dec(amount)
    if amt <= 0:
        return _redirect("/fitness/expenses", err="Summa musbat bo'lsin")
    session.add(FitnessExpense(category=category, amount=amt,
                               expense_date=_parse_date(expense_date, _today()) or _today(),
                               comment=(comment.strip() or None), source="MANUAL",
                               created_by=getattr(user, "id", None)))
    await session.commit()
    return _redirect("/fitness/expenses", msg="Xarajat qo'shildi")


@router.post("/expenses/{expense_id}/delete")
async def expense_delete(
    expense_id: int,
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    if not can_write(user, "fitness"):
        return _redirect("/fitness/expenses", err="Ruxsat yo'q")
    exp = (await session.execute(select(FitnessExpense).where(FitnessExpense.id == expense_id))).scalar_one_or_none()
    if exp is None:
        return _redirect("/fitness/expenses", err="Xarajat topilmadi")
    if exp.source == "SALARY":
        return _redirect("/fitness/expenses", err="Maosh xarajatini o'chirib bo'lmaydi")
    await session.delete(exp)
    await session.commit()
    return _redirect("/fitness/expenses", msg="O'chirildi")


# ---------------------------------------------------------------------------
# Hisobotlar
# ---------------------------------------------------------------------------

@router.get("/reports", response_class=HTMLResponse)
async def reports_page(
    request: Request,
    date_from: str = Query(default=""),
    date_to: str = Query(default=""),
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    from apps.sale.models import Payment, Sale, SaleStatus, SaleItem

    today = _today()
    dfrom = _parse_date(date_from, today.replace(day=1)) or today.replace(day=1)
    dto = _parse_date(date_to, today) or today
    start = datetime.combine(dfrom, time.min)
    end = datetime.combine(dto + timedelta(days=1), time.min)

    # To'lovlar (faqat haqiqatan olingan pul — qarz kirmaydi)
    paid = Decimal((await session.execute(
        select(func.coalesce(func.sum(Payment.amount), 0)).join(Sale, Sale.id == Payment.sale_id)
        .where(Sale.status == SaleStatus.COMPLETED, Sale.created_at >= start, Sale.created_at < end)
    )).scalar() or 0)
    refunded = Decimal((await session.execute(
        select(func.coalesce(func.sum(Payment.amount), 0)).join(Sale, Sale.id == Payment.sale_id)
        .where(Sale.status == SaleStatus.CANCELLED, Sale.cancelled_at >= start, Sale.cancelled_at < end)
    )).scalar() or 0)
    # POS foyda
    cost_total = Decimal((await session.execute(
        select(func.coalesce(func.sum(func.coalesce(SaleItem.cost_price, 0) * SaleItem.quantity), 0))
        .join(Sale, Sale.id == SaleItem.sale_id)
        .where(Sale.status == SaleStatus.COMPLETED, Sale.created_at >= start, Sale.created_at < end,
               Sale.origin == "POS")
    )).scalar() or 0) if hasattr(SaleItem, "cost_price") else Decimal("0")
    expenses_total = Decimal((await session.execute(
        select(func.coalesce(func.sum(FitnessExpense.amount), 0))
        .where(FitnessExpense.expense_date >= dfrom, FitnessExpense.expense_date <= dto)
    )).scalar() or 0)
    totals = rl.report_totals(payments_paid=paid, payments_refunded=refunded, sales_paid=Decimal("0"),
                              sales_profit=-cost_total, expenses=expenses_total)

    checkins = (await session.execute(
        select(func.count(FitnessVisit.id)).where(
            FitnessVisit.checked_in_at >= start, FitnessVisit.checked_in_at < end,
            FitnessVisit.is_cancelled.is_(False))
    )).scalar() or 0
    new_members = (await session.execute(
        _scope_customers(user, select(func.count(Customer.id)))
        .where(Customer.created_at >= start, Customer.created_at < end)
    )).scalar() or 0
    payments_count = (await session.execute(
        select(func.count(Payment.id)).join(Sale, Sale.id == Payment.sale_id)
        .where(Sale.status == SaleStatus.COMPLETED, Sale.created_at >= start, Sale.created_at < end)
    )).scalar() or 0
    # B41 — kirish usuli bo'yicha: FACE (terminal) / CARD / PHONE / NAME / MANUAL
    by_method = [
        {"method": method, "count": int(total)}
        for method, total in (await session.execute(
            select(FitnessVisit.method, func.count(FitnessVisit.id))
            .where(FitnessVisit.checked_in_at >= start, FitnessVisit.checked_in_at < end,
                   FitnessVisit.is_cancelled.is_(False))
            .group_by(FitnessVisit.method).order_by(func.count(FitnessVisit.id).desc())
        )).all()
    ]

    by_day = []
    day = dfrom
    while day <= dto:
        d_start = datetime.combine(day, time.min)
        d_end = datetime.combine(day + timedelta(days=1), time.min)
        income = Decimal((await session.execute(
            select(func.coalesce(func.sum(Payment.amount), 0)).join(Sale, Sale.id == Payment.sale_id)
            .where(Sale.status == SaleStatus.COMPLETED, Sale.created_at >= d_start, Sale.created_at < d_end)
        )).scalar() or 0)
        exp = Decimal((await session.execute(
            select(func.coalesce(func.sum(FitnessExpense.amount), 0))
            .where(FitnessExpense.expense_date == day)
        )).scalar() or 0)
        by_day.append({"date": day, "income": income, "expenses": exp})
        day += timedelta(days=1)

    by_cat = []
    for cat, amt in (await session.execute(
        select(FitnessExpense.category, func.coalesce(func.sum(FitnessExpense.amount), 0))
        .where(FitnessExpense.expense_date >= dfrom, FitnessExpense.expense_date <= dto)
        .group_by(FitnessExpense.category)
    )).all():
        by_cat.append({"category": cat, "amount": Decimal(amt)})

    # muddati tugayotganlar / qarzdorlar
    rules = await fsvc.rules_for(session)
    subs = (await session.execute(
        select(FitnessSubscription).where(FitnessSubscription.start_date.isnot(None))
    )).scalars().all()
    expiring, debtors = [], []
    for s in subs:
        st = fsvc.refresh_status(s, today)
        days_left = (s.end_date - today).days if s.end_date else None
        if st == "active" and days_left is not None and days_left <= rules.expiring_days:
            expiring.append((s, days_left))
        debt = Decimal(s.total_price or 0) - Decimal(s.paid_amount or 0)
        if debt > 0:
            debtors.append((s, debt))
    names = await _customer_names(session, [s.customer_id for s, _ in expiring] + [s.customer_id for s, _ in debtors])
    # bir martalik (kunlik) mijozlar — davr bo'yicha (2026-12-04; pul `paid` ichida ham bor — sotuv orqali)
    from apps.fitness import guests as fguests

    guest_stats = await fguests.stats(session, start, end)
    await session.commit()
    return _ctx(request, user, "fitness/reports.html", totals=totals, checkins=checkins,
                guest_stats=guest_stats, guest_labels=fguests.PAYMENT_LABELS,
                new_members=new_members, payments_count=payments_count, by_day=by_day, by_cat=by_cat,
                by_method=by_method, method_labels=METHOD_LABELS,
                dfrom=dfrom, dto=dto, expiring=expiring[:20], debtors=debtors[:20], names=names,
                avg_check=(totals.income / payments_count) if payments_count else Decimal("0"))


# ---------------------------------------------------------------------------
# Sozlamalar
# ---------------------------------------------------------------------------

@router.get("/settings", response_class=HTMLResponse)
async def fitness_settings_page(
    request: Request,
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    row = await fsvc.get_setting(session)
    await session.commit()
    values = fs.normalize(row.values)
    pin_set = bool((row.values or {}).get("override_pin_hash"))
    from apps.fitness import event_photos

    return _ctx(request, user, "fitness/settings.html", values=values, labels=fs.LABELS,
                limits=fs.LIMITS, defaults=fs.DEFAULTS,      # standart qiymat — maydon ostida ko'rsatiladi
                club_name=row.club_name or "", disclaimer=row.receipt_disclaimer or "",
                choices={"event_photo_mode": event_photos.MODE_TITLES},   # son emas — tanlov ro'yxati
                pin_set=pin_set)


@router.post("/settings/override-pin")
async def fitness_override_pin_save(
    pin: str = Form(""),
    pin_confirm: str = Form(""),
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    """Override PIN o'rnatish — FAQAT ADMIN / SUPERADMIN (egasining qoidasi: direktor hal qiladi).

    PIN xesh bilan saqlanadi (`pbkdf2_sha256`), hech qachon ochiq ko'rinmaydi va jurnalga yozilmaydi.
    """
    role = str(getattr(getattr(user, "user_type", None), "value", "") or "").upper()
    if role not in ("ADMIN", "SUPERADMIN"):
        return _redirect("/fitness/settings", err="PIN ni faqat administrator o'rnatadi")
    from apps.fitness import safety
    error = safety.validate_pin(pin)
    if error:
        return _redirect("/fitness/settings", err="PIN: faqat raqamlar, 4–12 xona, hammasi nol bo'lmasin")
    if pin != pin_confirm:
        return _redirect("/fitness/settings", err="PIN tasdiqlash mos emas")
    await fsvc.set_override_pin(session, pin)
    await session.commit()
    return _redirect("/fitness/settings", msg="Override PIN o'rnatildi")


@router.post("/settings/override-pin/clear")
async def fitness_override_pin_clear(
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    """PIN ni o'chirish — override butunlay yopiladi (hech kim kirita olmaydi)."""
    role = str(getattr(getattr(user, "user_type", None), "value", "") or "").upper()
    if role not in ("ADMIN", "SUPERADMIN"):
        return _redirect("/fitness/settings", err="Ruxsat yo'q")
    await fsvc.set_override_pin(session, None)
    await session.commit()
    return _redirect("/fitness/settings", msg="Override PIN o'chirildi — bloklangan a'zo kiritilmaydi")


@router.post("/settings")
async def fitness_settings_save(
    request: Request,
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    if not can_write(user, "fitness"):
        return _redirect("/fitness/settings", err="Ruxsat yo'q")
    form = await request.form()
    raw = {}
    for key in fs.DEFAULTS:
        if key in fs.BOOL_KEYS:
            continue          # `face_enabled` faqat «Terminallar» sahifasida (tugma bilan) — B2
        if key in form:
            raw[key] = _int(form.get(key), int(fs.DEFAULTS[key]))
    error = fs.validate(raw)
    if error:
        return _redirect("/fitness/settings", err="Sozlama qiymati xato")
    row = await fsvc.get_setting(session)
    merged = dict(row.values or {})
    merged.update(raw)
    merged["face_enabled"] = bool((row.values or {}).get("face_enabled"))    # saqlanadi
    # `normalize` faqat sonli qoidalarni qaytaradi — qolgan kalitlar (override PIN xeshi va urinishlar, bir
    # martalik mijoz narxlari) SAQLANADI: avval forma saqlanganda direktor PIN i jimgina o'chib ketardi
    # (2026-12-04 topildi)
    row.values = fs.keep_extra(merged, fs.normalize(merged))
    row.club_name = (str(form.get("club_name") or "").strip() or None)
    row.receipt_disclaimer = (str(form.get("receipt_disclaimer") or "").strip() or None)
    await session.commit()
    return _redirect("/fitness/settings", msg="Sozlamalar saqlandi")


# ---------------------------------------------------------------------------
# Muzlatish
# ---------------------------------------------------------------------------

@router.post("/members/{member_id}/freeze")
async def subscription_freeze(
    member_id: int,
    subscription_id: int = Form(...),
    start_date: str = Form(""),
    days: str = Form("3"),
    reason: str = Form(""),
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    """Abonementni muzlatish: muddat uzaytiriladi (faqat amal davriga tushgan kunlar)."""
    if not can_write(user, "fitness"):
        return _redirect(f"/fitness/members/{member_id}", err="Ruxsat yo'q")
    sub = (await session.execute(
        select(FitnessSubscription).where(
            FitnessSubscription.id == subscription_id, FitnessSubscription.customer_id == member_id)
    )).scalar_one_or_none()
    if sub is None:
        return _redirect(f"/fitness/members/{member_id}", err="Abonement topilmadi")
    if not reason.strip():
        return _redirect(f"/fitness/members/{member_id}", err="Muzlatish sababi majburiy")
    rules = await fsvc.rules_for(session)
    fstart = _parse_date(start_date, _today()) or _today()
    quote = rl.quote_freeze(sub_start=sub.start_date, sub_end=sub.end_date, freeze_start=fstart,
                            days=_int(days), frozen_so_far=int(sub.frozen_days or 0), rules=rules)
    if quote.error == "freeze_days":
        return _redirect(f"/fitness/members/{member_id}",
                         err=f"Muzlatish {rules.freeze_min_days}–{rules.freeze_max_days} kun bo'lishi kerak")
    if quote.error == "freeze_total":
        return _redirect(f"/fitness/members/{member_id}", err="Jami muzlatish chegarasidan oshdi")
    sub.end_date = quote.new_end_date
    sub.frozen_days = int(sub.frozen_days or 0) + quote.applied_days
    # MUHIM: kelajak sanaga muzlatish abonementni BUGUN bloklamaydi — `FROZEN` faqat muzlatish
    # boshlangan kuni qo'llanadi (`freeze_is_active` har safar haqiqiy holatni tekshiradi).
    from apps.fitness import safety as fit_safety
    f_end = fstart + timedelta(days=max(0, _int(days) - 1))
    if sub.status != SubscriptionStatus.CANCELLED:
        state = fit_safety.freeze_state([(fstart, f_end, None)], _today())
        sub.status = SubscriptionStatus.FROZEN if state.active else sub.status
    session.add(FitnessFreeze(
        subscription_id=sub.id, start_date=fstart, end_date=f_end,
        days=_int(days), applied_days=quote.applied_days, reason=reason.strip(),
    ))
    await session.commit()
    if fstart > _today():
        return _redirect(f"/fitness/members/{member_id}",
                         msg=f"Muzlatish {fstart.strftime('%d.%m.%Y')} dan boshlanadi ({quote.applied_days} kun)")
    return _redirect(f"/fitness/members/{member_id}", msg=f"Muzlatildi ({quote.applied_days} kun qo'shildi)")


@router.post("/freezes/{freeze_id}/unfreeze")
async def subscription_unfreeze(
    freeze_id: int,
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    if not can_write(user, "fitness"):
        return _redirect("/fitness/members", err="Ruxsat yo'q")
    freeze = (await session.execute(select(FitnessFreeze).where(FitnessFreeze.id == freeze_id))).scalar_one_or_none()
    if freeze is None or freeze.ended_at is not None:
        return _redirect("/fitness/members", err="Muzlatish topilmadi")
    refund = rl.quote_unfreeze(freeze_start=freeze.start_date, days=freeze.days,
                               applied_days=freeze.applied_days, today=_today())
    sub = (await session.execute(
        select(FitnessSubscription).where(FitnessSubscription.id == freeze.subscription_id))).scalar_one_or_none()
    if sub is not None:
        if sub.end_date is not None:
            sub.end_date = sub.end_date - timedelta(days=refund)
        sub.frozen_days = max(0, int(sub.frozen_days or 0) - refund)
        if sub.status == SubscriptionStatus.FROZEN:
            sub.status = SubscriptionStatus.ACTIVE
    freeze.ended_at = _now()
    freeze.refunded_days = refund
    if sub is not None and sub.status == SubscriptionStatus.FROZEN:
        # boshqa faol muzlatish qolmagan bo'lsa — ochiladi
        await fsvc.refresh_status_for(session, sub, _today())
    await session.commit()
    return _redirect(f"/fitness/members/{sub.customer_id if sub else ''}", msg=f"Muzlatish tugatildi ({refund} kun qaytarildi)")


# ---------------------------------------------------------------------------
# POS — mahsulot sotuvi (§9)
# ---------------------------------------------------------------------------

@router.get("/pos", response_class=HTMLResponse)
async def pos_page(
    request: Request,
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    """Kassa (POS) — VEB-KASSA (2026-12-04, egasining talabi): kassa dasturi bilan bir xil ekran va funksiyalar,
    to'liq ekranda (`templates/webpos/till.html` + `static/webpos/`). Ma'lumot `pos/api/*` dan.

    Qoidalar o'zgarmagan: smena, atomar qoldiq, chegirma chegarasi — `apps/fitness/pos.py`. Avvalgi panel ichidagi
    ko'rinish `?classic=1` bilan ochiladi (`fitness/pos.html`).
    """
    if request.query_params.get("classic") == "1":
        shift = await fsvc.current_shift(session, getattr(user, "branch_id", None) or None)
        await session.commit()
        return _ctx(request, user, "fitness/pos.html", shift=shift)
    from apps.retail_admin.routes import templates

    rules = await fsvc.rules_for(session)
    await session.commit()
    tid = tenancy.current_tenant_id()
    tenant = tenancy.cached_tenants().get(tid) if tid else None
    till = webpos_context(
        title="Fitnes kassa", company=(tenant.name if tenant else "") or "TezSavdo",
        api="/retail-admin/fitness/pos/api", back_url="/retail-admin/fitness", shift_url="/retail-admin/fitness/cashbox",
        storage=f"webpos.fit.{tid or 0}.{getattr(user, 'id', 0)}", guests=True,
        extra={"guestsApi": "/retail-admin/fitness/guests", "guestDoor": True,
               "autoCheckoutHours": rules.auto_checkout_hours},
    )
    return templates.TemplateResponse(request, "webpos/till.html", {"till": till})


def webpos_context(*, title: str, company: str, api: str, back_url: str, shift_url: str, storage: str,
                   guests: bool = False, adapter: Optional[str] = None, extra: Optional[dict] = None,
                   pwa: bool = False) -> dict:
    """Veb-kassa sahifasi uchun sozlama (`templates/webpos/till.html`). `adapter` — ma'lumot manbai moslagichi
    (`static/webpos/<adapter>.js`; magazin — `retail`); berilmasa yadrodagi fitnes moslagichi.
    `pwa` — sahifaga manifest/ikonka teglari va service worker qo'shiladi (magazin kassasi; fitnes o'z
    sahifasida — o'sha yerda ham mumkin)."""
    import os

    files = ("webpos.js", "webpos.css", "tprints.js") + ((f"{adapter}.js",) if adapter else ())
    try:
        version = int(max(os.path.getmtime(f"static/webpos/{name}") for name in files))
    except OSError:
        version = 1
    config = {"api": api, "title": title, "company": company, "backUrl": back_url, "shiftUrl": shift_url,
              "storageKey": storage, **(extra or {})}
    return {"title": title, "company": company, "version": version, "guests": guests, "adapter": adapter,
            "pwa": pwa, "config": config}


@router.post("/pos/checkout")
async def pos_checkout(
    request: Request,
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    """Eski (forma) yo'l — sahifa endi `pos/api/checkout` dan foydalanadi, bu zaxira."""
    from apps.retail_admin import fitness_pos_api

    return await fitness_pos_api.pos_checkout(request=request, user=user, session=session)


@router.post("/pos/{sale_id}/void")
async def pos_void(
    sale_id: int,
    request: Request,
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    """Eski (forma) yo'l — sahifa endi `pos/api/void/{id}` dan foydalanadi, bu zaxira."""
    from apps.retail_admin import fitness_pos_api

    return await fitness_pos_api.pos_void(sale_id=sale_id, request=request, user=user, session=session)


# ---------------------------------------------------------------------------
# Trener: «Mening mijozlarim» (trainer scope — §10)
# ---------------------------------------------------------------------------

@router.get("/my-clients", response_class=HTMLResponse)
async def trainer_clients(
    request: Request,
    q: str = Query(default=""),
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    """Trener o'z mijozlarini ko'radi — boshqa trenerning mijozini KO'RMAYDI (§10).

    Superadmin/admin/menejer ham ochadi (tekshiruv uchun) — ular hamma trenerni tanlay oladi.
    """
    today = _today()
    role = str(getattr(getattr(user, "user_type", None), "value", "") or "").upper()
    my_trainer = await _my_trainer_id(session, user)

    trainers = (await session.execute(
        select(FitnessTrainer).where(FitnessTrainer.is_active.is_(True)).order_by(FitnessTrainer.full_name)
    )).scalars().all()

    # Kimning mijozlari: trener — o'zi; rahbar rollar — tanlangan trener
    selected = my_trainer
    if my_trainer is None and role in ("SUPERADMIN", "ADMIN", "MANAGER", "SUPERVISOR", "DIRECTOR"):
        raw = request.query_params.get("trainer")
        selected = _int(raw) if raw and str(raw).isdigit() else (trainers[0].id if trainers else None)

    q_members = select(FitnessMember).where(FitnessMember.trainer_id == selected) if selected else None
    members = []
    if q_members is not None:
        ids = [m.customer_id for m in (await session.execute(q_members)).scalars().all()]
        if ids:
            mq = _scope_customers(user, select(Customer).where(Customer.id.in_(ids)))
            if q.strip():
                like = f"%{q.strip()}%"
                mq = mq.where(or_(Customer.name.ilike(like), Customer.phone_number.ilike(like)))
            members = (await session.execute(mq.order_by(Customer.name))).scalars().all()

    # Har mijoz: abonement holati, qarz, oxirgi tashrif, bu oy tashrifi
    rules = await fsvc.rules_for(session)
    month_start = today.replace(day=1)
    rows = []
    for m in members:
        sub = (await session.execute(
            select(FitnessSubscription).where(FitnessSubscription.customer_id == m.id)
            .order_by(FitnessSubscription.created_at.desc()).limit(1)
        )).scalar_one_or_none()
        if sub is not None:
            st = fsvc.refresh_status(sub, today)
            days_left = (sub.end_date - today).days if sub.end_date else None
        else:
            st, days_left = "no_sub", None
        debt = max(Decimal("0"), -Decimal(m.balance or 0))
        last_visit = (await session.execute(
            select(func.max(FitnessVisit.checked_in_at)).where(
                FitnessVisit.customer_id == m.id, FitnessVisit.is_cancelled.is_(False))
        )).scalar_one_or_none()
        visits_month = (await session.execute(
            select(func.count(FitnessVisit.id)).where(
                FitnessVisit.customer_id == m.id, FitnessVisit.is_cancelled.is_(False),
                FitnessVisit.checked_in_at >= datetime.combine(month_start, time.min))
        )).scalar() or 0
        # trener bilan o'tkazilgan darslar (davomat)
        sessions_with = (await session.execute(
            select(func.count(FitnessAttendance.id))
            .join(FitnessSession, FitnessSession.id == FitnessAttendance.session_id)
            .where(FitnessAttendance.customer_id == m.id,
                   FitnessSession.trainer_id == selected,
                   FitnessAttendance.status.in_([AttendanceStatus.PRESENT, AttendanceStatus.LATE]))
        )).scalar() or 0
        rows.append({"member": m, "sub": sub, "status": st, "days_left": days_left,
                     "debt": debt, "last_visit": last_visit, "visits_month": visits_month,
                     "sessions": sessions_with})
    await session.commit()
    trainer = next((t for t in trainers if t.id == selected), None)
    return _ctx(request, user, "fitness/my_clients.html", rows=rows, q=q, trainers=trainers,
                selected=selected, trainer=trainer, my_trainer=my_trainer, rules=rules)
