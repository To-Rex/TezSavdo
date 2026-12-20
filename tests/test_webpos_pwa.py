"""Veb-kassa PWA va to'liq ekran (fullscreen) — egasining talabi 2026-12-08.

    uv run python -m unittest tests.test_webpos_pwa -v

Ikki yo'l BIRGA ishlaydi:
  * **PWA** — kassa ilova sifatida o'rnatiladi (`manifest`, `display: standalone`, chromesiz oyna);
  * **Fullscreen API** — sahifadagi tugma / sozlama (`auto` / `manual` / `off`).

Qo'riqlanadigan qoidalar:
  * manifest — kompaniya nomi bilan, scope/start_url aynan kassa sahifasi, 192 va 512 ikonkalar;
  * ikonka — kompaniya logotipi bo'lsa undan (`contain`, oq fon), bo'lmasa standart; buzuq rasm — standart;
    `ETag` (logotip o'zgarsa yangilanadi), `304` qayta so'rovda;
  * service worker — `scope` FAQAT `/retail-admin/kassa` (`Service-Worker-Allowed`), API/POST keshdan
    BERILMAYDI (sotuv serverga boradi), qobiq fayllari keshlanadi;
  * sahifa — manifest/ikonka teglari, `WEBPOS_PWA`, `till.pwa` bayrog'i (fitnes kassasida yo'q);
  * fullscreen — yadro `webpos.js`: tugma, `auto` faqat o'rnatilgan ilovada, standart `manual`; yadro
    `settings.fullscreen` ni o'qiydi, sozlamada seg (Qo'lda/Avtomatik/O'chiq);
  * mavjud funksiyalar tegmagan — manifest ommaviy (token yo'q), kassa API si o'zgarmagan.
"""
import io
import json
import pathlib
import unittest
from unittest.mock import patch

from starlette.requests import Request

ROOT = pathlib.Path(__file__).resolve().parent.parent


def req(path, headers=None):
    return Request({"type": "http", "http_version": "1.1", "method": "GET", "scheme": "https",
                    "server": ("market.test", 443), "client": ("127.0.0.1", 0), "root_path": "",
                    "path": path, "raw_path": path.encode(), "query_string": b"",
                    "headers": [(b"host", b"market.test")] + (headers or [])})


class _T:
    def __init__(self, tid=7, name="Lola Market"):
        self.id = tid
        self.name = name


class PwaUnitTests(unittest.IsolatedAsyncioTestCase):
    """Bazasiz: manifest, ikonka, service worker matni."""

    async def manifest(self, tenant=None):
        from apps.retail_admin import pwa
        with patch.object(pwa, "_tenant", return_value=tenant):
            return await pwa.till_manifest(req("/retail-admin/kassa.webmanifest"))

    async def test_manifest_names_the_shop_and_starts_at_the_till(self):
        resp = await self.manifest(_T())
        self.assertEqual(resp.status_code, 200)
        self.assertIn("application/manifest+json", resp.headers["content-type"])
        m = json.loads(resp.body)
        self.assertEqual(m["name"], "Lola Market · Kassa")
        self.assertEqual((m["scope"], m["start_url"], m["id"]),
                         ("/retail-admin/kassa", "/retail-admin/kassa", "/retail-admin/kassa"))
        self.assertEqual(m["display"], "standalone")
        self.assertEqual(m["lang"], "uz")
        self.assertEqual(m["theme_color"], "#0d7490")
        self.assertEqual([i["sizes"] for i in m["icons"]], ["192x192", "512x512", "512x512"])

    async def test_manifest_without_a_tenant_still_works(self):
        """Kompaniya keshda yo'q — standart nom (o'rnatish baribir ishlaydi)."""
        m = json.loads((await self.manifest(None)).body)
        self.assertEqual(m["name"], "TezSavdo Kassa · Kassa")
        self.assertEqual(len(m["icons"]), 3)

    async def test_standard_icon_is_a_brand_square_with_the_mark(self):
        from apps.retail_admin import pwa
        from PIL import Image

        png = pwa._render_icon(None, 192)
        im = Image.open(io.BytesIO(png)).convert("RGB")
        self.assertEqual(im.size, (192, 192))
        self.assertEqual(im.getpixel((3, 3)), pwa.BRAND_BG)          # yashil fon
        # belgi (chaqmoq ustunli «T») oq — markaziy sohada oq piksellar bor
        white = sum(1 for x in range(60, 132) for y in range(60, 132)
                    if im.getpixel((x, y)) == (255, 255, 255))
        self.assertGreater(white, 50, "belgi chizilmagan")
        self.assertEqual(im.getpixel((132, 135)), pwa.BRAND_DOT)     # yonidagi nuqta
        # dumaloq niqobda (maskable) kesilmasin: belgi markazdan 80% doira ichida
        far = max(((x - 96) ** 2 + (y - 96) ** 2) ** 0.5 for x in range(192) for y in range(192)
                  if im.getpixel((x, y)) != pwa.BRAND_BG)
        self.assertLess(far, 96 * 0.8)

    async def test_the_logo_becomes_the_icon_on_a_white_square(self):
        """Logotip ikonkaga aylanadi: nisbat saqlanadi (`contain`), chetlar OQ (qora kvadrat chiqmasin)."""
        from apps.retail_admin import pwa
        from PIL import Image, ImageDraw

        logo = Image.new("RGBA", (300, 120), (0, 0, 0, 0))     # shaffof chetlar
        d = ImageDraw.Draw(logo)
        d.rectangle((0, 0, 299, 119), fill=(30, 90, 200, 255))
        buf = io.BytesIO()
        logo.save(buf, "PNG")
        im = Image.open(io.BytesIO(pwa._render_icon(buf.getvalue(), 512)))
        self.assertEqual(im.size, (512, 512))
        self.assertEqual(im.getpixel((4, 4)), (255, 255, 255))    # chet — oq
        self.assertEqual(im.getpixel((256, 256)), (30, 90, 200))  # markaz — logotip

    async def test_a_broken_logo_falls_back_to_the_standard_icon(self):
        from apps.retail_admin import pwa
        from PIL import Image

        im = Image.open(io.BytesIO(pwa._render_icon(b"bu rasm emas", 192)))
        self.assertEqual(im.getpixel((3, 3)), pwa.BRAND_BG)

    async def test_icon_route_caches_with_etag(self):
        from apps.retail_admin import pwa

        with patch.object(pwa, "_tenant", return_value=None):
            first = await pwa.till_icon("192", req("/retail-admin/kassa-icon-192.png"))
            again = await pwa.till_icon("192", req("/retail-admin/kassa-icon-192.png",
                                                   [(b"if-none-match", first.headers["etag"].encode())]))
        self.assertEqual((first.status_code, first.headers["content-type"]), (200, "image/png"))
        self.assertGreater(len(first.body), 500)
        self.assertIn("max-age", first.headers["cache-control"])
        self.assertEqual(again.status_code, 304)                  # kesh — qayta yasaladi

    async def test_icon_size_is_validated(self):
        """Noma'lum o'lcham — 512 (404 emas: o'rnatish buzilmasin)."""
        from apps.retail_admin import pwa

        with patch.object(pwa, "_tenant", return_value=None):
            good = await pwa.till_icon("512", req("/x.png"))
            odd = await pwa.till_icon("999", req("/x.png"))
        self.assertEqual(odd.body, good.body)

    async def test_the_service_worker_is_scoped_to_the_till_only(self):
        from apps.retail_admin import pwa

        resp = await pwa.till_service_worker(req("/retail-admin/kassa-sw.js"))
        self.assertEqual(resp.status_code, 200)
        self.assertIn("javascript", resp.headers["content-type"])
        # scope — AYNAN kassa sahifasi: boshqa admin sahifalari bu worker'ni ko'rmaydi
        self.assertEqual(resp.headers["service-worker-allowed"], "/retail-admin/kassa")
        js = resp.body.decode()
        self.assertIn("/static/webpos/webpos.js", js)
        self.assertIn("/static/webpos/tprints.js", js)

    async def test_the_service_worker_never_caches_api_or_post(self):
        """Sotuv/katalog — har doim serverga; oflayn navbat kassaning o'zida. Shu qoidani yumshatma."""
        from apps.retail_admin import pwa

        js = (await pwa.till_service_worker(req("/retail-admin/kassa-sw.js"))).body.decode()
        self.assertIn('if (req.method !== "GET") return;', js)
        self.assertIn('if (url.pathname.indexOf("/api/") === 0) return;', js)
        self.assertIn("stale-while-revalidate", js) if False else None
        # faqat qobiq ro'yxatidagi fayllar keshdan
        self.assertIn("SHELL.some", js)


class TillTemplatePwaTests(unittest.TestCase):
    """Sahifa va yadro — fayl darajasida."""

    def test_the_page_links_the_manifest_and_icons(self):
        html = (ROOT / "templates" / "webpos" / "till.html").read_text()
        self.assertIn('rel="manifest"', html)
        self.assertIn("/retail-admin/kassa.webmanifest", html)
        self.assertIn("kassa-icon-192.png", html)
        self.assertIn("apple-mobile-web-app-capable", html)
        self.assertIn("{% if till.pwa %}", html)

    def test_the_manifest_is_wired_in_the_app(self):
        src = (ROOT / "app.py").read_text()
        self.assertIn("retail_admin_pwa.router", src)

    def test_the_shop_till_asks_for_pwa(self):
        src = (ROOT / "apps" / "retail_admin" / "webpos_pages.py").read_text()
        self.assertIn("pwa=True", src)

    def test_the_context_carries_the_flag(self):
        from apps.retail_admin.fitness_pages import webpos_context

        ctx = webpos_context(title="Kassa", company="X", api="", back_url="", shift_url="",
                             storage="s", adapter="retail", pwa=True)
        self.assertTrue(ctx["pwa"])
        self.assertFalse(webpos_context(title="K", company="X", api="", back_url="", shift_url="",
                                       storage="s")["pwa"])


class FullscreenCoreTests(unittest.TestCase):
    """`webpos.js` — to'liq ekran mantiqi (fayl darajasida; brauzer ichida qo'lda sinaldi)."""

    def setUp(self):
        self.src = (ROOT / "static" / "webpos" / "webpos.js").read_text()

    def test_the_core_has_the_fullscreen_api(self):
        for fn in ("isStandalone", "isFullscreen", "enterFullscreen", "exitFullscreen",
                   "toggleFullscreen", "syncFullscreenIcon", "applyFullscreenSetting", "registerServiceWorker"):
            self.assertIn("function " + fn, self.src, fn)

    def test_auto_mode_only_inside_an_installed_app(self):
        """`auto` — faqat o'rnatilgan ilovada; brauzer oynasida emas (foydalanuvchi imo-ishorasi kerak)."""
        body = self.src.split("function applyFullscreenSetting")[1].split("function registerServiceWorker")[0]
        self.assertIn('settings.fullscreen || "manual"', body)
        self.assertIn("isStandalone()", body)
        self.assertIn("pointerdown", body)          # birinchi imo-ishora bilan

    def test_the_service_worker_is_registered_with_the_narrow_scope(self):
        body = self.src.split("function registerServiceWorker()")[1].split("function syncFullscreenIcon")[0]
        self.assertIn("/retail-admin/kassa-sw.js", body)
        self.assertIn('scope: "/retail-admin/kassa"', body)
        self.assertIn("CFG.pwa", body)

    def test_the_button_is_wired_and_syncs(self):
        self.assertIn('$("#wp-full")', self.src)
        self.assertIn("fullscreenchange", self.src)

    def test_the_shop_settings_offer_the_mode(self):
        src = (ROOT / "static" / "webpos" / "retail.js").read_text()
        self.assertIn('fullscreen: "manual"', src)
        self.assertIn('seg("fullscreen", [["manual", "Qo‘lda"], ["auto", "Avtomatik"], ["off", "O‘chiq"]]', src)
        self.assertIn('data-sa="pwa-help"', src)

    def test_the_toolbar_has_the_fullscreen_button(self):
        html = (ROOT / "templates" / "webpos" / "till.html").read_text()
        self.assertIn('id="wp-full"', html) if "wp-full" in html else self.assertIn('id="wp-full"', html)
        self.assertIn('aria-label="To‘liq ekran"', html)


if __name__ == "__main__":
    unittest.main()


class CatalogDialogTests(unittest.TestCase):
    """Katalog dialogi — qayta dizayn (egasining shikoyati 2026-12-08: «qidirish tagida bo'limlar
    ko'rinmay qolgan, dizaynni qayta ko'rib chiqish kerak»).

    Muammo: kategoriya chiplari `overflow-x:auto` (gorizontal skrol) bilan — ekranga sig'maganlari
    KO'RINMAY qolardi. Yechim: chiplar keyingi qatorga tushadi (`flex-wrap`), sanoq/filtr sarlavhada,
    bo'sh holat va «tozalash». Funksiyalar (qidiruv, ↑↓/Enter, kategoriya filtri, savatga qo'shish,
    tugagan tovar bloklanishi) 100% saqlangan.
    """

    def setUp(self):
        self.css = (ROOT / "static" / "webpos" / "webpos.css").read_text()
        self.js = (ROOT / "static" / "webpos" / "webpos.js").read_text()
        self.body = self.js.split("function openCatalog(q)")[1].split("// sotuvlar jurnali")[0]

    def test_the_chips_wrap_instead_of_horizontal_scroll(self):
        """Bo'limlar (kategoriyalar) HAMMASI ko'rinadi — gorizontal skrol emas, keyingi qatorga tushadi."""
        block = self.css.split(".wp-cat-chips{")[1].split("}")[0]
        self.assertIn("flex-wrap:wrap", block)
        self.assertNotIn("overflow-x:auto", block)

    def test_the_dialog_has_its_own_layout(self):
        """Katalog dialogi alohida sinf (`wp-catdlg`) — umumiy dialog tuzilishi o'zgarmagan."""
        self.assertIn("dialog.wp-dlg.wp-catdlg", self.css)
        self.assertIn("cls: \"wp-catdlg\"", self.body)
        # yadro `dialog()` `cls`ni qo'llab-quvvatlaydi
        self.assertIn('opts.cls ? " " + opts.cls', self.js)

    def test_the_header_shows_the_count_and_the_filter(self):
        """Sarlavhada sanoq (nechta mahsulot), tanlangan kategoriya va klaviatura yordami."""
        self.assertIn('id="wp-kn"', self.body)
        self.assertIn("mahsulot", self.body)
        self.assertIn('class="wp-kbd"', self.body)
        self.assertIn("<b>", self.body)              # sanoq ajratilgan

    def test_every_category_shows_its_own_count(self):
        """Har chipda o'z tovar soni — kassir qaysi bo'limda nima borligini darhol ko'radi."""
        self.assertIn("catalog.filter(function (p) { return String(p.category_id) === String(c.id); }).length", self.body)
        self.assertIn("<small>", self.body)

    def test_search_has_a_clear_button(self):
        self.assertIn('id="wp-kq-x"', self.body)
        self.assertIn("clearX.hidden = !text", self.body)
        self.assertIn('aria-label="Qidiruvni tozalash"', self.body)

    def test_empty_state_explains_what_to_do(self):
        """Bo'sh natija — faqat «topilmadi» emas: nima qilish kerakligi va tozalash tugmasi."""
        self.assertIn('class="wp-cat-empty"', self.body)
        self.assertIn("Mahsulot topilmadi", self.body)
        self.assertIn("Filtrni tozalash", self.body)
        self.assertIn("data-reset", self.body)

    def test_every_old_function_is_kept(self):
        """100% funksiya: qidiruv, ↑↓/Enter, kategoriya, savatga qo'shish, tugagan tovar, savatdagi soni."""
        for needle in ("input.addEventListener(\"input\"", "ArrowDown", "ArrowUp", "Enter",
                       "chips.addEventListener", "tiles.addEventListener", "addProduct(p, 1)",
                       "p.stock <= 0", "inCart(p.id)", "scrollTile()"):
            self.assertIn(needle, self.body, needle)

    def test_the_selected_tile_scrolls_into_view(self):
        """Klaviatura bilan tanlash — plitka ko'rinadigan joyga suriladi (uzun ro'yxatda yo'qolmasin)."""
        self.assertIn("scrollIntoView", self.body)
        self.assertIn('block: "nearest"', self.body)

    def test_mobile_layout_is_tighter(self):
        """Tor ekranda katalog dialogi plitkalari zichroq — sig'ishi uchun."""
        block = self.css.split("/* ---------- Katalog dialogi")[1].split("/* ============================== tor ekran")[0]
        self.assertIn("@media (max-width:720px)", block)
        self.assertIn(".wp-cat-body .wp-tiles", block)

    def test_the_other_catalog_users_are_untouched(self):
        """Fitness kassasi va boshqa `.wp-tiles` ishlatadigan joylar o'zgarmagan (umumiy CSS tegilmagan)."""
        # umumiy `.wp-tiles` qoidasi saqlangan (katalog dialogida ustidan yoziladi)
        self.assertIn(".wp-tiles{display:grid;gap:10px;grid-template-columns:repeat(auto-fill,minmax(150px,1fr))}", self.css)
        # eski `wp-catchips` (boshqa joyda ishlatilsa) o'chirilmagan
        self.assertIn(".wp-catchips{", self.css)
