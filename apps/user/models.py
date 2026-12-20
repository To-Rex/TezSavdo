import enum as python_enum  # Rename the import to avoid conflict
from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, Enum as SQLAlchemyEnum  # Explicitly import the SA type
from sqlalchemy import ForeignKey
from sqlalchemy import String, DateTime, Integer, Boolean, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.orm import relationship

from apps.base.models import Base
from apps.branch.models import Branch
from apps.company.models import Company
from apps.location.models import Location
from apps.working_session_tracking.models import WorkingSession
from config.security import generate_access_token, get_expiration_date


class UserType(str, python_enum.Enum):
    USER = "USER"
    SUPERADMIN = "SUPERADMIN"
    ADMIN = "ADMIN"
    MANAGER = "MANAGER"
    SUPERVISOR = "SUPERVISOR"
    AGENT = "AGENT"
    DELIVERER = "DELIVERER"
    VENDOR_AGENT = "VENDOR_AGENT"
    CLIENT = "CLIENT"
    DEALER = "DEALER"
    FACTORY = "FACTORY"
    CEO = "CEO"
    FINANCIST = "FINANCIST"
    WAREHOUSE = "WAREHOUSE"
    SALESMAN = "SALESMAN"
    CASHIER = "CASHIER"
    HR = "HR"
    MARKETING = "MARKETING"
    EXTERNAL_SELLER = "EXTERNAL_SELLER"
    MERCHANDISER = "MERCHANDISER"
    # Oshxona (kitchen v2) rollari — ofitsiant va oshpaz. Ustun VARCHAR (native_enum=False),
    # yangi qiymat migratsiya talab qilmaydi; magazin rollari o'zgarmaydi.
    WAITER = "WAITER"
    COOK = "COOK"
    # Magazin yig'uvchisi: mijoz (mobil) buyurtmasini oladi, tovarlarni rastadan yig'adi, tayyor deb belgilaydi.
    PICKER = "PICKER"
    # Integrator (1C dasturchisi): admin panelda faqat API hujjatlari, MX Agent va integratsiya jurnali; API orqali
    # hech narsa yoza olmaydi — `POST/PATCH/DELETE /sync/from-1c` faqat sinov rejimida (apps/sync/dry_run.py).
    # Sinov API kaliti (`mx1c_test_…`) ham shu rol bilan ishlaydi.
    INTEGRATOR = "INTEGRATOR"


class UserStatus(str, python_enum.Enum):
    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"
    PENDING = "PENDING"
    BLOCKED = "BLOCKED"


class User(Base):
    __tablename__ = 'users'

    username: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    email: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    password: Mapped[str] = mapped_column(String(1024), nullable=False)

    first_name: Mapped[Optional[str]] = mapped_column(String)
    last_name: Mapped[Optional[str]] = mapped_column(String)

    phone_number: Mapped[Optional[str]] = mapped_column(String)

    # Profil surati (`apps/user/avatar.py`): rasm MinIO'da, bu yerda faqat bor/yo'q + versiya.
    avatar_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    user_type: Mapped[UserType] = mapped_column(
        SQLAlchemyEnum(UserType, native_enum=False),
        default=UserType.USER,
        nullable=False,
        index=True
    )

    user_status: Mapped[UserStatus] = mapped_column(
        SQLAlchemyEnum(UserStatus, native_enum=False),
        default=UserStatus.ACTIVE,
        nullable=True,
        index=True
    )

    # Asosiy kassir: kassir/sotuvchi rolida qaytarish va chekni bekor qilish faqat shu belgi bilan.
    # Admin panel va menejer (kassa) qo'yadi; rol emas, bir nechta kassirga bo'lishi mumkin.
    is_main_cashier: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False)
    # Chegirma huquqi: kassir/sotuvchi kassada chegirma (satr, dona narxi,
    # jami summa) faqat shu belgi bilan qila oladi. Sukut bo'yicha yo'q;
    # admin panel yoki menejer (kassa) beradi. Boshqa rollarga tegmaydi.
    can_discount: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False)
    # Sotish huquqi (an3f9a0b1c2d): kassir/sotuvchi kassada sotuv qila oladimi. STANDART — HA; admin panel yoki
    # menejer o'chiradi. O'chiq: kassada «Sotish» yopiq, onlayn sotuv yo'llari 403 SALE_NOT_ALLOWED; mijozni
    # biriktirish va boshqa ishlar davom etadi. Boshqa rollarga tegmaydi (`apps/sale/routes.ensure_can_sell`).
    can_sell: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true", nullable=False)
    # BITTA sozlama — «App Store / Play Market» (egasining talabi 2026-12-09, 2026-12-09 da tuzatildi:
    # «App Store va Play Market 2 ta sozlama emas balki 1 ta sozlama»). Yoqilgan bo'lsa kassada
    # «Sozlamalar → To'liq kirish» KO'RSATILMAYDI (bildirishnomasiz, jim). Hozircha shu bitta cheklov.
    # Eski `appstore` / `playmarket` ustunlari BAZADA QOLADI (migratsiya orqali o'chirilmadi) — mavjud
    # ma'lumot yo'qolmasin; `app_market` ularning BIRLASHTIRILGAN qiymati (yoqilgan bo'lsa `True`).
    app_market: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False)
    # Eski ustunlar — faqat orqaga moslik uchun (yangi sozlama ular ustidan yoziladi). Yangi kod
    # ularni O'QIMAYDI ham, YOZMAYDI ham; `app_market` yagona haqiqat.
    appstore: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False)
    playmarket: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False)

    user_1c_id: Mapped[Optional[int]] = mapped_column(
        Integer, nullable=True)

    user_1c_login: Mapped[Optional[str]] = mapped_column(
        String, unique=True, nullable=True)
    user_1c_password: Mapped[Optional[str]
                             ] = mapped_column(String, nullable=True)

    fcm_token: Mapped[Optional[str]] = mapped_column(
        String(1024), nullable=True)

    # 1. Add the Foreign Key column
    company_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("companies.id"), nullable=True)
    # 2. Add the relationship object
    company_rel: Mapped[Optional["Company"]] = relationship(
        "Company", back_populates="users")

    branch_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("branches.id"), nullable=True)
    branch_rel: Mapped[Optional["Branch"]] = relationship(
        "Branch", back_populates="users")

    # 1. The Foreign Key pointing to another user's ID
    manager_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id"),
        nullable=True
    )

    # Admin panel bo'limlarini cheklash (faqat panel; API, kassa, MXManager, 1C bunga bog'liq emas):
    # {"products": "off", "sales": "ro"} — faqat cheklashlar, null = rol bo'yicha (apps/retail_admin/di.py).
    admin_sections: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)

    # 2. The relationship to the Manager (the "Parent")
    # CHANGE THIS LINE: Wrap id in quotes or use a lambda
    manager: Mapped[Optional["User"]] = relationship(
        "User",
        remote_side="User.id",  # <--- Change this to a string
        back_populates="agents"
    )

    # 3. The relationship to the Agents (the "Children")
    agents: Mapped[list["User"]] = relationship(
        "User",
        back_populates="manager"
    )

    # Location
    location_rel: Mapped[list["Location"]] = relationship(
        "Location", back_populates="user_rel",  cascade="all, delete-orphan")

    working_sessions_rel: Mapped[list["WorkingSession"]] = relationship(
        "WorkingSession", back_populates="user_rel", cascade="all, delete-orphan"
    )

    def __str__(self):
        return str(self.username)


class AccessToken(Base):
    __tablename__ = 'access_tokens'
    access_token: Mapped[str] = mapped_column(
        String(1024), nullable=False, unique=True, default=generate_access_token)
    expires_in: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=get_expiration_date)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey('users.id', ondelete="CASCADE"), nullable=False)
    user: Mapped[User] = relationship("User", lazy="joined", )


class UserWarehouse(Base):
    """Foydalanuvchiga biriktirilgan omborlar — o'z filialidan, istalgancha.

    Biriktirilgan bo'lsa: kassa katalogida qoldiq va ombor ro'yxati faqat shu
    omborlardan keladi; sotuvda ombor yuborilmasa «asosiy» (is_default) ombor
    qo'llanadi (bittagina biriktirilgan bo'lsa — o'sha). Biriktirilmagan
    foydalanuvchi uchun hech narsa o'zgarmaydi — avvalgi filial qoidasi.
    Foydalanuvchi yoki ombor o'chsa bog'lanish o'zi ketadi (CASCADE).
    """
    __tablename__ = "user_warehouses"
    __table_args__ = (UniqueConstraint("user_id", "warehouse_id", name="uq_user_warehouse"),)

    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    warehouse_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("warehouses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    is_default: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )


class SupervisorGrantUse(Base):
    """Bir martalik rahbar tasdig'i ishlatilgani: kassa dasturi tasdiqni aniq amal uchun so'raydi
    (`verify-supervisor`, `action`), grant shu amalga bog'lanadi va bir marta ishlatiladi — `jti` shu
    jadvalga tushgach o'sha grant boshqa hech narsani ochmaydi (qayta tasdiq kerak). Hech narsa
    o'chirilmaydi: kim, qachon, qaysi amal uchun tasdiqlagani tarixda qoladi."""
    __tablename__ = "supervisor_grant_uses"

    jti: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    action: Mapped[str] = mapped_column(String(30), nullable=False, default="")
    # Tasdiqlagan hisob (markaziy SUPERADMIN — kompaniya bazasida yo'q, faqat ismi)
    approver_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    approver_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    # Amalni bajargan kassir va nima uchun ishlatilgani (qaytarish raqami, nuqta, …)
    cashier_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    used_for: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
