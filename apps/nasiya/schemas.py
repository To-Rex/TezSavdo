"""Nasiya savdo API sxemalari (panel JSON va mobil API uchun)."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, Field


class TariffIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    percent: Decimal = Field(ge=0)
    months: int = Field(ge=1)
    external_id: Optional[str] = Field(None, max_length=100)
    is_active: bool = True


class InstallmentItemIn(BaseModel):
    product_id: int
    quantity: Decimal = Field(gt=0)
    # Bir dona asosiy narx (1C `ЦенаСтандарт`). Berilmasa — do'kon narxi (`prices`) olinadi.
    price: Optional[Decimal] = Field(None, gt=0)


class InstallmentPaymentIn(BaseModel):
    payment_type: str = "CASH"
    amount: Decimal = Field(gt=0)
    cashbox_id: Optional[int] = None


class InstallmentCreate(BaseModel):
    external_id: Optional[str] = Field(None, max_length=100)
    sale_external_id: Optional[str] = Field(None, max_length=100)
    customer_id: int
    tariff_id: Optional[int] = None
    percent: Optional[Decimal] = None
    months: Optional[int] = Field(None, ge=1)
    first_payment_date: date
    branch_id: Optional[int] = None
    warehouse_id: Optional[int] = None
    cashbox_id: Optional[int] = None
    items: list[InstallmentItemIn] = Field(min_length=1)
    payments: list[InstallmentPaymentIn] = []
    comment: Optional[str] = Field(None, max_length=500)
    marking_codes: list[str] = []
    sold_at: Optional[datetime] = None


class InstallmentPayIn(BaseModel):
    amount: Decimal = Field(gt=0)
    payment_type: Optional[str] = None
    cashbox_id: Optional[int] = None
    note: Optional[str] = Field(None, max_length=500)


class InstallmentPreviewIn(BaseModel):
    tariff_id: Optional[int] = None
    percent: Optional[Decimal] = None
    months: Optional[int] = Field(None, ge=1)
    first_payment_date: date
    branch_id: Optional[int] = None
    customer_id: Optional[int] = None
    items: list[InstallmentItemIn] = Field(min_length=1)
    payments: list[InstallmentPaymentIn] = []


class TagGenerateIn(BaseModel):
    count: int = Field(default=1, ge=1, le=10000)
    doc_id: Optional[str] = Field(None, max_length=100)


class TagUploadIn(BaseModel):
    tags: Optional[list] = None
    codes: Optional[list] = None
    text: Optional[str] = None
    doc_id: Optional[str] = Field(None, max_length=100)
    imei1: Optional[str] = None
    imei2: Optional[str] = None
    created_at: Optional[str] = None
    count: Optional[int] = Field(None, ge=1, le=10000)


class TagUpdateIn(BaseModel):
    doc_id: Optional[str] = Field(None, max_length=100)
    imei1: Optional[str] = None
    imei2: Optional[str] = None
    created_at: Optional[str] = None
