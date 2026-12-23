"""Ommaviy landing — domenga va tilga qarab (`apps/landing.py`, `apps/landing_seo.py`). Baza kerak emas.

    uv run python -m unittest discover -s tests -p 'test_landing.py' -v

`GET /` hamma domenda bitta yo'l: `mxfood.uz` → MX Food sahifasi (`templates/landing_food.html`),
`fit.mxsoft.uz` → MX Fit sahifasi (`templates/landing_fit.html`), qolgan hamma domen → TezSavdo sahifasi
(`templates/landing.html`). Domen faqat ommaviy sahifalardan birini tanlaydi — admin panel, API va boshqa yo'llar
domenga bog'liq emas.

SEO: har til o'z manzilida va server tomonda tayyor (`/` o'zbekcha, `/ru`, `/en`), `<head>` (sarlavha, canonical,
hreflang, Open Graph, tuzilgan ma'lumot) yig'iladi, `robots.txt` va `sitemap.xml` domenning sahifasiga qarab. Sahifaning
ko'rinadigan qismi (o'zbekcha) fayldagi bilan bir xil qoladi.
"""
import json
import os
import re
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from starlette.requests import Request

from apps import landing
from apps import landing_seo as seo

ROOT = Path(__file__).resolve().parent.parent
SELL_FILE = ROOT / "templates" / "landing.html"
FOOD_FILE = ROOT / "templates" / "landing_food.html"
FIT_FILE = ROOT / "templates" / "landing_fit.html"
FILES = {landing.SELL: SELL_FILE, landing.FOOD: FOOD_FILE, landing.FIT: FIT_FILE}

# (tur, asosiy manzil, nom) — `<head>` va tuzilgan ma'lumot testlari shu ro'yxat bo'yicha yuradi
SITES = ((landing.SELL, "https://tezsavdo.uz", "TezSavdo"),
         (landing.FOOD, "https://mxfood.uz", "MX Food"),
         (landing.FIT, "https://fit.mxsoft.uz", "MX Fit"))

SELL_TITLE = "<title>TezSavdo — do'kon uchun kassa, ombor va hisobot dasturi</title>"
FOOD_TITLE = "<title>MX Food — restoran, kafe va choyxona uchun dastur</title>"
FIT_TITLE = "<title>MX Fit — fitnes zal uchun dastur</title>"
VERIFY_TAG = r'<meta name="(?:google-site-verification|yandex-verification|msvalidate\.01)"'
SEO_ENV = (landing.FOOD_HOSTS_ENV, landing.FIT_HOSTS_ENV, "LANDING_SELL_URL", "LANDING_FOOD_URL", "LANDING_FIT_URL",
           "SEO_GOOGLE_VERIFICATION", "SEO_YANDEX_VERIFICATION", "SEO_BING_VERIFICATION")


def request(headers: dict | None = None, *, app=None) -> Request:
    raw = [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()]
    scope = {"type": "http", "method": "GET", "path": "/", "query_string": b"", "headers": raw}
    if app is not None:
        scope["app"] = app
    return Request(scope)


def no_env(**extra):
    """Landing sozlamalari berilmagan holat (ishlab turgan mashinada qo'yilgan bo'lsa ham) + `extra`."""
    env = {k: v for k, v in os.environ.items() if k not in SEO_ENV}
    env.update(extra)
    return patch.dict(os.environ, env, clear=True)


def visible(html: str) -> str:
    """Sahifaning `<head>` dagi teglardan keyingi qismi: uslub, tana va skript."""
    return html[html.index("<style>"):]


def ld(html: str) -> dict:
    found = re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
    assert len(found) == 1, len(found)
    return json.loads(found[0])


def node(graph: dict, kind: str) -> dict:
    return next(n for n in graph["@graph"] if n["@type"] == kind)


class HostTests(unittest.TestCase):
    def test_clean_host(self):
        for raw, want in (
            ("mxfood.uz", "mxfood.uz"), ("MXFood.UZ", "mxfood.uz"), ("mxfood.uz:443", "mxfood.uz"),
            ("www.mxfood.uz", "mxfood.uz"), ("WWW.MXFOOD.UZ:8443", "mxfood.uz"), ("mxfood.uz.", "mxfood.uz"),
            ("  mxfood.uz  ", "mxfood.uz"), ("market.mxsoft.uz", "market.mxsoft.uz"), ("127.0.0.1:8002", "127.0.0.1"),
            ("[::1]:8002", "::1"), ("localhost", "localhost"), ("", ""), (None, ""),
        ):
            self.assertEqual(landing.clean_host(raw), want, raw)

    def test_each_domain_gets_its_own_page_everything_else_the_old_one(self):
        with no_env():
            for host in ("mxfood.uz", "www.mxfood.uz", "MXFOOD.UZ", "mxfood.uz:443", "www.mxfood.uz:8002", "mxfood.uz."):
                self.assertEqual(landing.variant_for(host), landing.FOOD, host)
            for host in ("fit.mxsoft.uz", "www.fit.mxsoft.uz", "FIT.MXSOFT.UZ", "fit.mxsoft.uz:443", "fit.mxsoft.uz."):
                self.assertEqual(landing.variant_for(host), landing.FIT, host)
            # Qolgan hamma domen, IP, bo'sh — avvalgi sahifa
            for host in ("market.mxsoft.uz", "tezsavdo.uz", "www.tezsavdo.uz", "localhost", "127.0.0.1:8002", "[::1]:8002",
                         "", None, "example.com", "notmxfood.uz", "mxfood.uz.example.com", "evil-mxfood.uz", "mxfood.uzz",
                         "food.mxfood.uz", "fit.mxsoft.uz.example.com", "evil-fit.mxsoft.uz"):
                self.assertEqual(landing.variant_for(host), landing.SELL, host)

    def test_food_wins_when_a_domain_is_listed_in_both(self):
        """Avvalgi xatti-harakat o'zgarmasin: bitta domen ikkala ro'yxatda bo'lsa — MX Food sahifasi."""
        with patch.dict(os.environ, {landing.FOOD_HOSTS_ENV: "ikkisi.test", landing.FIT_HOSTS_ENV: "ikkisi.test"}):
            self.assertEqual(landing.variant_for("ikkisi.test"), landing.FOOD)

    def test_domains_come_from_the_environment(self):
        with patch.dict(os.environ, {landing.FOOD_HOSTS_ENV: " food.test , WWW.Kafe.Test:8443 ,, "}):
            self.assertEqual(landing.food_hosts(), frozenset({"food.test", "kafe.test"}))
            self.assertEqual(landing.variant_for("food.test"), landing.FOOD)
            self.assertEqual(landing.variant_for("www.kafe.test"), landing.FOOD)
            self.assertEqual(landing.variant_for("mxfood.uz"), landing.SELL)        # ro'yxat almashdi
        with patch.dict(os.environ, {landing.FIT_HOSTS_ENV: " zal.test , FIT.MXSOFT.UZ "}):
            self.assertEqual(landing.fit_hosts(), frozenset({"zal.test", "fit.mxsoft.uz"}))
            self.assertEqual(landing.variant_for("zal.test"), landing.FIT)
        for off in ("off", "OFF", "none", "-", "0", "false"):
            with patch.dict(os.environ, {landing.FOOD_HOSTS_ENV: off, landing.FIT_HOSTS_ENV: off}):
                self.assertEqual(landing.food_hosts(), frozenset())
                self.assertEqual(landing.fit_hosts(), frozenset())
                self.assertEqual(landing.variant_for("mxfood.uz"), landing.SELL)
                self.assertEqual(landing.variant_for("fit.mxsoft.uz"), landing.SELL)
        for empty in ("", "   "):                                                  # bo'sh qiymat — standart
            with patch.dict(os.environ, {landing.FOOD_HOSTS_ENV: empty, landing.FIT_HOSTS_ENV: empty}):
                self.assertEqual(landing.food_hosts(), frozenset({"mxfood.uz"}))
                self.assertEqual(landing.fit_hosts(), frozenset({"fit.mxsoft.uz"}))
        with no_env():
            self.assertEqual(landing.food_hosts(), frozenset({"mxfood.uz"}))
            self.assertEqual(landing.fit_hosts(), frozenset({"fit.mxsoft.uz"}))

    def test_host_is_read_from_the_proxy_header_too(self):
        with no_env():
            # Proksi `Host` ni ichki nomga almashtirgan, asl domen `X-Forwarded-Host` da
            r = request({"Host": "backend:8002", "X-Forwarded-Host": "mxfood.uz"})
            self.assertEqual(landing.request_hosts(r), ["mxfood.uz", "backend"])
            self.assertEqual(landing.variant_of(r), landing.FOOD)
            r = request({"Host": "backend:8002", "X-Forwarded-Host": "fit.mxsoft.uz"})
            self.assertEqual(landing.variant_of(r), landing.FIT)
            # Bir necha proksi: qiymatlar vergul bilan
            r = request({"Host": "10.0.0.5", "X-Forwarded-Host": "www.mxfood.uz:443, edge.internal"})
            self.assertEqual(landing.request_hosts(r), ["mxfood.uz", "edge.internal", "10.0.0.5"])
            self.assertEqual(landing.variant_of(r), landing.FOOD)
            # Proksi `Host` ni o'zgartirmagan (Traefik): ikkalasi bir xil
            r = request({"Host": "mxfood.uz", "X-Forwarded-Host": "mxfood.uz"})
            self.assertEqual(landing.request_hosts(r), ["mxfood.uz"])
            r = request({"Host": "fit.mxsoft.uz", "X-Forwarded-Host": "fit.mxsoft.uz"})
            self.assertEqual(landing.variant_of(r), landing.FIT)
            for headers in ({"Host": "market.mxsoft.uz"}, {"Host": "tezsavdo.uz", "X-Forwarded-Host": "tezsavdo.uz"}, {}):
                self.assertEqual(landing.variant_of(request(headers)), landing.SELL, headers)


class PageTests(unittest.TestCase):
    def test_template_files_are_read_as_they_are(self):
        text = SELL_FILE.read_text(encoding="utf-8")
        self.assertEqual(landing.page(landing.SELL), text)
        self.assertEqual(landing.page(), text)                       # standart
        self.assertEqual(landing.page("yo'q-tur"), text)             # notanish tur — avvalgi sahifa
        self.assertIn(SELL_TITLE, text)
        self.assertEqual(landing.page(landing.FOOD), FOOD_FILE.read_text(encoding="utf-8"))
        self.assertEqual(landing.page(landing.FIT), FIT_FILE.read_text(encoding="utf-8"))

    def test_the_food_page(self):
        html = landing.page(landing.FOOD)
        self.assertIn(FOOD_TITLE, html)
        self.assertIn('href="/retail-admin/login"', html)            # kirish — nisbiy manzil: har domenda o'zida
        self.assertIn('href="https://tezsavdo.uz/"', html)
        self.assertNotIn("/*@", html)                                # yig'ish belgisi qolmagan
        self.assertNotIn("TezSavdo — biznes", html)
        # Hamma narsa ichida yoki o'z serverimizdan: tashqi skript, uslub, shrift yo'q
        self.assertEqual(re.findall(r'<(?:script|img|iframe)[^>]+src="(?:https?:)?//[^"]*"', html), [])
        self.assertEqual(re.findall(r'<link rel="stylesheet"', html), [])
        for font in re.findall(r"url\((/static/fonts/[^)]+)\)", html):
            self.assertTrue((ROOT / font.lstrip("/")).is_file(), font)
        self.assertEqual(len(re.findall(r"@font-face", html)), 12)
        self.assertEqual(len(re.findall(r"<h1\b", html)), 1)         # bitta asosiy sarlavha, ichida mahsulot nima ekani
        h1 = re.search(r"<h1\b.*?</h1>", html, re.S).group(0)
        self.assertIn("Restoran va kafe uchun dastur", h1)

    def test_the_fit_page(self):
        html = landing.page(landing.FIT)
        self.assertIn(FIT_TITLE, html)
        self.assertIn('href="/retail-admin/login"', html)            # kirish — nisbiy manzil: har domenda o'zida
        self.assertIn('href="https://tezsavdo.uz/"', html)
        self.assertIn('href="https://mxfood.uz/"', html)
        self.assertNotIn("/*@", html)                                # yig'ish belgisi qolmagan
        self.assertNotIn("TezSavdo — biznes", html)
        # Hamma narsa ichida yoki o'z serverimizdan: tashqi skript, uslub, shrift yo'q
        self.assertEqual(re.findall(r'<(?:script|img|iframe)[^>]+src="(?:https?:)?//[^"]*"', html), [])
        self.assertEqual(re.findall(r'<link rel="stylesheet"', html), [])
        for font in re.findall(r"url\((/static/fonts/[^)]+)\)", html):
            self.assertTrue((ROOT / font.lstrip("/")).is_file(), font)
        self.assertEqual(len(re.findall(r"@font-face", html)), 6)     # uchta oila × (lotin, kirill)
        self.assertEqual(len(re.findall(r"<h1\b", html)), 1)         # bitta asosiy sarlavha
        h1 = re.search(r"<h1\b.*?</h1>", html, re.S).group(0)
        self.assertIn("Fitnes zal uchun dastur", h1)

    def test_pages_are_fully_translated(self):
        """Har sahifada: har matn kaliti rus va ingliz tilida bor; langarlar joyida; kalit matnida teg yo'q."""
        for variant, file in FILES.items():
            html = file.read_text(encoding="utf-8")
            body = html.split("var I18N = {", 1)[0]
            keys = set(re.findall(r'data-i18n(?:-html|-aria)?="([^"]+)"', body))
            self.assertGreater(len(keys), 100, variant)
            i18n, meta = seo.parse(html)
            for lang in ("ru", "en"):
                self.assertEqual(keys - set(i18n[lang]), set(), (variant, lang))
            ids = re.findall(r'\bid="([^"]+)"', body)
            self.assertEqual(len(ids), len(set(ids)), variant)
            refs = set(re.findall(r'href="#([^"]+)"', body)) | set(re.findall(r'aria-(?:controls|labelledby)="([^"]+)"', body))
            for ref in refs:
                self.assertIn(ref, ids, variant)
            # Oddiy matn kalitida teg / belgi kodi yo'q — server ham, sahifa skripti ham bir xil natija beradi
            text_keys = set(re.findall(r'data-i18n="([^"]+)"', body))
            for lang in ("ru", "en"):
                for key in text_keys:
                    self.assertNotRegex(i18n[lang][key], r"[<&]", (variant, lang, key))
            # Sarlavha va tavsif: qidiruv natijasiga sig'adigan uzunlikda, uch tilda
            self.assertEqual(sorted(meta), ["en", "ru", "uz"], variant)
            for lang, info in meta.items():
                self.assertTrue(info["title"].startswith(seo.site(variant).name + " — "), (variant, lang))
                self.assertLessEqual(len(info["title"]), 60, (variant, lang, info["title"]))
                self.assertTrue(110 <= len(info["desc"]) <= 165, (variant, lang, len(info["desc"])))
        self.assertEqual(set(seo.parse(FOOD_FILE.read_text(encoding="utf-8"))[0]["ru"]),
                         set(re.findall(r'data-i18n(?:-html|-aria)?="([^"]+)"', FOOD_FILE.read_text(encoding="utf-8").split("var I18N")[0])))

    def test_pages_keep_the_language_contract_with_the_server(self):
        """Sahifa skripti: manzildagi til ustun, o'zbekcha matnlar serverdan, til bosilganda manzil almashadi."""
        for file in FILES.values():
            js = file.read_text(encoding="utf-8").split("var I18N = {", 1)[1]
            for needle in ("var BOOT = window.__MX_LANDING || null;", "if(BOOT && BOOT.uz){ UZ = BOOT.uz; return; }",
                           "function applyLang(lang, fromUrl){", "if(BOOT && BOOT.lang) applyLang(BOOT.lang, true);",
                           "history.replaceState(null, \"\", want + location.search + location.hash)",
                           'localStorage.getItem("mx-lang")', 'if(!fromUrl){ try{ localStorage.setItem("mx-lang", lang); }catch(e){} }'):
                self.assertIn(needle, js, (file.name, needle))

    def test_pages_are_cached_until_the_file_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "landing.html").write_text("sell-1", encoding="utf-8")
            (folder / "landing_food.html").write_text("food-1", encoding="utf-8")
            with patch.object(landing, "TEMPLATES_DIR", folder), patch.object(landing, "_cache", {}):
                self.assertEqual((landing.page(landing.SELL), landing.page(landing.FOOD)), ("sell-1", "food-1"))
                with patch.object(Path, "read_text", side_effect=AssertionError("fayl qayta o'qilmasligi kerak")):
                    self.assertEqual((landing.page(landing.SELL), landing.page(landing.FOOD)), ("sell-1", "food-1"))
                (folder / "landing_food.html").write_text("food-2", encoding="utf-8")
                os.utime(folder / "landing_food.html", (1, 1))                    # mtime o'zgardi
                self.assertEqual(landing.page(landing.FOOD), "food-2")
                self.assertEqual(landing.page(landing.SELL), "sell-1")

    def test_broken_or_missing_file_never_breaks_the_home_page(self):
        with tempfile.TemporaryDirectory() as tmp, no_env():
            folder = Path(tmp)
            (folder / "landing.html").write_text("sell", encoding="utf-8")          # kutilgan tuzilma yo'q
            with patch.object(landing, "TEMPLATES_DIR", folder), patch.object(landing, "_cache", {}), \
                    patch.object(landing, "_rendered", {}):
                # MX Food fayli yo'q → avvalgi sahifa; u yig'ilmasa → fayl o'zi (xato jurnalga)
                with self.assertLogs("landing", level="ERROR"):
                    res = landing.response_for(request({"Host": "mxfood.uz"}))
                self.assertEqual((res.status_code, res.body), (200, b"sell"))
                with self.assertLogs("landing", level="ERROR"):
                    res = landing.response_for(request({"Host": "market.mxsoft.uz"}), "ru")
                self.assertEqual((res.status_code, res.body), (200, b"sell"))
                (folder / "landing.html").unlink()
                with self.assertRaises(OSError):                                   # avvalgi xulq: asosiy fayl shart
                    landing.response_for(request({"Host": "market.mxsoft.uz"}))
        with no_env(), patch.object(landing, "_rendered", {}), patch.object(seo, "render", side_effect=ValueError("x")):
            with self.assertLogs("landing", level="ERROR"):
                self.assertEqual(landing.rendered(landing.FOOD, "ru"), FOOD_FILE.read_text(encoding="utf-8"))


class SeoTests(unittest.TestCase):
    def setUp(self):
        env = no_env()
        env.start()
        self.addCleanup(env.stop)
        cache = patch.object(landing, "_rendered", {})
        cache.start()
        self.addCleanup(cache.stop)

    def test_uzbek_page_looks_exactly_like_the_file(self):
        """`/` — ko'rinadigan qism (uslub, tana, skript) fayldagi bilan bayt-bayt bir xil; faqat `<head>` teglari yig'ilgan."""
        for variant, file in FILES.items():
            template = file.read_text(encoding="utf-8")
            html = landing.rendered(variant, "uz")
            self.assertEqual(visible(html), visible(template), variant)
            self.assertNotIn("__MX_LANDING=", html.split("var I18N = {", 1)[0])       # o'zbekcha sahifaga qo'shimcha yo'q
            self.assertIn('<html lang="uz" data-theme="light">', html)
            # Sahifa boshidagi o'zgarmas teglar joyida
            for kept in ('<meta charset="utf-8">', '<meta name="viewport" content="width=device-width, initial-scale=1">',
                         'id="metaTheme">', 'localStorage.getItem("mx-theme")'):
                self.assertIn(kept, html[:html.index("<style>")], (variant, kept))

    def test_head_of_every_language(self):
        for variant, origin, name in SITES:
            _, meta = seo.parse(FILES[variant].read_text(encoding="utf-8"))
            key = seo.site(variant).key
            for lang, path in (("uz", "/"), ("ru", "/ru"), ("en", "/en")):
                html = landing.rendered(variant, lang)
                head = html[:html.index("<style>")]
                url = origin + path
                info = meta[lang]
                self.assertIn(f'<html lang="{lang}"', html)
                # Har teg bittadan
                for tag, count in ((r"<title>", 1), (r'<meta name="description"', 1), (r'<link rel="canonical"', 1),
                                   (r'<meta property="og:title"', 1), (r'<meta property="og:url"', 1),
                                   (r'<meta property="og:image"', 1), (r'<link rel="alternate" hreflang=', 4),
                                   (r'<script type="application/ld\+json">', 1), (r'<link rel="preload" as="font"', 2)):
                    self.assertEqual(len(re.findall(tag, head)), count, (variant, lang, tag))
                self.assertIn(f"<title>{info['title']}</title>", head)
                self.assertIn(f'<meta name="description" content="{seo._attr(info["desc"])}">', head)
                self.assertIn(f'<link rel="canonical" href="{url}">', head)
                self.assertIn(f'<meta property="og:url" content="{url}">', head)
                self.assertIn(f'<meta property="og:site_name" content="{name}">', head)
                self.assertIn(f'<meta property="og:locale" content="{seo.OG_LOCALE[lang]}">', head)
                self.assertIn(f'<meta property="og:image" content="{origin}/static/landing/{key}-og-{lang}.jpg">', head)
                self.assertIn('<meta name="twitter:card" content="summary_large_image">', head)
                self.assertIn('<meta name="robots" content="index, follow,', head)
                self.assertNotIn("noindex", head)
                alternates = dict(re.findall(r'<link rel="alternate" hreflang="([^"]+)" href="([^"]+)">', head))
                self.assertEqual(alternates, {"uz": origin + "/", "ru": origin + "/ru", "en": origin + "/en",
                                              "x-default": origin + "/"})
                # Ikonka — haqiqiy fayl (qidiruv natijasida ko'rinadi), shrift — tilga mos
                self.assertIn(f'<link rel="icon" type="image/png" sizes="48x48" href="/static/landing/{key}-48.png">', head)
                self.assertNotIn('href="data:image', head)
                fonts = re.findall(r'<link rel="preload" as="font" type="font/woff2" crossorigin href="(/static/fonts/[^"]+)">', head)
                self.assertEqual(len(fonts), 2)
                for font in fonts:
                    self.assertTrue((ROOT / font.lstrip("/")).is_file(), font)
                    self.assertIn("cyrillic" if lang == "ru" else "latin", font)
                self.assertNotRegex(head, VERIFY_TAG)                               # sozlanmagan — teg yo'q

    def test_structured_data(self):
        for variant, origin, name in SITES:
            template = FILES[variant].read_text(encoding="utf-8")
            i18n, meta = seo.parse(template)
            for lang, path in (("uz", "/"), ("ru", "/ru"), ("en", "/en")):
                html = landing.rendered(variant, lang)
                graph = ld(html)
                self.assertEqual(graph["@context"], "https://schema.org")
                self.assertEqual([n["@type"] for n in graph["@graph"]], ["Organization", "WebSite", "WebPage", "FAQPage"])
                site, page, org = node(graph, "WebSite"), node(graph, "WebPage"), node(graph, "Organization")
                self.assertEqual((site["name"], site["url"], site["inLanguage"]), (name, origin + "/", ["uz", "ru", "en"]))
                self.assertEqual((org["name"], org["logo"]["url"]), ("MX-Soft", f"{origin}/static/landing/{seo.site(variant).key}-512.png"))
                self.assertEqual((page["url"], page["inLanguage"], page["name"], page["description"]),
                                 (origin + path, lang, meta[lang]["title"], meta[lang]["desc"]))
                self.assertEqual(page["isPartOf"]["@id"], site["@id"])
                # Savol-javoblar — sahifada ko'rinib turgan matnning o'zi, shu tilda
                faq = node(graph, "FAQPage")
                self.assertEqual((faq["inLanguage"], len(faq["mainEntity"])), (lang, 7))
                body = html.split("var I18N = {", 1)[0]
                for item in faq["mainEntity"]:
                    self.assertEqual((item["@type"], item["acceptedAnswer"]["@type"]), ("Question", "Answer"))
                    self.assertIn(f'>{item["name"]}</summary>', body)
                    self.assertIn(item["acceptedAnswer"]["text"], body)
                if lang != "uz":
                    self.assertEqual(faq["mainEntity"][0]["name"], i18n[lang]["q1"])
                # Narx, baho, sharh kabi sahifada yo'q narsa yozilmagan
                self.assertNotRegex(json.dumps(graph), r"aggregateRating|\"offers\"|\"review\"|\"price\"")

    def test_russian_and_english_pages_come_ready_from_the_server(self):
        for variant, file in FILES.items():
            template = file.read_text(encoding="utf-8")
            i18n, _ = seo.parse(template)
            _, uz = seo.localize(template, None, text_i18n=seo.site(variant).text_i18n)
            keys = re.findall(r'data-i18n(?:-html|-aria)?="([^"]+)"', template.split("var I18N = {", 1)[0])
            self.assertEqual(set(uz), set(keys), variant)
            for lang in ("ru", "en"):
                html = landing.rendered(variant, lang)
                body, script = html.split("var I18N = {", 1)
                self.assertEqual("var I18N = {" + script, template[template.index("var I18N = {"):])   # skript o'zgarmagan
                # Har element shu tilda: `data-i18n="kalit">tarjima<`
                for key in set(keys):
                    value = i18n[lang][key]
                    if f'data-i18n-aria="{key}"' in body:
                        self.assertIn(f'aria-label="{seo._attr(value)}"', body, (variant, lang, key))
                        continue
                    self.assertRegex(body, r'data-i18n(?:-html)?="%s"[^<>]*>%s<' % (re.escape(key), re.escape(value)),
                                     (variant, lang, key))
                # O'zbekcha asosiy sarlavha qolmagan, tarjimasi bor
                h1 = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.search(r"<h1\b.*?</h1>", body, re.S).group(0))).strip()
                self.assertIn(i18n[lang]["hero.t3"], h1)
                self.assertNotIn(seo._plain(uz["hero.t3"]), h1)
                # Sahifa skripti uchun: qaysi til va o'zbekcha matnlar (tugma bosilganda joyida qaytadi)
                boot = re.findall(r"<script>window\.__MX_LANDING=(\{.*?\});</script>\n<script>", body, re.S)
                self.assertEqual(len(boot), 1, (variant, lang))
                data = json.loads(boot[0])
                self.assertEqual((data["lang"], data["uz"]), (lang, uz))
                # Qolgan tuzilma joyida: teglar soni o'zbekcha sahifadagi bilan bir xil
                for tag in ("section", "article", "details", "button", "svg", "h2", "h3"):
                    self.assertEqual(len(re.findall(f"<{tag}\\b", body)), len(re.findall(f"<{tag}\\b", template.split("var I18N")[0])),
                                     (variant, lang, tag))
        # Notanish til — o'zbekcha
        self.assertEqual(landing.rendered(landing.FOOD, "de"), landing.rendered(landing.FOOD, "uz"))

    def test_localize_leaves_the_page_alone_without_words(self):
        for variant, file in FILES.items():
            template = file.read_text(encoding="utf-8")
            page, uz = seo.localize(template, None, text_i18n=seo.site(variant).text_i18n)
            self.assertEqual(page, template)
            page, _ = seo.localize(template, {}, text_i18n=seo.site(variant).text_i18n)     # tarjimasi yo'q kalit o'zbekcha qoladi
            self.assertEqual(page, template)
            page, _ = seo.localize(template, {"q1": "A <b> & B"}, text_i18n=True)           # matn — teg sifatida kirmaydi
            self.assertIn(">A &lt;b&gt; &amp; B</summary>", page)
        nested = '<div data-i18n-html="a">x <div>ichki</div> y</div><p data-i18n="b">eski</p>var I18N = {'
        page, uz = seo.localize(nested, {"a": "<b>yangi</b>", "b": "yangi"}, text_i18n=False)
        self.assertEqual(page, '<div data-i18n-html="a"><b>yangi</b></div><p data-i18n="b">yangi</p>var I18N = {')
        self.assertEqual(uz, {"a": "x <div>ichki</div> y", "b": "eski"})

    def test_addresses_come_from_settings_never_from_the_request(self):
        self.assertEqual((seo.site_url(landing.SELL), seo.site_url(landing.FOOD)), ("https://tezsavdo.uz", "https://mxfood.uz"))
        self.assertEqual(seo.page_url(landing.FOOD, "ru"), "https://mxfood.uz/ru")
        with no_env(LANDING_SELL_URL="https://Market.MXSoft.uz/", LANDING_FOOD_URL="http://food.test:8443"):
            self.assertEqual(seo.site_url(landing.SELL), "https://market.mxsoft.uz")
            self.assertEqual(seo.site_url(landing.FOOD), "http://food.test:8443")
            html = landing.rendered(landing.SELL, "en")                               # sozlama o'zgardi — kesh yangilandi
            self.assertIn('<link rel="canonical" href="https://market.mxsoft.uz/en">', html)
            self.assertIn("Sitemap: https://market.mxsoft.uz/sitemap.xml", seo.robots(landing.SELL))
        for bad in ("javascript:alert(1)", 'https://x.uz/"><script>', "https://x.uz/path", "tezsavdo.uz", "ftp://x.uz", "https://"):
            with no_env(LANDING_SELL_URL=bad):
                self.assertEqual(seo.site_url(landing.SELL), "https://tezsavdo.uz", bad)
        # Soxta domen bilan kelgan so'rov ham o'sha manzillarni oladi
        res = landing.response_for(request({"Host": "evil.example", "X-Forwarded-Host": "evil.example"}), "ru")
        html = res.body.decode()
        self.assertIn('<link rel="canonical" href="https://tezsavdo.uz/ru">', html)
        self.assertNotIn("evil.example", html)
        self.assertNotIn("evil.example", landing.robots_for(request({"Host": "evil.example"})).body.decode())
        self.assertNotIn("evil.example", landing.sitemap_for(request({"Host": "evil.example"})).body.decode())

    def test_verification_tags(self):
        self.assertEqual(seo.verification_tags(), [])
        with no_env(SEO_GOOGLE_VERIFICATION=" abcDEF_123-xyz , secondToken99 ", SEO_YANDEX_VERIFICATION="0123456789abcdef",
                    SEO_BING_VERIFICATION='bad"token, ok_token_1, <script>'):
            self.assertEqual(seo.verification_tags(), [
                ("google-site-verification", "abcDEF_123-xyz"), ("google-site-verification", "secondToken99"),
                ("yandex-verification", "0123456789abcdef"), ("msvalidate.01", "ok_token_1")])
            for variant in FILES:
                html = landing.rendered(variant, "uz")
                self.assertIn('<meta name="google-site-verification" content="abcDEF_123-xyz">', html)
                self.assertIn('<meta name="google-site-verification" content="secondToken99">', html)
                self.assertIn('<meta name="yandex-verification" content="0123456789abcdef">', html)
                self.assertIn('<meta name="msvalidate.01" content="ok_token_1">', html)
                self.assertNotIn("bad", html[:html.index("<style>")])
        self.assertNotRegex(landing.rendered(landing.FOOD, "uz"), VERIFY_TAG)           # sozlama olib tashlandi

    def test_robots_and_sitemap(self):
        old_rules = ("User-agent: *\nAllow: /\nDisallow: /retail-admin\nDisallow: /api\nDisallow: /setup\n")
        for variant, origin in ((landing.SELL, "https://tezsavdo.uz"), (landing.FOOD, "https://mxfood.uz"), (landing.FIT, "https://fit.mxsoft.uz")):
            robots = seo.robots(variant)
            self.assertTrue(robots.startswith(old_rules), variant)                       # qoidalar avvalgidek
            self.assertEqual(robots[len(old_rules):], f"\nSitemap: {origin}/sitemap.xml\n")
            root = ET.fromstring(seo.sitemap(variant))
            ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9", "x": "http://www.w3.org/1999/xhtml"}
            urls = root.findall("s:url", ns)
            self.assertEqual([u.find("s:loc", ns).text for u in urls], [origin + "/", origin + "/ru", origin + "/en"])
            for u in urls:
                links = {a.get("hreflang"): a.get("href") for a in u.findall("x:link", ns)}
                self.assertEqual(links, {"uz": origin + "/", "ru": origin + "/ru", "en": origin + "/en", "x-default": origin + "/"})

    def test_image_and_icon_files_exist(self):
        from PIL import Image

        folder = ROOT / "static" / "landing"
        for key in ("tezsavdo", "mxfood", "mxfit"):
            self.assertIn("<svg", (folder / f"{key}.svg").read_text(encoding="utf-8"))
            for size in (48, 180, 192, 512):
                with Image.open(folder / f"{key}-{size}.png") as im:
                    self.assertEqual(im.size, (size, size), (key, size))
            for lang in seo.LANGS:
                file = folder / f"{key}-og-{lang}.jpg"
                with Image.open(file) as im:
                    self.assertEqual((im.format, im.size), ("JPEG", seo.OG_SIZE), file.name)
                self.assertLess(file.stat().st_size, 200_000, file.name)

    def test_ready_pages_are_cached(self):
        first = landing.rendered(landing.FOOD, "ru")
        with patch.object(seo, "render", side_effect=AssertionError("qayta yig'ilmasligi kerak")):
            self.assertIs(landing.rendered(landing.FOOD, "ru"), first)
        with no_env(SEO_YANDEX_VERIFICATION="token-123456"):
            self.assertIn("token-123456", landing.rendered(landing.FOOD, "ru"))        # sozlama o'zgardi — qayta yig'ildi


class RouteTests(unittest.IsolatedAsyncioTestCase):
    """Haqiqiy ilova (`app.py`): hamma oraliq qatlamlar orqali. Baza tekshiruvi almashtirilgan — ulanish yo'q."""

    def setUp(self):
        import app as app_module

        self.m = app_module
        self.saved = (app_module.app.state.db_connected, app_module._last_health_check)
        app_module._last_health_check = 0.0
        self.alive = patch("config.database.check_db_alive", AsyncMock(return_value=True))
        self.alive.start()
        env = no_env()
        env.start()
        self.addCleanup(env.stop)

    def tearDown(self):
        self.alive.stop()
        self.m.app.state.db_connected, self.m._last_health_check = self.saved

    def client(self):
        import httpx

        return httpx.AsyncClient(transport=httpx.ASGITransport(app=self.m.app), base_url="http://market.mxsoft.uz",
                                 follow_redirects=False)

    async def test_root_by_domain_over_http(self):
        async with self.client() as client:
            sell, food = landing.rendered(landing.SELL, "uz"), landing.rendered(landing.FOOD, "uz")
            fit = landing.rendered(landing.FIT, "uz")
            self.assertIn(SELL_TITLE, sell)
            self.assertIn(FOOD_TITLE, food)
            self.assertIn(FIT_TITLE, fit)
            for host in ("market.mxsoft.uz", "tezsavdo.uz", "www.tezsavdo.uz", "127.0.0.1:8002"):
                r = await client.get("/", headers={"Host": host})
                self.assertEqual((r.status_code, r.headers["content-type"]), (200, "text/html; charset=utf-8"), host)
                self.assertEqual(r.text, sell, host)
                self.assertIn('<link rel="canonical" href="https://tezsavdo.uz/">', r.text)      # asosiy manzil bitta
            for host in ("mxfood.uz", "www.mxfood.uz", "MXFOOD.UZ:443"):
                r = await client.get("/", headers={"Host": host})
                self.assertEqual((r.status_code, r.headers["content-type"]), (200, "text/html; charset=utf-8"), host)
                self.assertEqual(r.text, food, host)
                self.assertIn('<link rel="canonical" href="https://mxfood.uz/">', r.text)
            for host in ("fit.mxsoft.uz", "www.fit.mxsoft.uz", "FIT.MXSOFT.UZ:443"):
                r = await client.get("/", headers={"Host": host})
                self.assertEqual((r.status_code, r.headers["content-type"]), (200, "text/html; charset=utf-8"), host)
                self.assertEqual(r.text, fit, host)
                self.assertIn('<link rel="canonical" href="https://fit.mxsoft.uz/">', r.text)
            r = await client.get("/", headers={"Host": "backend:8002", "X-Forwarded-Host": "mxfood.uz"})
            self.assertEqual(r.text, food)
            r = await client.get("/", headers={"Host": "backend:8002", "X-Forwarded-Host": "fit.mxsoft.uz"})
            self.assertEqual(r.text, fit)
            # Siqilgan javob ham o'sha sahifa (brauzer shunday so'raydi)
            r = await client.get("/", headers={"Host": "mxfood.uz", "Accept-Encoding": "gzip"})
            self.assertEqual((r.headers.get("content-encoding"), r.text), ("gzip", food))
            r = await client.get("/", headers={"Host": "fit.mxsoft.uz", "Accept-Encoding": "gzip"})
            self.assertEqual((r.headers.get("content-encoding"), r.text), ("gzip", fit))
            self.assertEqual((await client.get("/favicon.ico", headers={"Host": "mxfood.uz"})).status_code, 204)

    async def test_language_addresses_over_http(self):
        async with self.client() as client:
            for host, variant in (("mxfood.uz", landing.FOOD), ("tezsavdo.uz", landing.SELL), ("market.mxsoft.uz", landing.SELL),
                                  ("fit.mxsoft.uz", landing.FIT)):
                for path, lang in (("/", "uz"), ("/ru", "ru"), ("/en", "en")):
                    r = await client.get(path, headers={"Host": host})
                    self.assertEqual((r.status_code, r.headers["content-language"]), (200, lang), (host, path))
                    self.assertEqual(r.text, landing.rendered(variant, lang), (host, path))
                    self.assertIn(f'<html lang="{lang}"', r.text)
                    head = await client.head(path, headers={"Host": host})                 # havola tekshirgichlar
                    self.assertEqual((head.status_code, head.headers["content-type"]), (200, "text/html; charset=utf-8"))
                r = await client.get("/uz", headers={"Host": host})
                self.assertEqual((r.status_code, r.headers["location"]), (301, "/"))
                # Manzildagi belgilar (reklama, UTM) sahifani o'zgartirmaydi
                r = await client.get("/ru?utm_source=telegram", headers={"Host": host})
                self.assertEqual(r.text, landing.rendered(variant, "ru"))
            for missing in ("/de", "/RU", "/ru/x"):
                self.assertEqual((await client.get(missing, headers={"Host": "mxfood.uz"})).status_code, 404, missing)

    async def test_robots_and_sitemap_over_http(self):
        async with self.client() as client:
            for host, origin in (("mxfood.uz", "https://mxfood.uz"), ("www.mxfood.uz", "https://mxfood.uz"),
                                 ("tezsavdo.uz", "https://tezsavdo.uz"), ("market.mxsoft.uz", "https://tezsavdo.uz")):
                r = await client.get("/robots.txt", headers={"Host": host})
                self.assertEqual((r.status_code, r.headers["content-type"]), (200, "text/plain; charset=utf-8"), host)
                self.assertIn("Disallow: /retail-admin\nDisallow: /api\n", r.text)
                self.assertTrue(r.text.endswith(f"\nSitemap: {origin}/sitemap.xml\n"), host)
                r = await client.get("/sitemap.xml", headers={"Host": host})
                self.assertEqual((r.status_code, r.headers["content-type"]), (200, "application/xml"), host)
                self.assertEqual(r.text.count("<loc>"), 3)
                self.assertIn(f"<loc>{origin}/ru</loc>", r.text)
                self.assertEqual((await client.head("/sitemap.xml", headers={"Host": host})).status_code, 200)
                self.assertEqual((await client.head("/robots.txt", headers={"Host": host})).status_code, 200)
            # Sahifa aytgan rasm va ikonkalar shu serverdan ochiladi
            for path in ("/static/landing/mxfood-og-ru.jpg", "/static/landing/tezsavdo-og-uz.jpg", "/static/landing/mxfood-48.png",
                         "/static/landing/tezsavdo.svg", "/static/fonts/unbounded-cyrillic-roman.woff2"):
                self.assertEqual((await client.get(path, headers={"Host": "mxfood.uz"})).status_code, 200, path)

    async def test_ownership_verification_files(self):
        """Qidiruv tizimi bergan tasdiqlash fayli (`static/verify/`) sayt ildizidan, hamma domenda ochiladi."""
        name = "google65ed419aea3368d9.html"
        text = "google-site-verification: google65ed419aea3368d9.html"
        self.assertEqual((ROOT / "static" / "verify" / name).read_text(encoding="utf-8"), text)   # Google bergan fayl
        self.assertEqual(seo.verification_file(name), text)
        # Faqat qat'iy shakldagi nom: boshqa fayl bu yo'ldan o'qilmaydi
        for bad in ("", None, "google.html", "google65ed419aea3368d9.htm", "GOOGLE65ed419aea3368d9.html", "google65ed419aea3368dz.html",
                    "google65ed419aea3368d9.html.bak", "../google65ed419aea3368d9.html", "google/../../app.py", "landing.html",
                    "yandex_65ed419aea3368d9.html", "google0000000000000000.html"):
            self.assertIsNone(seo.verification_file(bad), bad)
        async with self.client() as client:
            for host in ("tezsavdo.uz", "mxfood.uz", "market.mxsoft.uz"):
                r = await client.get("/" + name, headers={"Host": host})
                self.assertEqual((r.status_code, r.headers["content-type"], r.text), (200, "text/html; charset=utf-8", text), host)
                self.assertEqual((await client.head("/" + name, headers={"Host": host})).status_code, 200)
            for missing in ("/google0000000000000000.html", "/google.html", "/googleXYZ.html", "/yandex_0000000000000000.html",
                            "/google65ed419aea3368d9.html.bak"):
                r = await client.get(missing, headers={"Host": "mxfood.uz"})
                self.assertEqual(r.status_code, 404, missing)
            # Qidiruv roboti faylni ko'ra oladi — robots.txt uni yopmaydi
            robots = (await client.get("/robots.txt", headers={"Host": "mxfood.uz"})).text
            self.assertNotIn("Disallow: /google", robots)
            self.assertNotIn("Disallow: /yandex", robots)
            # Yandex Webmaster bergan fayllar ham joyida (har domenga o'z fayli — hammasi hamma domenda ochiladi)
            for code in ("bb7cb0e4d31da9ac", "036af029473d180b", "0cb0d2976c08d152"):
                yandex = f"yandex_{code}.html"
                self.assertIn(f"<body>Verification: {code}</body>", (ROOT / "static" / "verify" / yandex).read_text(encoding="utf-8"))
                for host in ("tezsavdo.uz", "mxfood.uz", "market.mxsoft.uz"):
                    r = await client.get("/" + yandex, headers={"Host": host})
                    self.assertEqual((r.status_code, r.headers["content-type"]), (200, "text/html; charset=utf-8"), (host, code))
                    self.assertEqual(r.text, seo.verification_file(yandex), (host, code))
                    self.assertIn(f"Verification: {code}", r.text)
            # Papkadagi har fayl to'g'ri nomda — aks holda u sayt ildizidan ochilmaydi
            for file in sorted((ROOT / "static" / "verify").iterdir()):
                self.assertRegex(file.name, seo.VERIFY_NAME, file.name)
                r = await client.get("/" + file.name, headers={"Host": "tezsavdo.uz"})
                self.assertEqual((r.status_code, r.text), (200, file.read_text(encoding="utf-8")), file.name)
        # Papkaga qo'yilgan boshqa fayl ham ochiladi; papkada yo'q fayl — 404
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "yandex_0123456789abcdef.html").write_text("Verification: 0123456789abcdef", encoding="utf-8")
            with patch.object(seo, "VERIFY_DIR", Path(tmp)):
                async with self.client() as client:
                    r = await client.get("/yandex_0123456789abcdef.html", headers={"Host": "tezsavdo.uz"})
                    self.assertEqual((r.status_code, r.text), (200, "Verification: 0123456789abcdef"))
                    self.assertEqual((await client.get("/" + name, headers={"Host": "tezsavdo.uz"})).status_code, 404)

    async def test_without_a_database_everything_still_goes_to_setup(self):
        fake_app = SimpleNamespace(state=SimpleNamespace(db_connected=False))
        for handler in (self.m.landing_page, self.m.landing_page_ru, self.m.landing_page_en):
            res = await handler(request({"Host": "mxfood.uz"}, app=fake_app))
            self.assertEqual((res.status_code, res.headers["location"]), (307, "/setup"))
        fake_app.state.db_connected = True
        res = await self.m.landing_page(request({"Host": "mxfood.uz"}, app=fake_app))
        self.assertIn(FOOD_TITLE, res.body.decode())
        res = await self.m.landing_page_ru(request({"Host": "tezsavdo.uz"}, app=fake_app))
        self.assertIn('<html lang="ru"', res.body.decode())
        # Baza yo'q paytda ham robots va xarita javob beradi (setup sahifasiga ketmaydi)
        self.alive.stop()
        self.alive = patch("config.database.check_db_alive", AsyncMock(return_value=False))
        self.alive.start()
        self.m._last_health_check = 0.0
        async with self.client() as client:
            self.assertEqual((await client.get("/ru", headers={"Host": "mxfood.uz"})).status_code, 302)
            self.assertEqual((await client.get("/robots.txt", headers={"Host": "mxfood.uz"})).status_code, 200)
            self.assertEqual((await client.get("/sitemap.xml", headers={"Host": "mxfood.uz"})).status_code, 200)
            self.assertEqual((await client.get("/google65ed419aea3368d9.html", headers={"Host": "mxfood.uz"})).status_code, 200)

    async def test_demo_market_section_and_local_3d_assets(self):
        """3D Demo Market: market.mxsoft.uz va tezsavdo.uz da uch tilda ishlaydi; Three.js o'z serverimizdan, CDN yo'q."""
        sell_raw = landing.page(landing.SELL)
        self.assertEqual(re.findall(r'<(?:script|img|iframe)[^>]+src="(?:https?:)?//[^"]*"', sell_raw), [])
        self.assertEqual(re.findall(r'<link rel="stylesheet"', sell_raw), [])
        async with self.client() as client:
            for host in ("market.mxsoft.uz", "tezsavdo.uz"):
                for path, phrase in (
                    ("/", "Virtual supermarketga kiring"),
                    ("/ru", "Зайдите в 3D-супермаркет"),
                    ("/en", "Step inside the 3D supermarket"),
                ):
                    r = await client.get(path, headers={"Host": host})
                    self.assertEqual(r.status_code, 200, (host, path))
                    self.assertIn('id="demo-market"', r.text)
                    self.assertIn(phrase, r.text)
                    self.assertIn('src="/static/landing/demo-market.js"', r.text)
            for asset in ("/static/landing/demo-market.js", "/static/vendor/three.module.min.js",
                          "/static/landing/gltf/GLTFLoader.js", "/static/landing/gltf/meshopt_decoder.module.js"):
                res = await client.get(asset, headers={"Host": "tezsavdo.uz"})
                self.assertEqual(res.status_code, 200, asset)
                self.assertGreater(len(res.content), 10_000, asset)
            demo_js = (ROOT / "static" / "landing" / "demo-market.js").read_text(encoding="utf-8")
            self.assertIn('import("/static/vendor/three.module.min.js")', demo_js)
            self.assertNotRegex(demo_js, r"https?://(?!www\.w3\.org/2000/svg)")
            # 3D dvigatel kutgan HAR BIR element sahifada bo'lishi shart: fullscreen, pointer-lock,
            # crosshair, qo'ldagi tovar HUD, POS drawer va mobil yurish D-pad.
            sell_html = landing.page(landing.SELL)
            for needle in ('id="dmArena"', 'id="dmCrosshair"', 'id="dmFpsLockBtn"', 'id="dmFsBtn"',
                           'id="dmFsPosToggle"', 'id="dmFsPosBadge"', 'id="dmInspectHud"', 'id="dmInspectTitle"',
                           'id="dmInspectMeta"', 'id="dmInspectPrice"', 'id="dmPutBasketBtn"', 'id="dmPutBackBtn"',
                           'id="dmFsPosClose"', 'data-dm-cam="walk"', 'data-dm-move="up"', 'data-dm-move="down"',
                           'data-dm-move="left"', 'data-dm-move="right"', 'data-dm-move="turnL"',
                           'data-dm-move="turnR"', 'id="dmViewBtn"', 'id="dmExitBtn"', 'id="dmExitCard"',
                           'id="dmExitBackBtn"', 'id="dmExitNewBtn"', 'id="dmExitCloseBtn"',
                           '#dmArena.is-fullscreen', '.dm-inspect:not([hidden]) ~ .dm-pad'):
                self.assertIn(needle, sell_html, needle)
            # To'liq ekran 3D sahnani butun balandlikka cho'zadi: qatorli grid o'rniga flex
            # (maydon 100% bo'lishi shart), ortiqcha yozuvlar (credit) fullscreen'da yashiringan
            for needle in ('#dmArena.is-fullscreen .dm-credit{display:none}',
                           '#dmArena.is-fullscreen .dm-stage-col{display:flex;flex-direction:column;height:100%;min-height:0;gap:0}',
                           '#dmArena.is-fullscreen .dm-viewport{flex:1 1 auto;width:100%;height:auto;min-height:0;border-radius:16px}',
                           'grid-template-rows:minmax(0,1fr)',
                           'document.body.classList.toggle("dm-body-fs", active);'):
                self.assertIn(needle, demo_js if needle.startswith("document.") else sell_html, needle)
            expected_ids = set(re.findall(r'getElementById\("(dm[A-Za-z0-9]+)"\)', demo_js))
            self.assertEqual({i for i in expected_ids if f'id="{i}"' not in sell_html}, set())
            # Barcha 3D mahsulot ID lari noyob bo'lishi shart (dublikat bo'lsa stock/node ustidan yoziladi)
            prod_ids = (
                re.findall(r'\bid:\s*"([a-z0-9_]+)"', demo_js.split("var AISLE_ROWS", 1)[0])
                + re.findall(r'demoProduct\("([a-z0-9_]+)"', demo_js)
                + re.findall(r'^\s*\["([a-z0-9_]+)",', demo_js, re.M)
            )
            self.assertGreater(len(prod_ids), 70)
            self.assertEqual(len(prod_ids), len(set(prod_ids)), "Takroriy mahsulot ID topildi")
            # Ko'chadagi mahalliy avtomobillar (o'z protsedura modellari) va kengaytirilgan ko'cha
            self.assertIn("function buildLocalCar(", demo_js)
            for model in ("NEXIA", "DAMAS", "COBALT", "ONIX", "TRACKER", "BYD"):
                self.assertIn(f'badge: "{model}"', demo_js, model)
            # Haqiqiy 3D avtomobillar (CC BY 4.0): GLB fayllar, yuklagich va litsenziya matni joyida
            cars = ROOT / "static" / "landing" / "cars"
            credits = (cars / "CREDITS.txt").read_text(encoding="utf-8")
            self.assertIn("CC BY 4.0", credits)
            for model, author in (("nexia", "sMoKi"), ("damas", "own.guest"), ("cobalt", "uzb_rx7"),
                                  ("onix", "uzb_rx7"), ("byd", "Nazh Design"), ("tracker", "Milan_reVel1")):
                raw = (cars / f"{model}.glb").read_bytes()
                self.assertEqual(raw[:4], b"glTF", model)
                self.assertGreater(len(raw), 100_000, model)
                self.assertIn(author, credits, model)
            self.assertIn('import("/static/landing/gltf/GLTFLoader.js")', demo_js)
            self.assertIn('loader.setMeshoptDecoder(mods[1].MeshoptDecoder)', demo_js)
            self.assertIn('"/static/landing/cars/"', demo_js)
            # Mashina GLB'lari darhol emas, eshikka yaqinlashganda/ko'chaga qaralganda yuklanadi
            self.assertIn('loadExteriorCars = function () {', demo_js)
            self.assertNotIn('loader.load("/static/landing/cars/"', demo_js)
            self.assertIn('if (key === "exit") loadExteriorCars();', demo_js)
            self.assertIn('loadExteriorCars();\n      }\n\n      // Held 3D Product', demo_js)
            # Odamlar bosqichma-bosqich: animatsiya + eng ko'rinadigan modellar birinchi, qolgani fonda
            self.assertIn('dmPrefetchPeople(true);', demo_js)
            self.assertIn('function startPeopleLoading()', demo_js)
            self.assertIn('PEOPLE_MIN_SIM_SHOPPERS', demo_js)
            self.assertIn('DM_AVATAR_PRIORITY', demo_js)
            self.assertIn('if (dmLiteGpu()) return;', demo_js)
            # 3D faqat ko'ringanda ishlaydi: IntersectionObserver/visibility/idle rAF'ni to'xtatadi,
            # fayllar (odamlar, mashinalar, Three, GLTF yuklagich) esa fonda oldindan yuklanadi
            self.assertIn('var IDLE_PAUSE_MS = 5 * 60 * 1000;', demo_js)
            self.assertIn('document.addEventListener("visibilitychange", onVisibilityChange);', demo_js)
            self.assertIn('cancelAnimationFrame(rafId);', demo_js)
            self.assertIn('window.addEventListener(name, noteUserActivity, { passive: true, capture: true });', demo_js)
            self.assertIn('if (state.engine) state.engine.setActive(state.inViewport || state.isFullscreen);', demo_js)
            self.assertIn('if (entry.isIntersecting && !reducedMotion && !state.engine && !state.loading3d) {', demo_js)
            self.assertIn('state.engine.setActive(entry.isIntersecting || state.isFullscreen);', demo_js)
            self.assertIn('function dmLoadThree()', demo_js)
            self.assertIn('dmLoadThree()\n        .then(function (THREE) {', demo_js)
            self.assertIn('function dmPrefetchCars()', demo_js)
            self.assertIn('function dmCanPrefetchAll()', demo_js)
            self.assertIn('dmLoadGltf().then(function (mods) {', demo_js)
            self.assertIn('dmPrefetchPeople(true);\n          dmPrefetchCars();', demo_js)

    def test_demo_people_files_match_the_engine(self):
        """3D do'kondagi tayyor odamlar: dvigatel so'ragan har model va harakat fayllarda bor, litsenziya joyida."""
        import struct

        folder = ROOT / "static" / "landing" / "people"
        demo_js = (ROOT / "static" / "landing" / "demo-market.js").read_text(encoding="utf-8")

        def pack(name):
            raw = (folder / name).read_bytes()
            size = struct.unpack("<I", raw[:4])[0]
            meta = json.loads(raw[4:4 + size])
            for key, (start, count) in meta["o"].items():     # har bo'lak fayl ichida
                self.assertLessEqual(4 + size + start, len(raw), f"{name}: {key}")
                self.assertGreater(count, 0, f"{name}: {key}")
            return meta

        base = dict(re.findall(r'(c\d\d): "([mf]\d\d)"', demo_js.split("var AVATAR_BASE = ", 1)[1].split(";", 1)[0]))
        shoppers = re.findall(r'"([a-z0-9]+)"', demo_js.split("var SHOPPERS = ", 1)[1].split(";", 1)[0])
        player = re.findall(r'var PLAYER_AVATAR = "([a-z0-9]+)"', demo_js)
        self.assertEqual(len(player), 1)                        # o'yinchi qahramoni ham fayllarda bo'lishi shart
        ids = set(re.findall(r'\bav: "([a-z0-9]+)"', demo_js)) | set(shoppers) | set(player)
        self.assertGreater(len(shoppers), 8)
        self.assertEqual(len(base), 3)                          # uchta kassir — brend rangidagi ko'ylakda
        self.assertTrue(set(base) <= ids)
        bones = None
        for one in sorted(ids):
            model = base.get(one, one)
            meta = pack(f"{model}.bin")
            names = [b[0] for b in meta["bones"]]
            for bone in ("Root", "Spine1", "Head", "L_UpperArm", "L_Forearm", "L_Hand", "R_UpperArm", "R_Forearm", "R_Hand"):
                self.assertIn(bone, names, f"{model}: {bone}")   # egilish va qo'l harakati shu suyaklarda
            kinds = {g[2] for g in meta["groups"]}
            files = [f"{one}_b.webp", f"{model}_h.webp"] + ([f"{model}_o.webp"] if 2 in kinds else []) + ([f"{model}_e.webp"] if 3 in kinds else [])
            for file in files:
                self.assertGreater((folder / file).stat().st_size, 1000, file)
            bones = bones or set(names)
        anims = pack("anims.bin")
        self.assertTrue(set(anims["bones"]) <= bones)
        for sex in "mf":
            for clip in ("walk", "slow", "idle", "look", "wait", "sit", "phone"):
                self.assertIn(f"{sex}_{clip}", anims["clips"])
        played = set(re.findall(r'idleClip = "([a-z]+)"', demo_js)) | {"walk", "slow", "idle", "sit", "phone"}
        self.assertEqual({c for c in played if f"m_{c}" not in anims["clips"]}, set())
        self.assertIn("MIT License", (folder / "LICENSE.txt").read_text(encoding="utf-8"))
        self.assertIn("if (!liteGpu) {\n      startPeopleLoading();", demo_js)   # telefonda yuklanmaydi
        # Oldindan yuklash manifesti to'liq va fayllari bor (masalan, sec_o.webp kabi 404 bo'lmasin)
        prefetch_ids = re.findall(r'"([a-z0-9]+)"', demo_js.split("var DM_AVATAR_PRIORITY = [", 1)[1].split("];", 1)[0])
        bases = dict(re.findall(r'(c\d\d): "([mf]\d\d)"', demo_js.split("var DM_PEOPLE_BASE = ", 1)[1].split(";", 1)[0]))
        no_hair = set(re.findall(r'(\w+): 1', demo_js.split("var DM_PEOPLE_NO_HAIR = ", 1)[1].split(";", 1)[0]))
        self.assertEqual(set(prefetch_ids), ids)
        for one in sorted(prefetch_ids):
            base = bases.get(one, one)
            files = [f"{base}.bin", f"{one}_b.webp", f"{base}_h.webp"]
            if base not in no_hair:
                files.append(f"{base}_o.webp")
            if base == "sec":
                files.append("sec_e.webp")
            for file in files:
                self.assertGreater((folder / file).stat().st_size, 1000, file)


if __name__ == "__main__":
    unittest.main()
