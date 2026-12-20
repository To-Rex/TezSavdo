"""Kitchen v2 — xavfsiz katalog va mijoz yozuvlari, filial narxi versiyasi va tarixi, menyu proyeksiyasi
(spec v2 U11, U14).

Ikkinchi katalog yoki mijoz bazasi yaratilmaydi: yozuvlar o'sha `product_categories`, `products`, `prices`,
`customers` jadvallariga tushadi — eski NaqdSavdoMobile/retail API va javoblari o'zgarmaydi. V2 o'rami qo'shadi:

- `external_id` (client bergan barqaror kod) — takror yaratish mavjud yozuvni qaytaradi (200), dublikat yo'q;
  boshqa kompaniyaning kodi — 409 `EXTERNAL_ID_TAKEN`. Nomi/telefoni bir xil bo'lishi dublikat dalili emas.
- `Idempotency-Key` va `expected_version`. **Versiya `updated_at` dan** (mikrosekund) — eski v1/retail/1C yozuvi ham
  `updated_at` ni yangilaydi, shuning uchun v2 tahriri ular bilan to'qnashuvni ham aniqlaydi (409 `VERSION_CONFLICT`),
  last-write-wins bo'lmaydi.
- Umumiy (kompaniyasiz) spravochnik tovari/kategoriyasi v2 orqali tahrirlanmaydi (403 `GLOBAL_READONLY`) — bir filial
  o'zgarishi boshqa kompaniyalarga ta'sir qilmasin; kompaniya uni o'z narxi bilan ishlatadi.
- Filial narxi faqat shu filialniki (`prices.branch_id`); har o'zgarish `kitchen_price_history` ga yoziladi.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from apps.customer.catalog_service import effective_prices
from apps.customer.models import Customer
from apps.kitchen.v2 import days as D
from apps.kitchen.v2 import errors as E
from apps.kitchen.v2.models import KitchenImage, KitchenPriceHistory
from apps.kitchen.v2.schemas import (
    BranchPricePut, CatalogProductIn, CatalogProductPatch, CategoryIn, CategoryPatch, CustomerIn, CustomerPatch, Page,
)
from apps.kitchen.v2.transport import (
    Ctx, decode_cursor, emit, idem_header_dep, idempotent, iso, money_str, page, q2, resolve_ctx,
)
from apps.product.models import Category, Price, Product
from apps.user.di import get_current_user_by_token
from apps.user.models import User
from config.database import get_async_session

router = APIRouter(dependencies=[Depends(idem_header_dep)])


# ---------- versiya ----------
def row_version(row) -> int:
    """`updated_at` (yo'q bo'lsa `created_at`) mikrosekundda — v1/retail/1C yozuvi ham uni yangilaydi."""
    ts = getattr(row, "updated_at", None) or getattr(row, "created_at", None)
    return int(ts.timestamp() * 1_000_000) if ts else 0


def check_row_version(row, expected: int, what: str) -> None:
    current = row_version(row)
    if int(expected) != current:
        raise E.conflict("VERSION_CONFLICT", f"{what} yangilangan (boshqa yo'l bilan ham bo'lishi mumkin). Qayta yuklang.",
                         {"current_version": current})


def touch(row) -> None:
    row.updated_at = datetime.now()


def _company_ok(ctx: Ctx, company_id: Optional[int]) -> bool:
    return company_id is None or ctx.is_platform or company_id == ctx.company_id


def _editable(ctx: Ctx, row, what: str) -> None:
    if row.company_id is None:
        raise E.forbidden("GLOBAL_READONLY", f"Umumiy spravochnik {what}i v2 orqali o'zgartirilmaydi")
    if not ctx.is_platform and row.company_id != ctx.company_id:
        raise E.not_found(f"{what.capitalize()} topilmadi")


# ---------- kategoriyalar ----------
def category_out(c: Category) -> dict:
    return {"id": c.id, "external_id": c.external_id, "name": c.name, "parent_id": c.parent_id,
            "company_id": c.company_id, "version": row_version(c)}


async def _category(session: AsyncSession, ctx: Ctx, category_id: int, *, lock: bool = False) -> Category:
    q = select(Category).where(Category.id == category_id, Category.deleted_at.is_(None))
    if lock:
        q = q.with_for_update().execution_options(populate_existing=True)
    c = (await session.execute(q)).scalar_one_or_none()
    if c is None or not _company_ok(ctx, c.company_id):
        raise E.not_found("Kategoriya topilmadi")
    return c


@router.get("/catalog/categories", response_model=Page, summary="Kategoriyalar (spec v2 U11)")
async def list_categories(
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None), cursor: Optional[str] = Query(None), limit: int = Query(100, ge=1, le=500),
):
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("catalog.read")
    q = select(Category).where(Category.deleted_at.is_(None), or_(Category.company_id == ctx.company_id, Category.company_id.is_(None)))
    after = decode_cursor(cursor)
    if after is not None:
        q = q.where(Category.id > after)
    rows, nxt = page((await session.execute(q.order_by(Category.id).limit(limit + 1))).scalars().all(), limit)
    return Page(items=[category_out(c) for c in rows], next_cursor=nxt)


@router.get("/catalog/categories/by-external/{external_id}", summary="Kategoriya external_id bo'yicha")
async def category_by_external(
    external_id: str,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("catalog.read")
    c = (await session.execute(select(Category).where(Category.external_id == external_id, Category.deleted_at.is_(None)))).scalar_one_or_none()
    if c is None or not _company_ok(ctx, c.company_id):
        raise E.not_found("Kategoriya topilmadi")
    return category_out(c)


@router.post("/catalog/categories", status_code=201, summary="Kategoriya yaratish (spec v2 U11)")
async def create_category(
    body: CategoryIn, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """`external_id` takror — mavjud kategoriya (200). Boshqa kompaniyaniki — 409 EXTERNAL_ID_TAKEN."""
    ctx = await resolve_ctx(session, user, branch_id, need_branch=False)
    ctx.require("catalog.manage")

    async def run(op):
        existing = (await session.execute(select(Category).where(Category.external_id == body.external_id))).scalar_one_or_none()
        if existing is not None:
            if existing.company_id != ctx.company_id or existing.deleted_at is not None:
                raise E.conflict("EXTERNAL_ID_TAKEN", "Bu external_id boshqa yozuvda ishlatilgan")
            return 200, category_out(existing)
        if body.parent_id is not None:
            await _category(session, ctx, body.parent_id)
        c = Category(external_id=body.external_id, name=body.name.strip(), parent_id=body.parent_id, company_id=ctx.company_id)
        try:
            async with session.begin_nested():
                session.add(c)
                await session.flush()
        except IntegrityError:
            raise E.conflict("EXTERNAL_ID_TAKEN", "Bu external_id boshqa yozuvda ishlatilgan")
        emit(ctx, session, "catalog.changed", payload={"category_id": c.id})
        return 201, category_out(c)
    return await idempotent(request, session, ctx, body, run, resource=("category", lambda p: p["id"]))


@router.patch("/catalog/categories/{category_id}", summary="Kategoriya tahriri (spec v2 U11)")
async def patch_category(
    category_id: int, body: CategoryPatch, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    ctx = await resolve_ctx(session, user, branch_id, need_branch=False)
    ctx.require("catalog.manage")

    async def run(op):
        c = await _category(session, ctx, category_id, lock=True)
        _editable(ctx, c, "kategoriya")
        check_row_version(c, body.expected_version, "Kategoriya")
        if body.name is not None:
            c.name = body.name.strip()
        if body.clear_parent:
            c.parent_id = None
        elif body.parent_id is not None:
            if body.parent_id == c.id:
                raise E.bad("PARENT_INVALID", "Kategoriya o'ziga ota bo'lmaydi")
            c.parent_id = (await _category(session, ctx, body.parent_id)).id
        touch(c)
        await session.flush()
        emit(ctx, session, "catalog.changed", payload={"category_id": c.id})
        return 200, category_out(c)
    return await idempotent(request, session, ctx, body, run)


# ---------- tovarlar ----------
def product_out(p: Product) -> dict:
    return {"id": p.id, "external_id": p.external_id, "category_id": p.category_id, "name": p.name, "unit": p.unit,
            "sku": p.sku, "is_active": p.is_active, "company_id": p.company_id, "version": row_version(p)}


async def _product(session: AsyncSession, ctx: Ctx, product_id: int, *, lock: bool = False) -> Product:
    q = select(Product).where(Product.id == product_id, Product.deleted_at.is_(None))
    if lock:
        q = q.with_for_update().execution_options(populate_existing=True)
    p = (await session.execute(q)).scalar_one_or_none()
    if p is None or not _company_ok(ctx, p.company_id):
        raise E.not_found("Tovar topilmadi")
    return p


@router.get("/catalog/products/by-external/{external_id}", summary="Tovar external_id bo'yicha")
async def product_by_external(
    external_id: str,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("catalog.read")
    p = (await session.execute(select(Product).where(Product.external_id == external_id, Product.deleted_at.is_(None)))).scalar_one_or_none()
    if p is None or not _company_ok(ctx, p.company_id):
        raise E.not_found("Tovar topilmadi")
    return product_out(p)


@router.post("/catalog/products", status_code=201, summary="Tovar (taom) yaratish (spec v2 U11)")
async def create_product(
    body: CatalogProductIn, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """Kompaniya tovari (mavjud `products` jadvali). Narx alohida (`PUT …/price`) — narxsiz tovar menyuda ko'rinmaydi.
    `external_id` takror — mavjud tovar (200)."""
    ctx = await resolve_ctx(session, user, branch_id, need_branch=False)
    ctx.require("catalog.manage")

    async def run(op):
        existing = (await session.execute(select(Product).where(Product.external_id == body.external_id))).scalar_one_or_none()
        if existing is not None:
            if existing.company_id != ctx.company_id or existing.deleted_at is not None:
                raise E.conflict("EXTERNAL_ID_TAKEN", "Bu external_id boshqa yozuvda ishlatilgan")
            return 200, product_out(existing)
        if body.category_id is not None:
            await _category(session, ctx, body.category_id)
        p = Product(external_id=body.external_id, name=body.name.strip(), category_id=body.category_id, unit=body.unit.strip(),
                    sku=(body.sku or None), is_active=body.is_active, company_id=ctx.company_id)
        try:
            async with session.begin_nested():
                session.add(p)
                await session.flush()
        except IntegrityError:
            raise E.conflict("EXTERNAL_ID_TAKEN", "Bu external_id boshqa yozuvda ishlatilgan")
        emit(ctx, session, "catalog.changed", payload={"product_id": p.id})
        return 201, product_out(p)
    return await idempotent(request, session, ctx, body, run, resource=("product", lambda p: p["id"]))


@router.patch("/catalog/products/{product_id}", summary="Tovar tahriri (spec v2 U11)")
async def patch_product(
    product_id: int, body: CatalogProductPatch, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """Faqat kompaniya tovari; `is_active: false` — kompaniya bo'yicha (hamma filial). Filialda taklif qilish/qilmaslik —
    filial narxi va oshxona sozlamasi orqali (global o'chirishga aylanmaydi)."""
    ctx = await resolve_ctx(session, user, branch_id, need_branch=False)
    ctx.require("catalog.manage")

    async def run(op):
        p = await _product(session, ctx, product_id, lock=True)
        _editable(ctx, p, "tovar")
        check_row_version(p, body.expected_version, "Tovar")
        if body.name is not None:
            p.name = body.name.strip()
        if body.clear_category:
            p.category_id = None
        elif body.category_id is not None:
            p.category_id = (await _category(session, ctx, body.category_id)).id
        if body.unit is not None:
            p.unit = body.unit.strip()
        if body.sku is not None:
            p.sku = body.sku or None
        if body.is_active is not None:
            p.is_active = body.is_active
        touch(p)
        await session.flush()
        emit(ctx, session, "catalog.changed", payload={"product_id": p.id})
        return 200, product_out(p)
    return await idempotent(request, session, ctx, body, run)


# ---------- filial narxi ----------
async def _branch_price(session: AsyncSession, product_id: int, branch_id: int, *, lock: bool = False) -> Optional[Price]:
    q = select(Price).where(Price.product_id == product_id, Price.branch_id == branch_id)
    if lock:
        q = q.with_for_update().execution_options(populate_existing=True)
    return (await session.execute(q)).scalar_one_or_none()


def price_out(product_id: int, branch_id: int, row: Optional[Price]) -> dict:
    active = row is not None and row.deleted_at is None
    return {"product_id": product_id, "branch_id": branch_id, "price": money_str(row.price) if active else None,
            "currency": (row.currency or "UZS") if active else "UZS", "version": row_version(row) if active else 0}


@router.get("/catalog/products/{product_id}/price", summary="Filial narxi (spec v2 U11)")
async def get_branch_price(
    product_id: int,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("catalog.read")
    await _product(session, ctx, product_id)
    return price_out(product_id, ctx.branch_id, await _branch_price(session, product_id, ctx.branch_id))


@router.put("/catalog/products/{product_id}/price", summary="Filial narxini o'rnatish — versiyali (spec v2 U11)")
async def put_branch_price(
    product_id: int, body: BranchPricePut, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
):
    """Filialda narx yo'q — `expected_version: 0`. Versiya `updated_at` dan: eski v1/retail/1C narx yozuvi ham uni
    o'zgartiradi — v2 yozuvi ular bilan to'qnashsa 409 VERSION_CONFLICT. Har o'zgarish tarixga yoziladi."""
    ctx = await resolve_ctx(session, user, body.branch_id)
    ctx.require("prices.manage")

    async def run(op):
        await _product(session, ctx, product_id)
        row = await _branch_price(session, product_id, ctx.branch_id, lock=True)
        active = row is not None and row.deleted_at is None
        current = row_version(row) if active else 0
        if int(body.expected_version) != current:
            raise E.conflict("VERSION_CONFLICT", "Narx yangilangan (boshqa yo'l bilan ham bo'lishi mumkin). Qayta yuklang.",
                             {"current_version": current})
        old = q2(row.price) if active else None
        if row is None:
            row = Price(product_id=product_id, branch_id=ctx.branch_id, company_id=ctx.company_id, price=q2(body.price), currency=body.currency)
            session.add(row)
        else:
            row.price, row.currency, row.deleted_at = q2(body.price), body.currency, None
            row.company_id = row.company_id or ctx.company_id
        # Narx so'mda yozildi — 1C dan valyutada kelgan bo'lsa ham endi so'mdagi narx (kurs o'zgarishi unga tegmaydi)
        row.price_cur = row.price_currency = row.currency_rate = None
        touch(row)
        await session.flush()
        out = price_out(product_id, ctx.branch_id, row)
        session.add(KitchenPriceHistory(product_id=product_id, branch_id=ctx.branch_id, old_price=old, new_price=q2(body.price),
                                        currency=body.currency, actor_id=ctx.user_id, reason=body.reason.strip(),
                                        price_version=out["version"], operation_id=op))
        emit(ctx, session, "catalog.changed", payload={"product_id": product_id, "price": True})
        return 200, out
    return await idempotent(request, session, ctx, body, run)


@router.get("/catalog/products/{product_id}/price-history", response_model=Page, summary="Filial narxi tarixi (spec v2 U11)")
async def price_history(
    product_id: int,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None), cursor: Optional[str] = Query(None), limit: int = Query(50, ge=1, le=100),
):
    """Yangisi birinchi. Faqat v2 orqali qilingan o'zgarishlar (retail/1C narx yozuvi o'z tarixida)."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("prices.manage")
    await _product(session, ctx, product_id)
    q = select(KitchenPriceHistory).where(KitchenPriceHistory.product_id == product_id, KitchenPriceHistory.branch_id == ctx.branch_id)
    after = decode_cursor(cursor)
    if after is not None:
        q = q.where(KitchenPriceHistory.id < after)
    rows, nxt = page((await session.execute(q.order_by(KitchenPriceHistory.id.desc()).limit(limit + 1))).scalars().all(), limit)
    return Page(items=[{"id": h.id, "old_price": money_str(h.old_price) if h.old_price is not None else None, "new_price": money_str(h.new_price),
                        "currency": h.currency, "actor_id": h.actor_id, "reason": h.reason, "changed_at": iso(h.created_at),
                        "version": h.price_version} for h in rows], next_cursor=nxt)


# ---------- menyu (U14) ----------
@router.get("/menu", response_model=Page, summary="Menyu proyeksiyasi — narx, oshxona sozlamasi, mavjudlik, rasm (spec v2 U14)")
async def menu(
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None), category_id: Optional[int] = Query(None), station_id: Optional[int] = Query(None),
    search: Optional[str] = Query(None, max_length=100), cursor: Optional[str] = Query(None), limit: int = Query(50, ge=1, le=200),
    include_composite: bool = Query(False, description="CR10: tarkibli taomlarni ham berish (`composite` bloki bilan)"),
):
    """Filialda narxi bor faol taomlar (narx serverdan: filial → kompaniya → umumiy). Har birida oshxona sozlamasi (bo'lim,
    qadam, FINITE/ON_DEMAND), ochiq kundagi mavjud miqdor (FINITE) va rasm: v2 rasm (imzolangan thumbnail, muddati bilan)
    yoki tovarning standart rasmi; rasm yo'q — `image: null`. Bitta so'rov — har taomga alohida HTTP shart emas (N+1 yo'q).
    Tarkibli taom (CR10) standart holatda BERILMAYDI — tarkibni bilmaydigan klient uni oddiy narxda sotmasin;
    `include_composite=true` bilan beriladi: `price_kind: "FROM"`, `price` — boshlang'ich narx, `composite` —
    `{configuration_version, base_mode, price_from}`. Oddiy taomda `price_kind: "FIXED"`, `composite: null`."""
    from apps.kitchen.v2 import composition as C
    from apps.kitchen.v2.routes_images import signed_url
    from apps.product.images import image_urls, version_of

    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("catalog.read")
    prices = await effective_prices(session, ctx.tenant_id, ctx.branch_id)
    configs = await C.load_configs(session, ctx.branch_id)
    ids = [pid for pid, price in prices.items() if q2(price) > 0 and pid not in configs]
    if include_composite is True:          # to'g'ridan-to'g'ri chaqiruvda standart qiymat — Query obyekti
        ids += [pid for pid, cfg in configs.items() if q2(C.price_from(cfg, prices)) > 0]
    if not ids:
        return Page(items=[], next_cursor=None)
    q = select(Product).where(Product.id.in_(ids), Product.deleted_at.is_(None), Product.is_active.is_(True))
    if category_id is not None:
        q = q.where(Product.category_id == category_id)
    if search:
        q = q.where(Product.name.ilike(f"%{search.strip()}%"))
    after = decode_cursor(cursor)
    if after is not None:
        q = q.where(Product.id > after)
    settings_all = await D.settings_for(session, ctx.branch_id, ids)
    if station_id is not None:
        q = q.where(Product.id.in_([pid for pid, st in settings_all.items() if st.station_id == station_id] or [-1]))
    rows, nxt = page((await session.execute(q.order_by(Product.id).limit(limit + 1))).scalars().all(), limit)
    pids = [p.id for p in rows]
    day = await D.get_open_day(session, ctx.branch_id)
    balances = {}
    if day is not None and pids:
        from apps.kitchen.v2.models import KitchenDayBalance
        balances = {b.product_id: b for b in (await session.execute(select(KitchenDayBalance).where(
            KitchenDayBalance.day_id == day.id, KitchenDayBalance.product_id.in_(pids)))).scalars().all()}
    images = {}
    if pids:
        images = {i.attached_product_id: i for i in (await session.execute(select(KitchenImage).where(
            KitchenImage.attached_product_id.in_(pids), KitchenImage.branch_id == ctx.branch_id, KitchenImage.status == "READY"))).scalars().all()}
    from apps.kitchen.v2.transport import now_utc
    from apps.kitchen.v2.routes_images import VIEW_TTL
    exp_dt = now_utc() + VIEW_TTL
    exp = int(exp_dt.timestamp())
    items = []
    for p in rows:
        st = settings_all.get(p.id)
        mode = st.availability_mode if st else "ON_DEMAND"
        bal = balances.get(p.id)
        img = images.get(p.id)
        image = None
        if img is not None and ctx.tenant_id is not None:
            image = {"id": img.id, "version": img.version, "source": "KITCHEN",
                     "thumbnail_url": signed_url(ctx.tenant_id, img.id, "thumb", exp=exp)[0],
                     "url": signed_url(ctx.tenant_id, img.id, "large", exp=exp)[0], "expires_at": iso(exp_dt)}
        elif getattr(p, "image_updated_at", None):
            large, thumb = image_urls(ctx.tenant_id, p.id, p.image_updated_at)
            image = {"id": None, "version": version_of(p.image_updated_at), "source": "PRODUCT", "thumbnail_url": thumb,
                     "url": large, "expires_at": None}
        cfg = configs.get(p.id)
        items.append({
            "id": p.id, "external_id": p.external_id, "name": p.name, "category_id": p.category_id, "unit": p.unit,
            "price": money_str(C.price_from(cfg, prices) if cfg is not None else prices[p.id]), "currency": "UZS",
            "price_kind": "FROM" if cfg is not None else "FIXED",
            "composite": {"configuration_version": int(cfg.comp.version), "base_mode": cfg.comp.base_mode,
                          "price_from": money_str(C.price_from(cfg, prices))} if cfg is not None else None,
            "station_id": st.station_id if st else None, "qty_step": str(st.qty_step if st else Decimal("1.000")),
            "availability_mode": mode,
            "available": (str(D.q3(bal.available)) if bal is not None else "0.000") if (mode == "FINITE" and day is not None) else None,
            "image": image,
        })
    return Page(items=items, next_cursor=nxt)


# ---------- mijozlar ----------
def customer_out(c: Customer) -> dict:
    return {"id": c.id, "external_id": c.external_id, "name": c.name, "phone": c.phone_number, "address": c.address,
            "balance": money_str(c.balance or 0), "version": row_version(c)}


async def _customer(session: AsyncSession, ctx: Ctx, customer_id: int, *, lock: bool = False) -> Customer:
    q = select(Customer).where(Customer.id == customer_id, Customer.deleted_at.is_(None))
    if lock:
        q = q.with_for_update().execution_options(populate_existing=True)
    c = (await session.execute(q)).scalar_one_or_none()
    if c is None or not (ctx.is_platform or c.company_id == ctx.company_id):
        raise E.not_found("Mijoz topilmadi")
    return c


def _phone(raw: Optional[str]) -> Optional[str]:
    if raw is None or not raw.strip():
        return None
    from fastapi import HTTPException

    from apps.customer.mobile_service import normalize_phone
    try:
        return normalize_phone(raw)
    except HTTPException:
        raise E.bad("PHONE_INVALID", "Telefon raqami noto'g'ri (+998XXXXXXXXX)")


@router.get("/customers/by-external/{external_id}", summary="Mijoz external_id bo'yicha (spec v2 U11)")
async def customer_by_external(
    external_id: str,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("customers.read")
    c = (await session.execute(select(Customer).where(Customer.external_id == external_id, Customer.deleted_at.is_(None)))).scalar_one_or_none()
    if c is None or not (ctx.is_platform or c.company_id == ctx.company_id):
        raise E.not_found("Mijoz topilmadi")
    return customer_out(c)


@router.post("/customers", status_code=201, summary="Mijoz yaratish (spec v2 U11)")
async def create_customer(
    body: CustomerIn, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """Kompaniya mijozi (mavjud `customers` jadvali, qarz limiti yo'q). `external_id` takror — mavjud mijoz (200); telefon/
    nom bir xilligi dublikat deb hisoblanmaydi. Telefon bo'lsa mijoz ilovasi hisobi bog'lanadi (retail kabi, fon'da).
    CASHIER yaratadi; tahrir — menejer/egasi."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("customers.create")
    created: dict = {}

    async def run(op):
        existing = (await session.execute(select(Customer).where(Customer.external_id == body.external_id))).scalar_one_or_none()
        if existing is not None:
            if existing.company_id != ctx.company_id or existing.deleted_at is not None:
                raise E.conflict("EXTERNAL_ID_TAKEN", "Bu external_id boshqa yozuvda ishlatilgan")
            return 200, customer_out(existing)
        c = Customer(external_id=body.external_id, name=body.name.strip(), phone_number=_phone(body.phone),
                     address=(body.address or None), company_id=ctx.company_id)
        try:
            async with session.begin_nested():
                session.add(c)
                await session.flush()
        except IntegrityError:
            raise E.conflict("EXTERNAL_ID_TAKEN", "Bu external_id boshqa yozuvda ishlatilgan")
        created.update(id=c.id, phone=c.phone_number, name=c.name)
        return 201, customer_out(c)
    resp = await idempotent(request, session, ctx, body, run, resource=("customer", lambda p: p["id"]))
    if created.get("phone"):
        from apps.customer.mobile_service import ensure_account_and_link
        from config.tasks import spawn
        spawn(ensure_account_and_link(created["phone"], ctx.tenant_id or 0, created["id"], created["name"]))
    return resp


@router.patch("/customers/{customer_id}", summary="Mijoz tahriri (spec v2 U11)")
async def patch_customer(
    customer_id: int, body: CustomerPatch, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """Menejer/egasi. Versiya `updated_at` dan — retail/1C tahriri bilan to'qnashuv aniqlanadi."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("customers.edit")

    async def run(op):
        c = await _customer(session, ctx, customer_id, lock=True)
        check_row_version(c, body.expected_version, "Mijoz")
        if body.name is not None:
            c.name = body.name.strip()
        if body.phone is not None:
            c.phone_number = _phone(body.phone)
        if body.address is not None:
            c.address = body.address or None
        touch(c)
        await session.flush()
        return 200, customer_out(c)
    return await idempotent(request, session, ctx, body, run)
