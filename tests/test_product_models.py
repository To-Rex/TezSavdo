"""Tovar modellari va tavsiflari: normalizatsiya, HTML tozalash (2026-12-12).

`apps/product/models_data.py` — bitta tovarning bir nechta modeli (ranglar, suratlar,
stock, tavsif, specs). HTML tavsif faqat xavfsiz teglar bilan saqlanadi — mini ilova
uni `innerHTML` bilan chiqaradi.
"""
import unittest

from apps.product import models_data


class SanitizeHtmlTests(unittest.TestCase):
    def test_safe_tags_and_links(self):
        html = models_data.sanitize_html(
            '<p>Salom <b>dunyo</b><br><a href="https://example.com" onclick="x()">havola</a></p>'
            '<script>alert(1)</script><img src=x onerror=alert(2)>')
        self.assertIn('<p>Salom <b>dunyo</b><br>', html)
        self.assertIn('href="https://example.com"', html)
        self.assertIn('rel="noopener noreferrer"', html)
        self.assertNotIn('onclick', html)
        self.assertNotIn('<script', html)
        self.assertNotIn('<img', html)
        self.assertIn('alert(1)', html)          # matn qoladi, teg emas (xavfsiz)

    def test_unsafe_link_is_dropped(self):
        html = models_data.sanitize_html('<a href="javascript:alert(1)">x</a>')
        self.assertNotIn('href=', html)
        self.assertIn('x', html)

    def test_unbalanced_tags_are_closed(self):
        html = models_data.sanitize_html('<ul><li>bir<li>ikki</ul>')
        self.assertTrue(html.startswith('<ul><li>bir'))
        self.assertTrue(html.endswith('</ul>'))
        self.assertEqual(html.count('<li>'), html.count('</li>'))


class NormalizeModelsTests(unittest.TestCase):
    def test_normalizes_and_deduplicates(self):
        models = models_data.normalize_models([
            {"name": "128 GB", "code": "128", "colors": "Qizil, Ko‘k, Qizil", "stock": "4",
             "specs": {"height_mm": "147", "country_of_origin": "Xitoy", "not_a_field": "x"}},
            {"name": "256 GB", "code": "128", "colors": ["Qora"], "description_html": "<p><b>Katta</b></p>"},
            {"name": ""},                       # nom yo'q — tashlanadi
            {"name": "128 GB"},                 # takror kod — -2 qo'shiladi
        ])
        self.assertEqual([m["code"] for m in models], ["128", "128-2", "128-gb"])
        self.assertEqual(models[0]["colors"], ["Qizil", "Ko‘k"])
        self.assertEqual(models[0]["stock"], 4)
        self.assertEqual(models[0]["specs"].get("height_mm"), 147)
        self.assertEqual(models[0]["specs"].get("country_of_origin"), "Xitoy")
        self.assertNotIn("not_a_field", models[0]["specs"])
        self.assertEqual(models[1]["description_html"], "<p><b>Katta</b></p>")

    def test_bad_json_and_too_many(self):
        with self.assertRaises(ValueError):
            models_data.normalize_models("{buzuq")
        with self.assertRaises(ValueError):
            models_data.normalize_models([{"name": "x"}] * (models_data.MAX_MODELS + 1))

    def test_empty(self):
        self.assertEqual(models_data.normalize_models(None), [])
        self.assertEqual(models_data.normalize_models("[]"), [])


class NewImageTokenTests(unittest.TestCase):
    """Yangi tovarda model rasmlari hali bazada yo'q: admin formasi `new:<token>` bilan bog'laydi,
    server saqlashda haqiqiy galereya id'siga almashtiradi (2026-12-12)."""

    def test_tokens_are_accepted_only_for_the_admin_form(self):
        from apps.product import models_data

        raw = '[{"name": "A", "image_ids": ["new:n1", 3, "x", "new:0"]}]'
        admin = models_data.normalize_models(raw, allow_tokens=True)
        self.assertEqual(admin[0]["image_ids"], ["new:n1", 3, "new:0"])
        # 1C/API — token qabul qilinmaydi (faqat haqiqiy id)
        other = models_data.normalize_models(raw)
        self.assertEqual(other[0]["image_ids"], [3])

    def test_resolve_tokens_to_real_ids(self):
        from apps.product import models_data

        out = models_data.resolve_image_tokens(
            [{"name": "A", "image_ids": ["new:0", 5, "new:1"]}], {0: 40, 1: 41})
        self.assertEqual(out[0]["image_ids"], [40, 5, 41])

    def test_failed_upload_token_is_dropped(self):
        from apps.product import models_data

        out = models_data.resolve_image_tokens([{"name": "A", "image_ids": ["new:2", "new:0"]}], {0: 7})
        self.assertEqual(out[0]["image_ids"], [7])

    def test_resolve_keeps_the_model_fields(self):
        from apps.product import models_data

        out = models_data.resolve_image_tokens(
            [{"code": "q", "name": "Qizil", "colors": ["Qizil"], "description": "izoh",
              "specs": {"height_mm": "10"}, "image_ids": ["new:0"]}], {0: 0})[0]
        self.assertEqual((out["name"], out["colors"], out["description"], out["specs"]["height_mm"], out["image_ids"]),
                         ("Qizil", ["Qizil"], "izoh", "10", [0]))


class ImageBindingTests(unittest.TestCase):
    """Model `image_ids` — JSONB ichida, referens yo'q: galereya o'zgarganda qo'lda tozalanadi."""

    def test_reconcile_keeps_only_real_images(self):
        from apps.product.models_data import reconcile_image_ids

        models = [{"name": "A", "image_ids": [7, 999, 0]}, {"name": "B", "image_ids": ["8", "x"]}]
        clean = reconcile_image_ids(models, [0, 7, 8])
        self.assertEqual(clean[0]["image_ids"], [7, 0])
        self.assertEqual(clean[1]["image_ids"], [8])
        self.assertEqual(models[0]["image_ids"], [7, 999, 0])          # asl ro'yxat o'zgarmaydi

    def test_reconcile_duplicates_and_empty(self):
        from apps.product.models_data import reconcile_image_ids

        self.assertEqual(reconcile_image_ids([{"image_ids": [5, 5, 5]}], [5])[0]["image_ids"], [5])
        self.assertEqual(reconcile_image_ids([{"image_ids": []}], [5, 6])[0]["image_ids"], [])
        self.assertEqual(reconcile_image_ids(None, [1]), [])

    def test_remap_main_moves_the_promoted_and_demoted_image(self):
        from apps.product.models_data import remap_main

        models = [{"name": "A", "image_ids": [0]}, {"name": "B", "image_ids": [12, 0]}]
        out = remap_main(models, 12, 34)
        self.assertEqual(out[0]["image_ids"], [34])                    # eski asosiy yangi galereya qatoriga
        self.assertEqual(out[1]["image_ids"], [0, 34])                 # ko'tarilgan rasm — asosiy (0)
        # eski asosiy saqlanmasa — shunchaki tushib qoladi
        self.assertEqual(remap_main([{"image_ids": [0, 12]}], 12, None)[0]["image_ids"], [0])

    def test_model_selection_and_descriptions_survive_reconcile(self):
        from apps.product.models_data import reconcile_image_ids

        models = [{"code": "q", "name": "Qizil", "colors": ["Qizil"], "description": "izoh",
                   "description_html": "<p>x</p>", "specs": {"height_mm": "10"}, "image_ids": [3]}]
        out = reconcile_image_ids(models, [3])[0]
        self.assertEqual((out["name"], out["colors"], out["description"], out["specs"]["height_mm"]),
                         ("Qizil", ["Qizil"], "izoh", "10"))
        self.assertEqual(out["description_html"], "<p>x</p>")


class AdminMarkupTests(unittest.TestCase):
    def test_product_dialog_has_models_and_descriptions(self):
        from pathlib import Path
        page = Path("templates/retail_admin/products.html").read_text("utf-8")
        for needle in ('name="description"', 'name="description_html"', 'name="desc_present"',
                       'name="models_json"', 'name="models_present"', 'mxModelsAdd', 'mxModelsLoad',
                       '.mx-model', 'mx-models'):
            self.assertIn(needle, page, needle)
        self.assertEqual(page.count('<input type="hidden" name="models_json">'), 2)      # yangi + tahrirlash
        self.assertEqual(page.count('<textarea name="description_html"'), 2)

    def test_model_card_binds_colors_and_images_from_the_gallery(self):
        """Model kartasida rang chiplari/palitra va «Rasmlar» tanlagichi (galereyadan)."""
        from pathlib import Path
        page = Path("templates/retail_admin/products.html").read_text("utf-8")
        for needle in ('mx-pal', 'mx-chip', 'data-chips', 'mx-color-list', 'mx-imgs', 'mx-img-tick',
                       'mxModelsSetImages', 'image_ids', "data-k=\"colors\"", #21446
                       "Rasm belgilanmasa — <b>barcha rasmlar</b>"):
            self.assertIn(needle, page, needle)
        self.assertIn('j.items || [], j.colors || {}', page)     # images.json → model tanlagichi
        self.assertEqual(page.count('class="mx-imgs"'), 1)       # bitta shablon (kartalar JS bilan yasaladi)
        # Rasmlar bo'limi: model kartasi surat qo'shilishi bilan jonli yangilanadi
        self.assertIn('data-add-imgs', page)
        self.assertIn('Rasmlar hali yo‘q', page)
        self.assertIn('mxModelsSetImages(this.form, this.modelImages())', page)
        self.assertIn('new:', page)
        # Bo'limlar navigatsiyasi va tartib: Modellar rasmlardan keyin, xususiyatlardan oldin
        self.assertIn('pf-nav', page)
        self.assertIn('data-pf-go="pf-models-new"', page)
        self.assertLess(page.index('id="pf-models-new"'), page.index('id="pf-specs-new"'))
        self.assertLess(page.index("image_picker('new'"), page.index('id="pf-models-new"'))
        self.assertIn('darhol', page)
        self.assertIn('pf-step', page)
        # Base dialog qoidalari kartani buzmasin: display/min-height qayta yozilgan, rasm sudralmaydi
        self.assertIn('.mx-models .mx-imgs .mx-img{display:block', page)
        self.assertIn('.mx-models .mx-colors input.mx-cinput{width:auto!important', page)
        self.assertIn('draggable="false"', page)

    def test_model_card_binds_images_to_individual_colors(self):
        """Har model ichidagi ranglarga alohida surat biriktirish va bevosita yuklash imkoniyati."""
        from pathlib import Path
        page = Path("templates/retail_admin/products.html").read_text("utf-8")
        for needle in ('color_images', 'data-cimgs', 'data-cimgs-box', 'data-upload-mcolor',
                       'data-toggle-cimg', 'pickForColor', 'pfActivate', 'data-pf-more'):
            self.assertIn(needle, page, needle)


class ModelColorImagesTests(unittest.TestCase):
    """Model ichidagi ranglarga alohida surat biriktirish (`color_images`): token yechish, tozalash va remap."""

    def test_normalize_resolve_reconcile_and_remap_color_images(self):
        raw = [{
            "name": "256 GB",
            "colors": ["Qora"],
            "color_images": {"qora": ["new:0", 7], "Oq": ["new:1", "x"]},
            "image_ids": ["new:0", 7, "new:1"],
        }]
        admin = models_data.normalize_models(raw, allow_tokens=True)
        self.assertEqual(admin[0]["colors"], ["Qora", "Oq"])
        self.assertEqual(admin[0]["color_images"], {"Qora": ["new:0", 7], "Oq": ["new:1"]})
        # API/1C yo'lida vaqtinchalik tokenlar rad etiladi
        api = models_data.normalize_models(raw, allow_tokens=False)
        self.assertEqual(api[0]["color_images"], {"Qora": [7]})

        resolved = models_data.resolve_image_tokens(admin, {0: 0, 1: 12})
        self.assertEqual(resolved[0]["color_images"], {"Qora": [0, 7], "Oq": [12]})

        remapped = models_data.remap_main(resolved, 12, 55)
        self.assertEqual(remapped[0]["color_images"], {"Qora": [55, 7], "Oq": [0]})

        cleaned = models_data.reconcile_image_ids(remapped, [0, 55])
        self.assertEqual(cleaned[0]["color_images"], {"Qora": [55], "Oq": [0]})

    def test_all_colors_includes_model_colors(self):
        from types import SimpleNamespace
        p = SimpleNamespace(colors=["Oq"], models=[{"colors": ["Oq", "Yashil neon"]}])
        self.assertEqual(models_data.all_colors(p), ["Oq", "Yashil neon"])
