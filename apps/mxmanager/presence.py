"""MXManager o'zini O'ZI ro'yxatga olishi — Omborchi hisobi bilan kirganda (egasining talabi 2026-12-10).

**Muammo:** panelda qurilmalar qo'lda qo'shilardi — egasi dastur o'rnatilgan har kompyuterning
manzilini yozib chiqishi kerak edi. Amalda esa MXManager allaqachon backend bilan **o'zi**
gaplashadi (`/authentication/profile`, `/sync/catalog`, `/label-requests/`, `/low-stock/` …) va
har so'rovda `User-Agent: MXManager-…` yuboradi. Shu hisobdan kompaniya (token ichida) va filial
(Omborchi hisobida) MA'LUM — demak qurilma o'zini o'zi qo'sha oladi.

**Qanday:** `note()` har MXManager API so'rovida chaqiriladi (`apps/user/di.get_current_user_by_token`).
Yozish arzon bo'lsin: bir qurilma uchun `TOUCH_EVERY` soniyada bir marta, va faqat `last_seen`
eskirgan bo'lsa. Xato hech qachon so'rovni buzmaydi (jimgina o'tadi) — bu faqat ko'rsatkich.

**Qurilma kaliti** (`device_uuid`) — `auto:<kompaniya>:b<filial>` (filialsiz hisob — `c`):
bir filialda bitta MXManager degan taxmin. Ikkinchi nusxa kerak bo'lsa egasi qo'lda qo'shadi.

**Manzil:** serverdan do'kon tarmog'idagi `192.168.x.x:8580` ga yetib borish har doim ham mumkin
emas. Shuning uchun manzil faqat so'rov **ichki tarmoqdan** kelganda taxmin qilinadi
(`http://<ip>:8580`); tashqi IP bo'lsa — bo'sh qoladi va panel «manzilni kiriting» deb aytadi.
Keyingi MXManager versiyalari o'z manzilini `POST /api/v1/mxmanager/checkin` bilan aniq aytadi.
"""
from __future__ import annotations

import ipaddress
import time
from datetime import datetime
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.mxmanager.models import MxManagerDevice
from apps.user.models import User
from config import tenancy

UA_PREFIX = "mxmanager"
DEFAULT_PORT = 8580
TOUCH_EVERY = 300.0        # soniya: bir qurilma uchun ko'pi bilan shuncha tez-tez yoziladi
ONLINE_WINDOW = 900.0      # soniya: shundan beri jim bo'lsa «onlayn emas»

_touched: dict[str, float] = {}


def is_mxmanager(request) -> bool:
    """So'rov MXManager dasturidanmi (u `User-Agent: MXManager-…` yuboradi)."""
    ua = (request.headers.get("user-agent") or "").strip().lower() if request is not None else ""
    return ua.startswith(UA_PREFIX)


def _client_ip(request) -> str:
    if request is None:
        return ""
    forwarded = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
    ip = forwarded or (request.client.host if request.client else "")
    return ip[:64]


def guessed_url(ip: str, port: int = DEFAULT_PORT) -> str:
    """Ichki tarmoq IP sidan manzil taxmini. Tashqi IP / noto'g'ri qiymat — bo'sh satr.

    Server bilan do'kon bir tarmoqda (yoki VPN) bo'lsa bu manzil ishlaydi; aks holda egasi
    «Sozlamalar»da aniq manzilni yozadi. Faqat **private** IP — tashqi IP ni taxmin qilma
    (u router manzili, dastur u yerda emas).
    """
    try:
        addr = ipaddress.ip_address((ip or "").strip())
    except ValueError:
        return ""
    if not addr.is_private:
        return ""
    host = f"[{addr}]" if addr.version == 6 else str(addr)
    return f"http://{host}:{port}"


def device_key(tenant_id: int, branch_id: Optional[int]) -> str:
    return f"auto:{tenant_id}:{'b' + str(branch_id) if branch_id else 'c'}"


def device_name(branch_name: str, company_name: str, username: str = "") -> str:
    """«MXManager · Chilonzor» — egasi bir qarashda qaysi do'kon ekanini biladi."""
    where = branch_name or company_name or username or "Ombor"
    return f"MXManager · {where}"[:120]


async def _branch_name(tenant_id: int, branch_id: Optional[int]) -> str:
    """Filial nomi (ko'rsatish uchun). Xato — bo'sh satr: bu faqat nom, yozuvni to'xtatmaydi."""
    if not branch_id:
        return ""
    try:
        from apps.branch.models import Branch

        async with tenancy.tenant_session(tenant_id) as session:
            row = await session.get(Branch, int(branch_id))
            return (row.name or "") if row is not None else ""
    except Exception:  # noqa: BLE001
        return ""


async def note(user: User, request, *, touch: bool = True) -> Optional[MxManagerDevice]:
    """MXManager so'rovini qayd etadi: qurilma yo'q bo'lsa — yaratadi, bor bo'lsa — `last_seen`.

    `touch=False` — `TOUCH_EVERY` chegarasini chetlab o'tish (aniq check-in yo'lida).
    Xato yutiladi: bu yon ta'sir, API javobiga ta'sir qilmaydi.
    """
    try:
        tenant_id = tenancy.current_tenant_id() or getattr(user, "company_id", None)
        if not tenant_id:
            return None
        key = device_key(int(tenant_id), getattr(user, "branch_id", None))
        now = time.monotonic()
        if touch and now - _touched.get(key, 0.0) < TOUCH_EVERY:
            return None
        _touched[key] = now
        company_name = getattr(tenancy.cached_tenants().get(int(tenant_id)), "name", "") or ""
        branch_name = await _branch_name(int(tenant_id), getattr(user, "branch_id", None))
        async with tenancy.control_session() as control:
            row = (await control.execute(
                select(MxManagerDevice).where(MxManagerDevice.device_uuid == key))).scalars().first()
            if row is None:
                row = MxManagerDevice(
                    tenant_id=int(tenant_id), name=device_name(branch_name, company_name, user.username),
                    url=guessed_url(_client_ip(request)), branch_id=getattr(user, "branch_id", None),
                    api_key_enc="", enabled=True, auto=True, device_uuid=key, last_error="",
                )
                control.add(row)
            row.last_seen = datetime.now()
            row.app_version = (request.headers.get("x-mx-version") or "")[:30] or row.app_version
            row.platform = (request.headers.get("x-mx-platform") or "")[:30] or row.platform
            if not row.url:
                row.url = guessed_url(_client_ip(request))
            await control.commit()
            return row
    except Exception:  # noqa: BLE001 — yon ta'sir: API javobini buzmang
        return None


async def checkin(session: AsyncSession, user: User, *, device_uuid: str = "", name: str = "",
                  url: str = "", api_key: str = "", branch_id: Optional[int] = None,
                  version: str = "", platform: str = "") -> MxManagerDevice:
    """Aniq check-in (`POST /api/v1/mxmanager/checkin`) — dastur o'z manzilini o'zi aytadi.

    Kompaniya TOKENDAN (so'rov tenant'i), filial esa hisobdan (yoki yuborilgan `branch_id` dan —
    faqat o'sha kompaniyaniki bo'lsa). `session` — tenant sessiyasi (filial nomini o'qish uchun);
    yozuv markaziy bazada. Chaqiruvchi commit qiladi (bu funksiya o'zi commit qilmaydi — yozuv
    alohida sessiyada, shuning uchun darhol commit qilinadi).
    """
    from apps.branch.models import Branch
    from apps.mxmanager.models import encrypt_key

    tenant_id = int(tenancy.current_tenant_id() or getattr(user, "company_id", 0) or 0)
    if not tenant_id:
        raise ValueError("Kompaniya aniqlanmadi")
    branch = branch_id if branch_id and branch_id > 0 else getattr(user, "branch_id", None)
    branch_name = ""
    if branch:
        branch = int(branch)
        row = await session.get(Branch, branch)
        if row is None or getattr(row, "company_id", None) != tenant_id or row.deleted_at is not None:
            raise ValueError("Filial bu kompaniyaniki emas")
        branch_name = row.name or ""
    key = (device_uuid or "").strip()[:120] or device_key(tenant_id, branch)
    company_name = getattr(tenancy.cached_tenants().get(tenant_id), "name", "") or ""
    async with tenancy.control_session() as control:
        dev = (await control.execute(
            select(MxManagerDevice).where(MxManagerDevice.device_uuid == key))).scalars().first()
        if dev is None:
            dev = MxManagerDevice(tenant_id=tenant_id, name=device_name(branch_name, company_name, user.username),
                                  url="", api_key_enc="", branch_id=branch, enabled=True, auto=True,
                                  device_uuid=key, last_error="")
            control.add(dev)
        if name.strip():
            dev.name = name.strip()[:120]
        dev.branch_id = branch
        dev.tenant_id = tenant_id
        dev.last_seen = datetime.now()
        if version:
            dev.app_version = version[:30]
        if platform:
            dev.platform = platform[:30]
        if api_key.strip():
            dev.api_key_enc = encrypt_key(api_key)
        clean = (url or "").strip().rstrip("/")
        if clean:
            from apps.mxmanager.bridge import url_problem

            problem = url_problem(clean)
            if problem:
                raise ValueError(problem)
            dev.url = clean
        await control.commit()
        return dev
