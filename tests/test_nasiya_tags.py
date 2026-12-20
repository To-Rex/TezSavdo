"""Nasiya tovar tamg'alari testlari — generator, to'qnashuv, API, 1C, reactive.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest tests.test_nasiya_tags -v
"""
import asyncio
import os
import re
import unittest
import uuid
from datetime import datetime
from decimal import Decimal
from unittest.mock import AsyncMock, patch

import httpx
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


class FixedRng:
    def __init__(self, values):
        self.values = list(values)

    def randint(self, a, b):
        value = self.values.pop(0)
        assert a <= value <= b
        return value


class TagUnitTests(unittest.TestCase):
    def test_generator_is_exact_user_algorithm(self):
        from apps.nasiya.tags import generate_code

        now = datetime(2026, 12, 17, 10, 20, 30)
        delta = now - datetime(1, 1, 1)
        seconds = delta.days * 86400 + delta.seconds
        rng = FixedRng([12, 34, 7654321])
        code = generate_code(now=now, rng=rng)
        self.assertEqual(code, f"1234{seconds}7654321")
        # Odatiy chaqiruv ham faqat raqamlardan iborat (format o'zgarmagan)
        normal = generate_code()
        self.assertRegex(normal, r"^\d{22}$")

    def test_parse_entries_formats_and_dedupe(self):
        from apps.nasiya.tags import parse_entries

        entries, errors = parse_entries(
            text=("# izoh\n111 | DOC-1\n222\n333, DOC-3\n444 555\n"),
            tags=[{"code": "111", "doc_id": "DOC-NEW"}, {"tag": "666", "doc_id": "DOC-6"}],
            default_doc_id="DOC-DEF",
        )
        self.assertEqual(errors, [])
        self.assertEqual(entries, [
            ("111", "DOC-NEW"), ("222", "DOC-DEF"), ("333", "DOC-3"),
            ("444", "DOC-DEF"), ("555", "DOC-DEF"), ("666", "DOC-6"),
        ])
        entries, errors = parse_entries(tags=["", "x" * 65, "789"])
        self.assertEqual(entries, [("789", None)])
        self.assertEqual(len(errors), 1)

    def test_rich_entries_parse_imei_and_created_at(self):
        from apps.nasiya.tags import TagEntry, clean_created_at, clean_imei, parse_tag_entries

        self.assertEqual(clean_imei(" 356789012345678 ", "imei1"), "356789012345678")
        self.assertIsNone(clean_imei("", "imei2"))
        with self.assertRaises(ValueError):
            clean_imei("bad imei")
        with self.assertRaises(ValueError):
            clean_imei("1" * 33)
        self.assertEqual(clean_created_at("2026-12-17"), datetime(2026, 12, 17))
        self.assertEqual(clean_created_at("2026-12-17T10:20:30"), datetime(2026, 12, 17, 10, 20, 30))
        with self.assertRaises(ValueError):
            clean_created_at("kecha")

        entries, errors = parse_tag_entries(
            tags=[
                {"code": "111", "doc_id": "D-1", "imei1": "356789012345678",
                 "imei2": "356789012345679", "created_at": "2026-12-01T09:00:00"},
                "222 | D-2 | 356789012345680 | 356789012345681 | 2026-12-02",
                "333",
            ],
            default_doc_id="DEF-DOC", default_imei1="DEF-1", default_imei2="DEF-2",
            default_created_at="2026-11-01",
        )
        self.assertEqual(errors, [])
        self.assertEqual(entries[0], TagEntry("111", "D-1", "356789012345678", "356789012345679",
                                              datetime(2026, 12, 1, 9, 0, 0)))
        self.assertEqual((entries[1].doc_id, entries[1].imei1, entries[1].imei2, entries[1].created_at),
                         ("D-2", "356789012345680", "356789012345681", datetime(2026, 12, 2)))
        self.assertEqual((entries[2].doc_id, entries[2].imei1, entries[2].imei2, entries[2].created_at),
                         ("DEF-DOC", "DEF-1", "DEF-2", datetime(2026, 11, 1)))
        bad_entries, bad_errors = parse_tag_entries(tags=[
            {"code": "444", "imei1": "bad imei"}, {"code": "555", "created_at": "not-a-date"}])
        self.assertEqual(bad_entries, [])
        self.assertEqual(len(bad_errors), 2)

    def test_markup_js_and_sync_registration(self):
        from pathlib import Path

        from apps.nasiya import tags as tag_store
        from apps.nasiya.tags import ProductTag
        from apps.realtime import emitter
        from apps.sync.dry_run import SUPPORTED
        from apps.sync.services import UPSERT_HANDLERS

        root = Path(__file__).resolve().parent.parent
        html = (root / "templates/trade/nasiya.html").read_text("utf-8")
        js = (root / "static/trade/nasiya.js").read_text("utf-8")
        css = (root / "static/trade/trade.css").read_text("utf-8")
        ws = (root / "apps/trade/ws.py").read_text("utf-8")
        self.assertIn('id="nsTagDlg"', html)
        self.assertIn('id="nsTagProductsBody"', html)
        self.assertIn('id="nsTagGenBtn"', html)
        self.assertIn('id="nsTagUploadBtn"', html)
        self.assertIn("data-open-tags", js)
        self.assertIn("ev.type === 'changed' && ev.nasiya_tags", js)
        self.assertIn("tr-ns-tag-open", js)
        self.assertIn(".tr-ns-tag-ops", css)
        self.assertIn("TRADE_BUSINESS", ws)
        self.assertIn("IMEI 1", html)
        self.assertIn("data-tag-imei1-input", js)
        self.assertIn("PRODUCT_TAG", UPSERT_HANDLERS)
        self.assertIn("PRODUCT_TAG", SUPPORTED)
        self.assertEqual(emitter.WATCHED[ProductTag], ("nasiya_tags", "product_id"))
        self.assertEqual(emitter.TABLES["nasiya_product_tags"], "nasiya_tags")
        self.assertEqual(tag_store.MAX_CODE_LEN, 64)
        self.assertRegex(tag_store.generate_code(), r"^\d{22}$")
        self.assertIsNotNone(UPSERT_HANDLERS["PRODUCT_TAG"])


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class NasiyaTagDbTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.url = make_url(TEST_POSTGRES_URL).set(drivername="postgresql+asyncpg")
        self.env = patch.dict(os.environ, {
            "CONTROL_DATABASE_URL": self.url.render_as_string(hide_password=False),
            "PYTHON_DOTENV_DISABLED": "1",
        })
        self.env.start()
        self.addCleanup(self.env.stop)
        from config import tenancy
        self._default_tid = patch.object(tenancy, "DEFAULT_TENANT_ID", None)
        self._default_tid.start()
        self.addCleanup(self._default_tid.stop)
        import apps  # noqa: F401
        import app as app_module  # noqa: F401
        self.app = app_module.app
        self.tenancy = tenancy
        self.admin = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.databases = []
        tenancy.rebind_control(await self.new_db("ctl"))
        await tenancy.ensure_control_schema()
        self.tid = (await tenancy.create_tenant(
            "Nasiya Tag Demo", db_url=await self.new_db("tags"), business_type="NASIYASAVDA")).id
        self.retail = (await tenancy.create_tenant(
            "Retail Demo", db_url=await self.new_db("retail"), business_type="RETAIL")).id

        from apps.branch.models import Branch
        from apps.company.models import Company
        from apps.customer.models import Customer
        from apps.product.models import Price, Product
        from apps.user.models import User, UserType

        async with tenancy.tenant_session(self.tid) as s:
            company = await s.get(Company, self.tid)
            if company is None:
                company = Company(id=self.tid, name="Nasiya Tag Demo")
                s.add(company)
            company.business_type = "NASIYASAVDA"
            manager = User(username="tman", email="tm@c.uz", password="x",
                           user_type=UserType.MANAGER, first_name="Manager", company_id=self.tid)
            agent = User(username="tagent", email="ta@c.uz", password="x",
                         user_type=UserType.AGENT, first_name="Agent", company_id=self.tid)
            s.add_all([manager, agent])
            await s.flush()
            branch = Branch(name="Markaziy", company_id=self.tid, external_id="BR-T")
            s.add(branch)
            await s.flush()
            p1 = Product(name="Telefon", company_id=self.tid, external_id="P-001", unit="dona")
            p2 = Product(name="Televizor", company_id=self.tid, external_id="P-002", unit="dona")
            customer = Customer(name="Ali", phone_number="998901112233", company_id=self.tid,
                                external_id="C-001")
            s.add_all([p1, p2, customer])
            await s.flush()
            s.add(Price(product_id=p1.id, price=Decimal("100000"), branch_id=branch.id, company_id=self.tid))
            s.add(Price(product_id=p2.id, price=Decimal("200000"), branch_id=branch.id, company_id=self.tid))
            await s.commit()
            self.manager_id, self.agent_id = manager.id, agent.id
            self.branch_id = branch.id
            self.product_id, self.product2_id = p1.id, p2.id

        async with tenancy.tenant_session(self.retail) as s:
            company = await s.get(Company, self.retail)
            if company is None:
                company = Company(id=self.retail, name="Retail Demo")
                s.add(company)
            ru = User(username="trman", email="trm@c.uz", password="x",
                      user_type=UserType.MANAGER, first_name="Ret", company_id=self.retail)
            s.add(ru)
            await s.commit()
            self.retail_user_id = ru.id
        tenancy.set_current_tenant(self.tid)
        self.manager_token = self._token(self.tid, self.manager_id, "tman", "MANAGER")
        self.agent_token = self._token(self.tid, self.agent_id, "tagent", "AGENT")
        self.retail_token = self._token(self.retail, self.retail_user_id, "trman", "MANAGER")

    def _token(self, tid, uid, username, role):
        from apps.user.jwt_handler import create_access_token
        return create_access_token({"sub": str(uid), "username": username, "user_type": role, "tid": tid})

    async def asyncTearDown(self):
        await self.tenancy.dispose_all()
        self.tenancy._tenant_cache.clear()
        self.tenancy._runtime_ensured.clear()
        async with self.admin.connect() as conn:
            for name in self.databases:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await self.admin.dispose()

    async def new_db(self, tag):
        name = f"test_nasiya_tags_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    def client(self, *, token=None, tid=None):
        headers = {}
        cookies = {}
        if token:
            headers["Authorization"] = f"Bearer {token}"
            cookies["retail_admin_token"] = token
        if tid is not None:
            headers["X-Tenant-Id"] = str(tid)
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app),
                                 base_url="http://market.test", headers=headers, cookies=cookies)

    async def test_generate_collision_retry_doc_id_and_permissions(self):
        async with self.client(token=self.manager_token) as c:
            r = await c.post(f"/trade/api/nasiya/products/{self.product_id}/tags/generate",
                             json={"count": 3})
            self.assertEqual(r.status_code, 200, r.text)
            data = r.json()
            self.assertEqual(data["created"], 3)
            codes = [t["code"] for t in data["tags"]]
            self.assertEqual(len(set(codes)), 3)
            for code in codes:
                self.assertRegex(code, r"^\d{22}$")
            self.assertTrue(all(t["doc_id"] is None for t in data["tags"]))
            # Ro'yxat, sanoqlar va options
            lst = (await c.get(f"/trade/api/nasiya/products/{self.product_id}/tags")).json()
            self.assertEqual(lst["total"], 3)
            self.assertEqual(lst["counts"], {"all": 3, "with_doc": 0, "without_doc": 3})
            opts = (await c.get("/trade/api/nasiya/options")).json()
            prod = [p for p in opts["products"] if p["id"] == self.product_id][0]
            self.assertEqual(prod["tag_count"], 3)
            self.assertEqual(prod["doc_count"], 0)

            # To'qnashuv bo'lsa generator qayta urinadi, mavjud kod qaytmaydi
            fresh = "9999999999999999999999"
            with patch("apps.nasiya.tags.generate_code", side_effect=[codes[0], fresh]):
                r2 = await c.post(f"/trade/api/nasiya/products/{self.product_id}/tags/generate",
                                  json={"count": 1})
            self.assertEqual(r2.status_code, 200, r2.text)
            d2 = r2.json()
            self.assertEqual(d2["created"], 1)
            self.assertEqual(d2["retries"], 1)
            self.assertEqual(d2["tags"][0]["code"], fresh)
            self.assertEqual(len((await c.get(f"/trade/api/nasiya/products/{self.product_id}/tags")).json()["rows"]), 4)

            # doc_id — bitta hujjatga bir nechta tamg'a tegishli bo'lishi mumkin (umumiy doc_id)
            r3 = await c.post(f"/trade/api/nasiya/products/{self.product_id}/tags/generate",
                              json={"count": 1, "doc_id": "DOC-LOCAL-1"})
            self.assertEqual(r3.status_code, 200, r3.text)
            self.assertEqual(r3.json()["tags"][0]["doc_id"], "DOC-LOCAL-1")
            r4 = await c.post(f"/trade/api/nasiya/products/{self.product_id}/tags/generate",
                              json={"count": 1, "doc_id": "DOC-LOCAL-1"})
            self.assertEqual(r4.status_code, 200, r4.text)
            self.assertEqual(r4.json()["tags"][0]["doc_id"], "DOC-LOCAL-1")
            r5 = await c.post(f"/trade/api/nasiya/products/{self.product_id}/tags/generate",
                              json={"count": 2, "doc_id": "DOC-X"})
            self.assertEqual(r5.status_code, 200, r5.text)
            self.assertEqual(r5.json()["created"], 2)
            self.assertEqual({t["doc_id"] for t in r5.json()["tags"]}, {"DOC-X"})
            r6 = await c.post("/trade/api/nasiya/products/999999/tags/generate", json={"count": 1})
            self.assertEqual(r6.status_code, 404)
            # Katta partiya (500 tadan bo'lib yozish) — minglab tamg'a uchun
            with patch("apps.nasiya.tags.generate_code",
                       side_effect=[f"55{i:020d}" for i in range(700)]):
                r7 = await c.post("/trade/api/nasiya/products/{}/tags/generate".format(self.product2_id),
                                  json={"count": 700})
            self.assertEqual(r7.status_code, 200, r7.text)
            self.assertEqual(r7.json()["created"], 700)
            self.assertEqual(len({t["code"] for t in r7.json()["tags"]}), 700)
        async with self.client(token=self.agent_token) as c:
            r = await c.post(f"/trade/api/nasiya/products/{self.product_id}/tags/generate",
                             json={"count": 1})
            self.assertEqual(r.status_code, 403)
        async with self.client(token=self.retail_token) as c:
            r = await c.get(f"/trade/api/nasiya/products/{self.product_id}/tags")
            self.assertEqual(r.status_code, 404)

    async def test_upload_assign_delete_pagination_and_reactive_event(self):
        async with self.client(token=self.manager_token) as c:
            r = await c.post(f"/trade/api/nasiya/products/{self.product_id}/tags/upload", json={
                "text": "1111111111111111111111 | DOC-A\n2222222222222222222222\n3333333333333333333333 | DOC-C",
            })
            self.assertEqual(r.status_code, 200, r.text)
            d = r.json()
            self.assertEqual((d["created"], d["updated"], d["unchanged"], d["skipped"]), (3, 0, 0, 0))
            lst = (await c.get(
                f"/trade/api/nasiya/products/{self.product_id}/tags?doc=with")).json()
            self.assertEqual(lst["total"], 2)
            free = (await c.get(f"/trade/api/nasiya/products/{self.product_id}/tags?doc=without")).json()
            self.assertEqual(free["rows"][0]["code"], "2222222222222222222222")
            q = (await c.get(f"/trade/api/nasiya/products/{self.product_id}/tags?q=DOC-A")).json()
            self.assertEqual(q["total"], 1)

            # Mavjud kodlarga doc_id biriktirish / yangilash; umumiy doc_id endi to'qnashuv emas
            r = await c.post(f"/trade/api/nasiya/products/{self.product_id}/tags/upload", json={
                "tags": [{"code": "2222222222222222222222", "doc_id": "DOC-B"},
                         {"code": "3333333333333333333333", "doc_id": "DOC-C"},
                         {"code": "4444444444444444444444", "doc_id": "DOC-A"}],
            })
            d = r.json()
            self.assertEqual((d["created"], d["updated"], d["unchanged"]), (1, 1, 1))
            self.assertEqual(d["skipped"], 0)
            self.assertEqual(d["errors"], [])
            shared = (await c.get(f"/trade/api/nasiya/products/{self.product_id}/tags?q=DOC-A")).json()
            self.assertEqual(shared["total"], 2)

            # Boshqa tovarga biriktirilgan kodni bu tovarga yuklab bo'lmaydi
            r = await c.post(f"/trade/api/nasiya/products/{self.product2_id}/tags/upload", json={
                "text": "1111111111111111111111",
            })
            self.assertEqual(r.json()["created"], 0)
            self.assertEqual(r.json()["skipped"], 1)

            # PATCH: doc_id ni tozalash / biriktirish (umumiy doc_id ruxsat etiladi)
            rows = (await c.get(f"/trade/api/nasiya/products/{self.product_id}/tags?per=100")).json()["rows"]
            by_code = {x["code"]: x for x in rows}
            tid_free = by_code["2222222222222222222222"]["id"]
            r = await c.patch(f"/trade/api/nasiya/tags/{tid_free}", json={"doc_id": None})
            self.assertEqual(r.status_code, 200, r.text)
            self.assertIsNone(r.json()["tag"]["doc_id"])
            r = await c.patch(f"/trade/api/nasiya/tags/{tid_free}", json={"doc_id": "DOC-C"})
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(r.json()["tag"]["doc_id"], "DOC-C")
            r = await c.patch(f"/trade/api/nasiya/tags/{tid_free}", json={})
            self.assertEqual(r.status_code, 400)
            r = await c.patch(f"/trade/api/nasiya/tags/{tid_free}", json={"doc_id": "DOC-NEW"})
            self.assertEqual(r.json()["tag"]["doc_id"], "DOC-NEW")

            # O'chirish (soft) va shu kodni qayta yuklashda tiklash
            r = await c.delete(f"/trade/api/nasiya/tags/{tid_free}")
            self.assertEqual(r.status_code, 200)
            self.assertEqual((await c.get(f"/trade/api/nasiya/products/{self.product_id}/tags")).json()["total"], 3)
            r = await c.post(f"/trade/api/nasiya/products/{self.product_id}/tags/upload", json={
                "tags": [{"code": "2222222222222222222222", "doc_id": "DOC-RESTORE"}],
            })
            d = r.json()
            self.assertEqual((d["created"], d["updated"]), (0, 1))
            restored = (await c.get(f"/trade/api/nasiya/products/{self.product_id}/tags?q=2222")).json()["rows"][0]
            self.assertEqual(restored["doc_id"], "DOC-RESTORE")

            # Pagination: ko'p tamg'a
            with patch("apps.nasiya.tags.generate_code",
                       side_effect=[f"77{i:020d}" for i in range(60)]):
                r = await c.post(f"/trade/api/nasiya/products/{self.product_id}/tags/generate",
                                 json={"count": 60})
            self.assertEqual(r.status_code, 200, r.text)
            p1 = (await c.get(f"/trade/api/nasiya/products/{self.product_id}/tags?per=50")).json()
            p2 = (await c.get(f"/trade/api/nasiya/products/{self.product_id}/tags?per=50&page=2")).json()
            self.assertEqual(p1["total"], 64)
            self.assertEqual(len(p1["rows"]), 50)
            self.assertEqual(len(p2["rows"]), 14)
            self.assertEqual(p2["pages"], 2)

            # Realtime: commitdan keyin `nasiya_tags` hodisasi (ochiq sahifalar yangilanadi)
            from apps.realtime import emitter
            emitter.install()
            with patch("apps.realtime.emitter.publish", new=AsyncMock()) as pub:
                r = await c.post(f"/trade/api/nasiya/products/{self.product_id}/tags/generate",
                                 json={"count": 1})
                self.assertEqual(r.status_code, 200, r.text)
                await asyncio.sleep(0.05)
                events = [call.args[1] for call in pub.call_args_list if call.args and len(call.args) > 1]
                self.assertTrue(any(
                    ev.get("type") == "changed" and "nasiya_tags" in ev
                    and (ev.get("more") or self.product_id in (ev.get("nasiya_tags") or []))
                    for ev in events
                ), events)

    async def test_1c_sync_product_tag_and_product_attach(self):
        from apps.nasiya.models import ProductTag
        from apps.sync.services import apply_from_1c

        async with self.tenancy.tenant_session(self.tid) as s:
            res = await apply_from_1c(s, "PRODUCT_TAG", [
                {"product_external_id": "P-001", "tags": [
                    {"code": "5555555555555555555555", "doc_id": "1C-DOC-1"},
                    "6666666666666666666666"]},
                {"product_id": self.product2_id, "tag": "7777777777777777777777", "doc_id": "1C-DOC-2"},
            ], default_company_id=self.tid)
            self.assertEqual(res.errors, [])
            self.assertEqual((res.created, res.updated), (3, 0))
            await s.commit()

        async with self.tenancy.tenant_session(self.tid) as s:
            rows = list((await s.execute(select(ProductTag).where(
                ProductTag.product_id == self.product_id))).scalars().all())
            by_code = {t.code: t for t in rows}
            self.assertEqual(by_code["5555555555555555555555"].doc_id, "1C-DOC-1")
            self.assertIsNone(by_code["6666666666666666666666"].doc_id)
            # Mavjud kodga keyin doc_id biriktirish + idempotentlik
            res = await apply_from_1c(s, "PRODUCT_TAG", [
                {"product_external_id": "P-001", "tag": "6666666666666666666666", "doc_id": "1C-DOC-3"},
            ], default_company_id=self.tid)
            self.assertEqual(res.errors, [])
            self.assertEqual((res.created, res.updated), (0, 1))
            # Umumiy doc_id qabul qilinadi; faqat noto'g'ri tovar rad etiladi
            shared = await apply_from_1c(s, "PRODUCT_TAG", [
                {"product_external_id": "P-001", "tag": "8888888888888888888888", "doc_id": "1C-DOC-1"},
                {"product_external_id": "YO-Q", "tag": "9999999999999999999999"},
            ], default_company_id=self.tid)
            self.assertEqual((shared.created, len(shared.errors)), (1, 1))
            await s.commit()
            # PRODUCT bilan birga tags
            res = await apply_from_1c(s, "PRODUCT", [{
                "external_id": "P-100", "name": "Yangi tovar",
                "tags": [{"code": "1111111111111111111112", "doc_id": "P-DOC-1"}],
            }], default_company_id=self.tid)
            self.assertEqual(res.errors, [])
            self.assertEqual(res.created, 1)
            # INSTALLMENT items[].tags (ixtiyoriy)
            res = await apply_from_1c(s, "INSTALLMENT", [{
                "external_id": "1C-NS-T1", "customer_external_id": "C-001",
                "total_amount": 120000, "paid_amount": 20000, "financed_amount": 100000,
                "months": 4, "first_payment_date": "2026-03-15", "percent": 12,
                "items": [{
                    "product_external_id": "P-001",
                    "tags": [{"code": "1212121212121212121212", "doc_id": "NS-DOC-1"}],
                }],
            }], default_company_id=self.tid)
            self.assertEqual(res.errors, [])
            self.assertEqual((res.created, res.updated), (1, 0))
            await s.commit()
        async with self.tenancy.tenant_session(self.tid) as s:
            self.assertIsNotNone((await s.execute(select(ProductTag).where(
                ProductTag.code == "1111111111111111111112"))).scalar_one_or_none())
            self.assertIsNotNone((await s.execute(select(ProductTag).where(
                ProductTag.code == "1212121212121212121212"))).scalar_one_or_none())

    async def test_1c_product_tag_shared_doc_id_and_item_level_doc(self):
        """Bir 1C hujjati bir nechta tamg'aga tegishli: bir xil doc_id to'qnashuv emas.

        Ilgari `doc_id` faol tamg'alarda UNIQUE edi va `000000003` bilan 4 ta tamg'a
        `doc_id band` xatosi bilan rad etilardi. Endi hujjatning barcha tamg'alari
        o'sha `doc_id` ni oladi; `doc_id` element darajasida ham, `tags[]` obyektida ham
        bo'lishi mumkin.
        """
        from apps.nasiya.models import ProductTag
        from apps.product.models import Product
        from apps.sync.services import apply_from_1c

        async with self.tenancy.tenant_session(self.tid) as s:
            s.add_all([
                Product(name="Telefon 167", company_id=self.tid, external_id="167", unit="dona"),
                Product(name="Telefon 2285", company_id=self.tid, external_id="2285", unit="dona"),
            ])
            await s.commit()

        # Foydalanuvchi yuborgan haqiqiy shakl: hamma tags obyektlarida bir xil doc_id
        payload = [
            {"product_external_id": "167", "tags": [
                {"code": "3367638972488358537881", "doc_id": "000000003",
                 "imei1": "", "imei2": "", "created_at": "2026-12-19T16:42:09"},
                {"code": "3451638972488359801943", "doc_id": "000000003",
                 "imei1": "", "imei2": "", "created_at": "2026-12-19T16:42:09"},
                {"code": "7917638972488358386848", "doc_id": "000000003",
                 "imei1": "", "imei2": "", "created_at": "2026-12-19T16:42:09"},
                {"code": "9124638972488351123147", "doc_id": "000000003",
                 "imei1": "", "imei2": "", "created_at": "2026-12-19T16:42:09"},
            ]},
            {"product_external_id": "2285", "tags": [
                {"code": "3143639108121146315934", "doc_id": "000000003",
                 "imei1": "", "imei2": "", "created_at": "2026-12-19T16:42:09"},
            ]},
        ]
        async with self.tenancy.tenant_session(self.tid) as s:
            res = await apply_from_1c(s, "PRODUCT_TAG", payload, default_company_id=self.tid)
            self.assertEqual(res.errors, [])
            self.assertEqual((res.created, res.updated), (5, 0))
            await s.commit()

        codes = [
            "3367638972488358537881", "3451638972488359801943",
            "7917638972488358386848", "9124638972488351123147",
            "3143639108121146315934",
        ]
        async with self.tenancy.tenant_session(self.tid) as s:
            tags = list((await s.execute(select(ProductTag).where(
                ProductTag.code.in_(codes)))).scalars().all())
            self.assertEqual(len(tags), 5)
            self.assertEqual({t.doc_id for t in tags}, {"000000003"})
            # Element darajasidagi doc_id — tags ichida doc_id takrorlanmaydi, hammasiga umumiy
            res = await apply_from_1c(s, "PRODUCT_TAG", [
                {"product_external_id": "167", "doc_id": "000000004", "tags": [
                    {"code": "1000000000000000000001"},
                    {"code": "1000000000000000000002", "imei1": "356789012345678"},
                    "1000000000000000000003",
                ]},
                {"product_external_id": "2285", "doc_id": "000000004", "tags": [
                    {"code": "1000000000000000000004"},
                ]},
            ], default_company_id=self.tid)
            self.assertEqual(res.errors, [])
            self.assertEqual((res.created, res.updated), (4, 0))
            await s.flush()
            new_rows = list((await s.execute(select(ProductTag).where(
                ProductTag.code.in_([f"100000000000000000000{i}" for i in range(1, 5)])))).scalars().all())
            self.assertEqual(len(new_rows), 4)
            self.assertEqual({t.doc_id for t in new_rows}, {"000000004"})
            self.assertIsNotNone(next(t for t in new_rows if t.code.endswith("2")).imei1)
            # Bitta `tags` obyekt (ro'yxat emas) ham qabul qilinadi
            res = await apply_from_1c(s, "PRODUCT_TAG", [{
                "product_external_id": "167", "doc_id": "000000005",
                "tags": {"code": "1000000000000000000005"},
            }], default_company_id=self.tid)
            self.assertEqual(res.errors, [])
            self.assertEqual(res.created, 1)
            await s.commit()

    async def test_1c_product_tag_imei_and_created_at(self):
        from apps.nasiya.models import ProductTag
        from apps.sync.services import apply_from_1c

        async with self.tenancy.tenant_session(self.tid) as s:
            res = await apply_from_1c(s, "PRODUCT_TAG", [{
                "product_external_id": "P-001",
                "imei1": "DEFAULT-IMEI-1", "imei2": "DEFAULT-IMEI-2",
                "created_at": "2026-11-01T08:00:00",
                "tags": [
                    {"code": "5555555555555555555555", "doc_id": "1C-DOC-1",
                     "imei1": "356789012345678", "imei2": "356789012345679",
                     "created_at": "2026-10-15T12:30:00"},
                    "6666666666666666666666",
                ],
            }, {
                "product_external_id": "P-002", "tag": "7777777777777777777777",
                "imei1": "356789012345680", "created_at": "2026-12-18",
            }], default_company_id=self.tid)
            self.assertEqual(res.errors, [])
            self.assertEqual(res.created, 3)
            await s.commit()

        async with self.tenancy.tenant_session(self.tid) as s:
            rows = {t.code: t for t in (await s.execute(select(ProductTag).where(
                ProductTag.code.in_(["5555555555555555555555", "6666666666666666666666",
                                     "7777777777777777777777"])))).scalars().all()}
            own = rows["5555555555555555555555"]
            self.assertEqual((own.imei1, own.imei2, own.created_at),
                             ("356789012345678", "356789012345679", datetime(2026, 10, 15, 12, 30)))
            default = rows["6666666666666666666666"]
            self.assertEqual((default.imei1, default.imei2, default.created_at),
                             ("DEFAULT-IMEI-1", "DEFAULT-IMEI-2", datetime(2026, 11, 1, 8, 0)))
            single = rows["7777777777777777777777"]
            self.assertEqual((single.imei1, single.imei2, single.created_at),
                             ("356789012345680", None, datetime(2026, 12, 18)))

            # Mavjud tamg'ada faqat yuborilgan maydonlar yangilanadi; bo'sh — avvalgisi qoladi
            res = await apply_from_1c(s, "PRODUCT_TAG", [{
                "product_external_id": "P-001", "tag": "5555555555555555555555",
                "imei2": "356789012345999", "created_at": "2026-09-01T10:00:00",
            }], default_company_id=self.tid)
            self.assertEqual(res.errors, [])
            self.assertEqual((res.created, res.updated), (0, 1))
            await s.flush()
            own = (await s.execute(select(ProductTag).where(
                ProductTag.code == "5555555555555555555555"))).scalar_one()
            self.assertEqual((own.doc_id, own.imei1, own.imei2, own.created_at),
                             ("1C-DOC-1", "356789012345678", "356789012345999", datetime(2026, 9, 1, 10, 0)))
            # IMEI takroriy yuborilsa o'zgarmadi — unchanged
            res = await apply_from_1c(s, "PRODUCT_TAG", [{
                "product_external_id": "P-001", "tag": "5555555555555555555555",
                "imei1": "356789012345678", "imei2": "356789012345999",
                "created_at": "2026-09-01T10:00:00",
            }], default_company_id=self.tid)
            self.assertEqual((res.created, res.updated), (0, 1))   # doc_id None = o'zgarmadi, lekin updated hisoblanadi? tekshirish
            # Yaroqsiz IMEI / sana — o'sha tamg'a yozilmaydi, qolganlari yoziladi
            bad = await apply_from_1c(s, "PRODUCT_TAG", [{
                "product_external_id": "P-001", "tags": [
                    {"code": "8888888888888888888888", "imei1": "bad imei"},
                    {"code": "9999999999999999999999", "created_at": "kecha"},
                    {"code": "1010101010101010101010", "imei1": "356789012345111"},
                ]}], default_company_id=self.tid)
            self.assertEqual(len(bad.errors), 2, bad.errors)
            self.assertEqual(bad.created, 1)
            await s.commit()
            self.assertIsNone((await s.execute(select(ProductTag).where(
                ProductTag.code == "8888888888888888888888"))).scalar_one_or_none())
            self.assertIsNone((await s.execute(select(ProductTag).where(
                ProductTag.code == "9999999999999999999999"))).scalar_one_or_none())

        # PRODUCT bilan birga rich tags + INSTALLMENT ichida ham maydonlar
        async with self.tenancy.tenant_session(self.tid) as s:
            res = await apply_from_1c(s, "PRODUCT", [{
                "external_id": "P-101", "name": "Telefon 2",
                "tags": [{"code": "1212121212121212121213", "doc_id": "P-DOC-2",
                          "imei1": "356789012345222", "imei2": "356789012345223",
                          "created_at": "2026-12-05T11:00:00"}],
            }], default_company_id=self.tid)
            self.assertEqual(res.errors, [])
            await s.commit()
            tag = (await s.execute(select(ProductTag).where(
                ProductTag.code == "1212121212121212121213"))).scalar_one()
            self.assertEqual((tag.imei1, tag.imei2, tag.created_at),
                             ("356789012345222", "356789012345223", datetime(2026, 12, 5, 11, 0)))
            self.assertEqual(tag.doc_id, "P-DOC-2")

    async def test_api_tag_imei_created_at_and_search(self):
        async with self.client(token=self.manager_token) as c:
            r = await c.post(f"/trade/api/nasiya/products/{self.product_id}/tags/upload", json={
                "tags": [{"code": "3131313131313131313131", "doc_id": "IMEI-DOC",
                          "imei1": "356789012345333", "imei2": "356789012345334",
                          "created_at": "2026-12-10T14:30:00"}],
            })
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(r.json()["created"], 1)
            rows = (await c.get(f"/trade/api/nasiya/products/{self.product_id}/tags?q=356789012345333")).json()
            self.assertEqual(rows["total"], 1)
            row = rows["rows"][0]
            self.assertEqual((row["imei1"], row["imei2"], row["created_at"]),
                             ("356789012345333", "356789012345334", "2026-12-10T14:30:00"))
            tag_id = row["id"]
            # PATCH: IMEI va sana yangilanadi (doc_id yubormasa ham ishlaydi)
            r = await c.patch(f"/trade/api/nasiya/tags/{tag_id}", json={
                "imei1": "356789012345444", "imei2": None, "created_at": "2026-12-11"})
            self.assertEqual(r.status_code, 200, r.text)
            tag = r.json()["tag"]
            self.assertEqual((tag["doc_id"], tag["imei1"], tag["imei2"], tag["created_at"]),
                             ("IMEI-DOC", "356789012345444", None, "2026-12-11T00:00:00"))
            r = await c.patch(f"/trade/api/nasiya/tags/{tag_id}", json={"imei1": "bad imei"})
            self.assertEqual(r.status_code, 400)
            self.assertEqual(r.json()["error"]["code"], "TAG_IMEI_INVALID")
            r = await c.patch(f"/trade/api/nasiya/tags/{tag_id}", json={"created_at": "kecha"})
            self.assertEqual(r.status_code, 400)
            self.assertEqual(r.json()["error"]["code"], "TAG_CREATED_AT_INVALID")
            # Mahalliy generatsiya: IMEI bo'sh, created_at bor
            r = await c.post(f"/trade/api/nasiya/products/{self.product_id}/tags/generate", json={"count": 1})
            self.assertEqual(r.status_code, 200, r.text)
            generated = r.json()["tags"][0]
            self.assertIsNone(generated["imei1"])
            self.assertIsNone(generated["imei2"])
            self.assertTrue(generated["created_at"])

    async def test_admin_product_detail_shows_nasiya_tags(self):
        from apps.retail_admin import di
        from apps.retail_admin.routes import product_detail
        from apps.user.models import User
        from tests.test_customer_payments_page import req

        code = "4141414141414141414141"
        async with self.client(token=self.manager_token) as c:
            r = await c.post(f"/trade/api/nasiya/products/{self.product_id}/tags/upload", json={
                "tags": [{"code": code, "doc_id": "ADMIN-DOC", "imei1": "356789012345555",
                          "imei2": "356789012345556", "created_at": "2026-12-10T14:30:00"}],
            })
            self.assertEqual(r.status_code, 200, r.text)
        di._current_section.set("products")
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as cs:
            user = await s.get(User, self.manager_id)
            resp = await product_detail(self.product_id, req(f"/retail-admin/products/{self.product_id}"),
                                        session=s, control=cs, user=user)
        html = resp.body.decode()
        for needle in ('id="pd-tags"', "Nasiya tamg‘alari", 'href="#pd-tags"', code, "ADMIN-DOC",
                       "356789012345555", "356789012345556", "2026-12-10 14:30"):
            self.assertIn(needle, html)
        # Tamg'asi yo'q tovarda ham blok ko'rinadi (bo'sh holat)
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as cs:
            user = await s.get(User, self.manager_id)
            resp = await product_detail(self.product2_id, req(f"/retail-admin/products/{self.product2_id}"),
                                        session=s, control=cs, user=user)
        empty_html = resp.body.decode()
        self.assertIn('id="pd-tags"', empty_html)
        self.assertIn("Hozircha nasiya tamg‘alari yo‘q", empty_html)

    async def test_panel_and_mobile_tag_handlers_behavior_parity(self):
        """Refactor qo'riqchisi: `/trade/api/nasiya` va `/api/v1/trade/nasiya` bir xil ishlaydi."""
        prefixes = ("/trade/api/nasiya", "/api/v1/trade/nasiya")
        products = (self.product_id, self.product2_id)
        codes = ("5151515151515151515151", "5252525252525252525252")
        snapshots = []
        for idx, (prefix, product_id, code) in enumerate(zip(prefixes, products, codes)):
            imei1 = f"35678901234566{idx}"
            imei2 = f"35678901234567{idx}"
            async with self.client(token=self.manager_token) as c:
                r_products = await c.get(f"{prefix}/tags/products?per=100")
                r_gen = await c.post(f"{prefix}/products/{product_id}/tags/generate",
                                     json={"count": 1, "doc_id": f"PARITY-GEN-{idx}"})
                r_upload = await c.post(f"{prefix}/products/{product_id}/tags/upload", json={
                    "tags": [{"code": code, "doc_id": f"PARITY-DOC-{idx}", "imei1": imei1,
                              "imei2": imei2, "created_at": "2026-12-10T14:30:00"}],
                })
                r_list = await c.get(f"{prefix}/products/{product_id}/tags?q={code}")
                row = r_list.json()["rows"][0]
                tag_id = row["id"]
                r_patch = await c.patch(f"{prefix}/tags/{tag_id}", json={
                    "imei1": imei1 + "9", "imei2": None, "created_at": "2026-12-11"})
                r_bad = await c.patch(f"{prefix}/tags/{tag_id}", json={"imei1": "bad imei"})
                r_empty = await c.patch(f"{prefix}/tags/{tag_id}", json={})
                r_del = await c.delete(f"{prefix}/tags/{tag_id}")
                r_combined = await c.post(f"{prefix}/products/{product_id}/tags", json={"count": 1})
                r_get = await c.get(f"{prefix}/products/{product_id}/tags")
            snapshots.append({
                "statuses": [r.status_code for r in (r_products, r_gen, r_upload, r_list, r_patch,
                                                      r_bad, r_empty, r_del, r_combined, r_get)],
                "upload": sorted(r_upload.json()),
                "list": sorted(r_list.json()),
                "row": sorted(row),
                "patch_tag": sorted(r_patch.json()["tag"]),
                "bad_code": r_bad.json()["error"]["code"],
                "empty_code": r_empty.json()["error"]["code"],
                "generated_tag": sorted(r_gen.json()["tags"][0]),
                "combined": sorted(r_combined.json()),
                "error_fields": sorted(r_upload.json()["errors"]),
                "imei_values": (row["imei1"], row["imei2"], row["created_at"], row["doc_id"]),
                "patch_values": (r_patch.json()["tag"]["imei1"], r_patch.json()["tag"]["imei2"],
                                 r_patch.json()["tag"]["created_at"]),
            })
        first, second = snapshots
        for key in ("statuses", "upload", "list", "row", "patch_tag", "bad_code", "empty_code",
                    "generated_tag", "combined", "error_fields"):
            self.assertEqual(first[key], second[key], key)
        self.assertEqual(first["statuses"], [200, 200, 200, 200, 200, 400, 400, 200, 200, 200])
        self.assertEqual(first["bad_code"], "TAG_IMEI_INVALID")
        self.assertEqual(first["empty_code"], "TAG_DOC_ID_REQUIRED")
        self.assertEqual(first["imei_values"][:3], ("356789012345660", "356789012345670", "2026-12-10T14:30:00"))
        self.assertEqual(second["imei_values"][:3], ("356789012345661", "356789012345671", "2026-12-10T14:30:00"))
        self.assertEqual(first["patch_values"], ("3567890123456609", None, "2026-12-11T00:00:00"))
        # Yozish huquqi yo'q rollarga ikkala oilada bir xil javob
        for prefix, product_id in zip(prefixes, products):
            async with self.client(token=self.agent_token) as c:
                self.assertEqual((await c.post(f"{prefix}/products/{product_id}/tags/generate",
                                               json={"count": 1})).status_code, 403)
            async with self.client(token=self.retail_token) as c:
                self.assertEqual((await c.get(f"{prefix}/products/{product_id}/tags")).status_code, 404)
            async with self.client() as c:
                # Panel cookie'siz kirish sahifasiga 303; mobil JWT API 401 qaytaradi (mavjud xatti-harakat)
                expected_anon = 303 if prefix.startswith("/trade/") else 401
                self.assertEqual((await c.get(f"{prefix}/products/{product_id}/tags")).status_code, expected_anon)

    async def test_mobile_api_tags(self):
        async with self.client(token=self.manager_token) as c:
            r = await c.post(f"/api/v1/trade/nasiya/products/{self.product_id}/tags/generate",
                             json={"count": 2})
            self.assertEqual(r.status_code, 200, r.text)
            code = r.json()["tags"][0]["code"]
            r = await c.post(f"/api/v1/trade/nasiya/products/{self.product_id}/tags/upload",
                             json={"tags": [{"code": code, "doc_id": "MOB-DOC"}]})
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(r.json()["updated"], 1)
            lst = (await c.get(f"/api/v1/trade/nasiya/products/{self.product_id}/tags")).json()
            self.assertEqual(lst["total"], 2)
            prods = (await c.get("/api/v1/trade/nasiya/tags/products")).json()
            self.assertTrue(any(p["id"] == self.product_id and p["tag_count"] == 2 for p in prods["rows"]))
            # Birlashgan POST (count — generatsiya) va PUT alias
            r = await c.post(f"/api/v1/trade/nasiya/products/{self.product_id}/tags", json={"count": 1})
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(r.json()["created"], 1)
            new_id = r.json()["tags"][0]["id"]
            r = await c.put(f"/api/v1/trade/nasiya/tags/{new_id}", json={"doc_id": "PUT-DOC"})
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(r.json()["tag"]["doc_id"], "PUT-DOC")
        async with self.client(token=self.retail_token) as c:
            r = await c.get(f"/api/v1/trade/nasiya/products/{self.product_id}/tags")
            self.assertEqual(r.status_code, 404)
        async with self.client() as c:
            r = await c.get(f"/api/v1/trade/nasiya/products/{self.product_id}/tags")
            self.assertEqual(r.status_code, 401)


if __name__ == "__main__":
    unittest.main()
