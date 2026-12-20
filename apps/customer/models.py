import enum as python_enum
from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import Enum as SQLAlchemyEnum
from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from apps.base.models import Base


class CustomerTransactionType(str, python_enum.Enum):
    SALE = "SALE"
    RETURN = "RETURN"
    PAYMENT = "PAYMENT"
    BONUS = "BONUS"
    CORRECTION = "CORRECTION"


class Customer(Base):
    __tablename__ = "customers"

    name: Mapped[str] = mapped_column(String, nullable=False, index=True)
    external_id: Mapped[Optional[str]] = mapped_column(
        String(100), unique=True, nullable=True, index=True
    )
    phone_number: Mapped[Optional[str]] = mapped_column(
        String(50), nullable=True, index=True
    )
    # Qo'shimcha (ikkinchi) telefon — faqat aloqa uchun; global mobil hisobga
    # bog'lanmaydi, 1C `phone_number1` kaliti bilan keladi/ketadi. Ixtiyoriy.
    phone_number1: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    card_number: Mapped[Optional[str]] = mapped_column(
        String(100), unique=True, nullable=True, index=True
    )
    address: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    company_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("companies.id"), nullable=True, index=True
    )
    balance: Mapped[Decimal] = mapped_column(
        Numeric(16, 2), default=Decimal("0"), nullable=False
    )
    # Kashbek bonusi — qarzdan ALOHIDA hisob (musbat — ishlatilishi mumkin)
    bonus_balance: Mapped[Decimal] = mapped_column(
        Numeric(16, 2), default=Decimal("0"), nullable=False
    )
    # Ta'minotchi: mijoz kompaniyaga mahsulot ham yetkazib beradi. Kompaniyaga
    # xos bayroq (A da ta'minotchi, B da oddiy mijoz bo'lishi mumkin); xaridor
    # sifatida hamma narsa avvalgidek — balansni 1C boshqaradi (musbat = kompaniya
    # ta'minotchiga qarzdor). Global hisob roli (CUSTOMER/COURIER/SUPPLIER) emas.
    is_supplier: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    # Jinsi (MALE | FEMALE) va tug'ilgan sana — ixtiyoriy; yosh saqlanmaydi, sanadan hisoblanadi (`age`).
    # Hamma yo'l (admin panel, kassa/veb API, mijoz ilovasi, 1C) `apps/customer/demographics.py` qoidasi bilan yozadi.
    gender: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    birth_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)

    transactions: Mapped[list["CustomerTransaction"]] = relationship(
        "CustomerTransaction", back_populates="customer_rel", cascade="all, delete-orphan"
    )
    # Dinamik multivalyuta balanslar (USD, EUR, ... — istalgan kod).
    # lazy="selectin": async so'rovlarda avtomatik yuklanadi.
    balances: Mapped[list["CustomerBalance"]] = relationship(
        "CustomerBalance", back_populates="customer_rel",
        cascade="all, delete-orphan", lazy="selectin",
    )

    @property
    def age(self) -> Optional[int]:
        """Yosh — tug'ilgan sanadan (javoblarda `age`)."""
        from apps.customer.demographics import age_of
        return age_of(self.birth_date)

    def __str__(self):
        return str(self.name)


class CustomerBalance(Base):
    __tablename__ = "customer_balances"
    __table_args__ = (
        UniqueConstraint("customer_id", "currency", name="uq_customer_balance_currency"),
    )

    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    currency: Mapped[str] = mapped_column(String(10), nullable=False)
    amount: Mapped[Decimal] = mapped_column(
        Numeric(16, 2), default=Decimal("0"), nullable=False
    )

    customer_rel: Mapped["Customer"] = relationship(
        "Customer", back_populates="balances"
    )

    def __str__(self):
        return f"customer {self.customer_id}: {self.currency} {self.amount}"


class CustomerTransaction(Base):
    __tablename__ = "customer_transactions"
    # Mijoz ledger'i bo'yicha tarix so'rovlari uchun
    __table_args__ = (
        Index("ix_customer_transactions_customer_created", "customer_id", "created_at"),
    )

    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    transaction_type: Mapped[CustomerTransactionType] = mapped_column(
        SQLAlchemyEnum(CustomerTransactionType, native_enum=False),
        nullable=False,
        index=True,
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    # Qaysi valyutada (multivalyuta balans bilan bir xil kod)
    currency: Mapped[str] = mapped_column(
        String(10), default="UZS", server_default="UZS", nullable=False, index=True
    )
    # Qarz to'lovi qaysi kassaga tushdi va qanday to'landi
    cashbox_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("cashboxes.id"), nullable=True, index=True
    )
    payment_type: Mapped[Optional[str]] = mapped_column(
        String(20), nullable=True, index=True
    )
    sale_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("sales.id"), nullable=True, index=True
    )
    note: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    # 1C bilan holat (faqat PAYMENT uchun ma'noli — sotuv/qaytarish o'z hujjati bilan boradi):
    # worker yuborgach yoki 1C `branch-data/{kod}/payments` bilan tortib olgach true.
    synced_to_1c: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    onec_document_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    # Klient idempotentlik kaliti (`Idempotency-Key` / `idempotency_key`): tenant ichida unikal
    # (qisman unikal indeks, NULL'lar tashqarida). Qayta kelgan bir xil so'rov shu yozuvni qaytaradi;
    # `idempotency_hash` — so'rov tanasining izi: bir kalit boshqa tana bilan kelsa 409.
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    idempotency_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    # Operator (token egasi) — server belgilaydi; sotuvdagi `cashier_id` kabi. Eski yozuvlarda null.
    cashier_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    # Qarz BOSHQA valyutada to'langanda (docs/MULTI_CURRENCY.md): `amount` / `currency` — qarz qancha kamaygani (qarz
    # valyutasida), bu uch ustun — kassaga amalda tushgan pul: valyutasi, summasi va kursi (1 birlik chet el valyutasi
    # necha so'm). Masalan dollar qarzi so'mda to'landi: amount 20 USD, received 257 000 UZS, kurs 12 850.
    # Bo'sh — pul qarz valyutasining o'zida olingan (avvalgidek).
    received_currency: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    received_amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(16, 2), nullable=True)
    received_rate: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 6), nullable=True)
    # Fitnes: qarz to'lovi qaysi kassa smenasida olingan (`fitness_shifts.id`, fi6d7e8f9a0b) — smenaning
    # kutilgan naqdi shundan. Sotuv to'lovlaridagi `payments.cash_shift_id` bilan bir xil; boshqa turda NULL.
    cash_shift_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    customer_rel: Mapped["Customer"] = relationship(
        "Customer", back_populates="transactions"
    )

    @property
    def external_id(self) -> str:
        """1C ga boradigan hujjat raqami — navbatdagi PAYMENT bilan bir xil: `TX-{id}`."""
        return f"TX-{self.id}"

    def __str__(self):
        return f"{self.transaction_type} {self.amount} (customer {self.customer_id})"


class SupplierDocument(Base):
    """Ta'minotchi bilan hisob-kitob HUJJATI (gibrid rejim, egasining talabi 2026-12-19) — `apps/customer/supplier_docs.py`.

    Bir hujjat = bir qator (`kind` + `document_id` unikal): `RECEIPT` — 1C kirimi (STOCK hujjati sarlavhasi: ta'minotchi,
    hujjat summasi, izoh, sana), `RETURN` — ta'minotchiga qaytarish, `PAYMENT` — ta'minotchiga to'lov (1C dan yoki
    dasturning o'zidan). `amount` — shu hujjat ta'minotchi balansiga HOZIRGACHA yozgan ta'sir (ishorasi bilan: musbat —
    kompaniya qarzi oshgan). Hujjat qayta kelsa faqat FARQ yoziladi — qarz ikki marta hisoblanmaydi; bekor qilinsa
    ta'sir qaytariladi (`amount` 0, `deleted_at`). `customer_id` bo'sh — ta'minotchisiz kirim sarlavhasi (faqat izoh /
    sana / nazorat summasi), qarz yozilmaydi."""
    __tablename__ = "supplier_documents"
    __table_args__ = (
        UniqueConstraint("kind", "document_id", name="uq_supplier_document"),
    )

    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    document_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    customer_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("customers.id", ondelete="CASCADE"), nullable=True, index=True
    )
    currency: Mapped[str] = mapped_column(String(10), default="UZS", server_default="UZS", nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), default=Decimal("0"), server_default="0", nullable=False)
    # 1C aytgan hujjat summasi (kirim / qaytarishda — musbat; to'lovda — 1C yuborgan ishorasi bilan)
    total_amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(16, 2), nullable=True)
    comment: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    document_date: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    # `1C` — 1C yuborgan; `APP` — dasturning o'zida yozilgan (1C ga navbat bilan ketadi, qaytib kelsa takror sanalmaydi)
    source: Mapped[str] = mapped_column(String(10), default="1C", server_default="1C", nullable=False)

    def __str__(self):
        return f"{self.kind} {self.document_id}: {self.amount} {self.currency}"
