"""Kitchen v2 sxemalari. Pul/miqdor — string Decimal (transport.Money/Qty), vaqt — RFC3339 offset.
Clientdan qo'shimcha kalit kelsa 422 (`extra="forbid"`); `company_id`, actor, ledger jamlari serverdan."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from apps.kitchen.v2.transport import IsoDT, Money, MoneyOut, Qty, QtyOut

STRICT = ConfigDict(extra="forbid")
OUT = ConfigDict(from_attributes=True)

PlaceType = Literal["TABLE", "ROOM", "SUPA"]
PlaceStatus = Literal["ALL", "FREE", "BUSY", "RESERVED"]
ReservationStatus = Literal["CONFIRMED", "SEATED", "CANCELLED"]


class Page(BaseModel):
    items: list[Any]
    next_cursor: Optional[str] = None


# ---------- kontekst ----------
class ContextOut(BaseModel):
    user_id: int
    company_id: Optional[int]
    role: str
    branch_id: Optional[int]
    branch_name: Optional[str]
    timezone: str
    can_switch_branch: bool
    permissions: list[str]
    kitchen_station_ids: list[int]
    workflow_version: int = 2
    capabilities: dict[str, bool]
    money: dict[str, Any]


class BranchOut(BaseModel):
    id: int
    name: str
    timezone: str
    is_active: bool


class OperationOut(BaseModel):
    operation_id: str
    state: str
    method: str
    path: str
    resource: Optional[dict] = None
    http_status: Optional[int] = None
    result: Optional[Any] = None


class EventOut(BaseModel):
    event_id: str
    cursor: str
    type: str
    branch_id: Optional[int]
    station_id: Optional[int] = None
    order_id: Optional[int] = None
    ticket_id: Optional[int] = None
    version: Optional[int] = None
    operation_id: Optional[str] = None
    occurred_at: IsoDT
    # 2026-11-10 (WebSocket spec): qaysi obyektning versiyasi, qayta o'qiladigan ro'yxatlar, id'lar (PII/moliya yo'q)
    resource_type: Optional[str] = None
    target_user_id: Optional[int] = None
    invalidate: list[str] = []
    payload: dict = {}


# ---------- qavat / hudud / joy ----------
class FloorIn(BaseModel):
    model_config = STRICT
    branch_id: Optional[int] = Field(None, description="OWNER uchun majburiy; xodimda profildan.")
    name: str = Field(min_length=1, max_length=100)
    sort_order: int = Field(0, ge=0, le=100000)


class FloorPatch(BaseModel):
    model_config = STRICT
    expected_version: int = Field(ge=0)
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    sort_order: Optional[int] = Field(None, ge=0, le=100000)
    is_active: Optional[bool] = None

    @model_validator(mode="after")
    def _any(self):
        if self.name is None and self.sort_order is None and self.is_active is None:
            raise ValueError("kamida bitta maydon: name, sort_order yoki is_active")
        return self


class FloorOut(BaseModel):
    model_config = OUT
    id: int
    branch_id: int
    name: str
    sort_order: int
    is_active: bool
    version: int


class HallIn(BaseModel):
    model_config = STRICT
    branch_id: Optional[int] = None
    floor_id: Optional[int] = None
    name: str = Field(min_length=1, max_length=100)
    sort_order: int = Field(0, ge=0, le=100000)


class HallPatch(BaseModel):
    model_config = STRICT
    expected_version: int = Field(ge=0)
    floor_id: Optional[int] = None
    clear_floor: bool = Field(False, description="true — qavat bog'lanishini olib tashlash (floor_id:null o'rniga).")
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    sort_order: Optional[int] = Field(None, ge=0, le=100000)
    is_active: Optional[bool] = None

    @model_validator(mode="after")
    def _any(self):
        if all(v is None for v in (self.floor_id, self.name, self.sort_order, self.is_active)) and not self.clear_floor:
            raise ValueError("kamida bitta maydon o'zgarishi kerak")
        return self


class HallOut(BaseModel):
    id: int
    branch_id: int
    floor_id: Optional[int]
    name: str
    is_active: bool
    sort_order: int
    version: int


class PlaceIn(BaseModel):
    model_config = STRICT
    hall_id: int
    name: str = Field(min_length=1, max_length=50)
    place_type: PlaceType = "TABLE"
    seats: int = Field(4, ge=0, le=500)
    sort_order: int = Field(0, ge=0, le=100000)


class PlacePatch(BaseModel):
    model_config = STRICT
    expected_version: int = Field(ge=0)
    hall_id: Optional[int] = None
    name: Optional[str] = Field(None, min_length=1, max_length=50)
    place_type: Optional[PlaceType] = None
    seats: Optional[int] = Field(None, ge=0, le=500)
    sort_order: Optional[int] = Field(None, ge=0, le=100000)
    is_active: Optional[bool] = None

    @model_validator(mode="after")
    def _any(self):
        if all(v is None for v in (self.hall_id, self.name, self.place_type, self.seats, self.sort_order, self.is_active)):
            raise ValueError("kamida bitta maydon o'zgarishi kerak")
        return self


class PlaceOut(BaseModel):
    id: int
    branch_id: int
    hall_id: int
    floor_id: Optional[int]
    name: str
    place_type: str
    seats: int
    is_active: bool
    sort_order: int
    version: int


class MapOrderBrief(BaseModel):
    id: int
    total_amount: MoneyOut
    financial_status: str
    waiter_name: Optional[str]


class MapReservationBrief(BaseModel):
    id: int
    starts_at: IsoDT
    estimated_ends_at: IsoDT
    customer_name: str
    guests: int
    overdue: bool = False


class MapNextReservation(BaseModel):
    id: int
    starts_at: IsoDT


class MapPlaceOut(PlaceOut):
    sort_key: list[int] = Field(default_factory=list, exclude=True)
    status: str
    seating_id: Optional[int] = None
    order: Optional[MapOrderBrief] = None
    reservation: Optional[MapReservationBrief] = None
    next_reservation: Optional[MapNextReservation] = None


class MapOut(BaseModel):
    as_of: IsoDT
    branch_id: int
    counts: dict[str, int]
    items: list[MapPlaceOut]
    next_cursor: Optional[str] = None


# ---------- bron ----------
class ReservationIn(BaseModel):
    model_config = STRICT
    place_id: int
    customer_name: str = Field(min_length=1, max_length=100)
    phone: Optional[str] = Field(None, max_length=30)
    guests: int = Field(ge=1, le=1000)
    starts_at: datetime
    estimated_ends_at: datetime
    note: Optional[str] = Field(None, max_length=500)


class ReservationPatch(BaseModel):
    model_config = STRICT
    expected_version: int = Field(ge=0)
    place_id: Optional[int] = None
    customer_name: Optional[str] = Field(None, min_length=1, max_length=100)
    phone: Optional[str] = Field(None, max_length=30)
    guests: Optional[int] = Field(None, ge=1, le=1000)
    starts_at: Optional[datetime] = None
    estimated_ends_at: Optional[datetime] = None
    note: Optional[str] = Field(None, max_length=500)

    @model_validator(mode="after")
    def _any(self):
        if all(v is None for v in (self.place_id, self.customer_name, self.phone, self.guests, self.starts_at,
                                   self.estimated_ends_at, self.note)):
            raise ValueError("kamida bitta maydon o'zgarishi kerak")
        return self


class ReasonVersionIn(BaseModel):
    model_config = STRICT
    expected_version: int = Field(ge=0)
    reason: str = Field(min_length=1, max_length=500)


class VersionIn(BaseModel):
    model_config = STRICT
    expected_version: int = Field(ge=0)


class ReservationOut(BaseModel):
    id: int
    branch_id: int
    place_id: int
    customer_name: str
    phone: Optional[str]
    guests: int
    starts_at: IsoDT
    estimated_ends_at: IsoDT
    status: str
    note: Optional[str]
    version: int
    cancel_reason: Optional[str] = None
    seating_id: Optional[int] = None


class SeatIn(BaseModel):
    model_config = STRICT
    expected_version: int = Field(ge=0)
    order_external_id: str = Field(min_length=1, max_length=100)


class SeatOut(BaseModel):
    reservation_id: int
    reservation_status: str
    seating_id: int
    order_id: int
    place_id: int
    place_status: str
    order_version: int
    reservation_version: int


# ---------- bo'limlar / taom sozlamalari ----------
class StationIn(BaseModel):
    model_config = STRICT
    branch_id: Optional[int] = None
    name: str = Field(min_length=1, max_length=100)


class StationPatch(BaseModel):
    model_config = STRICT
    expected_version: int = Field(ge=0)
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    is_active: Optional[bool] = None

    @model_validator(mode="after")
    def _any(self):
        if self.name is None and self.is_active is None:
            raise ValueError("kamida bitta maydon: name yoki is_active")
        return self


class StationOut(BaseModel):
    id: int
    branch_id: int
    name: str
    is_active: bool
    version: int
    members_version: int = Field(1, description="A'zolar ro'yxati versiyasi — `PUT /stations/{id}/members` `expected_version`i shu (`version` emas).")


class MembersPut(BaseModel):
    model_config = STRICT
    expected_version: int = Field(ge=0)
    user_ids: list[int] = Field(max_length=200)


class MemberOut(BaseModel):
    user_id: int
    display_name: str
    role: str


class MembersPage(Page):
    station_id: int
    members_version: int


class MembersOut(BaseModel):
    station_id: int
    user_ids: list[int]
    version: int


AvailabilityMode = Literal["FINITE", "ON_DEMAND"]


class ProductSettingPut(BaseModel):
    model_config = STRICT
    branch_id: Optional[int] = None
    expected_version: int = Field(ge=0, description="Birinchi sozlamada 0.")
    station_id: Optional[int] = None
    qty_step: Qty = Field(default=Decimal("1.000"))
    availability_mode: AvailabilityMode = "FINITE"
    returnable_to_stock: bool = False

    @model_validator(mode="after")
    def _step(self):
        if self.qty_step <= 0:
            raise ValueError("qty_step 0 dan katta bo'lishi kerak")
        return self


class ProductSettingOut(BaseModel):
    product_id: int
    branch_id: int
    station_id: Optional[int]
    qty_step: QtyOut
    availability_mode: str
    returnable_to_stock: bool
    version: int


# ---------- oshxona kuni ----------
class DayOpenIn(BaseModel):
    model_config = STRICT
    branch_id: Optional[int] = None
    business_date: date


class ReceiptIn(BaseModel):
    model_config = STRICT
    product_id: int
    station_id: Optional[int] = None
    quantity: Qty
    reason: str = Field(min_length=1, max_length=500)
    expected_version: int = Field(ge=0, description="Taomning kun balansi versiyasi; birinchi yozuv 0.")

    @model_validator(mode="after")
    def _pos(self):
        if self.quantity <= 0:
            raise ValueError("quantity 0 dan katta bo'lishi kerak")
        return self


class AdjustmentIn(BaseModel):
    model_config = STRICT
    product_id: int
    station_id: Optional[int] = None
    delta: Qty
    reason: str = Field(min_length=1, max_length=500)
    expected_version: int = Field(ge=0)

    @model_validator(mode="after")
    def _nonzero(self):
        if self.delta == 0:
            raise ValueError("delta 0 bo'lishi mumkin emas")
        return self


class DayCloseIn(BaseModel):
    model_config = STRICT
    expected_version: int = Field(ge=0)
    reason: str = Field(min_length=1, max_length=500)
    confirm_write_off: bool = Field(description="true — qolgan mavjud porsiya WRITE_OFF bilan 0 qilinishiga rozilik.")


class DayReopenIn(BaseModel):
    """CR6: xato yopilgan kunni o'sha sanada qayta ochish (sabab audit izida qoladi)."""
    model_config = STRICT
    expected_version: int = Field(ge=0)
    reason: str = Field(min_length=1, max_length=500)


# ---------- buyurtma / ticket ----------
class OrderOpenIn(BaseModel):
    model_config = STRICT
    external_id: str = Field(min_length=1, max_length=100)
    branch_id: Optional[int] = None
    place_id: Optional[int] = Field(None, description="null — stolsiz (olib ketish / yetkazish).")
    seating_id: Optional[int] = Field(None, description="E17 bilan oldin o'tirtirilgan joy — buyurtma shu seatingga bog'lanadi.")
    reservation_id: Optional[int] = Field(None, description="Joyda joriy bron bo'lsa — qaysi bron o'tirmoqda (SEATED bo'ladi).")
    waiter_id: Optional[int] = Field(None, description="WAITER o'zi; menejer/kassir boshqa ofitsiantni ko'rsatishi mumkin.")
    guests: int = Field(0, ge=0, le=1000)
    customer_id: Optional[int] = None
    note: Optional[str] = Field(None, max_length=500)
    service_mode: Literal["STANDARD", "SELF_SERVICE"] = Field(
        "STANDARD", description="SELF_SERVICE (CR11) — kassirning stolli o'ziga xizmat hisobi: oshxona ticketi va oshxona chopi "
                                "yaratilmaydi, taom kiritilganda «berilgan». Joy shart, ofitsiant yo'q; filialda yoqilgan bo'lsin.")


class SelectionIn(BaseModel):
    """Tarkibli taomning bitta tanlovi (CR10): BITTA asosiy porsiya uchun miqdor."""
    model_config = STRICT
    option_id: int
    quantity: Qty

    @model_validator(mode="after")
    def _pos(self):
        if self.quantity <= 0:
            raise ValueError("quantity 0 dan katta bo'lishi kerak")
        return self


class OrderLineIn(BaseModel):
    model_config = STRICT
    client_line_id: str = Field(min_length=1, max_length=100)
    product_id: int
    quantity: Qty
    note: Optional[str] = Field(None, max_length=300)
    selections: Optional[list[SelectionIn]] = Field(None, max_length=50, description="Tarkibli taom (CR10) — tanlangan tarkib; "
                                                                                   "oddiy taomda berilmaydi.")
    configuration_version: Optional[int] = Field(None, ge=1, description="Tarkibli taom: quote'dagi konfiguratsiya reviziyasi.")
    expected_unit_price: Optional[Money] = Field(None, description="Tarkibli taom: foydalanuvchi tasdiqlagan bir porsiya narxi "
                                                                  "(quote `unit_price`) — farq qilsa 409 PRICE_CHANGED.")

    @model_validator(mode="after")
    def _pos(self):
        if self.quantity <= 0:
            raise ValueError("quantity 0 dan katta bo'lishi kerak")
        if self.selections is not None:
            ids = [x.option_id for x in self.selections]
            if len(ids) != len(set(ids)):
                raise ValueError("selections: option_id takrorlanmasin")
        return self


class OrderItemsIn(BaseModel):
    model_config = STRICT
    expected_version: int = Field(ge=0)
    items: list[OrderLineIn] = Field(min_length=1, max_length=200)
    new_course: bool = Field(False, description="CR3: filialda «ochiq ticketga qo'shish» yoqilgan bo'lsa ham alohida yangi "
                                                "kurs (ticket) ochilsin.")

    @model_validator(mode="after")
    def _unique_lines(self):
        ids = [i.client_line_id for i in self.items]
        if len(ids) != len(set(ids)):
            raise ValueError("client_line_id lar takrorlanmasin")
        return self


class AssignWaiterIn(BaseModel):
    model_config = STRICT
    expected_version: int = Field(ge=0)
    waiter_id: int
    reason: str = Field(min_length=1, max_length=500)


class ReassignIn(BaseModel):
    model_config = STRICT
    expected_version: int = Field(ge=0)
    cook_id: Optional[int] = Field(None, description="null — claimni bo'shatish.")
    reason: str = Field(min_length=1, max_length=500)


class QtyLine(BaseModel):
    model_config = STRICT
    item_id: int
    quantity: Qty

    @model_validator(mode="after")
    def _pos(self):
        if self.quantity <= 0:
            raise ValueError("quantity 0 dan katta bo'lishi kerak")
        return self


class TicketQtyIn(BaseModel):
    model_config = STRICT
    expected_version: int = Field(ge=0)
    items: list[QtyLine] = Field(min_length=1, max_length=200)


FromState = Literal["WAITING", "PREPARING", "READY", "HANDED"]
Disposition = Literal["RELEASE", "WASTE", "RESTOCK", "NO_RESTOCK"]


class ItemCancelIn(BaseModel):
    model_config = STRICT
    expected_version: int = Field(ge=0)
    quantity: Qty
    from_state: Literal["WAITING", "PREPARING", "READY"]
    disposition: Literal["RELEASE", "WASTE", "RESTOCK"] = Field(description="WAITING→RELEASE; PREPARING/READY→WASTE (standart) yoki returnable mahsulot uchun RESTOCK.")
    reason: str = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def _pos(self):
        if self.quantity <= 0:
            raise ValueError("quantity 0 dan katta bo'lishi kerak")
        return self


class ReturnLineIn(BaseModel):
    model_config = STRICT
    item_id: int
    quantity: Qty
    disposition: Disposition
    from_state: FromState = "HANDED"

    @model_validator(mode="after")
    def _pos(self):
        if self.quantity <= 0:
            raise ValueError("quantity 0 dan katta bo'lishi kerak")
        return self


class RefundAllocationIn(BaseModel):
    model_config = STRICT
    cashbox_id: Optional[int] = None
    payment_account_id: Optional[int] = Field(None, description="`cashbox_id` sinonimi (spec v2): pul qaytadigan kassa/hisob.")
    amount: Money
    payment_type: Literal["CASH", "CARD", "TRANSFER", "OTHER"] = "CASH"

    @model_validator(mode="after")
    def _account(self):
        if self.cashbox_id is None and self.payment_account_id is not None:
            self.cashbox_id = self.payment_account_id
        elif self.payment_account_id is not None and self.payment_account_id != self.cashbox_id:
            raise ValueError("cashbox_id va payment_account_id bir xil bo'lsin")
        return self


class OrderReturnIn(BaseModel):
    model_config = STRICT
    expected_version: int = Field(ge=0)
    items: list[ReturnLineIn] = Field(min_length=1, max_length=200)
    reason: str = Field(min_length=1, max_length=500)
    refund_allocations: list[RefundAllocationIn] = Field(default_factory=list)


class ReversalLineIn(BaseModel):
    model_config = STRICT
    item_id: int
    from_state: Literal["WAITING", "PREPARING", "READY"]
    quantity: Qty
    disposition: Literal["RELEASE", "WASTE", "RESTOCK"] = Field(
        description="WAITING→RELEASE; PREPARING/READY→WASTE yoki returnable taom uchun RESTOCK.")

    @model_validator(mode="after")
    def _pos(self):
        if self.quantity <= 0:
            raise ValueError("quantity 0 dan katta bo'lishi kerak")
        return self


class ReversalIn(BaseModel):
    """To'langan, lekin hali berilmagan taomni qaytarish (spec v2 U05): miqdor bucketdan chiqadi, pul —
    qarz-birinchi, qolgani `refund_allocations` bilan. Berilgan (HANDED) taom — E45 (returns)."""
    model_config = STRICT
    expected_version: int = Field(ge=0)
    reason: str = Field(min_length=1, max_length=500)
    items: list[ReversalLineIn] = Field(min_length=1, max_length=200)
    refund_allocations: list[RefundAllocationIn] = Field(default_factory=list)


class SettlePaymentIn(BaseModel):
    model_config = STRICT
    payment_type: Literal["CASH", "CARD", "TRANSFER", "BONUS", "DEBT", "OTHER"]
    cashbox_id: Optional[int] = None
    amount: Money

    @model_validator(mode="after")
    def _pos(self):
        if self.amount <= 0:
            raise ValueError("amount 0 dan katta bo'lishi kerak")
        return self


class SettleIn(BaseModel):
    model_config = STRICT
    expected_version: int = Field(ge=0)
    sale_external_id: Optional[str] = Field(None, min_length=1, max_length=100)
    pos_station_id: Optional[int] = None
    customer_id: Optional[int] = None
    debt_due_date: Optional[date] = None
    payments: list[SettlePaymentIn] = Field(min_length=1, max_length=20)
    cash_received: Money = Field(default=Decimal("0.00"))
    change_amount: Money = Field(default=Decimal("0.00"))
    print_receipt: bool = Field(True, description="CR4: true (standart) — SALE_RECEIPT job avvalgidek (yo'nalish/printer bo'lsa); "
                                                  "false — sotuv odatdagidek, faqat chek ishi yaratilmaydi.")


class ReceiptJobIn(BaseModel):
    """CR2: yopilgan sotuvga chek ishi (yo'q bo'lsa yaratiladi, bor bo'lsa o'sha qaytadi)."""
    model_config = STRICT
    reason: str = Field(min_length=1, max_length=500)


class DiscountIn(BaseModel):
    """Buyurtma chegirmasi (OWNER/MANAGER): `amount` yoki `percent` — bittasi; ikkalasi bo'sh/0 — olib tashlash."""
    model_config = STRICT
    expected_version: int = Field(ge=0)
    amount: Optional[Money] = None
    percent: Optional[Decimal] = Field(None, ge=0, le=100, decimal_places=2)
    reason: str = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def _one(self):
        if self.amount is not None and self.percent is not None and self.amount > 0 and self.percent > 0:
            raise ValueError("amount yoki percent — faqat bittasi")
        if self.amount is not None and self.amount < 0:
            raise ValueError("amount manfiy bo'lmasin")
        return self


class RateIn(BaseModel):
    model_config = STRICT
    enabled: bool
    rate_percent: Decimal = Field(ge=0, le=100, decimal_places=2)


class CarryForwardIn(BaseModel):
    model_config = STRICT
    enabled: bool


class TicketsIn(BaseModel):
    """CR3: `station_required` — bo'limsiz taom yuborishda 400 STATION_REQUIRED; `merge_open_tickets` — bitta buyurtma ×
    bo'limning ochiq ticketiga qo'shiladi. Berilmagani o'zgarmaydi."""
    model_config = STRICT
    station_required: Optional[bool] = None
    merge_open_tickets: Optional[bool] = None


class SelfServiceIn(BaseModel):
    """CR11: kassirning stolli o'ziga xizmat sotuvi va unda xizmat haqi olinadimi (egasining qarori)."""
    model_config = STRICT
    enabled: Optional[bool] = None
    service_charge: Optional[bool] = None


class SettingsPatch(BaseModel):
    """Restoran sozlamalari (OWNER/MANAGER). Birinchi yozuv `expected_version: 0`. Berilmagan blok o'zgarmaydi."""
    model_config = STRICT
    branch_id: Optional[int] = None
    expected_version: int = Field(ge=0)
    service_charge: Optional[RateIn] = None
    waiter_commission: Optional[RateIn] = None
    carry_forward: Optional[CarryForwardIn] = None
    tickets: Optional[TicketsIn] = None
    self_service: Optional[SelfServiceIn] = None

    @model_validator(mode="after")
    def _any(self):
        if all(v is None for v in (self.service_charge, self.waiter_commission, self.carry_forward, self.tickets, self.self_service)):
            raise ValueError("kamida bitta blok: service_charge, waiter_commission, carry_forward, tickets yoki self_service")
        return self


class ReleaseIn(BaseModel):
    model_config = STRICT
    expected_version: int = Field(ge=0)
    customer_departed: bool


# ---------- tarkibi tanlanadigan taomlar (CR10) ----------
class QuoteIn(BaseModel):
    """Narxni oldindan hisoblash — hech narsa yozilmaydi (buyurtma, qoldiq, ticket, chop, to'lov)."""
    model_config = STRICT
    branch_id: Optional[int] = None
    product_id: int
    quantity: Qty = Field(default=Decimal("1.000"))
    configuration_version: Optional[int] = Field(None, ge=1)
    selections: list[SelectionIn] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def _check(self):
        if self.quantity <= 0:
            raise ValueError("quantity 0 dan katta bo'lishi kerak")
        ids = [x.option_id for x in self.selections]
        if len(ids) != len(set(ids)):
            raise ValueError("selections: option_id takrorlanmasin")
        return self


class CompositionOptionIn(BaseModel):
    model_config = STRICT
    id: Optional[int] = Field(None, description="Mavjud variant id si (o'zgartirish); yangi — berilmaydi.")
    product_id: int = Field(description="Haqiqiy katalog mahsuloti (qoldiq / porsiya shu bo'yicha).")
    name: Optional[str] = Field(None, max_length=200, description="Ko'rinadigan nom; bo'sh — mahsulot nomi.")
    qty_step: Qty = Field(default=Decimal("1.000"))
    min_qty: Qty = Field(default=Decimal("0.000"), description="Tanlansa — kamida (0 — cheklov yo'q).")
    max_qty: Optional[Qty] = None
    default_qty: Qty = Field(default=Decimal("0.000"))
    price_mode: Literal["CATALOG", "FIXED"] = Field("CATALOG", description="CATALOG — mahsulotning katalog narxi; FIXED — `price`.")
    price: Optional[Money] = Field(None, description="FIXED: bir birlik narxi (0 — bepul).")
    sort_order: int = 0
    is_active: bool = True


class CompositionGroupIn(BaseModel):
    model_config = STRICT
    id: Optional[int] = None
    name: str = Field(min_length=1, max_length=100)
    required: bool = False
    min_qty: Qty = Field(default=Decimal("0.000"))
    max_qty: Optional[Qty] = None
    sort_order: int = 0
    is_active: bool = True
    options: list[CompositionOptionIn] = Field(min_length=1, max_length=50)


class CompositionPut(BaseModel):
    """To'liq konfiguratsiya (CR10): berilmagan mavjud guruh / variant nofaol bo'ladi (o'chirilmaydi). Birinchi yozuv
    `expected_version: 0`."""
    model_config = STRICT
    branch_id: Optional[int] = None
    expected_version: int = Field(ge=0)
    base_mode: Literal["CATALOG", "NONE"] = Field("CATALOG", description="CATALOG — taomning katalog narxi asos; NONE — narx "
                                                                         "faqat tarkiblar yig'indisi.")
    is_active: bool = True
    groups: list[CompositionGroupIn] = Field(min_length=1, max_length=20)


# ---------- hisobot boti (CR9) ----------
class DelegationIn(BaseModel):
    """Egasining hisobot boti uchun faqat o'qish kaliti (CR9)."""
    model_config = STRICT
    client_name: str = Field("MX Food Companion Bot", min_length=1, max_length=100)
    validity_days: int = Field(365, ge=1, le=365)


# ---------- katalog va mijoz yozuvlari (spec v2 U11) ----------
class CategoryIn(BaseModel):
    model_config = STRICT
    external_id: str = Field(min_length=1, max_length=100, description="Client bergan barqaror kod — takror yuborilsa mavjud yozuv qaytadi.")
    name: str = Field(min_length=1, max_length=200)
    parent_id: Optional[int] = None


class CategoryPatch(BaseModel):
    model_config = STRICT
    expected_version: int = Field(ge=0)
    name: Optional[str] = Field(None, min_length=1, max_length=200)
    parent_id: Optional[int] = None
    clear_parent: bool = False

    @model_validator(mode="after")
    def _any(self):
        if self.name is None and self.parent_id is None and not self.clear_parent:
            raise ValueError("kamida bitta maydon: name, parent_id yoki clear_parent")
        return self


class CatalogProductIn(BaseModel):
    model_config = STRICT
    external_id: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=200)
    category_id: Optional[int] = None
    unit: str = Field("dona", min_length=1, max_length=50)
    sku: Optional[str] = Field(None, max_length=100)
    is_active: bool = True


class CatalogProductPatch(BaseModel):
    model_config = STRICT
    expected_version: int = Field(ge=0)
    name: Optional[str] = Field(None, min_length=1, max_length=200)
    category_id: Optional[int] = None
    clear_category: bool = False
    unit: Optional[str] = Field(None, min_length=1, max_length=50)
    sku: Optional[str] = Field(None, max_length=100)
    is_active: Optional[bool] = None

    @model_validator(mode="after")
    def _any(self):
        if all(v is None for v in (self.name, self.category_id, self.unit, self.sku, self.is_active)) and not self.clear_category:
            raise ValueError("kamida bitta maydon o'zgarishi kerak")
        return self


class BranchPricePut(BaseModel):
    model_config = STRICT
    branch_id: Optional[int] = None
    expected_version: int = Field(ge=0, description="Filial narxi versiyasi; filialda narx hali yo'q — 0.")
    price: Money
    currency: Literal["UZS"] = "UZS"
    reason: str = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def _pos(self):
        if self.price <= 0:
            raise ValueError("price 0 dan katta bo'lishi kerak")
        return self


class CustomerIn(BaseModel):
    model_config = STRICT
    external_id: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=200)
    phone: Optional[str] = Field(None, max_length=30)
    address: Optional[str] = Field(None, max_length=300)


class CustomerPatch(BaseModel):
    model_config = STRICT
    expected_version: int = Field(ge=0)
    name: Optional[str] = Field(None, min_length=1, max_length=200)
    phone: Optional[str] = Field(None, max_length=30)
    address: Optional[str] = Field(None, max_length=300)

    @model_validator(mode="after")
    def _any(self):
        if self.name is None and self.phone is None and self.address is None:
            raise ValueError("kamida bitta maydon: name, phone yoki address")
        return self


# ---------- davomat (GPS) ----------
class GeofenceIn(BaseModel):
    model_config = STRICT
    latitude: Decimal = Field(ge=-90, le=90)
    longitude: Decimal = Field(ge=-180, le=180)
    radius_m: int = Field(ge=10, le=5000)


class AttendancePolicyPut(BaseModel):
    model_config = STRICT
    expected_version: int = Field(ge=0)
    geofence: GeofenceIn
    max_accuracy_m: int = Field(50, ge=1, le=1000)
    max_fix_age_seconds: int = Field(60, ge=5, le=3600)
    max_future_skew_seconds: int = Field(5, ge=0, le=300)
    require_gps_at_end: bool = True


class ChallengeIn(BaseModel):
    model_config = STRICT
    action: Literal["START", "END"]
    branch_id: Optional[int] = None
    device_id: str = Field(min_length=1, max_length=100)


class LocationIn(BaseModel):
    model_config = STRICT
    latitude: Decimal = Field(ge=-90, le=90)
    longitude: Decimal = Field(ge=-180, le=180)
    accuracy_m: Decimal = Field(ge=0, le=100000)
    captured_at: datetime
    is_mocked: bool = False


class AttendanceStartIn(BaseModel):
    model_config = STRICT
    challenge_id: str = Field(min_length=1, max_length=64)
    device_id: str = Field(min_length=1, max_length=100)
    location: LocationIn


class AttendanceEndIn(BaseModel):
    model_config = STRICT
    session_id: int
    expected_version: int = Field(ge=0)
    challenge_id: str = Field(min_length=1, max_length=64)
    device_id: str = Field(min_length=1, max_length=100)
    location: Optional[LocationIn] = Field(None, description="Policy `require_gps_at_end=true` bo'lsa majburiy.")


class AttendanceCorrectionIn(BaseModel):
    model_config = STRICT
    expected_version: int = Field(ge=0)
    started_at: datetime
    ended_at: datetime
    reason: str = Field(min_length=1, max_length=500)


# ---------- chop (print agent) ----------
class PairingCodeIn(BaseModel):
    model_config = STRICT
    branch_id: Optional[int] = None
    device_name: str = Field(min_length=1, max_length=100)


class AgentPairIn(BaseModel):
    model_config = STRICT
    pairing_code: str = Field(min_length=8, max_length=8, pattern=r"^\d{8}$")
    device_id: str = Field(min_length=1, max_length=100)


class AgentRenewIn(BaseModel):
    model_config = STRICT
    device_id: str = Field(min_length=1, max_length=100)


class AgentRevokeIn(BaseModel):
    model_config = STRICT
    reason: str = Field(min_length=1, max_length=500)


class HeartbeatPrinterIn(BaseModel):
    model_config = STRICT
    printer_id: int
    status: Literal["ONLINE", "OFFLINE", "ERROR", "UNKNOWN"]
    message: Optional[str] = Field(None, max_length=200)


class HeartbeatIn(BaseModel):
    model_config = STRICT
    device_id: str = Field(min_length=1, max_length=100)
    printers: list[HeartbeatPrinterIn] = Field(default_factory=list, max_length=50)


ConnectionKind = Literal["NETWORK", "WINDOWS_QUEUE"]
# Qog'oz kengligi: 58, 76 (XP-76C) yoki 80 mm.
PaperWidth = Literal[58, 76, 80]


class PrinterIn(BaseModel):
    model_config = STRICT
    agent_id: int
    name: str = Field(min_length=1, max_length=100)
    connection_kind: ConnectionKind
    address: Optional[str] = Field(None, max_length=100)
    port: Optional[int] = Field(None, ge=1, le=65535)
    queue_name: Optional[str] = Field(None, max_length=200)
    paper_width_mm: PaperWidth = Field(80, description="Qog'oz kengligi, mm: 58, 76 yoki 80.")

    @model_validator(mode="after")
    def _kind(self):
        if self.connection_kind == "NETWORK":
            if not self.address or self.port is None:
                raise ValueError("NETWORK printer uchun address va port shart")
        elif not self.queue_name:
            raise ValueError("WINDOWS_QUEUE printer uchun queue_name shart")
        return self


class PrinterPatch(BaseModel):
    model_config = STRICT
    expected_version: int = Field(ge=0)
    # Printerni shu filialning boshqa faol agentiga ko'chirish — printer id va yo'nalishlar joyida qoladi.
    agent_id: Optional[int] = Field(None, description="Shu filialning faol agenti id si (printerni ko'chirish).")
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    connection_kind: Optional[ConnectionKind] = None
    address: Optional[str] = Field(None, max_length=100)
    port: Optional[int] = Field(None, ge=1, le=65535)
    queue_name: Optional[str] = Field(None, max_length=200)
    paper_width_mm: Optional[PaperWidth] = Field(None, description="Qog'oz kengligi, mm: 58, 76 yoki 80.")
    is_active: Optional[bool] = None

    @model_validator(mode="after")
    def _any(self):
        if not any(v is not None for k, v in self.model_dump().items() if k != "expected_version"):
            raise ValueError("kamida bitta maydon kerak")
        return self


class RoutingPut(BaseModel):
    model_config = STRICT
    expected_version: int = Field(ge=0)
    enabled: bool
    printer_id: Optional[int] = None
    copies: int = Field(1, ge=1, le=3)


class ClaimIn(BaseModel):
    model_config = STRICT
    printer_id: int
    max_jobs: int = Field(1, ge=1, le=10)


class LeaseIn(BaseModel):
    model_config = STRICT
    lease_token: str = Field(min_length=8, max_length=64)


class BeginIn(BaseModel):
    model_config = STRICT
    lease_token: str = Field(min_length=8, max_length=64)
    document_sha256: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")


class ResultIn(BaseModel):
    """Agent chop natijasi. Xato maydoni: `error_code` (yangi nom; 1–200 belgi) yoki `error` (eski nom; 1–64 belgi).
    Ruxsat etilgan belgilar — bosib chiqariladigan matn (UTF-8); boshqaruv belgilari bo'sh joyga almashtiriladi,
    chetlari kesiladi. Bo'sh qolgan qiymat `null` bo'ladi. Masalan: `PAPER_MISMATCH`."""
    model_config = STRICT
    lease_token: str = Field(min_length=8, max_length=64)
    outcome: Literal["SENT", "FAILED", "UNKNOWN"]
    bytes_sent: int = Field(0, ge=0)
    transport_receipt: Optional[str] = Field(None, max_length=200)
    error_code: Optional[str] = Field(None, max_length=200,
                                     description="Xato kodi yoki qisqa matn (1–200 belgi), masalan PAPER_MISMATCH.")
    error: Optional[str] = Field(None, max_length=64,
                                 description="`error_code` ning eski nomi (1–64 belgi); ikkalasi berilsa `error_code` ustun.")

    @field_validator("error_code", "error", mode="after")
    @classmethod
    def _clean_error(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = "".join(" " if ord(ch) < 32 or ord(ch) == 127 else ch for ch in v)
        cleaned = " ".join(cleaned.split()).strip()
        return cleaned or None


class ResolveIn(BaseModel):
    model_config = STRICT
    expected_version: int = Field(ge=0)
    resolution: Literal["CONFIRM_PRINTED", "AUTHORIZE_RETRY", "DISMISS"]
    reason: str = Field(min_length=1, max_length=500)

    @field_validator("reason", mode="after")
    @classmethod
    def _reason_not_blank(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("sabab bo'sh bo'lmasin")
        return cleaned


class CopyIn(BaseModel):
    model_config = STRICT
    reason: str = Field(min_length=1, max_length=500)


# ---------- rasmlar ----------
class ImageUploadIn(BaseModel):
    model_config = STRICT
    branch_id: Optional[int] = None
    file_name: str = Field(min_length=1, max_length=255)
    content_type: Literal["image/jpeg", "image/png", "image/webp"]
    size_bytes: int = Field(ge=1, le=10 * 1024 * 1024)
    sha256: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")


class ImageCompleteIn(BaseModel):
    model_config = STRICT
    sha256: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")
    size_bytes: int = Field(ge=1)


class ProductImagePut(BaseModel):
    model_config = STRICT
    branch_id: Optional[int] = None
    expected_version: int = Field(ge=0)
    image_id: int


class ProductImageDelete(BaseModel):
    model_config = STRICT
    branch_id: Optional[int] = None
    expected_version: int = Field(ge=0)
