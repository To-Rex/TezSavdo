"""Retail admin: kim kiradi, qaysi bo'limni ko'radi, qayerda yozadi.

Har qanday rol kiradi; ko'radigan bo'limlari va yozish huquqi rolga bog'liq (ROLE_ACCESS):
  "rw" — bo'limni ko'radi va o'zgartiradi (yaratish/tahrirlash/o'chirish),
  "ro" — faqat ko'radi (POST'lar `can_write` bilan rad etiladi),
  yo'q — bo'lim navigatsiyada ko'rinmaydi, manzil orqali kirilsa bosh sahifaga qaytariladi.
SUPERADMIN — hamma bo'limda "rw"; ADMIN — "Superadminlar"dan tashqari hamma bo'limda "rw";
MANAGER — "Superadminlar"dan tashqari hamma bo'limda "ro" (avvalgidek).
`get_admin_user` so'rov manzilidan bo'limni aniqlab (`section_of`) ruxsatni tekshiradi va joriy bo'limni
context'ga qo'yadi, shuning uchun mavjud `can_write(user)` chaqiruvlari o'zgarmasdan bo'limga qarab ishlaydi.
"""
from __future__ import annotations

from contextvars import ContextVar

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from apps.user.di import get_current_user
from apps.user.models import User, UserType
from config.database import get_async_session

COOKIE_NAME = "retail_admin_token"

# Bo'limlar — manzilning birinchi bo'lagi (`/retail-admin/<bo'lim>/...`) va nomi (navigatsiya tartibida)
SECTIONS: dict[str, str] = {
    "home": "Bosh sahifa",
    "products": "Tovarlar", "catalog": "Kategoriya · Brend", "promotions": "Aksiyalar",
    "banners": "Bannerlar",   # mijoz ilovasidagi «Nima yangiliklar?» kartalari
    "cashback": "Kashbek",
    "sales": "Sotuvlar", "returns": "Qaytarishlar", "cart-removals": "Savatdan o'chirilganlar", "customers": "Mijozlar",
    "customer-payments": "Mijoz to'lovlari",   # mijoz balansi harakatlari (qarz to'lovlari) ro'yxati — faqat o'qish
    "debt-due": "Qarz muddatlari",   # ochiq qarzlar qaytarish sanasi bilan (muddati o'tgan / bugun / yaqin), muddatni o'zgartirish
    "customer-orders": "Mobil buyurtmalar", "customer-accounts": "Mijoz hisoblari",
    "delivery-reports": "Fotohisobotlar",   # kuryer (Telegram bot) yetkazgan buyurtmalarning fotohisobotlari — faqat o'qish
    "warehouses": "Omborlar", "analysis": "Qoldiq analizi", "cashboxes": "Kassalar", "stations": "Sotuv nuqtalari",
    "currency": "Valyuta kurslari",   # valyutada savdo: kurslar (1C / qo'lda), filialda yoqish, valyuta kassalari
    "kitchen": "Oshxona",   # oshxona (KITCHEN): xonalar/stollar, buyurtmalar, bronlar, bo'limlar, kun, davomat, chop — faqat oshxona kompaniyasida ko'rinadi
    "fitness": "Fitnes zal",   # fitnes (FITNESS): a'zolar, abonement, check-in, kassa/smena, ilovadan so'rovlar, jadval, maosh — faqat fitnes kompaniyasida ko'rinadi
    "companies": "Kompaniyalar", "branches": "Filiallar", "users": "Xodimlar",
    "superadmins": "Superadminlar", "api-keys": "API kalitlar",
    "sync": "1C Sinxronizatsiya", "marking": "Markirovka", "fiscal": "Fiskal cheklar",
    "sessions": "Ish sessiyalari", "devices": "Qurilmalar", "api-logs": "API loglari", "system": "Tizim holati",
    "notifications": "Bildirishnomalar", "telegram": "Telegram bot (kuryer)",
    "customer-bot": "Telegram bot (mijoz)",   # mijozlar uchun do'kon boti: raqam ulashib kirish, do'kon ilovasi, xabarlar
    "customer-app": "Alohida mobil ilova",    # kompaniyaning o'z nomi bilan chiqadigan mijoz ilovasi: kalit, sozlama, ilovadagi mijozlar
    "sms": "SMS shlyuzi", "apps": "Mobil ilovalar", "desktop-updates": "Dastur yangilanishlari",
    "ai": "MX Agent", "api-docs": "API hujjatlari",
    # MXManager (etiketka/tarozi dasturi) — do'kondagi qurilmalarni masofadan boshqarish
    "mxmanager": "MX Manager",
}
# Bo'lim nomiga kirmaydigan manzillar → qaysi bo'limga tegishli
SECTION_ALIASES: dict[str, str] = {
    "": "home", "diagnostics.json": "system", "mxik": "products", "shift-reports": "sales",
    "security-keys": "system", "login": "public", "logout": "public",
    # Alohida «Kompaniya tanlash» sahifasi yo'q; kompaniyaga o'tish / yaratish / dialog ro'yxatlari manzillari
    # (`/tenants/{id}/switch`, `/tenants/create`, `/tenants/{id}/options.json`) — «Kompaniyalar» bo'limi
    "tenants": "companies",
    # Integratsiya jurnali (kompaniyaning 1C so'rovlari) — «API hujjatlari» bo'limi (apps/retail_admin/integration_pages.py)
    "integration": "api-docs",
    # Magazin veb-kassasi (apps/retail_admin/webpos_pages.py) — bosh sahifa huquqi bilan; asl huquq kassa API sida
    "kassa": "home",
    # Ovozli boshqaruv API (`apps/voice_control`) — har bir panel foydalanuvchisiga ochiq
    "voice": "home",
    # «Profil va passkey» (apps/retail_admin/passkey_pages.py) — HAR ROLGA ochiq: bosh sahifa bo'limi kabi (u hech
    # qachon yopilmaydi). Har kim faqat O'Z passkey'ini boshqaradi — ruxsat yo'llarning o'zida (egasi tekshiriladi).
    "profile": "home", "passkey": "home",
    # «Kassa xatolari» (apps/retail_admin/till_log_pages.py) — «API loglari» huquqi bilan; sahifaning o'zi faqat SUPERADMIN ga
    "till-logs": "api-logs",
}
PUBLIC = "public"


def _all(mode: str) -> dict[str, str]:
    return {s: mode for s in SECTIONS}


def _grant(ro=(), rw=()) -> dict[str, str]:
    out = {"home": "ro"}
    out.update({s: "ro" for s in ro})
    out.update({s: "rw" for s in rw})
    return out


_STAFF_RO = ("products", "catalog", "promotions", "cashback", "sales", "returns", "customers",
             "customer-orders", "notifications")

# Rol → bo'lim → huquq. Ro'yxatda yo'q bo'lim ko'rinmaydi.
ROLE_ACCESS: dict[str, dict[str, str]] = {
    "SUPERADMIN": _all("rw"),
    "ADMIN": _all("rw"),
    "MANAGER": _all("ro"),
    "CEO": _all("ro"),
    "SUPERVISOR": _grant(ro=_STAFF_RO + ("warehouses", "analysis", "cashboxes", "stations", "kitchen", "branches", "users",
                                         "sessions", "devices", "fiscal", "marking", "cart-removals")),
    "FINANCIST": _grant(ro=_STAFF_RO + ("cashboxes", "stations", "kitchen", "fiscal", "sessions", "branches", "cart-removals")),
    "CASHIER": _grant(ro=_STAFF_RO + ("cashboxes", "stations", "kitchen", "fiscal", "marking", "sessions")),
    # Omborchi aksiyalarni to'liq boshqaradi (yaratish, tahrirlash, to'xtatish/yoqish) — rahbarlar kabi;
    # tovar va katalog unga avvalgidek faqat ko'rish (MXIK bundan mustasno — can_edit_mxik).
    "WAREHOUSE": _grant(ro=("products", "catalog", "sync", "marking", "sessions", "notifications",
                            "devices", "branches"),
                        # MX Manager — omborchining ish quroli: etiketka shablonlari va AI shu yerda
                        rw=("warehouses", "analysis", "promotions", "banners", "mxmanager")),
    "SALESMAN": _grant(ro=("products", "catalog", "promotions", "sales", "returns", "notifications"), rw=("customers",)),
    "MARKETING": _grant(ro=("products", "catalog", "customers", "sales", "returns", "apps"), rw=("promotions", "banners", "notifications")),
    "HR": _grant(ro=("users", "branches", "sessions", "devices"), rw=("notifications",)),
    "MERCHANDISER": _grant(ro=("products", "catalog", "promotions", "warehouses", "analysis", "notifications")),
    "AGENT": _grant(ro=("products", "catalog", "promotions", "customers", "notifications")),
    "VENDOR_AGENT": _grant(ro=("products", "catalog", "promotions", "customers", "notifications")),
    "EXTERNAL_SELLER": _grant(ro=("products", "catalog", "promotions", "customers", "notifications")),
    "DEALER": _grant(ro=("products", "catalog", "promotions", "customers", "notifications")),
    "DELIVERER": _grant(ro=("products", "customers", "notifications")),
    "FACTORY": _grant(ro=("products", "catalog", "notifications")),
    "CLIENT": _grant(ro=("products", "notifications")),
    "USER": _grant(ro=("products", "notifications")),
}
# Superadminlar bo'limi faqat SUPERADMIN uchun: boshqa rollar va default xaritadan olib tashlanadi.
# «Mijoz hisoblari» — global (markaziy) ma'lumot: faqat SUPERADMIN.
# Alohida ro'yxat sahifasi yo'q: global hisob «Mijozlar» sahifasida mijoz
# qatoriga bog'langan holda boshqariladi; batafsil kartasi
# /retail-admin/customer-accounts/<id>.
# «API kalitlar» — xavfsiz (kompaniya kirish kalitlari): faqat SUPERADMIN va ADMIN.
for _role, _sections in ROLE_ACCESS.items():
    if _role != "SUPERADMIN":
        _sections.pop("superadmins", None)
        _sections.pop("customer-accounts", None)
    if _role not in ("SUPERADMIN", "ADMIN"):
        _sections.pop("api-keys", None)
DEFAULT_ACCESS = _grant()  # modelga yangi rol qo'shilsa: faqat bosh sahifa, ko'rish
DEFAULT_ACCESS.pop("superadmins", None)
DEFAULT_ACCESS.pop("customer-accounts", None)
DEFAULT_ACCESS.pop("api-keys", None)
# Kashbek qoidalarini rahbariyat boshqaradi (qo'shish/o'zgartirish/o'chirish).
# Kassir va boshqa xodimlar — faqat ko'rish (yuqoridagi _STAFF_RO orqali).
for _role in ("MANAGER", "CEO", "SUPERVISOR", "FINANCIST"):
    ROLE_ACCESS[_role]["cashback"] = "rw"
# Oshxona: xona va stollarni menejer ham tuzadi (API bilan bir xil — MANAGER yozadi).
ROLE_ACCESS["MANAGER"]["kitchen"] = "rw"
# «Mijoz turi» (INDIVIDUAL/CORPORATE) — egasining qarori: SUPERADMIN, ADMIN, MANAGER va SUPERVISOR
# o'zgartira oladi (`apps/retail_admin/customer_kind.py`). Bu huquq mijoz kartochkasidagi «Turi» formasini
# ochadi; global hisobning ROLI/holati baribir faqat SUPERADMIN da qoladi. MANAGER'ga shu sabab `customers`
# yozish huquqi ham beriladi (mijoz kartochkasida amal qilishi uchun).
ROLE_ACCESS["MANAGER"]["customers"] = "rw"
# Fitnes zal (FITNESS): bo'lim faqat fitnes kompaniyasida ko'rinadi (sahifa darvozasi 404 beradi — magazin/oshxona
# bu bo'limni ko'rmaydi). Menejer ham yozadi (xona/stol kabi); kassir — check-in va kassa uchun ko'rish.
ROLE_ACCESS["MANAGER"]["fitness"] = "rw"
for _role in ("CEO", "SUPERVISOR", "FINANCIST", "CASHIER"):
    ROLE_ACCESS[_role]["fitness"] = "ro"
# Telegram kuryer boti: menejer ham boshqaradi (kod berish, ishga tushirish); boshqa rollarga ko'rinmaydi.
ROLE_ACCESS["MANAGER"]["telegram"] = "rw"
# Telegram mijoz boti — kuryer boti bilan bir xil: menejer ham boshqaradi; boshqa rollarga ko'rinmaydi.
ROLE_ACCESS["MANAGER"]["customer-bot"] = "rw"
# Alohida mobil ilova — mijoz boti bilan bir xil: menejer ham boshqaradi (yoqish, sozlamalar). Kalitni almashtirish
# sahifaning o'zida faqat ADMIN / SUPERADMIN ga (chiqarilgan ilovalar ishlamay qoladi).
ROLE_ACCESS["MANAGER"]["customer-app"] = "rw"
# SMS shlyuzi (Xabarchi): menejer yuborilgan SMS'lar jurnalini ko'radi (mijozlarga ketgan tasdiqlash kodlari bilan),
# lekin sahifada boshqa hech narsa qila olmaydi — kalit, yoqish / o'chirish, sozlamalar, sinov SMS faqat ADMIN va
# SUPERADMIN da (egasining qarori, 2026-11-15; ilgari menejer ham boshqarardi).
ROLE_ACCESS["MANAGER"]["sms"] = "ro"
# Supervayzer SMS jurnalini (mijozlarga ketgan tasdiqlash kodlari bilan) ko'radi — faqat o'qish, sozlamalarga tegmaydi.
ROLE_ACCESS["SUPERVISOR"]["sms"] = "ro"
# «Mijoz to'lovlari» — faqat o'qish sahifasi: mijozlarni ko'ra oladigan har bir rol ko'radi
# (SUPERADMIN/ADMIN `_all` orqali allaqachon oladi).
for _role, _sections in ROLE_ACCESS.items():
    if "customers" in _sections:
        _sections.setdefault("customer-payments", "ro")
# «Qarz muddatlari» — mijozlar bilan bir xil huquq: mijozlarni ko'radigan rol ko'radi, mijozlarni boshqaradigan rol
# (ADMIN, sotuvchi) muddatni o'zgartiradi; «muddat majburiy» sozlamasi — faqat ADMIN/SUPERADMIN (sahifaning o'zida).
for _role, _sections in ROLE_ACCESS.items():
    if "customers" in _sections:
        _sections.setdefault("debt-due", _sections["customers"])
# «Fotohisobotlar» — faqat o'qish: mobil buyurtmalarni ko'ra oladigan har bir rol + omborchi (WAREHOUSE).
# Doira (kompaniya, filial) sahifaning o'zida — `telegram_courier.photos.scope_orders`.
for _role, _sections in ROLE_ACCESS.items():
    if "customer-orders" in _sections or _role == "WAREHOUSE":
        _sections.setdefault("delivery-reports", "ro")
# Ofitsiant va oshpaz (oshxona v2 rollari) — asosiy ish joyi telefon ilovasi; admin panelda faqat oshxona bo'limini ko'radi.
ROLE_ACCESS["WAITER"] = _grant(ro=("kitchen",))
ROLE_ACCESS["COOK"] = _grant(ro=("kitchen",))
# Yig'uvchi (magazin): ish joyi kassa ilovasi (Android); admin panelda mobil buyurtmalarni faqat ko'radi.
ROLE_ACCESS["PICKER"] = _grant(ro=("customer-orders",))
# Integrator (1C dasturchisi): API hujjatlari va 1C sinxron jurnali — faqat ko'rish; MX Agent (pastda hamma rolga).
ROLE_ACCESS["INTEGRATOR"] = _grant(ro=("api-docs", "sync"))

# MX Agent (AI chat) — har rolga (shu sababli hamma rollar e'lon qilingandan keyin): yordamchi O'SHA ROLNING
# ruxsatlari doirasida ishlaydi (apps/ai_chat/scope.py) — o'qiydigani rol ko'ra oladigan bo'limlar, o'zgartiradigani
# rol o'zgartira oladigan bo'limlar (har o'zgartirish foydalanuvchi tasdig'i bilan). Faqat ko'radigan rolda
# o'zgartiradigan bo'lim yo'q — yordamchi ham hech narsani o'zgartira olmaydi. Foydalanuvchiga «ai» bo'limi
# «faqat ko'rish» qilib cheklansa (Xodimlar → panel cheklovi) — yordamchi shu odamda faqat o'qiydi.
for _role, _sections in ROLE_ACCESS.items():
    _sections["ai"] = "rw"

# Foydalanuvchi uchun cheklash (`users.admin_sections`): bo'lim → "ro" (faqat ko'rish) yoki "off" (yopiq).
# Faqat pasaytiradi — rol bermagan bo'limni ochmaydi; bosh sahifa yopilmaydi. Faqat admin panel uchun.
# `"on"` — kompaniya turi yopgan bo'limni SHU foydalanuvchi uchun ochish (masalan fitnesda «Aksiyalar»;
# egasining qarori 2026-12-02: fitnesda standart yopiq, lekin qo'lda ochish saqlanadi). Rol bermagan
# bo'limni `"on"` ham ochmaydi — faqat tur yopganini qaytaradi.
OVERRIDE_MODES = ("ro", "off", "on")


# Kassir / sotuvchi — FAQAT o'z kassasi (egasining talabi 2026-12-08): admin panelning boshqa sahifalariga
# o'ta olmaydi (manzil orqali ham). Har faoliyat turida kassir bilan birga ishlaydigan bo'limlar qoladi.
# Kassa sahifasining o'zi `home` ichida (`/retail-admin/kassa`, `/profile`, `/passkey` — shu bo'lim).
TILL_ONLY_ROLES: frozenset[str] = frozenset({"CASHIER", "SALESMAN"})
#: Faoliyat turi → kassirga QOLADIGAN bo'limlar (boshqasi yopiladi; huquq — `ROLE_ACCESS`dagidek, rw/ro o'zgarmaydi)
TILL_SECTIONS: dict[str, frozenset[str]] = {
    "RETAIL": frozenset({"home"}),                 # veb-kassa + profil/passkey
    "FITNESS": frozenset({"home", "fitness"}),     # check-in, a'zolar, smena, POS
    "KITCHEN": frozenset({"home", "kitchen"}),     # stollar, buyurtmalar
    "CLOTHING": frozenset({"home"}),               # kiyim-kechak — RETAIL kabi (veb-kassa)
    "NASIYASAVDA": frozenset({"home"}),            # nasiya savdo — do'kon kassasi (RETAIL kabi)
}
#: Faoliyat turi → kassirning kirish sahifasi. Fitnesda kassa (POS) kassir uchun faqat ko'rish (sotish
#: menejerdan yuqorida — `ROLE_ACCESS`), shu sabab modulning bosh sahifasi: u yerdan check-in, bir martalik
#: mijozlar va smena bir bosishda ochiladi.
TILL_HOME: dict[str, str] = {
    "RETAIL": "/retail-admin/kassa",
    "FITNESS": "/retail-admin/fitness",
    "KITCHEN": "/retail-admin/kitchen",
    "CLOTHING": "/retail-admin/kassa",              # kiyim-kechak — RETAIL kabi
    "NASIYASAVDA": "/retail-admin/kassa",           # nasiya savdo — RETAIL kabi
}


def tenant_business(tenant_id: int | None = None) -> str | None:
    """Joriy (yoki berilgan) kompaniya faoliyat turi; keshda yo'q bo'lsa — `None`.

    `_business_hidden` bilan bir xil manba (markaziy kesh) — baza so'ralmaydi. `None` ni chaqiruvchilar
    o'zi hal qiladi: `_till_access`/`till_home_for` uni ENG TOR holat (RETAIL) deb oladi — kassir hech qachon
    to'siqsiz qolmasin."""
    try:
        from config import tenancy
        from apps.company.business import normalize

        tid = tenancy.current_tenant_id() if tenant_id is None else tenant_id
        tenant = tenancy.cached_tenants().get(tid) if tid else None
        if tenant is None:
            return None
        return normalize(getattr(tenant, "business_type", None))
    except Exception:  # noqa: BLE001 — kesh/tanilmagan tur: qulf qo'llanmaydi
        return None


def _till_access(base: dict[str, str]) -> dict[str, str]:
    """Kassir uchun bo'limlarni faoliyat turi bo'yicha qisqartiradi (huquq saqlanadi: ro/rw o'zgarmaydi).

    Tur noma'lum bo'lsa — ENG TOR to'plam (RETAIL): notanish holatda ham kassir boshqa sahifalarga o'tmaydi."""
    allow = TILL_SECTIONS.get(tenant_business() or "RETAIL", TILL_SECTIONS["RETAIL"])
    return {sec: mode for sec, mode in base.items() if sec in allow}


def till_home_for(user: User, tenant_id: int | None = None) -> str | None:
    """Kassir/sotuvchining kirish sahifasi (`/retail-admin/kassa` …); boshqa rollar — `None`."""
    if role_value(user) not in TILL_ONLY_ROLES:
        return None
    btype = tenant_business(tenant_id) or "RETAIL"
    return TILL_HOME.get(btype, TILL_HOME["RETAIL"])


def role_access(role: str) -> dict[str, str]:
    """Rolning o'z xaritasi (cheklashlarsiz) — ruxsat muharriri uchun."""
    return dict(ROLE_ACCESS.get(role, DEFAULT_ACCESS))


def apply_overrides(base: dict[str, str], overrides, hidden: frozenset[str] = frozenset()) -> dict[str, str]:
    """Rol xaritasiga tuzatishlar: `off` — bo'lim yo'q; `ro` — faqat ko'rish; `on` — kompaniya turi
    yopgan bo'limni qaytarish (faqat rol bergan bo'lsa). `hidden` bo'sh bo'lsa xatti-harakat avvalgidek."""
    overrides = overrides if isinstance(overrides, dict) else {}
    out: dict[str, str] = {}
    for sec, mode in base.items():
        o = overrides.get(sec)
        if sec == "home" or o not in OVERRIDE_MODES:
            if sec in hidden:
                continue          # kompaniya turi yopgan — foydalanuvchi ochirmagan
            out[sec] = mode
        elif o == "ro":
            out[sec] = "ro"
        elif o == "on":
            out[sec] = mode       # tur yopgan bo'lsa ham — shu foydalanuvchiga qaytariladi
        # "off": the section is gone
    return out


def clean_overrides(raw) -> dict[str, str] | None:
    """Formadan kelganini saqlash ko'rinishiga keltiradi: faqat ma'lum bo'limlar, faqat ro/off; bo'sh — None."""
    if not isinstance(raw, dict):
        return None
    out = {sec: mode for sec, mode in raw.items() if sec in SECTIONS and sec != "home" and mode in OVERRIDE_MODES}
    return out or None

# Hamma rol kiradi (bo'limlari ROLE_ACCESS bo'yicha); to'liq yozish huquqi — SUPERADMIN va ADMIN
ALLOWED_ROLES = tuple(UserType)
WRITE_ROLES = (UserType.SUPERADMIN, UserType.ADMIN)

_current_section: ContextVar[str | None] = ContextVar("retail_admin_section", default=None)


def role_value(user: User) -> str:
    return str(getattr(user.user_type, "value", user.user_type) or "")


def _business_hidden() -> frozenset[str]:
    """Joriy kompaniya turida standart yopiq bo'limlar (`apps/company/business.py`).

    Magazin va oshxonada bo'sh to'plam — xatti-harakat o'zgarmaydi. Fitnes zaldagina ba'zi bo'limlar
    standart yopiq; foydalanuvchi sahifasida `on` bilan qo'lda ochiladi. Baza so'ralmaydi — tenant
    markaziy keshdan olinadi; xatosi bo'lsa hech narsa yashirilmaydi.
    """
    try:
        from config import tenancy
        from apps.company.business import hidden_sections

        tid = tenancy.current_tenant_id()
        tenant = tenancy.cached_tenants().get(tid) if tid else None
        return frozenset(hidden_sections(tenant))
    except Exception:  # noqa: BLE001 — kesh yo'q/tanilmagan tur: avvalgidek hamma ochiq
        return frozenset()


def access_of(user: User) -> dict[str, str]:
    """Rolning xaritasi, kompaniya turi va foydalanuvchining cheklashlari bilan (SUPERADMIN cheklanmaydi)."""
    role = role_value(user)
    base = ROLE_ACCESS.get(role, DEFAULT_ACCESS)
    if role == "SUPERADMIN":
        return _superadmin_access(user, dict(base))
    access = apply_overrides(base, getattr(user, "admin_sections", None), hidden=_business_hidden())
    if role in TILL_ONLY_ROLES:
        # Kassir/sotuvchi — faqat o'z kassasi (egasining talabi 2026-12-08). Qulf eng oxirida: na rol, na
        # `admin_sections` boshqa bo'limni ochib bera olmaydi (`on` ham faqat tur yopganini qaytaradi).
        access = _till_access(access)
    return access


def _superadmin_access(user: User, base: dict[str, str]) -> dict[str, str]:
    """Markaziy superadmin — egasi (asosiy superadmin) bergan cheklovlar bilan (`apps/superadmin/policy.py`, 2026-12-04).

    Egasi va tenant bazasidagi superadmin — avvalgidek hammasi ochiq. Boshqa markaziy superadmin: bo'lim
    cheklovlari (`off` / `ro`), MX Agent o'chiq bo'lsa `ai` bo'limi yo'q, AI orqali tahrirlash o'chiq bo'lsa `ai` —
    faqat ko'rish (yordamchi yozmaydi: `ai_chat.scope.Scope.can_act`)."""
    from apps.superadmin import policy

    if not policy.is_central_superadmin(user) or policy.is_owner(user):
        return base
    out = apply_overrides(base, policy.section_overrides(user))
    out["home"] = base.get("home", "rw")
    if not policy.may(user, "ai"):
        out.pop("ai", None)
    elif "ai" in out and not policy.may(user, "ai_write"):
        out["ai"] = "ro"
    return out


def allowed_sections(user: User) -> set[str]:
    return set(access_of(user))


def section_of(path: str) -> str:
    """`/retail-admin/products/12/edit` → products; `/retail-admin/` → home; login/logout → public."""
    p = (path or "").split("?", 1)[0]
    if p.startswith("/retail-admin"):
        p = p[len("/retail-admin"):]
    first = p.strip("/").split("/", 1)[0]
    if first in SECTION_ALIASES:
        return SECTION_ALIASES[first]
    return first if first in SECTIONS else first or "home"


def current_section() -> str | None:
    return _current_section.get()


def can_view(user: User, section: str) -> bool:
    return section == PUBLIC or section in access_of(user)


def can_write(user: User, section: str | None = None) -> bool:
    """Joriy (yoki berilgan) bo'limda yozish huquqi. So'rov context'idan tashqarida (testlar, skriptlar)
    avvalgi qoida: SUPERADMIN va ADMIN yozadi."""
    sec = section if section is not None else _current_section.get()
    if sec is None or sec == PUBLIC:
        return user.user_type in WRITE_ROLES
    return access_of(user).get(sec) == "rw"


# IKPU (MXIK) kodi — omborchi ham yozadi: tovar sahifasida faqat MXIK va fiskal o'ram kodi, Tasnif'dan
# to'ldirish; tovarning qolgan maydonlari unga avvalgidek faqat ko'rish.
MXIK_EDIT_ROLES = ("WAREHOUSE",)


def can_edit_mxik(user: User) -> bool:
    """Tovarning IKPU (MXIK) va o'ram kodini yozish huquqi: tovarlar bo'limida yozuvchilar, va omborchi —
    bo'lim unga yopilmagan (`admin_sections` → off) bo'lsa."""
    if can_write(user, "products"):
        return True
    return role_value(user) in MXIK_EDIT_ROLES and access_of(user).get("products") is not None


def is_superadmin(user: User) -> bool:
    return user.user_type == UserType.SUPERADMIN


class AdminLoginRequired(Exception):
    """Cookie yo'q/yaroqsiz — login sahifasiga yo'naltiriladi (app.py handler)."""


class AdminForbidden(Exception):
    """Rolga ochilmagan bo'lim — bosh sahifaga xabar bilan qaytariladi (app.py handler)."""

    def __init__(self, section: str, till: str | None = None):
        super().__init__(section)
        self.section = section
        #: Kassir/sotuvchi uchun qayish manzili (faqat o'z kassasi) — `get_admin_user` to'ldiradi
        self.till = till


async def get_admin_user(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
) -> User:
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise AdminLoginRequired()
    try:
        user = await get_current_user(token, session)
    except Exception:
        raise AdminLoginRequired()
    if user.user_type not in ALLOWED_ROLES:
        raise AdminLoginRequired()
    section = section_of(request.url.path)
    _current_section.set(section)
    if not can_view(user, section):
        # kassir/sotuvchi — o'z kassasiga (bu sahifalar unga umuman ochilmagan)
        raise AdminForbidden(section, till=till_home_for(user))
    return user
