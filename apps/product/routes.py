import asyncio
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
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
)
from apps.user.di import get_current_user_by_token
from apps.user.models import User, UserType
from config.database import get_async_session
from config.redis import cache_delete, cache_get, cache_set

router = APIRouter(
    prefix="/products",
    tags=["Products"],
)

BARCODE_CACHE_PREFIX = "retail:barcode:"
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
    query = scope_company(
        select(Category).where(Category.deleted_at.is_(None)), Category, current_user
    )
    result = await session.execute(query.offset(skip).limit(limit))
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
    query = scope_company(select(Brand), Brand, current_user)
    result = await session.execute(query.offset(skip).limit(limit))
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
    if price:
        price.price = data.price
        price.currency = data.currency
    else:
        price = Price(**data.model_dump(), company_id=price_company_id)
        session.add(price)

    # Narx product ichida nested sync bo'ladi — POS delta sync ko'rishi uchun
    # ota yozuvni ham "touch" qilamiz va barcode keshini tozalaymiz
    product.updated_at = datetime.now()
    await session.commit()
    for bc in product.barcodes:
        await cache_delete(f"{BARCODE_CACHE_PREFIX}{bc.barcode}")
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
    await cache_delete(f"{BARCODE_CACHE_PREFIX}{data.barcode}")

    result = await session.execute(_product_query().where(Product.id == data.product_id))
    return result.scalar_one()


@router.get("/by-barcode/{barcode}", response_model=ProductResponse)
async def get_product_by_barcode(
    barcode: str,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    cache_key = f"{BARCODE_CACHE_PREFIX}{barcode}"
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
    asyncio.create_task(cache_set(cache_key, payload, BARCODE_CACHE_TTL))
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
    _require_write(current_user)
    payload = data.model_dump()
    payload["company_id"] = bind_company(current_user, payload.get("company_id"))
    barcodes = payload.pop("barcodes", [])

    if barcodes:
        existing = await session.execute(
            select(ProductBarcode).where(ProductBarcode.barcode.in_(barcodes))
        )
        if existing.scalars().first():
            raise HTTPException(status_code=400, detail="One of barcodes already exists")

    product = Product(**payload)
    session.add(product)
    await session.flush()
    for barcode in barcodes:
        session.add(ProductBarcode(product_id=product.id, barcode=barcode))
    await session.commit()

    result = await session.execute(_product_query().where(Product.id == product.id))
    return result.scalar_one()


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


@router.put("/{product_id}", response_model=ProductResponse)
async def update_product(
    product_id: int,
    data: ProductUpdate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    _require_write(current_user)
    result = await session.execute(_product_query().where(Product.id == product_id))
    product = result.scalar_one_or_none()
    if not product or not company_ok(current_user, product.company_id):
        raise HTTPException(status_code=404, detail="Product not found")

    payload = data.model_dump(exclude_unset=True)
    check_company_field(current_user, payload)
    for field, value in payload.items():
        setattr(product, field, value)
    await session.commit()

    for bc in product.barcodes:
        await cache_delete(f"{BARCODE_CACHE_PREFIX}{bc.barcode}")

    result = await session.execute(_product_query().where(Product.id == product_id))
    return result.scalar_one()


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
        await cache_delete(f"{BARCODE_CACHE_PREFIX}{bc.barcode}")
    # Soft delete — POS delta sync'da tombstone sifatida oladi
    product.deleted_at = datetime.now()
    await session.commit()
