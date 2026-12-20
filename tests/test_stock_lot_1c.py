"""Gibrid rejim: 1C qoldig'i (STOCK) tannarx, yaroqlilik muddati va kirim sanasi bilan (egasining talabi 2026-12-18).

  * gibridda (`companies.onec_hybrid`) partiya (FIFO) hisobi YOQILADI — 1C bilan ayirboshlash to'xtamaydi;
  * STOCK elementi uchta ixtiyoriy maydon oladi: `cost_price`, `expiry_date`, `received_at`:
    hujjat (kirim) — shu ma'lumot bilan partiya; surat — oshgan qismi partiya, kamaygani FIFO, tannarxi noma'lum (0)
    partiyalar to'ldiriladi;
  * hujjat qayta kelsa / tuzatilsa — partiyasining tannarxi ham tuzatiladi; kamaytirish va bekor qilish avval
    O'SHA hujjat partiyasidan oladi (eng eskisidan emas);
  * yaroqsiz qiymat — element yozilmaydi; «1C boshqaradi» rejimida maydonlar saqlanmaydi (`warnings[]`), qoldiq
    avvalgidek yoziladi;
  * tannarx boshqa valyutada ham keladi (`cost_price` + `currency`): kirim kunidagi kurs bilan so'mga o'giriladi,
    asl narx / valyuta / kurs partiyada saqlanadi; kursi yuklanmagan — element yozilmaydi;
  * `allow_below_cost: false` — kirimni tannarxidan past sotish taqiqi: kassaga «eng past narx» (`stocks[].min_price`),
    taqiqni buzgan sotuv sotuvlar ro'yxatida va sotuv sahifasida belgilanadi;
  * tenglik har doim: partiyalar yig'indisi = max(qoldiq, 0).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \\
        uv run python -m unittest tests.test_stock_lot_1c -v
"""
import importlib.util
import pathlib
import unittest
from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select

from tests import test_stock_lot_fixes as F

D = Decimal
MIGRATION = pathlib.Path(__file__).resolve().parents[1] / "migrations/versions/ml5c6d7e8f9a_hybrid_lots.py"


class PureTests(unittest.TestCase):
    def test_lots_follow_the_mode(self):
        from apps.warehouse.lots import wanted

        self.assertFalse(wanted(True, False))       # 1C boshqaradi
        self.assertTrue(wanted(True, True))         # gibrid
        self.assertTrue(wanted(False, False))       # dastur boshqaradi
        self.assertFalse(wanted(None, None))        # bayroqdan oldingi qator — 1C yoqilgan deb olinadi

    def test_lot_fields_are_parsed_and_checked(self):
        from apps.sync.services import _stock_lot_fields

        lot, problem = _stock_lot_fields({"cost_price": "7000.50", "expiry_date": "2027-06-30T00:00:00",
                                          "received_at": "2026-12-01"})
        self.assertIsNone(problem)
        self.assertEqual(tuple(lot), (D("7000.50"), date(2027, 6, 30), datetime(2026, 12, 1), None, None))
        self.assertFalse(_stock_lot_fields({"quantity": 5})[0].given)                  # maydonsiz — avvalgidek
        self.assertFalse(_stock_lot_fields({"cost_price": "", "expiry_date": None})[0].given)
        self.assertEqual(_stock_lot_fields({"cost_price": 0})[0].cost, D("0"))          # 0 — «noma'lum», xato emas
        tomorrow = (datetime.now() + timedelta(days=2)).date().isoformat()
        for bad in ({"cost_price": "-1"}, {"cost_price": "arzon"}, {"expiry_date": "31.12.2027"},
                    {"received_at": "kecha"}, {"received_at": tomorrow}):
            lot, problem = _stock_lot_fields(bad)
            self.assertTrue(problem and problem.startswith("stock: invalid "), bad)
            self.assertFalse(lot.given)

    def test_the_errors_are_explained_in_uzbek(self):
        from apps.base.errors import explain_sync_error
        from apps.sync.services import _stock_lot_fields

        for bad, word in (({"cost_price": "-1"}, "tannarx"), ({"expiry_date": "x"}, "yaroqlilik"),
                          ({"received_at": "x"}, "kirim sanasi")):
            told = explain_sync_error(f"{_stock_lot_fields(bad)[1]}: {bad}")
            self.assertEqual(told["code"], "INVALID_VALUE")
            self.assertIn(word, told["message"])


    def test_the_cost_currency_is_read_only_with_a_cost(self):
        from apps.base.errors import explain_sync_error
        from apps.sync.services import _stock_lot_fields

        self.assertEqual(_stock_lot_fields({"cost_price": "7.5", "currency": "usd"})[0].cur, (D("7.5"), "USD", None))
        for som in ({"cost_price": 7000}, {"cost_price": 7000, "currency": "UZS"}, {"cost_price": 7000, "currency": "сум"},
                    {"cost_price": 7000, "currency": ""}, {"currency": "USD"}):        # tannarxsiz valyuta — e'tiborsiz
            lot, problem = _stock_lot_fields(som)
            self.assertIsNone(problem, som)
            self.assertIsNone(lot.cur, som)
        problem = _stock_lot_fields({"cost_price": 1, "currency": "DOLLAR$"})[1]
        told = explain_sync_error(f"{problem}: {{'x': 1}}")
        self.assertEqual((told["code"], "valyuta" in told["message"]), ("INVALID_VALUE", True))
        told = explain_sync_error("stock: currency USD has no rate loaded for 2026-12-10: {'x': 1}")
        self.assertEqual(told["code"], "CURRENCY_RATE_MISSING")
        self.assertIn("2026-12-10", told["message"])

    def test_the_new_lot_columns_are_guaranteed_at_runtime_too(self):
        from apps.warehouse.lot_models import StockLot
        from config import tenancy

        runtime = {(table, column): ddl for table, column, ddl in tenancy.RUNTIME_COLUMNS}
        for name in ("nm6d7e8f9a0b_lot_cost_currency.py", "on7e8f9a0b1c_lot_below_cost.py"):
            spec = importlib.util.spec_from_file_location("lot_columns", MIGRATION.with_name(name))
            mig = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mig)
            for table, column, ddl in mig.COLUMNS:
                self.assertEqual(runtime.get((table, column)), ddl, column)
                self.assertIn(column, StockLot.__table__.c)

    def test_the_below_cost_flag_is_read_as_a_yes_or_no(self):
        from apps.base.errors import explain_sync_error
        from apps.sync.services import _stock_lot_fields

        for raw, want in ((False, False), ("false", False), (0, False), ("yo'q", False), (True, True), ("1", True)):
            lot, problem = _stock_lot_fields({"allow_below_cost": raw})
            self.assertEqual((lot.below, problem, lot.given, lot.described), (want, None, True, False), raw)
        self.assertIsNone(_stock_lot_fields({"allow_below_cost": ""})[0].below)        # bo'sh — aytilmagan
        problem = _stock_lot_fields({"allow_below_cost": "balki"})[1]
        told = explain_sync_error(f"{problem}: {{'x': 1}}")
        self.assertEqual((told["code"], "allow_below_cost" in told["message"]), ("INVALID_VALUE", True))


class WebTillFloorTests(unittest.TestCase):
    """Veb-kassa: «eng past narx» qoidasi faylning O'Z kodidan (Node) — kassa dasturidagi tekshiruv bilan bir xil."""

    SRC = MIGRATION.parents[2] / "static" / "webpos" / "retail.js"

    def test_the_web_till_stops_a_line_under_the_floor(self):
        import shutil
        import subprocess

        node = shutil.which("node")
        if not node:
            self.skipTest("node yo'q")
        script = """
const src = require('fs').readFileSync(process.argv[1], 'utf8');
const a = src.indexOf('// [mx-price-floor]'), b = src.indexOf('// [/mx-price-floor]');
if (a < 0 || b < 0) { console.error('floorProblem topilmadi'); process.exit(2); }
const floorProblem = new Function('fmt', 'SO', src.slice(a, b) + '; return floorProblem;')(n => String(n), "so'm");
const byId = { 1: { name: 'Shakar', floor: 96000 }, 2: { name: 'Non', floor: 0 }, 3: { name: 'Olma', floor: 44900 } };
const line = (id, quantity, amount, discount) => ({ product_id: id, quantity, amount, discount });
const cases = [
  [[line(1, 2, 300000, 0)], false],                    // narx chegaradan yuqori
  [[line(1, 2, 300000, 108000)], false],               // chegirmadan keyin aynan chegarada
  [[line(1, 2, 300000, 108002)], true],                // chegirma chegaradan o'tkazdi
  [[line(2, 5, 10000, 9000)], false],                  // taqiqsiz tovar — istalgan chegirma
  [[line(3, 0.495, 22225, 0)], false],                 // tortma: yaxlitlash 1 so'mgacha — to'siq emas
  [[line(3, 0.495, 22226, 100)], true],
  [[line(2, 1, 5000, 0), line(1, 1, 90000, 0)], true], // ikkinchi qator past
];
const bad = cases.filter(([items, stop]) => !!floorProblem(items, byId) !== stop);
if (bad.length) { console.error(JSON.stringify(bad)); process.exit(1); }
if (floorProblem([line(1, 1, 90000, 0)], byId).indexOf('96000') < 0) { console.error('narx aytilmadi'); process.exit(1); }
console.log('OK');
"""
        res = subprocess.run([node, "-e", script, str(self.SRC)], capture_output=True, text=True, timeout=60)
        self.assertEqual((res.returncode, res.stdout.strip()), (0, "OK"), res.stderr[-600:])

    def test_the_web_till_reads_the_floor_from_the_catalog(self):
        src = self.SRC.read_text()
        self.assertIn("if (nOr0(r.min_price) > 0) base.stocks[k].m = nOr0(r.min_price);", src)
        self.assertIn("if (s.m > (floor[s.p] || 0)) floor[s.p] = s.m;", src)
        self.assertIn("var low = floorProblem(pl.items, ctx.byId);", src)


class HybridStockTests(F.LotFixTests):
    for _name in [n for n in dir(F.LotFixTests) if n.startswith("test_")]:
        vars()[_name] = None
    del _name

    async def asyncSetUp(self):
        await super().asyncSetUp()
        from apps.product.models import Product
        from apps.warehouse.models import Warehouse

        async with self.Session() as s:
            (await s.execute(select(Product).where(Product.id == self.pid))).scalar_one().external_id = "P-1"
            (await s.execute(select(Warehouse).where(Warehouse.id == self.wid))).scalar_one().external_id = "W-1"
            await s.commit()
        await self._mode(True, True)

    async def _mode(self, onec, hybrid):
        from apps.company.models import Company

        async with self.Session() as s:
            company = (await s.execute(select(Company).where(Company.id == 1))).scalar_one()
            company.onec_enabled, company.onec_hybrid = onec, hybrid
            await s.commit()

    async def _send(self, *items, how="post"):
        from apps.sync import services

        rows = [{"product_external_id": "P-1", "warehouse_external_id": "W-1", **item} for item in items]
        async with self.Session() as s:
            if how == "post":
                result = await services.apply_from_1c(s, "STOCK", rows, default_company_id=1)
            elif how == "patch":
                result = await services.correct_stocks(s, rows, default_company_id=1)
            else:
                result = await services.delete_stock_documents(s, rows, default_company_id=1)
            await s.commit()
        return result

    async def _open(self):
        """Ochiq partiyalar FIFO tartibida: (hujjat, qoldiq, tannarx, yaroqlilik, kirim kuni)."""
        from apps.warehouse.lot_models import StockLot

        async with self.Session() as s:
            rows = (await s.execute(select(StockLot).where(StockLot.product_id == self.pid, StockLot.quantity_left > 0)
                                    .order_by(StockLot.received_at, StockLot.id))).scalars().all()
        return [(r.document_id, r.quantity_left, r.cost_price, r.expiry_date, r.received_at.date()) for r in rows]

    # ------------------------------------------------------------------ rejim

    async def test_hybrid_keeps_lots_while_1c_stays_on(self):
        from apps.sync import gate
        from apps.warehouse import lots

        async with self.Session() as s:
            self.assertTrue(await lots.enabled(s))
            self.assertTrue(await gate.is_enabled(s), "gibridda 1C bilan ayirboshlash to'xtamaydi")
        await self._mode(True, False)
        async with self.Session() as s:
            self.assertFalse(await lots.enabled(s))

    # ------------------------------------------------------------------ hujjat (kirim)

    async def test_a_receipt_opens_a_lot_with_cost_expiry_and_date(self):
        result = await self._send({"quantity": 10, "document_id": "D-1", "cost_price": "7000",
                                   "expiry_date": "2027-06-30", "received_at": "2026-12-01"})
        self.assertFalse(result.errors or result.warnings, (result.errors, result.warnings))
        self.assertEqual(await self._open(),
                         [("D-1", D("10.000"), D("7000.0000"), date(2027, 6, 30), date(2026, 12, 1))])
        self.assertEqual(await self._qty(), D("10"))
        await self._send({"quantity": 10, "document_id": "D-1", "cost_price": "7000"})      # takror — hech narsa
        self.assertEqual(len(await self._open()), 1)
        await self._assert_balanced()

    async def test_a_receipt_without_the_fields_works_as_before(self):
        result = await self._send({"quantity": 4, "document_id": "D-1"})
        self.assertFalse(result.errors or result.warnings)
        self.assertEqual([(doc, left, cost, expiry) for doc, left, cost, expiry, _day in await self._open()],
                         [("D-1", D("4.000"), D("50000.0000"), None)])                      # tovar tannarxi
        await self._assert_balanced()

    async def test_sales_leave_by_receipt_date_and_take_the_lot_cost(self):
        # yangi kirim AVVAL yuborilgan — FIFO yuborilgan tartibga emas, kirim sanasiga qaraydi
        await self._send({"quantity": 5, "document_id": "D-2", "cost_price": 9000, "received_at": "2026-12-10"})
        await self._send({"quantity": 5, "document_id": "D-1", "cost_price": 7000, "received_at": "2026-12-01"})
        sale = await self._sell("S-1", [(self.pid, 6, 12000)])
        self.assertEqual(await self._costs(sale), [((D("5") * 7000 + D("1") * 9000) / 6).quantize(D("0.0001"))])
        self.assertEqual([(doc, left) for doc, left, *_rest in await self._open()], [("D-2", D("4.000"))])
        await self._assert_balanced()

    async def test_resending_and_patching_a_receipt_fix_its_lot(self):
        await self._send({"quantity": 10, "document_id": "D-1", "cost_price": 7000, "expiry_date": "2027-06-30",
                          "received_at": "2026-12-01"})
        # qayta keldi: miqdor oshdi, tannarx tuzatildi — eski partiya ham, qo'shilgani ham yangi narxda;
        # qo'shilgan qism muddat va sanani o'sha hujjatdan oladi
        await self._send({"quantity": 12, "document_id": "D-1", "cost_price": 7500})
        self.assertEqual(await self._open(), [
            ("D-1", D("10.000"), D("7500.0000"), date(2027, 6, 30), date(2026, 12, 1)),
            ("D-1", D("2.000"), D("7500.0000"), date(2027, 6, 30), date(2026, 12, 1))])
        # PATCH: miqdor kamaydi, muddat tuzatildi — shu hujjatning partiyalaridan olinadi
        result = await self._send({"quantity": 8, "document_id": "D-1", "expiry_date": "2027-09-30"}, how="patch")
        self.assertFalse(result.errors, result.errors)
        lots = await self._open()
        self.assertEqual(sum(left for _doc, left, *_rest in lots), D("8"))
        self.assertEqual({(cost, expiry) for _doc, _left, cost, expiry, _day in lots},
                         {(D("7500.0000"), date(2027, 9, 30))})
        # PATCH faqat tannarx bilan (miqdor o'sha) — partiya narxi tuzatiladi
        await self._send({"quantity": 8, "document_id": "D-1", "cost_price": "8000"}, how="patch")
        self.assertEqual({cost for _doc, _left, cost, *_rest in await self._open()}, {D("8000.0000")})
        self.assertEqual(await self._qty(), D("8"))
        await self._assert_balanced()

    async def test_cancelling_a_receipt_takes_its_own_lot_not_the_oldest(self):
        await self._send({"quantity": 5, "document_id": "D-0", "cost_price": 5000, "received_at": "2026-11-01"})
        await self._send({"quantity": 10, "document_id": "D-1", "cost_price": 7000, "received_at": "2026-12-01"})
        await self._sell("S-1", [(self.pid, 2, 12000)])                # eng eskisidan (D-0) 2 dona ketdi
        result = await self._send({"document_id": "D-1", "quantity": 0, "reason": "xato"}, how="delete")
        self.assertFalse(result.errors, result.errors)
        self.assertEqual([(doc, left, cost) for doc, left, cost, *_rest in await self._open()],
                         [("D-0", D("3.000"), D("5000.0000"))])
        self.assertEqual(await self._qty(), D("3"))
        await self._assert_balanced()

    async def test_an_outgoing_document_leaves_by_fifo(self):
        await self._send({"quantity": 5, "document_id": "D-0", "cost_price": 5000, "received_at": "2026-11-01"},
                         {"quantity": 5, "document_id": "D-1", "cost_price": 7000, "received_at": "2026-12-01"})
        await self._send({"quantity": -6, "document_id": "OUT-1"})
        self.assertEqual([(doc, left) for doc, left, *_rest in await self._open()], [("D-1", D("4.000"))])
        await self._assert_balanced()

    # ------------------------------------------------------------------ surat

    async def test_a_snapshot_keeps_lots_in_step_and_prices_what_was_added(self):
        result = await self._send({"quantity": 20, "cost_price": 6000, "received_at": "2026-12-01"})
        self.assertFalse(result.errors or result.warnings, (result.errors, result.warnings))
        self.assertEqual([(left, cost, day) for _doc, left, cost, _exp, day in await self._open()],
                         [(D("20.000"), D("6000.0000"), date(2026, 12, 1))])
        await self._send({"quantity": 15})                                   # kamaydi — FIFO
        await self._assert_balanced()
        result = await self._send({"quantity": 15, "cost_price": 9000})      # o'zgarmadi — narx ma'lum, tegilmaydi
        self.assertEqual(len(result.warnings), 1)
        self.assertIn("did not grow", result.warnings[0])
        self.assertEqual([(left, cost) for _doc, left, cost, *_rest in await self._open()],
                         [(D("15.000"), D("6000.0000"))])
        await self._send({"quantity": 18, "cost_price": 9000, "expiry_date": "2027-01-31"})     # +3 — yangi partiya
        self.assertEqual([(left, cost, expiry) for _doc, left, cost, expiry, _day in await self._open()],
                         [(D("15.000"), D("6000.0000"), None), (D("3.000"), D("9000.0000"), date(2027, 1, 31))])
        await self._assert_balanced()

    async def test_a_snapshot_cost_fills_only_lots_whose_cost_is_unknown(self):
        from apps.product.models import Product
        from apps.warehouse import lots
        from apps.warehouse.models import Stock

        async with self.Session() as s:
            (await s.execute(select(Product).where(Product.id == self.pid))).scalar_one().cost_price = D("0")
            s.add(Stock(product_id=self.pid, warehouse_id=self.wid, quantity=D("7")))    # «1C boshqaradi» davridan
            await s.commit()
        async with self.Session() as s:
            await lots.reconcile(s)                                                      # rejim yoqilgandagi tenglash
            await s.commit()
        self.assertEqual([(left, cost) for _doc, left, cost, *_rest in await self._open()], [(D("7.000"), D("0.0000"))])
        await self._send({"quantity": 7, "cost_price": 4000})
        self.assertEqual([(left, cost) for _doc, left, cost, *_rest in await self._open()],
                         [(D("7.000"), D("4000.0000"))])
        await self._send({"quantity": 7, "cost_price": 5000})                            # endi ma'lum — o'zgarmaydi
        self.assertEqual([cost for _doc, _left, cost, *_rest in await self._open()], [D("4000.0000")])
        await self._assert_balanced()

    async def test_a_snapshot_and_documents_in_one_package(self):
        await self._send({"quantity": 10, "cost_price": 6000},
                         {"quantity": 5, "document_id": "D-1", "cost_price": 7000})
        self.assertEqual([(doc, left, cost) for doc, left, cost, *_rest in await self._open()],
                         [(None, D("10.000"), D("6000.0000")), ("D-1", D("5.000"), D("7000.0000"))])
        self.assertEqual(await self._qty(), D("15"))
        await self._assert_balanced()

    async def test_a_1c_inventory_count_keeps_lots_in_step(self):
        from apps.sync.services import apply_from_1c

        await self._send({"quantity": 10, "document_id": "D-1", "cost_price": 7000})

        async def count(doc, counted):
            async with self.Session() as s:
                result = await apply_from_1c(s, "INVENTORY_AUDIT", [
                    {"product_external_id": "P-1", "warehouse_external_id": "W-1", "document_id": doc,
                     "quantity": counted}], default_company_id=1)
                await s.commit()
            self.assertFalse(result.errors, result.errors)

        await count("INV-1", 7)                                          # kamomad 3 — FIFO
        self.assertEqual([(doc, left) for doc, left, *_rest in await self._open()], [("D-1", D("7.000"))])
        await self._assert_balanced()
        await count("INV-2", 12)                                         # ortiqcha 5 — yangi partiya
        self.assertEqual(sum(left for _doc, left, *_rest in await self._open()), D("12"))
        await self._assert_balanced()

    async def test_a_dry_run_writes_no_lots(self):
        from apps.sync import dry_run, services

        await self._send({"quantity": 10, "document_id": "D-1", "cost_price": 7000})
        before = await self._open()
        async with self.Session() as s:
            dry_run.arm(s)                                               # `?dry_run=1`: commit o'rniga rollback
            result = await services.apply_from_1c(s, "STOCK", [
                {"product_external_id": "P-1", "warehouse_external_id": "W-1", "quantity": 5, "document_id": "D-2",
                 "cost_price": 9000},
                {"product_external_id": "P-1", "warehouse_external_id": "W-1", "quantity": 40, "cost_price": 8000}],
                default_company_id=1)
            await s.commit()
        self.assertFalse(result.errors, result.errors)
        self.assertEqual(await self._open(), before)
        await self._assert_balanced()

    # ------------------------------------------------------------------ tannarx boshqa valyutada

    async def _rate(self, code, rate, days_ago):
        from apps.currency import service

        async with self.Session() as s:
            await service.set_rate(s, company_id=1, branch_id=None, currency=code, rate=rate,
                                   valid_from=datetime.now() - timedelta(days=days_ago), source="1C")
            await s.commit()

    async def _money(self):
        """Ochiq partiyalar FIFO tartibida: (hujjat, qoldiq, tannarx so'mda, asl narx, valyuta, kurs)."""
        from apps.warehouse.lot_models import StockLot

        async with self.Session() as s:
            rows = (await s.execute(select(StockLot).where(StockLot.product_id == self.pid, StockLot.quantity_left > 0)
                                    .order_by(StockLot.received_at, StockLot.id))).scalars().all()
        return [(r.document_id, r.quantity_left, r.cost_price, r.cost_cur, r.cost_currency, r.currency_rate) for r in rows]

    @staticmethod
    def _day(days_ago):
        return (datetime.now() - timedelta(days=days_ago)).date().isoformat()

    async def test_a_dollar_cost_becomes_som_at_the_rate_of_the_receipt_day(self):
        await self._rate("USD", "12000", 10)
        await self._rate("USD", "12800", 3)
        result = await self._send(
            {"quantity": 10, "document_id": "D-1", "cost_price": "7.5", "currency": "USD", "received_at": self._day(5)},
            {"quantity": 4, "document_id": "D-2", "cost_price": "7.5", "currency": "usd"},                 # bugun
            # kurs o'zgargan KUNNING o'zi (sana vaqtsiz) — o'sha kuni kuchga kirgan kurs olinadi
            {"quantity": 2, "document_id": "D-3", "cost_price": "7.5", "currency": "USD", "received_at": self._day(3)})
        self.assertFalse(result.errors or result.warnings, (result.errors, result.warnings))
        self.assertEqual(await self._money(), [
            ("D-1", D("10.000"), D("90000.0000"), D("7.500000"), "USD", D("12000.000000")),
            ("D-3", D("2.000"), D("96000.0000"), D("7.500000"), "USD", D("12800.000000")),
            ("D-2", D("4.000"), D("96000.0000"), D("7.500000"), "USD", D("12800.000000"))])
        sale = await self._sell("S-1", [(self.pid, 11, 150000)])           # sotuv tannarxi — so'mda, partiyadan
        self.assertEqual(await self._costs(sale), [((D("10") * 90000 + D("1") * 96000) / 11).quantize(D("0.0001"))])
        await self._assert_balanced()

    async def test_no_rate_for_the_receipt_day_rejects_only_that_item(self):
        from apps.base.errors import explain_sync_error

        await self._rate("USD", "12800", 3)
        result = await self._send(
            {"quantity": 5, "document_id": "OLD", "cost_price": 7, "currency": "USD", "received_at": self._day(6)},
            {"quantity": 5, "document_id": "EUR", "cost_price": 7, "currency": "EUR"},
            {"quantity": 5, "document_id": "BAD", "cost_price": 7, "currency": "DOLLAR$"},
            {"quantity": 5, "cost_price": 7, "currency": "EUR"},                                           # surat
            {"quantity": 3, "document_id": "OK", "cost_price": 7, "currency": "USD"})
        self.assertEqual(len(result.errors), 4, result.errors)
        self.assertEqual(sorted(explain_sync_error(e)["code"] for e in result.errors),
                         ["CURRENCY_RATE_MISSING"] * 3 + ["INVALID_VALUE"])
        self.assertIn(f"USD has no rate loaded for {self._day(6)}", result.errors[0])
        self.assertEqual(await self._qty(), D("3"))                        # rad etilgan element qoldiqni ham yozmaydi
        self.assertEqual([(doc, cost) for doc, _left, cost, *_rest in await self._money()], [("OK", D("89600.0000"))])
        bad = await self._send({"quantity": 3, "document_id": "OK", "cost_price": 9, "currency": "EUR"}, how="patch")
        self.assertEqual(len(bad.errors), 1)
        self.assertEqual([cost for _doc, _left, cost, *_rest in await self._money()], [D("89600.0000")])
        await self._assert_balanced()

    async def test_fixing_the_cost_keeps_or_clears_the_original_currency(self):
        await self._rate("USD", "12000", 10)
        await self._send({"quantity": 10, "document_id": "D-1", "cost_price": "7.5", "currency": "USD"})
        await self._send({"quantity": 12, "document_id": "D-1"})          # +2 — hujjatning narxi va valyutasi bilan
        usd = (D("7.500000"), "USD", D("12000.000000"))
        self.assertEqual([(left, cost, *cur) for _doc, left, cost, *cur in await self._money()],
                         [(D("10.000"), D("90000.0000"), *usd), (D("2.000"), D("90000.0000"), *usd)])
        await self._send({"quantity": 12, "document_id": "D-1", "cost_price": 8, "currency": "USD"}, how="patch")
        self.assertEqual({(cost, *cur) for _doc, _left, cost, *cur in await self._money()},
                         {(D("96000.0000"), D("8.000000"), "USD", D("12000.000000"))})
        # so'mda tuzatildi — asl valyuta tozalanadi (eski «8 USD» yangi narx yonida qolmaydi)
        for som in ({"cost_price": 95000}, {"cost_price": 95500, "currency": "UZS"}):
            await self._send({"quantity": 12, "document_id": "D-1", **som})
            self.assertEqual({(cost, *cur) for _doc, _left, cost, *cur in await self._money()},
                             {(D(som["cost_price"]).quantize(D("0.0001")), None, None, None)})
        await self._assert_balanced()

    async def test_a_snapshot_with_a_dollar_cost(self):
        from apps.product.models import Product
        from apps.warehouse import lots
        from apps.warehouse.models import Stock

        await self._rate("USD", "12000", 10)
        async with self.Session() as s:
            (await s.execute(select(Product).where(Product.id == self.pid))).scalar_one().cost_price = D("0")
            s.add(Stock(product_id=self.pid, warehouse_id=self.wid, quantity=D("7")))
            await s.commit()
        async with self.Session() as s:
            await lots.reconcile(s)
            await s.commit()
        result = await self._send({"quantity": 10, "cost_price": 2, "currency": "USD"})
        self.assertFalse(result.errors or result.warnings, (result.errors, result.warnings))
        usd = (D("24000.0000"), D("2.000000"), "USD", D("12000.000000"))
        # tannarxi noma'lum partiya ham, qo'shilgan 3 dona ham — dollardagi narx bilan
        self.assertEqual(sorted((left, cost, *cur) for _doc, left, cost, *cur in await self._money()),
                         [(D("3.000"), *usd), (D("7.000"), *usd)])
        await self._assert_balanced()

    async def test_in_1c_mode_the_cost_currency_needs_no_rate(self):
        from apps.warehouse.lot_models import StockLot

        await self._mode(True, False)                                      # kurs umuman yuklanmagan
        result = await self._send({"quantity": 5, "document_id": "D-1", "cost_price": 7, "currency": "USD"},
                                  {"quantity": 2, "cost_price": 7, "currency": "EUR"})
        self.assertFalse(result.errors, result.errors)
        self.assertEqual(len(result.warnings), 1)
        self.assertIn("lot accounting is off", result.warnings[0])
        self.assertEqual(await self._qty(), D("7"))
        patched = await self._send({"quantity": 6, "document_id": "D-1", "cost_price": 7, "currency": "USD"}, how="patch")
        self.assertFalse(patched.errors, patched.errors)
        async with self.Session() as s:
            self.assertEqual((await s.execute(select(StockLot))).scalars().all(), [])

    # ------------------------------------------------------------------ tannarxdan past sotish taqiqi

    async def _floor(self):
        from apps.warehouse import lots

        async with self.Session() as s:
            return (await lots.price_floors(s, product_ids=[self.pid], warehouse_ids=[self.wid])).get((self.pid, self.wid))

    async def _locks(self):
        """Ochiq partiyalar FIFO tartibida: (hujjat, qoldiq, taqiq belgisi)."""
        from apps.warehouse.lot_models import StockLot

        async with self.Session() as s:
            rows = (await s.execute(select(StockLot).where(StockLot.product_id == self.pid, StockLot.quantity_left > 0)
                                    .order_by(StockLot.received_at, StockLot.id))).scalars().all()
        return [(r.document_id, r.quantity_left, r.allow_below_cost) for r in rows]

    async def _catalog_stock(self, updated_after=None):
        from apps.sync.routes import get_catalog
        from apps.user.models import User, UserType

        root = User(id=900, username="root", email="r@c.uz", password="x", user_type=UserType.SUPERADMIN)
        async with self.Session() as s:
            body = (await get_catalog(session=s, current_user=root, updated_after=updated_after, warehouse_id=None,
                                      limit=1000, offset=0, after_id=None, bundles=False)).model_dump(mode="json")
        return {r["product_id"]: r for r in body["stocks"]}

    async def test_a_locked_receipt_gives_the_till_a_price_floor(self):
        await self._send({"quantity": 10, "document_id": "ПН-1", "cost_price": 90000, "allow_below_cost": False,
                          "received_at": self._day(3)},
                         {"quantity": 5, "document_id": "ПН-2", "cost_price": 96000, "allow_below_cost": "false"},
                         {"quantity": 5, "document_id": "ПН-3", "cost_price": 120000})          # taqiqsiz — hisobga kirmaydi
        self.assertEqual(await self._locks(), [("ПН-1", D("10.000"), False), ("ПН-2", D("5.000"), False),
                                               ("ПН-3", D("5.000"), None)])
        # chegara — taqiqlangan ochiq partiyalarning ENG QIMMATI: kassa qaysi partiyadan chiqishini bilmaydi
        self.assertEqual(await self._floor(), D("96000.0000"))
        row = (await self._catalog_stock())[self.pid]
        self.assertEqual((float(row["quantity"]), float(row["min_price"])), (20.0, 96000.0))

        # hujjat miqdori maydonsiz oshdi — qo'shilgani ham taqiq bilan; 1C taqiqni olib tashladi (PATCH) — chegara tushadi
        await self._send({"quantity": 7, "document_id": "ПН-2"})
        self.assertEqual([lock for doc, _left, lock in await self._locks() if doc == "ПН-2"], [False, False])
        since = datetime.now()
        result = await self._send({"quantity": 7, "document_id": "ПН-2", "allow_below_cost": True}, how="patch")
        self.assertFalse(result.errors or result.warnings, (result.errors, result.warnings))
        self.assertEqual(await self._floor(), D("90000.0000"))
        # qoldiq o'zgarmadi, lekin kassa yangi chegarani olishi kerak — qator deltaga tushadi
        self.assertEqual(float((await self._catalog_stock(updated_after=since))[self.pid]["min_price"]), 90000.0)

        await self._sell("S-1", [(self.pid, 10, 150000)])                  # taqiqlangan partiya sotilib bo'ldi
        self.assertIsNone(await self._floor())
        self.assertIsNone((await self._catalog_stock())[self.pid]["min_price"])
        await self._assert_balanced()

    async def test_a_snapshot_locks_the_whole_stock(self):
        await self._send({"quantity": 6, "document_id": "ПН-1", "cost_price": 50000},
                         {"quantity": 4, "document_id": "ПН-2", "cost_price": 70000})
        result = await self._send({"quantity": 10, "allow_below_cost": False})      # qoldiq o'sha — faqat taqiq
        self.assertFalse(result.errors or result.warnings, (result.errors, result.warnings))
        self.assertEqual([lock for _doc, _left, lock in await self._locks()], [False, False])
        self.assertEqual(await self._floor(), D("70000.0000"))
        await self._send({"quantity": 13, "cost_price": 80000, "allow_below_cost": False})     # oshgani ham taqiq bilan
        self.assertEqual(await self._locks(), [("ПН-1", D("6.000"), False), ("ПН-2", D("4.000"), False),
                                               (None, D("3.000"), False)])
        self.assertEqual(await self._floor(), D("80000.0000"))
        await self._send({"quantity": 13, "allow_below_cost": True})
        self.assertIsNone(await self._floor())
        await self._assert_balanced()

    async def test_a_bad_flag_rejects_the_item_and_1c_mode_does_not_keep_it(self):
        from apps.base.errors import explain_sync_error

        result = await self._send({"quantity": 5, "document_id": "ПН-1", "cost_price": 9, "allow_below_cost": "balki"},
                                  {"quantity": 3, "document_id": "ПН-2", "cost_price": 9})
        self.assertEqual([explain_sync_error(e)["code"] for e in result.errors], ["INVALID_VALUE"])
        self.assertEqual(await self._qty(), D("3"))
        await self._mode(True, False)                                      # «1C boshqaradi» — partiya yo'q, chegara yo'q
        result = await self._send({"quantity": 4, "document_id": "ПН-3", "allow_below_cost": False})
        self.assertFalse(result.errors, result.errors)
        self.assertEqual(len(result.warnings), 1)
        self.assertIn("allow_below_cost were not saved — lot accounting is off", result.warnings[0])
        self.assertIsNone((await self._catalog_stock())[self.pid]["min_price"])

    async def test_a_sale_under_a_locked_cost_is_marked(self):
        from apps.retail_admin import sale_trail

        await self._send({"quantity": 10, "document_id": "ПН-1", "cost_price": 90000, "allow_below_cost": False})
        fine = await self._sell("S-OK", [(self.pid, 1, 150000)])
        cheap = await self._sell("S-LOW", [(self.pid, 2, 80000)])          # eski / oflayn kassa — server rad etmaydi
        async with self.Session() as s:
            self.assertEqual(await sale_trail.below_cost_ids(s, [fine, cheap]), {cheap})
        (line, _rest), (ok, _rest2) = await self._trail(cheap), await self._trail(fine)
        self.assertEqual(([(r["locked"], r["breach"]) for r in line["rows"]], [(r["locked"], r["breach"]) for r in ok["rows"]]),
                         ([(True, True)], [(True, False)]))
        self.assertIn("tannarxidan past sotilgan", await self._sale_page(cheap))
        page = await self._sale_page(fine)
        self.assertNotIn("tannarxidan past sotilgan", page)
        self.assertIn("tannarxidan past sotish taqiqlangan", page)
        listed = await self._sales_list("status=BELOW_COST&all=1")
        self.assertIn("S-LOW", listed)
        self.assertNotIn("S-OK", listed)
        self.assertIn("tannarxdan past</span>", await self._sales_list("all=1"))
        # taqiq olib tashlandi — sotuv ham ro'yxatdan chiqadi (belgi partiyaning hozirgi holatidan)
        await self._send({"quantity": 10, "document_id": "ПН-1", "allow_below_cost": True}, how="patch")
        self.assertNotIn("S-LOW", await self._sales_list("status=BELOW_COST&all=1"))

    async def _sales_list(self, query):
        from html import unescape

        import apps.base.external_refs  # noqa: F401
        from apps.retail_admin import di
        from apps.retail_admin.routes import sales_page
        from apps.user.models import User, UserType
        from tests.test_customer_payments_page import req, tbody

        di._current_section.set("sales")
        root = User(id=900, username="root", email="r@c.uz", password="x", user_type=UserType.SUPERADMIN)
        async with self.Session() as s:
            return tbody(unescape((await sales_page(req("/retail-admin/sales", query), session=s, user=root)).body.decode()))

    # ------------------------------------------------------------------ sotuv sahifasidagi «Kirim izi»

    async def _trail(self, sale_id):
        from sqlalchemy.orm import selectinload

        from apps.retail_admin import sale_trail
        from apps.sale.models import Sale

        async with self.Session() as s:
            sale = (await s.execute(select(Sale).options(selectinload(Sale.items)).where(Sale.id == sale_id))).scalar_one()
            found = await sale_trail.build(s, sale)
            return found and [found["items"][item.id] for item in sale.items] + [found["rest"]]

    async def _sale_page(self, sale_id, user=None):
        from html import unescape

        import apps.base.external_refs  # noqa: F401 — `Sale.paid_amount` va boshqa hisoblangan ustunlar (app.py kabi)
        from apps.retail_admin import di
        from apps.retail_admin.routes import sale_detail
        from apps.user.models import User, UserType
        from tests.test_customer_payments_page import req

        user = user or User(id=900, username="root", email="r@c.uz", password="x", user_type=UserType.SUPERADMIN)
        di._current_section.set("sales")
        async with self.Session() as s:
            return unescape((await sale_detail(sale_id, req(f"/retail-admin/sales/{sale_id}"), session=s, user=user)).body.decode())

    async def test_the_sale_page_shows_where_the_goods_came_from(self):
        await self._rate("USD", "12000", 10)
        await self._rate("USD", "12800", 3)
        await self._send(
            {"quantity": 10, "document_id": "ПН-1", "cost_price": "7.5", "currency": "USD", "received_at": self._day(5),
             "expiry_date": "2031-06-30"},
            {"quantity": 4, "document_id": "ПН-2", "cost_price": 95000})
        sale = await self._sell("S-1", [(self.pid, 11, 150000)])
        line, rest = await self._trail(sale)
        self.assertEqual(rest, [])
        self.assertEqual([(r["quantity"], r["cost"], r["source"], r["fixed"]) for r in line["rows"]],
                         [(D("10.000"), D("90000.0000"), "ПН-1", False), (D("1.000"), D("95000.0000"), "ПН-2", False)])
        # dollardagi kirim: asl narx × KIRIM kunidagi kurs, yonida SOTUV kunidagi kurs va shu kursdagi tannarx
        self.assertEqual(line["rows"][0]["cur"], {"amount": D("7.500000"), "code": "USD", "rate": D("12000.000000"),
                                                  "sale_rate": D("12800.000000"), "sale_cost": D("96000.00")})
        self.assertIsNone(line["rows"][1]["cur"])                          # so'mda kelgan — kurs qatori yo'q
        cost = ((D("10") * 90000 + 95000) / 11).quantize(D("0.0001"))
        self.assertEqual((line["cost"], line["profit"], line["margin"]),
                         (cost, (D("1650000") - cost * 11).quantize(D("0.01")), D("39.7")))
        page = await self._sale_page(sale)
        for needle in ("Kirim izi", "ПН-1", "7.5 USD", "× 12 000 = ", "sotuv kuni: 1 USD = 12 800 so‘m → 96 000 so‘m",
                       "yaroqlilik 30.06.2031", "foyda", "(39.7 %)"):
            self.assertIn(needle, page, needle)

        # partiya tannarxi keyin so'mda tuzatildi — bu sotuv eski tannarx bilan chiqqan: «7,5 USD» endi ko'rsatilmaydi
        await self._send({"quantity": 10, "document_id": "ПН-1", "cost_price": 80000}, how="patch")
        line, _rest = await self._trail(sale)
        self.assertEqual([(r["cost"], r["cur"], r["fixed"]) for r in line["rows"]],
                         [(D("90000.0000"), None, True), (D("95000.0000"), None, False)])
        self.assertIn("partiya tannarxi keyin tuzatilgan", await self._sale_page(sale))

    async def test_the_trail_of_a_sale_below_stock_and_of_a_repeated_product(self):
        await self._send({"quantity": 3, "document_id": "ПН-1", "cost_price": 60000})
        sale = await self._sell("S-1", [(self.pid, 2, 50000), (self.pid, 4, 70000)])    # 6 dona, omborda 3
        first, second, rest = await self._trail(sale)
        self.assertEqual(rest, [])
        # iz hujjat × tovar kesimida: birinchi qatorda bir marta, ikkinchisi unga ishora qiladi
        self.assertEqual([(r["quantity"], r["lot"] is None, r["shared"]) for r in first["rows"]],
                         [(D("3.000"), False, True), (D("3.000"), True, True)])
        self.assertEqual((second["rows"], second["above"]), ([], True))
        self.assertLess(first["profit"], 0)                                 # 50 000 dan sotilgan, tannarx 60 000
        page = await self._sale_page(sale)
        for needle in ("partiyasiz — qoldiq yetmagan", "zarar", "kirim izi shu tovarning yuqoridagi qatorida",
                       "tovar chekda bir necha joyda — iz hammasi uchun birga", "3 dona"):
            self.assertIn(needle, page, needle)

    async def test_the_trail_of_a_gift_set_follows_its_contents_and_the_edit(self):
        from apps.product.models import Price, Product, ProductBundleItem
        from apps.sale.models import Sale
        from apps.sale.services import update_sale
        from apps.warehouse.models import Stock

        await self._send({"quantity": 10, "document_id": "ПН-1", "cost_price": 30000})
        async with self.Session() as s:
            gift = Product(name="Sovg'a", is_bundle=True, cost_price=D("1"), is_active=True)
            s.add(gift)
            await s.flush()
            s.add_all([ProductBundleItem(bundle_id=gift.id, product_id=self.pid, quantity=D("2"), mode="SUBTRACT"),
                       Stock(product_id=gift.id, warehouse_id=self.wid, quantity=D("5")),
                       Price(product_id=gift.id, price=D("100000"))])
            await s.commit()
            gift_id = gift.id
        sale = await self._sell("S-SET", [(gift_id, 2, 100000)])
        line, rest = await self._trail(sale)
        # to'plamning o'zi (bu yerda qoldig'i partiyasiz qo'yilgan) va ICHIDAGI tovar — nomi bilan, o'z kirimidan
        self.assertEqual(([(r["name"], r["quantity"], r["cost"], r["source"]) for r in line["rows"]], rest),
                         ([(None, D("2.000"), D("1.0000"), None), ("Protein", D("4.000"), D("30000.0000"), "ПН-1")], []))
        async with self.Session() as s:                                    # 2 → 1 to'plam: iz ham sof miqdorga tushadi
            row = (await s.execute(select(Sale).where(Sale.id == sale))).scalar_one()
            await update_sale(s, row, {"items": [{"product_id": gift_id, "quantity": 1, "price": 100000}]},
                              changed_by="admin", source="ADMIN")
            await s.commit()
        line, _rest = await self._trail(sale)
        self.assertEqual([(r["name"], r["quantity"]) for r in line["rows"]], [(None, D("1.000")), ("Protein", D("2.000"))])
        self.assertIn("ПН-1", await self._sale_page(sale))

    async def test_without_lots_the_sale_page_is_as_before(self):
        from apps.user.models import User, UserType

        BOX = '<div class="sd-trail-box">'                                # uslub nomi sahifada doim bor — belgi bo'yicha

        await self._mode(True, False)                                      # «1C boshqaradi» — partiya hisobi yo'q
        await self._send({"quantity": 5, "document_id": "ПН-1"})
        sale = await self._sell("S-1", [(self.pid, 2, 150000)])
        self.assertIsNone(await self._trail(sale))
        self.assertNotIn(BOX, await self._sale_page(sale))
        # tannarxni ko'ra olmaydigan rol («Tovarlar» bo'limi yopiq) izni ham ko'rmaydi
        await self._mode(True, True)
        await self._send({"quantity": 9, "document_id": "ПН-1", "cost_price": 60000})
        sale = await self._sell("S-2", [(self.pid, 1, 150000)])
        self.assertIn(BOX, await self._sale_page(sale))
        blind = User(id=901, username="acc", email="a@c.uz", password="x", user_type=UserType.ADMIN, company_id=1,
                     admin_sections={"products": "off"})
        self.assertNotIn(BOX, await self._sale_page(sale, blind))

    # ------------------------------------------------------------------ himoya

    async def test_a_bad_value_rejects_only_that_item(self):
        result = await self._send({"quantity": 5, "document_id": "BAD-1", "cost_price": "-1"},
                                  {"quantity": 5, "document_id": "BAD-2", "expiry_date": "31.12.2027"},
                                  {"quantity": 5, "cost_price": "arzon"},
                                  {"quantity": 3, "document_id": "OK-1", "cost_price": 100})
        self.assertEqual(len(result.errors), 3, result.errors)
        self.assertEqual(await self._qty(), D("3"))
        self.assertEqual([(doc, left) for doc, left, *_rest in await self._open()], [("OK-1", D("3.000"))])
        bad = await self._send({"quantity": 9, "document_id": "OK-1", "cost_price": "x"}, how="patch")
        self.assertEqual(len(bad.errors), 1)
        self.assertEqual(await self._qty(), D("3"))

    async def test_in_1c_mode_the_fields_are_not_kept_and_stock_is_written_as_before(self):
        from apps.warehouse.lot_models import StockLot

        await self._mode(True, False)
        result = await self._send({"quantity": 5, "document_id": "D-1", "cost_price": 7000},
                                  {"quantity": 2, "document_id": "D-2", "expiry_date": "2027-01-01"},
                                  {"quantity": 9, "cost_price": 100})
        self.assertFalse(result.errors, result.errors)
        self.assertEqual(len(result.warnings), 1)                       # bitta umumiy ogohlantirish
        self.assertIn("lot accounting is off", result.warnings[0])
        self.assertEqual(await self._qty(), D("16"))                    # surat 9, keyin hujjatlar +5 +2
        patched = await self._send({"quantity": 6, "document_id": "D-1", "cost_price": 7000}, how="patch")
        self.assertEqual(len(patched.warnings), 1)
        self.assertEqual(await self._qty(), D("17"))
        async with self.Session() as s:
            self.assertEqual((await s.execute(select(StockLot))).scalars().all(), [])
        plain = await self._send({"quantity": 1, "document_id": "D-3"}, {"quantity": 17})
        self.assertFalse(plain.errors or plain.warnings)                # maydonsiz so'rov — bayt-bayt avvalgidek

    # ------------------------------------------------------------------ migratsiya

    async def test_the_migration_levels_lots_once_for_a_hybrid_company(self):
        from apps.product.models import Product
        from apps.warehouse.lot_models import StockLot
        from apps.warehouse.models import Stock, Warehouse

        spec = importlib.util.spec_from_file_location("hybrid_lots", MIGRATION)
        mig = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mig)
        old, new = datetime(2026, 11, 1), datetime(2026, 12, 1)
        async with self.Session() as s:
            other = Product(name="Kreatin", cost_price=D("30000"), is_active=True)
            gone = Warehouse(name="Eski ombor", company_id=1)
            s.add_all([other, gone])
            await s.flush()
            s.add_all([
                # ortiqcha: partiyalar 14, qoldiq 6 — eng eskisidan 8 yechiladi
                StockLot(product_id=self.pid, warehouse_id=self.wid, quantity=D("10"), quantity_left=D("10"),
                         cost_price=D("5000"), received_at=old, source="OPENING"),
                StockLot(product_id=self.pid, warehouse_id=self.wid, quantity=D("4"), quantity_left=D("4"),
                         cost_price=D("7000"), received_at=new, source="INCOME"),
                Stock(product_id=self.pid, warehouse_id=self.wid, quantity=D("6")),
                # yetmagan: partiyasiz qoldiq 9 — tovar tannarxi bilan ochiladi
                Stock(product_id=other.id, warehouse_id=self.wid, quantity=D("9")),
                # qoldiq qatori yo'q ombordagi partiya — yopiladi
                StockLot(product_id=other.id, warehouse_id=gone.id, quantity=D("2"), quantity_left=D("2"),
                         cost_price=D("1"), received_at=old, source="OPENING"),
            ])
            await s.commit()
            other_id, gone_id = other.id, gone.id

        async def lots():
            async with self.Session() as s:
                rows = (await s.execute(select(StockLot).where(StockLot.quantity_left > 0)
                                        .order_by(StockLot.product_id, StockLot.received_at, StockLot.id))).scalars().all()
            return [(r.product_id, r.warehouse_id, r.quantity_left, r.cost_price) for r in rows]

        before = await lots()
        await self._mode(True, False)                                   # «1C boshqaradi» — tegilmaydi
        async with self.eng.begin() as conn:
            self.assertFalse(await conn.run_sync(mig.level_hybrid))
        self.assertEqual(await lots(), before)
        await self._mode(True, True)
        async with self.eng.begin() as conn:
            self.assertTrue(await conn.run_sync(mig.level_hybrid))
        want = [(self.pid, self.wid, D("2.000"), D("5000.0000")), (self.pid, self.wid, D("4.000"), D("7000.0000")),
                (other_id, self.wid, D("9.000"), D("30000.0000"))]
        self.assertEqual(await lots(), want)
        async with self.Session() as s:
            closed = (await s.execute(select(StockLot.is_closed).where(StockLot.warehouse_id == gone_id))).scalar_one()
            from apps.warehouse import lots as lot_svc
            self.assertEqual(await lot_svc.reconcile(s), {"added": 0, "removed": 0})    # dastur qoidasi bilan bir xil
        self.assertTrue(closed)
        async with self.eng.begin() as conn:
            await conn.run_sync(mig.level_hybrid)                       # takror — o'zgarish yo'q
        self.assertEqual(await lots(), want)


if __name__ == "__main__":
    unittest.main()
