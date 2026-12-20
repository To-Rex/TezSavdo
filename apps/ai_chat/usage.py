"""AI sarfi: kim qancha ishlatdi (tokenlar va taxminiy narx), ixtiyoriy cheklovlar va kompaniya sozlamalari.

  * Har model chaqiruvi `ai_usage` ga yoziladi (`record`): foydalanuvchi, provayder, model, kirish / chiqish tokenlari.
    Token sonini provayderning o'zi beradi; bermasa — matn uzunligidan taxmin qilinadi (`estimated`).
  * Narx — TAXMINIY: 1 mln token narxi provayder sozlamasidan (`price_in` / `price_out`) yoki ma'lum modellar uchun
    ichki jadvaldan (`PRICES`). Narx noma'lum bo'lsa summa yozilmaydi (faqat tokenlar) — hisob-kitobning asl manbai
    provayderning o'z kabineti.
  * Kesh: kirish tokenlarining keshdan o'qilgan qismi (`cached_tokens`) alohida yoziladi va arzonroq hisoblanadi —
    Claude modellari uchun ichki narx bilan (keshga yozish 1.25×), boshqa provayderda sozlamadagi «kesh narxi» bilan;
    kesh narxi noma'lum bo'lsa to'liq kirish narxida (summa oshirib ko'rsatilishi mumkin, kamaytirib emas).
  * Cheklovlar STANDART HOLATDA YO'Q. Administrator istasa qo'yadi (`limits` sozlamasi): bir foydalanuvchiga kunlik /
    oylik token, oylik summa; kompaniyaga oylik token / summa; alohida foydalanuvchi uchun o'z chegarasi. 0 — cheklov
    yo'q. SUPERADMIN cheklanmaydi. Chegaraga yetganda yangi so'rov qabul qilinmaydi (`check`).
  * Sozlamalar (`ai_settings`, kalit → JSON): `limits`, `privacy` (`apps/ai_chat/privacy.py`).
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.ai_chat.models import AiSetting, AiUsage

MILLION = Decimal(1_000_000)

# 1 mln token narxi (AQSh dollari): (kirish, chiqish, keshdan o'qish). Faqat manbasi aniq modellar; qolganlari uchun
# narxni administrator provayder sozlamasida o'zi kiritadi. Claude Haiku 5.5 — 100 ming tokengacha bo'lgan so'rov narxi.
# Kesh: Claude'da keshdan o'qish kirish narxining ~0.1× (Fable 5.2 / 5.1 — 0.025×, Opus 5.5 va Sonnet 5.5 — 0.05×),
# keshga yozish — 1.25× (5 daqiqalik). Deploy modellarida kesh narxi noma'lum (None — kirish narxida hisoblanadi).
PRICES: dict[str, tuple[str, str, str | None]] = {
    "claude-fable-5-2": ("8", "40", "0.20"),
    "claude-fable-5-1": ("10", "50", "0.25"),
    "claude-opus-5-5": ("4", "20", "0.20"),
    "claude-opus-5": ("5", "25", "0.50"),
    "claude-sonnet-5-5": ("2", "10", "0.10"),
    "claude-haiku-5-5": ("0.10", "0.50", "0.01"),
    "deepseek-ai/deepseek-v4.1-flash-1214": ("0.10", "0.35", None),
    "zai-org/glm-5.3-flash": ("0.05", "0.17", None),
}
CACHE_WRITE_FACTOR = Decimal("1.25")      # Claude: keshga yozilgan tokenlar (5 daqiqalik kesh)

LIMIT_KEYS = ("user_daily_tokens", "user_monthly_tokens", "user_monthly_cost", "company_monthly_tokens", "company_monthly_cost")
USER_LIMIT_KEYS = ("daily_tokens", "monthly_tokens")
SOURCES = {"CHAT": "Suhbat", "REPORT": "Rejali hisobot", "MONITOR": "Kuzatuv", "VOICE": "Ovozli savol"}


# --------------------------------------------------------------------------- sozlamalar

async def get_setting(session: AsyncSession, key: str) -> dict:
    row = (await session.execute(select(AiSetting).where(AiSetting.key == key, AiSetting.deleted_at.is_(None)))).scalar_one_or_none()
    return dict(row.value) if row is not None and isinstance(row.value, dict) else {}


async def set_setting(session: AsyncSession, key: str, value: dict, username: str = "") -> None:
    """Sozlamani yozadi (chaqiruvchi commit qiladi)."""
    row = (await session.execute(select(AiSetting).where(AiSetting.key == key))).scalar_one_or_none()
    if row is None:
        session.add(AiSetting(key=key, value=value, updated_by=username or None))
    else:
        row.value, row.updated_by, row.deleted_at = value, username or None, None


def _num(value: Any) -> float:
    try:
        out = float(str(value).replace(" ", "").replace(",", "."))
    except (TypeError, ValueError):
        return 0.0
    return out if out > 0 and out == out and out != float("inf") else 0.0


def clean_limits(raw: Any) -> dict:
    """Cheklovlarni tartibga keltiradi: manfiy / buzuq qiymat — 0 (cheklov yo'q)."""
    raw = raw if isinstance(raw, dict) else {}
    out: dict = {}
    for key in LIMIT_KEYS:
        value = _num(raw.get(key))
        out[key] = round(value, 2) if key.endswith("_cost") else int(value)
    users: dict = {}
    for uid, item in (raw.get("users") or {}).items() if isinstance(raw.get("users"), dict) else ():
        if not isinstance(item, dict):
            continue
        try:
            key = str(int(uid))
        except (TypeError, ValueError):
            continue
        users[key] = {k: int(_num(item.get(k))) for k in USER_LIMIT_KEYS}
    out["users"] = users
    return out


async def limits(session: AsyncSession) -> dict:
    return clean_limits(await get_setting(session, "limits"))


def has_limits(lim: dict) -> bool:
    return any(lim.get(k) for k in LIMIT_KEYS) or bool(lim.get("users"))


# --------------------------------------------------------------------------- narx

def _dec(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        out = Decimal(str(value).replace(" ", "").replace(",", "."))
    except Exception:  # noqa: BLE001
        return None
    return out if out.is_finite() and out >= 0 else None


def price_of(cfg) -> tuple[Decimal | None, Decimal | None, str]:
    """(kirish, chiqish, manba): provayder sozlamasidagi narx ustun; bo'lmasa ichki jadval; bo'lmasa noma'lum."""
    own_in, own_out = _dec(getattr(cfg, "price_in", None)), _dec(getattr(cfg, "price_out", None))
    if own_in is not None or own_out is not None:
        return own_in or Decimal(0), own_out or Decimal(0), "provider"
    known = PRICES.get(str(getattr(cfg, "model", "") or "").strip().lower())
    if known:
        return Decimal(known[0]), Decimal(known[1]), "builtin"
    return None, None, ""


def cache_price_of(cfg) -> Decimal | None:
    """Keshdan o'qilgan kirish tokenlari narxi: sozlamadagi; bo'lmasa (narxlar ichki jadvaldan olinayotgan bo'lsa) ichki;
    noma'lum — None (kirish narxida hisoblanadi)."""
    own = _dec(getattr(cfg, "price_cache", None))
    if own is not None:
        return own
    if price_of(cfg)[2] == "builtin":
        known = PRICES[str(cfg.model).strip().lower()][2]
        return Decimal(known) if known is not None else None
    return None


def cost_of(cfg, input_tokens: int, output_tokens: int, cached_tokens: int = 0, cache_write_tokens: int = 0) -> Decimal | None:
    """Taxminiy summa. `input_tokens` — jami kirish (keshdan o'qilgan va keshga yozilganlari ichida)."""
    price_in, price_out, source = price_of(cfg)
    if not source:
        return None
    cached = max(0, min(int(cached_tokens or 0), int(input_tokens)))
    written = max(0, min(int(cache_write_tokens or 0), int(input_tokens) - cached))
    price_cache = cache_price_of(cfg)
    total = (Decimal(int(input_tokens) - cached - written) * price_in
             + Decimal(cached) * (price_cache if price_cache is not None else price_in)
             + Decimal(written) * price_in * (CACHE_WRITE_FACTOR if getattr(cfg, "family", "") == "anthropic" else Decimal(1))
             + Decimal(output_tokens) * price_out)
    return (total / MILLION).quantize(Decimal("0.000001"))


def estimate_tokens(chars: int) -> int:
    """Provayder token sonini bermaganda: ~4 belgi — 1 token (qo'pol taxmin)."""
    return max(0, int(chars) // 4)


# --------------------------------------------------------------------------- yozish

async def record(store: AsyncSession, scope, cfg, done, *, chat_id: int | None, source: str = "CHAT", prompt_chars: int = 0) -> AiUsage | None:
    """Bitta model chaqiruvining sarfini yozadi. Xatosi suhbatni buzmaydi."""
    usage = getattr(done, "usage", None) or {}
    tokens_in, tokens_out = usage.get("input"), usage.get("output")
    estimated = tokens_in is None and tokens_out is None
    if tokens_in is None:
        tokens_in = estimate_tokens(prompt_chars)
    if tokens_out is None:
        tokens_out = estimate_tokens(len(getattr(done, "text", "") or ""))
    try:
        shared = bool(getattr(cfg, "shared", False))
        title = (cfg.title or cfg.spec.title)[:120]
        row = AiUsage(
            user_id=scope.user_id, username=scope.username or None, role=scope.role, chat_id=chat_id, source=source,
            provider_id=cfg.id, provider_kind=cfg.kind,
            # umumiy (platforma) provayderi «Xarajatlar»da ajralib tursin — to'lov bitta platforma akkauntidan ketadi
            provider_title=(("Umumiy · " + title) if shared else title)[:120],
            model=str(getattr(done, "model", "") or cfg.model)[:160], input_tokens=int(tokens_in or 0), output_tokens=int(tokens_out or 0),
            cached_tokens=min(int(usage.get("cached") or 0), int(tokens_in or 0)),
            cost=cost_of(cfg, int(tokens_in or 0), int(tokens_out or 0), int(usage.get("cached") or 0), int(usage.get("cache_write") or 0)),
            estimated=estimated)
        store.add(row)
        await store.commit()
        return row
    except Exception:  # noqa: BLE001
        await store.rollback()
        return None


# --------------------------------------------------------------------------- hisob

def day_start(now: datetime | None = None) -> datetime:
    return datetime.combine((now or datetime.now()).date(), time.min)


def month_start(now: datetime | None = None) -> datetime:
    return datetime.combine((now or datetime.now()).date().replace(day=1), time.min)


async def spent(session: AsyncSession, since: datetime, user_id: int | None = None, *, everyone: bool = False) -> dict:
    """{tokens, cost, calls} — `since` dan beri; `everyone` — butun kompaniya."""
    q = select(func.coalesce(func.sum(AiUsage.input_tokens + AiUsage.output_tokens), 0), func.coalesce(func.sum(AiUsage.cost), 0),
               func.count(AiUsage.id)).where(AiUsage.created_at >= since)
    if not everyone:
        q = q.where(AiUsage.user_id == user_id)
    tokens, cost, calls = (await session.execute(q)).one()
    return {"tokens": int(tokens or 0), "cost": float(cost or 0), "calls": int(calls or 0)}


def user_limits(lim: dict, user_id: int | None) -> tuple[int, int, float]:
    """(kunlik token, oylik token, oylik summa) — shu foydalanuvchi uchun; o'z chegarasi bo'lsa umumiysi o'rnida."""
    own = (lim.get("users") or {}).get(str(user_id))
    daily = own["daily_tokens"] if own is not None else lim.get("user_daily_tokens", 0)
    monthly = own["monthly_tokens"] if own is not None else lim.get("user_monthly_tokens", 0)
    return int(daily or 0), int(monthly or 0), float(lim.get("user_monthly_cost") or 0)


def fmt_tokens(n: int | float) -> str:
    return f"{int(n):,}".replace(",", " ")


def fmt_cost(value: float | Decimal | None) -> str:
    if value is None:
        return "—"
    value = float(value)
    return f"${value:,.2f}".replace(",", " ") if value >= 1 else f"${value:.4f}".rstrip("0").rstrip(".") if value else "$0"


async def check(session: AsyncSession, scope) -> str | None:
    """Cheklovga yetilgan bo'lsa — foydalanuvchiga ko'rsatiladigan xabar; aks holda None. Cheklov yo'q — hech narsa
    so'ralmaydi. SUPERADMIN cheklanmaydi."""
    if scope.superadmin:
        return None
    lim = await limits(session)
    if not has_limits(lim):
        return None
    daily, monthly, monthly_cost = user_limits(lim, scope.user_id)
    tail = " Administrator cheklovni o'zgartirishi mumkin (MX Agent → Xarajatlar)."
    if daily:
        used = (await spent(session, day_start(), scope.user_id))["tokens"]
        if used >= daily:
            return f"Bugungi AI limitingiz tugadi: {fmt_tokens(used)} / {fmt_tokens(daily)} token. Ertaga yangilanadi." + tail
    if monthly or monthly_cost:
        mine = await spent(session, month_start(), scope.user_id)
        if monthly and mine["tokens"] >= monthly:
            return f"Shu oylik AI limitingiz tugadi: {fmt_tokens(mine['tokens'])} / {fmt_tokens(monthly)} token." + tail
        if monthly_cost and mine["cost"] >= monthly_cost:
            return f"Shu oylik AI limitingiz tugadi: {fmt_cost(mine['cost'])} / {fmt_cost(monthly_cost)}." + tail
    if lim["company_monthly_tokens"] or lim["company_monthly_cost"]:
        total = await spent(session, month_start(), everyone=True)
        if lim["company_monthly_tokens"] and total["tokens"] >= lim["company_monthly_tokens"]:
            return (f"Kompaniyaning shu oylik AI limiti tugadi: {fmt_tokens(total['tokens'])} / "
                    f"{fmt_tokens(lim['company_monthly_tokens'])} token." + tail)
        if lim["company_monthly_cost"] and total["cost"] >= lim["company_monthly_cost"]:
            return f"Kompaniyaning shu oylik AI limiti tugadi: {fmt_cost(total['cost'])} / {fmt_cost(lim['company_monthly_cost'])}." + tail
    return None


async def mine(session: AsyncSession, scope) -> dict:
    """Foydalanuvchining o'z sarfi (suhbat sahifasidagi kichik ko'rsatkich): bugun, shu oy, chegarasi."""
    today, month = await spent(session, day_start(), scope.user_id), await spent(session, month_start(), scope.user_id)
    out = {"today_tokens": today["tokens"], "month_tokens": month["tokens"], "month_cost": round(month["cost"], 4),
           "daily_limit": 0, "monthly_limit": 0}
    if not scope.superadmin:
        lim = await limits(session)
        out["daily_limit"], out["monthly_limit"], _ = user_limits(lim, scope.user_id)
    return out


async def report(session: AsyncSession, since: datetime, until: datetime) -> dict:
    """«Xarajatlar» sahifasi: jami, foydalanuvchilar, modellar va kunlar bo'yicha (`since` ≤ vaqt < `until`)."""
    period = (AiUsage.created_at >= since, AiUsage.created_at < until)
    tokens_in, tokens_out = func.coalesce(func.sum(AiUsage.input_tokens), 0), func.coalesce(func.sum(AiUsage.output_tokens), 0)
    cost, calls = func.coalesce(func.sum(AiUsage.cost), 0), func.count(AiUsage.id)
    unpriced = func.coalesce(func.sum(AiUsage.input_tokens + AiUsage.output_tokens).filter(AiUsage.cost.is_(None)), 0)
    cached = func.coalesce(func.sum(AiUsage.cached_tokens), 0)

    def shape(row, *head) -> dict:
        i, o, c, n, u, k = row[len(head):]
        return {**dict(zip(head, row[:len(head)])), "input": int(i), "output": int(o), "tokens": int(i) + int(o), "cost": float(c),
                "calls": int(n), "unpriced": int(u), "cached": int(k)}

    total = shape((await session.execute(select(tokens_in, tokens_out, cost, calls, unpriced, cached).where(*period))).one())
    users = [shape(r, "user_id", "username", "role", "last") for r in (await session.execute(
        select(AiUsage.user_id, func.max(AiUsage.username), func.max(AiUsage.role), func.max(AiUsage.created_at),
               tokens_in, tokens_out, cost, calls, unpriced, cached)
        .where(*period).group_by(AiUsage.user_id).order_by(cost.desc(), (tokens_in + tokens_out).desc()))).all()]
    models = [shape(r, "provider", "model") for r in (await session.execute(
        select(func.coalesce(AiUsage.provider_title, AiUsage.provider_kind), AiUsage.model, tokens_in, tokens_out, cost, calls, unpriced, cached)
        .where(*period).group_by(func.coalesce(AiUsage.provider_title, AiUsage.provider_kind), AiUsage.model)
        .order_by(cost.desc(), (tokens_in + tokens_out).desc()))).all()]
    sources = [shape(r, "source") for r in (await session.execute(
        select(AiUsage.source, tokens_in, tokens_out, cost, calls, unpriced, cached).where(*period).group_by(AiUsage.source))).all()]
    day = func.date(AiUsage.created_at)
    by_day = {r[0]: shape(r, "day") for r in (await session.execute(
        select(day, tokens_in, tokens_out, cost, calls, unpriced, cached).where(*period).group_by(day).order_by(day))).all()}
    days = []
    cursor, last = since.date(), (until - timedelta(seconds=1)).date()
    while cursor <= last and len(days) < 400:
        days.append(by_day.get(cursor) or {"day": cursor, "input": 0, "output": 0, "tokens": 0, "cost": 0.0, "calls": 0, "unpriced": 0, "cached": 0})
        cursor += timedelta(days=1)
    return {"total": total, "users": users, "models": models, "sources": sources, "days": days}


def period_of(preset: str, date_from: str = "", date_to: str = "", now: datetime | None = None) -> tuple[datetime, datetime, str]:
    """Davr: today | 7d | month (standart) | prev | custom. (boshi, oxiri (kirmaydi), kalit)."""
    now = now or datetime.now()
    today = day_start(now)
    if preset == "today":
        return today, today + timedelta(days=1), "today"
    if preset == "7d":
        return today - timedelta(days=6), today + timedelta(days=1), "7d"
    if preset == "prev":
        end = month_start(now)
        return month_start(end - timedelta(days=1)), end, "prev"
    if preset == "custom":
        try:
            start = datetime.combine(date.fromisoformat(date_from), time.min)
            end = datetime.combine(date.fromisoformat(date_to or date_from), time.min) + timedelta(days=1)
            if start < end and (end - start).days <= 400:
                return start, end, "custom"
        except ValueError:
            pass
    return month_start(now), today + timedelta(days=1), "month"
