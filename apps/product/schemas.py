from datetime import datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, ConfigDict


# ---------- Category ----------
class CategoryBase(BaseModel):
    name: str
    external_id: Optional[str] = None
    parent_id: Optional[int] = None
    company_id: Optional[int] = None


class CategoryCreate(CategoryBase):
    pass


class CategoryUpdate(BaseModel):
    name: Optional[str] = None
    external_id: Optional[str] = None
    parent_id: Optional[int] = None
    company_id: Optional[int] = None


class CategoryResponse(CategoryBase):
    id: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# ---------- Brand ----------
class BrandBase(BaseModel):
    name: str
    external_id: Optional[str] = None
    company_id: Optional[int] = None


class BrandCreate(BrandBase):
    pass


class BrandUpdate(BaseModel):
    name: Optional[str] = None
    external_id: Optional[str] = None
    company_id: Optional[int] = None


class BrandResponse(BrandBase):
    id: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# ---------- Product ----------
class ProductBase(BaseModel):
    name: str
    external_id: Optional[str] = None
    sku: Optional[str] = None
    category_id: Optional[int] = None
    brand_id: Optional[int] = None
    company_id: Optional[int] = None
    unit: str = "dona"
    mxik_code: Optional[str] = None
    gtin: Optional[str] = None
    vat_rate: Decimal = Decimal("0")
    is_marked: bool = False
    is_weighted: bool = False
    is_active: bool = True


class ProductCreate(ProductBase):
    barcodes: list[str] = []


class ProductUpdate(BaseModel):
    name: Optional[str] = None
    external_id: Optional[str] = None
    sku: Optional[str] = None
    category_id: Optional[int] = None
    brand_id: Optional[int] = None
    company_id: Optional[int] = None
    unit: Optional[str] = None
    mxik_code: Optional[str] = None
    gtin: Optional[str] = None
    vat_rate: Optional[Decimal] = None
    is_marked: Optional[bool] = None
    is_weighted: Optional[bool] = None
    is_active: Optional[bool] = None


class ProductBarcodeResponse(BaseModel):
    id: int
    barcode: str

    model_config = ConfigDict(from_attributes=True)


class PriceResponse(BaseModel):
    id: int
    product_id: int
    branch_id: Optional[int] = None
    company_id: Optional[int] = None
    product_external_id: Optional[str] = None
    branch_external_id: Optional[str] = None
    price: Decimal
    currency: str
    # Tarozi PLU sloti (kompaniya bo'yicha); yo'q bo'lsa kassa external_id ni yozadi
    scale_plu: Optional[int] = None
    created_at: datetime
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class ProductResponse(ProductBase):
    id: int
    category_external_id: Optional[str] = None
    brand_external_id: Optional[str] = None
    created_at: datetime
    updated_at: Optional[datetime] = None
    deleted_at: Optional[datetime] = None
    barcodes: list[ProductBarcodeResponse] = []
    prices: list[PriceResponse] = []

    model_config = ConfigDict(from_attributes=True)


# ---------- Price ----------
class PriceUpsert(BaseModel):
    product_id: int
    branch_id: Optional[int] = None
    price: Decimal
    currency: str = "UZS"


class BarcodeCreate(BaseModel):
    product_id: int
    barcode: str
