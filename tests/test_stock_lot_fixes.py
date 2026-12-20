"""Partiya (FIFO) va 1C tugmasi — tekshiruvda topilgan kamchiliklar tuzatildi (2026-12-04).

  * tannarx har chek QATORIGA alohida: bir tovar ikki qatorda bo'lsa ham (tarozi tovarining ikki etiketkasi),
    to'plam qatoriga — ichidagi tovarlarniki;
  * qaytarish SOTUVDA olingan partiyalarga qaytadi (avval yangi partiya ochardi), bir sotuvdan bir necha qaytarishda
    ham partiyaga olinganidan ko'p qaytmaydi; qaytarishni bekor qilish o'sha partiyadan oladi;
  * tenglik: partiyalar yig'indisi = max(qoldiq, 0) — minusdan keyingi kirim avval minusni yopadi;
  * ko'chirish manba partiyalarining tannarxi, yaroqlilik va kirim sanasini olib o'tadi; ko'chirishni tahrirlash
    (o'sha hujjat qayta) ham partiyadan o'tadi;
  * admin kirimidagi tannarx / muddat aynan yangi partiyaga (avval «oxirgi partiya» ustidan yozilardi);
  * kompaniya formasida 1C tugmasi bo'lmasa — holat o'zgarmaydi; yaratishda ham o'chirib qo'yish mumkin;
    1C o'chirilganda partiyalar joriy qoldiqqa tenglanadi; mavjud FITNES kompaniyalari bir martalik migratsiyada;
  * partiyasiz yechim izi (minusga sotuv) — model ham ustunni bo'sh qo'yadi (migratsiyasiz bazada ham yiqilmaydi).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \\
        uv run python -m unittest tests.test_stock_lot_fixes -v
"""
import importlib.util
import pathlib
import unittest
from datetime import date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

from sqlalchemy import select, text

from tests import test_customer_payments_page as P
from tests import test_stock_lots as M

D = Decimal
MIGRATION = pathlib.Path(__file__).resolve().parents[1] / "migrations/versions/fn1c2d3e4f5a_lot_fixes_fitness_onec_off.py"


class PureTests(unittest.TestCase):
    def test_model_allows_a_lotless_move(self):
        from apps.warehouse.lot_models import StockLotMove

        self.assertTrue(StockLotMove.__table__.c.lot_id.nullable)
        self.assertIn("source_document_id", StockLotMove.__table__.c)

    def test_the_1c_switch_needs_to_be_in_the_form(self):
        from apps.retail_admin.routes import _onec_choice

        self.assertTrue(_onec_choice("", "", default=True))          # tugmasiz forma — o'zgarmaydi
        self.assertFalse(_onec_choice("", "", default=False))
        self.assertFalse(_onec_choice("", "1", default=True))        # tugma bor, belgilanmagan — o'chiq
        self.assertTrue(_onec_choice("1", "1", default=False))
        self.assertTrue(_onec_choice("on", "", default=False))       # eski forma: belgilangan tugma
        self.assertTrue(_onec_choice(object(), object(), default=True))   # to'g'ridan-to'g'ri chaqiruv

    def test_the_three_1c_modes(self):
        """Dialogdagi rejim → (ayirboshlash, gibrid); rejimsiz forma avvalgi tugma qoidasida qoladi."""
        from apps.retail_admin.routes import _onec_mode

        self.assertEqual(_onec_mode("onec", "", "", default=False, hybrid=True), (True, False))
        self.assertEqual(_onec_mode("hybrid", "", "", default=False), (True, True))
        self.assertEqual(_onec_mode(" LOCAL ", "1", "1", default=True, hybrid=True), (False, False))
        # rejim kelmagan (eski forma, MX Agent) yoki tanilmagan — gibrid belgisi o'zgarmaydi
        self.assertEqual(_onec_mode("", "", "", default=True, hybrid=True), (True, True))
        self.assertEqual(_onec_mode("boshqa", "", "", default=True), (True, False))
        self.assertEqual(_onec_mode(object(), object(), object(), default=True, hybrid=True), (True, True))
        # eski tugma 1C ni o'chirsa — gibrid ham o'chadi (ayirboshlashsiz gibrid bo'lmaydi)
        self.assertEqual(_onec_mode("", "", "1", default=True, hybrid=True), (False, False))

    def test_admin_lot_details(self):
        from apps.retail_admin.routes import _lot_details

        self.assertEqual(_lot_details("12 500", "2027-03-01"), (D("12500"), date(2027, 3, 1)))
        self.assertEqual(_lot_details("", ""), (None, None))
        self.assertEqual(_lot_details("-5", "31.02"), (None, None))


@unittest.skipUnless(M.TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class LotFixTests(M.StockLotTests):
    # Asos klassdan faqat baza tayyorlash va yordamchilar olinadi — uning testlari bu yerda qayta yurmaydi
    for _name in [n for n in dir(M.StockLotTests) if n.startswith("test_")]:
        vars()[_name] = None
    del _name

    async def _lot(self, qty, cost, *, when=None, expiry=None, wid=None, doc="IN"):
        from apps.warehouse.models import MovementType
        from apps.warehouse.services import apply_stock_change

        async with self.Session() as s:
            await apply_stock_change(s, product_id=self.pid, warehouse_id=wid or self.wid, delta=D(str(qty)),
                                     movement_type=MovementType.INCOME, document_type="INCOME", document_id=doc,
                                     document_date=when, lot_cost=D(str(cost)), lot_expiry=expiry)
            await s.commit()

    async def _lots(self, wid=None):
        from apps.warehouse.lot_models import StockLot

        async with self.Session() as s:
            rows = (await s.execute(select(StockLot).where(StockLot.product_id == self.pid,
                                                           StockLot.warehouse_id == (wid or self.wid))
                                    .order_by(StockLot.received_at, StockLot.id))).scalars().all()
        return [(r.cost_price, r.quantity_left) for r in rows]

    async def _sell(self, external_id, lines):
        from apps.sale.schemas import SaleCreate
        from apps.sale.services import create_sale_idempotent

        total = sum((D(str(q)) * D(str(p)) for _pid, q, p in lines), D("0"))
        data = SaleCreate(external_id=external_id, warehouse_id=self.wid, total_amount=str(total), discount_amount=0,
                          items=[{"product_id": pid, "quantity": str(q), "price": p, "discount": 0,
                                  "amount": str(D(str(q)) * D(str(p)))} for pid, q, p in lines],
                          payments=[{"payment_type": "CASH", "amount": str(total)}])
        async with self.Session() as s:
            sale, _ = await create_sale_idempotent(s, data, cashier_id=None, company_id=1)
            await s.commit()
            return sale.id

    async def _return(self, external_id, sale_ext, qty, price):
        from apps.sale.schemas import ReturnCreate
        from apps.sale.services import create_return_idempotent

        amount = D(str(qty)) * D(str(price))
        data = ReturnCreate(external_id=external_id, sale_external_id=sale_ext, total_amount=str(amount),
                            items=[{"product_id": self.pid, "quantity": qty, "price": price, "amount": str(amount)}],
                            payments=[{"payment_type": "CASH", "amount": str(amount)}])
        async with self.Session() as s:
            ret, _ = await create_return_idempotent(s, data, cashier_id=None, company_id=1)
            await s.commit()
            return ret.id

    async def _costs(self, sale_id):
        from apps.sale.models import SaleItem

        async with self.Session() as s:
            return [r.cost_price for r in (await s.execute(
                select(SaleItem).where(SaleItem.sale_id == sale_id).order_by(SaleItem.id))).scalars().all()]

    async def _assert_balanced(self, wid=None):
        from apps.warehouse import lots
        from apps.warehouse.models import Stock

        async with self.Session() as s:
            qty = (await s.execute(select(Stock.quantity).where(
                Stock.product_id == self.pid, Stock.warehouse_id == (wid or self.wid)))).scalar_one_or_none()
            left = await lots.lots_sum(s, self.pid, wid or self.wid)
        self.assertEqual(left, max(D(qty or 0), D("0")), "partiyalar = max(qoldiq, 0)")

    # ------------------------------------------------------------------ tannarx

    async def test_each_line_gets_its_own_cost(self):
        """Tarozi tovarining ikki etiketkasi — bir tovar ikki qatorda: har qator FIFO bo'yicha o'z tannarxini oladi."""
        old = datetime.now() - timedelta(days=3)
        await self._lot(1, 40000, when=old)
        await self._lot(5, 60000)
        sale_id = await self._sell("S-W", [(self.pid, "0.5", 90000), (self.pid, "1.5", 90000)])
        self.assertEqual(await self._costs(sale_id), [D("40000.0000"), D("53333.3333")])   # 0,5 A; 0,5 A + 1 B
        await self._assert_balanced()

    async def test_set_line_cost_comes_from_inside(self):
        from apps.product.models import Price, Product, ProductBundleItem
        from apps.warehouse.models import Stock

        await self._lot(10, 30000)
        async with self.Session() as s:
            toy = Product(name="O'yinchoq", cost_price=D("7000"), is_active=True)
            gift = Product(name="Sovg'a", is_bundle=True, cost_price=D("1"), is_active=True)
            s.add_all([toy, gift])
            await s.flush()
            s.add_all([ProductBundleItem(bundle_id=gift.id, product_id=self.pid, quantity=D("2"), mode="SUBTRACT"),
                       ProductBundleItem(bundle_id=gift.id, product_id=toy.id, quantity=D("1"), mode="ADD"),
                       Stock(product_id=gift.id, warehouse_id=self.wid, quantity=D("5")),
                       Price(product_id=gift.id, price=D("100000"))])
            await s.commit()
            gift_id = gift.id
        sale_id = await self._sell("S-SET", [(gift_id, 2, 100000)])
        # bitta to'plam: 2 × 30 000 (partiyadan) + 7 000 (qo'sh — tovar tannarxi); to'plamning o'z «partiyasi» emas
        self.assertEqual(await self._costs(sale_id), [D("67000.0000")])
        # to'plam soni tahrirlansa (2 → 1) ichidagi tovar SOTUVDA olingan partiyaga qaytadi, qator tannarxi o'sha
        from apps.sale.models import Sale
        from apps.sale.services import update_sale

        self.assertEqual(await self._lots(), [(D("30000.0000"), D("6"))])
        async with self.Session() as s:
            sale = (await s.execute(select(Sale).where(Sale.id == sale_id))).scalar_one()
            await update_sale(s, sale, {"items": [{"product_id": gift_id, "quantity": 1, "price": 100000}]},
                              changed_by="admin", source="ADMIN")
            await s.commit()
        self.assertEqual(await self._lots(), [(D("30000.0000"), D("8"))])
        self.assertEqual(await self._costs(sale_id), [D("67000.0000")])
        await self._assert_balanced()

    # ------------------------------------------------------------------ qaytarish

    async def test_returns_go_back_to_the_lots_of_the_sale_and_never_overfill(self):
        from apps.sale.models import SaleReturn
        from apps.sale.services import cancel_return

        await self._lot(5, 10000, when=datetime.now() - timedelta(days=2))
        await self._lot(5, 20000)
        await self._sell("S-1", [(self.pid, 7, 50000)])                          # A 5, B 2
        self.assertEqual(await self._lots(), [(D("10000.0000"), D("0")), (D("20000.0000"), D("3"))])
        await self._return("R-1", "S-1", 3, 50000)                               # B +2, A +1 (oxirgi olingandan)
        self.assertEqual(await self._lots(), [(D("10000.0000"), D("1")), (D("20000.0000"), D("5"))])
        await self._return("R-2", "S-1", 4, 50000)                               # B dan qaytadigan qolmagan — A +4
        self.assertEqual(await self._lots(), [(D("10000.0000"), D("5")), (D("20000.0000"), D("5"))])
        await self._assert_balanced()
        async with self.Session() as s:                                          # yangi partiya ochilmagan
            from apps.warehouse.lot_models import StockLot
            self.assertEqual(len((await s.execute(select(StockLot))).scalars().all()), 2)
        # qaytarishni bekor qilish — o'sha qaytarish qo'ygan partiyadan oladi
        async with self.Session() as s:
            ret = (await s.execute(select(SaleReturn).where(SaleReturn.external_id == "R-2"))).scalar_one()
            await cancel_return(s, ret, cancelled_by="admin", company_id=1)
            await s.commit()
        self.assertEqual(await self._lots(), [(D("10000.0000"), D("1")), (D("20000.0000"), D("5"))])
        await self._assert_balanced()

    async def test_storno_and_edit_restore_the_same_lots(self):
        from apps.sale.models import Sale
        from apps.sale.services import cancel_sale, update_sale

        await self._lot(4, 10000, when=datetime.now() - timedelta(days=1))
        await self._lot(4, 30000)
        sale_id = await self._sell("S-E", [(self.pid, 6, 50000)])                # A 4, B 2
        async with self.Session() as s:
            sale = (await s.execute(select(Sale).where(Sale.id == sale_id))).scalar_one()
            await update_sale(s, sale, {"items": [{"product_id": self.pid, "quantity": 5, "price": 50000}],
                                        "payments": [{"payment_type": "CASH", "amount": 250000}]},
                              changed_by="admin", source="ADMIN")
            await s.commit()
        self.assertEqual(await self._lots(), [(D("10000.0000"), D("0")), (D("30000.0000"), D("3"))])
        # tahrirdan keyin qator tannarxi: (4 × 10 000 + 1 × 30 000) / 5
        self.assertEqual(await self._costs(sale_id), [D("14000.0000")])
        async with self.Session() as s:
            sale = (await s.execute(select(Sale).where(Sale.id == sale_id))).scalar_one()
            await cancel_sale(s, sale, cancelled_by="admin", reason="xato", company_id=1)
            await s.commit()
        self.assertEqual(await self._lots(), [(D("10000.0000"), D("4")), (D("30000.0000"), D("4"))])
        await self._assert_balanced()

    # ------------------------------------------------------------------ minus

    async def test_income_after_going_negative_only_fills_what_is_left(self):
        await self._lot(2, 5000)
        await self._sale(5)                                                      # qoldiq −3, partiya 0
        await self._assert_balanced()
        await self._lot(10, 8000)                                                # 3 tasi minusni yopadi
        self.assertEqual(await self._qty(), D("7"))
        self.assertEqual(await self._lots(), [(D("5000.0000"), D("0")), (D("8000.0000"), D("7"))])
        await self._assert_balanced()
        await self._lot(4, 9000, expiry=date(2027, 1, 1))                        # oddiy kirim — o'z partiyasi
        self.assertEqual((await self._lots())[-1], (D("9000.0000"), D("4")))

    # ------------------------------------------------------------------ ko'chirish

    async def test_transfer_carries_cost_expiry_and_age(self):
        from apps.sync.services import apply_stock_transfer
        from apps.warehouse.lot_models import StockLot
        from apps.warehouse.models import Warehouse

        async with self.Session() as s:
            other = Warehouse(name="Filial", company_id=1)
            s.add(other)
            await s.commit()
            other_id = other.id
        received = datetime(2026, 11, 1, 9, 0)
        await self._lot(6, 12345, when=received, expiry=date(2027, 6, 1))
        doc = {"document_id": "TR-1", "from_warehouse_id": self.wid, "to_warehouse_id": other_id,
               "items": [{"product_id": self.pid, "quantity": 4}]}
        async with self.Session() as s:
            result = await apply_stock_transfer(s, doc)
            await s.commit()
        self.assertFalse(result.errors, result.errors)
        async with self.Session() as s:
            moved = (await s.execute(select(StockLot).where(StockLot.warehouse_id == other_id))).scalars().all()
        self.assertEqual([(r.cost_price, r.quantity_left, r.expiry_date, r.received_at) for r in moved],
                         [(D("12345.0000"), D("4"), date(2027, 6, 1), received)])
        # o'sha hujjat qayta (tahrir): 4 → 6, keyin 6 → 1 — ikkala omborda ham tenglik saqlanadi
        for quantity in (6, 1):
            async with self.Session() as s:
                await apply_stock_transfer(s, {**doc, "items": [{"product_id": self.pid, "quantity": quantity}]})
                await s.commit()
            await self._assert_balanced()
            await self._assert_balanced(other_id)
        self.assertEqual(sum(q for _c, q in await self._lots(other_id)), D("1"))

    # ------------------------------------------------------------------ 1C hujjati, tenglash, migratsiya

    async def test_1c_stock_document_keeps_lots_in_step(self):
        from apps.sync.services import apply_from_1c
        from apps.product.models import Product
        from apps.warehouse.models import Warehouse

        async with self.Session() as s:
            (await s.execute(select(Product).where(Product.id == self.pid))).scalar_one().external_id = "P-1"
            (await s.execute(select(Warehouse).where(Warehouse.id == self.wid))).scalar_one().external_id = "W-1"
            await s.commit()
        async with self.Session() as s:
            result = await apply_from_1c(s, "STOCK", [
                {"product_external_id": "P-1", "warehouse_external_id": "W-1", "quantity": 8, "document_id": "D-1"}],
                default_company_id=1)
            await s.commit()
        self.assertFalse(result.errors, result.errors)
        self.assertEqual(await self._qty(), D("8"))
        await self._assert_balanced()

    async def test_reconcile_levels_lots_with_stock(self):
        from apps.warehouse import lots
        from apps.warehouse.lot_models import StockLot
        from apps.warehouse.models import Stock

        async with self.Session() as s:
            # partiya yuritilmagan davrdan qolgan holat: eski partiya 10, qoldiq 4; boshqa tovar partiyasiz, qoldiq −2
            s.add(StockLot(product_id=self.pid, warehouse_id=self.wid, quantity=D("10"), quantity_left=D("10"),
                           cost_price=D("5"), received_at=datetime.now(), source="OPENING"))
            s.add(Stock(product_id=self.pid, warehouse_id=self.wid, quantity=D("4")))
            await s.commit()
        async with self.Session() as s:
            done = await lots.reconcile(s)
            await s.commit()
        self.assertEqual(done, {"added": 0, "removed": 1})
        await self._assert_balanced()
        async with self.Session() as s:
            (await s.execute(select(Stock).where(Stock.product_id == self.pid))).scalar_one().quantity = D("9")
            await s.commit()
        async with self.Session() as s:
            self.assertEqual(await lots.reconcile(s), {"added": 1, "removed": 0})
            await s.commit()
            self.assertEqual(await lots.reconcile(s), {"added": 0, "removed": 0})   # takror — o'zgarish yo'q
        await self._assert_balanced()

    async def test_fitness_migration_switches_1c_off_and_rebuilds_lots(self):
        from apps.company.models import Company
        from apps.warehouse.lot_models import StockLot
        from apps.warehouse.models import Stock

        spec = importlib.util.spec_from_file_location("lot_fixes", MIGRATION)
        mig = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mig)
        async with self.Session() as s:
            company = (await s.execute(select(Company).where(Company.id == 1))).scalar_one()
            company.onec_enabled, company.business_type = True, "FITNESS"
            s.add(StockLot(product_id=self.pid, warehouse_id=self.wid, quantity=D("50"), quantity_left=D("50"),
                           cost_price=D("1"), received_at=datetime.now(), source="OPENING"))
            s.add(Stock(product_id=self.pid, warehouse_id=self.wid, quantity=D("12")))
            await s.commit()
        async with self.eng.begin() as conn:
            self.assertTrue(await conn.run_sync(mig.fitness_off))
            self.assertFalse(await conn.run_sync(mig.fitness_off))              # bir martalik
        async with self.Session() as s:
            self.assertFalse((await s.execute(select(Company.onec_enabled).where(Company.id == 1))).scalar_one())
            open_lots = (await s.execute(select(StockLot.quantity_left, StockLot.cost_price)
                                         .where(StockLot.quantity_left > 0))).all()
        self.assertEqual([tuple(r) for r in open_lots], [(D("12.000"), D("50000.0000"))])   # tovar tannarxi bilan

    async def test_lotless_move_survives_a_runtime_created_table(self):
        """Migratsiyasiz yaratilgan jadval (runtime kafolati, model bo'yicha) ham partiyasiz izni qabul qiladi."""
        from apps.warehouse.lot_models import StockLotMove

        async with self.eng.begin() as conn:
            await conn.execute(text("DROP TABLE stock_lot_moves"))
            await conn.run_sync(lambda c: StockLotMove.__table__.create(c))
        await self._sale(3)
        self.assertEqual(await self._qty(), D("-3"))


@unittest.skipUnless(P.TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class CompanyFormTests(P.CustomerPaymentsPageTests):
    for _name in [n for n in dir(P.CustomerPaymentsPageTests) if n.startswith("test_")]:
        vars()[_name] = None
    del _name

    async def asyncSetUp(self):
        await super().asyncSetUp()
        from apps.retail_admin import di
        from apps.user.models import User, UserType
        self.sa = User(id=900, username="root", email="r@c.uz", password="x", user_type=UserType.SUPERADMIN)
        di._current_section.set("companies")

    async def _flag(self, tid=None):
        from apps.company.models import Company

        async with self.tenancy.tenant_session(tid or self.tid) as s:
            return (await s.execute(select(Company.onec_enabled).where(Company.id == (tid or self.tid)))).scalar_one()

    async def _update(self, **extra):
        from apps.retail_admin.routes import company_update

        form = dict(name="Demo Market", inn="", base_url="", asl_belgi_token="", onec_id="", onec_login="",
                    onec_password="", onec_enabled="", onec_present="", monthly_price="", next_due_date="",
                    business_type="RETAIL")
        form.update(extra)
        async with self.tenancy.tenant_session(self.tid) as s:
            return await company_update(self.tid, session=s, user=self.sa, **form)

    async def test_a_form_without_the_switch_leaves_1c_alone(self):
        self.assertTrue(await self._flag())
        await self._update()                                                     # MX Agent / eski forma
        self.assertTrue(await self._flag(), "tugmasiz forma 1C ni o'chirmasin")
        await self._update(onec_present="1", onec_enabled="1")
        self.assertTrue(await self._flag())

    async def _hybrid(self, tid=None):
        from apps.company.models import Company

        async with self.tenancy.tenant_session(tid or self.tid) as s:
            return (await s.execute(select(Company.onec_hybrid).where(Company.id == (tid or self.tid)))).scalar_one()

    async def test_the_mode_picker_saves_all_three_modes(self):
        self.assertEqual((await self._flag(), await self._hybrid()), (True, False))   # standart: 1C boshqaradi
        await self._update(onec_mode="hybrid")
        self.assertEqual((await self._flag(), await self._hybrid()), (True, True))
        # sahifa: tahrirlash tugmasi joriy rejimni olib yuradi (dialog shundan tanlaydi)
        from apps.retail_admin.routes import companies_page
        async with self.tenancy.tenant_session(self.tid) as s:
            html = (await companies_page(P.req("/retail-admin/companies"), session=s, user=self.sa)).body.decode()
        self.assertIn('data-onecmode="hybrid"', html)
        self.assertTrue((await self.control_row()).onec_enabled, "gibridda ayirboshlash yoqiq qoladi")
        await self._update()                                                           # rejimsiz forma — tegmaydi
        self.assertEqual((await self._flag(), await self._hybrid()), (True, True))
        await self._update(onec_mode="local")
        self.assertEqual((await self._flag(), await self._hybrid()), (False, False))
        self.assertFalse((await self.control_row()).onec_enabled)
        await self._update(onec_mode="onec")
        self.assertEqual((await self._flag(), await self._hybrid()), (True, False))

    async def test_switching_1c_off_levels_lots_with_stock(self):
        from apps.product.models import Product
        from apps.warehouse.lot_models import StockLot
        from apps.warehouse.models import Stock, Warehouse

        async with self.tenancy.tenant_session(self.tid) as s:
            p = Product(name="Protein", cost_price=D("40000"))
            w = Warehouse(name="Asosiy", company_id=self.tid)
            s.add_all([p, w])
            await s.flush()
            s.add(Stock(product_id=p.id, warehouse_id=w.id, quantity=D("7")))   # 1C davrida — partiyasiz
            await s.commit()
            pid = p.id
        resp = await self._update(onec_present="1", onec_enabled="")
        self.assertFalse(await self._flag())
        self.assertIn("partiyalar", resp.headers["location"].replace("%20", " "))
        async with self.tenancy.tenant_session(self.tid) as s:
            lots = (await s.execute(select(StockLot.quantity_left, StockLot.cost_price)
                                    .where(StockLot.product_id == pid))).all()
            mirror = (await self.control_row()).onec_enabled
        self.assertEqual([tuple(r) for r in lots], [(D("7.000"), D("40000.0000"))])
        self.assertFalse(mirror, "markaziy ko'zgu ham o'chdi")

    async def test_switching_to_hybrid_starts_lots_from_the_current_stock(self):
        """Gibrid yoqildi — partiya hisobi shu paytdan: partiyalar joriy qoldiqqa tenglanadi, 1C YOQILGAN qoladi."""
        from apps.product.models import Product
        from apps.warehouse import lots as lot_svc
        from apps.warehouse.lot_models import StockLot
        from apps.warehouse.models import Stock, Warehouse

        async with self.tenancy.tenant_session(self.tid) as s:
            p = Product(name="Protein", cost_price=D("40000"))
            w = Warehouse(name="Asosiy", company_id=self.tid)
            s.add_all([p, w])
            await s.flush()
            s.add(Stock(product_id=p.id, warehouse_id=w.id, quantity=D("7")))   # «1C boshqaradi» davrida — partiyasiz
            await s.commit()
            pid = p.id

        async def lots():
            async with self.tenancy.tenant_session(self.tid) as s:
                on = await lot_svc.enabled(s)
                rows = (await s.execute(select(StockLot.quantity_left, StockLot.cost_price)
                                        .where(StockLot.product_id == pid, StockLot.quantity_left > 0))).all()
            return on, [tuple(r) for r in rows]

        self.assertEqual(await lots(), (False, []))
        resp = await self._update(onec_mode="hybrid")
        self.assertIn("Gibrid", resp.headers["location"].replace("%20", " "))
        self.assertTrue(await self._flag())
        self.assertTrue((await self.control_row()).onec_enabled, "markaziy ko'zgu yoqilgan qoladi")
        self.assertEqual(await lots(), (True, [(D("7.000"), D("40000.0000"))]))
        # gibrid → dastur boshqaradi: partiya hisobi uzilmagan — qayta tenglash yo'q, partiya o'sha
        resp = await self._update(onec_mode="local")
        self.assertNotIn("partiyalar", resp.headers["location"].replace("%20", " "))
        self.assertEqual(await lots(), (True, [(D("7.000"), D("40000.0000"))]))
        # 1C boshqaradi → partiya hisobi o'chadi
        await self._update(onec_mode="onec")
        self.assertFalse((await lots())[0])

    async def control_row(self):
        async with self.tenancy.control_session() as cs:
            return (await cs.execute(select(self.tenancy.Tenant).where(self.tenancy.Tenant.id == self.tid))).scalar_one()

    async def test_a_shop_can_be_created_with_1c_off(self):
        from unittest.mock import patch

        from apps.retail_admin.routes import company_create

        real = self.tenancy.create_tenant
        made = []

        async def create(name, tenant_id=None, db_url=None, note=None, scale_indexes=None, business_type="RETAIL"):
            t = await real(name, tenant_id=tenant_id, db_url=await self.new_db("made"), note=note,
                           business_type=business_type)
            made.append(t.id)
            return t

        form = dict(inn="", base_url="", asl_belgi_token="", onec_id="", onec_login="", onec_password="",
                    monthly_price="", next_due_date="", tenant_id="", note="")
        with patch.object(self.tenancy, "create_tenant", create):
            async with self.tenancy.tenant_session(self.tid) as s:
                await company_create(name="1C siz do'kon", business_type="RETAIL", onec_enabled="", onec_present="1",
                                     session=s, user=self.sa, **form)
                await company_create(name="1C li do'kon", business_type="RETAIL", onec_enabled="1", onec_present="1",
                                     session=s, user=self.sa, **form)
                await company_create(name="Eski forma", business_type="RETAIL", onec_enabled="", onec_present="",
                                     session=s, user=self.sa, **form)
                await company_create(name="Zal", business_type="FITNESS", onec_enabled="", onec_present="",
                                     session=s, user=self.sa, **form)
                await company_create(name="Gibrid do'kon", business_type="RETAIL", onec_mode="hybrid",
                                     session=s, user=self.sa, **form)
                await company_create(name="Mustaqil do'kon", business_type="RETAIL", onec_mode="local",
                                     session=s, user=self.sa, **form)
        self.assertEqual([await self._flag(t) for t in made], [False, True, True, False, True, False])
        self.assertEqual([await self._hybrid(t) for t in made], [False, False, False, False, True, False])


if __name__ == "__main__":
    unittest.main()
