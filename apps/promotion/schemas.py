from datetime import datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, ConfigDict

from apps.promotion.models import DiscountType


class PromotionBase(BaseModel):
    name: str
    external_id: Optional[str] = None
    company_id: Optional[int] = None
    branch_id: Optional[int] = None
    discount_type: DiscountType = DiscountType.PERCENT
    value: Decimal
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None
    is_active: bool = True


class PromotionCreate(PromotionBase):
    product_ids: list[int] = []


class PromotionUpdate(BaseModel):
    name: Optional[str] = None
    external_id: Optional[str] = None
    company_id: Optional[int] = None
    branch_id: Optional[int] = None
    discount_type: Optional[DiscountType] = None
    value: Optional[Decimal] = None
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None
    is_active: Optional[bool] = None
    product_ids: Optional[list[int]] = None


class PromotionProductResponse(BaseModel):
    id: int
    product_id: int
    product_external_id: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class PromotionResponse(PromotionBase):
    id: int
    branch_external_id: Optional[str] = None
    created_at: datetime
    updated_at: Optional[datetime] = None
    deleted_at: Optional[datetime] = None
    products: list[PromotionProductResponse] = []

    model_config = ConfigDict(from_attributes=True)
