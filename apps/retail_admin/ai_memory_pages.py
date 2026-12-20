"""MX Agent — «Xotiram» sahifasi (`/retail-admin/ai/memory`): yordamchi foydalanuvchini qanday bilishi va uni boshqarish.

Mantiq `apps/ai_chat/learning.py` da. Sahifada egasi:
  * o'rganishni o'zi uchun yoqadi / o'chiradi, «Hammasini unutish»;
  * yordamchiga AYNAN nima borishini ko'radi (profil ko'rsatmasi — modelga ketadigan matn);
  * eslatmalarini qo'shadi, tahrirlaydi, o'chiradi; yordamchi taklif qilganlarini tasdiqlaydi yoki rad etadi;
  * grafini (u bilan ishlaydigan bo'limlar, filiallar, tovarlar, omborlar, mijozlar, javob shakli) va faol soatlarini
    ko'radi, keraksiz tugunni o'chiradi;
  * natijani ko'radi: oxirgi 30 kun va undan oldingi 30 kun — 👍 / 👎 va qayta so'ralgan javoblar ulushi.
SUPERADMIN / ADMIN (`ai_chat_pages.can_manage`) — butun kompaniyada o'rganishni o'chira oladi; ular ham BOSHQA
foydalanuvchining xotirasini ko'rmaydi (xotira shaxsiy).

Javob bahosi: `POST /ai/messages/{id}/feedback` — {vote: UP | DOWN | "", reason} (faqat o'z suhbatidagi javobga).
Yo'llar JSON (chat sahifasidagi kartalar, `Accept: application/json`) va oddiy forma (shu sahifa, qayta yo'naltirish)
bilan ishlaydi. Yordamchining o'zi bajara oladigan amallar katalogiga kirmaydi (`actions.EXCLUDED`: `/ai/…`).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from apps.ai_chat import learning
from apps.ai_chat.scope import Scope, owner_id
from apps.retail_admin import ai_chat_pages as chat_pages
from apps.retail_admin.di import AdminForbidden, get_admin_user
from apps.retail_admin.routes import _redirect, _render
from apps.user.models import User
from config.database import get_async_session

router = APIRouter(prefix="/retail-admin", include_in_schema=False)

PAGE = "/ai/memory"
NODE_ROWS = 40


def _json_wanted(request: Request) -> bool:
    return "application/json" in (request.headers.get("accept") or "") or (request.headers.get("content-type") or "").startswith("application/json")


async def _data(request: Request) -> dict:
    if (request.headers.get("content-type") or "").startswith("application/json"):
        try:
            data = await request.json()
        except Exception:  # noqa: BLE001
            data = {}
        return data if isinstance(data, dict) else {}
    return dict(await request.form())


def _done(request: Request, ok: bool, text: str, anchor: str = "", **extra):
    if _json_wanted(request):
        return JSONResponse({"ok": ok, ("note" if ok else "error"): text, **extra}, status_code=200 if ok else 400)
    return _redirect(PAGE + (f"#{anchor}" if anchor else ""), msg=text if ok else None, err=None if ok else text)


def _owner(user: User) -> int:
    owner = owner_id(user)
    if owner is None:
        raise AdminForbidden("ai")
    return owner


@router.get("/ai/memory", response_class=HTMLResponse)
async def ai_memory_page(request: Request, session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    """«Xotiram»: o'rganish holati, yordamchiga boradigan profil, eslatmalar, graf, faollik va natija."""
    scope, owner = Scope.of(user), _owner(user)
    company = await learning.company_enabled(session)
    mine = await learning.user_enabled(session, owner)
    rows = await learning.memories(session, owner, (learning.ACTIVE, learning.PROPOSED))
    nodes = await learning.graph(session, owner)
    names = await learning.labels(session, scope, nodes, for_model=False)
    preview = learning.note_text(await learning.profile(session, scope, owner))
    groups = []
    for kind in learning.KINDS:
        items = [learning.memory_out(m) for m in rows if m.kind == kind and m.status == learning.ACTIVE]
        if items:
            groups.append({"kind": kind, "title": learning.KIND_TITLES[kind], "items": items})
    listed = [n for n in nodes if n["kind"] not in ("hour", "day")][:NODE_ROWS]
    node_rows = [{**n, "title": learning.NODE_TITLES.get(n["kind"], n["kind"]),
                  "name": names.get((n["kind"], n["key"])) or (f"#{n['key']}" if n["key"].isdigit() else n["key"]),
                  "habit": learning.is_habit(n),
                  "last": n["last_at"].strftime("%d.%m.%Y") if n.get("last_at") else ""} for n in listed]
    manage = chat_pages.can_manage(user, scope)
    return _render(request, "ai_memory.html", user, tab="memory", manager=manage, can_manage=manage,
                   company_on=company, mine_on=mine, active=company and mine,
                   proposed=[learning.memory_out(m) for m in rows if m.status == learning.PROPOSED], groups=groups,
                   total=sum(1 for m in rows if m.status == learning.ACTIVE), max_active=learning.MAX_ACTIVE,
                   kinds=[{"key": k, "title": learning.KIND_TITLES[k], "hint": learning.KIND_HINTS[k]} for k in learning.KINDS],
                   preview=preview, graph=learning.layout(nodes, names), node_rows=node_rows,
                   node_titles=learning.NODE_TITLES, hours=learning.hours(nodes), weekdays=learning.weekdays(nodes),
                   stats=await learning.stats(session, owner), habit_weight=learning.HABIT_WEIGHT,
                   half_life=int(learning.HALF_LIFE_DAYS), max_text=learning.MAX_TEXT)


@router.post("/ai/memory/add")
async def ai_memory_add(request: Request, session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    """Egasi o'zi eslatma qo'shadi: {text, kind}."""
    data, owner = await _data(request), _owner(user)
    try:
        saved = await learning.remember(session, owner, data.get("text"), kind=str(data.get("kind") or learning.NOTE).upper(),
                                        source=learning.USER)
    except learning.LearnError as e:
        await session.rollback()
        return _done(request, False, str(e), "eslatmalar")
    if saved.memory is None:
        await session.rollback()
        return _done(request, False, saved.note, "eslatmalar")
    await session.commit()
    text = {"exists": "Bu allaqachon eslab qolingan", "updated": "Eslatma yangilandi"}.get(saved.status, "Eslatma qo'shildi")
    return _done(request, True, text, "eslatmalar", memory=learning.memory_out(saved.memory))


@router.post("/ai/memory/{memory_id:int}/edit")
async def ai_memory_edit(memory_id: int, request: Request, session: AsyncSession = Depends(get_async_session),
                         user: User = Depends(get_admin_user)):
    data, owner = await _data(request), _owner(user)
    try:
        m = await learning.edit(session, owner, memory_id, data.get("text"), str(data.get("kind") or "").upper())
    except learning.LearnError as e:
        await session.rollback()
        return _done(request, False, str(e), "eslatmalar")
    if m is None:
        return _done(request, False, "Eslatma topilmadi", "eslatmalar")
    await session.commit()
    return _done(request, True, "Eslatma saqlandi", "eslatmalar", memory=learning.memory_out(m))


async def _decide(request: Request, session: AsyncSession, user: User, memory_id: int, op: str, done: str):
    m = await learning.decide(session, _owner(user), memory_id, op)
    if m is None:
        await session.rollback()
        return _done(request, False, "Eslatma topilmadi yoki holati o'zgargan", "eslatmalar")
    await session.commit()
    out = learning.memory_out(m)
    if m.deleted_at is not None:
        out["status"] = learning.REJECTED if m.status == learning.REJECTED else "FORGOTTEN"
    return _done(request, True, done, "eslatmalar", memory=out)


@router.post("/ai/memory/{memory_id:int}/confirm")
async def ai_memory_confirm(memory_id: int, request: Request, session: AsyncSession = Depends(get_async_session),
                            user: User = Depends(get_admin_user)):
    """Yordamchi taklif qilgan eslatma — tasdiqlandi, endi ishlatiladi."""
    return await _decide(request, session, user, memory_id, "confirm", "Eslab qolindi")


@router.post("/ai/memory/{memory_id:int}/reject")
async def ai_memory_reject(memory_id: int, request: Request, session: AsyncSession = Depends(get_async_session),
                           user: User = Depends(get_admin_user)):
    """Taklif rad etildi — ishlatilmaydi va qayta taklif qilinmaydi."""
    return await _decide(request, session, user, memory_id, "reject", "Taklif rad etildi")


@router.post("/ai/memory/{memory_id:int}/delete")
async def ai_memory_delete(memory_id: int, request: Request, session: AsyncSession = Depends(get_async_session),
                           user: User = Depends(get_admin_user)):
    """Eslatmani unutish — yordamchiga boshqa bormaydi."""
    return await _decide(request, session, user, memory_id, "delete", "Unutildi")


@router.post("/ai/memory/node/delete")
async def ai_memory_node_delete(request: Request, session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    """Graf tuguni (masalan «Chilonzor filiali») — unutiladi; keyingi ishda qaytadan to'plana boshlaydi."""
    data = await _data(request)
    ok = await learning.drop_node(session, _owner(user), str(data.get("kind") or "")[:16], str(data.get("key") or "")[:64])
    if not ok:
        return _done(request, False, "Topilmadi", "graf")
    await session.commit()
    return _done(request, True, "Unutildi", "graf")


@router.post("/ai/memory/toggle")
async def ai_memory_toggle(request: Request, session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    """O'rganishni o'zi uchun yoqish / o'chirish: {enabled: 1 | 0}. O'chirilsa xotira saqlanib qoladi, lekin ishlatilmaydi."""
    data = await _data(request)
    on = str(data.get("enabled") or "").lower() in ("1", "true", "on", "yes")
    await learning.set_user(session, _owner(user), on, user.username)
    await session.commit()
    return _done(request, True, "O'rganish yoqildi" if on else "O'rganish o'chirildi — yordamchi xotiradan foydalanmaydi", enabled=on)


@router.post("/ai/memory/forget-all")
async def ai_memory_forget_all(request: Request, session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    mems, nodes = await learning.forget_all(session, _owner(user))
    await session.commit()
    return _done(request, True, f"Hammasi unutildi: {mems} ta eslatma, {nodes} ta odat")


@router.post("/ai/memory/company")
async def ai_memory_company(request: Request, session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    """Butun kompaniyada o'rganishni yoqish / o'chirish — faqat SUPERADMIN / ADMIN."""
    if not chat_pages.can_manage(user, Scope.of(user)):
        raise AdminForbidden("ai")
    data = await _data(request)
    on = str(data.get("enabled") or "").lower() in ("1", "true", "on", "yes")
    await learning.set_company(session, on, user.username)
    await session.commit()
    return _done(request, True, "Kompaniyada o'rganish yoqildi" if on else "Kompaniyada o'rganish o'chirildi", "kompaniya", enabled=on)


@router.post("/ai/messages/{message_id:int}/feedback")
async def ai_message_feedback(message_id: int, request: Request, session: AsyncSession = Depends(get_async_session),
                              user: User = Depends(get_admin_user)):
    """Javobga baho: {vote: UP | DOWN | "", reason}. 👎 sababi keyingi javoblarda yordamchiga aytiladi."""
    data = await _data(request)
    m = await learning.vote(session, _owner(user), message_id, data.get("vote"), data.get("reason"))
    if m is None:
        return JSONResponse({"ok": False, "error": "Javob topilmadi"}, status_code=404)
    await session.commit()
    fb = m.feedback or {}
    return JSONResponse({"ok": True, "vote": fb.get("vote"), "reason": fb.get("reason")})
