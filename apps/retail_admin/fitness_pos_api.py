"""Fitnes POS — kassa darajasidagi JSON API (`templates/retail_admin/fitness/pos.html`).

Sahifa endi **bitta zich ekran**: chapda katalog, o'ngda savat, pastda to'lov.
Bu modul sahifa JavaScript'i chaqiradigan API — sahifa qayta yuklanmaydi.

**Nega alohida modul.** `fitness_pages.py` juda katta (~2500 qator). POS API
mantiqiy jihatdan alohida: JSON qaytaradi, tez-tez o'zgaradi.

**Qoidalar o'zgarmaydi** — hamma tekshiruv `apps/fitness/pos.py` da
(`prepare_cart`, `checkout`, `void_sale`): smena, atomar qoldiq, chegirma
chegarasi, `sum(splits) == total`. Bu modul faqat HTTP qobig'i.

Yo'llar: `/retail-admin/fitness/pos/api/...` — `fitness_app` (faqat FITNES) va
yozuvda `can_write(user, "fitness")`.
"""
from __future__ import annotations

import logging
from datetime import datetime, time
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from apps.customer.models import Customer
from apps.fitness import pos as fitpos
from apps.fitness import service as fsvc
from apps.product.models import Category, Price, Product, ProductBarcode
from apps.retail_admin.di import can_write
from apps.retail_admin.fitness_pages import (
    _dec,
    _int,
    _scope_customers,
    _today,
    fitness_app,
)
from apps.sale.models import Sale, SaleStatus
from apps.user.models import User
from apps.warehouse.models import Stock
from config.database import get_async_session

log = logging.getLogger(__name__)
router = APIRouter(prefix="/retail-admin/fitness/pos", tags=["Fitnes POS"],
                   include_in_schema=False)

ZERO = Decimal("0")
CATALOG_LIMIT = 400


# ---------------------------------------------------------------------------
# Yordamchi
# ---------------------------------------------------------------------------

def _price_map(rows, branch_id: Optional[int]) -> dict[int, Decimal]:
    """Narxlar: filial narxi ustun, keyin umumiy."""
    own: dict[int, Decimal] = {}
    other: dict[int, Decimal] = {}
    for pid, price, row_branch in rows:
        if not price:
            continue
        value = Decimal(price)
        if branch_id is not None and row_branch == branch_id:
            own[pid] = value
        elif pid not in other:
            other[pid] = value
    return {**other, **own}


async def _stock_map(session: AsyncSession, ids: list[int]) -> dict[int, Decimal]:
    if not ids:
        return {}
    rows = (await session.execute(
        select(Stock.product_id, func.coalesce(func.sum(Stock.quantity), 0))
        .where(Stock.product_id.in_(ids)).group_by(Stock.product_id))).all()
    return {int(pid): Decimal(qty or 0) for pid, qty in rows}


def _product_row(product: Product, price: Decimal, stock: Decimal, category: str = "") -> dict:
    from apps.product import images
    from config import tenancy

    barcodes = [b.barcode for b in (getattr(product, "barcodes", None) or []) if getattr(b, "barcode", None)]
    return {
        "id": product.id, "name": product.name or "",
        "price": float(price), "stock": float(stock),
        "unit": getattr(product, "unit", None) or "",
        "category": category or "",
        "category_id": getattr(product, "category_id", None),
        "marked": bool(getattr(product, "is_marked", False)),
        "barcode": (barcodes[0] if barcodes else "") or "",
        # veb-kassa (2026-12-04): skaner va «Kod» tugmasi uchun barcha shtrix-kodlar va 1C kodi; rasm — katalog oynasi
        "barcodes": barcodes,
        "code": product.external_id or "",
        "image": images.image_url(tenancy.current_tenant_id(), product.id,
                                  getattr(product, "image_updated_at", None), "thumb", base=""),
    }


def _ok(**data) -> JSONResponse:
    return JSONResponse({"ok": True, **data})


def _err(message: str, code: str = "", status: int = 400) -> JSONResponse:
    return JSONResponse({"ok": False, "error": message, "code": code}, status_code=status)


# ---------------------------------------------------------------------------
# Katalog
# ---------------------------------------------------------------------------

@router.get("/api/catalog")
async def pos_catalog(
    q: str = Query(default=""),
    category: str = Query(default=""),
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    """Katalog — faol, narxi bor tovarlar. Qidiruv: nom · 1C kod · shtrix-kod."""
    text = (q or "").strip()
    prod_q = (select(Product)
              .options(selectinload(Product.barcodes))
              .where(Product.deleted_at.is_(None), Product.is_active.is_(True),
                     Product.is_bundle.is_(False),
                     # `NOT IN` + NULL xatosi: `external_id` bo'sh tovar ham TUSHIB QOLMASIN
                     or_(Product.external_id.is_(None),
                         Product.external_id != "__FITNESS_SUBSCRIPTION__"))
              .order_by(Product.name).limit(CATALOG_LIMIT))
    if text:
        like = f"%{text}%"
        prod_q = prod_q.where(or_(
            Product.name.ilike(like), Product.external_id.ilike(like),
            Product.id.in_(select(ProductBarcode.product_id)
                           .where(ProductBarcode.barcode == text))))
    if (category or "").strip().isdigit():
        prod_q = prod_q.where(Product.category_id == int(category))
    products = (await session.execute(prod_q)).scalars().all()
    ids = [p.id for p in products]
    rows = (await session.execute(
        select(Price.product_id, Price.price, Price.branch_id)
        .where(Price.product_id.in_(ids)))).all() if ids else []
    prices = _price_map(rows, getattr(user, "branch_id", None))
    stocks = await _stock_map(session, ids)
    cats = {c.id: c.name for c in (await session.execute(select(Category))).scalars().all()}
    await session.commit()
    return _ok(items=[
        _product_row(p, prices.get(p.id, ZERO), stocks.get(p.id, ZERO), cats.get(p.category_id) or "")
        for p in products if prices.get(p.id, ZERO) > ZERO
    ])


@router.get("/api/lookup")
async def pos_lookup(
    barcode: str = Query(default=""),
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    """Shtrix-kod yoki kod bo'yicha BITTA tovar (skaner uchun)."""
    code = (barcode or "").strip()
    if not code:
        return _err("Kod bo'sh", "EMPTY", 400)
    product = (await session.execute(
        select(Product).options(selectinload(Product.barcodes))
        .where(Product.deleted_at.is_(None), Product.is_active.is_(True),
               Product.is_bundle.is_(False),
               or_(Product.external_id == code,
                   Product.id.in_(select(ProductBarcode.product_id)
                                  .where(ProductBarcode.barcode == code))))
        .limit(1))).scalar_one_or_none()
    if product is None:
        return _err(f"Kod topilmadi: {code}", "NOT_FOUND", 404)
    rows = (await session.execute(
        select(Price.product_id, Price.price, Price.branch_id)
        .where(Price.product_id == product.id))).all()
    price = _price_map(rows, getattr(user, "branch_id", None)).get(product.id, ZERO)
    if price <= ZERO:
        return _err(f"«{product.name}» narxi kiritilmagan", "NO_PRICE", 409)
    stock = (await _stock_map(session, [product.id])).get(product.id, ZERO)
    await session.commit()
    return _ok(item=_product_row(product, price, stock))


@router.get("/api/categories")
async def pos_categories(
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    cats = (await session.execute(select(Category).order_by(Category.name))).scalars().all()
    await session.commit()
    return _ok(items=[{"id": c.id, "name": c.name or ""} for c in cats])


# ---------------------------------------------------------------------------
# Mijoz
# ---------------------------------------------------------------------------

@router.get("/api/customers")
async def pos_customers(
    q: str = Query(default=""),
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    """Mijoz qidiruvi — ism, telefon, 1C kod (nasiya / keshbek uchun)."""
    text = (q or "").strip()
    if len(text) < 2:
        return _ok(items=[])
    like = f"%{text}%"
    digits = "".join(ch for ch in text if ch.isdigit())
    cond = [Customer.name.ilike(like), Customer.external_id == text]
    if len(digits) >= 4:
        cond.append(Customer.phone_number.like(f"%{digits[-9:]}"))
    rows = (await session.execute(
        _scope_customers(user, select(Customer).where(
            Customer.deleted_at.is_(None), or_(*cond)))
        .order_by(Customer.name).limit(10))).scalars().all()
    await session.commit()
    out = []
    for c in rows:
        balance = Decimal(c.balance or 0)
        out.append({
            "id": c.id, "name": c.name or "", "phone": c.phone_number or "",
            "debt": float(-balance) if balance < 0 else 0.0,
            # keshbek bilan to'lash uchun (server baribir tekshiradi — `cashback.payment.validate`)
            "bonus": float(getattr(c, "bonus_balance", 0) or 0),
            "card": getattr(c, "card_number", None) or "",
        })
    return _ok(items=out)


# ---------------------------------------------------------------------------
# Sotuv
# ---------------------------------------------------------------------------

@router.post("/api/checkout")
async def pos_checkout(
    request: Request,
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    """Savatni sotuvga aylantiradi — `create_sale_idempotent` (ombor, fiskal, 1C, keshbek)."""
    if not can_write(user, "fitness"):
        return _err("Ruxsat yo'q", "FORBIDDEN", 403)
    # veb-kassa JSON yuboradi; eski forma (`line_0_product`, `pay_cash` …) ham qabul qilinadi
    headers = getattr(request, "headers", None) or {}
    if "application/json" in (headers.get("content-type") or ""):
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            body = {}
        form = _flatten(body if isinstance(body, dict) else {})
    else:
        form = await request.form()
    lines: list[fitpos.CartLine] = []
    idx = 0
    while True:
        pid = str(form.get(f"line_{idx}_product") or "").strip()
        qty = str(form.get(f"line_{idx}_qty") or "").strip()
        if not pid and not qty:
            break
        if pid.isdigit() and qty:
            lines.append(fitpos.CartLine(product_id=int(pid), quantity=_dec(qty)))
        idx += 1
    splits: list[tuple[str, Decimal]] = []
    for method in fitpos.SPLIT_KEYS:
        amount = _dec(form.get(f"pay_{method}") or "0")
        if amount > 0:
            splits.append((method, amount))
    given = str(form.get("cash_given") or "").strip()
    due = str(form.get("debt_due_date") or "").strip()
    from apps.retail_admin.fitness_pages import _parse_date

    try:
        sale, prepared = await fitpos.checkout(
            session, lines=lines, splits=splits, user=user,
            branch_id=getattr(user, "branch_id", None) or None,
            customer_id=_int(form.get("customer_id")) or None,
            discount_amount=_dec(form.get("discount") or "0"),
            note=str(form.get("note") or "").strip()[:500] or None,
            cash_given=_dec(given) if given else None,
            client_ref=str(form.get("client_ref") or "").strip() or None,
            debt_due_date=_parse_date(due, None) if due else None,
        )
        await session.commit()
    except (fitpos.PosError, fsvc.FitnessError) as exc:
        await session.rollback()
        return _err(getattr(exc, "message", None) or str(exc),
                    getattr(exc, "code", "") or "", 409)
    except Exception as exc:  # noqa: BLE001 — biznes xatosi foydalanuvchiga ko'rsatiladi
        await session.rollback()
        from apps.base.errors import explain
        message = (explain(getattr(exc, "detail", None), getattr(exc, "status_code", 400))[0]
                   if hasattr(exc, "detail") else str(exc))
        log.warning("POS checkout: %s", exc)
        return _err(str(message)[:200], "CHECKOUT_FAILED", 409)

    receipt = await _receipt(session, sale)
    await session.commit()
    return _ok(sale={
        "id": sale.id, "external_id": sale.external_id,
        "total": float(sale.total_amount or 0),
        "discount": float(sale.discount_amount or 0),
        "paid": float(sale.cash_received or 0),
        "change": float(sale.change_amount or 0),
        "created_at": sale.created_at.strftime("%d.%m.%Y %H:%M") if sale.created_at else "",
        "items": [{
            "name": line.name, "quantity": float(line.quantity),
            "price": float(line.price), "total": float(line.line_total),
        } for line in prepared],
    }, receipt=receipt)


@router.post("/api/void/{sale_id}")
async def pos_void(
    sale_id: int,
    request: Request,
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    """Sotuvni bekor qilish — faqat direktor, sabab majburiy."""
    if not can_write(user, "fitness"):
        return _err("Ruxsat yo'q", "FORBIDDEN", 403)
    form = await request.form()
    reason = str(form.get("reason") or "").strip()
    sale = (await session.execute(select(Sale).where(Sale.id == sale_id))).scalar_one_or_none()
    if sale is None:
        return _err("Sotuv topilmadi", "NOT_FOUND", 404)
    try:
        await fitpos.void_sale(session, sale=sale, reason=reason, user=user)
        await session.commit()
    except Exception as exc:  # noqa: BLE001
        await session.rollback()
        return _err(str(getattr(exc, "message", exc))[:200], "VOID_FAILED", 409)
    return _ok(message="Sotuv bekor qilindi — ombor qaytarildi")


# ---------------------------------------------------------------------------
# Bugungi holat
# ---------------------------------------------------------------------------

@router.get("/api/today")
async def pos_today(
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    """Bugungi sotuvlar + ko'rsatkichlar (sahifa yangilanishisiz)."""
    start = datetime.combine(_today(), time.min)
    sales = (await session.execute(
        select(Sale).where(Sale.origin == "FITNESS", Sale.status == SaleStatus.COMPLETED,
                           Sale.created_at >= start)
        .order_by(Sale.created_at.desc()).limit(40))).scalars().all()
    stats = await fitpos.selly_stats(session, day=_today())
    shift = await fsvc.current_shift(session, getattr(user, "branch_id", None) or None)
    await session.commit()
    can_void = fitpos.is_director(
        str(getattr(getattr(user, "user_type", None), "value", "") or ""))
    return _ok(
        stats={"count": stats["count"], "total": float(stats["total"])},
        shift={"id": shift.id, "opened_by": shift.opened_by_name or "",
               "opened_at": shift.opened_at.strftime("%H:%M") if shift.opened_at else ""}
        if shift else None,
        can_void=can_void,
        items=[{
            "id": s.id, "external_id": s.external_id,
            "total": float(s.total_amount or 0),
            "time": s.created_at.strftime("%H:%M") if s.created_at else "",
        } for s in sales],
    )


# ---------------------------------------------------------------------------
# Veb-kassa (2026-12-04): kassa dasturi bilan bir xil ekran — `templates/webpos/till.html`, `static/webpos/`
# ---------------------------------------------------------------------------

PAYMENT_LABELS = {"CASH": "Naqd", "CARD": "Karta", "TRANSFER": "O'tkazma", "BONUS": "Keshbek",
                  "DEBT": "Qarz (nasiya)", "OTHER": "Boshqa"}
#: kassa to'lov usullari — sahifa shu tartibda chizadi (`pos.SPLIT_KEYS`); `change` — qaytim shu usuldan beriladi
PAY_METHODS = [
    {"key": "cash", "label": "Naqd", "icon": "cash", "change": True},
    {"key": "terminal", "label": "Karta (terminal)", "icon": "card", "change": False},
    {"key": "p2p", "label": "O'tkazma (P2P)", "icon": "qr", "change": False},
]


def _flatten(body: dict) -> dict:
    """Veb-kassa JSON i → eski forma kalitlari (`line_0_product`, `pay_cash` …) — bitta tekshiruv yo'li."""
    out: dict = {k: v for k, v in body.items() if not isinstance(v, (list, dict))}
    for i, line in enumerate(body.get("lines") or []):
        if isinstance(line, dict):
            out[f"line_{i}_product"] = line.get("product_id")
            out[f"line_{i}_qty"] = line.get("qty")
    for key, value in (body.get("pay") or {}).items():
        out[f"pay_{key}"] = value
    return out


def _who(user) -> str:
    full = " ".join(p for p in (getattr(user, "first_name", "") or "", getattr(user, "last_name", "") or "")
                    if p.strip()).strip()
    return full or getattr(user, "username", "") or ""


async def _receipt(session: AsyncSession, sale: Sale) -> dict:
    """Chek ma'lumoti (chop etish va «Kvitansiya» uchun) — sotuvning o'zidan, qayta hisoblanmaydi."""
    from apps.sale.models import Payment, SaleItem

    items = (await session.execute(select(SaleItem).where(SaleItem.sale_id == sale.id).order_by(SaleItem.id))
             ).scalars().all()
    pays = (await session.execute(select(Payment).where(Payment.sale_id == sale.id).order_by(Payment.id))
            ).scalars().all()
    customer = (await session.execute(select(Customer).where(Customer.id == sale.customer_id))).scalar_one_or_none() \
        if sale.customer_id else None
    cashier = (await session.execute(select(User).where(User.id == sale.cashier_id))).scalar_one_or_none() \
        if sale.cashier_id else None
    setting = await fsvc.get_setting(session)
    from config import tenancy

    tenant = tenancy.cached_tenants().get(tenancy.current_tenant_id() or 0)
    subtotal = sum((Decimal(i.amount or 0) for i in items), ZERO)
    debt = sum((Decimal(p.amount or 0) for p in pays if str(getattr(p.payment_type, "value", p.payment_type)) == "DEBT"),
               ZERO)
    return {
        "id": sale.id, "number": sale.external_id,
        "club": setting.club_name or (tenant.name if tenant else ""), "disclaimer": setting.receipt_disclaimer or "",
        "date": sale.created_at.strftime("%d.%m.%Y %H:%M") if sale.created_at else "",
        "cashier": _who(cashier) if cashier else "", "customer": (customer.name if customer else "") or "",
        "status": str(getattr(sale.status, "value", sale.status) or ""),
        "items": [{"name": i.product_name or f"#{i.product_id}", "qty": float(i.quantity or 0),
                   "unit": i.unit or "", "price": float(i.price or 0), "amount": float(i.amount or 0)}
                  for i in items],
        "subtotal": float(subtotal), "discount": float(sale.discount_amount or 0),
        "total": float(sale.total_amount or 0),
        "payments": [{"type": str(getattr(p.payment_type, "value", p.payment_type)),
                      "label": PAYMENT_LABELS.get(str(getattr(p.payment_type, "value", p.payment_type)), ""),
                      "amount": float(p.amount or 0)} for p in pays],
        "received": float(sale.cash_received or 0), "change": float(sale.change_amount or 0),
        "debt": float(debt), "due": sale.debt_due_date.strftime("%d.%m.%Y") if getattr(sale, "debt_due_date", None) else "",
        "note": sale.comment or "",
    }


@router.get("/api/boot")
async def pos_boot(
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    """Kassa ochilganda bir marta: kassir, smena, qoidalar (chegirma chegarasi, qarz sanasi, keshbek), to'lov usullari."""
    from apps.cashback import payment as bonus_pay
    from apps.fitness import guests as fguests

    shift = await fsvc.current_shift(session, getattr(user, "branch_id", None) or None)
    rules = await fsvc.rules_for(session)
    role = str(getattr(getattr(user, "user_type", None), "value", "") or "").upper()
    bonus = await bonus_pay.settings(session, getattr(user, "company_id", None))
    due_required = await fitpos._debt_due_required(session, getattr(user, "company_id", None))   # noqa: SLF001
    guest_prices = await fguests.prices(session)
    await session.commit()
    return _ok(
        cashier={"name": _who(user), "username": getattr(user, "username", "") or "", "role": role},
        shift=_shift_out(shift),
        can_sell=can_write(user, "fitness"), can_void=fitpos.is_director(role),
        discount_limit=None if fitpos.is_director(role) else int(rules.reception_discount_limit),
        debt_due_required=due_required, bonus=bonus,
        pay_methods=PAY_METHODS, payment_labels=PAYMENT_LABELS,
        guest_prices=guest_prices,
    )


def _shift_out(shift) -> Optional[dict]:
    if shift is None:
        return None
    return {"id": shift.id, "opened_by": shift.opened_by_name or "",
            "opened_at": shift.opened_at.strftime("%H:%M") if shift.opened_at else ""}


@router.post("/api/shift/open")
async def pos_shift_open(
    request: Request,
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    """Kassadan turib smena ochish (yopish — «Smena» sahifasida, naqd sanab). Qoida o'sha — `service.open_shift`."""
    if not can_write(user, "fitness"):
        return _err("Ruxsat yo'q", "FORBIDDEN", 403)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = {}
    try:
        shift = await fsvc.open_shift(session, branch_id=getattr(user, "branch_id", None) or None, user=user,
                                      opening_cash=_dec((body or {}).get("opening_cash") or "0"), now=datetime.now())
        await session.commit()
    except fsvc.FitnessError as exc:
        await session.rollback()
        return _err(exc.message, exc.code, 409)
    return _ok(shift=_shift_out(shift), message="Smena ochildi")


@router.get("/api/sales")
async def pos_sales(
    days: int = Query(default=1, ge=1, le=31),
    q: str = Query(default=""),
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    """«Sotuvlar» oynasi: kassa sotuvlari (bugun / 7 / 30 kun), qidiruv — chek raqami, mijoz, tovar."""
    from datetime import timedelta

    from apps.sale.models import Payment, SaleItem

    start = datetime.combine(_today() - timedelta(days=days - 1), time.min)
    query = (select(Sale).where(Sale.origin == "FITNESS", Sale.created_at >= start,
                                Sale.external_id.like("FITPOS-%"))
             .order_by(Sale.created_at.desc()).limit(300))
    text = (q or "").strip()
    if text:
        like = f"%{text}%"
        query = query.where(or_(
            Sale.external_id.ilike(like),
            Sale.customer_id.in_(select(Customer.id).where(Customer.name.ilike(like))),
            Sale.id.in_(select(SaleItem.sale_id).where(SaleItem.product_name.ilike(like)))))
    sales = (await session.execute(query)).scalars().all()
    ids = [s.id for s in sales]
    names = dict((await session.execute(
        select(Customer.id, Customer.name).where(Customer.id.in_({s.customer_id for s in sales if s.customer_id}))
    )).all()) if sales else {}
    counts = dict((await session.execute(
        select(SaleItem.sale_id, func.count(SaleItem.id)).where(SaleItem.sale_id.in_(ids)).group_by(SaleItem.sale_id)
    )).all()) if ids else {}
    pays: dict[int, list[str]] = {}
    if ids:
        for sid, ptype in (await session.execute(
                select(Payment.sale_id, Payment.payment_type).where(Payment.sale_id.in_(ids)))).all():
            label = PAYMENT_LABELS.get(str(getattr(ptype, "value", ptype)), "")
            if label and label not in pays.setdefault(sid, []):
                pays[sid].append(label)
    role = str(getattr(getattr(user, "user_type", None), "value", "") or "").upper()
    await session.commit()
    return _ok(can_void=fitpos.is_director(role), items=[{
        "id": s.id, "number": s.external_id, "date": s.created_at.strftime("%Y-%m-%d") if s.created_at else "",
        "time": s.created_at.strftime("%H:%M") if s.created_at else "",
        "total": float(s.total_amount or 0), "discount": float(s.discount_amount or 0),
        "status": str(getattr(s.status, "value", s.status) or ""),
        "customer": names.get(s.customer_id, ""), "lines": int(counts.get(s.id, 0)),
        "payments": ", ".join(pays.get(s.id, [])),
    } for s in sales])


@router.get("/api/sales/{sale_id}")
async def pos_sale_receipt(
    sale_id: int,
    user: User = Depends(fitness_app),
    session: AsyncSession = Depends(get_async_session),
):
    """Kvitansiya — chekni qayta ko'rish / chop etish."""
    sale = (await session.execute(select(Sale).where(Sale.id == sale_id, Sale.origin == "FITNESS"))
            ).scalar_one_or_none()
    if sale is None:
        return _err("Sotuv topilmadi", "NOT_FOUND", 404)
    receipt = await _receipt(session, sale)
    await session.commit()
    return _ok(receipt=receipt)
