import enum as python_enum
from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import Boolean, Date, DateTime, Text
from sqlalchemy import Enum as SQLAlchemyEnum
from sqlalchemy import ForeignKey, Index, Integer, Numeric, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from apps.base.models import Base


class SaleStatus(str, python_enum.Enum):
    COMPLETED = "COMPLETED"
    RETURNED = "RETURNED"
    PARTIAL_RETURN = "PARTIAL_RETURN"
    CANCELLED = "CANCELLED"


class FiscalStatus(str, python_enum.Enum):
    NOT_REQUIRED = "NOT_REQUIRED"
    PENDING = "PENDING"
    DONE = "DONE"
    FAILED = "FAILED"


class PaymentType(str, python_enum.Enum):
    CASH = "CASH"
    CARD = "CARD"
    TRANSFER = "TRANSFER"
    BONUS = "BONUS"
    DEBT = "DEBT"
    OTHER = "OTHER"


class PaymentStatus(str, python_enum.Enum):
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


# Qaytarish holati (`sale_returns.status`): oddiy satr — eski yozuvlar va 1C uchun barqaror.
RETURN_STATUS_COMPLETED = "COMPLETED"
RETURN_STATUS_CANCELLED = "CANCELLED"


# Kassa (to'lov hisobi) turi — pul qanday kanaldan tushadi. Smena/X hisobotidagi
# `by_cashbox[].type` (to'lov turi) bilan bir xil lug'at; BONUS/DEBT kassa bo'lmaydi.
# Eski kassalarda NULL — "noma'lum/legacy", klient nomidan taxmin qilmasin.
CASHBOX_TYPES = ("CASH", "CARD", "TRANSFER", "OTHER")


def normalize_cashbox_type(value) -> str | None:
    """`type` kiritmasi: bo'sh → None; lug'atdan tashqari → ValueError."""
    code = str(value or "").strip().upper()
    if not code:
        return None
    if code not in CASHBOX_TYPES:
        raise ValueError(f"cashbox type must be one of {', '.join(CASHBOX_TYPES)}: {value!r}")
    return code


class Cashbox(Base):
    __tablename__ = "cashboxes"

    name: Mapped[str] = mapped_column(String, nullable=False, index=True)
    type: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    external_id: Mapped[Optional[str]] = mapped_column(
        String(100), unique=True, nullable=True, index=True
    )
    branch_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("branches.id"), nullable=True, index=True
    )
    device_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("devices.id"), nullable=True, index=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # Kassa valyutasi (ixtiyoriy, docs/MULTI_CURRENCY.md): USD, EUR … — shu valyutadagi pul uchun kassa. Bo'sh — avvalgidek
    # (so'm / belgilanmagan): eski kassalar o'zgarmaydi.
    currency: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    # Ro'yxatdagi o'rni: admin panel / menejer belgilaydi, kassa dasturi shu
    # tartibda ko'rsatadi. Teng bo'lsa id bo'yicha (avvalgi tartib).
    sort_order: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False
    )

    def __str__(self):
        return str(self.name)


class Sale(Base):
    __tablename__ = "sales"
    # Hisobotlar katta hajmda ham tez ishlashi uchun kompozit indekslar
    __table_args__ = (
        Index("ix_sales_branch_created", "branch_id", "created_at"),
        Index("ix_sales_created", "created_at"),
    )

    # POS yuboradigan unikal ID — dublikatdan himoya (idempotency)
    external_id: Mapped[str] = mapped_column(
        String(100), unique=True, nullable=False, index=True
    )
    branch_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("branches.id"), nullable=True, index=True
    )
    warehouse_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("warehouses.id"), nullable=True, index=True
    )
    cashbox_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("cashboxes.id"), nullable=True, index=True
    )
    cashier_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id"), nullable=True, index=True
    )
    customer_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("customers.id"), nullable=True, index=True
    )
    # Sotuv nuqtasi (kassa stansiyasi) — faqat hisobot uchun, 1C'ga chiqmaydi
    station_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("pos_stations.id"), nullable=True, index=True
    )

    total_amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    discount_amount: Mapped[Decimal] = mapped_column(
        Numeric(16, 2), default=Decimal("0"), nullable=False
    )
    # discount_amount ning aksiyalardan kelgan qismi (qatorlardagi promo_discount jami) — faqat ma'lumot
    promo_discount: Mapped[Decimal] = mapped_column(
        Numeric(16, 2), default=Decimal("0"), server_default="0", nullable=False
    )
    # Qaytim — faqat ma'lumot uchun (chek): kassa mijozdan jamidan ko'p naqd
    # olganda nechani olgani va nechani qaytargani. payments[] allaqachon sof
    # summani (qaytim ayirilgan) saqlaydi, shuning uchun bu ikki ustun
    # hisob-kitobga, qarzga, hisobotlarga va 1C'ga ta'sir qilmaydi.
    cash_received: Mapped[Decimal] = mapped_column(
        Numeric(16, 2), default=Decimal("0"), server_default="0", nullable=False
    )
    change_amount: Mapped[Decimal] = mapped_column(
        Numeric(16, 2), default=Decimal("0"), server_default="0", nullable=False
    )
    # Sotuv valyutasi (docs/MULTI_CURRENCY.md). Yuqoridagi summalar HAR DOIM so'mda (valyutadagi sotuvda — sotuv kursi
    # bo'yicha so'mga o'girilgani): hisobotlar, keshbek va fiskal chek o'zgarmaydi. `currency` so'mdan boshqa bo'lsa
    # `total_amount_cur` — jami shu valyutada (mijoz qarzi ham shu valyutada yuradi), `currency_rate` — sotuv paytidagi
    # kurs (1 birlik valyuta necha so'm; kassa yozadi, server qayta hisoblamaydi). So'mdagi sotuv: UZS, 1, bo'sh.
    currency: Mapped[str] = mapped_column(String(10), default="UZS", server_default="UZS", nullable=False)
    currency_rate: Mapped[Decimal] = mapped_column(
        Numeric(18, 6), default=Decimal("1"), server_default="1", nullable=False
    )
    total_amount_cur: Mapped[Optional[Decimal]] = mapped_column(Numeric(16, 2), nullable=True)
    status: Mapped[SaleStatus] = mapped_column(
        SQLAlchemyEnum(SaleStatus, native_enum=False),
        default=SaleStatus.COMPLETED,
        nullable=False,
        index=True,
    )
    fiscal_status: Mapped[FiscalStatus] = mapped_column(
        SQLAlchemyEnum(FiscalStatus, native_enum=False),
        default=FiscalStatus.NOT_REQUIRED,
        nullable=False,
        index=True,
    )

    sold_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    # Qarz muddati — qarzga sotuvda mijoz qarzni qachon qaytarishi (kassir kiritadi, admin «Qarz muddatlari»
    # yoki sotuv sahifasida o'zgartira oladi). Qarzsiz sotuvda bo'sh. Sotuvning hali yopilmagan qarzi —
    # `apps/customer/debt_due.py` (mijoz jurnali bo'yicha, FIFO).
    debt_due_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    # Kassirning sotuvga izohi (masalan: «oyligidan keyin beradi») — 500 belgigacha.
    comment: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    # Fitnes rejimida sotuv qaysi kassa smenasiga tegishli (`apps.fitness`); magazin/oshxonada NULL
    fitness_shift_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # Sotuv manbasi: "POS" — kassa dasturida sotilgan, "1C" — tarixiy import
    # (POST /api/v1/sync/from-1c). Admin panelda «Manba» ustunida ko'rinadi.
    origin: Mapped[str] = mapped_column(
        String(10), default="POS", server_default="POS", nullable=False
    )

    synced_to_1c: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    onec_document_id: Mapped[Optional[str]] = mapped_column(
        String(100), nullable=True
    )

    # Bekor qilish (storno): sotuv o'chirilmaydi, status CANCELLED bo'ladi.
    # Qoldiq omborga qaytadi, mijoz qarzi yopiladi, hisobotlarga kirmaydi.
    cancelled_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    # Kim bekor qildi: "1C" yoki foydalanuvchi nomi
    cancelled_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    cancel_reason: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)

    # O'chirish (egasining talabi 2026-12-08) — stornodan ALOHIDA amal (`services.delete_sale`): storno + «O'chirilgan»
    # belgisi. Sotuv bazada to'liq qoladi, holati `CANCELLED` (kassa va 1C kontrakti — yangi holat qo'shilmagan),
    # ro'yxatda esa «O'chirilgan» bo'lib ko'rinadi. `deleted_at` EMAS: u yozuvni ro'yxatlardan yashiradi (kassa sotuvning
    # bekor bo'lganini bilmay qolardi).
    removed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    # Kim o'chirdi: "1C" yoki foydalanuvchi nomi
    removed_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    remove_reason: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)

    # Tahrir tarixi: nechinchi versiya (0 — asl), oxirgi tahrir qachon va kim.
    # Har tahrirning oldingi/keyingi holati sale_revisions da to'liq saqlanadi.
    revision: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    edited_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    edited_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    items: Mapped[list["SaleItem"]] = relationship(
        "SaleItem", back_populates="sale_rel", cascade="all, delete-orphan"
    )
    payments: Mapped[list["Payment"]] = relationship(
        "Payment", back_populates="sale_rel", cascade="all, delete-orphan"
    )
    returns: Mapped[list["SaleReturn"]] = relationship(
        "SaleReturn", back_populates="sale_rel"
    )
    revisions: Mapped[list["SaleRevision"]] = relationship(
        "SaleRevision", back_populates="sale_rel", cascade="all, delete-orphan",
        order_by="SaleRevision.revision",
    )
    # Fiskal chek yozuvlari (odatda bitta); selectin — sotuv qayerda yuklansa,
    # chekdagi fiskal belgi va QR ham birga keladi (kassa qayta chop etadi).
    fiscal_receipts: Mapped[list["FiscalReceipt"]] = relationship(
        "FiscalReceipt", lazy="selectin", order_by="FiscalReceipt.id",
        primaryjoin="Sale.id == foreign(FiscalReceipt.sale_id)", viewonly=True,
    )

    @property
    def fiscal_receipt(self):
        """Oxirgi fiskal chek yozuvi (yoki None) — javobdagi `fiscal_receipt`."""
        rows = self.fiscal_receipts or []
        return rows[-1] if rows else None

    # Shu sotuvda sotilgan markirovka kodlari — kassa qaytarishda kerakli
    # kodni shu ro'yxatdan oladi (fiskal refund pozitsiyasiga `label`).
    marking_code_rows: Mapped[list["MarkingCode"]] = relationship(
        "MarkingCode", lazy="selectin", order_by="MarkingCode.id",
        primaryjoin="Sale.id == foreign(MarkingCode.sale_id)", viewonly=True,
    )

    @property
    def marking_codes(self) -> list[str]:
        """Javobdagi `marking_codes`: sotuvga bog'langan kodlar (holatidan qat'i nazar)."""
        return [m.code for m in (self.marking_code_rows or [])]

    # 1C kodlari (branch/warehouse/cashbox_external_id) apps/base/external_refs.py
    # da column_property sifatida biriktiriladi — qo'shimcha so'rovsiz keladi

    def __str__(self):
        return f"{self.external_id} ({self.total_amount})"


class SaleItem(Base):
    __tablename__ = "sale_items"
    # BRIN — append-only jadvalda sana bo'yicha arzon diapazon indeksi
    __table_args__ = (
        Index("ix_sale_items_created_brin", "created_at", postgresql_using="brin"),
    )

    sale_id: Mapped[int] = mapped_column(
        ForeignKey("sales.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id"), nullable=False, index=True
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    price: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    discount: Mapped[Decimal] = mapped_column(
        Numeric(16, 2), default=Decimal("0"), nullable=False
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    # Sotuv paytidagi TANNARX — partiya (FIFO) bo'yicha, `sale_items.cost_price` (fo2c3d4e5f6a).
    # NULL — partiya hisobi yoqilmagan paytda sotilgan (eski yozuv) yoki partiya topilmadi:
    # hisobot `products.cost_price` ga qaytadi (avvalgi xatti-harakat).
    cost_price: Mapped[Optional[Decimal]] = mapped_column(Numeric(16, 4), nullable=True)
    # Qator qaysi aksiyadan qancha chegirma oldi (discount ning aksiya qismi; qolgani — kassir chegirmasi).
    # Faqat ma'lumot: hisob-kitob avvalgidek discount / discount_amount bo'yicha.
    promotion_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("promotions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    promotion_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    promo_discount: Mapped[Decimal] = mapped_column(
        Numeric(16, 2), default=Decimal("0"), server_default="0", nullable=False
    )
    # Sotuv paytidagi tovar nomi va birligi (snapshot): tovar keyin qayta nomlansa yoki
    # o'chirilsa eski chek o'zgarmaydi. Migratsiyadan oldingi qatorlarda null bo'lishi
    # mumkin — o'qish yo'llari joriy tovar nomi bilan to'ldiradi (bitta so'rov, N+1 yo'q).
    product_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    unit: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    # Valyutadagi sotuvda: narx va qator summasi sotuv valyutasida (so'mdagi sotuvda bo'sh). `price` / `amount` — so'mda.
    price_cur: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 6), nullable=True)
    amount_cur: Mapped[Optional[Decimal]] = mapped_column(Numeric(16, 2), nullable=True)
    # «To'plam sotuvi» tamg'asi (`apps/product/bundles.py`): qator — to'plam bo'lsa sotuv paytidagi tarkibi (ichidagi
    # tovarlar, miqdor, ayir / qo'sh, fiskal chekdagi bo'linish). Oddiy qatorda NULL. Qaytarish va storno shu
    # suratdan ishlaydi — to'plam tarkibi keyin o'zgarsa ham eski sotuv o'z tarkibi bilan qoladi.
    bundle: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)

    sale_rel: Mapped["Sale"] = relationship("Sale", back_populates="items")

    def __str__(self):
        return f"sale {self.sale_id}: product {self.product_id} x {self.quantity}"


class Payment(Base):
    __tablename__ = "payments"

    sale_id: Mapped[int] = mapped_column(
        ForeignKey("sales.id", ondelete="CASCADE"), nullable=False, index=True
    )
    payment_type: Mapped[PaymentType] = mapped_column(
        SQLAlchemyEnum(PaymentType, native_enum=False), nullable=False, index=True
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    status: Mapped[PaymentStatus] = mapped_column(
        SQLAlchemyEnum(PaymentStatus, native_enum=False),
        default=PaymentStatus.COMPLETED,
        nullable=False,
    )
    # To'lov qaysi kassaga tushdi (aralash to'lovda har qatorga o'z kassasi).
    # POS ko'rsatmasa — sotuv kassasi yoziladi.
    cashbox_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("cashboxes.id"), nullable=True, index=True
    )
    # To'lov qatorining valyutasi (docs/MULTI_CURRENCY.md): mijoz shu qatorni qaysi valyutada berdi. `amount` — so'mda
    # (hisobotlar uchun), `amount_cur` — o'z valyutasida, `currency_rate` — shu qator kursi. So'mdagi qator: UZS, 1, bo'sh.
    # DEBT qatorida valyuta — sotuv valyutasi (qarz shu valyutada yuradi).
    currency: Mapped[str] = mapped_column(String(10), default="UZS", server_default="UZS", nullable=False)
    currency_rate: Mapped[Decimal] = mapped_column(
        Numeric(18, 6), default=Decimal("1"), server_default="1", nullable=False
    )
    amount_cur: Mapped[Optional[Decimal]] = mapped_column(Numeric(16, 2), nullable=True)
    # Boshqa valyutada berilgan QAYTIM: kassadan chiqqan pul — `amount` va `amount_cur` MANFIY. (O'sha valyutadagi
    # qaytim avvalgidek to'lov qatoridan ayirib yoziladi — alohida qator bo'lmaydi.)
    is_change: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    # Fitnes kassa smenasi (`apps.fitness.FitnessShift`); magazin/oshxonada NULL
    cash_shift_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    sale_rel: Mapped["Sale"] = relationship("Sale", back_populates="payments")

    def __str__(self):
        return f"sale {self.sale_id}: {self.payment_type} {self.amount}"


class SaleReturn(Base):
    __tablename__ = "sale_returns"

    external_id: Mapped[str] = mapped_column(
        String(100), unique=True, nullable=False, index=True
    )
    sale_id: Mapped[int] = mapped_column(
        ForeignKey("sales.id"), nullable=False, index=True
    )
    total_amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    # Qaytarilgan tovarlardagi umumiy chegirma (sotuvdagi kabi)
    discount_amount: Mapped[Decimal] = mapped_column(
        Numeric(16, 2), default=Decimal("0"), server_default="0", nullable=False
    )
    reason: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    # Qaytarish summasining mijoz QARZIDAN ayirilgan qismi (pul berilmagan): kassir aniq
    # ko'rsatgan (`debt_amount` / payments[] DEBT) yoki avtomatik — shu sotuvdan qolgan
    # qarzgacha. Qolgani (`paid_amount`) mijozga pul bilan qaytarilgan. 1C shunga qaraydi.
    debt_amount: Mapped[Decimal] = mapped_column(
        Numeric(16, 2), default=Decimal("0"), server_default="0", nullable=False
    )
    # Valyutadagi sotuvning qaytarishi (docs/MULTI_CURRENCY.md): valyuta va kurs — SOTUVNIKI; yuqoridagi summalar so'mda,
    # `total_amount_cur` / `debt_amount_cur` — sotuv valyutasida (qarz shu valyutada kamayadi). So'mda: UZS, 1, bo'sh.
    currency: Mapped[str] = mapped_column(String(10), default="UZS", server_default="UZS", nullable=False)
    currency_rate: Mapped[Decimal] = mapped_column(
        Numeric(18, 6), default=Decimal("1"), server_default="1", nullable=False
    )
    total_amount_cur: Mapped[Optional[Decimal]] = mapped_column(Numeric(16, 2), nullable=True)
    debt_amount_cur: Mapped[Optional[Decimal]] = mapped_column(Numeric(16, 2), nullable=True)
    cashier_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    # Oddiy kassirning qaytarishi — kim tasdiqladi (bir martalik rahbar tasdig'i: asosiy kassir,
    # supervayzer, menejer, admin…). Huquqi bor xodim o'zi qaytarganda bo'sh.
    approved_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    approved_by_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    returned_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    synced_to_1c: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    onec_document_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    # Qaytarish chekining fiskal natijasi (kassa fiskal moduli): NOT_REQUIRED /
    # PENDING / DONE / FAILED — sotuvdagi fiscal_status bilan bir xil lug'at.
    fiscal_status: Mapped[str] = mapped_column(String(20), default="NOT_REQUIRED",
                                               server_default="NOT_REQUIRED", nullable=False)
    fiscal_number: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    terminal_id: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    fiscal_sign: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    fiscal_time: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    qr_code: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    fiscal_response: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Bekor qilish (storno): qaytarish o'chirilmaydi, status CANCELLED bo'ladi (adashib qaytarilgan
    # chek). Tovar ombordan qayta chiqadi, mijoz qarzi va kassa harakati teskari yoziladi,
    # hisobotlarga kirmaydi; sotuv holati qayta hisoblanadi. Qiymatlar: COMPLETED | CANCELLED.
    status: Mapped[str] = mapped_column(String(20), default=RETURN_STATUS_COMPLETED,
                                        server_default=RETURN_STATUS_COMPLETED, nullable=False)
    cancelled_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    # Kim bekor qildi: "1C" yoki foydalanuvchi nomi
    cancelled_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    cancel_reason: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)

    @property
    def is_cancelled(self) -> bool:
        return (self.status or RETURN_STATUS_COMPLETED) == RETURN_STATUS_CANCELLED

    @property
    def paid_amount(self) -> Decimal:
        """Mijozga PUL bilan qaytarilgan qism: total − qarzdan ayirilgani (0 dan kam bo'lmaydi)."""
        return max(Decimal("0"), Decimal(self.total_amount) - Decimal(self.debt_amount or 0))

    sale_rel: Mapped["Sale"] = relationship("Sale", back_populates="returns")
    items: Mapped[list["SaleReturnItem"]] = relationship(
        "SaleReturnItem", back_populates="return_rel", cascade="all, delete-orphan"
    )
    payments: Mapped[list["ReturnPayment"]] = relationship(
        "ReturnPayment", back_populates="return_rel", cascade="all, delete-orphan"
    )

    # 1C kodlari — apps/base/external_refs.py da biriktiriladi

    def __str__(self):
        return f"{self.external_id} (sale {self.sale_id})"


class SaleReturnItem(Base):
    __tablename__ = "sale_return_items"

    return_id: Mapped[int] = mapped_column(
        ForeignKey("sale_returns.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id"), nullable=False, index=True
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    price: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    # Sotuvdagi kabi: chegirma alohida, amount esa brutto summa
    discount: Mapped[Decimal] = mapped_column(
        Numeric(16, 2), default=Decimal("0"), server_default="0", nullable=False
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    # Valyutadagi sotuv qaytarishida: narx va summa sotuv valyutasida (so'mda bo'sh)
    price_cur: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 6), nullable=True)
    amount_cur: Mapped[Optional[Decimal]] = mapped_column(Numeric(16, 2), nullable=True)
    # Qaytarilgan qator to'plam bo'lsa — sotuvdagi tarkibi (omborga shu bo'yicha qaytadi); oddiy qatorda NULL
    bundle: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)

    return_rel: Mapped["SaleReturn"] = relationship(
        "SaleReturn", back_populates="items"
    )

    def __str__(self):
        return f"return {self.return_id}: product {self.product_id} x {self.quantity}"


class ReturnPayment(Base):
    """Qaytarishda pul qaysi kassadan chiqdi (sotuvdagi Payment kabi).

    Aralash qaytarishda har qator o'z kassasiga tegishli bo'ladi; DEBT
    turi — pul berilmasdan mijoz qarzi kamaytirilgani.
    """

    __tablename__ = "return_payments"

    return_id: Mapped[int] = mapped_column(
        ForeignKey("sale_returns.id", ondelete="CASCADE"), nullable=False, index=True
    )
    payment_type: Mapped[PaymentType] = mapped_column(
        SQLAlchemyEnum(PaymentType, native_enum=False), nullable=False, index=True
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    status: Mapped[PaymentStatus] = mapped_column(
        SQLAlchemyEnum(PaymentStatus, native_enum=False),
        default=PaymentStatus.COMPLETED,
        nullable=False,
    )
    cashbox_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("cashboxes.id"), nullable=True, index=True
    )
    # Pul qaysi valyutada qaytarildi (sotuvdagi Payment kabi): `amount` — so'mda, `amount_cur` — o'z valyutasida
    currency: Mapped[str] = mapped_column(String(10), default="UZS", server_default="UZS", nullable=False)
    currency_rate: Mapped[Decimal] = mapped_column(
        Numeric(18, 6), default=Decimal("1"), server_default="1", nullable=False
    )
    amount_cur: Mapped[Optional[Decimal]] = mapped_column(Numeric(16, 2), nullable=True)

    return_rel: Mapped["SaleReturn"] = relationship(
        "SaleReturn", back_populates="payments"
    )

    def __str__(self):
        return f"return {self.return_id}: {self.payment_type} {self.amount}"


class SaleRevision(Base):
    """Sotuv tahririning tarixi: har o'zgarishda oldingi va keyingi to'liq holat.

    Hech qachon o'chirilmaydi (faqat sotuvning o'zi bilan). `before`/`after` —
    sotuv sarlavhasi, qatorlari va to'lovlarining JSON surati; `diff` — nima
    o'zgargani (maydonlar, tovar farqlari, to'lov farqlari).
    """
    __tablename__ = "sale_revisions"

    sale_id: Mapped[int] = mapped_column(
        ForeignKey("sales.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # Tahrirdan KEYINGI versiya raqami (sales.revision bilan bir xil)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    changed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    # "1C" yoki foydalanuvchi nomi
    changed_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    # 1C | api | admin
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="api")
    reason: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    before: Mapped[dict] = mapped_column(JSONB, nullable=False)
    after: Mapped[dict] = mapped_column(JSONB, nullable=False)
    diff: Mapped[dict] = mapped_column(JSONB, nullable=False)

    sale_rel: Mapped["Sale"] = relationship("Sale", back_populates="revisions")

    def __str__(self):
        return f"sale {self.sale_id} rev {self.revision}"

# FiscalReceipt sinfi registrga kirishi uchun (relationship satr bilan yozilgan)
from apps.fiscal.models import FiscalReceipt  # noqa: E402,F401
from apps.marking.models import MarkingCode  # noqa: E402,F401
