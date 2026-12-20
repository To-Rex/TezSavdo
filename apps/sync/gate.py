"""Kompaniyada 1C bilan ayirboshlash YOQILGANMI — bitta darvoza (egasining qarori 2026-12-04).

1C bilan ishlash uchta yo'ldan boradi va uchalasi ham shu moduldan tekshiradi:

1. **Chiquvchi navbat** — sotuv / qaytarish / to'lov / bonus / mijoz CRUD `SyncQueue` ga yoziladi
   (`apps/sale/services.py`, `apps/customer/services.py`, `apps/cashback/service.py`).
   `may_enqueue()` `False` bo'lsa navbatga UMUMAN yozilmaydi — navbat to'planmaydi.
2. **Worker** (`apps/sync/worker.py`) — har tenant navbatini o'qishdan oldin tekshiradi.
   Ikkinchi qatlam: kompaniya yoqilgan paytda qolib ketgan PENDING qatorlar, keyin
   o'chirilsa, baribir 1C ga ketmasligi kerak.
3. **Kiruvchi so'rovlar** (`apps/sync/routes.py` `/from-1c`, PATCH, DELETE) — o'chirilgan
   kompaniyaga 403 `ONEC_DISABLED`.

**Nega bu kerak.** `ONEC_SYNC_URL` — butun server uchun BITTA muhit o'zgaruvchisi
(`worker._config`), lekin navbat har kompaniyaning o'z bazasida. Manzil boshqa kompaniya
uchun kiritilgan bo'lsa, 1C'siz kompaniyaning sotuvlari ham o'sha manzilga ketardi.
Manzil bo'sh bo'lsa esa navbat PENDING da cheksiz to'planardi — endi umuman yozilmaydi.

**Standart — YOQILGAN** (`companies.onec_enabled = true`): mavjud kompaniyalarda hech narsa
o'zgarmaydi. Fitnes kompaniyalari o'chirilgan holda tug'iladi (`tenancy.create_tenant`).

**Partiya bilan bog'lanish.** Partiya hisobi (`stock_lots`) `onec_enabled = False` kompaniyada va GIBRID
rejimda (`onec_hybrid`) ishlaydi — `apps/warehouse/lots.enabled`. Gibrid bu darvozaga TA'SIR QILMAYDI:
ayirboshlash «1C boshqaradi»dagidek to'liq ishlaydi.

**Kesh.** `cached_enabled()` markaziy `tenants.onec_enabled` ko'zgusidan o'qiydi —
sotuv yo'lida so'rov qilmaydi (Worker va kiruvchi so'rovlar uchun). Keshda kompaniya
topilmasa **FAIL-OPEN** (`True`): bayroq qo'shilishidan oldingi xatti-harakat saqlanadi
va 1C yozuvi tasodifan yo'qolmaydi. Aniq qiymat kerak bo'lsa — `may_enqueue()` /
`is_enabled()` (bazadan o'qiydi).
"""
from __future__ import annotations

from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.company.models import Company
from config import tenancy

#: Xato kodi — 1C dan kelgan so'rov o'chirilgan kompaniyaga tegishli bo'lsa
DISABLED_CODE = "ONEC_DISABLED"
DISABLED_MESSAGE = (
    "Bu kompaniyada 1C bilan ayirboshlash o'chirilgan. "
    "Yoqish: admin panel → Kompaniyalar → kompaniya kartasi."
)


async def is_enabled(session: AsyncSession, tenant_id: Optional[int] = None) -> bool:
    """Aniq qiymat — `companies.onec_enabled` (joriy yoki berilgan tenant bazasidan).

    Kompaniya qatori topilmasa `True` (mavjud xatti-harakat — bayroq qo'shilishidan oldingi holat).
    """
    tid = int(tenant_id) if tenant_id is not None else tenancy.current_tenant_id()
    if tid is None:
        return True
    value = (await session.execute(
        select(Company.onec_enabled).where(Company.id == tid))).scalar_one_or_none()
    return True if value is None else bool(value)


async def may_enqueue(session: AsyncSession, company_id: Optional[int] = None) -> bool:
    """Navbatga yozish mumkinmi — BAZADAN (aniq javob, keshga tayanmaydi).

    Sotuv yo'lida bitta qo'shimcha `SELECT` (indeksli, bitta qator) — bu narx
    noto'g'ri manzilga hujjat yuborishdan arzon.
    """
    return await is_enabled(session, company_id)


async def blocked(session: AsyncSession, company_id: Optional[int]) -> bool:
    """1C dan kelgan so'rovni rad etish kerakmi (kiruvchi yo'llar uchun qulay yozuv)."""
    return company_id is not None and not await is_enabled(session, company_id)


def cached_enabled(tenant_id: Optional[int] = None) -> bool:
    """Keshdan — faqat worker/tezkor tekshiruv uchun.

    Keshda kompaniya topilmasa **`True`** (fail-open): bu funksiya 1C yozuvini
    to'xtatish uchun EMAS, worker'ning navbat o'qishini cheklash uchun ishlatiladi.
    Yozishni to'xtatish har doim `may_enqueue()` (bazadan) orqali.
    """
    tid = int(tenant_id) if tenant_id is not None else tenancy.current_tenant_id()
    if tid is None:
        return True
    tenant = tenancy.cached_tenants().get(tid)
    if tenant is None:
        return True
    return bool(getattr(tenant, "onec_enabled", True))


def onec_url_for(tenant_id: Optional[int]) -> Optional[str]:
    """Shu kompaniya uchun 1C manzili — global `ONEC_SYNC_URL` (yoqilgan bo'lsa).

    O'chirilgan kompaniyada `None` — worker shu bilan navbatni umuman o'qimaydi.
    """
    import os

    if not cached_enabled(tenant_id):
        return None
    return os.getenv("ONEC_SYNC_URL", "").strip() or None
