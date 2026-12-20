from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.base.scoping import company_ok, company_user_ids, is_superadmin
from apps.device import service as device_service
from apps.device.models import Device
from apps.device.schemas import (DeviceCheckIn, DeviceCheckInResponse, DeviceCreate, DeviceUpdate, DeviceResponse,
                                 TillLogsIn, TillLogsOut)
from apps.user.models import User, UserType
from apps.user.di import get_current_user_by_token
from config.database import get_async_session
from config.limits import clamp_limit

router = APIRouter(
    prefix="/devices",
    tags=["Devices"],
)


@router.post("/checkin", response_model=DeviceCheckInResponse)
async def device_checkin(
    data: DeviceCheckIn,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Kassa dasturi o'zini bildiradi (har qanday rol, o'z tokeni bilan): qurilma `device_uuid` bo'yicha
    yaratiladi yoki yangilanadi (`last_seen`, egasi — shu xodim); `start=true` — ish sessiyasi ham yoziladi.
    Takror chaqirish xavfsiz. Admin panel: «Qurilmalar», «Ish sessiyalari»."""
    device, created, working = await device_service.check_in(
        session, current_user, device_uuid=data.device_uuid, name=data.name, platform=data.platform,
        model=data.model, os_version=data.os_version, app_version=data.app_version, app=data.app,
        start=data.start, is_testing=data.is_testing,
    )
    result = DeviceCheckInResponse(device_id=device.id, created=created,
                                   session_id=working.id if working is not None else None, last_seen=device.last_seen)
    await session.commit()
    return result


@router.post("/logs", response_model=TillLogsOut)
async def device_logs(
    data: TillLogsIn,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Kassa o'z xatolar jurnalini bildiradi (har qanday rol, o'z tokeni bilan) — dasturchi xatoni kassaga bormasdan ko'radi.

    Kassa buni FONDA yuboradi — sotuv kutmaydi; internet bo'lmasa navbatda turadi. `key` bo'yicha idempotent. Yozuv mazmuni
    uchun rad javobi yo'q: yaroqsiz / uzun yozuv kesiladi yoki tashlab ketiladi, kaliti baribir qaytadi (kassa uni qayta
    yubormasin). Parol / token niqoblanadi. Admin panel: «Kassa xatolari» (faqat SUPERADMIN)."""
    from apps.branch.models import Branch
    from apps.device import logs
    from config import tenancy

    name, branch_name = data.device_name, None
    try:        # nom va filial — faqat ko'rsatish uchun; ularning xatosi yozuvni to'xtatmaydi
        if not name and data.device_uuid:
            name = (await session.execute(
                select(Device.name).where(Device.device_uuid == data.device_uuid).limit(1))).scalar_one_or_none()
        if current_user.branch_id:
            branch_name = (await session.execute(
                select(Branch.name).where(Branch.id == current_user.branch_id))).scalar_one_or_none()
    except Exception:  # noqa: BLE001
        pass
    keys = await logs.ingest(tenancy.effective_tenant_id(), current_user, device_uuid=data.device_uuid, device_name=name,
                             branch_name=branch_name, app_version=data.app_version, platform=data.platform,
                             os_version=data.os_version, entries=data.entries)
    return TillLogsOut(saved=len(keys), keys=keys)


@router.post("/", response_model=DeviceResponse, status_code=status.HTTP_201_CREATED)
async def create_device(
    device_data: DeviceCreate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    if current_user.user_type not in [UserType.SUPERADMIN, UserType.ADMIN, UserType.MANAGER]:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    
    # Check if device_uuid already exists
    result = await session.execute(select(Device).where(Device.device_uuid == device_data.device_uuid))
    existing = result.scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=400, detail="Device with this UUID already exists")
    
    # Validate user_id if provided
    if device_data.user_id:
        user_result = await session.execute(select(User).where(User.id == device_data.user_id))
        user = user_result.scalar_one_or_none()
        if not user or not company_ok(current_user, user.company_id):
            raise HTTPException(status_code=404, detail="User not found")
    
    new_device = Device(**device_data.model_dump())
    session.add(new_device)
    await session.commit()
    await session.refresh(new_device)
    return new_device


@router.get("/", response_model=list[DeviceResponse])
async def list_devices(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    is_active: Optional[bool] = None,
    user_id: Optional[int] = None,
    skip: int = 0,
    limit: int = 100,
):
    limit = clamp_limit(limit)
    query = select(Device)
    if not is_superadmin(current_user):
        # Kompaniya izolyatsiyasi: faqat o'z kompaniyasi xodimlarining qurilmalari
        query = query.where(
            Device.user_id.in_(company_user_ids(current_user)) | Device.user_id.is_(None)
        )
    if is_active is not None:
        query = query.where(Device.is_active == is_active)
    if user_id is not None:
        query = query.where(Device.user_id == user_id)
    query = query.offset(skip).limit(limit).order_by(Device.created_at.desc())
    result = await session.execute(query)
    return result.scalars().all()


@router.get("/{device_id}", response_model=DeviceResponse)
async def get_device(
    device_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    query = select(Device).where(Device.id == device_id)
    if not is_superadmin(current_user):
        query = query.where(
            Device.user_id.in_(company_user_ids(current_user)) | Device.user_id.is_(None)
        )
    result = await session.execute(query)
    device = result.scalar_one_or_none()
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")
    return device


@router.put("/{device_id}", response_model=DeviceResponse)
async def update_device(
    device_id: int,
    device_update: DeviceUpdate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    if current_user.user_type not in [UserType.SUPERADMIN, UserType.ADMIN, UserType.MANAGER]:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    
    query = select(Device).where(Device.id == device_id)
    if not is_superadmin(current_user):
        query = query.where(
            Device.user_id.in_(company_user_ids(current_user)) | Device.user_id.is_(None)
        )
    result = await session.execute(query)
    device = result.scalar_one_or_none()
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")

    update_data = device_update.model_dump(exclude_unset=True)

    # Validate user_id if being updated
    if "user_id" in update_data and update_data["user_id"] is not None:
        user_result = await session.execute(select(User).where(User.id == update_data["user_id"]))
        user = user_result.scalar_one_or_none()
        if not user or not company_ok(current_user, user.company_id):
            raise HTTPException(status_code=404, detail="User not found")
    
    for field, value in update_data.items():
        setattr(device, field, value)
    
    await session.commit()
    await session.refresh(device)
    return device


@router.delete("/{device_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_device(
    device_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    if current_user.user_type != UserType.SUPERADMIN:
        raise HTTPException(status_code=403, detail="Only superadmin can delete devices")
    
    result = await session.execute(select(Device).where(Device.id == device_id))
    device = result.scalar_one_or_none()
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")
    
    await session.delete(device)
    await session.commit()
