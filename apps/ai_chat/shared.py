"""Umumiy AI provayderlari — markaziy baza bilan ishlash.

Naqsh Telegram umumiy botiniki (`apps/telegram_courier/service.py`: `get_global_bot` / `use_shared_bot` / `runtime`):

  * `active(control)` — ishlaydigan umumiy provayderlar (faol, kaliti ochiladi, tasdiqlangan);
  * `use_row(control, tid)` — kompaniyaning tanlovi (`ai_shared_uses`);
  * `enabled(control, tid)` — kompaniya umumiy provayderdan foydalanadimi;
  * `use_shared(...)` / `use_own(...)` — yoqish / o'chirish (o'chirilsa qator qoladi, `enabled=False`).

Kalitni kim berishi (`review_state`):

  * `PLATFORM` — SUPERADMIN o'zi kiritdi (darhol ishlaydi);
  * `PENDING` — kompaniya o'z provayderini boshqa kompaniyalarga taklif qildi (`offer`), tasdiq kutmoqda;
  * `APPROVED` — SUPERADMIN tasdiqladi (ishlaydi);
  * `REJECTED` — rad etildi; `WITHDRAWN` — egasi taklifni qaytib oldi. Ikkalasi ishlamaydi.

Kalit Fernet bilan shifrlanadi (`encrypt_key` — kompaniya provayderlari bilan bir xil usul). Bitta kompaniyaning
tanlovi boshqasiga ta'sir qilmaydi; o'z provayderi borlarda umumiy faqat ro'yxatga qo'shiladi.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.apikey.service import decrypt_key, encrypt_key
from apps.ai_chat.control_models import AiSharedGrant, AiSharedProvider, AiSharedUse

MAX_SHARED = 20

# Tasdiq holatlari (`review_state`)
PLATFORM, PENDING, APPROVED, REJECTED, WITHDRAWN = "PLATFORM", "PENDING", "APPROVED", "REJECTED", "WITHDRAWN"
LIVE_STATES = (PLATFORM, APPROVED)        # suhbatda ishlaydigan holatlar
REVIEW_LABELS = {PLATFORM: "platforma", PENDING: "tasdiq kutilmoqda", APPROVED: "tasdiqlangan",
                 REJECTED: "rad etilgan", WITHDRAWN: "qaytarib olingan"}


def key_of(row: AiSharedProvider) -> str:
    """Shifrlangan kalitni ochadi; boshqa sir bilan shifrlangan bo'lsa — bo'sh (sahifada «kalitni qayta kiriting»)."""
    if not row.api_key_enc:
        return ""
    try:
        return decrypt_key(row.api_key_enc)
    except Exception:  # noqa: BLE001 — eski / buzuq kalit sahifani buzmasin (boshqa sir bilan shifrlangan bo'lishi mumkin)
        return ""


def is_live(row: AiSharedProvider) -> bool:
    """Provayder suhbatda ishlatilishi mumkinmi: faol, tasdiqlangan va kaliti ochiladi."""
    return bool(row.is_active) and (row.review_state or PLATFORM) in LIVE_STATES and bool(key_of(row))


async def rows(control: AsyncSession, *, include_deleted: bool = False) -> list[AiSharedProvider]:
    q = select(AiSharedProvider)
    if not include_deleted:
        q = q.where(AiSharedProvider.deleted_at.is_(None))
    return list((await control.execute(q.order_by(AiSharedProvider.is_default.desc(), AiSharedProvider.id))).scalars().all())


async def active(control: AsyncSession) -> list[AiSharedProvider]:
    """Suhbatda ishlatiladigan umumiy provayderlar: faol, tasdiqlangan va kaliti ochiladigan."""
    return [row for row in await rows(control) if is_live(row)]


async def get(control: AsyncSession, provider_id: int) -> Optional[AiSharedProvider]:
    return next((r for r in await rows(control) if r.id == provider_id), None)


async def use_row(control: AsyncSession, tid: int) -> Optional[AiSharedUse]:
    return (await control.execute(select(AiSharedUse).where(AiSharedUse.tenant_id == tid))).scalar_one_or_none()


async def usable(control: AsyncSession, tid: int, *, own_ids: Optional[set[int]] = None) -> list[AiSharedProvider]:
    """Kompaniya ishlatadigan va hozir tirik umumiy provayderlar (bo'sh ro'yxat — foydalanmaydi).
    `enabled()` ning o'zi shu ro'yxatga tayanadi — ikki marta o'qilmaydi.

    Ikki xil ulashish:
      * oddiy (restricted=False) — eski xatti-harakat: kompaniya `ai_shared_uses.enabled` qilsa, hamma
        faol umumiy provayderlar;
      * aniq biriktirilgan (restricted=True) — SUPERADMIN tanlagan kompaniyalar: `shared_all` (barchasi) yoki
        `ai_shared_grants` (kompaniya × provayder) bo'lsa ishlatiladi, kompaniya «umumiy»ni yoqishi shart emas.

    Kompaniyaning O'Z taklifi/biriktirmasi ro'yxatga ikki nusxa bo'lib kirmaydi: `own_ids` — kompaniyaning
    tirik provayder id lari; o'z provayderini o'chirsa (`own_ids` dan chiqadi), nusxa ko'rinadi."""
    row = await use_row(control, tid)
    legacy = bool(row is not None and row.enabled)
    grants = await granted_provider_ids(control, tid)
    out: list[AiSharedProvider] = []
    for r in await active(control):
        if r.source_tenant_id == tid and (own_ids is None or r.source_provider_id in own_ids):
            continue
        if bool(getattr(r, "restricted", False)):
            allowed = bool(getattr(r, "shared_all", False)) or r.id in grants
        else:
            allowed = legacy or r.id in grants
        if allowed:
            out.append(r)
    return out


async def enabled(control: AsyncSession, tid: int) -> bool:
    """Kompaniya umumiy provayderni yoqganmi (umumiy provayder faol bo'lmasa — `False`)."""
    return bool(await usable(control, tid))


async def use_shared(control: AsyncSession, tid: int, *, created_by: Optional[int] = None,
                     created_by_name: str = "") -> AiSharedUse:
    """Kompaniya umumiy provayderni yoqadi (chaqiruvchi commit qiladi)."""
    row = await use_row(control, tid)
    if row is None:
        row = AiSharedUse(tenant_id=tid, created_by=created_by, created_by_name=created_by_name or None)
        control.add(row)
    row.enabled, row.enabled_at, row.disabled_at = True, datetime.now(), None
    if created_by_name:
        row.created_by_name = created_by_name
    await control.flush()
    return row


async def use_own(control: AsyncSession, tid: int) -> bool:
    """Kompaniya umumiy provayderdan chiqadi. Qator qoladi (`enabled=False`) — nima tanlagani ko'rinib turadi.
    True — ilgari yoqilgan bo'lsa."""
    row = await use_row(control, tid)
    if row is None or not row.enabled:
        return False
    row.enabled, row.disabled_at = False, datetime.now()
    await control.flush()
    return True


async def used_companies(control: AsyncSession) -> list[dict]:
    """Umumiy provayderni tanlagan kompaniyalar — SUPERADMIN sahifasi uchun (nom markaziy reestrdan)."""
    from config import tenancy

    uses = (await control.execute(select(AiSharedUse).order_by(AiSharedUse.tenant_id))).scalars().all()
    if not uses:
        return []
    names = {int(i): n for i, n in (await control.execute(
        select(tenancy.Tenant.id, tenancy.Tenant.name).where(tenancy.Tenant.id.in_({u.tenant_id for u in uses})))).all()}
    return [{"tenant_id": u.tenant_id, "name": names.get(u.tenant_id) or f"Kompaniya #{u.tenant_id}",
             "enabled": bool(u.enabled), "enabled_at": u.enabled_at, "disabled_at": u.disabled_at,
             "by": u.created_by_name or ""} for u in uses]


# --------------------------------------------------------------------------- kompaniya taklifi

async def tenant_names(control: AsyncSession, tenant_ids) -> dict[int, str]:
    """Kompaniya nomlari — markaziy reestrdan (o'chirilgani ham qoladi: «#id» bilan ko'rsatiladi)."""
    from config import tenancy

    ids = {int(t) for t in tenant_ids if t}
    if not ids:
        return {}
    return {int(i): n for i, n in (await control.execute(
        select(tenancy.Tenant.id, tenancy.Tenant.name).where(tenancy.Tenant.id.in_(ids)))).all()}


async def by_source(control: AsyncSession, tid: int, provider_id: int, *, include_deleted: bool = False) -> Optional[AiSharedProvider]:
    """Kompaniyaning bitta provayderi uchun umumiy yozuv (bo'lsa) — qayta taklif qilishda yangilanadi."""
    rows_ = await rows(control, include_deleted=include_deleted)
    return next((r for r in rows_ if r.source_tenant_id == tid and r.source_provider_id == provider_id), None)


# --------------------------------------------------------------------------- aniq kompaniyalarga biriktirish

async def granted_provider_ids(control: AsyncSession, tid: int) -> set[int]:
    """Kompaniyaga `ai_shared_grants` orqali ochilgan provayder id lari."""
    if not tid:
        return set()
    rows_ = (await control.execute(select(AiSharedGrant.provider_id).where(
        AiSharedGrant.tenant_id == int(tid), AiSharedGrant.enabled.is_(True)))).scalars().all()
    return {int(x) for x in rows_}


async def grants_for_provider(control: AsyncSession, provider_id: int) -> list[AiSharedGrant]:
    return list((await control.execute(select(AiSharedGrant).where(
        AiSharedGrant.provider_id == int(provider_id)).order_by(AiSharedGrant.tenant_id))).scalars().all())


async def all_grants(control: AsyncSession) -> dict[int, set[int]]:
    """{provider_id: {tenant_id, …}} — catalog/sahifa uchun bir so'rovda."""
    out: dict[int, set[int]] = {}
    rows_ = (await control.execute(select(AiSharedGrant).where(AiSharedGrant.enabled.is_(True)))).scalars().all()
    for g in rows_:
        out.setdefault(int(g.provider_id), set()).add(int(g.tenant_id))
    return out


async def _replace_grants(control: AsyncSession, provider_id: int, tenant_ids: set[int], by_name: str = "") -> None:
    await control.execute(delete(AiSharedGrant).where(AiSharedGrant.provider_id == int(provider_id)))
    for tid in sorted({int(t) for t in tenant_ids if t}):
        control.add(AiSharedGrant(provider_id=int(provider_id), tenant_id=tid, enabled=True, created_by=by_name or None))
    await control.flush()


async def direct_share(control: AsyncSession, source_tid: int, source_provider_id: int, *, kind: str, title: str,
                       model: str, base_url: str = "", api_key: str = "", price_in=None, price_out=None,
                       price_cache=None, all_companies: bool = False, tenant_ids=None, mode: str = "set",
                       by_name: str = "") -> AiSharedProvider:
    """SUPERADMIN boshqa kompaniya (yoki joriy kompaniya) provayderini tanlangan kompaniyalarga biriktiradi.

    `mode="add"` — mavjud ro'yxatga qo'shadi (masalan «joriy kompaniyaga biriktirish»);
    `mode="set"` — aniq ro'yxatni almashtiradi (bo'sh ro'yxat — ulashishni to'xtatish).
    `all_companies=True` — barcha (kelajakdagi ham) kompaniyalar uchun ochiq.
    """
    wanted = {int(t) for t in (tenant_ids or []) if t}
    row = await by_source(control, source_tid, source_provider_id, include_deleted=True)
    if row is None:
        if len(await rows(control)) >= MAX_SHARED:
            raise ValueError(f"Ko'pi bilan {MAX_SHARED} ta umumiy provayder bo'lishi mumkin — administratorga murojaat qiling")
        row = AiSharedProvider(kind=kind, title=clean_title(title), api_key_enc="", model=model,
                               source_tenant_id=source_tid, source_provider_id=source_provider_id,
                               is_active=True, is_default=False, created_by=by_name or None,
                               review_state=PLATFORM, restricted=True, shared_all=bool(all_companies))
        control.add(row)
    apply_fields(row, kind=kind, title=title, model=model, base_url=base_url, api_key=api_key,
                 price_in=price_in, price_out=price_out, price_cache=price_cache, is_active=True,
                 is_default=bool(row.is_default))
    row.source_tenant_id, row.source_provider_id = source_tid, source_provider_id
    row.review_state, row.restricted, row.deleted_at = PLATFORM, True, None
    await control.flush()
    if mode == "add":
        if bool(getattr(row, "shared_all", False)):
            return row
        existing = {int(g.tenant_id) for g in await grants_for_provider(control, row.id) if g.enabled}
        wanted = existing | wanted
        row.shared_all = False
    else:
        row.shared_all = bool(all_companies)
    if all_companies:
        await _replace_grants(control, row.id, set(), by_name)
    else:
        await _replace_grants(control, row.id, wanted, by_name)
    if not row.shared_all and not wanted:
        # hech kimga ulashilmagan — yozuvni soft-delete qilamiz (kalit qoladi, lekin ishlamaydi)
        row.deleted_at, row.is_active = datetime.now(), False
    await control.flush()
    return row


async def tenant_options(control: AsyncSession) -> list[dict]:
    """Kompaniyalar ro'yxati — SUPERADMIN ulashish tanlovi uchun (markaziy reestr)."""
    from config import tenancy

    rows_ = (await control.execute(select(tenancy.Tenant.id, tenancy.Tenant.name, tenancy.Tenant.status)
                                   .order_by(tenancy.Tenant.name, tenancy.Tenant.id))).all()
    return [{"id": int(i), "name": n or f"Kompaniya #{i}", "status": s or "active"} for i, n, s in rows_]


async def offer(control: AsyncSession, tid: int, *, provider_id: int, kind: str, title: str, model: str,
                base_url: str = "", api_key: str = "", price_in=None, price_out=None, price_cache=None,
                by_name: str = "") -> AiSharedProvider:
    """Kompaniya o'z provayderini boshqa kompaniyalarga taklif qiladi (chaqiruvchi commit qiladi).

    Kalit markaziy bazaga **ko'chiriladi** (shu bazada shifrlanadi) — kompaniya keyin o'z provayderini o'chirsa ham
    umumiy yozuv ishlayveradi. Har taklif SUPERADMIN tasdig'ini kutadi (`PENDING`): kalit egasi kompaniya bo'lgani
    uchun uning sarfi boshqa kompaniyalar tomonidan avtomatik ishlatilmasligi kerak."""
    row = await by_source(control, tid, provider_id)
    if row is None:
        if len(await rows(control)) >= MAX_SHARED:
            raise ValueError(f"Ko'pi bilan {MAX_SHARED} ta umumiy provayder bo'lishi mumkin — administratorga murojaat qiling")
        row = AiSharedProvider(kind=kind, title=clean_title(title), api_key_enc="", model=model,
                               source_tenant_id=tid, source_provider_id=provider_id, is_active=True, is_default=False,
                               created_by=by_name or None)
        control.add(row)
    apply_fields(row, kind=kind, title=title, model=model, base_url=base_url, api_key=api_key,
                 price_in=price_in, price_out=price_out, price_cache=price_cache, is_active=True,
                 is_default=bool(row.is_default))
    # HAR taklif va HAR tahrir tasdiqni kutadi: kalit egasi kompaniya bo'lgani uchun yangi kalit / model boshqa
    # kompaniyalarga JIMGINA yetib bormasin (tasdiqlangandan keyingina ishlaydi).
    row.review_state, row.deleted_at = PENDING, None
    await control.flush()
    return row


async def withdraw(control: AsyncSession, tid: int, provider_id: int) -> Optional[AiSharedProvider]:
    """Kompaniya taklifini qaytarib oladi — boshqa kompaniyalarda ishlatilmaydi (yozuv qoladi)."""
    row = await by_source(control, tid, provider_id)
    if row is None:
        return None
    row.review_state, row.is_active = WITHDRAWN, False
    await control.flush()
    return row


async def review(control: AsyncSession, row: AiSharedProvider, approve: bool) -> AiSharedProvider:
    """SUPERADMIN qarori: tasdiqlash yoki rad etish (yozuv o'chirilmaydi)."""
    row.review_state = APPROVED if approve else REJECTED
    row.is_active = bool(approve)
    if approve and not any(r.is_default for r in await rows(control) if r.id != row.id):
        row.is_default = True
    await control.flush()
    return row


async def detach(control: AsyncSession, row: AiSharedProvider) -> AiSharedProvider:
    """Kompaniya taklifini platforma provayderiga aylantiradi: manba uziladi — kompaniya o'z provayderini
    o'chirsa / tahrirlasa ham umumiy yozuv o'zgarmaydi."""
    row.source_tenant_id, row.source_provider_id = None, None
    row.review_state = PLATFORM
    await control.flush()
    return row


# --------------------------------------------------------------------------- saqlash (SUPERADMIN)

def clean_title(value: str) -> str:
    return " ".join(str(value or "").split())[:120]


def store_key(raw: str) -> str:
    return encrypt_key(raw.strip())


def apply_fields(row: AiSharedProvider, *, kind: str, title: str, model: str, base_url: str, api_key: str = "",
                 price_in=None, price_out=None, price_cache=None, is_active: bool = True, is_default: bool = False) -> None:
    """Provayder qatorini to'ldiradi. `api_key` bo'sh — avvalgi kalit saqlanadi."""
    row.kind, row.title, row.model = kind, clean_title(title), str(model or "").strip()[:160]
    row.base_url = (base_url or "").strip()[:300] or None
    if api_key.strip():
        row.api_key_enc = store_key(api_key)
    row.price_in, row.price_out, row.price_cache = price_in, price_out, price_cache
    row.is_active, row.is_default = bool(is_active), bool(is_default)
