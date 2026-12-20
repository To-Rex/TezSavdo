
from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from apps.base.models import Base


class Company(Base):
    __tablename__ = 'companies'

    name: Mapped[str] = mapped_column(
        String, unique=True, nullable=False, index=True)

    # sparse=True in Mongo is usually handled by unique=True + nullable=True in SQL
    inn: Mapped[str | None] = mapped_column(String, unique=True, nullable=True)

    base_url: Mapped[str] = mapped_column(String, default="", )

    # Faoliyat turi: RETAIL (magazin/supermarket — standart), KITCHEN (oshxona), FITNESS yoki
    # CLOTHING (kiyim-kechak — ichki mantiq RETAIL bilan bir xil).
    # Ma'lumot modeli bitta; tur admin panel/kassa/mijoz ilovasida ko'rinish va
    # atamalarni almashtiradi (apps/company/business.py). Markaziy `tenants` da ko'zgusi bor.
    business_type: Mapped[str] = mapped_column(String(20), default="RETAIL", server_default="RETAIL")

    # Kompaniya darajasidagi 1C HTTP xizmati hisobi: kassa/admin foydalanuvchilari
    # shaxsiy 1C loginsiz ham mijozni 1C'da ochishi va bridge ishlatishi uchun.
    # `onec_id` — 1C dagi tashkilot kodi (add_client javobida/qabulida ishlatiladi).
    onec_id: Mapped[str] = mapped_column(String(100), default="", server_default="")
    onec_login: Mapped[str] = mapped_column(String(100), default="", server_default="")
    onec_password: Mapped[str] = mapped_column(String(255), default="", server_default="")

    # 1C bilan AYIRBOSHLASH (`apps/sync/routes.py`, `apps/sync/worker.py`, `apps/sync/gate.py`).
    # O'chirilganda: navbatga hech narsa yozilmaydi, worker bu kompaniyaning navbatini o'qimaydi,
    # 1C dan kelgan so'rovlar rad etiladi (`ONEC_DISABLED`), mijoz CRUD 1C ga bormaydi.
    # STANDART `true` — mavjud kompaniyalar avvalgidek ishlaydi (egasining qarori 2026-12-04).
    # Faqat SUPERADMIN kompaniya formasidan o'zgartiradi. 1C'siz ishlaydigan kompaniyada partiya
    # hisobi (`stock_lots`) yoqiladi — 1C qoldiqni butun raqam bilan yuboradi, partiya bilan emas.
    onec_enabled: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true", nullable=False)
    # GIBRID rejim (egasining talabi 2026-12-18): 1C bilan ayirboshlash YOQILGAN holda dastur ham o'zi boshqaradi.
    # Uch rejim shu ikki ustundan: 1C boshqaradi (enabled, hybrid emas) / gibrid (enabled + hybrid) /
    # dastur boshqaradi (enabled emas — hybrid har doim false). STANDART `false` — mavjud kompaniyalar avvalgidek.
    # Hozircha FAQAT tanlov saqlanadi: gibridda ayirboshlash «1C boshqaradi»dagi bilan bir xil ishlaydi.
    onec_hybrid: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False)

    # Valyutada savdo — KOMPANIYA TANLOVI (egasining talabi 2026-12-19; docs/MULTI_CURRENCY.md 2). Kompaniyalar
    # sahifasidan yoqish / o'chirish HAMMA filialga qo'llanadi (`currency.service.set_company_choice`) va yangi filial
    # shu holatda tug'iladi (`apps/branch/models.py`). Kassaga boradigan holat baribir FILIALNIKI
    # (`branches.currency_sale_enabled` + yuklangan kurs) — bu ustun faqat kompaniya nimani tanlaganini eslab qoladi.
    currency_sale_enabled: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False)
    # Markaziy bank kursini AVTOMATIK yuklash (`apps/currency/cbu.py`): shu valyutalar («USD,EUR») kursi har kuni o'zi
    # yoziladi. BO'SH (standart) — avtomatik yuklash o'chiq: kurs faqat qo'lda / 1C dan.
    cbu_auto_currencies: Mapped[str] = mapped_column(String(200), default="", server_default="", nullable=False)

    asl_belgi_token: Mapped[str] = mapped_column(String, default="")

    # Kashbek bonusi bilan to'lash (kassa: to'lov turi BONUS, `apps/cashback/payment.py`):
    # yoqilganmi va chekning ko'pi bilan necha foizi bonus bilan yopilishi mumkin (0 — chegara yo'q).
    # Admin paneldagi «Kashbek» sahifasidan sozlanadi, kassaga `/sync/catalog` → `settings` bilan boradi.
    bonus_pay_enabled: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true", nullable=False)
    bonus_pay_max_percent: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False)

    # Keshbek muddati (`apps/cashback/expiry.py`), admin «Kashbek» sahifasidan:
    #   NONE    — muddatsiz (standart, avvalgidek);
    #   ROLLING — har bir keshbek olingan kunidan `value` kun/oy saqlanadi;
    #   PERIOD  — davr (`value` kun yoki kalendar oy) oxirida shu davrda yig'ilgan hammasi kuyadi.
    # `since` — sozlama oxirgi o'zgargan payt: undan oldingi keshbek muddati shu kundan sanaladi,
    # PERIOD/DAY davrlari shu kundan boshlanadi.
    bonus_expiry_mode: Mapped[str] = mapped_column(String(10), default="NONE", server_default="NONE", nullable=False)
    bonus_expiry_value: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    bonus_expiry_unit: Mapped[str] = mapped_column(String(10), default="DAY", server_default="DAY", nullable=False)
    bonus_expiry_since: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    # Qarzga sotuvda qaytarish sanasi (`sales.debt_due_date`) majburiymi: yoqilgan bo'lsa kassa sanasiz qarzga
    # sotmaydi. Standart — MAJBURIY (egasining qarori, 2026-11-15; ah7f… migratsiyasi hammaga yoqdi). Admin «Qarz
    # muddatlari» sahifasidan o'chirsa bo'ladi; kassaga `/sync/catalog` → `settings`.
    debt_due_required: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)

    # Valyutadagi narx (`apps/currency/prices.py`): dollar / yevro … dagi narx so'mga o'girilganda shu qadamgacha
    # yaxlitlanadi (1 — butun so'm, 100 — 100 so'mgacha …). Admin «Valyuta kurslari» → «Valyutadagi narxlar».
    price_round: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)

    # Admin API hujjat sahifasidagi AI yordamchi (Gemini): kompaniyaning o'z kaliti va modeli.
    # Bo'sh — server muhitidagi GEMINI_API_KEY / GEMINI_MODEL ishlatiladi (bo'lsa).
    ai_api_key: Mapped[str] = mapped_column(String, default="", server_default="")
    ai_model: Mapped[str] = mapped_column(String(80), default="", server_default="")

    # Kompaniya bloklangan bo'lsa uning barcha foydalanuvchilari (admin panel,
    # kassa, MXManager) tizimga kira olmaydi. Ma'lumotlar o'chmaydi.
    is_blocked: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False)
    blocked_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    blocked_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    # manual | billing — to‘lov bloki qo‘lda bloklashni bekor qilmasligi uchun
    block_source: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)

    users: Mapped[list["User"]] = relationship(
        "User", back_populates="company_rel")
    branches: Mapped[list["Branch"]] = relationship(
        "Branch", back_populates="company_rel")
    security_key_rel: Mapped["SecurityKey"] = relationship(
        "SecurityKey", back_populates="company_rel", uselist=False)

    def __str__(self):
        return str(self.name)


class SecurityKey(Base):
    __tablename__ = 'security_keys'

    # Add ForeignKey here linking to the 'companies' table 'id' column
    company_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("companies.id"),  # This is the missing piece
        unique=True,
        nullable=False,
        index=True
    )

    company_rel: Mapped["Company"] = relationship(
        "Company",
        back_populates="security_key_rel"
    )

    key: Mapped[str] = mapped_column(String, nullable=False)

    def __str__(self):
        return f"Company ID: {self.company_id} - Key: {self.key}"
