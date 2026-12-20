from datetime import datetime
from typing import Any, Optional, Union

from pydantic import BaseModel, ConfigDict, Field

from apps.customer.schemas import CustomerResponse
from apps.product.schemas import ProductResponse
from apps.promotion.schemas import PromotionResponse
from apps.sale.schemas import ReturnCreate, SaleCancelResponse, SaleCreate, SaleUpdateResponse
from apps.sync.models import SyncEntityType, SyncOperation, SyncStatus
from apps.warehouse.schemas import StockResponse, WarehouseResponse


# ---------- POS -> Backend ----------
class PosSyncRequest(BaseModel):
    device_uuid: Optional[str] = None
    sales: list[SaleCreate] = []
    returns: list[ReturnCreate] = []


class PosSyncResultItem(BaseModel):
    external_id: str
    status: str  # created | duplicate | error
    id: Optional[int] = None
    # Xato: o'zbekcha izoh; asl texnik matn va barqaror kod alohida
    error: Optional[str] = None
    error_raw: Optional[str] = None
    code: Optional[str] = None


class PosSyncResponse(BaseModel):
    sales: list[PosSyncResultItem] = []
    returns: list[PosSyncResultItem] = []
    server_time: datetime


# ---------- Backend -> POS (katalog) ----------
class CatalogResponse(BaseModel):
    products: list[ProductResponse] = []
    stocks: list[StockResponse] = []
    warehouses: list[WarehouseResponse] = []
    customers: list[CustomerResponse] = []
    promotions: list[PromotionResponse] = []
    # Pagination: har bir kolleksiyada yana ma'lumot bor-yo'qligi.
    # Tavsiya etilgan usul — keyset: has_more=true bo'lsa POS o'sha
    # kolleksiyaning last_id sini after_id sifatida yuborib davom etadi
    # (katta hajmda ham doim tez). offset usuli ham ishlaydi (moslik uchun).
    has_more: dict[str, bool] = {}
    last_id: dict[str, Optional[int]] = {}
    limit: int
    offset: int
    server_time: datetime


# ---------- 1C -> Backend ----------
class From1CRequest(BaseModel):
    entity_type: str = Field(
        description="PRODUCT | CATEGORY | BRAND | PRICE | STOCK | STOCK_TRANSFER | WAREHOUSE | CASHBOX | BRANCH | CUSTOMER | PROMOTION | SALE_CANCEL | SALE_UPDATE"
    )
    items: list[dict[str, Any]] = Field(min_length=1)


class SyncProblem(BaseModel):
    """errors[] ning tuzilgan ko'rinishi: qaysi tur, qaysi element, nima uchun."""
    entity: Optional[str] = None   # narx, qoldiq, ko'chirish, ...
    item: Optional[str] = None     # product 1732, SALE-7821, ПМ-000045 ...
    code: str                      # BRANCH_NOT_FOUND, INSUFFICIENT_STOCK, REQUIRED_FIELDS ...
    message: str                   # o'zbekcha izoh
    raw: str                       # asl matn


class From1CResponse(BaseModel):
    entity_type: str
    processed: int
    created: int
    updated: int
    # O'zbekcha izohlar (odam o'qiydi); errors_raw — asl matn (eski integratsiyalar);
    # problems — tuzilgan ko'rinish (dastur uchun)
    errors: list[str] = []
    errors_raw: list[str] = []
    problems: list[SyncProblem] = []
    # Faqat SALE_CANCEL: har sotuv bo'yicha nima qaytgani
    # SALE_CANCEL → SaleCancelResponse, SALE_UPDATE → SaleUpdateResponse
    sales: Optional[list[Union[SaleCancelResponse, SaleUpdateResponse]]] = None


# ---------- Queue ----------
class SyncQueueResponse(BaseModel):
    id: int
    entity_type: SyncEntityType
    entity_id: int
    external_id: Optional[str] = None
    operation: SyncOperation
    status: SyncStatus
    attempts: int
    error: Optional[str] = None
    processed_at: Optional[datetime] = None
    company_id: Optional[int] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class SyncLogResponse(BaseModel):
    id: int
    entity_type: Optional[str] = None
    entity_id: Optional[str] = None
    direction: str
    status: Optional[str] = None
    message: Optional[str] = None
    company_id: Optional[int] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
