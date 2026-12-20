"""Admin panel «MX Agent» — AI chat sahifasi (`/retail-admin/ai`).

Suhbatlar ro'yxati, xabar yuborish (javob NDJSON hodisalar oqimi bilan keladi), yozadigan amallarni tasdiqlash va
AI provayderlar sozlamasi. Mantiq `apps/ai_chat/` da: `agent` (yurish), `tools` (vositalar), `scope` (rol doirasi),
`actions` (panel amallari), `providers` (ChatGPT, Claude, DeepSeek, Deploy, Gemini…).

Kim nima qiladi:
  * suhbat — `ai` bo'limini ko'radigan har rol; yordamchi shu rolning ruxsatlari doirasida ishlaydi;
  * provayder qo'shish / o'zgartirish — SUPERADMIN va ADMIN; manzilni (base URL) o'zgartirish va «Boshqa (OpenAI
    formati)» — faqat SUPERADMIN (server o'sha manzilga so'rov yuboradi);
  * suhbat faqat egasiga ko'rinadi.

Yurish fon vazifasida ishlaydi va hodisalarni navbatga qo'yadi: brauzer uzilsa ham javob oxirigacha tayyorlanadi va
bazaga yoziladi — sahifa qayta ochilganda ko'rinadi.

Shu modulda yana: fayl biriktirish (`/ai/upload`, `/ai/files/{id}`), saqlangan so'rovlar (`/ai/prompts*`), Excel
eksport (`/ai/steps/{id}/export` — o'qilgan natija to'liq, `/ai/messages/{id}/export` — javobdagi jadval), hamma
kutayotgan amalni birdan tasdiqlash (`/ai/actions/decide-all`), javobni to'xtatish (`/ai/chats/{id}/stop`), ovozli savol
(`/ai/voice` — ovoz → matn, faqat mahalliy tinyasr, `apps/ai_chat/voice.py`; eski `/ai/voice/settings` moslik uchun).
Xarajatlar, tekshiruv izi va rejalar —
`ai_manage_pages.py`.

Sahifadan turib so'rash (`apps/ai_chat/page_context.py`): har admin sahifasidagi suzuvchi tugma yon panelda shu sahifani
`?embed=1&page=<manzil>&h=<sarlavha>` bilan ochadi — admin menyusiz ixcham ko'rinish (`base.html` → `embed`); xabar shu
sahifa bilan boradi (`/ai/send` → `context`, ruxsat shu yerda qayta tekshiriladi).
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
from datetime import datetime
from typing import Any, Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.ai_chat import (agent, charts, files as ai_files, gapiring_tts, learning, modes as ai_modes, page_context, privacy,
                          providers, shared as ai_shared, tinyasr, tools, usage, voice)
from apps.ai_chat.models import AiChat, AiFile, AiMessage, AiPrompt, AiProvider
from apps.ai_chat.scope import Scope, owner_id, scoped_export
from apps.apikey.service import decrypt_key, encrypt_key
from apps.retail_admin import ai_assistant as ai_docs
from apps.retail_admin.di import get_admin_user, is_superadmin, role_value
from apps.retail_admin.routes import _cid, _render, _xlsx_response
from apps.user.models import User
from config import tenancy
from config.database import get_async_session, get_control_session
from config.tasks import spawn

router = APIRouter(prefix="/retail-admin", include_in_schema=False)

ENV_GEMINI, ENV_GROQ = -1, -2      # bazada yo'q, muhit / eski sozlamadan olinadigan provayderlar
SHARED_BASE = -100                 # umumiy (platforma) provayderlar: id = SHARED_BASE - ai_shared_providers.id
MANAGE_ROLES = ("SUPERADMIN", "ADMIN")
MAX_CHATS = 200
MAX_PROMPTS = 100

SUGGESTIONS = {
    "sales": ["Bugungi sotuvlar summasi va cheklar soni qancha?", "Oxirgi 7 kunda kunlar bo'yicha tushumni ko'rsat",
              "Shu oyda eng ko'p sotilgan 10 ta tovar"],
    "warehouses": ["Qaysi tovarlarning qoldig'i tugagan?", "Kam qolgan tovarlar ro'yxatini ber",
                   "Oxirgi 3 kunda omborlarda qanday harakatlar bo'ldi?"],
    "products": ["Narxi kiritilmagan tovarlar nechta?", "Rasmi yo'q tovarlarni ko'rsat"],
    "customers": ["Eng katta qarzdor mijozlar kimlar?", "Shu oyda nechta yangi mijoz qo'shildi?"],
    "sync": ["1C bilan sinxronizatsiyada oxirgi xatolar qanday?", "1C navbatida nechta yozuv kutmoqda?"],
    "promotions": ["Hozir qaysi aksiyalar faol?"],
    "api-docs": ["1C dan qoldiqni qanday yuboraman?", "Integratsiyani qayerdan boshlayman?"],
}
SUPER_SUGGESTIONS = ["Oxirgi API xatolarini ko'rib chiq va sababini tushuntir", "Tizim holatini tekshir: nimada muammo bor?"]


def can_manage(user: User, scope: Scope) -> bool:
    """AI provayderlarini / cheklovlarni sozlash. Markaziy superadmin uchun egasi bu imkoniyatni o'chira oladi
    (`apps/superadmin/policy.py` kaliti `ai_providers`)."""
    from apps.superadmin import policy

    return role_value(user) in MANAGE_ROLES and scope.can_act and policy.may(user, "ai_providers")


# --------------------------------------------------------------------------- provayderlar

def _mask(key: str) -> str:
    return (key[:4] + "…" + key[-4:]) if len(key) > 10 else ("•" * len(key) if key else "")


def _reveal(row: AiProvider) -> str:
    try:
        return decrypt_key(row.api_key_enc)
    except Exception:  # noqa: BLE001 — kalit boshqa JWT siri bilan shifrlangan bo'lishi mumkin
        return ""


async def _rows(session: AsyncSession, user: User) -> list[AiProvider]:
    q = select(AiProvider).where(AiProvider.deleted_at.is_(None))
    cid = _cid(user)
    if cid is not None:
        q = q.where((AiProvider.company_id == cid) | AiProvider.company_id.is_(None))
    return list((await session.execute(q.order_by(AiProvider.is_default.desc(), AiProvider.id))).scalars().all())


async def _env_configs(session: AsyncSession, user: User) -> list[providers.ProviderConfig]:
    """Sozlanmagan bo'lsa ham ishlashi uchun: «API hujjatlari» yordamchisining Gemini kaliti va serverdagi Groq kaliti."""
    out = []
    legacy = await ai_docs.resolve_config(session, _cid(user))
    if legacy.configured:
        title = "Gemini — API hujjatlari kaliti" if legacy.source == "tenant" else "Gemini — server kaliti"
        out.append(providers.ProviderConfig(kind="gemini", api_key=legacy.api_key, model=legacy.model, id=ENV_GEMINI, title=title))
    groq = os.environ.get("GROQ_API_KEY", "").strip()
    if groq:
        out.append(providers.ProviderConfig(kind="groq", api_key=groq, model=providers.KINDS["groq"].models[0], id=ENV_GROQ,
                                            title="Groq — server kaliti"))
    return out


def _shared_id(provider_id: int) -> int:
    """Umumiy provayderning suhbatdagi id si (`ai_providers` id lari bilan to'qnashmasin — manfiy)."""
    return SHARED_BASE - int(provider_id)


def _shared_cfg(row: ai_shared.AiSharedProvider) -> providers.ProviderConfig:
    return providers.ProviderConfig(kind=row.kind, api_key=ai_shared.key_of(row), model=row.model, base_url=row.base_url or "",
                                    id=_shared_id(row.id), title=row.title, price_in=row.price_in, price_out=row.price_out,
                                    price_cache=row.price_cache, shared=True)


async def _shared_configs(control: AsyncSession | None = None, own_ids: set[int] | None = None) -> list[providers.ProviderConfig]:
    """Kompaniya umumiy provayderdan foydalanadi (`ai_shared_uses.enabled`) — faol umumiy provayderlar.
    Control sessiyasi berilmasa — yangi sessiya (xato jimgina yutiladi: umumiy provayder yo'qligi suhbatni buzmaydi).
    `own_ids` — kompaniyaning tirik provayder id lari (o'z taklifi ikki marta ko'rinmasin)."""
    tid = tenancy.current_tenant_id()
    if tid is None:
        return []
    try:
        if control is not None:
            return [_shared_cfg(r) for r in await ai_shared.usable(control, tid, own_ids=own_ids)]
        async with tenancy.control_session() as own:
            return [_shared_cfg(r) for r in await ai_shared.usable(own, tid, own_ids=own_ids)]
    except Exception:  # noqa: BLE001 — markaziy baza yopiq bo'lsa ham suhbat o'z provayderi bilan ishlayveradi
        return []


def _shared_visible(row: ai_shared.AiSharedProvider, tid: int | None, own_ids: set[int]) -> bool:
    """Umumiy provayder kompaniya ro'yxatida ko'rinadimi.

    Boshqa kompaniya taklifi — har doim. O'Z taklifi — faqat o'z provayderi endi o'z bazasida turmagan bo'lsa
    (o'chirilgan): aks holda bir xil kalit ikki qatorda ko'rinardi, kalit egasi esa o'z provayderidan foydalanadi."""
    return row.source_tenant_id != tid or (row.source_provider_id not in own_ids)


def _cfg(row: AiProvider) -> providers.ProviderConfig:
    return providers.ProviderConfig(kind=row.kind, api_key=_reveal(row), model=row.model, base_url=row.base_url or "",
                                    id=row.id, title=row.title, price_in=row.price_in, price_out=row.price_out,
                                    price_cache=row.price_cache)

def _shared_out(row: ai_shared.AiSharedProvider) -> dict:
    """Kompaniya ro'yxatidagi umumiy provayder: kalit va manzil KO'RSATILMAYDI (platformaniki), standart belgisi
    kompaniyaning o'z provayderlarida qoladi — shuning uchun `is_default` ham berilmaydi."""
    spec = providers.KINDS.get(row.kind) or providers.KINDS["custom"]
    return {"id": _shared_id(row.id), "kind": row.kind, "kind_title": spec.title, "title": row.title, "model": row.model,
            "base_url": "", "key": "", "is_default": False, "is_active": bool(row.is_active),
            "models": row.models or list(spec.models), "editable": False, "shared": True,
            "granted": bool(getattr(row, "restricted", False)),
            "price_in": _price_out(row.price_in), "price_out": _price_out(row.price_out), "price_cache": _price_out(row.price_cache)}


async def _company_provider_catalog(control: AsyncSession, current_tid: int | None) -> dict:
    """SUPERADMIN uchun: barcha kompaniyalarning AI provayderlari (kalit niqobda) + markaziy ulashish holati.

    Har kompaniya bazasidan `ai_providers` o'qiladi (bir vaqtda ko'pi bilan 6 ta ulanish); biror kompaniya
    bazasi yopiq / ko'chirilayotgan bo'lsa — o'sha kompaniya o'tkazib yuboriladi, qolganlari ko'rinadi."""
    tenants = await ai_shared.tenant_options(control)
    shared_rows = await ai_shared.rows(control)
    by_source: dict[tuple[int, int], ai_shared.AiSharedProvider] = {}
    for sh in shared_rows:
        if sh.source_tenant_id and sh.source_provider_id:
            by_source.setdefault((int(sh.source_tenant_id), int(sh.source_provider_id)), sh)
    grants = await ai_shared.all_grants(control)
    sem = asyncio.Semaphore(6)

    async def load(t):
        async with sem:
            try:
                async with tenancy.tenant_session(t["id"]) as store:
                    rows_ = (await store.execute(
                        select(AiProvider).where(AiProvider.deleted_at.is_(None))
                        .order_by(AiProvider.is_default.desc(), AiProvider.id))).scalars().all()
                    return t, list(rows_)
            except Exception:  # noqa: BLE001 — bitta kompaniya bazasi yopiq bo'lsa qolganlari ko'rinsin
                return t, []

    results = await asyncio.gather(*(load(t) for t in tenants)) if tenants else []
    items: list[dict] = []
    for t, rows_ in results:
        for r in rows_:
            spec = providers.KINDS.get(r.kind) or providers.KINDS["custom"]
            sh = by_source.get((int(t["id"]), int(r.id)))
            share = None
            if sh is not None:
                share = {"id": sh.id, "restricted": bool(getattr(sh, "restricted", False)),
                         "shared_all": bool(getattr(sh, "shared_all", False)),
                         "tenant_ids": sorted(int(x) for x in grants.get(sh.id, set())),
                         "state": sh.review_state or ai_shared.PLATFORM, "live": ai_shared.is_live(sh)}
            items.append({
                "tenant_id": int(t["id"]), "company_name": t["name"], "provider_id": int(r.id),
                "kind": r.kind, "kind_title": spec.title, "title": r.title, "model": r.model,
                "key": _mask(_reveal(r)), "is_default": bool(r.is_default), "is_active": bool(r.is_active),
                "shared": share,
            })
    return {"current_tenant_id": current_tid, "companies": tenants, "providers": items}


async def available(session: AsyncSession, user: User, control: AsyncSession | None = None) -> list[providers.ProviderConfig]:
    """Suhbatda tanlash mumkin bo'lgan provayderlar: bazadagi faollari (standart birinchi), umumiy
    provayderlari — kompaniya yoqqan bo'lsa, keyin muhitdagilar."""
    rows = [r for r in await _rows(session, user) if r.is_active]
    return [_cfg(r) for r in rows] + await _shared_configs(control, {r.id for r in rows}) + await _env_configs(session, user)


async def pick(session: AsyncSession, user: User, provider_id: Any, model: Any) -> providers.ProviderConfig | None:
    configs = await available(session, user)
    if not configs:
        return None
    try:
        wanted = int(provider_id)
    except (TypeError, ValueError):
        wanted = None
    cfg = next((c for c in configs if c.id == wanted), configs[0])
    model = str(model or "").strip()[:160]
    if model:
        cfg.model = model
    return cfg


def _provider_out(row: AiProvider) -> dict:
    spec = providers.KINDS.get(row.kind) or providers.KINDS["custom"]
    return {"id": row.id, "kind": row.kind, "kind_title": spec.title, "title": row.title, "model": row.model,
            "base_url": row.base_url or "", "key": _mask(_reveal(row)), "is_default": bool(row.is_default),
            "is_active": bool(row.is_active), "models": row.models or list(spec.models), "editable": True, "shared": False,
            "offer": "", "offer_label": "",
            "price_in": _price_out(row.price_in), "price_out": _price_out(row.price_out), "price_cache": _price_out(row.price_cache)}


def _price_out(value) -> str:
    return "" if value is None else format(value.normalize(), "f")


def _env_out(cfg: providers.ProviderConfig) -> dict:
    return {"id": cfg.id, "kind": cfg.kind, "kind_title": cfg.spec.title, "title": cfg.title, "model": cfg.model, "base_url": "",
            "key": _mask(cfg.api_key), "is_default": False, "is_active": True, "models": list(cfg.spec.models), "editable": False,
            "shared": bool(cfg.shared)}


def _kinds_out(superadmin: bool) -> list[dict]:
    return [{"key": k.key, "title": k.title, "models": list(k.models), "key_hint": k.key_hint, "note": k.note,
             "base_url": k.base_url, "needs_url": k.key == "custom"}
            for k in providers.KINDS.values() if superadmin or k.key != "custom"]


# --------------------------------------------------------------------------- SUPERADMIN: kompaniyalararo ulashish

def _super_ai_ok(user: User) -> bool:
    """Kompaniyalararo AI ulashishni faqat SUPERADMIN (va `ai_providers` ruxsati bor superadmin) boshqaradi."""
    from apps.superadmin import policy

    return bool(is_superadmin(user) and policy.may(user, "ai_providers"))


@router.get("/ai/providers/catalog")
async def ai_providers_catalog(control: AsyncSession = Depends(get_control_session), user: User = Depends(get_admin_user)):
    """SUPERADMIN uchun barcha kompaniyalarning provayderlari (kalit niqobda) va ularning ulashish holati.
    Dialogda «boshqa kompaniya provayderini tanlab, joriy kompaniyaga biriktirish» va «bir nechta kompaniyaga
    ulashish» shu ro'yxatdan ishlaydi."""
    if not _super_ai_ok(user):
        return JSONResponse({"error": "Kompaniyalararo AI ulashishni faqat SUPERADMIN boshqaradi"}, status_code=403)
    return JSONResponse(await _company_provider_catalog(control, tenancy.current_tenant_id()))


@router.post("/ai/providers/share")
async def ai_provider_share(request: Request, control: AsyncSession = Depends(get_control_session),
                            user: User = Depends(get_admin_user)):
    """SUPERADMIN boshqa (yoki joriy) kompaniya provayderini tanlangan kompaniyalarga biriktiradi.

    Tana: `{source_tenant_id?, source_provider_id, all?, tenant_ids?, mode?}`.
      * `all=True` — barcha kompaniyalar (keyin yaratilganlari ham) uchun ochiq;
      * `tenant_ids=[…]` — aniq kompaniyalar; `mode="add"` — mavjudlarga qo'shadi, `"set"` — almashtiradi;
      * bo'sh ro'yxat (all=False) — ulashishni to'xtatadi (provayder manbada qoladi).
    Kalit markaziy bazada shifrlanadi va tanlangan kompaniyalarga ko'rinadi (kompaniya kalitni ko'rmaydi)."""
    if not _super_ai_ok(user):
        return JSONResponse({"error": "Kompaniyalararo AI ulashishni faqat SUPERADMIN boshqaradi"}, status_code=403)
    data = await _json(request)
    tid = tenancy.current_tenant_id()
    try:
        source_tid = int(data.get("source_tenant_id") or tid or 0)
        provider_id = int(data.get("source_provider_id") or data.get("provider_id") or 0)
    except (TypeError, ValueError):
        return JSONResponse({"error": "Kompaniya yoki provayder noto'g'ri"}, status_code=400)
    if not source_tid or not provider_id:
        return JSONResponse({"error": "Avval kompaniya va provayderni tanlang"}, status_code=400)
    try:
        async with tenancy.tenant_session(source_tid) as store:
            row = (await store.execute(select(AiProvider).where(AiProvider.id == provider_id,
                                                                 AiProvider.deleted_at.is_(None)))).scalar_one_or_none()
    except Exception:  # noqa: BLE001
        await control.rollback()
        return JSONResponse({"error": "Manba kompaniyasi yoki provayder topilmadi"}, status_code=404)
    if row is None:
        return JSONResponse({"error": "Provayder topilmadi"}, status_code=404)
    key = _reveal(row)
    if not key:
        return JSONResponse({"error": "Provayder kaliti ochilmadi — manba kompaniyada kalitni qayta kiriting"}, status_code=400)
    all_companies = bool(data.get("all"))
    mode = "add" if str(data.get("mode") or "") == "add" else "set"
    wanted: set[int] = set()
    if not all_companies:
        try:
            wanted = {int(x) for x in (data.get("tenant_ids") or []) if str(x).strip()}
        except (TypeError, ValueError):
            return JSONResponse({"error": "Kompaniyalar ro'yxati noto'g'ri"}, status_code=400)
        valid = {c["id"] for c in await ai_shared.tenant_options(control)}
        unknown = wanted - valid
        if unknown:
            return JSONResponse({"error": "Kompaniya topilmadi: " + ", ".join(str(x) for x in sorted(unknown))}, status_code=400)
    try:
        shared_row = await ai_shared.direct_share(
            control, source_tid, provider_id, kind=row.kind, title=row.title, model=row.model,
            base_url=row.base_url or "", api_key=key, price_in=row.price_in, price_out=row.price_out,
            price_cache=row.price_cache, all_companies=all_companies, tenant_ids=wanted, mode=mode,
            by_name=user.username)
        await control.commit()
    except ValueError as e:
        await control.rollback()
        return JSONResponse({"error": str(e)}, status_code=400)
    except Exception as e:  # noqa: BLE001 — markaziy baza xatosi
        await control.rollback()
        return JSONResponse({"error": f"Ulashish saqlanmadi: {str(e)[:200]}"}, status_code=500)
    grants = sorted(int(g.tenant_id) for g in await ai_shared.grants_for_provider(control, shared_row.id) if g.enabled)
    return JSONResponse({"ok": True, "shared": {
        "id": shared_row.id, "title": shared_row.title, "model": shared_row.model,
        "restricted": bool(getattr(shared_row, "restricted", False)),
        "shared_all": bool(getattr(shared_row, "shared_all", False)),
        "tenant_ids": grants, "deleted": bool(shared_row.deleted_at), "live": ai_shared.is_live(shared_row),
    }})


# --------------------------------------------------------------------------- sahifa va holat

def _suggestions(scope: Scope, weights: dict[str, float] | None = None, frequent: list[str] | None = None) -> list[str]:
    """Bo'sh suhbatdagi tayyor savollar. O'rganish yoqilgan bo'lsa — foydalanuvchining o'zi ko'p beradigan savollari
    birinchi, bo'limlar esa u ko'p ishlaydiganidan boshlab (`learning.py`); tarixi yo'q foydalanuvchida — avvalgidek."""
    out: list[str] = list(frequent or [])
    if scope.superadmin:
        out += SUPER_SUGGESTIONS
    sections = [sec for sec in SUGGESTIONS if scope.can_view(sec)]
    if weights:
        order = {sec: i for i, sec in enumerate(sections)}
        sections.sort(key=lambda sec: (-weights.get(sec, 0.0), order[sec]))
    for section in sections:
        out += SUGGESTIONS[section][:2]
    return list(dict.fromkeys(out))[:6]


async def _learning_state(session: AsyncSession, user: User, scope: Scope) -> dict:
    """O'rganish holati (chat sahifasi uchun): yoqilganmi, xotirada nechta eslatma, nechtasi tasdiq kutmoqda."""
    owner = owner_id(user)
    company = await learning.company_enabled(session)
    mine = await learning.user_enabled(session, owner)
    out = {"enabled": company and mine and owner is not None, "company": company, "mine": mine, "memories": 0, "proposed": 0,
           "page": "/retail-admin/ai/memory"}
    if owner is not None:
        try:
            rows = await learning.memories(session, owner, (learning.ACTIVE, learning.PROPOSED))
            out["memories"] = sum(1 for m in rows if m.status == learning.ACTIVE)
            out["proposed"] = sum(1 for m in rows if m.status == learning.PROPOSED)
        except Exception:  # noqa: BLE001 — jadval hali yo'q bo'lsa ham sahifa ochilsin
            await session.rollback()
    return out


async def _chats(session: AsyncSession, user: User) -> list[dict]:
    rows = (await session.execute(
        select(AiChat).where(AiChat.user_id == owner_id(user), AiChat.deleted_at.is_(None))
        .order_by(AiChat.last_message_at.desc().nullslast(), AiChat.id.desc()).limit(MAX_CHATS))).scalars().all()
    return [{"id": c.id, "title": c.title, "at": c.last_message_at.strftime("%d.%m %H:%M") if c.last_message_at else "",
             # sahifa suhbatlarni kun bo'yicha guruhlaydi (Bugun / Kecha / …) — server vaqti, ISO
             "ts": c.last_message_at.isoformat(timespec="minutes") if c.last_message_at else "",
             "provider_id": c.provider_id, "model": c.model, "source": c.source or "CHAT"} for c in rows]


async def _own_chat(session: AsyncSession, user: User, chat_id: int) -> AiChat | None:
    return (await session.execute(select(AiChat).where(AiChat.id == chat_id, AiChat.user_id == owner_id(user),
                                                       AiChat.deleted_at.is_(None)))).scalar_one_or_none()


async def _voice_state(session: AsyncSession, user: User, configs: list[providers.ProviderConfig] | None = None,
                        refresh_local: bool = False) -> dict:
    """Ovozli savol: DOIM yoqilgan va FAQAT mahalliy tinyasr (bulutli provayder ishlatilmaydi — egasining qarori).

    Dialogda sozlama yo'q; `available` — mahalliy model tayyormi. Model serverga o'rnatilmagan bo'lsa mikrofon
    «mahalliy model yo'q» xatosini ko'rsatadi, jimgina bulutga o'tilmaydi."""
    local = await voice.local_status(refresh=refresh_local)
    return {
        "enabled": True, "available": bool(local.ready), "max_seconds": voice.MAX_SECONDS,
        "provider": voice.describe_local() if local.ready else "Mahalliy (tinyasr)",
        "fixed": True, "able": {},
        "langs": [{"key": k, "title": t} for k, t in voice.LANGS.items()],
        "engine": "local", "engines": [{"key": "local", "title": voice.ENGINES["local"]}],
        "local": {"ready": local.ready, "model": local.model, "langs": list(local.langs),
                  "error": local.error, "label": voice.describe_local()},
        "summary": voice.describe_local() if local.ready else "Mahalliy (tinyasr)",
    }


async def _state(session: AsyncSession, user: User, context: dict | None = None, context_error: str = "") -> dict:
    scope = Scope.of(user)
    rw, ro = scope.sections_text()
    learn = await _learning_state(session, user, scope)
    weights, frequent = None, None
    if learn["enabled"]:
        try:
            weights = await learning.section_weights(session, owner_id(user))
            frequent = await learning.frequent_questions(session, owner_id(user))
        except Exception:  # noqa: BLE001
            await session.rollback()
    rows = await _rows(session, user)
    manage = can_manage(user, scope)
    env = await _env_configs(session, user)
    own_ids = {r.id for r in rows if r.is_active}          # kompaniyaning tirik provayderlari (o'z taklifi ikki marta chiqmasin)
    # Umumiy va SUPERADMIN biriktirgan provayderlar: kompaniya yoqqani yoki aniq biriktirilgani — tanlovda;
    # o'chirilgani faqat SUPERADMIN sahifasida
    shared_rows: list[ai_shared.AiSharedProvider] = []
    active_rows: list[ai_shared.AiSharedProvider] = []
    usable_rows: list[ai_shared.AiSharedProvider] = []
    offered: list[dict] = []
    legacy_shared = False
    tid = tenancy.current_tenant_id()
    try:
        async with tenancy.control_session() as control:
            shared_rows = await ai_shared.rows(control)
            active_rows = [r for r in shared_rows if ai_shared.is_live(r)]
            if tid:
                use = await ai_shared.use_row(control, tid)
                legacy_shared = bool(use is not None and use.enabled)
                usable_rows = await ai_shared.usable(control, tid, own_ids=own_ids)
            if tid and manage:   # kompaniya o'z provayderini taklif qilgan bo'lsa — holati ko'rinadi
                offered = [{"provider_id": r.source_provider_id, "state": r.review_state or ai_shared.PLATFORM,
                            "state_label": ai_shared.REVIEW_LABELS.get(r.review_state or ai_shared.PLATFORM, "")}
                           for r in shared_rows if r.source_tenant_id == tid and not bool(getattr(r, "restricted", False))]
    except Exception:  # noqa: BLE001 — markaziy baza yopiq bo'lsa sahifa o'z provayderlari bilan ochiladi
        pass
    shared_visible = [r for r in usable_rows if _shared_visible(r, tid, own_ids)]
    shared_cfgs = [_shared_cfg(r) for r in shared_visible]
    shared_on = bool(shared_visible)
    granted_count = sum(1 for r in shared_visible if bool(getattr(r, "restricted", False)))
    global_available = any(_shared_visible(r, tid, own_ids) and not bool(getattr(r, "restricted", False))
                           for r in active_rows)
    offered_by_pid = {o["provider_id"]: o for o in offered}
    own_listed = []
    for r in rows:
        if not (manage or r.is_active):
            continue
        item = _provider_out(r)
        offer = offered_by_pid.get(r.id)
        item["offer"] = offer["state"] if offer else ""          # kompaniya taklif qilgan bo'lsa holati
        item["offer_label"] = offer["state_label"] if offer else ""
        own_listed.append(item)
    listed = own_listed + [_shared_out(r) for r in shared_visible] + [_env_out(c) for c in env]
    configs = [_cfg(r) for r in rows if r.is_active] + shared_cfgs + env   # `available()` bilan bir xil ro'yxat
    if not manage:   # kalit niqobi va manzil — faqat sozlay oladiganlarga
        for item in listed:
            item["key"], item["base_url"] = "", ""
    tenant = tenancy.cached_tenants().get(tid) if tid else None
    return {
        "user": {"name": user.username, "role": scope.role, "role_label": scope.role_label, "can_act": scope.can_act,
                 "superadmin": scope.superadmin, "writable": rw, "readable": ro},
        # Joriy kompaniya: SUPERADMIN menyudan almashganda sozlamalar qaysi kompaniya uchun ekani ko'rinadi
        "tenant": {"id": tid, "name": (tenant.name if tenant else "") or (f"#{tid}" if tid else "Kompaniya tanlanmagan")},
        "providers": listed, "can_manage": manage, "kinds": _kinds_out(scope.superadmin) if manage else [],
        "shared": {"enabled": shared_on, "count": len(shared_cfgs),
                   # Kartada faqat BOSHQA kompaniyalar provayderi taklif qilinadi: o'z taklifini kompaniya o'zi
                   # allaqachon o'z kaliti sifatida ishlatadi (o'z provayderi o'chirilgandagina nusxa ko'rinadi).
                   "available": global_available,
                   # oddiy «umumiy» tugmasi faqat kompaniya yoqsa/o'chirsa bo'ladigan holatda; aniq biriktirilganlar
                   # SUPERADMIN tomonidan boshqariladi
                   "can_toggle": bool(legacy_shared or global_available),
                   "legacy": legacy_shared, "granted": granted_count,
                   "total": len(shared_rows), "page": "/retail-admin/ai/shared" if scope.superadmin else "",
                   "offered": offered, "pending": sum(1 for o in offered if o["state"] == ai_shared.PENDING),
                   "max": ai_shared.MAX_SHARED},
        "chats": await _chats(session, user), "suggestions": _suggestions(scope, weights, frequent),
        "today": datetime.now().date().isoformat(),   # suhbatlar guruhi (Bugun / Kecha …) — `ts` bilan bir xil server soati
        "tools": [t.name for t in tools.specs(scope, memory=learn["enabled"])] if scope.superadmin else [],   # ichki vosita nomlari — faqat SUPERADMIN ga
        # API hujjatlari bo'limi bor rollar: integratsiya jurnali havolasi; so'rovni sinab ko'rish — yozish huquqi borlar va Integrator
        "api_docs": scope.can_view("api-docs"), "can_try": scope.can_view("api-docs") and scope.role in ("SUPERADMIN", "ADMIN", "INTEGRATOR"),
        "prompts": await _prompts(session, user), "spent": await usage.mine(session, scope),
        "privacy": privacy.level_of(await usage.get_setting(session, "privacy")),
        # Javob uslubi: tanlov (eslab qolingan) va variantlar — Oddiy / Normal / Ekspert
        "answer_mode": await ai_modes.preference(session, owner_id(user)), "answer_modes": ai_modes.options(),
        "upload": {"accept": ai_files.ACCEPT, "max_mb": ai_files.MAX_BYTES // (1024 * 1024), "max_files": ai_files.MAX_FILES_PER_MESSAGE},
        "voice": await _voice_state(session, user, configs),
        # Sahifadan turib so'rash: qaysi yozuv (yon panel `?ctx=` bilan ochganda) va shu yozuvga mos tayyor savollar
        "context": context, "context_error": context_error,
        "context_suggestions": page_context.suggestions(scope, context) if context else [],
        # Foydalanuvchini o'rganish: javobga baho, xotira kartalari, «Xotiram» sahifasi
        "learning": learn,
    }


async def _prompts(session: AsyncSession, user: User) -> list[dict]:
    """Saqlangan so'rovlar: o'ziniki va kompaniyada ulashilganlari."""
    me = owner_id(user)
    rows = (await session.execute(
        select(AiPrompt).where(AiPrompt.deleted_at.is_(None), or_(AiPrompt.user_id == me, AiPrompt.is_shared.is_(True)))
        .order_by(AiPrompt.is_shared, AiPrompt.title, AiPrompt.id).limit(MAX_PROMPTS))).scalars().all()
    manage = can_manage(user, Scope.of(user))
    return [{"id": r.id, "title": r.title, "text": r.text, "shared": bool(r.is_shared), "mine": r.user_id == me,
             "by": r.username or "", "editable": r.user_id == me or manage} for r in rows]


@router.get("/ai", response_class=HTMLResponse)
async def ai_page(request: Request, session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    """MX Agent — AI chat. `?embed=1` — admin sahifasidagi yon panel uchun ixcham ko'rinish (admin menyusiz);
    `?page=/retail-admin/…&h=<sarlavha>` — savol shu sahifa bilan boradi, `?ctx=sale:12` — shu yozuv bilan (ruxsat
    tekshiriladi); `?chat=` — suhbatni ochish; `?q=` — matn."""
    context, context_error = None, ""
    qp = request.query_params
    if qp.get("page"):
        context, context_error = await page_context.from_page(session, user, qp.get("page"), qp.get("h"))
    elif qp.get("ctx"):
        context, context_error = await page_context.resolve(session, user, qp.get("ctx"))
    state = await _state(session, user, context=context, context_error=context_error)
    try:
        open_chat = int(request.query_params.get("chat") or 0)
    except ValueError:
        open_chat = 0
    return _render(request, "ai.html", user, state=state, prefill=(request.query_params.get("q") or "")[:2000], open_chat=open_chat,
                   embed=request.query_params.get("embed") == "1")


@router.get("/ai/voice", response_class=HTMLResponse)
async def ai_voice_call_page(request: Request, session: AsyncSession = Depends(get_async_session),
                              user: User = Depends(get_admin_user)):
    """Ovozli suhbat — real vaqtda gapirish sahifasi (ovozli savol → AI javobi → ovozli javob).

    Alohida sahifa: `/retail-admin/ai` dagi tugma shu yerga olib o'tadi. Sahifada faqat mikrofonni o'chirish va
    tugatish tugmalari bor; qolgan hammasi avtomatik — tinglash, javobni oqim bilan olish, jumlama-jumla o'qish.
    Mavjud `/ai/send` oqimi ishlatiladi (`voice: true` — javob qisqa, o'zbekcha, gapirishga qulay bo'ladi), ya'ni
    ruxsatlar, cheklovlar, suhbat tarixi, vositalar va tekshiruv izi 100% avvalgidek. Yozuvchi yo'l qo'shilmaydi."""
    configs = await available(session, user)
    voice_state = await _voice_state(session, user, configs)
    cfg = await pick(session, user, None, None)
    call_state = {
        "voice": voice_state,
        "provider_id": cfg.id if cfg is not None else None,
        "model": cfg.model if cfg is not None else "",
        "provider_title": ((cfg.title or cfg.spec.title) if cfg is not None else ""),
        "ai_ready": cfg is not None,
        "can_manage": can_manage(user, Scope.of(user)),
        "send": "/retail-admin/ai/send",
        "stt": "/retail-admin/ai/voice",
        "speak": "/retail-admin/ai/voice/speak",
        "tts": gapiring_tts.status(),
        "back": "/retail-admin/ai",
        "lang": "uz",
        "server_lang": "uz",
    }
    return _render(request, "ai_voice.html", user, state=call_state)


@router.post("/ai")
async def ai_legacy_ask(question: str = Form(""), user: User = Depends(get_admin_user)):
    """Eski forma manzili (bitta savol → javob): savol yangi chatga olib o'tiladi."""
    return RedirectResponse(url="/retail-admin/ai?q=" + quote(question.strip()[:2000]), status_code=303)


@router.get("/ai/state")
async def ai_state(session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    return JSONResponse(await _state(session, user))


@router.get("/ai/chats/{chat_id}")
async def ai_chat_get(chat_id: int, session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    chat = await _own_chat(session, user, chat_id)
    if chat is None:
        return JSONResponse({"error": "Suhbat topilmadi"}, status_code=404)
    return JSONResponse({"id": chat.id, "title": chat.title, "provider_id": chat.provider_id, "model": chat.model,
                         "items": await agent.render_chat(session, chat.id, reveal=is_superadmin(user)),
                         "waiting": await agent.has_pending(session, chat.id)})


@router.post("/ai/chats/{chat_id}/rename")
async def ai_chat_rename(chat_id: int, request: Request, session: AsyncSession = Depends(get_async_session),
                         user: User = Depends(get_admin_user)):
    data = await _json(request)
    chat = await _own_chat(session, user, chat_id)
    title = " ".join(str(data.get("title") or "").split())[:200]
    if chat is None or not title:
        return JSONResponse({"error": "Suhbat topilmadi yoki nom bo'sh"}, status_code=400)
    chat.title = title
    await session.commit()
    return JSONResponse({"ok": True, "title": title})


@router.post("/ai/chats/{chat_id}/delete")
async def ai_chat_delete(chat_id: int, session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    """Suhbat ro'yxatdan olinadi (yozuvlar o'chirilmaydi — `deleted_at`)."""
    chat = await _own_chat(session, user, chat_id)
    if chat is None:
        return JSONResponse({"error": "Suhbat topilmadi"}, status_code=404)
    chat.deleted_at = datetime.now()
    await session.commit()
    return JSONResponse({"ok": True})


# --------------------------------------------------------------------------- yurish (oqim)

async def _json(request: Request) -> dict:
    try:
        data = await request.json()
    except Exception:  # noqa: BLE001
        data = {}
    return data if isinstance(data, dict) else {}


def _stream(make) -> StreamingResponse:
    """`make(store, work)` — hodisalar generatori. Fon vazifasida yuradi: mijoz uzilsa ham oxirigacha bajariladi."""
    queue: asyncio.Queue = asyncio.Queue()
    tid = tenancy.effective_tenant_id()

    async def worker():
        try:
            async with tenancy.tenant_session(tid) as store, tenancy.tenant_session(tid) as work:
                async for event in make(store, work):
                    if event is not None:
                        await queue.put(event)
        except Exception as e:  # noqa: BLE001 — kutilmagan xato ham sahifaga yetsin
            await queue.put({"type": "error", "message": f"Kutilmagan xato: {str(e)[:300] or type(e).__name__}"})
        finally:
            await queue.put(None)

    spawn(worker(), name="ai-chat-run")

    async def body():
        while True:
            event = await queue.get()
            if event is None:
                break
            yield json.dumps(event, ensure_ascii=False, default=str) + "\n"

    return StreamingResponse(body(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"})


def _ctx_factory(request: Request, user: User):
    """Yurish uchun kontekst. Foydalanuvchi va so'rovdan kerakli hamma narsa HOZIR olinadi: yurish fon vazifasida,
    so'rov sessiyasi yopilgandan keyin ishlaydi — ORM obyektiga u yerda murojaat qilib bo'lmaydi."""
    scope, app, cookies = Scope.of(user), request.app, dict(request.cookies)
    host, tid = request.headers.get("host", ""), tenancy.effective_tenant_id()

    def make(work: AsyncSession) -> tools.Ctx:
        return tools.Ctx(session=work, scope=scope, app=app, cookies=cookies, host=host, tenant_id=tid)
    return make


@router.post("/ai/send")
async def ai_send(request: Request, session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    """Xabar yuborish. Tana: {chat_id?, text, files?, provider_id?, model?, mode?, context?}. Javob — NDJSON hodisalar:
    user, thinking, delta (javob matni bo'laklari), step, assistant, action, done (yoki error). `mode` — javob uslubi
    (SIMPLE / NORMAL / EXPERT); berilmasa — foydalanuvchining eslab qolingan tanlovi. `context` — savol berilgan yozuv
    sahifasi ({kind, id}, «sale:12» yoki {kind: "page", page, heading}): ruxsat shu yerda tekshiriladi, yopiq yoki
    topilmasa — xato."""
    data = await _json(request)
    mode = ai_modes.normalize(data.get("mode")) or await ai_modes.preference(session, owner_id(user))
    text = str(data.get("text") or "").strip()
    attached = [f for f in (data.get("files") if isinstance(data.get("files"), list) else [])][:ai_files.MAX_FILES_PER_MESSAGE]
    if not text and not attached:
        return JSONResponse({"error": "Xabar bo'sh"}, status_code=400)
    context = None
    if data.get("context"):
        context, error = await page_context.resolve(session, user, data.get("context"))
        if context is None:
            return JSONResponse({"error": error}, status_code=403 if error == page_context.CLOSED else 404)
    ctx_of, uid, company_id = _ctx_factory(request, user), owner_id(user), user.company_id
    voice_mode = bool(data.get("voice"))
    page_view = str(data.get("page_view") or "")[:page_context.PAGE_VIEW_MAX] if data.get("page_view") else ""
    cfg = await pick(session, user, data.get("provider_id"), data.get("model"))
    if cfg is None:
        return JSONResponse({"error": "AI provayder ulanmagan — Sozlamalarda provayder qo'shing", "not_configured": True}, status_code=400)
    chat_id = data.get("chat_id")
    if chat_id:
        chat = await _own_chat(session, user, int(chat_id))
        if chat is None:
            return JSONResponse({"error": "Suhbat topilmadi"}, status_code=404)
    else:
        chat = AiChat(user_id=uid, company_id=company_id, title="Yangi suhbat", provider_id=cfg.id, model=cfg.model,
                      last_message_at=datetime.now())
        session.add(chat)
        await session.commit()
        await session.refresh(chat)
    cid = chat.id

    async def make(store, work):
        own = (await store.execute(select(AiChat).where(AiChat.id == cid))).scalar_one()
        yield {"type": "chat", "chat_id": cid}
        async for event in agent.run(ctx_of(work), store, own, cfg, text, files=attached, mode=mode, context=context,
                                      voice=voice_mode, page_view=page_view):
            yield event

    return _stream(make)


@router.post("/ai/mode")
async def ai_mode(request: Request, session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    """Javob uslubini eslab qolish: {mode: SIMPLE | NORMAL | EXPERT} — har foydalanuvchiga o'zi (keyingi xabarlarga)."""
    mode = ai_modes.normalize((await _json(request)).get("mode"))
    if mode is None:
        return JSONResponse({"error": "Uslub noma'lum (SIMPLE, NORMAL, EXPERT)"}, status_code=400)
    await ai_modes.remember(session, owner_id(user), mode, user.username)
    await session.commit()
    return JSONResponse({"ok": True, "mode": mode})


@router.post("/ai/chats/{chat_id}/stop")
async def ai_chat_stop(chat_id: int, session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    """Ketayotgan javobni to'xtatish: provayder oqimi uziladi, shu paytgacha kelgan matn saqlanadi. `running` — to'xtatiladigan
    yurish bor edimi (javob allaqachon tugagan bo'lsa false)."""
    chat = await _own_chat(session, user, chat_id)
    if chat is None:
        return JSONResponse({"error": "Suhbat topilmadi"}, status_code=404)
    return JSONResponse({"ok": True, "running": agent.request_stop(tenancy.effective_tenant_id(), chat.id)})


@router.post("/ai/actions/{action_id}/undo")
async def ai_action_undo(action_id: int, request: Request, session: AsyncSession = Depends(get_async_session),
                         user: User = Depends(get_admin_user)):
    """Bajarilgan amalni orqaga qaytarish. Tana: {chat_id}. Javob — JSON: {ok, action, note} yoki {ok: false, error}.
    Amal o'zgartirgan yozuvlar avvalgi holatiga qaytadi; amaldan keyin ular yana o'zgargan bo'lsa — rad etiladi."""
    data = await _json(request)
    ctx_of = _ctx_factory(request, user)
    chat = await _own_chat(session, user, int(data.get("chat_id") or 0))
    if chat is None:
        return JSONResponse({"ok": False, "error": "Suhbat topilmadi"}, status_code=404)
    async with tenancy.tenant_session(tenancy.effective_tenant_id()) as work:
        out = await agent.undo_action(ctx_of(work), session, chat, action_id)
    return JSONResponse(out, status_code=200 if out.get("ok") else 409)


@router.post("/ai/actions/decide-all")
async def ai_actions_decide_all(request: Request, session: AsyncSession = Depends(get_async_session),
                                user: User = Depends(get_admin_user)):
    """Suhbatdagi hamma kutayotgan amal bo'yicha bitta qaror. Tana: {chat_id, approve, provider_id?, model?}. NDJSON oqimi."""
    data = await _json(request)
    ctx_of = _ctx_factory(request, user)
    chat = await _own_chat(session, user, int(data.get("chat_id") or 0))
    if chat is None:
        return JSONResponse({"error": "Suhbat topilmadi"}, status_code=404)
    cfg = await pick(session, user, data.get("provider_id", chat.provider_id), data.get("model") or chat.model)
    if cfg is None:
        return JSONResponse({"error": "AI provayder ulanmagan", "not_configured": True}, status_code=400)
    approve, cid = bool(data.get("approve")), chat.id

    async def make(store, work):
        own = (await store.execute(select(AiChat).where(AiChat.id == cid))).scalar_one()
        async for event in agent.decide_all(ctx_of(work), store, own, cfg, approve):
            yield event

    return _stream(make)


@router.post("/ai/actions/{action_id}/decide")
async def ai_action_decide(action_id: int, request: Request, session: AsyncSession = Depends(get_async_session),
                           user: User = Depends(get_admin_user)):
    """Tasdiq kutayotgan amal bo'yicha qaror. Tana: {chat_id, approve, provider_id?, model?}. Javob — NDJSON oqimi."""
    data = await _json(request)
    ctx_of = _ctx_factory(request, user)
    chat = await _own_chat(session, user, int(data.get("chat_id") or 0))
    if chat is None:
        return JSONResponse({"error": "Suhbat topilmadi"}, status_code=404)
    cfg = await pick(session, user, data.get("provider_id", chat.provider_id), data.get("model") or chat.model)
    if cfg is None:
        return JSONResponse({"error": "AI provayder ulanmagan", "not_configured": True}, status_code=400)
    approve, cid = bool(data.get("approve")), chat.id

    async def make(store, work):
        own = (await store.execute(select(AiChat).where(AiChat.id == cid))).scalar_one()
        async for event in agent.decide(ctx_of(work), store, own, cfg, action_id, approve):
            yield event

    return _stream(make)


# --------------------------------------------------------------------------- provayder sozlamalari

def _draft(data: dict, user: User, existing: AiProvider | None) -> tuple[providers.ProviderConfig | None, str]:
    """Formadan provayder sozlamasi (saqlash / sinash / modellar uchun). (cfg, xato)."""
    kind = str(data.get("kind") or (existing.kind if existing else "")).strip()
    spec = providers.KINDS.get(kind)
    if spec is None:
        return None, "Provayder turi noto'g'ri"
    superadmin = is_superadmin(user)
    if kind == "custom" and not superadmin:
        return None, "«Boshqa (OpenAI formati)» provayderini faqat SUPERADMIN qo'sha oladi"
    base_url = str(data.get("base_url") or "").strip()
    if existing is not None and "base_url" not in data:
        base_url = existing.base_url or ""
    if base_url and base_url != (existing.base_url if existing else "") and not superadmin:
        return None, "Provayder manzilini (base URL) faqat SUPERADMIN o'zgartira oladi"
    if base_url and not base_url.lower().startswith(("https://", "http://")):
        return None, "Manzil https:// bilan boshlanishi kerak"
    if kind == "custom" and not base_url:
        return None, "Bu provayder uchun manzil (base URL) kerak"
    key = str(data.get("api_key") or "").strip()
    if not key and existing is not None:
        key = _reveal(existing)
    if not key:
        return None, "API kalitini kiriting"
    model = str(data.get("model") or "").strip()[:160] or (existing.model if existing else "") or (spec.models[0] if spec.models else "")
    prices = []
    for field in ("price_in", "price_out", "price_cache"):
        if field in data:
            value = usage._dec(data.get(field))
            if value is None and str(data.get(field) or "").strip():
                return None, "Narx — musbat son (1 mln token uchun AQSh dollarida), masalan 0.35"
            if value is not None and value > 100000:
                return None, "Narx juda katta"
        else:
            value = getattr(existing, field, None) if existing is not None else None
        prices.append(value)
    return providers.ProviderConfig(kind=kind, api_key=key, model=model, base_url=base_url[:300], id=existing.id if existing else 0,
                                    title=str(data.get("title") or "").strip()[:120] or (existing.title if existing else spec.title),
                                    price_in=prices[0], price_out=prices[1], price_cache=prices[2]), ""


async def _existing(session: AsyncSession, user: User, data: dict) -> AiProvider | None:
    try:
        pid = int(data.get("id") or 0)
    except (TypeError, ValueError):
        pid = 0
    if pid <= 0:
        return None
    return next((r for r in await _rows(session, user) if r.id == pid), None)


def _forbidden() -> JSONResponse:
    return JSONResponse({"error": "AI provayderlarni faqat SUPERADMIN va ADMIN sozlaydi"}, status_code=403)


@router.post("/ai/providers/save")
async def ai_provider_save(request: Request, session: AsyncSession = Depends(get_async_session),
                           control: AsyncSession = Depends(get_control_session), user: User = Depends(get_admin_user)):
    """Provayder qo'shish / o'zgartirish. Kalit bo'sh qoldirilsa avvalgisi saqlanadi; kalit shifrlab yoziladi va
    brauzerga qaytmaydi.

    Provayder boshqa kompaniyalarga taklif qilingan bo'lsa, taklif nusxasi ham yangilanadi — yangi kalit / model
    SUPERADMIN tasdig'ini qaytadan kutadi (boshqa kompaniyalar jimgina yangi kalitga o'tmaydi)."""
    if not can_manage(user, Scope.of(user)):
        return _forbidden()
    data = await _json(request)
    existing = await _existing(session, user, data)
    if data.get("id") and existing is None:
        return JSONResponse({"error": "Provayder topilmadi"}, status_code=404)
    cfg, error = _draft(data, user, existing)
    if error:
        return JSONResponse({"error": error}, status_code=400)
    if not cfg.model:
        return JSONResponse({"error": "Modelni tanlang yoki yozing"}, status_code=400)
    # Kompaniya — JORIY tanlangan tenant. SUPERADMIN kompaniya almashtirsa, yangi provayder o'sha kompaniya
    # bazasiga yozilishi kerak (avval `user.company_id` olinardi: almashgandan keyin u eski kompaniya bo'lib
    # qolardi va provayder yangi kompaniya adminiga ko'rinmasdi).
    company_id = tenancy.current_tenant_id() or user.company_id
    row = existing or AiProvider(company_id=company_id, created_by=user.username, kind=cfg.kind, title=cfg.title,
                                 api_key_enc="", model=cfg.model)
    row.kind, row.title, row.model, row.base_url = cfg.kind, cfg.title, cfg.model, cfg.base_url or None
    row.price_in, row.price_out, row.price_cache = cfg.price_in, cfg.price_out, cfg.price_cache
    row.api_key_enc = encrypt_key(cfg.api_key)
    row.is_active = bool(data.get("is_active", True if existing is None else existing.is_active))
    rows = await _rows(session, user)
    want_default = bool(data.get("is_default")) or not any(r.is_default and r.id != (existing.id if existing else 0) for r in rows)
    if want_default:
        for r in rows:
            r.is_default = False
    row.is_default = want_default
    if existing is None:
        session.add(row)
    await session.commit()
    await session.refresh(row)
    out = await _sync_offer(row, cfg, user, control)
    return JSONResponse({"ok": True, "provider": _provider_out(row), "offer": out})


async def _sync_offer(row: AiProvider, cfg: providers.ProviderConfig, user: User, control: AsyncSession | None) -> dict:
    """Provayder taklif qilingan bo'lsa — markaziy nusxani yangilaydi (tasdiqni qaytadan kutadi).
    Taklif qilinmagan bo'lsa hech narsa qilmaydi: kompaniyaning oddiy provayderi markazga chiqmaydi.

    `control` FastAPI dependency'si; to'g'ridan-to'g'ri chaqiruvda (testlar, kod) u berilmasa — o'z sessiyasi
    ochiladi. Xatosi kompaniya provayderini buzmaydi."""
    tid = tenancy.current_tenant_id()
    if tid is None:
        return {}

    async def run(store: AsyncSession) -> dict:
        shared = await ai_shared.by_source(store, tid, row.id)
        if shared is None:
            return {}
        await ai_shared.offer(store, tid, provider_id=row.id, kind=cfg.kind, title=cfg.title, model=cfg.model,
                              base_url=cfg.base_url, api_key=cfg.api_key, price_in=cfg.price_in,
                              price_out=cfg.price_out, price_cache=cfg.price_cache, by_name=user.username)
        await store.commit()
        return {"state": shared.review_state, "state_label": ai_shared.REVIEW_LABELS.get(shared.review_state, "")}

    try:
        if isinstance(control, AsyncSession):
            return await run(control)
        async with tenancy.control_session() as own:
            return await run(own)
    except Exception:  # noqa: BLE001 — markaziy baza yopiq bo'lsa kompaniya provayderi baribir saqlangan
        return {}




@router.post("/ai/providers/{provider_id}/delete")
async def ai_provider_delete(provider_id: int, session: AsyncSession = Depends(get_async_session),
                             user: User = Depends(get_admin_user)):
    """Provayderni o'chirish (soft delete). Taklif qilingan bo'lsa, umumiy nusxa QOLADI: kaliti markaziy bazada —
    boshqa kompaniyalar ishlatishda davom etadi (to'lov shu kompaniya akkauntidan ketadi, shuning uchun panelda
    «ulashilgan» holati bilan ko'rinadi va egasi taklifni qaytarib olishi mumkin)."""
    if not can_manage(user, Scope.of(user)):
        return _forbidden()
    row = next((r for r in await _rows(session, user) if r.id == provider_id), None)
    if row is None:
        return JSONResponse({"error": "Provayder topilmadi"}, status_code=404)
    row.deleted_at, row.is_default = datetime.now(), False
    await session.commit()
    rest = await _rows(session, user)
    if rest and not any(r.is_default for r in rest):
        rest[0].is_default = True
        await session.commit()
    return JSONResponse({"ok": True})


@router.post("/ai/providers/shared")
async def ai_provider_shared(request: Request, control: AsyncSession = Depends(get_control_session),
                             user: User = Depends(get_admin_user)):
    """Umumiy (platforma) provayderni yoqish / o'chirish. Tana: {enabled}. Telegram botidagi «Umumiy botni yoqish»
    kabi: kompaniya o'z kalitini kiritmaydi, bitta platforma kaliti ishlatiladi. O'z provayderlari o'z joyida qoladi."""
    if not can_manage(user, Scope.of(user)):
        return _forbidden()
    tid = tenancy.current_tenant_id()
    if tid is None:
        return JSONResponse({"error": "Avval kompaniya tanlang"}, status_code=400)
    data = await _json(request)
    want = data.get("enabled", True) is not False
    try:
        if not want:
            await ai_shared.use_own(control, tid)
            await control.commit()
            return JSONResponse({"ok": True, "shared": {"enabled": False}})
        # «Umumiy» tugmasi faqat ochiq (hamma yoqishi mumkin bo'lgan) provayderlarni ko'radi;
        # SUPERADMIN aniq kompaniyalarga biriktirgan (restricted) tokenlar bu tugma orqali ochilmaydi.
        rows = [r for r in await ai_shared.active(control) if not bool(getattr(r, "restricted", False))]
        if not rows:
            return JSONResponse({"error": "Umumiy provayder hali sozlanmagan — administrator kiritadi yoki o'z kalitingizni ulang"}, status_code=400)
        await ai_shared.use_shared(control, tid, created_by=user.id, created_by_name=user.username)
        await control.commit()
    except Exception as e:  # noqa: BLE001 — markaziy baza yopiq bo'lsa tushunarli xato
        await control.rollback()
        return JSONResponse({"error": f"Umumiy provayder saqlanmadi: {str(e)[:200]}"}, status_code=500)
    return JSONResponse({"ok": True, "shared": {"enabled": True, "count": len(rows),
                                                "titles": [r.title for r in rows]}})


@router.post("/ai/providers/{provider_id}/offer")
async def ai_provider_offer(provider_id: int, request: Request, session: AsyncSession = Depends(get_async_session),
                            control: AsyncSession = Depends(get_control_session), user: User = Depends(get_admin_user)):
    """Kompaniya o'z provayderini boshqa kompaniyalarga taklif qiladi (yoki taklifni qaytarib oladi).

    Kalit markaziy bazaga ko'chiriladi, lekin DARHOL ishlamaydi: SUPERADMIN tasdiqlagach hamma kompaniya uni bir
    tugma bilan yoqadi. Kalit egasi kompaniya bo'lgani uchun uning sarfi boshqa kompaniyalar tomonidan avtomatik
    ishlatilmasligi kerak — shuning uchun tasdiq har taklifda va har kalit almashganda talab qilinadi."""
    if not can_manage(user, Scope.of(user)):
        return _forbidden()
    tid = tenancy.current_tenant_id()
    if tid is None:
        return JSONResponse({"error": "Avval kompaniya tanlang"}, status_code=400)
    row = next((r for r in await _rows(session, user) if r.id == provider_id), None)
    if row is None:
        return JSONResponse({"error": "Provayder topilmadi"}, status_code=404)
    data = await _json(request)
    want = data.get("enabled", True) is not False
    try:
        if not want:
            gone = await ai_shared.withdraw(control, tid, provider_id)
            await control.commit()
            return JSONResponse({"ok": True, "offer": {"state": gone.review_state if gone else ""}})
        if not _reveal(row):
            return JSONResponse({"error": "Kalit ochilmadi — avval kalitni qayta kiriting"}, status_code=400)
        shared = await ai_shared.offer(control, tid, provider_id=row.id, kind=row.kind, title=row.title, model=row.model,
                                       base_url=row.base_url or "", api_key=_reveal(row), price_in=row.price_in,
                                       price_out=row.price_out, price_cache=row.price_cache, by_name=user.username)
        await control.commit()
    except ValueError as e:
        await control.rollback()
        return JSONResponse({"error": str(e)}, status_code=400)
    except Exception as e:  # noqa: BLE001 — markaziy baza yopiq
        await control.rollback()
        return JSONResponse({"error": f"Taklif saqlanmadi: {str(e)[:200]}"}, status_code=500)
    return JSONResponse({"ok": True, "offer": {"state": shared.review_state,
                                               "state_label": ai_shared.REVIEW_LABELS.get(shared.review_state, "")}})


@router.post("/ai/providers/test")
async def ai_provider_test(request: Request, session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    """Kalit va modelni saqlamasdan sinash (bitta qisqa so'rov)."""
    if not can_manage(user, Scope.of(user)):
        return _forbidden()
    data = await _json(request)
    cfg, error = _draft(data, user, await _existing(session, user, data))
    if error:
        return JSONResponse({"error": error}, status_code=400)
    try:
        return JSONResponse(await providers.test(cfg))
    except providers.ProviderError as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=200)


@router.post("/ai/providers/models")
async def ai_provider_models(request: Request, session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    """Modellar ro'yxatini provayderning o'zidan olish (saqlangan provayder bo'lsa ro'yxat eslab qolinadi)."""
    if not can_manage(user, Scope.of(user)):
        return _forbidden()
    data = await _json(request)
    existing = await _existing(session, user, data)
    cfg, error = _draft(data, user, existing)
    if error:
        return JSONResponse({"error": error}, status_code=400)
    try:
        models = await providers.list_models(cfg)
    except providers.ProviderError as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=200)
    if existing is not None and models:
        existing.models = models[:400]
        await session.commit()
    return JSONResponse({"ok": True, "models": models[:400]})


# --------------------------------------------------------------------------- fayllar

@router.post("/ai/upload")
async def ai_upload(file: UploadFile = File(...), session: AsyncSession = Depends(get_async_session),
                    user: User = Depends(get_admin_user)):
    """Suhbatga fayl biriktirish (rasm, Excel, CSV, matn). Fayl keyingi xabar bilan yuboriladi (`files: [id]`)."""
    raw = await file.read(ai_files.MAX_BYTES + 1)
    try:
        item = ai_files.ingest(file.filename or "fayl", raw)
    except ai_files.FileRefused as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    row = AiFile(user_id=owner_id(user), name=item["name"], kind=item["kind"], mime=item["mime"], size=item["size"],
                 data=item["data"], text=item["text"])
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return JSONResponse({"ok": True, "file": {"id": row.id, "name": row.name, "kind": row.kind, "size": row.size}})


@router.get("/ai/files/{file_id}")
async def ai_file_get(file_id: int, session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    """Biriktirilgan fayl — faqat yuklagan odamga: rasm (kichraytirilgan JPEG) yoki ajratib olingan matn."""
    row = (await session.execute(select(AiFile).where(AiFile.id == file_id, AiFile.user_id == owner_id(user),
                                                      AiFile.deleted_at.is_(None)))).scalar_one_or_none()
    if row is None:
        return JSONResponse({"error": "Fayl topilmadi"}, status_code=404)
    headers = {"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"}
    if row.kind == "IMAGE" and row.data:
        return Response(content=bytes(row.data), media_type="image/jpeg", headers=headers)
    if row.kind == "AUDIO" and row.data:
        # Ovozli xabar: `<audio>` shu manzildan ijro etadi (cookie bilan, faqat egasiga).
        headers["Content-Disposition"] = "inline"
        return Response(content=bytes(row.data), media_type=row.mime or "audio/wav", headers=headers)
    return Response(content=(row.text or "").encode(), media_type="text/plain; charset=utf-8", headers=headers)


# --------------------------------------------------------------------------- ovozli savol

async def _voice_heard(raw: bytes, lang: str, provider_id, session: AsyncSession, user: User):
    """Ovozni matnga aylantirish — FAQAT mahalliy `tinyasr` (serverda, tarmoqsiz, bepul).

    Bulutli provayder (OpenAI / Groq / Gemini) ishlatilmaydi: sozlama yo'q, kompaniya provayderi ham chaqirilmaydi.
    Qaytaradi: `(wav, heard, cfg)` — muvaffaqiyat (`cfg` — `None`, mahalliy); xato bo'lsa `(None, None, JSONResponse)`.
    Model o'rnatilmagan yoki bu tilda ishlamasa — tushunarli xato (`code=LOCAL`), bulutga qaytilmaydi."""
    try:
        wav = voice.read_wav(raw)
    except voice.VoiceRefused as e:
        return None, None, JSONResponse({"error": str(e), "code": "VOICE_REFUSED"}, status_code=400)
    if not voice.local_ready():
        return None, None, JSONResponse({"error": "Mahalliy ovoz modeli (tinyasr) serverga o'rnatilmagan — "
                                                  "bulutli provayder ishlatilmaydi, administratorga ayting",
                                         "code": "LOCAL"}, status_code=502)
    problem = voice.local_problem(lang)
    if problem:
        return None, None, JSONResponse({"error": problem + " — boshqa tilni tanlang (o'zbekcha tavsiya etiladi)",
                                         "code": "LOCAL"}, status_code=502)
    try:
        heard = await voice.transcribe_local(wav, lang)
    except tinyasr.LocalError as e:
        return None, None, JSONResponse({"error": str(e)[:600], "code": "LOCAL"}, status_code=502)
    return wav, heard, None


def _voice_provider(lang: str, heard, cfg) -> str:
    return voice.describe_local(lang) if heard.engine == "local" else voice.describe(cfg)


@router.post("/ai/voice")
async def ai_voice(file: UploadFile = File(...), lang: str = Form(""), provider_id: str = Form(""),
                   session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    """Ovozli savol → MATN (yozish maydoniga tushadi; ovoz saqlanmaydi). Fayl — brauzer yozgan 16 kHz mono WAV
    (ko'pi bilan 2 daqiqa). Javob: {ok, text, empty, seconds, provider, engine}.  Ovozli XABAR uchun —
    `/ai/voice/upload` (ovoz saqlanadi va suhbatda ijro etiladi)."""
    raw = await file.read(voice.MAX_BYTES + 1)
    wav, heard, cfg = await _voice_heard(raw, lang, provider_id, session, user)
    if wav is None:
        return cfg
    await voice.record(session, Scope.of(user), cfg, heard, wav.seconds)
    return JSONResponse({"ok": True, "text": heard.text, "empty": not heard.text, "seconds": round(wav.seconds, 1),
                         "provider": _voice_provider(lang, heard, cfg), "engine": heard.engine})


def _tts_stream(text: str, voice: str | None):
    """Gapiring v2 audio oqimi — NDJSON: start → audio (16-bit PCM base64) → done/error."""
    cfg = gapiring_tts.settings()
    use_voice = (voice or cfg["voice"]).strip().lower() or cfg["voice"]
    status = gapiring_tts.status()

    async def body():
        said = await gapiring_tts.spoken_text(text, voice=use_voice)
        start = {"type": "start", "engine": "gapiring", "model": status["model"], "precision": status["precision"],
                 "voice": use_voice, "role": cfg["role"], "manner": cfg["manner"], "sample_rate": gapiring_tts.SAMPLE_RATE,
                 "said": said}
        yield json.dumps(start, ensure_ascii=False) + "\n"
        try:
            async for audio in gapiring_tts.stream_chunks(text, voice=use_voice):
                pcm = gapiring_tts.to_pcm16(audio)
                if not pcm:
                    continue
                yield json.dumps({"type": "audio", "pcm": base64.b64encode(pcm).decode("ascii"),
                                  "samples": len(pcm) // 2}, ensure_ascii=False) + "\n"
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001 — mijoz brauzer ovoziga qaytadi
            yield json.dumps({"type": "error", "message": f"Gapiring xatosi: {str(e)[:300]}",
                              "code": "TTS_FAILED"}, ensure_ascii=False) + "\n"
            return
        yield json.dumps({"type": "done"}, ensure_ascii=False) + "\n"

    return StreamingResponse(body(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"})


@router.post("/ai/voice/speak")
async def ai_voice_speak(request: Request, user: User = Depends(get_admin_user)):
    """Mahalliy Gapiring v2 bilan matnni ovozga aylantirish (ovozli suhbat sahifasi uchun).

    Tana: `{text, voice?}` (`voice` = `f1` yoki `m1`; bo'lmasa sozlamadagi). Javob — NDJSON:
    `start` → `audio` (har biri 16-bit mono PCM, base64, 24 kHz) → `done` (yoki `error`). Model yoki paket
    bo'lmasa — 503 `TTS_UNAVAILABLE`; sahifa brauzer ovoziga qaytadi. Matn saqlanmaydi, tarmoqqa chiqmaydi."""
    data = await _json(request)
    text = str(data.get("text") or "").strip()
    if not text:
        return JSONResponse({"error": "Matn bo'sh"}, status_code=400)
    if len(text) > gapiring_tts.MAX_TEXT:
        return JSONResponse({"error": f"Matn juda uzun — ko'pi bilan {gapiring_tts.MAX_TEXT} belgi"}, status_code=400)
    voice = str(data.get("voice") or "").strip().lower() or None
    if voice and voice not in gapiring_tts.VOICES:
        return JSONResponse({"error": "Ovoz f1 yoki m1 bo'lishi kerak"}, status_code=400)
    if not gapiring_tts.configured():
        return JSONResponse({"error": "Mahalliy Gapiring ovoz modeli o'rnatilmagan", "code": "TTS_UNAVAILABLE"}, status_code=503)
    try:
        await gapiring_tts.ensure_loaded()
    except Exception as e:  # noqa: BLE001 — sabab brauzer ovoziga qaytishda ko'rinadi
        return JSONResponse({"error": f"Gapiring modeli yuklanmadi: {str(e)[:300]}", "code": "TTS_UNAVAILABLE"}, status_code=503)
    return _tts_stream(text, voice)


@router.post("/ai/voice/upload")
async def ai_voice_upload(file: UploadFile = File(...), lang: str = Form(""), provider_id: str = Form(""),
                          session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    """Ovozli XABAR: ovoz matnga aylanadi va fayl suhbatga biriktiriladi (chat ilovalaridagidek — ijro etiladi).

    Javob: {ok, file: {id, name, kind: AUDIO, size}, text, seconds, provider, engine}. Faylni keyin xabar bilan
    yuboradi (`POST /ai/send` `files: [id]`); model matnni (`text`) ko'radi, foydalanuvchi esa qayta eshitadi.
    Ovoz faqat yuklagan odamga ko'rinadi (`GET /ai/files/{id}`) va API loglariga tushmaydi."""
    raw = await file.read(voice.MAX_BYTES + 1)
    wav, heard, cfg = await _voice_heard(raw, lang, provider_id, session, user)
    if wav is None:
        return cfg
    if not heard.text.strip():
        return JSONResponse({"error": "Ovozda gap aniqlanmadi — aniqroq gapirib, qayta urinib ko'ring", "code": "EMPTY"},
                            status_code=400)
    row = AiFile(user_id=owner_id(user), name="Ovozli xabar.wav", kind="AUDIO", mime="audio/wav", size=len(raw),
                 data=raw, text=None)          # matn xabarning `content` ida — model ikki marta olmaydi
    session.add(row)
    await session.commit()
    await session.refresh(row)
    await voice.record(session, Scope.of(user), cfg, heard, wav.seconds)
    return JSONResponse({"ok": True, "file": {"id": row.id, "name": row.name, "kind": row.kind, "size": row.size},
                         "text": heard.text, "seconds": round(wav.seconds, 1),
                         "provider": _voice_provider(lang, heard, cfg), "engine": heard.engine})


@router.post("/ai/voice/settings")
async def ai_voice_settings(request: Request, session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    """Eski manzil (moslik uchun): endi ovozli savol DOIM yoqilgan va faqat mahalliy tinyasr ishlaydi.
    Yuborilgan `enabled` / `engine` / `provider_id` e'tiborga olinmaydi (bulutga o'tish yoki o'chirish yo'q)."""
    if not can_manage(user, Scope.of(user)):
        return _forbidden()
    await _json(request)                      # tana shakli muhim emas — eski mijozlar yuborishi mumkin
    return JSONResponse({"ok": True, "voice": await _voice_state(session, user)})


@router.post("/ai/voice/local/check")
async def ai_voice_local_check(session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    """Mahalliy modelni QAYTA tekshirish (serverga model o'rnatilgandan keyin sahifani yangilamasdan): kesh tashlanadi
    va model qaytadan yuklanadi. Faqat sozlay oladiganlarga."""
    if not can_manage(user, Scope.of(user)):
        return _forbidden()
    tinyasr.forget()
    state = await _voice_state(session, user, refresh_local=True)
    return JSONResponse({"ok": True, "voice": state})


# --------------------------------------------------------------------------- saqlangan so'rovlar

@router.post("/ai/prompts/save")
async def ai_prompt_save(request: Request, session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    """So'rovni saqlash / o'zgartirish. Tana: {id?, title, text, shared?}. Hammaga ulashish — SUPERADMIN va ADMIN."""
    data = await _json(request)
    me, manage = owner_id(user), can_manage(user, Scope.of(user))
    title = " ".join(str(data.get("title") or "").split())[:120]
    text = str(data.get("text") or "").strip()[:agent.MAX_QUESTION]
    if not title or not text:
        return JSONResponse({"error": "Nomi va matnini yozing"}, status_code=400)
    row = None
    if data.get("id"):
        row = (await session.execute(select(AiPrompt).where(AiPrompt.id == int(data["id"]), AiPrompt.deleted_at.is_(None)))).scalar_one_or_none()
        if row is None or not (row.user_id == me or manage):
            return JSONResponse({"error": "So'rov topilmadi"}, status_code=404)
    else:
        count = len((await session.execute(select(AiPrompt.id).where(AiPrompt.user_id == me, AiPrompt.deleted_at.is_(None)))).all())
        if count >= MAX_PROMPTS:
            return JSONResponse({"error": f"Ko'pi bilan {MAX_PROMPTS} ta so'rov saqlash mumkin"}, status_code=400)
        row = AiPrompt(user_id=me, username=user.username, title=title, text=text)
        session.add(row)
    row.title, row.text = title, text
    if manage:
        row.is_shared = bool(data.get("shared"))
    await session.commit()
    return JSONResponse({"ok": True, "prompts": await _prompts(session, user)})


@router.post("/ai/prompts/{prompt_id}/delete")
async def ai_prompt_delete(prompt_id: int, session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    row = (await session.execute(select(AiPrompt).where(AiPrompt.id == prompt_id, AiPrompt.deleted_at.is_(None)))).scalar_one_or_none()
    if row is None or not (row.user_id == owner_id(user) or can_manage(user, Scope.of(user))):
        return JSONResponse({"error": "So'rov topilmadi"}, status_code=404)
    row.deleted_at = datetime.now()
    await session.commit()
    return JSONResponse({"ok": True, "prompts": await _prompts(session, user)})


# --------------------------------------------------------------------------- Excel

async def _own_message(session: AsyncSession, user: User, message_id: int, role: str) -> AiMessage | None:
    return (await session.execute(
        select(AiMessage).join(AiChat, AiChat.id == AiMessage.chat_id)
        .where(AiMessage.id == message_id, AiMessage.role == role, AiChat.user_id == owner_id(user), AiChat.deleted_at.is_(None))
    )).scalar_one_or_none()


@router.get("/ai/steps/{message_id}/export")
async def ai_step_export(message_id: int, session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    """Qadam natijasi Excelga. Asosiy yo'l — foydalanuvchi so'raganda yordamchi tayyorlagan fayl (`export_excel`):
    so'rov shu yerda, HOZIRGI rol doirasida to'liq bajariladi (`EXPORT_ROWS` gacha) yoki tayyor jadval beriladi.
    O'qish qadami va diagramma ma'lumoti ham shu manzildan olinadi (sahifada tugmasi yo'q)."""
    msg = await _own_message(session, user, message_id, "tool")
    detail = (msg.detail or {}) if msg is not None else {}
    excel = detail.get("excel") if msg is not None and msg.tool_name == "export_excel" else None
    if excel:
        name = "mx-agent-" + str(excel.get("title") or "hisobot")[:60]
        if excel.get("sql"):
            out = await scoped_export(session, Scope.of(user), str(excel["sql"]))
            if out.get("error"):
                refused = bool(out.get("refused"))
                text = str(out["error"]) if is_superadmin(user) else ("Bu ma'lumot sizning rolingizga yopiq" if refused else "Fayl tayyorlanmadi")
                return JSONResponse({"error": text}, status_code=403 if refused else 400)
            return await _xlsx_response(name, out["columns"], out["rows"], sheet="Hisobot")
        return await _xlsx_response(name, excel.get("columns") or [], excel.get("data") or [], sheet="Hisobot")
    if detail.get("chart"):
        header, rows = charts.table(detail["chart"])
        return await _xlsx_response(f"mx-agent-diagramma-{message_id}", header, rows, sheet="Diagramma")
    sql = str(detail.get("sql") or "")
    if msg is None or msg.tool_name != "run_sql" or not sql:
        return JSONResponse({"error": "Bu qadamda eksport qilinadigan natija yo'q"}, status_code=404)
    out = await scoped_export(session, Scope.of(user), sql)
    if out.get("error"):
        refused = bool(out.get("refused"))
        text = str(out["error"]) if is_superadmin(user) else (                     # jadval nomi faqat SUPERADMIN ga aytiladi
            "Bu ma'lumot sizning rolingizga yopiq" if refused else "Natija olinmadi")
        return JSONResponse({"error": text}, status_code=403 if refused else 400)
    return await _xlsx_response(f"mx-agent-natija-{message_id}", out["columns"], out["rows"], sheet="Natija")


@router.get("/ai/messages/{message_id}/export")
async def ai_message_export(message_id: int, table: int = 0, session: AsyncSession = Depends(get_async_session),
                            user: User = Depends(get_admin_user)):
    """Javob matnidagi jadval Excelga (`table` — nechanchi jadval, 0 dan). Sonlar — son bo'lib tushadi."""
    msg = await _own_message(session, user, message_id, "assistant")
    tables = agent.answer_tables(msg.content or "") if msg is not None else []
    if not 0 <= table < len(tables):
        return JSONResponse({"error": "Jadval topilmadi"}, status_code=404)
    header, rows = tables[table]
    return await _xlsx_response(f"mx-agent-jadval-{message_id}-{table + 1}", [agent.table_value(h) for h in header],
                                [[agent.table_value(c) for c in r] for r in rows], sheet="Jadval")
