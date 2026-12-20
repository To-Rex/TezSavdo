from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from apps.user.di import get_current_user
from apps.user.models import User, UserType
from config.database import get_async_session

COOKIE_NAME = "retail_admin_token"

ALLOWED_ROLES = (UserType.SUPERADMIN, UserType.ADMIN, UserType.MANAGER)

# Yozish (yaratish/tahrirlash) huquqi — MANAGER faqat ko'radi
WRITE_ROLES = (UserType.SUPERADMIN, UserType.ADMIN)


def can_write(user: User) -> bool:
    return user.user_type in WRITE_ROLES


def is_superadmin(user: User) -> bool:
    return user.user_type == UserType.SUPERADMIN


class AdminLoginRequired(Exception):
    """Cookie yo'q/yaroqsiz — login sahifasiga yo'naltiriladi (app.py handler)."""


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
    return user
