"""Ommaviy landing sahifasi — domenga qarab.

`GET /` hamma domenda bitta yo'l; qaysi sahifa chiqishini so'rov kelgan domen hal qiladi:

    mxfood.uz, www.mxfood.uz   →  templates/landing_food.html   (MX Food — restoran / oshxona)
    fit.mxsoft.uz              →  templates/landing_fit.html    (MX Fit — fitnes zal)
    qolgan hamma domen          →  templates/landing.html        (TezSavdo — avvalgi sahifa, o'zgarmagan)

Notanish domen, IP manzil, domen sarlavhasi yo'q so'rov — hammasi avvalgi sahifani oladi: yangi domen ulansa hech
narsa buzilmaydi. Domen nomini mijoz yuboradi, shuning uchun u FAQAT shu ommaviy sahifalardan birini tanlaydi — undan
havola yasalmaydi, ruxsat tekshirilmaydi (bunday joyda ishlatma).

Domen `Host` dan va proksi qo'ygan `X-Forwarded-Host` dan o'qiladi (proksi `Host` ni o'zgartirib yuborsa ham asl nom
yo'qolmasin): bittasi ma'lum domen bo'lsa — o'sha sahifa. Port, `www.`, oxirgi nuqta va harf kattaligi hisobga
olinmaydi. Domen ro'yxatlari — `LANDING_FOOD_HOSTS` (vergul bilan; berilmasa `mxfood.uz`) va `LANDING_FIT_HOSTS`
(berilmasa `fit.mxsoft.uz`); `off` — o'sha sahifa hech qaysi domenda chiqmaydi. Ikkala ro'yxatda bitta domen bo'lsa,
MX Food ustun turadi (avvalgi xatti-harakat o'zgarmasin).

Sahifalar statik HTML (Jinja emas) — fayl `mtime` bo'yicha xotirada keshlanadi: har so'rovda bitta `stat`.

Har til o'z manzilida (`/` o'zbekcha, `/ru`, `/en`) va `<head>` (sarlavha, canonical, hreflang, Open Graph, tuzilgan
ma'lumot) server tomonda yig'iladi — `apps/landing_seo.py`; `robots.txt` va `sitemap.xml` ham domenning sahifasiga
qarab. Yig'ilgan sahifa ham keshlanadi (fayl yoki sozlama o'zgarguncha). Yig'ishda xato chiqsa — fayl o'zi beriladi:
bosh sahifa hech qachon xato bilan ochilmasin.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Iterable

from starlette.requests import Request
from starlette.responses import HTMLResponse, PlainTextResponse, Response

from apps import landing_seo as seo

log = logging.getLogger("landing")

SELL = "sell"
FOOD = "food"
FIT = "fit"
TEMPLATES = {SELL: "landing.html", FOOD: "landing_food.html", FIT: "landing_fit.html"}

FOOD_HOSTS_ENV = "LANDING_FOOD_HOSTS"
DEFAULT_FOOD_HOSTS = ("mxfood.uz",)
FIT_HOSTS_ENV = "LANDING_FIT_HOSTS"
DEFAULT_FIT_HOSTS = ("fit.mxsoft.uz",)
_OFF = {"off", "none", "-", "0", "false"}

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
_cache: dict[str, tuple[float | None, str]] = {}
_rendered: dict[tuple[str, str], tuple[tuple, str]] = {}


def clean_host(value) -> str:
    """`MXFood.uz:443` → `mxfood.uz`: kichik harf, portsiz, `www.` va oxirgi nuqtasiz. Bo'sh / yaroqsiz → ''."""
    host = str(value or "").strip().lower()
    if not host:
        return ""
    if host.startswith("["):                      # IPv6: `[::1]:8002`
        return host[1:].split("]", 1)[0]
    if host.count(":") == 1:                      # `domen:port`
        host = host.split(":", 1)[0]
    host = host.rstrip(".")
    if host.startswith("www."):
        host = host[4:]
    return host


def _hosts(env: str, default: Iterable[str]) -> frozenset[str]:
    """Domen ro'yxati: `ENV` (vergul bilan) yoki standart; bo'sh qiymat — standart; `off` — bo'sh to'plam."""
    raw = os.getenv(env)
    if raw is None or not raw.strip():
        names: Iterable[str] = default
    elif raw.strip().lower() in _OFF:
        return frozenset()
    else:
        names = raw.split(",")
    return frozenset(h for h in (clean_host(n) for n in names) if h)


def food_hosts() -> frozenset[str]:
    return _hosts(FOOD_HOSTS_ENV, DEFAULT_FOOD_HOSTS)


def fit_hosts() -> frozenset[str]:
    return _hosts(FIT_HOSTS_ENV, DEFAULT_FIT_HOSTS)


def request_hosts(request: Request) -> list[str]:
    """So'rov kelgan domen nomzodlari: proksi uzatgan asl nom(lar), keyin `Host`."""
    headers = request.headers
    found: list[str] = []
    for raw in (headers.get("x-forwarded-host") or "").split(","):
        host = clean_host(raw)
        if host and host not in found:
            found.append(host)
    host = clean_host(headers.get("host"))
    if host and host not in found:
        found.append(host)
    return found


def variant_for(hosts) -> str:
    """Domen(lar) → sahifa turi. Bitta nom (matn) ham, nomlar ro'yxati ham beriladi.

    Tartib muhim: avval MX Food (avvalgi xatti-harakat o'zgarmasin), keyin MX Fit, aks holda TezSavdo."""
    if isinstance(hosts, str) or hosts is None:
        hosts = [hosts]
    names = [clean_host(h) for h in hosts]
    if any(h in food_hosts() for h in names):
        return FOOD
    if any(h in fit_hosts() for h in names):
        return FIT
    return SELL


def page(variant: str = SELL) -> str:
    """Sahifa HTML'i (mtime bo'yicha keshlanadi — har so'rovda faqat `stat`)."""
    name = TEMPLATES.get(variant) or TEMPLATES[SELL]
    path = TEMPLATES_DIR / name
    try:
        mtime: float | None = path.stat().st_mtime
    except OSError:
        mtime = None
    cached = _cache.get(name)
    if cached is None or cached[0] != mtime:
        cached = (mtime, path.read_text(encoding="utf-8"))
        _cache[name] = cached
    return cached[1]


def variant_of(request: Request) -> str:
    return variant_for(request_hosts(request))


def _template(variant: str) -> tuple[str, str, float | None]:
    """(haqiqatda berilgan tur, HTML, mtime). Tur sahifasi o'qilmasa — avvalgi sahifa: domen bo'sh qolmasin."""
    try:
        html = page(variant)
    except OSError:
        if variant == SELL:
            raise
        variant, html = SELL, page(SELL)
    return variant, html, _cache[TEMPLATES[variant]][0]


def rendered(variant: str, lang: str = seo.DEFAULT_LANG) -> str:
    """Tayyor sahifa (`lang` tilida, to'liq `<head>` bilan). Fayl yoki sozlama o'zgarguncha keshda."""
    if lang not in seo.LANGS:
        lang = seo.DEFAULT_LANG
    variant, html, mtime = _template(variant)
    stamp = (mtime, len(html), seo.config_signature())
    hit = _rendered.get((variant, lang))
    if hit is not None and hit[0] == stamp:
        return hit[1]
    try:
        out = seo.render(html, variant, lang)
    except Exception:                              # sahifa tuzilishi kutilmagan — xom faylni beramiz
        log.exception("Landing sahifasini yig'ib bo'lmadi (%s, %s) — fayl o'zi berildi", variant, lang)
        return html
    _rendered[(variant, lang)] = (stamp, out)
    return out


def response_for(request: Request, lang: str = seo.DEFAULT_LANG) -> HTMLResponse:
    if lang not in seo.LANGS:
        lang = seo.DEFAULT_LANG
    return HTMLResponse(rendered(variant_of(request), lang), headers={"Content-Language": lang})


def robots_for(request: Request) -> PlainTextResponse:
    return PlainTextResponse(seo.robots(variant_of(request)))


def sitemap_for(request: Request) -> Response:
    return Response(seo.sitemap(variant_of(request)), media_type="application/xml")


def verification_for(name: str) -> HTMLResponse | None:
    """Qidiruv tizimining egalikni tasdiqlash fayli (`static/verify/`); yo'q bo'lsa None (chaqiruvchi 404 beradi)."""
    text = seo.verification_file(name)
    return None if text is None else HTMLResponse(text)
