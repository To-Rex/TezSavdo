"""Qoldiq analizi: `docs/qoldiqshablon.xlsx` shaklidagi fayl bazadagi tovarlar,
narxlar va qoldiqlar bilan solishtiriladi.

Fayl ustunlari (sarlavha matni bo'yicha topiladi, tartibi muhim emas):
Код · Товар · PLU код · Вес (кг.) · Родитель · Ед изм · Все штрих кода ·
Категория · MXIK код · Активный · Маркировка · Весовой · Приходная цена ·
Цена продажи · Количество Остаток.

Tovar topish tartibi: «Код» = tovarning 1C kodi (external_id) → shtrix-kod →
nom (bir ma'noli bo'lsa). Qoldiq — tanlangan ombor (yoki kompaniyaning hamma
ombori) bo'yicha yig'indi. Farq = fayl − baza: manfiy — kamomat (bazada
ko'proq yozilgan), musbat — ortiqcha. Qatorning muammolari — narx, tannarx,
MXIK, shtrix-kod, bayroq, birlik, nom, kategoriya, PLU farqlari.

Fayl o'rniga 1C qatorlarni JSON bilan ham yuboradi (`POST /api/v1/stock-analysis/`,
`parse_items`): kalitlar — o'sha ustun nomlari yoki API nomlari (`code`, `qty`, …),
qatorlar fayldagidek o'qiladi va solishtiriladi.
"""
import asyncio
import hashlib
import io
import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Optional

from sqlalchemy import func, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.product.models import Category, Price, Product, ProductBarcode, ScaleSlot
from apps.stock_analysis.models import StockAnalysis, StockAnalysisRow
from apps.warehouse.models import Stock, Warehouse

# Sarlavha → kalit: pastki registrda, bo'shliqsiz solishtiriladi; birinchi
# mos kelgan variant oladi (sinonimlar 1C/Excel eksportlarining farqlari uchun).
HEADERS: dict[str, tuple[str, ...]] = {
    "code": ("код", "code", "kod", "1ckod", "1cкод"),
    "name": ("товар", "наименование", "название", "name", "nomi", "tovar"),
    "plu": ("pluкод", "plu", "plukod"),
    "weight": ("вес(кг.)", "вес(кг)", "вес", "og'irlik", "ogirlik"),
    "parent": ("родитель", "parent", "otakategoriya"),
    "unit": ("едизм", "ед.изм", "ед.изм.", "единица", "unit", "birlik"),
    "barcodes": ("всештрихкода", "штрихкод", "штрихкода", "штрих-код", "barcode", "barcodes", "shtrixkod", "shtrix-kod"),
    "category": ("категория", "category", "kategoriya"),
    "mxik": ("mxikкод", "mxik", "икпу", "ikpu", "mxikkod"),
    "active": ("активный", "активен", "active", "faol"),
    "marked": ("маркировка", "marked", "markirovka"),
    "weighted": ("весовой", "weighted", "tarozili"),
    "cost": ("приходнаяцена", "приход", "cost", "costprice", "tannarx", "kirimnarx", "kirimnarxi"),
    "price": ("ценапродажи", "цена", "price", "sotuvnarxi", "narx"),
    "qty": ("количествоостаток", "остаток", "количество", "qty", "quantity", "qoldiq", "miqdor"),
}

# API (JSON) uchun qo'shimcha kalit nomlari — 1C'ning boshqa so'rovlaridagi atamalar bilan bir xil.
# Kalit `HEADERS` dagi sarlavha bo'lsa ham bo'ladi («Код», «Количество Остаток», …).
ITEM_ALIASES: dict[str, tuple[str, ...]] = {
    "code": ("external_id", "product_external_id", "product_code"),
    "name": ("product_name",),
    "plu": ("scale_plu",),
    "weight": ("weight_kg",),
    "parent": ("parent_name",),
    "unit": ("unit_name",),
    "barcodes": ("barcode",),
    "category": ("category_name",),
    "mxik": ("mxik_code", "ikpu_code"),
    "active": ("is_active",),
    "marked": ("is_marked",),
    "weighted": ("is_weighted",),
    "cost": ("cost_price", "purchase_price"),
    "price": ("sale_price", "retail_price"),
    "qty": ("stock", "balance"),
}

# Manba: None — admin panelda yuklangan Excel; API — 1C yuborgan qatorlar
SOURCE_API = "1C_API"
SOURCE_LABELS = {None: "Excel", SOURCE_API: "1C API"}

KIND_LABELS = {
    "shortage": "Kamomat",
    "surplus": "Ortiqcha",
    "match": "Mos",
    "no_qty": "Miqdorsiz",
    "not_found": "Bazada topilmadi",
    "db_only": "Faylda yo'q",
}

ISSUE_LABELS = {
    "price": "Sotuv narxi farqi",
    "price_missing": "Bazada narx yo'q",
    "cost": "Tannarx farqi",
    "cost_missing": "Bazada tannarx yo'q",
    "mxik": "MXIK farqi",
    "mxik_missing": "Bazada MXIK yo'q",
    "barcode_new": "Faylda yangi shtrix-kod",
    "barcode_extra": "Bazada ortiqcha shtrix-kod",
    "active": "Faollik farqi",
    "marked": "Markirovka belgisi farqi",
    "weighted": "Tarozili belgisi farqi",
    "unit": "Birlik farqi",
    "name": "Nom farqi",
    "category": "Kategoriya farqi",
    "plu": "PLU farqi",
    "dup": "Faylda takror",
    "no_stock_row": "Bazada qoldiq yozilmagan",
}

_TRUE = {"да", "ha", "yes", "true", "1", "y", "д", "истина", "+"}
_FALSE = {"нет", "yo'q", "yoq", "no", "false", "0", "n", "н", "ложь", "-", ""}
_MXIK_RE = re.compile(r"^\d{17}$")


@dataclass
class ParseResult:
    rows: list[dict] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    columns: dict[str, int] = field(default_factory=dict)
    skipped: int = 0


def _norm_header(v: Any) -> str:
    return re.sub(r"\s+", "", str(v or "")).lower()


def _text(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def _dec(v: Any) -> Optional[Decimal]:
    if v is None:
        return None
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float, Decimal)):
        try:
            return Decimal(str(v))
        except InvalidOperation:
            return None
    s = str(v).strip().replace(" ", "").replace(" ", "").replace(",", ".")
    if not s:
        return None
    try:
        return Decimal(s)
    except InvalidOperation:
        return None


def _flag(v: Any) -> Optional[bool]:
    if v is None:
        return None
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    if s in _TRUE:
        return True
    if s in _FALSE:
        return None if s == "" else False
    return None


def norm_code(v: Any) -> str:
    """1C kodi: `78`, `78.0`, ` 0078 ` → `78`; harfli kodlar — qisqartirilgan holda."""
    s = _text(v)
    if re.fullmatch(r"\d+", s):
        return str(int(s))
    return s


def norm_mxik(v: Any) -> str:
    s = re.sub(r"\D", "", _text(v))
    if s and len(s) < 17:
        s = s.zfill(17)
    return s


def split_barcodes(v: Any) -> list[str]:
    out: list[str] = []
    for part in re.split(r"[,;|/\s]+", _text(v)):
        p = part.strip()
        if re.fullmatch(r"\d+\.0", p):
            p = p[:-2]
        if p and p not in out:
            out.append(p)
    return out


def parse_workbook(data: bytes) -> ParseResult:
    """Fayl baytlari → qatorlar (normallashtirilgan) + ustun xaritasi."""
    try:
        import openpyxl  # noqa: WPS433 — faqat shu yerda kerak
    except ImportError as e:  # pragma: no cover
        raise RuntimeError("openpyxl o'rnatilmagan") from e
    result = ParseResult()
    try:
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as e:  # noqa: BLE001 — xlsx emas / buzilgan
        result.errors.append(f"Fayl o'qilmadi (xlsx kutiladi): {str(e)[:120]}")
        return result
    ws = wb.worksheets[0]
    cols: dict[str, int] = {}
    header_at = None
    for r_no, raw in enumerate(ws.iter_rows(values_only=True), 1):
        cells = list(raw)
        if header_at is None:
            normed = [_norm_header(c) for c in cells]
            found: dict[str, int] = {}
            for key, variants in HEADERS.items():
                for i, h in enumerate(normed):
                    if h and h in variants and i not in found.values():
                        found[key] = i
                        break
            if "name" in found and ("code" in found or "barcodes" in found):
                cols, header_at = found, r_no
            continue
        if all(c is None or str(c).strip() == "" for c in cells):
            continue

        def cell(key):
            i = cols.get(key)
            return cells[i] if i is not None and i < len(cells) else None

        row = _row(r_no, cell)
        if not row["code"] and not row["name"] and not row["barcodes"]:
            result.skipped += 1
            continue
        result.rows.append(row)
    if header_at is None:
        result.errors.append("Sarlavha topilmadi: «Код», «Товар», «Количество Остаток» ustunli qator kutiladi (docs/qoldiqshablon.xlsx)")
    result.columns = cols
    return result


def _row(r_no: int, cell) -> dict:
    """Bitta qator (fayl katagi yoki JSON qiymati `cell(key)` dan) → normallashtirilgan ko'rinish."""
    return {
        "row_no": r_no,
        "code": norm_code(cell("code")),
        "name": _text(cell("name")),
        "plu": _dec(cell("plu")),
        "weight": _dec(cell("weight")),
        "parent": _text(cell("parent")),
        "unit": _text(cell("unit")),
        "barcodes": split_barcodes(cell("barcodes")),
        "category": _text(cell("category")),
        "mxik": norm_mxik(cell("mxik")),
        "active": _flag(cell("active")),
        "marked": _flag(cell("marked")),
        "weighted": _flag(cell("weighted")),
        "cost": _dec(cell("cost")),
        "price": _dec(cell("price")),
        "qty": _dec(cell("qty")),
    }


def _item_keys() -> dict[str, tuple[str, int]]:
    """JSON kaliti (normallashtirilgan) → (maydon, ustunlik): avval API nomi, keyin sarlavha variantlari."""
    out: dict[str, tuple[str, int]] = {}
    for key, variants in HEADERS.items():
        names = (key,) + ITEM_ALIASES.get(key, ()) + variants
        for prio, name in enumerate(names):
            out.setdefault(_norm_header(name), (key, prio))
    return out


_ITEM_KEYS = _item_keys()
ITEM_ERRORS_MAX = 50


def parse_items(items: list) -> ParseResult:
    """1C yuborgan qatorlar (JSON obyektlar) → fayl qatorlari bilan bir xil ko'rinish. Kalitlar — API nomlari
    (`code`, `name`, `qty`, …, `ITEM_ALIASES`) yoki fayl sarlavhalari («Код», «Количество Остаток», …); katta-kichik
    harf va bo'shliq farqsiz, noma'lum kalit e'tiborsiz. Bir maydon bir necha nom bilan kelsa — ustunrog'i (API nomi).
    `barcodes` — ro'yxat yoki vergul bilan matn. Qator raqami — ro'yxatdagi o'rni (1 dan)."""
    result = ParseResult()
    seen: dict[str, int] = {}
    bad = 0
    for n, item in enumerate(items, 1):
        if not isinstance(item, dict):
            bad += 1
            if bad <= ITEM_ERRORS_MAX:
                result.errors.append(f"{n}-qator: JSON obyekt kutiladi")
            result.skipped += 1
            continue
        if all(v is None or (isinstance(v, str) and not v.strip()) for v in item.values()):
            continue  # bo'sh qator — fayldagi kabi hisobga olinmaydi
        picked: dict[str, tuple[int, Any]] = {}
        for k, v in item.items():
            hit = _ITEM_KEYS.get(_norm_header(k))
            if hit is None or v is None or (isinstance(v, str) and not v.strip()):
                continue
            key, prio = hit
            if isinstance(v, (list, tuple)):
                v = ",".join(_text(x) for x in v if x is not None)
            if key not in picked or prio < picked[key][0]:
                picked[key] = (prio, v)
        for key in picked:
            seen[key] = seen.get(key, 0) + 1
        row = _row(n, lambda key: picked[key][1] if key in picked else None)
        if not row["code"] and not row["name"] and not row["barcodes"]:
            result.skipped += 1
            continue
        result.rows.append(row)
    if bad > ITEM_ERRORS_MAX:
        result.errors.append(f"… yana {bad - ITEM_ERRORS_MAX} ta qator obyekt emas")
    if not result.rows:
        result.errors.append("Qatorlar bo'sh: har qatorda kamida `code` (1C kodi), `name` yoki `barcodes` bo'lishi kerak")
    result.columns = seen
    return result


def payload_hash(*parts: Any) -> str:
    """So'rov mazmunining izi: bir xil `external_id` qayta kelganda — xuddi shu ma'lumotmi yoki boshqami."""
    raw = json.dumps(parts, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _d(v) -> Optional[Decimal]:
    return None if v is None else Decimal(str(v))


def _json(v):
    if isinstance(v, Decimal):
        return format(v.normalize(), "f") if v == v.to_integral() else format(v, "f")
    if isinstance(v, datetime):
        return v.isoformat()
    return v


async def scope_warehouses(session: AsyncSession, company_id: Optional[int], warehouse_id: Optional[int]) -> dict[int, str]:
    """Analiz qamrovidagi omborlar: tanlangan bittasi yoki kompaniyaning hammasi (id → nom)."""
    wq = select(Warehouse.id, Warehouse.name).where(Warehouse.deleted_at.is_(None))
    if company_id is not None:
        wq = wq.where((Warehouse.company_id == company_id) | Warehouse.company_id.is_(None))
    if warehouse_id is not None:
        wq = wq.where(Warehouse.id == warehouse_id)
    return dict((await session.execute(wq.order_by(Warehouse.name))).all())


async def _load_catalog(session: AsyncSession, company_id: Optional[int], warehouse_id: Optional[int]) -> dict:
    """Bazaning kerakli qismi bir nechta so'rov bilan: tovarlar, shtrix-kodlar,
    narxlar, kategoriya nomlari, PLU slotlar, tanlangan omborlar qoldig'i."""
    pq = select(Product).where(Product.deleted_at.is_(None))
    if company_id is not None:
        pq = pq.where((Product.company_id == company_id) | Product.company_id.is_(None))
    products = (await session.execute(pq)).scalars().all()
    ids = [p.id for p in products]
    barcodes: dict[int, list[str]] = {}
    prices: dict[int, list] = {}
    plu: dict[int, int] = {}
    stock: dict[int, Decimal] = {}
    stock_rows: set[int] = set()
    if ids:
        for pid, bc in (await session.execute(
            select(ProductBarcode.product_id, ProductBarcode.barcode).where(ProductBarcode.product_id.in_(ids))
        )).all():
            barcodes.setdefault(pid, []).append(bc)
        for pr in (await session.execute(select(Price).where(Price.product_id.in_(ids)))).scalars().all():
            prices.setdefault(pr.product_id, []).append(pr)
        sq = select(ScaleSlot.product_id, ScaleSlot.scale_plu).where(ScaleSlot.product_id.in_(ids), ScaleSlot.deleted_at.is_(None))
        if company_id is not None:
            sq = sq.where(ScaleSlot.company_id == company_id)
        for pid, slot in (await session.execute(sq)).all():
            plu[pid] = int(slot)
        wh_ids = list(await scope_warehouses(session, company_id, warehouse_id))
        if wh_ids:
            for pid, q, n in (await session.execute(
                select(Stock.product_id, func.coalesce(func.sum(Stock.quantity), 0), func.count(Stock.id))
                .where(Stock.product_id.in_(ids), Stock.warehouse_id.in_(wh_ids)).group_by(Stock.product_id)
            )).all():
                stock[pid] = Decimal(str(q))
                if n:
                    stock_rows.add(pid)
    categories = dict((await session.execute(select(Category.id, Category.name))).all())
    return {
        "products": products, "barcodes": barcodes, "prices": prices, "plu": plu,
        "stock": stock, "stock_rows": stock_rows, "categories": categories,
    }


def _db_price(rows: list) -> Optional[Decimal]:
    """Kompaniya narxi, bo'lmasa yagona filial narxi; bir nechta filial — None."""
    if not rows:
        return None
    base = next((r.price for r in rows if r.branch_id is None), None)
    if base is not None:
        return _d(base)
    branch = [r for r in rows if r.branch_id is not None]
    return _d(branch[0].price) if len(branch) == 1 else None


def _kind(diff: Optional[Decimal]) -> str:
    if diff is None:
        return "no_qty"
    if diff < 0:
        return "shortage"
    if diff > 0:
        return "surplus"
    return "match"


def analyze(rows: list[dict], catalog: dict) -> tuple[dict, list[dict]]:
    """Fayl qatorlari × baza → (xulosa, saqlanadigan qatorlar)."""
    products = catalog["products"]
    by_code: dict[str, Product] = {}
    for p in products:
        if p.external_id:
            by_code.setdefault(norm_code(p.external_id), p)
    by_barcode: dict[str, Product] = {}
    for p in products:
        for bc in catalog["barcodes"].get(p.id, []):
            by_barcode.setdefault(bc, p)
    by_name: dict[str, list[Product]] = {}
    for p in products:
        by_name.setdefault(p.name.strip().lower(), []).append(p)

    out: list[dict] = []
    seen_codes: set[str] = set()
    matched_ids: set[int] = set()
    issue_counts: dict[str, int] = {}
    kind_counts: dict[str, int] = {}
    match_counts = {"code": 0, "barcode": 0, "name": 0}
    q = {
        "file_qty": Decimal(0), "db_qty": Decimal(0), "shortage_units": Decimal(0), "surplus_units": Decimal(0),
        "shortage_value": Decimal(0), "surplus_value": Decimal(0),
        "file_value": Decimal(0), "db_value": Decimal(0), "file_cost_value": Decimal(0), "db_cost_value": Decimal(0),
    }

    def bump(counter: dict, key: str):
        counter[key] = counter.get(key, 0) + 1

    for r in rows:
        product, match_by = None, None
        if r["code"] and r["code"] in by_code:
            product, match_by = by_code[r["code"]], "code"
        if product is None:
            for bc in r["barcodes"]:
                if bc in by_barcode:
                    product, match_by = by_barcode[bc], "barcode"
                    break
        if product is None and r["name"]:
            cands = by_name.get(r["name"].lower(), [])
            if len(cands) == 1:
                product, match_by = cands[0], "name"
        issues: list[str] = []
        key = r["code"] or (r["barcodes"][0] if r["barcodes"] else r["name"].lower())
        if key in seen_codes:
            issues.append("dup")
        seen_codes.add(key)
        data: dict[str, Any] = {"file": {k: _json(v) for k, v in r.items() if k != "row_no"}}

        if product is None:
            rec = {
                "row_no": r["row_no"], "kind": "not_found", "match_by": None, "product_id": None,
                "code": r["code"] or None, "name": r["name"], "file_qty": r["qty"], "db_qty": None, "diff": None,
                "file_price": r["price"], "db_price": None, "file_cost": r["cost"], "db_cost": None,
                "diff_value": None, "issues": issues, "data": data,
            }
            out.append(rec)
            bump(kind_counts, "not_found")
            for i in issues:
                bump(issue_counts, i)
            continue

        matched_ids.add(product.id)
        match_counts[match_by] += 1
        db_qty = catalog["stock"].get(product.id)
        has_stock_row = product.id in catalog["stock_rows"]
        db_q = db_qty if db_qty is not None else Decimal(0)
        diff = None if r["qty"] is None else (r["qty"] - db_q)
        kind = _kind(diff)
        db_price = _db_price(catalog["prices"].get(product.id, []))
        db_cost = _d(product.cost_price)
        unit_price = db_price if db_price is not None else (r["price"] if r["price"] is not None else Decimal(0))
        diff_value = None if diff is None else (diff * unit_price).quantize(Decimal("0.01"))

        if not has_stock_row:
            issues.append("no_stock_row")
        if r["price"] is not None:
            if db_price is None:
                issues.append("price_missing")
            elif db_price != r["price"]:
                issues.append("price")
        if r["cost"] is not None:
            if db_cost is None:
                issues.append("cost_missing")
            elif db_cost != r["cost"]:
                issues.append("cost")
        db_mxik = norm_mxik(product.mxik_code)
        if r["mxik"]:
            if not db_mxik:
                issues.append("mxik_missing")
            elif db_mxik != r["mxik"]:
                issues.append("mxik")
        db_bcs = catalog["barcodes"].get(product.id, [])
        if r["barcodes"]:
            if any(bc not in db_bcs for bc in r["barcodes"]):
                issues.append("barcode_new")
            if any(bc not in r["barcodes"] for bc in db_bcs):
                issues.append("barcode_extra")
        for flag, attr in (("active", "is_active"), ("marked", "is_marked"), ("weighted", "is_weighted")):
            if r[flag] is not None and bool(getattr(product, attr)) != r[flag]:
                issues.append(flag)
        if r["unit"] and product.unit and r["unit"].strip().lower() != product.unit.strip().lower():
            issues.append("unit")
        if match_by != "name" and r["name"] and r["name"].strip().lower() != product.name.strip().lower():
            issues.append("name")
        db_cat = catalog["categories"].get(product.category_id, "") if product.category_id else ""
        if r["category"] and db_cat and r["category"].strip().lower() != db_cat.strip().lower():
            issues.append("category")
        db_plu = catalog["plu"].get(product.id)
        if r["plu"] is not None and db_plu is not None and int(r["plu"]) != db_plu:
            issues.append("plu")

        data["db"] = {
            "id": product.id, "external_id": product.external_id, "name": product.name, "unit": product.unit,
            "barcodes": db_bcs, "mxik": product.mxik_code, "category": db_cat, "plu": db_plu,
            "active": product.is_active, "marked": product.is_marked, "weighted": product.is_weighted,
            "price": _json(db_price), "cost": _json(db_cost), "qty": _json(db_qty), "stock_row": has_stock_row,
        }
        rec = {
            "row_no": r["row_no"], "kind": kind, "match_by": match_by, "product_id": product.id,
            "code": r["code"] or product.external_id, "name": r["name"] or product.name,
            "file_qty": r["qty"], "db_qty": db_q if r["qty"] is not None or db_qty is not None else None, "diff": diff,
            "file_price": r["price"], "db_price": db_price, "file_cost": r["cost"], "db_cost": db_cost,
            "diff_value": diff_value, "issues": issues, "data": data,
        }
        out.append(rec)
        bump(kind_counts, kind)
        for i in issues:
            bump(issue_counts, i)
        if r["qty"] is not None:
            q["file_qty"] += r["qty"]
            q["db_qty"] += db_q
            q["file_value"] += r["qty"] * unit_price
            q["db_value"] += db_q * unit_price
            cost_unit = db_cost if db_cost is not None else r["cost"]
            if cost_unit is not None:
                q["file_cost_value"] += r["qty"] * cost_unit
                q["db_cost_value"] += db_q * cost_unit
            if diff is not None and diff < 0:
                q["shortage_units"] += -diff
                q["shortage_value"] += -(diff_value or Decimal(0))
            elif diff is not None and diff > 0:
                q["surplus_units"] += diff
                q["surplus_value"] += diff_value or Decimal(0)

    # Faylda yo'q, bazada qoldig'i bor tovarlar — qoldig'i tekshirilmagan.
    db_only_value = Decimal(0)
    db_active_not_in_file = 0
    for p in products:
        if p.id in matched_ids:
            continue
        if p.is_active:
            db_active_not_in_file += 1
        db_qty = catalog["stock"].get(p.id)
        if db_qty is None or db_qty == 0:
            continue
        db_price = _db_price(catalog["prices"].get(p.id, []))
        value = (db_qty * (db_price or Decimal(0))).quantize(Decimal("0.01"))
        db_only_value += value
        out.append({
            "row_no": 0, "kind": "db_only", "match_by": None, "product_id": p.id,
            "code": p.external_id, "name": p.name, "file_qty": None, "db_qty": db_qty, "diff": None,
            "file_price": None, "db_price": db_price, "file_cost": None, "db_cost": _d(p.cost_price),
            "diff_value": None, "issues": [], "data": {"db": {
                "id": p.id, "external_id": p.external_id, "name": p.name, "unit": p.unit,
                "barcodes": catalog["barcodes"].get(p.id, []), "mxik": p.mxik_code, "qty": _json(db_qty),
                "price": _json(db_price), "cost": _json(_d(p.cost_price)), "value": _json(value),
            }},
        })
        bump(kind_counts, "db_only")

    with_qty = sum(kind_counts.get(k, 0) for k in ("shortage", "surplus", "match"))
    summary = {
        "rows": len(rows), "matched": len(matched_ids), "match_by": match_counts,
        "kinds": kind_counts, "issues": issue_counts,
        "not_found": kind_counts.get("not_found", 0), "db_only": kind_counts.get("db_only", 0),
        "db_only_value": _json(db_only_value.quantize(Decimal("0.01"))),
        "db_products": len(products), "db_active_not_in_file": db_active_not_in_file,
        "with_qty": with_qty, "exact": kind_counts.get("match", 0),
        "shortage": kind_counts.get("shortage", 0), "surplus": kind_counts.get("surplus", 0),
        "shortage_units": _json(q["shortage_units"]), "surplus_units": _json(q["surplus_units"]),
        "shortage_value": _json(q["shortage_value"].quantize(Decimal("0.01"))),
        "surplus_value": _json(q["surplus_value"].quantize(Decimal("0.01"))),
        "file_qty": _json(q["file_qty"]), "db_qty": _json(q["db_qty"]),
        "file_value": _json(q["file_value"].quantize(Decimal("0.01"))), "db_value": _json(q["db_value"].quantize(Decimal("0.01"))),
        "file_cost_value": _json(q["file_cost_value"].quantize(Decimal("0.01"))),
        "db_cost_value": _json(q["db_cost_value"].quantize(Decimal("0.01"))),
        "columns_missing": [],
    }
    return summary, out


async def run_analysis(
    session: AsyncSession, data: bytes, *, file_name: str, company_id: Optional[int],
    warehouse_id: Optional[int], warehouse_name: Optional[str], user_id: Optional[int], user_name: str,
    counted_at: Optional[datetime] = None,
) -> StockAnalysis:
    """Faylni o'qish (alohida oqimda), solishtirish, natijani saqlash."""
    parsed = await asyncio.to_thread(parse_workbook, data)
    return await save_analysis(
        session, parsed, file_name=file_name, company_id=company_id, warehouse_id=warehouse_id,
        warehouse_name=warehouse_name, user_id=user_id, user_name=user_name, counted_at=counted_at,
    )


async def save_analysis(
    session: AsyncSession, parsed: ParseResult, *, file_name: str, company_id: Optional[int],
    warehouse_id: Optional[int], warehouse_name: Optional[str], user_id: Optional[int], user_name: str,
    counted_at: Optional[datetime] = None, note: Optional[str] = None, source: Optional[str] = None,
    external_id: Optional[str] = None, payload_sha256: Optional[str] = None,
) -> StockAnalysis:
    """O'qilgan qatorlar (fayldan yoki 1C JSON dan) × baza → natijani saqlash."""
    if parsed.errors and not parsed.rows:
        raise ValueError("; ".join(parsed.errors))
    catalog = await _load_catalog(session, company_id, warehouse_id)
    summary, recs = analyze(parsed.rows, catalog)
    summary["columns_missing"] = [k for k in HEADERS if k not in parsed.columns]
    summary["skipped"] = parsed.skipped
    summary["warnings"] = parsed.errors
    if payload_sha256:
        summary["payload_sha256"] = payload_sha256
    now = datetime.now()
    head = StockAnalysis(
        company_id=company_id, warehouse_id=warehouse_id, warehouse_name=warehouse_name,
        file_name=file_name[:255], uploaded_by=user_id, uploaded_by_name=user_name[:150],
        rows_total=len(parsed.rows), summary=json.dumps(summary, ensure_ascii=False, default=_json),
        counted_at=counted_at, created_at=now, updated_at=now,
        note=(note or "").strip()[:300] or None, source=source, external_id=external_id,
    )
    session.add(head)
    await session.flush()
    for i in range(0, len(recs), 1000):
        chunk = [{
            **{k: v for k, v in r.items() if k not in ("issues", "data")},
            "issues": json.dumps(r["issues"], ensure_ascii=False),
            "data": json.dumps(r["data"], ensure_ascii=False, default=_json),
            "analysis_id": head.id, "created_at": now, "updated_at": now,
        } for r in recs[i:i + 1000]]
        await session.execute(insert(StockAnalysisRow), chunk)
    await session.commit()
    return head
