"""Kashbek (tenant bazasi): qoidalar va mijoz bonus harakatlari.

`CashbackRule` — kompaniya/filial darajasidagi qoida: qaysi tovar/kategoriya
(yoki butun savat), qanday shart (min miqdor / min summa) va foiz yoki fiks
summa. `CustomerBonusTransaction` — bonus hisobi (qarzdan alohida):
`customers.bonus_balance` shu harakatlar yig'indisi.

Keshbek muddati (`apps/cashback/expiry.py`): har bir kirim (hisoblash, qaytgan bonus) — alohida **partiya**
(`CustomerBonusLot`): qancha kirdi, qanchasi qoldi, qachon kuyadi. Sarf eng eski (avval kuyadigan) partiyadan
yechiladi va `CustomerBonusLotUse` da iz qoladi — sotuv bekor qilinsa bonus O'SHA partiyaga (o'sha muddat bilan)
qaytadi. `customers.bonus_balance` = ochiq partiyalar qoldig'i yig'indisi.
"""
from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Numeric, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from apps.base.models import Base

SCOPES = ("ALL", "CATEGORY", "PRODUCT")
KINDS = ("ACCRUAL", "SPEND", "EXPIRE", "CORRECTION")
# Qoida kimga: ALL — hamma mijoz; INDIVIDUAL — jismoniy; CORPORATE — korporativ (va uning xodimlari)
CUSTOMER_KINDS = ("ALL", "INDIVIDUAL", "CORPORATE")
CUSTOMER_KIND_LABELS = {"ALL": "Hamma mijozlar", "INDIVIDUAL": "Jismoniy", "CORPORATE": "Korporativ"}


class CashbackRule(Base):
    __tablename__ = "cashback_rules"

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    company_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("companies.id"), nullable=True, index=True)
    # NULL — barcha filiallar
    branch_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("branches.id"), nullable=True, index=True)
    # ALL — butun savat; CATEGORY — kategoriya; PRODUCT — bitta tovar
    scope: Mapped[str] = mapped_column(String(20), nullable=False, default="ALL")
    category_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("product_categories.id"), nullable=True, index=True)
    product_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("products.id"), nullable=True, index=True)
    # Shart: qator (PRODUCT/CATEGORY) yoki savat (ALL) bo'yicha
    min_qty: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 3), nullable=True)
    min_amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(16, 2), nullable=True)
    # Mukofot: foiz yoki fiks summa (fiks ustun)
    percent: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 2), nullable=True)
    fixed_amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(16, 2), nullable=True)
    starts_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    ends_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # Mijoz turi: ALL (standart — avvalgidek hammaga) | INDIVIDUAL | CORPORATE. Mijozning turi markaziy bazadagi
    # hisobidan (`customer_accounts.kind`, korporativ xodim — `customer_company_links.role`) aniqlanadi.
    customer_kind: Mapped[str] = mapped_column(String(20), nullable=False, default="ALL", server_default="ALL")


class CustomerBonusTransaction(Base):
    __tablename__ = "customer_bonus_transactions"
    __table_args__ = (
        UniqueConstraint("external_id", name="uq_bonus_tx_external"),
        Index("ix_bonus_tx_customer_created", "customer_id", "created_at"),
    )

    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id", ondelete="CASCADE"), nullable=False, index=True)
    sale_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("sales.id", ondelete="SET NULL"), nullable=True, index=True)
    # Idempotentlik: `CB-<sale.external_id>` — bir sotuvga bir marta
    external_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    # ACCRUAL (+) | SPEND (−) | EXPIRE (−) | CORRECTION (±)
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="ACCRUAL")
    amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    note: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    # 1C holati — sotuv/qaytarish/qarz to'lovi kabi: worker yuborgach yoki 1C pull qilgach true
    synced_to_1c: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    onec_document_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)


# Partiya manbai: ACCRUAL — sotuvdan hisoblangan; REFUND — storno/qaytarishda qaytgan bonus (asl partiyasi
# kuyib bo'lgan yoki topilmagan); OPENING — partiyasiz qolgan balans (eski ma'lumot, tozalashdan keyingi farq)
LOT_SOURCES = ("ACCRUAL", "REFUND", "OPENING")


class CustomerBonusLot(Base):
    """Keshbek partiyasi — bitta kirim va uning qoldig'i. `expires_at` — shu ondan boshlab ishlatib bo'lmaydi
    (kun boshi, 00:00); NULL — muddatsiz. Kuyganda `remaining` → 0, `expired` ga qo'shiladi, `expired_at` yoziladi."""
    __tablename__ = "customer_bonus_lots"
    __table_args__ = (
        Index("ix_bonus_lots_customer_open", "customer_id", "expires_at", postgresql_where=text("remaining > 0")),
        Index("ix_bonus_lots_due", "expires_at", postgresql_where=text("remaining > 0 AND expires_at IS NOT NULL")),
    )

    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id", ondelete="CASCADE"), nullable=False, index=True)
    # Partiyani ochgan musbat harakat (ACCRUAL / CORRECTION +); OPENING da NULL
    tx_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("customer_bonus_transactions.id", ondelete="SET NULL"), nullable=True, index=True)
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="ACCRUAL")
    amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    remaining: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    expired: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False, default=Decimal("0"), server_default="0")
    earned_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    expired_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class CustomerBonusLotUse(Base):
    """Sarf izi: manfiy harakat (`tx_id`: SPEND / CORRECTION −) qaysi partiyadan qancha yechdi. `returned` —
    shundan qanchasi keyin qaytarilgan (storno, qaytarish) — ikki marta qaytmasin."""
    __tablename__ = "customer_bonus_lot_uses"

    lot_id: Mapped[int] = mapped_column(
        ForeignKey("customer_bonus_lots.id", ondelete="CASCADE"), nullable=False, index=True)
    tx_id: Mapped[int] = mapped_column(
        ForeignKey("customer_bonus_transactions.id", ondelete="CASCADE"), nullable=False, index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    returned: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False, default=Decimal("0"), server_default="0")
