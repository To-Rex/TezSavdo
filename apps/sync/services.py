"""1C -> PostgreSQL upsert xizmatlari (TZ 13-bo'lim).

Har bir yozuv external_id bo'yicha upsert qilinadi — 1C qayta yuborsa
dublikat yaratilmaydi.
"""

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    Integer,
    Numeric,
    String,
    and_,
    cast,
    column,
    func,
    insert as sa_insert,
    select,
    tuple_,
    update as sa_update,
    values as sa_values,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from apps.branch.models import Branch
from apps.company.models import Company
from apps.customer.models import Customer, CustomerBalance
from apps.product.models import ScaleSlot, Brand, Category, Price, Product, ProductBarcode
from apps.product.routes import BARCODE_CACHE_PREFIX
from apps.promotion.models import DiscountType, Promotion
from apps.sale.models import Cashbox, Sale
from apps.user.models import User
from apps.warehouse.models import MovementType, Stock, StockMovement, Warehouse
from apps.warehouse.services import apply_stock_change
from config.redis import cache_delete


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
        select(ProductBarcode.barcode).where(ProductBarcode.product_id.in_(product_ids))
    )
    keys = [f"{BARCODE_CACHE_PREFIX}{row[0]}" for row in result.all()]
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


def _dec_or_none(value):
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except Exception:
        raise ValueError(f"invalid number: {value}")


class UpsertResult:
    def __init__(self):
        self.created = 0
        self.updated = 0
        self.errors: list[str] = []
        # SALE_CANCEL: har sotuv bo'yicha natija (qaytgan qoldiq, to'lovlar, qarz)
        self.sales: list[dict] = []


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
        key = str(external_id)
        if key in valid:
            dup_updates += 1  # bitta paketda takror external_id — oxirgisi g'olib
        valid[key] = {"item": item, "vat": vat}
    result.updated += dup_updates
    if not valid:
        return result

    # --- kategoriya/brend bog'lash (2 ta SELECT) ---
    cat_ext = {_norm_code(v["item"]["category_external_id"]) for v in valid.values()
               if v["item"].get("category_external_id")}
    brand_ext = {_norm_code(v["item"]["brand_external_id"]) for v in valid.values()
                 if v["item"].get("brand_external_id")}
    cat_map = dict((await session.execute(
        select(Category.external_id, Category.id).where(Category.external_id.in_(cat_ext))
    )).all()) if cat_ext else {}
    brand_map = dict((await session.execute(
        select(Brand.external_id, Brand.id).where(Brand.external_id.in_(brand_ext))
    )).all()) if brand_ext else {}

    # --- mavjud/yangi ajratish (1 SELECT) ---
    existing_map = dict((await session.execute(
        select(Product.external_id, Product.id).where(Product.external_id.in_(list(valid)))
    )).all())

    insert_rows, update_rows = [], []
    for ext, v in valid.items():
        item = v["item"]
        cat_id = cat_map.get(_norm_code(item.get("category_external_id"))) if item.get("category_external_id") else None
        brand_id = brand_map.get(_norm_code(item.get("brand_external_id"))) if item.get("brand_external_id") else None
        if ext in existing_map:
            update_rows.append((
                ext, str(item["name"]),
                item.get("unit"), v["vat"], item.get("sku"),
                item.get("mxik_code"), item.get("gtin"),
                item.get("is_marked"), item.get("is_weighted"), item.get("is_active"),
                cat_id, brand_id,
            ))
        else:
            insert_rows.append({
                "external_id": ext, "name": str(item["name"]),
                "unit": item.get("unit") or "dona",
                "vat_rate": v["vat"] if v["vat"] is not None else Decimal("0"),
                "sku": item.get("sku"), "mxik_code": item.get("mxik_code"),
                "gtin": item.get("gtin"),
                "is_marked": bool(item.get("is_marked") or False),
                "is_weighted": bool(item.get("is_weighted") or False),
                "is_active": True if item.get("is_active") is None else bool(item["is_active"]),
                "category_id": cat_id, "brand_id": brand_id,
                "company_id": None,  # umumiy spravochnik
                "created_at": now, "updated_at": now, "deleted_at": None,
            })

    product_ids: dict[str, int] = dict(existing_map)
    if insert_rows:
        stmt = pg_insert(Product).values(insert_rows)
        stmt = stmt.on_conflict_do_update(
            index_elements=[Product.external_id],
            set_={"name": stmt.excluded.name, "updated_at": now, "deleted_at": None},
        ).returning(Product.external_id, Product.id)
        for ext, pid in (await session.execute(stmt)).all():
            product_ids[ext] = pid
        result.created += len(insert_rows)

    if update_rows:
        v = sa_values(
            column("external_id", String), column("name", String), column("unit", String),
            column("vat_rate", Numeric), column("sku", String), column("mxik_code", String),
            column("gtin", String), column("is_marked", Boolean), column("is_weighted", Boolean),
            column("is_active", Boolean), column("category_id", Integer),
            column("brand_id", Integer),
            name="v",
        ).data(update_rows)
        await session.execute(
            sa_update(Product)
            .where(Product.external_id == v.c.external_id)
            .values(
                name=v.c.name,
                unit=func.coalesce(cast(v.c.unit, String), Product.unit),
                vat_rate=func.coalesce(cast(v.c.vat_rate, Numeric), Product.vat_rate),
                sku=func.coalesce(cast(v.c.sku, String), Product.sku),
                mxik_code=func.coalesce(cast(v.c.mxik_code, String), Product.mxik_code),
                gtin=func.coalesce(cast(v.c.gtin, String), Product.gtin),
                is_marked=func.coalesce(cast(v.c.is_marked, Boolean), Product.is_marked),
                is_weighted=func.coalesce(cast(v.c.is_weighted, Boolean), Product.is_weighted),
                is_active=func.coalesce(cast(v.c.is_active, Boolean), Product.is_active),
                category_id=func.coalesce(cast(v.c.category_id, Integer), Product.category_id),
                brand_id=func.coalesce(cast(v.c.brand_id, Integer), Product.brand_id),
                updated_at=now,
                deleted_at=None,
            )
        )
        result.updated += len(update_rows)

    # --- shtrix-kodlar (1 SELECT + 1 INSERT) ---
    barcode_owner: dict[str, int] = {}
    barcode_rows = []
    for ext, v in valid.items():
        pid = product_ids.get(ext)
        if pid is None:
            continue
        for raw in v["item"].get("barcodes") or []:
            code = _norm_code(raw)
            if not code:
                continue
            if code in barcode_owner:
                if barcode_owner[code] != pid:
                    result.errors.append(
                        f"barcode {code} belongs to another product (id={barcode_owner[code]})")
                continue
            barcode_owner[code] = pid
            barcode_rows.append({"product_id": pid, "barcode": code, "created_at": now})
    if barcode_rows:
        codes = [r["barcode"] for r in barcode_rows]
        existing_bc = dict((await session.execute(
            select(ProductBarcode.barcode, ProductBarcode.product_id)
            .where(ProductBarcode.barcode.in_(codes))
        )).all())
        to_insert = []
        for r in barcode_rows:
            owner = existing_bc.get(r["barcode"])
            if owner is None:
                to_insert.append(r)
            elif owner != r["product_id"]:
                result.errors.append(
                    f"barcode {r['barcode']} belongs to another product (id={owner})")
        if to_insert:
            await session.execute(
                pg_insert(ProductBarcode).values(to_insert)
                .on_conflict_do_nothing(index_elements=[ProductBarcode.barcode])
            )

    await _invalidate_barcode_cache(session, set(product_ids.values()))
    return result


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
        select(ScaleSlot).where(ScaleSlot.company_id.in_(companies), ScaleSlot.deleted_at.is_(None))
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
            result.errors.append(
                f"scale_plu {plu} is already used by product {holder.product_id} in this company")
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
            sa_update(Product).where(Product.id.in_(pids)).values(updated_at=now))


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
        .where(Product.external_id.in_(ext_needed))
    )).all()} if ext_needed else {}
    direct_ids = set()
    for i in items:
        if i.get("product_id") is not None and str(i["product_id"]).isdigit():
            direct_ids.add(int(i["product_id"]))
    valid_direct = dict((await session.execute(
        select(Product.id, Product.company_id).where(Product.id.in_(direct_ids)))).all()
    ) if direct_ids else {}

    branch_req = set()
    for i in items:
        b = i.get("branch_id")
        if b not in (None, 0, "0") and str(b).isdigit():
            branch_req.add(int(b))
    branch_map = dict((await session.execute(
        select(Branch.id, Branch.company_id).where(Branch.id.in_(branch_req))
    )).all()) if branch_req else {}
    # Filialning 1C kodi bo'yicha (o'qishdagi branch-data/{kod} kabi) —
    # faqat token kompaniyasi ichida, bitta SELECT
    ext_req = {_norm_code(i.get("branch_external_id")) for i in items if i.get("branch_external_id")}
    ext_query = select(Branch.external_id, Branch.id, Branch.company_id).where(Branch.external_id.in_(ext_req))
    if default_company_id is not None:
        ext_query = ext_query.where(Branch.company_id == default_company_id)
    branch_ext_map = {r[0]: (r[1], r[2]) for r in (await session.execute(ext_query)).all()} if ext_req else {}

    # --- validatsiya + dedupe ---
    entries: dict[tuple, dict] = {}
    slot_ops: dict[tuple, int | None] = {}     # (company_id, product_id) → slot | None (bo'shatish)
    slot_only = 0
    dup_updates = 0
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
        if item.get("price") is None:
            slot_only += 1
            continue
        try:
            price_val = _dec_or_none(item.get("price"))
        except ValueError:
            result.errors.append(f"price (product {label}): invalid price: {item.get('price')}")
            continue
        # Filial narxida (pid, bid) unikal; kompaniya/umumiy narxda (pid, comp)
        key = (pid, bid, comp if bid is None else None)
        if key in entries:
            dup_updates += 1
        entries[key] = {"price": price_val, "currency": item.get("currency") or None,
                        "company_id": comp}
    result.updated += dup_updates
    if slot_ops:
        result.updated += slot_only
        await apply_scale_slots(session, slot_ops, result, now)
    if not entries:
        return result

    # --- mavjudlarini aniqlash ---
    pair_keys = [(k[0], k[1]) for k in entries if k[1] is not None]
    comp_keys = [(k[0], k[2]) for k in entries if k[1] is None and k[2] is not None]
    glob_pids = [k[0] for k in entries if k[1] is None and k[2] is None]
    existing: set = set()
    if pair_keys:
        existing |= {(r[0], r[1], None) for r in (await session.execute(
            select(Price.product_id, Price.branch_id)
            .where(tuple_(Price.product_id, Price.branch_id).in_(pair_keys))
        )).all()}
    if comp_keys:
        existing |= {(r[0], None, r[1]) for r in (await session.execute(
            select(Price.product_id, Price.company_id).where(
                Price.branch_id.is_(None),
                tuple_(Price.product_id, Price.company_id).in_(comp_keys))
        )).all()}
    if glob_pids:
        existing |= {(r[0], None, None) for r in (await session.execute(
            select(Price.product_id).where(
                Price.branch_id.is_(None),
                Price.company_id.is_(None),
                Price.product_id.in_(glob_pids))
        )).all()}

    ins_branch, ins_comp, ins_glob = [], [], []
    upd_branch, upd_comp, upd_glob = [], [], []
    for key, val in entries.items():
        pid, bid, comp = key
        if key in existing:
            if bid is not None:
                upd_branch.append((pid, bid, val["price"], val["currency"]))
            elif comp is not None:
                upd_comp.append((pid, comp, val["price"], val["currency"]))
            else:
                upd_glob.append((pid, val["price"], val["currency"]))
        else:
            row = {"product_id": pid, "branch_id": bid, "company_id": val["company_id"],
                   "price": val["price"], "currency": val["currency"] or "UZS",
                   "created_at": now, "updated_at": now}
            (ins_branch if bid is not None else ins_comp if comp is not None else ins_glob).append(row)

    if ins_branch:
        stmt = pg_insert(Price).values(ins_branch)
        stmt = stmt.on_conflict_do_update(
            constraint="uq_price_product_branch",
            set_={"price": stmt.excluded.price, "updated_at": now})
        await session.execute(stmt)
    if ins_comp:
        stmt = pg_insert(Price).values(ins_comp)
        stmt = stmt.on_conflict_do_update(
            index_elements=[Price.product_id, Price.company_id],
            index_where=and_(Price.branch_id.is_(None), Price.company_id.isnot(None)),
            set_={"price": stmt.excluded.price, "updated_at": now})
        await session.execute(stmt)
    if ins_glob:
        stmt = pg_insert(Price).values(ins_glob)
        stmt = stmt.on_conflict_do_update(
            index_elements=[Price.product_id],
            index_where=and_(Price.branch_id.is_(None), Price.company_id.is_(None)),
            set_={"price": stmt.excluded.price, "updated_at": now})
        await session.execute(stmt)
    result.created += len(ins_branch) + len(ins_comp) + len(ins_glob)

    if upd_branch:
        v = sa_values(column("product_id", Integer), column("branch_id", Integer),
                      column("price", Numeric), column("currency", String), name="v").data(upd_branch)
        await session.execute(
            sa_update(Price)
            .where(Price.product_id == v.c.product_id, Price.branch_id == v.c.branch_id)
            .values(price=cast(v.c.price, Numeric),
                    currency=func.coalesce(cast(v.c.currency, String), Price.currency),
                    updated_at=now))
    if upd_comp:
        v = sa_values(column("product_id", Integer), column("company_id", Integer),
                      column("price", Numeric), column("currency", String), name="v").data(upd_comp)
        await session.execute(
            sa_update(Price)
            .where(Price.product_id == v.c.product_id, Price.branch_id.is_(None),
                   Price.company_id == v.c.company_id)
            .values(price=cast(v.c.price, Numeric),
                    currency=func.coalesce(cast(v.c.currency, String), Price.currency),
                    updated_at=now))
    if upd_glob:
        v = sa_values(column("product_id", Integer),
                      column("price", Numeric), column("currency", String), name="v").data(upd_glob)
        await session.execute(
            sa_update(Price)
            .where(Price.product_id == v.c.product_id, Price.branch_id.is_(None),
                   Price.company_id.is_(None))
            .values(price=cast(v.c.price, Numeric),
                    currency=func.coalesce(cast(v.c.currency, String), Price.currency),
                    updated_at=now))
    result.updated += len(upd_branch) + len(upd_comp) + len(upd_glob)

    # --- delta sync + kesh: ota productlarni bitta so'rovda touch ---
    pids = {k[0] for k in entries}
    await session.execute(sa_update(Product).where(Product.id.in_(pids)).values(updated_at=now))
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
    return result


# 1C dan kelgan qoldiq ikki xil bo'ladi:
#  - hujjatsiz item — SURAT: "hozir shuncha bor", qoldiq shu raqamga tenglanadi;
#  - `document_id` li item — HUJJAT: kirim (+) yoki chiqim (−), qoldiqqa
#    QO'SHILADI. Har hujjat tarixda o'z qatori bilan turadi, shu raqam bo'yicha
#    qayta yuborilsa almashtiriladi, PATCH bilan istalgan vaqtda tuzatiladi.
STOCK_SNAPSHOT_DOC_TYPE = "1C_SYNC"
STOCK_DOCUMENT_DOC_TYPE = "1C_DOC"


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
        select(Product.external_id, Product.id).where(Product.external_id.in_(prod_ext))
    )).all()) if prod_ext else {}
    wh_map = dict((await session.execute(
        select(Warehouse.external_id, Warehouse.id).where(Warehouse.external_id.in_(wh_ext))
    )).all()) if wh_ext else {}
    direct_pids = {int(i["product_id"]) for i in items
                   if i.get("product_id") is not None and str(i["product_id"]).isdigit()}
    valid_pids = {r[0] for r in (await session.execute(
        select(Product.id).where(Product.id.in_(direct_pids)))).all()} if direct_pids else set()
    direct_wids = {int(i["warehouse_id"]) for i in items
                   if i.get("warehouse_id") is not None and str(i["warehouse_id"]).isdigit()}
    valid_wids = {r[0] for r in (await session.execute(
        select(Warehouse.id).where(Warehouse.id.in_(direct_wids)))).all()} if direct_wids else set()

    # Filial qo'riqchisi uchun: ombor → filial, filial 1C kodi → id
    wh_branch: dict[int, int | None] = {}
    all_wids = set(wh_map.values()) | valid_wids
    if all_wids:
        wh_branch = dict((await session.execute(
            select(Warehouse.id, Warehouse.branch_id).where(Warehouse.id.in_(all_wids)))).all())
    branch_codes = {_norm_code(i.get("branch_external_id")) for i in items if i.get("branch_external_id")}
    branch_by_code: dict[str, int] = {}
    if branch_codes:
        bq = select(Branch.external_id, Branch.id).where(Branch.external_id.in_(branch_codes))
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
        doc = _norm_code(item.get("document_id")) or None
        resolved.append((item, pid, wid, qty, doc))
    return resolved


async def correct_stocks(
    session: AsyncSession,
    items: list[dict],
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
) -> UpsertResult:
    """1C hujjatini raqami bo'yicha tuzatish (PATCH /from-1c).

    Tana POST bilan bir xil, `document_id` majburiy, `quantity` — hujjatning
    to'g'ri miqdori (+kirim / −chiqim). Har hujjat mustaqil qo'shimcha
    bo'lgani uchun ISTALGAN hujjat tuzatiladi — so'nggisi shart emas: farq
    (yangi − eski) o'sha qatorga ham, joriy qoldiqqa ham qo'llanadi, qolgan
    hujjatlar va oradagi sotuvlar joyida qoladi. Yozuv o'chirilmaydi: eski
    miqdor izohda turadi. Hujjat topilmasa — errors[], yangi yozuv yo'q.
    """
    result = UpsertResult()
    now = datetime.now()

    resolved = await _resolve_stock_items(session, items, result, default_company_id)
    if not resolved:
        return result

    wids = {wid for _i, _p, wid, _q, _d in resolved}
    wh_company = dict((await session.execute(
        select(Warehouse.id, Warehouse.company_id).where(Warehouse.id.in_(wids))
    )).all())

    for item, pid, wid, qty, doc in resolved:
        if not doc:
            result.errors.append(f"stock: document_id required for correction: {item}")
            continue
        if default_company_id is not None and wh_company.get(wid) not in (None, default_company_id):
            result.errors.append(f"stock: warehouse belongs to another company: {item}")
            continue
        row = (await session.execute(
            select(StockMovement)
            .where(StockMovement.product_id == pid, StockMovement.warehouse_id == wid,
                   StockMovement.document_type == STOCK_DOCUMENT_DOC_TYPE,
                   StockMovement.document_id == doc)
            .order_by(StockMovement.id.desc()).limit(1)
        )).scalar_one_or_none()
        if row is None:
            result.errors.append(
                f"stock: document_id {doc} not found for this product/warehouse: {item}")
            continue
        change = qty - Decimal(row.quantity)
        if change == 0:
            result.updated += 1
            continue
        old_qty = Decimal(row.quantity)
        row.quantity = qty
        row.movement_type = MovementType.INCOME if qty >= 0 else MovementType.WRITE_OFF
        row.note = f"1C correction {doc}: {old_qty} -> {qty}; {row.note or ''}".strip("; ")
        row.updated_at = now
        await _shift_stock(session, pid, wid, change, now)
        result.updated += 1
    return result


async def _shift_stock(session: AsyncSession, pid: int, wid: int, change: Decimal, now):
    """Joriy qoldiqni farqga siljitadi (qator bo'lmasa yaratadi)."""
    stock = (await session.execute(
        select(Stock).where(Stock.product_id == pid, Stock.warehouse_id == wid)
    )).scalar_one_or_none()
    if stock is None:
        session.add(Stock(product_id=pid, warehouse_id=wid, quantity=change,
                          created_at=now, updated_at=now))
    else:
        stock.quantity = Decimal(stock.quantity) + change
        stock.updated_at = now


async def _apply_stock_documents(
    session: AsyncSession, docs: dict[tuple, Decimal], result: UpsertResult, now
) -> None:
    """Hujjatli item'lar: (doc, pid, wid) → miqdor. Yangi hujjat qo'shiladi,
    o'sha raqam bilan qayta kelgani almashtiriladi (ikki marta qo'shilmaydi)."""
    if not docs:
        return
    keys = list(docs)
    existing = {}
    for r in (await session.execute(
        select(StockMovement)
        .where(StockMovement.document_type == STOCK_DOCUMENT_DOC_TYPE,
               tuple_(StockMovement.document_id, StockMovement.product_id,
                      StockMovement.warehouse_id).in_(keys))
    )).scalars().all():
        existing[(r.document_id, r.product_id, r.warehouse_id)] = r

    for key, qty in docs.items():
        doc, pid, wid = key
        row = existing.get(key)
        if row is None:
            session.add(StockMovement(
                product_id=pid, warehouse_id=wid, quantity=qty,
                movement_type=MovementType.INCOME if qty >= 0 else MovementType.WRITE_OFF,
                document_type=STOCK_DOCUMENT_DOC_TYPE, document_id=doc,
                note=f"1C document {doc}", created_at=now,
            ))
            await _shift_stock(session, pid, wid, qty, now)
            result.created += 1
            continue
        change = qty - Decimal(row.quantity)
        if change != 0:
            old_qty = Decimal(row.quantity)
            row.quantity = qty
            row.movement_type = MovementType.INCOME if qty >= 0 else MovementType.WRITE_OFF
            row.note = f"1C document {doc} resent: {old_qty} -> {qty}"
            row.updated_at = now
            await _shift_stock(session, pid, wid, change, now)
        result.updated += 1


async def upsert_stocks(
    session: AsyncSession,
    items: list[dict],
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
) -> UpsertResult:
    """1C dan kelgan qoldiqni absolut qiymat sifatida o'rnatadi (bulk).

    Farq stock_movements ga ADJUSTMENT sifatida yoziladi — tarix yo'qolmaydi.
    """
    result = UpsertResult()
    now = datetime.now()

    entries: dict[tuple, Decimal] = {}          # suratlar: (pid, wid) → absolyut
    docs: dict[tuple, Decimal] = {}             # hujjatlar: (doc, pid, wid) → +/−
    dup_updates = 0
    for _item, pid, wid, qty, doc in await _resolve_stock_items(session, items, result, default_company_id):
        if doc:
            if (doc, pid, wid) in docs:
                dup_updates += 1
            docs[(doc, pid, wid)] = qty
            continue
        key = (pid, wid)
        if key in entries:
            dup_updates += 1
        entries[key] = qty
    result.updated += dup_updates
    # Avval surat (qoldiqni tenglaydi), keyin hujjatlar (ustiga qo'shiladi)
    if entries:
        await _apply_stock_snapshots(session, entries, result, now)
    await _apply_stock_documents(session, docs, result, now)
    return result


async def _apply_stock_snapshots(
    session: AsyncSession, entries: dict[tuple, Decimal], result: UpsertResult, now
) -> None:
    """Hujjatsiz item'lar: qoldiq absolyut raqamga tenglanadi, farq tarixga."""

    current = dict()
    rows = (await session.execute(
        select(Stock.product_id, Stock.warehouse_id, Stock.quantity)
        .where(tuple_(Stock.product_id, Stock.warehouse_id).in_(list(entries)))
    )).all()
    for r in rows:
        current[(r[0], r[1])] = Decimal(r[2])

    movement_rows = []
    stock_rows = []
    for key, qty in entries.items():
        delta = qty - current.get(key, Decimal("0"))
        if delta != 0:
            movement_rows.append({
                "product_id": key[0], "warehouse_id": key[1], "quantity": delta,
                "movement_type": MovementType.ADJUSTMENT,
                "document_type": STOCK_SNAPSHOT_DOC_TYPE, "note": "1C stock sync",
                "created_at": now,
            })
        stock_rows.append({"product_id": key[0], "warehouse_id": key[1],
                           "quantity": qty, "created_at": now, "updated_at": now})
        if key in current:
            result.updated += 1
        else:
            result.created += 1

    if movement_rows:
        await session.execute(sa_insert(StockMovement), movement_rows)
    if stock_rows:
        stmt = pg_insert(Stock).values(stock_rows)
        stmt = stmt.on_conflict_do_update(
            constraint="uq_stock_product_warehouse",
            set_={"quantity": stmt.excluded.quantity, "updated_at": now})
        await session.execute(stmt)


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
                select(Company.id).where(Company.id.in_(raw_cids)))).all()}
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
            balance_val = _dec_or_none(item.get("balance"))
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
                    amount = _dec_or_none(raw_amount)
                except ValueError:
                    result.errors.append(
                        f"customer {external_id}: invalid amount for '{code}': {raw_amount}")
                    continue
                currency_rows[code] = amount
        if "UZS" in currency_rows:
            balance_val = currency_rows["UZS"]  # asosiy UZS balans bilan sinxron

        key = str(external_id)
        if key in valid:
            dup_updates += 1
        valid[key] = {"item": item, "company_id": company_id,
                      "balance": balance_val, "currencies": currency_rows}
    result.updated += dup_updates
    if not valid:
        return result

    existing_map = dict((await session.execute(
        select(Customer.external_id, Customer.id).where(Customer.external_id.in_(list(valid)))
    )).all())

    insert_rows, update_rows = [], []
    for ext, v in valid.items():
        item = v["item"]
        # Bo'sh satr NULL ga aylantiriladi: card_number/phone unikal, "" ikkinchi
        # marta kelsa unique cheklovi buziladi (1C ko'pincha "" yuboradi)
        phone = _blank_to_none(item.get("phone_number"))
        card = _blank_to_none(item.get("card_number"))
        if ext in existing_map:
            update_rows.append((
                ext, str(item["name"]), phone, card,
                v["company_id"], v["balance"],
            ))
        else:
            insert_rows.append({
                "external_id": ext, "name": str(item["name"]),
                "phone_number": phone,
                "card_number": card,
                "company_id": v["company_id"],
                "balance": v["balance"] if v["balance"] is not None else Decimal("0"),
                "created_at": now, "updated_at": now, "deleted_at": None,
            })

    customer_ids: dict[str, int] = dict(existing_map)
    if insert_rows:
        stmt = pg_insert(Customer).values(insert_rows)
        stmt = stmt.on_conflict_do_update(
            index_elements=[Customer.external_id],
            set_={"name": stmt.excluded.name, "updated_at": now, "deleted_at": None},
        ).returning(Customer.external_id, Customer.id)
        for ext, cid in (await session.execute(stmt)).all():
            customer_ids[ext] = cid
        result.created += len(insert_rows)

    if update_rows:
        v = sa_values(
            column("external_id", String), column("name", String),
            column("phone_number", String), column("card_number", String),
            column("company_id", Integer), column("balance", Numeric),
            name="v",
        ).data(update_rows)
        await session.execute(
            sa_update(Customer)
            .where(Customer.external_id == v.c.external_id)
            .values(
                name=v.c.name,
                phone_number=func.coalesce(cast(v.c.phone_number, String), Customer.phone_number),
                card_number=func.coalesce(cast(v.c.card_number, String), Customer.card_number),
                company_id=func.coalesce(cast(v.c.company_id, Integer), Customer.company_id),
                balance=func.coalesce(cast(v.c.balance, Numeric), Customer.balance),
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
            balance_rows.append({"customer_id": cid, "currency": code,
                                 "amount": amount, "created_at": now, "updated_at": now})
    if balance_rows:
        stmt = pg_insert(CustomerBalance).values(balance_rows)
        stmt = stmt.on_conflict_do_update(
            constraint="uq_customer_balance_currency",
            set_={"amount": stmt.excluded.amount, "updated_at": now})
        await session.execute(stmt)
    return result


async def upsert_promotions(
    session: AsyncSession,
    items: list[dict],
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
) -> UpsertResult:
    result = UpsertResult()
    for item in items:
        external_id = _norm_code(item.get("external_id"))
        if not external_id or not item.get("name") or item.get("value") is None:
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
        promotion = await _get_by_external_id(session, Promotion, external_id)
        if promotion is None:
            promotion = Promotion(
                external_id=str(external_id),
                name=item["name"],
                value=Decimal(str(item["value"])),
            )
            session.add(promotion)
            result.created += 1
        else:
            promotion.name = item["name"]
            promotion.value = Decimal(str(item["value"]))
            result.updated += 1
        promotion.deleted_at = None
        if item.get("discount_type"):
            promotion.discount_type = DiscountType(item["discount_type"])
        if item.get("is_active") is not None:
            promotion.is_active = item["is_active"]
        if branch_id is not None:
            promotion.branch_id = branch_id
        if company_id is not None:
            promotion.company_id = company_id
    return result


async def upsert_branches(
    session: AsyncSession,
    items: list[dict],
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
) -> UpsertResult:
    """1C dan filiallar. Filial token kompaniyasiga bog'lanadi
    (SUPERADMIN'da item ichidagi company_id). Sotuvlar 1C ga
    branch_external_id bilan qaytadi — filialni ajratish kaliti shu."""
    result = UpsertResult()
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
            branch.name = item["name"]
            if company_id is not None and branch.company_id is None:
                branch.company_id = company_id
            result.updated += 1
    return result


# ---------- Ombordan omborga ko'chirish ----------
TRANSFER_DOC_TYPE = "TRANSFER"


@dataclass
class TransferResult:
    document_id: str = ""
    from_warehouse_external_id: str | None = None
    to_warehouse_external_id: str | None = None
    moved: int = 0
    errors: list[str] = field(default_factory=list)
    stocks: list[dict] = field(default_factory=list)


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
    Qoldiqning hozirgi holati javobdagi stocks[] da qaytadi.
    """
    result = TransferResult(document_id=_norm_code(doc.get("document_id")) or "")
    if not result.document_id:
        result.errors.append("transfer: document_id required")
        return result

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
        if qty is None or qty <= 0:
            result.errors.append(f"transfer: quantity must be > 0: {item}")
            continue
        wanted[pid] = qty
    if result.errors:
        return result
    valid_pids = {r[0] for r in (await session.execute(
        select(Product.id).where(Product.id.in_(list(wanted))))).all()}
    for pid in list(wanted):
        if pid not in valid_pids:
            result.errors.append(f"transfer: product_id {pid} not found")
    if result.errors:
        return result

    # --- avval yuborilgan bo'lsa: mavjud qatorlar ---
    existing = (await session.execute(
        select(StockMovement).where(
            StockMovement.document_type == TRANSFER_DOC_TYPE,
            StockMovement.document_id == result.document_id,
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
    for pid, delta in deltas.items():
        new = wanted.get(pid, Decimal("0"))
        if pid in prev_out:
            prev_out[pid].quantity = -new
            prev_out[pid].note = note
            prev_out[pid].updated_at = now
            prev_in[pid].quantity = new
            prev_in[pid].note = note
            prev_in[pid].updated_at = now
            await _shift_stock(session, pid, src.id, -delta, now)
            await _shift_stock(session, pid, dst.id, delta, now)
        else:
            await apply_stock_change(session, product_id=pid, warehouse_id=src.id, delta=-new,
                                     movement_type=MovementType.TRANSFER_OUT,
                                     document_type=TRANSFER_DOC_TYPE,
                                     document_id=result.document_id, note=note)
            await apply_stock_change(session, product_id=pid, warehouse_id=dst.id, delta=new,
                                     movement_type=MovementType.TRANSFER_IN,
                                     document_type=TRANSFER_DOC_TYPE,
                                     document_id=result.document_id, note=note)
    await session.flush()
    result.moved = len(wanted)

    # --- javob: har tovar bo'yicha hozirgi qoldiq ---
    ext_by_id = dict((await session.execute(
        select(Product.id, Product.external_id).where(Product.id.in_(list(wanted))))).all())
    rows = (await session.execute(
        select(Stock.product_id, Stock.warehouse_id, Stock.quantity)
        .where(Stock.product_id.in_(list(wanted)), Stock.warehouse_id.in_([src.id, dst.id])))).all()
    by = {(r[0], r[1]): Decimal(r[2]) for r in rows}
    for pid in wanted:
        result.stocks.append({
            "product_id": pid,
            "product_external_id": ext_by_id.get(pid),
            "quantity": str(wanted[pid]),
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
    o'tkazib yuboriladi, qolganlari bajariladi."""
    result = UpsertResult()
    for doc in items:
        if not isinstance(doc, dict):
            result.errors.append(f"transfer: invalid document: {doc}")
            continue
        tr = await apply_stock_transfer(session, doc, default_company_id)
        if tr.errors:
            result.errors.extend(tr.errors)
            continue
        result.updated += 1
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


def _parse_when(value) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value).strip().replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        raise LookupError(f"cancelled_at noto'g'ri format: {value!r} (ISO 8601 kutiladi)")


async def upsert_sale_cancels(
    session: AsyncSession,
    items: list[dict],
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
) -> UpsertResult:
    """1C uchun: `SALE_CANCEL` — items[] har biri bitta sotuv.

    Kalitlar: `external_id` (sotuvning POS raqami, GET sotuvlarda keladi)
    yoki `sale_id`; ixtiyoriy `branch_external_id` (sotuv shu filialniki
    bo'lishi tekshiriladi), `reason`, `cancelled_at`, `onec_document_id`.
    Sotuv o'chirilmaydi: status CANCELLED, qoldiq omborga qaytadi, mijoz
    qarzi yopiladi. Xato sotuv o'tkazib yuboriladi, qolganlari bajariladi.
    O'sha sotuv qayta kelsa — hech narsa o'zgarmaydi (idempotent).
    """
    from apps.sale.services import CANCELLED_BY_1C, SaleCancelError, cancel_sale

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

            snap = await cancel_sale(
                session,
                sale,
                cancelled_by=CANCELLED_BY_1C,
                reason=str(item.get("reason") or ""),
                cancelled_at=_parse_when(item.get("cancelled_at")),
                onec_document_id=(str(item.get("onec_document_id")).strip()
                                  if item.get("onec_document_id") else None),
                company_id=default_company_id,
            )
        except (LookupError, SaleCancelError) as e:
            msg = str(e)
            result.errors.append(msg if msg.startswith(label) else f"{label}: {msg}")
            continue
        if not snap["already_cancelled"]:
            result.updated += 1
        result.sales.append(snap)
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


UPSERT_HANDLERS = {
    "BRANCH": upsert_branches,
    "CATEGORY": upsert_categories,
    "BRAND": upsert_brands,
    "PRODUCT": upsert_products,
    "PRICE": upsert_prices,
    "WAREHOUSE": upsert_warehouses,
    "CASHBOX": upsert_cashboxes,
    "STOCK": upsert_stocks,
    "STOCK_TRANSFER": upsert_stock_transfers,
    "SALE_CANCEL": upsert_sale_cancels,
    "SALE_UPDATE": upsert_sale_updates,
    "CUSTOMER": upsert_customers,
    "PROMOTION": upsert_promotions,
}


async def apply_from_1c(
    session: AsyncSession,
    entity_type: str,
    items: list[dict[str, Any]],
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
) -> UpsertResult:
    handler = UPSERT_HANDLERS.get(entity_type.upper())
    if handler is None:
        raise ValueError(
            f"Unknown entity_type '{entity_type}'. "
            f"Supported: {', '.join(sorted(UPSERT_HANDLERS))}"
        )
    return await handler(session, items, default_company_id, default_branch_id)
