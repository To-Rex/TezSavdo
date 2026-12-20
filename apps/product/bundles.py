"""To'plam (sovg'a to'plami / guruhli tovar) — bitta tovar ichida do'kondagi boshqa tovarlar.

Egasining talabi (2026-12-04, `docs/BUNDLES.md`): bayramga do'kondagi tovarlardan sovg'a to'plami yig'iladi; kassa
BITTA kodni skanerlaydi — to'plam bitta qator bo'lib sotiladi, mijoz chekida bitta qator, fiskal chekda esa ichidagi har
tovar o'z IKPU kodi bilan alohida. To'plamni 1C yuklaydi (`PRODUCT` ning `bundle` kaliti), sochib yuborishni ham 1C
(`BUNDLE_BREAK`).

Qoidalar (egasi bilan kelishilgan — yumshatma):

  * to'plam — oddiy tovar (`products.is_bundle`), o'z narxi (PRICE) va shtrix-kodi bilan; SONI — o'zining ombor qoldig'i
    (`stocks`), tarkibi — `product_bundle_items`;
  * ichidagi har tovarda kalit: `SUBTRACT` («ayir») — tovar do'kon qoldig'idan olingan: `to'plamlar soni × miqdor` BAND
    (kassaga «qoldiq − band» boradi — 100 ta snikers 98 bo'lib ko'rinadi), to'plam sotilsa tovar qoldig'i ham kamayadi;
    `ADD` («qo'sh») — tovar qoldiqqa kirmagan: sotuvda tegilmaydi, to'plam sochilsa qoldiqqa QO'SHILADI (100 → 102);
  * band ALOHIDA hisob (`reserved`), ombor raqamining o'zi o'zgarmaydi: 1C qoldiqni to'liq raqam bilan yuboradi —
    raqamdan ayirilsa keyingi yuborishda yo'qolardi;
  * yuklashda RAD ETILADI: ichida markirovkali tovar, narxi yo'q tovar, IKPU kodi yo'q tovar, boshqa to'plam
    (to'plam ichida to'plam), o'zi; «ayir» tovarining bo'sh qoldig'i yetmasa — tovarda `allow_negative` (qoldiqsiz
    sotishga ruxsat) bo'lsa OGOHLANTIRISH bilan qabul (minusga), bo'lmasa rad;
  * sotuv qatoriga «to'plam» tamg'asi (`sale_items.bundle` — sotuv paytidagi tarkib va fiskal bo'linish): qaytarish
    (faqat butun to'plam — ichidagi tovar alohida qator emas) va storno shu suratdan ishlaydi;
  * fiskal chekda to'plam narxi ichidagi tovarlarga BIR XIL FOIZDA bo'linadi (`split`): do'kon narxlari yig'indisidan
    katta bo'lsa — ustama (narxga qo'shiladi), kichik bo'lsa — chegirma; jami har doim to'plam narxiga teng. Kassadagi
    hisob (`lib/app/services/bundle_split.dart`) shu funksiya bilan BIR XIL — birga o'zgartiriladi.

Commit qilmaydi — chaqiruvchi commit qiladi.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Iterable, Optional

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from apps.product.models import Price, Product, ProductBundleItem
from apps.warehouse.models import MovementType, Stock, Warehouse

SUBTRACT, ADD = "SUBTRACT", "ADD"
MODES = (SUBTRACT, ADD)
MODE_LABELS = {SUBTRACT: "ayir — band qilinadi", ADD: "qo'sh — qoldiqdan tashqari"}
#: 1C yuboradigan yozuvlar (katta-kichik harf farqsiz)
_MODE_ALIASES = {"SUBTRACT": SUBTRACT, "AYIR": SUBTRACT, "RESERVE": SUBTRACT, "MINUS": SUBTRACT,
                 "ADD": ADD, "QOSH": ADD, "QO'SH": ADD, "QO‘SH": ADD, "PLUS": ADD}
#: ombor harakatlaridagi hujjat turlari
DOC_ASSEMBLE, DOC_BREAK = "BUNDLE", "BUNDLE_BREAK"
ZERO = Decimal("0")
MAX_ITEMS = 100


def parse_mode(value) -> str:
    """`mode` qiymati → SUBTRACT / ADD. Berilmasa — SUBTRACT (band qilish xavfsizroq). Noto'g'ri — ValueError."""
    if value in (None, ""):
        return SUBTRACT
    mode = _MODE_ALIASES.get(str(value).strip().upper())
    if mode is None:
        raise ValueError(str(value))
    return mode


# ----------------------------------------------------------------------------------------------- tarkib

@dataclass(frozen=True)
class Part:
    """To'plam ichidagi bitta tovar (joriy tarkib)."""

    product_id: int
    quantity: Decimal            # BITTA to'plamdagi miqdor
    mode: str
    name: str = ""
    external_id: Optional[str] = None
    unit: Optional[str] = None


async def parts(session: AsyncSession, bundle_ids: Iterable[int]) -> dict[int, list[Part]]:
    """To'plamlarning joriy tarkibi: {to'plam id: [Part, …]} (tartibda). Bitta so'rov."""
    ids = sorted({int(i) for i in bundle_ids})
    if not ids:
        return {}
    rows = (await session.execute(
        select(ProductBundleItem.bundle_id, ProductBundleItem.product_id, ProductBundleItem.quantity,
               ProductBundleItem.mode, Product.name, Product.external_id, Product.unit)
        .join(Product, Product.id == ProductBundleItem.product_id)
        .where(ProductBundleItem.bundle_id.in_(ids), ProductBundleItem.deleted_at.is_(None))
        .order_by(ProductBundleItem.bundle_id, ProductBundleItem.position, ProductBundleItem.id))).all()
    out: dict[int, list[Part]] = {}
    for bundle_id, product_id, quantity, mode, name, external_id, unit in rows:
        out.setdefault(bundle_id, []).append(Part(
            product_id=int(product_id), quantity=Decimal(quantity), mode=mode if mode in MODES else SUBTRACT,
            name=name or "", external_id=external_id, unit=unit))
    return out


async def bundle_ids(session: AsyncSession, product_ids: Iterable[int]) -> set[int]:
    """Berilgan tovarlar ichidan to'plam bo'lganlari."""
    ids = {int(i) for i in product_ids}
    if not ids:
        return set()
    return set((await session.execute(
        select(Product.id).where(Product.id.in_(ids), Product.is_bundle.is_(True)))).scalars().all())


def public(parts_: list[Part]) -> dict:
    """Katalogdagi `bundle` maydoni (kassa / MXManager): ichidagi tovarlar tartibda."""
    return {"items": [{"product_id": p.product_id, "product_external_id": p.external_id, "name": p.name,
                       "unit": p.unit, "quantity": p.quantity, "mode": p.mode} for p in parts_]}


# ----------------------------------------------------------------------------------------------- band

def _reserved_query(product_ids=None, warehouse_ids=None):
    set_stock = aliased(Stock)
    query = (
        select(ProductBundleItem.product_id, set_stock.warehouse_id,
               func.sum(func.greatest(set_stock.quantity, 0) * ProductBundleItem.quantity))
        .join(Product, Product.id == ProductBundleItem.bundle_id)
        .join(set_stock, set_stock.product_id == ProductBundleItem.bundle_id)
        .where(ProductBundleItem.deleted_at.is_(None), ProductBundleItem.mode == SUBTRACT,
               Product.is_bundle.is_(True), Product.deleted_at.is_(None), set_stock.deleted_at.is_(None),
               set_stock.quantity > 0)
        .group_by(ProductBundleItem.product_id, set_stock.warehouse_id))
    if product_ids is not None:
        query = query.where(ProductBundleItem.product_id.in_(list(product_ids)))
    if warehouse_ids is not None:
        query = query.where(set_stock.warehouse_id.in_(list(warehouse_ids)))
    return query


async def reserved(session: AsyncSession, *, product_ids: Optional[Iterable[int]] = None,
                   warehouse_ids: Optional[Iterable[int]] = None) -> dict[tuple[int, int], Decimal]:
    """BAND: {(tovar, ombor): to'plamlar ichida turgan miqdor} — faqat «ayir» tovarlari.

    Band = shu ombordagi to'plamlar soni × to'plamdagi miqdor (hamma to'plamlar bo'yicha yig'indi). Hisoblab
    topiladi, saqlanmaydi: to'plam sotilsa / sochilsa / soni o'zgarsa band o'zi o'zgaradi.
    """
    if product_ids is not None:
        product_ids = {int(i) for i in product_ids}
        if not product_ids:
            return {}
    if warehouse_ids is not None:
        warehouse_ids = {int(i) for i in warehouse_ids}
        if not warehouse_ids:
            return {}
    rows = (await session.execute(_reserved_query(product_ids, warehouse_ids))).all()
    return {(int(pid), int(wid)): Decimal(qty or 0).quantize(Decimal("0.001")) for pid, wid, qty in rows}


async def safe_reserved(session: AsyncSession, **kwargs) -> dict[tuple[int, int], Decimal]:
    """`reserved` — savepoint ichida: xatosi (jadval hali yo'q) chaqiruvchining so'rovini buzmaydi, band 0 bo'ladi."""
    try:
        async with session.begin_nested():
            return await reserved(session, **kwargs)
    except Exception:  # noqa: BLE001
        return {}


def changed_since(since: datetime, stock=Stock):
    """Katalog deltasi uchun shart: qoldiq qatorining BANDI `since` dan beri o'zgargan bo'lishi mumkin — tovar «ayir»
    bo'lib kirgan to'plamning shu ombordagi soni, tarkibi yoki o'zi o'zgargan. Qatorning o'zi o'zgarmagan bo'lsa ham
    kassa yangi «qoldiq − band» ni olishi kerak."""
    set_stock = aliased(Stock)
    item, bundle = aliased(ProductBundleItem), aliased(Product)
    return (
        select(item.id)
        .join(bundle, bundle.id == item.bundle_id)
        .join(set_stock, (set_stock.product_id == item.bundle_id) & (set_stock.warehouse_id == stock.warehouse_id))
        .where(item.product_id == stock.product_id,
               or_(set_stock.updated_at >= since, set_stock.created_at >= since,
                   item.updated_at >= since, item.created_at >= since, item.deleted_at >= since,
                   bundle.updated_at >= since, bundle.deleted_at >= since))
        .exists())


async def admin_view(session: AsyncSession, product) -> dict:
    """Tovar kartasi uchun (admin panel): to'plam bo'lsa — tarkibi va omborlar bo'yicha soni; oddiy tovar bo'lsa —
    qaysi to'plamlar ichida turgani va omborlar bo'yicha bandi. Faqat o'qiydi."""
    out: dict = {"is_bundle": bool(getattr(product, "is_bundle", False)), "items": [], "inside": [],
                 "reserved": {}, "reserved_total": ZERO}
    if out["is_bundle"]:
        mine = (await parts(session, [product.id])).get(product.id, [])
        ids = [p.product_id for p in mine]
        stock_now = dict((await session.execute(
            select(Stock.product_id, func.coalesce(func.sum(Stock.quantity), 0))
            .where(Stock.product_id.in_(ids), Stock.deleted_at.is_(None)).group_by(Stock.product_id))).all()) if ids else {}
        held: dict[int, Decimal] = {}
        for (pid, _wid), qty in (await reserved(session, product_ids=ids)).items():
            held[pid] = held.get(pid, ZERO) + qty
        for part in mine:
            total = Decimal(stock_now.get(part.product_id, 0) or 0)
            out["items"].append({
                "product_id": part.product_id, "name": part.name, "external_id": part.external_id, "unit": part.unit or "",
                "quantity": part.quantity, "mode": part.mode, "mode_label": "ayir" if part.mode == SUBTRACT else "qo'sh",
                "stock": total, "reserved": held.get(part.product_id, ZERO),
                "free": total - held.get(part.product_id, ZERO)})
        return out
    rows = (await session.execute(
        select(ProductBundleItem.bundle_id, ProductBundleItem.quantity, ProductBundleItem.mode, Product.name,
               Product.external_id)
        .join(Product, Product.id == ProductBundleItem.bundle_id)
        .where(ProductBundleItem.product_id == product.id, ProductBundleItem.deleted_at.is_(None),
               Product.is_bundle.is_(True), Product.deleted_at.is_(None))
        .order_by(Product.name))).all()
    if not rows:
        return out
    counts = dict((await session.execute(
        select(Stock.product_id, func.coalesce(func.sum(func.greatest(Stock.quantity, 0)), 0))
        .where(Stock.product_id.in_([r.bundle_id for r in rows]), Stock.deleted_at.is_(None))
        .group_by(Stock.product_id))).all())
    for row in rows:
        sets = Decimal(counts.get(row.bundle_id, 0) or 0)
        out["inside"].append({
            "bundle_id": row.bundle_id, "name": row.name, "external_id": row.external_id, "quantity": Decimal(row.quantity),
            "mode": row.mode, "mode_label": "ayir" if row.mode == SUBTRACT else "qo'sh", "sets": sets,
            "reserved": (sets * Decimal(row.quantity)) if row.mode == SUBTRACT else ZERO})
    for (_pid, wid), qty in (await reserved(session, product_ids=[product.id])).items():
        out["reserved"][wid] = qty
        out["reserved_total"] += qty
    return out


# ----------------------------------------------------------------------------------------------- sotuv surati

def snapshot(parts_: list[Part], fiscal: Optional[Iterable] = None) -> dict:
    """Sotuv qatoriga yoziladigan surat (`sale_items.bundle`) — «to'plam sotuvi» tamg'asi.

    `fiscal` — kassa yuborgan bo'linish (`bundle_items`: tovar, qator narxi, chegirma): bor bo'lsa mos tovarga
    yoziladi (faqat ma'lumot — boshqa kassa fiskal qaytarishni shu bo'yicha qiladi). Tarkib va ayir / qo'sh —
    HAR DOIM serverdagi joriy tarkibdan. Kassa yubormagan bo'lsa bo'linishni server o'zi yozadi — `fill_split`.

    Ichidagi tovarning puli (so'm, butun sotuv qatori uchun): `price` — qator summasi (kassa kontrakti, bir dona narxi
    EMAS — fiskal chek formatidan qolgan nom; o'rnatilgan kassalar shuni o'qiydi, o'zgartirma), `discount` — chegirma,
    `amount` — o'sha qator summasi oddiy sotuv qatoridagi nom va ma'no bilan (chegirmasiz; to'langani = `amount` −
    `discount`), `unit_price` — tovarning sotuv paytidagi O'Z do'kon narxi, bir dona (oddiy qatordagi `price` shu):
    kassa yuborgani, yubormasa — `fill_split` yozadi.
    """
    def number(value) -> Optional[str]:
        try:
            parsed = Decimal(str(value))
        except Exception:  # noqa: BLE001 — buzuq son (yoki yo'q qiymat) sotuvni rad etmaydi
            return None
        return str(parsed) if parsed.is_finite() else None

    money: dict[int, dict] = {}
    for row in fiscal or ():
        get = (lambda k, r=row: r.get(k)) if isinstance(row, dict) else (lambda k, r=row: getattr(r, k, None))
        try:
            pid = int(get("product_id"))
        except Exception:  # noqa: BLE001
            continue
        extra = {key: text for key in ("price", "discount") if (text := number(get(key))) is not None}
        if "price" in extra:
            extra["amount"] = extra["price"]            # qator summasi — oddiy sotuv qatoridagi `amount` kabi chegirmasiz
        unit = number(get("unit_price"))                # kassa bilgan bir dona narxi (yangi kassa yuboradi)
        if unit is not None and Decimal(unit) > 0:
            extra["unit_price"] = unit
        if extra:
            money[pid] = extra
    return {"v": 1, "items": [
        {"product_id": p.product_id, "external_id": p.external_id, "name": p.name, "unit": p.unit,
         "quantity": str(p.quantity), "mode": p.mode, **money.get(p.product_id, {})}
        for p in parts_]}


def moves(snap: Optional[dict], line_quantity) -> dict[int, Decimal]:
    """Suratdagi «ayir» tovarlari: {tovar: qator miqdori × to'plamdagi miqdor} — sotuvda ombordan chiqadi,
    qaytarish / stornoda qaytadi. «Qo'sh» tovarlari qoldiqqa tegmaydi."""
    out: dict[int, Decimal] = {}
    for row in (snap or {}).get("items") or ():
        if row.get("mode") != SUBTRACT:
            continue
        try:
            pid, qty = int(row["product_id"]), Decimal(str(row["quantity"])) * Decimal(str(line_quantity))
        except Exception:  # noqa: BLE001 — buzuq surat sotuvni / qaytarishni yiqitmasin
            continue
        if qty:
            out[pid] = out.get(pid, ZERO) + qty
    return out


def for_1c(snap: Optional[dict], line_quantity) -> dict:
    """1C ga boradigan hujjat qatoriga qo'shimcha — FAQAT to'plam qatorida (oddiy qator payload'i o'zgarmaydi)."""
    if not snap:
        return {}
    rows = []
    for row in snap.get("items") or ():
        try:
            # 3 xona — javobdagi `total_quantity` bilan bir xil ko'rinish (qator miqdori qanday yozilganidan qat'i nazar)
            total = (Decimal(str(row["quantity"])) * Decimal(str(line_quantity))).quantize(Decimal("0.001"))
        except Exception:  # noqa: BLE001
            continue
        sold = sold_unit_price(row, total)
        rows.append({"product_id": row.get("product_id"), "product_external_id": row.get("external_id"),
                     "quantity": str(row.get("quantity")), "total_quantity": str(total), "mode": row.get("mode"),
                     # shu tovarning puli oddiy qatordagidek: `price` — BIR DONA narxi to'plam qoidasi bilan
                     # (`sold_unit_price`; suratdagi `price` — qator summasi — bu yerga CHIQMAYDI), `amount` —
                     # `total_quantity` uchun summa (chegirmasiz), to'langani = amount − discount; `unit_price` —
                     # do'kondagi o'z narxi (ustamasiz)
                     **({"unit_price": str(row["unit_price"])} if row.get("unit_price") is not None else {}),
                     **({"price": sold} if sold is not None else {}),
                     **{key: str(row[key]) for key in ("discount", "amount") if row.get(key) is not None}})
    return {"is_bundle": True, "bundle_items": rows}


def sold_unit_price(row: dict, total) -> Optional[str]:
    """Ichidagi tovarning BIR DONA narxi to'plam qoidasi bilan — 1C uchun, oddiy sotuv qatoridagi `price` (egasining
    talabi 2026-12-07): QIMMAT to'plamda ustama narx ichida (`amount` ÷ jami miqdor), ARZON / teng to'plamda do'kon
    narxining o'zi (farq `discount` da). `total` — shu tovarning qatordagi jami miqdori. 2 xonagacha yaxlitlanadi —
    aniq pul `amount` da. `amount` yo'q qatorda (pul bo'linmagan eski sotuv) — None."""
    try:
        amount, total = Decimal(str(row["amount"])), Decimal(str(total))
        if total <= 0:
            return None
        cents = Decimal("0.01")
        shop = row.get("unit_price")
        # do'kon narxi × miqdor aynan shu summani bersa — narx o'sha (mayda tortma miqdorda bo'lish yaxlitlab buzmasin)
        if shop is not None and (Decimal(str(shop)) * total).quantize(cents, rounding=ROUND_HALF_UP) == amount.quantize(cents):
            return str(Decimal(str(shop)).quantize(cents, rounding=ROUND_HALF_UP))
        return str((amount / total).quantize(cents, rounding=ROUND_HALF_UP))
    except Exception:  # noqa: BLE001 — buzuq surat hujjatni / javobni yiqitmasin
        return None


#: javobdagi kalitlar tartibi — oddiy sotuv qatoridagidek o'qilsin: miqdor → bir dona narxi → chegirma → summa
_ROW_ORDER = ("product_id", "external_id", "name", "unit", "quantity", "total_quantity", "mode",
              "unit_price", "price", "discount", "amount")


def for_response(snap: Optional[dict], line_quantity, *, old_amount: bool = True, onec: bool = False) -> Optional[dict]:
    """Javobdagi `bundle` — saqlangan surat + hisoblab beriladigan kalitlar (saqlangan surat O'ZGARMAYDI, nusxa qaytadi):

      * `total_quantity` — shu tovarning qatordagi JAMI miqdori (`quantity` × qator miqdori; 1C hujjatidagi nom);
      * `amount` — `old_amount` bo'lsa, `amount` yozilmagan eski sotuv suratida `price` dan. Qaytarishda berilmaydi
        (`old_amount=False`): eski qaytarishda `price` butun sotuv qatoriniki;
      * `onec` — 1C O'QIYDIGAN javob (`/branch-data/{kod}/sales`, `…/returns`): `price` — BIR DONA narxi to'plam qoidasi
        bilan (`sold_unit_price`), oddiy qatordagidek. Kassa o'qiydigan javobda (`/sales/`, `/returns/`) `onec` YO'Q —
        u yerda `price` qator summasi bo'lib qoladi (o'rnatilgan kassalar fiskal qaytarishni shundan bo'ladi).
    """
    rows = (snap or {}).get("items")
    if not isinstance(rows, list):
        return snap
    try:
        sets = Decimal(str(line_quantity))
    except Exception:  # noqa: BLE001
        sets = None

    def view(row):
        if not isinstance(row, dict):
            return row
        out = dict(row)
        if old_amount and out.get("price") is not None and "amount" not in out:
            out["amount"] = out["price"]
        if sets is not None and "total_quantity" not in out:
            try:
                out["total_quantity"] = str((Decimal(str(out["quantity"])) * sets).quantize(Decimal("0.001")))
            except Exception:  # noqa: BLE001 — buzuq surat javobni yiqitmasin
                pass
        if onec and out.get("amount") is not None:          # `amount` yo'q (pulsiz / eski qaytarish) — tegilmaydi
            sold = sold_unit_price(out, out.get("total_quantity"))
            if sold is not None:
                out["price"] = sold
        return {**{key: out[key] for key in _ROW_ORDER if key in out}, **out}

    return {**snap, "items": [view(row) for row in rows]}


# ----------------------------------------------------------------------------------------------- fiskal bo'linish

@dataclass(frozen=True)
class SplitLine:
    key: int                    # tovar id
    quantity: Decimal           # shu chek qatoridagi JAMI miqdor (to'plamlar soni × to'plamdagi miqdor)
    unit_price: Decimal         # do'kondagi bir dona narxi (so'm)


@dataclass(frozen=True)
class SplitResult:
    key: int
    quantity: Decimal
    price: Decimal              # fiskal `price`: BUTUN qator summasi (so'm), ustama shu yerga qo'shilgan
    discount: Decimal           # fiskal `discount`: qator chegirmasi (so'm)

    @property
    def net(self) -> Decimal:
        return self.price - self.discount


def _tiyin(value) -> int:
    return int((Decimal(str(value or 0)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _spread(amounts: list[int], rest: int, order: list[int], caps: Optional[list[int]] = None) -> None:
    """Qolgan tiyinlarni `order` bo'yicha bittadan tarqatadi (`caps` — har qator uchun yuqori chegara)."""
    guard = 0
    while rest > 0 and order and guard < len(order):
        guard = 0
        for index in order:
            if rest <= 0:
                break
            if caps is not None and amounts[index] >= caps[index]:
                guard += 1
                continue
            amounts[index] += 1
            rest -= 1


def split(total, lines: list[SplitLine], discount=0) -> list[SplitResult]:
    """To'plam qatori summasini ichidagi tovarlarga BIR XIL FOIZDA bo'ladi (fiskal chek qatorlari).

    `total` — to'plam qatorining chegirmasiz summasi (to'plam narxi × soni), `discount` — shu qatorga berilgan
    chegirma (aksiya + kassir). Qoida (egasi bilan kelishilgan):

      * do'kon narxlari yig'indisi B, to'plam summasi T;
      * T = B — har tovar o'z narxida;
      * T > B — USTAMA: har qator narxi T / B ga ko'paytiriladi;
      * T < B — CHEGIRMA: narx o'z holicha, har qatorga B − T ning shu qator ulushi chegirma bo'lib yoziladi;
      * qator chegirmasi (`discount`) ham shu ulushda tarqatiladi;
      * yaxlitlashdan qolgan tiyinlar eng katta qatordan boshlab bittadan qo'shiladi — Σ(price − discount) AYNAN
        `total − discount`.

    Hisob butun tiyinda — kassadagi `bundle_split.dart` bilan natija bayt-bayt bir xil bo'lishi uchun.
    """
    rows = [line for line in lines if Decimal(str(line.quantity or 0)) > 0]
    if not rows:
        return []
    total_t = max(0, _tiyin(total))
    discount_t = min(total_t, max(0, _tiyin(discount)))
    base = [int((Decimal(_tiyin(line.unit_price)) * Decimal(str(line.quantity)))
                .quantize(Decimal("1"), rounding=ROUND_HALF_UP)) for line in rows]
    base = [max(0, b) for b in base]
    whole = sum(base)
    if whole <= 0:
        # narxlar yo'q — miqdor bo'yicha teng ulush (yuklashda narxsiz tovar rad etiladi; bu faqat himoya)
        base = [int((Decimal(str(line.quantity)) * 1000).quantize(Decimal("1"), rounding=ROUND_HALF_UP)) or 1
                for line in rows]
        whole = sum(base)
        weights_only = True
    else:
        weights_only = False
    order = sorted(range(len(rows)), key=lambda i: (-base[i], i))
    if weights_only or total_t >= whole:
        price = [b * total_t // whole for b in base]
        _spread(price, total_t - sum(price), order)
        cut = [0] * len(rows)
    else:
        price = list(base)
        gap = whole - total_t
        cut = [b * gap // whole for b in base]
        _spread(cut, gap - sum(cut), order, caps=price)
    if discount_t > 0:
        net = [p - c for p, c in zip(price, cut)]
        net_total = sum(net)
        if net_total > 0:
            extra = [n * discount_t // net_total for n in net]
            _spread(extra, discount_t - sum(extra), sorted(range(len(rows)), key=lambda i: (-net[i], i)), caps=net)
            cut = [c + e for c, e in zip(cut, extra)]
    cents = Decimal("0.01")
    return [SplitResult(key=line.key, quantity=Decimal(str(line.quantity)),
                        price=(Decimal(price[i]) / 100).quantize(cents),
                        discount=(Decimal(cut[i]) / 100).quantize(cents))
            for i, line in enumerate(rows)]


def _som(tiyin: int) -> str:
    return str((Decimal(tiyin) / 100).quantize(Decimal("0.01")))


async def shop_prices(session: AsyncSession, product_ids: Iterable[int], *, company_id: Optional[int],
                      branch_id: Optional[int]) -> dict[int, Decimal]:
    """Tovarlarning do'kon narxi (so'm) — kassa tanlaydigan tartibda: o'z filiali → boshqa filial → filialsiz
    (kompaniyaniki umumiydan oldin). Narxi yo'q tovar lug'atda bo'lmaydi."""
    ids = {int(i) for i in product_ids}
    if not ids:
        return {}
    query = select(Price.product_id, Price.price, Price.company_id, Price.branch_id, Price.id).where(
        Price.product_id.in_(ids), Price.deleted_at.is_(None), Price.price > 0)
    if company_id is not None:
        query = query.where(or_(Price.company_id == company_id, Price.company_id.is_(None)))
    best: dict[int, tuple] = {}
    for pid, price, c_id, b_id, row_id in (await session.execute(query)).all():
        rank = 3 if (b_id is not None and b_id == branch_id) else 2 if b_id is not None else 1 if c_id is not None else 0
        key = (rank, -row_id)
        if pid not in best or key > best[pid][0]:
            best[pid] = (key, Decimal(price))
    return {pid: price for pid, (_key, price) in best.items()}


async def fill_split(session: AsyncSession, snaps: dict[int, dict], items, *, company_id: Optional[int],
                     branch_id: Optional[int]) -> None:
    """Suratda yetishmagan pulni server to'ldiradi — har to'plam sotuvida ichidagi tovarlarning `unit_price` / `price` /
    `discount` / `amount` bo'lsin (1C uchun). `snaps` — {qator indeksi: surat}, joyida to'ldiriladi:

      * kassa bo'linishni yubormagan qator (veb-kassa, 1C importi) — server o'zi hisoblaydi: qoida kassadagi bilan bitta
        (`split`), narx — sotuv paytidagi do'kon narxi (`shop_prices`);
      * kassa bo'linishni yuborgan, lekin bir dona narxini yubormagan (eski kassa) — faqat `unit_price` qo'shiladi
        (server yozib olgan paytdagi do'kon narxi). Kassa yuborgan sonlarga TEGILMAYDI — ular fiskal chekda ishlatilgan.

    Xatosi sotuvni rad etmaydi."""
    need = {index: snap for index, snap in snaps.items()
            if any(isinstance(row, dict) and row.get("unit_price") is None for row in snap.get("items") or ())}
    if not need:
        return
    try:
        async with session.begin_nested():
            prices = await shop_prices(session, {row["product_id"] for snap in need.values() for row in snap["items"]},
                                       company_id=company_id, branch_id=branch_id)
    except Exception:  # noqa: BLE001
        return
    for index, snap in need.items():
        try:
            if not any(row.get("price") is not None for row in snap["items"]):
                item = items[index]
                rows = [(row, Decimal(str(row["quantity"])) * Decimal(str(item.quantity))) for row in snap["items"]]
                rows = [(row, quantity) for row, quantity in rows if quantity > 0]     # `split` ham shularni oladi
                shares = split(item.amount, [SplitLine(key=row["product_id"], quantity=quantity,
                                                       unit_price=prices.get(row["product_id"], ZERO))
                                             for row, quantity in rows], getattr(item, "discount", 0) or 0)
                if len(shares) == len(rows):
                    for (row, _quantity), share in zip(rows, shares):
                        row.update(price=str(share.price), discount=str(share.discount), amount=str(share.price))
            for row in snap["items"]:
                if row.get("unit_price") is None and row["product_id"] in prices:
                    row["unit_price"] = str(prices[row["product_id"]])
        except Exception:  # noqa: BLE001 — bu kalitlar faqat ma'lumot
            continue


def for_edit(snap: Optional[dict], *, old_quantity, quantity, amount, discount=0) -> Optional[dict]:
    """Tahrirlangan to'plam qatorining surati (egasining talabi 2026-12-08: to'plamli chek tahrirlanadi — to'plamning
    soni, narxi, chegirmasi; TARKIB tahrirlanmaydi — u sotuv paytidagi suratdan, joriy katalogdan EMAS).

    Tarkib va miqdorlar o'zgarmaydi; ichidagi tovarlarning puli yangi qator summasiga QAYTA bo'linadi — o'sha `split`
    qoidasi (`amount` — qatorning chegirmasiz summasi, `discount` — chegirmasi). Tovar narxi — suratdagi `unit_price`;
    u yo'q eski suratda — sotilgan summadan (qator summasi ÷ eski jami miqdor: ulushlar o'sha bo'lib qoladi). Pulsiz
    suratga pul o'ylab topilmaydi. Hisob chiqmasa pul kalitlari OLIB TASHLANADI — noto'g'ri pul qolgandan ko'ra yo'qligi
    yaxshi (qaytarish shunda miqdor bo'yicha bo'linadi). Saqlangan surat o'zgarmaydi — nusxa qaytadi."""
    rows = (snap or {}).get("items")
    if not isinstance(rows, list) or not any(isinstance(row, dict) and row.get("price") is not None for row in rows):
        return snap
    try:
        old_sets, sets = Decimal(str(old_quantity)), Decimal(str(quantity))
        lines, targets = [], []
        for index, row in enumerate(rows):
            total = Decimal(str(row["quantity"])) * sets
            if total <= 0:
                continue                                    # `split` ham shularni tashlaydi
            unit = row.get("unit_price")
            if unit is None:
                sold = Decimal(str(row["quantity"])) * old_sets
                unit = Decimal(str(row.get("price") or 0)) / sold if sold > 0 else ZERO
            lines.append(SplitLine(key=index, quantity=total, unit_price=Decimal(str(unit))))
            targets.append(index)
        shares = split(amount, lines, discount or 0)
        if not shares or len(shares) != len(targets):
            raise ValueError("bo'linmadi")
        out = [dict(row) for row in rows]
        for index, share in zip(targets, shares):
            out[index].update(price=str(share.price), discount=str(share.discount), amount=str(share.price))
        return {**snap, "items": out}
    except Exception:  # noqa: BLE001 — tahrirni yiqitmaydi
        return {**snap, "items": [{key: value for key, value in row.items() if key not in ("price", "discount", "amount")}
                                  if isinstance(row, dict) else row for row in rows]}


def for_return(snap: Optional[dict], total) -> Optional[dict]:
    """Qaytarish qatorining surati: tarkib sotuvdagi, pul esa SHU qaytarish qatoriniki. `total` (qaytarish qatorining
    `amount` − `discount`, so'm) ichidagi tovarlarga sotuvda to'langan ulushda bo'linadi — kassadagi `scaleSetParts`
    qoidasi: `price` = `amount` — shu tovarga qaytgan summa, `discount` 0, jami AYNAN `total`. Sotuv surati pulsiz
    bo'lsa (eski sotuv) — o'zgarishsiz qaytadi: pul o'ylab topilmaydi."""
    rows = (snap or {}).get("items")
    if not isinstance(rows, list) or not any(isinstance(row, dict) and row.get("price") is not None for row in rows):
        return snap
    try:
        weights = [max(0, _tiyin(row.get("price")) - _tiyin(row.get("discount"))) if isinstance(row, dict) else 0
                   for row in rows]
        if sum(weights) <= 0:                               # sotuv 100% chegirmada — miqdor bo'yicha
            weights = [max(1, int(Decimal(str(row.get("quantity") or 0)) * 1000)) if isinstance(row, dict) else 0
                       for row in rows]
        whole, total_t = sum(weights), max(0, _tiyin(total))
        money = [weight * total_t // whole for weight in weights]
        _spread(money, total_t - sum(money), sorted(range(len(rows)), key=lambda i: (-weights[i], i)))
    except Exception:  # noqa: BLE001 — buzuq surat qaytarishni yiqitmasin
        return snap
    return {**snap, "items": [{**row, "price": _som(share), "discount": "0.00", "amount": _som(share)}
                              if isinstance(row, dict) else row for row, share in zip(rows, money)]}


# ----------------------------------------------------------------------------------------------- 1C dan yuklash

@dataclass
class Plan:
    """Bitta to'plam uchun tekshirilgan reja (`plan_from_1c` → `apply_plans`)."""

    ext: str
    items: Optional[list[tuple[int, Decimal, str]]] = None      # None — tarkibga tegilmaydi; [] — endi to'plam emas
    quantity: Optional[Decimal] = None                          # None — songa tegilmaydi
    warehouse_id: Optional[int] = None
    warnings: list[str] = field(default_factory=list)


def _ref(row: dict):
    """Ichidagi tovar havolasi: (ichki id, 1C kodi)."""
    from apps.sync.services import _norm_code

    raw_id = row.get("product_id")
    if raw_id is not None and str(raw_id).strip().isdigit():
        return int(str(raw_id).strip()), None
    code = _norm_code(row.get("product_external_id") or row.get("external_id") or row.get("product"))
    return None, code


async def _branch_allows_negative(session: AsyncSession, branch_id: Optional[int]) -> bool:
    """Filialning «1C ruxsat bergan tovar» qoidasi (`allow_negative_products`, standart yoqilgan)."""
    if branch_id is None:
        return True
    import json

    from apps.branch_setting.models import BranchSetting

    raw = (await session.execute(
        select(BranchSetting.value)
        .where(BranchSetting.branch_id == branch_id, BranchSetting.key == "allow_negative_products",
               BranchSetting.deleted_at.is_(None))
        .order_by(BranchSetting.version.desc()).limit(1))).scalar_one_or_none()
    if not raw:
        return True
    try:
        value = json.loads(raw)
    except Exception:  # noqa: BLE001
        return True
    return not (isinstance(value, dict) and value.get("enabled") is False)


async def _priced(session: AsyncSession, product_ids: set[int], *, company_id: Optional[int],
                  branch_id: Optional[int]) -> set[int]:
    """Narxi O'RNATILGAN tovarlar (> 0): filial narxi, kompaniyaning filialsiz narxi yoki umumiy narx."""
    if not product_ids:
        return set()
    scope = [Price.company_id.is_(None) & Price.branch_id.is_(None)]
    if branch_id is not None:
        scope.append(Price.branch_id == branch_id)
        if company_id is not None:
            scope.append((Price.company_id == company_id) & Price.branch_id.is_(None))
    elif company_id is not None:
        scope.append(Price.company_id == company_id)
    else:
        scope = [Price.id.is_not(None)]
    return set((await session.execute(
        select(Price.product_id).where(Price.product_id.in_(product_ids), Price.deleted_at.is_(None),
                                       Price.price > 0, or_(*scope)).distinct())).scalars().all())


async def _pick_warehouse(session: AsyncSession, bundle: dict, *, company_id: Optional[int],
                          branch_id: Optional[int]) -> tuple[Optional[Warehouse], Optional[str]]:
    """To'plam turgan ombor: so'rovdagi kod / id; berilmasa — filialning asosiy ombori yoki yagona ombor."""
    from apps.sync.services import _norm_code

    raw_id, code = bundle.get("warehouse_id"), _norm_code(bundle.get("warehouse_external_id"))
    query = select(Warehouse).where(Warehouse.deleted_at.is_(None))
    if code:
        found = (await session.execute(query.where(Warehouse.external_id == code))).scalar_one_or_none()
        return (found, None) if found is not None else (None, f"bundle warehouse {code} not found")
    if raw_id is not None and str(raw_id).strip().isdigit():
        found = (await session.execute(query.where(Warehouse.id == int(raw_id)))).scalar_one_or_none()
        return (found, None) if found is not None else (None, f"bundle warehouse {raw_id} not found")
    rows = (await session.execute(query.order_by(Warehouse.id))).scalars().all()
    if company_id is not None:
        rows = [w for w in rows if w.company_id in (company_id, None)]
    if branch_id is not None:
        own = [w for w in rows if w.branch_id == branch_id]
        rows = own or rows
    main = [w for w in rows if w.is_main]
    if len(main) == 1:
        return main[0], None
    if len(rows) == 1:
        return rows[0], None
    return None, "bundle warehouse required (warehouse_external_id)"


def _whole(value) -> Optional[Decimal]:
    from apps.sync.services import _dec_or_none

    number = _dec_or_none(value)
    if number is None:
        return None
    if number < 0 or number != number.to_integral_value():
        raise ValueError(str(value))
    return number


async def plan_from_1c(session: AsyncSession, entries: dict[str, dict], result, *, company_id: Optional[int],
                       branch_id: Optional[int]) -> tuple[dict[str, Plan], set[str]]:
    """PRODUCT paketidagi `bundle` kalitli tovarlarni TEKSHIRADI (hech narsa yozmaydi).

    Qaytaradi: (qabul qilingan rejalar, rad etilgan 1C kodlari). Rad etilgan tovar paketdan chiqariladi — o'zi ham
    yozilmaydi («to'plam qabul qilinmadi»), sababi `result.errors` da.
    """
    from apps.sync.services import _dec_or_none, _flag, _norm_code

    plans: dict[str, Plan] = {}
    rejected: set[str] = set()

    def refuse(ext: str, reason: str) -> None:
        result.errors.append(f"product {ext}: {reason}")
        rejected.add(ext)

    # --- 1) shakl: obyekt, tarkib, son
    parsed: dict[str, dict] = {}
    for ext, item in entries.items():
        bundle = item.get("bundle")
        if not isinstance(bundle, dict):
            refuse(ext, "bundle must be an object")
            continue
        raw_items = bundle.get("items", None)
        if raw_items is not None and not isinstance(raw_items, list):
            refuse(ext, "bundle items must be a list")
            continue
        if raw_items is not None and len(raw_items) > MAX_ITEMS:
            refuse(ext, f"bundle has too many items (max {MAX_ITEMS})")
            continue
        try:
            quantity = _whole(bundle.get("quantity"))
        except ValueError:
            refuse(ext, f"bundle quantity must be a whole number >= 0: {bundle.get('quantity')}")
            continue
        rows, bad = [], None
        for row in raw_items or ():
            if not isinstance(row, dict):
                bad = f"bundle item must be an object: {row}"
                break
            pid, code = _ref(row)
            if pid is None and not code:
                bad = f"bundle item needs product_external_id: {row}"
                break
            try:
                qty = _dec_or_none(row.get("quantity"))
            except ValueError:
                qty = None
            if qty is None or qty <= 0:
                bad = f"bundle item {code or pid} quantity must be > 0: {row.get('quantity')}"
                break
            try:
                mode = parse_mode(row.get("mode"))
            except ValueError:
                bad = f"bundle item {code or pid} mode must be SUBTRACT or ADD: {row.get('mode')}"
                break
            rows.append((pid, code, qty.quantize(Decimal("0.001")), mode))
        if bad:
            refuse(ext, bad)
            continue
        try:
            marked, weighted = _flag(item.get("is_marked")), _flag(item.get("is_weighted"))
        except ValueError:
            marked = weighted = None            # bayroq xatosini `upsert_products` o'zi aytadi
        parsed[ext] = {"bundle": bundle, "rows": rows if raw_items is not None else None, "quantity": quantity,
                       "marked": marked, "weighted": weighted}
    if not parsed:
        return plans, rejected

    # --- 2) havolalar: to'plamlarning o'zi va ichidagi tovarlar (2 so'rov)
    own = {row.external_id: row for row in (await session.execute(
        select(Product.id, Product.external_id, Product.is_bundle, Product.is_marked, Product.is_weighted)
        .where(Product.external_id.in_(list(parsed))))).all()}
    codes = {code for p in parsed.values() for _pid, code, _q, _m in (p["rows"] or ()) if code}
    ids = {pid for p in parsed.values() for pid, _code, _q, _m in (p["rows"] or ()) if pid is not None}
    found = (await session.execute(
        select(Product.id, Product.external_id, Product.name, Product.is_bundle, Product.is_marked,
               Product.is_active, Product.mxik_code, Product.allow_negative, Product.deleted_at)
        .where(or_(Product.external_id.in_(list(codes)) if codes else False,
                   Product.id.in_(list(ids)) if ids else False)))).all() if (codes or ids) else []
    by_code = {row.external_id: row for row in found if row.external_id}
    by_id = {row.id: row for row in found}
    # bu to'plamlar boshqa to'plam ICHIDA turibdimi (to'plam ichida to'plam bo'lmaydi)
    own_ids = [row.id for row in own.values()]
    inside = set((await session.execute(
        select(ProductBundleItem.product_id)
        .where(ProductBundleItem.product_id.in_(own_ids), ProductBundleItem.deleted_at.is_(None))
    )).scalars().all()) if own_ids else set()

    # --- 3) har to'plam: tarkib qoidalari
    checked: dict[str, dict] = {}
    for ext, p in parsed.items():
        me = own.get(ext)
        marked = p["marked"] if p["marked"] is not None else bool(me.is_marked if me else False)
        weighted = p["weighted"] if p["weighted"] is not None else bool(me.is_weighted if me else False)
        dissolving = p["rows"] is not None and not p["rows"]
        if not dissolving and (marked or weighted):
            refuse(ext, "bundle product cannot be marked or weighted")
            continue
        if p["rows"] is None and not (me and me.is_bundle):
            refuse(ext, "bundle items required")
            continue
        if not dissolving and me is not None and me.id in inside:
            refuse(ext, "bundle is already an item of another bundle")
            continue
        comps: dict[int, tuple[Decimal, str]] = {}
        bad = None
        for pid, code, qty, mode in p["rows"] or ():
            row = by_id.get(pid) if pid is not None else by_code.get(code)
            label = code or pid
            if (code is not None and code == ext) or (me is not None and pid is not None and pid == me.id):
                bad = f"bundle item {label} is the bundle itself"
            elif row is None or row.deleted_at is not None:
                bad = f"bundle item {label} not found"
            elif me is not None and row.id == me.id:
                bad = f"bundle item {label} is the bundle itself"
            elif row.is_bundle or (row.external_id in parsed and not (parsed[row.external_id]["rows"] == [])):
                bad = f"bundle item {label} is a bundle"
            elif not row.is_active:
                bad = f"bundle item {label} is inactive"
            elif row.is_marked:
                bad = f"bundle item {label} is marked"
            elif not (row.mxik_code or "").strip():
                bad = f"bundle item {label} has no mxik_code"
            elif row.id in comps:
                bad = f"bundle item {label} is listed twice"
            if bad:
                break
            comps[row.id] = (qty, mode)
        if bad:
            refuse(ext, bad)
            continue
        checked[ext] = {**p, "me": me, "comps": comps if p["rows"] is not None else None}
    if not checked:
        return plans, rejected

    # --- 4) ombor, narx, qoldiq
    for ext, p in checked.items():
        me, bundle = p["me"], p["bundle"]
        plan = Plan(ext=ext, quantity=p["quantity"])
        comps = p["comps"]
        if comps is not None:
            plan.items = [(pid, qty, mode) for pid, (qty, mode) in comps.items()]
        warehouse = None
        if plan.quantity is not None:
            warehouse, problem = await _pick_warehouse(session, bundle, company_id=company_id, branch_id=branch_id)
            if warehouse is None:
                refuse(ext, problem or "bundle warehouse required (warehouse_external_id)")
                continue
            plan.warehouse_id = warehouse.id
        if comps is None:                                    # tarkib o'zgarmaydi — amaldagi tarkib bo'yicha tekshiriladi
            current = (await parts(session, [me.id])).get(me.id, [])
            comps = {part.product_id: (part.quantity, part.mode) for part in current}
        if not comps:                                        # endi to'plam emas — tekshiradigan narsa yo'q
            plans[ext] = plan
            continue
        price_branch = warehouse.branch_id if warehouse is not None else branch_id
        priced = await _priced(session, set(comps), company_id=company_id, branch_id=price_branch)
        missing = [pid for pid in comps if pid not in priced]
        if missing:
            label = by_id[missing[0]].external_id or missing[0] if missing[0] in by_id else missing[0]
            refuse(ext, f"bundle item {label} has no price")
            continue
        # «ayir» tovarlari: yangi band eski banddan oshgan qismiga bo'sh qoldiq yetishi kerak
        targets: dict[int, Decimal] = {}                     # ombor → to'plamlarning yangi soni
        have: dict[int, Decimal] = {}
        if me is not None:
            have = {int(wid): Decimal(qty) for wid, qty in (await session.execute(
                select(Stock.warehouse_id, Stock.quantity).where(Stock.product_id == me.id,
                                                                  Stock.deleted_at.is_(None)))).all()}
        targets.update({wid: max(ZERO, qty) for wid, qty in have.items()})
        if plan.quantity is not None:
            targets[warehouse.id] = plan.quantity
        old_parts = {part.product_id: part for part in (await parts(session, [me.id])).get(me.id, [])} if me else {}
        subtract = [pid for pid, (_qty, mode) in comps.items() if mode == SUBTRACT]
        refused = False
        for wid, count in targets.items():
            if count <= 0 or not subtract:
                continue
            stock_now = dict((await session.execute(
                select(Stock.product_id, Stock.quantity)
                .where(Stock.warehouse_id == wid, Stock.product_id.in_(subtract), Stock.deleted_at.is_(None)))).all())
            band_now = await reserved(session, product_ids=subtract, warehouse_ids=[wid])
            branch_of = (await session.execute(
                select(Warehouse.branch_id, Warehouse.external_id, Warehouse.name).where(Warehouse.id == wid))).first()
            rule_on = await _branch_allows_negative(session, branch_of.branch_id if branch_of else None)
            for pid in subtract:
                old = old_parts.get(pid)
                was = (max(ZERO, have.get(wid, ZERO)) * old.quantity) if (old and old.mode == SUBTRACT) else ZERO
                need = count * comps[pid][0] - was
                if need <= 0:
                    continue
                free = Decimal(stock_now.get(pid, 0) or 0) - band_now.get((pid, wid), ZERO)
                if need <= free:
                    continue
                row = by_id.get(pid)
                label = (row.external_id if row is not None else None) or pid
                where = (branch_of.external_id or branch_of.name or wid) if branch_of else wid
                if row is not None and row.allow_negative and rule_on:
                    plan.warnings.append(
                        f"tovar {ext}: to'plamdagi {label} uchun {where} omborda bo'sh qoldiq yetmaydi "
                        f"(bor {_num(free)}, kerak {_num(need)}) — tovarda qoldiqsiz sotishga ruxsat borligi uchun "
                        f"qabul qilindi (minusga)")
                    continue
                refuse(ext, f"not enough stock for bundle item {label} in warehouse {where}: "
                            f"have {_num(free)}, need {_num(need)}")
                refused = True
                break
            if refused:
                break
        if refused:
            continue
        plans[ext] = plan
    return plans, rejected


def _num(value: Decimal) -> str:
    text = format(Decimal(value).normalize(), "f")
    return text if text not in ("-0", "") else "0"


async def _touch_stocks(session: AsyncSession, product_ids: Iterable[int], warehouse_ids: Optional[Iterable[int]],
                        now: datetime) -> None:
    """Bandi o'zgargan tovarlarning qoldiq qatorlari «o'zgardi» deb belgilanadi (ORM orqali — jonli hodisa ham
    chiqadi): kassa keyingi deltada yangi «qoldiq − band» ni oladi. Miqdor o'zgarmaydi."""
    ids = {int(i) for i in product_ids}
    if not ids:
        return
    query = select(Stock).where(Stock.product_id.in_(ids), Stock.deleted_at.is_(None))
    if warehouse_ids is not None:
        query = query.where(Stock.warehouse_id.in_({int(w) for w in warehouse_ids}))
    for row in (await session.execute(query)).scalars().all():
        row.updated_at = now


async def _ensure_stock_rows(session: AsyncSession, product_ids: Iterable[int], warehouse_id: int) -> None:
    """«Ayir» tovarining shu omborda qoldiq qatori bo'lsin (0 bilan) — aks holda kassaga bandi yetib bormaydi."""
    ids = {int(i) for i in product_ids}
    if not ids:
        return
    present = set((await session.execute(
        select(Stock.product_id).where(Stock.warehouse_id == warehouse_id, Stock.product_id.in_(ids)))).scalars().all())
    for pid in sorted(ids - present):
        session.add(Stock(product_id=pid, warehouse_id=warehouse_id, quantity=ZERO))
    if ids - present:
        await session.flush()


async def save_items(session: AsyncSession, bundle_id: int, items: list[tuple[int, Decimal, str]],
                     now: datetime) -> None:
    """Tarkibni saqlaydi: ro'yxatdagilar yoziladi / tiriladi, qolganlari yopiladi (`deleted_at`). Bo'sh ro'yxat —
    tovar endi to'plam emas."""
    existing = {row.product_id: row for row in (await session.execute(
        select(ProductBundleItem).where(ProductBundleItem.bundle_id == bundle_id))).scalars().all()}
    touched: set[int] = set()
    for position, (pid, qty, mode) in enumerate(items):
        row = existing.get(pid)
        if row is None:
            session.add(ProductBundleItem(bundle_id=bundle_id, product_id=pid, quantity=qty, mode=mode,
                                          position=position, created_at=now, updated_at=now))
            touched.add(pid)
            continue
        if row.deleted_at is not None or Decimal(row.quantity) != qty or row.mode != mode:
            touched.add(pid)
        row.quantity, row.mode, row.position, row.deleted_at, row.updated_at = qty, mode, position, None, now
    wanted = {pid for pid, _q, _m in items}
    for pid, row in existing.items():
        if pid not in wanted and row.deleted_at is None:
            row.deleted_at = row.updated_at = now
            touched.add(pid)
    await session.execute(update(Product).where(Product.id == bundle_id)
                          .values(is_bundle=bool(items), updated_at=now))
    await session.flush()
    await _touch_stocks(session, touched, None, now)


async def set_count(session: AsyncSession, bundle_id: int, warehouse_id: int, quantity: Decimal, *, ext: str,
                    now: datetime) -> Decimal:
    """To'plamlar sonini (shu ombordagi qoldig'ini) `quantity` ga tenglaydi. Qaytaradi: o'zgarish (delta).

    Faqat to'plamning O'Z qoldig'i o'zgaradi: «ayir» tovarlarining bandi shundan hisoblanadi (o'zi ko'payadi /
    bo'shaydi), «qo'sh» tovarlariga tegilmaydi (qoldiqqa qo'shish — faqat `break_bundle`).
    """
    from apps.warehouse.services import apply_stock_change

    current = (await session.execute(
        select(Stock.quantity).where(Stock.product_id == bundle_id, Stock.warehouse_id == warehouse_id)
        .with_for_update())).scalar_one_or_none()
    delta = Decimal(quantity) - Decimal(current or 0)
    comps = (await parts(session, [bundle_id])).get(bundle_id, [])
    subtract = [p.product_id for p in comps if p.mode == SUBTRACT]
    await _ensure_stock_rows(session, subtract, warehouse_id)
    if delta == 0 and current is not None:
        return ZERO
    await apply_stock_change(
        session, product_id=bundle_id, warehouse_id=warehouse_id, delta=delta,
        movement_type=MovementType.BUNDLE_ASSEMBLE, document_type=DOC_ASSEMBLE, document_id=str(ext)[:100],
        note=f"To'plamlar soni 1C dan: {_num(Decimal(current or 0))} → {_num(Decimal(quantity))}")
    await _touch_stocks(session, subtract, [warehouse_id], now)
    return delta


async def apply_plans(session: AsyncSession, plans: dict[str, Plan], product_ids: dict[str, int], result,
                      now: datetime) -> None:
    """Tekshirilgan rejalarni yozadi (tovarlar allaqachon upsert qilingan)."""
    for ext, plan in plans.items():
        bundle_id = product_ids.get(ext)
        if bundle_id is None:
            continue
        if plan.items is not None:
            await save_items(session, bundle_id, plan.items, now)
        if plan.quantity is not None and plan.warehouse_id is not None:
            await set_count(session, bundle_id, plan.warehouse_id, plan.quantity, ext=ext, now=now)
        result.warnings.extend(plan.warnings)


async def break_bundles(session: AsyncSession, items: list[dict], default_company_id: Optional[int] = None,
                        default_branch_id: Optional[int] = None):
    """1C `BUNDLE_BREAK` — to'plamni SOCHIB YUBORISH (asliga qaytarish), hujjat raqami bo'yicha idempotent.

    Element: `document_id` (majburiy), `product_external_id` (to'plam), `quantity` (nechta to'plam sochildi, butun,
    > 0), `warehouse_external_id` (bitta ombor bo'lsa shart emas), ixtiyoriy `quantity_after` (sochilgandan keyin
    qolgan to'plamlar soni — berilsa to'plam qoldig'i shunga tenglanadi: PRODUCT bilan kelgan son bilan tartibga
    bog'liq bo'lmaydi).

    Ta'siri: to'plamlar soni kamayadi; «ayir» tovarlarining bandi bo'shaydi (98 → 100); «qo'sh» tovarlari qoldiqqa
    QO'SHILADI (100 → 102). O'sha `document_id` qayta kelsa — hech narsa takrorlanmaydi.
    """
    from apps.sync.services import UpsertResult, _dec_or_none, _norm_code
    from apps.warehouse.models import StockMovement
    from apps.warehouse.services import apply_stock_change

    result = UpsertResult()
    now = datetime.now()
    for item in items:
        if not isinstance(item, dict):
            result.errors.append(f"bundle_break: invalid item: {item}")
            continue
        doc = _norm_code(item.get("document_id"))
        code = _norm_code(item.get("product_external_id") or item.get("external_id"))
        if not doc:
            result.errors.append(f"bundle_break: document_id required: {item}")
            continue
        try:
            quantity = _whole(item.get("quantity"))
            after = _whole(item.get("quantity_after"))
        except ValueError:
            result.errors.append(f"bundle_break {doc}: quantity must be a whole number > 0: {item.get('quantity')}")
            continue
        if quantity is None or quantity <= 0:
            result.errors.append(f"bundle_break {doc}: quantity must be a whole number > 0: {item.get('quantity')}")
            continue
        query = select(Product).where(Product.deleted_at.is_(None))
        if code:
            query = query.where(Product.external_id == code)
        elif str(item.get("product_id") or "").isdigit():
            query = query.where(Product.id == int(item["product_id"]))
        else:
            result.errors.append(f"bundle_break {doc}: product_external_id required")
            continue
        bundle = (await session.execute(query)).scalar_one_or_none()
        if bundle is None:
            result.errors.append(f"bundle_break {doc}: product {code or item.get('product_id')} not found")
            continue
        if not bundle.is_bundle:
            result.errors.append(f"bundle_break {doc}: product {code or bundle.id} is not a bundle")
            continue
        warehouse, problem = await _pick_warehouse(session, item, company_id=default_company_id,
                                                   branch_id=default_branch_id)
        if warehouse is None:
            result.errors.append(f"bundle_break {doc}: {problem}")
            continue
        done = (await session.execute(
            select(StockMovement.id).where(StockMovement.document_type == DOC_BREAK, StockMovement.document_id == doc,
                                           StockMovement.deleted_at.is_(None)).limit(1))).scalar_one_or_none()
        if done is not None:                                 # shu hujjat allaqachon qo'llangan
            result.updated += 1
            result.warnings.append(f"to'plamni sochish {doc}: bu hujjat allaqachon qo'llangan — hech narsa o'zgarmadi")
            continue
        current = Decimal((await session.execute(
            select(Stock.quantity).where(Stock.product_id == bundle.id, Stock.warehouse_id == warehouse.id)
            .with_for_update())).scalar_one_or_none() or 0)
        if after is None and quantity > max(ZERO, current):
            result.errors.append(
                f"bundle_break {doc}: only {_num(max(ZERO, current))} bundles of {code or bundle.id} in warehouse "
                f"{warehouse.external_id or warehouse.id}, cannot break {_num(quantity)}")
            continue
        delta = (after - current) if after is not None else -quantity
        comps = (await parts(session, [bundle.id])).get(bundle.id, [])
        note = f"To'plam sochildi: {bundle.name} × {_num(quantity)}"
        # to'plamning o'zi — hujjat belgisi shu qatorda (o'zgarish 0 bo'lsa ham: takror yuborish shundan taniladi)
        await apply_stock_change(session, product_id=bundle.id, warehouse_id=warehouse.id, delta=delta,
                                 movement_type=MovementType.BUNDLE_BREAK, document_type=DOC_BREAK, document_id=doc,
                                 note=note)
        for part in sorted((p for p in comps if p.mode == ADD), key=lambda p: p.product_id):
            await apply_stock_change(session, product_id=part.product_id, warehouse_id=warehouse.id,
                                     delta=part.quantity * quantity, movement_type=MovementType.BUNDLE_BREAK,
                                     document_type=DOC_BREAK, document_id=doc, note=note)
        await _touch_stocks(session, [p.product_id for p in comps if p.mode == SUBTRACT], [warehouse.id], now)
        result.created += 1
    return result
