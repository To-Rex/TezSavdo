"""Tovar tavsiflari: o'lcham, material, kafolat, model … (egasining talabi 2026-12-10).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \\
        uv run python -m unittest tests.test_product_specs -v

Qoidalar: hammasi IXTIYORIY (mavjud tovarlar/kassa/1C/MXManager o'zgarmaydi); 1C `PRODUCT` ham
nested `specs`, ham yassi kalitlarni qabul qiladi; kelmagan kalitga TEGILMAYDI; yaroqsiz qiymat
tovar yozilishini to'xtatmaydi (xato `errors[]` da). Excel va admin forma bir xil registrdan
(`apps/product/specs.py`) o'qiydi.
"""
import os
import unittest
import uuid
from decimal import Decimal
from unittest.mock import patch

from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


class SpecsUnitTests(unittest.TestCase):
    def test_normalize_numbers_bools_and_lists(self):
        from apps.product import specs

        out = specs.normalize({
            "height_mm": "12,5", "weight_g": 250, "warranty_months": "12",
            "has_warranty": "ha", "serial_required": "yo'q",
            "colors": "qizil, ko'k; yashil", "gender": "unisex",
            "attributes": "quvvat=220V; rang=oq", "color": "",
        })
        self.assertEqual(out["height_mm"], Decimal("12.50"))
        self.assertEqual(out["weight_g"], Decimal("250.00"))
        self.assertEqual(out["warranty_months"], 12)
        self.assertIs(out["has_warranty"], True)
        self.assertIs(out["serial_required"], False)
        self.assertEqual(out["colors"], ["qizil", "ko'k", "yashil"])
        self.assertEqual(out["attributes"], {"quvvat": "220V", "rang": "oq"})
        self.assertNotIn("color", out)                    # bo'sh matn — yozilmaydi

    def test_bad_values_are_reported_or_dropped(self):
        from apps.product import specs

        with self.assertRaises(ValueError):
            specs.normalize({"height_mm": "baland"})
        with self.assertRaises(ValueError):
            specs.normalize({"warranty_months": "-3"})
        with self.assertRaises(ValueError):
            specs.normalize({"gender": "robot"})          # faqat erkak/ayol/unisex
        # Excel/1C kabi yumshoq rejim — yaroqsiz qiymat tashlanadi, qolgani qoladi
        soft = specs.normalize({"height_mm": "baland", "color": "qizil"}, strict=False)
        self.assertEqual(soft, {"color": "qizil"})

    def test_display_hides_missing_and_zero_values(self):
        """Mini ilova PDP: yuklanmagan tavsiflar (va 1C/forma yuborgan `0`) ko'rsatilmaydi —
        «Kafolat muddati: 0 oy», «Bo'yi: 0 mm» kabi ma'nosiz qatorlar chiqmasin."""
        from types import SimpleNamespace

        from apps.product import specs

        missing = SimpleNamespace(has_warranty=False, warranty_months=0, warranty_terms="",
                                  height_mm=Decimal("0"), width_mm=None, weight_g=0,
                                  country_of_origin="", material="", color="")
        self.assertEqual(specs.for_display(missing), [])
        # summary (karta/chek) «Yo'q» belgisini avvalgidek ko'rsatadi, lekin 0 qiymatlarni emas
        self.assertFalse(any(value.startswith("0 ") or value == "0" for _, value in specs.summary(missing)))

        filled = SimpleNamespace(has_warranty=True, warranty_months=12, height_mm=Decimal("720"),
                                 country_of_origin="O'zbekiston", material="paxta")
        rows = specs.for_display(filled)
        keys = {row["key"] for row in rows}
        self.assertIn("has_warranty", keys)
        self.assertIn("warranty_months", keys)
        self.assertNotIn("width_mm", keys)                 # yuklanmagan
        values = {row["key"]: row["value"] for row in rows}
        self.assertEqual(values["warranty_months"], "12 oy")
        self.assertEqual(values["height_mm"], "72 sm")
        self.assertNotIn("0", values.values())

    def test_smart_unit_formatting_across_all_measurement_types(self):
        """O'lchov birliklari qulay shkala bo'yicha avtomatik o'zgaradi:
        mm/sm/m/km, mg/g/kg/t, ml/l/m³, oy/yil, kun/oy/yil — bazadagi qiymat o'zgarmaydi."""
        from types import SimpleNamespace

        from apps.product import specs

        # Uzunlik (mm → sm → m → km)
        self.assertEqual(specs.format_length_mm(Decimal("0.5")), "0,5 mm")
        self.assertEqual(specs.format_length_mm(Decimal("8")), "8 mm")
        self.assertEqual(specs.format_length_mm(Decimal("10")), "1 sm")
        self.assertEqual(specs.format_length_mm(Decimal("147")), "14,7 sm")
        self.assertEqual(specs.format_length_mm(Decimal("1000")), "1 m")
        self.assertEqual(specs.format_length_mm(Decimal("10000")), "10 m")
        self.assertEqual(specs.format_length_mm(Decimal("1500000")), "1,5 km")

        # Ko'p o'lchamli o'lchamlar (bo'yi × eni × chuqurligi)
        self.assertEqual(specs.format_dimensions_mm([Decimal("8"), Decimal("4")]), "8×4 mm")
        self.assertEqual(specs.format_dimensions_mm([Decimal("300"), Decimal("200")]), "30×20 sm")
        self.assertEqual(specs.format_dimensions_mm([Decimal("10000"), Decimal("5000")]), "10×5 m")
        self.assertEqual(
            specs.format_dimensions_mm([Decimal("12500"), Decimal("6500"), Decimal("2400")]),
            "12,5×6,5×2,4 m",
        )
        self.assertEqual(
            specs.format_dimensions_mm([Decimal("2500000"), Decimal("1000000")]),
            "2,5×1 km",
        )
        # Juda katta nisbat: kichik o'lcham 0 m ga aylanib ketmaydi
        self.assertEqual(
            specs.format_dimensions_mm([Decimal("10000"), Decimal("5")]),
            "10 m × 5 mm",
        )

        # Og'irlik (mg → g → kg → t)
        self.assertEqual(specs.format_weight_g(Decimal("0.5")), "500 mg")
        self.assertEqual(specs.format_weight_g(Decimal("500")), "500 g")
        self.assertEqual(specs.format_weight_g(Decimal("1000")), "1 kg")
        self.assertEqual(specs.format_weight_g(Decimal("2500")), "2,5 kg")
        self.assertEqual(specs.format_weight_g(Decimal("1500000")), "1,5 t")

        # Hajm (ml → l → m³)
        self.assertEqual(specs.format_volume_ml(Decimal("250")), "250 ml")
        self.assertEqual(specs.format_volume_ml(Decimal("1000")), "1 l")
        self.assertEqual(specs.format_volume_ml(Decimal("1500")), "1,5 l")
        self.assertEqual(specs.format_volume_ml(Decimal("2500000")), "2,5 m³")

        # Muddat (oy → yil) va saqlash muddati (kun → oy → yil)
        self.assertEqual(specs.format_months(6), "6 oy")
        self.assertEqual(specs.format_months(12), "12 oy")
        self.assertEqual(specs.format_months(18), "1 yil 6 oy")
        self.assertEqual(specs.format_months(24), "2 yil")
        self.assertEqual(specs.format_days(14), "14 kun")
        self.assertEqual(specs.format_days(30), "1 oy")
        self.assertEqual(specs.format_days(45), "45 kun")
        self.assertEqual(specs.format_days(180), "6 oy")
        self.assertEqual(specs.format_days(365), "1 yil")
        self.assertEqual(specs.format_days(545), "1 yil 6 oy")
        self.assertEqual(specs.format_days(730), "2 yil")

        # for_display va summary barcha birliklarda ishlaydi
        big = SimpleNamespace(
            height_mm=Decimal("10000"),
            width_mm=Decimal("5000"),
            depth_mm=Decimal("8"),
            diameter_mm=Decimal("250"),
            weight_g=Decimal("2500"),
            metal_weight_g=Decimal("0.85"),
            volume_ml=Decimal("1500"),
            has_warranty=True,
            warranty_months=24,
            service_life_months=60,
            storage_life_days=365,
            pieces_per_pack=12,
        )
        display = {row["key"]: row["value"] for row in specs.for_display(big)}
        self.assertEqual(display["height_mm"], "10 m")
        self.assertEqual(display["width_mm"], "5 m")
        self.assertEqual(display["depth_mm"], "8 mm")
        self.assertEqual(display["diameter_mm"], "25 sm")
        self.assertEqual(display["weight_g"], "2,5 kg")
        self.assertEqual(display["metal_weight_g"], "0,85 g")
        self.assertEqual(display["volume_ml"], "1,5 l")
        self.assertEqual(display["warranty_months"], "2 yil")
        self.assertEqual(display["service_life_months"], "5 yil")
        self.assertEqual(display["storage_life_days"], "1 yil")
        self.assertEqual(display["pieces_per_pack"], "12 dona")

        summary_map = dict(specs.summary(big))
        self.assertEqual(summary_map["Bo'yi"], "10 m")
        self.assertEqual(summary_map["Og'irligi"], "2,5 kg")
        self.assertEqual(summary_map["Hajmi"], "1,5 l")
        self.assertEqual(summary_map["Saqlash muddati"], "1 yil")

        # highlights: 10000×5000 mm -> 10×5 m (1000×500 sm emas!), 24 oy -> 2 yil kafolat, 2500 g -> 2,5 kg
        hl_prod = SimpleNamespace(
            has_warranty=True, warranty_months=24,
            height_mm=Decimal("10000"), width_mm=Decimal("5000"),
            weight_g=Decimal("2500"), volume_ml=Decimal("1500"),
        )
        self.assertEqual(specs.highlights(hl_prod, limit=4), ["2 yil kafolat", "10×5 m", "2,5 kg", "1,5 l"])
        # Diametr (bo'yi/eni bo'lmaganda)
        pipe = SimpleNamespace(diameter_mm=Decimal("250"), volume_ml=Decimal("2000000"))
        self.assertEqual(specs.highlights(pipe, limit=3), ["Ø 25 sm", "2 m³"])

    def test_custom_color_swatches(self):
        from apps.product import specs

        got = specs.clean_swatches({"Qizil": "#ff0000", "Yashil neon": "#39ff14", "Boshqa": "#000000"},
                                   ["Qizil", "Yashil neon"])
        self.assertEqual(got, {"Qizil": "#FF0000", "Yashil neon": "#39FF14"})    # faqat tovarda borlari
        self.assertEqual(specs.clean_swatches({"Qizil": "red"}, ["Qizil"]), {})  # HEX emas — tashlanadi
        self.assertIsNone(specs.read_swatches({"specs_present": "1"}))           # maydon yo'q — tegilmaydi
        self.assertEqual(specs.read_swatches({"spec_color_swatches": '{"A": "#123456"}'}), {"A": "#123456"})
        self.assertEqual(specs.read_swatches({"spec_color_swatches": "buzuq"}), {})
        self.assertEqual(specs.color_hex(["Qizil", "Yashil neon"], {"Yashil neon": "#39FF14"}),
                         {"Qizil": "#EF4444", "Yashil neon": "#39FF14"})       # palitra → custom

    def test_flatten_accepts_nested_and_flat_keys(self):
        from apps.product import specs

        flat = specs.flatten({"specs": {"height_mm": 10}, "width_mm": 20, "name": "Non"})
        self.assertEqual(flat, {"height_mm": 10, "width_mm": 20})
        self.assertFalse(specs.has_any({"name": "Non"}))
        self.assertTrue(specs.has_any({"specs": {}}))

    def test_every_field_has_a_column_and_no_dropped_name(self):
        from apps.product import specs
        from apps.product.models import Product
        from config.tenancy import RUNTIME_COLUMNS, RUNTIME_DROPS

        cols = set(Product.__table__.columns.keys())
        runtime = {c for t, c, _ in RUNTIME_COLUMNS if t == "products"}
        dropped = {c for t, c in RUNTIME_DROPS if t == "products"}
        for field in specs.FIELDS:
            self.assertIn(field.name, cols)
            self.assertIn(field.name, runtime)
            self.assertNotIn(field.name, dropped)
        # o'lchab ko'rilgan nom to'qnashuvi: `shelf_life_days` ilgari olib tashlangan
        self.assertNotIn("shelf_life_days", {f.name for f in specs.FIELDS})
        self.assertIn("storage_life_days", {f.name for f in specs.FIELDS})

    def test_form_fields_are_grouped(self):
        from apps.product import specs

        groups = specs.form_fields()
        self.assertEqual([g["key"] for g in groups], list(specs.GROUPS))
        # formada chizilmaydiganlari (`FORM_HIDDEN`) hisobga olinmaydi
        self.assertEqual(sum(len(g["fields"]) for g in groups), len(specs.FIELDS) - len(specs.FORM_HIDDEN))
        names = [f["name"] for g in groups for f in g["fields"]]
        self.assertEqual(len(names), len(set(names)))
        for hidden in specs.FORM_HIDDEN:
            self.assertNotIn(hidden, names)

    def test_admin_form_needs_the_present_flag(self):
        from apps.product import specs

        self.assertIsNone(specs.read_form({"spec_height_mm": "10"}))       # eski forma — tegilmaydi
        raw = specs.read_form({"specs_present": "1", "spec_height_mm": "10", "spec_has_warranty": "1"})
        self.assertEqual(raw, {"height_mm": "10", "has_warranty": "1"})


class SpecMarkupTests(unittest.TestCase):
    """Forma ko'rinishi: tayyor palitra + istalgan rang (color picker) + bir nechta rang."""

    def render(self) -> str:
        from jinja2 import Environment, FileSystemLoader

        from apps.product import specs

        env = Environment(loader=FileSystemLoader("templates"))
        tpl = env.from_string(
            '{% from "retail_admin/_product_specs.html" import spec_fields %}'
            "{{ spec_fields(groups, palette=palette) }}")
        return tpl.render(groups=specs.form_fields(), palette=specs.PALETTE)

    def test_palette_multi_colors_only(self):
        import re

        html = self.render()
        swatches = re.findall(r'data-spec-multi="([^"]+)"', html)
        self.assertGreaterEqual(len(swatches), 15)                 # tayyor palitra
        for name in ("Qizil", "Ko‘k", "Yashil", "Oq", "Qora"):
            self.assertIn(name, swatches)
        self.assertIn('name="spec_colors"', html)                   # bir nechta rang
        self.assertIn('name="spec_color_swatches"', html)           # yangi ranglarning HEX'i
        self.assertIn('data-spec-new', html)                        # «+ Yangi rang»
        self.assertIn('type="color"', html)                          # rang tanlagich
        self.assertIn('data-spec-newhex', html)
        self.assertIn('data-spec-newname', html)                    # yangi rang nomi
        self.assertIn('data-spec-picked', html)                     # tanlangan chiplar
        self.assertIn('name="specs_present" value="1"', html)      # eski formani himoya qiladi
        # bitta «Rangi» maydoni YO'Q (egasining talabi 2026-12-10)
        self.assertNotIn('name="spec_color"', html)
        self.assertNotIn('name="spec_color_code"', html)
        self.assertNotIn("data-spec-picker", html)
        # har maydon guruhlar bilan chizilgan
        self.assertEqual(html.count('class="spec-group"'), len(__import__("apps.product.specs", fromlist=["GROUPS"]).GROUPS))

    def test_single_color_stays_in_the_contract_but_not_in_the_form(self):
        """Ustunlar va 1C/Excel/API kontrakti qoladi — faqat admin formasida chizilmaydi."""
        from apps.product import specs

        self.assertIn("color", specs.BY_NAME)
        self.assertIn("color_code", specs.BY_NAME)
        self.assertIn("color", specs.COLUMNS)
        names = [f["name"] for g in specs.form_fields() for f in g["fields"]]
        self.assertNotIn("color", names)
        self.assertNotIn("color_code", names)
        self.assertIn("colors", names)
        # 1C hamon qabul qiladi (kelmagan kalitga tegilmaydi)
        self.assertEqual(specs.normalize({"color": "qizil", "colors": "qizil, ko‘k"}),
                         {"color": "qizil", "colors": ["qizil", "ko‘k"]})

    def test_products_page_wires_the_palette_and_the_json_fill(self):
        from pathlib import Path

        page = Path("templates/retail_admin/products.html").read_text("utf-8")
        self.assertIn('import spec_fields', page)
        self.assertIn("data-spec-multi", page)
        self.assertIn("specs.json", page)                         # tahrirlashda qiymatlarni to'ldirish
        # qator (partial) javobiga skript tushmasin — cheksiz ro'yxat qo'riqchisi
        self.assertIn("{% if not partial %}", page)


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class ProductSpecsDbTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.url = make_url(TEST_POSTGRES_URL).set(drivername="postgresql+asyncpg")
        self.env = patch.dict(os.environ, {"CONTROL_DATABASE_URL": self.url.render_as_string(hide_password=False),
                                           "PYTHON_DOTENV_DISABLED": "1"})
        self.env.start()
        self.addCleanup(self.env.stop)
        from config import tenancy
        self._default_tid = patch.object(tenancy, "DEFAULT_TENANT_ID", None)
        self._default_tid.start()
        self.addCleanup(self._default_tid.stop)
        import apps  # noqa: F401
        import app  # noqa: F401

        self.tenancy = tenancy
        self.admin = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.databases = []
        tenancy.rebind_control(await self.new_db("ctl"))
        await tenancy.ensure_control_schema()
        self.tid = (await tenancy.create_tenant("Tavsif Market", db_url=await self.new_db("tenant"))).id
        tenancy.set_current_tenant(self.tid)

    async def asyncTearDown(self):
        await self.tenancy.dispose_all()
        self.tenancy._tenant_cache.clear()
        self.tenancy._runtime_ensured.clear()
        async with self.admin.connect() as conn:
            for name in self.databases:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))
        await self.admin.dispose()

    async def new_db(self, tag):
        name = f"test_spec_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    async def product(self, ext):
        from apps.product.models import Product

        async with self.tenancy.tenant_session(self.tid) as s:
            return (await s.execute(select(Product).where(Product.external_id == ext))).scalar_one_or_none()

    async def test_1c_accepts_nested_and_flat_specs(self):
        from apps.product.models import Product
        from apps.sync.services import upsert_products

        async with self.tenancy.tenant_session(self.tid) as s:
            res = await upsert_products(s, [
                {"external_id": "P-1", "name": "Ko'ylak", "unit": "dona",
                 "specs": {"height_mm": 120, "width_mm": "80,5", "color": "qizil",
                           "has_warranty": True, "warranty_months": 12, "colors": "qizil, ko'k"}},
                {"external_id": "P-2", "name": "Telefon", "unit": "dona",
                 "weight_g": 180, "metal": "alyuminiy", "model": "X-1", "serial_required": "ha",
                 "attributes": {"quvvat": "20W"}},
            ])
            await s.commit()
            self.assertEqual(res.errors, [])
        one = await self.product("P-1")
        self.assertEqual((one.height_mm, one.width_mm, one.color, one.has_warranty, one.warranty_months),
                         (Decimal("120.00"), Decimal("80.50"), "qizil", True, 12))
        self.assertEqual(one.colors, ["qizil", "ko'k"])
        two = await self.product("P-2")
        self.assertEqual((two.weight_g, two.metal, two.model, two.serial_required),
                         (Decimal("180.00"), "alyuminiy", "X-1", True))
        self.assertEqual(two.attributes, {"quvvat": "20W"})

    async def test_absent_keys_are_not_touched(self):
        from apps.sync.services import upsert_products

        async with self.tenancy.tenant_session(self.tid) as s:
            await upsert_products(s, [{"external_id": "P-3", "name": "Sumka", "height_mm": 30,
                                       "color": "qora"}])
            await s.commit()
        async with self.tenancy.tenant_session(self.tid) as s:
            await upsert_products(s, [{"external_id": "P-3", "name": "Sumka", "width_mm": 40}])
            await s.commit()
        row = await self.product("P-3")
        self.assertEqual((row.height_mm, row.color, row.width_mm),
                         (Decimal("30.00"), "qora", Decimal("40.00")))

    async def test_a_bad_value_does_not_stop_the_product(self):
        from apps.sync.services import upsert_products

        async with self.tenancy.tenant_session(self.tid) as s:
            res = await upsert_products(s, [{"external_id": "P-4", "name": "Krem",
                                             "height_mm": "baland", "color": "oq"}])
            await s.commit()
        self.assertEqual(len(res.errors), 1)
        self.assertIn("baland", res.errors[0])
        row = await self.product("P-4")
        self.assertIsNotNone(row)                       # tovar baribir yozildi
        self.assertIsNone(row.height_mm)

    async def test_api_create_and_update_specs(self):
        from apps.product.routes import _apply_product_update
        from apps.product.schemas import ProductCreate, ProductUpdate
        from apps.product.models import Product
        from apps.user.models import User, UserType

        async with self.tenancy.tenant_session(self.tid) as s:
            user = User(username="admin", email="a@c.uz", password="x", user_type=UserType.ADMIN,
                        company_id=self.tid)
            s.add(user)
            await s.commit()
            data = ProductCreate(name="Shim", specs={"height_mm": 100, "material": "paxta",
                                                     "has_warranty": True, "warranty_months": 6})
            payload = data.model_dump()
            spec_values = payload.pop("specs")
            from apps.product import specs as product_specs
            product = Product(**payload)
            product_specs.apply(product, product_specs.normalize(spec_values))
            product.company_id = self.tid
            s.add(product)
            await s.commit()
            self.assertEqual((product.height_mm, product.material, product.has_warranty), (Decimal("100.00"), "paxta", True))

            await _apply_product_update(s, product, ProductUpdate(specs={"warranty_months": 24}), user)
            await s.commit()
            self.assertEqual((product.warranty_months, product.height_mm), (24, Decimal("100.00")))

            response = product.specs                       # javob uchun xossa
            self.assertEqual(response["warranty_months"], 24)
            self.assertEqual(response["height_mm"], 100.0)
            self.assertNotIn("width_mm", response)

    async def test_1c_accepts_descriptions_and_models(self):
        """1C `PRODUCT`: `description`, `description_html`, `models` (ixtiyoriy). Kalit kelmasa
        o'zgarmaydi; yaroqsiz model — errors[] ga yoziladi, tovar baribir saqlanadi."""
        from apps.product.models import Product
        from apps.sync.services import upsert_products

        async with self.tenancy.tenant_session(self.tid) as s:
            res = await upsert_products(s, [
                {"external_id": "M-2", "name": "Telefon", "description": "Qisqa",
                 "description_html": "<p><b>Katta</b></p><script>x</script>",
                 "models": [{"name": "128 GB", "colors": ["Qora"], "stock": 3,
                             "specs": {"height_mm": "147"}}]},
            ])
            await s.commit()
        self.assertEqual(len(res.errors), 0)
        row = await self.product("M-2")
        self.assertEqual(row.description, "Qisqa")
        self.assertNotIn("<script", row.description_html)
        self.assertEqual(row.models[0]["name"], "128 GB")
        self.assertEqual(row.models[0]["specs"].get("height_mm"), 147)

        # Kalitlar kelmasa — tegilmaydi
        async with self.tenancy.tenant_session(self.tid) as s:
            await upsert_products(s, [{"external_id": "M-2", "name": "Telefon 2"}])
            await s.commit()
        row = await self.product("M-2")
        self.assertEqual(row.name, "Telefon 2")
        self.assertEqual(row.description, "Qisqa")
        self.assertEqual(len(row.models), 1)

        # Yaroqsiz model — xato, tovar saqlanadi, eski model qoladi
        async with self.tenancy.tenant_session(self.tid) as s:
            res = await upsert_products(s, [{"external_id": "M-2", "name": "Telefon 3",
                                             "models": "buzuq"}])
            await s.commit()
        self.assertTrue(any("buzuq" in e or "JSON" in e for e in res.errors))
        row = await self.product("M-2")
        self.assertEqual(row.name, "Telefon 3")
        self.assertEqual(len(row.models), 1)

    async def test_admin_saves_descriptions_and_models(self):
        """Tovar tavsiflari (qisqa + HTML) va modellar admin formasidan saqlanadi; maydonsiz
        eski forma ularni o'chirmaydi; HTML tozalanadi."""
        import json

        from apps.retail_admin import routes
        from apps.user.models import User, UserType
        from starlette.requests import Request

        async with self.tenancy.tenant_session(self.tid) as s:
            user = User(username="mm", email="mm@c.uz", password="x", user_type=UserType.ADMIN,
                        company_id=self.tid)
            s.add(user)
            await s.commit()

        def body(parts_data: dict) -> tuple[bytes, str]:
            boundary = "----mxmodels"
            chunks = [f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
                      for k, v in parts_data.items()]
            chunks.append(f"--{boundary}--\r\n".encode())
            return b"".join(chunks), boundary

        def req(payload: bytes, boundary: str, path: str) -> Request:
            async def receive():
                return {"type": "http.request", "body": payload, "more_body": False}
            return Request({"type": "http", "http_version": "1.1", "method": "POST", "scheme": "https",
                            "server": ("market.test", 443), "client": ("127.0.0.1", 0), "root_path": "",
                            "path": path, "raw_path": path.encode(), "query_string": b"",
                            "headers": [(b"host", b"market.test"),
                                        (b"content-type", f"multipart/form-data; boundary={boundary}".encode())]},
                           receive)

        models = [{"name": "128 GB", "code": "128", "stock": 4, "colors": ["Qizil", "Ko‘k"],
                   "specs": {"height_mm": "147", "country_of_origin": "Xitoy"}}]
        payload, boundary = body({})
        async with self.tenancy.tenant_session(self.tid) as s:
            await routes.product_create(
                request=req(payload, boundary, "/retail-admin/products/create"),
                name="Telefon", external_id="M-1", unit="dona", vat_rate="0", cost_price="", barcode="",
                price="", category_id="", brand_id="", sku="", mxik_code="", package_code="", gtin="",
                is_marked="", is_weighted="", allow_negative="", allow_negative_present="",
                description="Qisqa tavsif", description_html="<p><b>Salom</b></p><script>x</script>",
                models_json=json.dumps(models), session=s, user=user)
        row = await self.product("M-1")
        self.assertEqual(row.description, "Qisqa tavsif")
        self.assertNotIn("<script", row.description_html)
        self.assertEqual(row.models[0]["name"], "128 GB")
        self.assertEqual(row.models[0]["colors"], ["Qizil", "Ko‘k"])
        self.assertEqual(row.models[0]["specs"].get("height_mm"), 147)

        # Maydonsiz eski forma (masalan MX Agent) tavsif/modellarni o'chirmaydi
        payload, boundary = body({})
        async with self.tenancy.tenant_session(self.tid) as s:
            await routes.product_update(
                row.id, request=req(payload, boundary, "/retail-admin/products/{}/update".format(row.id)),
                name="Telefon", unit="dona", vat_rate="0", cost_price="", min_stock="", min_stock_field="1",
                category_id="", brand_id="", sku="", mxik_code="", package_code="", gtin="", is_marked="",
                is_weighted="", is_active="1", allow_negative="", allow_negative_present="1", labels="",
                labels_field="0", specs="", session=s, user=user)
        row = await self.product("M-1")
        self.assertEqual(row.description, "Qisqa tavsif")
        self.assertEqual(len(row.models), 1)

        # Forma maydonlarni bilsa (desc_present / models_present) — bo'sh qiymat tozalaydi
        payload, boundary = body({})
        async with self.tenancy.tenant_session(self.tid) as s:
            await routes.product_update(
                row.id, request=req(payload, boundary, "/retail-admin/products/{}/update".format(row.id)),
                name="Telefon", unit="dona", vat_rate="0", cost_price="", min_stock="", min_stock_field="1",
                category_id="", brand_id="", sku="", mxik_code="", package_code="", gtin="", is_marked="",
                is_weighted="", is_active="1", allow_negative="", allow_negative_present="1", labels="",
                labels_field="0", specs="", description="", description_html="", desc_present="1",
                models_json="[]", models_present="1", session=s, user=user)
        row = await self.product("M-1")
        self.assertIsNone(row.description)
        self.assertIsNone(row.models)

    async def test_admin_create_and_update_accept_specs_json(self):
        """`specs` — JSON forma maydoni (MX Agent amali / panel maydonlarini bilmaydigan chaqiruvchi):
        tovar yaratishda ham, tahrirlashda ham qabul qilinadi; noto'g'ri JSON — xato, yozilmaydi."""
        import json

        from apps.retail_admin import routes
        from apps.user.models import User, UserType
        from starlette.requests import Request

        async with self.tenancy.tenant_session(self.tid) as s:
            user = User(username="ai", email="ai@c.uz", password="x", user_type=UserType.ADMIN,
                        company_id=self.tid)
            s.add(user)
            await s.commit()

        def body(parts_data: dict) -> tuple[bytes, str]:
            boundary = "----mxtest"
            chunks = [f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
                      for k, v in parts_data.items()]
            chunks.append(f"--{boundary}--\r\n".encode())
            return b"".join(chunks), boundary

        def make_request(payload: bytes, boundary: str, path: str) -> Request:
            async def receive():
                return {"type": "http.request", "body": payload, "more_body": False}

            return Request({"type": "http", "http_version": "1.1", "method": "POST", "scheme": "https",
                            "server": ("market.test", 443), "client": ("127.0.0.1", 0), "root_path": "",
                            "path": path, "raw_path": path.encode(), "query_string": b"",
                            "headers": [(b"host", b"market.test"),
                                        (b"content-type", f"multipart/form-data; boundary={boundary}".encode()),
                                        (b"content-length", str(len(payload)).encode())]}, receive)

        payload, boundary = body({})
        req = make_request(payload, boundary, "/retail-admin/products/create")
        async with self.tenancy.tenant_session(self.tid) as s:
            resp = await routes.product_create(
                request=req, name="Shim", external_id="J-1", unit="dona", vat_rate="0", cost_price="",
                barcode="", price="", category_id="", brand_id="", sku="", mxik_code="", package_code="",
                gtin="", is_marked="", is_weighted="", allow_negative="", allow_negative_present="",
                specs=json.dumps({"height_mm": 120, "warranty_months": 6, "has_warranty": True,
                                  "country_of_origin": "O'zbekiston"}), session=s, user=user)
        self.assertEqual(resp.status_code, 303)
        row = await self.product("J-1")
        self.assertEqual((row.height_mm, row.warranty_months, row.has_warranty, row.country_of_origin),
                         (Decimal("120.00"), 6, True, "O'zbekiston"))

        payload, boundary = body({})
        req = make_request(payload, boundary, f"/retail-admin/products/{row.id}/update")
        async with self.tenancy.tenant_session(self.tid) as s:
            resp = await routes.product_update(
                row.id, request=req, name="Shim", unit="dona", vat_rate="0", cost_price="", min_stock="",
                min_stock_field="1", category_id="", brand_id="", sku="", mxik_code="", package_code="",
                gtin="", is_marked="", is_weighted="", is_active="1", allow_negative="",
                allow_negative_present="1", labels="", labels_field="0",
                specs='{"warranty_months": 24}', session=s, user=user)
        self.assertEqual(resp.status_code, 303)
        row = await self.product("J-1")
        self.assertEqual((row.warranty_months, row.height_mm), (24, Decimal("120.00")))   # faqat yuborilgani o'zgardi

        payload, boundary = body({})
        req = make_request(payload, boundary, f"/retail-admin/products/{row.id}/update")
        async with self.tenancy.tenant_session(self.tid) as s:
            resp = await routes.product_update(
                row.id, request=req, name="Shim", unit="dona", vat_rate="0", cost_price="", min_stock="",
                min_stock_field="1", category_id="", brand_id="", sku="", mxik_code="", package_code="",
                gtin="", is_marked="", is_weighted="", is_active="1", allow_negative="",
                allow_negative_present="1", labels="", labels_field="0", specs="{buzuq", session=s, user=user)
        self.assertIn("err=", resp.headers["location"])
        self.assertEqual((await self.product("J-1")).warranty_months, 24)                 # tegilmadi

    async def test_excel_row_applies_specs(self):
        from apps.retail_admin.product_import import _apply_product

        async with self.tenancy.tenant_session(self.tid) as s:
            action, name = await _apply_product(s, self.tid, {
                "name": "Kurtka", "external_id": "P-5", "height_mm": "70", "width_mm": "50",
                "color": "yashil", "has_warranty": "ha", "warranty_months": "18",
                "care_instructions": "30° da yuving"})
            await s.commit()
        self.assertEqual((action, name), ("created", "Kurtka"))
        row = await self.product("P-5")
        self.assertEqual((row.height_mm, row.width_mm, row.color, row.has_warranty, row.warranty_months),
                         (Decimal("70.00"), Decimal("50.00"), "yashil", True, 18))
        self.assertEqual(row.care_instructions, "30° da yuving")
