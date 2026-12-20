"""1C -> PostgreSQL upsert xizmatlari (TZ 13-bo'lim).

Har bir yozuv external_id bo'yicha upsert qilinadi — 1C qayta yuborsa
dublikat yaratilmaydi.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, time
import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, NamedTuple, Optional

import sqlalchemy as sa
from sqlalchemy import (
    Date,
    Boolean,
    Integer,
    Numeric,
    String,
    and_,
    any_,
    case,
    delete,
    cast,
    column,
    func,
    insert as sa_insert,
    select,
    tuple_,
    update as sa_update,
)
from sqlalchemy.dialects.postgresql import ARRAY, insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from apps.branch.models import Branch
from apps.company.models import Company
from apps.currency import prices as price_currency
from apps.customer.demographics import normalize_gender, resolve_birth_date
from apps.customer.models import Customer, CustomerBalance
from apps.customer import supplier_docs
from apps.product import specs as product_specs
from apps.product.models import ScaleSlot, Brand, Category, Price, Product, ProductBarcode, ProductExpiry
from apps.product.routes import barcode_cache_key
from apps.promotion.models import DiscountType, Promotion, PromotionProduct, PromotionTier
from apps.sale.models import Cashbox, PaymentType, Sale, normalize_cashbox_type
from apps.user.di import invalidate_branch_sessions
from apps.user.models import User
from apps.warehouse.models import MovementType, Stock, StockMovement, Warehouse
from apps.warehouse.services import apply_stock_change
from config.redis import cache_delete


# ---------- Katta paketlar: har ustun — bitta massiv parametr ----------
# PostgreSQL (asyncpg) bitta so'rovga ko'pi bilan 32 767 parametr oladi, `IN (…)` va
# `VALUES (…), (…)` esa har qiymatga alohida parametr sarflaydi: 16 ustunli tovarda
# 2 047 qatordan oshgan paket 500 bilan yiqilardi. Quyidagilar qatorlarni ustunma-ustun
# massivga yig'adi — qator soni qancha bo'lmasin parametr soni o'zgarmaydi, SQL matni
# ham bir xil qoladi (tayyorlangan so'rov keshidan qayta foydalaniladi), hammasi
# avvalgidek bitta so'rovda.

def _arr(values, type_):
    """Qiymatlar — bitta `type[]` parametr. VARCHAR uzunligi tashlanadi: `$1::VARCHAR(100)[]`
    uzun qiymatni jimgina qirqardi, skalyar `$1::VARCHAR` esa qirqmaydi (avvalgidek)."""
    if type(type_) is String and type_.length is not None:
        type_ = String()
    return sa.bindparam(None, list(values), type_=ARRAY(type_))


def _in(col, values):
    """`col IN (…)` ning massivli ko'rinishi: `col = ANY($1::type[])`."""
    return col == any_(_arr(values, col.type))


def _unnest(rows: list[tuple], *cols, name: str = "v"):
    """`sa.values(*cols, name="v").data(rows)` o'rniga
    `unnest($1::t1[], $2::t2[], …) AS v(c1, c2, …)`; `v.c.<ustun>` VALUES dagidek."""
    data = list(zip(*rows)) if rows else [()] * len(cols)
    return (func.unnest(*(_arr(vals, c.type) for c, vals in zip(cols, data)))
            .table_valued(*cols).render_derived(name=name))


def _insert_rows(model, rows: list[dict], **same):
    """`pg_insert(model).values(rows)` o'rniga `INSERT … SELECT … FROM unnest(…)`.
    Qatorlar bir xil kalitli; `same` — hamma qatorda bir xil qiymat (vaqt belgilari),
    bitta parametr bo'lib ketadi. on_conflict/returning avvalgidek ulanadi."""
    table = model.__table__
    keys = list(rows[0])
    u = _unnest([tuple(r[k] for k in keys) for r in rows],
                *(column(k, table.c[k].type) for k in keys))
    consts = [sa.literal(v, table.c[k].type).label(k) for k, v in same.items()]
    return pg_insert(model).from_select(keys + list(same), select(*(u.c[k] for k in keys), *consts))


async def _resolve_company_id(
    session: AsyncSession, item: dict, default_company_id: int | None
) -> int | None:
    """Yozuv qaysi kompaniyaga bog'lanishini aniqlaydi.

    Bearer token egasining kompaniyasi USTUVOR — item'dagi company_id
    e'tiborga olinmaydi (bir kompaniya boshqasiga yoza olmasligi uchun).
    Token egasi kompaniyasiz bo'lsa (SUPERADMIN), item'dagi company_id
    mavjudligi tekshiriladi — topilmasa LookupError (element errors[] ga
    tushadi, 500 emas).
    """
    if default_company_id is not None:
        return default_company_id
    cid = item.get("company_id")
    if cid is None:
        return None
    result = await session.execute(select(Company.id).where(Company.id == int(cid)))
    if result.first() is None:
        raise LookupError(f"company_id {cid} not found in companies")
    return int(cid)


async def _resolve_branch_id(
    session: AsyncSession,
    item: dict,
    default_branch_id: int | None,
    company_id: int | None,
    use_default: bool,
) -> int | None:
    """Filial bog'lanishini aniqlaydi.

    - item'da branch_external_id (filialning 1C kodi) bo'lsa — o'qishdagi
      branch-data/{kod} kabi — kod token kompaniyasi ichida qidiriladi;
      begona kompaniya filiali topilmagan hisoblanadi;
    - item'da branch_id (ichki raqam) bo'lsa: mavjudligi va (kompaniya
      ma'lum bo'lsa) o'sha kompaniyaga tegishliligi tekshiriladi;
    - ikkalasi ham bo'lsa — bir xil filialni ko'rsatishi shart;
    - hech biri yo'q va use_default=True bo'lsa: token egasining filiali;
    - aks holda: None (filialsiz yozuv).
    """
    ext = _norm_code(item.get("branch_external_id"))
    bid = item.get("branch_id")
    if not ext and bid is None:
        return default_branch_id if use_default else None
    branch = None
    if ext:
        query = select(Branch).where(Branch.external_id == ext)
        if company_id is not None:
            query = query.where(Branch.company_id == company_id)
        branch = (await session.execute(query.limit(1))).scalar_one_or_none()
        if branch is None:
            raise LookupError(f"branch_external_id {ext} not found in this company")
        if bid is not None and str(bid).isdigit() and int(bid) != branch.id:
            raise LookupError(
                f"branch_external_id {ext} and branch_id {bid} point to different branches")
        return branch.id
    result = await session.execute(select(Branch).where(Branch.id == int(bid)))
    branch = result.scalar_one_or_none()
    if branch is None:
        raise LookupError(f"branch_id {bid} not found in branches")
    if company_id is not None and branch.company_id is not None and branch.company_id != company_id:
        raise LookupError(f"branch_id {bid} belongs to another company")
    return int(bid)


async def _invalidate_barcode_cache(session: AsyncSession, product_ids: set[int]):
    """O'zgargan mahsulotlarning barcode keshini tozalaydi —
    POS by-barcode so'rovi eski narx/nom olib qolmasligi uchun."""
    if not product_ids:
        return
    result = await session.execute(
        select(ProductBarcode.barcode).where(_in(ProductBarcode.product_id, product_ids))
    )
    keys = [barcode_cache_key(row[0]) for row in result.all()]
    if keys:
        await cache_delete(*keys)


import re as _re

# Probel, NBSP va boshqa ko'rinmas belgilarning barchasi
_CODE_WS_RE = _re.compile(r"[\s\u00A0\u202F\u2009\u200B\u200C\u200D\uFEFF]+")


def _blank_to_none(value):
    """Bo'sh satrni NULL ga aylantiradi.

    `card_number`, `phone_number` kabi UNIKAL maydonlarda "" haqiqiy qiymat
    hisoblanadi — ikkinchi yozuv kelganda unique cheklovi buziladi. NULL esa
    Postgres'da takrorlanaveradi, shuning uchun "yo'q qiymat" NULL bo'lishi kerak.
    """
    if value is None:
        return None
    text = str(value).strip()
    return text or None


_TRUE_WORDS = {"true", "t", "1", "yes", "y", "ha", "да", "istina", "истина", "on"}
_FALSE_WORDS = {"false", "f", "0", "no", "n", "yo'q", "yoq", "нет", "lozh", "ложь", "off"}


def _flag(value) -> bool | None:
    """1C dan kelgan bayroq (is_marked, is_weighted, is_active): bool, 0/1 yoki
    matn — "true"/"false", "1"/"0", "ha"/"yo'q", "да"/"нет". None yoki bo'sh —
    berilmagan (yangi tovarda default, mavjud tovarda o'zgarmaydi).
    Tushunarsiz qiymat — ValueError (element errors[] ga tushadi)."""
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        if value in (0, 1):
            return bool(value)
        raise ValueError(value)
    text = str(value).strip().lower().replace("ʼ", "'").replace("’", "'").replace("`", "'")
    if text == "":
        return None
    if text in _TRUE_WORDS:
        return True
    if text in _FALSE_WORDS:
        return False
    raise ValueError(value)


def _to_bool(value) -> bool:
    """1C boolean: true/false, 1/0, «ha»/«yo'q», «да»/«нет», yes/no."""
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    if isinstance(value, (int, float, Decimal)):
        return value != 0
    return str(value).strip().lower() in ("1", "true", "yes", "ha", "да", "y", "on")


def _norm_code(value) -> str | None:
    """external_id / barcode normalizatsiyasi.

    1C ba'zan kodlarni son sifatida formatlab yuboradi ("1 732" — NBSP bilan).
    Bazaga har doim toza ko'rinishda ("1732") yoziladi va qidiruv ham
    normalizatsiya qilingan qiymat bo'yicha ishlaydi.
    """
    if value is None:
        return None
    cleaned = _CODE_WS_RE.sub("", str(value))
    return cleaned or None


_NUM_JUNK = re.compile(r"[\s   '’‘ʻ_]")        # bo'shliq, NBSP, apostrof turlari, _
_NUM_CURRENCY = re.compile(r"(?i)(so['’‘ʻ]?m|uzs|сум|sum|usd|eur|rub)\.?$")  # "600 000 so'm"


def _parse_number(value, *, money: bool):
    """1C'dan kelgan sonni Decimal'ga keltiradi — JSON son ham, har xil yozilgan
    satr ham: `"600 000"`, `"600,000"`, `"600.000"`, `"600 000,50"`, `"1.600.000"`,
    `"600000 so'm"`. Qoida: ikkala ajratuvchi bo'lsa oxirgisi kasr (`1.234,56` =
    1234.56); bitta ajratuvchi bo'lsa — ortidan 3 ta raqam kelganda `money=True`
    uchun minglik (`600.000` = 600000), miqdor uchun kasr (`2.000` kg = 2);
    1-2 raqam — har doim kasr (`600,50` = 600.50). Bo'sh satr — None (berilmagan).
    Tushunarsiz qiymat — ValueError (element `errors[]` ga tushadi)."""
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError(f"invalid number: {value}")
    if isinstance(value, (int, float, Decimal)):
        try:
            return Decimal(str(value))
        except InvalidOperation:
            raise ValueError(f"invalid number: {value}")
    s = _NUM_JUNK.sub("", str(value))
    s = _NUM_CURRENCY.sub("", s)
    if not s:
        return None
    sign = ""
    if s[0] in "+-":
        sign, s = s[0], s[1:]
    if not s or not re.fullmatch(r"[0-9.,]+", s):
        raise ValueError(f"invalid number: {value}")
    if "." in s and "," in s:
        # 1.234.567,89 yoki 1,234,567.89 — oxirgi ajratuvchi kasr, qolganlari 3 raqamli minglik
        last = max(s.rfind("."), s.rfind(","))
        dec, head, frac = s[last], s[:last], s[last + 1:]
        thou = "," if dec == "." else "."
        groups = head.split(thou)
        if (dec in head or "." in frac or "," in frac or not groups[0]
                or any(len(g) != 3 for g in groups[1:])):
            raise ValueError(f"invalid number: {value}")
        s = "".join(groups) + "." + frac
    elif "." in s or "," in s:
        sep = "." if "." in s else ","
        parts = s.split(sep)
        if len(parts) > 2:
            # 1.600.000 — bir nechta guruh: faqat hammasi 3 raqamli bo'lsa minglik
            if parts[0] and all(len(p) == 3 for p in parts[1:]):
                s = "".join(parts)
            else:
                raise ValueError(f"invalid number: {value}")
        else:
            head, tail = parts
            if money and head and len(tail) == 3:
                s = head + tail               # 600.000 / 600,000 → 600000
            else:
                s = f"{head or '0'}.{tail or '0'}"
    try:
        return Decimal(sign + s)
    except InvalidOperation:
        raise ValueError(f"invalid number: {value}")


def _dec_or_none(value):
    """Miqdor/foiz (quantity, vat_rate, min_stock): kasr 3 raqamgacha bo'lishi tabiiy."""
    return _parse_number(value, money=False)


def _money_or_none(value):
    """Pul (price, balance, amount…): `600.000` / `600,000` — 600 ming."""
    return _parse_number(value, money=True)


class UpsertResult:
    def __init__(self):
        self.created = 0
        self.updated = 0
        self.errors: list[str] = []
        # Rad etilmagan, lekin e'tiborsiz qoldirilgan narsalar (masalan, shtrix-kod
        # ro'yxatidagi `[]` / null / bo'sh element) — 1C tomonini to'g'rilash uchun
        self.warnings: list[str] = []
        # PRODUCT: 1C ro'yxatida qolmagani uchun tovardan olib tashlangan shtrix-kodlar
        self.detached = 0
        # SALE_CANCEL: har sotuv bo'yicha natija (qaytgan qoldiq, to'lovlar, qarz)
        self.sales: list[dict] = []
        # RETURN_CANCEL: har qaytarish bo'yicha natija (chiqqan qoldiq, qaytarib olinadigan pul, tiklangan qarz)
        self.returns: list[dict] = []


async def _get_by_external_id(session: AsyncSession, model, external_id: str):
    result = await session.execute(
        select(model).where(model.external_id == _norm_code(external_id))
    )
    return result.scalar_one_or_none()


async def _resolve_product_id(session: AsyncSession, item: dict) -> int | None:
    if item.get("product_id") is not None:
        return int(item["product_id"])
    if item.get("product_external_id"):
        product = await _get_by_external_id(session, Product, item["product_external_id"])
        return product.id if product else None
    return None


async def _resolve_warehouse_id(session: AsyncSession, item: dict) -> int | None:
    if item.get("warehouse_id") is not None:
        return int(item["warehouse_id"])
    if item.get("warehouse_external_id"):
        warehouse = await _get_by_external_id(
            session, Warehouse, item["warehouse_external_id"]
        )
        return warehouse.id if warehouse else None
    return None


async def upsert_categories(
    session: AsyncSession,
    items: list[dict],
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
) -> UpsertResult:
    result = UpsertResult()
    for item in items:
        external_id = _norm_code(item.get("external_id"))
        if not external_id or not item.get("name"):
            result.errors.append(f"category: external_id/name required: {item}")
            continue
        category = await _get_by_external_id(session, Category, external_id)
        if category is None:
            # Umumiy spravochnik: 1C dan kelgan kategoriya kompaniyaga bog'lanmaydi
            category = Category(external_id=str(external_id), name=item["name"])
            session.add(category)
            result.created += 1
        else:
            category.name = item["name"]
            result.updated += 1
        if "code" in item:
            # Kategoriya kodi — yuborilsa yoziladi (bo'sh — tozalanadi), yuborilmasa tegilmaydi
            code = str(item.get("code") or "").strip()[:50]
            category.code = code or None
        category.deleted_at = None  # 1C qayta yuborsa — tiklanadi
    return result


async def upsert_brands(
    session: AsyncSession,
    items: list[dict],
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
) -> UpsertResult:
    result = UpsertResult()
    for item in items:
        external_id = _norm_code(item.get("external_id"))
        if not external_id or not item.get("name"):
            result.errors.append(f"brand: external_id/name required: {item}")
            continue
        brand = await _get_by_external_id(session, Brand, external_id)
        if brand is None:
            # Umumiy spravochnik: 1C dan kelgan brend kompaniyaga bog'lanmaydi
            brand = Brand(external_id=str(external_id), name=item["name"])
            session.add(brand)
            result.created += 1
        else:
            brand.name = item["name"]
            result.updated += 1
        brand.deleted_at = None
    return result


def _text_or_none(value) -> str | None:
    """Matn maydon (IKPU/MXIK, o'ram kodi): `null`, `""` yoki faqat bo'shliq —
    «yuborilmagan» hisoblanadi (None → COALESCE mavjud qiymatni saqlaydi).
    1C bo'sh maydonni ko'pincha `""` deb yuboradi; shunda omborchi admin panelda
    to'ldirgan IKPU o'chib ketmasin (2026-10-29). Haqiqiy kod kelsa — yoziladi."""
    if value is None:
        return None
    text = str(value).strip()
    return text or None


async def upsert_products(
    session: AsyncSession,
    items: list[dict],
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
) -> UpsertResult:
    """Bulk upsert: 500 talik paket ham bir nechta SQL so'rovda yoziladi.

    1C dan kelgan tovarlar UMUMIY spravochnik (butun O'zbekiston oziq-ovqat
    katalogi) — kompaniyaga bog'lanmaydi. Kompaniya tovarni "oladi" faqat
    unga narx kiritganda (PRICE) — shundagina o'sha kompaniyaga ko'rinadi.
    """
    result = UpsertResult()
    now = datetime.now()

    valid: dict[str, dict] = {}
    dup_updates = 0
    for item in items:
        external_id = _norm_code(item.get("external_id"))
        if not external_id or not item.get("name"):
            result.errors.append(f"product: external_id/name required: {item}")
            continue
        try:
            vat = _dec_or_none(item.get("vat_rate"))
        except ValueError:
            result.errors.append(f"product {external_id}: invalid vat_rate: {item.get('vat_rate')}")
            continue
        # Tannarx (kirim narxi) — ixtiyoriy; kalit yo'q — mavjud tovarda o'zgarmaydi.
        try:
            cost = _money_or_none(item.get("cost_price"))
        except ValueError:
            result.errors.append(f"product {external_id}: invalid cost_price: {item.get('cost_price')}")
            continue
        # Minimal qoldiq («tugayotgan» chegarasi) — ixtiyoriy, ≥ 0; kalit yo'q — mavjud tovarda o'zgarmaydi.
        try:
            min_stock = _dec_or_none(item.get("min_stock"))
            if min_stock is not None and min_stock < 0:
                raise ValueError
        except ValueError:
            result.errors.append(f"product {external_id}: invalid min_stock (>= 0): {item.get('min_stock')}")
            continue
        # Bayroqlar: true/false, 0/1, "ha"/"yo'q", "да"/"нет"; kalit yo'q —
        # yangi tovarda default, mavjudida o'zgarmaydi; g'alati qiymat — xato.
        try:
            flags = {k: _flag(item.get(k)) for k in ("is_marked", "is_weighted", "is_active", "allow_negative")}
        except ValueError:
            bad = {k: item.get(k) for k in ("is_marked", "is_weighted", "is_active", "allow_negative")
                   if item.get(k) not in (None, "")}
            result.errors.append(
                f"product {external_id}: is_marked/is_weighted/is_active/allow_negative must be true/false: {bad}")
            continue
        # Tarozi PLU sloti — endi PRODUCT bilan ham keladi (PRICE bilan bir xil qoida).
        # Kalit yo'q — tegilmaydi; null/0 — bo'shatish.
        slot = None
        has_slot = "scale_plu" in item
        if has_slot:
            raw_plu = item.get("scale_plu")
            if raw_plu in (None, "", 0, "0"):
                slot = None
            elif str(raw_plu).isdigit() and 1 <= int(raw_plu) <= SCALE_PLU_MAX:
                slot = int(raw_plu)
            else:
                result.errors.append(f"product {external_id}: scale_plu must be 1..{SCALE_PLU_MAX}: {raw_plu}")
                continue
        # Tovar tavsiflari (o'lcham, material, kafolat …, apps/product/specs.py) — ixtiyoriy.
        # Yaroqsiz qiymat BUTUN tovarni yiqitmaydi: xato `errors[]` ga yoziladi, qolgan maydonlar yoziladi.
        spec_values: dict = {}
        if product_specs.has_any(item):
            try:
                spec_values = product_specs.normalize(product_specs.flatten(item))
            except ValueError as exc:
                result.errors.append(f"product {external_id}: {exc}")
        key = str(external_id)
        if key in valid:
            dup_updates += 1  # bitta paketda takror external_id — oxirgisi g'olib
        valid[key] = {"item": item, "vat": vat, "cost": cost, "min": min_stock,
                      "flags": flags, "has_slot": has_slot, "slot": slot, "specs": spec_values}
    result.updated += dup_updates
    if not valid:
        return result

    # --- to'plamlar (`bundle` kaliti, apps/product/bundles.py): yozishdan OLDIN tekshiriladi. Rad etilgan to'plam
    # paketdan chiqariladi — tovarning o'zi ham yozilmaydi (sababi errors[] da). Kalit yo'q / null — tegilmaydi.
    bundle_entries = {ext: v["item"] for ext, v in valid.items() if v["item"].get("bundle") is not None}
    bundle_plans: dict = {}
    if bundle_entries:
        from apps.product import bundles as product_bundles
        bundle_plans, bundle_rejected = await product_bundles.plan_from_1c(
            session, bundle_entries, result, company_id=default_company_id, branch_id=default_branch_id)
        for ext in bundle_rejected:
            valid.pop(ext, None)
        if not valid:
            return result

    # --- kategoriya/brend bog'lash (2 ta SELECT) ---
    cat_ext = {_norm_code(v["item"]["category_external_id"]) for v in valid.values()
               if v["item"].get("category_external_id")}
    brand_ext = {_norm_code(v["item"]["brand_external_id"]) for v in valid.values()
                 if v["item"].get("brand_external_id")}
    cat_map = dict((await session.execute(
        select(Category.external_id, Category.id).where(_in(Category.external_id, cat_ext))
    )).all()) if cat_ext else {}
    brand_map = dict((await session.execute(
        select(Brand.external_id, Brand.id).where(_in(Brand.external_id, brand_ext))
    )).all()) if brand_ext else {}

    # --- mavjud/yangi ajratish (1 SELECT) ---
    existing_map = dict((await session.execute(
        select(Product.external_id, Product.id).where(_in(Product.external_id, valid))
    )).all())

    insert_rows, update_rows = [], []
    for ext, v in valid.items():
        item, f = v["item"], v["flags"]
        cat_id = cat_map.get(_norm_code(item.get("category_external_id"))) if item.get("category_external_id") else None
        brand_id = brand_map.get(_norm_code(item.get("brand_external_id"))) if item.get("brand_external_id") else None
        if ext in existing_map:
            update_rows.append((
                ext, str(item["name"]),
                item.get("unit"), v["vat"], item.get("sku"),
                # IKPU va o'ram kodi: null / "" — tegilmaydi (COALESCE), kod kelsa — yangilanadi
                _text_or_none(item.get("mxik_code")), item.get("gtin"),
                f["is_marked"], f["is_weighted"], f["is_active"],
                cat_id, brand_id, _text_or_none(item.get("package_code")), v["cost"], v["min"],
                f["allow_negative"],
            ))
        else:
            insert_rows.append({
                "external_id": ext, "name": str(item["name"]),
                "unit": item.get("unit") or "dona",
                "vat_rate": v["vat"] if v["vat"] is not None else Decimal("0"),
                "cost_price": v["cost"],
                "min_stock": v["min"],
                "sku": item.get("sku"), "mxik_code": _text_or_none(item.get("mxik_code")),
                "package_code": _text_or_none(item.get("package_code")),
                "gtin": item.get("gtin"),
                "is_marked": f["is_marked"] or False,
                "is_weighted": f["is_weighted"] or False,
                "is_active": True if f["is_active"] is None else f["is_active"],
                "allow_negative": f["allow_negative"] or False,
                "category_id": cat_id, "brand_id": brand_id,
                "company_id": None,  # umumiy spravochnik
            })

    product_ids: dict[str, int] = dict(existing_map)
    if insert_rows:
        stmt = _insert_rows(Product, insert_rows, created_at=now, updated_at=now, deleted_at=None)
        stmt = stmt.on_conflict_do_update(
            index_elements=[Product.external_id],
            set_={"name": stmt.excluded.name, "updated_at": now, "deleted_at": None},
        ).returning(Product.external_id, Product.id)
        for ext, pid in (await session.execute(stmt)).all():
            product_ids[ext] = pid
        result.created += len(insert_rows)

    # Tarozi slotlari (PRODUCT bilan kelgan) — kompaniya bo'yicha, PRICE bilan bir xil qoida
    slot_ops: dict[tuple, int | None] = {}
    for ext, v in valid.items():
        if not v["has_slot"]:
            continue
        if default_company_id is None:
            result.errors.append(f"product {ext}: scale_plu requires a company")
            continue
        pid = product_ids.get(ext)
        if pid is None:
            continue
        slot_ops[(default_company_id, pid)] = v["slot"]
    if slot_ops:
        await apply_scale_slots(session, slot_ops, result, now)

    # Nasiya tovar tamg'alari (ixtiyoriy): PRODUCT bilan birga `tags` / `nasiya_tags` /
    # `product_tags` kelishi mumkin. Har element tovarga biriktiriladi; xatolari
    # boshqa maydonlar kabi errors[] ga tushadi, tovarning o'zi yoziladi.
    tag_items = []
    for ext, v in valid.items():
        item = v["item"]
        if not any(k in item for k in ("tags", "nasiya_tags", "product_tags", "tamga", "tamgas")):
            continue
        pid = product_ids.get(ext)
        if pid is None:
            continue
        raw_tags = None
        for key in ("tags", "nasiya_tags", "product_tags", "tamga", "tamgas"):
            if key in item and item.get(key) not in (None, ""):
                raw_tags = item.get(key)
                break
        if raw_tags is None:
            continue
        tag_items.append((pid, ext, item, raw_tags))
    if tag_items:
        from apps.nasiya import tags as tag_store
        for pid, ext, item, raw_tags in tag_items:
            default_doc = item.get("doc_id", item.get("document_id"))
            try:
                def _opt(*keys):
                    return next((item[k] for k in keys if k in item and item.get(k) not in (None, "")), None)
                entries, parse_errors = tag_store.parse_tag_entries(
                    tags=raw_tags, default_doc_id=default_doc,
                    default_imei1=_opt("imei1", "imei_1", "imei"),
                    default_imei2=_opt("imei2", "imei_2"),
                    default_created_at=_opt("created_at", "createdAt", "external_created_at"),
                )
                product = await session.get(Product, pid)
                if product is None:
                    continue
                applied = await tag_store.upload_tags(
                    session, pid, entries=entries, parse_errors=parse_errors)
                for err in applied["errors"][:50]:
                    result.errors.append(
                        f"product {ext} tag ({err.get('code')}): {err.get('error')}")
            except Exception as exc:  # noqa: BLE001
                detail = getattr(exc, "detail", None)
                message = detail.get("message") if isinstance(detail, dict) else str(detail or exc)
                result.errors.append(f"product {ext} tag: {message}")

    if update_rows:
        v = _unnest(
            update_rows,
            column("external_id", String), column("name", String), column("unit", String),
            column("vat_rate", Numeric), column("sku", String), column("mxik_code", String),
            column("gtin", String), column("is_marked", Boolean), column("is_weighted", Boolean),
            column("is_active", Boolean), column("category_id", Integer),
            column("brand_id", Integer), column("package_code", String),
            column("cost_price", Numeric), column("min_stock", Numeric),
            column("allow_negative", Boolean),
        )
        await session.execute(
            sa_update(Product)
            .where(Product.external_id == v.c.external_id)
            .values(
                name=v.c.name,
                unit=func.coalesce(cast(v.c.unit, String), Product.unit),
                vat_rate=func.coalesce(cast(v.c.vat_rate, Numeric), Product.vat_rate),
                sku=func.coalesce(cast(v.c.sku, String), Product.sku),
                mxik_code=func.coalesce(cast(v.c.mxik_code, String), Product.mxik_code),
                package_code=func.coalesce(cast(v.c.package_code, String), Product.package_code),
                gtin=func.coalesce(cast(v.c.gtin, String), Product.gtin),
                is_marked=func.coalesce(cast(v.c.is_marked, Boolean), Product.is_marked),
                is_weighted=func.coalesce(cast(v.c.is_weighted, Boolean), Product.is_weighted),
                is_active=func.coalesce(cast(v.c.is_active, Boolean), Product.is_active),
                allow_negative=func.coalesce(cast(v.c.allow_negative, Boolean), Product.allow_negative),
                category_id=func.coalesce(cast(v.c.category_id, Integer), Product.category_id),
                brand_id=func.coalesce(cast(v.c.brand_id, Integer), Product.brand_id),
                cost_price=func.coalesce(cast(v.c.cost_price, Numeric), Product.cost_price),
                min_stock=func.coalesce(cast(v.c.min_stock, Numeric), Product.min_stock),
                updated_at=now,
                deleted_at=None,
            )
        )
        result.updated += len(update_rows)

    # --- tovar tavsiflari (faqat kelgan kalitlar; kelmaganiga tegilmaydi) ---
    spec_updates = [(ext, v["specs"]) for ext, v in valid.items() if v.get("specs")]
    if spec_updates:
        for ext, values in spec_updates:
            await session.execute(
                sa_update(Product).where(Product.external_id == ext)
                .values(**values, updated_at=now))
        result.updated += 0        # sanoq yuqorida — tavsif qo'shimcha, qator takrorlanmaydi

    # --- tavsiflar va modellar (2026-12-12; faqat kelgan kalitlar — kelmaganiga tegilmaydi) ---
    from apps.product import models_data as product_models

    extra_updates: list[tuple[int, dict]] = []
    for ext, v in valid.items():
        item = v["item"]
        if not any(k in item for k in ("description", "description_html", "models")):
            continue
        pid = product_ids.get(ext)
        if pid is None:
            continue
        vals: dict = {}
        if "description" in item:
            vals["description"] = product_models.clean_text(item.get("description")) or None
        if "description_html" in item:
            vals["description_html"] = product_models.sanitize_html(item.get("description_html")) or None
        if "models" in item:
            try:
                vals["models"] = product_models.normalize_models(item.get("models")) or None
            except ValueError as exc:
                result.errors.append(f"product {ext}: {exc}")
        if vals:
            extra_updates.append((pid, vals))
    for pid, vals in extra_updates:
        await session.execute(
            sa_update(Product).where(Product.id == pid).values(**vals, updated_at=now))

    # --- shtrix-kodlar ---
    # PRODUCT da `barcodes` ro'yxati tovar kodlarining haqiqati: kamida bitta kod
    # bilan kelsa, tovarda aynan shu kodlar qoladi — ro'yxatda yo'qlari olib
    # tashlanadi (qayta yuborish tahrirlaydi, ustiga qo'shmaydi). Kalit yo'q yoki
    # bo'sh — kodlar avvalgidek tegilmaydi (1C ba'zan bo'sh maydonni `[]` yuboradi).
    # Avval olib tashlash, keyin biriktirish: bitta paket ichida kod bir tovardan
    # boshqasiga o'tsa ham ishlaydi.
    wanted_barcodes: dict[int, list] = {}
    for ext, v in valid.items():
        pid = product_ids.get(ext)
        if pid is None:
            continue
        wanted_barcodes.setdefault(pid, []).extend(v["item"].get("barcodes") or [])
    await detach_barcodes_outside(session, wanted_barcodes, result)
    await attach_barcodes(session, wanted_barcodes, result, now)

    # To'plamlar: tarkib va son (tekshirilgan rejalar) — tovarlar yozilgandan keyin, shu tranzaksiyada
    if bundle_plans:
        from apps.product import bundles as product_bundles
        await product_bundles.apply_plans(session, bundle_plans, product_ids, result, now)

    # IKPU'siz (yoki noto'g'ri formatdagi kodli) kelgan tovarlar: Tasnif'dan shtrix-kod bo'yicha
    # bir ma'noli kod bo'lsa shu tranzaksiyada yoziladi — kassa sotuvgacha tayyor tovarni oladi.
    # 1C to'g'ri kod yuborgan bo'lsa tegilmaydi; xatosi sinxronni to'xtatmaydi.
    try:
        from apps.mxik import autofill as mxik_autofill
        await mxik_autofill.fill_in_session(session, product_ids.values(), source="1C",
                                            company_id=default_company_id)
    except Exception:  # noqa: BLE001
        pass

    await _invalidate_barcode_cache(session, set(product_ids.values()))
    # Tasnif takliflari 1C'dan kelgan tayyor kodlardan o'rganadi (markaziy jadval; xatosi sinxronni to'xtatmaydi)
    try:
        from apps.mxik import learn as mxik_learn
        await mxik_learn.remember(
            [(v["item"].get("name"), v["item"].get("mxik_code")) for v in valid.values() if v["item"].get("mxik_code")],
            confirmed=False,
        )
    except Exception:  # noqa: BLE001
        pass
    return result


# Matn sifatida kelib qolsa ham kod emas: bo'sh massiv/obyekt, "null" va h.k.
_JUNK_CODES = {"[]", "{}", "null", "none", "nil", "undefined"}


def _clean_barcodes(raws, pid: int, result: UpsertResult) -> list:
    """Shtrix-kod ro'yxatini tozalash: faqat satr/son elementlar qoladi; ichma-ich
    ro'yxat bir daraja ochiladi; `[]`, `{}`, null, bo'sh satr va boshqa
    «kod bo'lmagan» elementlar rad etilmaydi — e'tiborsiz qoldirilib
    warnings[] ga yoziladi (1C ba'zan bo'sh maydonni `[]` qilib yuboradi)."""
    if raws is None:
        return []
    if isinstance(raws, (str, int)):
        raws = [raws]
    if not isinstance(raws, (list, tuple)):
        result.warnings.append(f"barcodes ignored for product id={pid}: not a list ({raws!r})")
        return []
    out: list = []
    for raw in raws:
        if isinstance(raw, (list, tuple)):
            if not raw:
                result.warnings.append(f"barcode skipped for product id={pid}: empty list")
                continue
            for inner in raw:
                if isinstance(inner, (str, int)) and not isinstance(inner, bool):
                    out.append(inner)
                else:
                    result.warnings.append(f"barcode skipped for product id={pid}: not a code ({inner!r})")
            continue
        if raw is None:
            continue  # bo'sh maydon — avvalgidek indamay o'tkaziladi
        if isinstance(raw, bool) or not isinstance(raw, (str, int)):
            result.warnings.append(f"barcode skipped for product id={pid}: not a code ({raw!r})")
            continue
        text_ = str(raw).strip()
        if not text_:
            continue  # bo'sh satr — avvalgidek indamay o'tkaziladi
        if text_.lower() in _JUNK_CODES:
            result.warnings.append(f"barcode skipped for product id={pid}: not a code ({text_!r})")
            continue
        out.append(raw)
    return out


async def detach_barcodes_outside(
    session: AsyncSession,
    wanted: dict[int, list],
    result: UpsertResult,
) -> int:
    """PRODUCT: ro'yxati kamida bitta kod bilan kelgan tovarlarning ro'yxatdan
    tashqaridagi shtrix-kodlari olib tashlanadi — 1C yuborgan ro'yxat tovar
    kodlarining haqiqati. Bo'sh ro'yxatli / kalitsiz tovar tegilmaydi.
    Qaytaradi: olib tashlangan kodlar soni (`result.detached` ga ham yoziladi)."""
    keep: dict[int, set[str]] = {}
    scratch = UpsertResult()  # ogohlantirishlarni attach_barcodes bir marta yozadi
    for pid, raws in wanted.items():
        codes = {c for c in (_norm_code(r) for r in _clean_barcodes(raws, pid, scratch)) if c}
        if codes:
            keep[pid] = codes
    if not keep:
        return 0
    rows = (await session.execute(
        select(ProductBarcode.product_id, ProductBarcode.barcode)
        .where(_in(ProductBarcode.product_id, list(keep)))
    )).all()
    drop = [(pid, code) for pid, code in rows if code not in keep[pid]]
    if drop:
        # Bitta massiv-parametr (unnest): katta paketda ham asyncpg parametr chegarasiga tegmaydi
        keys = _unnest(drop, column("product_id", Integer), column("barcode", String))
        await session.execute(
            sa.delete(ProductBarcode).where(
                tuple_(ProductBarcode.product_id, ProductBarcode.barcode)
                .in_(select(keys.c.product_id, keys.c.barcode))
            )
        )
        result.detached += len(drop)
    return len(drop)


async def attach_barcodes(
    session: AsyncSession,
    wanted: dict[int, list],
    result: UpsertResult,
    now: datetime,
) -> set[int]:
    """Tovarlarga shtrix-kod biriktirish (PRODUCT va PRICE uchun bitta qoida):
    {product_id: [kodlar]} — tovarda bor kod inobatga olinmaydi, yo'g'i qo'shiladi,
    mavjudlari o'chirilmaydi; boshqa tovarga tegishli kod errors[] ga tushadi.
    1 SELECT + 1 INSERT. Qaytaradi: yangi kod olgan tovarlar id lari."""
    barcode_owner: dict[str, int] = {}
    barcode_rows = []
    conflicts: list[tuple[str, int]] = []  # (kod, egasi tovar id)
    for pid, raws in wanted.items():
        for raw in _clean_barcodes(raws, pid, result):
            code = _norm_code(raw)
            if not code:
                continue
            if code in barcode_owner:
                if barcode_owner[code] != pid:
                    conflicts.append((code, barcode_owner[code]))
                continue
            barcode_owner[code] = pid
            barcode_rows.append({"product_id": pid, "barcode": code})
    if not barcode_rows:
        return set()
    codes = [r["barcode"] for r in barcode_rows]
    existing_bc = dict((await session.execute(
        select(ProductBarcode.barcode, ProductBarcode.product_id)
        .where(_in(ProductBarcode.barcode, codes))
    )).all())
    to_insert = []
    for r in barcode_rows:
        owner = existing_bc.get(r["barcode"])
        if owner is None:
            to_insert.append(r)
        elif owner != r["product_id"]:
            conflicts.append((r["barcode"], owner))
    # To'qnashgan tovarlarning 1C kodi ham xabarda bo'lsin — tuzatish oson bo'ladi
    if conflicts:
        owner_ids = {owner for _, owner in conflicts}
        ext_map = dict((await session.execute(
            select(Product.id, Product.external_id).where(Product.id.in_(owner_ids))
        )).all())
        for code, owner in conflicts:
            ext = ext_map.get(owner) or "-"
            result.errors.append(
                f"barcode {code} belongs to another product (id={owner}, ext={ext})")
    if to_insert:
        await session.execute(
            _insert_rows(ProductBarcode, to_insert, created_at=now)
            .on_conflict_do_nothing(index_elements=[ProductBarcode.barcode])
        )
    return {r["product_id"] for r in to_insert}


SCALE_PLU_MAX = 65535   # tarozi PLU raqami 16 bitlik


async def apply_scale_slots(
    session: AsyncSession, ops: dict[tuple, int | None], result: UpsertResult, now
) -> None:
    """Tarozi slotlarini kompaniya bo'yicha o'rnatish/bo'shatish.

    ops: (company_id, product_id) → slot yoki None. Qoidalar:
      - slot kompaniya ichida noyob: boshqa tovarda band bo'lsa — errors[];
      - tovarda boshqa slot bo'lsa — almashtiriladi;
      - None — tovarning sloti bo'shatiladi (deleted_at, yozuv qoladi);
      - kompaniyalar orasida bir xil raqam bemalol.
    """
    if not ops:
        return
    companies = {c for c, _p in ops}
    active = (await session.execute(
        select(ScaleSlot).where(_in(ScaleSlot.company_id, companies), ScaleSlot.deleted_at.is_(None))
    )).scalars().all()
    by_product = {(r.company_id, r.product_id): r for r in active}
    by_plu = {(r.company_id, r.scale_plu): r for r in active}

    for (comp, pid), plu in ops.items():
        current = by_product.get((comp, pid))
        if plu is None:
            if current is not None:
                current.deleted_at = now
                current.updated_at = now
                by_plu.pop((comp, current.scale_plu), None)
                by_product.pop((comp, pid), None)
            continue
        holder = by_plu.get((comp, plu))
        if holder is not None and holder.product_id != pid:
            holder_ext = (await session.execute(
                select(Product.external_id).where(Product.id == holder.product_id)
            )).scalar_one_or_none()
            result.errors.append(
                f"scale_plu {plu} is already used by product {holder.product_id} "
                f"(ext={holder_ext or '-'}) in this company")
            continue
        if current is not None:
            if current.scale_plu != plu:
                by_plu.pop((comp, current.scale_plu), None)
                current.scale_plu = plu
                current.updated_at = now
                by_plu[(comp, plu)] = current
            continue
        row = ScaleSlot(company_id=comp, product_id=pid, scale_plu=plu, created_at=now, updated_at=now)
        session.add(row)
        by_product[(comp, pid)] = row
        by_plu[(comp, plu)] = row
    # Slot o'zgargan tovar POS delta sync'da qayta kelsin
    pids = {pid for _c, pid in ops}
    if pids:
        await session.execute(
            sa_update(Product).where(_in(Product.id, pids)).values(updated_at=now))


async def upsert_prices(
    session: AsyncSession,
    items: list[dict],
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
) -> UpsertResult:
    """Bulk narx upsert. branch_id berilmasa token filiali; 0 = kompaniya narxi
    (token kompaniyasiga bog'lanadi; SUPERADMIN kompaniyasiz yuborsa — chin umumiy narx)."""
    result = UpsertResult()
    now = datetime.now()

    # --- product va branch xaritalari (2-3 SELECT) ---
    ext_needed = {_norm_code(i["product_external_id"]) for i in items if i.get("product_external_id")}
    prod_ext_map = {r[0]: (r[1], r[2]) for r in (await session.execute(
        select(Product.external_id, Product.id, Product.company_id)
        .where(_in(Product.external_id, ext_needed))
    )).all()} if ext_needed else {}
    direct_ids = set()
    for i in items:
        if i.get("product_id") is not None and str(i["product_id"]).isdigit():
            direct_ids.add(int(i["product_id"]))
    valid_direct = dict((await session.execute(
        select(Product.id, Product.company_id).where(_in(Product.id, direct_ids)))).all()
    ) if direct_ids else {}

    branch_req = set()
    for i in items:
        b = i.get("branch_id")
        if b not in (None, 0, "0") and str(b).isdigit():
            branch_req.add(int(b))
    branch_map = dict((await session.execute(
        select(Branch.id, Branch.company_id).where(_in(Branch.id, branch_req))
    )).all()) if branch_req else {}
    # Filialning 1C kodi bo'yicha (o'qishdagi branch-data/{kod} kabi) —
    # faqat token kompaniyasi ichida, bitta SELECT
    ext_req = {_norm_code(i.get("branch_external_id")) for i in items if i.get("branch_external_id")}
    ext_query = select(Branch.external_id, Branch.id, Branch.company_id).where(_in(Branch.external_id, ext_req))
    if default_company_id is not None:
        ext_query = ext_query.where(Branch.company_id == default_company_id)
    branch_ext_map = {r[0]: (r[1], r[2]) for r in (await session.execute(ext_query)).all()} if ext_req else {}

    # --- validatsiya + dedupe ---
    entries: dict[tuple, dict] = {}
    slot_ops: dict[tuple, int | None] = {}     # (company_id, product_id) → slot | None (bo'shatish)
    # Narx bilan birga kelgan shtrix-kodlar: product_id → kodlar (faqat qabul
    # qilingan elementlardan; yo'q bo'lsa — avvalgidek faqat narx)
    wanted_barcodes: dict[int, list] = {}
    slot_only = 0
    dup_updates = 0
    rate_book = price_currency.RateBook(session)   # valyutadagi narx: kurslar paket bo'yicha bir marta o'qiladi
    for item in items:
        pid, pcomp = None, None
        if item.get("product_id") is not None and str(item["product_id"]).isdigit():
            direct = int(item["product_id"])
            if direct in valid_direct:
                pid, pcomp = direct, valid_direct[direct]
        elif item.get("product_external_id"):
            found = prod_ext_map.get(_norm_code(item["product_external_id"]))
            if found:
                pid, pcomp = found
        has_slot = "scale_plu" in item
        if pid is None or (item.get("price") is None and not has_slot):
            result.errors.append(f"price: product and price (or scale_plu) required: {item}")
            continue
        label = item.get("product_external_id") or pid
        # Faqat o'z kompaniyasi yoki umumiy (kompaniyasiz) tovarga narx qo'yish mumkin
        if default_company_id is not None and pcomp not in (None, default_company_id):
            result.errors.append(f"price (product {label}): product belongs to another company")
            continue
        raw_b = item.get("branch_id")
        raw_ext = _norm_code(item.get("branch_external_id"))
        if raw_ext:
            found = branch_ext_map.get(raw_ext)
            if found is None:
                result.errors.append(
                    f"price (product {label}): branch_external_id {raw_ext} not found in this company")
                continue
            bid, bcomp = found
            if raw_b not in (None, 0, "0") and str(raw_b).isdigit() and int(raw_b) != bid:
                result.errors.append(
                    f"price (product {label}): branch_external_id {raw_ext} and branch_id {raw_b} "
                    f"point to different branches")
                continue
            comp = bcomp if bcomp is not None else default_company_id
        elif raw_b in (0, "0"):
            bid, comp = None, default_company_id
        elif raw_b is None:
            bid, comp = default_branch_id, default_company_id
        else:
            if not str(raw_b).isdigit() or int(raw_b) not in branch_map:
                result.errors.append(f"price (product {label}): branch_id {raw_b} not found in branches")
                continue
            bid = int(raw_b)
            bcomp = branch_map[bid]
            if default_company_id is not None and bcomp is not None and bcomp != default_company_id:
                result.errors.append(f"price (product {label}): branch_id {raw_b} belongs to another company")
                continue
            comp = bcomp if bcomp is not None else default_company_id
        # Tarozi sloti — kompaniya bo'yicha; narxsiz item faqat slotni o'rnatadi
        if has_slot:
            if comp is None:
                result.errors.append(f"price (product {label}): scale_plu requires a company")
                continue
            raw_plu = item.get("scale_plu")
            if raw_plu in (None, "", 0, "0"):
                slot_ops[(comp, pid)] = None
            elif str(raw_plu).isdigit() and 1 <= int(raw_plu) <= SCALE_PLU_MAX:
                slot_ops[(comp, pid)] = int(raw_plu)
            else:
                result.errors.append(
                    f"price (product {label}): scale_plu must be 1..{SCALE_PLU_MAX}: {raw_plu}")
                continue
        raw_codes = item.get("barcodes")
        if isinstance(raw_codes, (str, int)):
            raw_codes = [raw_codes]
        try:
            price_val = _money_or_none(item.get("price"))
        except ValueError:
            result.errors.append(f"price (product {label}): invalid price: {item.get('price')}")
            continue
        if price_val is None:
            # Kalit yo'q yoki "" — narx yuborilmagan: mavjud narx o'zgarmaydi,
            # faqat shtrix-kod / tarozi sloti yoziladi
            slot_only += 1
            if raw_codes:
                wanted_barcodes.setdefault(pid, []).extend(raw_codes)
            continue
        # Valyutadagi narx (docs/MULTI_CURRENCY.md 11): `currency` so'mdan boshqa bo'lsa narx amaldagi kurs bilan
        # so'mga o'giriladi, asl qiymati yonida qoladi. Kurs yuklanmagan / kod noto'g'ri — narx yozilmaydi
        # (noto'g'ri narxdagi kabi; tarozi sloti avvalgidek). So'mda — hammasi avvalgidek.
        try:
            converted = await price_currency.convert(rate_book, company_id=comp, branch_id=bid,
                                                     currency=item.get("currency"), amount=price_val)
        except price_currency.PriceCurrencyError as e:
            result.errors.append(f"price (product {label}): {e.raw}")
            continue
        if raw_codes:
            wanted_barcodes.setdefault(pid, []).extend(raw_codes)
        # Filial narxida (pid, bid) unikal; kompaniya/umumiy narxda (pid, comp)
        key = (pid, bid, comp if bid is None else None)
        if key in entries:
            dup_updates += 1
        if converted is not None:
            entries[key] = {**converted.columns(), "company_id": comp}
        else:
            entries[key] = {"price": price_val, "currency": item.get("currency") or None,
                            "company_id": comp, **price_currency.SOM_COLUMNS}
    result.updated += dup_updates
    if slot_ops:
        result.updated += slot_only
        await apply_scale_slots(session, slot_ops, result, now)
    # Shtrix-kodlar (PRODUCT bilan bir xil qoida). Yangi kod olgan tovar POS
    # delta sync uchun touch qilinadi — narx yozilmasa ham
    bc_pids: set[int] = set()
    if wanted_barcodes:
        bc_pids = await attach_barcodes(session, wanted_barcodes, result, now)
    if not entries:
        if bc_pids:
            await session.execute(sa_update(Product).where(_in(Product.id, bc_pids)).values(updated_at=now))
            await _invalidate_barcode_cache(session, bc_pids)
        return result

    # --- mavjudlarini aniqlash ---
    pair_keys = [(k[0], k[1]) for k in entries if k[1] is not None]
    comp_keys = [(k[0], k[2]) for k in entries if k[1] is None and k[2] is not None]
    glob_pids = [k[0] for k in entries if k[1] is None and k[2] is None]
    existing: set = set()
    if pair_keys:
        keys = _unnest(pair_keys, column("product_id", Integer), column("branch_id", Integer))
        existing |= {(r[0], r[1], None) for r in (await session.execute(
            select(Price.product_id, Price.branch_id)
            .where(tuple_(Price.product_id, Price.branch_id).in_(select(keys.c.product_id, keys.c.branch_id)))
        )).all()}
    if comp_keys:
        keys = _unnest(comp_keys, column("product_id", Integer), column("company_id", Integer))
        existing |= {(r[0], None, r[1]) for r in (await session.execute(
            select(Price.product_id, Price.company_id).where(
                Price.branch_id.is_(None),
                tuple_(Price.product_id, Price.company_id).in_(select(keys.c.product_id, keys.c.company_id)))
        )).all()}
    if glob_pids:
        existing |= {(r[0], None, None) for r in (await session.execute(
            select(Price.product_id).where(
                Price.branch_id.is_(None),
                Price.company_id.is_(None),
                _in(Price.product_id, glob_pids))
        )).all()}

    ins_branch, ins_comp, ins_glob = [], [], []
    upd_branch, upd_comp, upd_glob = [], [], []
    for key, val in entries.items():
        pid, bid, comp = key
        # Valyuta ustunlari: so'mdagi narxda bo'sh (avvalgi valyuta belgisi tozalanadi), valyutadagida — asl narx
        cur = (val["price_cur"], val["price_currency"], val["currency_rate"])
        if key in existing:
            if bid is not None:
                upd_branch.append((pid, bid, val["price"], val["currency"]) + cur)
            elif comp is not None:
                upd_comp.append((pid, comp, val["price"], val["currency"]) + cur)
            else:
                upd_glob.append((pid, val["price"], val["currency"]) + cur)
        else:
            row = {"product_id": pid, "branch_id": bid, "company_id": val["company_id"],
                   "price": val["price"], "currency": val["currency"] or "UZS",
                   "price_cur": cur[0], "price_currency": cur[1], "currency_rate": cur[2]}
            (ins_branch if bid is not None else ins_comp if comp is not None else ins_glob).append(row)

    def _conflict_set(stmt) -> dict:
        # Parallel yozuv to'qnashuvi: narx va valyuta ustunlari kelganidek; `currency` faqat valyutadagi narxda UZS
        # bo'ladi (so'mdagida avvalgidek tegilmaydi)
        return {"price": stmt.excluded.price, "updated_at": now,
                "price_cur": stmt.excluded.price_cur, "price_currency": stmt.excluded.price_currency,
                "currency_rate": stmt.excluded.currency_rate,
                "currency": case((stmt.excluded.price_currency.isnot(None), price_currency.BASE), else_=Price.currency)}

    if ins_branch:
        stmt = _insert_rows(Price, ins_branch, created_at=now, updated_at=now)
        stmt = stmt.on_conflict_do_update(
            constraint="uq_price_product_branch",
            set_=_conflict_set(stmt))
        await session.execute(stmt)
    if ins_comp:
        stmt = _insert_rows(Price, ins_comp, created_at=now, updated_at=now)
        stmt = stmt.on_conflict_do_update(
            index_elements=[Price.product_id, Price.company_id],
            index_where=and_(Price.branch_id.is_(None), Price.company_id.isnot(None)),
            set_=_conflict_set(stmt))
        await session.execute(stmt)
    if ins_glob:
        stmt = _insert_rows(Price, ins_glob, created_at=now, updated_at=now)
        stmt = stmt.on_conflict_do_update(
            index_elements=[Price.product_id],
            index_where=and_(Price.branch_id.is_(None), Price.company_id.is_(None)),
            set_=_conflict_set(stmt))
        await session.execute(stmt)
    result.created += len(ins_branch) + len(ins_comp) + len(ins_glob)

    cur_cols = (column("price_cur", Numeric), column("price_currency", String), column("currency_rate", Numeric))

    def _cur_values(v) -> dict:
        return {"price_cur": cast(v.c.price_cur, Numeric), "price_currency": cast(v.c.price_currency, String),
                "currency_rate": cast(v.c.currency_rate, Numeric)}

    if upd_branch:
        v = _unnest(upd_branch, column("product_id", Integer), column("branch_id", Integer),
                    column("price", Numeric), column("currency", String), *cur_cols)
        await session.execute(
            sa_update(Price)
            .where(Price.product_id == v.c.product_id, Price.branch_id == v.c.branch_id)
            .values(price=cast(v.c.price, Numeric),
                    currency=func.coalesce(cast(v.c.currency, String), Price.currency),
                    updated_at=now, **_cur_values(v)))
    if upd_comp:
        v = _unnest(upd_comp, column("product_id", Integer), column("company_id", Integer),
                    column("price", Numeric), column("currency", String), *cur_cols)
        await session.execute(
            sa_update(Price)
            .where(Price.product_id == v.c.product_id, Price.branch_id.is_(None),
                   Price.company_id == v.c.company_id)
            .values(price=cast(v.c.price, Numeric),
                    currency=func.coalesce(cast(v.c.currency, String), Price.currency),
                    updated_at=now, **_cur_values(v)))
    if upd_glob:
        v = _unnest(upd_glob, column("product_id", Integer),
                    column("price", Numeric), column("currency", String), *cur_cols)
        await session.execute(
            sa_update(Price)
            .where(Price.product_id == v.c.product_id, Price.branch_id.is_(None),
                   Price.company_id.is_(None))
            .values(price=cast(v.c.price, Numeric),
                    currency=func.coalesce(cast(v.c.currency, String), Price.currency),
                    updated_at=now, **_cur_values(v)))
    result.updated += len(upd_branch) + len(upd_comp) + len(upd_glob)

    # --- delta sync + kesh: ota productlarni bitta so'rovda touch ---
    pids = {k[0] for k in entries} | bc_pids
    await session.execute(sa_update(Product).where(_in(Product.id, pids)).values(updated_at=now))
    await _invalidate_barcode_cache(session, pids)
    return result


async def upsert_warehouses(
    session: AsyncSession,
    items: list[dict],
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
) -> UpsertResult:
    result = UpsertResult()
    for item in items:
        external_id = _norm_code(item.get("external_id"))
        if not external_id or not item.get("name"):
            result.errors.append(f"warehouse: external_id/name required: {item}")
            continue
        try:
            company_id = await _resolve_company_id(session, item, default_company_id)
            branch_id = await _resolve_branch_id(
                session, item, default_branch_id, company_id, use_default=True
            )
        except LookupError as e:
            result.errors.append(f"warehouse {external_id}: {e}")
            continue
        warehouse = await _get_by_external_id(session, Warehouse, external_id)
        if warehouse is None:
            warehouse = Warehouse(external_id=str(external_id), name=item["name"])
            session.add(warehouse)
            result.created += 1
        else:
            warehouse.name = item["name"]
            result.updated += 1
        warehouse.deleted_at = None
        if branch_id is not None:
            warehouse.branch_id = branch_id
        if company_id is not None:
            warehouse.company_id = company_id
        # Ixtiyoriy `is_main`: true — filialning asosiy ombori (boshqalari false), false — olib tashlash
        if item.get("is_main") is True:
            from apps.warehouse.routes import make_main
            await session.flush()
            await make_main(session, warehouse)
        elif item.get("is_main") is False:
            warehouse.is_main = False
    return result


async def upsert_cashboxes(
    session: AsyncSession,
    items: list[dict],
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
) -> UpsertResult:
    """Kassa: token egasining kompaniyasi/filialiga avtomatik bog'lanadi.

    branch_id berilmasa token egasining filiali olinadi; berilsa mavjudligi
    va o'z kompaniyaga tegishliligi tekshiriladi (WAREHOUSE bilan bir xil).
    """
    result = UpsertResult()
    for item in items:
        external_id = _norm_code(item.get("external_id"))
        if not external_id or not item.get("name"):
            result.errors.append(f"cashbox: external_id/name required: {item}")
            continue
        try:
            company_id = await _resolve_company_id(session, item, default_company_id)
            branch_id = await _resolve_branch_id(
                session, item, default_branch_id, company_id, use_default=True
            )
        except LookupError as e:
            result.errors.append(f"cashbox {external_id}: {e}")
            continue
        cashbox = await _get_by_external_id(session, Cashbox, external_id)
        if cashbox is None:
            cashbox = Cashbox(external_id=str(external_id), name=item["name"])
            session.add(cashbox)
            result.created += 1
        else:
            cashbox.name = item["name"]
            result.updated += 1
        cashbox.deleted_at = None  # 1C qayta yuborsa — tiklanadi
        if branch_id is not None:
            cashbox.branch_id = branch_id
        if item.get("is_active") is not None:
            cashbox.is_active = bool(item["is_active"])
        if "type" in item:  # ixtiyoriy: CASH / CARD / TRANSFER / OTHER (bo'sh — olib tashlanadi)
            try:
                cashbox.type = normalize_cashbox_type(item.get("type"))
            except ValueError as e:
                result.errors.append(f"cashbox {external_id}: {e}")
        if "currency" in item:  # ixtiyoriy: kassa valyutasi (USD, EUR …); bo'sh yoki UZS — belgilanmagan (so'm)
            from apps.currency import money as currency_money
            try:
                code = currency_money.normalize(item.get("currency"))
                cashbox.currency = None if code == currency_money.BASE else code
            except currency_money.CurrencyError as e:
                result.errors.append(f"cashbox {external_id}: {e}")
    return result


def _parse_rate_date(value) -> datetime | None:
    """Kurs sanasi: `2026-11-21`, `2026-11-21T09:30:00`, `21.11.2026` — bo'sh bo'lsa None (hozir)."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    text = str(value).strip()
    try:
        if re.fullmatch(r"\d{2}\.\d{2}\.\d{4}", text):
            return datetime.strptime(text, "%d.%m.%Y")
        return datetime.fromisoformat(text.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        raise LookupError(f"date noto'g'ri format: {value!r} (YYYY-MM-DD yoki ISO 8601 kutiladi)")


async def upsert_currency_rates(
    session: AsyncSession,
    items: list[dict],
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
) -> UpsertResult:
    """1C uchun: `CURRENCY_RATE` — valyuta kurslari (docs/MULTI_CURRENCY.md), items[] har biri bitta kurs.

    Kalitlar: `currency` (USD, EUR …; majburiy), `rate` (1 birlik valyuta necha so'm; majburiy, > 0), ixtiyoriy
    `multiplier` (1C «kratnost»: kurs shuncha birlik uchun berilgan — 100 RUB = 14200 → rate 14200, multiplier 100),
    `date` (qachondan amal qiladi — `YYYY-MM-DD` yoki ISO vaqt; berilmasa hozirdan), `branch_external_id` / `branch_id`
    (faqat shu filial uchun; berilmasa butun kompaniya — kalit filialga bog'langan bo'lsa ham), `name`, `external_id`
    (1C yozuv kodi). Qayta yuborish: `external_id` bo'yicha, bo'lmasa (valyuta, filial, sana) bo'yicha o'sha qator
    yangilanadi — dublikat chiqmaydi. Har kurs tarixda qoladi; amaldagisi — sanasi eng oxirgi (kelajakdagisi hali emas).
    Faqat berilgan sessiyaga yozadi (sinov rejimi qo'llaydi)."""
    from apps.currency import money as currency_money
    from apps.currency import service as currency_service

    result = UpsertResult()
    touched: set[int | None] = set()
    for item in items:
        raw = item.get("currency") or item.get("code")
        label = str(raw or "?")[:20]
        try:
            if not raw or item.get("rate") in (None, ""):
                raise currency_money.CurrencyError("currency va rate majburiy")
            company_id = await _resolve_company_id(session, item, default_company_id)
            branch_id = await _resolve_branch_id(session, item, default_branch_id, company_id, use_default=False)
            _, created = await currency_service.set_rate(
                session, company_id=company_id, branch_id=branch_id, currency=raw, rate=item.get("rate"),
                multiplier=item.get("multiplier"), valid_from=_parse_rate_date(item.get("date") or item.get("valid_from")),
                name=item.get("name"), source="1C", external_id=_norm_code(item.get("external_id")))
        except (LookupError, currency_money.CurrencyError) as e:
            result.errors.append(f"currency rate {label}: {e}")
            continue
        touched.add(company_id)
        if created:
            result.created += 1
        else:
            result.updated += 1
    # Valyutadagi narxlar yangi kurs bilan darhol qayta hisoblanadi (o'sha tranzaksiyada; kelajak sanali kurs — fon
    # vazifada o'z vaqtida). Kompaniyasiz (SUPERADMIN) kurs — hamma kompaniya narxiga tegishi mumkin.
    for company_id in touched:
        await price_currency.reprice(session, company_id=company_id)
    return result


# 1C dan kelgan qoldiq ikki xil bo'ladi:
#  - hujjatsiz item — SURAT: "hozir shuncha bor", qoldiq shu raqamga tenglanadi;
#  - `document_id` li item — HUJJAT: kirim (+) yoki chiqim (−), qoldiqqa
#    QO'SHILADI. Har hujjat tarixda o'z qatori bilan turadi, shu raqam bo'yicha
#    qayta yuborilsa almashtiriladi, PATCH bilan istalgan vaqtda tuzatiladi.
STOCK_SNAPSHOT_DOC_TYPE = "1C_SYNC"
STOCK_DOCUMENT_DOC_TYPE = "1C_DOC"
# Hisobdan chiqarish hujjati (entity_type WRITE_OFF): alohida nom fazosi —
# STOCK hujjatlari bilan raqami bir xil bo'lsa ham aralashmaydi.
WRITE_OFF_DOC_TYPE = "1C_WRITE_OFF"
# Ta'minotchiga qaytarish hujjati (entity_type SUPPLIER_RETURN): hisobdan
# chiqarish bilan bir xil ishlaydi, lekin turi boshqa — tarixda
# SUPPLIER_RETURN harakati, o'z nom fazosi (1C_SUPPLIER_RETURN).
SUPPLIER_RETURN_DOC_TYPE = "1C_SUPPLIER_RETURN"
# Reviziya hujjati (entity_type INVENTORY_AUDIT): sanalgan miqdor, farq tarixda.
INVENTORY_DOC_TYPE = "1C_INVENTORY"


class _LotFields(NamedTuple):
    """STOCK elementidagi partiya ma'lumoti (2026-12-18) — hammasi ixtiyoriy: `cost_price` (bir dona tannarxi),
    `expiry_date` (yaroqlilik muddati), `received_at` (kirim sanasi — FIFO tartibi). Partiya hisobi yoqilgan
    kompaniyada (gibrid rejim) ishlatiladi; yoqilmagan bo'lsa qabul qilinadi, lekin saqlanmaydi (`warnings[]`)."""
    cost: Decimal | None = None
    expiry: date | None = None
    received: datetime | None = None
    #: Tannarx boshqa valyutada kelgan (`currency`): (asl narx, valyuta kodi, kurs). O'qilganda kurs hali `None` va
    #: `cost` o'sha valyutada; `_CostRates.to_som` dan keyin `cost` so'mda, kurs — kirim kunidagi kurs.
    cur: tuple | None = None
    #: `allow_below_cost`: partiyani tannarxidan past sotish mumkinmi (`False` — taqiq); `None` — aytilmagan.
    below: bool | None = None

    @property
    def described(self) -> bool:
        """Tannarx / yaroqlilik / kirim sanasi berilgan — bular faqat YANGI partiyani tasvirlaydi."""
        return any(value is not None for value in self[:4])

    @property
    def given(self) -> bool:
        return any(value is not None for value in self)


_NO_LOT = _LotFields()
LOT_FIELDS_OFF = ("stock: cost_price / expiry_date / received_at / allow_below_cost were not saved — lot accounting is off for this "
                  "company (mode «1C boshqaradi»); switch the company to the hybrid mode to keep them")


def _stock_lot_fields(item: dict) -> tuple[_LotFields, str | None]:
    """Elementdan partiya maydonlari. Yaroqsiz qiymat — xato matni: element YOZILMAYDI (noto'g'ri tannarx bilan
    partiya ochilgandan ko'ra 1C to'g'rilab qayta yuborgani yaxshi; kirim hujjati raqami bo'yicha idempotent)."""
    cost = None
    if item.get("cost_price") not in (None, ""):
        try:
            cost = _money_or_none(item.get("cost_price"))
        except ValueError:
            cost = None
        if cost is None or cost < 0:
            return _NO_LOT, f"stock: invalid cost_price: {item.get('cost_price')!r} — a number >= 0 is expected"
    ok, expiry = _parse_shelf_date(item.get("expiry_date"))
    if not ok:
        return _NO_LOT, f"stock: invalid expiry_date: {item.get('expiry_date')!r} — YYYY-MM-DD is expected"
    received, problem = _parse_document_date(item.get("received_at"))
    if problem:
        return _NO_LOT, (f"stock: invalid received_at: {item.get('received_at')!r} — YYYY-MM-DD or "
                         f"YYYY-MM-DDTHH:MM:SS, not in the future, is expected")
    cur = None
    if cost is not None:                    # `currency` faqat tannarx bilan ma'noli; so'm / bo'sh — avvalgidek
        try:
            code = price_currency.parse_code(item.get("currency"))
        except price_currency.PriceCurrencyError:
            return _NO_LOT, (f"stock: invalid currency: {item.get('currency')!r} — a currency code like UZS, USD, "
                             f"EUR is expected")
        if code != price_currency.BASE:
            cur = (cost, code, None)
    below = None
    if item.get("allow_below_cost") not in (None, ""):
        below = _as_bool(item.get("allow_below_cost"))
        if below is None:
            return _NO_LOT, (f"stock: invalid allow_below_cost: {item.get('allow_below_cost')!r} — true or false "
                             f"is expected")
    return _LotFields(cost, expiry, received, cur, below), None


COST_PLACES = Decimal("0.0001")              # `stock_lots.cost_price` aniqligi


class _CostRates:
    """Valyutadagi tannarxni so'mga o'giradi (STOCK → `cost_price` + `currency`): KIRIM KUNIDAGI kurs — kirim kuni
    oxirigacha (lekin hozirdan kech emas) kuchga kirgan eng oxirgi kurs, ombor filialining kursi → kompaniya kursi.
    Kurs yuklanmagan — element YOZILMAYDI (narxdagi qoida: noto'g'ri tannarxdan ko'ra qayta yuborilgani yaxshi).
    Bir so'rov ichidagi kesh: ombor → filial, (filial, kun) → kurslar — element boshiga so'rov emas."""

    def __init__(self, session: AsyncSession, now: datetime):
        self.session, self.now = session, now
        self._scope: dict[int, tuple] = {}
        self._rates: dict[tuple, dict[str, Decimal]] = {}

    async def to_som(self, lot: _LotFields, wid: int) -> tuple[_LotFields, str | None]:
        from apps.currency import service as currency_service

        amount, code, _rate = lot.cur
        if wid not in self._scope:
            self._scope[wid] = tuple((await self.session.execute(
                select(Warehouse.branch_id, Warehouse.company_id).where(Warehouse.id == wid))).one())
        branch_id, company_id = self._scope[wid]
        day = (lot.received or self.now).date()
        if (branch_id, day) not in self._rates:
            found = await currency_service.current_rates(
                self.session, branch_id, company_id=company_id, at=min(self.now, datetime.combine(day, time.max)))
            self._rates[(branch_id, day)] = {r.currency: r.rate for r in found}
        rate = self._rates[(branch_id, day)].get(code)
        if rate is None:
            return lot, f"stock: currency {code} has no rate loaded for {day.isoformat()}"
        cost = (Decimal(amount) * rate).quantize(COST_PLACES, rounding=ROUND_HALF_UP)
        return lot._replace(cost=cost, cur=(Decimal(amount), code, rate)), None


# ---------- hujjat sarlavhasi: ta'minotchi, hujjat summasi, izoh, hujjat sanasi (egasining talabi 2026-12-19) ----------
#: Sarlavha kalitlari hujjatning HAR qatorida takrorlanadi (`document_id` kabi) — alohida «sarlavha» obyekti yo'q.
DOC_KEYS = ("supplier_external_id", "total_amount", "comment", "document_date")
DOC_FIELDS_OFF = ("{entity}: supplier_external_id / total_amount / comment / document_date were not saved — supplier "
                  "documents work only in the hybrid mode (in the mode «1C boshqaradi» the supplier balance comes "
                  "with the CUSTOMER `balance`)")


class _DocHead(NamedTuple):
    """Hujjat sarlavhasi — hammasi ixtiyoriy: `supplier` (ta'minotchining 1C kodi), `total` (hujjat summasi — ta'minotchi
    qarzi va nazorat summasi), `comment`, `date` (hujjat sanasi), `currency` (summa valyutasi; `None` — aytilmagan)."""
    supplier: str | None = None
    total: Decimal | None = None
    comment: str | None = None
    date: datetime | None = None
    currency: str | None = None


_NO_HEAD = _DocHead()
#: Hujjat qatorlarida bir xil bo'lishi SHART bo'lgan (pulga tegadigan) maydonlar → kalit nomi
_HEAD_STRICT = {"supplier": "supplier_external_id", "total": "total_amount", "currency": "currency"}


def _document_ids(documents) -> set[str]:
    """Top-level `documents` / `document` ro'yxatidagi hujjat raqamlari (yaroqsizlari ham — rejimni aniqlash uchun)."""
    ids: set[str] = set()
    for doc in documents or []:
        if isinstance(doc, dict):
            did = _norm_code(doc.get("document_id") or doc.get("doc_id"))
            if did:
                ids.add(did)
    return ids


def _parse_document_headers(documents, entity: str = "stock") -> tuple[dict[str, "_DocHead"], dict[str, str]]:
    """Top-level `document` / `documents` bloklarini tekshiradi: {document_id: _DocHead}, rad etilgan hujjatlar.
    Eski usul (sarlavha har qatorda takrorlanadi) o'zgarmaydi — bu faqat qo'shimcha rejim."""
    heads: dict[str, _DocHead] = {}
    bad: dict[str, str] = {}
    for index, doc in enumerate(documents or [], 1):
        if not isinstance(doc, dict):
            bad[f"#{index}"] = f"{entity}: document header #{index} must be an object"
            continue
        did = _norm_code(doc.get("document_id") or doc.get("doc_id"))
        if not did:
            bad[f"#{index}"] = f"{entity}: document header #{index}: document_id is required"
            continue
        if did in bad:
            continue
        head, problem = _doc_head(doc, entity)
        if problem:
            bad.setdefault(did, problem)
            heads.pop(did, None)
            continue
        prev = heads.get(did)
        if prev is not None and prev != head:
            bad[did] = (f"{entity}: document {did} is declared more than once with different header values — "
                        f"nothing written")
            heads.pop(did, None)
            continue
        heads[did] = head
    return heads, bad


def _line_total(item: dict, entity: str = "stock") -> tuple[Decimal | None, str | None]:
    """Yangi rejimda qatorning O'Z summasi: `line_total`, `amount` yoki `total_amount` (qator ichida).
    Ustunlik: `line_total` → `amount` → `total_amount`. Yo'q — None."""
    raw = None
    for key in ("line_total", "amount", "total_amount"):
        if item.get(key) not in (None, ""):
            raw = item.get(key)
            break
    if raw is None:
        return None, None
    try:
        value = _money_or_none(raw)
    except ValueError:
        value = None
    if value is None or value < 0:
        return None, f"{entity}: invalid line total_amount: {raw!r} — a number >= 0 is expected"
    return value, None


def _doc_head(item: dict, entity: str = "stock") -> tuple[_DocHead, str | None]:
    """Elementdan hujjat sarlavhasi. Yaroqsiz qiymat — xato matni: hujjat YOZILMAYDI (noto'g'ri summa bilan qarz
    yozilgandan ko'ra 1C to'g'rilab qayta yuborgani yaxshi — hujjat raqami bo'yicha idempotent)."""
    total = None
    if item.get("total_amount") not in (None, ""):
        try:
            total = _money_or_none(item.get("total_amount"))
        except ValueError:
            total = None
        if total is None or total < 0:
            return _NO_HEAD, f"{entity}: invalid total_amount: {item.get('total_amount')!r} — a number >= 0 is expected"
    when, problem = _parse_document_date(item.get("document_date"))
    if problem:
        return _NO_HEAD, (f"{entity}: invalid document_date: {item.get('document_date')!r} — YYYY-MM-DD or "
                          f"YYYY-MM-DDTHH:MM:SS, not in the future, is expected")
    currency = None
    if item.get("currency") not in (None, ""):
        try:
            currency = price_currency.parse_code(item.get("currency"))
        except price_currency.PriceCurrencyError:
            return _NO_HEAD, (f"{entity}: invalid currency: {item.get('currency')!r} — a currency code like UZS, USD, "
                              f"EUR is expected")
    return _DocHead(_norm_code(item.get("supplier_external_id")) or None, total,
                    str(item.get("comment") or "").strip()[:500] or None, when, currency), None


async def _read_heads(session: AsyncSession, pairs: list[tuple[dict, str | None]], result: UpsertResult, entity: str,
                      company_id: int | None, documents: list[dict] | None = None
                      ) -> tuple[dict[str, _DocHead], dict[str, str], dict[str, Customer]]:
    """(element, hujjat raqami) juftlaridan hujjat sarlavhalari. Qaytaradi: (yaroqli sarlavhalar, rad etilgan hujjat →
    xato matni, ta'minotchi kodi → mijoz). Rad etilgan hujjatning HAMMA qatori yozilmaydi (chaqiruvchi tashlaydi):

      * yaroqsiz summa / sana / valyuta; qatorlarda har xil ta'minotchi, summa yoki valyuta;
      * ta'minotchi summasiz (qarz qancha ekani noma'lum);
      * ta'minotchi TOPILMADI (egasining qarori: xato — hujjat ta'minotchisiz yozilib qolmasin).

    Ikkala usul: eski — sarlavha har qatorda takrorlanadi; yangi — top-level `documents` / `document` blokida
    (hujjat raqami bo'yicha, qatorlarda esa `total_amount` = qatorning o'z summasi). Top-level sarlavha ustun.
    Bitta so'rov uchun ta'minotchilar BIR MARTA qidiriladi (qator boshiga so'rov yo'q). Partiya hisobi o'chiq rejimda
    («1C boshqaradi») sarlavha saqlanmaydi — bitta `warnings[]`, hujjat avvalgidek yoziladi."""
    declared_all, declared_bad = _parse_document_headers(documents, entity)
    referenced = {doc for _item, doc in pairs if doc}
    for key, problem in declared_bad.items():
        if key.startswith("#") or key not in referenced:
            result.errors.append(problem)
    declared_any = {doc for doc in declared_all if doc in referenced}
    declared = {doc: head for doc, head in declared_all.items() if doc in referenced and head != _NO_HEAD}
    declared_bad_ref = {doc: problem for doc, problem in declared_bad.items() if doc in referenced}
    carried = [(item, doc) for item, doc in pairs
               if doc not in declared_any and doc not in declared_bad_ref
               and any(item.get(key) not in (None, "") for key in DOC_KEYS)]
    if not (declared or declared_bad_ref or carried or documents):
        return {}, {}, {}
    if not await _lots_on(session):
        result.warnings.append(DOC_FIELDS_OFF.format(entity=entity))
        return {}, {}, {}
    for doc in sorted(set(declared_all) - referenced - set(declared_bad)):
        result.warnings.append(f"{entity}: document {doc} is declared in documents[] but has no lines in this "
                               f"request — nothing written for it")
    loose = sum(1 for _item, doc in carried if not doc)
    if loose:
        result.warnings.append(
            f"{entity}: supplier_external_id / total_amount / comment / document_date describe a DOCUMENT — ignored "
            f"on {loose} item(s) without document_id")
    heads: dict[str, _DocHead] = dict(declared)
    bad: dict[str, str] = dict(declared_bad_ref)
    if documents:
        for doc in sorted(referenced - declared_any - set(declared_bad)):
            bad.setdefault(doc, f"{entity}: document {doc} is not declared in documents[] — add its header to "
                                f"documents[] or use the old per-line header format (without documents[])")
    for item, doc in carried:
        if not doc or doc in declared_any or doc in bad:
            continue
        head, problem = _doc_head(item, entity)
        if problem:
            bad.setdefault(doc, problem)
            continue
        merged = heads.get(doc, _NO_HEAD)
        for name, key in _HEAD_STRICT.items():
            old, new = getattr(merged, name), getattr(head, name)
            if old is not None and new is not None and old != new:
                bad.setdefault(doc, f"{entity}: document {doc} carries different {key} on its lines — nothing written")
        heads[doc] = _DocHead(*(new if new is not None else old for old, new in zip(merged, head)))
    for doc, head in heads.items():
        if head.supplier and head.total is None:
            bad.setdefault(doc, f"{entity}: total_amount is required with supplier_external_id (it is the supplier's "
                                f"debt for document {doc}) — nothing written")
    found = await supplier_docs.suppliers(
        session, {head.supplier for doc, head in heads.items() if head.supplier and doc not in bad}, company_id)
    for doc, head in heads.items():
        if head.supplier and head.supplier not in found:
            bad.setdefault(doc, f"{entity}: supplier {head.supplier} not found — send it as a CUSTOMER first; "
                                f"document {doc} was not written")
    return {doc: head for doc, head in heads.items() if doc not in bad}, bad, found


async def _settle_heads(session: AsyncSession, kind: str, heads: dict[str, _DocHead], found: dict[str, Customer],
                        result: UpsertResult, company_id: int | None, sign: int = 1) -> None:
    """Sarlavhalarni saqlaydi va ta'minotchi qarzini hujjat summasiga TENGLAYDI (`supplier_docs.settle` — qayta kelgan
    hujjat faqat farqni yozadi). `sign`: kirim +1 (kompaniya qarzi oshadi), ta'minotchiga qaytarish −1."""
    if not heads:
        return
    rows = await supplier_docs.find(session, kind, heads)
    marked: set[int] = set()
    for doc in sorted(heads):
        head = heads[doc]
        supplier = found.get(head.supplier) if head.supplier else None
        if supplier is None:
            await supplier_docs.describe(session, rows.get(doc), kind=kind, document_id=doc, total=head.total,
                                         comment=head.comment, document_date=head.date, currency=head.currency)
            continue
        if supplier_docs.mark_supplier(supplier) and supplier.id not in marked:
            marked.add(supplier.id)
            result.warnings.append(f"customer {supplier.external_id}: marked as a supplier — it is the supplier of "
                                   f"document {doc}")
        await supplier_docs.settle(session, rows.get(doc), kind=kind, document_id=doc, supplier=supplier,
                                   amount=sign * head.total, currency=head.currency, total=head.total,
                                   comment=head.comment, document_date=head.date, company_id=company_id)


async def _check_totals(session: AsyncSession, heads: dict[str, _DocHead], docs: dict[tuple, Decimal],
                        lot_of: dict[tuple, _LotFields], result: UpsertResult,
                        declared_lines: dict[tuple, Decimal] | None = None, *,
                        entity: str = "stock", doc_type: str = STOCK_DOCUMENT_DOC_TYPE) -> None:
    """NAZORAT SUMMASI: 1C aytgan hujjat summasi (`total_amount`) shu so'rovdagi qatorlar yig'indisi bilan
    solishtiriladi — yangi rejimda qatorning o'z `line_total`/`amount`/`total_amount` i (bo'lmasa miqdor × tannarx),
    eski rejimda miqdor × tannarx. Faqat so'rov hujjatni TO'LIQ olib kelgan va har qatorida ma'lumot bo'lsa (bitta
    qatorni tuzatish yolg'on signal bermasin). Farq — `warnings[]`; qarz baribir 1C aytgan hujjat summasida yoziladi.
    `docs`: (hujjat, tovar, ombor) → miqdor — shu so'rovda yozilgan qatorlar."""
    checked = {doc: head for doc, head in heads.items() if head.total is not None}
    if not checked:
        return
    declared_lines = declared_lines or {}
    sums: dict[str, Decimal] = {}
    declared_docs: set[str] = set()
    lines: dict[str, int] = {}
    blind: set[str] = set()
    for key, qty in docs.items():
        doc = key[0]
        if doc not in checked:
            continue
        lines[doc] = lines.get(doc, 0) + 1
        lot = lot_of.get(key, _NO_LOT)
        code = lot.cur[1] if lot.cur else price_currency.BASE
        head_code = checked[doc].currency or price_currency.BASE
        if key in declared_lines:
            declared_docs.add(doc)
            sums[doc] = sums.get(doc, Decimal("0")) + declared_lines[key]
            # qatorning o'z summasi tannarx bilan birga kelsa — qator darajasida ham tekshiramiz (rad etmaymiz)
            if lot.cost is not None and code == head_code:
                expected = Decimal(qty) * Decimal(lot.cur[0] if lot.cur else lot.cost)
                slack = Decimal("1") if code == price_currency.BASE else Decimal("0.01")
                if abs(declared_lines[key] - expected) > slack:
                    result.warnings.append(
                        f"{entity}: document {doc}: line {key[1]}/{key[2]} total_amount "
                        f"{_qty_text(declared_lines[key])} {code} differs from quantity × cost_price "
                        f"({_qty_text(expected.quantize(Decimal('0.01')))}) — check the line")
            continue
        if lot.cost is None or code != head_code:
            blind.add(doc)
            continue
        sums[doc] = sums.get(doc, Decimal("0")) + Decimal(qty) * Decimal(lot.cur[0] if lot.cur else lot.cost)
    await session.flush()
    stored = dict((await session.execute(
        select(StockMovement.document_id, func.count())
        .where(StockMovement.document_type == doc_type, StockMovement.deleted_at.is_(None),
               _in(StockMovement.document_id, set(checked))).group_by(StockMovement.document_id))).all())
    for doc, head in sorted(checked.items()):
        if doc in blind or doc not in lines or stored.get(doc) != lines[doc]:
            continue
        code = head.currency or price_currency.BASE
        # yaxlitlash: 1C har qator summasini yaxlitlaydi — so'mda qator boshiga 1 so'm, boshqa valyutada 0,01
        slack = (Decimal("1") if code == price_currency.BASE else Decimal("0.01")) * lines[doc]
        if abs(sums[doc] - head.total) > slack:
            source = "declared line totals" if doc in declared_docs else "quantity × cost_price"
            result.warnings.append(
                f"{entity}: document {doc}: total_amount {_qty_text(head.total)} {code} differs from its lines "
                f"({source} = {_qty_text(sums[doc].quantize(Decimal('0.01')))} {code}) — check the "
                f"document; the supplier debt was recorded as total_amount")


async def _unsettle_deleted(session: AsyncSession, kind: str, doc_type: str, docs: set[str], result: UpsertResult,
                            entity: str, company_id: int | None) -> None:
    """Hujjat DELETE bilan bekor qilindi: HAMMA qatori o'chgan bo'lsa ta'minotchi qarzi ham qaytariladi. Qatorlarining
    bir qismi qolgan bo'lsa qarz o'zgarmaydi (qancha kamayganini faqat 1C biladi) — `warnings[]`."""
    rows = {doc: row for doc, row in (await supplier_docs.find(session, kind, docs)).items() if row.deleted_at is None}
    if not rows:
        return
    await session.flush()
    alive = {doc for (doc,) in (await session.execute(
        select(StockMovement.document_id)
        .where(StockMovement.document_type == doc_type, StockMovement.deleted_at.is_(None),
               _in(StockMovement.document_id, set(rows))).distinct())).all()}
    for doc in sorted(rows):
        row = rows[doc]
        if doc not in alive:
            await supplier_docs.cancel(session, row, company_id=company_id)
        elif Decimal(row.amount or 0) != 0:
            result.warnings.append(
                f"{entity}: document {doc} still has lines — its supplier debt stays "
                f"{_qty_text(abs(Decimal(row.amount)))} {row.currency}; send the new total_amount if the document "
                f"sum changed")


async def _resolve_stock_items(
    session: AsyncSession, items: list[dict], result: UpsertResult,
    company_id: int | None = None,
) -> list[tuple[dict, int, int, Decimal, str | None]]:
    """STOCK item'laridagi tovar/ombor havolalarini id ga aylantiradi
    (2-3 ta SELECT, element boshiga emas). Yaroqsizlari result.errors ga
    tushadi. POST ham, PATCH ham aynan shu yo'ldan o'tadi — bitta model.

    Filial qo'riqchisi: item'da `branch_external_id` (1C kodi) yoki
    `branch_id` kelsa, ombor AYNAN shu filialniki bo'lishi shart — aks
    holda element rad etiladi va yozilmaydi. Shu bilan bir filialning
    qoldig'i boshqa filial omboriga tushishi imkonsiz bo'ladi: ombor kodi
    adashsa ham, filial kodi adashsa ham, ikkisi mos kelmay ushlanadi.
    Filial ko'rsatilmagan item avvalgidek — ombor kodi bo'yicha.

    Qaytaradi: (item, product_id, warehouse_id, quantity, document_id).
    """
    prod_ext = {_norm_code(i["product_external_id"]) for i in items if i.get("product_external_id")}
    wh_ext = {_norm_code(i["warehouse_external_id"]) for i in items if i.get("warehouse_external_id")}
    prod_map = dict((await session.execute(
        select(Product.external_id, Product.id).where(_in(Product.external_id, prod_ext))
    )).all()) if prod_ext else {}
    wh_map = dict((await session.execute(
        select(Warehouse.external_id, Warehouse.id).where(_in(Warehouse.external_id, wh_ext))
    )).all()) if wh_ext else {}
    direct_pids = {int(i["product_id"]) for i in items
                   if i.get("product_id") is not None and str(i["product_id"]).isdigit()}
    valid_pids = {r[0] for r in (await session.execute(
        select(Product.id).where(_in(Product.id, direct_pids)))).all()} if direct_pids else set()
    direct_wids = {int(i["warehouse_id"]) for i in items
                   if i.get("warehouse_id") is not None and str(i["warehouse_id"]).isdigit()}
    valid_wids = {r[0] for r in (await session.execute(
        select(Warehouse.id).where(_in(Warehouse.id, direct_wids)))).all()} if direct_wids else set()

    # Filial qo'riqchisi uchun: ombor → filial, filial 1C kodi → id
    wh_branch: dict[int, int | None] = {}
    all_wids = set(wh_map.values()) | valid_wids
    if all_wids:
        wh_branch = dict((await session.execute(
            select(Warehouse.id, Warehouse.branch_id).where(_in(Warehouse.id, all_wids)))).all())
    branch_codes = {_norm_code(i.get("branch_external_id")) for i in items if i.get("branch_external_id")}
    branch_by_code: dict[str, int] = {}
    if branch_codes:
        bq = select(Branch.external_id, Branch.id).where(_in(Branch.external_id, branch_codes))
        if company_id is not None:
            bq = bq.where(Branch.company_id == company_id)
        branch_by_code = dict((await session.execute(bq)).all())

    resolved = []
    for item in items:
        pid = None
        if item.get("product_id") is not None and str(item["product_id"]).isdigit():
            pid = int(item["product_id"]) if int(item["product_id"]) in valid_pids else None
        elif item.get("product_external_id"):
            pid = prod_map.get(_norm_code(item["product_external_id"]))
        wid = None
        if item.get("warehouse_id") is not None and str(item["warehouse_id"]).isdigit():
            wid = int(item["warehouse_id"]) if int(item["warehouse_id"]) in valid_wids else None
        elif item.get("warehouse_external_id"):
            wid = wh_map.get(_norm_code(item["warehouse_external_id"]))
        if pid is None or wid is None or item.get("quantity") is None:
            result.errors.append(f"stock: product, warehouse, quantity required: {item}")
            continue
        # --- filial qo'riqchisi ---
        want_branch: int | None = None
        raw_ext = _norm_code(item.get("branch_external_id"))
        raw_bid = item.get("branch_id")
        if raw_ext:
            want_branch = branch_by_code.get(raw_ext)
            if want_branch is None:
                result.errors.append(
                    f"stock: branch_external_id {raw_ext} not found in this company: {item}")
                continue
            if raw_bid is not None and str(raw_bid).isdigit() and int(raw_bid) != want_branch:
                result.errors.append(
                    f"stock: branch_external_id {raw_ext} and branch_id {raw_bid} "
                    f"point to different branches: {item}")
                continue
        elif raw_bid is not None and str(raw_bid).isdigit():
            want_branch = int(raw_bid)
        if want_branch is not None and wh_branch.get(wid) != want_branch:
            result.errors.append(
                f"stock: warehouse {item.get('warehouse_external_id') or wid} does not belong "
                f"to branch {raw_ext or raw_bid} — nothing written: {item}")
            continue
        try:
            qty = _dec_or_none(item.get("quantity"))
        except ValueError:
            result.errors.append(f"stock: invalid quantity: {item.get('quantity')}")
            continue
        if qty is None:
            # Kalit yo'q yoki "" — miqdorsiz qoldiq hujjati bo'lmaydi; element rad etiladi,
            # paketning qolgani yoziladi (None arifmetikaga tushib butun so'rovni yiqitmasin)
            result.errors.append(f"stock: quantity required: {item}")
            continue
        doc = _norm_code(item.get("document_id")) or None
        resolved.append((item, pid, wid, qty, doc))
    return resolved


async def correct_stocks(
    session: AsyncSession,
    items: list[dict],
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
    documents: list[dict] | None = None,
) -> UpsertResult:
    """1C hujjatini raqami bo'yicha tuzatish (PATCH /from-1c).

    Tana POST bilan bir xil, `document_id` majburiy, `quantity` — hujjatning
    to'g'ri miqdori (+kirim / −chiqim). Har hujjat mustaqil qo'shimcha
    bo'lgani uchun ISTALGAN hujjat tuzatiladi — so'nggisi shart emas: farq
    (yangi − eski) o'sha qatorga ham, joriy qoldiqqa ham qo'llanadi, qolgan
    hujjatlar va oradagi sotuvlar joyida qoladi. Yozuv o'chirilmaydi: eski
    miqdor izohda turadi.

    Hujjat qatori bu tovar/ombor uchun topilmasa (1C hujjatga keyin tovar
    qo'shgan yoki hujjat avval kelmagan) — xato emas: POST bilan kelganidek
    YARATILADI (qator + qoldiq), javobda `created` va `warnings[]` da
    «line created» (1C tomonidagi adashish ko'zdan qochmasin). `quantity` 0
    bo'lsa hech narsa yozilmaydi (`warnings[]`). Shu hujjat shu tovar uchun
    boshqa omborda bo'lsa — baribir yaratiladi, ogohlantirishda o'sha ombor
    aytiladi (ikki marta hisoblanmasin). Keyingi PATCH/POST yaratilgan
    qatorni oddiy hujjat qatori kabi yangilaydi.
    """
    result = UpsertResult()
    now = datetime.now()

    resolved = await _resolve_stock_items(session, items, result, default_company_id)
    if not resolved:
        return result

    wids = {wid for _i, _p, wid, _q, _d in resolved}
    wh_company = dict((await session.execute(
        select(Warehouse.id, Warehouse.company_id).where(_in(Warehouse.id, wids))
    )).all())

    lots_off_noted = False
    rates = _CostRates(session, now)
    declared_ids = _document_ids(documents)
    heads, bad_docs, suppliers = await _read_heads(
        session, [(item, doc) for item, _pid, _wid, _qty, doc in resolved if doc], result, "stock",
        default_company_id, documents=documents)
    written: dict[tuple, Decimal] = {}          # (hujjat, tovar, ombor) → miqdor — shu so'rovda yozilgan qatorlar
    lot_seen: dict[tuple, _LotFields] = {}
    line_totals: dict[tuple, Decimal] = {}
    for item, pid, wid, qty, doc in resolved:
        if not doc:
            result.errors.append(f"stock: document_id required for correction: {item}")
            continue
        if default_company_id is not None and wh_company.get(wid) not in (None, default_company_id):
            result.errors.append(f"stock: warehouse belongs to another company: {item}")
            continue
        if doc in bad_docs:
            result.errors.append(f"{bad_docs[doc]}: {item}")
            continue
        lot, problem = _stock_lot_fields(item)
        if problem:
            result.errors.append(f"{problem}: {item}")
            continue
        if lot.given and not lots_off_noted and not await _lots_on(session):
            result.warnings.append(LOT_FIELDS_OFF)
            lots_off_noted = True
        if lot.cur and await _lots_on(session):
            lot, problem = await rates.to_som(lot, wid)
            if problem:
                result.errors.append(f"{problem}: {item}")
                continue
        line_total = None
        if doc in declared_ids:
            line_total, line_problem = _line_total(item)
            if line_problem:
                result.errors.append(f"{line_problem}: {item}")
                continue
        key = (doc, pid, wid)
        written[key] = qty
        lot_seen[key] = lot
        if line_total is not None:
            line_totals[key] = line_total
        row = (await session.execute(
            select(StockMovement)
            .where(StockMovement.product_id == pid, StockMovement.warehouse_id == wid,
                   StockMovement.document_type == STOCK_DOCUMENT_DOC_TYPE,
                   StockMovement.document_id == doc, StockMovement.deleted_at.is_(None))
            .order_by(StockMovement.id.desc()).limit(1)
        )).scalar_one_or_none()
        if row is None:
            if qty == 0:
                written.pop((doc, pid, wid))                # qator yozilmadi — nazorat summasiga kirmaydi
                line_totals.pop((doc, pid, wid), None)
                result.warnings.append(
                    f"stock: document_id {doc} has no line for this product/warehouse and quantity is 0 — nothing written: {item}")
                result.updated += 1
                continue
            elsewhere = [w for (w,) in (await session.execute(
                select(StockMovement.warehouse_id)
                .where(StockMovement.product_id == pid, StockMovement.warehouse_id != wid,
                       StockMovement.document_type == STOCK_DOCUMENT_DOC_TYPE,
                       StockMovement.document_id == doc, StockMovement.deleted_at.is_(None))
            )).all()]
            session.add(StockMovement(
                product_id=pid, warehouse_id=wid, quantity=qty,
                movement_type=MovementType.INCOME if qty >= 0 else MovementType.WRITE_OFF,
                document_type=STOCK_DOCUMENT_DOC_TYPE, document_id=doc,
                note=f"1C correction {doc}: line created (not sent before), 0 -> {qty}", created_at=now,
            ))
            await _shift_doc_stock(session, pid, wid, qty, now, doc, lot)
            result.created += 1
            result.warnings.append(
                f"stock: document_id {doc} had no line for this product/warehouse — created like POST ({qty})"
                + (f"; the same document already has this product in warehouse id {elsewhere}" if elsewhere else "")
                + f": {item}")
            continue
        await _retag_doc_lots(session, pid, wid, doc, lot)
        change = qty - Decimal(row.quantity)
        if change == 0:
            result.updated += 1
            continue
        old_qty = Decimal(row.quantity)
        row.quantity = qty
        row.movement_type = MovementType.INCOME if qty >= 0 else MovementType.WRITE_OFF
        row.note = f"1C correction {doc}: {old_qty} -> {qty}; {row.note or ''}".strip("; ")
        row.updated_at = now
        await _shift_doc_stock(session, pid, wid, change, now, doc, lot)
        result.updated += 1
    heads = {doc: head for doc, head in heads.items() if any(key[0] == doc for key in written)}
    await _settle_heads(session, supplier_docs.RECEIPT, heads, suppliers, result, default_company_id)
    await _check_totals(session, heads, written, lot_seen, result, declared_lines=line_totals)
    return result


def _qty_text(value) -> str:
    """Miqdor izoh uchun: 5.000 → 5, 2.500 → 2.5."""
    try:
        return format(Decimal(str(value)).normalize(), "f")
    except (InvalidOperation, ValueError):
        return str(value)


def _write_off_reason(item: dict) -> str:
    return str(item.get("reason") or item.get("note") or "").strip()[:500]


def _write_off_note(doc: str, reason: str, head: str = "1C write-off") -> str:
    return f"{head} {doc}" + (f": {reason}" if reason else "")


class _OutgoingKind(NamedTuple):
    """Chiqim hujjatining turi — hisobdan chiqarish yoki ta'minotchiga qaytarish.

    Mantiq bir xil (musbat `quantity` = chiqim, hujjat raqami bo'yicha
    almashtiriladi, PATCH tuzatadi, DELETE qaytaradi), farqi: tarixdagi harakat
    turi, hujjat nom fazosi, izoh matni va xato prefiksi.
    """
    entity: str          # xato prefiksi: "write_off" | "supplier_return"
    doc_type: str        # 1C_WRITE_OFF | 1C_SUPPLIER_RETURN
    movement: MovementType
    label: str           # izohda: "write-off" | "supplier return"


_WRITE_OFF_KIND = _OutgoingKind("write_off", WRITE_OFF_DOC_TYPE, MovementType.WRITE_OFF, "write-off")
_SUPPLIER_RETURN_KIND = _OutgoingKind(
    "supplier_return", SUPPLIER_RETURN_DOC_TYPE, MovementType.SUPPLIER_RETURN, "supplier return")


async def upsert_write_offs(
    session: AsyncSession,
    items: list[dict],
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
) -> UpsertResult:
    """Hisobdan chiqarish hujjatlari (POST /from-1c, entity_type WRITE_OFF).

    Item STOCK hujjati bilan bir xil ko'rinishda (product/warehouse 1C kodi yoki
    id, `quantity`, `document_id`), farqi: `quantity` MUSBAT — chiqim miqdori,
    `reason` (yoki `note`) — sabab. Har tovar×ombor uchun tarixda WRITE_OFF
    harakati (`document_type = 1C_WRITE_OFF`, izohda hujjat va sabab), qoldiq
    shunchaga kamayadi (qator bo'lmasa yaratiladi). O'sha hujjat qayta kelsa
    almashtiriladi — ikki marta ayirilmaydi; PATCH bilan tuzatiladi.
    """
    return await _upsert_outgoing(session, items, _WRITE_OFF_KIND, default_company_id, default_branch_id)


async def upsert_supplier_returns(
    session: AsyncSession,
    items: list[dict],
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
    documents: list[dict] | None = None,
) -> UpsertResult:
    """Ta'minotchiga qaytarish hujjatlari (POST /from-1c, entity_type SUPPLIER_RETURN).

    Hisobdan chiqarish (WRITE_OFF) bilan AYNAN bir xil ishlaydi — item shakli,
    `quantity` MUSBAT (qaytarilgan miqdor), `document_id` majburiy, `reason`
    (yoki `note`) — izoh; qoldiq shunchaga kamayadi, hujjat qayta kelsa
    almashtiriladi, PATCH tuzatadi, DELETE bekor qiladi va miqdorni qaytaradi.
    FARQI faqat statusda: tarixda `SUPPLIER_RETURN` harakati va
    `document_type = 1C_SUPPLIER_RETURN` — ya'ni tovar yo'qotilmadi, yetkazib
    beruvchiga qaytarildi, hisobotlarda shunday ko'rinadi.
    """
    return await _upsert_outgoing(session, items, _SUPPLIER_RETURN_KIND, default_company_id, default_branch_id,
                                  documents=documents)


async def _upsert_outgoing(
    session: AsyncSession,
    items: list[dict],
    kind: _OutgoingKind,
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
    documents: list[dict] | None = None,
) -> UpsertResult:
    """Chiqim hujjatlari (WRITE_OFF / SUPPLIER_RETURN) — bitta mantiq, turi [kind] da."""
    result = UpsertResult()
    now = datetime.now()
    docs: dict[tuple, tuple[Decimal, str]] = {}    # (doc, pid, wid) → (miqdor, sabab)
    line_totals: dict[tuple, Decimal] = {}
    dup_updates = 0
    resolved = await _resolve_stock_items(session, items, result, default_company_id)
    declared_ids = _document_ids(documents)
    heads, bad_docs, suppliers = await _return_heads(session, resolved, result, kind, default_company_id,
                                                     documents=documents)
    for item, pid, wid, qty, doc in resolved:
        if not doc:
            result.errors.append(f"{kind.entity}: document_id required: {item}")
            continue
        if qty <= 0:
            result.errors.append(f"{kind.entity}: quantity must be > 0: {item}")
            continue
        if doc in bad_docs:
            result.errors.append(f"{bad_docs[doc]}: {item}")
            continue
        line_total = None
        if doc in declared_ids:
            line_total, line_problem = _line_total(item, kind.entity)
            if line_problem:
                result.errors.append(f"{line_problem}: {item}")
                continue
        key = (doc, pid, wid)
        if key in docs:
            dup_updates += 1
        docs[key] = (qty, _write_off_reason(item))
        line_totals.pop(key, None)
        if line_total is not None:
            line_totals[key] = line_total
    result.updated += dup_updates
    await _apply_write_offs(session, docs, result, now, kind)
    written = {key[0] for key in docs}
    written_heads = {d: h for d, h in heads.items() if d in written}
    await _settle_heads(session, supplier_docs.RETURN, written_heads, suppliers, result, default_company_id, sign=-1)
    await _check_totals(session, written_heads, {key: qty for key, (qty, _reason) in docs.items()}, {},
                        result, declared_lines=line_totals, entity=kind.entity, doc_type=kind.doc_type)
    return result


async def _return_heads(session: AsyncSession, resolved: list, result: UpsertResult, kind: _OutgoingKind,
                        company_id: int | None, documents: list[dict] | None = None
                        ) -> tuple[dict[str, _DocHead], dict[str, str], dict[str, Customer]]:
    """TA'MINOTCHIGA QAYTARISH hujjatining sarlavhasi (`supplier_external_id` + `total_amount` — qaytarilgan tovar
    summasi: ta'minotchi qarzi shunchaga KAMAYADI). Hisobdan chiqarishda (WRITE_OFF) sarlavha yo'q — o'qilmaydi."""
    if kind is not _SUPPLIER_RETURN_KIND:
        return {}, {}, {}
    return await _read_heads(session, [(item, doc) for item, _pid, _wid, _qty, doc in resolved if doc], result,
                             kind.entity, company_id, documents=documents)


async def _apply_write_offs(
    session: AsyncSession, docs: dict[tuple, tuple[Decimal, str]], result: UpsertResult, now,
    kind: _OutgoingKind = _WRITE_OFF_KIND,
) -> None:
    """(doc, pid, wid) → (miqdor, sabab). Yangi hujjat qo'shiladi, o'sha raqam
    bilan qayta kelgani almashtiriladi (farq qo'llanadi, ikki marta ayirilmaydi)."""
    if not docs:
        return
    keys = _unnest(list(docs), column("document_id", String), column("product_id", Integer),
                   column("warehouse_id", Integer))
    existing = {}
    for r in (await session.execute(
        select(StockMovement)
        .where(StockMovement.document_type == kind.doc_type, StockMovement.deleted_at.is_(None),
               tuple_(StockMovement.document_id, StockMovement.product_id,
                      StockMovement.warehouse_id).in_(
                   select(keys.c.document_id, keys.c.product_id, keys.c.warehouse_id)))
    )).scalars().all():
        existing[(r.document_id, r.product_id, r.warehouse_id)] = r

    for key, (qty, reason) in sorted(docs.items(), key=lambda kv: _stock_order(kv[0])):
        doc, pid, wid = key
        row = existing.get(key)
        if row is None:
            session.add(StockMovement(
                product_id=pid, warehouse_id=wid, quantity=-qty,
                movement_type=kind.movement,
                document_type=kind.doc_type, document_id=doc,
                note=_write_off_note(doc, reason, head=f"1C {kind.label}"), created_at=now,
            ))
            await _shift_stock(session, pid, wid, -qty, now)
            result.created += 1
            continue
        change = -qty - Decimal(row.quantity)
        if change != 0:
            old_qty = -Decimal(row.quantity)
            row.quantity = -qty
            row.note = _write_off_note(
                doc, reason, head=f"1C {kind.label} resent {_qty_text(old_qty)} -> {_qty_text(qty)}:")
            row.updated_at = now
            await _shift_stock(session, pid, wid, change, now)
        elif reason and reason not in (row.note or ""):
            row.note = _write_off_note(doc, reason, head=f"1C {kind.label}")
            row.updated_at = now
        result.updated += 1


async def correct_write_offs(
    session: AsyncSession,
    items: list[dict],
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
) -> UpsertResult:
    """Hisobdan chiqarish hujjatini tuzatish (PATCH /from-1c, entity_type WRITE_OFF).

    Tana POST bilan bir xil, `document_id` majburiy, `quantity` — hujjatning
    TO'G'RI miqdori (musbat; 0 = bekor qilish, butun miqdor qoldiqqa qaytadi).
    Farq (yangi − eski) o'sha tarix qatoriga ham, joriy qoldiqqa ham qo'llanadi;
    yozuv o'chirilmaydi, eski miqdor izohda qoladi. `reason` berilsa izoh
    yangilanadi. Hujjat topilmasa — errors[], yangi yozuv yo'q.
    """
    return await _correct_outgoing(session, items, _WRITE_OFF_KIND, default_company_id, default_branch_id)


async def correct_supplier_returns(
    session: AsyncSession,
    items: list[dict],
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
    documents: list[dict] | None = None,
) -> UpsertResult:
    """Ta'minotchiga qaytarish hujjatini tuzatish (PATCH /from-1c, entity_type SUPPLIER_RETURN).

    Hisobdan chiqarish PATCH i bilan bir xil: `quantity` — hujjatning TO'G'RI
    miqdori (0 = bekor qilish, hammasi qoldiqqa qaytadi), farq tarix qatoriga va
    qoldiqqa qo'llanadi, yozuv o'chirilmaydi, eski miqdor izohda qoladi.
    """
    return await _correct_outgoing(session, items, _SUPPLIER_RETURN_KIND, default_company_id, default_branch_id,
                                   documents=documents)


async def _correct_outgoing(
    session: AsyncSession,
    items: list[dict],
    kind: _OutgoingKind,
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
    documents: list[dict] | None = None,
) -> UpsertResult:
    """Chiqim hujjatini tuzatish — WRITE_OFF / SUPPLIER_RETURN uchun bitta mantiq."""
    result = UpsertResult()
    now = datetime.now()
    resolved = await _resolve_stock_items(session, items, result, default_company_id)
    if not resolved:
        return result
    wids = {wid for _i, _p, wid, _q, _d in resolved}
    wh_company = dict((await session.execute(
        select(Warehouse.id, Warehouse.company_id).where(_in(Warehouse.id, wids))
    )).all())
    declared_ids = _document_ids(documents)
    heads, bad_docs, suppliers = await _return_heads(session, resolved, result, kind, default_company_id,
                                                     documents=documents)
    written_qty: dict[tuple, Decimal] = {}
    line_totals: dict[tuple, Decimal] = {}
    for item, pid, wid, qty, doc in resolved:
        if not doc:
            result.errors.append(f"{kind.entity}: document_id required for correction: {item}")
            continue
        if qty < 0:
            result.errors.append(f"{kind.entity}: quantity must be >= 0 (0 cancels the document): {item}")
            continue
        if default_company_id is not None and wh_company.get(wid) not in (None, default_company_id):
            result.errors.append(f"{kind.entity}: warehouse belongs to another company: {item}")
            continue
        if doc in bad_docs:
            result.errors.append(f"{bad_docs[doc]}: {item}")
            continue
        line_total = None
        if doc in declared_ids:
            line_total, line_problem = _line_total(item, kind.entity)
            if line_problem:
                result.errors.append(f"{line_problem}: {item}")
                continue
        key = (doc, pid, wid)
        row = (await session.execute(
            select(StockMovement)
            .where(StockMovement.product_id == pid, StockMovement.warehouse_id == wid,
                   StockMovement.document_type == kind.doc_type,
                   StockMovement.document_id == doc, StockMovement.deleted_at.is_(None))
            .order_by(StockMovement.id.desc()).limit(1)
        )).scalar_one_or_none()
        reason = _write_off_reason(item)
        if row is None:
            # Hujjat qatori yo'q (1C hujjatga keyin tovar qo'shgan yoki hujjat
            # avval kelmagan): STOCK dagidek — POST bilan kelganidek yaratiladi
            # (chiqim qatori, qoldiq kamayadi), `created` + `warnings[]`.
            # 0 — bekor qilinadigan narsa yo'q, yozuv yo'q.
            if qty == 0:
                result.warnings.append(
                    f"{kind.entity}: document_id {doc} has no line for this product/warehouse and quantity is 0 — nothing written: {item}")
                result.updated += 1
                continue
            elsewhere = [w for (w,) in (await session.execute(
                select(StockMovement.warehouse_id)
                .where(StockMovement.product_id == pid, StockMovement.warehouse_id != wid,
                       StockMovement.document_type == kind.doc_type,
                       StockMovement.document_id == doc, StockMovement.deleted_at.is_(None))
            )).all()]
            session.add(StockMovement(
                product_id=pid, warehouse_id=wid, quantity=-qty,
                movement_type=kind.movement,
                document_type=kind.doc_type, document_id=doc,
                note=_write_off_note(doc, reason, head=f"1C {kind.label} correction: line created (not sent before), 0 -> {_qty_text(qty)}:"),
                created_at=now,
            ))
            await _shift_stock(session, pid, wid, -qty, now)
            result.created += 1
            result.warnings.append(
                f"{kind.entity}: document_id {doc} had no line for this product/warehouse — created like POST ({_qty_text(qty)})"
                + (f"; the same document already has this product in warehouse id {elsewhere}" if elsewhere else "")
                + f": {item}")
            written_qty[key] = qty
            line_totals.pop(key, None)
            if line_total is not None:
                line_totals[key] = line_total
            continue
        change = -qty - Decimal(row.quantity)
        written_qty[key] = qty
        line_totals.pop(key, None)
        if line_total is not None:
            line_totals[key] = line_total
        if change == 0:
            if reason and reason not in (row.note or ""):
                row.note = _write_off_note(doc, reason, head=f"1C {kind.label}")
                row.updated_at = now
            result.updated += 1
            continue
        old_qty = -Decimal(row.quantity)
        row.quantity = -qty
        head = (f"1C {kind.label} cancelled (was {_qty_text(old_qty)}):" if qty == 0
                else f"1C {kind.label} correction {_qty_text(old_qty)} -> {_qty_text(qty)}:")
        row.note = _write_off_note(doc, reason, head=head)
        row.updated_at = now
        await _shift_stock(session, pid, wid, change, now)
        result.updated += 1
    written = {key[0] for key in written_qty}
    written_heads = {d: h for d, h in heads.items() if d in written}
    await _settle_heads(session, supplier_docs.RETURN, written_heads, suppliers, result, default_company_id,
                        sign=-1)
    await _check_totals(session, written_heads, written_qty, {}, result, declared_lines=line_totals,
                        entity=kind.entity, doc_type=kind.doc_type)
    return result


_INVENTORY_COUNTED_RE = re.compile(r"counted (-?[0-9]+(?:\.[0-9]+)?)")


def _inventory_note(doc: str, book, counted, note: str = "", edited_from=None) -> str:
    """Reviziya qatori izohi — o'qiladigan va mashina o'qiy oladigan:
    `1C inventory INV-45: book 10, counted 12.5, diff +2.5; <izoh>; edited from 11`."""
    diff = Decimal(str(counted)) - Decimal(str(book))
    text_ = f"1C inventory {doc}: book {_qty_text(book)}, counted {_qty_text(counted)}, diff {'+' if diff >= 0 else '-'}{_qty_text(abs(diff))}"
    if note:
        text_ += f"; {note}"
    if edited_from is not None:
        text_ += f"; edited from {_qty_text(edited_from)}"
    return text_


def _inventory_counted(row) -> Decimal | None:
    """Qatorda avval qayd etilgan sanalgan miqdor (izohdan)."""
    m = _INVENTORY_COUNTED_RE.search(row.note or "")
    return Decimal(m.group(1)) if m else None


async def upsert_inventory_audits(
    session: AsyncSession,
    items: list[dict],
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
) -> UpsertResult:
    """Reviziya hujjati (POST /from-1c, entity_type INVENTORY_AUDIT).

    Item STOCK hujjati ko'rinishida: tovar/ombor (1C kodi yoki id), `quantity` —
    SANALGAN miqdor (absolyut, ≥ 0), `document_id` (majburiy), `note` (izoh).
    Har tovar×ombor uchun tarixda INVENTORY_AUDIT harakati (`document_type =
    1C_INVENTORY`): miqdori = sanalgan − hisobdagi (kamomad minus, ortiqcha plus,
    farq 0 bo'lsa ham qator qoladi — «tekshirildi»), izohda hisobda/sanaldi/farq.
    Qoldiq sanalgan raqamga tenglanadi (qator bo'lmasa yaratiladi). Ro'yxatga
    kirmagan tovar tegilmaydi. O'sha hujjat qayta kelsa — sanalgan raqam
    almashtiriladi (farq qayta hisoblanadi, keyingi sotuvlar tegilmaydi).
    """
    result = UpsertResult()
    now = datetime.now()
    docs: dict[tuple, tuple[Decimal, str]] = {}
    dup_updates = 0
    for item, pid, wid, qty, doc in await _resolve_stock_items(session, items, result, default_company_id):
        if not doc:
            result.errors.append(f"inventory: document_id required: {item}")
            continue
        if qty < 0:
            result.errors.append(f"inventory: quantity must be >= 0 (counted amount): {item}")
            continue
        key = (doc, pid, wid)
        if key in docs:
            dup_updates += 1
        docs[key] = (qty, _write_off_reason(item))
    result.updated += dup_updates
    await _apply_inventory_audits(session, docs, result, now, create=True)
    return result


async def _apply_inventory_audits(
    session: AsyncSession, docs: dict[tuple, tuple[Decimal, str]], result: UpsertResult, now,
    create: bool, correction: bool = False,
) -> None:
    """(doc, pid, wid) → (sanalgan, izoh). Yangi qator: farq = sanalgan − hozirgi
    qoldiq; mavjud qator (qayta yuborish / PATCH): farq = yangi sanalgan − eski
    sanalgan — o'sha qatorga ham, qoldiqqa ham qo'llanadi. `create=False` da
    topilmagan hujjat errors[] ga tushadi. `correction=True` (PATCH): topilmagan
    qator STOCK dagidek POST kabi yaratiladi (`created` + `warnings[]`), sanalgan
    0 bilan kelgan noma'lum qator yozilmaydi (`warnings[]`)."""
    if not docs:
        return
    keys = _unnest(list(docs), column("document_id", String), column("product_id", Integer),
                   column("warehouse_id", Integer))
    existing = {}
    for r in (await session.execute(
        select(StockMovement)
        .where(StockMovement.document_type == INVENTORY_DOC_TYPE,
               tuple_(StockMovement.document_id, StockMovement.product_id,
                      StockMovement.warehouse_id).in_(
                   select(keys.c.document_id, keys.c.product_id, keys.c.warehouse_id)))
    )).scalars().all():
        existing[(r.document_id, r.product_id, r.warehouse_id)] = r
    pairs = list({(pid, wid) for _d, pid, wid in docs})
    pk = _unnest(pairs, column("product_id", Integer), column("warehouse_id", Integer))
    current: dict[tuple, Decimal] = {}
    for r in (await session.execute(
        select(Stock.product_id, Stock.warehouse_id, Stock.quantity)
        .where(tuple_(Stock.product_id, Stock.warehouse_id).in_(select(pk.c.product_id, pk.c.warehouse_id)))
    )).all():
        current[(r[0], r[1])] = Decimal(r[2])

    movement_rows = []
    target: dict[tuple, Decimal] = {}     # (pid, wid) → yangi qoldiq
    for key, (counted, note) in docs.items():
        doc, pid, wid = key
        pair = (pid, wid)
        book = target.get(pair, current.get(pair, Decimal("0")))
        row = existing.get(key)
        if row is None:
            if not create:
                result.errors.append(
                    f"inventory: document_id {doc} not found for this product/warehouse: "
                    f"{{'product_id': {pid}, 'warehouse_id': {wid}}}")
                continue
            if correction and counted == 0:
                result.warnings.append(
                    f"inventory: document_id {doc} has no line for this product/warehouse and counted is 0 — nothing written: "
                    f"{{'product_id': {pid}, 'warehouse_id': {wid}}}")
                result.updated += 1
                continue
            diff = counted - book
            movement_rows.append({
                "product_id": pid, "warehouse_id": wid, "quantity": diff,
                "movement_type": MovementType.INVENTORY_AUDIT,
                "document_type": INVENTORY_DOC_TYPE, "document_id": doc,
                "note": _inventory_note(doc, book, counted, note)
                        + ("; line created by correction (not sent before)" if correction else ""),
                "created_at": now,
            })
            target[pair] = counted
            result.created += 1
            if correction:
                result.warnings.append(
                    f"inventory: document_id {doc} had no line for this product/warehouse — created like POST "
                    f"(counted {_qty_text(counted)}, book {_qty_text(book)}): {{'product_id': {pid}, 'warehouse_id': {wid}}}")
            continue
        old_counted = _inventory_counted(row)
        if old_counted is None:
            result.errors.append(f"inventory: document_id {doc} row is unreadable, resend as a new document: {{'product_id': {pid}}}")
            continue
        delta = counted - old_counted
        if delta == 0:
            if note and note not in (row.note or ""):
                row.note = _inventory_note(doc, old_counted - Decimal(row.quantity), counted, note)
                row.updated_at = now
            result.updated += 1
            continue
        old_book = old_counted - Decimal(row.quantity)
        row.quantity = Decimal(row.quantity) + delta
        row.note = _inventory_note(doc, old_book, counted, note, edited_from=old_counted)
        row.updated_at = now
        target[pair] = book + delta
        result.updated += 1

    if movement_rows:
        await session.execute(sa_insert(StockMovement), movement_rows)
    stock_rows = [{"product_id": p, "warehouse_id": w, "quantity": q} for (p, w), q in target.items()]
    if stock_rows:
        stmt = _insert_rows(Stock, stock_rows, created_at=now, updated_at=now)
        stmt = stmt.on_conflict_do_update(
            constraint="uq_stock_product_warehouse",
            set_={"quantity": stmt.excluded.quantity, "updated_at": now})
        await session.execute(stmt)
        if await _lots_on(session):
            # Partiya hisobi yoqilgan (gibrid): reviziya farqi partiyalarga ham — ortiqchasi yangi partiya (tovar
            # tannarxi bilan), kamomad FIFO; aks holda partiyalar yig'indisi qoldiqdan ajralib qolardi
            for pair, qty in sorted(target.items(), key=lambda kv: _stock_order(kv[0])):
                delta = qty - current.get(pair, Decimal("0"))
                if delta != 0:
                    await _shift_lots(session, pair[0], pair[1], delta, qty, movement_type=MovementType.ADJUSTMENT,
                                      document_type=INVENTORY_DOC_TYPE, document_id=None)


async def correct_inventory_audits(
    session: AsyncSession,
    items: list[dict],
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
) -> UpsertResult:
    """Reviziya hujjatini tuzatish (PATCH /from-1c, entity_type INVENTORY_AUDIT).

    Tana POST bilan bir xil, `document_id` majburiy, `quantity` — TO'G'RI sanalgan
    miqdor. Farq (yangi − eski sanalgan) o'sha tarix qatoriga ham, joriy qoldiqqa
    ham qo'llanadi; reviziyadan keyingi sotuvlar tegilmaydi. Yozuv o'chirilmaydi,
    izohda eski sanalgan miqdor qoladi. Hujjat qatori topilmasa — STOCK dagidek
    POST kabi yaratiladi (farq = sanalgan − joriy qoldiq; `created`, `warnings[]`);
    sanalgan 0 bilan kelgan noma'lum qator yozilmaydi (`warnings[]`).
    """
    result = UpsertResult()
    now = datetime.now()
    docs: dict[tuple, tuple[Decimal, str]] = {}
    for item, pid, wid, qty, doc in await _resolve_stock_items(session, items, result, default_company_id):
        if not doc:
            result.errors.append(f"inventory: document_id required for correction: {item}")
            continue
        if qty < 0:
            result.errors.append(f"inventory: quantity must be >= 0 (counted amount): {item}")
            continue
        docs[(doc, pid, wid)] = (qty, _write_off_reason(item))
    await _apply_inventory_audits(session, docs, result, now, create=True, correction=True)
    return result


async def delete_stock_documents(
    session: AsyncSession,
    items: list[dict],
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
) -> UpsertResult:
    """Hujjatli qoldiqni bekor qilish (DELETE /from-1c, entity_type STOCK).

    Faqat `document_id` bilan kelgan hujjatlar (kirim +, chiqim −): qator
    o'chirilmaydi — `deleted_at` va izohga «deleted by 1C: sabab» yoziladi,
    hujjatning ta'siri joriy qoldiqdan qaytarib olinadi. O'chirilgan qator
    tarix, admin, hisobot, PATCH va qayta POST uchun yo'q hisoblanadi (o'sha
    raqam bilan qayta kelsa — yangi qator). `product_*` / `warehouse_*`
    berilsa faqat o'sha qator, berilmasa hujjatning barcha qatorlari.

    Hujjatsiz surat («hozir shuncha bor») bu yo'l bilan bekor qilinmaydi —
    qaytariladigan aniq miqdor yo'q; uning o'rniga yangi surat yuboriladi.
    Qaytarishdan keyin qoldiq minusga tushsa yoki hujjatdan keyin surat
    kelgan bo'lsa — `warnings[]` ga yoziladi (amal baribir bajariladi).
    """
    result = UpsertResult()
    now = datetime.now()
    prod_ext = {_norm_code(i["product_external_id"]) for i in items if i.get("product_external_id")}
    wh_ext = {_norm_code(i["warehouse_external_id"]) for i in items if i.get("warehouse_external_id")}
    prod_map = dict((await session.execute(
        select(Product.external_id, Product.id).where(_in(Product.external_id, prod_ext)))).all()) if prod_ext else {}
    wh_map = dict((await session.execute(
        select(Warehouse.external_id, Warehouse.id).where(_in(Warehouse.external_id, wh_ext)))).all()) if wh_ext else {}
    touched: set[tuple[int, int]] = set()
    gone_docs: set[str] = set()
    for item in items:
        doc = _norm_code(item.get("document_id")) or None
        if not doc:
            result.errors.append(
                f"stock: document_id required — a snapshot cannot be deleted, send a new snapshot instead: {item}")
            continue
        pid = wid = None
        if item.get("product_id") is not None and str(item["product_id"]).isdigit():
            pid = int(item["product_id"])
        elif item.get("product_external_id"):
            pid = prod_map.get(_norm_code(item["product_external_id"]))
            if pid is None:
                result.errors.append(f"stock: product {item['product_external_id']} not found: {item}")
                continue
        if item.get("warehouse_id") is not None and str(item["warehouse_id"]).isdigit():
            wid = int(item["warehouse_id"])
        elif item.get("warehouse_external_id"):
            wid = wh_map.get(_norm_code(item["warehouse_external_id"]))
            if wid is None:
                result.errors.append(f"stock: warehouse {item['warehouse_external_id']} not found: {item}")
                continue
        q = (select(StockMovement)
             .where(StockMovement.document_type == STOCK_DOCUMENT_DOC_TYPE, StockMovement.document_id == doc,
                    StockMovement.deleted_at.is_(None)))
        if pid is not None:
            q = q.where(StockMovement.product_id == pid)
        if wid is not None:
            q = q.where(StockMovement.warehouse_id == wid)
        rows = (await session.execute(q)).scalars().all()
        if not rows:
            result.errors.append(f"stock: document_id {doc} not found or already deleted: {item}")
            continue
        if default_company_id is not None:
            wids = {r.warehouse_id for r in rows}
            wh_company = dict((await session.execute(
                select(Warehouse.id, Warehouse.company_id).where(_in(Warehouse.id, wids)))).all())
            if any(wh_company.get(w) not in (None, default_company_id) for w in wids):
                result.errors.append(f"stock: warehouse belongs to another company: {item}")
                continue
        reason = _write_off_reason(item)
        for row in rows:
            later_snapshot = (await session.execute(
                select(StockMovement.id).where(
                    StockMovement.product_id == row.product_id, StockMovement.warehouse_id == row.warehouse_id,
                    StockMovement.document_type == STOCK_SNAPSHOT_DOC_TYPE, StockMovement.deleted_at.is_(None),
                    StockMovement.id > row.id).limit(1)
            )).scalar()
            if later_snapshot is not None:
                result.warnings.append(
                    f"stock: document {doc} (product {row.product_id}, warehouse {row.warehouse_id}) was followed by "
                    f"a stock snapshot — the balance was reversed, check it against the next snapshot")
            # hujjat qo'shgan (yoki ayirgan) miqdor qaytariladi, qator belgilanadi
            await _shift_doc_stock(session, row.product_id, row.warehouse_id, -Decimal(row.quantity), now, doc)
            row.deleted_at = now
            row.updated_at = now
            row.note = f"{row.note or ''}; deleted by 1C" + (f": {reason}" if reason else "")
            touched.add((row.product_id, row.warehouse_id))
            gone_docs.add(doc)
            result.updated += 1
    # kirim butunlay bekor qilindi — ta'minotchi qarzi ham qaytariladi (qatorlari qolgan bo'lsa — ogohlantirish)
    await _unsettle_deleted(session, supplier_docs.RECEIPT, STOCK_DOCUMENT_DOC_TYPE, gone_docs, result, "stock",
                            default_company_id)
    if touched:
        await session.flush()
        keys = list(touched)
        for pid, wid, qty in (await session.execute(
            select(Stock.product_id, Stock.warehouse_id, Stock.quantity)
            .where(tuple_(Stock.product_id, Stock.warehouse_id).in_(keys))
        )).all():
            if Decimal(qty) < 0:
                result.warnings.append(
                    f"stock: product {pid} in warehouse {wid} is now {_qty_text(qty)} (below zero) "
                    f"after the document was cancelled")
    return result


async def delete_supplier_returns(
    session: AsyncSession,
    items: list[dict],
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
) -> UpsertResult:
    """Ta'minotchiga qaytarishni bekor qilish (DELETE /from-1c, entity_type SUPPLIER_RETURN).

    Hisobdan chiqarishning DELETE i bilan bir xil: bazadan hech narsa
    o'chirilmaydi — qatorga `deleted_at` va izohga «deleted by 1C» yoziladi,
    qaytarilgan miqdor omborga QAYTADI, qator GET/hisobotlarda ko'rinmaydi.
    """
    return await _delete_outgoing(session, items, _SUPPLIER_RETURN_KIND, default_company_id, default_branch_id)


async def delete_write_offs(
    session: AsyncSession,
    items: list[dict],
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
) -> UpsertResult:
    """Hisobdan chiqarish hujjatini bekor qilish (DELETE /from-1c, entity_type WRITE_OFF).

    Item: `document_id` majburiy; `product_external_id`/`warehouse_external_id`
    (yoki id) berilsa faqat o'sha qator, berilmasa hujjatning barcha qatorlari;
    `reason` (yoki `note`) ixtiyoriy. Bazadan hech narsa o'chirilmaydi: qatorga
    `deleted_at` va izohga «deleted by 1C» yoziladi, chiqarilgan miqdor
    qoldiqqa QAYTADI. O'chirilgan qator tarix, hisobot, admin va PATCH uchun
    yo'q hisoblanadi; o'sha raqam bilan qayta POST kelsa yangi qator yaratiladi.
    Topilmagan yoki allaqachon o'chirilgan hujjat errors[] ga tushadi.
    """
    return await _delete_outgoing(session, items, _WRITE_OFF_KIND, default_company_id, default_branch_id)


async def _delete_outgoing(
    session: AsyncSession,
    items: list[dict],
    kind: _OutgoingKind,
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
) -> UpsertResult:
    """Chiqim hujjatini yumshoq bekor qilish — WRITE_OFF / SUPPLIER_RETURN."""
    result = UpsertResult()
    now = datetime.now()
    prod_ext = {_norm_code(i["product_external_id"]) for i in items if i.get("product_external_id")}
    wh_ext = {_norm_code(i["warehouse_external_id"]) for i in items if i.get("warehouse_external_id")}
    prod_map = dict((await session.execute(
        select(Product.external_id, Product.id).where(_in(Product.external_id, prod_ext)))).all()) if prod_ext else {}
    wh_map = dict((await session.execute(
        select(Warehouse.external_id, Warehouse.id).where(_in(Warehouse.external_id, wh_ext)))).all()) if wh_ext else {}
    gone_docs: set[str] = set()
    for item in items:
        doc = _norm_code(item.get("document_id")) or None
        if not doc:
            result.errors.append(f"{kind.entity}: document_id required: {item}")
            continue
        pid = wid = None
        if item.get("product_id") is not None and str(item["product_id"]).isdigit():
            pid = int(item["product_id"])
        elif item.get("product_external_id"):
            pid = prod_map.get(_norm_code(item["product_external_id"]))
            if pid is None:
                result.errors.append(f"{kind.entity}: product {item['product_external_id']} not found: {item}")
                continue
        if item.get("warehouse_id") is not None and str(item["warehouse_id"]).isdigit():
            wid = int(item["warehouse_id"])
        elif item.get("warehouse_external_id"):
            wid = wh_map.get(_norm_code(item["warehouse_external_id"]))
            if wid is None:
                result.errors.append(f"{kind.entity}: warehouse {item['warehouse_external_id']} not found: {item}")
                continue
        q = (select(StockMovement)
             .where(StockMovement.document_type == kind.doc_type, StockMovement.document_id == doc,
                    StockMovement.deleted_at.is_(None)))
        if pid is not None:
            q = q.where(StockMovement.product_id == pid)
        if wid is not None:
            q = q.where(StockMovement.warehouse_id == wid)
        rows = (await session.execute(q)).scalars().all()
        if not rows:
            result.errors.append(f"{kind.entity}: document_id {doc} not found or already deleted: {item}")
            continue
        if default_company_id is not None:
            wids = {r.warehouse_id for r in rows}
            wh_company = dict((await session.execute(
                select(Warehouse.id, Warehouse.company_id).where(_in(Warehouse.id, wids)))).all())
            if any(wh_company.get(w) not in (None, default_company_id) for w in wids):
                result.errors.append(f"{kind.entity}: warehouse belongs to another company: {item}")
                continue
        reason = _write_off_reason(item)
        for row in rows:
            # chiqarilgan miqdor qaytadi (qator manfiy edi), qator o'chirilgan deb belgilanadi
            await _shift_stock(session, row.product_id, row.warehouse_id, -Decimal(row.quantity), now)
            row.deleted_at = now
            row.updated_at = now
            row.note = f"{row.note or ''}; deleted by 1C" + (f": {reason}" if reason else "")
            result.updated += 1
        gone_docs.add(doc)
    if kind is _SUPPLIER_RETURN_KIND:           # qaytarish butunlay bekor qilindi — ta'minotchi qarzi tiklanadi
        await _unsettle_deleted(session, supplier_docs.RETURN, kind.doc_type, gone_docs, result, kind.entity,
                                default_company_id)
    return result


def _stock_order(key) -> tuple:
    """Qoldiq qatorlarini har doim bir xil tartibda qulflash uchun kalit (deadlock bo'lmasin)."""
    return tuple(str(x) for x in key) if isinstance(key, tuple) else (str(key),)


async def _shift_stock(session: AsyncSession, pid: int, wid: int, change: Decimal, now, *,
                       movement_type: MovementType = MovementType.ADJUSTMENT, document_type: str | None = None,
                       document_id: str | None = None, lots: bool = True) -> Decimal:
    """Joriy qoldiqni farqga siljitadi (qator bo'lmasa yaratadi). Qaytadi: yangi qoldiq.

    Partiya hisobi yoqilgan kompaniyada (1C o'chiq) partiyalar ham shu farqqa moslashadi (`lots=False` — chaqiruvchi
    o'zi, kerakli tartibda qiladi: ko'chirish tahriri). 1C ulangan kompaniyada — hech narsa qo'shilmaydi.
    """
    # FOR UPDATE: kassa sotuvi (apply_stock_change) bilan bir vaqtda kelganda ham
    # o'zgarish yo'qolmaydi — ikkalasi navbat bilan bitta qatorni yangilaydi
    stock = (await session.execute(
        select(Stock).where(Stock.product_id == pid, Stock.warehouse_id == wid).with_for_update()
    )).scalar_one_or_none()
    if stock is None:
        after = Decimal(change)
        session.add(Stock(product_id=pid, warehouse_id=wid, quantity=change,
                          created_at=now, updated_at=now))
    else:
        after = Decimal(stock.quantity) + change
        stock.quantity = after
        stock.updated_at = now
    if lots:
        await _shift_lots(session, pid, wid, Decimal(change), after, movement_type=movement_type,
                          document_type=document_type, document_id=document_id)
    return after


async def _shift_lots(session: AsyncSession, pid: int, wid: int, change: Decimal, after: Decimal, *,
                      movement_type: MovementType, document_type: str | None, document_id: str | None,
                      lot: _LotFields = _NO_LOT) -> None:
    """`_shift_stock` ning partiya qismi (`apps/warehouse/services._apply_lots` — bitta qoida). `lot` — kirimda yangi
    partiyaning tannarxi / yaroqliligi / kirim sanasi (berilmasa: tovar tannarxi, muddatsiz, hozir)."""
    from apps.warehouse.services import _apply_lots

    await _apply_lots(session, product_id=pid, warehouse_id=wid, delta=change, movement_type=movement_type,
                      document_type=document_type, document_id=document_id, note=None, document_date=lot.received,
                      stock_after=after, lot_cost=lot.cost, lot_expiry=lot.expiry, lot_currency=lot.cur,
                      lot_below=lot.below)


async def _lots_on(session: AsyncSession) -> bool:
    from apps.warehouse import lots as lot_svc

    return await lot_svc.enabled(session)


async def _shift_doc_stock(session: AsyncSession, pid: int, wid: int, change: Decimal, now, doc: str,
                           lot: _LotFields = _NO_LOT) -> Decimal:
    """STOCK HUJJATI qoldiqni siljitadi; partiya hisobi yoqilgan bo'lsa partiya hujjat raqami bilan yuritiladi.

    Kirim (+) — hujjat nomidagi partiya: tannarx / yaroqlilik / sana elementdan, berilmagani shu hujjatning avvalgi
    partiyasidan (hujjat miqdori oshirilganda), u ham bo'lmasa odatdagidek (tovar tannarxi, hozir).
    Kamaytirish / bekor qilish (−) — avval SHU hujjat ochgan partiyadan, yetmagani FIFO.
    """
    after = await _shift_stock(session, pid, wid, change, now, lots=False)
    if change == 0 or not await _lots_on(session):
        return after
    from apps.warehouse import lots as lot_svc

    if change < 0:
        await lot_svc.take_from_document(session, product_id=pid, warehouse_id=wid, quantity=-change,
                                         document_type=STOCK_DOCUMENT_DOC_TYPE, document_id=doc)
        return after
    if None in (lot.cost, lot.expiry, lot.received, lot.below):
        own = await lot_svc.document_lots(session, product_id=pid, warehouse_id=wid,
                                          document_type=STOCK_DOCUMENT_DOC_TYPE, document_id=doc)
        if own:
            last = own[-1]
            if lot.cost is None:                # tannarx berilmagan — hujjatning avvalgi partiyasiniki (asl valyutasi bilan)
                lot = lot._replace(cost=last.cost_price, cur=_lot_currency(last))
            lot = lot._replace(expiry=lot.expiry or last.expiry_date, received=lot.received or last.received_at,
                               below=last.allow_below_cost if lot.below is None else lot.below)
    await _shift_lots(session, pid, wid, change, after, movement_type=MovementType.INCOME,
                      document_type=STOCK_DOCUMENT_DOC_TYPE, document_id=doc, lot=lot)
    return after


def _lot_currency(row) -> tuple | None:
    """Partiyaning asl valyutasi: (asl narx, kod, kurs) yoki None (tannarx so'mda)."""
    return (row.cost_cur, row.cost_currency, row.currency_rate) if row.cost_currency else None


async def _retag_doc_lots(session: AsyncSession, pid: int, wid: int, doc: str, lot: _LotFields) -> None:
    """Hujjat qayta keldi / tuzatildi va tannarx, yaroqlilik yoki kirim sanasi berilgan — shu hujjat ochgan
    partiyalarga yoziladi (1C da kirim narxi tuzatilgan). Allaqachon sotilgan donalarning tannarxi (sotuv qatorida
    saqlangan) o'zgarmaydi — faqat qolgani shu narxda chiqadi."""
    if not lot.given or not await _lots_on(session):
        return
    from apps.warehouse import lots as lot_svc

    for row in await lot_svc.document_lots(session, product_id=pid, warehouse_id=wid,
                                           document_type=STOCK_DOCUMENT_DOC_TYPE, document_id=doc):
        if lot.cost is not None:
            row.cost_price = lot.cost
            # so'mda tuzatilgan tannarx asl valyutani tozalaydi — eski «10 USD» yangi so'mdagi narx yonida qolmasin
            row.cost_cur, row.cost_currency, row.currency_rate = lot.cur or (None, None, None)
        if lot.expiry is not None:
            row.expiry_date = lot.expiry
        if lot.received is not None:
            row.received_at = lot.received
        if lot.below is not None:
            row.allow_below_cost = lot.below
    if lot.cost is not None or lot.below is not None:
        await _touch_stocks(session, [(pid, wid)])


async def _touch_stocks(session: AsyncSession, pairs: list[tuple[int, int]]) -> None:
    """Partiyaning tannarxi yoki «tannarxdan past sotish» belgisi o'zgardi, qoldiq esa o'zgarmadi — kassaga boradigan
    «eng past narx» (`stocks[].min_price`) yangilanishi uchun qoldiq qatori katalog deltasiga tushsin."""
    if not pairs:
        return
    keys = _unnest(pairs, column("product_id", Integer), column("warehouse_id", Integer))
    await session.execute(
        sa_update(Stock).where(Stock.product_id == keys.c.product_id, Stock.warehouse_id == keys.c.warehouse_id)
        .values(updated_at=datetime.now()).execution_options(synchronize_session=False))


async def _apply_stock_documents(
    session: AsyncSession, docs: dict[tuple, Decimal], result: UpsertResult, now,
    lot_of: dict[tuple, _LotFields] | None = None,
) -> None:
    """Hujjatli item'lar: (doc, pid, wid) → miqdor. Yangi hujjat qo'shiladi,
    o'sha raqam bilan qayta kelgani almashtiriladi (ikki marta qo'shilmaydi).
    `lot_of` — o'sha kalit bo'yicha partiya maydonlari (tannarx / yaroqlilik / kirim sanasi)."""
    if not docs:
        return
    lot_of = lot_of or {}
    keys = _unnest(list(docs), column("document_id", String), column("product_id", Integer),
                   column("warehouse_id", Integer))
    existing = {}
    for r in (await session.execute(
        select(StockMovement)
        .where(StockMovement.document_type == STOCK_DOCUMENT_DOC_TYPE, StockMovement.deleted_at.is_(None),
               tuple_(StockMovement.document_id, StockMovement.product_id,
                      StockMovement.warehouse_id).in_(
                   select(keys.c.document_id, keys.c.product_id, keys.c.warehouse_id)))
    )).scalars().all():
        existing[(r.document_id, r.product_id, r.warehouse_id)] = r

    for key, qty in sorted(docs.items(), key=lambda kv: _stock_order(kv[0])):
        doc, pid, wid = key
        row = existing.get(key)
        if row is None:
            session.add(StockMovement(
                product_id=pid, warehouse_id=wid, quantity=qty,
                movement_type=MovementType.INCOME if qty >= 0 else MovementType.WRITE_OFF,
                document_type=STOCK_DOCUMENT_DOC_TYPE, document_id=doc,
                note=f"1C document {doc}", created_at=now,
            ))
            await _shift_doc_stock(session, pid, wid, qty, now, doc, lot_of.get(key, _NO_LOT))
            result.created += 1
            continue
        await _retag_doc_lots(session, pid, wid, doc, lot_of.get(key, _NO_LOT))
        change = qty - Decimal(row.quantity)
        if change != 0:
            old_qty = Decimal(row.quantity)
            row.quantity = qty
            row.movement_type = MovementType.INCOME if qty >= 0 else MovementType.WRITE_OFF
            row.note = f"1C document {doc} resent: {old_qty} -> {qty}"
            row.updated_at = now
            await _shift_doc_stock(session, pid, wid, change, now, doc, lot_of.get(key, _NO_LOT))
        result.updated += 1


async def upsert_stocks(
    session: AsyncSession,
    items: list[dict],
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
    documents: list[dict] | None = None,
) -> UpsertResult:
    """1C dan kelgan qoldiqni absolut qiymat sifatida o'rnatadi (bulk).

    Farq stock_movements ga ADJUSTMENT sifatida yoziladi — tarix yo'qolmaydi.
    """
    result = UpsertResult()
    now = datetime.now()

    entries: dict[tuple, Decimal] = {}          # suratlar: (pid, wid) → absolyut
    docs: dict[tuple, Decimal] = {}             # hujjatlar: (doc, pid, wid) → +/−
    lot_of: dict[tuple, _LotFields] = {}        # o'sha kalitlar → tannarx / yaroqlilik / kirim sanasi (berilgan bo'lsa)
    line_totals: dict[tuple, Decimal] = {}      # yangi rejim: qatorning o'z summasi (doc, pid, wid) → total_amount
    dup_updates = 0
    rates = _CostRates(session, now)
    declared_ids = _document_ids(documents)
    resolved = await _resolve_stock_items(session, items, result, default_company_id)
    # hujjat sarlavhasi (ta'minotchi, hujjat summasi, izoh, sana): rad etilgan hujjatning hamma qatori yozilmaydi
    heads, bad_docs, suppliers = await _read_heads(
        session, [(item, doc) for item, _pid, _wid, _qty, doc in resolved], result, "stock",
        default_company_id, documents=documents)
    for item, pid, wid, qty, doc in resolved:
        if doc in bad_docs:
            result.errors.append(f"{bad_docs[doc]}: {item}")
            continue
        lot, problem = _stock_lot_fields(item)
        if not problem and lot.cur and await _lots_on(session):      # partiya hisobi o'chiq — saqlanmaydi, kurs kerak emas
            lot, problem = await rates.to_som(lot, wid)
        if problem:
            result.errors.append(f"{problem}: {item}")
            continue
        line_total = None
        if doc and doc in declared_ids:
            line_total, line_problem = _line_total(item)
            if line_problem:
                result.errors.append(f"{line_problem}: {item}")
                continue
        key = (doc, pid, wid) if doc else (pid, wid)
        target = docs if doc else entries
        if key in target:
            dup_updates += 1
        target[key] = qty
        lot_of.pop(key, None)                   # takror kalit — oxirgisi (miqdori bilan birga) qoladi
        line_totals.pop(key, None)
        if line_total is not None:
            line_totals[key] = line_total
        if lot.given:
            lot_of[key] = lot
    result.updated += dup_updates
    if lot_of and not await _lots_on(session):
        result.warnings.append(LOT_FIELDS_OFF)
        lot_of = {}
    # Avval surat (qoldiqni tenglaydi), keyin hujjatlar (ustiga qo'shiladi)
    if entries:
        await _apply_stock_snapshots(session, entries, result, now, lot_of)
    await _apply_stock_documents(session, docs, result, now, lot_of)
    # sarlavha faqat shu so'rovda kamida bitta qatori yozilgan hujjatga (qatorlari rad etilgan hujjatga qarz yozilmaydi)
    written = {key[0] for key in docs}
    heads = {doc: head for doc, head in heads.items() if doc in written}
    await _settle_heads(session, supplier_docs.RECEIPT, heads, suppliers, result, default_company_id)
    await _check_totals(session, heads, {k: v for k, v in docs.items() if k[0] in written}, lot_of, result,
                        declared_lines=line_totals)
    return result


async def _apply_stock_snapshots(
    session: AsyncSession, entries: dict[tuple, Decimal], result: UpsertResult, now,
    lot_of: dict[tuple, _LotFields] | None = None,
) -> None:
    """Hujjatsiz item'lar: qoldiq absolyut raqamga tenglanadi, farq tarixga.

    Partiya hisobi yoqilgan kompaniyada (gibrid) partiyalar ham shu farqqa moslashadi — aks holda 1C surati
    partiyalar yig'indisini qoldiqdan ajratib qo'yardi: oshgan qismi — yangi partiya (`lot_of` dagi tannarx /
    yaroqlilik / sana bilan), kamaygani — FIFO. Suratdagi tannarx yana tannarxi NOMA'LUM (0) ochiq partiyalarni
    to'ldiradi (rejim yoqilganda joriy qoldiqdan ochilgan partiyalar) — ma'lum tannarxga tegmaydi."""

    current = dict()
    keys = _unnest(list(entries), column("product_id", Integer), column("warehouse_id", Integer))
    rows = (await session.execute(
        select(Stock.product_id, Stock.warehouse_id, Stock.quantity)
        .where(tuple_(Stock.product_id, Stock.warehouse_id).in_(select(keys.c.product_id, keys.c.warehouse_id)))
    )).all()
    for r in rows:
        current[(r[0], r[1])] = Decimal(r[2])

    movement_rows = []
    stock_rows = []
    deltas: list[tuple[tuple, Decimal, Decimal]] = []      # (kalit, farq, yangi qoldiq) — partiyalar uchun
    for key, qty in sorted(entries.items(), key=lambda kv: _stock_order(kv[0])):
        delta = qty - current.get(key, Decimal("0"))
        deltas.append((key, delta, qty))
        if delta != 0:
            movement_rows.append({
                "product_id": key[0], "warehouse_id": key[1], "quantity": delta,
                "movement_type": MovementType.ADJUSTMENT,
                "document_type": STOCK_SNAPSHOT_DOC_TYPE, "note": "1C stock sync",
                "created_at": now,
            })
        stock_rows.append({"product_id": key[0], "warehouse_id": key[1], "quantity": qty})
        if key in current:
            result.updated += 1
        else:
            result.created += 1

    if movement_rows:
        await session.execute(sa_insert(StockMovement), movement_rows)
    if stock_rows:
        stmt = _insert_rows(Stock, stock_rows, created_at=now, updated_at=now)
        stmt = stmt.on_conflict_do_update(
            constraint="uq_stock_product_warehouse",
            set_={"quantity": stmt.excluded.quantity, "updated_at": now})
        await session.execute(stmt)
    if await _lots_on(session):
        await _snapshot_lots(session, deltas, lot_of or {}, result)


async def _snapshot_lots(session: AsyncSession, deltas: list[tuple[tuple, Decimal, Decimal]],
                         lot_of: dict[tuple, _LotFields], result: UpsertResult) -> None:
    """`_apply_stock_snapshots` ning partiya qismi (tartib — qoldiq qatorlari bilan bir xil: deadlock bo'lmasin)."""
    from apps.warehouse.lot_models import StockLot

    priced = [(key[0], key[1], lot_of[key].cost, *(lot_of[key].cur or (None, None, None)))
              for key, _delta, _qty in deltas if key in lot_of and (lot_of[key].cost or 0) > 0]
    if priced:
        # avval to'ldiriladi — shu suratning kamayishi ham to'g'ri tannarx bilan izga tushadi
        known = _unnest(priced, column("product_id", Integer), column("warehouse_id", Integer),
                        column("cost_price", Numeric), column("cost_cur", Numeric),
                        column("cost_currency", String), column("currency_rate", Numeric))
        await session.execute(
            sa_update(StockLot)
            .where(StockLot.product_id == known.c.product_id, StockLot.warehouse_id == known.c.warehouse_id,
                   StockLot.quantity_left > 0, StockLot.cost_price == 0)
            .values(cost_price=known.c.cost_price, cost_cur=known.c.cost_cur,
                    cost_currency=known.c.cost_currency, currency_rate=known.c.currency_rate)
            .execution_options(synchronize_session=False))
    # `allow_below_cost` suratda — shu ombordagi tovarning HAMMA ochiq partiyalariga (surat butun qoldiqni tasvirlaydi);
    # oshgan qism ham shu belgi bilan ochiladi (pastda `_shift_lots`)
    ruled = [(key[0], key[1], lot_of[key].below) for key, _delta, _qty in deltas
             if key in lot_of and lot_of[key].below is not None]
    if ruled:
        rule = _unnest(ruled, column("product_id", Integer), column("warehouse_id", Integer),
                       column("allow_below_cost", Boolean))
        await session.execute(
            sa_update(StockLot)
            .where(StockLot.product_id == rule.c.product_id, StockLot.warehouse_id == rule.c.warehouse_id,
                   StockLot.quantity_left > 0)
            .values(allow_below_cost=rule.c.allow_below_cost).execution_options(synchronize_session=False))
    await _touch_stocks(session, [(pid, wid) for pid, wid, *_rest in priced] + [(pid, wid) for pid, wid, _b in ruled])
    idle = 0
    for key, delta, qty in deltas:
        lot = lot_of.get(key, _NO_LOT)
        if lot.described and delta <= 0:
            idle += 1
        if delta != 0:
            await _shift_lots(session, key[0], key[1], delta, qty, movement_type=MovementType.ADJUSTMENT,
                              document_type=STOCK_SNAPSHOT_DOC_TYPE, document_id=None, lot=lot)
    if idle:
        result.warnings.append(
            f"stock: {idle} snapshot item(s) carried cost_price / expiry_date / received_at but their balance did "
            f"not grow — in a snapshot these describe only the ADDED quantity (a new lot; cost_price also fills "
            f"lots whose cost is unknown); send a receipt as a document (document_id) to open a lot for it")


CUSTOMER_LINK_ROLES = ("HEAD", "MANAGER", "STAFF")
CUSTOMER_ACCOUNT_ROLES = ("CUSTOMER", "COURIER", "SUPPLIER")


def _as_bool(value) -> bool | None:
    """1C `is_active` qiymatini bool ga aylantiradi (bool/0/1/string)."""
    if isinstance(value, bool):
        return value
    if value is None:
        return None
    text = str(value).strip().lower()
    if text in ("1", "true", "yes", "ha", "active", "faol"):
        return True
    if text in ("0", "false", "no", "yo'q", "yoq", "inactive", "blocked", "bloklangan"):
        return False
    return None


async def _sync_customer_accounts(
    tenant_id: int,
    records: list[dict],
    result: "UpsertResult | None" = None,
) -> dict[int, str]:
    """1C CUSTOMER yozuvlari → global mobil hisob + kompaniya bog'lanishi.

    Mijozlar tenant bazasida, mobil hisoblar markaziy bazada. 1C dan kelgan
    har bir mijoz uchun (telefon bo'lsa) `customer_accounts` yozuvi va
    `customer_company_links` bog'lanishi yaratiladi/yangilanadi. Idempotent:
    qayta sync dublikat yaratmaydi.

    `role` — HEAD/MANAGER/STAFF (kompaniyadagi lavozim) yoki
    CUSTOMER/COURIER/SUPPLIER (global hisob roli); ikkalasi ham qabul qilinadi.
    `is_active=false` — kompaniyadagi bog'lanish INACTIVE (mijoz o'sha
    kompaniyada faol emas), global hisob bloklanmaydi.

    Ism global (hamma kompaniyada bir xil). 1C yuborgan ism bog'lanishdagi
    `onec_name` (shu 1C oxirgi yuborgani) dan farq qilsa — 1C mijozni qayta
    nomladi: yangi ism hisobga va hamma kompaniyaga tarqatiladi. Birinchi
    yuborish yoki eskirgan ismni qaytarish o'zgarish emas: global ism qoladi,
    shu kompaniya qatori ham global ismga qaytariladi — qaytaradi
    {customer_id: global_ism} (chaqiruvchi o'z tenant sessiyasida yozadi).
    """
    if not records:
        return {}
    from apps.customer.mobile_service import (
        normalize_phone, propagate_account_names, touch_account_customers,
    )
    from apps.customer.control_models import CustomerAccount, CustomerCompanyLink
    from config import tenancy

    warnings = result.warnings if result is not None else None
    phone_rows: dict[str, dict] = {}
    for rec in records:
        phone_raw = str(rec.get("phone") or "").strip()
        if not phone_raw:
            continue
        try:
            phone = normalize_phone(phone_raw)
        except Exception:
            if warnings is not None:
                warnings.append(
                    f"customer {rec.get('external_id')}: phone_number noto'g'ri — "
                    f"global hisob bog'lanmadi")
            continue
        phone_rows[phone] = rec

    customer_ids = [r["customer_id"] for r in records]
    async with tenancy.control_session() as control:
        links = (await control.execute(
            select(CustomerCompanyLink).where(
                CustomerCompanyLink.tenant_id == tenant_id,
                CustomerCompanyLink.customer_id.in_(customer_ids),
            )
        )).scalars().all()
        links_by_customer: dict[int, CustomerCompanyLink] = {}
        for link in links:
            current = links_by_customer.get(link.customer_id)
            # Faol bog'lanish ustun; bir xil bo'lsa — oxirgi (katta id).
            if (current is None
                    or (link.status == "ACTIVE" and current.status != "ACTIVE")
                    or (link.status == current.status and link.id > current.id)):
                links_by_customer[link.customer_id] = link

        phones = list(phone_rows)
        accounts_by_phone: dict[str, CustomerAccount] = {}
        if phones:
            accounts = (await control.execute(
                select(CustomerAccount).where(CustomerAccount.phone.in_(phones))
            )).scalars().all()
            accounts_by_phone = {a.phone: a for a in accounts}

        # Yangi hisoblarni bitta flush bilan yaratamiz (1000 ta mijoz = 1 flush).
        new_accounts: dict[str, CustomerAccount] = {}
        for phone, rec in phone_rows.items():
            if phone in accounts_by_phone or phone in new_accounts:
                continue
            new_accounts[phone] = CustomerAccount(
                phone=phone, name=(str(rec.get("name") or "") or None))
        if new_accounts:
            control.add_all(new_accounts.values())
            await control.flush()
            accounts_by_phone.update(new_accounts)
        name_changes: dict[int, str] = {}   # account_id → 1C qayta nomlagan ism
        restore: dict[int, str] = {}        # customer_id → global ism (tenant qatori qaytariladi)
        kind_changes: set[int] = set()      # account_id → tur o'zgardi (kassalarga yetkaziladi)
        # Boshqa kompaniyaga ham bog'langan hisoblar. Qolganlari uchun shu kompaniya
        # 1C'si yagona manba — ism/tur xotirasiz bevosita qo'llanadi.
        candidates = ({a.id for a in accounts_by_phone.values()}
                      | {l.account_id for l in links_by_customer.values()})
        shared: set[int] = set()
        if candidates:
            shared = set((await control.execute(
                select(CustomerCompanyLink.account_id).where(
                    CustomerCompanyLink.account_id.in_(list(candidates)),
                    CustomerCompanyLink.tenant_id != tenant_id,
                ).distinct()
            )).scalars().all())

        for rec in records:
            customer_id = rec["customer_id"]
            link = links_by_customer.get(customer_id)
            phone_raw = str(rec.get("phone") or "").strip()
            account = None
            if phone_raw:
                try:
                    phone = normalize_phone(phone_raw)
                except Exception:
                    phone = None
                if phone:
                    account = accounts_by_phone.get(phone)
            elif link is not None:
                account = await control.get(CustomerAccount, link.account_id)
            if account is None and link is not None:
                account = await control.get(CustomerAccount, link.account_id)
            if account is None:
                continue

            sole = account.id not in shared   # hisob faqat shu kompaniyaniki

            name = str(rec.get("name") or "").strip()
            if name and not account.name:
                account.name = name
            elif name and account.name != name:
                if sole or (link is not None and link.onec_name and link.onec_name != name):
                    # Yagona manba, yoki shu 1C oldin boshqa ism yuborgan edi — haqiqiy o'zgarish
                    name_changes[account.id] = name
                else:
                    # Birinchi yuborish yoki eskirgan ism — global ism ustun
                    restore[customer_id] = account.name

            kind = str(rec.get("kind") or "").strip().upper()
            if kind:
                if kind in ("INDIVIDUAL", "CORPORATE"):
                    if account.kind != kind and (
                            sole or not account.kind
                            or (link is not None and link.onec_kind and link.onec_kind != kind)):
                        account.kind = kind
                        kind_changes.add(account.id)
                    # aks holda: birinchi yuborish yoki eskirgan tur — global tur ustun
                elif warnings is not None:
                    warnings.append(
                        f"customer {rec.get('external_id')}: kind '{kind}' noto'g'ri "
                        f"(INDIVIDUAL/CORPORATE)")

            role = str(rec.get("role") or "").strip().upper()
            account_role = role if role in CUSTOMER_ACCOUNT_ROLES else None
            link_role = role if role in CUSTOMER_LINK_ROLES else None
            if role and not account_role and not link_role and warnings is not None:
                warnings.append(
                    f"customer {rec.get('external_id')}: role '{role}' noto'g'ri "
                    f"(HEAD/MANAGER/STAFF yoki CUSTOMER/COURIER/SUPPLIER)")
            if account_role:
                account.role = account_role

            if link is None:
                link = CustomerCompanyLink(
                    account_id=account.id,
                    tenant_id=tenant_id,
                    customer_id=customer_id,
                    customer_name=name or None,
                    role=link_role,
                    parent_customer_id=rec.get("parent_customer_id"),
                    status="ACTIVE",
                )
                control.add(link)
            else:
                link.account_id = account.id
                if name:
                    link.customer_name = name
                if link_role:
                    link.role = link_role
                if rec.get("parent_clear"):
                    link.parent_customer_id = None
                elif rec.get("parent_customer_id") is not None:
                    link.parent_customer_id = rec["parent_customer_id"]
            if name and link.onec_name != name:
                link.onec_name = name
            if kind in ("INDIVIDUAL", "CORPORATE") and link.onec_kind != kind:
                link.onec_kind = kind

            active = _as_bool(rec.get("is_active"))
            if active is not None:
                link.status = "ACTIVE" if active else "INACTIVE"
            elif not link.status:
                link.status = "ACTIVE"

        if name_changes:
            # Shu paketdagi qatorlar tenant sessiyasida allaqachon yozilgan (hali
            # commit bo'lmagan — qayta tegilmaydi); qolgan kompaniyalar va hisob.
            await propagate_account_names(
                control, name_changes,
                skip={(tenant_id, r["customer_id"]) for r in records})
        if kind_changes:
            # Tur tenant ustuni emas — boshqa kompaniyalardagi qatorlar "o'zgardi"
            # deb belgilanadi, kassalar is_corporate'ni delta bilan qayta oladi.
            await touch_account_customers(
                control, kind_changes,
                skip={(tenant_id, r["customer_id"]) for r in records})
        await control.commit()
    return restore


async def _keep_supplier_balances(session: AsyncSession, valid: dict[str, dict], result: UpsertResult) -> None:
    """GIBRID rejim: ta'minotchining balansi HUJJATLAR bilan yuritiladi (kirim, qaytarish, to'lov —
    `apps/customer/supplier_docs.py`), shuning uchun 1C `balance` / `balances` uni USTIDAN YOZMAYDI — faqat
    solishtiriladi, farq `warnings[]` da (1C tomoni bilan tafovut shu yerda ko'rinadi). Aks holda qarz ikki marta
    hisoblanardi: 1C balansi kirimni allaqachon o'z ichiga oladi, kirim hujjati esa uni yana qo'shadi (tartibga qarab).
    Yangi ta'minotchi ham 0 dan boshlanadi — boshlang'ich qarz hujjat bilan keladi (`SUPPLIER_PAYMENT`, manfiy summa).
    Ta'minotchi: elementda `is_supplier` aytilgan bo'lsa — o'sha, aytilmagan bo'lsa — bazadagi belgi."""
    given = [ext for ext, v in valid.items() if v["balance"] is not None or v["currencies"]]
    if not given:
        return
    known = {ext: (cid, flag, balance) for ext, cid, flag, balance in (await session.execute(
        select(Customer.external_id, Customer.id, Customer.is_supplier, Customer.balance)
        .where(_in(Customer.external_id, given)))).all()}
    guarded = []
    for ext in given:
        item = valid[ext]["item"]
        flag = _as_bool(item.get("is_supplier")) if "is_supplier" in item else None
        if flag if flag is not None else bool(known.get(ext, (None, False, None))[1]):
            guarded.append(ext)
    if not guarded:
        return
    stored: dict[int, dict[str, Decimal]] = {}
    ids = [known[ext][0] for ext in guarded if ext in known]
    if ids:
        for cid, code, amount in (await session.execute(
            select(CustomerBalance.customer_id, CustomerBalance.currency, CustomerBalance.amount)
            .where(_in(CustomerBalance.customer_id, ids)))).all():
            stored.setdefault(cid, {})[code] = Decimal(amount or 0)
    for ext in guarded:
        v = valid[ext]
        have: dict[str, Decimal] = {}
        if ext in known:
            have = dict(stored.get(known[ext][0], {}))
            have["UZS"] = Decimal(known[ext][2] or 0)          # so'm — `customers.balance` (asosiy qiymat)
        apart = [f"{code}: 1C {_qty_text(amount)}, here {_qty_text(have.get(code, Decimal('0')))}"
                 for code, amount in sorted(v["currencies"].items())
                 if Decimal(amount) != Decimal(have.get(code, Decimal("0")))]
        if apart:
            result.warnings.append(
                f"customer {ext}: a supplier's balance is kept by documents in the hybrid mode (STOCK with "
                f"supplier_external_id, SUPPLIER_RETURN, SUPPLIER_PAYMENT) — `balance` was not applied; "
                f"{'; '.join(apart)}")
        v["balance"], v["currencies"] = None, {}


async def upsert_customers(
    session: AsyncSession,
    items: list[dict],
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
) -> UpsertResult:
    """Bulk mijoz upsert, dinamik multivalyuta balanslar bilan."""
    result = UpsertResult()
    now = datetime.now()

    company_ok: dict[int, bool] = {}
    if default_company_id is None:
        raw_cids = set()
        for i in items:
            cid = i.get("company_id")
            if cid is not None and str(cid).lstrip("-").isdigit():
                raw_cids.add(int(cid))
        if raw_cids:
            found = {r[0] for r in (await session.execute(
                select(Company.id).where(_in(Company.id, raw_cids)))).all()}
            company_ok = {cid: cid in found for cid in raw_cids}

    valid: dict[str, dict] = {}
    dup_updates = 0
    for item in items:
        external_id = _norm_code(item.get("external_id"))
        if not external_id or not item.get("name"):
            result.errors.append(f"customer: external_id/name required: {item}")
            continue
        if default_company_id is not None:
            company_id = default_company_id
        else:
            cid = item.get("company_id")
            if cid is None:
                company_id = None
            elif company_ok.get(int(cid)):
                company_id = int(cid)
            else:
                result.errors.append(
                    f"customer {external_id}: company_id {cid} not found in companies")
                continue

        # Balanslar: legacy `balance` (UZS) + dinamik `balances` obyekti
        try:
            balance_val = _money_or_none(item.get("balance"))
        except ValueError:
            result.errors.append(f"customer {external_id}: invalid balance: {item.get('balance')}")
            continue
        currency_rows: dict[str, Decimal] = {}
        balances = item.get("balances")
        if isinstance(balances, dict):
            for raw_code, raw_amount in balances.items():
                code = str(raw_code).strip().upper()
                if not (2 <= len(code) <= 10) or not code.replace("_", "").isalnum():
                    result.errors.append(
                        f"customer {external_id}: invalid currency code '{raw_code}'")
                    continue
                try:
                    amount = _money_or_none(raw_amount)
                except ValueError:
                    result.errors.append(
                        f"customer {external_id}: invalid amount for '{code}': {raw_amount}")
                    continue
                if amount is None:
                    continue  # "" yoki null — shu valyuta berilmagan, mavjud qoldiq o'zgarmaydi
                currency_rows[code] = amount
        # Ikki yo'nalishli ko'zgu: UZS har doim ikki joyda bir xil — `customers.balance` (admin
        # panel, kassa) va `customer_balances.UZS` (API `balances[]`, mijoz ilovasi). Ilgari faqat
        # balances→balance ko'chirilardi: 1C `balance` ni yuborsa ikkisi ajralib ketardi.
        if "UZS" in currency_rows:
            balance_val = currency_rows["UZS"]  # asosiy UZS balans bilan sinxron
        elif balance_val is not None:
            currency_rows["UZS"] = balance_val

        key = str(external_id)
        if key in valid:
            dup_updates += 1
        valid[key] = {"item": item, "company_id": company_id,
                      "balance": balance_val, "currencies": currency_rows}
    result.updated += dup_updates
    if not valid:
        return result

    existing_map = dict((await session.execute(
        select(Customer.external_id, Customer.id).where(_in(Customer.external_id, valid))
    )).all())
    if await _lots_on(session):
        await _keep_supplier_balances(session, valid, result)

    insert_rows, update_rows = [], []
    for ext, v in valid.items():
        item = v["item"]
        # Bo'sh satr NULL ga aylantiriladi: card_number/phone unikal, "" ikkinchi
        # marta kelsa unique cheklovi buziladi (1C ko'pincha "" yuboradi)
        phone = _blank_to_none(item.get("phone_number"))
        # Qo'shimcha telefon — faqat aloqa uchun; kalit yo'q → o'zgarmaydi, "" → tozalanadi
        phone1 = _blank_to_none(item.get("phone_number1")) if "phone_number1" in item else None
        phone1_clear = "phone_number1" in item and phone1 is None
        card = _blank_to_none(item.get("card_number"))
        address = _blank_to_none(item.get("address"))
        # Ta'minotchi bayrog'i: kalit yo'q yoki tushunarsiz — o'zgarmaydi (None)
        supplier = _as_bool(item.get("is_supplier")) if "is_supplier" in item else None
        # Jinsi (MALE/FEMALE va sinonimlari) va tug'ilgan sana — ixtiyoriy; kalit yo'q yoki tushunarsiz → o'zgarmaydi
        gender = birth = None
        if "gender" in item:
            try:
                gender = normalize_gender(item.get("gender"))
            except ValueError:
                gender = None
        if "birth_date" in item or "age" in item:
            try:
                birth = resolve_birth_date(item.get("birth_date"), item.get("age"))
            except ValueError:
                birth = None
        if ext in existing_map:
            update_rows.append((
                ext, str(item["name"]), phone, card, address,
                v["company_id"], v["balance"], supplier,
                phone1, phone1_clear, gender, birth,
            ))
        else:
            insert_rows.append({
                "external_id": ext, "name": str(item["name"]),
                "phone_number": phone,
                "phone_number1": phone1,
                "card_number": card,
                "address": address,
                "company_id": v["company_id"],
                "balance": v["balance"] if v["balance"] is not None else Decimal("0"),
                "is_supplier": bool(supplier),
                "gender": gender,
                "birth_date": birth,
            })

    customer_ids: dict[str, int] = dict(existing_map)
    if insert_rows:
        stmt = _insert_rows(Customer, insert_rows, created_at=now, updated_at=now, deleted_at=None)
        stmt = stmt.on_conflict_do_update(
            index_elements=[Customer.external_id],
            set_={"name": stmt.excluded.name, "updated_at": now, "deleted_at": None},
        ).returning(Customer.external_id, Customer.id)
        for ext, cid in (await session.execute(stmt)).all():
            customer_ids[ext] = cid
        result.created += len(insert_rows)

    if update_rows:
        v = _unnest(
            update_rows,
            column("external_id", String), column("name", String),
            column("phone_number", String), column("card_number", String),
            column("address", String),
            column("company_id", Integer), column("balance", Numeric),
            column("is_supplier", Boolean),
            column("phone_number1", String), column("phone1_clear", Boolean),
            column("gender", String), column("birth_date", Date),
        )
        await session.execute(
            sa_update(Customer)
            .where(Customer.external_id == v.c.external_id)
            .values(
                name=v.c.name,
                phone_number=func.coalesce(cast(v.c.phone_number, String), Customer.phone_number),
                # "" yuborilsa tozalanadi, kalit yo'q bo'lsa qoladi
                phone_number1=case(
                    (cast(v.c.phone1_clear, Boolean).is_(True), None),
                    else_=func.coalesce(cast(v.c.phone_number1, String), Customer.phone_number1),
                ),
                card_number=func.coalesce(cast(v.c.card_number, String), Customer.card_number),
                address=func.coalesce(cast(v.c.address, String), Customer.address),
                company_id=func.coalesce(cast(v.c.company_id, Integer), Customer.company_id),
                balance=func.coalesce(cast(v.c.balance, Numeric), Customer.balance),
                is_supplier=func.coalesce(cast(v.c.is_supplier, Boolean), Customer.is_supplier),
                gender=func.coalesce(cast(v.c.gender, String), Customer.gender),
                birth_date=func.coalesce(cast(v.c.birth_date, Date), Customer.birth_date),
                updated_at=now,
                deleted_at=None,
            )
        )
        result.updated += len(update_rows)

    # --- multivalyuta balans qatorlari (bitta upsert) ---
    balance_rows = []
    for ext, v in valid.items():
        cid = customer_ids.get(ext)
        if cid is None:
            continue
        for code, amount in v["currencies"].items():
            balance_rows.append({"customer_id": cid, "currency": code, "amount": amount})
    if balance_rows:
        stmt = _insert_rows(CustomerBalance, balance_rows, created_at=now, updated_at=now)
        stmt = stmt.on_conflict_do_update(
            constraint="uq_customer_balance_currency",
            set_={"amount": stmt.excluded.amount, "updated_at": now})
        await session.execute(stmt)

    # --- global mobil hisob + kompaniya bog'lanishi (markaziy baza) ---
    from config import tenancy as _tenancy
    tenant_id = _tenancy.current_tenant_id() or default_company_id
    if tenant_id is not None:
        # parent_external_id → shu kompaniyadagi ota-mijoz (korporativ rahbar)
        parent_keys = {
            str(i["item"].get("parent_external_id")).strip()
            for i in valid.values() if i["item"].get("parent_external_id")
        }
        parent_map: dict[str, int] = {}
        if parent_keys:
            parent_map = dict((await session.execute(
                select(Customer.external_id, Customer.id)
                .where(_in(Customer.external_id, parent_keys))
            )).all())
            if len(parent_map) < len(parent_keys):
                missing = parent_keys - set(parent_map)
                result.warnings.extend(
                    f"customer: parent_external_id topilmadi: {k}" for k in sorted(missing))
        records = []
        for ext, v in valid.items():
            cid = customer_ids.get(ext)
            if cid is None:
                continue
            item = v["item"]
            parent_clear = ("parent_external_id" in item
                            and not str(item.get("parent_external_id") or "").strip())
            parent_ext = str(item.get("parent_external_id") or "").strip()
            records.append({
                "customer_id": cid,
                "external_id": ext,
                "name": str(item.get("name") or ""),
                "phone": item.get("phone_number"),
                "kind": item.get("kind"),
                "role": item.get("role"),
                "is_active": item.get("is_active"),
                "parent_clear": parent_clear,
                "parent_customer_id": parent_map.get(parent_ext) if parent_ext else None,
            })
        try:
            restore = await _sync_customer_accounts(tenant_id, records, result)
        except Exception as e:  # noqa: BLE001
            # Global hisob markaziy bazada; u erdagi xato 1C mijoz sync'ini buzmasin.
            result.warnings.append(
                f"customer: global hisob sinxronlanmadi: {str(e)[:150]}")
            restore = {}
        # Ism global: 1C eskirgan (yoki birinchi marta boshqa) ism yuborgan
        # qatorlar global ismga qaytariladi — shu tranzaksiyada, commit chaqiruvchida.
        for cid, global_name in restore.items():
            await session.execute(
                sa_update(Customer).where(Customer.id == cid)
                .values(name=global_name, updated_at=now)
            )
    return result


async def upsert_promotions(
    session: AsyncSession,
    items: list[dict],
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
) -> UpsertResult:
    """1C dan aksiyalar (docs 2.8). Avvalgi tana (name, value, discount_type, is_active, branch) aynan
    avvalgidek; qo'shimcha: `kind` (PRODUCT | BUY_X_GET_Y | CART | BUNDLE) va qoida maydonlari
    (buy_qty, get_qty, get_discount_percent, min_qty, min_amount, max_discount, max_uses, gift_product_external_id /
    gift_product_id, gift_qty, priority, stackable, mix_and_match, customer_only, days_of_week, time_from, time_to,
    receipt_text, scope), hamda `product_external_ids` / `product_ids` va `category_external_ids` / `category_ids`
    — berilsa ro'yxat TO'LIQ almashtiriladi, berilmasa tegilmaydi. TIERED uchun `tiers`: `[{min_qty, price}, …]`
    (berilsa to'liq almashtiriladi). Noto'g'ri qoida `errors[]` ga tushadi, yozilmaydi."""
    from apps.promotion import rules as promo_rules
    from apps.promotion.models import PromotionCategory

    result = UpsertResult()
    for item in items:
        if not isinstance(item, dict):
            result.errors.append(f"promotion: invalid item: {item!r}")
            continue
        external_id = _norm_code(item.get("external_id"))
        if not external_id or not item.get("name"):
            result.errors.append(f"promotion: external_id/name required: {item}")
            continue
        promotion = await _get_by_external_id(session, Promotion, external_id)
        created = promotion is None
        restored = promotion is not None and promotion.deleted_at is not None
        # tur: berilgani, bo'lmasa mavjud aksiyaniki, yangisida PRODUCT (avvalgi yagona tur)
        kind = promo_rules.normalize_kind(item["kind"]) if "kind" in item else (promotion.kind if promotion else "PRODUCT")
        if created and item.get("value") is None and kind in ("PRODUCT", "BUNDLE"):
            result.errors.append(f"promotion: external_id/name/value required: {item}")
            continue
        try:
            company_id = await _resolve_company_id(session, item, default_company_id)
            # branch_id ixtiyoriy (None = umumiy aksiya); berilsa tekshiriladi
            branch_id = await _resolve_branch_id(
                session, item, None, company_id, use_default=False
            )
        except LookupError as e:
            result.errors.append(f"promotion {external_id}: {e}")
            continue
        except (ValueError, TypeError):
            result.errors.append(f"promotion {external_id}: xato — company_id yoki branch_id noto'g'ri son")
            continue
        if promotion is None:
            promotion = Promotion(external_id=str(external_id), name=item["name"], value=Decimal("0"))
        elif restored:
            # DELETE bilan o'chirilgan aksiya o'sha kod bilan qayta kelsa — tiklanadi (avvalgi holati,
            # is_active o'zgarmaydi), kassalar delta sync'da yana oladi
            promotion.deleted_at = None
            result.warnings.append(f"promotion {external_id}: restored (was deleted)")
        # --- qoida maydonlari: berilgani o'zgaradi, berilmagani tegilmaydi (yangi aksiyada default)
        fields = {
            "kind": kind if ("kind" in item or created) else None,
            "scope": promo_rules.normalize_scope(item.get("scope")) if "scope" in item else None,
        }
        for key in ("buy_qty", "get_qty", "get_discount_percent", "min_qty", "min_amount", "max_discount", "gift_qty"):
            if item.get(key) is not None:
                fields[key] = promo_rules.dec(item[key])
        for key in ("max_uses", "priority"):
            if item.get(key) is not None:
                try:
                    fields[key] = int(float(item[key]))
                except (TypeError, ValueError, OverflowError):
                    result.errors.append(f"promotion {external_id}: {key} must be a whole number")
                    fields = None
                    break
        if fields is None:
            continue
        for key in ("stackable", "mix_and_match", "customer_only"):
            if item.get(key) is not None:
                fields[key] = _to_bool(item[key])
        if "days_of_week" in item:
            fields["days_of_week"] = promo_rules.normalize_days(item.get("days_of_week"))
        for key in ("time_from", "time_to"):
            if key in item:
                text = str(item.get(key) or "").strip()
                if text and not promo_rules.normalize_time(text):
                    result.errors.append(f"promotion {external_id}: {key} must be HH:MM")
                    fields = None
                    break
                fields[key] = promo_rules.normalize_time(text)
        if fields is None:
            continue
        if item.get("receipt_text") is not None:
            fields["receipt_text"] = str(item["receipt_text"]).strip()[:200]
        # sovg'a tovar (CART)
        gift_key = None
        if item.get("gift_product_external_id") or item.get("gift_product_id"):
            try:
                gift_key = await _resolve_product_id(session, {
                    "product_id": item.get("gift_product_id"),
                    "product_external_id": item.get("gift_product_external_id"),
                })
            except (ValueError, TypeError):
                gift_key = None
            if gift_key is None:
                result.errors.append(f"promotion {external_id}: gift product not found: "
                                     f"{item.get('gift_product_external_id') or item.get('gift_product_id')}")
                continue
            fields["gift_product_id"] = gift_key
        elif "gift_product_external_id" in item or "gift_product_id" in item:
            fields["gift_product_id"] = None
        # tovarlar / kategoriyalar ro'yxati (berilsa to'liq almashtiriladi)
        product_ids: list[int] | None = None
        if "product_external_ids" in item or "product_ids" in item:
            product_ids = []
            missing = []
            pids_raw = item.get("product_ids") or []
            pexts_raw = item.get("product_external_ids") or []
            if not isinstance(pids_raw, (list, tuple)) or not isinstance(pexts_raw, (list, tuple)):
                result.errors.append(f"promotion {external_id}: product_ids/product_external_ids must be a list")
                continue
            for raw in pids_raw:
                if str(raw).isdigit():
                    product_ids.append(int(raw))
            exts = [_norm_code(x) for x in pexts_raw if _norm_code(x)]
            if exts:
                found = dict((await session.execute(
                    select(Product.external_id, Product.id).where(Product.external_id.in_(exts)))).all())
                for ext in exts:
                    if ext in found:
                        product_ids.append(found[ext])
                    else:
                        missing.append(ext)
            if product_ids:
                valid = {r[0] for r in (await session.execute(
                    select(Product.id).where(Product.id.in_(product_ids)))).all()}
                missing.extend(str(pid) for pid in product_ids if pid not in valid)
                product_ids = [pid for pid in product_ids if pid in valid]
            if missing:
                result.warnings.append(f"promotion {external_id}: products not found, skipped: {missing}")
        category_ids: list[int] | None = None
        if "category_external_ids" in item or "category_ids" in item:
            category_ids = []
            missing = []
            cids_raw = item.get("category_ids") or []
            cexts_raw = item.get("category_external_ids") or []
            if not isinstance(cids_raw, (list, tuple)) or not isinstance(cexts_raw, (list, tuple)):
                result.errors.append(f"promotion {external_id}: category_ids/category_external_ids must be a list")
                continue
            for raw in cids_raw:
                if str(raw).isdigit():
                    category_ids.append(int(raw))
            exts = [_norm_code(x) for x in cexts_raw if _norm_code(x)]
            if exts:
                found = dict((await session.execute(
                    select(Category.external_id, Category.id).where(Category.external_id.in_(exts)))).all())
                for ext in exts:
                    if ext in found:
                        category_ids.append(found[ext])
                    else:
                        missing.append(ext)
            if category_ids:
                valid = {r[0] for r in (await session.execute(
                    select(Category.id).where(Category.id.in_(category_ids)))).all()}
                missing.extend(str(cid) for cid in category_ids if cid not in valid)
                category_ids = [cid for cid in category_ids if cid in valid]
            if missing:
                result.warnings.append(f"promotion {external_id}: categories not found, skipped: {missing}")
        # --- yig'ilgan qoidani tekshirish (yozishdan OLDIN)
        merged = {k: getattr(promotion, k) for k in (
            "kind", "scope", "buy_qty", "get_qty", "get_discount_percent", "min_qty", "min_amount",
            "max_discount", "max_uses", "gift_product_id", "gift_qty")}
        merged.update({k: v for k, v in fields.items() if k in merged and v is not None})
        # TIERED pog'onalari: `tiers` berilsa — yangi ro'yxat bo'yicha tekshiriladi, berilmasa mavjudlari
        tiers_given = "tiers" in item
        tiers_clean = None
        if tiers_given:
            tiers_clean = promo_rules.normalize_tiers(item.get("tiers") or [])
            merged["tiers"] = tiers_clean
        elif created:
            # Yangi aksiya — hali pog'ona yo'q (relationship'ga sinxron murojaat qilmaymiz).
            merged["tiers"] = []
        else:
            # Mavjud aksiya: pog'onalarni ALOHIDA so'rov bilan olamiz. `promotion.tiers` ni sinxron o'qish
            # async SQLAlchemy'da lazy-load qilib MissingGreenlet (500) berardi (2026-12-17).
            existing_tiers = (await session.execute(
                select(PromotionTier.min_qty, PromotionTier.price)
                .where(PromotionTier.promotion_id == promotion.id)
                .order_by(PromotionTier.min_qty)
            )).all()
            merged["tiers"] = [(row[0], row[1]) for row in existing_tiers]
        discount_type = item.get("discount_type") or getattr(promotion.discount_type, "value", "PERCENT")
        if item.get("value") is not None:
            try:
                value = Decimal(str(item["value"]).replace(" ", "").replace(",", "."))
            except (InvalidOperation, ValueError):
                result.errors.append(f"promotion {external_id}: invalid value: {item.get('value')!r}")
                continue
        else:
            value = promotion.value
        if str(discount_type).upper() not in promo_rules.DISCOUNT_TYPES:
            result.errors.append(f"promotion {external_id}: unknown discount_type {discount_type}")
            continue
        err = promo_rules.validate_rule(discount_type=str(discount_type).upper(), value=value, **merged)
        if err:
            result.errors.append(f"promotion {external_id}: {err}")
            continue
        # amal qilish muddati: `start_date` / `end_date` — ISO sana yoki sana-vaqt; "" / null — muddat olinadi;
        # berilmasa tegilmaydi. Noto'g'ri format — element yozilmaydi (yozishdan OLDIN tekshiriladi)
        dates: dict[str, datetime | None] = {}
        bad_date = None
        for key in ("start_date", "end_date"):
            if key in item:
                try:
                    dates[key] = _parse_when(item[key])
                except LookupError:
                    bad_date = key
        if bad_date:
            result.errors.append(f"promotion {external_id}: {bad_date} noto'g'ri format ({item[bad_date]!r}), ISO 8601 kutiladi")
            continue
        if dates.get("start_date") and dates.get("end_date") and dates["end_date"] < dates["start_date"]:
            result.errors.append(f"promotion {external_id}: end_date start_date dan oldin")
            continue
        # --- yozish
        if created:
            session.add(promotion)
            await session.flush()
            result.created += 1
        else:
            result.updated += 1
        promotion.name = item["name"]
        promotion.value = value
        promotion.deleted_at = None
        promotion.discount_type = DiscountType(str(discount_type).upper())
        for key, val in fields.items():
            if val is not None or key == "gift_product_id":
                setattr(promotion, key, val)
        if item.get("is_active") is not None:
            promotion.is_active = _to_bool(item["is_active"])
        for key, when in dates.items():  # amal qilish muddati (yuqorida tekshirilgan)
            setattr(promotion, key, when)
        if branch_id is not None:
            promotion.branch_id = branch_id
        if company_id is not None:
            promotion.company_id = company_id
        if product_ids is not None:
            await session.execute(delete(PromotionProduct).where(PromotionProduct.promotion_id == promotion.id))
            for pid in dict.fromkeys(product_ids):
                session.add(PromotionProduct(promotion_id=promotion.id, product_id=pid))
            promotion.updated_at = datetime.now()
        if category_ids is not None:
            await session.execute(delete(PromotionCategory).where(PromotionCategory.promotion_id == promotion.id))
            for cid in dict.fromkeys(category_ids):
                session.add(PromotionCategory(promotion_id=promotion.id, category_id=cid))
            promotion.updated_at = datetime.now()
        # TIERED pog'onalari (berilgan bo'lsa to'liq almashtiriladi)
        if tiers_given and promotion.kind == "TIERED":
            await session.execute(delete(PromotionTier).where(PromotionTier.promotion_id == promotion.id))
            for min_qty, price in (tiers_clean or []):
                session.add(PromotionTier(promotion_id=promotion.id, min_qty=min_qty, price=price))
            promotion.updated_at = datetime.now()
    return result


async def delete_promotions(
    session: AsyncSession,
    items: list[dict],
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
) -> UpsertResult:
    """Aksiyani o'chirish (DELETE /from-1c, entity_type PROMOTION).

    Item: `external_id` majburiy (1C dagi aksiya kodi). Bazadan hech narsa
    o'chirilmaydi: yozuvga `deleted_at` qo'yiladi — admin, API ro'yxatlari va
    to'liq katalog uchun yo'q hisoblanadi, kassalar delta sync'da tombstone
    sifatida olib, aksiyani olib tashlaydi; sotuv tarixidagi `promotion_id` /
    `promotion_name` / `promo_discount` saqlanadi. `is_active` tegilmaydi.
    O'sha `external_id` bilan qayta POST kelsa aksiya avvalgi holatida tiklanadi.
    Topilmagan yoki allaqachon o'chirilgan aksiya `errors[]` ga tushadi (takror
    DELETE zararsiz); boshqa kompaniyaning aksiyasi o'chirilmaydi.
    """
    result = UpsertResult()
    now = datetime.now()
    for item in items:
        if not isinstance(item, dict):
            result.errors.append(f"promotion: item must be an object: {item!r}")
            continue
        external_id = _norm_code(item.get("external_id"))
        if not external_id:
            result.errors.append(f"promotion: external_id required: {item}")
            continue
        promotion = await _get_by_external_id(session, Promotion, external_id)
        if promotion is None or promotion.deleted_at is not None:
            result.errors.append(f"promotion: external_id {external_id} not found or already deleted: {item}")
            continue
        if default_company_id is not None and promotion.company_id not in (None, default_company_id):
            result.errors.append(f"promotion {external_id}: belongs to another company: {item}")
            continue
        promotion.deleted_at = now
        promotion.updated_at = now
        result.updated += 1
    return result


async def upsert_branches(
    session: AsyncSession,
    items: list[dict],
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
) -> UpsertResult:
    """1C dan filiallar. Filial token kompaniyasiga bog'lanadi
    (SUPERADMIN'da item ichidagi company_id). Sotuvlar 1C ga
    branch_external_id bilan qaytadi — filialni ajratish kaliti shu.
    Filial o'zgargach, xodimlarining keshlangan sessiyasi tashlanadi.

    Ixtiyoriy: fiskal modul sozlamalari (`fiscal_base_url`, `fiscal_token`,
    `fiscal_port`, `fiscal_company_name`, `fiscal_inn`, `fiscal_address`) — berilgani
    yoziladi, berilmagani tegilmaydi (admin paneldagi qiymat saqlanadi).
    """
    result = UpsertResult()
    touched: list[Branch] = []
    for item in items:
        external_id = _norm_code(item.get("external_id"))
        if not external_id or not item.get("name"):
            result.errors.append(f"branch: external_id/name required: {item}")
            continue
        try:
            company_id = await _resolve_company_id(session, item, default_company_id)
        except LookupError as e:
            result.errors.append(f"branch {external_id}: {e}")
            continue
        branch = await _get_by_external_id(session, Branch, external_id)
        if branch is None:
            branch = Branch(
                external_id=str(external_id), name=item["name"], company_id=company_id
            )
            try:
                _apply_branch_fiscal(branch, item)
            except ValueError as e:   # noto'g'ri koordinata — qator rad etiladi, qolganlar yoziladi
                result.errors.append(f"branch {external_id}: {e}")
                continue
            session.add(branch)
            result.created += 1
        else:
            if (
                company_id is not None
                and branch.company_id is not None
                and branch.company_id != company_id
            ):
                result.errors.append(
                    f"branch {external_id}: belongs to another company"
                )
                continue
            try:
                _apply_branch_fiscal(branch, item)
            except ValueError as e:   # noto'g'ri koordinata — mavjud filial o'zgarmaydi
                result.errors.append(f"branch {external_id}: {e}")
                continue
            branch.name = item["name"]
            if company_id is not None and branch.company_id is None:
                branch.company_id = company_id
            result.updated += 1
        touched.append(branch)
    # Filial o'zgardi — xodimlarining keshlangan sessiyasi tashlanadi,
    # kassa yangi sozlamani TTL kutmasdan oladi.
    if touched:
        await session.flush()
        for branch in touched:
            if branch.id is not None:
                await invalidate_branch_sessions(session, branch.id)
    return result


_BRANCH_FISCAL_FIELDS = (
    "fiscal_base_url", "fiscal_token", "fiscal_port", "fiscal_company_name", "fiscal_inn", "fiscal_address")


def _apply_branch_fiscal(branch: Branch, item: dict) -> None:
    """Fiskal sozlamalardan FAQAT yuborilganlarini yozadi — yuborilmagani
    o'z holicha qoladi, bo'sh satr esa «yo'q» (null) degani.
    Joylashuv (`latitude`, `longitude`) ham shu qoidada: ikkala kalit ham kelsa yoziladi
    (ikkalasi bo'sh/null — olib tashlanadi); noto'g'ri son yoki diapazon — e'tiborsiz
    (ValueError — chaqiruvchi `errors[]` ga yozadi)."""
    # Avval koordinata tekshiruvi (xato bo'lsa hech narsa yozilmaydi — qator butunicha errors[] ga)
    location = None
    if "latitude" in item or "longitude" in item:
        lat, lng = _coord_or_none(item.get("latitude"), 90), _coord_or_none(item.get("longitude"), 180)
        if (lat is None) != (lng is None):
            raise ValueError("latitude va longitude birga beriladi")
        location = (lat, lng)
    for field in _BRANCH_FISCAL_FIELDS:
        if field in item:
            value = item.get(field)
            setattr(branch, field, str(value).strip() or None if value is not None else None)
    if location is not None:
        branch.latitude, branch.longitude = location


def _coord_or_none(value, limit: int):
    """Koordinata: null/"" — None; son bo'lmasa yoki ±limit dan chiqsa — ValueError."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    try:
        num = Decimal(str(value).strip().replace(",", "."))
    except (InvalidOperation, ValueError):
        raise ValueError(f"koordinata son bo'lishi kerak: {value!r}")
    if not (-limit <= num <= limit):
        raise ValueError(f"koordinata diapazondan tashqarida: {value!r}")
    return num.quantize(Decimal("0.0000001"))


# ---------- Ombordan omborga ko'chirish ----------
TRANSFER_DOC_TYPE = "TRANSFER"


@dataclass
class TransferResult:
    document_id: str = ""
    from_warehouse_external_id: str | None = None
    to_warehouse_external_id: str | None = None
    moved: int = 0
    # `quantity: 0` bilan hujjatdan olib tashlangan (qoldig'i manbaga qaytgan) tovarlar
    cancelled: int = 0
    # Hujjat sanasi (1C backdating) va kechiktirilgan kiritish belgisi
    document_date: datetime | None = None
    is_backdated: bool = False
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    stocks: list[dict] = field(default_factory=list)


def _parse_document_date(value) -> tuple[datetime | None, str | None]:
    """1C'dan kelgan hujjat sanasi → naive datetime (lokal vaqt).

    Qabul qiladi: None/"" (sana berilmagan), `datetime`, `date`,
    ISO satr ("2026-10-11" yoki "2026-10-11T12:30:00"). Kelajak sana —
    xato: qoldiq tarixi oldindan yozilmasligi kerak.
    """
    if value is None or (isinstance(value, str) and not value.strip()):
        return None, None
    parsed: datetime | None = None
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, date):
        parsed = datetime(value.year, value.month, value.day)
    elif isinstance(value, str):
        raw = value.strip().replace("Z", "+00:00")
        try:
            parsed = datetime.fromisoformat(raw)
        except ValueError:
            try:
                parsed = datetime.fromisoformat(raw[:10])
            except ValueError:
                return None, f"transfer: invalid document_date: {value!r} (YYYY-MM-DD kutilgan)"
    else:
        return None, f"transfer: invalid document_date: {value!r} (YYYY-MM-DD kutilgan)"
    # Bazadagi vaqtlar naive lokal (created_at = datetime.now()) — bir xil shkalaga keltiramiz
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone().replace(tzinfo=None)
    if parsed.date() > datetime.now().date():
        return None, f"transfer: document_date {parsed.date().isoformat()} kelajakda bo'lishi mumkin emas"
    return parsed, None


async def apply_stock_transfer(
    session: AsyncSession,
    doc: dict,
    default_company_id: int | None = None,
) -> TransferResult:
    """Bitta ko'chirish hujjati: manba ombordan chiqim (TRANSFER_OUT),
    qabul qiluvchiga kirim (TRANSFER_IN) — ikkalasi bir `document_id` bilan.

    Butun hujjat yoki o'tadi, yoki umuman yozilmaydi: biror qatorda tovar
    topilmasa, miqdor noto'g'ri bo'lsa yoki manba omborda yetarli qoldiq
    bo'lmasa — errors[] to'ldiriladi va hech narsa o'zgarmaydi.

    O'sha `document_id` qayta kelsa — almashtiriladi (ikki marta
    ko'chirilmaydi): har tovar bo'yicha farq (yangi − eski) qo'llanadi,
    hujjatdan chiqib ketgan tovar 0 ga tushiriladi (qatorlar qoladi).
    `quantity: 0` — WRITE_OFF dagi kabi bekor qilish: shu tovar hujjatdan
    olib tashlanadi, qoldig'i manba omborga qaytadi, qatorlari «cancelled
    (was N)» izohi bilan qoladi; hamma qator 0 bo'lsa hujjat butunlay bekor
    qilinadi. Hujjatda bo'lmagan tovar uchun 0 — hech narsa qilmaydi
    (warnings[]); TezSavdo da yo'q hujjatga faqat 0 kelsa — errors[], yangi
    qator yaratilmaydi. Qoldiqning hozirgi holati javobdagi stocks[] da qaytadi.
    """
    result = TransferResult(document_id=_norm_code(doc.get("document_id")) or "")
    if not result.document_id:
        result.errors.append("transfer: document_id required")
        return result

    # Hujjat sanasi (ixtiyoriy): 1C kechikkan hujjatni o'tgan sana bilan yuborishi
    # mumkin. Berilmasa — avvalgidek, harakat `created_at` (hozir) bilan yoziladi.
    doc_date, date_err = _parse_document_date(doc.get("document_date"))
    if date_err:
        result.errors.append(date_err)
        return result
    result.document_date = doc_date
    result.is_backdated = doc_date is not None and doc_date.date() < datetime.now().date()

    async def warehouse_of(key_ext: str, key_id: str):
        ext = _norm_code(doc.get(key_ext))
        raw_id = doc.get(key_id)
        if ext:
            q = select(Warehouse).where(Warehouse.external_id == ext, Warehouse.deleted_at.is_(None))
        elif raw_id is not None and str(raw_id).isdigit():
            q = select(Warehouse).where(Warehouse.id == int(raw_id), Warehouse.deleted_at.is_(None))
        else:
            return None, f"transfer: {key_ext} required"
        w = (await session.execute(q.limit(1))).scalar_one_or_none()
        if w is None:
            return None, f"transfer: warehouse {ext or raw_id} not found"
        if default_company_id is not None and w.company_id not in (None, default_company_id):
            return None, f"transfer: warehouse {ext or raw_id} belongs to another company"
        return w, None

    src, err = await warehouse_of("from_warehouse_external_id", "from_warehouse_id")
    if err:
        result.errors.append(err)
    dst, err = await warehouse_of("to_warehouse_external_id", "to_warehouse_id")
    if err:
        result.errors.append(err)
    if result.errors:
        return result
    if src.id == dst.id:
        result.errors.append("transfer: from and to warehouse are the same")
        return result
    result.from_warehouse_external_id = src.external_id
    result.to_warehouse_external_id = dst.external_id

    # --- tovarlar va miqdorlar (oxirgisi g'olib) ---
    items = doc.get("items") or []
    if not isinstance(items, list) or not items:
        result.errors.append("transfer: items required")
        return result
    ext_needed = {_norm_code(i.get("product_external_id")) for i in items if isinstance(i, dict) and i.get("product_external_id")}
    ext_map = dict((await session.execute(
        select(Product.external_id, Product.id).where(Product.external_id.in_(ext_needed))
    )).all()) if ext_needed else {}
    wanted: dict[int, Decimal] = {}
    # `quantity: 0` — tovar hujjatdan olib tashlanadi (qoldig'i manbaga qaytadi)
    zeroed: set[int] = set()
    for item in items:
        if not isinstance(item, dict):
            result.errors.append(f"transfer: invalid item: {item}")
            continue
        pid = None
        if item.get("product_id") is not None and str(item["product_id"]).isdigit():
            pid = int(item["product_id"])
        elif item.get("product_external_id"):
            pid = ext_map.get(_norm_code(item["product_external_id"]))
        if pid is None:
            result.errors.append(f"transfer: product not found: {item}")
            continue
        try:
            qty = _dec_or_none(item.get("quantity"))
        except ValueError:
            qty = None
        if qty is None or qty < 0:
            result.errors.append(f"transfer: quantity must be >= 0 (0 cancels the line): {item}")
            continue
        if qty == 0:
            zeroed.add(pid)
            wanted.pop(pid, None)
        else:
            zeroed.discard(pid)
            wanted[pid] = qty
    if result.errors:
        return result
    listed = set(wanted) | zeroed
    valid_pids = {r[0] for r in (await session.execute(
        select(Product.id).where(Product.id.in_(list(listed))))).all()}
    for pid in sorted(listed):
        if pid not in valid_pids:
            result.errors.append(f"transfer: product_id {pid} not found")
    if result.errors:
        return result

    # --- avval yuborilgan bo'lsa: mavjud qatorlar (bekor qilinganlari yo'q hisob) ---
    existing = (await session.execute(
        select(StockMovement).where(
            StockMovement.document_type == TRANSFER_DOC_TYPE,
            StockMovement.document_id == result.document_id,
            StockMovement.deleted_at.is_(None),
        )
    )).scalars().all()
    prev_out: dict[int, StockMovement] = {}
    prev_in: dict[int, StockMovement] = {}
    for r in existing:
        if r.movement_type == MovementType.TRANSFER_OUT:
            if r.warehouse_id != src.id:
                result.errors.append(
                    f"transfer: document {result.document_id} already exists for other warehouses")
                return result
            prev_out[r.product_id] = r
        elif r.movement_type == MovementType.TRANSFER_IN:
            if r.warehouse_id != dst.id:
                result.errors.append(
                    f"transfer: document {result.document_id} already exists for other warehouses")
                return result
            prev_in[r.product_id] = r

    # 0 kelgan, lekin hujjatda bo'lmagan tovar: bekor qiladigan narsa yo'q
    ext_listed = dict((await session.execute(
        select(Product.id, Product.external_id).where(Product.id.in_(list(listed))))).all()) if listed else {}
    for pid in sorted(zeroed - set(prev_out)):
        result.warnings.append(
            f"transfer: product {ext_listed.get(pid) or pid} is not in document {result.document_id} — "
            f"nothing to cancel")
    if not wanted and not prev_out:
        result.errors.append(
            f"transfer: document {result.document_id} not found — nothing to cancel (all quantities are 0)")
        return result

    # --- yetarli qoldiq tekshiruvi (hammasi yozishdan OLDIN) ---
    all_pids = set(wanted) | set(prev_out)
    src_stock = dict((await session.execute(
        select(Stock.product_id, Stock.quantity)
        .where(Stock.warehouse_id == src.id, Stock.product_id.in_(all_pids)))).all())
    deltas: dict[int, Decimal] = {}
    # Xabarlarda tovarning 1C kodi (ichki id emas) — 1C dasturchisi tanisin
    ext_of = dict((await session.execute(
        select(Product.id, Product.external_id).where(Product.id.in_(all_pids)))).all()) if all_pids else {}
    for pid in all_pids:
        prev = -Decimal(prev_out[pid].quantity) if pid in prev_out else Decimal("0")
        new = wanted.get(pid, Decimal("0"))
        delta = new - prev
        if delta == 0:
            continue
        deltas[pid] = delta
        available = Decimal(src_stock.get(pid, 0))
        if delta > 0 and available < delta:
            result.errors.append(
                f"transfer: not enough stock for product {ext_of.get(pid) or pid} in warehouse "
                f"{src.external_id or src.id}: have {available}, need {delta}")
    if result.errors:
        return result

    # --- yozish ---
    now = datetime.now()
    # Izoh — matn, kod emas: faqat chekkalari tozalanadi (ichki bo'shliqlar qoladi)
    note = str(doc.get("note") or "").strip() or f"transfer {result.document_id}"
    for pid, delta in sorted(deltas.items()):
        new = wanted.get(pid, Decimal("0"))
        if pid in prev_out:
            # 0 ga tushgan qator: izohda bekor qilingani va eski miqdori (WRITE_OFF dagi kabi)
            line_note = note
            if new == 0:
                line_note = f"transfer {result.document_id} cancelled (was {_qty_text(prev_in[pid].quantity)}): {note}"
                result.cancelled += 1
            prev_out[pid].quantity = -new
            prev_out[pid].note = line_note
            prev_out[pid].document_date = doc_date
            prev_out[pid].updated_at = now
            prev_in[pid].quantity = new
            prev_in[pid].note = line_note
            prev_in[pid].document_date = doc_date
            prev_in[pid].updated_at = now
            # Qoldiq avvalgi tartibda (qulflar o'zgarmasin); partiya — chiqim tomoni AVVAL (tannarx kirim tomoniga
            # ko'chsin): ko'chirish ko'paysa manba ombordan, kamaysa qabul qiluvchidan olinadi
            src_after = await _shift_stock(session, pid, src.id, -delta, now, lots=False)
            dst_after = await _shift_stock(session, pid, dst.id, delta, now, lots=False)
            legs = [(src.id, -delta, src_after), (dst.id, delta, dst_after)]
            for wid, change, after in sorted(legs, key=lambda leg: leg[1]):
                await _shift_lots(session, pid, wid, change, after,
                                  movement_type=MovementType.TRANSFER_OUT if change < 0 else MovementType.TRANSFER_IN,
                                  document_type=TRANSFER_DOC_TYPE, document_id=result.document_id)
        else:
            await apply_stock_change(session, product_id=pid, warehouse_id=src.id, delta=-new,
                                     movement_type=MovementType.TRANSFER_OUT,
                                     document_type=TRANSFER_DOC_TYPE,
                                     document_id=result.document_id, note=note,
                                     document_date=doc_date)
            await apply_stock_change(session, product_id=pid, warehouse_id=dst.id, delta=new,
                                     movement_type=MovementType.TRANSFER_IN,
                                     document_type=TRANSFER_DOC_TYPE,
                                     document_id=result.document_id, note=note,
                                     document_date=doc_date)
    await session.flush()
    result.moved = len(wanted)

    # --- javob: har tovar bo'yicha hozirgi qoldiq (bekor qilinganlari 0 bilan) ---
    shown = list(wanted) + sorted(pid for pid in deltas if pid not in wanted)
    ext_by_id = dict((await session.execute(
        select(Product.id, Product.external_id).where(Product.id.in_(shown)))).all())
    rows = (await session.execute(
        select(Stock.product_id, Stock.warehouse_id, Stock.quantity)
        .where(Stock.product_id.in_(shown), Stock.warehouse_id.in_([src.id, dst.id])))).all()
    by = {(r[0], r[1]): Decimal(r[2]) for r in rows}
    for pid in shown:
        result.stocks.append({
            "product_id": pid,
            "product_external_id": ext_by_id.get(pid),
            "quantity": str(wanted.get(pid, Decimal("0"))),
            "from_quantity": str(by.get((pid, src.id), Decimal("0"))),
            "to_quantity": str(by.get((pid, dst.id), Decimal("0"))),
        })
    return result


async def upsert_stock_transfers(
    session: AsyncSession,
    items: list[dict],
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
) -> UpsertResult:
    """1C uchun: `STOCK_TRANSFER` — items[] har biri bitta ko'chirish hujjati
    (POST /warehouses/stocks/transfer tanasining o'zi). Xato hujjat butunlay
    o'tkazib yuboriladi, qolganlari bajariladi. Qatorda `quantity: 0` — shu
    tovar hujjatdan olib tashlanadi (qoldiq manbaga qaytadi); hamma qator 0 —
    hujjat butunlay bekor qilinadi (DELETE bilan bir xil natija, qatorlar
    0 bilan «cancelled» izohida qoladi)."""
    result = UpsertResult()
    for doc in items:
        if not isinstance(doc, dict):
            result.errors.append(f"transfer: invalid document: {doc}")
            continue
        tr = await apply_stock_transfer(session, doc, default_company_id)
        result.warnings.extend(tr.warnings)
        if tr.errors:
            result.errors.extend(tr.errors)
            continue
        result.updated += 1
    return result


async def delete_stock_transfers(
    session: AsyncSession,
    items: list[dict],
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
) -> UpsertResult:
    """Ko'chirish hujjatini bekor qilish (DELETE /from-1c, entity_type STOCK_TRANSFER).

    Adashib boshqa omborga o'tkazib yuborilgan hujjat uchun. Item: `document_id`
    majburiy; `product_external_id` (yoki `product_id`) berilsa faqat o'sha
    tovarning qatorlari, berilmasa butun hujjat; `from_/to_warehouse_external_id`
    (yoki `_id`) berilsa hujjat aynan shu omborlar orasida bo'lishi tekshiriladi;
    `reason` (yoki `note`) ixtiyoriy.

    Bazadan hech narsa o'chirilmaydi: TRANSFER_OUT va TRANSFER_IN qatorlariga
    `deleted_at` va izohga «deleted by 1C: sabab» yoziladi, tovar qabul qiluvchi
    ombordan olinib manba omborga QAYTADI. O'chirilgan qator tarix, admin, hisobot
    va PATCH uchun yo'q hisoblanadi; o'sha `document_id` bilan qayta POST/PATCH
    kelsa yangi hujjat yoziladi. Topilmagan yoki allaqachon bekor qilingan hujjat
    `errors[]` ga tushadi (takror DELETE zararsiz). Qabul qiluvchi ombordan tovar
    allaqachon sotilgan bo'lsa, u yerda qoldiq minusga tushishi mumkin — amal
    baribir bajariladi, `warnings[]` da aytiladi.
    """
    result = UpsertResult()
    now = datetime.now()
    prod_ext = {_norm_code(i["product_external_id"]) for i in items
                if isinstance(i, dict) and i.get("product_external_id")}
    prod_map = dict((await session.execute(
        select(Product.external_id, Product.id).where(_in(Product.external_id, prod_ext)))).all()) if prod_ext else {}
    touched: set[tuple[int, int]] = set()

    async def warehouse_id_of(item: dict, key_ext: str, key_id: str) -> tuple[int | None, str | None]:
        """Ixtiyoriy ombor cheki: berilmasa (None, None), topilmasa (None, xato)."""
        ext = _norm_code(item.get(key_ext))
        raw_id = item.get(key_id)
        if ext:
            wid = await session.scalar(select(Warehouse.id).where(
                Warehouse.external_id == ext, Warehouse.deleted_at.is_(None)).limit(1))
            return (wid, None) if wid is not None else (None, f"transfer: warehouse {ext} not found: {item}")
        if raw_id is not None and str(raw_id).isdigit():
            return int(raw_id), None
        return None, None

    for item in items:
        if not isinstance(item, dict):
            result.errors.append(f"transfer: invalid item: {item}")
            continue
        doc = _norm_code(item.get("document_id")) or None
        if not doc:
            result.errors.append(f"transfer: document_id required: {item}")
            continue
        pid = None
        if item.get("product_id") is not None and str(item["product_id"]).isdigit():
            pid = int(item["product_id"])
        elif item.get("product_external_id"):
            pid = prod_map.get(_norm_code(item["product_external_id"]))
            if pid is None:
                result.errors.append(f"transfer: product {item['product_external_id']} not found: {item}")
                continue
        src_id, err = await warehouse_id_of(item, "from_warehouse_external_id", "from_warehouse_id")
        if err:
            result.errors.append(err)
            continue
        dst_id, err = await warehouse_id_of(item, "to_warehouse_external_id", "to_warehouse_id")
        if err:
            result.errors.append(err)
            continue
        q = (select(StockMovement)
             .where(StockMovement.document_type == TRANSFER_DOC_TYPE, StockMovement.document_id == doc,
                    StockMovement.deleted_at.is_(None)))
        if pid is not None:
            q = q.where(StockMovement.product_id == pid)
        rows = (await session.execute(q.order_by(StockMovement.id))).scalars().all()
        if not rows:
            result.errors.append(f"transfer: document_id {doc} not found or already deleted: {item}")
            continue
        # hujjat aytilgan omborlar orasida bo'lishi shart (berilgan bo'lsa)
        out_wids = {r.warehouse_id for r in rows if r.movement_type == MovementType.TRANSFER_OUT}
        in_wids = {r.warehouse_id for r in rows if r.movement_type == MovementType.TRANSFER_IN}
        if (src_id is not None and out_wids and src_id not in out_wids) or \
                (dst_id is not None and in_wids and dst_id not in in_wids):
            result.errors.append(
                f"transfer: document {doc} was between other warehouses, check from/to: {item}")
            continue
        if default_company_id is not None:
            wids = {r.warehouse_id for r in rows}
            wh_company = dict((await session.execute(
                select(Warehouse.id, Warehouse.company_id).where(_in(Warehouse.id, wids)))).all())
            if any(wh_company.get(w) not in (None, default_company_id) for w in wids):
                result.errors.append(f"transfer: warehouse belongs to another company: {item}")
                continue
        reason = _write_off_reason(item)
        for row in rows:
            # OUT qatori manfiy (manbaga qaytadi), IN qatori musbat (qabul qiluvchidan olinadi)
            await _shift_stock(session, row.product_id, row.warehouse_id, -Decimal(row.quantity), now)
            row.deleted_at = now
            row.updated_at = now
            row.note = f"{row.note or ''}; deleted by 1C" + (f": {reason}" if reason else "")
            touched.add((row.product_id, row.warehouse_id))
            result.updated += 1
    if touched:
        await session.flush()
        # Ogohlantirishda 1C kodlari (ichki id emas) — 1C dasturchisi tanisin
        p_ext = dict((await session.execute(
            select(Product.id, Product.external_id).where(_in(Product.id, {k[0] for k in touched})))).all())
        w_ext = dict((await session.execute(
            select(Warehouse.id, Warehouse.external_id).where(_in(Warehouse.id, {k[1] for k in touched})))).all())
        for pid, wid, qty in (await session.execute(
            select(Stock.product_id, Stock.warehouse_id, Stock.quantity)
            .where(tuple_(Stock.product_id, Stock.warehouse_id).in_(list(touched)))
        )).all():
            if Decimal(qty) < 0:
                result.warnings.append(
                    f"transfer: product {p_ext.get(pid) or pid} in warehouse {w_ext.get(wid) or wid} is now "
                    f"{_qty_text(qty)} (below zero) after the transfer was cancelled — the goods were already "
                    f"sold or moved from there")
    return result


# ---------- SALE_CANCEL — 1C sotuvni bekor qiladi (storno) ----------
async def _sale_company_id(session: AsyncSession, sale: Sale) -> int | None:
    """Sotuv qaysi kompaniyaniki: filiali orqali, filialsiz bo'lsa kassiri orqali."""
    if sale.branch_id is not None:
        cid = await session.scalar(select(Branch.company_id).where(Branch.id == sale.branch_id))
        if cid is not None:
            return cid
    if sale.cashier_id is not None:
        return await session.scalar(select(User.company_id).where(User.id == sale.cashier_id))
    return None


def _parse_when(value, name: str = "cancelled_at") -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value).strip().replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        raise LookupError(f"{name} noto'g'ri format: {value!r} (ISO 8601 kutiladi)")


async def upsert_sale_cancels(
    session: AsyncSession,
    items: list[dict],
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
    remove: bool = False,
) -> UpsertResult:
    """1C uchun: `SALE_CANCEL` — items[] har biri bitta sotuv. `remove` — `SALE_DELETE` (`upsert_sale_deletes`):
    o'sha tekshiruvlar, lekin sotuv bekor qilinib «O'chirilgan» deb ham belgilanadi (vaqt kaliti `removed_at`).

    Kalitlar: `external_id` (sotuvning POS raqami, GET sotuvlarda keladi)
    yoki `sale_id`; ixtiyoriy `branch_external_id` (sotuv shu filialniki
    bo'lishi tekshiriladi), `reason`, `cancelled_at`, `onec_document_id`.
    Sotuv o'chirilmaydi: status CANCELLED, qoldiq omborga qaytadi, mijoz
    qarzi yopiladi. Xato sotuv o'tkazib yuboriladi, qolganlari bajariladi.
    O'sha sotuv qayta kelsa — hech narsa o'zgarmaydi (idempotent).
    """
    from apps.sale.services import CANCELLED_BY_1C, SaleCancelError, SaleDeleteError, cancel_sale, delete_sale

    result = UpsertResult()
    for item in items:
        if not isinstance(item, dict):
            result.errors.append(f"sale_cancel: invalid item: {item}")
            continue
        ext = str(item.get("external_id") or item.get("sale_external_id") or "").strip()
        raw_id = item.get("sale_id", item.get("id"))
        label = ext or (f"sale_id={raw_id}" if raw_id is not None else "?")
        try:
            sale = None
            if ext:
                sale = (await session.execute(
                    select(Sale).where(Sale.external_id == ext)
                )).scalar_one_or_none()
            elif raw_id is not None and str(raw_id).strip().isdigit():
                sale = (await session.execute(
                    select(Sale).where(Sale.id == int(str(raw_id).strip()))
                )).scalar_one_or_none()
            else:
                raise LookupError("external_id yoki sale_id kerak")
            if sale is None:
                raise LookupError("topilmadi")

            # Kompaniya qo'riqchisi: token kompaniyasi sotuvnikiga mos kelsin
            if default_company_id is not None:
                sale_cid = await _sale_company_id(session, sale)
                if sale_cid is not None and sale_cid != default_company_id:
                    raise LookupError("sotuv boshqa kompaniyaniki")

            # Filial qo'riqchisi: 1C aytgan filial sotuv filialiga mos kelsin
            if _norm_code(item.get("branch_external_id")) or item.get("branch_id") is not None:
                wanted = await _resolve_branch_id(
                    session, item, None, default_company_id, use_default=False
                )
                if wanted is not None and sale.branch_id != wanted:
                    have = None
                    if sale.branch_id is not None:
                        have = await session.scalar(
                            select(Branch.external_id).where(Branch.id == sale.branch_id))
                    raise LookupError(
                        f"sotuv '{have or sale.branch_id}' filialniki, "
                        f"'{_norm_code(item.get('branch_external_id')) or item.get('branch_id')}' emas"
                    )

            document = str(item.get("onec_document_id")).strip() if item.get("onec_document_id") else None
            if remove:
                # 1C qaytarishi bor sotuvni ham o'chiradi — faol qaytarishlar shu amalning o'zida bekor qilinadi
                snap = await delete_sale(
                    session, sale, deleted_by=CANCELLED_BY_1C, reason=str(item.get("reason") or ""),
                    deleted_at=_parse_when(item.get("removed_at"), "removed_at"), onec_document_id=document,
                    company_id=default_company_id, with_returns=True)
            else:
                snap = await cancel_sale(
                    session,
                    sale,
                    cancelled_by=CANCELLED_BY_1C,
                    reason=str(item.get("reason") or ""),
                    cancelled_at=_parse_when(item.get("cancelled_at")),
                    onec_document_id=document,
                    company_id=default_company_id,
                )
        except (LookupError, SaleCancelError, SaleDeleteError) as e:
            msg = str(e)
            result.errors.append(msg if msg.startswith(label) else f"{label}: {msg}")
            continue
        if not snap["already_deleted" if remove else "already_cancelled"]:
            result.updated += 1
        result.sales.append(snap)
    return result


async def upsert_sale_deletes(
    session: AsyncSession,
    items: list[dict],
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
) -> UpsertResult:
    """1C uchun: `SALE_DELETE` — sotuvni o'chirish (stornodan alohida amal; `apps/sale/services.delete_sale`).

    Kalitlar `SALE_CANCEL` niki bilan bir xil (`external_id` yoki `sale_id`, ixtiyoriy `branch_external_id`,
    `reason`, `onec_document_id`), vaqt — `removed_at`. Sotuv bazada qoladi: bekor qilinadi (hali qilinmagan bo'lsa —
    qoldiq omborga qaytadi) va «O'chirilgan» deb belgilanadi. O'sha sotuv qayta kelsa — hech narsa o'zgarmaydi.
    Qaytarish hujjati bor sotuv ham o'chiriladi (egasining talabi 2026-12-08): faol qaytarishlari shu amalda bekor
    qilinadi (`delete_sale(with_returns=True)`), natijada `cancelled_returns`. `SALE_CANCEL` da bu yo'q — u rad etadi.
    """
    return await upsert_sale_cancels(session, items, default_company_id, default_branch_id, remove=True)


# ---------- RETURN_CANCEL — 1C qaytarishni bekor qiladi (storno) ----------
async def upsert_return_cancels(
    session: AsyncSession,
    items: list[dict],
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
) -> UpsertResult:
    """1C uchun: `RETURN_CANCEL` — items[] har biri bitta qaytarish (adashib qaytarilgan chek).

    Kalitlar: `external_id` (qaytarishning POS raqami, GET qaytarishlarda keladi) yoki `return_id`;
    ixtiyoriy `branch_external_id` (asl sotuv shu filialniki bo'lishi tekshiriladi), `reason`,
    `cancelled_at`, `onec_document_id`. Qaytarish o'chirilmaydi: status CANCELLED, tovar ombordan
    qayta chiqadi, mijoz qarzi tiklanadi, sotuv holati qayta hisoblanadi. Fiskal cheki chiqarilgan
    qaytarish bekor qilinmaydi — errors[]. Xato qaytarish o'tkazib yuboriladi, qolganlari bajariladi.
    O'sha qaytarish qayta kelsa — hech narsa o'zgarmaydi (idempotent).
    """
    from apps.sale.models import SaleReturn
    from apps.sale.services import CANCELLED_BY_1C, ReturnCancelError, cancel_return

    result = UpsertResult()
    for item in items:
        if not isinstance(item, dict):
            result.errors.append(f"return_cancel: invalid item: {item}")
            continue
        ext = str(item.get("external_id") or item.get("return_external_id") or "").strip()
        raw_id = item.get("return_id", item.get("id"))
        label = ext or (f"return_id={raw_id}" if raw_id is not None else "?")
        try:
            sale_return = None
            if ext:
                sale_return = (await session.execute(
                    select(SaleReturn).where(SaleReturn.external_id == ext)
                )).scalar_one_or_none()
            elif raw_id is not None and str(raw_id).strip().isdigit():
                sale_return = (await session.execute(
                    select(SaleReturn).where(SaleReturn.id == int(str(raw_id).strip()))
                )).scalar_one_or_none()
            else:
                raise LookupError("external_id yoki return_id kerak")
            if sale_return is None:
                raise LookupError("topilmadi")
            sale = (await session.execute(select(Sale).where(Sale.id == sale_return.sale_id))).scalar_one_or_none()
            if sale is None:
                raise LookupError("asl sotuv topilmadi")

            # Kompaniya qo'riqchisi: token kompaniyasi sotuvnikiga mos kelsin
            if default_company_id is not None:
                sale_cid = await _sale_company_id(session, sale)
                if sale_cid is not None and sale_cid != default_company_id:
                    raise LookupError("qaytarish boshqa kompaniyaniki")

            # Filial qo'riqchisi: 1C aytgan filial sotuv filialiga mos kelsin
            if _norm_code(item.get("branch_external_id")) or item.get("branch_id") is not None:
                wanted = await _resolve_branch_id(session, item, None, default_company_id, use_default=False)
                if wanted is not None and sale.branch_id != wanted:
                    have = None
                    if sale.branch_id is not None:
                        have = await session.scalar(select(Branch.external_id).where(Branch.id == sale.branch_id))
                    raise LookupError(
                        f"qaytarish '{have or sale.branch_id}' filialniki, "
                        f"'{_norm_code(item.get('branch_external_id')) or item.get('branch_id')}' emas"
                    )

            snap = await cancel_return(
                session,
                sale_return,
                cancelled_by=CANCELLED_BY_1C,
                reason=str(item.get("reason") or ""),
                cancelled_at=_parse_when(item.get("cancelled_at")),
                onec_document_id=(str(item.get("onec_document_id")).strip()
                                  if item.get("onec_document_id") else None),
                company_id=default_company_id,
            )
        except (LookupError, ReturnCancelError) as e:
            msg = str(e)
            result.errors.append(msg if msg.startswith(label) else f"{label}: {msg}")
            continue
        if not snap["already_cancelled"]:
            result.updated += 1
        result.returns.append(snap)
    return result


# ---------- SALE_UPDATE — 1C sotuvni tahrirlaydi (tarix bilan) ----------
_SALE_UPDATE_KEYS = ("customer_id", "customer_external_id", "clear_customer", "sold_at",
                     "discount_amount", "total_amount", "items", "payments", "onec_document_id")


async def upsert_sale_updates(
    session: AsyncSession,
    items: list[dict],
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
) -> UpsertResult:
    """1C uchun: `SALE_UPDATE` — items[] har biri bitta sotuv tahriri.

    Kalitlar: `external_id` (yoki `sale_id`), ixtiyoriy `branch_external_id`
    (qo'riqchi), `revision` (kutilgan joriy versiya), `reason`, va o'zgaradigan
    maydonlar: customer_external_id | clear_customer, sold_at, discount_amount,
    total_amount, items[], payments[], onec_document_id. Faqat yuborilgan
    maydonlar o'zgaradi. Oldingi holat sale_revisions da qoladi. O'zgarish
    bo'lmasa — yozilmaydi (`no_change: true`).
    """
    from fastapi import HTTPException

    from apps.sale.services import SOURCE_1C, SaleUpdateError, update_sale

    result = UpsertResult()
    for item in items:
        if not isinstance(item, dict):
            result.errors.append(f"sale_update: invalid item: {item}")
            continue
        ext = str(item.get("external_id") or item.get("sale_external_id") or "").strip()
        raw_id = item.get("sale_id", item.get("id"))
        label = ext or (f"sale_id={raw_id}" if raw_id is not None else "?")
        try:
            sale = None
            if ext:
                sale = (await session.execute(select(Sale).where(Sale.external_id == ext))).scalar_one_or_none()
            elif raw_id is not None and str(raw_id).strip().isdigit():
                sale = (await session.execute(select(Sale).where(Sale.id == int(str(raw_id).strip())))).scalar_one_or_none()
            else:
                raise LookupError("external_id yoki sale_id kerak")
            if sale is None:
                raise LookupError("topilmadi")
            if default_company_id is not None:
                sale_cid = await _sale_company_id(session, sale)
                if sale_cid is not None and sale_cid != default_company_id:
                    raise LookupError("sotuv boshqa kompaniyaniki")
            if _norm_code(item.get("branch_external_id")) or item.get("branch_id") is not None:
                wanted = await _resolve_branch_id(session, item, None, default_company_id, use_default=False)
                if wanted is not None and sale.branch_id != wanted:
                    have = None
                    if sale.branch_id is not None:
                        have = await session.scalar(select(Branch.external_id).where(Branch.id == sale.branch_id))
                    raise LookupError(
                        f"sotuv '{have or sale.branch_id}' filialniki, "
                        f"'{_norm_code(item.get('branch_external_id')) or item.get('branch_id')}' emas")
            changes = {k: item[k] for k in _SALE_UPDATE_KEYS if k in item}
            if not changes:
                raise LookupError("o'zgaradigan maydon yuborilmadi (customer_external_id, sold_at, discount_amount, total_amount, items, payments)")
            expected = item.get("revision")
            if expected is not None and not str(expected).strip().lstrip("-").isdigit():
                raise LookupError(f"revision butun son bo'lishi kerak: {expected!r}")
            snap = await update_sale(
                session, sale, changes,
                changed_by=SOURCE_1C, source=SOURCE_1C,
                reason=str(item.get("reason") or ""),
                expected_revision=int(expected) if expected is not None else None,
                company_id=default_company_id,
            )
        except (LookupError, SaleUpdateError) as e:
            msg = str(e)
            result.errors.append(msg if msg.startswith(label) else f"{label}: {msg}")
            continue
        except HTTPException as e:
            msg = e.detail if isinstance(e.detail, str) else str(e.detail)
            result.errors.append(f"{label}: {msg}")
            continue
        if not snap["no_change"]:
            result.updated += 1
        result.sales.append(snap)
    return result


# ---------- SALE — 1C dan sotuv importi (tarixiy ko'chirish) ----------
def _pick(item: dict, *keys):
    """Qiymati None bo'lmagan birinchi kalit — aliaslar uchun (`total`/`total_amount`)."""
    for key in keys:
        if item.get(key) is not None:
            return item[key]
    return None


def _parse_sold_at(value):
    """`sold_at` ni ISO 8601 dan o'qiydi (xato — aniq xabar bilan)."""
    if value in (None, ""):
        return None
    try:
        return _parse_when(value)
    except LookupError:
        raise LookupError(f"sold_at noto'g'ri format: {value!r} (ISO 8601 kutiladi)")


async def _sale_item_rows(session: AsyncSession, item: dict) -> list:
    """1C `items[]` → SaleItemCreate ro'yxati (product_external_id → id)."""
    from apps.sale.schemas import SaleItemCreate

    rows = item.get("items") or []
    if not isinstance(rows, list) or not rows:
        raise LookupError("items[] bo'sh — kamida bitta qator kerak")
    built = []
    for row in rows:
        if not isinstance(row, dict):
            raise LookupError(f"items[] elementi noto'g'ri: {row}")
        product_id = await _resolve_product_id(session, row)
        if product_id is None:
            raise LookupError(
                f"tovar topilmadi: {_norm_code(row.get('product_external_id')) or row.get('product_id')}"
            )
        quantity = _dec_or_none(row.get("quantity"))
        if quantity is None or quantity <= 0:
            raise LookupError(f"quantity musbat bo'lishi kerak: {row.get('quantity')!r}")
        price = _money_or_none(row.get("price"))
        if price is None or price < 0:
            raise LookupError(f"price 0 yoki musbat bo'lishi kerak: {row.get('price')!r}")
        amount = _money_or_none(row.get("amount"))
        if amount is None:
            amount = quantity * price
        built.append(SaleItemCreate(
            product_id=product_id,
            quantity=quantity,
            price=price,
            discount=_money_or_none(row.get("discount")) or Decimal("0"),
            amount=amount,
            promotion_id=row.get("promotion_id"),
            promotion_name=row.get("promotion_name"),
            promo_discount=_money_or_none(row.get("promo_discount")) or Decimal("0"),
        ))
    return built


async def _sale_payment_rows(session: AsyncSession, item: dict) -> list:
    """1C `payments[]` → PaymentCreate ro'yxati (cashbox_external_id → id)."""
    from apps.sale.schemas import PaymentCreate

    rows = item.get("payments") or []
    if not isinstance(rows, list):
        raise LookupError(f"payments[] ro'yxat bo'lishi kerak: {rows!r}")
    built = []
    for row in rows:
        if not isinstance(row, dict):
            raise LookupError(f"payments[] elementi noto'g'ri: {row}")
        raw_type = row.get("payment_type")
        try:
            payment_type = PaymentType(str(raw_type).strip().upper())
        except ValueError:
            raise LookupError(
                f"payment_type noto'g'ri: {raw_type!r} (CASH/CARD/TRANSFER/BONUS/DEBT/OTHER)"
            )
        amount = _money_or_none(row.get("amount"))
        if amount is None or amount <= 0:
            raise LookupError(f"to'lov summasi musbat bo'lishi kerak: {row.get('amount')!r}")
        cashbox_id = None
        if row.get("cashbox_id") is not None:
            cashbox_id = int(row["cashbox_id"])
        elif _norm_code(row.get("cashbox_external_id")):
            cashbox = await _get_by_external_id(session, Cashbox, row["cashbox_external_id"])
            if cashbox is None:
                raise LookupError(f"kassa topilmadi: {_norm_code(row.get('cashbox_external_id'))}")
            cashbox_id = cashbox.id
        built.append(PaymentCreate(payment_type=payment_type, amount=amount, cashbox_id=cashbox_id))
    return built


async def _resolve_cashier_id(session: AsyncSession, item: dict) -> int | None:
    """1C `cashier_1c_id` (users.user_1c_id — «1C ID») yoki `cashier_id` → user id.

    Berilmasa — `None` (kassir biriktirilmaydi; eski xatti-harakat o'zgarmaydi).
    Aniq berilib topilmasa — `LookupError` (sotuv rad etiladi, sabab javobda):
    jimgina bo'sh qoldirish hisobotda «kim sotgan» yo'qolishiga olib kelardi.
    """
    raw = item.get("cashier_1c_id")
    if raw is not None and str(raw).strip() != "":
        try:
            code = int(str(raw).strip())
        except ValueError:
            raise LookupError(f"cashier_1c_id noto'g'ri: {raw!r} (butun son kutiladi)")
        user = (await session.execute(
            select(User).where(User.user_1c_id == code).order_by(User.id)
        )).scalars().first()
        if user is None:
            raise LookupError(f"kassir topilmadi: 1C ID {code}")
        return user.id
    if item.get("cashier_id") is not None:
        cid = int(item["cashier_id"])
        user = await session.get(User, cid)
        if user is None:
            raise LookupError(f"kassir topilmadi: id {cid}")
        return user.id
    return None


async def upsert_sales(
    session: AsyncSession,
    items: list[dict],
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
    *,
    apply_stock: bool = False,
) -> UpsertResult:
    """1C uchun: `SALE` — items[] har biri bitta sotuv (tarixiy import).

    Kalitlar: `external_id` (majburiy, ≤100 — idempotentlik kaliti; takror
    kelsa o'tkazib yuboriladi), `branch_external_id`/`branch_id`,
    `cashbox_external_id`/`cashbox_id`, `warehouse_external_id`/`warehouse_id`
    (`apply_stock=true` da majburiy), `customer_external_id`/`customer_id`,
    `cashier_1c_id`/`cashier_id` (kassirni biriktirish: foydalanuvchining
    «1C ID» si yoki ichki id; berilmasa kassir bo'sh qoladi, topilmasa sotuv
    rad etiladi),
    `sold_at` (ISO 8601), `total_amount`/`total`, `discount_amount`/`discount`,
    `items[]` (product_external_id, quantity, price, discount?, amount?),
    `payments[]` (payment_type, amount, cashbox_external_id?), `marking_codes[]`,
    ixtiyoriy `promo_discount`, `cash_received`, `change_amount`.

    `apply_stock` so'rov darajasida (1C o'zi boshqaradi):
    - `false` (standart) — sotuv faqat tarix uchun, qoldiqqa TEGILMAYDI
      (1C qoldiqni alohida STOCK bilan yuboradi — ikki marta hisoblanmaydi);
    - `true` — qoldiq shu sotuvlar bilan kamayadi, SALE harakati yoziladi.

    Import qilingan sotuv 1C navbatiga qo'yilmaydi va `synced_to_1c=true`
    bo'ladi (1C'da allaqachon bor); fiskal chek kutilmaydi. Har sotuv
    SAVEPOINT ichida yoziladi — bittasi xato bo'lsa qolganlari saqlanadi.
    """
    from fastapi import HTTPException
    from pydantic import ValidationError
    from sqlalchemy.exc import IntegrityError

    from apps.sale.schemas import SaleCreate
    from apps.sale.services import create_sale_idempotent

    result = UpsertResult()
    for item in items:
        if not isinstance(item, dict):
            result.errors.append(f"sale: invalid item: {item}")
            continue
        ext = _norm_code(item.get("external_id"))
        label = ext or "?"
        if not ext:
            result.errors.append(f"{label}: external_id majburiy")
            continue
        if len(ext) > 100:
            result.errors.append(f"{label}: external_id 100 belgidan oshmasin")
            continue
        existing = await _get_by_external_id(session, Sale, ext)
        if existing is not None:
            result.sales.append({"external_id": ext, "sale_id": existing.id, "duplicate": True})
            continue
        try:
            async with session.begin_nested():
                branch_id = await _resolve_branch_id(
                    session, item, default_branch_id, default_company_id, use_default=True
                )
                warehouse_id = await _resolve_warehouse_id(session, item)
                if _norm_code(item.get("warehouse_external_id")) or item.get("warehouse_id") is not None:
                    if warehouse_id is None:
                        raise LookupError(
                            f"ombor topilmadi: {_norm_code(item.get('warehouse_external_id')) or item.get('warehouse_id')}"
                        )
                elif apply_stock:
                    raise LookupError("warehouse_external_id kerak (apply_stock=true)")

                cashbox_id = None
                if item.get("cashbox_id") is not None:
                    cashbox_id = int(item["cashbox_id"])
                elif _norm_code(item.get("cashbox_external_id")):
                    cashbox = await _get_by_external_id(session, Cashbox, item["cashbox_external_id"])
                    if cashbox is None:
                        raise LookupError(f"kassa topilmadi: {_norm_code(item.get('cashbox_external_id'))}")
                    cashbox_id = cashbox.id

                customer_id = None
                if _norm_code(item.get("customer_external_id")):
                    customer = await _get_by_external_id(session, Customer, item["customer_external_id"])
                    if customer is None:
                        raise LookupError(f"mijoz topilmadi: {_norm_code(item.get('customer_external_id'))}")
                    customer_id = customer.id
                elif item.get("customer_id") is not None:
                    customer_id = int(item["customer_id"])

                cashier_id = await _resolve_cashier_id(session, item)

                sale_items = await _sale_item_rows(session, item)
                payments = await _sale_payment_rows(session, item)

                discount_amount = _money_or_none(_pick(item, "discount_amount", "discount")) or Decimal("0")
                total_amount = _money_or_none(_pick(item, "total_amount", "total"))
                if total_amount is None:
                    total_amount = sum((row.amount for row in sale_items), Decimal("0")) - discount_amount

                marking = item.get("marking_codes")
                if marking is not None and not isinstance(marking, list):
                    raise LookupError("marking_codes[] ro'yxat bo'lishi kerak")

                data = SaleCreate(
                    external_id=ext,
                    branch_id=branch_id,
                    warehouse_id=warehouse_id,
                    cashbox_id=cashbox_id,
                    customer_id=customer_id,
                    total_amount=total_amount,
                    discount_amount=discount_amount,
                    promo_discount=_money_or_none(item.get("promo_discount")) or Decimal("0"),
                    sold_at=_parse_sold_at(item.get("sold_at")),
                    station_id=int(item["station_id"]) if item.get("station_id") is not None else None,
                    cash_received=_money_or_none(item.get("cash_received")) or Decimal("0"),
                    change_amount=_money_or_none(item.get("change_amount")) or Decimal("0"),
                    items=sale_items,
                    payments=payments,
                    marking_codes=[str(code) for code in marking] if marking else [],
                )
                sale, created = await create_sale_idempotent(
                    session,
                    data,
                    cashier_id,
                    default_company_id,
                    branch_id,
                    apply_stock=apply_stock,
                    enqueue_sync=False,
                    require_fiscal=False,
                    emit_negative_event=False,
                    origin="1C",
                )
        except ValidationError as e:
            parts = []
            for err in e.errors()[:3]:
                loc = ".".join(str(x) for x in (err.get("loc") or ())) or "payload"
                parts.append(f"{loc}: {err.get('msg')}")
            result.errors.append(f"{label}: " + "; ".join(parts))
            continue
        except (LookupError, ValueError) as e:
            msg = str(e)
            result.errors.append(msg if msg.startswith(label) else f"{label}: {msg}")
            continue
        except HTTPException as e:
            msg = e.detail if isinstance(e.detail, str) else str(e.detail)
            result.errors.append(f"{label}: {msg}")
            continue
        except IntegrityError as e:
            # Poyga: ayni external_id parallel so'rovda yozilgan bo'lishi mumkin
            existing = await _get_by_external_id(session, Sale, ext)
            if existing is not None:
                result.sales.append({"external_id": ext, "sale_id": existing.id, "duplicate": True})
            else:
                result.errors.append(
                    f"{label}: bazaga yozilmadi: {str(getattr(e, 'orig', e))[:200]}"
                )
            continue
        if created:
            result.created += 1
            result.sales.append({
                "external_id": ext,
                "sale_id": sale.id,
                "created": True,
                "apply_stock": apply_stock,
                "total_amount": float(sale.total_amount),
                "cashier_id": sale.cashier_id,
            })
        else:
            # poyga holati: ayni external_id parallel so'rovda yozilgan
            result.sales.append({"external_id": ext, "sale_id": sale.id, "duplicate": True})
    return result


SHELF_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _parse_shelf_date(raw) -> tuple[bool, Optional[date]]:
    """(ok, sana). ISO 'YYYY-MM-DD' yoki to'liq 'YYYY-MM-DDTHH:MM:SS' (vaqt
    tashlanadi — 1C shunday yuboradi). Bo'sh/null — o'chirish (None);
    noto'g'ri format — ok=False."""
    if raw in (None, ""):
        return True, None
    s = str(raw).strip()
    if SHELF_DATE_RE.match(s):
        try:
            return True, date.fromisoformat(s)
        except ValueError:
            return False, None
    try:
        return True, datetime.fromisoformat(s.replace("Z", "+00:00")).date()
    except ValueError:
        return False, None


async def upsert_shelf_life(
    session: AsyncSession,
    items: list[dict],
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
) -> UpsertResult:
    """1C uchun: `SHELF_LIFE` — tovarning ishlab chiqarilgan sanasi
    (`production_date`) va yaroqlilik tugash sanasi (`end_date`), ISO
    'YYYY-MM-DD'. «Muddati tugayotganlar» ro'yxati end_date'dan hisoblanadi.

    Narx kabi darajalar: `branch_external_id`/`branch_id` — filial qatori
    (`branch_id: 0` — kompaniya, yo'q — token filiali). Kalitlar:
    `product_external_id` yoki `product_id`; sanalardan kamida bittasi
    (bo'sh/`null` — o'sha sana o'chiriladi; ikkalasi ham bo'sh — qator
    o'chiriladi). Tovar `updated_at` tegadi: kassa keyingi delta sinxronida
    oladi, MXManager'ga `changed` boradi.
    """
    result = UpsertResult()
    now = datetime.now()

    # --- product va branch xaritalari (2-3 SELECT) ---
    ext_needed = {_norm_code(i["product_external_id"]) for i in items if i.get("product_external_id")}
    prod_ext_map = {r[0]: (r[1], r[2]) for r in (await session.execute(
        select(Product.external_id, Product.id, Product.company_id)
        .where(_in(Product.external_id, ext_needed))
    )).all()} if ext_needed else {}
    direct_ids = {int(i["product_id"]) for i in items
                  if i.get("product_id") is not None and str(i["product_id"]).isdigit()}
    valid_direct = dict((await session.execute(
        select(Product.id, Product.company_id).where(_in(Product.id, direct_ids)))).all()
    ) if direct_ids else {}
    branch_req = {int(i["branch_id"]) for i in items
                  if i.get("branch_id") not in (None, 0, "0") and str(i["branch_id"]).isdigit()}
    branch_map = dict((await session.execute(
        select(Branch.id, Branch.company_id).where(_in(Branch.id, branch_req)))).all()
    ) if branch_req else {}
    ext_req = {_norm_code(i.get("branch_external_id")) for i in items if i.get("branch_external_id")}
    ext_query = select(Branch.external_id, Branch.id, Branch.company_id).where(
        _in(Branch.external_id, ext_req))
    if default_company_id is not None:
        ext_query = ext_query.where(Branch.company_id == default_company_id)
    branch_ext_map = {r[0]: (r[1], r[2]) for r in (await session.execute(ext_query)).all()
                      } if ext_req else {}

    # --- validatsiya ---
    rows: list[tuple[int, int | None, int | None, Optional[date], Optional[date]]] = []
    for item in items:
        if not isinstance(item, dict):
            result.errors.append(f"shelf_life: invalid item: {item}")
            continue
        pid, pcomp = None, None
        if item.get("product_id") is not None and str(item["product_id"]).isdigit():
            direct = int(item["product_id"])
            if direct in valid_direct:
                pid, pcomp = direct, valid_direct[direct]
        elif item.get("product_external_id"):
            found = prod_ext_map.get(_norm_code(item["product_external_id"]))
            if found:
                pid, pcomp = found
        label = item.get("product_external_id") or item.get("product_id")
        if pid is None:
            result.errors.append(f"shelf_life: product {label} not found")
            continue
        if default_company_id is not None and pcomp not in (None, default_company_id):
            result.errors.append(f"shelf_life (product {label}): product belongs to another company")
            continue
        raw_b = item.get("branch_id")
        raw_ext = _norm_code(item.get("branch_external_id"))
        if raw_ext:
            found = branch_ext_map.get(raw_ext)
            if found is None:
                result.errors.append(
                    f"shelf_life (product {label}): branch_external_id {raw_ext} not found in this company")
                continue
            bid, bcomp = found
            if raw_b not in (None, 0, "0") and str(raw_b).isdigit() and int(raw_b) != bid:
                result.errors.append(
                    f"shelf_life (product {label}): branch_external_id {raw_ext} and branch_id {raw_b} "
                    f"point to different branches")
                continue
            comp = bcomp if bcomp is not None else default_company_id
        elif raw_b in (0, "0"):
            bid, comp = None, default_company_id
        elif raw_b is None:
            bid, comp = default_branch_id, default_company_id
        else:
            if not str(raw_b).isdigit() or int(raw_b) not in branch_map:
                result.errors.append(f"shelf_life (product {label}): branch_id {raw_b} not found in branches")
                continue
            bid = int(raw_b)
            bcomp = branch_map[bid]
            if default_company_id is not None and bcomp is not None and bcomp != default_company_id:
                result.errors.append(f"shelf_life (product {label}): branch_id {raw_b} belongs to another company")
                continue
            comp = bcomp if bcomp is not None else default_company_id
        if "production_date" not in item and "end_date" not in item:
            result.errors.append(f"shelf_life (product {label}): production_date or end_date required: {item}")
            continue
        ok_p, prod = _parse_shelf_date(item.get("production_date"))
        ok_e, end = _parse_shelf_date(item.get("end_date"))
        bad = "production_date" if not ok_p else ("end_date" if not ok_e else None)
        if bad:
            result.errors.append(f"shelf_life (product {label}): {bad} noto'g'ri: {item.get(bad)!r}")
            continue
        rows.append((pid, bid, comp, prod, end))
    if not rows:
        return result

    # --- mavjud qatorlar (bitta SELECT) ---
    pids = {r[0] for r in rows}
    existing: dict[tuple, ProductExpiry] = {}
    for e in (await session.execute(
            select(ProductExpiry).where(_in(ProductExpiry.product_id, pids)))).scalars().all():
        key = (e.product_id, e.branch_id, e.company_id if e.branch_id is None else None)
        existing[key] = e
    for pid, bid, comp, prod, end in rows:
        key = (pid, bid, comp if bid is None else None)
        row = existing.get(key)
        if prod is None and end is None:
            if row is not None:
                await session.delete(row)
            result.updated += 1
            await session.execute(sa_update(Product).where(Product.id == pid).values(updated_at=now))
            continue
        if row is not None:
            row.production_date = prod
            row.end_date = end
            row.updated_at = now
        else:
            new_row = ProductExpiry(product_id=pid, branch_id=bid, company_id=comp,
                                    production_date=prod, end_date=end)
            session.add(new_row)
            existing[key] = new_row  # bir so'rovda takrorlansa — ikkinchisi shu qatorni yangilaydi
        result.updated += 1
        await session.execute(sa_update(Product).where(Product.id == pid).values(updated_at=now))
    return result


SUPPLIER_PAYMENT_OFF = ("supplier_payment: works only in the hybrid mode — in the mode «1C boshqaradi» the supplier "
                        "balance comes with the CUSTOMER `balance`; nothing written")


def _payment_document(item: dict) -> str | None:
    return _norm_code(item.get("external_id") or item.get("document_id")) or None


async def upsert_supplier_payments(
    session: AsyncSession,
    items: list[dict],
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
) -> UpsertResult:
    """Ta'minotchi bilan pul hujjati (POST / PATCH /from-1c, entity_type SUPPLIER_PAYMENT) — faqat gibrid rejim.

    Item: `external_id` (hujjat raqami; `document_id` ham), `supplier_external_id`, `amount` (0 emas), ixtiyoriy
    `currency` (standart UZS), `paid_at` (yoki `document_date`), `comment`. `amount` MUSBAT — kompaniya ta'minotchiga
    to'ladi (qarz kamayadi); MANFIY — teskari yo'nalish: ta'minotchi pul qaytardi yoki boshlang'ich qarz (qarz oshadi).
    Hujjat raqami bo'yicha idempotent (`supplier_docs.settle`): qayta kelsa faqat FARQ yoziladi — pul ikki marta
    hisoblanmaydi; dasturning o'zi yuborgan to'lov (`SP-<id>`) 1C dan shu raqam bilan qaytib kelsa ham takror yozilmaydi.
    Ta'minotchi topilmasa — xato, hujjat yozilmaydi.
    """
    result = UpsertResult()
    if not await _lots_on(session):
        result.errors.extend(f"{SUPPLIER_PAYMENT_OFF}: {item}" for item in items)
        return result
    parsed: dict[str, tuple[dict, str, Decimal, str, datetime | None, str | None]] = {}
    for item in items:
        doc, code = _payment_document(item), _norm_code(item.get("supplier_external_id")) or None
        if not doc or not code:
            result.errors.append(f"supplier_payment: external_id and supplier_external_id required: {item}")
            continue
        try:
            amount = _money_or_none(item.get("amount"))
        except ValueError:
            amount = None
        if not amount:
            result.errors.append(f"supplier_payment: invalid amount: {item.get('amount')!r} — a number other than 0 "
                                 f"is expected: {item}")
            continue
        try:
            currency = price_currency.parse_code(item.get("currency"))
        except price_currency.PriceCurrencyError:
            result.errors.append(f"supplier_payment: invalid currency: {item.get('currency')!r} — a currency code "
                                 f"like UZS, USD, EUR is expected: {item}")
            continue
        raw_date = item.get("paid_at") or item.get("document_date")
        when, problem = _parse_document_date(raw_date)
        if problem:
            result.errors.append(f"supplier_payment: invalid document_date: {raw_date!r} — YYYY-MM-DD or "
                                 f"YYYY-MM-DDTHH:MM:SS, not in the future, is expected: {item}")
            continue
        if doc in parsed:
            result.updated += 1                 # takror raqam — oxirgisi qoladi
        parsed[doc] = (item, code, amount, currency, when, str(item.get("comment") or "").strip()[:500] or None)
    found = await supplier_docs.suppliers(session, {row[1] for row in parsed.values()}, default_company_id)
    rows = await supplier_docs.find(session, supplier_docs.PAYMENT, parsed)
    for doc in sorted(parsed):
        item, code, amount, currency, when, comment = parsed[doc]
        supplier = found.get(code)
        if supplier is None:
            result.errors.append(f"supplier_payment: supplier {code} not found — send it as a CUSTOMER first; "
                                 f"document {doc} was not written: {item}")
            continue
        if supplier_docs.mark_supplier(supplier):
            result.warnings.append(f"customer {code}: marked as a supplier — it is the supplier of document {doc}")
        row = rows.get(doc)
        if row is None:
            result.created += 1
        else:
            result.updated += 1
        await supplier_docs.settle(session, row, kind=supplier_docs.PAYMENT, document_id=doc, supplier=supplier,
                                   amount=-amount, currency=currency, total=amount, comment=comment,
                                   document_date=when, company_id=default_company_id)
    return result


async def delete_supplier_payments(
    session: AsyncSession,
    items: list[dict],
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
) -> UpsertResult:
    """Ta'minotchi to'lovini bekor qilish (DELETE /from-1c, entity_type SUPPLIER_PAYMENT): item'da `external_id`
    (yoki `document_id`). To'lovning balansga ta'siri qaytariladi, qator tarixda qoladi (`deleted_at`). Topilmagan /
    allaqachon bekor qilingan — `errors[]` (takror DELETE zararsiz)."""
    result = UpsertResult()
    docs = [doc for doc in (_payment_document(item) for item in items) if doc]
    rows = await supplier_docs.find(session, supplier_docs.PAYMENT, docs)
    for item in items:
        doc = _payment_document(item)
        if not doc:
            result.errors.append(f"supplier_payment: external_id required: {item}")
            continue
        row = rows.get(doc)
        if row is None or row.deleted_at is not None:
            result.errors.append(f"supplier_payment: document_id {doc} not found or already deleted: {item}")
            continue
        await supplier_docs.cancel(session, row, company_id=default_company_id)
        result.updated += 1
    return result


from apps.sync.no_barcode import push_no_barcode  # noqa: E402  (navbat: bazaga yozilmaydi)
# Nasiya savdo 1C handlerlari (apps/nasiya/sync.py) — pastda ro'yxatga qo'shiladi
from apps.nasiya.sync import upsert_credit_tariffs as _upsert_credit_tariffs  # noqa: E402
from apps.nasiya.sync import upsert_installments as _upsert_installments  # noqa: E402
from apps.nasiya.sync import upsert_product_tags as _upsert_product_tags  # noqa: E402

async def _break_bundles(session: AsyncSession, items: list[dict], default_company_id: int | None = None,
                         default_branch_id: int | None = None) -> UpsertResult:
    from apps.product import bundles as product_bundles
    return await product_bundles.break_bundles(session, items, default_company_id, default_branch_id)


UPSERT_HANDLERS = {
    "BRANCH": upsert_branches,
    "CATEGORY": upsert_categories,
    "BRAND": upsert_brands,
    "PRODUCT": upsert_products,
    "PRICE": upsert_prices,
    "SHELF_LIFE": upsert_shelf_life,
    "WAREHOUSE": upsert_warehouses,
    "CASHBOX": upsert_cashboxes,
    "CURRENCY_RATE": upsert_currency_rates,
    "STOCK": upsert_stocks,
    "STOCK_TRANSFER": upsert_stock_transfers,
    "WRITE_OFF": upsert_write_offs,
    "SUPPLIER_RETURN": upsert_supplier_returns,
    # Ta'minotchi bilan pul hujjati (gibrid rejim) — hujjat raqami bo'yicha idempotent
    "SUPPLIER_PAYMENT": upsert_supplier_payments,
    "INVENTORY_AUDIT": upsert_inventory_audits,
    "SALE": upsert_sales,
    "SALE_CANCEL": upsert_sale_cancels,
    "SALE_DELETE": upsert_sale_deletes,
    "RETURN_CANCEL": upsert_return_cancels,
    "SALE_UPDATE": upsert_sale_updates,
    "CUSTOMER": upsert_customers,
    "PROMOTION": upsert_promotions,
    "NO_BARCODE": push_no_barcode,
    # To'plamni sochib yuborish (apps/product/bundles.py) — hujjat raqami bo'yicha idempotent
    "BUNDLE_BREAK": _break_bundles,
    # Nasiya savdo: kredit tariflari va nasiya shartnomalari (apps/nasiya/sync.py)
    "CREDIT_TARIFF": _upsert_credit_tariffs,
    "INSTALLMENT": _upsert_installments,
    # Nasiya tovar tamg'alari: tovar + kod + ixtiyoriy doc_id
    "PRODUCT_TAG": _upsert_product_tags,
}


async def apply_from_1c(
    session: AsyncSession,
    entity_type: str,
    items: list[dict[str, Any]],
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
    apply_stock: bool = False,
    documents: list[dict] | None = None,
) -> UpsertResult:
    entity = entity_type.upper()
    handler = UPSERT_HANDLERS.get(entity)
    if handler is None:
        raise ValueError(
            f"Unknown entity_type '{entity_type}'. "
            f"Supported: {', '.join(sorted(UPSERT_HANDLERS))}"
        )
    if documents and entity not in ("STOCK", "SUPPLIER_RETURN"):
        raise ValueError("document / documents is supported only for STOCK and SUPPLIER_RETURN")
    if entity == "SALE":
        # `apply_stock` — faqat SALE importida: qoldiqqa ta'sirni 1C o'zi boshqaradi
        return await handler(session, items, default_company_id, default_branch_id,
                             apply_stock=apply_stock)
    if entity in ("STOCK", "SUPPLIER_RETURN"):
        return await handler(session, items, default_company_id, default_branch_id, documents=documents)
    return await handler(session, items, default_company_id, default_branch_id)
