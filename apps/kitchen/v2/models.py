"""Kitchen v2 jadvallari (tenant bazasi, hammasi `kitchen_` prefiksi bilan).

Mavjud v1 jadvallar (`kitchen_halls`, `kitchen_tables`, `kitchen_orders`,
`kitchen_order_items`) yangi IXTIYORIY ustunlar bilan kengaytiriladi (apps/kitchen/models.py);
qolgan hamma narsa yangi jadval. Pul NUMERIC(16,2), miqdor NUMERIC(14,3); vaqtlar
timezone bilan (TIMESTAMPTZ) — javobda RFC3339 offset.

Yozuvlar o'chirilmaydi: holat/`is_active`; ledger va hodisalar o'zgarmas.
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import BigInteger, Boolean, Date, DateTime, ForeignKey, Index, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from apps.base.models import Base

TZ = DateTime(timezone=True)


def _money():
    return mapped_column(Numeric(16, 2), default=Decimal("0"), server_default="0", nullable=False)


def _qty():
    return mapped_column(Numeric(14, 3), default=Decimal("0"), server_default="0", nullable=False)


# ---------- transport: idempotency ----------
class KitchenIdempotencyKey(Base):
    """`Idempotency-Key` yozuvi: scope (tenant+branch+actor+method+path+key) → birinchi javob."""
    __tablename__ = "kitchen_idempotency_keys"

    scope_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    branch_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    actor_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    method: Mapped[str] = mapped_column(String(10), nullable=False)
    path: Mapped[str] = mapped_column(String(300), nullable=False)
    idem_key: Mapped[str] = mapped_column(String(100), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    operation_id: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="IN_PROGRESS")   # IN_PROGRESS|SUCCEEDED|FAILED
    http_status: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    response: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    resource_type: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    resource_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(TZ, nullable=True)


# ---------- hodisalar (outbox) ----------
class KitchenEvent(Base):
    """Tranzaksiya ichida yoziladigan hodisa — `GET K/events` kursor shu id."""
    __tablename__ = "kitchen_events"

    branch_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    station_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    type: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    order_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    ticket_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    target_user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)   # ofitsiantga yo'naltirilgan
    version: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    operation_id: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    payload: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(TZ, nullable=False, default=lambda: datetime.now().astimezone())


# ---------- joylar ----------
class KitchenFloor(Base):
    __tablename__ = "kitchen_floors"

    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)


class KitchenReservation(Base):
    __tablename__ = "kitchen_reservations"

    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    place_id: Mapped[int] = mapped_column(ForeignKey("kitchen_tables.id"), nullable=False, index=True)
    customer_name: Mapped[str] = mapped_column(String(100), nullable=False)
    phone: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    guests: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    starts_at: Mapped[datetime] = mapped_column(TZ, nullable=False, index=True)
    estimated_ends_at: Mapped[datetime] = mapped_column(TZ, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="CONFIRMED", index=True)  # CONFIRMED|SEATED|CANCELLED
    note: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    cancel_reason: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    created_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    seating_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)


class KitchenSeating(Base):
    """Joyning band bo'lishi — buyurtma ochilgach OCCUPIED, mijoz ketgach RELEASED.
    Bitta joyda bitta OCCUPIED seating (qisman unikal indeks)."""
    __tablename__ = "kitchen_seatings"
    __table_args__ = (
        Index("uq_kitchen_seatings_active_place", "place_id", unique=True,
              postgresql_where=__import__("sqlalchemy").text("status = 'OCCUPIED'")),
    )

    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    place_id: Mapped[int] = mapped_column(ForeignKey("kitchen_tables.id"), nullable=False, index=True)
    order_id: Mapped[Optional[int]] = mapped_column(ForeignKey("kitchen_orders.id"), nullable=True, index=True)
    reservation_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="OCCUPIED", index=True)   # OCCUPIED|RELEASED
    seated_at: Mapped[datetime] = mapped_column(TZ, nullable=False, default=lambda: datetime.now().astimezone())
    released_at: Mapped[Optional[datetime]] = mapped_column(TZ, nullable=True)
    released_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)


# ---------- oshxona bo'limlari / taom sozlamalari ----------
class KitchenStation(Base):
    __tablename__ = "kitchen_stations"

    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)
    members_version: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)


class KitchenStationMember(Base):
    __tablename__ = "kitchen_station_members"
    __table_args__ = (Index("uq_kitchen_station_member", "station_id", "user_id", unique=True),)

    station_id: Mapped[int] = mapped_column(ForeignKey("kitchen_stations.id"), nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)


class KitchenProductSetting(Base):
    """Taomning filialdagi oshxona sozlamasi: bo'lim, qadam, mavjudlik rejimi, qayta stokga qaytarilishi."""
    __tablename__ = "kitchen_product_settings"
    __table_args__ = (Index("uq_kitchen_product_setting", "branch_id", "product_id", unique=True),)

    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), nullable=False, index=True)
    station_id: Mapped[Optional[int]] = mapped_column(ForeignKey("kitchen_stations.id"), nullable=True, index=True)
    qty_step: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=Decimal("1"), server_default="1", nullable=False)
    availability_mode: Mapped[str] = mapped_column(String(20), nullable=False, default="ON_DEMAND")   # FINITE|ON_DEMAND
    returnable_to_stock: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)


# ---------- kunlik porsiya ledgeri ----------
class KitchenDay(Base):
    __tablename__ = "kitchen_days"
    __table_args__ = (
        Index("uq_kitchen_days_open_branch", "branch_id", unique=True,
              postgresql_where=__import__("sqlalchemy").text("status = 'OPEN'")),
        Index("uq_kitchen_days_branch_date", "branch_id", "business_date", unique=True),
    )

    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    business_date: Mapped[date] = mapped_column(Date, nullable=False)
    timezone: Mapped[str] = mapped_column(String(60), nullable=False, default="Asia/Tashkent")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="OPEN", index=True)   # OPEN|CLOSED
    carry_forward_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    opened_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    closed_at: Mapped[Optional[datetime]] = mapped_column(TZ, nullable=True)
    closed_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    close_reason: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)
    # v2.1 carry-forward (U13): qoldiq qaysi kunga o'tkazilgani — takroriy ochishda dublikat bo'lmasin
    carried_to_day_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # CR6 (al1d7e8f9a0b): xato yopilgan kunni o'sha sanada qayta ochish izi — har ochishda {at, by, reason, closed_at,
    # closed_by, close_reason}; yopilish ma'lumoti shu yerda qoladi (kun ustunlari tozalanadi), harakatlar o'zgarmaydi
    reopen_log: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default="[]")


class KitchenDayBalance(Base):
    __tablename__ = "kitchen_day_balances"
    __table_args__ = (Index("uq_kitchen_day_balance", "day_id", "product_id", unique=True),)

    day_id: Mapped[int] = mapped_column(ForeignKey("kitchen_days.id"), nullable=False, index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), nullable=False, index=True)
    station_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    received: Mapped[Decimal] = _qty()
    adjustment: Mapped[Decimal] = _qty()
    restocked: Mapped[Decimal] = _qty()
    reserved: Mapped[Decimal] = _qty()
    consumed: Mapped[Decimal] = _qty()
    wasted: Mapped[Decimal] = _qty()
    written_off: Mapped[Decimal] = _qty()
    carried_in: Mapped[Decimal] = _qty()      # oldingi kundan o'tgan qoldiq (CARRY_IN)
    carried_out: Mapped[Decimal] = _qty()     # keyingi kunga o'tkazilgan qoldiq (CARRY_OUT)
    version: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)

    @property
    def available(self) -> Decimal:
        return (self.received + self.adjustment + self.restocked + (self.carried_in or 0)
                - self.reserved - self.consumed - self.wasted - self.written_off - (self.carried_out or 0))


class KitchenDayMovement(Base):
    """O'zgarmas harakat: RECEIPT|ADJUSTMENT|RESERVE|RELEASE|CONSUME|RESTOCK|WASTE|WRITE_OFF|CARRY_OUT|CARRY_IN."""
    __tablename__ = "kitchen_day_movements"

    day_id: Mapped[int] = mapped_column(ForeignKey("kitchen_days.id"), nullable=False, index=True)
    product_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    station_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    type: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    reason: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    actor_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    order_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    item_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    operation_id: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    at: Mapped[datetime] = mapped_column(TZ, nullable=False, default=lambda: datetime.now().astimezone())


# ---------- ticketlar ----------
class KitchenTicket(Base):
    """Bitta «yuborish»ning bitta bo'limga tushgan qismi (order × course × station)."""
    __tablename__ = "kitchen_tickets"

    order_id: Mapped[int] = mapped_column(ForeignKey("kitchen_orders.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    station_id: Mapped[Optional[int]] = mapped_column(ForeignKey("kitchen_stations.id"), nullable=True, index=True)
    course: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    claimed_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="PENDING", index=True)   # PENDING|COMPLETED
    document_version: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)


class KitchenOrderReturn(Base):
    """Buyurtma qaytarishi (E45) — to'lovdan oldin hisobni kamaytiradi, keyin SaleReturn bilan bog'lanadi.
    `kind`: RETURN — berilgan (HANDED) taom; REVERSAL — to'langan, lekin hali berilmagan qism (U05)."""
    __tablename__ = "kitchen_order_returns"

    order_id: Mapped[int] = mapped_column(ForeignKey("kitchen_orders.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="RETURN", server_default="RETURN")
    total_amount: Mapped[Decimal] = _money()
    debt_reduced: Mapped[Decimal] = _money()
    refunded: Mapped[Decimal] = _money()
    unpaid_bill_reduction: Mapped[Decimal] = _money()
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    sale_return_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    actor_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    items: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    operation_id: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    # v2.1: qaytgan summaning xizmat haqi ulushi va kamaygan ofitsiant komissiyasi (hisobot uchun)
    service_amount: Mapped[Decimal] = _money()
    commission_amount: Mapped[Decimal] = _money()


# ---------- narx tarixi (spec v2 U11) ----------
class KitchenPriceHistory(Base):
    """Filial narxi o'zgarishi (v2 katalog orqali): eski/yangi narx, kim, sabab. O'zgarmas."""
    __tablename__ = "kitchen_price_history"

    product_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    old_price: Mapped[Optional[Decimal]] = mapped_column(Numeric(16, 2), nullable=True)
    new_price: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(10), nullable=False, default="UZS")
    actor_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    reason: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    price_version: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    operation_id: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)


# ---------- filial sozlamalari (spec v2 U08, U13) ----------
class KitchenBranchSettings(Base):
    """Restoran sozlamalari: xizmat haqi va ofitsiant komissiyasi (alohida, standart o'chiq), kun qoldig'ini
    keyingi kunga o'tkazish (carry-forward, standart o'chiq). Qator yo'q — hammasi o'chiq, versiya 0."""
    __tablename__ = "kitchen_branch_settings"

    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, unique=True, index=True)
    service_charge_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    service_charge_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("0"), server_default="0", nullable=False)
    waiter_commission_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    waiter_commission_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("0"), server_default="0", nullable=False)
    carry_forward_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    # CR3 (al1d7e8f9a0b): bo'limsiz taomni yuborishda rad etish (400 STATION_REQUIRED) va bitta buyurtma × bo'limning ochiq
    # ticketiga yangi taomni qo'shish (yangi ticket ochmasdan). Ikkalasi standart o'chiq — avvalgi xatti-harakat.
    station_required: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    merge_open_tickets: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    # CR11: kassirning stolli o'ziga xizmat (self-service) sotuvi — standart o'chiq; xizmat haqi olinadimi (egasining
    # qarori, standart — yo'q: ofitsiant xizmat qilmaydi)
    self_service_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    self_service_service_charge: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    updated_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)


# ---------- davomat ----------
class KitchenAttendancePolicy(Base):
    __tablename__ = "kitchen_attendance_policies"

    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, unique=True, index=True)
    latitude: Mapped[Decimal] = mapped_column(Numeric(10, 7), nullable=False)
    longitude: Mapped[Decimal] = mapped_column(Numeric(10, 7), nullable=False)
    radius_m: Mapped[int] = mapped_column(Integer, nullable=False, default=150)
    max_accuracy_m: Mapped[int] = mapped_column(Integer, nullable=False, default=50)
    max_fix_age_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    max_future_skew_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    require_gps_at_end: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)


class KitchenAttendanceChallenge(Base):
    __tablename__ = "kitchen_attendance_challenges"

    challenge_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(Integer, nullable=False)
    device_id: Mapped[str] = mapped_column(String(100), nullable=False)
    action: Mapped[str] = mapped_column(String(10), nullable=False)   # START|END
    expires_at: Mapped[datetime] = mapped_column(TZ, nullable=False)
    consumed_at: Mapped[Optional[datetime]] = mapped_column(TZ, nullable=True)
    consumed_by_session: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)


class KitchenAttendanceSession(Base):
    __tablename__ = "kitchen_attendance_sessions"
    __table_args__ = (
        Index("uq_kitchen_attendance_open_user", "user_id", unique=True,
              postgresql_where=__import__("sqlalchemy").text("status = 'OPEN'")),
    )

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    device_id: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="OPEN", index=True)   # OPEN|CLOSED|CORRECTED
    started_at: Mapped[datetime] = mapped_column(TZ, nullable=False)
    ended_at: Mapped[Optional[datetime]] = mapped_column(TZ, nullable=True)
    start_lat: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 7), nullable=True)
    start_lng: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 7), nullable=True)
    start_accuracy_m: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    end_lat: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 7), nullable=True)
    end_lng: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 7), nullable=True)
    end_accuracy_m: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    gps_verified: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    requires_review: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    effective_started_at: Mapped[Optional[datetime]] = mapped_column(TZ, nullable=True)
    effective_ended_at: Mapped[Optional[datetime]] = mapped_column(TZ, nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)

    @property
    def worked_seconds(self) -> Optional[int]:
        start = self.effective_started_at or self.started_at
        end = self.effective_ended_at or self.ended_at
        if start is None or end is None:
            return None
        return max(0, int((end - start).total_seconds()))


class KitchenAttendanceCorrection(Base):
    __tablename__ = "kitchen_attendance_corrections"

    session_id: Mapped[int] = mapped_column(ForeignKey("kitchen_attendance_sessions.id"), nullable=False, index=True)
    started_at: Mapped[datetime] = mapped_column(TZ, nullable=False)
    ended_at: Mapped[datetime] = mapped_column(TZ, nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    actor_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)


# ---------- chop (print agent) ----------
class KitchenPrintPairingCode(Base):
    __tablename__ = "kitchen_print_pairing_codes"

    code_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    pairing_id: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    branch_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    device_name: Mapped[str] = mapped_column(String(100), nullable=False)
    requested_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    expires_at: Mapped[datetime] = mapped_column(TZ, nullable=False)
    used_at: Mapped[Optional[datetime]] = mapped_column(TZ, nullable=True)
    agent_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)


class KitchenPrintAgent(Base):
    __tablename__ = "kitchen_print_agents"

    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    device_id: Mapped[str] = mapped_column(String(100), nullable=False)
    device_name: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    token_expires_at: Mapped[datetime] = mapped_column(TZ, nullable=False)
    # Oldingi token (renew paytida): yangi token yetib bormasa, qisqa muddat amal qiladi.
    prev_token_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    prev_token_expires_at: Mapped[Optional[datetime]] = mapped_column(TZ, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="ACTIVE", index=True)   # ACTIVE|REVOKED
    last_seen_at: Mapped[Optional[datetime]] = mapped_column(TZ, nullable=True)
    revoked_at: Mapped[Optional[datetime]] = mapped_column(TZ, nullable=True)
    revoke_reason: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    printer_status: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)


class KitchenPrinter(Base):
    __tablename__ = "kitchen_printers"

    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    agent_id: Mapped[int] = mapped_column(ForeignKey("kitchen_print_agents.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    connection_kind: Mapped[str] = mapped_column(String(20), nullable=False)   # NETWORK|WINDOWS_QUEUE
    address: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    port: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    queue_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    paper_width_mm: Mapped[int] = mapped_column(Integer, nullable=False, default=80)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)


class KitchenPrintRoute(Base):
    """Chop yo'nalishi: bo'lim (KITCHEN_TICKET) yoki filial hujjat turi (PREBILL / SALE_RECEIPT)."""
    __tablename__ = "kitchen_print_routes"
    __table_args__ = (Index("uq_kitchen_print_route", "branch_id", "document_type", "station_id", unique=True),)

    branch_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    document_type: Mapped[str] = mapped_column(String(30), nullable=False)
    station_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    printer_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    copies: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    version: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)


class KitchenPrintJob(Base):
    __tablename__ = "kitchen_print_jobs"
    __table_args__ = (
        Index("uq_kitchen_print_job_source", "printer_id", "document_type", "source_id", "document_version", "copy_of",
              unique=True, postgresql_where=__import__("sqlalchemy").text("copy_of IS NULL")),
    )

    branch_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    printer_id: Mapped[int] = mapped_column(ForeignKey("kitchen_printers.id"), nullable=False, index=True)
    document_type: Mapped[str] = mapped_column(String(30), nullable=False)   # KITCHEN_TICKET|KITCHEN_CANCEL|PREBILL|SALE_RECEIPT
    source_id: Mapped[int] = mapped_column(Integer, nullable=False)          # ticket_id / order_id / sale_id
    document_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    document: Mapped[dict] = mapped_column(JSONB, nullable=False)
    document_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="PENDING", index=True)
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    lease_token: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    lease_expires_at: Mapped[Optional[datetime]] = mapped_column(TZ, nullable=True)
    leased_by_agent: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    requested_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    order_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    copy_of: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    copy_reason: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    physically_verified: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    result_outcome: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    result_error: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    bytes_sent: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    transport_receipt: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    resolve_reason: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)


# ---------- rasmlar ----------
class KitchenImage(Base):  # noqa: E302
    __tablename__ = "kitchen_images"

    branch_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    upload_id: Mapped[str] = mapped_column(String(40), nullable=False, unique=True, index=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="PENDING", index=True)  # PENDING|PROCESSING|READY|FAILED|DELETED
    file_name: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    content_type: Mapped[str] = mapped_column(String(50), nullable=False, default="")
    declared_size: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    declared_sha256: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    size_bytes: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    width: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    height: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    error_code: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    uploaded_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    expires_at: Mapped[datetime] = mapped_column(TZ, nullable=False)
    attached_product_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)


# ---------- tarkibi tanlanadigan taomlar (CR10) ----------
class KitchenComposition(Base):
    """Tarkibi tanlanadigan taom (masalan «Bishteks») — filialdagi konfiguratsiya. Bitta narxlash modeli:
    porsiya narxi = asosiy narx (`base_mode`: CATALOG — taomning katalog narxi, NONE — 0) + Σ tanlangan tarkib
    (miqdor × tarkib narxi). Tarkib narxi — tarkib mahsulotining katalog narxi yoki belgilangan narx (0 — bepul).
    `version` — konfiguratsiya reviziyasi: har o'zgarishda +1 (quote va yuborish shu bilan keladi)."""
    __tablename__ = "kitchen_compositions"
    __table_args__ = (Index("uq_kitchen_composition", "branch_id", "product_id", unique=True),)

    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), nullable=False, index=True)
    base_mode: Mapped[str] = mapped_column(String(10), nullable=False, default="CATALOG")   # CATALOG|NONE
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    updated_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)


class KitchenCompositionGroup(Base):
    """Tanlov guruhi (Garnir / Kotlet / Sous): majburiyligi va guruhdagi jami miqdor chegarasi."""
    __tablename__ = "kitchen_composition_groups"

    composition_id: Mapped[int] = mapped_column(ForeignKey("kitchen_compositions.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    required: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    min_qty: Mapped[Decimal] = _qty()
    max_qty: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 3), nullable=True)   # null — chegara yo'q
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)


class KitchenCompositionOption(Base):
    """Tanlanadigan tarkib — haqiqiy katalog mahsulotiga bog'langan (qoldiq / porsiya shu mahsulot bo'yicha)."""
    __tablename__ = "kitchen_composition_options"

    composition_id: Mapped[int] = mapped_column(ForeignKey("kitchen_compositions.id"), nullable=False, index=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("kitchen_composition_groups.id"), nullable=False, index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    qty_step: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=Decimal("1"), server_default="1", nullable=False)
    min_qty: Mapped[Decimal] = _qty()          # tanlansa — kamida (0 — cheklov yo'q)
    max_qty: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 3), nullable=True)
    default_qty: Mapped[Decimal] = _qty()      # ilovadagi dastlabki tanlov (server majburlamaydi)
    price_mode: Mapped[str] = mapped_column(String(10), nullable=False, default="CATALOG")   # CATALOG|FIXED
    price: Mapped[Decimal] = _money()          # FIXED — bir birlik narxi (0 — bepul)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)


class KitchenOrderItemComponent(Base):
    """Tarkibli taom qatorining tarkibi — snapshot (bitta asosiy porsiya uchun miqdor va narx). Jami sarf = qator
    miqdori × `quantity`. Katalog/narx keyin o'zgarsa ham eski hisob va chek o'zgarmaydi."""
    __tablename__ = "kitchen_order_item_components"

    order_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    item_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    option_id: Mapped[int] = mapped_column(Integer, nullable=False)
    group_id: Mapped[int] = mapped_column(Integer, nullable=False)
    group_name: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    product_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    unit: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    unit_price: Mapped[Decimal] = _money()
    amount: Mapped[Decimal] = _money()          # bitta asosiy porsiya uchun: quantity × unit_price
    station_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    availability_mode: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)


# Runtime kafolati va migratsiya uchun yaratish tartibi (FK bog'liqliklari bo'yicha)
RUNTIME_TABLE_ORDER = (
    KitchenIdempotencyKey, KitchenEvent, KitchenFloor, KitchenReservation, KitchenSeating,
    KitchenStation, KitchenStationMember, KitchenProductSetting,
    KitchenDay, KitchenDayBalance, KitchenDayMovement,
    KitchenTicket, KitchenOrderReturn, KitchenBranchSettings, KitchenPriceHistory,
    KitchenAttendancePolicy, KitchenAttendanceChallenge, KitchenAttendanceSession, KitchenAttendanceCorrection,
    KitchenPrintPairingCode, KitchenPrintAgent, KitchenPrinter, KitchenPrintRoute, KitchenPrintJob,
    KitchenImage,
    KitchenComposition, KitchenCompositionGroup, KitchenCompositionOption, KitchenOrderItemComponent,
)
