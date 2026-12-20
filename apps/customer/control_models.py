"""Mijozlarning GLOBAL (markaziy) mobil hisoblari va buyurtmalari.

Mijozlar `users` jadvaliga kirmaydi: mobil ilova hisobi, telefon/OTP, kompaniya
bog'lanishlari va buyurtmalar markaziy bazada turadi. Har tenant'da `customers`
qatori qoladi (balans, qarz, korporativ ma'lumotlar) — `CustomerCompanyLink`
uni global hisobga bog'laydi. Shunday qilib bitta telefon hamma kompaniyada
umumiy bo'ladi, lekin kompaniya ichidagi ma'lumotlar o'z bazasida qoladi.
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from config.tenancy import ControlBase


class CustomerAccount(ControlBase):
    """Global mobil hisob — telefon raqam identifikatori (users'ga tegmaydi)."""
    __tablename__ = "customer_accounts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    phone: Mapped[str] = mapped_column(String(30), nullable=False, unique=True, index=True)
    name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    # CUSTOMER (oddiy/korporativ xodim), COURIER, SUPPLIER — mobil ilovadagi vazifasi
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="CUSTOMER")
    # INDIVIDUAL | CORPORATE — hisob qaysi turdagi mijozga tegishli
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="INDIVIDUAL")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="ACTIVE")
    # Mijoz o'zi hisobni o'chirgan (status DELETED): telefon bo'shatiladi (`deleted:{id}`), asl raqam
    # `deleted_phone` da qoladi — audit uchun; kompaniya bazalaridagi `customers` qatorlari o'zgarmaydi.
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    deleted_phone: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    # Jinsi (MALE | FEMALE) va tug'ilgan sana — global (mijoz ilovasi profili); kompaniya mijoz qatorlariga ism kabi tarqaladi
    gender: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    birth_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    # Profil surati (`apps/user/avatar.py`): rasm MinIO'da (`avatars/customer/<id>.webp`), bu yerda bor/yo'q + versiya.
    avatar_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, onupdate=datetime.now)

    @property
    def age(self) -> Optional[int]:
        from apps.customer.demographics import age_of
        return age_of(self.birth_date)


class CustomerOtp(ControlBase):
    """Telefon uchun bir martalik kod (kirish uchun). Kod faqat hash holatida turadi."""
    __tablename__ = "customer_otps"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    phone: Mapped[str] = mapped_column(String(30), nullable=False, unique=True, index=True)
    code_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)


class CustomerCompanyLink(ControlBase):
    """Global hisob → kompaniya (tenant) ichidagi mijoz. Xodimlar uchun `role`
    kompaniyadagi vazifani bildiradi (Rahbar/Menejer/Xodim); oddiy mijozda bo'sh."""
    __tablename__ = "customer_company_links"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(
        ForeignKey("customer_accounts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    tenant_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    customer_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    # Korporativ xodim qaysi korporativ mijozga (tenant `customers.id`) bog'langan.
    # Korporativ hisobning o'zida bo'sh; xodim qo'shilganda rahbarning customer_id'si yoziladi.
    parent_customer_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    # Mijoz oxirgi biriktirilgan (QR skanerlangan) filial — mobil ilova sukut do'kon sifatida tanlaydi
    last_branch_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # Xodim roli: HEAD | MANAGER | STAFF; oddiy mijoz uchun None
    role: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    # Mijoz nomi snapshot — kompaniya bazasiga so'ramasdan ro'yxat ko'rsatish uchun
    customer_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    # Shu kompaniya 1C'si oxirgi yuborgan ism. Ism global (hamma kompaniyada bir xil);
    # 1C qayta yuborganda faqat SHU qiymatdan farq qilsa o'zgarish deb olinadi va
    # tarqatiladi — eskirgan 1C ismni qaytarib yuborsa hech narsa sakramaydi.
    onec_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    # Shu kompaniya 1C'si oxirgi yuborgan tur (INDIVIDUAL/CORPORATE) — `onec_name` kabi
    onec_kind: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="ACTIVE")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)


class CustomerSupplier(ControlBase):
    """Korporativ mijozning O'Z yetkazib beruvchilari — kompaniyaning
    yetkazib beruvchilaridan butunlay alohida ro'yxat (account egasi bilan)."""
    __tablename__ = "customer_suppliers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(
        ForeignKey("customer_accounts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    tenant_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    phone: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    inn: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    note: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="ACTIVE")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)


class CustomerOrder(ControlBase):
    """Mijoz buyurtmasi — global, har bir qator o'z kompaniyasiga (tenant) tegishli."""
    __tablename__ = "customer_orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(
        ForeignKey("customer_accounts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    tenant_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    customer_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # Qaysi filial (do'kon) katalogi/narxidan buyurtma qilingan (tenant bazasidagi `branches.id`)
    branch_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    # NEW | ACCEPTED | READY | COURIER | DELIVERED | CANCELLED
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="NEW")
    total_amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), default=Decimal("0"), nullable=False)
    note: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    address: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    lat: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 7), nullable=True)
    lng: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 7), nullable=True)
    courier_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # Telegram bot orqali olgan kuryer — kompaniya xodimi (tenant `users.id`), nomi snapshot; yetkazilgan va
    # mijoz tasdiqlagan vaqt. `courier_id` (mobil ilova kuryeri) bilan birga ishlaydi — biri bo'lsa boshqasi bo'sh.
    courier_user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    courier_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    delivered_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    customer_confirmed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    # Yetkazish fotohisoboti (Telegram kuryer boti): NULL — so'ralmagan, PENDING — kutilmoqda, DONE — yuborilgan
    photo_report: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    photo_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    photo_reported_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    # Buyurtma qaysi sotuvga aylangan (qarz + DEBT) — qabul qilinganda yoziladi
    sale_external_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    # Yig'uvchi (PICKER, tenant `users.id`): NEW → PICKING (oldi) → PICKED (yig'ildi). Yig'ilgan jami —
    # qatorlardagi topilgan/o'rniga olingan tovarlar summasi; qabulda sotuv shu miqdorlar bilan yoziladi.
    picker_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    picker_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    picking_started_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    picked_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    picked_total: Mapped[Optional[Decimal]] = mapped_column(Numeric(16, 2), nullable=True)
    pick_note: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, onupdate=datetime.now)


class CustomerOrderItem(ControlBase):
    __tablename__ = "customer_order_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_id: Mapped[int] = mapped_column(
        ForeignKey("customer_orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_external_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    price: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    # Yig'ish natijasi: PENDING | FOUND | PARTIAL | MISSING | SUBSTITUTED; yig'ilgan miqdor;
    # o'rniga olingan tovar (kodi, nomi, katalog narxi). Qabulda sotuvga shu qatorlar ketadi.
    pick_status: Mapped[str] = mapped_column(String(20), nullable=False, default="PENDING", server_default="PENDING")
    picked_quantity: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 3), nullable=True)
    substitute_external_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    substitute_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    substitute_price: Mapped[Optional[Decimal]] = mapped_column(Numeric(16, 2), nullable=True)
    pick_note: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    # Aksiya: `price` — sotiladigan (chegirmali) narx, `old_price` — chegirmagacha (aksiya bo'lmasa NULL), qaysi aksiya.
    # Qabulda sotuv qatori `price=old_price`, `discount`/`promo_discount` = farq × miqdor bo'ladi (kassa kabi).
    old_price: Mapped[Optional[Decimal]] = mapped_column(Numeric(16, 2), nullable=True)
    promotion_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    promotion_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    substitute_old_price: Mapped[Optional[Decimal]] = mapped_column(Numeric(16, 2), nullable=True)
    substitute_promotion_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    substitute_promotion_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)


class CustomerFavorite(ControlBase):
    """Mijozning sevimli tovarlari (har kompaniya katalogidan) — tez buyurtma uchun."""
    __tablename__ = "customer_favorites"
    __table_args__ = (
        UniqueConstraint("account_id", "tenant_id", "product_external_id",
                         name="uq_customer_favorite"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(
        ForeignKey("customer_accounts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    tenant_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    product_external_id: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)


class CustomerAddress(ControlBase):
    """Mijozning saqlangan manzillari — buyurtmada qayta tanlash uchun."""
    __tablename__ = "customer_addresses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(
        ForeignKey("customer_accounts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    label: Mapped[str] = mapped_column(String(100), nullable=False)
    address: Mapped[str] = mapped_column(String(500), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="ACTIVE")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)


class CustomerSignupRule(ControlBase):
    """Yangi mijozni DO'KONDA TASDIQLASH qoidasi (`apps/customer/signup_confirm.py`).

    Telegram mijoz boti yoki alohida mobil ilova orqali o'zi ro'yxatdan o'tayotgan YANGI odam darhol mijoz bo'lmaydi:
    do'konda kassirga QR kodini ko'rsatadi, kassa skanerlagach mijoz ochiladi (1C sozlangan bo'lsa avval 1C da).
    `branch_id = 0` — butun kompaniya uchun; aks holda faqat shu filial havolasi / tanlovi bilan kelganlar uchun.
    Qator yo'q yoki `confirm` o'chiq — avvalgidek darhol ochiladi (standart holat)."""
    __tablename__ = "customer_signup_rules"
    __table_args__ = (UniqueConstraint("tenant_id", "branch_id", name="uq_customer_signup_rule"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    confirm: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    updated_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)


class CustomerSignupRequest(ControlBase):
    """Do'konda tasdiq kutayotgan ro'yxatdan o'tish — (kompaniya, hisob) bo'yicha bitta qator.

    `status`: WAITING (kassa QR ni hali skanerlamagan) → CONFIRMED (mijoz ochildi / topildi) | CANCELLED (admin botdan
    uzdi). `source` — qayerdan keldi: BOT (Telegram mijoz boti) | APP (alohida mobil ilova). `branch_id` — odam kelgan
    filial (havola / ilovadagi tanlov), `confirmed_branch_id` — tasdiqlagan kassa filiali, `via` — qanday yopildi
    (QR — kassa skanerladi, CREATED / LINKED / EXISTING — keyingi tekshiruvda topildi)."""
    __tablename__ = "customer_signup_requests"
    __table_args__ = (UniqueConstraint("tenant_id", "account_id", name="uq_customer_signup_request"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    account_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    phone: Mapped[str] = mapped_column(String(30), nullable=False)
    name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    source: Mapped[str] = mapped_column(String(10), nullable=False, default="BOT")
    branch_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="WAITING", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)
    seen_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    confirmed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    customer_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    confirmed_by: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    confirmed_branch_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    via: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
