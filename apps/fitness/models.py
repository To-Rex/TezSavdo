"""Fitnes zal (FITNESS): tariflar, abonementlar, tashriflar, muzlatish, smena, tasdiqlar, jadval, maosh.

Magazin va oshxona uchun hech narsa o'zgarmaydi — bu jadvallar faqat fitnes rejimida ishlatiladi,
lekin har tenant bazasida bor (bo'sh turadi). **A'zo = mavjud `customers`** (bitta mijoz bazasi:
1C sync, mobil ilova, keshbek, qarz hammasi shu yerga bog'lanadi). **To'lov = mavjud `sale` +
`payments`** — har abonement sotuvi oddiy sotuv (`create_sale_idempotent`), shu bilan ombor, qarz,
fiskal, 1C navbati, keshbek — hammasi mavjud yo'l bilan ketadi. Fitnes faqat ustiga qo'shimcha
qatlam: abonement kartasi, check-in, muzlatish, tasdiqlar, jadval, maosh.

Yozuvlar o'chirilmaydi: tarif — `is_active=False`, abonement — holat (CANCELLED), to'lov — `sale`
orqali (u ham faqat holat o'zgartiradi), tashrif — `is_cancelled`.
"""
import enum as python_enum
from datetime import date, datetime, time
from decimal import Decimal
from typing import Optional

from sqlalchemy import (Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, Time,
                        UniqueConstraint)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy import Enum as SQLAlchemyEnum
from sqlalchemy.orm import Mapped, mapped_column

from apps.base.models import Base


class TariffType(str, python_enum.Enum):
    DAYS = "DAYS"            # kun bo'yicha (duration_days majburiy)
    VISITS = "VISITS"        # tashrif soni bo'yicha (visits_limit majburiy)
    COMBINED = "COMBINED"    # ikkisi ham


class SubscriptionStatus(str, python_enum.Enum):
    ACTIVE = "ACTIVE"        # amalda
    PENDING = "PENDING"      # hali boshlanmagan («birinchi tashrifdan»)
    FROZEN = "FROZEN"        # muzlatilgan
    EXHAUSTED = "EXHAUSTED"  # tashriflar tugagan
    EXPIRED = "EXPIRED"      # muddati o'tgan
    CANCELLED = "CANCELLED"  # bekor qilingan (qaytarilmaydi)


class VisitResult(str, python_enum.Enum):
    GREEN = "GREEN"          # ruxsat
    YELLOW = "YELLOW"        # qarz bor, lekin chegara ichida — kirish
    RED = "RED"              # bloklangan — kirish yo'q (override bo'lmasa)


class ApprovalType(str, python_enum.Enum):
    DISCOUNT = "DISCOUNT"    # chegirma limitdan oshdi
    VOID = "VOID"            # to'lovni bekor qilish so'rovi
    REFUND = "REFUND"        # to'lovni qaytarish so'rovi


class ApprovalStatus(str, python_enum.Enum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class SalaryStatus(str, python_enum.Enum):
    PENDING = "PENDING"
    PAID = "PAID"


class AttendanceStatus(str, python_enum.Enum):
    PRESENT = "PRESENT"      # keldi
    LATE = "LATE"            # kechikdi
    ABSENT = "ABSENT"        # kelmadi


class SessionStatus(str, python_enum.Enum):
    SCHEDULED = "SCHEDULED"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class TrainerPayModel(str, python_enum.Enum):
    FIXED = "FIXED"          # oylik belgilangan
    PER_SESSION = "PER_SESSION"   # stavka × o'tkazilgan darslar
    PERCENT = "PERCENT"      # o'z mijozlari to'lovidan foiz


class FitnessTariff(Base):
    """Sotiladigan reja: kun / tashrif / aralash. O'chirilmaydi — `is_active=False`."""
    __tablename__ = "fitness_tariffs"

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    type: Mapped[TariffType] = mapped_column(
        SQLAlchemyEnum(TariffType, native_enum=False, values_callable=lambda e: [x.value for x in e]),
        default=TariffType.DAYS, nullable=False,
    )
    duration_days: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    visits_limit: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    price: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False, default=Decimal("0"))
    # Ruxsat vaqti (mahalliy); bo'sh — kun bo'yi
    allowed_from: Mapped[Optional[time]] = mapped_column(Time, nullable=True)
    allowed_to: Mapped[Optional[time]] = mapped_column(Time, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    comment: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)


class FitnessSubscription(Base):
    """A'zoga sotilgan tarif nusxasi.

    `customer_id` — mavjud `customers.id` (bitta mijoz bazasi). `sale_id` — to'lov sodir bo'lgan
    oddiy sotuv (`sales.id`); `paid_amount` — o'sha sotuvdan shu abonementga tushgan summa.
    `price_snapshot` — tarif narxi sotuv paytida (keyin narx o'zgarsa ta'sir qilmaydi).
    Holat hisoblab topiladi (`apps.fitness.rules.subscription_status`) — bu ustun tez filtr uchun.
    """
    __tablename__ = "fitness_subscriptions"

    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    tariff_id: Mapped[int] = mapped_column(
        ForeignKey("fitness_tariffs.id"), nullable=False, index=True
    )
    tariff_name: Mapped[str] = mapped_column(String(120), nullable=False)
    # To'lov (oddiy sotuv) — to'lanmagan (100% qarz) abonementda NULL bo'ladi
    sale_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("sales.id", ondelete="SET NULL"), nullable=True, index=True
    )

    price_snapshot: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False, default=Decimal("0"))
    discount_amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), default=Decimal("0"), nullable=False)
    discount_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("0"), nullable=False)
    discount_reason: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    total_price: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False, default=Decimal("0"))
    paid_amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False, default=Decimal("0"))

    start_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    end_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    debt_due_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    visits_total: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    visits_left: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # Muzlatish jami (kun) — boshqaruv uchun
    frozen_days: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    status: Mapped[SubscriptionStatus] = mapped_column(
        SQLAlchemyEnum(SubscriptionStatus, native_enum=False,
                       values_callable=lambda e: [x.value for x in e]),
        default=SubscriptionStatus.PENDING, nullable=False, index=True,
    )
    # ESKI: chegirma tasdig'ini kutardi. Tasdiqlash olib tashlangan (2026-12-04) — hech kim o'qimaydi va
    # yozmaydi (yangi abonementda doim False; eskilari migratsiya `fj7e8f9a0b1c` da ochilgan). Ustun
    # ma'lumot yo'qotmaslik uchun qoldi.
    awaiting_discount_approval: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    # Chegirma tasdiqiga havola. FK ATAYLAB yo'q: `fitness_approvals.subscription_id` ham shu jadvalga
    # bog'lanadi — ikki tomonlama FK aylanma bo'lib, migratsiya/tartibni buzadi. Qiymat faqat ko'rsatkich.
    approval_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # Import orqali yaratilgan (Excel) — qo'lda sotilganidan ajratiladi
    is_imported: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    # 1C/tashqi koddan kelgan (idempotentlik kerak bo'lsa)
    external_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)
    note: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)


class FitnessFreeze(Base):
    """Abonementni muzlatish: sana oralig'i, sabab, qo'llangan kunlar."""
    __tablename__ = "fitness_freezes"

    subscription_id: Mapped[int] = mapped_column(
        ForeignKey("fitness_subscriptions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    days: Mapped[int] = mapped_column(Integer, nullable=False)
    # Abonement amal qilgan davrga tushgan kunlar (muddat shuncha uzaytirildi)
    applied_days: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    reason: Mapped[str] = mapped_column(String(300), nullable=False)
    # erta tugatilgan
    ended_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    refunded_days: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class FitnessVisit(Base):
    """Zalga kirish (check-in): vaqt, natija, tashrif ayirildimi, override."""
    __tablename__ = "fitness_visits"

    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    subscription_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("fitness_subscriptions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    checked_in_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    checked_out_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    result: Mapped[VisitResult] = mapped_column(
        SQLAlchemyEnum(VisitResult, native_enum=False, values_callable=lambda e: [x.value for x in e]),
        default=VisitResult.GREEN, nullable=False, index=True,
    )
    reason_code: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    # Tashrif limitidan ayirildimi (takroriy kirishda ayirilmaydi; override'da ham ayirilmaydi)
    visit_deducted: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    visits_left_after: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # Kirish usuli: CARD | PHONE | NAME | FACE | MANUAL
    method: Mapped[str] = mapped_column(String(20), default="CARD", nullable=False)
    # Override (direktor PIN bilan) — kim, sabab
    override_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    override_reason: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    is_cancelled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    # Yuz terminalidan kelgan tashrif (docs/FITNESS_FACE_TERMINAL.md, B6) — oddiy check-in'da NULL
    terminal_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    terminal_event_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)


class FitnessShift(Base):
    """Kassa smenasi — bir vaqtda faqat bitta ochiq smena (filial/filialsiz).

    To'lov va mahsulot sotuvi faqat ochiq smenada qabul qilinadi. Smena yopilgach, o'sha
    smenadagi to'lovlar o'zgarmaydi (void/refund faqat ochiq smenada).
    `sale`/`payments` shu smenaga bog'lanadi — `cash_shift_id` ustun (`RUNTIME_COLUMNS`) orqali.
    """
    __tablename__ = "fitness_shifts"

    branch_id: Mapped[Optional[int]] = mapped_column(ForeignKey("branches.id"), nullable=True, index=True)
    opened_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    opened_by_name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    opened_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    opening_cash: Mapped[Decimal] = mapped_column(Numeric(16, 2), default=Decimal("0"), nullable=False)
    closed_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    closed_by_name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    closed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    expected_cash: Mapped[Optional[Decimal]] = mapped_column(Numeric(16, 2), nullable=True)
    actual_cash: Mapped[Optional[Decimal]] = mapped_column(Numeric(16, 2), nullable=True)
    difference: Mapped[Optional[Decimal]] = mapped_column(Numeric(16, 2), nullable=True)
    comment: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    is_open: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False, index=True)


class FitnessApproval(Base):
    """ESKI: direktor qarorini kutgan so'rovlar (chegirma, bekor qilish, qaytarish).

    Tasdiqlash olib tashlangan (egasining qarori 2026-12-04) — yangi yozuv yaratilmaydi, sahifasi yo'q;
    eskilari tarix bo'lib qoladi (kutayotganlari migratsiya `fj7e8f9a0b1c` da yopilgan).
    """
    __tablename__ = "fitness_approvals"

    type: Mapped[ApprovalType] = mapped_column(
        SQLAlchemyEnum(ApprovalType, native_enum=False, values_callable=lambda e: [x.value for x in e]),
        nullable=False, index=True,
    )
    status: Mapped[ApprovalStatus] = mapped_column(
        SQLAlchemyEnum(ApprovalStatus, native_enum=False, values_callable=lambda e: [x.value for x in e]),
        default=ApprovalStatus.PENDING, nullable=False, index=True,
    )
    customer_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("customers.id", ondelete="SET NULL"), nullable=True, index=True
    )
    customer_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    subscription_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("fitness_subscriptions.id", ondelete="SET NULL"), nullable=True
    )
    sale_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("sales.id", ondelete="SET NULL"), nullable=True, index=True
    )
    amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(16, 2), nullable=True)
    discount_percent: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 2), nullable=True)
    reason: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    requested_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    requested_by_name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    requested_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    decided_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    decided_by_name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    decided_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    decision_note: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)


class FitnessTrainer(Base):
    """Trener: mavjud `users` yozuviga bog'lanadi (login/parol u orqali); alohida maosh modeli."""
    __tablename__ = "fitness_trainers"

    user_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    phone: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    specialty: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    pay_model: Mapped[TrainerPayModel] = mapped_column(
        SQLAlchemyEnum(TrainerPayModel, native_enum=False, values_callable=lambda e: [x.value for x in e]),
        default=TrainerPayModel.FIXED, nullable=False,
    )
    pay_rate: Mapped[Decimal] = mapped_column(Numeric(16, 2), default=Decimal("0"), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    photo_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class FitnessSchedule(Base):
    """Dars shabloni: trener, nom, hafta kuni, vaqt, davomiylik, sig'im."""
    __tablename__ = "fitness_schedules"

    trainer_id: Mapped[int] = mapped_column(
        ForeignKey("fitness_trainers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    day_of_week: Mapped[int] = mapped_column(Integer, nullable=False)   # 1=Du … 7=Ya
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    duration_min: Mapped[int] = mapped_column(Integer, default=60, nullable=False)
    capacity: Mapped[int] = mapped_column(Integer, default=15, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)


class FitnessSession(Base):
    """Aniq dars (shablondan generatsiya qilingan): sana, holat."""
    __tablename__ = "fitness_sessions"

    schedule_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("fitness_schedules.id", ondelete="SET NULL"), nullable=True, index=True
    )
    trainer_id: Mapped[int] = mapped_column(
        ForeignKey("fitness_trainers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    session_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    duration_min: Mapped[int] = mapped_column(Integer, default=60, nullable=False)
    capacity: Mapped[int] = mapped_column(Integer, default=15, nullable=False)
    status: Mapped[SessionStatus] = mapped_column(
        SQLAlchemyEnum(SessionStatus, native_enum=False, values_callable=lambda e: [x.value for x in e]),
        default=SessionStatus.SCHEDULED, nullable=False, index=True,
    )


class FitnessAttendance(Base):
    """Darsga davomat: keldi / kechikdi / kelmadi."""
    __tablename__ = "fitness_attendance"

    session_id: Mapped[int] = mapped_column(
        ForeignKey("fitness_sessions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    customer_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    status: Mapped[AttendanceStatus] = mapped_column(
        SQLAlchemyEnum(AttendanceStatus, native_enum=False, values_callable=lambda e: [x.value for x in e]),
        default=AttendanceStatus.ABSENT, nullable=False,
    )


class FitnessSalary(Base):
    """Trenerga hisoblangan haq: davr, darslar soni, summa; to'langanda xarajatga bitta yozuv."""
    __tablename__ = "fitness_salaries"

    trainer_id: Mapped[int] = mapped_column(
        ForeignKey("fitness_trainers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    period_from: Mapped[date] = mapped_column(Date, nullable=False)
    period_to: Mapped[date] = mapped_column(Date, nullable=False)
    sessions_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    base_amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), default=Decimal("0"), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), default=Decimal("0"), nullable=False)
    status: Mapped[SalaryStatus] = mapped_column(
        SQLAlchemyEnum(SalaryStatus, native_enum=False, values_callable=lambda e: [x.value for x in e]),
        default=SalaryStatus.PENDING, nullable=False, index=True,
    )
    paid_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    paid_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    # Xarajat qatoriga bog'lanish (maosh to'langanda yaratiladi)
    expense_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("fitness_expenses.id", ondelete="SET NULL"), nullable=True
    )


class FitnessExpense(Base):
    """Xarajat: ijara, kommunal, maosh, jihoz, tozalash, marketing, boshqa."""
    __tablename__ = "fitness_expenses"

    category: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    expense_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    comment: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    # MANUAL | SALARY — maosh xarajatini qo'lda o'chirib bo'lmaydi
    source: Mapped[str] = mapped_column(String(20), default="MANUAL", nullable=False, index=True)
    created_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)


class FitnessSetting(Base):
    """Fitnes biznes-qoidalari (bitta qator — kompaniya bo'yicha).

    Default'lar `apps.fitness.settings.DEFAULTS`. Ro'yxat: `expiring_days`, `reception_discount_limit`,
    `freeze_min_days`, `debt_allow_percent`, `repeat_visit_hours` va h.k.
    """
    __tablename__ = "fitness_settings"

    # JSONB — bitta qatorda hamma sozlama; yo'q kalit DEFAULTS'dan olinadi
    values: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default="{}")
    club_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    receipt_disclaimer: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)


class FitnessTariffRequest(Base):
    """Mijoz ilovasidan kelgan tarif so'rovi — resepshn nav'ida ko'rinadi (abonement emas)."""
    __tablename__ = "fitness_tariff_requests"

    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    customer_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    tariff_id: Mapped[int] = mapped_column(ForeignKey("fitness_tariffs.id"), nullable=False)
    tariff_name: Mapped[str] = mapped_column(String(120), nullable=False)
    start_mode: Mapped[str] = mapped_column(String(20), default="today", nullable=False)
    phone: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    note: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    # NEW | ACCEPTED | DECLINED
    status: Mapped[str] = mapped_column(String(20), default="NEW", nullable=False, index=True)
    handled_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    handled_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class FitnessMember(Base):
    """A'zoning fitnes kartasi — `customers` ustiga qo'shimcha (bitta mijoz bazasi).

    `customers` da bo'lmagan fitnesga xos narsa: karta UID (turniket), trener, blok, izoh, rasm.
    A'zo yaratilishi — `Customer` + shu qator bir tranzaksiyada (nomi, telefoni, jinsi `customers` da).
    """
    __tablename__ = "fitness_members"

    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id", ondelete="CASCADE"), nullable=False, unique=True, index=True
    )
    card_uid: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, unique=True, index=True)
    trainer_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("fitness_trainers.id", ondelete="SET NULL"), nullable=True, index=True
    )
    is_blocked: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    block_reason: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(String(1000), nullable=True)
    photo_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    # Yuz terminali (docs/FITNESS_FACE_TERMINAL.md): rasm kaliti MinIO'da (yopiq), rozilik vaqti va kim
    photo_key: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    face_consent_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    face_consent_by: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)


# --------------------------------------------------------------------------- yuz terminali
# docs/FITNESS_FACE_TERMINAL.md — uch jadval kompaniya bazasida, kalitlar markaziy bazada.


class FitnessTerminal(Base):
    """Zaldagi bitta yuz terminali (qurilma). Ko'prik tarmoqda ko'rganini bildiradi (B32)."""
    __tablename__ = "fitness_terminals"

    bridge_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)     # markaziy `fitness_bridges.id`
    serial: Mapped[str] = mapped_column(String(80), nullable=False, unique=True, index=True)
    name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)        # administrator qo'yadi
    branch_id: Mapped[Optional[int]] = mapped_column(ForeignKey("branches.id"), nullable=True, index=True)
    direction: Mapped[str] = mapped_column(String(6), default="IN", server_default="IN", nullable=False)  # IN | OUT
    model: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    firmware: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    host: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)         # mahalliy manzil (ko'rsatish uchun)
    capacity: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)        # yuz sig'imi (0-bosqich: 1500)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    # Holat — ko'prik `status` xabarida yangilaydi (B35)
    people_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    online: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    last_seen_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    resync_requested_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)   # B28 RESYNC belgisi
    # ko'prik boshqa kompaniyaga o'tkazilmoqda: shu kompaniya odamlari qurilmadan o'chiriladi, yangisi yozilmaydi
    # (`apps/fitness/bridge_move.py`)
    leaving_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_resync_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_error: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)


class FitnessTerminalPerson(Base):
    """«Kerakli holat ↔ qo'llangan holat» (B4) — asosiy sinxronlash jadvali.

    Ish (`job`) alohida saqlanmaydi: server `applied_rev < rev` qatorlarni o'qib, odamning
    HOZIRGI kerakli holatini yuboradi (Q3, B28). Shu sabab aloqa uzilganda o'nta o'zgarish —
    bitta ish bo'lib ketadi.
    """
    __tablename__ = "fitness_terminal_people"

    terminal_id: Mapped[int] = mapped_column(ForeignKey("fitness_terminals.id", ondelete="CASCADE"),
                                              nullable=False, index=True)
    # Kim: a'zo (`customer_id`) YOKI xodim (`user_id`, 2026-12-04) — ikkalasidan bittasi to'ldiriladi
    # (`apps/fitness/people.py`: raqam oralig'i ham shunga qarab). `user_id` da FK ATAYLAB yo'q: xodim qatori
    # bazadan o'chirilsa ham terminal qatori qolishi kerak — fon ishchi uni ABSENT qilib, odamni terminaldan
    # olib tashlaydi (CASCADE bo'lsa qator jim o'chib, ishdan ketgan xodim terminalda qolib ketardi).
    customer_id: Mapped[Optional[int]] = mapped_column(ForeignKey("customers.id", ondelete="CASCADE"),
                                                       nullable=True, index=True)
    user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    employee_no: Mapped[str] = mapped_column(String(40), nullable=False, index=True)   # mx1532 (Q5)

    # --- kerakli holat
    state: Mapped[str] = mapped_column(String(10), default="ABSENT", server_default="ABSENT", nullable=False)
    name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    valid_from: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    valid_to: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    photo_version: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    reason: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)           # nega yopiq
    rev: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)
    next_check_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, index=True)
    closed_since: Mapped[Optional[date]] = mapped_column(Date, nullable=True)         # ABSENT ga o'tish uchun

    # --- qo'llangan holat (ko'prik `ack` bilan yozadi — B30)
    applied_rev: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    applied_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    sync_state: Mapped[str] = mapped_column(String(10), default="PENDING", server_default="PENDING",
                                            nullable=False)                             # PENDING | SYNCED | ERROR
    error_code: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    error_text: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    tries: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)

    __table_args__ = (UniqueConstraint("terminal_id", "customer_id", name="uq_terminal_person"),
                      UniqueConstraint("terminal_id", "user_id", name="uq_terminal_staff"))


class FitnessTerminalEvent(Base):
    """Terminal hodisalari jurnali (B5). Takror yozilmaydi: (terminal, `serialNo`) noyob."""
    __tablename__ = "fitness_terminal_events"

    terminal_id: Mapped[Optional[int]] = mapped_column(ForeignKey("fitness_terminals.id", ondelete="SET NULL"),
                                                       nullable=True, index=True)
    serial_no: Mapped[str] = mapped_column(String(40), nullable=False)
    happened_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)   # terminal vaqti (Q10)
    received_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)
    kind: Mapped[str] = mapped_column(String(20), nullable=False, index=True)   # FACE_OK | FACE_DENIED | STRANGER | CARD_OK
    direction: Mapped[str] = mapped_column(String(6), default="IN", server_default="IN", nullable=False)
    employee_no: Mapped[Optional[str]] = mapped_column(String(40), nullable=True, index=True)
    customer_id: Mapped[Optional[int]] = mapped_column(ForeignKey("customers.id", ondelete="SET NULL"),
                                                       nullable=True, index=True)
    # xodim o'tishi (2026-12-04) — tashrif yaratilmaydi, faqat jurnal (davomat). FK yo'q — `FitnessTerminalPerson`
    user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    visit_id: Mapped[Optional[int]] = mapped_column(ForeignKey("fitness_visits.id", ondelete="SET NULL"),
                                                     nullable=True)
    result: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)     # green | yellow | red
    reason: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    raw: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)           # qisqartirilgan xom hodisa
    # terminal olgan surat — yopiq MinIO kaliti (`event_photos.py`); rejim va muddat sozlamada
    photo_key: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)

    __table_args__ = (UniqueConstraint("terminal_id", "serial_no", name="uq_terminal_event"),)


class FitnessAccessMark(Base):
    """«Qayta hisoblash kerak» belgisi (B6a) — asosiy amal tranzaksiyasida yoziladi.

    Hisob fonda bajariladi (B17); server o'sha orada o'chsa belgi bazada qoladi va fon ishchi
    keyingi daqiqada bajaradi — o'zgarish yo'qolmaydi. `customer_id` bo'sh — hamma a'zo
    (sozlama yoki tarif o'zgarganda).
    """
    __tablename__ = "fitness_access_marks"

    customer_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    reason: Mapped[str] = mapped_column(String(60), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now, index=True)


# --------------------------------------------------------------------------- xodimlar terminalda (2026-12-04)


class FitnessStaffFace(Base):
    """Xodimning (`users`) yuz terminali kartasi — egasining talabi (2026-12-04): «Xodimlar» sahifasidagi
    odamlar ham terminaldan o'tsin.

    A'zodan farqi: abonement yo'q — xodim terminalga FAQAT administrator «Terminalga biriktirish» ni yoqsa
    tushadi (`on_terminal`), rasm + rozilik shart (a'zo qoidasi bilan bir xil). Xodim bloklansa — terminalda
    yopiladi, biriktirish olib tashlansa / o'chirilsa — terminaldan olib tashlanadi (`access.staff_state`).
    Terminal raqami — `apps/fitness/people.staff_no` (a'zo raqamlari bilan to'qnashmaydi).
    """
    __tablename__ = "fitness_staff_faces"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False,
                                         unique=True, index=True)
    on_terminal: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    photo_key: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    photo_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    face_consent_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    face_consent_by: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    note: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)


# --------------------------------------------------------------------------- bir martalik mijoz (2026-12-04)


class FitnessGuestVisit(Base):
    """Bir martalik (kunlik) mijoz — egasining talabi (2026-12-04): ro'yxatdan o'tmaydi, abonement yo'q,
    lekin belgilangan summani to'laydi va hisobotda ko'rinadi.

    Pul — mavjud sotuv yo'li (`create_sale_idempotent`, xizmat tovari `__FITNESS_GUEST__`) bilan, ochiq smenaga
    bog'lanadi (kutilgan naqd shundan). Mijoz bazasiga YOZILMAYDI (`customers` ga qator yo'q). Yuz terminali uni
    notanish (STRANGER) deb suratga oladi — o'sha hodisa shu yozuvga bog'lanadi (`terminal_event_id`,
    `apps/fitness/guests.py`), surat hodisaning o'zida (alohida saqlanmaydi).
    """
    __tablename__ = "fitness_guest_visits"

    visited_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    checked_out_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    branch_id: Mapped[Optional[int]] = mapped_column(ForeignKey("branches.id"), nullable=True, index=True)
    # narx sozlamadagi ro'yxatdan (`guest_prices`) — sotuv paytidagi nom va summa surati
    price_name: Mapped[str] = mapped_column(String(80), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    payment_type: Mapped[str] = mapped_column(String(20), nullable=False)          # CASH | CARD | TRANSFER
    sale_id: Mapped[Optional[int]] = mapped_column(ForeignKey("sales.id", ondelete="SET NULL"),
                                                   nullable=True, index=True)
    shift_id: Mapped[Optional[int]] = mapped_column(ForeignKey("fitness_shifts.id", ondelete="SET NULL"),
                                                    nullable=True, index=True)
    # ixtiyoriy — mehmon o'zi aytsa (majburiy emas: ro'yxatdan o'tkazilmaydi)
    name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    phone: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    note: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    sold_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    sold_by_name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    # terminal olgan surat — notanish (STRANGER) hodisasi. FK yo'q: eski hodisalar tozalanadi (`face_event_days`)
    terminal_event_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    photo_linked: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)   # AUTO | MANUAL
    door_opened_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    is_cancelled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    cancelled_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    cancelled_by_name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    cancel_reason: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
