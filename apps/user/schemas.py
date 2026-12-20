from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from apps.branch.schemas import BranchResponse
from apps.company.schemas import CompanyResponse
from apps.user.models import UserStatus, UserType  # Import your Enum classes

# Swagger izohlari uchun ruxsat etilgan enum qiymatlari (faqat hujjat matni)
_USER_TYPES = (
    "USER, SUPERADMIN, ADMIN, MANAGER, SUPERVISOR, AGENT, DELIVERER, VENDOR_AGENT, "
    "CLIENT, DEALER, FACTORY, CEO, FINANCIST, WAREHOUSE, SALESMAN, CASHIER, HR, "
    "MARKETING, EXTERNAL_SELLER, MERCHANDISER"
)
_USER_STATUSES = "ACTIVE, INACTIVE, PENDING, BLOCKED"


class UserBase(BaseModel):
    username: str = Field(description="Login (unikal). Kirishda login yoki email ishlatiladi.", examples=["oqtepa_sotuvchi"])
    email: str = Field(description="Email (unikal). Login o'rnida ham kirish mumkin.", examples=["oqtepa_sotuvchi@mxsoft.uz"])
    first_name: Optional[str] = Field(None, description="Ism.", examples=["Akmal"])
    last_name: Optional[str] = Field(None, description="Familiya.", examples=["Karimov"])
    phone_number: Optional[str] = Field(None, description="Telefon raqami.", examples=["+998901234567"])
    photo: Optional[str] = Field(None, description="Rasm URL. Hozircha bazada saqlanmaydi (users jadvalida bunday ustun yo'q) — bo'sh qoldiring.", examples=[None])
    user_type: Optional[UserType] = Field(None, description=f"Rol: {_USER_TYPES}. Berilmasa USER.", examples=["CASHIER"])
    user_status: Optional[UserStatus] = Field(None, description=f"Holat: {_USER_STATUSES}. Berilmasa ACTIVE; BLOCKED bo'lsa login rad etiladi.", examples=["ACTIVE"])
    is_main_cashier: Optional[bool] = Field(None, description="Asosiy kassir: kassir/sotuvchi uchun qaytarish va chekni bekor qilish huquqi. Berilmasa false.", examples=[False])
    can_discount: Optional[bool] = Field(None, description="Chegirma huquqi: kassir/sotuvchi kassada chegirma qila oladimi. Berilmasa false.", examples=[False])
    can_sell: Optional[bool] = Field(None, description="Sotish huquqi: kassir/sotuvchi kassada sotuv qila oladimi. Berilmasa true.", examples=[True])
    company_id: Optional[int] = Field(None, description="Kompaniya id (tenant). Har kompaniya o'z bazasida — yozuv token (JWT tid) ko'rsatgan kompaniya bazasiga tushadi.", examples=[17])
    branch_id: Optional[int] = Field(None, description="Filial id (GET /api/v1/branches/). Filialli xodim faqat o'z filiali narx/qoldig'ini ko'radi; bo'sh — butun kompaniya.", examples=[5])
    manager_id: Optional[int] = Field(None, description="Rahbar (MANAGER/SUPERVISOR) foydalanuvchi id. Lokatsiya xabarlari shu zanjir bo'ylab rahbarga uzatiladi.", examples=[12])

    class Config:
        from_attributes = True


class UserCreate(BaseModel):
    """Foydalanuvchi yaratish: POST /api/v1/user-manager/create (ADMIN/MANAGER/SUPERADMIN/CEO).
    POST /api/v1/authentication/register faqat username/password/email oladi va rolni ADMIN qiladi."""

    username: str = Field(description="Login (unikal; takrorlansa 400). Kirishda login yoki email ishlatiladi.", examples=["oqtepa_sotuvchi"])
    password: str = Field(description="Parol (ochiq matn); serverda argon2 bilan xeshlanadi.", examples=["parol123"])
    email: Optional[str] = Field(None, description="Email (unikal). Bazada majburiy — bo'sh qoldirilmasin; login o'rnida ham ishlatiladi.", examples=["oqtepa_sotuvchi@mxsoft.uz"])
    first_name: Optional[str] = Field(None, description="Ism.", examples=["Akmal"])
    last_name: Optional[str] = Field(None, description="Familiya.", examples=["Karimov"])
    phone_number: Optional[str] = Field(None, description="Telefon raqami.", examples=["+998901234567"])
    photo: Optional[str] = Field(None, description="Rasm URL. Bazada bunday ustun yo'q — yuborilsa yaratish xato beradi; maydonni umuman yubormang.", examples=[None])
    user_type: Optional[UserType] = Field(None, description=f"Rol: {_USER_TYPES}. Berilmasa USER.", examples=["CASHIER"])
    user_status: Optional[UserStatus] = Field(None, description=f"Holat: {_USER_STATUSES}. Berilmasa ACTIVE; BLOCKED bo'lsa login rad etiladi.", examples=["ACTIVE"])
    company_id: Optional[int] = Field(None, description="Kompaniya id (tenant). Yozuv token (JWT tid) ko'rsatgan kompaniya bazasiga tushadi; odatda o'sha kompaniya id'si.", examples=[17])
    branch_id: Optional[int] = Field(None, description="Filial id (GET /api/v1/branches/). Filialli xodim faqat o'z filiali narx/qoldig'ini ko'radi; bo'sh — butun kompaniya.", examples=[5])
    manager_id: Optional[int] = Field(None, description="Rahbar (MANAGER/SUPERVISOR) foydalanuvchi id; lokatsiya va ro'yxatlar shu ierarxiya bo'yicha.", examples=[12])
    user_1c_id: Optional[int] = Field(None, description="Xodimning 1C kodi (users.user_1c_id): sotuvda cashier_1c_id, bildirishnomada nishon sifatida ishlatiladi.", examples=[7])
    user_1c_login: Optional[str] = Field(None, description="1C HTTP-servisiga kirish logini (unikal). Bridge (/api/v1/bridge/...) va mijozni 1C da ochishda kompaniya base_url'iga Basic auth uchun.", examples=["kassir1"])
    user_1c_password: Optional[str] = Field(None, description="1C HTTP-servisi paroli (Basic auth uchun ochiq saqlanadi).", examples=["1cparol"])

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "username": "oqtepa_sotuvchi",
                    "password": "parol123",
                    "email": "oqtepa_sotuvchi@mxsoft.uz",
                    "first_name": "Akmal",
                    "last_name": "Karimov",
                    "phone_number": "+998901234567",
                    "user_type": "CASHIER",
                    "user_status": "ACTIVE",
                    "company_id": 17,
                    "branch_id": 5,
                    "manager_id": 12,
                    "user_1c_id": 7,
                    "user_1c_login": "kassir1",
                    "user_1c_password": "1cparol",
                }
            ]
        }
    )


class UserUpdate(BaseModel):
    """PATCH /api/v1/user-manager/{user_id}: faqat yuborilgan maydonlar o'zgaradi (parol qayta xeshlanadi).
    O'z profilini har kim, boshqalarnikini ADMIN/MANAGER/SUPERADMIN/CEO tahrirlaydi.

    O'z profilini tahrirlayotgan oddiy rol (kassir, sotuvchi, omborchi …) faqat shaxsiy maydonlarini
    o'zgartira oladi: parol, email, ism, familiya, telefon; rol, holat, filial, kompaniya, asosiy
    kassir / chegirma belgisi, 1C maydonlari — 403. `current_password` yuborilsa, avval tekshiriladi
    (noto'g'ri — 400); o'z parolini o'zgartirayotgan oddiy rol uchun u majburiy."""

    username: Optional[str] = Field(None, description="Login (unikal).", examples=["oqtepa_sotuvchi"])
    password: Optional[str] = Field(None, description="Yangi parol (ochiq matn, kamida 6 belgi); serverda xeshlanadi.", examples=["parol123"])
    current_password: Optional[str] = Field(
        None,
        description="Joriy parol — o'z profilini tahrirlashda tekshiriladi (kassa profilidan parol/email/telefon "
                    "o'zgartirish). Oddiy rol o'z parolini shu maydonsiz o'zgartira olmaydi. Bazaga yozilmaydi.",
        examples=["eskiparol"],
    )
    email: Optional[str] = Field(None, description="Email (unikal).", examples=["oqtepa_sotuvchi@mxsoft.uz"])
    first_name: Optional[str] = Field(None, description="Ism.", examples=["Akmal"])
    last_name: Optional[str] = Field(None, description="Familiya.", examples=["Karimov"])
    phone_number: Optional[str] = Field(None, description="Telefon raqami.", examples=["+998901234567"])
    photo: Optional[str] = Field(None, description="Rasm URL. Bazada bunday ustun yo'q — saqlanmaydi.", examples=[None])
    user_type: Optional[UserType] = Field(None, description=f"Rol: {_USER_TYPES}.", examples=["CASHIER"])
    user_status: Optional[UserStatus] = Field(None, description=f"Holat: {_USER_STATUSES}. BLOCKED — login rad etiladi.", examples=["ACTIVE"])
    is_main_cashier: Optional[bool] = Field(None, description="Asosiy kassir belgisi (qaytarish / bekor qilish huquqi). Admin va menejer qo'yadi.", examples=[True])
    can_discount: Optional[bool] = Field(None, description="Chegirma huquqi (satr, dona narxi, jami summa chegirmasi). Admin va menejer qo'yadi.", examples=[True])
    can_sell: Optional[bool] = Field(None, description="Sotish huquqi. false — kassada «Sotish» yopiq (mijozni biriktirish va boshqa ishlar qoladi). Admin va menejer qo'yadi.", examples=[False])
    company_id: Optional[int] = Field(None, description="Kompaniya id (tenant).", examples=[17])
    branch_id: Optional[int] = Field(None, description="Filial id (GET /api/v1/branches/); bo'sh — butun kompaniya.", examples=[5])
    manager_id: Optional[int] = Field(None, description="Rahbar (MANAGER/SUPERVISOR) foydalanuvchi id.", examples=[12])
    user_1c_id: Optional[int] = Field(None, description="Xodimning 1C kodi (users.user_1c_id).", examples=[7])
    user_1c_login: Optional[str] = Field(None, description="1C HTTP-servisi logini (unikal), Basic auth uchun.", examples=["kassir1"])
    user_1c_password: Optional[str] = Field(None, description="1C HTTP-servisi paroli.", examples=["1cparol"])

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "username": "oqtepa_sotuvchi",
                    "password": "parol123",
                    "email": "oqtepa_sotuvchi@mxsoft.uz",
                    "first_name": "Akmal",
                    "last_name": "Karimov",
                    "phone_number": "+998901234567",
                    "user_type": "CASHIER",
                    "user_status": "ACTIVE",
                    "company_id": 17,
                    "branch_id": 5,
                    "manager_id": 12,
                    "user_1c_id": 7,
                    "user_1c_login": "kassir1",
                    "user_1c_password": "1cparol",
                }
            ]
        }
    )


class UserPartialUpdate(BaseModel):
    """Qisman yangilash (hozircha alohida endpointda ishlatilmaydi)."""

    username: Optional[str] = Field(None, description="Login (unikal).", examples=["oqtepa_sotuvchi"])
    password: Optional[str] = Field(None, description="Yangi parol (ochiq matn).", examples=["parol123"])
    email: Optional[str] = Field(None, description="Email (unikal).", examples=["oqtepa_sotuvchi@mxsoft.uz"])
    first_name: Optional[str] = Field(None, description="Ism.", examples=["Akmal"])
    last_name: Optional[str] = Field(None, description="Familiya.", examples=["Karimov"])
    phone_number: Optional[str] = Field(None, description="Telefon raqami.", examples=["+998901234567"])
    photo: Optional[str] = Field(None, description="Rasm URL. Bazada bunday ustun yo'q — saqlanmaydi.", examples=[None])
    user_type: Optional[UserType] = Field(None, description=f"Rol: {_USER_TYPES}.", examples=["CASHIER"])
    user_status: Optional[UserStatus] = Field(None, description=f"Holat: {_USER_STATUSES}.", examples=["ACTIVE"])
    company_id: Optional[int] = Field(None, description="Kompaniya id (tenant).", examples=[17])
    branch_id: Optional[int] = Field(None, description="Filial id (GET /api/v1/branches/).", examples=[5])
    manager_id: Optional[int] = Field(None, description="Rahbar (MANAGER/SUPERVISOR) foydalanuvchi id.", examples=[12])

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "username": "oqtepa_sotuvchi",
                    "password": "parol123",
                    "email": "oqtepa_sotuvchi@mxsoft.uz",
                    "first_name": "Akmal",
                    "last_name": "Karimov",
                    "phone_number": "+998901234567",
                    "user_type": "CASHIER",
                    "user_status": "ACTIVE",
                    "company_id": 17,
                    "branch_id": 5,
                    "manager_id": 12,
                }
            ]
        }
    )


class UserRead(BaseModel):
    """POST /api/v1/authentication/register javobi."""

    id: int = Field(description="Foydalanuvchi id.", examples=[193])
    username: str = Field(description="Login.", examples=["oqtepa_sotuvchi"])
    email: Optional[str] = Field(None, description="Email.", examples=["oqtepa_sotuvchi@mxsoft.uz"])
    user_type: UserType = Field(description=f"Rol: {_USER_TYPES}. Register orqali yaratilganda ADMIN.", examples=["ADMIN"])
    created_at: datetime = Field(description="Yaratilgan vaqt (server).", examples=["2026-09-09T12:30:00"])

    model_config = ConfigDict(from_attributes=True)


class ManagerRead(BaseModel):
    """Foydalanuvchi rahbari (manager_id) haqida qisqa ma'lumot."""

    id: int = Field(description="Rahbar foydalanuvchi id.", examples=[12])
    username: str = Field(description="Rahbar logini.", examples=["oqtepa_manager"])
    email: Optional[str] = Field(None, description="Email.", examples=["oqtepa_manager@mxsoft.uz"])
    first_name: Optional[str] = Field(None, description="Ism.", examples=["Bobur"])
    last_name: Optional[str] = Field(None, description="Familiya.", examples=["Rahimov"])
    phone_number: Optional[str] = Field(None, description="Telefon raqami.", examples=["+998901234567"])
    photo: Optional[str] = Field(None, description="Rasm URL (bazada saqlanmaydi, doim bo'sh).", examples=[None])
    user_type: UserType = Field(description=f"Rol: {_USER_TYPES}.", examples=["MANAGER"])
    company_rel: Optional[CompanyResponse] = Field(None, description="Rahbar kompaniyasi.")
    branch_rel: Optional[BranchResponse] = Field(None, description="Rahbar filiali.")
    created_at: datetime = Field(description="Yaratilgan vaqt.", examples=["2026-09-09T12:30:00"])
    model_config = ConfigDict(from_attributes=True)


class UserResponse(BaseModel):
    """GET /api/v1/authentication/profile va /api/v1/user-manager javoblari."""

    id: int = Field(description="Foydalanuvchi id.", examples=[193])
    username: str = Field(description="Login.", examples=["oqtepa_sotuvchi"])
    email: Optional[str] = Field(None, description="Email.", examples=["oqtepa_sotuvchi@mxsoft.uz"])
    first_name: Optional[str] = Field(None, description="Ism.", examples=["Akmal"])
    last_name: Optional[str] = Field(None, description="Familiya.", examples=["Karimov"])
    phone_number: Optional[str] = Field(None, description="Telefon raqami.", examples=["+998901234567"])
    photo: Optional[str] = Field(None, description="Rasm URL (bazada saqlanmaydi, doim bo'sh).", examples=[None])
    user_type: UserType = Field(description=f"Rol: {_USER_TYPES}.", examples=["CASHIER"])
    company_id: Optional[int] = Field(None, description="Kompaniya id (tenant).", examples=[17])
    branch_id: Optional[int] = Field(None, description="Filial id; bo'sh — butun kompaniya.", examples=[5])
    company_rel: Optional[CompanyResponse] = Field(None, description="Kompaniya ma'lumoti.")
    branch_rel: Optional[BranchResponse] = Field(None, description="Filial ma'lumoti.")
    manager: Optional["ManagerRead"] = Field(None, description="Rahbar (manager_id bo'yicha) qisqa ma'lumoti.")
    manager_id: Optional[int] = Field(None, description="Rahbar foydalanuvchi id.", examples=[12])
    user_1c_id: Optional[int] = Field(None, description="Xodimning 1C kodi.", examples=[7])
    user_1c_login: Optional[str] = Field(None, description="1C HTTP-servisi logini.", examples=["kassir1"])
    user_1c_password: Optional[str] = Field(None, description="1C HTTP-servisi paroli (ochiq).", examples=["1cparol"])
    created_at: datetime = Field(description="Yaratilgan vaqt.", examples=["2026-09-09T12:30:00"])
    user_status: Optional[UserStatus] = Field(None, description=f"Holat: {_USER_STATUSES}.", examples=["ACTIVE"])
    is_main_cashier: bool = Field(False, description="Asosiy kassir — qaytarish va chekni bekor qilish mumkin (kassir/sotuvchi uchun).", examples=[False])
    can_discount: bool = Field(False, description="Chegirma huquqi — kassir/sotuvchi kassada chegirma qila oladi. Sukut bo'yicha false.", examples=[False])
    can_sell: bool = Field(True, description="Sotish huquqi — false bo'lsa kassir/sotuvchi kassada sota olmaydi (mijozni biriktira oladi). Sukut bo'yicha true.", examples=[True])
    # App Store / Play Market (bitta sozlama) — yoqilgan bo'lsa kassada «Sozlamalar → To'liq kirish»
    # KO'RSATILMAYDI (egasining talabi 2026-12-09). Hozircha shu bitta cheklov.
    app_market: bool = Field(False, description="App Store / Play Market sozlamasi yoqilgan — kassada «To'liq kirish» ko'rsatilmaydi.", examples=[False])
    model_config = ConfigDict(from_attributes=True)

    @field_validator("app_market", mode="before")
    @classmethod
    def _app_market_never_none(cls, value):
        """Eski baza / kesh / transient obyektda `NULL` bo'lsa ham javob yiqilmasin."""
        return bool(value) if value is not None else False


class TokenResponse(BaseModel):
    """POST /api/v1/authentication/login-legacy javobi — JWT bo'lmagan token (access_tokens jadvali).
    Markaziy SUPERADMIN uchun legacy token yo'q."""

    id: int = Field(description="Token yozuvi id.", examples=[1021])
    access_token: str = Field(description="Tasodifiy token (86 belgi). Authorization: Bearer <token> yoki X-API-KEY sarlavhasida yuboriladi.", examples=["gT7v2Qm9xK1pL..."])
    expires_in: datetime = Field(description="Amal qilish muddati (yaratilgandan 30 kun).", examples=["2026-10-09T12:30:00"])
    user_id: int = Field(description="Token egasi — foydalanuvchi id.", examples=[193])
    created_at: datetime = Field(description="Token yaratilgan vaqt.", examples=["2026-09-09T12:30:00"])
    updated_at: Optional[datetime] = Field(None, description="Oxirgi yangilangan vaqt.", examples=["2026-09-09T12:30:00"])

    model_config = ConfigDict(from_attributes=True)


class SupervisorVerifyRequest(BaseModel):
    """POST /api/v1/authentication/verify-supervisor — kassa dasturidagi himoyalangan
    amallar (sozlamalar, kiosk, sotuv nuqtasi, launcher) uchun rahbar tasdig'i.
    Kassirning bearer tokeni bilan chaqiriladi; rahbar login/paroli tekshiriladi,
    TOKEN BERILMAYDI, sessiya almashmaydi — kassir o'z hisobida qoladi."""

    login: str = Field(description="Rahbar (MANAGER, ADMIN yoki SUPERADMIN) yoki asosiy kassir (`is_main_cashier`) logini yoki emaili.", examples=["manager1"])
    password: str = Field(description="Uning paroli.", examples=["parol123"])
    action: Optional[str] = Field(
        None, max_length=30,
        description="Qaysi amal uchun tasdiq: `return` (qaytarish), `shift_open`, `shift_close`, `x_report`, `z_report`, "
                    "`branch_report`, `settings`, `kiosk`, `station`, `launcher`. Berilsa grant shu amalga bog'lanadi va "
                    "BIR MARTALIK bo'ladi — ishlatilgach qayta ochmaydi, boshqa amalga yaramaydi. `return` ni asosiy "
                    "kassir, SUPERVISOR, MANAGER, ADMIN, CEO, SUPERADMIN tasdiqlaydi. Berilmasa — avvalgidek (eski kassalar).",
        examples=["return"])

    model_config = ConfigDict(json_schema_extra={"examples": [{"login": "manager1", "password": "parol123", "action": "return"}]})


class SupervisorVerifyResponse(BaseModel):
    """Tasdiq natijasi — faqat kim tasdiqlagani; token yo'q."""

    ok: bool = Field(True, description="Har doim true (rad etilsa 401/403 qaytadi).", examples=[True])
    user_id: int = Field(description="Tasdiqlagan rahbar id si.", examples=[7])
    username: str = Field(description="Rahbar logini.", examples=["manager1"])
    full_name: Optional[str] = Field(None, description="Ism-familiya (bo'lsa).", examples=["Alisher Valiyev"])
    user_type: str = Field(description="MANAGER | ADMIN | SUPERADMIN, asosiy kassir uchun uning o'z turi (masalan CASHIER).", examples=["MANAGER"])
    scope: str = Field("full", description="`full` — rahbar: hamma darvozalar (sozlamalar, kiosk, sotuv nuqtasi, smena, X/Z); `shift` — asosiy kassir: smena ochish/yopish, X/Z hisobot, qaytarish va — filial unga «Kiosk» bo'limini bergan bo'lsa — kiosk rejimi; `return` — supervayzer yoki CEO: faqat qaytarish.", examples=["full"])
    grant_token: str = Field(description="Qisqa muddatli (10 daqiqa) rahbar granti: rahbar huquqi talab qiladigan amalda (masalan Z hisobot) `X-Supervisor-Grant` sarlavhasida yuboriladi. Kirish tokeni EMAS.", examples=["eyJhbGciOi..."])
    grant_expires_in: int = Field(description="Grant amal qilish muddati, soniya.", examples=[600])
    action: Optional[str] = Field(None, description="Grant bog'langan amal (so'rovdagi `action`); null — eski uslubdagi grant.", examples=["return"])
    once: bool = Field(False, description="true — bir martalik: amal bajarilgach grant boshqa ishlamaydi.", examples=[True])


class LoginRequest(BaseModel):
    """POST /api/v1/authentication/login (JWT) va /login-legacy. Login/email bo'yicha kompaniya bazasi topiladi
    (markaziy SUPERADMIN → user_index → tenantlar). Bir IP dan daqiqasiga 30 urinish."""

    email: str = Field(description="Login yoki email — ikkalasi ham qabul qilinadi.", examples=["oqtepa_sotuvchi"])
    password: str = Field(description="Parol.", examples=["parol123"])
    device_id: str | None = Field(None, description="Qurilma identifikatori (hozircha serverda ishlatilmaydi).", examples=["a3f5c2e1-7b8d-4c9e-9f10-2d3e4f5a6b7c"])
    firebase_token: str | None = Field(None, description="FCM (push) tokeni; users.fcm_token ga saqlanadi, bildirishnomalar shu tokenga yuboriladi.", examples=["fcm_dK3x9...:APA91b..."])

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "email": "oqtepa_sotuvchi",
                    "password": "parol123",
                    "device_id": "a3f5c2e1-7b8d-4c9e-9f10-2d3e4f5a6b7c",
                    "firebase_token": "fcm_dK3x9...:APA91b...",
                }
            ]
        }
    )


class JwtTokenResponse(BaseModel):
    """JWT juftligi. Claimlar: sub (foydalanuvchi id), username, user_type, tid (kompaniya id)
    yoki sa=true (markaziy SUPERADMIN, tid yo'q — X-Tenant-Id bilan tanlaydi), type, exp."""

    access_token: str = Field(description="Access JWT (30 kun). Authorization: Bearer <token>.", examples=["eyJhbGciOi..."])
    refresh_token: str = Field(description="Refresh JWT (30 kun) — POST /api/v1/authentication/refresh-token uchun; tid saqlanadi.", examples=["eyJhbGciOi..."])

    model_config = ConfigDict(from_attributes=True)


class RefreshTokenRequest(BaseModel):
    """POST /api/v1/authentication/refresh-token: refresh token bo'yicha yangi access/refresh juftligi."""

    refresh_token: str = Field(description="Refresh JWT (login javobidagi refresh_token). Muddati o'tgan yoki type=refresh bo'lmasa 401.", examples=["eyJhbGciOi..."])

    model_config = ConfigDict(json_schema_extra={"examples": [{"refresh_token": "eyJhbGciOi..."}]})
