"""Bo'sh o'rnatishni ishlaydigan holatga keltiradi: markaziy bazada superadmin ham, kompaniya ham
bo'lmasa tizimga kirib bo'lmaydi (superadmin'ni faqat superadmin qo'shadi, panel esa kompaniyasiz
ochilmaydi). `config.database.create_all_tables` chaqiradi — startup va /setup yo'llari shu yerdan o'tadi.

Env: DEFAULT_ADMIN_USERNAME (standart `admin`), DEFAULT_ADMIN_PASSWORD (berilmasa tasodifiy parol logga
bir marta chiqadi), DEFAULT_ADMIN_EMAIL, DEFAULT_COMPANY_NAME; kompaniya id si — DEFAULT_TENANT_ID."""
import os
import secrets

from sqlalchemy import func, select

from config import tenancy
from config.security import get_password_hash


async def _ensure_superadmin() -> None:
    """`control_users` butunlay bo'sh bo'lsagina."""
    async with tenancy.control_session() as session:
        if await session.scalar(select(func.count()).select_from(tenancy.ControlUser)):
            return
        username = os.getenv("DEFAULT_ADMIN_USERNAME") or "admin"
        env_password = os.getenv("DEFAULT_ADMIN_PASSWORD")
        # Repo ochiq: qattiq yozilgan parol bo'lmasin — env berilmasa tasodifiy parol
        password = env_password or secrets.token_urlsafe(12)
        session.add(tenancy.ControlUser(
            username=username,
            email=os.getenv("DEFAULT_ADMIN_EMAIL") or None,
            password=get_password_hash(password),
            user_status="ACTIVE",
            is_owner=True,  # birinchi superadmin — egasi (`tenancy._ensure_owner` qoidasi)
        ))
        await session.commit()
    shown = "DEFAULT_ADMIN_PASSWORD dagi qiymat" if env_password else password
    print(f"[+] Markaziy baza bo'sh edi — default SUPERADMIN yaratildi: login={username} parol={shown}")


async def ensure_first_run(tenants: list, scale_indexes=None) -> list:
    """Tenantlar ro'yxatini qaytaradi (yaratilgan bo'lsa — yangisi bilan). Xato ilovani to'xtatmaydi."""
    try:
        await _ensure_superadmin()
        if not tenants:
            tenant = await tenancy.create_tenant(
                os.getenv("DEFAULT_COMPANY_NAME") or "Asosiy kompaniya",
                tenant_id=tenancy.DEFAULT_TENANT_ID, scale_indexes=scale_indexes)
            print(f"[+] Kompaniya yo'q edi — «{tenant.name}» yaratildi (id={tenant.id}, baza {tenant.db_name})")
            tenants = [tenant]
    except Exception as e:  # noqa: BLE001 — startup'ni to'xtatmasin
        print(f"[!] Birinchi ishga tushirish ma'lumotlari yaratilmadi: {e}")
    return tenants
