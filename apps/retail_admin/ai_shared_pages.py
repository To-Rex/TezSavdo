"""Retail admin — «Umumiy AI provayderi» (faqat SUPERADMIN): bitta kalit hamma kompaniya uchun.

Telegram umumiy botining naqshi (`apps/retail_admin/telegram_pages.py` → `telegram_global_page`): platforma egasi
kalitni bir marta kiritadi, kompaniyalar esa o'z «AI provayderlar» oynasida bir tugma bilan uni yoqadi
(`POST /ai/providers/shared`). Kalit markaziy bazada shifrlanadi (`apps/ai_chat/control_models.AiSharedProvider`),
kompaniya bazalariga ko'chirilmaydi.

Bu sahifada: umumiy provayderlarni qo'shish / tahrirlash / o'chirish, kalitni va modelni sinash, modellar ro'yxatini
provayderdan yuklash va umumiy provayderni yoqqan kompaniyalar ro'yxati.

Yordamchining o'z amallar katalogiga kirmaydi (`actions.EXCLUDED`: `/ai/…`) — kalit hech qachon suhbatga tushmaydi.
"""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from apps.ai_chat import providers, shared as ai_shared
from apps.retail_admin import ai_chat_pages as chat_pages
from apps.retail_admin.di import get_admin_user, is_superadmin
from apps.retail_admin.routes import _redirect, _render
from apps.user.models import User
from config.database import get_control_session

router = APIRouter(prefix="/retail-admin", include_in_schema=False)

PAGE = "/ai/shared"
NO_RIGHTS = "Umumiy AI provayderini faqat SUPERADMIN boshqaradi"


def _denied(user: User):
    from apps.superadmin import policy

    if not is_superadmin(user) or not policy.may(user, "ai_providers"):
        return _redirect("/ai", err=NO_RIGHTS)
    return None


def _out(row) -> dict:
    """Sahifa uchun: provayder qatori (kalit — niqobda, ochiq matnda emas)."""
    state = row.review_state or ai_shared.PLATFORM
    return {"id": row.id, "kind": row.kind, "title": row.title, "model": row.model, "base_url": row.base_url or "",
            "key": chat_pages._mask(ai_shared.key_of(row)), "is_default": bool(row.is_default),
            "is_active": bool(row.is_active), "models": row.models or [],
            "price_in": chat_pages._price_out(row.price_in), "price_out": chat_pages._price_out(row.price_out),
            "price_cache": chat_pages._price_out(row.price_cache), "created_by": row.created_by or "",
            # Manba: platforma kaliti yoki kompaniya taklifi — va tasdiq holati
            "source_tenant_id": row.source_tenant_id, "source_provider_id": row.source_provider_id,
            "state": state, "state_label": ai_shared.REVIEW_LABELS.get(state, ""), "live": ai_shared.is_live(row),
            "pending": state == ai_shared.PENDING}


@router.get("/ai/shared", response_class=HTMLResponse)
async def ai_shared_page(request: Request, control: AsyncSession = Depends(get_control_session),
                         user: User = Depends(get_admin_user)):
    """Umumiy provayderlar — kalit, model, narx, tasdiq kutayotgan kompaniya takliflari va uni yoqqan kompaniyalar."""
    denied = _denied(user)
    if denied is not None:
        return denied
    rows = await ai_shared.rows(control)
    edit = None
    if request.query_params.get("edit"):
        try:
            edit = next((r for r in rows if r.id == int(request.query_params["edit"])), None)
        except ValueError:
            edit = None
    companies = await ai_shared.used_companies(control)
    items = [_out(r) for r in rows]
    names = await ai_shared.tenant_names(control, [i["source_tenant_id"] for i in items])
    for item in items:   # manba kompaniya nomi — «Demo Market taklif qildi»
        item["source_name"] = names.get(int(item["source_tenant_id"]), "") if item["source_tenant_id"] else ""
    pending = [i for i in items if i["pending"]]
    return _render(request, "ai_shared.html", user, page=PAGE, items=items, edit=_out(edit) if edit else None,
                   kinds=chat_pages._kinds_out(True), companies=companies, pending=pending,
                   enabled_count=sum(1 for c in companies if c["enabled"]),
                   active_count=sum(1 for r in rows if ai_shared.is_live(r)), limit=ai_shared.MAX_SHARED)


@router.post("/ai/shared/save")
async def ai_shared_save(request: Request, control: AsyncSession = Depends(get_control_session),
                         user: User = Depends(get_admin_user)):
    """Umumiy provayderni qo'shish / o'zgartirish. Kalit bo'sh qoldirilsa avvalgisi saqlanadi (shifrlab yoziladi)."""
    denied = _denied(user)
    if denied is not None:
        return denied
    data = await chat_pages._json(request)
    existing = None
    if data.get("id"):
        try:
            existing = await ai_shared.get(control, int(data["id"]))
        except (TypeError, ValueError):
            existing = None
        if existing is None:
            return JSONResponse({"error": "Provayder topilmadi"}, status_code=404)
    # Kalit shu yerda ochiladi: `_draft` bo'sh kelsa avvalgisini ishlatadi
    if existing is not None and not str(data.get("api_key") or "").strip():
        data["api_key"] = ai_shared.key_of(existing)
    cfg, error = chat_pages._draft(data, user, existing)
    if error:
        return JSONResponse({"error": error}, status_code=400)
    if not cfg.model:
        return JSONResponse({"error": "Modelni tanlang yoki yozing"}, status_code=400)
    if existing is None:
        if len(await ai_shared.rows(control)) >= ai_shared.MAX_SHARED:
            return JSONResponse({"error": f"Ko'pi bilan {ai_shared.MAX_SHARED} ta umumiy provayder"}, status_code=400)
        existing = ai_shared.AiSharedProvider(kind=cfg.kind, title=cfg.title, api_key_enc="", model=cfg.model,
                                              created_by=user.username, is_active=True, is_default=False,
                                              review_state=ai_shared.PLATFORM)
        control.add(existing)
    ai_shared.apply_fields(existing, kind=cfg.kind, title=cfg.title, model=cfg.model, base_url=cfg.base_url,
                           api_key=cfg.api_key, price_in=cfg.price_in, price_out=cfg.price_out, price_cache=cfg.price_cache,
                           is_active=bool(data.get("is_active", existing.is_active)),
                           is_default=bool(data.get("is_default", existing.is_default)))
    # SUPERADMIN qo'li bilan tahrirlangan yozuv ishonchli: tasdiq kutayotgan / rad etilgan taklif ham shu zahoti ishlaydi
    # (kalitni platforma o'zi kiritgani bilan barobar) — manba kompaniya bilan aloqa ham uziladi.
    if (existing.review_state or ai_shared.PLATFORM) != ai_shared.PLATFORM:
        if "is_active" not in data:
            existing.is_active = True
        existing.source_tenant_id, existing.source_provider_id = None, None
    existing.review_state = ai_shared.PLATFORM
    await control.flush()        # yangi qator id sini oladi (standart belgisi boshqalardan olinadi)
    if existing.is_default:      # bitta standart umumiy provayder
        for other in await ai_shared.rows(control):
            if other.id != existing.id and other.is_default:
                other.is_default = False
    await control.commit()
    await control.refresh(existing)
    return JSONResponse({"ok": True, "provider": _out(existing)})


@router.post("/ai/shared/{provider_id}/review")
async def ai_shared_review(provider_id: int, request: Request, control: AsyncSession = Depends(get_control_session),
                           user: User = Depends(get_admin_user)):
    """Kompaniya taklifini tasdiqlash / rad etish. Tana: `{approve}`.

    Tasdiqlangach provayder hamma kompaniya uchun bir tugma bilan yoqiladi; rad etilsa ishlamaydi (yozuv qoladi —
    kompaniya kalit/modelni tuzatib qayta taklif qilishi mumkin)."""
    denied = _denied(user)
    if denied is not None:
        return denied
    row = await ai_shared.get(control, provider_id)
    if row is None:
        return JSONResponse({"error": "Provayder topilmadi"}, status_code=404)
    data = await chat_pages._json(request)
    approve = data.get("approve", True) is not False
    if approve and not ai_shared.key_of(row):
        return JSONResponse({"error": "Kalit ochilmadi — «Tahrirlash» bilan kalitni qayta kiriting"}, status_code=400)
    await ai_shared.review(control, row, approve)
    await control.commit()
    await control.refresh(row)
    return JSONResponse({"ok": True, "provider": _out(row)})


@router.post("/ai/shared/{provider_id}/detach")
async def ai_shared_detach(provider_id: int, control: AsyncSession = Depends(get_control_session),
                           user: User = Depends(get_admin_user)):
    """Taklifni platforma provayderiga aylantiradi: manba kompaniya bilan aloqa uziladi — u o'z provayderini
    o'chirsa / kalitini almashtirsa ham bu yozuv o'zgarmaydi (kalit shu bazada qoladi)."""
    denied = _denied(user)
    if denied is not None:
        return denied
    row = await ai_shared.get(control, provider_id)
    if row is None:
        return JSONResponse({"error": "Provayder topilmadi"}, status_code=404)
    if not row.source_tenant_id:
        return JSONResponse({"error": "Bu provayder allaqachon platformaniki"}, status_code=400)
    await ai_shared.detach(control, row)
    await control.commit()
    await control.refresh(row)
    return JSONResponse({"ok": True, "provider": _out(row)})


@router.post("/ai/shared/{provider_id}/delete")
async def ai_shared_delete(provider_id: int, control: AsyncSession = Depends(get_control_session),
                           user: User = Depends(get_admin_user)):
    """Umumiy provayderni olib tashlash (yozuv o'chirilmaydi — `deleted_at`). Uni yoqqan kompaniyalar o'z
    provayderlariga qaytadi: kalit ularning bazasida emas, shuning uchun keyingi suhbatda tanlanmaydi."""
    denied = _denied(user)
    if denied is not None:
        return denied
    row = await ai_shared.get(control, provider_id)
    if row is None:
        return JSONResponse({"error": "Provayder topilmadi"}, status_code=404)
    row.deleted_at, row.is_default = datetime.now(), False
    await control.commit()
    rest = await ai_shared.rows(control)
    if rest and not any(r.is_default for r in rest):
        rest[0].is_default = True
        await control.commit()
    return JSONResponse({"ok": True})


@router.post("/ai/shared/test")
async def ai_shared_test(request: Request, control: AsyncSession = Depends(get_control_session),
                         user: User = Depends(get_admin_user)):
    """Kalit va modelni saqlamasdan sinash (bitta qisqa so'rov)."""
    denied = _denied(user)
    if denied is not None:
        return denied
    data = await chat_pages._json(request)
    existing = None
    if data.get("id"):
        try:
            existing = await ai_shared.get(control, int(data["id"]))
        except (TypeError, ValueError):
            existing = None
    if existing is not None and not str(data.get("api_key") or "").strip():
        data["api_key"] = ai_shared.key_of(existing)
    cfg, error = chat_pages._draft(data, user, existing)
    if error:
        return JSONResponse({"error": error}, status_code=400)
    try:
        return JSONResponse(await providers.test(cfg))
    except providers.ProviderError as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=200)


@router.post("/ai/shared/models")
async def ai_shared_models(request: Request, control: AsyncSession = Depends(get_control_session),
                           user: User = Depends(get_admin_user)):
    """Modellar ro'yxatini provayderning o'zidan olish (saqlangan provayderda ro'yxat eslab qolinadi)."""
    denied = _denied(user)
    if denied is not None:
        return denied
    data = await chat_pages._json(request)
    existing = None
    if data.get("id"):
        try:
            existing = await ai_shared.get(control, int(data["id"]))
        except (TypeError, ValueError):
            existing = None
    if existing is not None and not str(data.get("api_key") or "").strip():
        data["api_key"] = ai_shared.key_of(existing)
    cfg, error = chat_pages._draft(data, user, existing)
    if error:
        return JSONResponse({"error": error}, status_code=400)
    try:
        models = await providers.list_models(cfg)
    except providers.ProviderError as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=200)
    if existing is not None and models:
        existing.models = models[:400]
        await control.commit()
    return JSONResponse({"ok": True, "models": models[:400]})
