"""Butun internet bo'yicha rasm qidiruvi — provayderlar va sozlama (admin «Rasmlarni ommaviy topish» → «Internet qidiruvi»).

Mahalliy tovarlar (ochiq bazalarda yo'q) faqat veb qidiruvi orqali topiladi. Buning uchun rasmiy, kalitli API kerak:
- `serper` — Serper (Google rasmlari natijalari), `POST https://google.serper.dev/images`, sarlavha `X-API-KEY`;
- `brave`  — Brave Search API, `GET https://api.search.brave.com/res/v1/images/search`, sarlavha `X-Subscription-Token`.
Sayt sahifalarini «qirqish» yoki birovning ichki API'si ishlatilmaydi.

Sozlama MARKAZIY bazada (`image_web_search`, bitta qator): provayder, shifrlangan kalit (API kalitlari kabi Fernet),
yoqilgan/o'chirilgan, kunlik so'rov limiti va hisoblagichlar — SUPERADMIN admin paneldan kiritadi, serverga kirish
shart emas. Eski yo'l saqlangan: qator bo'lmasa/o'chirilgan bo'lsa `.env` dagi `BRAVE_SEARCH_API_KEY` ishlaydi.
Har so'rov sanaladi (pul sarfi ko'rinib tursin); limit tugasa qidiruv to'xtaydi, xato sababi `last_error` da.
Natijalar yagona ko'rinishda: title, image, thumb, page, site, width, height. Tarmoq `image_lookup.use_fetcher()`
orqali almashtiriladi (testlar; POST tanasi so'rov satriga qo'shib beriladi).
"""
from __future__ import annotations

import json
import os
import time
from datetime import date, datetime
from typing import Optional
from urllib.parse import quote, urlparse

import httpx
from sqlalchemy import Boolean, Date, DateTime, Integer, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from apps.product import image_lookup
from config import tenancy
from config.tenancy import ControlBase

BRAVE_URL = "https://api.search.brave.com/res/v1/images/search"
SERPER_URL = "https://google.serper.dev/images"
BRAVE_KEY_ENV = "BRAVE_SEARCH_API_KEY"
PROVIDERS = {"serper": "Serper — Google rasmlari", "brave": "Brave Search"}
CACHE_SECONDS = 20.0

# Tovar rasmi uchun yaroqsiz manbalar: retsept/yangilik/ijtimoiy tarmoq/fotobank — sarlavha mos kelsa ham rasm tovarniki emas
BLOCKED_SITES = ("pinterest.", "youtube.", "youtu.be", "instagram.", "facebook.", "tiktok.", "vk.com", "ok.ru", "dzen.ru",
                 "t.me", "twitter.", "x.com", "shutterstock.", "istockphoto.", "depositphotos.", "freepik.", "alamy.",
                 "dreamstime.", "123rf.", "gettyimages.", "gotovim.", "povar.", "povarenok.", "eda.ru", "russianfood.",
                 "1000.menu", "iamcook.", "wikipedia.", "wikimedia.", "livejournal.", "otzovik.", "irecommend.")
# Do'kon va marketpleyslar — tovar kartasi rasmi bo'lishi ehtimoli yuqori (saralashda oldinga)
SHOP_SITES = ("uzum.uz", "ozon.", "ozone.ru", "wildberries.", "wbbasket.", "market.yandex", "korzinka.uz", "makro.uz",
              "havasfood", "baraka", "magnit.ru", "perekrestok.", "vkusvill.", "lenta.com", "auchan.", "metro-cc.",
              "sbermarket.", "kuper.ru", "arbuz.kz", "kaspi.kz", "glovo", "express24", "komus.ru", "sima-land.", "utkonos.")


class ImageWebSearch(ControlBase):
    """Internet rasm qidiruvi sozlamasi — bitta qator (id = 1)."""
    __tablename__ = "image_web_search"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    provider: Mapped[str] = mapped_column(String(20), nullable=False, default="")
    api_key_enc: Mapped[str] = mapped_column(Text, nullable=False, default="")
    key_hint: Mapped[str] = mapped_column(String(40), nullable=False, default="")
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    daily_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=0)          # 0 — chegarasiz
    used_today: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    used_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    total_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_ok_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_error: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    last_error_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    updated_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class AuthError(Exception):
    """Kalit qabul qilinmadi."""


class LimitError(Exception):
    """Provayder limiti/balansi yoki bizning kunlik limit tugadi."""


def mask_key(key: str) -> str:
    return (key[:4] + "…" + key[-4:]) if len(key) > 10 else "…"


# ======================= SOZLAMA =======================
_cache: dict = {"key": None, "at": 0.0, "row": None}


def invalidate() -> None:
    _cache.update(key=None, at=0.0, row=None)


async def _load() -> Optional[dict]:
    """Markaziy bazadagi qator (kalit ochilgan holda) yoki None. Jadval yo'q / baza band — None."""
    from apps.apikey.service import decrypt_key
    try:
        async with tenancy.control_session() as s:
            r = await s.get(ImageWebSearch, 1)
        if r is None:
            return None
        key = ""
        if r.api_key_enc:
            try:
                key = decrypt_key(r.api_key_enc)
            except Exception:  # noqa: BLE001 — server siri almashgan: kalitni qayta kiritish kerak
                key = ""
        return {"provider": r.provider, "key": key, "hint": r.key_hint, "enabled": bool(r.enabled), "daily_limit": r.daily_limit,
                "used_today": r.used_today, "used_date": r.used_date, "total_used": r.total_used, "last_ok_at": r.last_ok_at,
                "last_error": r.last_error or "", "last_error_at": r.last_error_at, "updated_by": r.updated_by or ""}
    except Exception:  # noqa: BLE001
        return None


def snapshot() -> dict:
    """Joriy sozlama (keshdan, tarmoqsiz). `enabled` — qidiruvda ishlatsa bo'ladi; `left` — bugungi qolgan so'rovlar
    (None — chegarasiz). Markaziy qator yoqilmagan bo'lsa `.env` kaliti (Brave) ishlatiladi — avvalgi yo'l."""
    row = _cache["row"] if _cache["key"] == str(tenancy.control_engine.url) else None
    base = {"enabled": False, "provider": "", "provider_name": "", "key": "", "hint": "", "source": "none", "daily_limit": 0,
            "used_today": 0, "left": None, "total_used": 0, "last_ok_at": None, "last_error": "", "last_error_at": None,
            "configured": False, "updated_by": ""}
    if row:
        used = row["used_today"] if row["used_date"] == date.today() else 0
        base.update(provider=row["provider"], provider_name=PROVIDERS.get(row["provider"], row["provider"]), hint=row["hint"],
                    daily_limit=row["daily_limit"], used_today=used, total_used=row["total_used"], last_ok_at=row["last_ok_at"],
                    last_error=row["last_error"], last_error_at=row["last_error_at"], configured=bool(row["key"]),
                    updated_by=row["updated_by"],
                    left=max(0, row["daily_limit"] - used) if row["daily_limit"] else None)
        if row["enabled"] and row["key"] and row["provider"] in PROVIDERS:
            base.update(enabled=True, key=row["key"], source="db")
            return base
    env = os.getenv(BRAVE_KEY_ENV, "").strip()
    if env:
        base.update(enabled=True, provider="brave", provider_name=PROVIDERS["brave"], key=env, hint=mask_key(env),
                    source="env", daily_limit=0, left=None)
    return base


async def config(force: bool = False) -> dict:
    """Sozlamani (kerak bo'lsa bazadan yangilab) qaytaradi — 20 soniya keshlanadi."""
    key = str(tenancy.control_engine.url)
    if force or _cache["key"] != key or time.monotonic() - _cache["at"] >= CACHE_SECONDS:
        _cache.update(key=key, at=time.monotonic(), row=await _load())
    return snapshot()


async def _note(*, ok: bool, error: str = "") -> None:
    """Hisoblagich va oxirgi holat (faqat markaziy sozlama ishlatilganda). Xatosi qidiruvni buzmaydi."""
    row = _cache["row"]
    try:
        async with tenancy.control_engine.begin() as conn:
            if ok:
                await conn.execute(text(
                    "UPDATE image_web_search SET used_today = CASE WHEN used_date = :d THEN used_today + 1 ELSE 1 END, "
                    "used_date = :d, total_used = total_used + 1, last_ok_at = :now WHERE id = 1"),
                    {"d": date.today(), "now": datetime.now()})
            else:
                await conn.execute(text("UPDATE image_web_search SET last_error = :e, last_error_at = :now WHERE id = 1"),
                                   {"e": error[:300], "now": datetime.now()})
    except Exception:  # noqa: BLE001
        pass
    if row is not None:
        if ok:
            row["used_today"] = (row["used_today"] if row["used_date"] == date.today() else 0) + 1
            row["used_date"] = date.today()
            row["total_used"] += 1
            row["last_ok_at"] = datetime.now()
        else:
            row["last_error"], row["last_error_at"] = error[:300], datetime.now()


# ======================= PROVAYDERLAR =======================
async def _request(url: str, *, headers: dict, body: Optional[dict] = None) -> tuple[int, bytes]:
    if image_lookup._fetcher is not None:
        if body is not None:
            url += "?" + "&".join(f"{k}={quote(str(v), safe='')}" for k, v in body.items())
        status, _h, data = await image_lookup._fetcher(url)
        return status, data
    async with httpx.AsyncClient(timeout=httpx.Timeout(15.0), headers={"User-Agent": image_lookup.USER_AGENT, **headers}) as client:
        resp = await (client.post(url, json=body) if body is not None else client.get(url))
        return resp.status_code, resp.content[:3 * 1024 * 1024]


def _raise_for(status: int, data: bytes) -> None:
    if status == 200:
        return
    detail = data[:160].decode("utf-8", "replace").strip()
    if status in (401, 403):
        raise AuthError("API kaliti qabul qilinmadi")
    if status in (402, 429) or "credit" in detail.lower():
        raise LimitError(f"provayder limiti yoki balansi tugagan (HTTP {status})")
    raise RuntimeError(f"HTTP {status}" + (f": {detail}" if detail else ""))


async def _brave(query: str, key: str) -> list[dict]:
    url = BRAVE_URL + "?" + "&".join(f"{k}={quote(str(v), safe='')}" for k, v in
                                     {"q": query, "count": 30, "safesearch": "strict", "spellcheck": "false"}.items())
    status, data = await _request(url, headers={"X-Subscription-Token": key, "Accept": "application/json"})
    _raise_for(status, data)
    out = []
    for r in json.loads(data.decode("utf-8", "replace")).get("results") or []:
        if not isinstance(r, dict):
            continue
        props = r.get("properties") or {}
        out.append({"title": str(r.get("title") or ""), "image": str(props.get("url") or ""),
                    "thumb": str((r.get("thumbnail") or {}).get("src") or ""), "page": str(r.get("url") or ""),
                    "site": str(r.get("source") or ""), "width": int(props.get("width") or 0), "height": int(props.get("height") or 0)})
    return out


async def _serper(query: str, key: str) -> list[dict]:
    status, data = await _request(SERPER_URL, headers={"X-API-KEY": key, "Content-Type": "application/json"},
                                  body={"q": query, "gl": "uz", "hl": "ru", "num": 20})
    _raise_for(status, data)
    out = []
    for r in json.loads(data.decode("utf-8", "replace")).get("images") or []:
        if not isinstance(r, dict):
            continue
        out.append({"title": str(r.get("title") or ""), "image": str(r.get("imageUrl") or ""),
                    "thumb": str(r.get("thumbnailUrl") or ""), "page": str(r.get("link") or ""),
                    "site": str(r.get("domain") or r.get("source") or ""),
                    "width": int(r.get("imageWidth") or 0), "height": int(r.get("imageHeight") or 0)})
    return out


_FUNCS = {"brave": _brave, "serper": _serper}


def site_kind(*urls: str) -> str:
    """BLOCKED — tovar rasmi uchun yaroqsiz manba; SHOP — do'kon/marketpleys; '' — boshqa."""
    hosts = " ".join((urlparse(u).hostname or u or "").lower() for u in urls if u)
    if any(b in hosts for b in BLOCKED_SITES):
        return "BLOCKED"
    return "SHOP" if any(s in hosts for s in SHOP_SITES) else ""


async def run(query: str) -> list[dict]:
    """Bitta veb so'rov (joriy sozlama bilan). Yoqilmagan — []; kunlik limit tugagan — LimitError."""
    cfg = snapshot()
    if not cfg["enabled"]:
        return []
    if cfg["left"] == 0:
        raise LimitError(f"kunlik limit tugadi ({cfg['daily_limit']} ta so'rov) — ertaga davom etadi yoki limitni oshiring")
    try:
        results = await _FUNCS[cfg["provider"]](query, cfg["key"])
    except Exception as e:  # noqa: BLE001
        if cfg["source"] == "db":
            await _note(ok=False, error=f"{type(e).__name__}: {e}")
        raise
    if cfg["source"] == "db":
        await _note(ok=True)
    return results


# ======================= ADMIN AMALLARI =======================
async def save(provider: str, key: str, daily_limit: int, by: str) -> str:
    """Sozlamani saqlab yoqadi. Kalit bo'sh bo'lsa (provayder o'zgarmagan) avvalgisi qoladi. Kalit jonli sinov so'rovi
    bilan tekshiriladi: rad etilsa — ValueError; tarmoq xatosi bo'lsa saqlanadi va ogohlantirish qaytadi."""
    from apps.apikey.service import encrypt_key
    provider = (provider or "").strip().lower()
    if provider not in PROVIDERS:
        raise ValueError("Provayder tanlanmagan")
    key = (key or "").strip()
    current = await _load()
    if not key:
        if not current or not current["key"] or current["provider"] != provider:
            raise ValueError("API kalitini kiriting")
        key = current["key"]
    warning = ""
    try:
        await _FUNCS[provider]("coca cola", key)
    except AuthError:
        raise ValueError(f"{PROVIDERS[provider]}: kalit qabul qilinmadi — kalitni tekshirib qayta kiriting")
    except Exception as e:  # noqa: BLE001
        warning = f"sinov so'rovi o'tmadi ({str(e)[:120] or type(e).__name__}) — kalit saqlandi, «Sinab ko'rish» bilan tekshiring"
    async with tenancy.control_session() as s:
        row = await s.get(ImageWebSearch, 1)
        if row is None:
            row = ImageWebSearch(id=1)
            s.add(row)
        row.provider, row.api_key_enc, row.key_hint = provider, encrypt_key(key), mask_key(key)
        row.enabled, row.daily_limit = True, max(0, int(daily_limit or 0))
        row.last_error, row.last_error_at = (warning[:300] or None), (datetime.now() if warning else None)
        row.updated_by, row.updated_at = by[:100], datetime.now()
        await s.commit()
    invalidate()
    return warning


async def set_enabled(enabled: bool, by: str) -> None:
    async with tenancy.control_session() as s:
        row = await s.get(ImageWebSearch, 1)
        if row is None or not row.api_key_enc:
            raise ValueError("Avval kalit kiriting")
        row.enabled, row.updated_by, row.updated_at = enabled, by[:100], datetime.now()
        await s.commit()
    invalidate()


async def remove(by: str) -> None:
    async with tenancy.control_session() as s:
        row = await s.get(ImageWebSearch, 1)
        if row is not None:
            row.api_key_enc, row.key_hint, row.enabled = "", "", False
            row.updated_by, row.updated_at = by[:100], datetime.now()
            await s.commit()
    invalidate()
