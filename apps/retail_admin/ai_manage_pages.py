"""MX Agent boshqaruv sahifalari: «Rejalar», «Xarajatlar», «Tekshiruv» (`/retail-admin/ai/…`).

  * `/ai/schedules` — rejali hisobotlar va kuzatuvlar (`apps/ai_chat/schedules.py`). Har foydalanuvchi o'zinikini
    yaratadi va ko'radi; SUPERADMIN / ADMIN — hammasini (to'xtatish, o'chirish). Reja egasining roli doirasida, faqat
    o'qish rejimida ishlaydi.
  * `/ai/usage` — kim qancha sarflayapti: tokenlar va taxminiy summa foydalanuvchi, model va kun kesimida; cheklovlar
    (standart holatda yo'q) va maxfiylik rejimi shu yerda sozlanadi. Faqat SUPERADMIN / ADMIN.
  * `/ai/audit` — tekshiruv izi: kim nima so'radi, qaysi SQL o'qildi (`ai_audit`), qaysi amal taklif qilindi va kim
    tasdiqladi / rad etdi (`ai_chat_actions`). Faqat SUPERADMIN / ADMIN.

Ichki tuzilish maxfiy (egasining qarori): SQL matni va jadval nomlari faqat SUPERADMIN ga ko'rinadi — tekshiruv izidagi
o'qilgan so'rovlar (ADMIN faqat sonini ko'radi), kuzatuvning tekshiruv so'rovi (boshqa rollar tayyor tekshiruvni nomi
bilan tanlaydi) va tekshiruv xatosi matni.

Ro'yxatlar Excelga eksport qilinadi (`routes._export_requested` / `_xlsx_response`). Bu yo'llar yordamchining o'zi
bajara oladigan amallar katalogiga kirmaydi (`actions.EXCLUDED`: `/ai/…`).
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import Text, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.ai_chat import privacy, schedules, usage
from apps.ai_chat.models import ACTION_DONE, ACTION_FAILED, ACTION_PENDING, ACTION_REJECTED, AiAction, AiChat, AiSchedule
from apps.ai_chat.scope import ROLE_LABELS, Scope, owner_id, scoped_select
from apps.retail_admin import ai_chat_pages as chat_pages
from apps.retail_admin.ai_models import AiAudit
from apps.retail_admin.di import AdminForbidden, get_admin_user, is_superadmin
from apps.retail_admin.routes import _export_requested, _redirect, _render, _xlsx_response
from apps.user.models import User
from config import tenancy
from config.database import get_async_session
from config.tasks import spawn

router = APIRouter(prefix="/retail-admin", include_in_schema=False)

PAGE = 50
PERIODS = (("today", "Bugun"), ("7d", "7 kun"), ("month", "Shu oy"), ("prev", "O'tgan oy"))
ACTION_STATUS = {ACTION_PENDING: ("Tasdiq kutmoqda", "b-warn"), ACTION_DONE: ("Bajarildi", "b-ok"),
                 ACTION_REJECTED: ("Rad etildi", ""), ACTION_FAILED: ("Bajarilmadi", "b-bad")}
RUN_STATUS = {"OK": ("Bajarildi", "b-ok"), "QUIET": ("O'zgarish yo'q", ""), "ERROR": ("Xato", "b-bad"), "RUNNING": ("Ishlamoqda", "b-warn")}


def _manager(user: User) -> bool:
    return chat_pages.can_manage(user, Scope.of(user))


def _require_manager(user: User) -> None:
    if not _manager(user):
        raise AdminForbidden("ai")


def _common(user: User, tab: str) -> dict:
    return {"tab": tab, "manager": _manager(user), "fmt_tokens": usage.fmt_tokens, "fmt_cost": usage.fmt_cost,
            "role_labels": ROLE_LABELS}


# --------------------------------------------------------------------------- Xarajatlar

async def _usernames(session: AsyncSession, ids: list[int]) -> dict[int, str]:
    ids = [i for i in ids if i and i > 0]
    if not ids:
        return {}
    rows = await session.execute(select(User.id, User.username).where(User.id.in_(ids)))
    return {int(i): n for i, n in rows.all()}


@router.get("/ai/usage", response_class=HTMLResponse)
async def ai_usage_page(request: Request, session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    """Xarajatlar — kim qancha AI ishlatdi: tokenlar va taxminiy summa; cheklovlar va maxfiylik rejimi."""
    _require_manager(user)
    qp = request.query_params
    since, until, period = usage.period_of(qp.get("period") or "month", qp.get("from") or "", qp.get("to") or "")
    data = await usage.report(session, since, until)
    lim = await usage.limits(session)
    for row in data["users"]:
        daily, monthly, _ = usage.user_limits(lim, row["user_id"])
        row["daily_limit"], row["monthly_limit"] = daily, monthly
        row["own_limit"] = str(row["user_id"]) in lim["users"]
    if _export_requested(qp):
        what = qp.get("what") or "users"
        if what == "models":
            return await _xlsx_response("mx-agent-xarajat-modellar", ["Provayder", "Model", "So'rovlar", "Kirish tokenlari", "Chiqish tokenlari",
                                                                     "Jami token", "Keshdan o'qilgan kirish", "Taxminiy summa ($)", "Narxi noma'lum tokenlar"],
                                        [[m["provider"], m["model"], m["calls"], m["input"], m["output"], m["tokens"], m["cached"], round(m["cost"], 6), m["unpriced"]]
                                         for m in data["models"]], sheet="Modellar")
        if what == "days":
            return await _xlsx_response("mx-agent-xarajat-kunlar", ["Sana", "So'rovlar", "Kirish tokenlari", "Chiqish tokenlari", "Jami token",
                                                                   "Taxminiy summa ($)"],
                                        [[d["day"], d["calls"], d["input"], d["output"], d["tokens"], round(d["cost"], 6)] for d in data["days"]],
                                        sheet="Kunlar")
        return await _xlsx_response("mx-agent-xarajat-foydalanuvchilar",
                                    ["Foydalanuvchi", "Rol", "So'rovlar", "Kirish tokenlari", "Chiqish tokenlari", "Jami token",
                                     "Taxminiy summa ($)", "Narxi noma'lum tokenlar", "Oxirgi faollik"],
                                    [[u["username"] or f"#{u['user_id']}", ROLE_LABELS.get(u["role"] or "", u["role"] or ""), u["calls"], u["input"],
                                      u["output"], u["tokens"], round(u["cost"], 6), u["unpriced"], u["last"]] for u in data["users"]],
                                    sheet="Foydalanuvchilar")
    days = data["days"]
    chart = None
    if len(days) > 1 and data["total"]["tokens"]:
        chart = {"type": "column", "title": "Kunlar bo'yicha sarf", "unit": "",
                 "labels": [d["day"].strftime("%d.%m") for d in days], "series": [{"name": "Tokenlar", "values": [d["tokens"] for d in days]}]}
    month = await usage.spent(session, usage.month_start(), everyone=True)

    def qs(**changes) -> str:
        params = {"period": period, **({"from": qp.get("from", ""), "to": qp.get("to", "")} if period == "custom" else {})}
        params.update(changes)
        return "&".join(f"{k}={v}" for k, v in params.items() if v not in ("", None))

    return _render(request, "ai_usage.html", user, **_common(user, "usage"), data=data, period=period, periods=PERIODS,
                   since=since, until=until - timedelta(days=1), limits=lim, has_limits=usage.has_limits(lim), chart=chart,
                   month=month, sources=usage.SOURCES, qs=qs, prices=usage.PRICES,
                   mask=privacy.level_of(await usage.get_setting(session, "privacy")), mask_levels=privacy.LEVELS)


@router.post("/ai/limits/save")
async def ai_limits_save(request: Request, session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    """Umumiy cheklovlar (0 yoki bo'sh — cheklov yo'q)."""
    _require_manager(user)
    form = await request.form()
    lim = await usage.limits(session)
    for key in usage.LIMIT_KEYS:
        lim[key] = form.get(key)
    await usage.set_setting(session, "limits", usage.clean_limits(lim), user.username)
    await session.commit()
    return _redirect("/ai/usage", msg="Cheklovlar saqlandi")


@router.post("/ai/limits/user")
async def ai_limits_user(user_id: int = Form(...), daily_tokens: str = Form(""), monthly_tokens: str = Form(""), clear: str = Form(""),
                         session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    """Bitta foydalanuvchining o'z chegarasi (umumiy cheklov o'rnida); `clear` — umumiy qoidaga qaytarish."""
    _require_manager(user)
    lim = await usage.limits(session)
    if clear:
        lim["users"].pop(str(user_id), None)
        note = "Foydalanuvchi umumiy cheklovga qaytarildi"
    else:
        lim["users"][str(user_id)] = {"daily_tokens": daily_tokens, "monthly_tokens": monthly_tokens}
        note = "Foydalanuvchi cheklovi saqlandi"
    await usage.set_setting(session, "limits", usage.clean_limits(lim), user.username)
    await session.commit()
    return _redirect("/ai/usage", msg=note)


@router.post("/ai/privacy/save")
async def ai_privacy_save(mask: str = Form("OFF"), session: AsyncSession = Depends(get_async_session),
                          user: User = Depends(get_admin_user)):
    """Maxfiylik rejimi: AI provayderga ketadigan ma'lumotda shaxsiy ma'lumot niqoblanadimi."""
    _require_manager(user)
    level = privacy.level_of({"mask": mask})
    await usage.set_setting(session, "privacy", {"mask": level}, user.username)
    await session.commit()
    return _redirect("/ai/usage", msg="Maxfiylik rejimi saqlandi")


# --------------------------------------------------------------------------- Tekshiruv

@router.get("/ai/audit", response_class=HTMLResponse)
async def ai_audit_page(request: Request, session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    """Tekshiruv izi: savollar (kim, nima, qaysi SQL) va amallar (nima taklif qilindi, kim tasdiqladi)."""
    _require_manager(user)
    qp = request.query_params
    view = "actions" if qp.get("view") == "actions" else "questions"
    q, who, state = (qp.get("q") or "").strip()[:120], (qp.get("user") or "").strip()[:150], (qp.get("status") or "").strip()
    since, until, period = usage.period_of(qp.get("period") or "7d", qp.get("from") or "", qp.get("to") or "")
    try:
        page = max(1, int(qp.get("page") or 1))
    except ValueError:
        page = 1
    export = _export_requested(qp)
    show_sql = is_superadmin(user)                   # o'qilgan SQL (jadval nomlari) — faqat SUPERADMIN ga

    if view == "questions":
        cond = [AiAudit.created_at >= since, AiAudit.created_at < until]
        if q:
            fields = [AiAudit.question.ilike(f"%{q}%"), AiAudit.answer.ilike(f"%{q}%")]
            if show_sql:                             # boshqalar SQL matni bo'yicha qidirib ham jadval nomini bila olmasin
                fields.append(AiAudit.sql_queries.ilike(f"%{q}%"))
            cond.append(or_(*fields))
        if who:
            cond.append(AiAudit.username == who)
        if state == "error":
            cond.append(AiAudit.ok.is_(False))
        elif state == "ok":
            cond.append(AiAudit.ok.is_(True))
        total = (await session.execute(select(func.count(AiAudit.id)).where(*cond))).scalar() or 0
        query = select(AiAudit).where(*cond).order_by(AiAudit.id.desc())
        rows = (await session.execute(query.limit(20000) if export else query.offset((page - 1) * PAGE).limit(PAGE))).scalars().all()
        items = []
        for r in rows:
            try:
                sql = json.loads(r.sql_queries) if r.sql_queries else []
            except ValueError:
                sql = [r.sql_queries]
            items.append({"row": r, "sql": sql if isinstance(sql, list) else [str(sql)]})
        if export:
            return await _xlsx_response("mx-agent-tekshiruv-savollar",
                                        ["Vaqt", "Foydalanuvchi", "Savol", "Javob", "SQL so'rovlar" if show_sql else "O'qishlar soni", "Qadamlar",
                                         "Holat", "Xato", "Model", "Davomiylik (ms)"],
                                        [[i["row"].created_at, i["row"].username, i["row"].question, i["row"].answer,
                                          "\n".join(map(str, i["sql"])) if show_sql else len(i["sql"]),
                                          i["row"].steps, "OK" if i["row"].ok else "Xato", i["row"].error, i["row"].model, i["row"].duration_ms]
                                         for i in items], sheet="Savollar")
        users = [u for (u,) in (await session.execute(select(AiAudit.username).where(AiAudit.username.isnot(None)).distinct()
                                                      .order_by(AiAudit.username).limit(300))).all()]
    else:
        cond = [AiAction.created_at >= since, AiAction.created_at < until]
        if q:
            cond.append(or_(AiAction.title.ilike(f"%{q}%"), cast(AiAction.payload, Text).ilike(f"%{q}%")))
        if who:
            cond.append(AiAction.decided_by == who)
        if state in ACTION_STATUS:
            cond.append(AiAction.status == state)
        total = (await session.execute(select(func.count(AiAction.id)).where(*cond))).scalar() or 0
        query = (select(AiAction, AiChat.user_id, AiChat.title).join(AiChat, AiChat.id == AiAction.chat_id).where(*cond)
                 .order_by(AiAction.id.desc()))
        found = (await session.execute(query.limit(20000) if export else query.offset((page - 1) * PAGE).limit(PAGE))).all()
        names = await _usernames(session, [uid for _a, uid, _t in found])
        items = [{"row": a, "owner": names.get(uid) or ("SUPERADMIN" if uid and uid < 0 else f"#{uid}"), "chat": title,
                  "status": ACTION_STATUS.get(a.status, (a.status, ""))} for a, uid, title in found]
        if export:
            return await _xlsx_response("mx-agent-tekshiruv-amallar",
                                        ["Vaqt", "Suhbat egasi", "Suhbat", "Turi", "Amal", "Tafsilot", "Holat", "Qaror qildi", "Qaror vaqti", "Natija"],
                                        [[i["row"].created_at, i["owner"], i["chat"], "SQL yozuv" if i["row"].kind == "sql_write" else "Panel amali",
                                          i["row"].title, json.dumps(i["row"].payload, ensure_ascii=False), i["status"][0], i["row"].decided_by,
                                          i["row"].decided_at, json.dumps(i["row"].result, ensure_ascii=False) if i["row"].result else ""]
                                         for i in items], sheet="Amallar")
        users = [u for (u,) in (await session.execute(select(AiAction.decided_by).where(AiAction.decided_by.isnot(None)).distinct()
                                                      .order_by(AiAction.decided_by).limit(300))).all()]

    def qs(**changes) -> str:
        params = {"view": view, "period": period, "q": q, "user": who, "status": state,
                  **({"from": qp.get("from", ""), "to": qp.get("to", "")} if period == "custom" else {})}
        params.update(changes)
        return "&".join(f"{k}={v}" for k, v in params.items() if v not in ("", None))

    return _render(request, "ai_audit.html", user, **_common(user, "audit"), view=view, items=items, total=total, page=page,
                   pages=max(1, (total + PAGE - 1) // PAGE), q=q, who=who, state=state, period=period, periods=PERIODS, users=users,
                   action_status=ACTION_STATUS, qs=qs, since=since, until=until - timedelta(days=1), show_sql=show_sql)


# --------------------------------------------------------------------------- Rejalar

async def _schedule(session: AsyncSession, user: User, schedule_id: int) -> AiSchedule | None:
    row = (await session.execute(select(AiSchedule).where(AiSchedule.id == schedule_id, AiSchedule.deleted_at.is_(None)))).scalar_one_or_none()
    if row is None or not (row.user_id == owner_id(user) or _manager(user)):
        return None
    return row


@router.get("/ai/schedules", response_class=HTMLResponse)
async def ai_schedules_page(request: Request, session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    """Rejalar — rejali hisobotlar va kuzatuvlar ro'yxati, yangi reja formasi."""
    scope, manager = Scope.of(user), _manager(user)
    query = select(AiSchedule).where(AiSchedule.deleted_at.is_(None))
    if not manager:
        query = query.where(AiSchedule.user_id == scope.user_id)
    rows = (await session.execute(query.order_by(AiSchedule.is_active.desc(), AiSchedule.id.desc()).limit(300))).scalars().all()
    edit = None
    if request.query_params.get("edit"):
        try:
            edit = await _schedule(session, user, int(request.query_params["edit"]))
        except ValueError:
            edit = None
    kind = (edit.kind if edit else request.query_params.get("kind") or "REPORT").upper()
    kind = kind if kind in (schedules.REPORT, schedules.MONITOR) else schedules.REPORT
    presets = schedules.presets_for(scope)
    if not scope.superadmin:                         # tekshiruv so'rovi (SQL) faqat SUPERADMIN ga — boshqalarga nomi va topshirig'i
        presets = [{"key": p["key"], "title": p["title"], "prompt": p["prompt"]} for p in presets]
    current = schedules.preset_of(edit.check_sql) if edit is not None and edit.kind == schedules.MONITOR else ""

    def note(r: AiSchedule) -> str:
        """Oxirgi izoh; tekshiruv xatosining matnida jadval nomi bo'lishi mumkin — SUPERADMIN bo'lmaganlarga umumiy gap."""
        if r.last_status == "ERROR" and r.kind == schedules.MONITOR and not scope.superadmin and (r.last_note or "").startswith("Tekshiruv bajarilmadi"):
            return "Tekshiruv bajarilmadi"
        return r.last_note or ""
    providers_list = [{"id": c.id, "title": c.title or c.spec.title, "model": c.model} for c in await chat_pages.available(session, user)]
    return _render(request, "ai_schedules.html", user, **_common(user, "schedules"),
                   items=[{"row": r, "when": schedules.describe(r), "status": RUN_STATUS.get(r.last_status or "", ("—", "")),
                           "mine": r.user_id == scope.user_id, "note": note(r)} for r in rows],
                   show_sql=scope.superadmin, current_preset=current,
                   edit=edit, kind=kind, presets=presets, providers=providers_list, frequencies=schedules.FREQUENCIES,
                   weekdays=schedules.WEEKDAYS, intervals=schedules.INTERVALS, max_per_user=schedules.MAX_PER_USER,
                   prompts=await chat_pages._prompts(session, user))


@router.post("/ai/schedules/save")
async def ai_schedule_save(request: Request, session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    """Rejani yaratish / o'zgartirish. Kuzatuvning tekshiruv so'rovi saqlashdan oldin egasining roli doirasida sinab ko'riladi."""
    form = dict(await request.form())
    scope = Scope.of(user)
    existing = None
    if form.get("id"):
        try:
            existing = await _schedule(session, user, int(form["id"]))
        except ValueError:
            existing = None
        if existing is None:
            return _redirect("/ai/schedules", err="Reja topilmadi")
    back = "/ai/schedules" + (f"?edit={existing.id}" if existing else f"?kind={str(form.get('kind') or 'REPORT').upper()}")
    fields, error = schedules.clean(form, scope, existing.check_sql if existing is not None else None)
    if error:
        return _redirect(back, err=error)
    if existing is None:
        count = (await session.execute(select(func.count(AiSchedule.id)).where(
            AiSchedule.user_id == scope.user_id, AiSchedule.deleted_at.is_(None)))).scalar() or 0
        if count >= schedules.MAX_PER_USER:
            return _redirect(back, err=f"Ko'pi bilan {schedules.MAX_PER_USER} ta reja yaratish mumkin")
    if fields["kind"] == schedules.MONITOR:
        # Tekshiruv EGASINING roli bilan sinaladi (administrator boshqaning rejasini tahrirlasa ham doira kengaymaydi).
        # Alohida sessiyada: o'qish so'rovi tranzaksiyani qaytaradi (rollback) — forma o'zgarishlari yo'qolmasin.
        owner_scope = scope
        if existing is not None and existing.user_id != scope.user_id:
            owner = await schedules._owner(session, existing)
            owner_scope = Scope.of(owner) if owner is not None else scope
        probe = AiSchedule(user_id=0, title="x", prompt="x", kind=schedules.MONITOR, check_sql=fields["check_sql"],
                           last_run_at=existing.last_run_at if existing else None, created_at=datetime.now() - timedelta(days=1))
        async with tenancy.tenant_session(tenancy.effective_tenant_id()) as work:
            _value, problem = await schedules.measure(work, owner_scope.readonly(), probe)
        if problem:
            return _redirect(back, err=("Tekshiruv so'rovi ishlamadi: " + problem[:300]) if scope.superadmin
                             else "Tekshiruv ishlamadi — bu ma'lumot egasining rolida ochiq emas")
    row = existing or AiSchedule(user_id=scope.user_id, username=user.username, title=fields["title"], prompt=fields["prompt"])
    for key, value in fields.items():
        setattr(row, key, value)
    row.is_active = True if existing is None else row.is_active
    row.next_run_at = schedules.next_run(row, datetime.now())
    if existing is None:
        session.add(row)
    await session.commit()
    return _redirect("/ai/schedules", msg="Reja saqlandi — keyingi ishga tushish: " + row.next_run_at.strftime("%d.%m.%Y %H:%M"))


@router.post("/ai/schedules/{schedule_id}/toggle")
async def ai_schedule_toggle(schedule_id: int, session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    row = await _schedule(session, user, schedule_id)
    if row is None:
        return _redirect("/ai/schedules", err="Reja topilmadi")
    row.is_active = not row.is_active
    if row.is_active:
        row.next_run_at = schedules.next_run(row, datetime.now())
    await session.commit()
    return _redirect("/ai/schedules", msg="Reja yoqildi" if row.is_active else "Reja to'xtatildi")


@router.post("/ai/schedules/{schedule_id}/delete")
async def ai_schedule_delete(schedule_id: int, session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    row = await _schedule(session, user, schedule_id)
    if row is None:
        return _redirect("/ai/schedules", err="Reja topilmadi")
    row.deleted_at, row.is_active = datetime.now(), False
    await session.commit()
    return _redirect("/ai/schedules", msg="Reja o'chirildi")


@router.post("/ai/schedules/{schedule_id}/run")
async def ai_schedule_run(schedule_id: int, request: Request, session: AsyncSession = Depends(get_async_session),
                          user: User = Depends(get_admin_user)):
    """Hozir ishga tushirish (fonda): natija egasining suhbatlariga tushadi."""
    row = await _schedule(session, user, schedule_id)
    if row is None:
        return _redirect("/ai/schedules", err="Reja topilmadi")
    spawn(schedules.run_schedule(tenancy.effective_tenant_id(), row.id, force=True, app=request.app), name="ai-schedule-run")
    return _redirect("/ai/schedules", msg="Reja ishga tushirildi — natija bir necha daqiqada suhbatlar ro'yxatida paydo bo'ladi")


@router.post("/ai/schedules/check")
async def ai_schedule_check(request: Request, session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    """Kuzatuv tekshiruvini saqlamasdan sinash: hozir qanday son qaytarishini ko'rsatadi (JSON). SUPERADMIN — o'zi yozgan
    so'rov; boshqa rollar — faqat tayyor tekshiruv (`preset`), xato matni ularga ko'rsatilmaydi."""
    from fastapi.responses import JSONResponse

    data = await chat_pages._json(request)
    full = Scope.of(user)
    chosen = next((p for p in schedules.presets_for(full) if p["key"] == str(data.get("preset") or "")), None)
    sql = (str(data.get("check_sql") or "").strip()[:4000] if full.superadmin else "") or (chosen["sql"] if chosen else "")
    if not sql:
        return JSONResponse({"error": "So'rovni yozing" if full.superadmin else "Tayyor tekshiruvni tanlang"}, status_code=400)
    probe = AiSchedule(user_id=0, title="x", prompt="x", kind=schedules.MONITOR, check_sql=sql, created_at=datetime.now() - timedelta(days=1))
    scope = Scope.of(user).readonly()
    async with tenancy.tenant_session(tenancy.effective_tenant_id()) as work:      # o'qish so'rovi tranzaksiyani qaytaradi
        out = await scoped_select(work, scope, schedules._check_sql(probe))
    if out.get("error"):
        return JSONResponse({"error": str(out["error"])[:400] if full.superadmin else "Tekshiruv ishlamadi"})
    rows = out.get("rows") or []
    return JSONResponse({"ok": True, "value": rows[0][0] if rows and rows[0] else 0})
