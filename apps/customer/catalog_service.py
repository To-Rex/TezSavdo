"""Mijoz katalogi: kompaniyaning sotuvdagi tovarlari va narxlari.

Qoida POS bilan bir xil: tovar faqat narxi kiritilgan bo'lsa ko'rinadi.
Mijoz tomonida narx darajalari (kassadagi kabi): filial narxi >
kompaniya narxi (branch_id NULL, company_id=tenant) > umumiy (ikkalasi NULL).
Filial tanlanmasa — kompaniya/umumiy narxlar. Buyurtma qatorlari doim SHU
yerdan tasdiqlanadi: narx server tomonda olinadi, mijoz yuborgan narx
ishonilmaydi.

Aksiya (`promo_pricing`): hozir faol «tovarga chegirma» aksiyasi bo'lsa sotiladigan narx — chegirmali, `old_price` —
oddiy narx. Katalog, sevimlilar, buyurtma qatori va yig'uvchining o'rniga tovari bir xil hisobdan.
"""
from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import and_, or_, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from apps.branch.models import Branch
from apps.customer import promo_pricing
from apps.customer.paging import cut_page
from apps.product.models import Category, Price, Product

CATALOG_LIMIT = 500
_TWO = Decimal("0.01")


async def active_branch_ids(session: AsyncSession) -> list[int]:
    """Kompaniyaning faol (o'chirilmagan, bloklanmagan) filiallari — id tartibida."""
    rows = (await session.execute(
        select(Branch.id)
        .where(Branch.deleted_at.is_(None), Branch.is_blocked == False)  # noqa: E712
        .order_by(Branch.id)
    )).all()
    return [r[0] for r in rows]


async def default_branch_id(
    session: AsyncSession,
    *,
    requested: Optional[int] = None,
    preferred: Optional[int] = None,
) -> Optional[int]:
    """Katalog / sevimlilar uchun filial (do'kon), `GET /companies/{id}/branches` dagi
    `default_branch_id` qoidasi bilan bir xil: so'rovdagi filial (faol bo'lsa) →
    bog'lanishdagi oxirgi tanlangan do'kon (`last_branch_id`, faol bo'lsa) → birinchi
    faol filial → filial yo'q bo'lsa None. 2026-10-29: filialsiz so'rovda katalog va
    sevimlilar bo'sh qolmasin — bu kompaniyalarda narx faqat filial darajasida turadi."""
    ids = await active_branch_ids(session)
    if not ids:
        return None
    if requested is not None and requested in ids:
        return requested
    if preferred is not None and preferred in ids:
        return preferred
    return ids[0]


async def effective_prices_detailed(
    session: AsyncSession,
    tid: int,
    branch_id: Optional[int] = None,
    *,
    fallback_any_branch: bool = False,
) -> dict[int, tuple[Decimal, Optional[int]]]:
    """product_id → (narx, narx qaysi filialdan; kompaniya/umumiy narxda None).

    Daraja: 3 — tanlangan filial narxi, 2 — kompaniya narxi (branch NULL), 1 — umumiy
    narx, 0 — `fallback_any_branch` bo'lsa istalgan boshqa filial narxi (eng kichik
    filial id barqaror tanlanadi) — tovar hech qayerda narxsiz bo'lmaguncha ko'rinadi.
    Standart (fallback yo'q) xatti-harakat avvalgidek."""
    conds = [
        and_(Price.company_id == tid, Price.branch_id.is_(None)),
        and_(Price.company_id.is_(None), Price.branch_id.is_(None)),
    ]
    if branch_id is not None:
        conds.append(Price.branch_id == branch_id)
    if fallback_any_branch:
        conds.append(Price.branch_id.is_not(None))
    rows = (await session.execute(
        select(Price.product_id, Price.price, Price.company_id, Price.branch_id).where(
            Price.deleted_at.is_(None),
            or_(*conds),
        )
    )).all()
    out: dict[int, tuple[Decimal, Optional[int]]] = {}
    best: dict[int, tuple[int, int]] = {}   # pid → (daraja, −filial id) — kattasi yutadi
    for pid, price, company_id, b_id in rows:
        if b_id is not None:
            rank = 3 if b_id == branch_id else 0
        else:
            rank = 2 if company_id is not None else 1
        if rank == 0 and not fallback_any_branch:
            continue
        key = (rank, -(b_id or 0))
        if pid not in out or key > best[pid]:
            best[pid] = key
            out[pid] = (Decimal(price), b_id)
    return out


async def effective_prices(
    session: AsyncSession,
    tid: int,
    branch_id: Optional[int] = None,
    *,
    fallback_any_branch: bool = False,
) -> dict[int, Decimal]:
    """product_id → mijozga ko'rinadigan narx: filial narxi → kompaniya narxi → umumiy narx
    (→ `fallback_any_branch` bo'lsa istalgan filial narxi)."""
    detailed = await effective_prices_detailed(session, tid, branch_id, fallback_any_branch=fallback_any_branch)
    return {pid: price for pid, (price, _b) in detailed.items()}


async def catalog_products_page(
    session: AsyncSession,
    tid: int,
    search: Optional[str] = None,
    category_id: Optional[int] = None,
    limit: int = CATALOG_LIMIT,
    branch_id: Optional[int] = None,
    after_id: Optional[int] = None,
    fallback_any_branch: bool = False,
    prices: Optional[dict[int, Decimal]] = None,
):
    """(tovarlar, narxlar, kategoriyalar, has_more) — katalogning bir sahifasi.

    Tartib `(name, id)` — nom takrorlansa ham barqaror. `after_id` — oldingi
    sahifaning oxirgi tovari (ichki id): keyingi sahifa `(name, id)` bo'yicha
    undan keyingilardan boshlanadi (keyset; infinite scroll). Kursor tovari
    o'chirilgan bo'lsa birinchi sahifadan boshlanadi. `branch_id` — tanlangan filial;
    `fallback_any_branch` — filial yo'q bo'lsa istalgan filial narxi ham olinadi. `prices` — oldindan olingan narxlar
    (qayta so'ralmaydi)."""
    if prices is None:
        prices = await effective_prices(session, tid, branch_id, fallback_any_branch=fallback_any_branch)
    if not prices:
        return [], prices, [], False
    query = (
        select(Product)
        .where(
            Product.id.in_(prices.keys()),
            Product.deleted_at.is_(None),
            Product.is_active == True,  # noqa: E712
            Product.is_bundle.is_(False),  # to'plam (sovg'a to'plami) faqat kassada sotiladi — docs/BUNDLES.md
        )
        .order_by(Product.name, Product.id)
        .limit(limit + 1)
    )
    search = (search or "").strip()
    if search:
        like = f"%{search}%"
        query = query.where(Product.name.ilike(like) | Product.sku.ilike(like))
    if category_id:
        query = query.where(Product.category_id == category_id)
    if after_id:
        anchor = (await session.execute(
            select(Product.name).where(Product.id == after_id)
        )).scalar_one_or_none()
        if anchor is not None:
            query = query.where(tuple_(Product.name, Product.id) > tuple_(anchor, after_id))
    products, has_more = cut_page((await session.execute(query)).scalars().all(), limit)
    categories = (await session.execute(
        select(Category).order_by(Category.name)
    )).scalars().all()
    return products, prices, categories, has_more


async def catalog_offers_page(
    session: AsyncSession,
    tid: int,
    search: Optional[str] = None,
    category_id: Optional[int] = None,
    limit: int = CATALOG_LIMIT,
    branch_id: Optional[int] = None,
    after_id: Optional[int] = None,
    fallback_any_branch: bool = False,
    discounted: bool = False,
):
    """Mijoz ilovasi katalogi aksiya bilan: (tovarlar, offers, yorliqlar, kategoriyalar, has_more).

    Oddiy rejim — `catalog_products_page` bilan bir xil sahifa (`(name, id)` keyset), narx esa aksiya bilan.
    `discounted=True` — faqat chegirmali tovarlar (`old_price > price`), chegirma foizi bo'yicha kamayish tartibida
    (teng bo'lsa nom, id); `after_id` — shu tartibdagi oxirgi tovar, `category_id`/`search` odatdagidek."""
    detailed = await effective_prices_detailed(session, tid, branch_id, fallback_any_branch=fallback_any_branch)
    if not discounted:
        products, prices, categories, has_more = await catalog_products_page(
            session, tid, search=search, category_id=category_id, limit=limit, branch_id=branch_id,
            after_id=after_id, fallback_any_branch=fallback_any_branch,
            prices={pid: price for pid, (price, _b) in detailed.items()})
        base = {p.id: detailed[p.id] for p in products}
        offers, labels = await promo_pricing.offers_for(session, tid, branch_id, base)
        return products, offers, labels, categories, has_more
    offers, labels = await promo_pricing.offers_for(session, tid, branch_id, detailed)
    hot = [pid for pid, o in offers.items() if o.discounted]
    categories = (await session.execute(select(Category).order_by(Category.name))).scalars().all()
    if not hot:
        return [], offers, labels, categories, False
    query = select(Product).where(Product.id.in_(hot), Product.deleted_at.is_(None), Product.is_active == True,  # noqa: E712
                                  Product.is_bundle.is_(False))
    search = (search or "").strip()
    if search:
        like = f"%{search}%"
        query = query.where(Product.name.ilike(like) | Product.sku.ilike(like))
    if category_id:
        query = query.where(Product.category_id == category_id)
    rows = list((await session.execute(query)).scalars().all())
    rows.sort(key=lambda p: (-offers[p.id].percent, p.name or "", p.id))
    if after_id:
        pos = next((i for i, p in enumerate(rows) if p.id == after_id), None)
        if pos is not None:
            rows = rows[pos + 1:]
    page, has_more = rows[:limit], len(rows) > limit
    return page, offers, labels, categories, has_more


async def catalog_products(
    session: AsyncSession,
    tid: int,
    search: Optional[str] = None,
    category_id: Optional[int] = None,
    limit: int = CATALOG_LIMIT,
    branch_id: Optional[int] = None,
):
    """(tovarlar, narxlar, kategoriyalar) — katalog sahifasi uchun (birinchi sahifa).
    `branch_id` — tanlangan filial. Sahifalash kerak bo'lsa — `catalog_products_page`."""
    products, prices, categories, _ = await catalog_products_page(
        session, tid, search=search, category_id=category_id, limit=limit, branch_id=branch_id,
    )
    return products, prices, categories


async def build_order_items(
    session: AsyncSession,
    tid: int,
    items: list[dict],
    branch_id: Optional[int] = None,
) -> list[dict]:
    """Mijoz yuborgan qatorlarni katalog orqali tekshiradi va narxini server
    tomondan belgilaydi. `items`: [{"product_external_id": str, "quantity": str|Decimal}].
    `branch_id` — buyurtmadagi filial: narx o'sha filial kaskadi bo'yicha.

    Qaytadi: CustomerOrderItem uchun tayyor dictlar (name, price, amount ham).
    """
    if not items:
        raise HTTPException(status_code=400, detail="Savat bo'sh")
    detailed = await effective_prices_detailed(session, tid, branch_id)
    prices = {pid: price for pid, (price, _b) in detailed.items()}
    external_ids = {(it.get("product_external_id") or "").strip() for it in items}
    external_ids.discard("")
    if not external_ids:
        raise HTTPException(status_code=400, detail="Tovar kodi yo'q")
    rows = (await session.execute(
        select(Product.id, Product.external_id, Product.name)
        .where(
            Product.external_id.in_(external_ids),
            Product.deleted_at.is_(None),
            Product.is_active == True,  # noqa: E712
            Product.is_bundle.is_(False),  # to'plam (sovg'a to'plami) faqat kassada sotiladi — docs/BUNDLES.md
        )
    )).all()
    by_ext = {row.external_id: row for row in rows}
    # Aksiya narxi (katalogdagi bilan bir xil): sotiladigan narx chegirmali, `old_price` — oddiy
    offers, _labels = await promo_pricing.offers_for(
        session, tid, branch_id, {row.id: detailed[row.id] for row in rows if row.id in detailed})
    out: list[dict] = []
    for it in items:
        ext = (it.get("product_external_id") or "").strip()
        row = by_ext.get(ext)
        if row is None or row.id not in prices:
            raise HTTPException(status_code=400, detail=f"Tovar topilmadi: {ext or 'kodsiz'}")
        try:
            qty = Decimal(str(it.get("quantity") or "0"))
        except Exception:  # noqa: BLE001
            qty = Decimal("0")
        if qty <= 0:
            raise HTTPException(status_code=400, detail=f"Miqdor noto'g'ri: {row.name}")
        offer = offers.get(row.id)
        price = offer.price if offer is not None else prices[row.id]
        amount = (price * qty).quantize(_TWO, rounding=ROUND_HALF_UP)
        line = {
            "product_external_id": ext,
            "name": row.name,
            "quantity": qty,
            "price": price,
            "amount": amount,
        }
        if offer is not None and offer.discounted:
            line.update(old_price=offer.old_price, promotion_id=offer.promotion_id, promotion_name=offer.promotion_name)
        out.append(line)
    return out
