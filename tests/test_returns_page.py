"""Qaytarishlar sahifasi — sotuvlar sahifasi bilan bir tuzilish (real PostgreSQL + shablon).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest tests.test_returns_page -v

Qo'riqlanadigan qoidalar (egasining talabi 2026-12-07: «`/returns` sahifasi huddi `/sales` singari»):

  * ro'yxat sahifasi chiziladi — KPI, filtr, davr tugmalari, jadval, tezkor dialog (skript), karta ko'rinishi;
  * qatorni bosish — DIALOG (`/returns/{id}/quick.json`), raqamni bosish — ALOHIDA SAHIFA (`/returns/{id}`);
  * tezkor dialog javobi to'liq: qatorlar (`bundle` surati bilan), to'lovlar, holat, bekor qilish huquqi;
  * bekor qilish huquqi — sahifadagi qoida bilan bir xil (ruxsat, holat, fiskal);
  * alohida sahifa ham chiziladi (`return_detail.html`), sotuvga havola bor;
  * boshqa kompaniya qaytarishi — 404 (dialog), `/returns` ga qaytarish (sahifa);
  * filtrsiz — bugun; `all=1` — hamma davr.
"""
import json
import unittest
from decimal import Decimal
from html import unescape

from tests import test_debt_due as D


class ReturnsPageTests(D.DebtDueTests):
    def req(self, path: str, query: str = ""):
        from tests.test_signup_confirm import req as R
        return R(path, query)

    async def rets(self, query: str = ""):
        from apps.retail_admin.routes import returns_page
        async with self.Session() as s:
            return await returns_page(self.req("/retail-admin/returns", query), session=s, user=self.adm)

    def html(self, resp) -> str:
        return unescape(resp.body.decode())

    async def do_return(self, sale_ext="S-R1", external_id="R-1", total=40000, qty=1, price=40000):
        from apps.sale.schemas import ReturnCreate
        from apps.sale.services import create_return_idempotent
        from sqlalchemy import select

        from apps.sale.models import Sale

        async with self.Session() as s:
            sale = (await s.execute(select(Sale).where(Sale.external_id == sale_ext))).scalar_one()
            data = ReturnCreate(external_id=external_id, sale_id=sale.id, total_amount=total, items=[
                {"product_id": self.product_id, "quantity": qty, "price": price, "amount": total}], payments=[])
            ret, _ = await create_return_idempotent(s, data, cashier_id=None, company_id=self.company_id)
            await s.commit()
            return ret.id

    # ------------------------------------------------------------------ sahifa

    async def test_list_page_has_kpis_filters_dialog_and_cards(self):
        """Ro'yxat: KPI plitkalari, filtrlar, davr tugmalari, jadval, karta ko'rinishi va tezkor dialog."""
        await self.create(self.sale_data("S-R1", 40000, paid=0))
        await self.do_return()
        resp = await self.rets()
        body = self.html(resp)
        self.assertEqual(resp.status_code, 200)
        for label in ("qaytarish", "so‘m · jami", "so‘m · o‘rtacha", "bekor qilingan"):
            self.assertIn(label, body)
        self.assertIn("Qaytarish / sotuv raqami", body)
        for period in ("Bugun", "Kecha", "7 kun", "30 kun", "Bu oy", "Hammasi"):
            self.assertIn(period, body)
        self.assertIn('id="return-quick-dialog"', body)
        self.assertIn("/quick.json", body)
        self.assertIn("view=grid", body)
        self.assertIn("Qaytarishlar ro‘yxati", body)

    async def test_list_page_grid_view_renders_cards(self):
        await self.create(self.sale_data("S-R1", 40000, paid=0))
        await self.do_return()
        body = self.html(await self.rets("view=grid"))
        self.assertIn("rts-card", body)
        self.assertIn('data-return-id="', body)

    async def test_row_and_number_are_different_targets(self):
        """Qatorda `data-return-id` (dialog) VA raqamga havola (sahifa) — ikkalasi alohida."""
        await self.create(self.sale_data("S-R1", 40000, paid=0))
        await self.do_return()
        body = self.html(await self.rets())
        self.assertIn('data-return-id="', body)
        self.assertIn('href="/retail-admin/returns/', body)

    # ------------------------------------------------------------------ tezkor dialog

    async def test_quick_json_returns_the_full_picture(self):
        from apps.retail_admin.routes import return_quick_json

        await self.create(self.sale_data("S-R1", 40000, paid=0))
        ret_id = await self.do_return()
        async with self.Session() as s:
            resp = await return_quick_json(ret_id, session=s, user=self.adm)
        self.assertEqual(resp.status_code, 200)
        d = json.loads(resp.body)
        self.assertEqual(d["external_id"], "R-1")
        self.assertFalse(d["cancelled"])
        self.assertEqual(d["total_amount"], 40000.0)
        self.assertEqual(len(d["items"]), 1)
        item = d["items"][0]
        self.assertEqual((item["qty"], item["price"], item["amount"], item["net"]), (1.0, 40000.0, 40000.0, 40000.0))
        self.assertFalse(item["is_bundle"])
        self.assertIsNone(item["bundle"])
        self.assertEqual(d["sale"]["external_id"], "S-R1")
        self.assertTrue(d["cancel_allowed"])
        self.assertEqual(d["totals"]["lines"], 1)
        self.assertEqual(d["totals"]["units"], 1.0)

    async def test_quick_json_unknown_and_foreign_are_404(self):
        from apps.retail_admin.routes import return_quick_json

        async with self.Session() as s:
            self.assertEqual((await return_quick_json(999999, session=s, user=self.adm)).status_code, 404)
        await self.create(self.sale_data("S-R1", 40000, paid=0))
        ret_id = await self.do_return()
        # Begona kompaniya admini qaytarishni ko'rmaydi (sotuv filiali boshqa kompaniyaniki)
        from apps.user.models import User, UserType

        async with self.Session() as s:
            stranger = User(username="stranger", email="s@x.uz", password="x",
                            user_type=UserType.ADMIN, company_id=self.other_id)
            s.add(stranger)
            await s.commit()
            stranger_id = stranger.id
        async with self.Session() as s:
            stranger = await s.get(User, stranger_id)
            self.assertEqual((await return_quick_json(ret_id, session=s, user=stranger)).status_code, 404)

    async def test_quick_json_shows_the_bundle_snapshot(self):
        """To'plam qaytarilganda surat (`bundle`) dialogda ham ko'rinadi — `is_bundle: true`."""
        from apps.retail_admin.routes import return_quick_json
        from sqlalchemy import text as sql_text

        await self.create(self.sale_data("S-R1", 40000, paid=0))
        ret_id = await self.do_return()
        snapshot = {"v": 1, "items": [{"product_id": self.product_id, "name": "Tovar",
                                       "quantity": "1", "mode": "SUBTRACT", "price": "20000"}]}
        async with self.eng.begin() as conn:
            await conn.execute(sql_text("UPDATE sale_return_items SET bundle = CAST(:b AS JSONB) WHERE return_id = :r"),
                               {"b": json.dumps(snapshot), "r": ret_id})
        async with self.Session() as s:
            d = json.loads((await return_quick_json(ret_id, session=s, user=self.adm)).body)
        self.assertTrue(d["items"][0]["is_bundle"])
        self.assertEqual(d["items"][0]["bundle"]["items"][0]["name"], "Tovar")

    async def test_quick_json_hides_cancel_when_not_allowed(self):
        """Fiskal cheki chiqqan qaytarish bekor qilinmaydi — dialogda `cancel_allowed: false`."""
        from apps.retail_admin.routes import return_quick_json
        from sqlalchemy import text as sql_text

        await self.create(self.sale_data("S-R1", 40000, paid=0))
        ret_id = await self.do_return()
        async with self.eng.begin() as conn:
            await conn.execute(sql_text("UPDATE sale_returns SET fiscal_status = 'DONE' WHERE id = :r"), {"r": ret_id})
        async with self.Session() as s:
            d = json.loads((await return_quick_json(ret_id, session=s, user=self.adm)).body)
        self.assertFalse(d["cancel_allowed"])

    async def test_cancelled_return_is_marked_in_the_dialog(self):
        from apps.retail_admin.routes import return_quick_json
        from sqlalchemy import select as sel, text as sql_text

        from apps.sale.models import SaleReturn
        from apps.sale.services import cancel_return

        await self.create(self.sale_data("S-R1", 40000, paid=0))
        ret_id = await self.do_return()
        async with self.Session() as s:
            ret = (await s.execute(sel(SaleReturn).where(SaleReturn.id == ret_id))).scalar_one()
            await cancel_return(s, ret, cancelled_by="admin", reason="adashib", company_id=None)
            await s.commit()
        async with self.Session() as s:
            d = json.loads((await return_quick_json(ret_id, session=s, user=self.adm)).body)
        self.assertTrue(d["cancelled"])
        self.assertEqual(d["cancel_reason"], "adashib")
        self.assertFalse(d["cancel_allowed"])

    # ------------------------------------------------------------------ alohida sahifa

    async def test_detail_page_renders_with_link_to_the_sale(self):
        from apps.retail_admin.routes import return_detail

        sale = await self.create(self.sale_data("S-R1", 40000, paid=0))
        ret_id = await self.do_return()
        async with self.Session() as s:
            resp = await return_detail(ret_id, self.req(f"/retail-admin/returns/{ret_id}"), session=s, user=self.adm)
        self.assertEqual(resp.status_code, 200)
        body = self.html(resp)
        self.assertIn("R-1", body)
        self.assertIn("Qaytarilgan tovarlar", body)
        self.assertIn(f'href="/retail-admin/sales/{sale.id}"', body)
        self.assertIn("Kim qaytardi", body)

    async def test_detail_page_unknown_redirects_to_the_list(self):
        from apps.retail_admin.routes import return_detail

        async with self.Session() as s:
            resp = await return_detail(999999, self.req("/retail-admin/returns/999999"), session=s, user=self.adm)
        self.assertEqual(resp.status_code, 303)
        self.assertTrue(resp.headers["location"].startswith("/retail-admin/returns"))

    async def test_default_period_is_today_and_all_shows_everything(self):
        """Filtrsiz — bugun; qaytarish eski bo'lsa bugungi ro'yxatda yo'q, `all=1` da bor."""
        from sqlalchemy import text as sql_text

        await self.create(self.sale_data("S-R1", 40000, paid=0))
        await self.do_return()
        self.assertIn('data-return-id="', self.html(await self.rets()))
        async with self.eng.begin() as conn:
            await conn.execute(sql_text(
                "UPDATE sale_returns SET returned_at = now() - interval '10 days', "
                "created_at = now() - interval '10 days'"))
        self.assertNotIn('data-return-id="', self.html(await self.rets()))
        self.assertIn('data-return-id="', self.html(await self.rets("all=1")))


if __name__ == "__main__":
    unittest.main()
