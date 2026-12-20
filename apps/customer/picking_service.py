"""Yig'uvchi (PICKER) oqimi — mijoz (mobil) buyurtmasini do'konda yig'ish.

Buyurtma: NEW → **PICKING** (yig'uvchi oldi; bitta buyurtma bitta yig'uvchida — atomar UPDATE) →
**PICKED** (hamma qator belgilandi, tayyor) → ACCEPTED (kassir qabul qiladi: sotuv + qarz **yig'ilgan**
miqdor va o'rniga olingan tovarlar bilan) → READY → COURIER → DELIVERED. Bekor: NEW/PICKING/PICKED da.

Qator (`customer_order_items.pick_status`): PENDING → FOUND (to'liq) | PARTIAL (qisman) | MISSING (yo'q) |
SUBSTITUTED (o'rniga boshqa tovar — kodi, nomi, katalog narxi). Skaner: shtrix-kod → qator → miqdor +1.
Yig'ilgan jami (`picked_total`) tayyor bo'lganda `total_amount` ga yoziladi — mijoz haqiqiy summani ko'radi.

Hamma yozuv markaziy bazada (`customer_orders`), tovar ma'lumoti (shtrix-kod, rasm, narx) — kompaniya
bazasidan. Hodisa: jonli kanalga `customer_order` (kassa/yig'uvchi ilovasi yangilaydi); magazin sotuv
yo'li o'zgarmaydi — qabul avvalgidek `create_sale_idempotent`.
"""
from __future__ import annotations

from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Iterable, Optional

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from apps.customer import promo_pricing
from apps.customer.catalog_service import effective_prices_detailed
from apps.customer.control_models import CustomerAccount, CustomerOrder, CustomerOrderItem
from apps.product import images as product_images
from apps.product.models import Product, ProductBarcode
from apps.user.models import User

PICK_STATUSES = ("PENDING", "FOUND", "PARTIAL", "MISSING", "SUBSTITUTED")
PICK_LABELS = {"PENDING": "kutilmoqda", "FOUND": "topildi", "PARTIAL": "qisman", "MISSING": "yo'q", "SUBSTITUTED": "o'rniga"}
PICK_ROLES = {"SUPERADMIN", "ADMIN", "MANAGER", "CASHIER", "SALESMAN", "PICKER"}
MANAGE_ROLES = {"SUPERADMIN", "ADMIN", "MANAGER"}
ACTIVE_STATUSES = ("NEW", "PICKING")
_TWO = Decimal("0.01")
_THREE = Decimal("0.001")


def _q2(v) -> Decimal:
    return Decimal(str(v or 0)).quantize(_TWO, rounding=ROUND_HALF_UP)


def _q3(v) -> Decimal:
    return Decimal(str(v or 0)).quantize(_THREE, rounding=ROUND_HALF_UP)


def role_of(user: User) -> str:
    return str(getattr(user.user_type, "value", user.user_type) or "")


def require_picker(user: User) -> None:
    if role_of(user) not in PICK_ROLES:
        raise HTTPException(status_code=403, detail="Bu amal yig'uvchi (PICKER), kassir yoki menejer uchun")


def display_name(user: Optional[User]) -> Optional[str]:
    if user is None:
        return None
    full = " ".join(p for p in (getattr(user, "first_name", None), getattr(user, "last_name", None)) if p).strip()
    return full or getattr(user, "username", None) or None


def in_branch(user: User, order: CustomerOrder) -> bool:
    """Yig'uvchi o'z filiali buyurtmalarini oladi; filialsiz xodim yoki filialsiz buyurtma — hammasi."""
    own = getattr(user, "branch_id", None)
    return own is None or order.branch_id is None or order.branch_id == own


def is_owner(user: User, order: CustomerOrder) -> bool:
    return order.picker_id == user.id or role_of(user) in MANAGE_ROLES


async def order_in_scope(control: AsyncSession, order_id: int, tid: Optional[int], user: User) -> CustomerOrder:
    order = await control.get(CustomerOrder, order_id)
    if order is None or (tid is not None and order.tenant_id != tid) or not in_branch(user, order):
        raise HTTPException(status_code=404, detail="Buyurtma topilmadi")
    return order


async def items_of(control: AsyncSession, order_id: int) -> list[CustomerOrderItem]:
    return list((await control.execute(
        select(CustomerOrderItem).where(CustomerOrderItem.order_id == order_id).order_by(CustomerOrderItem.id)
    )).scalars().all())


# ---------- tovar ma'lumoti (kompaniya bazasi) ----------
async def product_info(ts: AsyncSession, tid: int, branch_id: Optional[int], items: Iterable[CustomerOrderItem]) -> dict[str, dict]:
    """external_id → {product_id, name, barcodes, image_url, thumb_url, price} — buyurtma va o'rniga olingan tovarlar uchun."""
    codes = set()
    for it in items:
        if it.product_external_id:
            codes.add(it.product_external_id)
        if it.substitute_external_id:
            codes.add(it.substitute_external_id)
    if not codes:
        return {}
    products = (await ts.execute(select(Product).where(Product.external_id.in_(codes), Product.deleted_at.is_(None)))).scalars().all()
    if not products:
        return {}
    ids = [p.id for p in products]
    barcodes: dict[int, list[str]] = {}
    for pid, code in (await ts.execute(select(ProductBarcode.product_id, ProductBarcode.barcode).where(ProductBarcode.product_id.in_(ids)))).all():
        barcodes.setdefault(pid, []).append(code)
    prices = {pid: o.price for pid, o in (await offers_of(ts, tid, branch_id, ids)).items()}   # mijoz narxi (aksiya bilan)
    out: dict[str, dict] = {}
    for p in products:
        large, thumb = product_images.image_urls(tid, p.id, getattr(p, "image_updated_at", None))
        out[p.external_id] = {
            "product_id": p.id, "name": p.name, "barcodes": barcodes.get(p.id, []), "unit": getattr(p, "unit", None),
            "image_url": large, "thumb_url": thumb, "price": float(prices[p.id]) if p.id in prices else None,
        }
    return out


async def product_by_barcode(ts: AsyncSession, tid: int, branch_id: Optional[int], barcode: str) -> Optional[dict]:
    code = (barcode or "").strip()
    if not code:
        return None
    row = (await ts.execute(
        select(Product).join(ProductBarcode, ProductBarcode.product_id == Product.id)
        .where(ProductBarcode.barcode == code, Product.deleted_at.is_(None))
    )).scalars().first()
    if row is None:
        return None
    prices = {pid: o.price for pid, o in (await offers_of(ts, tid, branch_id, [row.id])).items()}
    large, thumb = product_images.image_urls(tid, row.id, getattr(row, "image_updated_at", None))
    return {"product_id": row.id, "external_id": row.external_id, "name": row.name, "price": float(prices[row.id]) if row.id in prices else None,
            "is_active": bool(row.is_active), "image_url": large, "thumb_url": thumb}


async def search_products(ts: AsyncSession, tid: int, branch_id: Optional[int], q: str, limit: int = 20) -> list[dict]:
    """O'rniga tovar tanlash uchun qidiruv: nom yoki shtrix-kod; faqat narxi bor faol tovarlar."""
    text_q = (q or "").strip()
    if len(text_q) < 2:
        return []
    by_code = (await ts.execute(select(ProductBarcode.product_id).where(ProductBarcode.barcode == text_q))).scalars().all()
    stmt = select(Product).where(Product.deleted_at.is_(None), Product.is_active.is_(True),
                                 Product.is_bundle.is_(False))
    if by_code:
        stmt = stmt.where(Product.id.in_(by_code))
    else:
        stmt = stmt.where(Product.name.ilike(f"%{text_q}%"))
    rows = (await ts.execute(stmt.order_by(Product.name).limit(limit * 3))).scalars().all()
    prices = {pid: o.price for pid, o in (await offers_of(ts, tid, branch_id, [p.id for p in rows])).items()}
    out = []
    for p in rows:
        if p.id not in prices or not p.external_id:
            continue
        large, thumb = product_images.image_urls(tid, p.id, getattr(p, "image_updated_at", None))
        out.append({"product_id": p.id, "external_id": p.external_id, "name": p.name, "price": float(prices[p.id]), "thumb_url": thumb})
        if len(out) >= limit:
            break
    return out


async def offers_of(ts: AsyncSession, tid: int, branch_id: Optional[int], product_ids) -> dict[int, "promo_pricing.Offer"]:
    """Tovarlar uchun mijozga ko'rinadigan narx (aksiya bilan) — katalog/buyurtma bilan bir xil hisob."""
    detailed = await effective_prices_detailed(ts, tid, branch_id)
    base = {pid: detailed[pid] for pid in product_ids if pid in detailed}
    return (await promo_pricing.offers_for(ts, tid, branch_id, base))[0]


# ---------- hisob ----------
def effective_line(item: CustomerOrderItem) -> Optional[dict]:
    """Qatorning sotuvga/hisobga kiradigan ko'rinishi. MISSING — None (hisobga kirmaydi)."""
    st = item.pick_status or "PENDING"
    if st == "MISSING":
        return None
    if st == "SUBSTITUTED":
        qty = _q3(item.picked_quantity if item.picked_quantity is not None else item.quantity)
        price = _q2(item.substitute_price or 0)
        if qty <= 0 or not item.substitute_external_id:
            return None
        return {"product_external_id": item.substitute_external_id, "name": item.substitute_name or "", "quantity": qty,
                "price": price, "amount": _q2(qty * price), "substitute": True,
                "old_price": getattr(item, "substitute_old_price", None), "promotion_id": getattr(item, "substitute_promotion_id", None),
                "promotion_name": getattr(item, "substitute_promotion_name", None)}
    qty = _q3(item.quantity if st == "PENDING" or item.picked_quantity is None else item.picked_quantity)
    if qty <= 0:
        return None
    price = _q2(item.price)
    return {"product_external_id": item.product_external_id, "name": item.name, "quantity": qty, "price": price,
            "amount": _q2(qty * price), "substitute": False, "old_price": getattr(item, "old_price", None),
            "promotion_id": getattr(item, "promotion_id", None), "promotion_name": getattr(item, "promotion_name", None)}


def effective_lines(items: Iterable[CustomerOrderItem]) -> list[dict]:
    return [line for line in (effective_line(it) for it in items) if line is not None]


def recompute(order: CustomerOrder, items: Iterable[CustomerOrderItem]) -> Decimal:
    total = sum((line["amount"] for line in effective_lines(items)), Decimal("0"))
    order.picked_total = _q2(total)
    return order.picked_total


# ---------- javoblar ----------
def item_out(item: CustomerOrderItem, info: Optional[dict] = None) -> dict:
    info = info or {}
    p = info.get(item.product_external_id or "", {})
    sub = None
    if item.substitute_external_id:
        sp = info.get(item.substitute_external_id, {})
        sub = {"product_external_id": item.substitute_external_id, "name": item.substitute_name or sp.get("name"),
               "price": float(item.substitute_price) if item.substitute_price is not None else sp.get("price"),
               "thumb_url": sp.get("thumb_url")}
    line = effective_line(item)
    return {
        "id": item.id, "product_external_id": item.product_external_id, "name": item.name,
        "quantity": float(item.quantity), "price": float(item.price), "amount": float(item.amount),
        "pick_status": item.pick_status or "PENDING",
        "picked_quantity": float(item.picked_quantity) if item.picked_quantity is not None else None,
        "effective_amount": float(line["amount"]) if line else 0.0,
        "substitute": sub, "pick_note": item.pick_note,
        "product_id": p.get("product_id"), "barcodes": p.get("barcodes", []), "unit": p.get("unit"),
        "image_url": p.get("image_url"), "thumb_url": p.get("thumb_url"),
    }


def customer_item_out(item: CustomerOrderItem) -> dict:
    """Mijoz ilovasi uchun qator: buyurtma + yig'ish natijasi (ichki id/rasm manzilisiz)."""
    sub = None
    if item.substitute_external_id:
        sub = {"product_external_id": item.substitute_external_id, "name": item.substitute_name,
               "price": float(item.substitute_price) if item.substitute_price is not None else None}
    line = effective_line(item)
    return {
        "product_external_id": item.product_external_id, "name": item.name, "quantity": float(item.quantity),
        "price": float(item.price), "amount": float(item.amount), "pick_status": item.pick_status or "PENDING",
        "picked_quantity": float(item.picked_quantity) if item.picked_quantity is not None else None,
        "effective_amount": float(line["amount"]) if line else 0.0, "substitute": sub, "pick_note": item.pick_note,
    }


def order_out(order: CustomerOrder, items: Optional[list[CustomerOrderItem]] = None, info: Optional[dict] = None,
              account: Optional[CustomerAccount] = None, *, with_items: bool = True) -> dict:
    out = {
        "id": order.id, "tenant_id": order.tenant_id, "branch_id": order.branch_id, "status": order.status,
        "total_amount": float(order.total_amount), "picked_total": float(order.picked_total) if order.picked_total is not None else None,
        "ordered_total": float(sum((Decimal(i.amount) for i in (items or [])), Decimal("0"))) if items is not None else None,
        "note": order.note, "address": order.address, "pick_note": order.pick_note,
        "picker_id": order.picker_id, "picker_name": order.picker_name,
        "picking_started_at": order.picking_started_at.isoformat() if order.picking_started_at else None,
        "picked_at": order.picked_at.isoformat() if order.picked_at else None,
        "created_at": order.created_at.isoformat() if order.created_at else None,
        "customer": {"phone": account.phone, "name": account.name} if account else None,
        "items_count": len(items) if items is not None else None,
    }
    if with_items and items is not None:
        out["items"] = [item_out(it, info) for it in items]
        out["pending_count"] = sum(1 for it in items if (it.pick_status or "PENDING") == "PENDING")
    return out


# ---------- amallar ----------
async def claim(control: AsyncSession, order: CustomerOrder, user: User) -> CustomerOrder:
    """Buyurtmani olish — atomar: faqat NEW va yig'uvchisiz bo'lsa. Yutqazgan 409."""
    if order.status == "PICKING" and order.picker_id == user.id:
        return order
    res = await control.execute(
        update(CustomerOrder).where(CustomerOrder.id == order.id, CustomerOrder.status == "NEW", CustomerOrder.picker_id.is_(None))
        .values(status="PICKING", picker_id=user.id, picker_name=display_name(user), picking_started_at=datetime.now())
        .returning(CustomerOrder.id)
    )
    if res.scalar_one_or_none() is None:
        await control.refresh(order)
        if order.status == "PICKING":
            raise HTTPException(status_code=409, detail=f"Buyurtmani boshqa yig'uvchi olgan: {order.picker_name or order.picker_id}")
        raise HTTPException(status_code=400, detail=f"Buyurtma holati {order.status} — olish mumkin emas")
    await control.refresh(order)
    return order


async def release(control: AsyncSession, order: CustomerOrder, user: User, *, force: bool = False) -> CustomerOrder:
    """Yig'uvchi (yoki menejer) buyurtmani navbatga qaytaradi: PICKING → NEW, qator belgilari tozalanadi."""
    if order.status != "PICKING":
        raise HTTPException(status_code=400, detail=f"Buyurtma yig'ilmayapti ({order.status})")
    if not force and not is_owner(user, order):
        raise HTTPException(status_code=403, detail="Bu buyurtma boshqa yig'uvchida")
    items = await items_of(control, order.id)
    for it in items:
        it.pick_status, it.picked_quantity, it.pick_note = "PENDING", None, None
        it.substitute_external_id = it.substitute_name = it.substitute_price = None
        it.substitute_old_price = it.substitute_promotion_id = it.substitute_promotion_name = None
    order.status, order.picker_id, order.picker_name, order.picking_started_at = "NEW", None, None, None
    order.picked_total, order.pick_note = None, None
    return order


def _ensure_picking(order: CustomerOrder, user: User) -> None:
    if order.status != "PICKING":
        raise HTTPException(status_code=400, detail=f"Avval buyurtmani oling (holat {order.status})")
    if not is_owner(user, order):
        raise HTTPException(status_code=403, detail=f"Bu buyurtma boshqa yig'uvchida: {order.picker_name or order.picker_id}")


async def set_item(control: AsyncSession, ts: AsyncSession, order: CustomerOrder, item: CustomerOrderItem, user: User, *,
                   status: str, picked_quantity: Optional[Decimal] = None, substitute_external_id: Optional[str] = None,
                   note: Optional[str] = None) -> CustomerOrderItem:
    """Qatorni belgilash. FOUND: miqdor = buyurtmadagi (kamroq bersa PARTIAL); PARTIAL: 0 < q < buyurtma; MISSING: 0;
    SUBSTITUTED: o'rniga tovar kodi shart — narx kompaniya katalogidan; PENDING — bekor (qayta)."""
    _ensure_picking(order, user)
    if item.order_id != order.id:
        raise HTTPException(status_code=404, detail="Qator bu buyurtmada yo'q")
    if status not in PICK_STATUSES:
        raise HTTPException(status_code=400, detail="Holat: FOUND | PARTIAL | MISSING | SUBSTITUTED | PENDING")
    ordered = _q3(item.quantity)
    qty = _q3(picked_quantity) if picked_quantity is not None else None
    item.substitute_external_id = item.substitute_name = item.substitute_price = None
    item.substitute_old_price = item.substitute_promotion_id = item.substitute_promotion_name = None
    if status == "PENDING":
        item.pick_status, item.picked_quantity = "PENDING", None
    elif status == "MISSING":
        item.pick_status, item.picked_quantity = "MISSING", Decimal("0")
    elif status in ("FOUND", "PARTIAL"):
        qty = ordered if qty is None else qty
        if qty <= 0:
            raise HTTPException(status_code=400, detail="Miqdor 0 dan katta bo'lsin (yo'q bo'lsa — MISSING)")
        if qty > ordered:
            raise HTTPException(status_code=400, detail=f"Buyurtmadagidan ko'p ({ordered}) yig'ib bo'lmaydi — ortig'ini o'rniga tovar sifatida qo'shing")
        item.picked_quantity = qty
        item.pick_status = "FOUND" if qty == ordered else "PARTIAL"
    else:  # SUBSTITUTED
        code = (substitute_external_id or "").strip()
        if not code:
            raise HTTPException(status_code=400, detail="O'rniga tovar kodi (substitute_external_id) shart")
        prod = (await ts.execute(select(Product).where(Product.external_id == code, Product.deleted_at.is_(None), Product.is_active.is_(True)))).scalars().first()
        offer = (await offers_of(ts, order.tenant_id, order.branch_id, [prod.id])).get(prod.id) if prod is not None else None
        if prod is None or offer is None:
            raise HTTPException(status_code=400, detail=f"O'rniga tovar katalogda topilmadi yoki narxsiz: {code}")
        qty = ordered if qty is None else qty
        if qty <= 0:
            raise HTTPException(status_code=400, detail="O'rniga tovar miqdori 0 dan katta bo'lsin")
        item.pick_status, item.picked_quantity = "SUBSTITUTED", qty
        # Narx mijoz katalogidagi kabi (aksiya bo'lsa — chegirmali; qabulda sotuvga aksiya bilan o'tadi)
        item.substitute_external_id, item.substitute_name, item.substitute_price = prod.external_id, prod.name, _q2(offer.price)
        if offer.discounted:
            item.substitute_old_price, item.substitute_promotion_id, item.substitute_promotion_name = (
                _q2(offer.old_price), offer.promotion_id, offer.promotion_name)
    item.pick_note = (note or "").strip()[:300] or None
    recompute(order, await items_of(control, order.id))
    return item


async def scan(control: AsyncSession, ts: AsyncSession, order: CustomerOrder, user: User, barcode: str, quantity: Decimal = Decimal("1")) -> dict:
    """Shtrix-kod skaneri: kod → buyurtma qatori → yig'ilgan miqdor +quantity (buyurtmadan oshmaydi).
    Buyurtmada yo'q tovar — 404 (javobda tovar ma'lumoti: o'rniga qo'shish uchun)."""
    _ensure_picking(order, user)
    prod = await product_by_barcode(ts, order.tenant_id, order.branch_id, barcode)
    if prod is None:
        raise HTTPException(status_code=404, detail=f"Shtrix-kod topilmadi: {barcode}")
    items = await items_of(control, order.id)
    item = next((it for it in items if it.product_external_id == prod["external_id"] and (it.pick_status or "PENDING") in ("PENDING", "PARTIAL", "FOUND")), None)
    if item is None:
        raise HTTPException(status_code=404, detail={"code": "ITEM_NOT_IN_ORDER", "message": f"«{prod['name']}» buyurtmada yo'q", "product": prod})
    ordered, cur = _q3(item.quantity), _q3(item.picked_quantity or 0)
    if cur >= ordered:
        raise HTTPException(status_code=400, detail=f"«{item.name}» allaqachon to'liq yig'ilgan ({ordered})")
    new_qty = min(ordered, cur + _q3(quantity or 1))
    item.picked_quantity, item.pick_status = new_qty, ("FOUND" if new_qty == ordered else "PARTIAL")
    item.substitute_external_id = item.substitute_name = item.substitute_price = None
    item.substitute_old_price = item.substitute_promotion_id = item.substitute_promotion_name = None
    recompute(order, items)
    return {"item": item, "product": prod, "complete": new_qty == ordered}


async def complete(control: AsyncSession, order: CustomerOrder, user: User, note: Optional[str] = None) -> CustomerOrder:
    """Yig'ish yakuni: hamma qator belgilangan bo'lsin; PICKED, yig'ilgan jami `total_amount` ga yoziladi."""
    _ensure_picking(order, user)
    items = await items_of(control, order.id)
    pending = [it.name for it in items if (it.pick_status or "PENDING") == "PENDING"]
    if pending:
        raise HTTPException(status_code=400, detail={"code": "ITEMS_PENDING", "message": "Belgilanmagan qatorlar bor", "items": pending})
    total = recompute(order, items)
    if total <= 0:
        raise HTTPException(status_code=400, detail="Hech narsa yig'ilmadi — buyurtmani rad eting (hamma qator MISSING)")
    order.status, order.picked_at = "PICKED", datetime.now()
    order.total_amount = total
    order.pick_note = (note or "").strip()[:500] or None
    return order


# ---------- jonli hodisa ----------
async def notify(tenant_id: Optional[int], action: str, order: CustomerOrder, **extra) -> None:
    """`customer_order` hodisasi (signal): kassa/yig'uvchi ilovasi navbatni qayta so'raydi. Xato so'rovni to'xtatmaydi."""
    try:
        from apps.realtime.bus import publish
        await publish(tenant_id, {"type": "customer_order", "action": action, "order_id": order.id, "status": order.status,
                                  "branch_id": order.branch_id, "picker_id": order.picker_id, "picker_name": order.picker_name,
                                  "total_amount": float(order.total_amount or 0), **extra})
    except Exception:  # noqa: BLE001
        pass
    # Mijozga SMS (kompaniya shlyuzi va shu hodisa bayrog'i yoqilgan bo'lsa) — fon vazifasi, xatosi oqimni buzmaydi
    try:
        from types import SimpleNamespace

        from apps.sms import service as sms_service
        from config.tasks import spawn
        if action in sms_service.ORDER_EVENTS:
            # Fon vazifa sessiyadan tashqarida ishlaydi — kerakli maydonlar hozir nusxalanadi (lazy-load bo'lmasin)
            snap = SimpleNamespace(id=order.id, account_id=order.account_id, status=order.status, total_amount=order.total_amount,
                                   address=getattr(order, "address", None), courier_name=getattr(order, "courier_name", None))
            spawn(sms_service.notify_order_safe(tenant_id, action, snap, **{k: v for k, v in extra.items() if isinstance(v, str)}))
    except Exception:  # noqa: BLE001
        pass
    # Mijozning Telegramiga (mijoz boti yoqilgan bo'lsa) — bepul, SMS dan alohida; fon vazifa, buyurtmani qayta o'qiydi
    try:
        from apps.customer_bot import notify as bot_notify
        from config.tasks import spawn
        if action in bot_notify.ORDER_ACTIONS:
            spawn(bot_notify.order_event_safe(tenant_id, action, order.id, **{k: v for k, v in extra.items() if isinstance(v, str)}))
    except Exception:  # noqa: BLE001
        pass
