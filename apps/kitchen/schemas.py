"""Oshxona API sxemalari: xona (zal), stol, stol buyurtmasi, oshxona navbati."""
from datetime import datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

from apps.kitchen.models import KitchenItemStatus, KitchenOrderStatus
from apps.sale.schemas import PaymentCreate


# ---------- Xona (zal) ----------
class HallBase(BaseModel):
    name: str = Field(min_length=1, max_length=100, description="Xona / zal nomi; filial ichida takrorlanmaydi.", examples=["Asosiy zal"])
    branch_id: Optional[int] = Field(None, description="Filial id (GET /api/v1/branches/). Menejer uchun o'z filiali qo'yiladi; null — hamma filial uchun umumiy.", examples=[14])
    is_active: bool = Field(True, description="Nofaol xonaning stollariga buyurtma ochilmaydi.", examples=[True])
    sort_order: int = Field(0, ge=0, description="Ro'yxatdagi o'rni.", examples=[0])
    note: Optional[str] = Field(None, max_length=300, description="Izoh (ixtiyoriy).", examples=["2-qavat"])


class HallCreate(HallBase):
    """POST /api/v1/kitchen/halls — huquq: SUPERADMIN, ADMIN, MANAGER, CEO."""

    model_config = ConfigDict(json_schema_extra={"examples": [{"name": "Asosiy zal", "branch_id": 14}]})


class HallUpdate(BaseModel):
    """PUT /api/v1/kitchen/halls/{id} — faqat yuborilgan maydonlar o'zgaradi."""

    name: Optional[str] = Field(None, min_length=1, max_length=100, examples=["Yozgi ayvon"])
    branch_id: Optional[int] = Field(None, examples=[14])
    is_active: Optional[bool] = Field(None, examples=[False])
    sort_order: Optional[int] = Field(None, ge=0, examples=[1])
    note: Optional[str] = Field(None, max_length=300)


class HallResponse(HallBase):
    id: int = Field(examples=[1])
    branch_name: Optional[str] = Field(None, description="Filial nomi (server to'ldiradi).", examples=["Asosiy"])
    tables_count: int = Field(0, description="Xonadagi (o'chirilmagan) stollar soni.", examples=[12])
    busy_tables: int = Field(0, description="Hozir ochiq buyurtmasi bor stollar.", examples=[3])
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# ---------- Stol ----------
class OrderBrief(BaseModel):
    """Stol xaritasidagi ochiq buyurtma qisqacha."""

    id: int = Field(examples=[41])
    external_id: str = Field(examples=["KO-1788933224242-4"])
    opened_at: datetime
    guests: int = Field(0, examples=[2])
    total_amount: Decimal = Field(Decimal(0), description="Hozirgi hisob (so'm).", examples=[185000])
    items_count: int = Field(0, description="Faol (bekor qilinmagan) qatorlar soni.", examples=[5])
    pending_items: int = Field(0, description="Hali berilmagan taomlar (NEW/COOKING/READY).", examples=[2])
    waiter_name: Optional[str] = Field(None, examples=["Ali"])
    customer_id: Optional[int] = Field(None, examples=[None])
    customer_name: Optional[str] = Field(None, examples=[None])
    table_id: Optional[int] = Field(None, examples=[7])
    table_name: Optional[str] = Field(None, examples=["5"])
    hall_name: Optional[str] = Field(None, examples=["Asosiy zal"])
    note: Optional[str] = Field(None)


class TableBase(BaseModel):
    hall_id: int = Field(description="Xona id (GET /api/v1/kitchen/halls).", examples=[1])
    name: str = Field(min_length=1, max_length=50, description="Stol nomi / raqami; xona ichida takrorlanmaydi.", examples=["5"])
    seats: int = Field(4, ge=0, le=500, description="O'rindiq soni.", examples=[4])
    is_active: bool = Field(True, description="Nofaol stolga buyurtma ochilmaydi.", examples=[True])
    sort_order: int = Field(0, ge=0, examples=[0])
    pos_x: Optional[int] = Field(None, description="Xaritadagi joylashuv (ixtiyoriy, kassa dasturi chizadi).", examples=[120])
    pos_y: Optional[int] = Field(None, examples=[40])


class TableCreate(TableBase):
    """POST /api/v1/kitchen/tables — huquq: SUPERADMIN, ADMIN, MANAGER, CEO."""

    model_config = ConfigDict(json_schema_extra={"examples": [{"hall_id": 1, "name": "5", "seats": 4}]})


class TableUpdate(BaseModel):
    """PUT /api/v1/kitchen/tables/{id} — faqat yuborilgan maydonlar o'zgaradi."""

    hall_id: Optional[int] = Field(None, examples=[2])
    name: Optional[str] = Field(None, min_length=1, max_length=50, examples=["5A"])
    seats: Optional[int] = Field(None, ge=0, le=500, examples=[6])
    is_active: Optional[bool] = Field(None, examples=[False])
    sort_order: Optional[int] = Field(None, ge=0, examples=[2])
    pos_x: Optional[int] = Field(None)
    pos_y: Optional[int] = Field(None)


class TableResponse(TableBase):
    id: int = Field(examples=[7])
    hall_name: str = Field("", description="Xona nomi (server to'ldiradi).", examples=["Asosiy zal"])
    branch_id: Optional[int] = Field(None, description="Xonaning filiali.", examples=[14])
    status: str = Field("FREE", description="FREE — bo'sh; BUSY — ochiq buyurtmasi bor.", examples=["BUSY"])
    open_order: Optional[OrderBrief] = Field(None, description="Ochiq buyurtma (BUSY bo'lsa).")
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class MapHall(BaseModel):
    id: int
    name: str
    branch_id: Optional[int] = None
    sort_order: int = 0
    is_active: bool = True
    tables: list[TableResponse] = []


class MapResponse(BaseModel):
    """Stol xaritasi — kassa dasturining oshxona bosh ekrani."""

    branch_id: Optional[int] = Field(None, description="Qaysi filial xaritasi (so'rovdagi yoki tokendagi).")
    halls: list[MapHall] = Field([], description="Xonalar (sort_order bo'yicha), ichida stollar va ochiq buyurtmalar.")
    tables_total: int = Field(0, examples=[24])
    busy_tables: int = Field(0, examples=[6])
    free_tables: int = Field(0, examples=[18])
    open_orders: int = Field(0, description="Ochiq buyurtmalar (stolsizlar bilan).", examples=[7])
    open_total: Decimal = Field(Decimal(0), description="Ochiq hisoblar yig'indisi (so'm).", examples=[1240000])
    takeaway: list[OrderBrief] = Field([], description="Stolsiz ochiq buyurtmalar (olib ketish / yetkazish).")


# ---------- Buyurtma ----------
class OrderItemCreate(BaseModel):
    """Buyurtma qatori — bitta taom."""

    product_id: int = Field(description="Taom (tovar) id — GET /api/v1/products/.", examples=[1])
    quantity: Decimal = Field(gt=0, description="Miqdor (0 dan katta), 3 xonagacha.", examples=[2])
    price: Decimal = Field(gt=0, description="Bir birlik narxi (so'm) — kassa menyudan oladi.", examples=[45000])
    discount: Decimal = Field(Decimal("0"), ge=0, description="Qator chegirmasi (so'm).", examples=[0])
    amount: Optional[Decimal] = Field(None, ge=0, description="Qator summasi; berilmasa quantity × price − discount. Berilsa ±0.01 bilan mos bo'lishi shart.", examples=[90000])
    note: Optional[str] = Field(None, max_length=300, description="Oshxona uchun izoh: «achchiqsiz».", examples=[None])

    @model_validator(mode="after")
    def _amount(self):
        calc = (self.quantity * self.price - self.discount).quantize(Decimal("0.01"))
        if self.amount is None:
            self.amount = calc
        elif abs(self.amount - calc) > Decimal("0.01"):
            raise ValueError(f"amount {self.amount} ≠ quantity × price − discount ({calc})")
        return self


class OrderOpen(BaseModel):
    """POST /api/v1/kitchen/orders — stolga (yoki stolsiz) buyurtma ochish; `external_id` bo'yicha idempotent."""

    external_id: Optional[str] = Field(None, min_length=1, max_length=100, description="Kassa bergan unikal kod — qayta yuborilsa mavjud buyurtma qaytadi. Berilmasa server beradi (KO-…).", examples=["KO-1788933224242-4"])
    table_id: Optional[int] = Field(None, description="Stol id (GET /api/v1/kitchen/tables). null — olib ketish / yetkazish (stolsiz).", examples=[7])
    branch_id: Optional[int] = Field(None, description="Filial — stol ko'rsatilsa uning xonasidan olinadi; stolsiz buyurtmada tokendagi filial.", examples=[None])
    guests: int = Field(0, ge=0, le=1000, description="Mehmonlar soni.", examples=[2])
    customer_id: Optional[int] = Field(None, description="Mijoz (GET /api/v1/customers/) — qarzga yopish yoki tarix uchun.", examples=[None])
    note: Optional[str] = Field(None, max_length=500, examples=[None])
    items: list[OrderItemCreate] = Field([], description="Boshlang'ich taomlar (ixtiyoriy; keyin POST /orders/{id}/items).")

    model_config = ConfigDict(json_schema_extra={"examples": [{
        "external_id": "KO-1788933224242-4", "table_id": 7, "guests": 2,
        "items": [{"product_id": 1, "quantity": 2, "price": 45000}],
    }]})


class OrderUpdate(BaseModel):
    """PATCH /api/v1/kitchen/orders/{id} — mehmonlar, mijoz, izoh, umumiy chegirma (faqat OPEN)."""

    guests: Optional[int] = Field(None, ge=0, le=1000)
    customer_id: Optional[int] = Field(None, description="Mijoz biriktirish.")
    clear_customer: bool = Field(False, description="true — mijozni olib tashlash.")
    note: Optional[str] = Field(None, max_length=500)
    discount_amount: Optional[Decimal] = Field(None, ge=0, description="Buyurtma bo'yicha umumiy chegirma (so'm).")


class OrderItemsAdd(BaseModel):
    """POST /api/v1/kitchen/orders/{id}/items — taom qo'shish (yangi «yuborish» = course +1)."""

    items: list[OrderItemCreate] = Field(min_length=1)


class OrderItemUpdate(BaseModel):
    """PATCH /api/v1/kitchen/orders/{id}/items/{item_id} — miqdor/narx/chegirma/izoh (OPEN) yoki holat."""

    quantity: Optional[Decimal] = Field(None, gt=0)
    price: Optional[Decimal] = Field(None, gt=0)
    discount: Optional[Decimal] = Field(None, ge=0)
    note: Optional[str] = Field(None, max_length=300)
    status: Optional[KitchenItemStatus] = Field(None, description="NEW → COOKING → READY → SERVED; CANCELLED — bekor (hisobdan chiqadi).")


class OrderMove(BaseModel):
    """POST /api/v1/kitchen/orders/{id}/move — boshqa (bo'sh) stolga ko'chirish."""

    table_id: int = Field(description="Yangi stol id.", examples=[8])


class OrderClose(BaseModel):
    """POST /api/v1/kitchen/orders/{id}/close — hisobni yopish: oddiy SOTUV yaratiladi (POST /sales/ kabi)."""

    sale_external_id: Optional[str] = Field(None, min_length=1, max_length=100, description="Sotuvning external_id si (kassa chek raqami). Berilmasa `KS-<buyurtma external_id>`.", examples=["S-1788933224242-4"])
    payments: list[PaymentCreate] = Field([], description="To'lovlar; yig'indisi total_amount ga teng bo'lishi shart. Bo'sh va mijoz bor — butun summa DEBT (qarz).")
    cashbox_id: Optional[int] = Field(None, description="Sotuv kassasi (GET /api/v1/cashboxes/).", examples=[1])
    station_id: Optional[int] = Field(None, description="Sotuv nuqtasi (GET /api/v1/stations/).", examples=[1])
    warehouse_id: Optional[int] = Field(None, description="Qoldiq yechiladigan ombor; berilmasa sotuv qoidasi (yagona ombor).", examples=[None])
    customer_id: Optional[int] = Field(None, description="Mijoz — buyurtmadagini almashtiradi.", examples=[None])
    discount_amount: Optional[Decimal] = Field(None, ge=0, description="Umumiy chegirma — buyurtmadagini almashtiradi.", examples=[None])
    cash_received: Decimal = Field(Decimal("0"), ge=0, description="Olingan naqd (chek uchun).", examples=[200000])
    change_amount: Decimal = Field(Decimal("0"), ge=0, description="Qaytim (chek uchun).", examples=[15000])
    sold_at: Optional[datetime] = Field(None, description="Sotuv vaqti; berilmasa hozir.")
    marking_codes: list[str] = Field([], description="Markirovka kodlari (odatda bo'sh).")

    model_config = ConfigDict(json_schema_extra={"examples": [{
        "sale_external_id": "S-1788933224242-4", "cashbox_id": 1, "station_id": 1,
        "payments": [{"payment_type": "CASH", "amount": 185000, "cashbox_id": 1}],
    }]})


class OrderCancel(BaseModel):
    """POST /api/v1/kitchen/orders/{id}/cancel — sotuvsiz bekor qilish (stol bo'shaydi)."""

    reason: Optional[str] = Field(None, max_length=500, examples=["Mijoz ketib qoldi"])


class OrderItemResponse(BaseModel):
    id: int
    product_id: int
    product_external_id: Optional[str] = Field(None, description="Taomning 1C kodi (bo'lsa).")
    product_name: str
    quantity: Decimal
    price: Decimal
    discount: Decimal
    amount: Decimal
    status: KitchenItemStatus
    note: Optional[str] = None
    course: int = 1
    created_at: datetime
    ready_at: Optional[datetime] = None
    served_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class OrderResponse(BaseModel):
    id: int
    external_id: str
    status: KitchenOrderStatus
    branch_id: Optional[int] = None
    table_id: Optional[int] = None
    table_name: Optional[str] = None
    hall_id: Optional[int] = None
    hall_name: Optional[str] = None
    guests: int = 0
    customer_id: Optional[int] = None
    customer_name: Optional[str] = None
    waiter_id: Optional[int] = None
    waiter_name: Optional[str] = None
    note: Optional[str] = None
    items_total: Decimal = Field(Decimal(0), description="Σ faol qatorlar amount (chegirmasiz).")
    discount_amount: Decimal = Decimal(0)
    total_amount: Decimal = Field(Decimal(0), description="To'lanadigan summa = items_total − discount_amount.")
    opened_at: datetime
    closed_at: Optional[datetime] = None
    closed_by_name: Optional[str] = None
    cancel_reason: Optional[str] = None
    sale_id: Optional[int] = Field(None, description="Yopilganda yaratilgan sotuv (GET /api/v1/sales/{id}).")
    sale_external_id: Optional[str] = None
    items: list[OrderItemResponse] = []


class OrderCloseResponse(BaseModel):
    order: OrderResponse
    sale_id: int
    sale_external_id: str
    created: bool = Field(description="false — buyurtma allaqachon yopilgan edi (takroriy so'rov), mavjud sotuv qaytdi.")
    total_amount: Decimal


class QueueItem(BaseModel):
    """Oshxona ekrani qatori: taom + qaysi stol/buyurtma."""

    id: int
    order_id: int
    order_external_id: str
    branch_id: Optional[int] = None
    table_id: Optional[int] = None
    table_name: Optional[str] = None
    hall_name: Optional[str] = None
    waiter_name: Optional[str] = None
    product_id: int
    product_name: str
    quantity: Decimal
    status: KitchenItemStatus
    note: Optional[str] = None
    course: int = 1
    created_at: datetime
    ready_at: Optional[datetime] = None
    opened_at: datetime
    waiting_seconds: int = Field(0, description="Qator qo'shilganidan beri o'tgan vaqt.")
