"""«Tugayotgan» tovarlar API sxemalari."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, Field


class LowStockThresholdsOut(BaseModel):
    branch_id: int
    piece: float = Field(description="Dona tovarlar uchun umumiy chegara: qoldiq shunga teng yoki kam — «kam qoldi».", examples=[5])
    weight: float = Field(description="Tarozi (kg) tovarlar uchun umumiy chegara.", examples=[2])
    version: int = Field(0, description="Sozlama versiyasi; 0 — hali o'rnatilmagan (sukut qiymatlar).")
    updated_by: Optional[str] = None
    updated_at: Optional[datetime] = None


class LowStockThresholdsIn(BaseModel):
    piece: float = Field(ge=0, le=1_000_000, description="Dona tovarlar uchun chegara.", examples=[5])
    weight: float = Field(ge=0, le=1_000_000, description="Tarozi (kg) tovarlar uchun chegara.", examples=[2])
    branch_id: Optional[int] = Field(None, description="Filialga biriktirilmagan rahbar uchun — qaysi filial.")
    note: Optional[str] = Field(None, max_length=300)


class LowStockItem(BaseModel):
    product_id: int
    external_id: Optional[str] = Field(None, description="Tovarning 1C kodi.")
    name: str
    unit: str = ""
    is_weighted: bool = False
    barcode: Optional[str] = None
    category: Optional[str] = None
    quantity: float = Field(description="Qoldiq (tanlangan omborlar yig'indisi).")
    threshold: float = Field(description="Amaldagi chegara: tovarning o'zi yoki umumiy.")
    threshold_source: str = Field(description="product — tovarning o'z minimal qoldig'i; default — umumiy chegara.")
    min_stock: Optional[float] = Field(None, description="Tovarning o'z minimal qoldig'i (bo'lmasa null).")
    status: str = Field(description="out — tugagan (≤ 0), low — kam qoldi (≤ chegara), ok — yetarli.")
    sold: float = Field(description="So'nggi `days` kunda sotilgan miqdor (shu omborlardan).")
    avg_daily: float = Field(description="Kunlik o'rtacha sotuv.")
    days_left: Optional[float] = Field(None, description="Hozirgi qoldiq necha kunga yetadi (sotuvsiz bo'lsa null).")
    last_sold_at: Optional[datetime] = None
    price: Optional[float] = Field(None, description="Sotuv narxi (filial > kompaniya > umumiy).")
    value: Optional[float] = Field(None, description="Qoldiq qiymati (qoldiq × narx).")


class LowStockWarehouse(BaseModel):
    id: int
    name: str
    external_id: Optional[str] = None
    is_main: bool = False


class LowStockOut(BaseModel):
    branch_id: int
    branch_name: str
    warehouses: list[LowStockWarehouse] = Field(description="Filialning omborlari (tanlash uchun).")
    warehouse_ids: list[int] = Field(description="Hisobga olingan omborlar: so'ralgani, bo'lmasa asosiy, u ham bo'lmasa hammasi.")
    thresholds: LowStockThresholdsOut
    days: int
    scope: str
    only_selling: bool
    counts: dict = Field(description="low — kam qolganlar (tugaganlar bilan), out — tugaganlar, selling — davrda sotilganlar, shown — ro'yxatdagi.")
    generated_at: datetime
    items: list[LowStockItem]


class MinStockItem(BaseModel):
    product_id: Optional[int] = None
    external_id: Optional[str] = Field(None, description="Tovarning 1C kodi (product_id o'rniga).")
    min_stock: Optional[Decimal] = Field(None, ge=0, le=1_000_000,
                                         description="Tovarning o'z chegarasi; null — umumiy chegaraga qaytadi.")


class MinStockIn(BaseModel):
    items: list[MinStockItem] = Field(min_length=1, max_length=5000)


class MinStockOut(BaseModel):
    updated: int
    not_found: list[str] = Field(default_factory=list)
