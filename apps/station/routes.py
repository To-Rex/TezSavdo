"""Sotuv nuqtalari (kassa stansiyalari): ro'yxat, boshqaruv, hisobot. 1C'ga chiqmaydi."""
from datetime import date, datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.analytics.routes import _period, _period_dict
from apps.base.scoping import company_branch_ids, is_superadmin, scope_by_branch
from apps.branch.models import Branch
from apps.station import service, shift_reports
from apps.station.models import PosStation, ShiftReport
from apps.station.schemas import (ShiftReportListResponse, ShiftReportResponse, StationClaim, StationCreate,
                                  StationLiveResponse, StationReportResponse, StationResponse,
                                  StationStatusResponse, StationUpdate)
from apps.user.di import get_current_user_by_token
from apps.user import supervisor
from apps.user.models import User, UserType
from config.database import get_async_session

router = APIRouter(prefix="/stations", tags=["Sotuv nuqtalari"])

_MANAGE = (UserType.SUPERADMIN, UserType.ADMIN, UserType.MANAGER, UserType.CEO)


def _require_manage(user: User) -> None:
    if user.user_type not in _MANAGE:
        raise HTTPException(status_code=403, detail="Not enough permissions")


def is_main_cashier(user: User) -> bool:
    """`users.is_main_cashier` belgisi — rol emas, kassirga qo'yiladi (docs/MAIN_CASHIER.md)."""
    return bool(getattr(user, "is_main_cashier", False))


def can_shift(user: User) -> bool:
    """Smena ochish/yopish, jonli ko'rinish va Z hisobot: menejer rollari yoki asosiy kassir."""
    return user.user_type in _MANAGE or is_main_cashier(user)


def _require_shift(user: User) -> None:
    if not can_shift(user):
        raise HTTPException(status_code=403, detail="Not enough permissions (manager or main cashier)")


def _shift_grant(grant: Optional[str], actions: tuple[str, ...]) -> dict:
    """`X-Supervisor-Grant` (verify-supervisor bergan): rahbar (`scope=full`) yoki asosiy kassir
    (`scope=shift`) tasdig'i — smena ochish/yopishga yetadi. Yaroqsiz / boshqa kompaniya — 403.
    Amalga bog'langan (yangi kassa) grant faqat `actions` dagi amal uchun o'tadi."""
    payload = supervisor.read_grant(grant, actions=actions)
    if payload.get("user_type") not in _SUPERVISOR_TYPES and payload.get("scope") not in ("full", "shift"):
        raise HTTPException(status_code=403, detail="Rahbar granti yaroqsiz yoki muddati o'tgan — qayta tasdiqlang")
    return payload


def _shift_actor(current_user: User, grant: Optional[str], action: str) -> tuple[int, Optional[dict]]:
    """Smenani kim ochyapti/yopyapti: o'zi (menejer rollari, asosiy kassir) — o'z id si; oddiy
    kassir tasdiq bilan — tasdiqlagan rahbar/asosiy kassirning id si (markaziy SUPERADMIN uchun,
    u tenant foydalanuvchisi emas — kassaning o'zi). Tasdiqsiz oddiy kassir — 403. Ikkinchi qiymat —
    tasdiq granti (bir martalik bo'lsa amal bilan birga ishlatilgan deb yoziladi)."""
    if can_shift(current_user):
        return current_user.id, None
    if not grant:
        raise HTTPException(status_code=403, detail="Rahbar tasdig'i kerak (X-Supervisor-Grant): asosiy kassir, menejer, admin yoki superadmin")
    payload = _shift_grant(grant, (action,))
    return supervisor.approver_id(payload) or current_user.id, payload


async def _use_approval(session: AsyncSession, approval: Optional[dict], current_user: User, used_for: str) -> None:
    """Bir martalik tasdiqni shu amal uchun ishlatilgan deb yozadi (amalning o'zi bilan saqlanadi)."""
    if approval is not None and approval.get("once"):
        await supervisor.use_grant(session, approval, cashier_id=current_user.id, used_for=used_for)


async def _branch_names(session: AsyncSession, ids: set[int]) -> dict[int, str]:
    if not ids:
        return {}
    rows = (await session.execute(select(Branch.id, Branch.name).where(Branch.id.in_(ids)))).all()
    return {r[0]: r[1] for r in rows}


def _out(st: PosStation, names: dict[int, str], users: Optional[dict[int, User]] = None, now: Optional[datetime] = None) -> dict:
    now = now or datetime.now()
    occupied = service.is_occupied(st, now)
    return {"id": st.id, "name": st.name, "branch_id": st.branch_id, "is_active": st.is_active,
            "sort_order": st.sort_order, "created_at": st.created_at,
            "branch_name": names.get(st.branch_id) if st.branch_id else None,
            "is_open": st.is_open,
            "occupant_name": service._cashier_name((users or {}).get(st.occupied_by), st.occupied_by) if occupied else None,
            # «Bo'sh» — hech kim egallamagan VA smena ochiq (tanlash mumkin). Kassa shu bo'yicha
            # birinchi kirishda avtomatik tanlaydi (egasining talabi 2026-12-09).
            "is_free": (not occupied) and st.is_open}


async def _check_branch(session: AsyncSession, user: User, branch_id: Optional[int]) -> Optional[int]:
    """Menejer o'z filialidan tashqariga qo'ya olmaydi; filial kompaniyaniki bo'lsin."""
    if user.user_type == UserType.MANAGER:
        return user.branch_id or branch_id
    if branch_id is None or is_superadmin(user):
        return branch_id
    ok = (await session.execute(
        select(Branch.id).where(Branch.id == branch_id, Branch.id.in_(company_branch_ids(user)))
    )).scalar_one_or_none()
    if ok is None:
        raise HTTPException(status_code=404, detail="Branch not found")
    return branch_id


async def _name_taken(session: AsyncSession, name: str, branch_id: Optional[int], exclude_id: Optional[int] = None) -> bool:
    q = select(PosStation.id).where(PosStation.deleted_at.is_(None), func.lower(PosStation.name) == name.lower())
    q = q.where(PosStation.branch_id == branch_id) if branch_id is not None else q.where(PosStation.branch_id.is_(None))
    if exclude_id is not None:
        q = q.where(PosStation.id != exclude_id)
    return (await session.execute(q)).first() is not None


@router.get("/", response_model=list[StationResponse])
async def list_stations(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None, description="Filial bo'yicha."),
    is_active: Optional[bool] = Query(None, description="true — faqat faol."),
):
    """Ko'rinadigan sotuv nuqtalari: filialli xodimga o'z filiali (va umumiy) nuqtalari,
    tartib (sort_order, nomi) bo'yicha. Kassa dasturi shu ro'yxatdan tanlaydi."""
    q = scope_by_branch(select(PosStation).where(PosStation.deleted_at.is_(None)), PosStation, current_user)
    if branch_id is not None:
        q = q.where(PosStation.branch_id == branch_id)
    if is_active is not None:
        q = q.where(PosStation.is_active == is_active)
    rows = (await session.execute(q.order_by(PosStation.sort_order, PosStation.name, PosStation.id))).scalars().all()
    names = await _branch_names(session, {r.branch_id for r in rows if r.branch_id})
    now = datetime.now()
    users = await service._users_by_id(session, {r.occupied_by for r in rows if service.is_occupied(r, now)})
    return [_out(r, names, users, now) for r in rows]


@router.post("/", response_model=StationResponse, status_code=status.HTTP_201_CREATED)
async def create_station(
    data: StationCreate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Yangi sotuv nuqtasi. Nom filial ichida takrorlanmasin (400 STATION_NAME_TAKEN)."""
    _require_manage(current_user)
    branch_id = await _check_branch(session, current_user, data.branch_id)
    name = data.name.strip()
    if await _name_taken(session, name, branch_id):
        raise HTTPException(status_code=400, detail=f"Sotuv nuqtasi «{name}» bu filialda allaqachon bor")
    st = PosStation(name=name, branch_id=branch_id, is_active=data.is_active, sort_order=data.sort_order)
    session.add(st)
    await session.commit()
    await session.refresh(st)
    await service.broadcast_list_changed()
    return _out(st, await _branch_names(session, {branch_id} if branch_id else set()))


@router.put("/{station_id}", response_model=StationResponse)
async def update_station(
    station_id: int,
    data: StationUpdate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    _require_manage(current_user)
    st = (await session.execute(
        scope_by_branch(select(PosStation).where(PosStation.id == station_id, PosStation.deleted_at.is_(None)), PosStation, current_user)
    )).scalar_one_or_none()
    if st is None:
        raise HTTPException(status_code=404, detail="Station not found")
    payload = data.model_dump(exclude_unset=True)
    if "branch_id" in payload:
        payload["branch_id"] = await _check_branch(session, current_user, payload["branch_id"])
    if "name" in payload:
        payload["name"] = payload["name"].strip()
        if await _name_taken(session, payload["name"], payload.get("branch_id", st.branch_id), exclude_id=st.id):
            raise HTTPException(status_code=400, detail=f"Sotuv nuqtasi «{payload['name']}» bu filialda allaqachon bor")
    for k, v in payload.items():
        setattr(st, k, v)
    await session.commit()
    await session.refresh(st)
    await service.broadcast_list_changed()
    return _out(st, await _branch_names(session, {st.branch_id} if st.branch_id else set()))


@router.delete("/{station_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_station(
    station_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Ro'yxatdan olib tashlash (soft delete) — sotuvlar o'z nuqtasini eslab qoladi, hisobotda ko'rinadi."""
    _require_manage(current_user)
    st = (await session.execute(
        scope_by_branch(select(PosStation).where(PosStation.id == station_id, PosStation.deleted_at.is_(None)), PosStation, current_user)
    )).scalar_one_or_none()
    if st is None:
        raise HTTPException(status_code=404, detail="Station not found")
    st.deleted_at = datetime.now()
    st.is_active = False
    await session.commit()
    await service.broadcast_list_changed()


async def _station_for(session: AsyncSession, user: User, station_id: int) -> PosStation:
    st = (await session.execute(
        scope_by_branch(select(PosStation).where(PosStation.id == station_id, PosStation.deleted_at.is_(None)), PosStation, user)
    )).scalar_one_or_none()
    if st is None:
        raise HTTPException(status_code=404, detail="Station not found")
    return st


async def _claim(session: AsyncSession, st: PosStation, user: User, device_id: str, now: datetime) -> None:
    """Nuqtani shu qurilma nomiga yozish. Boshqa qurilma band qilib turgan bo'lsa (signal 5 daqiqadan
    yangi) — 409 va kim, qachondan beri ekanligi."""
    if not st.is_active:
        raise HTTPException(status_code=400, detail=f"Sotuv nuqtasi «{st.name}» nofaol")
    if service.is_occupied(st, now) and st.occupied_device != device_id:
        users = await service._users_by_id(session, {st.occupied_by})
        who = service._cashier_name(users.get(st.occupied_by), st.occupied_by)
        since = st.occupied_at.strftime("%H:%M") if st.occupied_at else "?"
        raise HTTPException(status_code=409, detail=f"«{st.name}» band: {who} ({since} dan). Boshqa kassani tanlang yoki menejerga murojaat qiling")
    if st.occupied_device != device_id or not service.is_occupied(st, now):
        st.occupied_at = now
    st.occupied_by = user.id
    st.occupied_device = device_id
    st.occupied_seen_at = now


@router.get("/live", response_model=StationLiveResponse)
async def stations_live(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None, description="Filial (0 — butun kompaniya); berilmasa o'z filiali."),
):
    """Jonli ko'rinish: har nuqtada hozir kim, smena ochiq/yopiqmi, smena boshidan
    (ochilgandan yoki bugun 00:00 dan) cheklar, tushum, miqdor, to'lov turlari (naqd — kassadagi pul),
    kassirlar, nimalar sotilgani va `last_sale_at` (oxirgi chek vaqti). Huquq: MANAGER, ADMIN, CEO,
    SUPERADMIN, hamda asosiy kassir (`is_main_cashier`) — u faqat o'z filialini ko'radi."""
    _require_shift(current_user)
    now = datetime.now()
    if current_user.user_type not in _MANAGE:
        # asosiy kassir: filial tanlay olmaydi — o'z filiali (filialsiz bo'lsa kompaniya)
        branch_id = None
    scope = (current_user.branch_id or None) if branch_id is None else (branch_id or None)
    cb = None if is_superadmin(current_user) else list((await session.execute(
        select(Branch.id).where(Branch.id.in_(company_branch_ids(current_user)))
    )).scalars().all())
    rows = await service.station_live(session, scope, now, company_branch_ids=cb)
    return {"now": now, "rows": rows}


@router.post("/{station_id}/occupy", response_model=StationStatusResponse,
             responses={409: {"description": "Nuqta boshqa qurilmada band — detail'da kim va qachondan beri."}})
async def occupy_station(
    station_id: int,
    data: StationClaim,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Kassa dasturi login qilganda: nuqtani shu qurilma va kassir nomiga egallash. Bir nuqtada bir
    vaqtda bitta qurilma; boshqa qurilma band qilib turgan bo'lsa — 409. Javobda smena holati ham
    (is_open false — sotib bo'lmaydi, menejer ochishi kerak)."""
    st = await _station_for(session, current_user, station_id)
    now = datetime.now()
    before = (st.occupied_device, service.is_occupied(st, now))
    await _claim(session, st, current_user, data.device_id, now)
    await session.commit()
    await session.refresh(st)
    if before != (st.occupied_device, True):
        await service.broadcast_status(session, st, now)
    return await service.station_status(session, st, now, data.device_id)


@router.post("/{station_id}/heartbeat", response_model=StationStatusResponse,
             responses={409: {"description": "Nuqtani boshqa qurilma egallab olgan."}})
async def station_heartbeat(
    station_id: int,
    data: StationClaim,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Kassa dasturi har daqiqada: «hali shu yerdaman». Bandlikni yangilaydi (5 daqiqa jim bo'lsa
    nuqta bo'shaydi) va smena holatini qaytaradi."""
    st = await _station_for(session, current_user, station_id)
    now = datetime.now()
    before = (st.occupied_device, service.is_occupied(st, now))
    await _claim(session, st, current_user, data.device_id, now)
    await session.commit()
    await session.refresh(st)
    if before != (st.occupied_device, True):
        await service.broadcast_status(session, st, now)
    return await service.station_status(session, st, now, data.device_id)


@router.post("/{station_id}/release", response_model=StationStatusResponse)
async def release_station(
    station_id: int,
    data: StationClaim,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Nuqtani bo'shatish: kassa dasturi chiqishda (logout, yopish) yoki menejer `force=true` bilan —
    boshqa qurilmaning bandligini majburan olib tashlash (kompyuter buzilgan holat)."""
    st = await _station_for(session, current_user, station_id)
    now = datetime.now()
    if st.occupied_device is not None and st.occupied_device != data.device_id and service.is_occupied(st, now):
        if not (data.force and current_user.user_type in _MANAGE):
            raise HTTPException(status_code=409, detail=f"«{st.name}» boshqa qurilmada band — faqat menejer bo'shata oladi")
    had = st.occupied_device is not None
    st.occupied_by = None
    st.occupied_device = None
    st.occupied_at = None
    st.occupied_seen_at = None
    await session.commit()
    await session.refresh(st)
    if had:
        await service.broadcast_status(session, st, now)
    return await service.station_status(session, st, now, data.device_id)


@router.post("/{station_id}/open", response_model=StationStatusResponse)
async def open_station(
    station_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    x_supervisor_grant: Optional[str] = Header(None, alias="X-Supervisor-Grant"),
):
    """Smenani ochish (menejer yoki asosiy kassir — o'z filialidagi istalgan nuqta, shu jumladan
    boshqa kassa): shu vaqtdan sotish mumkin; jonli ko'rsatkichlar shu vaqtdan hisoblanadi.
    Oddiy kassir tokeni bilan ham — `X-Supervisor-Grant` (verify-supervisor: asosiy kassir,
    menejer, admin yoki superadmin login-paroli) bo'lsa; yopiq smena ekranidagi «Smenani ochish»
    shunday ishlaydi, `opened_by` — tasdiqlagan hisob. Ochiq nuqtada qayta chaqirish hech narsani
    o'zgartirmaydi."""
    actor, approval = _shift_actor(current_user, x_supervisor_grant, supervisor.ACTION_SHIFT_OPEN)
    st = await _station_for(session, current_user, station_id)
    now = datetime.now()
    await _use_approval(session, approval, current_user, f"station:{st.id}:open")
    if not st.is_open:
        st.is_open = True
        st.opened_at = now
        st.opened_by = actor
        await session.commit()
        await session.refresh(st)
        await service.broadcast_status(session, st, now)
    elif approval is not None:
        await session.commit()
    return await service.station_status(session, st, now)


@router.post("/{station_id}/close", response_model=StationStatusResponse)
async def close_station(
    station_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    x_supervisor_grant: Optional[str] = Header(None, alias="X-Supervisor-Grant"),
):
    """Smenani yopish (menejer yoki asosiy kassir — o'z filialidagi istalgan nuqta, shu jumladan
    boshqa kassa; oddiy kassir tokeni + `X-Supervisor-Grant` bilan ham): kassa dasturi sotishni
    to'xtatadi (heartbeat javobidan biladi), kassir kirib turishi mumkin. Jonli ko'rsatkichlar
    yopilgan vaqtgacha qotadi. `closed_by` — kim yopgani (tasdiq bilan — tasdiqlagan hisob)."""
    actor, approval = _shift_actor(current_user, x_supervisor_grant, supervisor.ACTION_SHIFT_CLOSE)
    st = await _station_for(session, current_user, station_id)
    now = datetime.now()
    await _use_approval(session, approval, current_user, f"station:{st.id}:close")
    if st.is_open:
        st.is_open = False
        st.closed_at = now
        st.closed_by = actor
        await session.commit()
        await session.refresh(st)
        await service.broadcast_status(session, st, now)
    elif approval is not None:
        await session.commit()
    return await service.station_status(session, st, now)


@router.get("/report", response_model=StationReportResponse)
async def stations_report(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    from_: Optional[datetime] = Query(None, alias="from"),
    to: Optional[datetime] = Query(None),
    branch_id: Optional[int] = Query(None, description="Filial (0 — butun kompaniya); berilmasa o'z filiali."),
    x_supervisor_grant: Optional[str] = Header(None, alias="X-Supervisor-Grant"),
):
    """Har sotuv nuqtasi bo'yicha: cheklar, miqdor, tushum, o'rtacha chek, qaytarishlar,
    to'lov turlari va kassirlar kesimi. Nuqtasiz sotuvlar «Belgilanmagan» qatorida.
    `staff` — xodimlar kesimi: har xodim hamma nuqtalar bo'yicha (cheklar, miqdor, tushum, o'rtacha chek,
    chegirma, to'lov turlari, nuqtalar ulushi, birinchi/oxirgi chek, o'zi bajargan qaytarishlar).
    Huquq: MANAGER, ADMIN, CEO, SUPERADMIN — istalgan filial (0 — butun kompaniya); asosiy kassir —
    faqat o'z filiali; oddiy kassir — rahbar yoki asosiy kassir tasdig'i bilan (`X-Supervisor-Grant`),
    faqat o'z filiali. Davr: 30 kun sukut; 'to' serverdan bir kun oldinga kengaytiriladi
    (kassa vaqti serverdan oldinda bo'lishi mumkin)."""
    if current_user.user_type not in _MANAGE:
        # Kassa dasturining Profil → «Sotuv nuqtalari va xodimlar»: asosiy kassir o'zi, oddiy kassir
        # tasdiq bilan — ikkalasi ham faqat o'z filiali.
        if not can_shift(current_user):
            if not x_supervisor_grant:
                raise HTTPException(status_code=403, detail="Rahbar yoki asosiy kassir tasdig'i kerak (X-Supervisor-Grant)")
            # Hisobot oynasi ochiq turganda davr almashtirilsa ham shu tasdiq bilan qayta yuklanadi
            _shift_grant(x_supervisor_grant, (supervisor.ACTION_BRANCH_REPORT,))
        own = current_user.branch_id
        if own is None:
            raise HTTPException(status_code=403, detail="Hisobot uchun filialga biriktirilgan hisob kerak")
        if branch_id is not None and branch_id != own:
            raise HTTPException(status_code=403, detail="Faqat o'z filialingiz hisobotini ko'ra olasiz")
        branch_id = own
    f, t = _period(from_, to)
    if to is None:
        t = t + timedelta(days=1)
    scope = (current_user.branch_id or None) if branch_id is None else (branch_id or None)
    cb = None if is_superadmin(current_user) else list((await session.execute(
        select(Branch.id).where(Branch.id.in_(company_branch_ids(current_user)))
    )).scalars().all())
    data = await service.station_report(session, scope, f, t, company_branch_ids=cb)
    return {"period": _period_dict(f, t), "branch_id": scope, **data}


# ---------------------------------------------------------------- X / Z hisobotlar
_SUPERVISOR_TYPES = ("SUPERADMIN", "ADMIN", "MANAGER")


def _supervisor_name(grant: Optional[str], current_user: User, required: bool,
                     actions: tuple[str, ...]) -> tuple[Optional[str], Optional[dict]]:
    """Rahbar tasdig'i: menejer/admin yoki ASOSIY KASSIR o'zi chaqirsa — o'zi (o'z login-paroli
    bilan kirgan); oddiy kassir chaqirsa — `X-Supervisor-Grant` sarlavhasidagi qisqa grant
    (verify-supervisor bergan: rahbarniki `scope=full`, asosiy kassirniki `scope=shift`)
    tekshiriladi. `required` bo'lmasa (X hisobot) grant faqat ism uchun. Amalga bog'langan grant
    faqat `actions` dagi amal uchun o'tadi; ikkinchi qiymat — grantning o'zi."""
    if can_shift(current_user):
        return current_user.username, None
    if not grant:
        if required:
            raise HTTPException(status_code=403, detail="Rahbar tasdig'i kerak (X-Supervisor-Grant)")
        return None, None
    payload = _shift_grant(grant, actions)
    return payload.get("username"), payload


@router.get("/{station_id}/reports/x", response_model=ShiftReportResponse)
async def x_report(
    station_id: int,
    day: Optional[date] = Query(None, alias="date", description="Kun (YYYY-MM-DD, server vaqti) — butun kun bo'yicha hisobot; berilmasa oxirgi X/Z dan hozirgacha."),
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    x_supervisor_grant: Optional[str] = Header(None, alias="X-Supervisor-Grant"),
):
    """X hisobot — OXIRGI X/Z OLINGAN PAYTDAN hozirgacha (kecha 23:50 da olingan bo'lsa, bugun 12:00
    dagi X 23:50 dan boshlanadi; keyingisi 12:00 dan). Hisobot bo'lmasa — smena ochilganidan, u ham
    bo'lmasa bugun 00:00 dan. `date` berilsa — o'sha kun 00:00 dan kun oxirigacha (bugun — hozirgacha),
    ya'ni kun bo'yicha ko'rish. Ichida: cheklar, tushum, chegirma, to'lov turlari, qarz, qaytarish,
    bekor, kassirlar, sotilgan tovarlar, cheklar ro'yxati. Smena ochiq qoladi, istalgancha olinadi.
    Olingan X saqlanadi (keyingi X shu paytdan boshlanadi); o'tgan kun uchun so'ralgani faqat
    hisoblab beriladi (id=0, saqlanmaydi, keyingi X ning boshlanishini surmaydi).
    Kassa dasturi oldin rahbar tasdig'ini so'raydi; `X-Supervisor-Grant` bo'lsa tasdiqlagan rahbar
    hisobotda yoziladi."""
    st = await _station_for(session, current_user, station_id)
    # Hisobot oynasidagi kun almashtirish ham shu tasdiq bilan (X yoki Z oynasi) — u faqat ism uchun
    approver, _ = _supervisor_name(x_supervisor_grant, current_user, required=False,
                                   actions=(supervisor.ACTION_X_REPORT, supervisor.ACTION_Z_REPORT))
    now = datetime.now()
    row = await shift_reports.create(session, st, "X", current_user, approver, now, day=day)
    if row.id:
        await session.commit()
        await session.refresh(row)
    return shift_reports.to_dict(row, st.name)


@router.post("/{station_id}/reports/z", response_model=ShiftReportResponse)
async def z_report(
    station_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    x_supervisor_grant: Optional[str] = Header(None, alias="X-Supervisor-Grant"),
):
    """Z hisobot — KUNLIK yakuniy: oyna bugun 00:00 dan hisobot olingan paytgacha (oxirgi Z qachon
    olinganidan qat'i nazar), muhrlanadi, nuqta bo'yicha raqamlanadi (1, 2, 3 …) va SMENA YOPILADI
    (kassa sotishni to'xtatadi, menejer qayta ochguncha). Kunda ikki marta olinsa, ikkinchisi ham
    kun boshidan — kunning shu paytgacha bo'lgan yakuni.
    Rahbar huquqi shart: menejer/admin yoki asosiy kassir (`is_main_cashier`) tokeni bilan, yoki kassir
    tokeni + `X-Supervisor-Grant` (verify-supervisor bergan 10 daqiqalik grant — rahbarniki yoki asosiy
    kassirniki). 403 — tasdiqsiz."""
    st = await _station_for(session, current_user, station_id)
    approver, approval = _supervisor_name(x_supervisor_grant, current_user, required=True,
                                          actions=(supervisor.ACTION_Z_REPORT,))
    now = datetime.now()
    await _use_approval(session, approval, current_user, f"station:{st.id}:z")
    row = await shift_reports.create(session, st, "Z", current_user, approver, now)
    await session.commit()
    await session.refresh(row)
    await session.refresh(st)
    await service.broadcast_status(session, st, now)
    return shift_reports.to_dict(row, st.name)


@router.get("/{station_id}/reports", response_model=ShiftReportListResponse)
async def station_reports(
    station_id: int,
    limit: int = Query(50, ge=1, le=500),
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Nuqtaning X/Z hisobotlari tarixi, yangisi birinchi."""
    st = await _station_for(session, current_user, station_id)
    rows = await shift_reports.list_for_station(session, st.id, limit)
    return {"reports": [shift_reports.to_dict(r, st.name) for r in rows]}


@router.get("/reports/{report_id}", response_model=ShiftReportResponse)
async def shift_report_detail(
    report_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Bitta X/Z hisobot (qayta chop etish uchun)."""
    row = await session.get(ShiftReport, report_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Report not found")
    st = await _station_for(session, current_user, row.station_id)
    return shift_reports.to_dict(row, st.name)
