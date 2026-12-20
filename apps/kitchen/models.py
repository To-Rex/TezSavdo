"""Oshxona (KITCHEN): xonalar (zallar), stollar va stol buyurtmalari.

Magazin uchun hech narsa o'zgarmaydi — bu jadvallar faqat oshxona rejimida
ishlatiladi, lekin har tenant bazasida bor (bo'sh turadi). Buyurtma stolga
ochiladi, taomlar qo'shiladi/olib tashlanadi, oshxona ekrani taom holatini
yuritadi; yopilganda `create_sale_idempotent` orqali ODDIY SOTUVga aylanadi —
qoldiq, mijoz qarzi, fiskal, 1C navbati hammasi sotuvning mavjud yo'li bilan
ketadi. Buyurtmaning o'zi 1C'ga chiqmaydi (sotuv nuqtasi kabi ichki).
Yozuvlar o'chirilmaydi: xona/stol — `deleted_at`, buyurtma — CANCELLED,
taom qatori — CANCELLED holati.
"""
import enum as python_enum
from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String
from sqlalchemy import Enum as SQLAlchemyEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from apps.base.models import Base


class KitchenOrderStatus(str, python_enum.Enum):
    OPEN = "OPEN"              # stol band, taomlar qo'shilmoqda
    CLOSED = "CLOSED"          # hisob yopildi — sotuv yaratildi (sale_id)
    CANCELLED = "CANCELLED"    # sotuvsiz bekor qilindi (stol bo'shadi)


class KitchenItemStatus(str, python_enum.Enum):
    NEW = "NEW"                # oshxonaga yuborildi, hali olinmagan
    COOKING = "COOKING"        # tayyorlanmoqda
    READY = "READY"            # tayyor — ofitsiant olib chiqadi
    SERVED = "SERVED"          # stolga berildi
    CANCELLED = "CANCELLED"    # bekor qilindi — hisobga kirmaydi


class KitchenHall(Base):
    """Xona / zal: «Asosiy zal», «Yozgi ayvon», «VIP 1» — stollar guruhi; filialga bog'lanadi."""
    __tablename__ = "kitchen_halls"

    name: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    company_id: Mapped[Optional[int]] = mapped_column(ForeignKey("companies.id"), nullable=True, index=True)
    # Filial; null — hamma filial uchun umumiy (sotuv nuqtasi kabi, tavsiya etilmaydi)
    branch_id: Mapped[Optional[int]] = mapped_column(ForeignKey("branches.id"), nullable=True, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    note: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    # v2 (oo9f5a6b7c8d): qavat va optimistik versiya — v1 uchun ixtiyoriy
    floor_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)

    tables: Mapped[list["KitchenTable"]] = relationship("KitchenTable", back_populates="hall")

    def __str__(self):
        return str(self.name)


class KitchenTable(Base):
    """Stol: xona ichida nomi/raqami, o'rindiq soni; bir vaqtda bitta OCHIQ buyurtma."""
    __tablename__ = "kitchen_tables"

    hall_id: Mapped[int] = mapped_column(ForeignKey("kitchen_halls.id"), nullable=False, index=True)
    company_id: Mapped[Optional[int]] = mapped_column(ForeignKey("companies.id"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(50), nullable=False)
    seats: Mapped[int] = mapped_column(Integer, default=4, server_default="4", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    # Stol xaritasi uchun joylashuv (ixtiyoriy; kassa dasturi chizadi)
    pos_x: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    pos_y: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # v2: xizmat joyi turi — TABLE (stol) | ROOM (xona) | SUPA (so'ri); versiya
    place_type: Mapped[str] = mapped_column(String(10), default="TABLE", server_default="TABLE", nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)

    hall: Mapped["KitchenHall"] = relationship("KitchenHall", back_populates="tables")

    def __str__(self):
        return str(self.name)


class KitchenOrder(Base):
    """Stol buyurtmasi (ochiq hisob). Yopilganda `sale_id` — yaratilgan sotuv."""
    __tablename__ = "kitchen_orders"

    # Kassa bergan unikal kod — idempotentlik kaliti (bermasa server beradi: KO-…)
    external_id: Mapped[str] = mapped_column(String(100), nullable=False, unique=True, index=True)
    company_id: Mapped[Optional[int]] = mapped_column(ForeignKey("companies.id"), nullable=True, index=True)
    branch_id: Mapped[Optional[int]] = mapped_column(ForeignKey("branches.id"), nullable=True, index=True)
    # Stol; null — olib ketish / yetkazib berish (stolsiz buyurtma)
    table_id: Mapped[Optional[int]] = mapped_column(ForeignKey("kitchen_tables.id"), nullable=True, index=True)
    status: Mapped[KitchenOrderStatus] = mapped_column(
        SQLAlchemyEnum(KitchenOrderStatus, native_enum=False, length=20),
        default=KitchenOrderStatus.OPEN, server_default="OPEN", nullable=False, index=True,
    )
    guests: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    customer_id: Mapped[Optional[int]] = mapped_column(ForeignKey("customers.id"), nullable=True, index=True)
    # Ofitsiant / buyurtmani ochgan xodim
    waiter_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    waiter_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    note: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    # Σ faol qatorlar amount − discount_amount (qator o'zgarganda qayta hisoblanadi)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), default=0, server_default="0", nullable=False)
    discount_amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), default=0, server_default="0", nullable=False)
    opened_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)
    closed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    closed_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    closed_by_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    cancel_reason: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    sale_id: Mapped[Optional[int]] = mapped_column(ForeignKey("sales.id"), nullable=True, index=True)
    # v2 (oo9f5a6b7c8d): uch mustaqil holat + versiya. v1 buyurtmada standart qiymatlar turadi.
    workflow_version: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)
    seating_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    financial_status: Mapped[str] = mapped_column(String(20), default="UNPAID", server_default="UNPAID", nullable=False)
    kitchen_status: Mapped[str] = mapped_column(String(20), default="PENDING", server_default="PENDING", nullable=False)
    occupancy_status: Mapped[str] = mapped_column(String(20), default="NOT_APPLICABLE", server_default="NOT_APPLICABLE", nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)
    debt_amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), default=Decimal("0"), server_default="0", nullable=False)
    debt_due_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    paid_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    # v2.1 (qq1b7c8d9e0f): narx siyosati snapshoti (birinchi yuborishda) va hisoblangan summalar (PAID'da muzlaydi)
    pricing_policy_version: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    service_rate: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 2), nullable=True)
    commission_rate: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 2), nullable=True)
    discount_percent: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 2), nullable=True)
    service_amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), default=Decimal("0"), server_default="0", nullable=False)
    commission_amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), default=Decimal("0"), server_default="0", nullable=False)
    # CR11 (al1d7e8f9a0b): STANDARD — oddiy (ofitsiant / olib ketish); SELF_SERVICE — kassirning stolli o'ziga xizmat
    # sotuvi (oshxona ticketi va oshxona chopi yaratilmaydi). Ochilganda belgilanadi va o'zgarmaydi.
    service_mode: Mapped[str] = mapped_column(String(20), default="STANDARD", server_default="STANDARD", nullable=False)

    items: Mapped[list["KitchenOrderItem"]] = relationship(
        "KitchenOrderItem", back_populates="order", cascade="all, delete-orphan",
        order_by="KitchenOrderItem.id",
    )

    @property
    def is_open(self) -> bool:
        return str(getattr(self.status, "value", self.status)) == KitchenOrderStatus.OPEN.value

    def __str__(self):
        return f"KO#{self.id} {self.status}"


class KitchenOrderItem(Base):
    """Buyurtma qatori — bitta taom (yoki bir xil taomdan bir nechta)."""
    __tablename__ = "kitchen_order_items"

    order_id: Mapped[int] = mapped_column(
        ForeignKey("kitchen_orders.id", ondelete="CASCADE"), nullable=False, index=True,
    )
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), nullable=False, index=True)
    # Nomi suratga olinadi — menyu o'zgarsa ham chek va oshxona ekrani o'sha nomni ko'rsatadi
    product_name: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    price: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    discount: Mapped[Decimal] = mapped_column(Numeric(16, 2), default=0, server_default="0", nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    status: Mapped[KitchenItemStatus] = mapped_column(
        SQLAlchemyEnum(KitchenItemStatus, native_enum=False, length=20),
        default=KitchenItemStatus.NEW, server_default="NEW", nullable=False, index=True,
    )
    # Oshxona uchun izoh: «achchiqsiz», «piyozsiz»
    note: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    # Qaysi «yuborish»da qo'shilgan (1 — birinchi buyurtma, 2 — qo'shimcha …) — oshxona ekrani guruhlaydi
    course: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)
    added_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    ready_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    served_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    # v2 (oo9f5a6b7c8d): ticket, mijoz qator kodi, bo'lim, kun va miqdor bucketlari.
    # v1 qatorda `status` ishlaydi, bucketlar 0 turadi.
    ticket_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    client_line_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    station_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    day_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    availability_mode: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    waiting_qty: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=Decimal("0"), server_default="0", nullable=False)
    preparing_qty: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=Decimal("0"), server_default="0", nullable=False)
    ready_qty: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=Decimal("0"), server_default="0", nullable=False)
    handed_qty: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=Decimal("0"), server_default="0", nullable=False)
    cancelled_qty: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=Decimal("0"), server_default="0", nullable=False)
    returned_qty: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=Decimal("0"), server_default="0", nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)
    # v2.1 (pp0a6b7c8d9e): settle paytida muzlaydi — to'langan miqdor va xizmat haqi ulushi (qaytarish shundan)
    settled_qty: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 3), nullable=True)
    service_amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), default=Decimal("0"), server_default="0", nullable=False)
    # CR10 (al1d7e8f9a0b): tarkibli taom — konfiguratsiya reviziyasi va asosiy narx qismi (tarkib — `kitchen_order_item_components`)
    composition_version: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    base_price: Mapped[Optional[Decimal]] = mapped_column(Numeric(16, 2), nullable=True)
    # Mahsulot birligi snapshot'i (am2e8f9a0b1c): qator yaratilgan paytdagi `products.unit` — keyin katalog o'zgarsa ham
    # chek / prebill shu birlikni chiqaradi. NULL — eski qator: hujjat katalogdagi joriy birlikdan oladi (fallback)
    unit: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    order: Mapped["KitchenOrder"] = relationship("KitchenOrder", back_populates="items")

    @property
    def is_active(self) -> bool:
        return str(getattr(self.status, "value", self.status)) != KitchenItemStatus.CANCELLED.value

    def __str__(self):
        return f"{self.product_name} × {self.quantity}"
