"""Bo'sh bazada birinchi SUPERADMIN'ni yaratadi — usiz tizimga hech kim kira olmaydi
(kompaniya, filial va qolgan foydalanuvchilarni shu hisob admin paneldan yaratadi)."""
import os
import secrets

from sqlalchemy import func, select

import config.database as db
from apps.user.models import User, UserStatus, UserType
from config.security import get_password_hash


async def ensure_default_superadmin() -> None:
    """`users` jadvali butunlay bo'sh bo'lsagina ishlaydi; xato ilovani to'xtatmaydi."""
    try:
        # db.async_session_maker /setup orqali qayta quriladi — har safar moduldan olinadi
        async with db.async_session_maker() as session:
            if await session.scalar(select(func.count()).select_from(User)):
                return
            username = os.getenv("DEFAULT_ADMIN_USERNAME") or "admin"
            env_password = os.getenv("DEFAULT_ADMIN_PASSWORD")
            # Repo ochiq: qattiq yozilgan parol bo'lmasin — env berilmasa tasodifiy parol
            password = env_password or secrets.token_urlsafe(12)
            session.add(User(
                username=username,
                email=os.getenv("DEFAULT_ADMIN_EMAIL") or f"{username}@localhost",
                password=get_password_hash(password),
                user_type=UserType.SUPERADMIN,
                user_status=UserStatus.ACTIVE,
            ))
            await session.commit()
        shown = "DEFAULT_ADMIN_PASSWORD dagi qiymat" if env_password else password
        print(f"[+] Baza bo'sh edi — default SUPERADMIN yaratildi: login={username} parol={shown}")
    except Exception as e:
        print(f"[!] Default SUPERADMIN yaratilmadi: {e}")
