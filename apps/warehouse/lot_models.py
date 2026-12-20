"""Partiya (lot) hisobi — FIFO (egasining qarori 2026-12-04).

**Nega kerak.** Hozir ombor bitta raqam: `stocks.quantity`. «10 dona 5 000 so'mdan,
keyin 15 dona 7 000 so'mdan keldi» — tizim buni bilmaydi. Shu sabab:

  * tannarx aniq emas (`products.cost_price` — bitta qiymat);
  * foyda hisoboti noto'g'ri (partiyalar aralashsa);
  * qaysi partiyadan sotilganini keyin topib bo'lmaydi.

**1C O'CHIQ yoki GIBRID kompaniyada** (`lots.enabled()`). Oddiy «1C boshqaradi» rejimida 1C qoldiqni
tannarxsiz butun raqam bilan yuboradi — partiya yuritilmaydi. Gibridda (2026-12-18) 1C qoldiq elementida
tannarx / yaroqlilik / kirim sanasini yuboradi va partiya shundan ochiladi; surat kelsa partiyalar farqqa
moslashadi (`sync.services._snapshot_lots`).

**Qanday ishlaydi.**

  * Har KIRIM (`INCOME`) yangi partiya yaratadi: miqdor, tannarx, yaroqlilik sanasi.
  * `stocks.quantity` **qoladi** — yig'indi (tezlik uchun). Partiyalar yig'indisi unga
    teng bo'lishi kerak (`lots_sum_matches` — test qo'riqlaydi).
  * Sotuvda **FIFO**: `received_at` bo'yicha eng eski partiyadan boshlab yechiladi
    (`consume`). Tannarx o'sha partiyalardan olinadi.
  * Har bir yechim `stock_lot_moves` da iz qoldiradi — qaytarish/storno shu iz bo'yicha
    qaytaradi (sotuvdan keyin tarkib o'zgarsa ham).

**Parchalanmagan umumiy qoldiq.** Eski ma'lumotda partiya yo'q — migratsiya har
`stocks` qatori uchun bitta «boshlang'ich» partiya yaratadi (`OPENING`, tannarx =
`products.cost_price`, sana = qoldiqning oxirgi harakati yoki bugun).

**Minusga sotuv.** Kassa oflayn sotuvni rad etmaydi — qoldiq nolga tushsa ham sotadi.
Shu sabab `consume` partiya yetmasa **qolganini `STOCK_LOT_SHORTFALL`** partiyasiz
yechim sifatida yozadi (manfiy qoldiq bilan, tannarx = tovarning oxirgi ma'lum
tannarxi). Bu mavjud xatti-harakatni buzmaydi — faqat iz qoldiradi.
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, Integer, Numeric, String, text
from sqlalchemy.orm import Mapped, mapped_column

from apps.base.models import Base

ZERO = Decimal("0")

#: Partiya manbai
SOURCE_OPENING = "OPENING"        # migratsiya yaratgan (eski qoldiq)
SOURCE_INCOME = "INCOME"          # oddiy kirim
SOURCE_RETURN = "RETURN"          # qaytarishdan qaytgan tovar
SOURCE_ADJUSTMENT = "ADJUSTMENT"  # qo'lda tuzatish (reviziya, ortiqcha)


class StockLot(Base):
    """Bitta kirim partiyasi: qancha keldi, qanchasi qoldi, qanday tannarxda."""
    __tablename__ = "stock_lots"
    __table_args__ = (
        # FIFO tanlovi: tovar + ombor bo'yicha eng eski, qoldig'i bor partiya
        Index("ix_stock_lots_fifo", "product_id", "warehouse_id", "received_at",
              postgresql_where=text("quantity_left > 0")),
        Index("ix_stock_lots_expiry", "expiry_date",
              postgresql_where=text("quantity_left > 0 AND expiry_date IS NOT NULL")),
    )

    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    warehouse_id: Mapped[int] = mapped_column(
        ForeignKey("warehouses.id", ondelete="CASCADE"), nullable=False, index=True)

    #: Kelgan miqdor va qolgan miqdor (musbat)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    quantity_left: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)

    #: Tannarx — bir dona uchun, shu partiyaniki (butun raqamga yaxlitlanmaydi: 3 xona)
    cost_price: Mapped[Decimal] = mapped_column(
        Numeric(16, 4), nullable=False, default=ZERO, server_default="0")

    #: Tannarx boshqa valyutada kelgan bo'lsa (1C `STOCK` → `currency`) — asl narx, valyutasi va so'mga o'girilgan kurs;
    #: `cost_price` baribir HAR DOIM so'mda (sotuv tannarxi, hisobotlar). Bo'sh — tannarx so'mda kelgan.
    cost_cur: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 6), nullable=True)
    cost_currency: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    currency_rate: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 6), nullable=True)
    #: Shu partiyani TANNARXIDAN PAST sotish mumkinmi (1C `STOCK` → `allow_below_cost`). `False` — taqiq: kassaga
    #: «eng past narx» boradi (`lots.price_floors`). Bo'sh / `True` — cheklov yo'q (mavjud hamma partiya, avvalgidek).
    allow_below_cost: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)

    #: FIFO tartibi shu sana bo'yicha
    received_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)
    expiry_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)

    #: Hujjat izi: qaysi kirim yaratdi (1C `document_id`, admin izohi, sotuv `external_id`)
    source: Mapped[str] = mapped_column(String(20), nullable=False, default=SOURCE_INCOME,
                                        server_default=SOURCE_INCOME)
    document_type: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    document_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)
    note: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    #: Yopilgan (quantity_left = 0) — lekin qator qoladi: tarix va qaytarish uchun
    is_closed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False,
                                            server_default="false")

    def __str__(self) -> str:
        return f"lot {self.id}: {self.product_id}@{self.warehouse_id} {self.quantity_left}/{self.quantity}"


class StockLotMove(Base):
    """Partiyadan yechim izi — qaysi hujjat qaysi partiyadan qancha oldi.

    Qaytarish / storno / chek tahriri shu jadval bo'yicha qaytaradi: sotuvdan keyin
    tovar tarkibi yoki partiyalar o'zgarsa ham to'g'ri partiyaga qaytadi.
    """
    __tablename__ = "stock_lot_moves"
    __table_args__ = (
        Index("ix_stock_lot_moves_doc", "document_type", "document_id"),
        Index("ix_stock_lot_moves_lot", "lot_id"),
    )

    #: NULL — partiyasiz yechim (minusga sotuv): migratsiya ham ustunni bo'sh qo'yadi; model ham shunday bo'lsin,
    #: aks holda migratsiyasiz yaratilgan bazada (runtime kafolati) minusga sotuv IntegrityError bilan yiqilardi
    lot_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("stock_lots.id", ondelete="CASCADE"), nullable=True)
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    warehouse_id: Mapped[int] = mapped_column(
        ForeignKey("warehouses.id", ondelete="CASCADE"), nullable=False)

    #: MANFIY — partiyadan olingan (sotuv); MUSBAT — qaytarilgan (storno/qaytarish)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    #: O'sha paytdagi tannarx (foyda hisoboti uchun surat)
    cost_price: Mapped[Decimal] = mapped_column(
        Numeric(16, 4), nullable=False, default=ZERO, server_default="0")

    #: Hujjat: SALE / RETURN / SALE_CANCEL / RETURN_CANCEL / SALE_EDIT / INCOME / …
    document_type: Mapped[str] = mapped_column(String(50), nullable=False)
    document_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    #: Qaysi hujjatning yechimi qaytarilmoqda / qaytarilgani qayta olinmoqda: qaytarish va storno — SOTUV raqami,
    #: qaytarishni bekor qilish — QAYTARISH raqami. Shu bilan bitta sotuvdan bir necha qaytarish olinganda ham
    #: partiyaga sotuvda olinganidan ko'p qaytmaydi (`lots.restore`).
    source_document_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)
    note: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)

    def __str__(self) -> str:
        return f"move {self.lot_id}: {self.quantity} ({self.document_type})"
