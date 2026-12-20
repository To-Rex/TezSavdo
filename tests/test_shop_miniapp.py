"""Do'kon ilovasi (Telegram Mini App): tovar ma'lumotlari va yangi dizayn qo'riqchilari.

    MXS_TEST_POSTGRES_URL=... uv run python -m unittest tests.test_shop_miniapp -v

Katalog tovari endi `brand_name`, `highlights` (kartadagi 2–3 qisqa fakt: kafolat / o'lcham / davlat) beradi;
to'liq `specs` (guruhlangan, ko'rsatishga tayyor qatorlar) FAQAT bitta tovar so'ralganda (`detailed=True`) —
ro'yxat og'irlashmasin. Mini App'da tovar ustiga bosilganda ALOHIDA sahifa (rasmlar galereyasi, narx, tavsiflar)
ochiladi; dizayn — minimalistik, gradient/soya/shisha yo'q (egasining talabi 2026-12-11).
"""
import unittest
from decimal import Decimal
from types import SimpleNamespace

from apps.customer.promo_pricing import Offer
from apps.product import specs as product_specs


def fake_product(**extra):
    base = dict(
        id=5, external_id="P-5", name="Tandir non, 500 g", unit="dona", is_weighted=False, category_id=1,
        brand_id=2, image_updated_at=None, labels=["Kunlik yangi"], company_id=1,
        has_warranty=True, warranty_months=12, height_mm=Decimal("300"), width_mm=Decimal("200"),
        country_of_origin="O'zbekiston", material="paxta", weight_g=Decimal("500"),
        colors=None, color=None, color_code=None, image_colors=None, color_swatches=None,
        models=None, description=None, description_html=None,
    )
    base.update(extra)
    return SimpleNamespace(**base)


class CatalogItemTests(unittest.TestCase):
    def item(self, **kwargs):
        from apps.customer.mobile_routes import catalog_item

        return catalog_item(18, fake_product(**kwargs.get("product", {})), Offer(price=Decimal("4500"),
                           old_price=Decimal("6000")), ["Kunlik yangi"], {1: "Non"}, "",
                           brand_names={2: "Tandir Uy"}, **{k: v for k, v in kwargs.items() if k != "product"})

    def test_card_fields_brand_and_highlights(self):
        item = self.item()
        self.assertEqual(item["brand_id"], 2)
        self.assertEqual(item["brand_name"], "Tandir Uy")
        self.assertEqual(item["highlights"], ["12 oy kafolat", "30×20 sm", "O'zbekiston"])
        self.assertNotIn("specs", item)                        # ro'yxatda to'liq tavsif yo'q — yengil qoladi
        self.assertEqual(item["price"], 4500.0)
        self.assertEqual(item["old_price"], 6000.0)

    def test_detailed_product_has_grouped_specs(self):
        item = self.item(detailed=True)
        self.assertIn("specs", item)
        names = {s["key"] for s in item["specs"]}
        self.assertTrue({"height_mm", "warranty_months", "country_of_origin", "material"} <= names)
        self.assertTrue(all({"label", "value", "group"} <= set(s) for s in item["specs"]))
        groups = [s["group"] for s in item["specs"]]
        self.assertIn("Kafolat", groups)
        # `attributes` / `documents` katalogda ko'rsatilmaydi
        self.assertNotIn("attributes", names)
        self.assertNotIn("documents", names)

    def test_product_without_brand_or_specs_stays_clean(self):
        item = self.item(detailed=True, product=dict(brand_id=None, has_warranty=False, warranty_months=None,
                                                    height_mm=None, width_mm=None, country_of_origin=None,
                                                    material=None, weight_g=None, labels=[]))
        self.assertIsNone(item["brand_name"])
        self.assertEqual(item["highlights"], [])
        self.assertEqual(item["specs"], [])

    def test_color_variants_are_ordered_by_product_colors(self):
        """Rasm ↔ rang bog'lanishi: har rasm `id` + `colors`; rang variantlari faqat rasmi bor ranglardan,
        tovar ranglari tartibida va HEX bilan — mini ilova PDP'da rang tanlaydi."""
        from datetime import datetime
        at = datetime(2026, 1, 2, 3, 4, 5)
        item = self.item(gallery=[SimpleNamespace(id=7, created_at=at)],
                         product=dict(image_updated_at=at, colors=["Marjon", "Ko‘k", "Oq"],
                                      image_colors={"0": ["Oq"], "7": ["Marjon", "Ko‘k"]},
                                      color_swatches={"Marjon": "#FF0000"}))
        self.assertEqual([i["id"] for i in item["images"]], [0, 7])
        self.assertEqual([i["colors"] for i in item["images"]], [["Oq"], ["Marjon", "Ko‘k"]])
        variants = item["color_variants"]
        self.assertEqual([v["name"] for v in variants], ["Marjon", "Ko‘k", "Oq"])
        self.assertEqual(variants[0]["image_id"], 7)
        self.assertEqual(variants[0]["hex"], "#FF0000")
        self.assertIn("/images/7?", variants[0]["image_url"])
        self.assertEqual(variants[1]["hex"], "#2563EB")           # palitradan
        self.assertEqual(variants[2]["image_id"], 0)

    def test_models_with_own_images_colors_and_descriptions(self):
        """Bitta tovar — bir nechta model: har modelning ranglari, suratlari (rang bo'yicha), stock,
        qisqa/HTML tavsifi va tovar tavsiflarining ustidan yozilgan ko'rinishga tayyor qatorlari."""
        from datetime import datetime
        at = datetime(2026, 1, 2, 3, 4, 5)
        item = self.item(gallery=[SimpleNamespace(id=7, created_at=at)], detailed=True,
                         product=dict(image_updated_at=at, colors=["Qizil", "Ko‘k"],
                                      image_colors={"0": ["Qizil"], "7": ["Ko‘k"]},
                                      description="Qisqa tavsif",
                                      description_html='<p>Salom</p><script>alert(1)</script>',
                                      models=[{"code": "q", "name": "Qizil model", "stock": 4,
                                               "colors": ["Qizil"], "description": "Model izohi",
                                               "description_html": "<p><b>Model</b></p>",
                                               "specs": {"height_mm": "147", "country_of_origin": "Xitoy"}}]))
        self.assertTrue(item["has_models"])
        self.assertTrue(item["has_description"])
        self.assertEqual(item["description"], "Qisqa tavsif")
        self.assertNotIn("<script", item["description_html"])
        self.assertIn("<p>Salom</p>", item["description_html"])
        self.assertEqual(len(item["models"]), 1)
        model = item["models"][0]
        self.assertEqual((model["name"], model["stock"]), ("Qizil model", 4))
        self.assertEqual([img["id"] for img in model["images"]], [0])          # faqat qizil rasm
        self.assertEqual([v["name"] for v in model["color_variants"]], ["Qizil"])
        # Uzum uslubidagi model kartasi uchun surat va rasmning ranglari
        self.assertTrue(model["thumb_url"])
        self.assertEqual(model["images"][0]["colors"], ["Qizil"])
        self.assertEqual(model["description"], "Model izohi")
        rows = {r["key"]: r["value"] for r in model["specs"]}
        self.assertEqual(rows.get("height_mm"), "14,7 sm")
        self.assertEqual(rows.get("country_of_origin"), "Xitoy")
        self.assertIn("14,7×20 sm", model["highlights"])

    def test_two_models_share_a_color_but_never_share_images(self):
        """Ikki modelda bir xil rang nomi bo'lsa ham suratlari boshqa bo'ladi: model tanlansa FAQAT
        uning `image_ids` suratlari chiqadi; «Barchasi» — hamma suratlar (standart)."""
        from datetime import datetime
        at = datetime(2026, 1, 2, 3, 4, 5)
        item = self.item(detailed=True,
                         gallery=[SimpleNamespace(id=7, created_at=at), SimpleNamespace(id=8, created_at=at)],
                         product=dict(image_updated_at=at, colors=["Qora"],
                                      image_colors={"0": ["Qora"], "7": ["Qora"], "8": ["Qora"]},
                                      models=[
                                          {"code": "a", "name": "Model A", "colors": ["Qora"],
                                           "image_ids": [0, 7]},
                                          {"code": "b", "name": "Model B", "colors": ["Qora"],
                                           "image_ids": [8]},
                                      ]))
        self.assertEqual([img["id"] for img in item["images"]], [0, 7, 8])       # default — hammasi
        a, b = item["models"]
        self.assertEqual([img["id"] for img in a["images"]], [0, 7])
        self.assertEqual([img["id"] for img in b["images"]], [8])
        self.assertNotIn(8, [img["id"] for img in a["images"]])
        self.assertNotIn(0, [img["id"] for img in b["images"]])
        self.assertEqual(a["image_ids"], [0, 7])
        self.assertEqual(b["image_ids"], [8])
        # rang nomi bir xil — har modelda bitta «Qora» chipi, lekin o'z rasmi bilan
        self.assertEqual([v["name"] for v in a["color_variants"]], ["Qora"])
        self.assertEqual(a["color_variants"][0]["image_id"], 0)
        self.assertEqual(b["color_variants"][0]["image_id"], 8)

    def test_model_color_images_bind_distinct_photos_per_color_inside_model(self):
        """Bitta model ichida bir nechta rang bo'lsa va har rangga o'z surati `color_images` orqali
        biriktirilsa — umumiy `image_colors` bo'sh bo'lsa ham mini ilovada har rang o'z suratini ko'rsatadi."""
        from datetime import datetime
        at = datetime(2026, 1, 2, 3, 4, 5)
        item = self.item(
            detailed=True,
            gallery=[SimpleNamespace(id=10, created_at=at), SimpleNamespace(id=11, created_at=at)],
            product=dict(
                image_updated_at=at,
                color_swatches={"Zumrad": "#10B981"},
                models=[{
                    "code": "pro", "name": "Pro 256 GB",
                    "colors": ["Qora", "Zumrad"],
                    "image_ids": [0, 10, 11],
                    "color_images": {"Qora": [0, 10], "Zumrad": [11]},
                }],
            ),
        )
        m = item["models"][0]
        self.assertEqual(m["color_images"], {"Qora": [0, 10], "Zumrad": [11]})
        self.assertEqual([(v["name"], v["image_id"], v["hex"]) for v in m["color_variants"]],
                         [("Qora", 0, "#111827"), ("Zumrad", 11, "#10B981")])
        by_id = {pic["id"]: pic["colors"] for pic in m["images"]}
        self.assertEqual(by_id, {0: ["Qora"], 10: ["Qora"], 11: ["Zumrad"]})

    def test_no_colors_means_no_variants(self):
        item = self.item()
        self.assertEqual(item["color_variants"], [])
        self.assertEqual(item["images"], [])

    def test_highlights_priority_and_limit(self):
        product = fake_product(volume_ml=Decimal("1000"))
        self.assertEqual(product_specs.highlights(product, limit=2), ["12 oy kafolat", "30×20 sm"])
        product.has_warranty = False
        self.assertEqual(product_specs.highlights(product, limit=3), ["30×20 sm", "O'zbekiston", "500 g"])
        product.height_mm = None
        product.width_mm = None
        self.assertEqual(product_specs.highlights(product, limit=2), ["O'zbekiston", "500 g"])
        # Katta o'lcham/og'irlik/hajm va kafolat qulay birlikda chiqadi (1000×500 sm emas → 10×5 m)
        large = fake_product(
            has_warranty=True, warranty_months=24,
            height_mm=Decimal("10000"), width_mm=Decimal("5000"),
            country_of_origin=None, weight_g=Decimal("2500"), volume_ml=Decimal("1500"),
        )
        self.assertEqual(product_specs.highlights(large, limit=4), ["2 yil kafolat", "10×5 m", "2,5 kg", "1,5 l"])


class ColorFilterUnitTests(unittest.TestCase):
    """Rang tanlanganda suratlar filtrlanishi — sof funksiyalar Node bilan tekshiriladi."""

    JS_MARK = "[mx-color-filter:start]"

    def block(self):
        from pathlib import Path
        js = Path("static/tgapp/shop.js").read_text("utf-8")
        start = js.index("// " + self.JS_MARK)
        start = js.index("\n", start) + 1
        end = js.index("// [mx-color-filter:end]")
        return js[start:end]

    @unittest.skipUnless(__import__("shutil").which("node"), "Node topilmadi")
    def test_color_filtering_and_color_list(self):
        import json
        import subprocess

        harness = r"""
const images = [
  {image_large_url: 'a.webp', colors: ['Qizil']},
  {image_url: 'b.webp', colors: ['Qizil', 'Ko\u2018k']},
  {thumb_url: 'c.webp', colors: ['Ko\u2018k']},
  {image_large_url: 'd.webp', colors: []},
  {image_large_url: 'a.webp', colors: ['Qizil']}
];
const out = {
  red: picsForColor(images, 'qizil'),
  blue: picsForColor(images, ' KO\u2018K '),
  none: picsForColor(images, ''),
  list: colorList([{name: 'Qizil', hex: '#f00'}, {name: 'Ko\u2018k', hex: '#00f'}], images),
  ofB: colorOfPicture(images, 'b.webp'),
  ofD: colorOfPicture(images, 'd.webp'),
  ofMissing: colorOfPicture(images, 'zzz.webp')
};
console.log(JSON.stringify(out));
"""
        script = self.block() + "\n" + harness
        res = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30)
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout.strip().splitlines()[-1])
        self.assertEqual(data["red"], ["a.webp", "b.webp"])       # takror yo'q, tartib saqlanadi
        self.assertEqual(data["blue"], ["b.webp", "c.webp"])
        self.assertEqual(data["none"], [])
        self.assertEqual(data["list"], [{"name": "Qizil", "hex": "#f00"},
                                        {"name": "Ko\u2018k", "hex": "#00f"}])
        self.assertEqual(data["ofB"], "Qizil")
        self.assertEqual(data["ofD"], "")
        self.assertEqual(data["ofMissing"], "")


class MiniAppDesignTests(unittest.TestCase):
    """Mini App fayllari: tovar sahifasi (PDP) va dizayn qoidalari."""

    def read(self, path):
        from pathlib import Path
        return Path(path).read_text("utf-8")

    def test_product_page_js(self):
        js = self.read("static/tgapp/shop.js")
        for needle in ("function viewProduct", "function openProduct", "function pdpGallery",
                       "function bindGallery", "function openLightbox", "pdp-zoom-btn", "mx-lightbox",
                       "function drawSpecs", "pdp-specs", "pdp-cta",
                       "pdp-thumbs", "brand_name", "highlights",
                       "function colorList", "function picsForColor", "function colorOfPicture",
                       "function bindColors", "pdp-colors", "color_variants",
                       "function pdpModels", "function pdpDescriptions", "pdp-model", "pdp-html", "has_models",
                       "pdp-mtile", "pdp-models-row", "pdp-pick-h", "data-color", "#pdp-media"):
            self.assertIn(needle, js, needle)
        # Mahsulot ustiga bosilganda — alohida sahifa (stack), oyna emas
        self.assertIn("push(p.name || 'Tovar'", js)
        self.assertIn("/telegram/shop/products", js)            # to'liq tavsiflar bitta so'rovda
        self.assertIn("data-nav=\"back\"", js)

    def test_liquid_glass_bars_and_design_tokens(self):
        css = self.read("static/tgapp/shop.css")
        self.assertNotIn("radial-gradient", css)
        # iOS 26 Liquid Glass: suzuvchi pastki panel (tabs), yuqori appbar, prizmatik hoshiya va lightbox
        for needle in ("--glass-bg:", "--glass-blur:", "--glass-sheen:", "--glass-rim:", "--glass-pill:",
                       "@keyframes liquidMorph", ".tabs .ind{",
                       ".pdp-zoom-btn{", ".lb{", ".lb-stage{", ".lb-img{"):
            self.assertIn(needle, css, needle)
        self.assertIn("--serif", css)                           # sarlavhalar — serif (jurnal uslubi)
        self.assertIn(".catlist{", css)                         # kategoriyalar sahifasi (list ko'rinish)
        self.assertIn(".catrow{", css)
        self.assertIn(".cim-icb{", css)                         # rasm + ikonka birga bo'lganda burchak nishoni
        self.assertIn(".abtn{", css)                            # appbar tugmalari
        self.assertIn(".fcount{", css)
        self.assertIn(".pdp-name", css)
        self.assertIn(".pdp-specs", css)
        self.assertIn(".pdp-colors", css)
        self.assertIn(".pdp-color", css)
        self.assertIn(".pdp-models", css)
        self.assertIn(".pdp-model", css)
        self.assertIn(".pdp-mtile", css)
        self.assertIn(".pdp-models-row", css)
        self.assertIn(".pdp-pick-h", css)
        self.assertIn(".pdp-html", css)
        self.assertIn(".br{", css)                              # kartada brend
        self.assertIn(".hl{", css)                              # kartada qisqa faktlar

    def test_catalog_pictures_cover_the_card_and_are_taller(self):
        """Do'kon kartasida surat karta enini qoplaydi (har xil nisbat bir xil ko'rinadi) va
        bo'yi bo'yicha biroz kattaroq (4:5) — contain + padding o'rniga cover."""
        css = self.read("static/tgapp/shop.css")
        self.assertIn(".pic{position:relative;aspect-ratio:4/5;", css)
        self.assertIn(".pic img{width:100%;height:100%;object-fit:cover;object-position:center;display:block}", css)
        # Tovar sahifasi ham eni bo'yicha qoplaydi (cover), hoshiyasiz; thumbnail — contain
        self.assertIn(".pdp-gal img{flex:0 0 100%;width:100%;height:100%;object-fit:cover;object-position:center", css)
        self.assertIn(".pdp-thumbs img{width:100%;height:100%;object-fit:contain", css)

    def test_bottom_nav_has_categories_and_orders_live_in_account(self):
        js = self.read("static/tgapp/shop.js")
        # Pastki panel: Do'kon · Kategoriyalar · Savat · Hisobim
        for needle in ("tabBtn('shop', 'home'", "tabBtn('categories', 'grid', 'Kategoriyalar')",
                       "tabBtn('cart', 'bag', 'Savat'", "tabBtn('account', 'user', 'Hisobim')"):
            self.assertIn(needle, js, needle)
        self.assertNotIn("tabBtn('orders'", js)
        # Buyurtmalar — Hisobim sahifasidagi qator (alohida stack sahifa)
        self.assertIn("item('orders', 'receipt', 'Buyurtmalar'", js)
        self.assertIn("categories: viewCategories", js)
        self.assertIn("else if (p === 'orders') { show('account'); push('Buyurtmalar', viewOrders); }", js)

    def test_appbar_favourites_button_opens_its_own_page(self):
        js = self.read("static/tgapp/shop.js")
        self.assertIn('data-nav="favorites"', js)
        self.assertIn("push('favorites', viewFavorites)", js)   # kalit: savat paneli sevimlilarda ham chiqadi
        self.assertIn("function viewFavorites", js)
        self.assertIn("function favButton()", js)
        self.assertIn("function syncFavBadges()", js)
        # Sevimlilar sahifasida yuqori paneldagi yurak takrorlanmaydi
        self.assertIn("pageHead('Sevimlilar', '', {sub:", js)

    def test_categories_page_list_opens_the_shop_filtered(self):
        js = self.read("static/tgapp/shop.js")
        self.assertIn("function viewCategories", js)
        self.assertIn('class="catlist"', js)
        self.assertIn('class="catrow"', js)
        self.assertIn("cim-icb", js)                            # surat + ikonka birgalikda
        self.assertIn("chip-ic", js)                            # do'kon chipida ikonka
        self.assertIn("cat-(\\d+)", js)                         # botdan aniq kategoriyaga o'tish
        self.assertIn("show('shop');", js)
        # Kategoriya qatori rangi va nomi ikki qatorgacha (tor ekranda ham to'liq)
        self.assertIn('--cc:', js)
        css = self.read("static/tgapp/shop.css")
        self.assertIn("-webkit-line-clamp:2", css)

    def test_admin_display_settings_hide_card_and_pdp_parts(self):
        js = self.read("static/tgapp/shop.js")
        # Server qo'shimcha `display` maydoni beradi; kalit yozilmagan bo'lsa — ko'rinadi (eski xatti-harakat)
        for needle in ("function showIn", "function applyDisplay", "applyDisplay(d.display)",
                       "showIn('card', 'image')", "showIn('card', 'price')",
                       "showIn('card', 'old_price')", "showIn('card', 'labels')",
                       "showIn('card', 'highlights')", "showIn('card', 'unit')",
                       "showIn('pdp', 'image')", "showIn('pdp', 'price')",
                       "showIn('pdp', 'gallery')", "showIn('pdp', 'specs')", "showIn('pdp', 'note')",
                       "pdpGallery(pics, galleryMany)", "galleryMany = showIn('pdp', 'gallery')", "pc noimg"):
            self.assertIn(needle, js, needle)
        # Funksional qismlar (narx, nom, savat) o'chirilmaydi — faqat qo'shimcha ma'lumot qismlari
        self.assertIn("'<h1 class=\"pdp-name\">'", js)

    def test_shop_page_links_assets(self):
        html = self.read("templates/tgapp/shop.html")
        self.assertIn("/static/tgapp/shop.css?v=", html)
        self.assertIn("/static/tgapp/shop.js?v=", html)
