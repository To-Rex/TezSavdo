"""Tovar sahifasidagi harakatlar tarixi — bitta tovar qachon kirim bo'lgan, qachon chiqim, qachon sotilgan.

Manbalar: `stock_movements` (ombor daftari: har bir o'zgarish imzoli miqdor bilan — kirim plus, chiqim minus;
`movement_type` sababini aytadi), `sale_items` + `sales` (sotuvlar: chek, narx, chegirma, kassir), `sale_return_items`
+ `sale_returns` (qaytarishlar), `cart_removals` (kassa savatidan sotilmasdan chiqib ketganlar). Bo'limlar:

* **Sotuvlar** — sotuv satrlari (bekor qilingan chek ham ko'rinadi, holati bilan; statistikaga kirmaydi).
* **Kirim** — INCOME, TRANSFER_IN, hamda tuzatish / reviziya plus bo'lsa.
* **Chiqim** — WRITE_OFF, SUPPLIER_RETURN, TRANSFER_OUT, hamda tuzatish / reviziya minus bo'lsa.
* **Qaytarishlar** — mijoz qaytargan satrlar.
* **Barcha harakatlar** — ombor daftari to'liq (sotuv, bekor qilish, tahrir ham), imzoli miqdor bilan.
* **Savatdan chiqarilgan** — kassada savatga solinib sotilmagan.

Davr va ombor filtri hamma bo'limga va statistikaga birdek qo'llanadi; sahifalash — har bo'limda o'zi.
Ma'lumot faqat o'qiladi."""
from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Callable

from sqlalchemy import and_, case, extract, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.cart_removal.models import CartRemoval
from apps.product.models import Price, ProductBarcode, ScaleSlot
from apps.sale.models import RETURN_STATUS_CANCELLED, Sale, SaleItem, SaleReturn, SaleReturnItem, SaleStatus
from apps.stock_analysis.models import StockAnalysis, StockAnalysisRow
from apps.sync.models import SyncLog
from apps.user.models import User
from apps.warehouse.models import MovementType, Stock, StockMovement

TABS: list[tuple[str, str]] = [
    ("sales", "Sotuvlar"), ("in", "Kirim"), ("out", "Chiqim"), ("returns", "Qaytarishlar"),
    ("moves", "Barcha harakatlar"), ("cart", "Savatdan chiqarilgan"),
]
TAB_KEYS = [k for k, _ in TABS]
PER_PAGE = 50
EXPORT_LIMIT = 50000

IN_TYPES = (MovementType.INCOME, MovementType.TRANSFER_IN)
OUT_TYPES = (MovementType.WRITE_OFF, MovementType.SUPPLIER_RETURN, MovementType.TRANSFER_OUT)
SIGNED_TYPES = (MovementType.ADJUSTMENT, MovementType.INVENTORY_AUDIT,   # yo'nalishini imzo aytadi
                MovementType.BUNDLE_ASSEMBLE, MovementType.BUNDLE_BREAK)

TYPE_LABELS = {
    MovementType.INCOME: "Kirim", MovementType.SALE: "Sotuv", MovementType.RETURN: "Mijoz qaytardi",
    MovementType.TRANSFER_IN: "Ko'chirish — kirdi", MovementType.TRANSFER_OUT: "Ko'chirish — chiqdi",
    MovementType.ADJUSTMENT: "Tuzatish", MovementType.WRITE_OFF: "Hisobdan chiqarish",
    MovementType.SUPPLIER_RETURN: "Ta'minotchiga qaytarish", MovementType.SALE_CANCEL: "Sotuv bekor qilindi",
    MovementType.RETURN_CANCEL: "Qaytarish bekor qilindi", MovementType.SALE_EDIT: "Sotuv tahrirlandi", MovementType.INVENTORY_AUDIT: "Reviziya",
    MovementType.BUNDLE_ASSEMBLE: "To'plam soni (1C)", MovementType.BUNDLE_BREAK: "To'plam sochildi",
}
TYPE_BADGE = {
    MovementType.INCOME: "b-ok", MovementType.TRANSFER_IN: "b-ok", MovementType.RETURN: "b-ok",
    MovementType.SALE_CANCEL: "b-ok", MovementType.RETURN_CANCEL: "b-warn", MovementType.SALE: "b-info", MovementType.SALE_EDIT: "b-info",
    MovementType.WRITE_OFF: "b-warn", MovementType.SUPPLIER_RETURN: "b-warn", MovementType.TRANSFER_OUT: "b-warn",
    MovementType.ADJUSTMENT: "b-mute", MovementType.INVENTORY_AUDIT: "b-mute",
    MovementType.BUNDLE_ASSEMBLE: "b-info", MovementType.BUNDLE_BREAK: "b-info",
}
DOC_LABELS = {"SALE": "Chek", "RETURN": "Qaytarish", "SALE_CANCEL": "Bekor qilish", "RETURN_CANCEL": "Qaytarish bekori",
              "SALE_EDIT": "Tahrir", "ADMIN": "Admin panel", "BUNDLE": "To'plam (1C)", "BUNDLE_BREAK": "To'plamni sochish"}
CART_KIND_LABELS = {"REMOVE": "Qator o'chirildi", "DECREASE": "Soni kamaytirildi", "CLEAR": "Savat tozalandi",
                    "TAB_CLOSE": "Tab yopildi", "RESET": "Tiklash"}
STATUS_LABELS = {"COMPLETED": "Yakunlangan", "RETURNED": "Qaytarilgan", "PARTIAL_RETURN": "Qisman qaytarilgan",
                 "CANCELLED": "Bekor qilingan"}
STATUS_BADGE = {"COMPLETED": "b-ok", "RETURNED": "b-warn", "PARTIAL_RETURN": "b-warn", "CANCELLED": "b-mute"}

Scope = Callable[[Any], Any]

# Sotuv vaqti — kassa yozgan `sold_at`, bo'lmasa server `created_at`;
# tarixiy 1C importi o'z sanasidagi vaqt bilan ko'rinadi (filtr ham shu bo'yicha).
_SALE_AT = func.coalesce(Sale.sold_at, Sale.created_at)


def _in_cond():
    return or_(StockMovement.movement_type.in_(IN_TYPES),
               and_(StockMovement.movement_type.in_(SIGNED_TYPES), StockMovement.quantity > 0))


def _out_cond():
    return or_(StockMovement.movement_type.in_(OUT_TYPES),
               and_(StockMovement.movement_type.in_(SIGNED_TYPES), StockMovement.quantity < 0))


def _between(col, date_from: datetime | None, date_to: datetime | None) -> list:
    out = []
    if date_from:
        out.append(col >= date_from)
    if date_to:
        out.append(col < date_to + timedelta(days=1))
    return out


def _dec(v) -> Decimal:
    try:
        return Decimal(str(v or 0))
    except Exception:  # noqa: BLE001
        return Decimal("0")


# ---------------------------------------------------------------- the queries

def _moves_query(pid: int, tab: str, date_from, date_to, wh_id):
    q = select(StockMovement).where(StockMovement.product_id == pid, StockMovement.deleted_at.is_(None),
                                    *_between(StockMovement.created_at, date_from, date_to))
    if wh_id:
        q = q.where(StockMovement.warehouse_id == wh_id)
    if tab == "in":
        q = q.where(_in_cond())
    elif tab == "out":
        q = q.where(_out_cond())
    return q


def _sales_query(pid: int, date_from, date_to, wh_id, scope: Scope | None):
    q = (select(SaleItem, Sale).join(Sale, Sale.id == SaleItem.sale_id)
         .where(SaleItem.product_id == pid, *_between(_SALE_AT, date_from, date_to)))
    if wh_id:
        q = q.where(Sale.warehouse_id == wh_id)
    return scope(q) if scope else q


def _returns_query(pid: int, date_from, date_to, wh_id, scope: Scope | None):
    q = (select(SaleReturnItem, SaleReturn, Sale)
         .join(SaleReturn, SaleReturn.id == SaleReturnItem.return_id)
         .join(Sale, Sale.id == SaleReturn.sale_id)
         .where(SaleReturnItem.product_id == pid, *_between(SaleReturn.created_at, date_from, date_to)))
    if wh_id:
        q = q.where(Sale.warehouse_id == wh_id)
    return scope(q) if scope else q


def _cart_query(pid: int, date_from, date_to):
    return select(CartRemoval).where(CartRemoval.product_id == pid, *_between(CartRemoval.happened_at, date_from, date_to))


def _query_for(tab: str, pid: int, date_from, date_to, wh_id, scope: Scope | None):
    if tab == "sales":
        return _sales_query(pid, date_from, date_to, wh_id, scope)
    if tab == "returns":
        return _returns_query(pid, date_from, date_to, wh_id, scope)
    if tab == "cart":
        return _cart_query(pid, date_from, date_to)
    return _moves_query(pid, tab, date_from, date_to, wh_id)


async def _count(session: AsyncSession, q) -> int:
    sub = q.order_by(None).subquery()
    return (await session.execute(select(func.count()).select_from(sub))).scalar() or 0


async def counts(session: AsyncSession, pid: int, date_from, date_to, wh_id, scope: Scope | None) -> dict[str, int]:
    """Har bo'limdagi qatorlar soni (bo'lim yorlig'ida)."""
    out = {}
    for tab in TAB_KEYS:
        out[tab] = await _count(session, _query_for(tab, pid, date_from, date_to, wh_id, scope))
    return out


async def summary(session: AsyncSession, pid: int, date_from, date_to, wh_id, scope: Scope | None) -> dict[str, Any]:
    """Plitkalar: qoldiq, kirim/chiqim (miqdor, hujjat soni), sotilgan (miqdor, chek, summa), qaytarilgan,
    savatdan chiqarilgan, 30 kunlik o'rtacha kunlik sotuv va qoldiq necha kunga yetishi, oxirgi kirim / sotuv."""
    stock_q = select(func.coalesce(func.sum(Stock.quantity), 0)).where(Stock.product_id == pid)
    if wh_id:
        stock_q = stock_q.where(Stock.warehouse_id == wh_id)
    stock_total = _dec((await session.execute(stock_q)).scalar())

    mv_where = [StockMovement.product_id == pid, StockMovement.deleted_at.is_(None),
                *_between(StockMovement.created_at, date_from, date_to)]
    if wh_id:
        mv_where.append(StockMovement.warehouse_id == wh_id)
    mv = (await session.execute(
        select(
            func.coalesce(func.sum(case((_in_cond(), StockMovement.quantity), else_=0)), 0),
            func.count(case((_in_cond(), 1))),
            func.coalesce(func.sum(case((_out_cond(), -StockMovement.quantity), else_=0)), 0),
            func.count(case((_out_cond(), 1))),
            func.max(case((StockMovement.movement_type.in_(IN_TYPES), StockMovement.created_at))),
        ).where(*mv_where)
    )).one()

    def sales_agg(date_from_, date_to_):
        q = (select(
                func.count(func.distinct(SaleItem.sale_id)),
                func.coalesce(func.sum(SaleItem.quantity), 0),
                func.coalesce(func.sum(SaleItem.amount - SaleItem.discount), 0),
                func.max(_SALE_AT),
            ).select_from(SaleItem).join(Sale, Sale.id == SaleItem.sale_id)
            .where(SaleItem.product_id == pid, Sale.status != SaleStatus.CANCELLED,
                   *_between(_SALE_AT, date_from_, date_to_)))
        if wh_id:
            q = q.where(Sale.warehouse_id == wh_id)
        return scope(q) if scope else q

    sold = (await session.execute(sales_agg(date_from, date_to))).one()
    month_ago = datetime.now() - timedelta(days=30)
    sold30 = (await session.execute(sales_agg(month_ago, None))).one()

    ret_q = (select(func.count(SaleReturnItem.id), func.coalesce(func.sum(SaleReturnItem.quantity), 0),
                    func.coalesce(func.sum(SaleReturnItem.amount - SaleReturnItem.discount), 0))
             .select_from(SaleReturnItem)
             .join(SaleReturn, SaleReturn.id == SaleReturnItem.return_id)
             .join(Sale, Sale.id == SaleReturn.sale_id)
             .where(SaleReturnItem.product_id == pid, SaleReturn.status != RETURN_STATUS_CANCELLED,
                    *_between(SaleReturn.created_at, date_from, date_to)))
    if wh_id:
        ret_q = ret_q.where(Sale.warehouse_id == wh_id)
    ret = (await session.execute(scope(ret_q) if scope else ret_q)).one()

    cart = (await session.execute(
        select(func.count(CartRemoval.id), func.coalesce(func.sum(CartRemoval.quantity), 0))
        .where(CartRemoval.product_id == pid, CartRemoval.undone.is_(False),
               *_between(CartRemoval.happened_at, date_from, date_to))
    )).one()

    avg_daily = _dec(sold30[1]) / Decimal(30)
    days_cover = (stock_total / avg_daily) if avg_daily > 0 and stock_total > 0 else None
    return {
        "stock_total": stock_total,
        "in_qty": _dec(mv[0]), "in_count": int(mv[1] or 0),
        "out_qty": _dec(mv[2]), "out_count": int(mv[3] or 0),
        "last_in": mv[4],
        "sold_receipts": int(sold[0] or 0), "sold_qty": _dec(sold[1]), "sold_sum": _dec(sold[2]), "last_sale": sold[3],
        "sold30": _dec(sold30[1]), "avg_daily": avg_daily, "days_cover": days_cover,
        "ret_count": int(ret[0] or 0), "ret_qty": _dec(ret[1]), "ret_sum": _dec(ret[2]),
        "cart_count": int(cart[0] or 0), "cart_qty": _dec(cart[1]),
    }


async def _user_names(session: AsyncSession, ids: set[int]) -> dict[int, str]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    users = (await session.execute(select(User).where(User.id.in_(ids)))).scalars().all()
    out = {}
    for u in users:
        full = " ".join(x for x in [u.first_name, u.last_name] if x)
        out[u.id] = full or u.username
    return out


async def rows(session: AsyncSession, tab: str, pid: int, page: int, date_from, date_to, wh_id, scope: Scope | None,
               wh_names: dict[int, str], branch_names: dict[int, str], limit: int | None = None) -> tuple[list[dict], bool]:
    """Bo'limning qatorlari (yangi birinchi) va keyingi sahifa bormi. `limit` berilsa — sahifalashsiz, shuncha."""
    q = _query_for(tab, pid, date_from, date_to, wh_id, scope)
    if tab == "sales":
        q = q.order_by(_SALE_AT.desc(), SaleItem.id.desc())
    elif tab == "returns":
        q = q.order_by(SaleReturn.created_at.desc(), SaleReturnItem.id.desc())
    elif tab == "cart":
        q = q.order_by(CartRemoval.happened_at.desc(), CartRemoval.id.desc())
    else:
        q = q.order_by(StockMovement.created_at.desc(), StockMovement.id.desc())
    if limit is None:
        q = q.offset((page - 1) * PER_PAGE).limit(PER_PAGE + 1)
    else:
        q = q.limit(limit)
    raw = (await session.execute(q)).all()
    has_next = limit is None and len(raw) > PER_PAGE
    if has_next:
        raw = raw[:PER_PAGE]

    def wh(i):
        return wh_names.get(i) or (f"#{i}" if i else "—")

    def br(i):
        return branch_names.get(i) or (f"#{i}" if i else "—")

    out: list[dict] = []
    if tab == "sales":
        names = await _user_names(session, {s.cashier_id for _, s in raw})
        for item, sale in raw:
            status = getattr(sale.status, "value", str(sale.status))
            out.append({
                "at": sale.sold_at or sale.created_at, "sale_id": sale.id, "receipt": sale.external_id,
                "qty": item.quantity, "price": item.price, "discount": item.discount, "amount": item.amount,
                "net": _dec(item.amount) - _dec(item.discount),
                "status": status, "status_label": STATUS_LABELS.get(status, status), "status_badge": STATUS_BADGE.get(status, "b-mute"),
                "fiscal": getattr(sale.fiscal_status, "value", str(sale.fiscal_status)),
                "cashier": names.get(sale.cashier_id) or (f"#{sale.cashier_id}" if sale.cashier_id else "—"),
                "branch": br(sale.branch_id), "warehouse": wh(sale.warehouse_id),
                "promotion": item.promotion_name or "",
            })
    elif tab == "returns":
        names = await _user_names(session, {r.cashier_id for _, r, _ in raw})
        for item, ret, sale in raw:
            out.append({
                "at": ret.created_at, "return_id": ret.id, "external_id": ret.external_id,
                "sale_id": sale.id, "receipt": sale.external_id,
                "qty": item.quantity, "price": item.price, "discount": item.discount, "amount": item.amount,
                "net": _dec(item.amount) - _dec(item.discount),
                "reason": ret.reason or "", "cashier": names.get(ret.cashier_id) or (f"#{ret.cashier_id}" if ret.cashier_id else "—"),
                "approved_by": ret.approved_by_name or "", "branch": br(sale.branch_id), "warehouse": wh(sale.warehouse_id),
                "cancelled": ret.is_cancelled, "cancelled_by": ret.cancelled_by or "", "cancel_reason": ret.cancel_reason or "",
            })
    elif tab == "cart":
        for (r,) in raw:
            out.append({
                "at": r.happened_at, "kind": r.kind, "kind_label": CART_KIND_LABELS.get(r.kind, r.kind),
                "qty": r.quantity, "price": r.price, "amount": r.amount,
                "cashier": r.cashier_name or (f"#{r.cashier_id}" if r.cashier_id else "—"),
                "receipt": r.sale_external_id or "", "undone": bool(r.undone), "branch": br(r.branch_id),
            })
    else:
        for (m,) in raw:
            t = m.movement_type
            doc = " ".join(x for x in [DOC_LABELS.get(m.document_type or "", m.document_type or ""), m.document_id or ""] if x)
            out.append({
                "at": m.created_at, "type": getattr(t, "value", str(t)), "type_label": TYPE_LABELS.get(t, str(t)),
                "badge": TYPE_BADGE.get(t, "b-mute"), "qty": m.quantity, "warehouse": wh(m.warehouse_id),
                "document": doc, "note": m.note or "", "sale_id": None,
            })
    return out, has_next


def export_table(tab: str, rows_: list[dict]) -> tuple[list[str], list[list]]:
    """Excel eksporti: bo'limning hamma mos qatori (davr va ombor filtri bilan)."""
    def dt(v):
        return v.strftime("%Y-%m-%d %H:%M:%S") if v else ""
    if tab == "sales":
        return (["Vaqt", "Chek", "Miqdor", "Narx", "Chegirma", "Summa", "Holat", "Fiskal", "Kassir", "Filial", "Ombor", "Aksiya"],
                [[dt(r["at"]), r["receipt"], r["qty"], r["price"], r["discount"], r["net"], r["status"], r["fiscal"],
                  r["cashier"], r["branch"], r["warehouse"], r["promotion"]] for r in rows_])
    if tab == "returns":
        return (["Vaqt", "Qaytarish", "Chek", "Miqdor", "Narx", "Chegirma", "Summa", "Sabab", "Kassir", "Tasdiqlagan", "Filial", "Ombor", "Holat"],
                [[dt(r["at"]), r["external_id"], r["receipt"], r["qty"], r["price"], r["discount"], r["net"], r["reason"],
                  r["cashier"], r["approved_by"], r["branch"], r["warehouse"], "bekor qilingan" if r.get("cancelled") else "amalda"] for r in rows_])
    if tab == "cart":
        return (["Vaqt", "Turi", "Miqdor", "Narx", "Summa", "Kassir", "Chek", "Bekor qilindi", "Filial"],
                [[dt(r["at"]), r["kind"], r["qty"], r["price"], r["amount"], r["cashier"], r["receipt"],
                  "ha" if r["undone"] else "", r["branch"]] for r in rows_])
    return (["Vaqt", "Turi", "Miqdor", "Ombor", "Hujjat", "Izoh"],
            [[dt(r["at"]), r["type"], r["qty"], r["warehouse"], r["document"], r["note"]] for r in rows_])


# ---------------------------------------------------------------- tovar yo'li (vizual xronologiya)

ANALYSIS_KIND_LABELS = {"shortage": "Kamomat", "surplus": "Ortiqcha", "match": "Soni mos",
                        "no_qty": "Miqdorsiz", "not_found": "Bazada yo'q", "db_only": "Faqat bazada"}
# Sotuvga oid harakatlar alohida hodisalar bo'lib yuqorida turadi — bu yerda takrorlanmaydi.
_SALE_LIKE = ("SALE", "SALE_CANCEL", "RETURN_CANCEL", "SALE_EDIT", "RETURN")
TIMELINE_GROUP_MAP = {
    "created": "admin", "updated": "admin", "admin": "admin",
    "barcode": "catalog", "price": "catalog",
    "move_in": "stock", "move_out": "stock",
    "sale": "sales", "return": "sales",
    "cart": "cart", "analysis": "analysis",
}


def _fmt_qty(v) -> str:
    s = f"{float(_dec(v)):.3f}".rstrip("0").rstrip(".")
    return s or "0"


def _fmt_money(v) -> str:
    return f"{int(round(float(_dec(v)))):,}".replace(",", " ")


async def timeline(session: AsyncSession, product, scope: Scope | None,
                   wh_names: dict[int, str], branch_names: dict[int, str],
                   limit: int = 60) -> dict[str, Any]:
    """«Tovar yo'li»: barcha manbalar birlashtirilgan xronologiya (yangi → eski).

    Manbalar: `sync_logs` (1C sinxronizatsiya va PRODUCT_ADMIN — «kim»),
    `product_barcodes`, `prices`, sotuvsiz `stock_movements`, `sale_items` /
    `sale_returns` / `cart_removals` va `stock_analysis_rows`. Faqat o'qiladi."""
    pid = product.id
    unit = product.unit or ""
    events: list[dict[str, Any]] = []
    used_admin: set[int] = set()

    admin_logs = (await session.execute(
        select(SyncLog)
        .where(SyncLog.entity_type == "PRODUCT_ADMIN", SyncLog.entity_id == str(pid))
        .order_by(SyncLog.created_at.desc()).limit(80)
    )).scalars().all()

    def nearest_admin(at: datetime, window: timedelta) -> SyncLog | None:
        best: tuple[float, SyncLog] | None = None
        for lg in admin_logs:
            if not lg.created_at:
                continue
            d = abs((lg.created_at - at).total_seconds())
            if d <= window.total_seconds() and (best is None or d < best[0]):
                best = (d, lg)
        return best[1] if best else None

    async def nearest_sync(at: datetime | None) -> SyncLog | None:
        """Shu daqiqalarda 1C katalog sinxronizatsiyasi bo'lganmi (manbani aniqlaydi)."""
        if not at:
            return None
        window = timedelta(seconds=90)
        q = (select(SyncLog)
             .where(SyncLog.entity_type == "PRODUCT",
                    SyncLog.created_at.between(at - window, at + window))
             .order_by(func.abs(extract("epoch", SyncLog.created_at - at)))
             .limit(1))
        return (await session.execute(q)).scalar_one_or_none()

    # 1) Tug'ilish: qachon va qayerdan paydo bo'lgan
    created = product.created_at
    birth_admin = nearest_admin(created, timedelta(minutes=10)) if created else None
    if birth_admin:
        used_admin.add(birth_admin.id)
        birth_detail, birth_badge, birth_cls = f"Admin panel: {birth_admin.message or ''}", "Admin", "b-warn"
    else:
        sync_row = await nearest_sync(created)
        if sync_row:
            birth_detail = ("1C katalog sinxronizatsiyasidan keldi "
                            f"(jurnal #{sync_row.id}: {sync_row.message or ''})")
            birth_badge, birth_cls = "1C", "b-ok"
        else:
            birth_detail = "Jurnalda manba yozuvi yo'q — qo'lda kiritilgan bo'lishi mumkin"
            birth_badge, birth_cls = "Noma'lum", "b-mute"
    events.append({
        "at": created, "kind": "created", "title": "Tovar yaratilgan",
        "detail": f"1C kodi: {product.external_id or '—'}. {birth_detail}",
        "badge": birth_badge, "badge_class": birth_cls, "link": "",
        "facts": [("1C kodi", product.external_id or "—"), ("Manba", birth_badge),
                  ("Holat", "Faol" if product.is_active else "Noaktiv")],
    })

    # 2) Oxirgi o'zgarish: 1C yangiladimi yoki qo'lda tahrirmi
    if product.updated_at and created and (product.updated_at - created).total_seconds() > 5:
        edit_admin = nearest_admin(product.updated_at, timedelta(minutes=2))
        if edit_admin and edit_admin.id not in used_admin:
            used_admin.add(edit_admin.id)
            edit_title, edit_detail = "Oxirgi tahrir — admin panel", edit_admin.message or ""
            edit_badge, edit_cls = "Admin", "b-warn"
        else:
            sync_row = await nearest_sync(product.updated_at)
            if sync_row:
                edit_title = "Oxirgi tahrir — 1C yangiladi"
                edit_detail = f"Katalog sinxronizatsiyasi tovarni yangiladi (jurnal #{sync_row.id})"
                edit_badge, edit_cls = "1C", "b-info"
            else:
                edit_title = "Oxirgi tahrir — qo'lda"
                edit_detail = "Tahrir vaqti 1C sinxronizatsiyasiga mos kelmadi (jurnal yozuvi yo'q)"
                edit_badge, edit_cls = "?", "b-mute"
        events.append({"at": product.updated_at, "kind": "updated", "title": edit_title,
                       "detail": edit_detail, "badge": edit_badge, "badge_class": edit_cls, "link": "",
                       "facts": [("1C kodi", product.external_id or "—"), ("Manba", edit_badge)]})

    # 3) Admin amallari («kim nima qildi») — tug'ilish/tahrir uchun ishlatilganlari takrorlanmaydi
    for lg in admin_logs:
        if lg.id in used_admin:
            continue
        events.append({"at": lg.created_at, "kind": "admin", "title": "Admin amali",
                       "detail": lg.message or "", "badge": "Admin", "badge_class": "b-warn", "link": "",
                       "facts": [("Manba", "Admin panel"), ("Jurnal", f"#{lg.id}")]})

    # 4) Shtrix-kodlar
    for barcode, at, deleted in (await session.execute(
        select(ProductBarcode.barcode, ProductBarcode.created_at, ProductBarcode.deleted_at)
        .where(ProductBarcode.product_id == pid).order_by(ProductBarcode.created_at)
    )).all():
        if at and created and abs((at - created).total_seconds()) <= 5:
            barcode_detail = "Tovar bilan birga keldi (1C yuklamasi)"
        elif at and nearest_admin(at, timedelta(seconds=30)):
            continue  # admin amali allaqachon alohida yozuv
        else:
            barcode_detail = "Keyinroq qo'shilgan"
        if deleted:
            barcode_detail += " · o'chirilgan"
        events.append({"at": at or created, "kind": "barcode", "title": f"Shtrix-kod: {barcode}",
                       "detail": barcode_detail, "badge": "Kod", "badge_class": "b-mute", "link": "",
                       "facts": [("Shtrix-kod", barcode), ("Holat", "O'chirilgan" if deleted else "Faol")]})

    # 5) Narxlar
    for prc in (await session.execute(
        select(Price).where(Price.product_id == pid).order_by(Price.created_at)
    )).scalars().all():
        place = branch_names.get(prc.branch_id) if prc.branch_id else "Umumiy narx"
        if prc.branch_id and place is None:
            place = f"Filial #{prc.branch_id}"
        price_detail = f"{_fmt_money(prc.price)} so'm — {place}"
        if prc.updated_at and prc.created_at and (prc.updated_at - prc.created_at).total_seconds() > 5:
            price_detail += f" · keyin yangilangan ({prc.updated_at.strftime('%d.%m.%Y %H:%M')})"
        if prc.deleted_at:
            price_detail += " · o'chirilgan"
        events.append({"at": prc.created_at, "kind": "price", "title": "Narx o'rnatilgan",
                       "detail": price_detail, "badge": "Narx", "badge_class": "b-info", "link": "",
                       "facts": [("Narx", f"{_fmt_money(prc.price)} so'm"), ("Joy", place),
                                 ("Holat", "O'chirilgan" if prc.deleted_at else "Faol")]})

    # 5b) Tarozi slotlari (alohida `scale_slots` jadvali; bo'shatilganlari ham tarixda)
    for slot in (await session.execute(
        select(ScaleSlot).where(ScaleSlot.product_id == pid).order_by(ScaleSlot.created_at)
    )).scalars().all():
        slot_detail = f"Slot {slot.scale_plu}"
        if slot.deleted_at:
            slot_detail += " · bo'shatilgan (o'chirilgan)"
        events.append({"at": slot.created_at, "kind": "price", "title": "Tarozi sloti berilgan",
                       "detail": slot_detail, "badge": "Tarozi", "badge_class": "b-info", "link": "",
                       "facts": [("Slot", str(slot.scale_plu)),
                                 ("Holat", "Bo'shatilgan" if slot.deleted_at else "Faol")]})

    # 6) Ombor harakatlari (sotuvga oidlari yuqorida alohida hodisa bo'ladi)
    mv_rows, _ = await rows(session, "moves", pid, 1, None, None, None, scope, wh_names, branch_names, limit=240)
    for r in mv_rows:
        if r["type"] in _SALE_LIKE:
            continue
        qty = _dec(r["qty"])
        parts = [f"{'+ ' if qty > 0 else '− '}{_fmt_qty(abs(qty))} {unit}".strip(), r["warehouse"]]
        if r["document"]:
            parts.append(r["document"])
        if r["note"]:
            parts.append(r["note"])
        events.append({"at": r["at"], "kind": "move_in" if qty > 0 else "move_out",
                       "title": r["type_label"], "detail": " · ".join(p for p in parts if p),
                       "badge": "Ombor", "badge_class": r["badge"], "link": "",
                       "facts": [("Miqdor", f"{'+' if qty > 0 else '−'} {_fmt_qty(abs(qty))} {unit}".strip()),
                                 ("Ombor", r["warehouse"]), ("Hujjat", r["document"] or "—"),
                                 ("Izoh", r["note"] or "—")]})

    # 7) Sotuvlar
    sales_rows, _ = await rows(session, "sales", pid, 1, None, None, None, scope, wh_names, branch_names, limit=120)
    for r in sales_rows:
        sale_detail = f"Chek {r['receipt']} · {_fmt_money(r['net'])} so'm · {r['cashier']} · {r['branch']}"
        if r["promotion"]:
            sale_detail += f" · aksiya: {r['promotion']}"
        events.append({"at": r["at"], "kind": "sale", "title": f"Sotuv — {_fmt_qty(r['qty'])} {unit}",
                       "detail": sale_detail, "badge": r["status_label"], "badge_class": r["status_badge"],
                       "link": f"/retail-admin/sales/{r['sale_id']}",
                       "facts": [("Chek", r["receipt"]), ("Miqdor", f"{_fmt_qty(r['qty'])} {unit}"),
                                 ("Narx", f"{_fmt_money(r['price'])} so'm"),
                                 ("Chegirma", f"{_fmt_money(r['discount'])} so'm" if r["discount"] else "—"),
                                 ("Summa", f"{_fmt_money(r['net'])} so'm"), ("Holat", r["status_label"]),
                                 ("Fiskal", r["fiscal"]), ("Kassir", r["cashier"]), ("Filial", r["branch"]),
                                 ("Ombor", r["warehouse"]), ("Aksiya", r["promotion"] or "—")]})

    # 8) Qaytarishlar
    ret_rows, _ = await rows(session, "returns", pid, 1, None, None, None, scope, wh_names, branch_names, limit=60)
    for r in ret_rows:
        ret_detail = f"Chek {r['receipt']} · {_fmt_money(r['net'])} so'm · {r['cashier']}"
        if r["reason"]:
            ret_detail += f" · sabab: {r['reason']}"
        if r["approved_by"]:
            ret_detail += f" · tasdiqladi: {r['approved_by']}"
        events.append({"at": r["at"], "kind": "return", "title": f"Qaytarish — {_fmt_qty(r['qty'])} {unit}",
                       "detail": ret_detail, "badge": "Qaytarildi", "badge_class": "b-warn",
                       "link": f"/retail-admin/sales/{r['sale_id']}",
                       "facts": [("Qaytarish", r["external_id"]), ("Chek", r["receipt"]),
                                 ("Miqdor", f"{_fmt_qty(r['qty'])} {unit}"),
                                 ("Narx", f"{_fmt_money(r['price'])} so'm"),
                                 ("Summa", f"{_fmt_money(r['net'])} so'm"), ("Sabab", r["reason"] or "—"),
                                 ("Kassir", r["cashier"]), ("Tasdiqladi", r["approved_by"] or "—"),
                                 ("Filial", r["branch"]), ("Ombor", r["warehouse"])]})

    # 9) Savatdan chiqarilganlar
    cart_rows, _ = await rows(session, "cart", pid, 1, None, None, None, scope, wh_names, branch_names, limit=60)
    for r in cart_rows:
        cart_detail = f"{_fmt_qty(r['qty'])} {unit} · {_fmt_money(r['amount'])} so'm · {r['cashier']}"
        if r["receipt"]:
            cart_detail += f" · chek {r['receipt']}"
        if r["undone"]:
            cart_detail += " · bekor qilingan"
        events.append({"at": r["at"], "kind": "cart", "title": f"Savatdan: {r['kind_label']}",
                       "detail": cart_detail, "badge": "Savat", "badge_class": "b-mute", "link": "",
                       "facts": [("Miqdor", f"{_fmt_qty(r['qty'])} {unit}"),
                                 ("Narx", f"{_fmt_money(r['price'])} so'm"),
                                 ("Summa", f"{_fmt_money(r['amount'])} so'm"), ("Kassir", r["cashier"]),
                                 ("Chek", r["receipt"] or "—"),
                                 ("Holat", "Bekor qilingan" if r["undone"] else "Savatdan chiqarilgan"),
                                 ("Filial", r["branch"])]})

    # 10) Qoldiq analizi (1C/Excel sanoqlari) farqlari
    for line, an in (await session.execute(
        select(StockAnalysisRow, StockAnalysis)
        .join(StockAnalysis, StockAnalysis.id == StockAnalysisRow.analysis_id)
        .where(StockAnalysisRow.product_id == pid)
        .order_by(StockAnalysis.created_at.desc()).limit(30)
    )).all():
        a_parts = []
        if line.file_qty is not None:
            a_parts.append(f"faylda {_fmt_qty(line.file_qty)}")
        if line.db_qty is not None:
            a_parts.append(f"bazada {_fmt_qty(line.db_qty)}")
        if line.diff is not None:
            a_parts.append(f"farq {'+' if _dec(line.diff) > 0 else ''}{_fmt_qty(line.diff)}")
        if line.diff_value is not None:
            a_parts.append(f"{_fmt_money(line.diff_value)} so'm")
        source = "1C" if (an.source or "") == "1C_API" else "Excel"
        events.append({"at": an.counted_at or an.created_at, "kind": "analysis",
                       "title": f"Qoldiq analizi — {ANALYSIS_KIND_LABELS.get(line.kind, line.kind)}",
                       "detail": f"{source} sanog'i" + (": " + " · ".join(a_parts) if a_parts else ""),
                       "badge": "Analiz", "badge_class": "b-mute", "link": "",
                       "facts": [("Manba", source),
                                 ("Faylda", _fmt_qty(line.file_qty) if line.file_qty is not None else "—"),
                                 ("Bazada", _fmt_qty(line.db_qty) if line.db_qty is not None else "—"),
                                 ("Farq", _fmt_qty(line.diff) if line.diff is not None else "—"),
                                 ("Farq qiymati", f"{_fmt_money(line.diff_value)} so'm" if line.diff_value is not None else "—"),
                                 ("Turi", ANALYSIS_KIND_LABELS.get(line.kind, line.kind))]})

    events.sort(key=lambda e: e["at"] or datetime.min, reverse=True)
    total = len(events)
    kind_counts: dict[str, int] = {}
    group_counts: dict[str, int] = {}
    for e in events:
        kind_counts[e["kind"]] = kind_counts.get(e["kind"], 0) + 1
        group = TIMELINE_GROUP_MAP.get(e["kind"], "other")
        e["group"] = group
        group_counts[group] = group_counts.get(group, 0) + 1
    return {
        "events": events[:limit], "total": total, "shown": min(total, limit),
        # Yig'ilgan (collapsed) holatdagi qisqa xulosa uchun — ro'yxat qisqartirilsa ham aniq qoladi
        "born": next((e for e in events if e["kind"] == "created"), None),
        "edited": next((e for e in events if e["kind"] == "updated"), None),
        "kind_counts": kind_counts, "group_counts": group_counts,
    }
