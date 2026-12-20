from typing import Optional, List
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select, delete

from config import tenancy
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from starlette import status

from apps.user.models import User, UserType, UserStatus
from apps.user.authentication import invalidate_user_caches
from apps.user.di import get_current_user_by_token
from apps.user.schemas import (
    UserCreate,
    UserUpdate,
    UserResponse,
)
from apps.activity.services.activity_service import ActivityService
from config.database import get_async_session
from config.security import get_password_hash, get_password_hash_async, verify_password_async

router = APIRouter(
    prefix="/user-manager",
    tags=["User Manager"],
)


_ELEVATED = {UserType.ADMIN, UserType.MANAGER, UserType.SUPERADMIN, UserType.CEO}

# What a non-elevated account may change about ITSELF (the till's profile
# editor): the personal fields. Everything else — role, status, branch,
# company, the main-cashier / discount flags, the 1C mapping — is the
# admin's or the manager's to grant, never one's own.
SELF_EDITABLE_FIELDS = frozenset({"password", "current_password", "email", "first_name", "last_name", "phone_number", "photo"})
MIN_PASSWORD_LENGTH = 6


def require_manager_may_touch(current_user: User, target: User) -> None:
    """A MANAGER manages the staff below them (cashiers, sellers, storekeepers …) — not admins, CEOs or
    other managers, and not by promoting anyone to those roles. Admin / SUPERADMIN / CEO are unchanged."""
    if current_user.user_type != UserType.MANAGER or current_user.id == target.id:
        return
    if target.user_type in _ELEVATED:
        raise HTTPException(status_code=403, detail="Manager cannot manage admins, CEOs or other managers")


def require_admin_or_manager(current_user: User) -> None:
    """Require ADMIN, MANAGER, SUPERADMIN, or CEO privileges."""
    allowed_roles = {
        UserType.ADMIN,
        UserType.MANAGER,
        UserType.SUPERADMIN,
        UserType.CEO,
    }
    if current_user.user_type not in allowed_roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions. Admin or Manager access required."
        )


@router.get("", response_model=List[UserResponse])
async def list_users(
    user_type: Optional[UserType] = Query(
        None, description="Filter by user type"),
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    require_admin_or_manager(current_user)

    query = select(User).options(
        selectinload(User.manager).selectinload(User.branch_rel),
        selectinload(User.manager).selectinload(User.company_rel),
        selectinload(User.company_rel),
        selectinload(User.branch_rel),
        selectinload(User.agents),
    )

    company_id = current_user.company_id
    manager_id = current_user.manager_id
    

    if user_type:
        query = query.where(User.user_type == user_type)
    if company_id:
        query = query.where(User.company_id == company_id)
    if manager_id:
        query = query.where(User.manager_id == manager_id)

    result = await session.execute(query)
    return result.scalars().all()


@router.get("/{user_id}", response_model=UserResponse)
async def get_user(
    user_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    # Users can view their own profile or admins/managers can view any
    if current_user.id != user_id:
        require_admin_or_manager(current_user)

    result = await session.execute(
        select(User)
        .options(
            selectinload(User.manager).selectinload(User.branch_rel),
            selectinload(User.manager).selectinload(User.company_rel),
            selectinload(User.company_rel),
            selectinload(User.branch_rel),
            selectinload(User.agents),
        )
        .where(User.id == user_id)
    )
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    # Kompaniya izolyatsiyasi: begona kompaniya xodimi ko'rinmaydi
    if (
        current_user.id != user_id
        and current_user.user_type != UserType.SUPERADMIN
        and current_user.company_id is not None
        and user.company_id != current_user.company_id
    ):
        raise HTTPException(status_code=404, detail="User not found")
    return user


@router.post("/create", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def create_user(
    user_data: UserCreate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    require_admin_or_manager(current_user)

    # Check if username or email already exists
    existing = await session.execute(
        select(User).where(
            (User.username == user_data.username) |
            (User.email == user_data.email)
        )
    )
    if existing.scalar_one_or_none():
        raise HTTPException(
            status_code=400,
            detail="Username or email already exists"
        )

    # Butun tizim bo'yicha: login/email boshqa kompaniyada band bo'lsa — 409, hech narsa yozilmaydi
    tid = tenancy.effective_tenant_id()
    if tid is not None:
        try:
            await tenancy.claim_login(user_data.username, user_data.email, tid)
        except tenancy.LoginTaken as ex:
            raise HTTPException(status_code=409, detail=ex.message)

    user_dict = user_data.model_dump(exclude_unset=True)
    user_dict["password"] = await get_password_hash_async(user_dict["password"])

    new_user = User(**user_dict)
    session.add(new_user)
    try:
        await session.commit()
    except Exception:
        await session.rollback()
        if tid is not None:
            await tenancy.release_login(user_data.username, tid)
        raise
    await session.refresh(new_user)
    if tid is not None:
        await tenancy.index_user(new_user.username, new_user.email, tid, new_user.id)

    result = await session.execute(
        select(User)
        .options(
            selectinload(User.manager).selectinload(User.branch_rel),
            selectinload(User.manager).selectinload(User.company_rel),
            selectinload(User.company_rel),
            selectinload(User.branch_rel),
            selectinload(User.agents),
        )
        .where(User.id == new_user.id)
    )
    created_user = result.scalar_one_or_none()
    if created_user:
        ActivityService.log("user_created_by_admin", {
            "uz": f"Yangi foydalanuvchi qo'shildi {created_user.username}",
            "ru": f"Новый пользователь добавлен {created_user.username}",
            "en": f"New user added {created_user.username}",
        })
    return created_user


@router.patch("/{user_id}", response_model=UserResponse)
async def update_user(
    user_id: int,
    user_update: UserUpdate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    is_self = current_user.id == user_id
    if not is_self:
        require_admin_or_manager(current_user)

    result = await session.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    require_manager_may_touch(current_user, user)
    update_data = user_update.model_dump(exclude_unset=True)
    current_password = update_data.pop("current_password", None)
    if is_self and current_user.user_type not in _ELEVATED:
        # A cashier edits their own contact details and password — nothing
        # that grants rights.
        forbidden = sorted(set(update_data) - SELF_EDITABLE_FIELDS)
        if forbidden:
            raise HTTPException(status_code=403, detail=f"Bu maydonlarni o'zingiz o'zgartira olmaysiz: {', '.join(forbidden)}")
        if "password" in update_data and current_password is None:
            raise HTTPException(status_code=400, detail="Joriy parolni kiriting (current_password)")
    if is_self and current_password is not None:
        if not await verify_password_async(current_password, user.password):
            raise HTTPException(status_code=400, detail="Joriy parol noto'g'ri")
    new_password = update_data.get("password")
    if new_password is not None and len(new_password) < MIN_PASSWORD_LENGTH:
        raise HTTPException(status_code=400, detail=f"Parol kamida {MIN_PASSWORD_LENGTH} belgi bo'lsin")
    if "email" in update_data:
        mail = (update_data["email"] or "").strip()
        if not mail or "@" not in mail or " " in mail:
            raise HTTPException(status_code=400, detail="Email noto'g'ri")
        update_data["email"] = mail
    if "phone_number" in update_data and update_data["phone_number"] is not None:
        update_data["phone_number"] = update_data["phone_number"].strip() or None
    tid = tenancy.effective_tenant_id()
    old_username = user.username
    new_username = update_data.get("username")
    new_email = update_data.get("email")
    if (new_username and new_username != user.username) or (new_email and new_email != user.email):
        cond = None
        if new_username and new_username != user.username:
            cond = func.lower(User.username) == new_username.lower()
        if new_email and new_email != user.email:
            c2 = func.lower(User.email) == new_email.lower()
            cond = c2 if cond is None else (cond | c2)
        if cond is not None and (await session.execute(select(User.id).where(cond, User.id != user.id))).first():
            raise HTTPException(status_code=409, detail="Username or email already exists")
        conflict = await tenancy.login_conflict(
            new_username if new_username != user.username else None,
            new_email if new_email != user.email else None, tenant_id=tid, user_id=user.id)
        if conflict:
            raise HTTPException(status_code=409, detail=tenancy.LoginTaken(
                conflict[0], new_username if conflict[0] == "username" else new_email, conflict[1]).message)
    if (current_user.user_type == UserType.MANAGER and current_user.id != user_id
            and update_data.get("user_type") in _ELEVATED):
        raise HTTPException(status_code=403, detail="Manager cannot grant admin, CEO or manager roles")
    rights_before = (bool(user.is_main_cashier), bool(user.can_discount), bool(user.can_sell))
    for field, value in update_data.items():
        if field == "password":
            setattr(user, field, await get_password_hash_async(value))
        else:
            setattr(user, field, value)

    await session.commit()
    await invalidate_user_caches(user)
    if rights_before != (bool(user.is_main_cashier), bool(user.can_discount), bool(user.can_sell)):
        from apps.user.live import announce_rights
        await announce_rights(tid, user.id)             # kassa huquqni darhol oladi
    if tid is not None:
        await tenancy.reindex_user(old_username, user.username, user.email, tid, user.id)

    result = await session.execute(
        select(User)
        .options(
            selectinload(User.manager).selectinload(User.branch_rel),
            selectinload(User.manager).selectinload(User.company_rel),
            selectinload(User.company_rel),
            selectinload(User.branch_rel),
            selectinload(User.agents),
        )
        .where(User.id == user_id)
    )
    updated_user = result.scalar_one_or_none()
    if updated_user:
        ActivityService.log("user_updated_by_admin", {
            "uz": f"Foydalanuvchi ma'lumotlari yangilandi {updated_user.username}",
            "ru": f"Данные пользователя обновлены {updated_user.username}",
            "en": f"User info updated {updated_user.username}",
        })
    return updated_user


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(
    user_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    require_admin_or_manager(current_user)

    if current_user.id == user_id:
        raise HTTPException(
            status_code=400,
            detail="Cannot delete your own account through this endpoint"
        )

    result = await session.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    require_manager_may_touch(current_user, user)

    ActivityService.log("user_deleted_by_admin", {
        "uz": f"Foydalanuvchi o'chirildi {user.username}",
        "ru": f"Пользователь удален {user.username}",
        "en": f"User deleted {user.username}",
    })
    await session.execute(delete(User).where(User.id == user_id))
    await session.commit()
    await invalidate_user_caches(user)
    # Uning passkey'lari ham (docs/PASSKEY.md): kirish baribir rad etilardi — hisob har kirishda qayta o'qiladi
    tid = tenancy.current_tenant_id()
    if tid is not None:
        from apps.passkey import service as passkey_service
        await passkey_service.forget_account("TENANT", tid, user_id)

