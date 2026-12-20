"""Rejali hisobotlar va kuzatuvlar: yordamchi belgilangan vaqtda o'zi ishlaydi.

  * REPORT — saqlangan so'rov jadval bo'yicha (har kuni / har hafta / har oy, soat HH:MM) bajariladi.
  * MONITOR — har N daqiqada ARZON tekshiruv: bitta son qaytaradigan SELECT (`check_sql`; `{since}` — oxirgi
    tekshiruv vaqti). Model CHAQIRILMAYDI, pul sarflanmaydi — faqat son noldan katta va avvalgi o'lchovdan farqli
    bo'lsagina yordamchi ishga tushadi va sababini tahlil qiladi. Son nolga qaytsa keyingi o'sishda yana xabar beradi.
    Tekshiruv so'rovini (SQL) faqat SUPERADMIN yozadi va ko'radi — ichki tuzilish maxfiy; boshqa rollar tayyor
    tekshiruvlardan (`PRESETS`, o'z bo'limi bo'yicha) nomi bilan tanlaydi, SQL ularga ko'rsatilmaydi.

Qoidalar:
  * Reja EGASI nomidan, uning HOZIRGI roli doirasida va FAQAT O'QISH rejimida ishlaydi (`Scope.readonly`): tasdiqlaydigan
    odam yo'q — hech narsa o'zgarmaydi. Egasi o'chirilgan / bloklangan bo'lsa reja to'xtatiladi.
  * Natija egasining suhbatlariga tushadi (`ai_chats.source` = REPORT | MONITOR); `telegram_chat_id` berilgan bo'lsa
    kompaniyaning Telegram boti orqali ham yuboriladi (bot ishlamayotgan bo'lsa — faqat suhbatga).
  * Sarf egasining hisobiga yoziladi va cheklovlarga kiradi (`usage`).
  * Bir vaqtda bir necha jarayon ishlasa ham reja bir marta bajariladi: navbat `next_run_at` ni atomar siljitish bilan
    olinadi (`_claim`).

Fon ishchisi (`start_worker`) har `AI_SCHEDULE_TICK_SECONDS` (60) soniyada hamma kompaniyalarni aylanib chiqadi.
"""
from __future__ import annotations

import asyncio
import calendar
import html
import os
import re
from datetime import datetime, time, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from apps.ai_chat import agent, tools
from apps.ai_chat.models import AiChat, AiSchedule
from apps.ai_chat.scope import Scope, scoped_select
from config import tenancy

REPORT, MONITOR = "REPORT", "MONITOR"
FREQUENCIES = {"DAILY": "Har kuni", "WEEKLY": "Har hafta", "MONTHLY": "Har oy"}
WEEKDAYS = ("Dushanba", "Seshanba", "Chorshanba", "Payshanba", "Juma", "Shanba", "Yakshanba")
INTERVALS = (15, 30, 60, 180, 360, 720, 1440)
MAX_PER_USER = 20
TICK_SECONDS = max(15, int(os.environ.get("AI_SCHEDULE_TICK_SECONDS", "60") or 60))
TELEGRAM_CHARS = 3500

# Kuzatuv uchun tayyor tekshiruvlar: (kalit, nomi, kerakli bo'lim, SQL, yordamchiga topshiriq)
PRESETS = (
    ("sync_errors", "1C sinxronizatsiya xatolari", "sync",
     "SELECT count(*) FROM sync_queue WHERE status = 'FAILED' AND COALESCE(updated_at, created_at) > {since}",
     "1C bilan sinxronizatsiyada yangi xatolar paydo bo'ldi. Oxirgi xatolarni ko'rib chiq: qaysi hujjat turi, qanday xato, "
     "nechta. Sababini va nima qilish kerakligini qisqa yoz."),
    ("out_of_stock", "Tugagan tovarlar", "warehouses",
     "SELECT count(*) FROM (SELECT product_id FROM stocks GROUP BY product_id HAVING sum(quantity) <= 0) AS t",
     "Qoldig'i tugagan tovarlar soni o'zgardi. Tugagan tovarlar ro'yxatini (nomi, ombor) ko'rsat; oxirgi 7 kunda yaxshi sotilganlarini "
     "alohida belgila — ularni birinchi navbatda to'ldirish kerak."),
    ("queue_stuck", "1C navbati tiqilib qoldi", "sync",
     "SELECT count(*) FROM sync_queue WHERE status = 'PENDING' AND created_at < now() - interval '30 minutes'",
     "1C navbatida 30 daqiqadan beri kutayotgan yozuvlar bor. Navbat holatini ko'rib chiq: nechta yozuv, qaysi turlar, eng eskisi "
     "qachondan beri. Mumkin bo'lgan sababni ayt."),
)

_worker: asyncio.Task | None = None
_SINCE = "{since}"


# --------------------------------------------------------------------------- jadval

def parse_time(value: str) -> tuple[int, int]:
    m = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*", value or "")
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        return 9, 0
    return int(m.group(1)), int(m.group(2))


def next_run(s: AiSchedule, after: datetime) -> datetime:
    """`after` dan KEYINGI birinchi ishga tushish vaqti (server vaqti bilan)."""
    if s.kind == MONITOR:
        return after + timedelta(minutes=max(5, int(s.interval_minutes or 60)))
    hour, minute = parse_time(s.at_time)
    at = time(hour, minute)
    if s.frequency == "WEEKLY":
        day = after.date() + timedelta(days=(int(s.weekday or 0) - after.weekday()) % 7)
        candidate = datetime.combine(day, at)
        return candidate if candidate > after else candidate + timedelta(days=7)
    if s.frequency == "MONTHLY":
        year, month = after.year, after.month
        for _ in range(3):
            day = min(max(1, int(s.monthday or 1)), calendar.monthrange(year, month)[1])
            candidate = datetime(year, month, day, hour, minute)
            if candidate > after:
                return candidate
            year, month = (year + 1, 1) if month == 12 else (year, month + 1)
        return candidate
    candidate = datetime.combine(after.date(), at)
    return candidate if candidate > after else candidate + timedelta(days=1)


def describe(s: AiSchedule) -> str:
    """Jadvalning odam o'qiydigan ko'rinishi."""
    if s.kind == MONITOR:
        m = int(s.interval_minutes or 60)
        return f"har {m} daqiqada" if m < 60 else (f"har {m // 60} soatda" if m < 1440 else "kuniga bir marta")
    if s.frequency == "WEEKLY":
        return f"har hafta, {WEEKDAYS[int(s.weekday or 0) % 7].lower()} {s.at_time}"
    if s.frequency == "MONTHLY":
        return f"har oy {int(s.monthday or 1)}-kuni {s.at_time}"
    return f"har kuni {s.at_time}"


def presets_for(scope: Scope) -> list[dict]:
    """Shu rol tanlay oladigan tayyor tekshiruvlar (o'z bo'limi bo'yicha): {key, title, sql, prompt}."""
    return [{"key": k, "title": t, "sql": sql, "prompt": prompt} for k, t, section, sql, prompt in PRESETS
            if scope.superadmin or scope.can_view(section)]


def preset_of(sql: str | None) -> str:
    """Tekshiruv so'rovi qaysi tayyor tekshiruvga to'g'ri kelishi (kaliti); mos kelmasa bo'sh."""
    return next((k for k, _t, _s, text, _p in PRESETS if text == (sql or "").strip()), "")


def clean(data: dict, scope: Scope, current_sql: str | None = None) -> tuple[dict | None, str]:
    """Formadan reja maydonlari. (maydonlar, xato). `current_sql` — tahrirlanayotgan rejaning hozirgi tekshiruvi
    (SUPERADMIN bo'lmagan foydalanuvchi uni ko'rmaydi va o'zgartirmasdan qoldirishi mumkin: `preset=keep`)."""
    kind = MONITOR if str(data.get("kind") or "").upper() == MONITOR else REPORT
    title = " ".join(str(data.get("title") or "").split())[:160]
    prompt = str(data.get("prompt") or "").strip()[:agent.MAX_QUESTION]
    chosen = next((p for p in presets_for(scope) if p["key"] == str(data.get("preset") or "")), None) if kind == MONITOR else None
    if chosen is not None:
        title, prompt = title or chosen["title"], prompt or chosen["prompt"]
    if not title:
        return None, "Reja nomini yozing"
    if not prompt:
        return None, "Yordamchiga topshiriqni yozing"
    out: dict[str, Any] = {"kind": kind, "title": title, "prompt": prompt, "check_sql": None}
    frequency = str(data.get("frequency") or "DAILY").upper()
    out["frequency"] = frequency if frequency in FREQUENCIES else "DAILY"
    hour, minute = parse_time(str(data.get("at_time") or "09:00"))
    out["at_time"] = f"{hour:02d}:{minute:02d}"
    try:
        out["weekday"] = min(6, max(0, int(data.get("weekday") or 0)))
        out["monthday"] = min(28, max(1, int(data.get("monthday") or 1)))
        interval = int(data.get("interval_minutes") or 60)
    except (TypeError, ValueError):
        return None, "Jadval qiymatlari noto'g'ri"
    out["interval_minutes"] = interval if interval in INTERVALS else 60
    if kind == MONITOR:
        if scope.superadmin:
            sql = str(data.get("check_sql") or "").strip() or (chosen["sql"] if chosen else "")
        elif chosen is not None:
            sql = chosen["sql"]
        elif str(data.get("preset") or "") == "keep" and current_sql:
            sql = current_sql
        else:
            return None, "Tayyor tekshiruvlardan birini tanlang"
        if not sql:
            return None, "Kuzatuv uchun tekshiruv so'rovini (bitta son qaytaradigan SELECT) yozing yoki tayyorini tanlang"
        if len(sql) > 4000:
            return None, "Tekshiruv so'rovi juda uzun"
        out["check_sql"] = sql
    chat_id = str(data.get("telegram_chat_id") or "").strip()
    if chat_id and not re.fullmatch(r"-?\d{4,20}", chat_id):
        return None, "Telegram chat ID faqat raqamlardan iborat (botga /id deb yozing — bot ID ni aytadi)"
    out["telegram_chat_id"] = chat_id or None
    try:
        out["provider_id"] = int(data.get("provider_id")) if str(data.get("provider_id") or "").strip() not in ("", "None") else None
    except (TypeError, ValueError):
        out["provider_id"] = None
    out["model"] = str(data.get("model") or "").strip()[:160] or None
    return out, ""


# --------------------------------------------------------------------------- kuzatuv o'lchovi

def _check_sql(s: AiSchedule) -> str:
    since = s.last_run_at or s.created_at or datetime.now()
    return (s.check_sql or "").replace(_SINCE, "TIMESTAMP '" + since.strftime("%Y-%m-%d %H:%M:%S") + "'")


async def measure(work: AsyncSession, scope: Scope, s: AiSchedule) -> tuple[Decimal | None, str]:
    """Kuzatuvning arzon tekshiruvi (modelsiz): egasining roli doirasida bitta son. (qiymat, xato)."""
    out = await scoped_select(work, scope, _check_sql(s))
    if out.get("error"):
        return None, str(out["error"])[:400]
    rows = out.get("rows") or []
    if not rows or not rows[0]:
        return Decimal(0), ""
    try:
        return Decimal(str(rows[0][0] if rows[0][0] is not None else 0)), ""
    except Exception:  # noqa: BLE001
        return None, "Tekshiruv so'rovi son qaytarishi kerak (masalan SELECT count(*) …)"


# --------------------------------------------------------------------------- egasi va provayder

async def _owner(store: AsyncSession, s: AiSchedule):
    """Reja egasi — hozirgi holatida (roli o'zgargan bo'lsa yangi roli bilan). Topilmasa / bloklangan bo'lsa None."""
    from apps.user.di import control_user_to_user
    from apps.user.models import User

    if s.user_id < 0:                                 # markaziy SUPERADMIN (manfiy id — `scope.owner_id`)
        cu = await tenancy.get_control_user_by_id(-s.user_id)
        if cu is None or (cu.user_status or "ACTIVE") == "BLOCKED":
            return None
        return control_user_to_user(cu)
    user = (await store.execute(select(User).where(User.id == s.user_id, User.deleted_at.is_(None)))).scalar_one_or_none()
    if user is None or str(getattr(user.user_status, "value", user.user_status) or "ACTIVE") in ("BLOCKED", "INACTIVE"):
        return None
    return user


async def _telegram(tid: int | None, chat_id: str, text: str) -> str:
    """Kompaniya boti orqali xabar. Xato matni (bo'sh — yuborildi)."""
    if tid is None:
        return "Telegram: kompaniya aniqlanmadi"
    try:
        from apps.telegram_courier import service as tg_service

        async with tenancy.control_session() as control:
            rt = await tg_service.runtime(control, tid)
            if rt is None:
                return "Telegram boti ishlamayapti — natija faqat suhbatga tushdi"
            await rt[1].send_message(int(chat_id), text)
        return ""
    except Exception as e:  # noqa: BLE001
        return f"Telegramga yuborilmadi: {str(e)[:200] or type(e).__name__}"


def telegram_text(s: AiSchedule, answer: str, value: Decimal | None = None) -> str:
    head = ("🔔 Kuzatuv: " if s.kind == MONITOR else "📊 Hisobot: ") + html.escape(s.title)
    if value is not None:
        head += f"\nO'lchov: {value.normalize():f}"
    body = html.escape((answer or "").strip())
    if len(body) > TELEGRAM_CHARS:
        body = body[:TELEGRAM_CHARS] + "…\n\nTo'liq javob — MX Agent suhbatlarida."
    return f"<b>{head}</b>\n\n{body}"


# --------------------------------------------------------------------------- bajarish

async def _claim(store: AsyncSession, s: AiSchedule, now: datetime) -> bool:
    """Navbatni oladi: `next_run_at` siljiydi. Boshqa jarayon olgan bo'lsa False."""
    res = await store.execute(update(AiSchedule).where(AiSchedule.id == s.id, AiSchedule.next_run_at == s.next_run_at)
                              .values(next_run_at=next_run(s, now), last_status="RUNNING"))
    await store.commit()
    return bool(res.rowcount)


async def run_schedule(tid: int | None, schedule_id: int, *, force: bool = False, app: Any = None) -> str:
    """Bitta rejani bajaradi. `force` — «Hozir ishga tushirish» (navbat va kuzatuv sharti tekshirilmaydi).
    Qaytadi: holat (OK | QUIET | ERROR | SKIP)."""
    now = datetime.now()
    async with tenancy.tenant_session(tid) as store, tenancy.tenant_session(tid) as work:
        s = (await store.execute(select(AiSchedule).where(AiSchedule.id == schedule_id, AiSchedule.deleted_at.is_(None)))).scalar_one_or_none()
        if s is None:
            return "SKIP"
        if not force and not (s.is_active and s.next_run_at and s.next_run_at <= now and await _claim(store, s, now)):
            return "SKIP"
        await store.refresh(s)

        async def finish(status: str, note: str, **extra) -> str:
            s.last_run_at, s.last_status, s.last_note = now, status, (note or "")[:600] or None
            s.runs = int(s.runs or 0) + (1 if status in ("OK", "ERROR") else 0)
            for key, value in extra.items():
                setattr(s, key, value)
            await store.commit()
            return status

        user = await _owner(store, s)
        if user is None:
            s.is_active = False
            return await finish("ERROR", "Reja egasi topilmadi yoki bloklangan — reja to'xtatildi")
        scope = Scope.of(user).readonly()
        if "ai" not in scope.access:
            s.is_active = False
            return await finish("ERROR", "Egasida MX Agent bo'limiga ruxsat qolmagan — reja to'xtatildi")

        value = None
        text = s.prompt
        if s.kind == MONITOR:
            value, error = await measure(work, scope, s)
            if error:
                return await finish("ERROR", "Tekshiruv bajarilmadi: " + error)
            previous = s.last_value
            if not force and (value <= 0 or (previous is not None and value == previous)):
                return await finish("QUIET", f"O'lchov: {value.normalize():f} — o'zgarish yo'q", last_value=value)
            text = (f"[Avtomatik kuzatuv «{s.title}»] O'lchov hozir: {value.normalize():f}"
                    + (f" (avvalgi tekshiruvda: {previous.normalize():f})" if previous is not None else "") + f".\n\n{s.prompt}")

        from apps.retail_admin import ai_chat_pages as pages      # kech import: sahifalar moduli bu modulni ham ishlatadi

        cfg = await pages.pick(store, user, s.provider_id, s.model)
        if cfg is None:
            return await finish("ERROR", "AI provayder ulanmagan", **({"last_value": value} if value is not None else {}))
        stamp = now.strftime("%d.%m %H:%M")
        chat = AiChat(user_id=scope.user_id, company_id=getattr(user, "company_id", None), source=s.kind, schedule_id=s.id,
                      title=(("🔔 " if s.kind == MONITOR else "📊 ") + f"{s.title} — {stamp}")[:200], provider_id=cfg.id, model=cfg.model,
                      last_message_at=now)
        store.add(chat)
        await store.commit()
        await store.refresh(chat)
        ctx = tools.Ctx(session=work, scope=scope, app=app, cookies={}, host="", tenant_id=tid)
        answer, error = "", ""
        async for event in agent.run(ctx, store, chat, cfg, text, source=s.kind):
            if event.get("type") == "assistant":
                answer = event.get("text") or answer
                error = event.get("error") or error
            elif event.get("type") == "error":
                error = event.get("message") or error
        extra: dict[str, Any] = {"last_chat_id": chat.id}
        if value is not None:
            extra["last_value"] = value
        if error and not answer:
            return await finish("ERROR", error, **extra)
        note = "Bajarildi"
        if s.telegram_chat_id:
            note = await _telegram(tid, s.telegram_chat_id, telegram_text(s, answer, value)) or "Bajarildi · Telegramga yuborildi"
        return await finish("OK", note, **extra)


async def due(tid: int | None, now: datetime | None = None) -> list[int]:
    now = now or datetime.now()
    async with tenancy.tenant_session(tid) as session:
        rows = await session.execute(select(AiSchedule.id).where(
            AiSchedule.is_active.is_(True), AiSchedule.deleted_at.is_(None), AiSchedule.next_run_at <= now).order_by(AiSchedule.next_run_at))
        return list(rows.scalars().all())


async def sweep_once(app: Any = None) -> int:
    """Hamma kompaniyalar bo'yicha vaqti kelgan rejalar. Bitta kompaniyadagi xato qolganlariga ta'sir qilmaydi."""
    done = 0
    try:
        tenants = [t.id for t in await tenancy.list_tenants()]
    except Exception as e:  # noqa: BLE001
        print(f"[!] ai schedules: tenants — {e}")
        return 0
    for tid in tenants:
        try:
            for schedule_id in await due(tid):
                try:
                    if await run_schedule(tid, schedule_id, app=app) != "SKIP":
                        done += 1
                except Exception as e:  # noqa: BLE001
                    print(f"[!] ai schedule #{schedule_id} (tenant {tid}): {type(e).__name__}: {e}")
        except Exception as e:  # noqa: BLE001 — jadval hali yaratilmagan bo'lishi mumkin
            print(f"[!] ai schedules (tenant {tid}): {str(e).splitlines()[0][:160]}")
    return done


async def _loop(app: Any) -> None:
    while True:
        try:
            await asyncio.sleep(TICK_SECONDS)
            await sweep_once(app)
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001
            print(f"[!] ai schedule worker: {e}")


def start_worker(app: Any = None) -> None:
    """Fon ishchisi (app.py lifespan). `AI_SCHEDULES_DISABLED=1` — o'chiq."""
    global _worker
    if os.environ.get("AI_SCHEDULES_DISABLED", "").strip() in ("1", "true", "yes"):
        return
    if _worker is None or _worker.done():
        _worker = asyncio.create_task(_loop(app), name="ai-schedule-worker")


async def stop_worker() -> None:
    global _worker
    if _worker is not None:
        _worker.cancel()
        try:
            await _worker
        except (asyncio.CancelledError, Exception):  # noqa: BLE001
            pass
        _worker = None
