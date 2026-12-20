import asyncio
from datetime import datetime

from pydantic import BaseModel, Field
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload, with_loader_criteria

from apps.base.scoping import (
    bind_company,
    check_company_field,
    company_ok,
    is_superadmin,
    scope_company,
    price_row_visible,
    scope_prices,
    scope_products,
)
from apps.branch.models import Branch
from apps.company.models import Company
from apps.product.models import Brand, Category, Price, Product, ProductBarcode
from apps.product.schemas import (
    BarcodeCreate,
    BrandCreate,
    BrandResponse,
    BrandUpdate,
    CategoryCreate,
    CategoryResponse,
    CategoryUpdate,
    PriceResponse,
    PriceUpsert,
    ProductCreate,
    ProductResponse,
    ProductUpdate,
    ProductLookupResponse,
)
from apps.user.di import get_current_user_by_token
from apps.user.models import User, UserType
from config.database import get_async_session
from config.redis import cache_delete, cache_get, cache_set
from config.limits import clamp_limit
from config.tasks import spawn

router = APIRouter(
    prefix="/products",
    tags=["Products"],
)

BARCODE_CACHE_PREFIX = "retail:barcode:"


def barcode_cache_key(barcode: str) -> str:
    """Kesh kaliti tenant bo'yicha — har kompaniyaning o'z tovarlari."""
    from config import tenancy

    return f"{BARCODE_CACHE_PREFIX}{tenancy.effective_tenant_id() or 0}:{barcode}"
BARCODE_CACHE_TTL = 600

_WRITE_ROLES = [UserType.SUPERADMIN, UserType.ADMIN, UserType.MANAGER, UserType.WAREHOUSE]


def _require_write(current_user: User):
    if current_user.user_type not in _WRITE_ROLES:
        raise HTTPException(status_code=403, detail="Not enough permissions")


def _product_query():
    # deleted_at IS NULL — soft delete: o'chirilganlar oddiy so'rovlarda
    # ko'rinmaydi. Narx qatorlari uchun ham xuddi shunday: arxivlangan narx
    # javobga ham, barcode keshiga ham tushmaydi.
    return (
        select(Product)
        .options(
            selectinload(Product.barcodes),
            selectinload(Product.prices),
            with_loader_criteria(Price, Price.deleted_at.is_(None), include_aliases=True),
        )
        .where(Product.deleted_at.is_(None))
    )


# ---------- Categories ----------
@router.post("/categories", response_model=CategoryResponse, status_code=status.HTTP_201_CREATED)
async def create_category(
    data: CategoryCreate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    _require_write(current_user)
    payload = data.model_dump()
    payload["company_id"] = bind_company(current_user, payload.get("company_id"))
    category = Category(**payload)
    session.add(category)
    await session.commit()
    await session.refresh(category)
    return category


@router.get("/categories", response_model=list[CategoryResponse])
async def list_categories(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    skip: int = 0,
    limit: int = 200,
):
    limit = clamp_limit(limit)
    query = scope_company(
        select(Category).where(Category.deleted_at.is_(None)), Category, current_user
    )
    # id bo'yicha barqaror tartib: kassa ro'yxatni sahifalab (skip/limit) oladi — sahifalar orasida yozuv tushib qolmasin
    result = await session.execute(query.order_by(Category.id).offset(skip).limit(limit))
    return result.scalars().all()


@router.put("/categories/{category_id}", response_model=CategoryResponse)
async def update_category(
    category_id: int,
    data: CategoryUpdate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    _require_write(current_user)
    result = await session.execute(select(Category).where(Category.id == category_id))
    category = result.scalar_one_or_none()
    if not category or not company_ok(current_user, category.company_id):
        raise HTTPException(status_code=404, detail="Category not found")
    payload = data.model_dump(exclude_unset=True)
    check_company_field(current_user, payload)
    for field, value in payload.items():
        setattr(category, field, value)
    await session.commit()
    await session.refresh(category)
    return category


@router.delete("/categories/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_category(
    category_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    if current_user.user_type != UserType.SUPERADMIN:
        raise HTTPException(status_code=403, detail="Only superadmin can delete categories")
    result = await session.execute(select(Category).where(Category.id == category_id))
    category = result.scalar_one_or_none()
    if not category:
        raise HTTPException(status_code=404, detail="Category not found")
    category.deleted_at = datetime.now()
    await session.commit()


# ---------- Brands ----------
@router.post("/brands", response_model=BrandResponse, status_code=status.HTTP_201_CREATED)
async def create_brand(
    data: BrandCreate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    _require_write(current_user)
    payload = data.model_dump()
    payload["company_id"] = bind_company(current_user, payload.get("company_id"))
    brand = Brand(**payload)
    session.add(brand)
    await session.commit()
    await session.refresh(brand)
    return brand


@router.get("/brands", response_model=list[BrandResponse])
async def list_brands(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    skip: int = 0,
    limit: int = 200,
):
    limit = clamp_limit(limit)
    query = scope_company(select(Brand), Brand, current_user)
    # id bo'yicha barqaror tartib (kassa brend nomlarini sahifalab oladi)
    result = await session.execute(query.order_by(Brand.id).offset(skip).limit(limit))
    return result.scalars().all()


@router.put("/brands/{brand_id}", response_model=BrandResponse)
async def update_brand(
    brand_id: int,
    data: BrandUpdate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    _require_write(current_user)
    result = await session.execute(select(Brand).where(Brand.id == brand_id))
    brand = result.scalar_one_or_none()
    if not brand or not company_ok(current_user, brand.company_id):
        raise HTTPException(status_code=404, detail="Brand not found")
    payload = data.model_dump(exclude_unset=True)
    check_company_field(current_user, payload)
    for field, value in payload.items():
        setattr(brand, field, value)
    await session.commit()
    await session.refresh(brand)
    return brand


# ---------- Prices ----------
@router.post("/prices", response_model=PriceResponse)
async def upsert_price(
    data: PriceUpsert,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    _require_write(current_user)
    product_result = await session.execute(
        _product_query().where(Product.id == data.product_id)
    )
    product = product_result.scalar_one_or_none()
    if not product or not company_ok(current_user, product.company_id):
        raise HTTPException(status_code=400, detail="Product not found")

    # Narx kimga tegishli: filial ko'rsatilsa — filial kompaniyasi,
    # aks holda token kompaniyasi (SUPERADMIN kompaniyasiz -> umumiy narx)
    price_company_id = current_user.company_id
    if data.branch_id is not None:
        branch = await session.scalar(select(Branch).where(Branch.id == data.branch_id))
        if not branch or not company_ok(current_user, branch.company_id):
            raise HTTPException(status_code=400, detail="Branch not found")
        if branch.company_id is not None:
            price_company_id = branch.company_id

    price_query = select(Price).where(Price.product_id == data.product_id)
    if data.branch_id is None:
        price_query = price_query.where(
            Price.branch_id.is_(None),
            Price.company_id.is_(None) if price_company_id is None
            else Price.company_id == price_company_id,
        )
    else:
        price_query = price_query.where(Price.branch_id == data.branch_id)
    result = await session.execute(price_query)
    price = result.scalar_one_or_none()
    # Valyutadagi narx (docs/MULTI_CURRENCY.md 11): so'mdan boshqa `currency` amaldagi kurs bilan so'mga o'giriladi;
    # kurs yuklanmagan / kod noto'g'ri — 400, narx yozilmaydi. So'mda — avvalgidek.
    from apps.currency import prices as price_currency
    try:
        converted = await price_currency.convert(
            price_currency.RateBook(session), company_id=price_company_id, branch_id=data.branch_id,
            currency=data.currency, amount=data.price)
    except price_currency.PriceCurrencyError as e:
        raise HTTPException(status_code=400, detail={"code": e.code, "message": str(e)})
    if price is None:
        price = Price(product_id=data.product_id, branch_id=data.branch_id, price=data.price,
                      currency=data.currency, company_id=price_company_id)
        session.add(price)
    price_currency.apply(price, converted, price=data.price, currency=data.currency)

    # Narx product ichida nested sync bo'ladi — POS delta sync ko'rishi uchun
    # ota yozuvni ham "touch" qilamiz va barcode keshini tozalaymiz
    product.updated_at = datetime.now()
    await session.commit()
    for bc in product.barcodes:
        await cache_delete(barcode_cache_key(bc.barcode))
    await session.refresh(price)
    return price


@router.get("/prices", response_model=list[PriceResponse])
async def list_prices(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    product_id: int | None = None,
    branch_id: int | None = None,
    skip: int = 0,
    limit: int = 500,
):
    limit = clamp_limit(limit)
    query = scope_prices(select(Price), current_user)
    if product_id is not None:
        query = query.where(Price.product_id == product_id)
    if branch_id is not None:
        query = query.where(Price.branch_id == branch_id)
    result = await session.execute(query.offset(skip).limit(limit))
    return result.scalars().all()


# ---------- Barcodes ----------
@router.post("/barcodes", response_model=ProductResponse)
async def add_barcode(
    data: BarcodeCreate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    _require_write(current_user)
    result = await session.execute(
        _product_query().where(Product.id == data.product_id)
    )
    product = result.scalar_one_or_none()
    if not product or not company_ok(current_user, product.company_id):
        raise HTTPException(status_code=404, detail="Product not found")

    existing = await session.execute(
        select(ProductBarcode).where(ProductBarcode.barcode == data.barcode)
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Barcode already exists")

    session.add(ProductBarcode(product_id=data.product_id, barcode=data.barcode))
    # Yangi barcode ham POS delta sync'ga tushishi uchun product'ni touch qilamiz
    product.updated_at = datetime.now()
    await session.commit()
    await cache_delete(barcode_cache_key(data.barcode))

    result = await session.execute(_product_query().where(Product.id == data.product_id))
    return result.scalar_one()


@router.get("/by-barcode/{barcode}", response_model=ProductResponse)
async def get_product_by_barcode(
    barcode: str,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    cache_key = barcode_cache_key(barcode)
    cached = await cache_get(cache_key)
    if cached:
        # Kesh umumiy (to'liq narx ro'yxati bilan) — kompaniya va "narxi bor"
        # tekshiruvi kesh qiymati ustida; javobda faqat ko'rinadigan narxlar
        if is_superadmin(current_user):
            return cached
        if not company_ok(current_user, cached.get("company_id")):
            raise HTTPException(status_code=404, detail="Product not found")
        my_prices = [
            p for p in cached.get("prices", []) if price_row_visible(current_user, p)
        ]
        if not my_prices:
            raise HTTPException(status_code=404, detail="Product not found")
        return {**cached, "prices": my_prices}

    # Keshga to'liq yozamiz (hamma narx qatorlari bilan), shuning uchun
    # bu yerda scope_products emas — tekshiruv yuqoridagi kesh mantiqi bilan bir xil
    result = await session.execute(
        _product_query()
        .join(ProductBarcode, ProductBarcode.product_id == Product.id)
        .where(ProductBarcode.barcode == barcode)
    )
    product = result.scalar_one_or_none()
    if not product or not company_ok(current_user, product.company_id):
        raise HTTPException(status_code=404, detail="Product not found")

    response = ProductResponse.model_validate(product)
    payload = response.model_dump(mode="json")
    spawn(cache_set(cache_key, payload, BARCODE_CACHE_TTL))
    if is_superadmin(current_user):
        return response
    my_prices = [
        p for p in payload.get("prices", []) if price_row_visible(current_user, p)
    ]
    if not my_prices:
        raise HTTPException(status_code=404, detail="Product not found")
    return {**payload, "prices": my_prices}


# ---------- Products ----------
@router.post("/", response_model=ProductResponse, status_code=status.HTTP_201_CREATED)
async def create_product(
    data: ProductCreate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Yangi tovar. `specs` — ixtiyoriy tavsiflar (o'lcham/vazn, material, rang/`colors`, kafolat, ishlab
    chiqarilgan davlat, model, qadoq, saqlash … — ro'yxat `apps/product/specs.FIELDS`); yaroqsiz qiymat 400.
    Shtrix-kodlar `barcodes`, narxlar alohida `POST /products/prices`."""
    _require_write(current_user)
    payload = data.model_dump()
    payload["company_id"] = bind_company(current_user, payload.get("company_id"))
    barcodes = payload.pop("barcodes", [])
    spec_values = payload.pop("specs", None)     # tavsiflar alohida qo'llanadi (model xossasi)

    if barcodes:
        existing = await session.execute(
            select(ProductBarcode).where(ProductBarcode.barcode.in_(barcodes))
        )
        if existing.scalars().first():
            raise HTTPException(status_code=400, detail="One of barcodes already exists")

    product = Product(**payload)
    if spec_values:
        from apps.product import specs as product_specs
        try:
            product_specs.apply(product, product_specs.normalize(spec_values))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
    session.add(product)
    await session.flush()
    for barcode in barcodes:
        session.add(ProductBarcode(product_id=product.id, barcode=barcode))
    await session.commit()

    result = await session.execute(_product_query().where(Product.id == product.id))
    return result.scalar_one()


@router.get("/lookup/{code}", response_model=ProductLookupResponse)
async def lookup_product(
    code: str,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Tovarni kod bo'yicha topish — shtrix-kod (asosiy yoki qo'shimcha),
    1C kodi (external_id) yoki TezSavdo id. Narxi kiritilmagan tovar ham
    topiladi (omborchi kirimi shunga muhtoj); faqat o'z kompaniyasi
    tovarlari, o'chirilganlar emas. Topilmasa 404."""
    code = code.strip()
    if not code:
        raise HTTPException(status_code=404, detail="Product not found")
    match = (Product.external_id == code) | Product.id.in_(
        select(ProductBarcode.product_id).where(ProductBarcode.barcode == code)
    )
    if code.isdigit() and len(code) < 10:
        match = match | (Product.id == int(code))
    query = scope_company(_product_query(), Product, current_user).where(match)
    result = await session.execute(query.order_by(Product.id).limit(1))
    product = result.scalar_one_or_none()
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    payload = ProductResponse.model_validate(product).model_dump(mode="json")
    prices = payload.get("prices", [])
    if not is_superadmin(current_user):
        prices = [p for p in prices if price_row_visible(current_user, p)]
    return {
        "id": product.id,
        "external_id": product.external_id,
        "name": product.name,
        "unit": product.unit,
        "is_weighted": product.is_weighted,
        "is_active": product.is_active,
        "barcodes": [b.barcode for b in product.barcodes],
        "prices": prices,
    }


@router.get("/", response_model=list[ProductResponse])
async def list_products(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    search: str | None = None,
    category_id: int | None = None,
    is_active: bool | None = None,
    skip: int = 0,
    limit: int = 100,
):
    limit = clamp_limit(limit)
    query = scope_products(_product_query(), current_user)
    if search:
        query = query.where(Product.name.ilike(f"%{search}%"))
    if category_id is not None:
        query = query.where(Product.category_id == category_id)
    if is_active is not None:
        query = query.where(Product.is_active == is_active)
    result = await session.execute(query.offset(skip).limit(limit))
    return result.scalars().all()


@router.get("/{product_id}", response_model=ProductResponse)
async def get_product(
    product_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    result = await session.execute(
        scope_products(_product_query().where(Product.id == product_id), current_user)
    )
    product = result.scalar_one_or_none()
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    return product


async def _scoped_product_for_image(session: AsyncSession, current_user: User, product_id: int) -> Product:
    product = (await session.execute(
        scope_products(_product_query().where(Product.id == product_id), current_user)
    )).scalar_one_or_none()
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    return product


@router.put("/{product_id}/image", response_model=ProductResponse)
async def upload_product_image(
    product_id: int,
    file: UploadFile = File(..., description="Rasm: PNG, JPEG, WEBP, GIF, BMP yoki TIFF, 10 MB gacha."),
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Tovar rasmini yuklash / almashtirish (multipart `file`). Server rasmni o'zi qayta ishlaydi:
    EXIF bo'yicha to'g'rilaydi, sifatini saqlab WEBP'ga siqadi, ikki o'lcham saqlaydi — katta (≤1200 px)
    va thumbnail (300×300). Javobda `image_url`/`thumb_url` (public, `?v=` versiya). Huquq: SUPERADMIN,
    ADMIN, MANAGER, WAREHOUSE. Mijoz ilovasi katalogi va kassa katalogi (`/sync/catalog`) shu manzillarni oladi."""
    from apps.product import images as product_images
    from config import tenancy

    _require_write(current_user)
    product = await _scoped_product_for_image(session, current_user, product_id)
    tenant_id = tenancy.current_tenant_id()
    if tenant_id is None:
        raise HTTPException(status_code=400, detail="Kompaniya (tenant) aniqlanmadi")
    data = await file.read(product_images.MAX_UPLOAD_BYTES + 1)
    await product_images.save_product_image(tenant_id, product, data, uploaded_by=getattr(current_user, "username", "") or "")
    await session.commit()
    await session.refresh(product)
    return product


@router.delete("/{product_id}/image", response_model=ProductResponse)
async def delete_product_image(
    product_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Tovarning asosiy rasmini olib tashlash (hamma o'lchamlari). Rasm yo'q bo'lsa 404. Huquq — yuklash bilan bir xil.
    Tovarda qo'shimcha rasmlar bo'lsa (galereya, `/{product_id}/images`) birinchisi asosiy bo'ladi — javobdagi
    `image_url` shu rasm; qo'shimcha rasmi yo'q tovarda avvalgidek null."""
    from apps.product import gallery as product_gallery
    from config import tenancy

    _require_write(current_user)
    product = await _scoped_product_for_image(session, current_user, product_id)
    tenant_id = tenancy.current_tenant_id()
    if tenant_id is None:
        raise HTTPException(status_code=400, detail="Kompaniya (tenant) aniqlanmadi")
    if not await product_gallery.remove_main(session, tenant_id, product) and product.image_updated_at is None:
        raise HTTPException(status_code=404, detail="Tovarda rasm yo'q")
    await session.commit()
    await session.refresh(product)
    return product


# ---------- galereya: bitta tovarga bir nechta rasm ----------
class ImageOrderIn(BaseModel):
    ids: list[int] = Field(description="Rasm id lari yangi tartibda; 0 — asosiy rasm. Birinchi turgan rasm asosiy bo'ladi.",
                           examples=[[12, 0, 15]])


async def _gallery_ctx(session: AsyncSession, current_user: User, product_id: int, *, write: bool):
    from config import tenancy

    if write:
        _require_write(current_user)
    product = await _scoped_product_for_image(session, current_user, product_id)
    tenant_id = tenancy.current_tenant_id()
    if tenant_id is None:
        raise HTTPException(status_code=400, detail="Kompaniya (tenant) aniqlanmadi")
    return product, tenant_id


@router.get("/{product_id}/images")
async def list_product_images(
    product_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Tovarning hamma rasmlari (galereya), tartibda. `items[]`: `id` (0 — asosiy rasm), `main`, `image_url` (katta,
    ≤1200 px), `thumb_url` (300×300), `card_url` (400×400, kesilmagan), `width` / `height` / `size_kb` (asosiy rasmda
    null), `created_at`. `max` — bitta tovarga rasm chegarasi, `can_add` — yana qo'shsa bo'ladimi. Manzillar public."""
    from apps.product import gallery as product_gallery

    product, tenant_id = await _gallery_ctx(session, current_user, product_id, write=False)
    return await product_gallery.state(session, tenant_id, product)


@router.post("/{product_id}/images", status_code=status.HTTP_201_CREATED)
async def add_product_image(
    product_id: int,
    file: UploadFile = File(..., description="Rasm: PNG, JPEG, WEBP, GIF, BMP yoki TIFF, 10 MB gacha."),
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Tovarga YANA BITTA rasm qo'shish (multipart `file`) — mavjud rasmlar o'zgarmaydi. Tovarda rasm bo'lmasa shu
    rasm asosiy bo'ladi. Qayta ishlash `PUT /{product_id}/image` dagi bilan bir xil (EXIF, WEBP, uch o'lcham).
    Chegaradan oshsa yoki xuddi shu rasm tovarda bor bo'lsa — 400. Javob — galereyaning yangi holati (`GET` dagi
    shakl) va `added` (`id`, `main`). Huquq: SUPERADMIN, ADMIN, MANAGER, WAREHOUSE."""
    from apps.product import gallery as product_gallery
    from apps.product import images as product_images

    product, tenant_id = await _gallery_ctx(session, current_user, product_id, write=True)
    data = await file.read(product_images.MAX_UPLOAD_BYTES + 1)
    meta = await product_gallery.add(session, tenant_id, product, data, by=getattr(current_user, "username", "") or "")
    await session.commit()
    return {**await product_gallery.state(session, tenant_id, product), "added": {"id": meta["id"], "main": meta["main"]}}


@router.put("/{product_id}/images/order")
async def order_product_images(
    product_id: int,
    data: ImageOrderIn,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Rasmlar tartibi: `ids` — rasm id lari yangi tartibda (0 — asosiy). Birinchi turgan rasm asosiy bo'ladi:
    `image_url` / `thumb_url` (katalog, kassa) shuni beradi, eski asosiy rasm galereyada qoladi (unga yangi `id`
    beriladi — javobdan o'qing). Notanish id lar tashlanadi, aytilmaganlari oxiriga qo'shiladi."""
    from apps.product import gallery as product_gallery

    product, tenant_id = await _gallery_ctx(session, current_user, product_id, write=True)
    await product_gallery.reorder(session, tenant_id, product, data.ids)
    await session.commit()
    return await product_gallery.state(session, tenant_id, product)


@router.post("/{product_id}/images/{image_id}/main")
async def make_product_image_main(
    product_id: int,
    image_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Galereyadagi rasmni asosiy qilish: u birinchi o'ringa o'tadi, avvalgi asosiy rasm galereyada qoladi (yangi `id`
    bilan). Rasm topilmasa 404. Javob — galereyaning yangi holati."""
    from apps.product import gallery as product_gallery

    product, tenant_id = await _gallery_ctx(session, current_user, product_id, write=True)
    await product_gallery.make_main(session, tenant_id, product, image_id)
    await session.commit()
    return await product_gallery.state(session, tenant_id, product)


@router.delete("/{product_id}/images/{image_id}")
async def delete_product_gallery_image(
    product_id: int,
    image_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Tovarning bitta rasmini olib tashlash. `image_id` 0 — asosiy rasm (qo'shimcha rasm bo'lsa birinchisi asosiy
    bo'ladi). Rasm topilmasa 404. Javob — galereyaning yangi holati."""
    from apps.product import gallery as product_gallery

    product, tenant_id = await _gallery_ctx(session, current_user, product_id, write=True)
    await product_gallery.remove(session, tenant_id, product, image_id)
    await session.commit()
    return await product_gallery.state(session, tenant_id, product)


def _clean_codes(values) -> list[str]:
    """Shtrix-kod ro'yxati: bo'shlar tashlanadi, normalizatsiya, takrorlar (tartib saqlanib) olib tashlanadi."""
    from apps.sync.services import _norm_code  # lazy: sync.services bu modulni import qiladi

    out: list[str] = []
    for v in values or []:
        code = _norm_code(v)
        if code and code not in out:
            out.append(code)
    return out


async def _resolve_ref_by_external(session: AsyncSession, model, ext: str, label: str) -> int | None:
    """Kategoriya/brendni 1C kodi bo'yicha id ga aylantirish; "" → None (olib tashlash)."""
    from apps.sync.services import _norm_code

    code = _norm_code(ext)
    if not code:
        return None
    row = (await session.execute(select(model.id).where(model.external_id == code))).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail=f"{label} with external_id '{ext}' not found")
    return row


async def _apply_product_update(
    session: AsyncSession, product: Product, data: ProductUpdate, current_user: User
) -> Product:
    """Tovarni tahrirlash — PUT/PATCH va by-external uchun bitta mantiq.

    Faqat yuborilgan maydonlar o'zgaradi. Kategoriya/brend 1C kodi bilan ham; external_id
    unikal; shtrix-kodlar: to'liq ro'yxat (barcodes) yoki add/remove. Haqiqiy o'zgarish
    bo'lsa updated_at yangilanadi (POS delta sync), tegishli shtrix-kod keshlari tozalanadi.
    Xato bo'lsa hech narsa o'zgarmaydi (bitta tranzaksiya)."""
    from apps.sync.services import _norm_code

    payload = data.model_dump(exclude_unset=True)
    check_company_field(current_user, payload)
    spec_values = payload.pop("specs", None)     # tavsiflar — pastda alohida tekshiriladi
    cat_ext = payload.pop("category_external_id", None)
    brand_ext = payload.pop("brand_external_id", None)
    barcodes = payload.pop("barcodes", None)
    add_bc = _clean_codes(payload.pop("add_barcodes", None))
    rem_bc = _clean_codes(payload.pop("remove_barcodes", None))

    if cat_ext is not None:
        payload["category_id"] = await _resolve_ref_by_external(session, Category, cat_ext, "Category")
    if brand_ext is not None:
        payload["brand_id"] = await _resolve_ref_by_external(session, Brand, brand_ext, "Brand")
    for field, model, label in (("category_id", Category, "Category"), ("brand_id", Brand, "Brand")):
        if payload.get(field) is not None and (await session.execute(
                select(model.id).where(model.id == payload[field]))).scalar_one_or_none() is None:
            raise HTTPException(status_code=404, detail=f"{label} {payload[field]} not found")
    for field in ("name", "unit"):
        if field in payload:
            payload[field] = (payload[field] or "").strip()
            if not payload[field]:
                raise HTTPException(status_code=400, detail=f"{field} must not be empty")
    if "external_id" in payload:
        new_ext = _norm_code(payload["external_id"]) if payload["external_id"] else None
        payload["external_id"] = new_ext
        if new_ext and new_ext != product.external_id:
            dup = (await session.execute(
                select(Product.id).where(Product.external_id == new_ext, Product.id != product.id)
            )).scalar_one_or_none()
            if dup is not None:
                raise HTTPException(status_code=409, detail=f"Product external_id '{new_ext}' already exists")
    if "company_id" in payload and payload["company_id"] is not None and (await session.execute(
            select(Company.id).where(Company.id == payload["company_id"]))).scalar_one_or_none() is None:
        raise HTTPException(status_code=400, detail="Invalid company_id")

    changed: list[str] = []
    if spec_values is not None:
        from apps.product import specs as product_specs
        try:
            clean_specs = product_specs.normalize(spec_values)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        for name, value in clean_specs.items():
            if getattr(product, name) != value:
                setattr(product, name, value)
                changed.append(name)
    for field, value in payload.items():
        if getattr(product, field) != value:
            setattr(product, field, value)
            changed.append(field)

    # --- shtrix-kodlar ---
    current = {bc.barcode: bc for bc in product.barcodes}
    if barcodes is not None:
        target = _clean_codes(barcodes)
        add_bc = [b for b in target if b not in current] + [b for b in add_bc if b not in target]
        rem_bc = [b for b in current if b not in target] + rem_bc
    rem_set = {b for b in rem_bc if b in current}
    add_list = [b for b in add_bc if b not in current or b in rem_set]
    if add_list:
        taken = (await session.execute(
            select(ProductBarcode.barcode, ProductBarcode.product_id)
            .where(ProductBarcode.barcode.in_(add_list), ProductBarcode.product_id != product.id)
        )).all()
        if taken:
            b, pid = taken[0]
            ext = (await session.execute(
                select(Product.external_id).where(Product.id == pid)
            )).scalar_one_or_none()
            raise HTTPException(status_code=400,
                                detail=f"barcode {b} belongs to another product (id={pid}, ext={ext or '-'})")
    for b in rem_set:
        await session.delete(current[b])
        changed.append("barcodes")
    for b in add_list:
        if b in rem_set:
            continue  # ham olib tashlash, ham qo'shish — o'zgarmaydi
        session.add(ProductBarcode(product_id=product.id, barcode=b))
        changed.append("barcodes")

    if changed:
        product.updated_at = datetime.now()
    await session.commit()

    for b in set(current) | set(add_list):
        await cache_delete(barcode_cache_key(b))

    result = await session.execute(
        _product_query().where(Product.id == product.id).execution_options(populate_existing=True)
    )
    return result.scalar_one()


class PackageCodeItem(BaseModel):
    id: int = Field(description="Tovar id.", examples=[101])
    package_code: str = Field(description="Fiskal o'ram / o'lchov birligi kodi (tasnif).", examples=["1306793"])


class PackageCodesIn(BaseModel):
    """Kassa fiskal moduldan (getICPCPackage) topib bergan o'ram kodlari — ommaviy yozish."""
    items: list[PackageCodeItem] = Field(min_length=1, max_length=5000)
    overwrite: bool = Field(False, description="True — bor kodni ham almashtirish; False (sukut) — faqat bo'shlarini to'ldirish.")


class PackageCodesOut(BaseModel):
    processed: int
    updated: int
    skipped: int = Field(description="Kodi allaqachon bor (overwrite=false) yoki ko'rinmaydigan tovarlar.")


@router.post("/package-codes", response_model=PackageCodesOut)
async def set_package_codes(
    data: PackageCodesIn,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """O'ram kodlarini ommaviy to'ldirish. Kassa katalogdagi kodsiz tovarlar uchun
    fiskal moduldan IKPU bo'yicha kodni tanlab, shu yerga yuboradi — keyin hamma
    kassa katalog bilan oladi va modulga qayta so'rov bermaydi. Faqat foydalanuvchi
    ko'radigan tovarlar; sukut bo'yicha bor kod ustidan yozilmaydi (1C/admin qiymati
    saqlanadi). Istisno: maydonda o'ram kodi emas, SHTRIX-KOD tursa (tovarning o'z shtrix-kodi
    yoki 12+ raqamli son) — u kod emas, kassa topgan haqiqiy kod uni almashtiradi. Kassa
    yuborgan qiymatning o'zi shtrix-kod bo'lsa — yozilmaydi."""
    from apps.fiscal.codes import not_package_code

    wanted = {i.id: i.package_code.strip() for i in data.items if i.package_code.strip()}
    if not wanted:
        return PackageCodesOut(processed=len(data.items), updated=0, skipped=len(data.items))
    rows = (await session.execute(
        scope_products(select(Product).where(Product.id.in_(wanted)), current_user)
    )).scalars().all()
    barcodes: dict[int, list[str]] = {}
    for pid, barcode in (await session.execute(
            select(ProductBarcode.product_id, ProductBarcode.barcode).where(ProductBarcode.product_id.in_([p.id for p in rows])))).all():
        barcodes.setdefault(pid, []).append(barcode)
    updated = 0
    for product in rows:
        own = barcodes.get(product.id, [])
        if not_package_code(wanted[product.id], own):
            continue
        current = (product.package_code or "").strip()
        if not data.overwrite and current and not not_package_code(current, own):
            continue
        if product.package_code != wanted[product.id]:
            product.package_code = wanted[product.id]
            updated += 1
    await session.commit()
    return PackageCodesOut(processed=len(data.items), updated=updated, skipped=len(data.items) - updated)


@router.put("/{product_id}", response_model=ProductResponse)
@router.patch("/{product_id}", response_model=ProductResponse)
async def update_product(
    product_id: int,
    data: ProductUpdate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Tovarni tahrirlash (id bo'yicha). PUT va PATCH bir xil: faqat yuborilgan maydonlar o'zgaradi.
    `specs` — tavsiflar (faqat yuborilganlari; ro'yxat `apps/product/specs.FIELDS`)."""
    _require_write(current_user)
    result = await session.execute(_product_query().where(Product.id == product_id))
    product = result.scalar_one_or_none()
    if not product or not company_ok(current_user, product.company_id):
        raise HTTPException(status_code=404, detail="Product not found")
    return await _apply_product_update(session, product, data, current_user)


@router.patch("/by-external/{external_id}", response_model=ProductResponse)
@router.put("/by-external/{external_id}", response_model=ProductResponse)
async def update_product_by_external(
    external_id: str,
    data: ProductUpdate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Tovarni 1C kodi (external_id) bo'yicha tahrirlash — 1C/integratsiya uchun server id kerak emas.
    `specs` — tavsiflar (faqat yuborilganlari o'zgaradi)."""
    from apps.sync.services import _norm_code

    _require_write(current_user)
    code = _norm_code(external_id)
    product = None
    if code:
        result = await session.execute(_product_query().where(Product.external_id == code))
        product = result.scalar_one_or_none()
    if not product or not company_ok(current_user, product.company_id):
        raise HTTPException(status_code=404, detail=f"Product with external_id '{external_id}' not found")
    return await _apply_product_update(session, product, data, current_user)


@router.delete("/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_product(
    product_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    if current_user.user_type != UserType.SUPERADMIN:
        raise HTTPException(status_code=403, detail="Only superadmin can delete products")
    result = await session.execute(_product_query().where(Product.id == product_id))
    product = result.scalar_one_or_none()
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    for bc in product.barcodes:
        await cache_delete(barcode_cache_key(bc.barcode))
    # Soft delete — POS delta sync'da tombstone sifatida oladi
    product.deleted_at = datetime.now()
    await session.commit()
