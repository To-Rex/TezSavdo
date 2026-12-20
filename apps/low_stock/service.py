"""«Tugayotgan» tovarlar: filial omborlaridagi qoldiq chegaradan oshmagan (≤) tovarlar.

Chegara: tovarning o'z minimal qoldig'i (`products.min_stock`), bo'lmasa filialning umumiy chegarasi
(`low_stock` filial sozlamasi: dona va tarozi/kg tovarlar uchun alohida, sukut 5 va 2). Qoldiq — filialning
asosiy omborida (bo'lmasa filialning hamma omborida) yoki so'ralgan omborda. Faqat faol, o'chirilmagan va shu
omborlarda qoldiq yozuvi bor (ya'ni shu yerda yuradigan) tovarlar. Har tovarga so'nggi `days` kundagi sotuv,
kunlik o'rtacha va «necha kunga yetadi». Hech narsa yozilmaydi — faqat o'qish (chegaralar alohida saqlanadi).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.branch.models import Branch
from apps.branch_setting.models import BranchSetting
from apps.branch_setting.routes import LOW_STOCK_DEFAULT, normalize_low_stock
from apps.product.models import Category, Price, Product, ProductBarcode
from apps.warehouse.models import MovementType, Stock, StockMovement, Warehouse

SETTING_KEY = "low_stock"
SCOPES = ("low", "out", "all")
MAX_DAYS = 365


@dataclass
class Thresholds:
    piece: float = float(LOW_STOCK_DEFAULT["piece"])
    weight: float = float(LOW_STOCK_DEFAULT["weight"])
    version: int = 0
    updated_by: Optional[str] = None
    updated_at: Optional[datetime] = None

    def for_product(self, is_weighted: bool) -> float:
        return self.weight if is_weighted else self.piece


@dataclass
class LowStockResult:
    branch_id: int
    branch_name: str
    warehouses: list[dict]
    warehouse_ids: list[int]
    thresholds: Thresholds
    days: int
    scope: str
    only_selling: bool
    items: list[dict] = field(default_factory=list)
    counts: dict = field(default_factory=dict)
    generated_at: datetime = field(default_factory=datetime.now)


async def load_thresholds(session: AsyncSession, branch_id: int) -> Thresholds:
    row = (await session.execute(
        select(BranchSetting).where(BranchSetting.branch_id == branch_id, BranchSetting.key == SETTING_KEY,
                                    BranchSetting.deleted_at.is_(None))
        .order_by(BranchSetting.version.desc()).limit(1)
    )).scalar_one_or_none()
    if row is None:
        return Thresholds()
    try:
        value = normalize_low_stock(json.loads(row.value))
    except Exception:  # buzilgan yozuv — sukut
        return Thresholds(version=row.version)
    return Thresholds(piece=float(value["piece"]), weight=float(value["weight"]), version=row.version,
                      updated_by=row.uploaded_by_name, updated_at=row.created_at)


async def save_thresholds(session: AsyncSession, branch_id: int, value: dict, user, note: Optional[str] = None) -> BranchSetting:
    """Yangi versiya (eskilari qoladi) — `branch_settings`, kalit `low_stock`. Chaqiruvchi commit qiladi."""
    value = normalize_low_stock(value)
    last = (await session.execute(
        select(func.max(BranchSetting.version)).where(BranchSetting.branch_id == branch_id, BranchSetting.key == SETTING_KEY)
    )).scalar() or 0
    row = BranchSetting(
        branch_id=branch_id, key=SETTING_KEY, version=int(last) + 1,
        value=json.dumps(value, ensure_ascii=False, separators=(",", ":")),
        uploaded_by=getattr(user, "id", None),
        uploaded_by_name=(getattr(user, "username", None) or None),
        note=note or None, created_at=datetime.now(),
    )
    session.add(row)
    return row


async def branch_warehouses(session: AsyncSession, branch_id: int) -> list[Warehouse]:
    return (await session.execute(
        select(Warehouse).where(Warehouse.branch_id == branch_id, Warehouse.deleted_at.is_(None))
        .order_by(Warehouse.is_main.desc(), Warehouse.name)
    )).scalars().all()


def scope_warehouse_ids(warehouses: list[Warehouse], warehouse_id: Optional[int]) -> list[int]:
    """So'ralgan ombor (filialniki bo'lsa), bo'lmasa asosiy ombor, u ham bo'lmasa filialning hamma ombori."""
    ids = [w.id for w in warehouses]
    if warehouse_id is not None:
        return [warehouse_id] if warehouse_id in ids else []
    main = [w.id for w in warehouses if w.is_main]
    return main or ids


def _f(v) -> Optional[float]:
    if v is None:
        return None
    return round(float(v), 3)


async def compute(session: AsyncSession, branch: Branch, *, warehouse_id: Optional[int] = None, scope: str = "low",
                  only_selling: bool = False, days: int = 30, q: str = "", limit: Optional[int] = None) -> LowStockResult:
    days = max(1, min(int(days or 30), MAX_DAYS))
    scope = scope if scope in SCOPES else "low"
    whs = await branch_warehouses(session, branch.id)
    wh_ids = scope_warehouse_ids(whs, warehouse_id)
    th = await load_thresholds(session, branch.id)
    result = LowStockResult(
        branch_id=branch.id, branch_name=branch.name,
        warehouses=[{"id": w.id, "name": w.name, "external_id": w.external_id, "is_main": bool(w.is_main)} for w in whs],
        warehouse_ids=wh_ids, thresholds=th, days=days, scope=scope, only_selling=only_selling,
    )
    if not wh_ids:
        result.counts = {"low": 0, "out": 0, "shown": 0, "selling": 0}
        return result

    stock = (select(Stock.product_id.label("pid"), func.sum(Stock.quantity).label("qty"))
             .where(Stock.warehouse_id.in_(wh_ids), Stock.deleted_at.is_(None))
             .group_by(Stock.product_id).subquery())
    since = datetime.now() - timedelta(days=days)
    sold = (select(StockMovement.product_id.label("pid"),
                   func.sum(-StockMovement.quantity).label("sold"),
                   func.max(StockMovement.created_at).label("last_sold"))
            .where(StockMovement.movement_type == MovementType.SALE, StockMovement.warehouse_id.in_(wh_ids),
                   StockMovement.deleted_at.is_(None), StockMovement.created_at >= since)
            .group_by(StockMovement.product_id).subquery())
    threshold = func.coalesce(Product.min_stock,
                              case((Product.is_weighted.is_(True), th.weight), else_=th.piece))
    cid = branch.company_id
    query = (select(Product.id, Product.external_id, Product.name, Product.unit, Product.is_weighted, Product.min_stock,
                    Product.category_id, stock.c.qty, sold.c.sold, sold.c.last_sold, threshold.label("threshold"))
             .join(stock, stock.c.pid == Product.id)
             .outerjoin(sold, sold.c.pid == Product.id)
             .where(Product.deleted_at.is_(None), Product.is_active.is_(True)))
    if cid is not None:
        query = query.where(or_(Product.company_id == cid, Product.company_id.is_(None)))
    if scope == "low":
        query = query.where(stock.c.qty <= threshold)
    elif scope == "out":
        query = query.where(stock.c.qty <= 0)
    if only_selling:
        query = query.where(sold.c.sold > 0)
    text = (q or "").strip()
    if text:
        like = f"%{text}%"
        bc_match = select(ProductBarcode.product_id).where(ProductBarcode.barcode.ilike(like))
        query = query.where(or_(Product.name.ilike(like), Product.external_id.ilike(like), Product.id.in_(bc_match)))
    rows = (await session.execute(query)).all()

    ids = [r.id for r in rows]
    barcodes: dict[int, str] = {}
    prices: dict[int, Decimal] = {}
    categories: dict[int, str] = {}
    if ids:
        for pid, bc in (await session.execute(
            select(ProductBarcode.product_id, ProductBarcode.barcode).where(ProductBarcode.product_id.in_(ids))
            .order_by(ProductBarcode.product_id, ProductBarcode.id)
        )).all():
            barcodes.setdefault(pid, bc)
        # narx: filial narxi > kompaniya narxi > umumiy narx
        rank = case((Price.branch_id == branch.id, 0), (and_(Price.branch_id.is_(None), Price.company_id.isnot(None)), 1),
                    else_=2)
        for pid, price, _r in (await session.execute(
            select(Price.product_id, Price.price, rank)
            .where(Price.product_id.in_(ids), or_(Price.branch_id == branch.id, Price.branch_id.is_(None)))
            .order_by(Price.product_id, rank)
        )).all():
            prices.setdefault(pid, price)
        cat_ids = {r.category_id for r in rows if r.category_id}
        if cat_ids:
            categories = dict((await session.execute(select(Category.id, Category.name).where(Category.id.in_(cat_ids)))).all())

    items = []
    for r in rows:
        qty = float(r.qty or 0)
        thr = float(r.threshold or 0)
        sold_qty = float(r.sold or 0)
        avg = sold_qty / days if sold_qty > 0 else 0.0
        days_left = 0.0 if qty <= 0 else (round(qty / avg, 1) if avg > 0 else None)
        price = prices.get(r.id)
        items.append({
            "product_id": r.id, "external_id": r.external_id, "name": r.name, "unit": r.unit or "",
            "is_weighted": bool(r.is_weighted), "barcode": barcodes.get(r.id), "category": categories.get(r.category_id),
            "quantity": round(qty, 3), "threshold": round(thr, 3),
            "threshold_source": "product" if r.min_stock is not None else "default",
            "min_stock": _f(r.min_stock), "status": "out" if qty <= 0 else ("low" if qty <= thr else "ok"),
            "sold": round(sold_qty, 3), "avg_daily": round(avg, 3), "days_left": days_left,
            "last_sold_at": r.last_sold, "price": _f(price),
            "value": round(qty * float(price), 2) if price is not None and qty > 0 else None,
        })
    # tugaganlar birinchi, keyin chegaraga nisbatan eng kam qolganlar, keyin nomi
    items.sort(key=lambda it: (it["status"] != "out", it["status"] == "ok",
                               (it["quantity"] / it["threshold"]) if it["threshold"] > 0 else 0.0, it["name"].lower()))
    result.counts = {
        "low": sum(1 for it in items if it["status"] in ("low", "out")),
        "out": sum(1 for it in items if it["status"] == "out"),
        "selling": sum(1 for it in items if it["sold"] > 0),
        "shown": len(items),
    }
    if limit:
        items = items[:limit]
    result.items = items
    return result
