"""X / Z hisobotlar — sotuv nuqtasining smena hisobi.

X — OXIRGI HISOBOTDAN: oxirgi X yoki Z olingan paytdan (qaysi kechroq bo'lsa)
hozirgacha; hech biri bo'lmasa smena ochilganidan, u ham bo'lmasa bugun 00:00
dan. Oyna yarim tundan kesilmaydi — kecha 23:50 da olingan bo'lsa, bugungi X
o'sha paytdan boshlanadi. Kun tanlansa (date) — o'sha kun 00:00 dan kun
oxirigacha. Olingan X saqlanadi (keyingisi shu paytdan boshlanadi), o'tgan kun
uchun so'ralgani esa faqat hisoblab beriladi (id=0); smena ochiq qoladi.
Z — KUNLIK: bugun 00:00 dan hisobot olingan paytgacha (oxirgi Z qachon
olinganidan qat'i nazar); muhrlanadi, nuqta bo'yicha raqamlanadi va smenani
YOPADI. Kunda ikki marta olinsa, ikkinchisi ham kun boshidan hisoblanadi
(ya'ni kunning shu paytgacha bo'lgan to'liq yakuni).
Raqamlar sotuv jadvallaridan hisoblanadi (COMPLETED/PARTIAL_RETURN; oyna
SERVER vaqti — `created_at` — bo'yicha kesiladi, chunki kassa `sold_at`ni
mahalliy vaqt bilan yuboradi), hisobotga yozilgach o'zgarmaydi. Hisobot
cheklar ro'yxatini ham (har biri o'z tovarlari bilan) muhrlaydi.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any, Optional

from sqlalchemy import and_, case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.analytics.service import SOLD_STATUSES, ts_col
from apps.customer.models import Customer
from apps.product.models import Product
from apps.sale.models import RETURN_STATUS_CANCELLED, Cashbox, Payment, PaymentType, Sale, SaleItem, SaleReturn, SaleStatus
from apps.station.models import PosStation, ShiftReport
from apps.user.models import User


def _d(v: Any) -> Decimal:
    return Decimal(str(v)) if v is not None else Decimal(0)


def _q2(v: Any) -> Decimal:
    return _d(v).quantize(Decimal("0.01"))


def _q3(v: Any) -> Decimal:
    return _d(v).quantize(Decimal("0.001"))


def _name(u: Optional[User]) -> str:
    if u is None:
        return ""
    full = " ".join(x for x in [getattr(u, "first_name", None), getattr(u, "last_name", None)] if x)
    return full or u.username


async def last_cut(session: AsyncSession, st: PosStation) -> Optional[datetime]:
    """Oxirgi X yoki Z hisobot qaysi paytgacha olingan — keyingi X shundan boshlanadi."""
    return (await session.execute(
        select(func.max(ShiftReport.period_to)).where(ShiftReport.station_id == st.id)
    )).scalar()


async def x_window(session: AsyncSession, st: PosStation, now: datetime) -> tuple[datetime, datetime]:
    """X oynasi: oxirgi X/Z dan → hozir.

    Hisobot yo'q bo'lsa — ochiq smena boshidan, u ham bo'lmasa bugun 00:00 dan.
    Kun chegarasi ahamiyatsiz: kecha 23:50 da X olingan bo'lsa, bugun 12:00 dagi
    X 23:50 dan 12:00 gacha bo'ladi, 17:00 dagisi esa 12:00 dan 17:00 gacha.
    """
    since = await last_cut(session, st)
    if since is None:
        since = st.opened_at if (st.is_open and st.opened_at) else None
    if since is None:
        since = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return since, now


def day_window(day: date, now: datetime) -> tuple[datetime, datetime]:
    """X oynasi: kun 00:00 → kun oxiri (bugun bo'lsa hozir). Server (Toshkent) vaqti."""
    since = datetime.combine(day, time.min)
    until = now if day == now.date() else since + timedelta(days=1)
    return since, until


async def compute(session: AsyncSession, st: PosStation, since: datetime, until: datetime) -> dict[str, Any]:
    """Oyna bo'yicha raqamlar — hech narsani yozmaydi."""
    # The window is cut on the SERVER clock (Sale.created_at — when the till
    # booked it here), not on the till's local `sold_at`: tills stamp local
    # time (UTC+5) while opened_at / closed_at / a Z's period_to are server
    # UTC, so a sold_at-based cut left every sale of the last hours "in the
    # future" and the report at zero.
    flt = and_(Sale.status.in_(SOLD_STATUSES), Sale.deleted_at.is_(None), Sale.station_id == st.id,
               Sale.created_at >= since, Sale.created_at < until)
    head = (await session.execute(
        select(func.count(Sale.id), func.coalesce(func.sum(Sale.total_amount), 0),
               func.coalesce(func.sum(Sale.discount_amount), 0), func.coalesce(func.sum(Sale.cash_received), 0),
               func.coalesce(func.sum(Sale.change_amount), 0)).where(flt)
    )).one()
    items = (await session.execute(
        select(func.coalesce(func.sum(SaleItem.quantity), 0)).select_from(SaleItem)
        .join(Sale, Sale.id == SaleItem.sale_id).where(flt)
    )).scalar()
    pays = (await session.execute(
        select(Payment.payment_type, func.coalesce(func.sum(Payment.amount), 0), func.count(Payment.id))
        .select_from(Payment).join(Sale, Sale.id == Payment.sale_id).where(flt)
        .group_by(Payment.payment_type)
    )).all()
    ret_ts = SaleReturn.created_at
    rets = (await session.execute(
        select(func.count(SaleReturn.id), func.coalesce(func.sum(SaleReturn.total_amount), 0))
        .select_from(SaleReturn).join(Sale, Sale.id == SaleReturn.sale_id)
        .where(SaleReturn.deleted_at.is_(None), SaleReturn.status != RETURN_STATUS_CANCELLED,
               Sale.station_id == st.id, ret_ts >= since, ret_ts < until)
    )).one()
    cancelled = (await session.execute(
        select(func.count(Sale.id)).where(Sale.status == SaleStatus.CANCELLED, Sale.deleted_at.is_(None),
                                          Sale.station_id == st.id, Sale.created_at >= since, Sale.created_at < until)
    )).scalar()
    # Fuller picture: when the first/last receipt was (the till's own clock),
    # how many customers, how many receipts carried a discount or went on
    # a tab, and the hour-by-hour flow (by the till's clock).
    extra_head = (await session.execute(
        select(func.min(ts_col), func.max(ts_col), func.count(func.distinct(Sale.customer_id)),
               func.count(case((Sale.discount_amount > 0, 1))))
        .where(flt)
    )).one()
    debt_sales = (await session.execute(
        select(func.count(func.distinct(Sale.id))).select_from(Payment).join(Sale, Sale.id == Payment.sale_id)
        .where(flt, Payment.payment_type == PaymentType.DEBT)
    )).scalar()
    hours = (await session.execute(
        select(func.extract("hour", ts_col), func.count(Sale.id), func.coalesce(func.sum(Sale.total_amount), 0))
        .where(flt).group_by(func.extract("hour", ts_col)).order_by(func.extract("hour", ts_col))
    )).all()
    cashiers = (await session.execute(
        select(Sale.cashier_id, func.count(Sale.id), func.coalesce(func.sum(Sale.total_amount), 0))
        .where(flt).group_by(Sale.cashier_id)
    )).all()
    # Kassalar bo'yicha: qaysi to'lov kassasiga (naqd kassa, terminal,
    # Click…) qancha tushdi — kassa dasturi X/Z da sotuv nuqtasi bilan
    # birga ko'rsatadi va chop etadi. Kassasiz qator (eski nasiya) — «—».
    boxes = (await session.execute(
        select(Payment.cashbox_id, Cashbox.name, Payment.payment_type,
               func.coalesce(func.sum(Payment.amount), 0), func.count(Payment.id))
        .select_from(Payment).join(Sale, Sale.id == Payment.sale_id)
        .outerjoin(Cashbox, Cashbox.id == Payment.cashbox_id)
        .where(flt).group_by(Payment.cashbox_id, Cashbox.name, Payment.payment_type)
    )).all()
    # Valyutada tushgan pul (docs/MULTI_CURRENCY.md): kassa × valyuta bo'yicha, o'z valyutasida (boshqa valyutada
    # berilgan qaytim ayirilgan — manfiy qator). Kassir valyuta kassasini shu raqamga solishtiradi. So'mdagi oddiy
    # smenada bu so'rov bo'sh qaytadi va hisobotga hech narsa qo'shilmaydi.
    currency_rows = (await session.execute(
        select(Payment.cashbox_id, Cashbox.name, Payment.currency, func.coalesce(func.sum(Payment.amount_cur), 0),
               func.coalesce(func.sum(Payment.amount), 0), func.count(Payment.id))
        .select_from(Payment).join(Sale, Sale.id == Payment.sale_id)
        .outerjoin(Cashbox, Cashbox.id == Payment.cashbox_id)
        .where(flt, Payment.currency != "UZS", Payment.payment_type.notin_((PaymentType.DEBT, PaymentType.BONUS)))
        .group_by(Payment.cashbox_id, Cashbox.name, Payment.currency)
    )).all()
    cashier_items = dict((await session.execute(
        select(Sale.cashier_id, func.coalesce(func.sum(SaleItem.quantity), 0)).select_from(SaleItem)
        .join(Sale, Sale.id == SaleItem.sale_id).where(flt).group_by(Sale.cashier_id)
    )).all())
    top = (await session.execute(
        select(Product.name, func.coalesce(func.sum(SaleItem.quantity), 0), func.coalesce(func.sum(SaleItem.amount), 0))
        .select_from(SaleItem).join(Sale, Sale.id == SaleItem.sale_id).join(Product, Product.id == SaleItem.product_id)
        .where(flt).group_by(Product.name).order_by(func.sum(SaleItem.amount).desc()).limit(10)
    )).all()
    # Hamma sotilgan tovarlar: tovar × narx bo'yicha (bir tovar ikki narxda
    # sotilgan bo'lsa ikki qator), summasi katta birinchi
    lines = (await session.execute(
        select(Product.name, SaleItem.price, func.coalesce(func.sum(SaleItem.quantity), 0),
               func.coalesce(func.sum(SaleItem.amount), 0))
        .select_from(SaleItem).join(Sale, Sale.id == SaleItem.sale_id).join(Product, Product.id == SaleItem.product_id)
        .where(flt).group_by(Product.name, SaleItem.price)
        .order_by(func.sum(SaleItem.amount).desc(), Product.name)
    )).all()
    # Cheklar bo'yicha: oynadagi har bir chek (kassa vaqti tartibida) o'z
    # tovarlari va to'lovlari bilan — kassa hisobotni chek-chek ko'rsatadi
    # va rahbar xohlasa cheklarni ham qog'ozga chiqaradi.
    sale_rows = (await session.execute(
        select(Sale.id, Sale.external_id, ts_col, Sale.cashier_id, Sale.customer_id, Sale.total_amount,
               Sale.discount_amount).where(flt).order_by(ts_col, Sale.id)
    )).all()
    item_rows = (await session.execute(
        select(SaleItem.sale_id, Product.name, SaleItem.quantity, SaleItem.price, SaleItem.amount)
        .select_from(SaleItem).join(Sale, Sale.id == SaleItem.sale_id).join(Product, Product.id == SaleItem.product_id)
        .where(flt).order_by(SaleItem.sale_id, SaleItem.id)
    )).all() if sale_rows else []
    pay_rows = (await session.execute(
        select(Payment.sale_id, Payment.payment_type, Payment.amount, Payment.currency, Payment.amount_cur, Payment.is_change)
        .select_from(Payment).join(Sale, Sale.id == Payment.sale_id).where(flt).order_by(Payment.sale_id, Payment.id)
    )).all() if sale_rows else []
    ids = {c[0] for c in cashiers if c[0] is not None}
    users = {u.id: u for u in (await session.execute(select(User).where(User.id.in_(ids)))).scalars().all()} if ids else {}
    cust_ids = {r[4] for r in sale_rows if r[4] is not None}
    customers = dict((await session.execute(
        select(Customer.id, Customer.name).where(Customer.id.in_(cust_ids))
    )).all()) if cust_ids else {}
    items_by_sale: dict[int, list] = {}
    for sid, pname, qty, price, amount in item_rows:
        items_by_sale.setdefault(sid, []).append(
            {"name": pname, "price": str(_q2(price)), "qty": str(_q3(qty)), "amount": str(_q2(amount))})
    pays_by_sale: dict[int, list] = {}
    for sid, ptype, amount, pcur, pamount_cur, pchange in pay_rows:
        pay = {"type": getattr(ptype, "value", str(ptype)), "amount": str(_q2(amount))}
        if (pcur or "UZS") != "UZS" and pamount_cur is not None:      # valyutadagi qator — o'z valyutasidagi summa ham
            pay.update({"currency": pcur, "amount_cur": str(_q2(pamount_cur))})
        if pchange:                                                   # boshqa valyutada berilgan qaytim (manfiy)
            pay["is_change"] = True
        pays_by_sale.setdefault(sid, []).append(pay)
    receipts = [
        {"id": sid, "number": ext or str(sid), "sold_at": ts.isoformat() if ts else None,
         "cashier": _name(users.get(cid)) or None, "customer": customers.get(cust) or None,
         "total": str(_q2(total)), "discount": str(_q2(disc)),
         "payments": pays_by_sale.get(sid, []), "items": items_by_sale.get(sid, [])}
        for sid, ext, ts, cid, cust, total, disc in sale_rows
    ]

    by_payment = sorted([
        {"type": getattr(t, "value", str(t)), "amount": _q2(a), "count": int(n or 0)} for t, a, n in pays
    ], key=lambda r: -r["amount"])
    debt = sum((r["amount"] for r in by_payment if r["type"] == PaymentType.DEBT.value), Decimal(0))
    # Bonus (mijoz kashbek balansidan) — pul emas: «tushgan pul»ga kirmaydi, alohida ko'rsatiladi (extra.bonus_paid)
    bonus_paid = sum((r["amount"] for r in by_payment if r["type"] == PaymentType.BONUS.value), Decimal(0))
    received = sum((r["amount"] for r in by_payment
                    if r["type"] not in (PaymentType.DEBT.value, PaymentType.BONUS.value)), Decimal(0))
    by_cashier = sorted([
        {"cashier_id": cid, "name": _name(users.get(cid)) or (f"#{cid}" if cid else "—"), "sales": int(n or 0),
         "items": _q3(cashier_items.get(cid, 0)), "revenue": _q2(rev)} for cid, n, rev in cashiers
    ], key=lambda r: -r["revenue"])
    sales_n = int(head[0] or 0)
    extra = {
        "avg_check": str(_q2(_d(head[1]) / sales_n)) if sales_n else "0.00",
        "first_sale_at": extra_head[0].isoformat() if extra_head[0] else None,
        "last_sale_at": extra_head[1].isoformat() if extra_head[1] else None,
        "customers": int(extra_head[2] or 0),
        "discounted_sales": int(extra_head[3] or 0),
        "debt_sales": int(debt_sales or 0),
        "bonus_paid": str(_q2(bonus_paid)),
        "by_hour": [{"hour": int(h or 0), "sales": int(n or 0), "amount": str(_q2(a))} for h, n, a in hours],
        "by_cashbox": sorted([
            {"cashbox_id": cid, "name": bname or ("—" if cid is None else f"#{cid}"),
             "type": getattr(t, "value", str(t)), "amount": str(_q2(a)), "count": int(n or 0)}
            for cid, bname, t, a, n in boxes
        ], key=lambda r: -Decimal(r["amount"])),
    }
    if currency_rows:
        # Faqat valyutada pul tushgan smenada: [{kassa, valyuta, shu valyutadagi sof summa, so'mdagi qiymati, qatorlar soni}]
        extra["by_currency"] = sorted([
            {"cashbox_id": cid, "name": bname or ("—" if cid is None else f"#{cid}"), "currency": cur,
             "amount_cur": str(_q2(ac)), "amount": str(_q2(a)), "count": int(n or 0)}
            for cid, bname, cur, ac, a, n in currency_rows
        ], key=lambda r: (r["currency"], r["name"]))
    return {
        "extra": extra,
        "sales": sales_n, "items": _q3(items), "gross": _q2(head[1]), "discount": _q2(head[2]),
        "cash_received": _q2(head[3]), "change_amount": _q2(head[4]),
        "received": _q2(received), "debt": _q2(debt),
        "returns": int(rets[0] or 0), "returned": _q2(rets[1]), "cancelled": int(cancelled or 0),
        "by_payment": by_payment, "by_cashier": by_cashier,
        "top_products": [{"name": n, "qty": _q3(q), "amount": _q2(a)} for n, q, a in top],
        "lines": [{"name": n, "price": _q2(p), "qty": _q3(q), "amount": _q2(a)} for n, p, q, a in lines],
        "receipts": receipts,
    }


def _json_ready(rows: list[dict]) -> list[dict]:
    return [{k: (str(v) if isinstance(v, Decimal) else v) for k, v in r.items()} for r in rows]


async def create(session: AsyncSession, st: PosStation, kind: str, user: Optional[User],
                 supervisor_name: Optional[str], now: datetime, day: Optional[date] = None) -> ShiftReport:
    """Hisobotni hisoblab saqlaydi; Z bo'lsa smenani yopadi. Chaqiruvchi commit qiladi.

    X — [day] berilmasa oxirgi X/Z dan hozirgacha (kun chegarasidan qat'i nazar);
    [day] berilsa o'sha kun. Bugungi (yoki oxirgi hisobotdan olingan) X saqlanadi
    — keyingi X shu paytdan boshlanadi; o'tgan (yoki kelgusi) kun uchun so'ralgani
    faqat hisoblanadi va id=0 bilan qaytadi, tarixni har varaqlash bilan
    to'ldirmaslik uchun. Z har doim saqlanadi.
    """
    persist = True
    if kind == "X":
        if day is None:
            since, until = await x_window(session, st, now)
        else:
            since, until = day_window(day, now)
            persist = day == now.date()
    else:
        # Z — kunlik: kun boshidan hozirgacha. Oxirgi Z qachon olingani
        # oynani surmaydi; smenani yopish va raqamlash o'z holicha.
        since, until = day_window(now.date(), now)
    figures = await compute(session, st, since, until)
    number = None
    if kind == "Z":
        last = (await session.execute(
            select(func.max(ShiftReport.number)).where(ShiftReport.station_id == st.id, ShiftReport.kind == "Z")
        )).scalar()
        number = int(last or 0) + 1
    row = ShiftReport(
        station_id=st.id, branch_id=st.branch_id, company_id=getattr(user, "company_id", None),
        kind=kind, number=number, period_from=since, period_to=until,
        generated_by=user.id if user else None, generated_by_name=_name(user) if user else None,
        supervisor_name=supervisor_name, created_at=now,
        sales=figures["sales"], items=figures["items"], gross=figures["gross"], discount=figures["discount"],
        received=figures["received"], debt=figures["debt"], cash_received=figures["cash_received"],
        change_amount=figures["change_amount"], returns=figures["returns"], returned=figures["returned"],
        cancelled=figures["cancelled"], by_payment=_json_ready(figures["by_payment"]),
        by_cashier=_json_ready(figures["by_cashier"]), top_products=_json_ready(figures["top_products"]),
        lines=_json_ready(figures["lines"]),
        receipts=figures["receipts"],
        extra=figures["extra"],
        shift_closed=False,
    )
    if kind == "Z":
        # Z smenani yopadi — kassa heartbeat javobidan biladi va sotishni to'xtatadi
        if st.is_open:
            st.is_open = False
            st.closed_at = now
            st.closed_by = user.id if user else None
        row.shift_closed = True
    if not persist:
        row.id = 0
        return row
    session.add(row)
    await session.flush()
    return row


async def list_for_station(session: AsyncSession, station_id: int, limit: int = 50) -> list[ShiftReport]:
    return list((await session.execute(
        select(ShiftReport).where(ShiftReport.station_id == station_id)
        .order_by(ShiftReport.id.desc()).limit(limit)
    )).scalars().all())


def to_dict(r: ShiftReport, station_name: str) -> dict[str, Any]:
    return {
        "id": r.id, "kind": r.kind, "number": r.number, "station_id": r.station_id, "station_name": station_name,
        "branch_id": r.branch_id, "period_from": r.period_from, "period_to": r.period_to,
        "generated_at": r.created_at, "generated_by": r.generated_by_name, "supervisor": r.supervisor_name,
        "sales": r.sales, "items": r.items, "gross": r.gross, "discount": r.discount, "received": r.received,
        "debt": r.debt, "cash_received": r.cash_received, "change_amount": r.change_amount,
        "returns": r.returns, "returned": r.returned, "cancelled": r.cancelled,
        "by_payment": r.by_payment or [], "by_cashier": r.by_cashier or [], "top_products": r.top_products or [],
        "lines": r.lines or [],
        "receipts": r.receipts or [],
        "shift_closed": r.shift_closed,
        **_extra_fields(r.extra or {}),
    }


def _extra_fields(extra: dict) -> dict[str, Any]:
    def _dt(v):
        try:
            return datetime.fromisoformat(v) if v else None
        except (TypeError, ValueError):
            return None
    return {
        "avg_check": _q2(extra.get("avg_check") or 0),
        "first_sale_at": _dt(extra.get("first_sale_at")),
        "last_sale_at": _dt(extra.get("last_sale_at")),
        "customers": int(extra.get("customers") or 0),
        "discounted_sales": int(extra.get("discounted_sales") or 0),
        "debt_sales": int(extra.get("debt_sales") or 0),
        "by_hour": [{"hour": int(h.get("hour") or 0), "sales": int(h.get("sales") or 0), "amount": _q2(h.get("amount") or 0)}
                    for h in (extra.get("by_hour") or [])],
        "by_cashbox": [{"cashbox_id": b.get("cashbox_id"), "name": str(b.get("name") or "—"), "type": str(b.get("type") or ""),
                        "amount": _q2(b.get("amount") or 0), "count": int(b.get("count") or 0)}
                       for b in (extra.get("by_cashbox") or [])],
    }
