from datetime import datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, ConfigDict

from apps.warehouse.models import MovementType


class WarehouseBase(BaseModel):
    name: str
    external_id: Optional[str] = None
    branch_id: Optional[int] = None
    company_id: Optional[int] = None


class WarehouseCreate(WarehouseBase):
    pass


class WarehouseUpdate(BaseModel):
    name: Optional[str] = None
    external_id: Optional[str] = None
    branch_id: Optional[int] = None
    company_id: Optional[int] = None


class WarehouseResponse(WarehouseBase):
    id: int
    branch_external_id: Optional[str] = None
    created_at: datetime
    updated_at: Optional[datetime] = None
    deleted_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class StockResponse(BaseModel):
    id: int
    product_id: int
    warehouse_id: int
    product_external_id: Optional[str] = None
    warehouse_external_id: Optional[str] = None
    quantity: Decimal
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class StockAdjust(BaseModel):
    product_id: int
    warehouse_id: int
    quantity: Decimal
    movement_type: MovementType = MovementType.ADJUSTMENT
    document_type: Optional[str] = None
    document_id: Optional[str] = None
    note: Optional[str] = None


class StockTransferItem(BaseModel):
    product_external_id: Optional[str] = None
    product_id: Optional[int] = None
    quantity: Decimal


class StockTransferRequest(BaseModel):
    """Ombordan omborga ko'chirish hujjati — 1C dagi hujjat raqami bilan."""
    document_id: str
    from_warehouse_external_id: Optional[str] = None
    from_warehouse_id: Optional[int] = None
    to_warehouse_external_id: Optional[str] = None
    to_warehouse_id: Optional[int] = None
    note: Optional[str] = None
    items: list[StockTransferItem]


class StockTransferStock(BaseModel):
    product_id: int
    product_external_id: Optional[str] = None
    quantity: Decimal
    from_quantity: Decimal
    to_quantity: Decimal


class StockTransferResponse(BaseModel):
    document_id: str
    from_warehouse_external_id: Optional[str] = None
    to_warehouse_external_id: Optional[str] = None
    moved: int
    errors: list[str]
    stocks: list[StockTransferStock]


class StockMovementResponse(BaseModel):
    id: int
    product_id: int
    warehouse_id: int
    product_external_id: Optional[str] = None
    warehouse_external_id: Optional[str] = None
    quantity: Decimal
    movement_type: MovementType
    document_type: Optional[str] = None
    document_id: Optional[str] = None
    note: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
