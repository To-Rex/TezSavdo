"""1C MXIK kodlarini tortib oladi: `GET /branch-data/{kod}/mxik` — real PostgreSQL.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:5432/postgres \
        uv run python -m unittest discover -s tests -p 'test_mxik_pull.py' -v

Tekshiriladi: faqat shu kompaniya tovarlari (umumiy spravochnikdan filialga narx kiritilgani bilan), 1C kodsiz va
o'chirilganlar chiqmaydi, `only_filled` (MXIK yoki o'ram kodi), `updated_after` delta, `external_id`/`barcode`/`search`
filtrlari, `with_names` Tasnif nomi, begona filial 404, javob yengil (narx yo'q).
"""
import os
import unittest
import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import text, update
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class MxikPullTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.url = make_url(TEST_POSTGRES_URL).set(drivername="postgresql+asyncpg")
        self.env = patch.dict(os.environ, {"CONTROL_DATABASE_URL": self.url.render_as_string(hide_password=False), "PYTHON_DOTENV_DISABLED": "1"})
        self.env.start()
        self.addCleanup(self.env.stop)
        from config import tenancy
        import apps  # noqa: F401

        self.tenancy = tenancy
        self.admin = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.databases = []
        tenancy.rebind_control(await self.new_db("ctl"))
        await tenancy.ensure_control_schema()
        self.tid = (await tenancy.create_tenant("Mxik Market", db_url=await self.new_db("tenant"))).id
        self.other_tid = (await tenancy.create_tenant("Begona", db_url=await self.new_db("other"))).id
        await self.seed()

    async def asyncTearDown(self):
        await self.tenancy.dispose_all()
        self.tenancy._tenant_cache.clear()
        self.tenancy._runtime_ensured.clear()
        async with self.admin.connect() as conn:
            for name in self.databases:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await self.admin.dispose()

    async def new_db(self, tag):
        name = f"test_mxik_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    async def seed(self):
        from apps.branch.models import Branch
        from apps.mxik.models import MxikCode
        from apps.product.models import Price, Product, ProductBarcode

        async with self.tenancy.tenant_session(self.tid) as s:
            b = Branch(name="Markaz", company_id=self.tid, external_id="F-01")
            s.add(b)
            await s.flush()
            self.branch_id = b.id
            a = Product(name="Non buxanka", external_id="P-1", company_id=self.tid, mxik_code="01702001001000000", package_code="1500284", gtin="04780012345678")
            bpk = Product(name="Sut 1L", external_id="P-2", company_id=self.tid, package_code="777")          # faqat o'ram kodi
            empty = Product(name="Kodsiz tovar", external_id="P-3", company_id=self.tid, mxik_code="")      # MXIK bo'sh satr
            noext = Product(name="1C kodsiz", company_id=self.tid, mxik_code="01702001001000001")           # 1C kodi yo'q — chiqmaydi
            shared = Product(name="Umumiy shakar", external_id="S-1", company_id=None, mxik_code="01702001001000002")   # narx bilan ko'rinadi
            shared_np = Product(name="Umumiy tuz", external_id="S-2", company_id=None, mxik_code="01702001001000003")  # narxsiz — chiqmaydi
            deleted = Product(name="O'chirilgan", external_id="P-9", company_id=self.tid, mxik_code="01702001001000009", deleted_at=datetime.now())
            s.add_all([a, bpk, empty, noext, shared, shared_np, deleted])
            await s.flush()
            s.add_all([ProductBarcode(product_id=a.id, barcode="4780012345678"), ProductBarcode(product_id=a.id, barcode="4780012345699"),
                       ProductBarcode(product_id=shared.id, barcode="5900000000001"),
                       Price(product_id=shared.id, branch_id=b.id, price=Decimal("12000"))])
            await s.commit()
            self.p1, self.p2, self.p3 = a.id, bpk.id, empty.id
        async with self.tenancy.control_session() as cs:
            cs.add(MxikCode(code="01702001001000000", name="Non va non mahsulotlari"))
            await cs.commit()

    def user(self, company_id=None):
        from apps.user.models import UserType
        return SimpleNamespace(company_id=company_id or self.tid, user_type=UserType.ADMIN, username="1c", branch_id=None)

    async def pull(self, code="F-01", **kw):
        from apps.branch_data.routes import branch_mxik

        params = dict(updated_after=None, only_filled=True, external_id=None, barcode=None, search=None, with_names=False, skip=0, limit=500)
        params.update(kw)
        user = params.pop("user", None) or self.user()
        async with self.tenancy.tenant_session(self.tid) as s:
            return await branch_mxik(code, session=s, current_user=user, **params)

    async def test_pull_scope_filters_and_delta(self):
        from apps.product.models import Product

        got = await self.pull()
        self.assertEqual([g.external_id for g in got], ["P-1", "P-2", "S-1"], "faqat kodi to'ldirilgan, 1C kodli, o'chirilmagan; umumiy — narxi bo'lsa")
        first = got[0]
        self.assertEqual((first.barcode, first.barcodes, first.mxik_code, first.package_code, first.gtin, first.mxik_name, first.is_marked),
                         ("4780012345678", ["4780012345678", "4780012345699"], "01702001001000000", "1500284", "04780012345678", None, False))
        self.assertFalse(hasattr(first, "prices"), "javob yengil — narxlar yo'q")
        self.assertEqual((got[1].mxik_code, got[1].package_code), (None, "777"))

        allp = await self.pull(only_filled=False)
        self.assertEqual([g.external_id for g in allp], ["P-1", "P-2", "P-3", "S-1"])
        self.assertIsNone(next(g for g in allp if g.external_id == "P-3").mxik_code, "bo'sh satr null bo'lib keladi")

        # Filtrlar
        self.assertEqual([g.external_id for g in await self.pull(external_id=" P-1 , S-1,,")], ["P-1", "S-1"])
        self.assertEqual([g.external_id for g in await self.pull(barcode="5900000000001")], ["S-1"])
        self.assertEqual([g.external_id for g in await self.pull(search="shakar")], ["S-1"])
        self.assertEqual(await self.pull(external_id=" , "), [])
        self.assertEqual([g.external_id for g in await self.pull(limit=1, skip=1)], ["P-2"])

        # Tasnif nomi
        named = await self.pull(with_names=True)
        self.assertEqual([g.mxik_name for g in named], ["Non va non mahsulotlari", None, None])

        # Delta: P-2 keyinroq o'zgardi — faqat u chiqadi
        later = datetime.now() + timedelta(hours=1)
        async with self.tenancy.tenant_session(self.tid) as s:
            await s.execute(update(Product).where(Product.id == self.p2).values(updated_at=later, mxik_code="01702001001000777"))
            await s.commit()
        cutoff = max(g.updated_at for g in got)
        delta = await self.pull(updated_after=cutoff)
        self.assertEqual([(g.external_id, g.mxik_code) for g in delta], [("P-2", "01702001001000777")])
        self.assertEqual([g.external_id for g in await self.pull(updated_after=later)], [])
        self.assertEqual([g.external_id for g in await self.pull()][-1], "P-2", "tartib updated_at bo'yicha — yangilangani oxirida")

    async def test_foreign_branch_is_404(self):
        with self.assertRaises(HTTPException) as ctx:
            await self.pull(user=self.user(company_id=self.other_tid))
        self.assertEqual(ctx.exception.status_code, 404)
        with self.assertRaises(HTTPException) as ctx:
            await self.pull(code="F-99")
        self.assertEqual(ctx.exception.status_code, 404)


if __name__ == "__main__":
    unittest.main()
