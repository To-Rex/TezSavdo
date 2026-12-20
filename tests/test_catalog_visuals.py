"""Katalog sahifasi: kategoriya ikonkalari (48 ta), kategoriya/brend rasmlari, minimalistik shablon va Mini App."""
import asyncio
import io
import re
import shutil
import subprocess
import tempfile
import unittest
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


def _png_bytes(w: int = 600, h: int = 400, rgba=(20, 120, 240, 180)) -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    for x in range(w // 4, 3 * w // 4):
        for y in range(h // 4, 3 * h // 4):
            img.putpixel((x, y), rgba)
    img.save(buf, format="PNG")
    return buf.getvalue()


class _MemStore:
    def __init__(self):
        self.objects: dict[str, bytes] = {}

    def put(self, key: str, data: bytes, content_type: str = "image/webp"):
        self.objects[key] = data

    def get(self, key: str):
        return self.objects.get(key)

    def delete(self, key: str):
        self.objects.pop(key, None)


class CategoryIconsAndBrandImagesTests(unittest.TestCase):
    def test_category_icon_catalog_has_rich_curated_options(self):
        from apps.product import category_images

        groups = category_images.icon_groups()
        self.assertGreaterEqual(len(groups), 6)
        svg_map = category_images.icon_svg_map()
        labels = category_images.icon_labels()
        self.assertGreaterEqual(len(svg_map), 48)
        self.assertEqual(set(svg_map.keys()), set(labels.keys()))
        # Har ikonka yaroqli SVG ichki elementlaridan iborat, script/on* yo'q
        for code, svg in svg_map.items():
            self.assertEqual(category_images.normalize_icon(code.upper()), code)
            self.assertEqual(category_images.icon_svg(code), svg)
            self.assertNotIn("<script", svg.lower())
            self.assertNotIn("onerror", svg.lower())
        self.assertIsNone(category_images.normalize_icon("unknown-icon"))
        self.assertIsNone(category_images.normalize_icon(""))
        self.assertIsNone(category_images.icon_svg("bad"))
        # Har bir ikonka uchun Telegram bot emojisi bor
        for code in svg_map:
            self.assertIn(code, category_images.ICON_EMOJI)
            self.assertTrue(category_images.icon_emoji(code))
        self.assertEqual(category_images.icon_emoji(None), "📂")

    def test_bot_commands_and_category_item_include_counts_and_icons(self):
        from apps.customer.mobile_routes import category_item
        from apps.customer_bot import ui

        self.assertEqual(ui.action_of("/kategoriyalar"), "categories")
        self.assertEqual(ui.action_of("/categories"), "categories")
        self.assertEqual(ui.app_url("https://m.test", 1, 5, "cat-9"), "https://m.test/tgapp/1?c=5&p=cat-9")
        cat = SimpleNamespace(id=9, name="Qahva", image_updated_at=None, color="#FDE2C4", icon="coffee", parent_id=1)
        ci = category_item(5, cat, "https://m.test", product_count=12)
        self.assertEqual(ci["product_count"], 12)
        self.assertEqual(ci["parent_id"], 1)
        self.assertEqual(ci["icon"], "coffee")
        self.assertTrue(ci["icon_svg"])

    def test_brand_images_process_preserves_transparency_and_fits_300(self):
        from PIL import Image
        from apps.product import brand_images

        raw = _png_bytes(900, 450)
        out = brand_images.process(raw)
        img = Image.open(io.BytesIO(out))
        self.assertEqual(img.format, "WEBP")
        self.assertEqual(img.size, (300, 150))
        self.assertEqual(img.mode, "RGBA")
        self.assertEqual(img.getpixel((5, 5))[3], 0)

    def test_brand_images_save_fetch_delete_lifecycle(self):
        from apps.product import brand_images

        store = _MemStore()
        brand = SimpleNamespace(id=42, name="Artel", image_updated_at=None)

        async def run():
            with patch.object(brand_images.IMG, "store", return_value=store):
                size = await brand_images.save(7, brand, _png_bytes(400, 400))
                self.assertGreater(size, 0)
                self.assertIsNotNone(brand.image_updated_at)
                url = brand_images.image_url(7, 42, brand.image_updated_at, "https://market.test")
                self.assertTrue(url.startswith("https://market.test/api/v1/mobile/companies/7/brands/42/image?v="))
                fetched = await brand_images.fetch(7, 42)
                self.assertEqual(fetched, store.objects["brands/7/42.webp"])
                removed = await brand_images.delete(7, brand)
                self.assertTrue(removed)
                self.assertIsNone(brand.image_updated_at)
                self.assertIsNone(await brand_images.fetch(7, 42))

        asyncio.run(run())

    def test_schema_and_runtime_columns_include_icon_and_brand_image(self):
        from apps.product.models import Brand, Category
        from config.tenancy import RUNTIME_COLUMNS

        self.assertIn("icon", Category.__table__.columns)
        self.assertIn("image_updated_at", Brand.__table__.columns)
        rt = {(t, c) for t, c, _ in RUNTIME_COLUMNS}
        self.assertIn(("product_categories", "icon"), rt)
        self.assertIn(("product_brands", "image_updated_at"), rt)

    def test_mobile_routes_expose_category_icon_and_brand_image_url(self):
        from apps.customer.mobile_routes import catalog_item, category_item
        from apps.customer.promo_pricing import Offer

        at = datetime(2026, 12, 12, 12, 0, 0)
        cat = SimpleNamespace(id=3, name="Ichimliklar", image_updated_at=None, color="#d6e4ff", icon="cup")
        ci = category_item(9, cat, "https://market.test")
        self.assertEqual(ci["icon"], "cup")
        self.assertTrue(ci["icon_svg"])
        self.assertEqual(ci["color"], "#D6E4FF")
        self.assertIsNone(ci["image_url"])

        prod = SimpleNamespace(
            id=11, external_id="P-11", name="Choy", unit="dona", is_weighted=False,
            category_id=3, brand_id=5, image_updated_at=None, labels=[],
            colors=None, color=None, color_code=None, image_colors=None, color_swatches=None,
            models=None, description=None, description_html=None,
        )
        item = catalog_item(
            9, prod, Offer(price=Decimal("12000")), [], {3: "Ichimliklar"}, "https://market.test",
            brand_names={5: "Ahmad Tea"},
            brand_image_urls={5: f"https://market.test/api/v1/mobile/companies/9/brands/5/image?v={int(at.timestamp())}"},
        )
        self.assertEqual(item["brand_name"], "Ahmad Tea")
        self.assertIn("/brands/5/image?v=", item["brand_image_url"])


class CatalogTemplateTests(unittest.TestCase):
    def _render_catalog(self, writable: bool = True, active_tab: str = "categories") -> str:
        from apps.product import category_images
        from apps.retail_admin import routes as admin_routes

        req = SimpleNamespace(url=SimpleNamespace(path="/retail-admin/catalog"), query_params={})
        cats = [
            SimpleNamespace(id=1, name="Meva-sabzavot", external_id="C1", code="01", parent_id=None,
                            color="#D9F2D0", icon="apple", image_updated_at=datetime(2026, 12, 12)),
            SimpleNamespace(id=2, name="Smartfonlar", external_id="C2", code="", parent_id=None,
                            color="#D6E4FF", icon="smartphone", image_updated_at=None),
        ]
        brands = [
            SimpleNamespace(id=10, name="Apple", external_id="B1", image_updated_at=datetime(2026, 12, 12)),
            SimpleNamespace(id=11, name="Artel", external_id="", image_updated_at=None),
        ]
        biz = admin_routes.business_context(None)
        ctx = dict(
            request=req,
            user=SimpleNamespace(full_name="Admin", username="admin", user_type=SimpleNamespace(value="ADMIN"), company_id=1),
            biz=biz,
            business_types=admin_routes.BUSINESS_TYPES,
            is_sa=False,
            writable=writable,
            can_delete_customers=True,
            mxik_writable=True,
            allowed={"catalog", "products"},
            access={"catalog": "write", "products": "write"},
            section_labels=dict(admin_routes.SECTIONS),
            role_label="Admin",
            msg=None,
            err=None,
            tenant=None,
            tenant_id=1,
            nav_tenants=[],
            company_menu="{}",
            aiq_on=False,
            categories=cats,
            all_categories=cats,
            brands=brands,
            q="",
            active_tab=active_tab,
            cat_counts={1: 14, 2: 5},
            brand_counts={10: 8, 11: 3},
            cat_names={1: "Meva-sabzavot", 2: "Smartfonlar"},
            cat_images={1: "/api/v1/mobile/companies/1/categories/1/image?v=1"},
            brand_images={10: "/api/v1/mobile/companies/1/brands/10/image?v=1"},
            cat_visual_count=2,
            brand_visual_count=1,
            preset_colors=category_images.PRESET_COLORS,
            icon_groups=category_images.icon_groups(),
            icon_svg_map=category_images.icon_svg_map(),
            icon_labels=category_images.icon_labels(),
            cat_sort="name",
            cat_dir="asc",
            brand_sort="name",
            brand_dir="asc",
            qs=lambda **kw: "&".join(f"{k}={v}" for k, v in kw.items()),
        )
        return admin_routes.templates.env.get_template("retail_admin/catalog.html").render(**ctx)

    def test_catalog_html_renders_icons_brand_images_and_valid_js(self):
        from apps.product import category_images

        html = self._render_catalog(writable=True)
        self.assertIn("/categories/1/image?v=1", html)
        self.assertIn("/brands/10/image?v=1", html)
        self.assertIn("#D9F2D0", html)
        self.assertIn("mxPickFile(document.getElementById('new-cat-file'))", html)
        self.assertIn("mxPickFile(document.getElementById('new-br-file'))", html)
        self.assertIn("mxPickFile(document.getElementById('edit-br-file'))", html)
        for icon_id in category_images.icon_svg_map():
            self.assertIn(f'data-icon="{icon_id}"', html)
        # Barcha inline JS sintaksisi Node bilan tekshiriladi
        if shutil.which("node"):
            scripts = re.findall(r"<script(?:\s[^>]*)?>([\s\S]*?)</script>", html)
            js_chunks = [s for s in scripts if s.strip() and not s.strip().startswith("{")]
            self.assertGreaterEqual(len(js_chunks), 2)
            with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as tf:
                tf.write("\n;\n".join(js_chunks))
                path = Path(tf.name)
            try:
                res = subprocess.run(["node", "--check", str(path)], capture_output=True, text=True)
                self.assertEqual(res.returncode, 0, res.stderr)
            finally:
                path.unlink(missing_ok=True)

    def test_readonly_view_still_has_tabs_and_respects_active_tab(self):
        html_cat = self._render_catalog(writable=False, active_tab="categories")
        self.assertIn("window.catSwitchTab", html_cat)
        self.assertNotIn('id="dlg-cat"', html_cat)
        self.assertIn('id="panel-categories"', html_cat)
        self.assertIn('id="panel-brands" role="tabpanel" aria-labelledby="tab-btn-brands"\n           data-panel="brands" hidden', html_cat)

        html_br = self._render_catalog(writable=True, active_tab="brands")
        self.assertIn('id="panel-categories" role="tabpanel" aria-labelledby="tab-btn-categories"\n           data-panel="categories" hidden', html_br)
        self.assertIn('id="tab-btn-brands"\n              class="cat-tab on"', html_br)
