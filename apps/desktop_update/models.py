from datetime import datetime
from typing import Optional

from sqlalchemy import BigInteger, Boolean, DateTime, Index, Integer, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from config.tenancy import ControlBase

# Qaysi dastur relizi: kassa (Windows desktop), MXManager (avvalgi nomi GoDexManager — kaliti `godex` shundan; etiketka
# printeri dasturi) yoki MX Food (oshxona / restoran uchun Windows desktop).
# Har dastur o'z ro'yxati va o'z joriy versiyasi bilan. Yangi dastur — shu
# yerga kalit + nom, sahifadagi tab — `retail_admin/routes.DESKTOP_APP_TABS`.
APP_POS = "pos"
APP_GODEX = "godex"
APP_FOOD = "food"
APP_MXBRIDGE = "mxbridge"          # MXBridge — yuz terminali ko'prigi (docs/FITNESS_FACE_TERMINAL.md)
APP_KINDS = (APP_POS, APP_GODEX, APP_FOOD, APP_MXBRIDGE)
APP_TITLES = {APP_POS: "Kassa dasturi", APP_GODEX: "MXManager", APP_FOOD: "MX Food",
              APP_MXBRIDGE: "MXBridge (yuz terminali)"}


class DesktopAppVersion(ControlBase):
    """Desktop dasturlar relizlari (`app`: kassa — `pos`, MXManager —
    `godex`, MX Food — `food`) — MARKAZIY (control) bazada, hamma kompaniya
    uchun bitta ro'yxat: SUPERADMIN bir marta e'lon qiladi, har kompaniyaning
    kassasi / MXManager'i / MX Food'i o'sha relizni oladi. ZIP fayl MinIO'da
    (object_key), bu jadvalda faqat versiya metama'lumoti. Yozuvlar
    o'chirilmaydi — har dastur uchun eng oxirgi (o'chirilmagan) qo'shilgani
    amaldagi versiya hisoblanadi.

    Versiya raqami faqat shu dasturning AKTIV relizlari orasida unikal:
    reliz ro'yxatdan olib qo'yilgach o'sha raqamni qayta yuklash mumkin,
    eski yozuv esa tarixda qolaveradi. `app` ustuni keyin qo'shilgan —
    eski yozuvlar `pos` (config/tenancy.ensure_control_schema).

    Avval bu jadval har tenant bazasida alohida edi (har kompaniyaga
    alohida yuklashga to'g'ri kelardi); startup'da o'sha yozuvlar bir
    marta markaziyga ko'chiriladi, har biri markaziyda borligi
    tekshirilgach tenant jadvali olib tashlanadi
    (apps/desktop_update/migrate.py, migratsiya e3f9a7b8c0d1).
    """

    __tablename__ = "desktop_app_versions"
    __table_args__ = (
        Index(
            "uq_desktop_app_versions_app_version_active",
            "app",
            "version",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, default=None, onupdate=datetime.now)
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, default=None)

    app: Mapped[str] = mapped_column(String(20), nullable=False, default=APP_POS, server_default=APP_POS, index=True)
    version: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    object_key: Mapped[str] = mapped_column(String(500), nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    mandatory: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # Tarqatilayotgan ZIP ning aynan o'zi (CR8): SHA-256 (hex) va hajmi — yuklashda / ro'yxatga olishda hisoblanadi;
    # eski yozuvlarda bo'sh — birinchi `GET /app/version` dan keyin fonda to'ldiriladi (`routes.fill_checksum`)
    sha256: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    size_bytes: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)

    def __str__(self):
        return f"{self.app} {self.version} ({self.object_key})"
