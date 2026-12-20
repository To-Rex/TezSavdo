"""Tovar dialogi: rasmlar va ularning rangga bog'lanishi (egasining talabi 2026-12-10).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \\
        uv run python -m unittest discover -s tests -p 'test_product_image_colors.py' -v

Qoidalar: yangi fayllar avvalgi galereya konveyeridan o'tadi (`gallery.add`); ranglar `products.image_colors`
ga yoziladi (`{"0": [...], "<image_id>": [...]}`); bitta faylning xatosi qolganlarini to'xtatmaydi; asosiy rasm
almashsa / olib tashlansa ranglar rasm bilan birga ko'chadi (boshqa rasmga «yopishib» qolmaydi); eski forma
(rasm maydonlarini bilmaydigan) hech narsani o'zgartirmaydi.
"""
import io
import json
import os
import unittest
import uuid
from unittest.mock import patch

from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from starlette.requests import Request

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


def png(width: int, height: int, color=(200, 30, 30)) -> bytes:
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color).save(buf, "PNG")
    return buf.getvalue()


A, B, C = png(800, 600), png(640, 640, (10, 120, 200)), png(500, 900, (20, 160, 60))
A_SIZE, B_SIZE, C_SIZE = (800, 600), (640, 640), (500, 900)


def size_of(data: bytes) -> tuple[int, int]:
    from PIL import Image
    return Image.open(io.BytesIO(data)).size


class Upload:
    def __init__(self, data: bytes, filename="photo.png"):
        self._data, self.filename = data, filename

    async def read(self, n: int = -1) -> bytes:
        return self._data if n < 0 else self._data[:n]


def request(path: str) -> Request:
    return Request({"type": "http", "http_version": "1.1", "method": "POST", "scheme": "https",
                    "server": ("market.test", 443), "client": ("127.0.0.1", 0), "root_path": "",
                    "path": path, "raw_path": path.encode(), "query_string": b"", "headers": [(b"host", b"market.test")]})


class DialogUnitTests(unittest.TestCase):
    def test_form_parsing(self):
        from apps.retail_admin import product_dialog as d

        form = {"img_color_0": "Qizil, Ko‘k, qizil", "img_color_7": "", "remove_images": "0, 7, x, 7"}
        self.assertEqual(d._colors(form, "img_color_0"), ["Qizil", "Ko‘k"])     # takror — bir marta
        self.assertEqual(d._colors(form, "img_color_7"), [])
        self.assertEqual(d._ids(form, "remove_images"), [0, 7])
        self.assertTrue(d._has_choice({"newimg_color_0": "Oq"}))
        self.assertTrue(d._has_choice({"main_image": "id:3"}))
        self.assertTrue(d._has_choice({"remove_images": "7"}))
        self.assertFalse(d._has_choice({"name": "Non"}))                       # eski forma — tegilmaydi

    def test_palette_is_one_source(self):
        from apps.product import specs

        names = specs.palette_names()
        self.assertGreaterEqual(len(names), 15)
        self.assertEqual(len(names), len(set(names)))                          # takror nom yo'q
        for name in ("Qizil", "Ko‘k", "Yashil", "Oq", "Qora"):
            self.assertIn(name, names)
        self.assertTrue(all(hex_.startswith("#") and len(hex_) == 7 for hex_ in specs.PALETTE_HEX.values()))
        self.assertEqual(specs.PALETTE_HEX["Qizil"], "#EF4444")


class DialogMarkupTests(unittest.TestCase):
    """Shablon: rasm bo'limi, rang palitrasi va forma maydonlari — JS bilan kelishilgan nomlar."""

    def page(self) -> str:
        from pathlib import Path
        return Path("templates/retail_admin/products.html").read_text("utf-8")

    def macro(self) -> str:
        from pathlib import Path
        return Path("templates/retail_admin/_product_images.html").read_text("utf-8")

    def test_image_section_markup(self):
        macro = self.macro()
        self.assertIn('data-pf-sec="{{ mode }}"', macro)
        self.assertIn('name="image_files"', macro)                 # fayllar shu nom bilan ketadi
        self.assertIn('data-pf-files', macro)
        self.assertIn('data-pf-shots', macro)
        self.assertIn('data-pf-max', macro)
        self.assertIn('multiple', macro)
        self.assertIn('accept="image/*"', macro)
        self.assertIn('Rasmlar', macro)
        self.assertIn('data-pf-colors', macro)                      # «Ranglar bo‘yicha» qatorlari
        self.assertIn('data-pf-colorlist', macro)

    def test_dialogs_are_multipart_and_have_the_section(self):
        page = self.page()
        self.assertGreaterEqual(page.count('enctype="multipart/form-data"'), 2)
        self.assertEqual(page.count("image_picker('new'"), 1)
        self.assertEqual(page.count("image_picker('edit'"), 1)
        self.assertIn("dlg-xl pf-dialog", page)
        self.assertIn("pf-grid", page)

    def test_js_writes_the_expected_fields(self):
        page = self.page()
        self.assertIn("window.PF_PALETTE", page)
        for token in ("img_color_", "newimg_color_", "remove_images", "main_image", "data-pf-hidden",
                      "data-addcolor", "data-unbind", "data-spec-swatches", "spec-colors-changed"):
            self.assertIn(token, page)
        self.assertIn("window.pfImages", page)
        self.assertIn("images.json", page)                          # tahrirlashda mavjud rasmlar
        # `openDlg`/`openEditDlg` base.html da KONTENTDAN KEYIN e'lon qilinadi — wrapper DOM tayyor
        # bo'lganda o'rnatilishi shart, aks holda mavjud rasmlar/tavsiflar umuman yuklanmaydi.
        self.assertIn("function installHooks()", page)
        self.assertIn("function installEditHook()", page)
        self.assertIn("document.addEventListener('DOMContentLoaded', installHooks)", page)
        self.assertIn("document.addEventListener('DOMContentLoaded', installEditHook)", page)
        # partial javobga skript tushmasin — cheksiz ro'yxat qo'riqchisi
        self.assertIn("{% if not partial %}", page)

    def test_specs_get_the_shared_palette(self):
        from jinja2 import Environment, FileSystemLoader
        from apps.product import specs

        env = Environment(loader=FileSystemLoader("templates"))
        tpl = env.from_string('{% from "retail_admin/_product_specs.html" import spec_fields %}'
                              "{{ spec_fields(groups, palette=palette) }}")
        html = tpl.render(groups=specs.form_fields(), palette=specs.PALETTE)
        self.assertIn('data-spec-multi="Qizil"', html)
        self.assertIn('data-spec-multi="Kumush"', html)
        self.assertIn('name="spec_colors"', html)
        self.assertNotIn('name="spec_color"', html)            # bitta «Rangi» yo'q — faqat «Ranglar»
        self.assertIn('name="specs_present" value="1"', html)

    def test_image_tools_markup(self):
        page = self.page()
        for token in ('data-act="replace"', 'data-act="remove"', "Almashtirish", "O‘chirish",
                      "data-pf-web-q", "data-pf-web-go", "data-pf-web-grid", "Internetdan qidirish",
                      "/products/image-search", "/products/image-preview"):
            self.assertIn(token, page)
        macro = self.macro()
        self.assertIn("data-pf-web-q", macro)
        self.assertIn("Internetdan qidirish", macro)
        self.assertIn('class="pf-src"', macro)

    def test_router_wires_the_dialog_endpoints(self):
        """Dekorator funksiyadan uzilib qolmasin: POST /update va GET /images.json — o'z funksiyalarida."""
        from apps.retail_admin import routes

        found = {}
        for route in routes.router.routes:
            if getattr(route, "endpoint", None) in (routes.product_update, routes.product_images_json,
                                                    routes.product_create):
                found[route.endpoint.__name__] = (route.path, sorted(route.methods))

        self.assertEqual(found["product_update"], ("/retail-admin/products/{product_id}/update", ["POST"]))
        self.assertEqual(found["product_images_json"],
                         ("/retail-admin/products/{product_id}/images.json", ["GET"]))
        self.assertEqual(found["product_create"], ("/retail-admin/products/create", ["POST"]))

    def test_router_wires_image_search_and_preview(self):
        from apps.retail_admin import routes

        found = {}
        for route in routes.router.routes:
            ep = getattr(route, "endpoint", None)
            if ep in (routes.product_image_search, routes.product_image_preview):
                found[ep.__name__] = (route.path, sorted(route.methods))
        self.assertEqual(found["product_image_search"], ("/retail-admin/products/image-search", ["GET"]))
        self.assertEqual(found["product_image_preview"], ("/retail-admin/products/image-preview", ["GET"]))
        # `/products/{product_id}` dan OLDIN turishi shart — aks holda "image-search" unga tushib 422 bo'ladi
        order = {getattr(r, "endpoint", None).__name__: i for i, r in enumerate(routes.router.routes)}
        self.assertLess(order["product_image_search"], order["product_detail"])
        self.assertLess(order["product_image_preview"], order["product_detail"])

    def test_routes_accept_uploads(self):
        from pathlib import Path
        routes = Path("apps/retail_admin/product_pages.py").read_text("utf-8")
        # Fayllar `request.form()` dan o'qiladi — `UploadFile` parametri YO'Q (u bo'lsa MX Agent amallar
        # katalogi tovar yaratish/tahrirlashni «fayl yuklaydigan» deb tashlab ketardi, `actions.catalog`).
        self.assertNotIn("image_files: list[UploadFile]", routes)
        self.assertIn('if key == "image_files"', routes)
        self.assertGreaterEqual(routes.count("product_dialog.save("), 2)
        self.assertIn('"/products/{product_id}/images.json"', routes)


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class ProductImageColorsDbTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.url = make_url(TEST_POSTGRES_URL).set(drivername="postgresql+asyncpg")
        self.env = patch.dict(os.environ, {"CONTROL_DATABASE_URL": self.url.render_as_string(hide_password=False),
                                           "PYTHON_DOTENV_DISABLED": "1",
                                           "PUBLIC_BASE_URL": "https://market.test"})
        self.env.start()
        self.addCleanup(self.env.stop)
        from config import tenancy
        self._default_tid = patch.object(tenancy, "DEFAULT_TENANT_ID", None)
        self._default_tid.start()
        self.addCleanup(self._default_tid.stop)
        import apps  # noqa: F401
        import app  # noqa: F401
        from apps.product import images

        self.tenancy = tenancy
        self.images = images
        self.store = images.MemoryImageStore()
        images.use_store(self.store)
        self.addCleanup(images.use_store, None)
        self.admin = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.databases: list[str] = []
        tenancy.rebind_control(await self.new_db("ctl"))
        await tenancy.ensure_control_schema()
        self.tid = (await tenancy.create_tenant("Rang Market", db_url=await self.new_db("tenant"))).id
        tenancy.set_current_tenant(self.tid)
        from apps.product.models import Product
        from apps.user.models import User, UserType

        async with tenancy.tenant_session(self.tid) as s:
            product = Product(name="Ko'ylak", external_id="K-1", company_id=self.tid)
            s.add(product)
            self.user = User(username="admin", email="a@c.uz", password="x", user_type=UserType.ADMIN,
                             company_id=self.tid)
            s.add(self.user)
            await s.commit()
            self.pid = product.id
            self.uid = self.user.id

    async def asyncTearDown(self):
        await self.tenancy.dispose_all()
        self.tenancy._tenant_cache.clear()
        self.tenancy._runtime_ensured.clear()
        async with self.admin.connect() as conn:
            for name in self.databases:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await self.admin.dispose()

    async def new_db(self, tag: str) -> str:
        name = f"test_pic_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    # ---------- yordamchilar ----------
    async def product(self):
        from apps.product.models import Product
        async with self.tenancy.tenant_session(self.tid) as s:
            return await s.get(Product, self.pid)

    async def gallery_state(self):
        from apps.product import gallery
        from apps.product.models import Product
        async with self.tenancy.tenant_session(self.tid) as s:
            return await gallery.state(s, self.tid, await s.get(Product, self.pid))

    async def gallery_state_for(self, pid):
        from apps.product import gallery
        from apps.product.models import Product
        async with self.tenancy.tenant_session(self.tid) as s:
            return await gallery.state(s, self.tid, await s.get(Product, pid))

    async def save(self, files, form):
        from apps.product.models import Product
        from apps.retail_admin import product_dialog

        async with self.tenancy.tenant_session(self.tid) as s:
            product = await s.get(Product, self.pid)
            result = await product_dialog.save(s, self.tid, product, files, form, by="admin")
            await s.commit()
            return result

    def mp_request(self, path, fields, files):
        boundary = "----mxtest"
        parts = []
        for key, value in fields.items():
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode())
        for name, filename, data in files:
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'
                         f'Content-Type: image/png\r\n\r\n'.encode() + data + b"\r\n")
        parts.append(f'--{boundary}--\r\n'.encode())
        body = b"".join(parts)

        async def receive():
            return {"type": "http.request", "body": body, "more_body": False}

        return Request({"type": "http", "http_version": "1.1", "method": "POST", "scheme": "https",
                        "server": ("market.test", 443), "client": ("127.0.0.1", 0), "root_path": "",
                        "path": path, "raw_path": path.encode(), "query_string": b"", "headers": [
                            (b"host", b"market.test"),
                            (b"content-type", f"multipart/form-data; boundary={boundary}".encode()),
                            (b"content-length", str(len(body)).encode())]}, receive)

    def main_size(self):
        return size_of(self.store.objects[f"products/{self.tid}/{self.pid}/large.webp"])

    def extra_sizes(self, state):
        return [size_of(self.store.objects[f"products/{self.tid}/{self.pid}/g/{it['id']}/large.webp"])
                for it in state["items"] if not it["main"]]

    async def test_new_files_get_colors_and_the_first_is_main(self):
        result = await self.save([Upload(A), Upload(B)],
                                 {"newimg_color_0": "Qizil", "newimg_color_1": "Ko‘k"})
        self.assertEqual(result["errors"], [])
        self.assertEqual(len(result["added"]), 2)
        self.assertEqual(self.main_size(), A_SIZE)                      # birinchi fayl asosiy
        state = await self.gallery_state()
        self.assertEqual((state["count"], state["items"][0]["main"]), (2, True))
        product = await self.product()
        extra_id = state["items"][1]["id"]
        self.assertEqual(product.image_colors, {"0": ["Qizil"], str(extra_id): ["Ko‘k"]})
        # yuklash tartibi → haqiqiy id (model rasmlarini bog'lash uchun)
        self.assertEqual(result["new_ids"], {0: 0, 1: extra_id})

    async def test_choosing_another_main_moves_the_colors(self):
        await self.save([Upload(A), Upload(B)], {"newimg_color_0": "Qizil", "newimg_color_1": "Ko‘k"})
        state = await self.gallery_state()
        extra_id = state["items"][1]["id"]
        result = await self.save([], {"main_image": f"id:{extra_id}"})
        self.assertEqual(result["errors"], [])
        self.assertEqual(self.main_size(), B_SIZE)                      # ikkinchisi asosiy bo'ldi
        state = await self.gallery_state()
        demoted_id = state["items"][1]["id"]
        product = await self.product()
        # ranglar rasm bilan birga ko'chdi: yangi asosiy — «Ko‘k», galereyaga tushgan eskisi — «Qizil»
        self.assertEqual(product.image_colors, {"0": ["Ko‘k"], str(demoted_id): ["Qizil"]})

    async def test_removing_the_main_promotes_the_next_and_keeps_its_colors(self):
        await self.save([Upload(A), Upload(B), Upload(C)],
                        {"newimg_color_0": "Qizil", "newimg_color_1": "Ko‘k", "newimg_color_2": "Yashil"})
        state = await self.gallery_state()
        second = state["items"][1]["id"]
        result = await self.save([], {"remove_images": "0"})
        self.assertEqual(result["errors"], [])
        self.assertEqual(self.main_size(), B_SIZE)                      # ko‘tarilgan rasm asosiy
        product = await self.product()
        new_main_colors = product.image_colors.get("0")
        self.assertEqual(new_main_colors, ["Ko‘k"])
        self.assertNotIn(str(second), product.image_colors)             # ko'tarilgan qator yangi `0`
        self.assertEqual(sorted(product.image_colors), sorted(["0", next(
            k for k in product.image_colors if k != "0")]))

    async def test_a_bad_file_does_not_stop_the_others(self):
        await self.save([Upload(A), Upload(B)], {})
        result = await self.save([Upload(A, "takror.png"), Upload(b"buzuq", "buzuq.png")], {})
        self.assertEqual(result["added"], [])
        self.assertEqual(len(result["errors"]), 2)                      # takror + o'qilmaydigan fayl
        self.assertEqual((await self.gallery_state())["count"], 2)      # mavjudlari joyida

    async def test_colors_are_replaced_and_pruned(self):
        await self.save([Upload(A), Upload(B)], {})
        state = await self.gallery_state()
        extra_id = state["items"][1]["id"]
        await self.save([], {"img_color_0": "Oq", f"img_color_{extra_id}": "Qora"})
        product = await self.product()
        self.assertEqual(product.image_colors, {"0": ["Oq"], str(extra_id): ["Qora"]})
        await self.save([], {"img_color_0": ""})                        # bo'sh — rang olib tashlanadi
        product = await self.product()
        self.assertEqual(product.image_colors, {str(extra_id): ["Qora"]})
        # mavjud bo'lmagan rasm id siga yozilmaydi
        await self.save([], {"img_color_999999": "Pushti"})
        self.assertNotIn("999999", (await self.product()).image_colors or {})

    async def test_unknown_main_is_reported_not_crashing(self):
        await self.save([Upload(A)], {})
        result = await self.save([], {"main_image": "id:424242"})
        self.assertEqual(len(result["errors"]), 1)
        self.assertIn("topilmadi", result["errors"][0])

    async def test_the_color_mapping_survives_an_empty_list(self):
        await self.save([Upload(A)], {"newimg_color_0": "Qizil"})
        self.assertEqual((await self.product()).image_colors, {"0": ["Qizil"]})
        await self.save([], {"remove_images": "0"})                     # yagona rasm olib tashlandi
        product = await self.product()
        self.assertIsNone(product.image_colors)
        self.assertIsNone(product.image_updated_at)

    async def test_images_json_route_returns_colors(self):
        await self.save([Upload(A), Upload(B)], {"newimg_color_0": "Qizil", "newimg_color_1": "Ko‘k"})
        from apps.retail_admin.routes import product_images_json

        async with self.tenancy.tenant_session(self.tid) as s:
            resp = await product_images_json(self.pid, session=s, user=self.user)
        data = json.loads(resp.body)
        self.assertEqual(len(data["items"]), 2)
        self.assertEqual(data["items"][0]["main"], True)
        self.assertEqual(data["colors"]["0"], ["Qizil"])
        self.assertEqual(data["max"], 10)

    async def test_remote_image_preview(self):
        from apps.product import image_lookup
        from apps.retail_admin import routes

        raw = png(40, 40)

        async def fake(url):
            return 200, {"content-type": "image/png"}, raw

        image_lookup.use_fetcher(fake)
        self.addCleanup(image_lookup.use_fetcher, None)
        resp = await routes.product_image_preview(user=self.user,
                                                 url="https://images.openfoodfacts.org/a.png", sig="")
        self.assertEqual((resp.status_code, resp.media_type), (200, "image/png"))
        self.assertEqual(resp.body, raw)                                        # baytlar o'zgarmagan
        # imzosiz begona manzil va http — rad (SSRF himoyasi)
        bad = await routes.product_image_preview(user=self.user, url="https://evil.example/x.png", sig="")
        self.assertEqual(bad.status_code, 400)
        plain = await routes.product_image_preview(user=self.user, url="http://images.openfoodfacts.org/a.png",
                                                   sig="")
        self.assertEqual(plain.status_code, 400)

    async def test_image_search_shapes_the_answer(self):
        from unittest.mock import AsyncMock

        from apps.retail_admin import routes

        cands = [{"image_url": f"https://images.openfoodfacts.org/{i}.png", "thumb_url": "",
                  "name": "Non", "brand": "Tandir", "source_name": "Open Food Facts",
                  "confidence": "high"} for i in range(15)]
        with patch("apps.product.image_search.find",
                   new=AsyncMock(return_value={"candidates": cands, "hint": "", "match": "NAME"})):
            resp = await routes.product_image_search(q="tandir non", user=self.user)
        data = json.loads(resp.body)
        self.assertEqual(len(data["items"]), 12)                                # chegaralangan
        self.assertEqual(data["items"][0]["url"], "https://images.openfoodfacts.org/0.png")
        self.assertEqual(data["items"][0]["brand"], "Tandir")
        self.assertIn("qo‘shiladi", data["hint"])
        empty = await routes.product_image_search(q="n", user=self.user)        # juda qisqa so'rov
        self.assertEqual(json.loads(empty.body)["items"], [])

    async def test_models_bind_images_uploaded_in_the_same_request(self):
        """Yangi tovar: modeldagi `new:<token>` bir so'rovda yuklangan fayllarga bog'lanadi va
        saqlashda haqiqiy galereya id'siga almashtiriladi (admin formasi)."""
        from apps.product.models import Product
        from apps.retail_admin import routes

        models = json.dumps([
            {"name": "Model A", "image_ids": ["new:0"]},
            {"name": "Model B", "image_ids": ["new:1"]},
        ])
        req = self.mp_request("/retail-admin/products/create", {"models_json": models},
                              [("image_files", "a.png", A), ("image_files", "b.png", B)])
        async with self.tenancy.tenant_session(self.tid) as s:
            resp = await routes.product_create(
                request=req, name="Model bilan", external_id="", unit="dona", vat_rate="0", cost_price="",
                barcode="", price="", category_id="", brand_id="", sku="", mxik_code="", package_code="",
                gtin="", is_marked="", is_weighted="", allow_negative="", allow_negative_present="",
                models_json=models, session=s, user=self.user)
        self.assertEqual(resp.status_code, 303)
        self.assertNotIn("err=", resp.headers["location"], resp.headers["location"])
        async with self.tenancy.tenant_session(self.tid) as s:
            created = (await s.execute(select(Product).where(Product.name == "Model bilan"))).scalar_one()
        state = await self.gallery_state_for(created.id)
        extra_id = state["items"][1]["id"]
        self.assertEqual([m["image_ids"] for m in created.models], [[0], [extra_id]])

        # Tahrirlash yo'li: mavjud model + yangi fayl (`new:0`) — id'ga o'tadi
        models2 = json.dumps([{"name": "Model A", "image_ids": ["new:0"]}])
        req2 = self.mp_request(f"/retail-admin/products/{created.id}/update",
                               {"models_json": models2, "models_present": "1"},
                               [("image_files", "c.png", C)])
        async with self.tenancy.tenant_session(self.tid) as s:
            resp2 = await routes.product_update(
                created.id, request=req2, name="Model bilan", unit="dona", vat_rate="0", cost_price="",
                min_stock="", min_stock_field="1", category_id="", brand_id="", sku="", mxik_code="",
                package_code="", gtin="", is_marked="", is_weighted="", is_active="1",
                allow_negative="", allow_negative_present="1", labels="", labels_field="0",
                models_json=models2, models_present="1", session=s, user=self.user)
        self.assertEqual(resp2.status_code, 303)
        from apps.product.models import Product as P
        async with self.tenancy.tenant_session(self.tid) as s:
            row = await s.get(P, created.id)
        state2 = await self.gallery_state_for(created.id)
        added = [it["id"] for it in state2["items"] if not it["main"]][-1]
        self.assertEqual(row.models[0]["image_ids"], [added])

    async def test_the_dialog_route_writes_images_and_colors(self):
        """`product_create` yo'li: ko'p qismli forma + ranglar (FastAPI qatlamisiz, funksiya to'g'ridan chaqiriladi)."""
        from apps.retail_admin import routes

        form = {"specs_present": "1", "spec_height_mm": "120"}
        boundary = "----mxtest"
        parts = []
        for key, value in form.items():
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode())
        # Fayl ham FORMA ichida: yo'llarda `UploadFile` parametri yo'q (aks holda MX Agent amallar
        # katalogi bu yo'lni «fayl yuklaydigan» deb tashlab ketardi) — fayllar `request.form()` dan o'qiladi.
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="image_files"; filename="a.png"\r\n'
                     f'Content-Type: image/png\r\n\r\n'.encode() + A + b"\r\n")
        parts.append(f'--{boundary}--\r\n'.encode())
        body = b"".join(parts)
        async def receive():
            return {"type": "http.request", "body": body, "more_body": False}

        req = Request({"type": "http", "http_version": "1.1", "method": "POST", "scheme": "https",
                       "server": ("market.test", 443), "client": ("127.0.0.1", 0), "root_path": "",
                       "path": "/retail-admin/products/create", "raw_path": b"/retail-admin/products/create",
                       "query_string": b"", "headers": [
                           (b"host", b"market.test"),
                           (b"content-type", f"multipart/form-data; boundary={boundary}".encode()),
                           (b"content-length", str(len(body)).encode())]}, receive)
        async with self.tenancy.tenant_session(self.tid) as s:
            resp = await routes.product_create(
                request=req, name="Shim", external_id="", unit="dona", vat_rate="0", cost_price="",
                barcode="", price="", category_id="", brand_id="", sku="", mxik_code="", package_code="",
                gtin="", is_marked="", is_weighted="", allow_negative="", allow_negative_present="",
                session=s, user=self.user)
        self.assertEqual(resp.status_code, 303)
        self.assertNotIn("err=", resp.headers["location"], resp.headers["location"])
        from apps.product.models import Product
        async with self.tenancy.tenant_session(self.tid) as s:
            created = (await s.execute(select(Product).where(Product.name == "Shim"))).scalar_one()
        self.assertIsNotNone(created.image_updated_at)
        self.assertEqual(created.height_mm, 120)

        # Tahrirlash yo'li: yangi rasm + ranglar + mavjud rasmning rangi (bir chaqiruvda)
        parts = []
        for key, value in {"img_color_0": "Qizil", "newimg_color_0": "Ko‘k", "specs_present": "1",
                           "spec_colors": "Qizil, Yashil neon",
                           "spec_color_swatches": '{"Yashil neon": "#39FF14"}'}.items():
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode())
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="image_files"; filename="b.png"\r\n'
                     f'Content-Type: image/png\r\n\r\n'.encode() + B + b"\r\n")
        parts.append(f'--{boundary}--\r\n'.encode())
        body2 = b"".join(parts)

        async def receive2():
            return {"type": "http.request", "body": body2, "more_body": False}

        req2 = Request({"type": "http", "http_version": "1.1", "method": "POST", "scheme": "https",
                        "server": ("market.test", 443), "client": ("127.0.0.1", 0), "root_path": "",
                        "path": "/retail-admin/products/update", "raw_path": b"/retail-admin/products/update",
                        "query_string": b"", "headers": [
                            (b"host", b"market.test"),
                            (b"content-type", f"multipart/form-data; boundary={boundary}".encode()),
                            (b"content-length", str(len(body2)).encode())]}, receive2)
        async with self.tenancy.tenant_session(self.tid) as s:
            resp = await routes.product_update(
                created.id, request=req2, name="Shim", unit="dona", vat_rate="0", cost_price="",
                min_stock="", min_stock_field="1", category_id="", brand_id="", sku="", mxik_code="",
                package_code="", gtin="", is_marked="", is_weighted="", is_active="1",
                allow_negative="", allow_negative_present="1", labels="", labels_field="0",
                session=s, user=self.user)
        self.assertEqual(resp.status_code, 303)
        from apps.product import gallery
        async with self.tenancy.tenant_session(self.tid) as s:
            row = await s.get(Product, created.id)
            state = await gallery.state(s, self.tid, row)
            self.assertEqual(row.image_colors["0"], ["Qizil"])
            self.assertEqual(row.colors, ["Qizil", "Yashil neon"])          # «Ranglar» — bir nechta
            self.assertEqual(row.color_swatches, {"Yashil neon": "#39FF14"})  # o'zi yaratilgan rang HEX'i
            self.assertEqual(len(state["items"]), 2)
            self.assertEqual(size_of(self.store.objects[f"products/{self.tid}/{row.id}/large.webp"]), A_SIZE)
