from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import Boolean, DateTime, Index, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from apps.base.models import Base

# Savatdan qanday chiqib ketdi
KIND_REMOVE = "REMOVE"        # qator o'chirildi (savat tugmasi, keypad «o'chirish»)
KIND_DECREASE = "DECREASE"    # soni / og'irligi kamaytirildi — farqi
KIND_CLEAR = "CLEAR"          # butun savat tozalandi
KIND_TAB_CLOSE = "TAB_CLOSE"  # mijoz tabi yopildi
KIND_RESET = "RESET"          # ma'lumotlarni tiklash / hisobdan chiqish — savatdagilar
KINDS = (KIND_REMOVE, KIND_DECREASE, KIND_CLEAR, KIND_TAB_CLOSE, KIND_RESET)


class CartRemoval(Base):
    """Kassa savatidan sotilmasdan chiqib ketgan tovar — kassa dasturi har o'chirishni yozib, serverga yuboradi.

    Hech qachon o'chirilmaydi. `cart_id` — kassadagi bitta savat (mijoz); savat sotilsa, uning yozuvlari
    `sale_external_id` bilan chekka bog'lanadi (sotuv serverga keyin kelsa ham — o'qishda `sales.external_id`
    bo'yicha topiladi). Savat sotuvsiz tozalansa yoki tab yopilsa — chek yo'q. O'chirish bekor qilinsa
    (kassada «Qaytarish») — `undone`. `quantity` — sotuvdagi birlikda (dona yoki kg), `price` — bir birlik
    narxi, `amount` — o'chirilgan qismning puli (chegirmasiz). `happened_at` — kassa vaqti."""

    __tablename__ = "cart_removals"
    __table_args__ = (
        Index("ix_cart_removals_happened", "happened_at"),
        Index("ix_cart_removals_cashier_happened", "cashier_id", "happened_at"),
    )

    external_id: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default=KIND_REMOVE)
    product_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    product_name: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    barcode: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=Decimal("0"))
    price: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False, default=Decimal("0"))
    amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False, default=Decimal("0"))
    cashier_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    cashier_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    station_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    branch_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    device_uuid: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    cart_id: Mapped[str] = mapped_column(String(100), nullable=False, default="", index=True)
    sale_external_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)
    happened_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    undone: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")

    def __str__(self):
        return f"{self.kind} {self.product_name} × {self.quantity}"
