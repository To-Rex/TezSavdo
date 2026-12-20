"""Kitchen v2 — restoran sozlamalari va hisoboti (spec v2 U08, U13).

- `GET/PATCH /settings` — xizmat haqi va ofitsiant komissiyasi (alohida, standart o'chiq), carry-forward (standart o'chiq).
  OWNER/MANAGER o'z scope'ida yozadi; filial nomi/manzili/GPS — platformada. Sozlama o'zgarishi yuborilgan buyurtmaga
  tegmaydi (buyurtmada snapshot).
- `GET /reports/summary` — restoran hisoboti DB yig'indilaridan (sahifalab Flutter qo'shmaydi): sotuv, chegirma, xizmat haqi,
  qaytarish, qarz oqimi va davr oxiridagi qoldiq, ofitsiant komissiyasi, hisoblar (kassa) alohida. Mavjud retail
  `/analytics/overview` o'zgarmaydi. Qarz — `debt_ledger` (sotuv hujjati kesimi, R3): faqat SHU filialning oshxona
  buyurtmalari; boshqa filial yoki retail qarzi aralashmaydi; undirilgan pul hisob (kassa) kesimiga ham qo'shiladi.
- Hisobotlar (`summary`, `top-products`) storno qilingan sotuvni (`Sale.status = CANCELLED`) va bekor qilingan
  qaytarishni (`SaleReturn.status = CANCELLED`) olmaydi — retail hisobotlaridagi qoida (`_sale_active`, `_return_active`).
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.kitchen.models import KitchenOrder
from apps.kitchen.v2 import debt_ledger as L
from apps.kitchen.v2 import errors as E
from apps.kitchen.v2 import pricing as PRC
from apps.kitchen.v2.models import KitchenBranchSettings, KitchenOrderReturn
from apps.kitchen.v2.schemas import SettingsPatch
from apps.kitchen.v2.transport import TZ_NAME, bump, emit, idem_header_dep, idempotent, money_str, q2, q3, qty_str, resolve_ctx
from apps.sale.models import RETURN_STATUS_CANCELLED, Cashbox, Payment, ReturnPayment, Sale, SaleReturn, SaleStatus
from apps.user.di import get_current_user_by_token
from apps.user.models import User
from config.database import get_async_session

router = APIRouter(dependencies=[Depends(idem_header_dep)])
ZERO = Decimal("0")
MAX_PERIOD_DAYS = 366


# ---------- sozlamalar ----------
@router.get("/settings", summary="Restoran sozlamalari (spec v2 U08)")
async def get_settings(
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """Qator yo'q bo'lsa hammasi o'chiq, `version: 0` (birinchi PATCH `expected_version: 0`)."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("settings.read")
    return PRC.settings_out(ctx.branch_id, await PRC.get_settings(session, ctx.branch_id))


@router.patch("/settings", summary="Restoran sozlamalarini o'zgartirish (spec v2 U08)")
async def patch_settings(
    body: SettingsPatch, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
):
    """OWNER/MANAGER. Stavka 0–100 (2 kasr). Berilmagan blok o'zgarmaydi. Yuborilgan buyurtmalar eski snapshot bilan."""
    ctx = await resolve_ctx(session, user, body.branch_id)
    ctx.require("settings.manage")

    async def run(op):
        s = await PRC.get_settings(session, ctx.branch_id, lock=True)
        current = int(s.version) if s else 0
        if int(body.expected_version) != current:
            raise E.conflict("VERSION_CONFLICT", "Sozlamalar yangilangan. Qayta yuklang.", {"current_version": current})
        if s is None:
            s = KitchenBranchSettings(branch_id=ctx.branch_id, version=0)
            session.add(s)
        if body.service_charge is not None:
            s.service_charge_enabled = body.service_charge.enabled
            s.service_charge_rate = q2(body.service_charge.rate_percent)
        if body.waiter_commission is not None:
            s.waiter_commission_enabled = body.waiter_commission.enabled
            s.waiter_commission_rate = q2(body.waiter_commission.rate_percent)
        if body.carry_forward is not None:
            s.carry_forward_enabled = body.carry_forward.enabled
        if body.tickets is not None:
            if body.tickets.station_required is not None:
                s.station_required = body.tickets.station_required
            if body.tickets.merge_open_tickets is not None:
                s.merge_open_tickets = body.tickets.merge_open_tickets
        if body.self_service is not None:
            if body.self_service.enabled is not None:
                s.self_service_enabled = body.self_service.enabled
            if body.self_service.service_charge is not None:
                s.self_service_service_charge = body.self_service.service_charge
        s.updated_by = ctx.user_id
        bump(s)
        await session.flush()
        emit(ctx, session, "settings.changed", version=s.version)
        return 200, PRC.settings_out(ctx.branch_id, s)
    return await idempotent(request, session, ctx, body, run)


# ---------- hisobot ----------
def _window(date_from: date, date_to: date, timezone: str) -> tuple[datetime, datetime]:
    if timezone != TZ_NAME:
        raise E.bad("TIMEZONE_UNSUPPORTED", f"Hisobot filial vaqtida: timezone={TZ_NAME}", {"timezone": TZ_NAME})
    if date_to < date_from:
        raise E.bad("PERIOD_INVALID", "date_to date_from dan oldin bo'lmasin")
    if (date_to - date_from).days >= MAX_PERIOD_DAYS:
        raise E.bad("PERIOD_TOO_LONG", f"Davr {MAX_PERIOD_DAYS} kundan oshmasin")
    # Buyurtma/qaytarish vaqtlari server (filial) vaqtida naive saqlanadi
    return datetime.combine(date_from, time.min), datetime.combine(date_to + timedelta(days=1), time.min)


def _sale_active():
    """Storno qilingan sotuv (`cancel_sale`: admin panel, `/sales/{id}/cancel`, 1C CANCEL) hisobotga kirmaydi.

    `cancel_sale` bog'langan oshxona buyurtmasining moliyasini ham `CANCELLED` qiladi; eski yozuvlarda buyurtma
    `PAID` qolgan bo'lishi mumkin — shu sabab sotuv holati alohida tekshiriladi. Sotuvsiz to'langan buyurtma
    avvalgidek kiradi. Bekor qilingan sotuvda faol qaytarish bo'lmaydi (`cancel_sale` buni rad etadi)."""
    return ~select(Sale.id).where(Sale.id == KitchenOrder.sale_id, Sale.status == SaleStatus.CANCELLED).exists()


def _return_active():
    """Faqat faol qaytarish: bekor qilingan (`cancel_return`) qaytarish summa, qarz va komissiyaga qo'shilmaydi."""
    return ~select(SaleReturn.id).where(SaleReturn.id == KitchenOrderReturn.sale_return_id,
                                        SaleReturn.status == RETURN_STATUS_CANCELLED).exists()


@router.get("/reports/summary", summary="Restoran hisoboti (spec v2 U08)")
async def summary(
    date_from: date = Query(..., description="YYYY-MM-DD (filial vaqti)"),
    date_to: date = Query(..., description="YYYY-MM-DD, shu kun ham kiradi"),
    timezone: str = Query(TZ_NAME),
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """Davr = to'lov (settle) vaqti bo'yicha; qaytarishlar — qaytarish vaqti bo'yicha. `sales_total` = items_net +
    service_total (to'langan hisob); `refund_total` — pul bilan qaytarilgani, `returns_total` — qaytgan qiymat (qarzdan
    ayirilgani bilan). `debt_issued`/`debt_collected` — davrdagi oqim (qarzga sotuv / shu filial kassalariga qarz to'lovi),
    `outstanding_debt` — davr OXIRIDAGI qoldiq. Ikkalasi ham `debt_ledger` bo'yicha — faqat SHU filialning oshxona
    buyurtmalari (sotuv hujjati kesimida): boshqa filial yoki retail qarzi va undirishi qo'shilmaydi (R3).
    `waiter_commission` — settle'da tan olingan minus qaytarishlarda kamaygan. Hisoblar (kassa) alohida, NONCASH ga
    yig'ilmaydi; `received` — sotuv to'lovi + shu hisobga undirilgan oshxona qarzi (`debt_collected` alohida ham).
    Storno qilingan sotuv (`_sale_active`) va bekor qilingan qaytarish (`_return_active`) hech bir ko'rsatkichga kirmaydi."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("reports.read")
    start, end = _window(date_from, date_to, timezone)
    bid = ctx.branch_id
    orders = (await session.execute(select(KitchenOrder).where(
        KitchenOrder.branch_id == bid, KitchenOrder.workflow_version == 2, KitchenOrder.deleted_at.is_(None),
        KitchenOrder.financial_status == "PAID", KitchenOrder.paid_at >= start, KitchenOrder.paid_at < end,
        _sale_active()))).scalars().all()
    returns = (await session.execute(select(KitchenOrderReturn).where(
        KitchenOrderReturn.branch_id == bid, KitchenOrderReturn.sale_return_id.is_not(None), _return_active(),
        KitchenOrderReturn.created_at >= start, KitchenOrderReturn.created_at < end))).scalars().all()
    ret_orders = {}
    if returns:
        ret_orders = {o.id: o for o in (await session.execute(select(KitchenOrder).where(
            KitchenOrder.id.in_({r.order_id for r in returns})))).scalars().all()}

    sales_total = sum((q2(o.total_amount) for o in orders), ZERO)
    service_total = sum((q2(o.service_amount) for o in orders), ZERO)
    discount_total = sum((q2(o.discount_amount) for o in orders), ZERO)
    debt_issued = sum((q2(o.debt_amount) for o in orders), ZERO)
    commission_gross = sum((q2(o.commission_amount) for o in orders), ZERO)
    commission_back = sum((q2(r.commission_amount) for r in returns), ZERO)

    # Ofitsiantlar kesimi
    waiters: dict[Optional[int], dict] = defaultdict(lambda: {"orders": 0, "items_net": ZERO, "commission": ZERO, "name": None})
    for o in orders:
        w = waiters[o.waiter_id]
        w["orders"] += 1
        w["items_net"] += q2(o.total_amount) - q2(o.service_amount)
        w["commission"] += q2(o.commission_amount)
        w["name"] = w["name"] or o.waiter_name
    for r in returns:
        o = ret_orders.get(r.order_id)
        if o is not None and q2(r.commission_amount) > 0:
            w = waiters[o.waiter_id]
            w["commission"] -= q2(r.commission_amount)
            w["name"] = w["name"] or o.waiter_name

    # Hisoblar (kassa) — tushum va qaytarish alohida
    accounts: dict[tuple[Optional[int], str], dict] = {}
    names = {c.id: c.name for c in (await session.execute(select(Cashbox))).scalars().all()}

    def acc(cashbox_id, ptype) -> dict:
        key = (cashbox_id, ptype)
        if key not in accounts:
            label = L.UNKNOWN_ACCOUNT_LABEL if ptype == L.UNKNOWN_ACCOUNT else (names.get(cashbox_id) or ptype)
            accounts[key] = {"id": cashbox_id, "payment_type": ptype, "name": label,
                             "received": ZERO, "refunded": ZERO, "debt_collected": ZERO}
        return accounts[key]

    sale_ids = [o.sale_id for o in orders if o.sale_id]
    if sale_ids:
        for p in (await session.execute(select(Payment).where(Payment.sale_id.in_(sale_ids)))).scalars().all():
            ptype = str(getattr(p.payment_type, "value", p.payment_type))
            if ptype != "DEBT":
                acc(p.cashbox_id, ptype)["received"] += q2(p.amount)
    sr_ids = [r.sale_return_id for r in returns if r.sale_return_id]
    if sr_ids:
        for rp in (await session.execute(select(ReturnPayment).join(SaleReturn, SaleReturn.id == ReturnPayment.return_id)
                                         .where(ReturnPayment.return_id.in_(sr_ids),
                                                SaleReturn.status != RETURN_STATUS_CANCELLED))).scalars().all():
            ptype = str(getattr(rp.payment_type, "value", rp.payment_type))
            if ptype != "DEBT":
                acc(rp.cashbox_id, ptype)["refunded"] += q2(rp.amount)

    # Qarz (R3): faqat shu filialning oshxona buyurtmalari — sotuv hujjati kesimida (`debt_ledger`).
    # `debt_collected` — davrda shu hujjatlarga biriktirilgan undirishlar; `outstanding_debt` — davr oxiridagi qoldiq.
    debt_orders = (await session.execute(select(KitchenOrder.customer_id, KitchenOrder.sale_id).where(
        KitchenOrder.branch_id == bid, KitchenOrder.workflow_version == 2, KitchenOrder.debt_amount > 0,
        KitchenOrder.customer_id.is_not(None), KitchenOrder.sale_id.is_not(None), KitchenOrder.paid_at < end))).all()
    by_customer: dict[int, set[int]] = defaultdict(set)
    for cid, sid in debt_orders:
        by_customer[cid].add(sid)
    debt_collected = ZERO
    debt_collected_unattributed = ZERO      # B02: hisobi noma'lum (legacy) undirishlar — yashirilmaydi, CASH deb olinmaydi
    outstanding = ZERO
    for cid, sale_ids in by_customer.items():
        ledger = await L.load(session, cid, until=end)
        for sid in sale_ids:
            doc = ledger.for_sale(sid)
            if doc is None:
                continue
            outstanding += doc.outstanding
            for col in doc.collected_between(start, end):
                debt_collected += q2(col.amount)
                if col.unattributed:
                    debt_collected_unattributed += q2(col.amount)
                ptype, box_id = col.account()
                a = acc(box_id, ptype)
                a["received"] += q2(col.amount)
                a["debt_collected"] += q2(col.amount)

    # Xizmat rejimi kesimi (CR11): oddiy (ofitsiant/oshxona) va o'ziga xizmat hisoblari alohida — jami o'zgarmaydi
    modes: dict[str, dict] = {m: {"orders": 0, "sales_total": ZERO, "service_total": ZERO, "returns_total": ZERO}
                              for m in ("STANDARD", "SELF_SERVICE")}
    for o in orders:
        m = modes.setdefault(o.service_mode or "STANDARD", {"orders": 0, "sales_total": ZERO, "service_total": ZERO, "returns_total": ZERO})
        m["orders"] += 1
        m["sales_total"] += q2(o.total_amount)
        m["service_total"] += q2(o.service_amount)
    for r in returns:
        o = ret_orders.get(r.order_id)
        mode = (o.service_mode if o is not None else None) or "STANDARD"
        modes.setdefault(mode, {"orders": 0, "sales_total": ZERO, "service_total": ZERO, "returns_total": ZERO})
        modes[mode]["returns_total"] += q2(r.total_amount)

    # Tarkibli taomlar (CR10): asosiy taom soni va qiymati (tushum ichida — qayta qo'shilmaydi) hamda tarkib sarfi
    # (snapshot bo'yicha: to'langan miqdor × porsiya miqdori) — sarf sotuv sifatida qo'shilmaydi
    composites = await _composite_report(session, [o.id for o in orders])

    return {
        "branch_id": bid,
        "period": {"date_from": date_from.isoformat(), "date_to": date_to.isoformat(), "timezone": timezone},
        "settled_orders": len(orders),
        "items_net": money_str(sales_total - service_total), "service_total": money_str(service_total),
        "discount_total": money_str(discount_total), "sales_total": money_str(sales_total),
        "returns_total": money_str(sum((q2(r.total_amount) for r in returns), ZERO)),
        "refund_total": money_str(sum((q2(r.refunded) for r in returns), ZERO)),
        "service_refunded": money_str(sum((q2(r.service_amount) for r in returns), ZERO)),
        "debt_issued": money_str(debt_issued), "debt_reduced_by_returns": money_str(sum((q2(r.debt_reduced) for r in returns), ZERO)),
        "debt_collected": money_str(debt_collected), "debt_collected_unattributed": money_str(debt_collected_unattributed),
        "outstanding_debt": money_str(outstanding),
        "waiter_commission": money_str(commission_gross - commission_back),
        "waiters": [{"waiter_id": wid, "name": w["name"], "orders": w["orders"], "items_net": money_str(w["items_net"]),
                     "commission": money_str(w["commission"])}
                    for wid, w in sorted(waiters.items(), key=lambda kv: (kv[0] is None, kv[0] or 0))],
        "accounts": [{**a, "received": money_str(a["received"]), "refunded": money_str(a["refunded"]),
                      "debt_collected": money_str(a["debt_collected"])}
                     for a in sorted(accounts.values(), key=lambda a: (a["id"] is None, a["id"] or 0, a["payment_type"]))],
        "service_modes": [{"service_mode": k, "orders": v["orders"], "sales_total": money_str(v["sales_total"]),
                           "items_net": money_str(v["sales_total"] - v["service_total"]),
                           "service_total": money_str(v["service_total"]), "returns_total": money_str(v["returns_total"])}
                          for k, v in modes.items()],
        "composites": composites,
    }


async def _composite_report(session: AsyncSession, order_ids: list[int]) -> dict:
    from apps.kitchen.models import KitchenOrderItem
    from apps.kitchen.v2.models import KitchenOrderItemComponent

    empty = {"dishes": [], "components": []}
    if not order_ids:
        return empty
    items = (await session.execute(select(KitchenOrderItem).where(
        KitchenOrderItem.order_id.in_(order_ids), KitchenOrderItem.composition_version.is_not(None),
        KitchenOrderItem.settled_qty > 0))).scalars().all()
    if not items:
        return empty
    dishes: dict[int, dict] = {}
    for it in items:
        d = dishes.setdefault(it.product_id, {"product_id": it.product_id, "name": it.product_name, "quantity": ZERO, "gross_amount": ZERO})
        d["quantity"] += q3(it.settled_qty)
        d["gross_amount"] += q2(q3(it.settled_qty) * q2(it.price))
    settled = {it.id: q3(it.settled_qty) for it in items}
    comps: dict[int, dict] = {}
    for c in (await session.execute(select(KitchenOrderItemComponent).where(
            KitchenOrderItemComponent.item_id.in_(list(settled))))).scalars().all():
        row = comps.setdefault(c.product_id, {"product_id": c.product_id, "name": c.name, "unit": c.unit, "quantity": ZERO})
        row["quantity"] += q3(settled[c.item_id] * q3(c.quantity))
    return {
        "dishes": [{**d, "quantity": qty_str(d["quantity"]), "gross_amount": money_str(d["gross_amount"])}
                   for d in sorted(dishes.values(), key=lambda x: x["product_id"])],
        "components": [{**c, "quantity": qty_str(c["quantity"])} for c in sorted(comps.values(), key=lambda x: x["product_id"])],
    }


@router.get("/reports/top-products", summary="Oshxonada eng ko'p sotilgan taomlar")
async def top_products(
    date_from: date = Query(...), date_to: date = Query(...), timezone: str = Query(TZ_NAME),
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None), limit: int = Query(10, ge=1, le=100),
    sort: Literal["quantity", "amount"] = Query("quantity"),
):
    """Settle-date sales minus return-date returns; amount includes service and excludes discounts.

    Components are never separate sales. Snapshot units form separate groups to avoid adding kg to portions.
    A return of a prior-period sale can produce negative net quantity/amount in the requested period.
    Storno qilingan sotuv va bekor qilingan qaytarish kirmaydi (`_sale_active`, `_return_active`) — `summary` bilan bir xil.
    """
    from apps.kitchen.models import KitchenOrderItem

    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("reports.read")
    bid = ctx.require_branch()
    start, end = _window(date_from, date_to, timezone)
    scope = (KitchenOrder.branch_id == bid, KitchenOrder.workflow_version == 2,
             KitchenOrder.deleted_at.is_(None), KitchenOrder.financial_status == "PAID", _sale_active())
    sold = (await session.execute(select(KitchenOrderItem).join(
        KitchenOrder, KitchenOrder.id == KitchenOrderItem.order_id).where(
            *scope, KitchenOrder.paid_at >= start, KitchenOrder.paid_at < end,
            KitchenOrderItem.settled_qty > 0).order_by(KitchenOrderItem.id))).scalars().all()
    returns = (await session.execute(select(KitchenOrderReturn).join(
        KitchenOrder, KitchenOrder.id == KitchenOrderReturn.order_id).where(
            *scope, KitchenOrderReturn.branch_id == bid, KitchenOrderReturn.sale_return_id.is_not(None),
            # Bekor qilingan qaytarish hisobotdan chiqadi — `summary` bilan bir xil qoida
            _return_active(),
            KitchenOrderReturn.created_at >= start, KitchenOrderReturn.created_at < end))).scalars().all()
    # Read historical item names/units, not today's catalogue. Include prior-period refunded sales.
    return_order_ids = {r.order_id for r in returns}
    historical = []
    if return_order_ids:
        historical = (await session.execute(select(KitchenOrderItem).join(
            KitchenOrder, KitchenOrder.id == KitchenOrderItem.order_id).where(
                *scope, KitchenOrder.id.in_(return_order_ids)))).scalars().all()
    by_id = {i.id: i for i in historical}
    groups = {}

    def group(item):
        key = (item.product_id, item.unit)
        return groups.setdefault(key, {"product_id": item.product_id, "name": item.product_name,
                                      "unit": item.unit, "sold_quantity": ZERO, "returned_quantity": ZERO,
                                      "sold_amount": ZERO, "returned_amount": ZERO})

    for item in sold:
        g = group(item)
        g["sold_quantity"] += q3(item.settled_qty)
        g["sold_amount"] += q2(item.amount) + q2(item.service_amount)
    for ret in returns:
        for line in ret.items:
            item = by_id.get(line["item_id"])
            if item is None or item.order_id != ret.order_id:
                raise E.conflict("REPORT_SNAPSHOT_MISSING", "Qaytarishning tarixiy taom qatori topilmadi")
            g = group(item)
            g["returned_quantity"] += q3(line["quantity"])
            g["returned_amount"] += q2(line["amount"])
    for g in groups.values():
        g["net_quantity"] = g["sold_quantity"] - g["returned_quantity"]
        g["net_amount"] = g["sold_amount"] - g["returned_amount"]
    rows = sorted(groups.values(), key=lambda g: (
        -g["net_quantity" if sort == "quantity" else "net_amount"], g["product_id"], g["unit"] or ""))
    totals = {k: money_str(sum((g[k] for g in rows), ZERO))
              for k in ("sold_amount", "returned_amount", "net_amount")}
    output = []
    for g in rows[:limit]:
        output.append({k: (qty_str(v) if k.endswith("quantity") else money_str(v) if k.endswith("amount") else v)
                       for k, v in g.items()})
    return {"branch_id": bid, "period": {"date_from": date_from.isoformat(), "date_to": date_to.isoformat(),
                                        "timezone": timezone}, "sort": sort, "limit": limit,
            "total_products": len(rows), "totals": totals, "items": output}
