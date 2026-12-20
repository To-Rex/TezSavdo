"""Qurilma o'zini bildirishi (check-in): kassa dasturi tizimga kirganda / ishga tushganda va ishlab turganda
`POST /api/v1/devices/checkin` yuboradi — admin paneldagi «Qurilmalar» va «Ish sessiyalari» shundan to'ladi.

- Qurilma `device_uuid` bo'yicha bitta yozuv: birinchi marta — yaratiladi, keyin — nomi/platforma/versiyalar,
  egasi (oxirgi kirgan xodim) va `last_seen` yangilanadi. `is_active` ga tegilmaydi (admin belgisi).
- `start=True` — ish sessiyasi (`working_sessions`): shu xodim + qurilma + ilova uchun so'nggi
  `SESSION_DEDUPE` ichida sessiya bo'lsa takror yozilmaydi (qayta urinish, ikki marta bosish).
- Xodim shu kompaniya bazasida bo'lmasa (markaziy SUPERADMIN) — qurilma egasiz yoziladi, sessiya yozilmaydi.

Chaqiruvchi commit qiladi.
"""
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from apps.device.models import Device
from apps.user.models import User
from apps.working_session_tracking.models import WorkingSession

SESSION_DEDUPE = timedelta(minutes=2)
ONLINE_WINDOW = timedelta(minutes=12)   # kassa har 5 daqiqada bildiradi — shundan uzoq jim bo'lsa «onlayn» emas
DEFAULT_APP = "mxsale"


def default_name(device_uuid: str) -> str:
    return f"Kassa {device_uuid[-4:]}" if device_uuid else "Kassa"


async def check_in(session: AsyncSession, user: User, *, device_uuid: str, name: str | None = None,
                   platform: str | None = None, model: str | None = None, os_version: str | None = None,
                   app_version: str | None = None, app: str | None = None, start: bool = False,
                   is_testing: bool = False, now: datetime | None = None) -> tuple[Device, bool, WorkingSession | None]:
    """Qaytaradi: (qurilma, yangi yaratildimi, yozilgan sessiya yoki None)."""
    now = now or datetime.now()
    owner_id = (await session.execute(select(User.id).where(User.id == user.id))).scalar_one_or_none()

    device = (await session.execute(select(Device).where(Device.device_uuid == device_uuid))).scalar_one_or_none()
    created = False
    if device is None:
        device = Device(name=name or default_name(device_uuid), device_uuid=device_uuid, is_active=True)
        try:
            async with session.begin_nested():       # ikki so'rov bir vaqtda kelsa — biri yutadi, ikkinchisi o'qib oladi
                session.add(device)
                await session.flush()
            created = True
        except IntegrityError:
            device = (await session.execute(select(Device).where(Device.device_uuid == device_uuid))).scalar_one()
    elif name:
        device.name = name
    for field, value in (("platform", platform), ("model", model), ("os_version", os_version), ("app_version", app_version)):
        if value:
            setattr(device, field, value)
    device.user_id = owner_id
    device.last_seen = now

    working = None
    if start and owner_id is not None:
        app_name = app or DEFAULT_APP
        since = now.astimezone() - SESSION_DEDUPE
        recent = (await session.execute(
            select(WorkingSession.id).where(
                WorkingSession.user_id == owner_id, WorkingSession.device_name == device.name,
                WorkingSession.app == app_name, WorkingSession.session >= since,
            ).limit(1))).scalar_one_or_none()
        if recent is None:
            working = WorkingSession(session=now.astimezone(), device_name=device.name, user_id=owner_id,
                                     app=app_name, is_testing=bool(is_testing))
            session.add(working)
    await session.flush()
    return device, created, working
