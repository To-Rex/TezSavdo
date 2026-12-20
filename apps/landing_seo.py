"""Ommaviy landing sahifalarining SEO qismi: har til o'z manzilida, `<head>` server tomonda yig'iladi.

Sahifalar (`templates/landing.html`, `templates/landing_food.html`, `templates/landing_fit.html`) statik HTML: matn
o'zbekcha, ruscha va inglizchasi sahifa ichidagi skript lug'atida (`var I18N`), sarlavha / tavsif — `var meta` /
`var META` da. Qidiruv tizimi skriptni kutmaydi, shuning uchun shu modul o'sha lug'atni o'qib, sahifani kerakli tilda
TAYYOR holda beradi:

    /      o'zbekcha        /ru    ruscha        /en    inglizcha        (/uz → / ga 301)

Har sahifaga qo'yiladi (`render`): `<html lang>`, sarlavha va tavsif, `canonical`, `hreflang` (uch til + x-default),
Open Graph / Twitter kartasi (til bo'yicha rasm), ikonkalar, shrift `preload`, tuzilgan ma'lumot (JSON-LD:
Organization, WebSite, WebPage, FAQPage — savol-javoblar sahifaning o'zidan) va tasdiqlash teglari. `robots.txt` va
`sitemap.xml` ham shu yerdan (`robots`, `sitemap`).

Manzillar so'rov domenidan EMAS, sozlamadan yig'iladi — domen nomini mijoz yuboradi (`apps/landing.py`):
    LANDING_SELL_URL   TezSavdo sahifasining asosiy manzili (standart https://tezsavdo.uz)
    LANDING_FOOD_URL   MX Food sahifasiniki            (standart https://mxfood.uz)
    LANDING_FIT_URL    MX Fit sahifasiniki             (standart https://fit.mxsoft.uz)
Bir xil sahifani ko'rsatadigan boshqa domenlar (`market.mxsoft.uz`) `canonical` bilan shu asosiy manzilga ishora qiladi.

Tasdiqlash (Google Search Console, Yandex Webmaster, Bing) — ikki yo'l, ikkalasi hamma domenda ishlaydi:
  fayl      qidiruv tizimi bergan `google….html` / `yandex_….html` fayli `static/verify/` ga qo'yiladi — sayt ildizidan
            (`/google….html`) beriladi (`verification_file`);
  meta teg  `SEO_GOOGLE_VERIFICATION`, `SEO_YANDEX_VERIFICATION`, `SEO_BING_VERIFICATION` — kod(lar), vergul bilan;
            har biri bosh sahifaga meta teg bo'lib chiqadi.

Matn manbai bitta — sahifaning o'zi: yangi matn qo'shilsa `data-i18n` kaliti va uch tildagi qiymati sahifaga yoziladi,
bu yerga hech narsa qo'shilmaydi. Sahifa skripti til tugmasi bosilganda matnni joyida almashtiradi va manzilni
(`history.replaceState`) mos tilga o'tkazadi; boshqa tildagi sahifada o'zbekcha matnlarni serverdan oladi
(`window.__MX_LANDING`).
"""
from __future__ import annotations

import html as html_lib
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

LANGS = ("uz", "ru", "en")
DEFAULT_LANG = "uz"
OG_LOCALE = {"uz": "uz_UZ", "ru": "ru_RU", "en": "en_US"}
STATIC = "/static/landing"
OG_SIZE = (1200, 630)
PUBLISHER = "MX-Soft"

# Birinchi ekrandagi matn shriftlari — til bo'yicha (kirill / lotin fayllari alohida)
PRELOAD_FONTS = {
    "uz": ("unbounded-latin-roman", "onest-latin-roman"),
    "en": ("unbounded-latin-roman", "onest-latin-roman"),
    "ru": ("unbounded-cyrillic-roman", "onest-cyrillic-roman"),
}

ROBOTS_RULES = (
    "User-agent: *\n"
    "Allow: /\n"
    "Disallow: /retail-admin\n"
    "Disallow: /api\n"
    "Disallow: /setup\n"
)

VERIFICATION = (
    ("SEO_GOOGLE_VERIFICATION", "google-site-verification"),
    ("SEO_YANDEX_VERIFICATION", "yandex-verification"),
    ("SEO_BING_VERIFICATION", "msvalidate.01"),
)


@dataclass(frozen=True)
class Site:
    key: str                      # fayl nomlari: static/landing/<key>…
    name: str
    alt_names: tuple[str, ...]
    url_env: str
    default_url: str
    text_i18n: bool               # sahifa skripti `data-i18n` ni matn (textContent) qilib qo'yadimi, HTML (innerHTML)mi


SITES = {
    "sell": Site("tezsavdo", "TezSavdo", ("Tez Savdo", "tezsavdo.uz"), "LANDING_SELL_URL", "https://tezsavdo.uz", False),
    "food": Site("mxfood", "MX Food", ("MXFood", "mxfood.uz"), "LANDING_FOOD_URL", "https://mxfood.uz", True),
    "fit": Site("mxfit", "MX Fit", ("MXFit", "fit.mxsoft.uz"), "LANDING_FIT_URL", "https://fit.mxsoft.uz", True),
}

VERIFY_DIR = Path(__file__).resolve().parent.parent / "static" / "verify"
VERIFY_NAME = re.compile(r"^(?:google[0-9a-f]{16}|yandex_[0-9a-f]{16})\.html$")

_URL_OK = re.compile(r"^https?://[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?(?::\d{1,5})?$")
_TOKEN_OK = re.compile(r"^[A-Za-z0-9_-]{6,120}$")
_PAIR = re.compile(r'"((?:[^"\\]|\\.)*)"\s*:\s*"((?:[^"\\]|\\.)*)"')
_META = re.compile(r'\b(uz|ru|en)\s*:\s*\{\s*title\s*:\s*"((?:[^"\\]|\\.)*)"\s*,\s*desc\s*:\s*"((?:[^"\\]|\\.)*)"\s*\}')
_OPEN = re.compile(r'<([a-zA-Z][a-zA-Z0-9]*)\b[^<>]*?\sdata-i18n(-html|-aria)?="([^"]+)"[^<>]*>')
_ARIA = re.compile(r'aria-label="([^"]*)"')
_HEAD_DROP = re.compile(
    r'[ \t]*<(?:title>.*?</title'
    r'|meta\s+name="(?:description|robots)"[^>]*'
    r'|meta\s+property="og:[^"]*"[^>]*'
    r'|link\s+rel="(?:canonical|icon|alternate|apple-touch-icon)"[^>]*)>\n?', re.S)
_SCRIPT_MARK = "var I18N = {"


def site(variant: str) -> Site:
    return SITES.get(variant) or SITES["sell"]


def site_url(variant: str) -> str:
    """Sahifaning asosiy manzili (oxirgi `/` siz). Sozlamadagi yaroqsiz qiymat hisobga olinmaydi."""
    s = site(variant)
    raw = (os.getenv(s.url_env) or "").strip().rstrip("/").lower()
    return raw if raw and _URL_OK.match(raw) else s.default_url


def lang_path(lang: str) -> str:
    return "/" if lang == DEFAULT_LANG else f"/{lang}"


def page_url(variant: str, lang: str) -> str:
    return site_url(variant) + lang_path(lang)


def verification_tags() -> list[tuple[str, str]]:
    tags: list[tuple[str, str]] = []
    for env, name in VERIFICATION:
        for token in re.split(r"[\s,;]+", os.getenv(env) or ""):
            if token and _TOKEN_OK.match(token) and (name, token) not in tags:
                tags.append((name, token))
    return tags


def config_signature() -> tuple:
    """Sahifa keshi shu qiymatlar o'zgarsa yangilanadi."""
    return tuple(os.getenv(s.url_env) or "" for s in SITES.values()) + tuple(os.getenv(env) or "" for env, _ in VERIFICATION)


# --------------------------------------------------------------------------- sahifadagi lug'atni o'qish

def _js(text: str) -> str:
    """Skript satri ichidagi qiymat (qo'shtirnoq ichi) → matn."""
    return json.loads(f'"{text}"') if "\\" in text else text


def parse(template: str) -> tuple[dict[str, dict[str, str]], dict[str, dict[str, str]]]:
    """Sahifa skriptidan: ({til: {kalit: tarjima}}, {til: {title, desc}})."""
    script = template.split(_SCRIPT_MARK, 1)[1]
    block = script.split("\n  };", 1)[0]
    ru, en = block.split("    ru: {", 1)[1].split("    en: {", 1)
    i18n = {lang: {_js(k): _js(v) for k, v in _PAIR.findall(part)} for lang, part in (("ru", ru), ("en", en))}
    meta = {lang: {"title": _js(title), "desc": _js(desc)} for lang, title, desc in _META.findall(script)}
    return i18n, meta


def _close_of(text: str, tag: str, start: int) -> int:
    """`start` dan keyin ochilgan `<tag>` ning yopilish joyi (ichki xuddi shunday teglar hisobga olinadi); yo'q → -1."""
    depth = 1
    for m in re.finditer(r"<(/?)%s\b[^<>]*>" % re.escape(tag), text[start:], re.I):
        if m.group(1):
            depth -= 1
            if depth == 0:
                return start + m.start()
        elif not m.group(0).endswith("/>"):
            depth += 1
    return -1


def localize(template: str, words: dict[str, str] | None, *, text_i18n: bool) -> tuple[str, dict[str, str]]:
    """`data-i18n` / `data-i18n-html` / `data-i18n-aria` elementlarini `words` dagi tarjima bilan to'ldiradi.

    Qaytadi: (yangi HTML, {kalit: asl o'zbekcha qiymat} — sahifa skripti kutadigan ko'rinishda). `words=None` —
    sahifa o'zgarmaydi, faqat o'zbekcha qiymatlar yig'iladi. Tarjimasi yo'q kalit o'zbekcha qoladi.
    """
    end = template.find(_SCRIPT_MARK)
    body, tail = (template[:end], template[end:]) if end >= 0 else (template, "")
    out: list[str] = []
    originals: dict[str, str] = {}
    pos = 0
    for m in _OPEN.finditer(body):
        if m.start() < pos:
            continue                               # boshqa tarjima qilingan element ichida
        tag, kind, key = m.group(1), m.group(2) or "", m.group(3)
        new = None if words is None else words.get(key)
        if kind == "-aria":
            label = _ARIA.search(m.group(0))
            if label is None:
                continue
            originals.setdefault(key, html_lib.unescape(label.group(1)))
            if new is not None:
                fixed = m.group(0)[:label.start()] + f'aria-label="{html_lib.escape(new, quote=True)}"' + m.group(0)[label.end():]
                out.append(body[pos:m.start()] + fixed)
                pos = m.end()
            continue
        close = _close_of(body, tag, m.end())
        if close < 0:
            continue
        inner = body[m.end():close]
        as_text = text_i18n and not kind
        originals.setdefault(key, html_lib.unescape(inner) if as_text else inner)
        if new is not None:
            out.append(body[pos:m.end()] + (html_lib.escape(new, quote=False) if as_text else new))
            pos = close
    out.append(body[pos:])
    return "".join(out) + tail, originals


# --------------------------------------------------------------------------- <head>

def _attr(value: str) -> str:
    return html_lib.escape(value, quote=True)


def _plain(value: str) -> str:
    """Teglarsiz, bitta qatorli matn (tuzilgan ma'lumot uchun)."""
    return re.sub(r"\s+", " ", html_lib.unescape(re.sub(r"<[^>]+>", "", value))).strip()


def faq_pairs(strings: dict[str, str]) -> list[tuple[str, str]]:
    """Sahifadagi savol-javoblar: `q1`/`a1`, `q2`/`a2` … — tartib bilan."""
    numbers = sorted(int(k[1:]) for k in strings if re.fullmatch(r"q\d+", k) and f"a{k[1:]}" in strings)
    return [(_plain(strings[f"q{n}"]), _plain(strings[f"a{n}"])) for n in numbers]


def structured_data(variant: str, lang: str, title: str, desc: str, strings: dict[str, str]) -> dict:
    s = site(variant)
    home = site_url(variant) + "/"
    url = page_url(variant, lang)
    org, web = f"{home}#organization", f"{home}#website"
    image = f"{site_url(variant)}{STATIC}/{s.key}-og-{lang}.jpg"
    graph: list[dict] = [
        {"@type": "Organization", "@id": org, "name": PUBLISHER, "url": home,
         "logo": {"@type": "ImageObject", "url": f"{site_url(variant)}{STATIC}/{s.key}-512.png", "width": 512, "height": 512},
         "areaServed": {"@type": "Country", "name": "Uzbekistan"}},
        {"@type": "WebSite", "@id": web, "url": home, "name": s.name, "alternateName": list(s.alt_names),
         "inLanguage": list(LANGS), "publisher": {"@id": org}},
        {"@type": "WebPage", "@id": f"{url}#webpage", "url": url, "name": title, "description": desc, "inLanguage": lang,
         "isPartOf": {"@id": web}, "about": {"@id": org},
         "primaryImageOfPage": {"@type": "ImageObject", "url": image, "width": OG_SIZE[0], "height": OG_SIZE[1]}},
    ]
    faq = faq_pairs(strings)
    if faq:
        graph.append({"@type": "FAQPage", "@id": f"{url}#faq", "inLanguage": lang, "isPartOf": {"@id": web},
                      "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}}
                                     for q, a in faq]})
    return {"@context": "https://schema.org", "@graph": graph}


def _json_script(data) -> str:
    """Skript ichiga xavfsiz JSON (`</script>` va qator ajratgichlar qochiriladi)."""
    return (json.dumps(data, ensure_ascii=False, separators=(",", ":"))
            .replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))


def head_block(variant: str, lang: str, title: str, desc: str, strings: dict[str, str]) -> str:
    s = site(variant)
    origin = site_url(variant)
    url = page_url(variant, lang)
    image = f"{origin}{STATIC}/{s.key}-og-{lang}.jpg"
    lines = [f"<title>{html_lib.escape(title, quote=False)}</title>",
             f'<meta name="description" content="{_attr(desc)}">',
             '<meta name="robots" content="index, follow, max-snippet:-1, max-image-preview:large, max-video-preview:-1">',
             f'<link rel="canonical" href="{_attr(url)}">']
    lines += [f'<link rel="alternate" hreflang="{code}" href="{_attr(page_url(variant, code))}">' for code in LANGS]
    lines.append(f'<link rel="alternate" hreflang="x-default" href="{_attr(page_url(variant, DEFAULT_LANG))}">')
    lines += ['<meta property="og:type" content="website">',
              f'<meta property="og:site_name" content="{_attr(s.name)}">',
              f'<meta property="og:url" content="{_attr(url)}">',
              f'<meta property="og:title" content="{_attr(title)}">',
              f'<meta property="og:description" content="{_attr(desc)}">',
              f'<meta property="og:locale" content="{OG_LOCALE[lang]}">']
    lines += [f'<meta property="og:locale:alternate" content="{OG_LOCALE[code]}">' for code in LANGS if code != lang]
    lines += [f'<meta property="og:image" content="{_attr(image)}">',
              '<meta property="og:image:type" content="image/jpeg">',
              f'<meta property="og:image:width" content="{OG_SIZE[0]}">',
              f'<meta property="og:image:height" content="{OG_SIZE[1]}">',
              f'<meta property="og:image:alt" content="{_attr(title)}">',
              '<meta name="twitter:card" content="summary_large_image">',
              f'<meta name="twitter:title" content="{_attr(title)}">',
              f'<meta name="twitter:description" content="{_attr(desc)}">',
              f'<meta name="twitter:image" content="{_attr(image)}">',
              f'<meta name="application-name" content="{_attr(s.name)}">',
              f'<meta name="apple-mobile-web-app-title" content="{_attr(s.name)}">',
              f'<link rel="icon" type="image/svg+xml" href="{STATIC}/{s.key}.svg">',
              f'<link rel="icon" type="image/png" sizes="48x48" href="{STATIC}/{s.key}-48.png">',
              f'<link rel="icon" type="image/png" sizes="192x192" href="{STATIC}/{s.key}-192.png">',
              f'<link rel="apple-touch-icon" sizes="180x180" href="{STATIC}/{s.key}-180.png">']
    lines += [f'<link rel="preload" as="font" type="font/woff2" crossorigin href="/static/fonts/{name}.woff2">'
              for name in PRELOAD_FONTS[lang]]
    lines += [f'<meta name="{name}" content="{_attr(token)}">' for name, token in verification_tags()]
    lines.append('<script type="application/ld+json">' + _json_script(structured_data(variant, lang, title, desc, strings))
                 + "</script>")
    return "\n".join(lines) + "\n"


def render(template: str, variant: str, lang: str) -> str:
    """Tayyor sahifa: `lang` tilida, to'liq `<head>` bilan."""
    if lang not in LANGS:
        lang = DEFAULT_LANG
    s = site(variant)
    i18n, meta = parse(template)
    page, uz = localize(template, None if lang == DEFAULT_LANG else i18n.get(lang, {}), text_i18n=s.text_i18n)
    strings = dict(uz)
    if lang != DEFAULT_LANG:
        strings.update(i18n.get(lang, {}))
    info = meta.get(lang) or meta[DEFAULT_LANG]

    cut = page.find("<style>")
    if cut < 0:
        cut = page.find("</head>")
    head = _HEAD_DROP.sub("", page[:cut]) + head_block(variant, lang, info["title"], info["desc"], strings)
    page = head + page[cut:]
    page = re.sub(r'<html lang="[^"]*"', f'<html lang="{lang}"', page, count=1)

    if lang != DEFAULT_LANG:
        # Sahifa skripti: manzildagi til ustun; o'zbekchaga qaytish uchun asl matnlar
        boot = "<script>window.__MX_LANDING=" + _json_script({"lang": lang, "uz": uz}) + ";</script>\n"
        mark = page.rfind("<script>", 0, page.find(_SCRIPT_MARK))
        page = page[:mark] + boot + page[mark:]
    return page


# --------------------------------------------------------------------------- egalikni tasdiqlash fayllari

def verification_file(name: str) -> str | None:
    """Qidiruv tizimi bergan tasdiqlash fayli (`static/verify/` da) — sayt ildizidan beriladi; yo'q / begona nom → None.

    Nom qat'iy shaklda (`google<16 belgi>.html`, `yandex_<16 belgi>.html`) — boshqa hech qanday fayl bu yo'ldan
    o'qilmaydi."""
    if not VERIFY_NAME.match(name or ""):
        return None
    try:
        return (VERIFY_DIR / name).read_text(encoding="utf-8")
    except OSError:
        return None


# --------------------------------------------------------------------------- robots.txt, sitemap.xml

def robots(variant: str) -> str:
    """Qoidalar hamma domenda bir xil; `Sitemap` — shu sahifaning asosiy manzilidagi xarita."""
    return f"{ROBOTS_RULES}\nSitemap: {site_url(variant)}/sitemap.xml\n"


def sitemap(variant: str) -> str:
    rows = ['<?xml version="1.0" encoding="UTF-8"?>',
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">']
    links = [f'    <xhtml:link rel="alternate" hreflang="{code}" href="{xml_escape(page_url(variant, code))}"/>' for code in LANGS]
    links.append(f'    <xhtml:link rel="alternate" hreflang="x-default" href="{xml_escape(page_url(variant, DEFAULT_LANG))}"/>')
    for lang in LANGS:
        rows += ["  <url>", f"    <loc>{xml_escape(page_url(variant, lang))}</loc>", *links, "  </url>"]
    rows.append("</urlset>")
    return "\n".join(rows) + "\n"
