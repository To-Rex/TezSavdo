from datetime import datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from apps.customer.models import CustomerTransactionType


class CustomerBase(BaseModel):
    name: str
    external_id: Optional[str] = None
    phone_number: Optional[str] = None
    card_number: Optional[str] = None
    address: Optional[str] = None
    company_id: Optional[int] = None


class CustomerVia1CCreate(BaseModel):
    """Mijozni avval 1C da ochib, keyin MXSell ga yozish uchun.

    Maydonlar 1C ning `add_client` interfeysi bilan bir xil nomlanadi.
    """

    client_name: str = Field(min_length=1, max_length=255)
    address: Optional[str] = None
    phone: Optional[str] = None
    comment: Optional[str] = None
    card_number: Optional[str] = None


class CustomerCreate(CustomerBase):
    pass


class CustomerUpdate(BaseModel):
    name: Optional[str] = None
    external_id: Optional[str] = None
    phone_number: Optional[str] = None
    card_number: Optional[str] = None
    company_id: Optional[int] = None


class CustomerBalanceResponse(BaseModel):
    currency: str
    amount: Decimal

    model_config = ConfigDict(from_attributes=True)


class CustomerResponse(CustomerBase):
    id: int
    balance: Decimal
    created_at: datetime
    updated_at: Optional[datetime] = None
    deleted_at: Optional[datetime] = None
    balances: list[CustomerBalanceResponse] = []

    model_config = ConfigDict(from_attributes=True)


class CustomerTransactionCreate(BaseModel):
    customer_id: int
    transaction_type: CustomerTransactionType
    amount: Decimal
    # Qarz to'lovi qaysi kassaga tushdi va qanday to'landi (ixtiyoriy —
    # berilmasa kassirning filialidagi yagona kassa olinadi)
    cashbox_id: Optional[int] = None
    payment_type: Optional[str] = None
    currency: Optional[str] = None
    sale_id: Optional[int] = None
    note: Optional[str] = None


class CustomerTransactionResponse(BaseModel):
    id: int
    customer_id: int
    customer_external_id: Optional[str] = None
    sale_external_id: Optional[str] = None
    currency: str = "UZS"
    cashbox_id: Optional[int] = None
    cashbox_external_id: Optional[str] = None
    payment_type: Optional[str] = None
    transaction_type: CustomerTransactionType
    amount: Decimal
    sale_id: Optional[int] = None
    note: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
