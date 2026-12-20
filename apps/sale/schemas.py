from datetime import datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from apps.sale.models import FiscalStatus, PaymentStatus, PaymentType, SaleStatus


# ---------- Cashbox ----------
class CashboxBase(BaseModel):
    name: str
    external_id: Optional[str] = None
    branch_id: Optional[int] = None
    device_id: Optional[int] = None
    is_active: bool = True


class CashboxCreate(CashboxBase):
    pass


class CashboxUpdate(BaseModel):
    name: Optional[str] = None
    external_id: Optional[str] = None
    branch_id: Optional[int] = None
    device_id: Optional[int] = None
    is_active: Optional[bool] = None


class CashboxResponse(CashboxBase):
    id: int
    branch_external_id: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# ---------- Sale ----------
class SaleItemCreate(BaseModel):
    product_id: int
    quantity: Decimal = Field(gt=0)
    price: Decimal = Field(ge=0)
    discount: Decimal = Decimal("0")
    amount: Decimal = Field(ge=0)


class PaymentCreate(BaseModel):
    payment_type: PaymentType
    amount: Decimal = Field(gt=0)
    # Aralash to'lovda har qator o'z kassasiga tushishi mumkin.
    # Berilmasa — sotuv kassasi ishlatiladi.
    cashbox_id: Optional[int] = None


class SaleCreate(BaseModel):
    external_id: str = Field(min_length=1, max_length=100)
    branch_id: Optional[int] = None
    warehouse_id: Optional[int] = None
    cashbox_id: Optional[int] = None
    customer_id: Optional[int] = None
    total_amount: Decimal = Field(ge=0)
    discount_amount: Decimal = Decimal("0")
    sold_at: Optional[datetime] = None
    items: list[SaleItemCreate] = Field(min_length=1)
    payments: list[PaymentCreate] = []
    marking_codes: list[str] = []


class SaleItemResponse(BaseModel):
    id: int
    product_id: int
    product_external_id: Optional[str] = None
    quantity: Decimal
    price: Decimal
    discount: Decimal
    amount: Decimal

    model_config = ConfigDict(from_attributes=True)


class PaymentResponse(BaseModel):
    id: int
    payment_type: PaymentType
    amount: Decimal
    status: PaymentStatus
    cashbox_id: Optional[int] = None
    cashbox_external_id: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class SaleResponse(BaseModel):
    id: int
    external_id: str
    branch_id: Optional[int] = None
    warehouse_id: Optional[int] = None
    cashbox_id: Optional[int] = None
    # 1C kodlari — 1C sotuvni o'z filial/ombor/kassasiga bog'lashi uchun
    branch_external_id: Optional[str] = None
    warehouse_external_id: Optional[str] = None
    cashbox_external_id: Optional[str] = None
    customer_external_id: Optional[str] = None
    # Sotuvchi: 1C kodi (users.user_1c_id) va ismi
    cashier_1c_id: Optional[int] = None
    cashier_name: Optional[str] = None
    cashier_id: Optional[int] = None
    customer_id: Optional[int] = None
    total_amount: Decimal
    discount_amount: Decimal
    # Qarzga ketgan va to'langan qismlar (payments[] yig'indisi)
    debt_amount: Decimal = Decimal("0")
    paid_amount: Decimal = Decimal("0")
    status: SaleStatus
    fiscal_status: FiscalStatus
    sold_at: Optional[datetime] = None
    synced_to_1c: bool
    onec_document_id: Optional[str] = None
    # Bekor qilingan sotuv: qachon, kim ("1C" yoki foydalanuvchi) va nega
    cancelled_at: Optional[datetime] = None
    cancelled_by: Optional[str] = None
    cancel_reason: Optional[str] = None
    # Tahrir: nechinchi versiya (0 — asl), oxirgi tahrir qachon va kim
    revision: int = 0
    edited_at: Optional[datetime] = None
    edited_by: Optional[str] = None
    created_at: datetime
    items: list[SaleItemResponse] = []
    payments: list[PaymentResponse] = []

    model_config = ConfigDict(from_attributes=True)


# ---------- Sotuvni bekor qilish (storno) ----------
class SaleCancelRequest(BaseModel):
    reason: str = Field(default="", max_length=500)
    cancelled_at: Optional[datetime] = None
    # 1C dagi storno hujjati raqami (ixtiyoriy)
    onec_document_id: Optional[str] = Field(default=None, max_length=100)


class RestoredStock(BaseModel):
    product_id: int
    product_external_id: Optional[str] = None
    warehouse_id: Optional[int] = None
    warehouse_external_id: Optional[str] = None
    quantity: Decimal
    # Qaytarishdan keyingi ombor qoldig'i
    new_quantity: Optional[Decimal] = None


class ReversedPayment(BaseModel):
    payment_type: PaymentType
    amount: Decimal
    cashbox_id: Optional[int] = None
    cashbox_external_id: Optional[str] = None


class SaleCancelResponse(BaseModel):
    id: int
    external_id: str
    status: SaleStatus
    cancelled_at: Optional[datetime] = None
    cancelled_by: Optional[str] = None
    cancel_reason: Optional[str] = None
    fiscal_status: FiscalStatus
    onec_document_id: Optional[str] = None
    # Xuddi shu bekor qilish qayta kelganda: hech narsa o'zgarmaydi, True
    already_cancelled: bool = False
    restored_stocks: list[RestoredStock] = []
    reversed_payments: list[ReversedPayment] = []
    customer_debt_reversed: Decimal = Decimal("0")


# ---------- Return ----------
class ReturnItemCreate(BaseModel):
    product_id: int
    quantity: Decimal = Field(gt=0)
    price: Decimal = Field(ge=0)
    # Sotuvdagi kabi ixtiyoriy: berilmasa 0
    discount: Decimal = Decimal("0")
    amount: Decimal = Field(ge=0)


class ReturnPaymentCreate(BaseModel):
    """Pul qaysi kassadan qaytarildi. Ixtiyoriy — POS yubormasa
    qaytarish avvalgidek to'lovsiz yoziladi."""

    payment_type: PaymentType
    amount: Decimal = Field(gt=0)
    cashbox_id: Optional[int] = None


class ReturnCreate(BaseModel):
    external_id: str = Field(min_length=1, max_length=100)
    sale_id: Optional[int] = None
    sale_external_id: Optional[str] = None
    total_amount: Decimal = Field(ge=0)
    discount_amount: Decimal = Decimal("0")
    reason: Optional[str] = None
    returned_at: Optional[datetime] = None
    items: list[ReturnItemCreate] = Field(min_length=1)
    payments: list[ReturnPaymentCreate] = []


class ReturnPaymentResponse(BaseModel):
    id: int
    payment_type: PaymentType
    amount: Decimal
    status: PaymentStatus
    cashbox_id: Optional[int] = None
    cashbox_external_id: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class ReturnItemResponse(BaseModel):
    id: int
    product_id: int
    product_external_id: Optional[str] = None
    quantity: Decimal
    price: Decimal
    discount: Decimal = Decimal("0")
    amount: Decimal

    model_config = ConfigDict(from_attributes=True)


class ReturnResponse(BaseModel):
    id: int
    external_id: str
    sale_id: int
    # 1C kodlari — qaytarishni sotuv va filialga bog'lash uchun
    sale_external_id: Optional[str] = None
    branch_external_id: Optional[str] = None
    warehouse_external_id: Optional[str] = None
    cashbox_external_id: Optional[str] = None
    cashier_1c_id: Optional[int] = None
    cashier_name: Optional[str] = None
    # Sotuvdagi kabi ichki id'lar va mijoz (asl sotuvdan)
    branch_id: Optional[int] = None
    warehouse_id: Optional[int] = None
    cashbox_id: Optional[int] = None
    customer_id: Optional[int] = None
    customer_external_id: Optional[str] = None
    total_amount: Decimal
    discount_amount: Decimal = Decimal("0")
    reason: Optional[str] = None
    cashier_id: Optional[int] = None
    returned_at: Optional[datetime] = None
    synced_to_1c: bool
    onec_document_id: Optional[str] = None
    created_at: datetime
    items: list[ReturnItemResponse] = []
    payments: list[ReturnPaymentResponse] = []

    model_config = ConfigDict(from_attributes=True)


# ---------- Sotuvni tahrirlash (tarix bilan) ----------
class SaleUpdateItem(BaseModel):
    product_id: Optional[int] = None
    product_external_id: Optional[str] = None
    quantity: Decimal = Field(gt=0)
    price: Decimal = Field(ge=0)
    discount: Decimal = Decimal("0")
    # Berilmasa: quantity * price - discount
    amount: Optional[Decimal] = None


class SaleUpdatePayment(BaseModel):
    payment_type: PaymentType
    amount: Decimal = Field(gt=0)
    cashbox_id: Optional[int] = None
    cashbox_external_id: Optional[str] = None


class SaleUpdateRequest(BaseModel):
    """Faqat yuborilgan maydonlar o'zgaradi. items/payments berilsa — to'liq
    almashtiriladi (farq qoldiq va qarzga qo'llanadi)."""
    reason: str = Field(default="", max_length=500)
    # Kutilgan joriy versiya — berilsa va mos kelmasa, tahrir rad etiladi
    revision: Optional[int] = None
    customer_id: Optional[int] = None
    customer_external_id: Optional[str] = None
    clear_customer: bool = False
    sold_at: Optional[datetime] = None
    discount_amount: Optional[Decimal] = Field(default=None, ge=0)
    total_amount: Optional[Decimal] = Field(default=None, ge=0)
    items: Optional[list[SaleUpdateItem]] = Field(default=None, min_length=1)
    payments: Optional[list[SaleUpdatePayment]] = None
    onec_document_id: Optional[str] = Field(default=None, max_length=100)


class SaleStockChange(BaseModel):
    product_id: int
    product_external_id: Optional[str] = None
    warehouse_id: Optional[int] = None
    warehouse_external_id: Optional[str] = None
    # Ombor qoldig'i qancha o'zgardi: minus — qo'shimcha sotildi, plus — qaytdi
    delta: Decimal
    new_quantity: Optional[Decimal] = None


class SaleUpdateResponse(BaseModel):
    id: int
    external_id: str
    revision: int
    # Yuborilgan o'zgarishlar joriy holat bilan bir xil — hech narsa yozilmadi
    no_change: bool = False
    changed: list[str] = []
    edited_at: Optional[datetime] = None
    edited_by: Optional[str] = None
    total_amount: Decimal
    discount_amount: Decimal
    debt_amount: Decimal = Decimal("0")
    paid_amount: Decimal = Decimal("0")
    customer_id: Optional[int] = None
    customer_external_id: Optional[str] = None
    stock_changes: list[SaleStockChange] = []
    # Mijoz qarzi qancha o'zgardi (+ oshdi, − kamaydi); mijoz almashsa — yangisiniki
    customer_debt_delta: Decimal = Decimal("0")
    # Mijoz almashganda eski mijozning shu sotuvdan yopilgan qarzi
    previous_customer_debt_closed: Decimal = Decimal("0")


class SaleRevisionResponse(BaseModel):
    id: int
    revision: int
    changed_at: datetime
    changed_by: Optional[str] = None
    source: str
    reason: Optional[str] = None
    diff: dict
    before: dict
    after: dict

    model_config = ConfigDict(from_attributes=True)
