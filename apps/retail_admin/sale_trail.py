"""Sotuv sahifasidagi «Kirim izi» (egasining talabi 2026-12-18).

Sotilgan tovar qaysi kirimdan (partiyadan) chiqqani: kirim sanasi va hujjati, tannarx; tannarx boshqa valyutada
kelgan bo'lsa — asl narx va KIRIM kunidagi kurs, yonida SOTUV kunidagi kurs (kurslar tarixidan); qator foydasi.

Tannarxidan past sotish TAQIQLANGAN partiya (1C `STOCK` → `allow_below_cost: false`) belgilanadi; kassa bunday
sotuvni to'xtatadi, lekin oflayn / eski kassadan kelgan sotuv rad etilmaydi — shu yerda «tannarxidan past sotilgan»
bo'lib ko'rinadi (`breach`) va «Sotuvlar» ro'yxatida `sold_below_cost()` sharti bilan topiladi.

FAQAT O'QISH — sotuvga, omborga, kassa va 1C kontraktiga tegmaydi. Manba `stock_lot_moves` (partiya hisobi yoqilgan
kompaniyada yoziladi): izi yo'q sotuvda (partiya hisobi o'chiq yoki undan oldingi sotuv) `build` `None` qaytaradi va
sahifa avvalgidek chiziladi. Iz HUJJAT × TOVAR kesimida (qator kesimida emas): bir tovar chekda ikki marta bo'lsa
(ikki qator yoki qator + to'plam ichida) iz birinchi uchragan joyda bir marta ko'rsatiladi (`shared`).
"""
from __future__ import annotations

from decimal import Decimal
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from apps.currency import service as currency_service
from apps.customer import supplier_docs
from apps.product.models import Product
from apps.sale.models import Sale, SaleItem
from apps.warehouse import lots
from apps.warehouse.lot_models import StockLot, StockLotMove

PLACES = Decimal("0.0001")
#: Hujjat raqami yo'q partiyaning kelib chiqishi (`stock_lots.source`)
SOURCES = {"OPENING": "boshlang‘ich qoldiq", "RETURN": "qaytarishdan qaytgan", "ADJUSTMENT": "tuzatish"}


ROUNDING = Decimal("1")      # tortma qatorning butun so'mga yaxlitlashi «tannarxidan past» sanalmasin


def sold_below_cost():
    """SQL sharti (`Sale` ga): sotuv tannarxidan past sotish TAQIQLANGAN partiyadan olib, o'sha tovar qatorini
    partiya tannarxidan PAST sotgan. Belgi partiyaning HOZIRGI holatidan (taqiq keyin olib tashlansa sotuv ham
    ro'yxatdan chiqadi); to'plam ichidagi tovar tekshirilmaydi (o'z narxi yo'q)."""
    move, lot, item = aliased(StockLotMove), aliased(StockLot), aliased(SaleItem)
    return (select(move.id)
            .join(lot, lot.id == move.lot_id)
            .join(item, (item.sale_id == Sale.id) & (item.product_id == move.product_id))
            .where(move.document_id == Sale.external_id, move.document_type.in_(lots.SALE_TYPES), move.quantity < 0,
                   lot.allow_below_cost.is_(False), item.quantity > 0, item.deleted_at.is_(None),
                   (item.amount - item.discount) + ROUNDING < move.cost_price * item.quantity)
            .exists())


async def below_cost_ids(session: AsyncSession, sale_ids) -> set[int]:
    """Berilgan sotuvlardan taqiqlangan partiyani tannarxidan past sotganlari (ro'yxatdagi nishon uchun). Partiya
    hisobi o'chiq kompaniyada so'rov yuborilmaydi."""
    ids = [int(i) for i in sale_ids]
    if not ids or not await lots.enabled(session):
        return set()
    return set((await session.execute(select(Sale.id).where(Sale.id.in_(ids), sold_below_cost()))).scalars().all())


def line_money(item) -> tuple[Optional[Decimal], Optional[Decimal], Optional[Decimal]]:
    """Qatorning (bir dona tannarxi, foydasi, foyda ulushi %) — tannarx yozilmagan qatorda uchalasi `None`."""
    if item.cost_price is None:
        return None, None, None
    net = Decimal(item.amount or 0) - Decimal(item.discount or 0)
    profit = net - Decimal(item.cost_price) * Decimal(item.quantity or 0)
    margin = (profit / net * 100).quantize(Decimal("0.1")) if net > 0 else None
    return Decimal(item.cost_price), profit.quantize(Decimal("0.01")), margin


def _row(draw: dict, name: Optional[str], rates: dict, shared: bool, sold=()) -> dict:
    """`sold` — shu tovarning chekdagi qatorlari: (sof summa, miqdor); to'plam ichidagi tovarda bo'sh."""
    lot = draw["lot"]
    row = {"name": name, "quantity": draw["quantity"], "cost": draw["cost_price"], "lot": lot, "source": None,
           "cur": None, "fixed": False, "shared": shared, "locked": False, "breach": False}
    if lot is None:
        return row
    row["locked"] = lot.allow_below_cost is False
    row["breach"] = row["locked"] and any(net + ROUNDING < draw["cost_price"] * qty for net, qty in sold)
    row["source"] = lot.document_id or SOURCES.get(lot.source)
    # sotuvga yozilgan tannarx partiyaning HOZIRGI tannarxidan farq qilsa — partiya keyin tuzatilgan: asl narx × kurs
    # ko'rsatilmaydi (u yangi narxniki, bu sotuv eskisi bilan chiqqan)
    row["fixed"] = Decimal(lot.cost_price or 0).quantize(PLACES) != draw["cost_price"]
    if lot.cost_currency and lot.cost_cur is not None and not row["fixed"]:
        day = rates.get(lot.cost_currency)
        row["cur"] = {"amount": lot.cost_cur, "code": lot.cost_currency, "rate": lot.currency_rate, "sale_rate": day,
                      "sale_cost": (Decimal(lot.cost_cur) * day).quantize(Decimal("0.01")) if day else None}
    return row


async def build(session: AsyncSession, sale) -> Optional[dict]:
    """Sotuv sahifasi uchun: `{"at", "items": {sale_item.id: {rows, above, cost, profit, margin}}, "rest": [rows]}`."""
    trail = await lots.document_trail(session, sale.external_id)
    if not trail:
        return None
    at = sale.sold_at or sale.created_at
    rates: dict = {}
    if any(d["lot"] is not None and d["lot"].cost_currency for draws in trail.values() for d in draws):
        rates = {r.currency: r.rate for r in await currency_service.current_rates(session, sale.branch_id, at=at)}

    def inside(item) -> list[tuple[int, str]]:             # to'plam ichidagi tovarlar (sotuv paytidagi suratdan)
        parts = (item.bundle or {}).get("items") if isinstance(item.bundle, dict) else None
        return [(int(b["product_id"]), b.get("name") or f"Tovar #{b['product_id']}")
                for b in parts or [] if isinstance(b, dict) and str(b.get("product_id") or "").isdigit()]

    seen: dict[int, int] = {}                              # tovar chekda necha joyda uchraydi
    sold: dict[int, list] = {}                             # tovar → chekdagi qatorlari: (sof summa, miqdor)
    for item in sale.items:
        for pid in [item.product_id, *(pid for pid, _name in inside(item))]:
            seen[pid] = seen.get(pid, 0) + 1
        if Decimal(item.quantity or 0) > 0:
            sold.setdefault(item.product_id, []).append(
                (Decimal(item.amount or 0) - Decimal(item.discount or 0), Decimal(item.quantity)))
    shown: set[int] = set()
    items: dict[int, dict] = {}
    for item in sale.items:
        rows: list[dict] = []
        above = False
        for pid, name in [(item.product_id, None), *inside(item)]:
            if pid not in trail:
                continue
            if pid in shown:
                above = above or name is None
                continue
            shown.add(pid)
            rows += [_row(draw, name, rates, seen[pid] > 1, sold.get(pid, ()) if name is None else ())
                     for draw in trail[pid]]
        cost, profit, margin = line_money(item)
        items[item.id] = {"rows": rows, "above": above, "cost": cost, "profit": profit, "margin": margin}
    rest: list[dict] = []
    left = [pid for pid in trail if pid not in shown]      # chekda qatori qolmagan tovar (bo'lmasligi kerak — yo'qolmasin)
    if left:
        names = dict((await session.execute(select(Product.id, Product.name).where(Product.id.in_(left)))).all())
        for pid in left:
            rest += [_row(draw, names.get(pid) or f"Tovar #{pid}", rates, False) for draw in trail[pid]]
    # Kirim kimdan kelgani (1C kirimi ta'minotchi bilan kelgan bo'lsa — `supplier_documents`): bitta so'rov
    drawn = [row for entry in items.values() for row in entry["rows"]] + rest
    suppliers = await supplier_docs.names_of_receipts(
        session, {row["lot"].document_id for row in drawn if row["lot"] is not None and row["lot"].document_id})
    for row in drawn:
        row["supplier"] = suppliers.get(row["lot"].document_id) if row["lot"] is not None else None
    return {"at": at, "items": items, "rest": rest}
