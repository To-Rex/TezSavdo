"""Retail admin — «Mijoz to'lovlari»: mijoz balansi harakatlarining (customer_transactions) to'liq ro'yxati.

Qarz to'lovi qayerdan kelsa ham (kassa `POST /customers/transactions`, admin panel «Tranzaksiya qo'shish»,
mobil buyurtmani qabul qilish, 1C) bitta jadvalga yoziladi — bu sahifa shu jadvalni filtrlar, saralash,
sahifalash, joriy filtr bo'yicha yig'indilar va Excel eksporti bilan ko'rsatadi. Yozish yo'llari (mijoz sahifasidagi
forma, kassa API) o'zgarmaydi; yagona yozuvchi amal — hisobi noma'lum legacy PAYMENT qatoriga kassa/to'lov turini
biriktirish (B02 backfill: auditli, faqat bo'sh maydonlar to'ldiriladi, summa/vaqt o'zgarmaydi).
"""
from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

import apps.base.external_refs  # noqa: F401  — CustomerTransaction.cashier_name / branch_id ustunlari
from apps.branch.models import Branch
from apps.customer.models import Customer, CustomerTransaction, CustomerTransactionType
from apps.retail_admin.di import get_admin_user
from apps.retail_admin.di import can_write
from apps.retail_admin.routes import (
    _branches_for,
    _cid,
    _company_cashboxes,
    _count_query,
    _export_requested,
    _page,
    _parse_date,
    _qs,
    _redirect,
    _render,
    _scope_by_company,
    _sorting,
    _xlsx_response,
)
from apps.sale.models import Cashbox
from apps.user.models import User
from config.database import get_async_session

router = APIRouter(prefix="/retail-admin", tags=["Retail Admin"], include_in_schema=False)

PER_PAGE = 50

# Tur → (o'zbekcha nomi, badge rangi, balansga ta'siri). CORRECTION ishorasi bilan yoziladi.
TYPE_META: dict[str, tuple[str, str, str]] = {
    "PAYMENT": ("Qarz to'lovi", "b-ok", "+"),
    "SALE": ("Qarzga sotuv", "b-bad", "−"),
    "RETURN": ("Qaytarish", "b-info", "+"),
    "BONUS": ("Bonus", "b-violet", "+"),
    "CORRECTION": ("Tuzatish", "b-warn", "±"),
}
PAY_LABELS: dict[str, str] = {
    "CASH": "Naqd", "CARD": "Karta", "TRANSFER": "O'tkazma", "CLICK": "Click", "PAYME": "Payme",
    "BONUS": "Bonus", "DEBT": "Qarz", "OTHER": "Boshqa", "MIXED": "Aralash",
}
_TS = CustomerTransaction.created_at


def _periods(today) -> list[tuple[str, str, str, str]]:
    """Tez davr tugmalari: (kalit, nomi, sanadan, sanagacha) — «Hammasi» sanasiz."""
    def d(x) -> str:
        return x.strftime("%Y-%m-%d")
    return [
        ("today", "Bugun", d(today), d(today)),
        ("yesterday", "Kecha", d(today - timedelta(days=1)), d(today - timedelta(days=1))),
        ("7d", "7 kun", d(today - timedelta(days=6)), d(today)),
        ("30d", "30 kun", d(today - timedelta(days=29)), d(today)),
        ("month", "Bu oy", d(today.replace(day=1)), d(today)),
        ("all", "Hammasi", "", ""),
    ]


def _dec(value: str) -> Decimal | None:
    raw = (value or "").replace(" ", "").replace(",", ".").strip()
    if not raw:
        return None
    try:
        return Decimal(raw)
    except InvalidOperation:
        return None


def _int(value: str) -> int | None:
    raw = (value or "").strip()
    return int(raw) if raw.isdigit() else None


def _signed(tx_type: str, amount) -> str:
    """Jadval uchun ishorali summa: SALE balansni kamaytiradi, qolganlari oshiradi,
    CORRECTION esa yozilgan ishorasi bilan (manfiy bo'lsa o'zi «−» bilan keladi)."""
    amount = Decimal(str(amount or 0))
    if tx_type == "SALE":
        return f"-{amount}"
    if tx_type == "CORRECTION":
        return str(amount)
    return f"+{amount}"


def _signed_value(tx_type: str, amount) -> Decimal:
    """Excel uchun o'sha ishorali summa — son bo'lib (ustun yig'indisi balans o'zgarishini beradi)."""
    amount = Decimal(str(amount or 0))
    return -amount if tx_type == "SALE" else amount


def _scoped_customer_ids(user: User):
    return _scope_by_company(select(Customer.id), Customer, user).scalar_subquery()


@router.get("/customer-payments", response_class=HTMLResponse)
async def customer_payments_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    qp = request.query_params
    page = _page(request)
    q = (qp.get("q") or "").strip()
    tx_type = qp.get("type", "")
    if tx_type not in TYPE_META:
        tx_type = ""
    pay = (qp.get("pay") or "").strip().upper()
    customer_id = _int(qp.get("customer_id", ""))
    cashbox_id = _int(qp.get("cashbox_id", ""))
    branch_id = _int(qp.get("branch_id", ""))
    cashier_id = _int(qp.get("cashier_id", ""))
    onec = qp.get("onec", "")
    if onec not in ("1", "0"):
        onec = ""
    amount_min = _dec(qp.get("min", ""))
    amount_max = _dec(qp.get("max", ""))

    # Filtrsiz ochilganda — oxirgi 30 kun; har qanday filtr/sahifa/eksport havolasi avvalgidek.
    today = datetime.now().date()
    periods = _periods(today)
    default_period = not any(k not in ("msg", "err") for k in qp.keys())
    p30 = next(p for p in periods if p[0] == "30d")
    date_from_s = qp.get("date_from", p30[2] if default_period else "")
    date_to_s = qp.get("date_to", p30[3] if default_period else "")
    date_from = _parse_date(date_from_s)
    date_to = _parse_date(date_to_s)
    period = next((key for key, _, f, t in periods if key != "all" and f == date_from_s and t == date_to_s), "")
    if not period and not date_from and not date_to:
        period = "all"
    period_label = next((label for key, label, _, _ in periods if key == period and key != "all"), "")

    # Asosiy so'rov: tranzaksiya + mijoz + kassa (+ filial) — bitta JOIN, kompaniya doirasida.
    query = (
        select(CustomerTransaction, Customer, Cashbox, Branch)
        .join(Customer, Customer.id == CustomerTransaction.customer_id)
        .outerjoin(Cashbox, Cashbox.id == CustomerTransaction.cashbox_id)
        .outerjoin(Branch, Branch.id == Cashbox.branch_id)
    )
    query = _scope_by_company(query, Customer, user)
    if q:
        like = f"%{q}%"
        conds = [Customer.name.ilike(like), Customer.phone_number.ilike(like), Customer.phone_number1.ilike(like),
                 Customer.card_number.ilike(like), Customer.external_id.ilike(like),
                 CustomerTransaction.note.ilike(like), CustomerTransaction.onec_document_id.ilike(like)]
        digits = q.lstrip("#").replace("TX-", "").replace("tx-", "")
        if digits.isdigit():
            conds.append(CustomerTransaction.id == int(digits))
            conds.append(CustomerTransaction.sale_id == int(digits))
        query = query.where(or_(*conds))
    if tx_type:
        query = query.where(CustomerTransaction.transaction_type == CustomerTransactionType(tx_type))
    if pay:
        query = query.where(func.upper(CustomerTransaction.payment_type) == pay)
    if customer_id is not None:
        query = query.where(CustomerTransaction.customer_id == customer_id)
    if cashbox_id is not None:
        query = query.where(CustomerTransaction.cashbox_id == cashbox_id)
    if branch_id is not None:
        query = query.where(Cashbox.branch_id == branch_id)
    if cashier_id is not None:
        query = query.where(CustomerTransaction.cashier_id == cashier_id)
    if onec == "1":
        query = query.where(CustomerTransaction.synced_to_1c.is_(True))
    elif onec == "0":
        query = query.where(CustomerTransaction.synced_to_1c.is_(False))
    if amount_min is not None:
        query = query.where(CustomerTransaction.amount >= amount_min)
    if amount_max is not None:
        query = query.where(CustomerTransaction.amount <= amount_max)
    if date_from:
        query = query.where(_TS >= date_from)
    if date_to:
        query = query.where(_TS < date_to + timedelta(days=1))

    order, sort, direction = _sorting(request, {
        "time": _TS, "id": CustomerTransaction.id, "amount": CustomerTransaction.amount,
        "type": cast(CustomerTransaction.transaction_type, String), "customer": Customer.name,
        "cashbox": Cashbox.name, "cashier": CustomerTransaction.cashier_name,
        "pay": CustomerTransaction.payment_type,
    }, "time")
    # Teng vaqtlar bo'lsa yangi yozuv birinchi — ketma-ketlik barqaror
    ordered = query.order_by(order, CustomerTransaction.id.desc())

    if _export_requested(qp):
        rows = (await session.execute(ordered.limit(50000))).all()
        export_rows = [[
            t.id, t.created_at.strftime("%Y-%m-%d %H:%M:%S"), c.name, c.phone_number or "", c.external_id or "",
            TYPE_META[t.transaction_type.value][0], _signed_value(t.transaction_type.value, t.amount), t.currency,
            PAY_LABELS.get((t.payment_type or "").upper(), t.payment_type or ""), cb.name if cb else "",
            br.name if br else "", t.cashier_name or "", f"SALE#{t.sale_id}" if t.sale_id else "",
            t.note or "", "ha" if t.synced_to_1c else ("yo'q" if t.transaction_type.value == "PAYMENT" else ""),
            t.onec_document_id or "", t.idempotency_key or "",
        ] for t, c, cb, br in rows]
        return await _xlsx_response("mijoz_tolovlari.xlsx",
                             ["ID", "Vaqt", "Mijoz", "Telefon", "Mijoz 1C kodi", "Turi", "Summa", "Valyuta", "To'lov usuli",
                              "Kassa", "Filial", "Kassir", "Sotuv", "Izoh", "1C", "1C hujjat", "Idempotentlik kaliti"],
                             export_rows)

    total = await _count_query(session, query.with_only_columns(CustomerTransaction.id, maintain_column_froms=True))
    rows = (await session.execute(ordered.offset((page - 1) * PER_PAGE).limit(PER_PAGE + 1))).all()
    has_next = len(rows) > PER_PAGE
    rows = rows[:PER_PAGE]

    # Joriy filtr bo'yicha yig'indilar: tur kesimi va qarz to'lovlarining usul kesimi (sahifalashsiz).
    sub = query.with_only_columns(
        CustomerTransaction.transaction_type, CustomerTransaction.amount, CustomerTransaction.payment_type,
        maintain_column_froms=True,
    ).order_by(None).subquery()
    by_type_rows = (await session.execute(
        select(sub.c.transaction_type, func.count(), func.coalesce(func.sum(sub.c.amount), 0))
        .group_by(sub.c.transaction_type)
    )).all()
    by_type = {str(getattr(k, "value", k)): (int(n), Decimal(str(s))) for k, n, s in by_type_rows}
    by_pay_rows = (await session.execute(
        select(sub.c.payment_type, func.count(), func.coalesce(func.sum(sub.c.amount), 0))
        .where(sub.c.transaction_type == "PAYMENT")
        .group_by(sub.c.payment_type)
    )).all()
    pay_acc: dict[str, list] = {}
    for k, n, s in by_pay_rows:   # usul nomi registrsiz birlashtiriladi (CASH / cash)
        acc = pay_acc.setdefault((k or "").strip().upper(), [0, Decimal(0)])
        acc[0] += int(n)
        acc[1] += Decimal(str(s))
    by_pay = sorted(((k, n, s) for k, (n, s) in pay_acc.items()), key=lambda r: -r[2])
    paid_n, paid_sum = by_type.get("PAYMENT", (0, Decimal(0)))
    debt_n, debt_sum = by_type.get("SALE", (0, Decimal(0)))
    plus_other = sum((by_type.get(k, (0, Decimal(0)))[1] for k in ("RETURN", "BONUS", "CORRECTION")), Decimal(0))
    net = paid_sum + plus_other - debt_sum

    # Filtr ro'yxatlari — kompaniya doirasida
    branches = await _branches_for(session, user)
    cb_query = select(Cashbox).order_by(Cashbox.sort_order, Cashbox.name)
    if _cid(user) is not None:
        cb_query = cb_query.where(or_(Cashbox.branch_id.in_(select(Branch.id).where(Branch.company_id == _cid(user))),
                                      Cashbox.branch_id.is_(None)))
    cashboxes = (await session.execute(cb_query)).scalars().all()
    cashier_rows = (await session.execute(
        select(User.id, User.first_name, User.last_name, User.username)
        .where(User.id.in_(select(CustomerTransaction.cashier_id)
                           .where(CustomerTransaction.cashier_id.isnot(None),
                                  CustomerTransaction.customer_id.in_(_scoped_customer_ids(user)))))
        .order_by(User.first_name, User.username)
    )).all()
    cashiers = [(uid, " ".join(x for x in (fn, ln) if x) or un) for uid, fn, ln, un in cashier_rows]
    focus_customer = await session.get(Customer, customer_id) if customer_id is not None else None
    pay_options = sorted({(t.payment_type or "").upper() for t, *_ in rows if t.payment_type} | set(PAY_LABELS))

    return _render(request, "customer_payments.html", user,
                   rows=rows, total=total, page=page, has_next=has_next, per_page=PER_PAGE,
                   q=q, tx_type=tx_type, pay=pay, customer_id=customer_id, focus_customer=focus_customer,
                   cashbox_id=cashbox_id, branch_id=branch_id, cashier_id=cashier_id, onec=onec,
                   amount_min=qp.get("min", ""), amount_max=qp.get("max", ""),
                   date_from=date_from_s, date_to=date_to_s, periods=periods, period=period, period_label=period_label,
                   default_period=default_period,
                   branches=branches, cashboxes=cashboxes, cashiers=cashiers,
                   type_meta=TYPE_META, pay_labels=PAY_LABELS, pay_options=pay_options,
                   by_type=by_type, by_pay=by_pay,
                   paid_n=paid_n, paid_sum=paid_sum, debt_n=debt_n, debt_sum=debt_sum, net=net,
                   sort=sort, dir=direction,
                   qs=_qs(request, {"date_from": p30[2], "date_to": p30[3]} if default_period else None))


@router.post("/customer-payments/{tx_id}/account")
async def customer_payment_set_account(
    tx_id: int,
    cashbox_id: str = Form(""),
    payment_type: str = Form(""),
    next: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """B02 backfill: hisobi noma'lum (kassa yoki to'lov turi bo'sh) legacy PAYMENT qatoriga hisob biriktirish.

    Faqat bo'sh maydon to'ldiriladi — summa, vaqt, mijoz o'zgarmaydi; to'lov turi kassa turidan (tursiz kassada
    formadan). Izohga kim/qachon/qaysi kassa yozilib qoladi, `sync_logs` ga PAYMENT_ACCOUNT qatori tushadi; 1C
    navbatida hali PENDING bo'lsa payload yangilanadi. Allaqachon biriktirilgan qator o'zgartirilmaydi — tarix
    dalilsiz qayta yozilmaydi."""
    import json
    from datetime import datetime as _dt

    from apps.base.errors import explain
    from apps.customer import debt
    from apps.sync.models import SyncDirection, SyncEntityType, SyncLog, SyncQueue, SyncStatus

    back = next if next.startswith("/") and not next.startswith("//") else "/customer-payments"
    if not can_write(user, "customers"):
        return _redirect(back, err="Hisob biriktirish huquqi yo'q")
    tx = (await session.execute(
        select(CustomerTransaction).where(CustomerTransaction.id == tx_id,
                                          CustomerTransaction.customer_id.in_(_scoped_customer_ids(user))).with_for_update()
    )).scalar_one_or_none()
    if tx is None:
        return _redirect(back, err="Tranzaksiya topilmadi")
    if str(getattr(tx.transaction_type, "value", tx.transaction_type)) != "PAYMENT":
        return _redirect(back, err="Hisob faqat qarz to'loviga (PAYMENT) biriktiriladi")
    if tx.cashbox_id is not None and (tx.payment_type or "").strip():
        return _redirect(back, err=f"TX-{tx.id}: hisob allaqachon biriktirilgan — tarix qayta yozilmaydi")
    if not cashbox_id.strip().isdigit():
        return _redirect(back, err="Kassani tanlang")
    if int(cashbox_id) not in {c.id for c in await _company_cashboxes(session, user)}:
        return _redirect(back, err="Kassa topilmadi yoki faol emas")
    if tx.cashbox_id is not None and tx.cashbox_id != int(cashbox_id):
        return _redirect(back, err=f"TX-{tx.id}: kassa allaqachon biriktirilgan ({tx.cashbox_id}) — faqat to'lov turi to'ldiriladi")
    try:
        box_id, ptype = await debt.resolve_payment_account(session, int(cashbox_id), (tx.payment_type or payment_type or "").strip() or None)
    except HTTPException as e:
        return _redirect(back, err=explain(e.detail, e.status_code)[0])
    if ptype is None:
        return _redirect(back, err="Kassa turi belgilanmagan — to'lov turini (CASH/CARD/TRANSFER/OTHER) tanlang yoki kassaga tur bering")
    cashbox = await session.get(Cashbox, box_id)
    was = (tx.cashbox_id, tx.payment_type)
    tx.cashbox_id, tx.payment_type = box_id, ptype
    stamp = f"[hisob biriktirildi: {user.username}, {_dt.now():%Y-%m-%d %H:%M}, {cashbox.name if cashbox else box_id}/{ptype}]"
    tx.note = f"{(tx.note or '').strip()} {stamp}".strip()
    pending = (await session.execute(select(SyncQueue).where(
        SyncQueue.entity_type == SyncEntityType.PAYMENT, SyncQueue.entity_id == tx.id, SyncQueue.status == SyncStatus.PENDING))).scalars().all()
    for item in pending:
        try:
            payload = json.loads(item.payload or "{}")
        except ValueError:
            payload = {}
        payload.update({"payment_type": ptype, "cashbox_id": box_id,
                        "cashbox_external_id": cashbox.external_id if cashbox else None, "note": tx.note})
        item.payload = json.dumps(payload, ensure_ascii=False)
    session.add(SyncLog(
        entity_type="PAYMENT_ACCOUNT", entity_id=str(tx.id), direction=SyncDirection.TO_1C, status="DONE",
        message=f"{user.username} TX-{tx.id} ga hisob biriktirdi: {was} → ({box_id}, {ptype})",
        company_id=_cid(user),
    ))
    await session.commit()
    return _redirect(back, msg=f"TX-{tx.id}: hisob biriktirildi — {cashbox.name if cashbox else box_id} / {ptype}")
