"""Kassaning E-POS (fiskal modul) bilan muammolari — serverda ko'rinishi uchun.

Kassa har almashinuvni o'z fiskal jurnaliga yozadi; MUAMMOLI yozuvlarini (modul javob bermadi, chekni rad etdi, kassa
chekni yubormadi) va modul bilan ALOQA HOLATINI fonda shu yerga yuboradi (`POST /api/v1/fiscal/events`):
  * `fiscal_events` (kompaniya bazasi) — har muammo bitta qator; kassa bergan `key` bo'yicha idempotent (qayta kelgan
    yozuv yangilanadi — kassa javobni o'qigach yozuvni to'ldiradi);
  * `fiscal_links` (markaziy baza) — har kassa uchun bitta qator: aloqa bor / yo'q, qachondan beri, nechta chek kutmoqda,
    oxirgi rad javobi. Kassa har 5 daqiqada va holat o'zgarganda yangilaydi — «E-POS hozir ishlamayapti» shu yerdan.
Admin panel: «Fiskal cheklar → E-POS muammolari» (`retail_admin/fiscal_problem_pages.py`), SUPERADMIN uchun — hamma
kompaniyaning kassalari bitta sahifada.

Qoidalar:
  * bu yo'l FAQAT ko'rish uchun yozadi — sotuvga, chek holatiga va urinishlar soniga tegmaydi. Yagona istisno: chek hali
    PENDING bo'lsa uning `response` matni sabab bilan to'ldiriladi («Communicator javob bermadi») — holat o'zgarmaydi;
    administrator qayta navbatga qo'ygan yozuvning izohi ustidan yozilmaydi;
  * kassa xatosi sotuvni to'xtatmaydi: uzun matn kesiladi, noma'lum natija tashlab ketiladi, hech narsa 4xx bermaydi
    (aks holda kassa o'sha yozuvni abadiy qayta yuborardi);
  * so'rov / javob matnida token bo'lsa — niqoblanadi (kassa o'zi ham niqoblaydi); admin panelda bu matnlarni faqat
    SUPERADMIN ko'radi.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from apps.fiscal.control_models import FiscalLink
from apps.fiscal.models import FiscalEvent, FiscalReceipt, FiscalReceiptStatus

MAX_EVENTS = 200             # bitta so'rovda (kassa 50 tadan yuboradi)
MAX_ERROR = 2000
MAX_BODY = 12000             # so'rov / javob matni (har biri)
STALE_MINUTES = 15           # kassa shuncha vaqt xabar bermasa — «ma'lumot eskirgan» (yurak urishi — 5 daqiqa)
OUTCOMES = ("UNREACHABLE", "REFUSED", "NOT_SENT")
OUTCOME_TITLES = {"UNREACHABLE": "Javob bermadi", "REFUSED": "Rad etdi", "NOT_SENT": "Yuborilmadi"}
LINK_STATES = ("OK", "DOWN", "UNKNOWN")

# Sabab turlari (tartib — sahifadagi tartib)
REASONS: dict[str, str] = {
    "UNREACHABLE": "E-POS javob bermadi",
    "SHIFT": "Smena yopiq yoki muddati o'tgan",
    "PACKAGE": "O'ram kodi topilmadi",
    "NO_IKPU": "IKPU (MXIK) kodi yo'q",
    "DEBT": "Nasiya (qarzga) sotuv",
    "OFF": "Kassir E-POS'ni o'chirgan",
    "SUMS": "Chek summalari hisobi xato",
    "VAT": "QQS yoki summa xatosi",
    "SOLD": "Markirovka kodi sotilgan",
    "UNMARKED": "Markirovka kodi kiritilmagan",
    "MARKING": "Markirovka kodi",
    "IKPU": "IKPU (MXIK) kodi noto'g'ri",
    "CASH": "Naqd to'lov taqiqlangan",
    "TIME": "Chek vaqti eski",
    "GAVE_UP": "20 urinishdan keyin to'xtatildi",
    "NO_NUMBER": "Modul chek raqamini qaytarmadi",
    "OTHER": "Boshqa rad javobi",
}
# Muammo EMAS (egasining qarori, 2026-11-27): kassirning o'z tanlovi — sahifadagi sonlar va ro'yxatga kirmaydi,
# alohida ko'rsatiladi. Yozuvlar saqlanadi: kassa avvalgidek yuboradi, `?reason=OFF` bilan ko'rish mumkin.
NOT_PROBLEMS: tuple[str, ...] = ("OFF",)
REASON_HINTS: dict[str, str] = {
    "UNREACHABLE": "Kassa kompyuterida E-POS Communicator ishlamayapti, band yoki sekin. Chek keyin o'zi qayta yuboriladi.",
    "SHIFT": "Fiskal modulda smena ochilmagan yoki 24 soatdan oshgan. Kassa odatda o'zi ochadi — ochilmasa modulni tekshiring.",
    "PACKAGE": "Tovarning o'ram kodi (packageCode) yo'q yoki noto'g'ri — «Tovar kodlari» sahifasida tuzating, aks holda modul chekni qabul qilmaydi.",
    "NO_IKPU": "Tovarda IKPU (MXIK) kodi yo'q — bunday qator fiskal chekka kirmaydi. Kodni tovar kartasida kiriting.",
    "DEBT": "To'liq to'lanmagan sotuvga fiskal chek avtomatik berilmaydi.",
    "OFF": "Kassir shu sotuv uchun «E-POS fiskal» tugmasini o'chirgan — muammo sifatida sanalmaydi.",
    "SUMS": "«cannot encode receipt» — modul hujjatida «chekdagi summalar noto'g'ri hisoblangan». Eski kassa bir necha "
            "donali qatorda bir dona narxini yuborardi; kassa dasturini yangilang — yangi versiya qator summasini yuboradi.",
    "VAT": "Modul QQS yoki summa hisobini qabul qilmadi. Eski kassada — bir necha donali chegirmali qator; kassani "
           "yangilang. Yangi kassada — tovarning QQS stavkasini tekshiring.",
    "SOLD": "Modul kodni «muomaladan chiqarilgan (sotilgan)» deb topdi — odatda tovar do'konga kelguncha shunday "
            "belgilangan. Yangi kassa shu donani chekdan chiqarib, qolganini imzolaydi; yetkazib beruvchi bilan aniqlashtiring. "
            "Kodlar va tovarlar kesimi — «Sotilgan kodlar» sahifasida.",
    "UNMARKED": "Modul shu IKPU uchun markirovka kodini talab qildi, chekda esa kod yo'q: IKPU noto'g'ri qo'yilgan "
                "(«Tovar kodlari» sahifasi) yoki tovar haqiqatan markirovkali — unda kodini skanerlab soting.",
    "MARKING": "Markirovka kodi modul tekshiruvidan o'tmadi.",
    "IKPU": "Modul IKPU kodini qabul qilmadi: tasnifda yo'q yoki tovarning shtrix-kodiga mos emas — «Tovar kodlari» sahifasida tuzating.",
    "CASH": "Chekda naqd sotish taqiqlangan guruhdagi (alkogol, tamaki…) IKPU bor. Tovar haqiqatan shunday bo'lsa — "
            "karta bilan to'lanadi; bo'lmasa IKPU noto'g'ri («Tovar kodlari» sahifasi).",
    "TIME": "Chek vaqti moduldagi oxirgi chekdan eski — kassa (Communicator) kompyuterining soati va sanasini tekshiring.",
    "GAVE_UP": "Kassa 20 marta urinib ko'rdi va to'xtadi. «Fiskal cheklar» sahifasidan qayta navbatga qo'yish mumkin.",
    "NO_NUMBER": "Modul «ha» dedi, lekin chek raqamini bermadi — modul versiyasini tekshiring.",
    "OTHER": "Modulning o'z javobi — «Xato» ustunidagi matnga qarang.",
}
_TOKEN = re.compile(r'("?token"?\s*[:=]\s*)("[^"]*"|\'[^\']*\'|[^\s,}&]+)', re.I)
_SHIFT = ("смена", "smena", "shift", "z-отч", "z отч", "zreport", "z report", "24 час", "24 soat", "exceeded 24", "откройте")
_VAT = ("ндс", "vat", "qqs", "сумм")
_MARKING = ("марк", "marking", "markirov", "label", "кис", "kiz")


def classify(outcome: str, status: str | None, error: str | None, note: str | None) -> str:
    """Muammoning sabab turi (`REASONS` kaliti) — kassa va modul matnidan. Javob kelmagan bo'lsa — matnidan qat'i nazar
    «javob bermadi»; modul rad etgan bo'lsa — faqat modulning o'z so'zlaridan (izohda chekka kirmagan IKPU'siz qatorlar
    sanalishi mumkin — u rad sababi emas)."""
    def low(*parts) -> str:
        return " ".join(p or "" for p in parts).lower().replace("‘", "'").replace("’", "'").replace("ʻ", "'")

    if outcome == "UNREACHABLE":
        return "UNREACHABLE"
    package = ("o'ram kodi", "packagecode", "package code", "упаков", "единицы измерения")
    ikpu = ("ikpu", "mxik", "икпу")
    if outcome == "NOT_SENT":
        text = low(error, note)
        if "markirovka kodi sotilgan" in low(error):      # kassa donani chekdan chiqargan (`sold_codes.DROP_SIGN`)
            return "SOLD"
        if "kassir e-pos" in text:
            return "OFF"
        if "nasiya" in text:
            return "DEBT"
        if "20 urinish" in text:
            return "GAVE_UP"
        if any(s in text for s in package):
            return "PACKAGE"
        if any(s in text for s in ikpu):
            return "NO_IKPU"
        if any(s in text for s in ("communicator", "javob bermadi", "connection", "timeout", "not configured")):
            return "UNREACHABLE"
        return "OTHER"
    text = low(error)
    if "chek raqamini qaytarmadi" in text:
        return "NO_NUMBER"
    if any(s in text for s in _SHIFT):
        return "SHIFT"
    if "cannot encode receipt" in text:
        return "SUMS"
    if "наличн" in text and "запрещ" in text:
        return "CASH"
    if "time_past" in text or "время чека" in text:
        return "TIME"
    if any(s in text for s in package):
        return "PACKAGE"
    if "выведен из оборота" in text:
        return "SOLD"
    if "маркировки не может быть пустым" in text:
        return "UNMARKED"
    if any(s in text for s in ikpu):
        return "IKPU"          # modul kodni rad etdi (yo'q emas — noto'g'ri); kassaning «IKPU yo'q»i — NOT_SENT da
    if any(s in text for s in _MARKING):
        return "MARKING"
    if any(s in text for s in _VAT):
        return "VAT"
    return "OTHER"


def _clean(value: Any, limit: int) -> str | None:
    if value is None:
        return None
    text = "".join(c if (ord(c) >= 32 or c in "\n\t") else " " for c in str(value)).strip()
    if not text:
        return None
    return text if len(text) <= limit else text[:limit] + f"… [{len(text) - limit} ta belgi qisqartirildi]"


def mask(text: str | None) -> str | None:
    """So'rov / javob matnidagi token niqoblanadi (kassa o'zi ham niqoblaydi — bu ikkinchi himoya)."""
    return _TOKEN.sub(lambda m: m.group(1) + '"••••"', text) if text else text


def _naive(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.astimezone().replace(tzinfo=None) if value.tzinfo is not None else value


def _amount(value: Any) -> Decimal:
    try:
        out = Decimal(str(value or 0))
    except (InvalidOperation, ValueError):
        return Decimal("0")
    return out if out.is_finite() and abs(out) < Decimal("1e13") else Decimal("0")


async def _sales_by_external(session: AsyncSession, user, external_ids: Iterable[str]) -> dict[str, int]:
    """Sotuv raqami → sotuv id (qaytarish raqami — o'sha qaytarishning sotuvi). Faqat o'z kompaniyasi doirasida."""
    from apps.base.scoping import scope_sales
    from apps.sale.models import Sale, SaleReturn

    ids = sorted({e for e in external_ids if e})
    if not ids:
        return {}
    out: dict[str, int] = {}
    for ext, sid in (await session.execute(scope_sales(select(Sale.external_id, Sale.id).where(Sale.external_id.in_(ids)), user))).all():
        out[ext] = sid
    rest = [e for e in ids if e not in out]
    if rest:
        rows = (await session.execute(
            scope_sales(select(SaleReturn.external_id, SaleReturn.sale_id).join(Sale, Sale.id == SaleReturn.sale_id)
                        .where(SaleReturn.external_id.in_(rest)), user))).all()
        for ext, sid in rows:
            out[ext] = sid
    return out


async def _note_pending(session: AsyncSession, rows: list[dict]) -> None:
    """Hali PENDING turgan chekning «Sabab» matni: kassa aytgan sabab (holat va urinishlar o'zgarmaydi)."""
    latest: dict[int, dict] = {}
    for r in rows:
        if r["status"] == "PENDING" and r["sale_id"] and r["error"] and r["method"] == "fastSale":
            if r["sale_id"] not in latest or r["occurred_at"] >= latest[r["sale_id"]]["occurred_at"]:
                latest[r["sale_id"]] = r
    if not latest:
        return
    receipts = (await session.execute(select(FiscalReceipt).where(
        FiscalReceipt.sale_id.in_(latest), FiscalReceipt.status == FiscalReceiptStatus.PENDING).order_by(FiscalReceipt.id))).scalars().all()
    newest = {r.sale_id: r for r in receipts}                     # sotuvning oxirgi yozuvi
    for sale_id, receipt in newest.items():
        if (receipt.response or "").startswith("requeued by"):   # administrator izohi saqlanadi
            continue
        receipt.response = latest[sale_id]["error"][:MAX_ERROR]


async def ingest(session: AsyncSession, user, *, device_uuid: str, device_name: str | None, app_version: str | None,
                 events: list[Any]) -> list[str]:
    """Kassa yuborgan muammolarni yozadi (chaqiruvchi commit qiladi). Qaytaradi — QABUL QILINGAN kalitlar: kassa ularni
    yuborilgan deb belgilaydi. Muammo bo'lmagan (OK) yoki yaroqsiz yozuv ham «qabul qilingan» — u qayta kelmasin."""
    device_uuid = (device_uuid or "").strip()[:100]
    accepted: list[str] = []
    rows: list[dict] = []
    seen: set[str] = set()
    for e in list(events or [])[:MAX_EVENTS]:
        key = (getattr(e, "key", None) or "").strip()
        if not key:
            continue
        accepted.append(key)
        outcome = (getattr(e, "outcome", None) or "").strip().upper()
        when = _naive(getattr(e, "at", None))
        if len(key) > 160 or key in seen or outcome not in OUTCOMES or when is None:
            continue
        seen.add(key)
        status = (getattr(e, "status", None) or "").strip().upper()[:16] or None
        error, note = _clean(getattr(e, "error", None), MAX_ERROR), _clean(getattr(e, "note", None), MAX_ERROR)
        rows.append({
            "event_key": key, "company_id": getattr(user, "company_id", None), "branch_id": getattr(user, "branch_id", None),
            "user_id": getattr(user, "id", None), "username": (getattr(user, "username", None) or "")[:150] or None,
            "device_uuid": device_uuid or "?", "device_name": _clean(device_name, 150), "app_version": _clean(app_version, 30),
            "occurred_at": when, "method": (_clean(getattr(e, "method", None), 40) or "?"),
            "external_id": _clean(getattr(e, "external_id", None), 120), "sale_id": None,
            "outcome": outcome, "status": status, "reason": classify(outcome, status, error, note),
            "error": error, "note": note,
            "duration_ms": max(0, min(int(getattr(e, "duration_ms", 0) or 0), 2_000_000_000)),
            "amount": _amount(getattr(e, "amount", 0)),
            "request": mask(_clean(getattr(e, "request", None), MAX_BODY)),
            "response": mask(_clean(getattr(e, "response", None), MAX_BODY)),
            "created_at": datetime.now(),
        })
    if not rows:
        return accepted
    sales = await _sales_by_external(session, user, [r["external_id"] for r in rows])
    for r in rows:
        r["sale_id"] = sales.get(r["external_id"] or "")
    table = FiscalEvent.__table__
    stmt = pg_insert(table).values(rows)
    keep = ("status", "reason", "error", "note", "duration_ms", "amount", "request", "response", "sale_id", "outcome")
    await session.execute(stmt.on_conflict_do_update(
        index_elements=[table.c.event_key],
        set_={**{k: getattr(stmt.excluded, k) for k in keep}, "updated_at": datetime.now()}))
    await _note_pending(session, rows)
    return accepted


async def save_link(tenant_id: int | None, user, *, device_uuid: str, device_name: str | None, app_version: str | None,
                    link: Any, branch_name: str | None = None) -> None:
    """Kassaning modul bilan aloqa holati — markaziy bazada bitta qator (o'zi commit qiladi). Xato sotuvga ta'sir qilmaydi."""
    from config import tenancy

    device_uuid = (device_uuid or "").strip()[:100]
    if tenant_id is None or not device_uuid or link is None:
        return
    state = (getattr(link, "state", None) or "").strip().upper()
    state = state if state in LINK_STATES else "UNKNOWN"
    values = {
        "company_id": getattr(user, "company_id", None), "device_name": _clean(device_name, 150),
        "branch_id": getattr(user, "branch_id", None), "branch_name": _clean(branch_name, 200),
        "user_id": getattr(user, "id", None), "username": (getattr(user, "username", None) or "")[:150] or None,
        "app_version": _clean(app_version, 30), "link": state,
        "message": _clean(getattr(link, "message", None), MAX_ERROR) if state == "DOWN" else None,
        "link_at": _naive(getattr(link, "at", None)),
        "down_since": _naive(getattr(link, "down_since", None)) if state == "DOWN" else None,
        "pending": max(0, min(int(getattr(link, "pending", 0) or 0), 1_000_000)),
        "last_problem": _clean(getattr(link, "last_problem", None), MAX_ERROR),
        "address": _clean(getattr(link, "address", None), 200), "reported_at": datetime.now(),
    }
    table = FiscalLink.__table__
    async with tenancy.control_session() as control:
        stmt = pg_insert(table).values(tenant_id=tenant_id, device_uuid=device_uuid, created_at=datetime.now(), **values)
        await control.execute(stmt.on_conflict_do_update(index_elements=[table.c.tenant_id, table.c.device_uuid], set_=values))
        await control.commit()


# --------------------------------------------------------------------------- admin panel uchun

def till_view(row: FiscalLink, now: datetime | None = None) -> dict:
    """Kassa kartasi: holat (`tone`: ok | warn | bad | mute), sarlavha va izoh."""
    now = now or datetime.now()
    stale = row.reported_at is None or now - row.reported_at > timedelta(minutes=STALE_MINUTES)
    if row.link == "DOWN":
        tone, title = "bad", "E-POS javob bermayapti"
    elif row.pending:
        tone, title = "warn", f"{row.pending} ta chek kutmoqda"
    elif row.last_problem:
        tone, title = "warn", "Oxirgi chek rad etilgan"
    elif row.link == "OK":
        tone, title = "ok", "Ishlayapti"
    else:
        tone, title = "mute", "Hali almashinuv bo'lmagan"
    since = ""
    if row.link == "DOWN" and row.down_since:
        since = ago(row.down_since, now) + " beri"
    return {"row": row, "tone": "mute" if stale else tone, "live_tone": tone, "title": title, "stale": stale, "since": since,
            "reported": ago(row.reported_at, now) + " oldin" if row.reported_at else "—",
            "detail": (row.message if row.link == "DOWN" else row.last_problem) or ""}


def ago(when: datetime | None, now: datetime | None = None) -> str:
    if when is None:
        return "—"
    seconds = max(0, int(((now or datetime.now()) - when).total_seconds()))
    if seconds < 90:
        return "1 daqiqa"
    if seconds < 3600:
        return f"{seconds // 60} daqiqa"
    if seconds < 86400:
        return f"{seconds // 3600} soat"
    return f"{seconds // 86400} kun"


def _rank(view: dict) -> tuple:
    order = {"bad": 0, "warn": 1, "mute": 2, "ok": 3}
    return (view["stale"], order.get(view["live_tone"], 9), -(view["row"].pending or 0), view["row"].tenant_id, view["row"].id)


async def tills(tenant_id: int | None = None) -> list[dict]:
    """Kassalar (E-POS sozlangan qurilmalar) — muammolisi oldin. `tenant_id` — bitta kompaniya; None — hammasi."""
    from config import tenancy

    async with tenancy.control_session() as control:
        q = select(FiscalLink)
        if tenant_id is not None:
            q = q.where(FiscalLink.tenant_id == tenant_id)
        rows = (await control.execute(q.limit(5000))).scalars().all()
    now = datetime.now()
    return sorted((till_view(r, now) for r in rows), key=_rank)


def events_query(company_id: int | None, *, q: str = "", reason: str = "", outcome: str = "", device: str = "",
                 branch_id: int | None = None, date_from=None, date_to=None):
    """Muammolar so'rovi. Sabab tanlanmagan bo'lsa `NOT_PROBLEMS` (kassir E-POS'ni o'zi o'chirgan) kirmaydi —
    ularni faqat o'sha sababni aniq so'rab ko'rish mumkin."""
    query = select(FiscalEvent).where(FiscalEvent.deleted_at.is_(None))
    if company_id is not None:
        query = query.where(FiscalEvent.company_id == company_id)
    if reason in REASONS:
        query = query.where(FiscalEvent.reason == reason)
    else:
        query = query.where(FiscalEvent.reason.notin_(NOT_PROBLEMS))
    if outcome in OUTCOMES:
        query = query.where(FiscalEvent.outcome == outcome)
    if device:
        query = query.where(FiscalEvent.device_uuid == device)
    if branch_id:
        query = query.where(FiscalEvent.branch_id == branch_id)
    if date_from:
        query = query.where(FiscalEvent.occurred_at >= date_from)
    if date_to:
        query = query.where(FiscalEvent.occurred_at < date_to + timedelta(days=1))
    if q:
        like = f"%{q}%"
        query = query.where(FiscalEvent.external_id.ilike(like) | FiscalEvent.error.ilike(like) | FiscalEvent.note.ilike(like)
                            | FiscalEvent.username.ilike(like) | FiscalEvent.device_name.ilike(like))
    return query


async def reason_counts(session: AsyncSession, query) -> list[dict]:
    """Filtrga tushgan muammolar sabab turi bo'yicha — ko'pi oldin."""
    sub = query.subquery()
    rows = (await session.execute(select(sub.c.reason, func.count(), func.count(func.distinct(sub.c.external_id)))
                                  .group_by(sub.c.reason))).all()
    out = [{"key": k, "title": REASONS.get(k, k), "hint": REASON_HINTS.get(k, ""), "count": n, "docs": d} for k, n, d in rows]
    out.sort(key=lambda r: (-r["count"], list(REASONS).index(r["key"]) if r["key"] in REASONS else 99))
    return out


async def receipt_states(session: AsyncSession, sale_ids: Iterable[int]) -> dict[int, str]:
    """Sotuv → fiskal chekning HOZIRGI holati (muammo keyin hal bo'lgan bo'lishi mumkin)."""
    ids = sorted({i for i in sale_ids if i})
    if not ids:
        return {}
    rows = (await session.execute(select(FiscalReceipt.sale_id, FiscalReceipt.status, FiscalReceipt.id)
                                  .where(FiscalReceipt.sale_id.in_(ids)).order_by(FiscalReceipt.id))).all()
    return {sale_id: getattr(status, "value", status) for sale_id, status, _ in rows}


NOW_TITLES = {"SUCCESS": ("imzolangan", "b-ok"), "PENDING": ("kutmoqda", "b-warn"), "FAILED": ("rad etilgan", "b-bad"),
              "NOT_REQUIRED": ("kerak emas", "b-mute")}
