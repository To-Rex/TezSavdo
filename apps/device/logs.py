"""Kassa xatolari serverda (egasining talabi 2026-12-07: kassadagi xato va tashlab yuborilgan skan sababi serverda,
imkon qadar darhol ko'rinsin).

Kassa o'z xatolar jurnaliga (`crash.log`) yozgan har yozuvni FONDA yuboradi — `POST /api/v1/devices/logs`. Sotuv yo'lida
hech narsa kutmaydi; internet bo'lmasa kassa navbatda ushlab, keyin yuboradi. Yozuvlar markaziy `till_logs` da
(`apps/device/control_models.py`) — SUPERADMIN hamma kompaniyani bitta sahifada ko'radi (`retail_admin/till_log_pages.py`).

Qoidalar:
  * yozuv MAZMUNI uchun 4xx yo'q (`/fiscal/events` qoidasi): yaroqsiz yoki juda uzun yozuv kesiladi / tashlab ketiladi,
    lekin kaliti «qabul qilindi» deb qaytadi — aks holda kassa o'sha yozuvni abadiy qayta yuborardi;
  * `key` bo'yicha idempotent (qayta kelgan yozuv ikkinchi qator ochmaydi);
  * maxfiy qiymatlar (parol, token, `Bearer …`) saqlashdan oldin niqoblanadi;
  * bitta qurilmadan sutkasiga `DAILY_CAP`, bitta kompaniyadan `TENANT_DAILY_CAP` dan ortiq yozuv saqlanmaydi
    (aylanib qolgan xato bazani to'ldirmasin), `KEEP_DAYS` kundan eskisi o'chiriladi.
"""
from __future__ import annotations

import re
import time
from datetime import datetime, timedelta
from typing import Any, Iterable

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from apps.api_log.service import redact_text, redact_tokens
from apps.device.control_models import TillLog

MAX_BATCH = 200          # bitta so'rovda; ortig'i keyingisida
MAX_MESSAGE = 4000
MAX_STACK = 8000
KEEP_DAYS = 30
DAILY_CAP = 3000         # bitta qurilmadan sutkasiga
TENANT_DAILY_CAP = 30000  # bitta kompaniyadan sutkasiga (qurilma raqamini almashtirib bazani to'ldirib bo'lmasin)
PURGE_EVERY = 3600       # eskilarni o'chirish — soatiga bir marta (jarayon ichida)

# Jurnal turlari va sahifadagi nomi; ro'yxatda yo'q tur ham saqlanadi (yangi kassa versiyasi) — nomi o'zi bo'lib chiqadi
KINDS = {
    "flutter": "Ekran xatosi", "dart": "Dastur xatosi", "startup": "Ishga tushish", "abort": "To'satdan yopilgan",
    "scanner": "Skaner", "basket": "Savat", "print": "Chop etish", "sync": "Sinxronizatsiya", "start": "Ishga tushdi",
}
# «Muammo» sanalmaydigan turlar (sahifada standart holatda yashirin emas, lekin sanoqda alohida)
INFO_KINDS = {"start"}

_KIND = re.compile(r"[^a-z0-9_\-]+")
_AUTH = re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=\-]{8,}")
_last_purge = [0.0]


def _clean(value: Any, limit: int) -> str | None:
    if value is None:
        return None
    text = "".join(c if (ord(c) >= 32 or c in "\n\t") else " " for c in str(value)).strip()
    if not text:
        return None
    return text if len(text) <= limit else text[:limit] + f"… [{len(text) - limit} ta belgi qisqartirildi]"


def mask(text: str | None) -> str | None:
    """Parol / token / `Bearer …` — jurnal matnida qolmasin (kassa ularni yozmaydi — bu ikkinchi himoya)."""
    if not text:
        return text
    return _AUTH.sub(lambda m: m.group(1) + " ••••", redact_text(redact_tokens(text)))


def _when(value: Any) -> datetime:
    """Kassa soati; o'qib bo'lmasa yoki kelajakda bo'lsa — server soati."""
    now = datetime.now()
    try:
        at = value if isinstance(value, datetime) else datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return now
    if at.tzinfo is not None:
        at = at.astimezone().replace(tzinfo=None)
    return at if datetime(2020, 1, 1) <= at <= now + timedelta(days=1) else now


def _rows(entries: Iterable[Any]) -> tuple[list[dict], list[str]]:
    """Kelgan yozuvlar → saqlanadigan qatorlar va «qabul qilindi» deb qaytadigan kalitlar (yaroqsizlari ham — qayta kelmasin)."""
    rows, keys, seen = [], [], set()
    for raw in list(entries or [])[:MAX_BATCH]:
        if not isinstance(raw, dict):
            continue
        key = str(raw.get("key") or "").strip()
        if not key or key in seen:
            continue                                  # kalitsiz yozuvni kassa belgilay olmaydi — tashlab ketiladi
        seen.add(key)
        keys.append(key)
        if len(key) > 160:
            continue                                  # yaroqsiz kalit — saqlanmaydi, lekin qayta kelmasin
        message = mask(_clean(raw.get("message"), MAX_MESSAGE))
        if not message:
            continue                                  # bo'sh yozuv — saqlanmaydi, lekin qabul qilingan
        kind = _KIND.sub("", str(raw.get("kind") or "").strip().lower())[:40] or "other"
        rows.append({"key": key, "at": _when(raw.get("at")), "kind": kind, "message": message,
                     "stack": mask(_clean(raw.get("stack"), MAX_STACK))})
    return rows, keys


async def ingest(tenant_id: int | None, user, *, device_uuid: str, device_name: str | None = None,
                 branch_name: str | None = None, app_version: str | None = None, platform: str | None = None,
                 os_version: str | None = None, entries: Iterable[Any] = ()) -> list[str]:
    """Kassa yuborgan yozuvlarni markaziy bazaga yozadi (o'zi commit qiladi). Qabul qilingan kalitlarni qaytaradi."""
    from config import tenancy

    rows, keys = _rows(entries)
    device_uuid = (_clean(device_uuid, 100) or "")[:100]
    if tenant_id is None or not device_uuid or not rows:
        return keys
    common = {
        "tenant_id": tenant_id, "company_id": getattr(user, "company_id", None), "device_uuid": device_uuid,
        "device_name": _clean(device_name, 150), "branch_id": getattr(user, "branch_id", None),
        "branch_name": _clean(branch_name, 200), "user_id": getattr(user, "id", None),
        "username": (getattr(user, "username", None) or "")[:150] or None, "app_version": _clean(app_version, 30),
        "platform": _clean(platform, 30), "os_version": _clean(os_version, 120),
    }
    now = datetime.now()
    table = TillLog.__table__
    async with tenancy.control_session() as control:
        mine, everyone = (await control.execute(select(
            func.count().filter(table.c.device_uuid == device_uuid), func.count()).select_from(table).where(
            table.c.tenant_id == tenant_id, table.c.created_at >= now - timedelta(days=1)))).one()
        room = max(0, min(DAILY_CAP - int(mine or 0), TENANT_DAILY_CAP - int(everyone or 0)))
        if room:
            stmt = pg_insert(table).values([{**common, **row, "created_at": now} for row in rows[:room]])
            await control.execute(stmt.on_conflict_do_nothing(index_elements=[table.c.tenant_id, table.c.key]))
        if time.monotonic() - _last_purge[0] > PURGE_EVERY:
            _last_purge[0] = time.monotonic()
            await control.execute(delete(table).where(table.c.created_at < now - timedelta(days=KEEP_DAYS)))
        await control.commit()
    return keys


# --------------------------------------------------------------------------- admin panel uchun

def kind_title(kind: str) -> str:
    return KINDS.get(kind, kind)


def query(*, tenant_id: int | None = None, kind: str = "", device: str = "", q: str = "",
          date_from: datetime | None = None, date_to: datetime | None = None):
    """Filtrlangan so'rov (saralashsiz). `tenant_id` — bitta kompaniya; None — hammasi."""
    stmt = select(TillLog)
    if tenant_id is not None:
        stmt = stmt.where(TillLog.tenant_id == tenant_id)
    if kind == "problems":
        stmt = stmt.where(TillLog.kind.notin_(INFO_KINDS))
    elif kind:
        stmt = stmt.where(TillLog.kind == kind)
    if device:
        stmt = stmt.where(TillLog.device_uuid == device)
    if q:
        like = "%" + q.replace("%", r"\%").replace("_", r"\_") + "%"
        stmt = stmt.where(TillLog.message.ilike(like) | TillLog.stack.ilike(like) | TillLog.device_name.ilike(like)
                          | TillLog.username.ilike(like) | TillLog.app_version.ilike(like))
    if date_from is not None:
        stmt = stmt.where(TillLog.created_at >= date_from)
    if date_to is not None:
        stmt = stmt.where(TillLog.created_at < date_to)
    return stmt


async def kind_counts(control, stmt) -> list[dict]:
    """Shu filtr bo'yicha turlar soni (ko'pi oldin) — sahifadagi tur tugmalari."""
    sub = stmt.subquery()
    rows = (await control.execute(select(sub.c.kind, func.count()).group_by(sub.c.kind))).all()
    return sorted(({"kind": k, "title": kind_title(k), "count": int(c)} for k, c in rows), key=lambda r: (-r["count"], r["kind"]))
