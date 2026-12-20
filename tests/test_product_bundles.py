"""To'plam (sovg'a to'plami) — `apps/product/bundles.py`, `docs/BUNDLES.md` (egasining talabi 2026-12-04).

Bitta tovar ichida do'kondagi boshqa tovarlar: 1C `PRODUCT` ning `bundle` kaliti bilan yuklaydi, kassa bitta kodni
skanerlaydi. Qo'riqlanadigan qoidalar (egasi bilan kelishilgan):

  * «ayir» (SUBTRACT) tovari BAND bo'ladi — kassaga «qoldiq − band» boradi (100 → 98), ombor raqami o'zgarmaydi;
    «qo'sh» (ADD) tovariga tegilmaydi, to'plam sochilganda qoldiqqa qo'shiladi (100 → 102);
  * yuklashda rad: markirovkali / narxsiz / IKPU'siz tovar, to'plam ichida to'plam, o'zi; «ayir» qoldig'i yetmasa —
    tovarda `allow_negative` bo'lsa ogohlantirish bilan qabul, bo'lmasa rad; rad etilgan to'plamning o'zi ham yozilmaydi;
  * sotuv: bitta qator + «to'plam» tamg'asi (surat), to'plam va «ayir» tovarlari ombordan chiqadi; 1C ga bitta qator
    (`is_bundle`); oddiy sotuv payload'i o'zgarmagan;
  * qaytarish — faqat butun to'plam; storno va qaytarishni bekor qilish ichidagi tovarlarni ham qaytaradi;
  * to'plamli chek tahrirlanadi (soni, narxi, chegirmasi, oddiy qatorlar) — ICHI tahrirlanmaydi: tarkib sotuv
    paytidagi suratdan, ichidagi «ayir» tovarlari shu farqqa omborga qaytadi / chiqadi;
  * to'plamlar faqat `?bundles=1` bilan so'ragan kassaga boradi (eski kassa sotib yubormasin);
  * fiskal bo'linish (`split`) — bir xil foizda, jami aynan to'plam narxiga teng.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \\
        uv run python -m unittest tests.test_product_bundles -v
"""
import json
import os
import random
import unittest
import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")
D = Decimal


class SplitTests(unittest.TestCase):
    """Fiskal bo'linish — sof hisob (kassadagi `bundle_split.dart` bilan bir xil natija)."""

    def lines(self, *rows):
        from apps.product.bundles import SplitLine

        return [SplitLine(key=i + 1, quantity=D(str(q)), unit_price=D(str(p))) for i, (q, p) in enumerate(rows)]

    def test_equal_prices_are_kept(self):
        from apps.product.bundles import split

        out = split(D("45000"), self.lines((2, 10000), (1, 15000), (1, 10000)))
        self.assertEqual([(r.price, r.discount) for r in out],
                         [(D("20000.00"), D("0.00")), (D("15000.00"), D("0.00")), (D("10000.00"), D("0.00"))])

    def test_cheaper_set_is_a_discount_in_the_same_share(self):
        """Tovarlar 105 000, to'plam 100 000 — 5 000 chegirma hamma tovarga bir xil foizda (~4,76%)."""
        from apps.product.bundles import split

        out = split(D("100000"), self.lines((2, 10000), (1, 15000), (3, 20000), (1, 10000)))
        self.assertEqual([r.price for r in out], [D("20000.00"), D("15000.00"), D("60000.00"), D("10000.00")])
        self.assertEqual([r.discount for r in out], [D("952.38"), D("714.28"), D("2857.15"), D("476.19")])
        self.assertEqual(sum(r.net for r in out), D("100000.00"))

    def test_dearer_set_is_a_markup_in_the_same_share(self):
        """Tovarlar 90 000, to'plam 100 000 — 10 000 ustama narxga qo'shiladi (~11,1%), chegirma yo'q."""
        from apps.product.bundles import split

        out = split(D("100000"), self.lines((2, 10000), (1, 20000), (1, 50000)))
        self.assertEqual([r.price for r in out], [D("22222.22"), D("22222.22"), D("55555.56")])
        self.assertTrue(all(r.discount == 0 for r in out))
        self.assertEqual(sum(r.net for r in out), D("100000.00"))

    def test_line_discount_is_spread_too(self):
        from apps.product.bundles import split

        out = split(D("90000"), self.lines((2, 10000), (1, 20000), (1, 50000)), discount=D("9000"))
        self.assertEqual([r.discount for r in out], [D("2000.00"), D("2000.00"), D("5000.00")])
        self.assertEqual(sum(r.net for r in out), D("81000.00"))

    def test_totals_always_match_and_nothing_goes_negative(self):
        from apps.product.bundles import SplitLine, split

        rng = random.Random(20261204)
        for _ in range(400):
            lines = [SplitLine(key=i, quantity=D(rng.choice(["1", "2", "3", "0.5", "1.250"])),
                               unit_price=D(rng.choice([0, 1, 990, 5000, 12500, 99999, 250000])))
                     for i in range(rng.randint(1, 7))]
            total = D(rng.choice([1, 100, 9990, 100000, 333333, 1000000])) + D(rng.randint(0, 99)) / 100
            discount = (total * D(rng.choice([0, 0, 5, 50, 100])) / 100).quantize(D("0.01"))
            out = split(total, lines, discount=discount)
            self.assertEqual(len(out), len(lines))
            self.assertEqual(sum(r.net for r in out), total - discount, (total, discount, lines))
            for r in out:
                self.assertGreaterEqual(r.price, 0)
                self.assertGreaterEqual(r.discount, 0)
                self.assertLessEqual(r.discount, r.price)

    def test_missing_prices_fall_back_to_quantity_shares(self):
        from apps.product.bundles import split

        out = split(D("30000"), self.lines((2, 0), (1, 0)))
        self.assertEqual([r.price for r in out], [D("20000.00"), D("10000.00")])

    def test_shared_vectors_match_the_till(self):
        """Kassa (`lib/app/services/set_split.dart`) va server bir xil natija berishi shart: shu fayl kassa repo'sida
        ham bor (`test/fixtures/set_split_vectors.json`) — ikkalasi o'z hisobini u bilan solishtiradi. Qoida o'zgarsa
        fayl qayta yaratiladi va IKKALA repo'ga qo'yiladi."""
        import pathlib

        from apps.product.bundles import SplitLine, split

        cases = json.loads((pathlib.Path(__file__).parent / "data" / "bundle_split_vectors.json").read_text())
        self.assertGreater(len(cases), 50)
        for case in cases:
            lines = [SplitLine(key=row["key"], quantity=D(row["quantity"]), unit_price=D(row["unit_price"]))
                     for row in case["lines"]]
            got = split(D(case["total"]) / 100, lines, discount=D(case["discount"]) / 100)
            self.assertEqual([{"key": r.key, "price": int(r.price * 100), "discount": int(r.discount * 100)} for r in got],
                             case["out"], case)

    def test_mode_names(self):
        from apps.product.bundles import ADD, SUBTRACT, parse_mode

        self.assertEqual([parse_mode(v) for v in (None, "", "subtract", "AYIR", "Add", "qo'sh", "QOSH")],
                         [SUBTRACT, SUBTRACT, SUBTRACT, SUBTRACT, ADD, ADD, ADD])
        with self.assertRaises(ValueError):
            parse_mode("bron")


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class MoneyTests(unittest.TestCase):
    """Ichidagi tovarning puli (`unit_price` / `price` / `discount` / `amount`) — surat, javob, 1C hujjati, qaytarish
    (bazasiz)."""

    def parts(self):
        from apps.product.bundles import Part

        return [Part(product_id=1, quantity=D("2.000"), mode="SUBTRACT", name="A", external_id="A-1", unit="dona"),
                Part(product_id=2, quantity=D("1.000"), mode="ADD", name="B", external_id="B-1", unit="dona")]

    def test_stamp_names_the_line_sum_amount_like_an_ordinary_line(self):
        from apps.product.bundles import for_1c, snapshot

        snap = snapshot(self.parts(), [{"product_id": 1, "price": "60000.00", "discount": "6000.00"},
                                       {"product_id": 2, "price": "40000.00", "discount": 0}])
        self.assertEqual([(i["price"], i["discount"], i["amount"]) for i in snap["items"]],
                         [("60000.00", "6000.00", "60000.00"), ("40000.00", "0", "40000.00")])
        # 1C hujjatida: `amount` + `discount` va `price` — BIR DONA narxi (suratdagi qator summasi emas)
        rows = for_1c(snap, 3)["bundle_items"]
        self.assertEqual([(r["total_quantity"], r["price"], r["amount"], r["discount"]) for r in rows],
                         [("6.000", "10000.00", "60000.00", "6000.00"), ("3.000", "13333.33", "40000.00", "0")])
        bare = snapshot(self.parts())                                        # kassa yubormagan — pul kalitlari yo'q
        self.assertTrue(all(not {"price", "discount", "amount", "unit_price"} & set(i) for i in bare["items"]))
        self.assertEqual(set(for_1c(bare, 1)["bundle_items"][0]),
                         {"product_id", "product_external_id", "quantity", "total_quantity", "mode"})

    def test_till_unit_price_is_kept_and_goes_to_1c(self):
        """`unit_price` — tovarning o'z narxi (bir dona): kassa yuborgani saqlanadi, 1C hujjatiga boradi; `price`
        (qator summasi — kassa kontrakti) o'zgarmaydi. Buzuq son sotuvni yiqitmaydi — shu kalit yozilmaydi, xolos."""
        from apps.product.bundles import for_1c, snapshot

        snap = snapshot(self.parts(), [{"product_id": 1, "unit_price": "10000.00", "price": "66000.00", "discount": "0.00"},
                                       {"product_id": "2", "unit_price": 20000, "price": "44000.00", "discount": 0}])
        self.assertEqual([(i["unit_price"], i["price"], i["amount"]) for i in snap["items"]],
                         [("10000.00", "66000.00", "66000.00"), ("20000", "44000.00", "44000.00")])
        rows = for_1c(snap, 3)["bundle_items"]
        self.assertEqual([(r["total_quantity"], r["unit_price"], r["amount"]) for r in rows],
                         [("6.000", "10000.00", "66000.00"), ("3.000", "20000", "44000.00")])
        # qimmat to'plam: ustama `amount` ichida — `amount` > `total_quantity` × `unit_price`; 1C dagi `price` —
        # bir dona narxi ustama BILAN (do'kon narxi 10 000 → 11 000), `total_quantity` × `price` = `amount`
        self.assertGreater(D(rows[0]["amount"]), D(rows[0]["total_quantity"]) * D(rows[0]["unit_price"]))
        self.assertEqual([r["price"] for r in rows], ["11000.00", "14666.67"])
        self.assertEqual(D(rows[0]["total_quantity"]) * D(rows[0]["price"]), D(rows[0]["amount"]))
        odd = snapshot(self.parts(), [{"product_id": 1, "unit_price": "axlat", "price": "NaN", "discount": "Infinity"},
                                      {"product_id": 2, "unit_price": 0, "price": "5"}, {"product_id": "x", "price": "1"},
                                      {"unit_price": 5}, {"product_id": 1, "unit_price": -3}])
        self.assertEqual([{k: i[k] for k in ("unit_price", "price", "discount", "amount") if k in i} for i in odd["items"]],
                         [{}, {"price": "5", "amount": "5"}])

    def test_response_adds_the_total_quantity_and_old_amount_and_keeps_the_stamp(self):
        from apps.product.bundles import for_response

        old = {"v": 1, "items": [{"product_id": 1, "quantity": "2.000", "price": "60000.00", "discount": "6000.00"},
                                 {"product_id": 2, "quantity": "0.250", "unit_price": "100", "mode": "ADD"},
                                 {"product_id": 3, "quantity": "axlat"}, "axlat"]}
        out = for_response(old, D("3.000"))
        self.assertEqual(out["items"], [
            {"product_id": 1, "quantity": "2.000", "total_quantity": "6.000", "price": "60000.00", "discount": "6000.00",
             "amount": "60000.00"},
            {"product_id": 2, "quantity": "0.250", "total_quantity": "0.750", "mode": "ADD", "unit_price": "100"},
            {"product_id": 3, "quantity": "axlat"}, "axlat"])
        # o'qishga qulay tartib: miqdor → jami miqdor → bir dona narxi → qator summasi → chegirma → summa
        self.assertEqual(list(out["items"][0]), ["product_id", "quantity", "total_quantity", "price", "discount", "amount"])
        self.assertEqual(list(out["items"][1]), ["product_id", "quantity", "total_quantity", "mode", "unit_price"])
        self.assertEqual(old["items"][0], {"product_id": 1, "quantity": "2.000", "price": "60000.00", "discount": "6000.00"})
        # qaytarish: eski suratga `amount` QO'SHILMAYDI (u yerda `price` butun sotuv qatoriniki)
        back = for_response(old, 1, old_amount=False)["items"][0]
        self.assertEqual((back["total_quantity"], "amount" in back), ("2.000", False))
        for odd in (None, {}, {"items": None}, {"items": "x"}):
            self.assertIs(for_response(odd, 1), odd)
        self.assertNotIn("total_quantity", for_response(old, "axlat")["items"][0])       # buzuq miqdor javobni yiqitmaydi

    def test_price_for_1c_is_one_unit_with_the_set_rule(self):
        """Egasining talabi (2026-12-07): 1C o'qiydigan joyda ichidagi tovarning `price` i — BIR DONA narxi, to'plam
        qoidasi bilan: qimmat to'plamda ustama narx ichida, arzonda do'kon narxi (farq `discount` da)."""
        from apps.product.bundles import for_response, sold_unit_price

        dearer = {"unit_price": "10000.00", "amount": "24000.00", "discount": "0.00"}
        cheaper = {"unit_price": "10000.00", "amount": "20000.00", "discount": "1818.18"}
        self.assertEqual((sold_unit_price(dearer, "2.000"), sold_unit_price(cheaper, 2)), ("12000.00", "10000.00"))
        self.assertEqual(sold_unit_price({"amount": "18181.82"}, "6.000"), "3030.30")       # do'kon narxi noma'lum — bo'linadi
        # mayda tortma miqdor: 0.001 × 12 345.67 = 12.35 — bo'lish 12 350 berardi; narx do'konniki bo'lib qoladi
        self.assertEqual(sold_unit_price({"unit_price": "12345.67", "amount": "12.35"}, "0.001"), "12345.67")
        for row, total in (({}, 1), ({"amount": "5"}, 0), ({"amount": "axlat"}, 1), ({"amount": "5"}, "x"), ({"amount": None}, 1)):
            self.assertIsNone(sold_unit_price(row, total))

        snap = {"v": 1, "items": [
            {"product_id": 1, "quantity": "2.000", "unit_price": "10000.00", "price": "72000.00", "discount": "0.00", "amount": "72000.00"},
            {"product_id": 2, "quantity": "1.000", "price": "30000.00", "discount": "500.00"},      # eski sotuv: `amount` yo'q
            {"product_id": 3, "quantity": "1.000"}]}                                                # pul bo'linmagan
        till = for_response(snap, 3)["items"]                    # kassa o'qiydigan javob: `price` — qator summasi, avvalgidek
        self.assertEqual([i.get("price") for i in till], ["72000.00", "30000.00", None])
        onec = for_response(snap, 3, onec=True)["items"]
        self.assertEqual([(i["total_quantity"], i.get("price"), i.get("amount")) for i in onec],
                         [("6.000", "12000.00", "72000.00"), ("3.000", "10000.00", "30000.00"), ("3.000", None, None)])
        self.assertEqual(snap["items"][0]["price"], "72000.00")                       # saqlangan surat o'zgarmaydi
        # qaytarish: `amount` yo'q eski qatorda `price` butun SOTUV qatoriniki — bir dona narxiga aylantirilmaydi
        back = for_response(snap, 1, old_amount=False, onec=True)["items"]
        self.assertEqual([(i.get("price"), "amount" in i) for i in back], [("36000.00", True), ("30000.00", False), (None, False)])

    def test_edited_set_line_keeps_its_contents_and_splits_the_new_money(self):
        """Tahrir (2026-12-08): to'plam soni / summasi o'zgarsa tarkib o'sha qoladi, pul yangi summaga qayta bo'linadi."""
        from apps.product.bundles import SplitLine, for_edit, split

        sold = {"v": 1, "items": [
            {"product_id": 1, "name": "A", "quantity": "2.000", "mode": "SUBTRACT", "unit_price": "10000.00",
             "price": "200000.00", "discount": "18181.82", "amount": "200000.00"},
            {"product_id": 2, "name": "B", "quantity": "1.000", "mode": "ADD", "unit_price": "35000.00",
             "price": "350000.00", "discount": "31818.18", "amount": "350000.00"}]}            # 10 ta to'plam, 50 000 dan
        one = for_edit(sold, old_quantity=10, quantity=1, amount=D("50000"), discount=0)
        want = split(D("50000"), [SplitLine(key=1, quantity=D("2"), unit_price=D("10000")),
                                  SplitLine(key=2, quantity=D("1"), unit_price=D("35000"))], 0)
        self.assertEqual([(i["price"], i["discount"], i["amount"]) for i in one["items"]],
                         [(str(w.price), str(w.discount), str(w.price)) for w in want])
        self.assertEqual(sum(D(i["amount"]) - D(i["discount"]) for i in one["items"]), D("50000"))
        # tarkib, miqdor, rejim va do'kon narxi o'zgarmaydi; saqlangan surat ham
        keep = ("product_id", "name", "quantity", "mode", "unit_price")
        self.assertEqual([{k: i[k] for k in keep} for i in one["items"]], [{k: i[k] for k in keep} for i in sold["items"]])
        self.assertEqual(sold["items"][0]["price"], "200000.00")
        # chegirma ham shu ulushda; qimmat to'plamda ustama narx ichida
        cut = for_edit(sold, old_quantity=10, quantity=3, amount=D("150000"), discount=D("6000"))
        self.assertEqual(sum(D(i["amount"]) - D(i["discount"]) for i in cut["items"]), D("144000"))
        dear = for_edit(sold, old_quantity=10, quantity=1, amount=D("66000"), discount=0)["items"]
        self.assertEqual([(i["amount"], i["discount"]) for i in dear], [("24000.00", "0.00"), ("42000.00", "0.00")])
        # eski surat (`unit_price` yo'q): ulushlar sotilgan summadan — 2 : 3,5 nisbat saqlanadi, narx o'ylab topilmaydi
        old = {"v": 1, "items": [{k: v for k, v in i.items() if k not in ("unit_price", "amount")} for i in sold["items"]]}
        again = for_edit(old, old_quantity=10, quantity=1, amount=D("55000"), discount=0)["items"]
        self.assertEqual([(i["price"], i["discount"], "unit_price" in i) for i in again],
                         [("20000.00", "0.00", False), ("35000.00", "0.00", False)])
        # pulsiz surat — o'zi; buzuq surat tahrirni yiqitmaydi, noto'g'ri pul esa qolmaydi
        bare = {"v": 1, "items": [{"product_id": 1, "quantity": "2.000"}]}
        self.assertIs(for_edit(bare, old_quantity=1, quantity=2, amount=1, discount=0), bare)
        self.assertIsNone(for_edit(None, old_quantity=1, quantity=2, amount=1))
        broken = for_edit({"v": 1, "items": [{"product_id": 1, "quantity": "axlat", "price": "5", "discount": "0", "amount": "5"}]},
                          old_quantity=1, quantity=2, amount=D("10"))
        self.assertEqual(broken["items"], [{"product_id": 1, "quantity": "axlat"}])

    def test_return_stamp_shares_what_came_back_exactly(self):
        from apps.product.bundles import for_return

        sold = {"v": 1, "items": [{"product_id": 1, "quantity": "2.000", "mode": "SUBTRACT", "price": "20000.00", "discount": "952.38"},
                                  {"product_id": 2, "quantity": "1.000", "mode": "SUBTRACT", "price": "15000.00", "discount": "714.28"},
                                  {"product_id": 3, "quantity": "3.000", "mode": "ADD", "price": "60000.00", "discount": "2857.15"},
                                  {"product_id": 4, "quantity": "1.000", "mode": "SUBTRACT", "price": "10000.00", "discount": "476.19"}]}
        back = for_return(sold, D("33333.33"))                                # 3 ta to'plamdan 1 tasi
        self.assertEqual([(i["price"], i["discount"], i["amount"]) for i in back["items"]],
                         [("6349.21", "0.00", "6349.21"), ("4761.90", "0.00", "4761.90"),
                          ("19047.62", "0.00", "19047.62"), ("3174.60", "0.00", "3174.60")])
        self.assertEqual(sum(D(i["amount"]) for i in back["items"]), D("33333.33"))
        self.assertEqual([(i["product_id"], i["quantity"], i["mode"]) for i in back["items"]],
                         [(i["product_id"], i["quantity"], i["mode"]) for i in sold["items"]])   # tarkib — sotuvdagi
        self.assertEqual(sold["items"][0]["price"], "20000.00")               # sotuv surati o'zgarmaydi
        rng = random.Random(20261207)
        for _ in range(300):
            snap = {"v": 1, "items": [{"product_id": n, "quantity": "1.000", "price": str(rng.choice([0, 1, 990, 12500, 99999])),
                                       "discount": str(rng.choice([0, 0, 1, 500]))} for n in range(rng.randint(1, 6))]}
            total = D(rng.choice([0, 1, 9990, 100000, 333333])) + D(rng.randint(0, 99)) / 100
            out = for_return(snap, total)
            self.assertEqual(sum(D(i["amount"]) for i in out["items"]), total, (snap, total))
            self.assertTrue(all(D(i["amount"]) >= 0 and i["discount"] == "0.00" for i in out["items"]))

    def test_is_bundle_comes_right_before_bundle_and_follows_it(self):
        """Egasining talabi (2026-12-07): javobda avval `is_bundle`, keyin `bundle`. Qiymat doim `bundle` dan."""
        from apps.sale.schemas import ReturnItem1CResponse, ReturnItemResponse, SaleItem1CResponse, SaleItemResponse

        snap = {"v": 1, "items": [{"product_id": 1, "quantity": "1.000", "mode": "SUBTRACT"}]}
        for model in (SaleItemResponse, ReturnItemResponse, SaleItem1CResponse, ReturnItem1CResponse):
            for bundle, forged in ((snap, False), (None, True)):          # manbadagi `is_bundle` ga ishonilmaydi
                row = SimpleNamespace(id=1, sale_id=1, return_id=1, product_id=7, product_external_id=None,
                                      product_name="X", unit="dona", quantity=D("1"), price=D("5"), discount=D("0"),
                                      amount=D("5"), promotion_id=None, promotion_name=None, promo_discount=D("0"),
                                      price_cur=None, amount_cur=None, returned_quantity=D("0"), bundle=bundle,
                                      is_bundle=forged)
                out = model.model_validate(row).model_dump(mode="json")
                keys = list(out)
                self.assertEqual(keys.index("bundle") - keys.index("is_bundle"), 1, model.__name__)
                shown = bundle and {"v": 1, "items": [{"product_id": 1, "quantity": "1.000", "total_quantity": "1.000",
                                                       "mode": "SUBTRACT"}]}
                self.assertEqual((out["is_bundle"], out["bundle"]), (bundle is not None, shown))
            schema = model.model_json_schema(mode="serialization")        # hujjatda ham shu tartib, avvalgidek majburiy
            names = list(schema["properties"])
            self.assertEqual(names.index("bundle") - names.index("is_bundle"), 1)
            self.assertIn("is_bundle", schema["required"])
            self.assertNotIn("default", schema["properties"]["is_bundle"])

    def test_return_of_a_sale_without_money_invents_none(self):
        from apps.product.bundles import for_return

        bare = {"v": 1, "items": [{"product_id": 1, "quantity": "2.000", "mode": "SUBTRACT"}]}
        self.assertIs(for_return(bare, D("50000")), bare)
        self.assertIsNone(for_return(None, D("50000")))
        broken = {"v": 1, "items": [{"product_id": 1, "price": "axlat"}]}
        self.assertIs(for_return(broken, D("50000")), broken)                 # buzuq surat qaytarishni yiqitmaydi


class BundleTests(unittest.IsolatedAsyncioTestCase):
    async def new_db(self, tag: str) -> str:
        name = f"test_bundle_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin_engine.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    async def asyncSetUp(self):
        self.url = make_url(TEST_POSTGRES_URL).set(drivername="postgresql+asyncpg")
        self.env = patch.dict(os.environ, {
            "CONTROL_DATABASE_URL": self.url.render_as_string(hide_password=False),
            "PYTHON_DOTENV_DISABLED": "1",
        })
        self.env.start()
        self.addCleanup(self.env.stop)
        from config import tenancy
        import apps  # noqa: F401
        import app  # noqa: F401

        self.tenancy = tenancy
        self.admin_engine = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.databases: list[str] = []
        tenancy.rebind_control(await self.new_db("ctl"))
        await tenancy.ensure_control_schema()
        self.tid = (await tenancy.create_tenant("Sovg'a Market", db_url=await self.new_db("tenant"))).id
        tenancy.set_current_tenant(self.tid)
        from apps.branch.models import Branch
        from apps.product.models import Price, Product
        from apps.user.models import UserType
        from apps.warehouse.models import Stock, Warehouse

        async with tenancy.tenant_session(self.tid) as s:
            branch = Branch(name="Markaz", company_id=self.tid, external_id="F-01")
            s.add(branch)
            await s.flush()
            wh = Warehouse(name="Asosiy", external_id="WH-1", branch_id=branch.id, company_id=self.tid, is_main=True)
            s.add(wh)
            goods = {
                "SNICK": dict(name="Snickers", price="10000", stock="100"),
                "BOUNTY": dict(name="Bounty", price="15000", stock="50"),
                "TOY": dict(name="O'yinchoq", price="20000", stock="0"),
                "MARKED": dict(name="Sigaret", price="30000", stock="10", is_marked=True),
                "NOPRICE": dict(name="Narxsiz", price=None, stock="10"),
                "NOMXIK": dict(name="Kodsiz", price="1000", stock="10", mxik=None),
                "FEW": dict(name="Kam qolgan", price="4000", stock="1"),
                "FREE": dict(name="Minusga ruxsat", price="4000", stock="1", allow_negative=True),
            }
            self.pid: dict[str, int] = {}
            await s.flush()
            for code, g in goods.items():
                p = Product(name=g["name"], external_id=code, unit="dona", company_id=None, vat_rate=D("12"),
                            mxik_code=g.get("mxik", "10202001001000000"), is_marked=bool(g.get("is_marked")),
                            allow_negative=bool(g.get("allow_negative")))
                s.add(p)
                await s.flush()
                self.pid[code] = p.id
                if g["price"] is not None:
                    s.add(Price(product_id=p.id, branch_id=branch.id, company_id=self.tid, price=D(g["price"])))
                s.add(Stock(product_id=p.id, warehouse_id=wh.id, quantity=D(g["stock"])))
            await s.commit()
            self.branch_id, self.wh_id = branch.id, wh.id
        self.cashier = SimpleNamespace(id=1, company_id=self.tid, user_type=UserType.CASHIER, username="kassir",
                                       branch_id=self.branch_id)

    async def asyncTearDown(self):
        await self.tenancy.dispose_all()
        self.tenancy._tenant_cache.clear()
        self.tenancy._runtime_ensured.clear()
        async with self.admin_engine.connect() as conn:
            for name in self.databases:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await self.admin_engine.dispose()

    # ------------------------------------------------------------------ yordamchilar

    def session(self):
        return self.tenancy.tenant_session(self.tid)

    async def from_1c(self, entity: str, items: list[dict]):
        from apps.sync.services import apply_from_1c

        async with self.session() as s:
            result = await apply_from_1c(s, entity, items, default_company_id=self.tid, default_branch_id=None)
            await s.commit()
            return result

    def gift(self, quantity=20, items=None, **extra) -> dict:
        return {"external_id": "GIFT", "name": "Yangi yil sovg'asi", "barcodes": ["2900000000017"], "unit": "dona",
                "bundle": {"quantity": quantity, "warehouse_external_id": "WH-1",
                           "items": items if items is not None else [
                               {"product_external_id": "SNICK", "quantity": 2, "mode": "SUBTRACT"},
                               {"product_external_id": "BOUNTY", "quantity": 1},          # kalit yo'q — ayir
                               {"product_external_id": "TOY", "quantity": 1, "mode": "ADD"}]}, **extra}

    async def load_gift(self, price="50000", **kw):
        result = await self.from_1c("PRODUCT", [self.gift(**kw)])
        self.assertEqual(result.errors, [])
        if price is not None:
            await self.from_1c("PRICE", [{"product_external_id": "GIFT", "price": price, "branch_external_id": "F-01"}])
        async with self.session() as s:
            from apps.product.models import Product
            self.gift_id = (await s.execute(select(Product.id).where(Product.external_id == "GIFT"))).scalar_one()
        return result

    async def stock(self, code: str) -> Decimal:
        from apps.warehouse.models import Stock

        pid = self.gift_id if code == "GIFT" else self.pid[code]
        async with self.session() as s:
            return D((await s.execute(select(Stock.quantity).where(
                Stock.product_id == pid, Stock.warehouse_id == self.wh_id))).scalar_one_or_none() or 0)

    async def band(self, code: str) -> Decimal:
        from apps.product import bundles

        async with self.session() as s:
            held = await bundles.reserved(s, product_ids=[self.pid[code]])
        return held.get((self.pid[code], self.wh_id), D("0"))

    async def catalog(self, *, bundles=True, updated_after=None, agent=None):
        from apps.sync.routes import get_catalog

        request = SimpleNamespace(headers={"user-agent": agent} if agent else {})
        async with self.session() as s:
            res = await get_catalog(request=request, session=s, current_user=self.cashier, updated_after=updated_after,
                                    warehouse_id=None, limit=1000, offset=0, after_id=None, bundles=bundles)
            return res.model_dump(mode="json")

    async def sell(self, external_id="S-1", *, code="GIFT", quantity=1, price=50000, discount=0, bundle_items=None,
                   apply_stock=True):
        from apps.sale.schemas import SaleCreate
        from apps.sale.services import create_sale_idempotent

        pid = self.gift_id if code == "GIFT" else self.pid[code]
        amount = D(price) * D(quantity)
        line = {"product_id": pid, "quantity": quantity, "price": price, "discount": discount, "amount": str(amount)}
        if bundle_items is not None:
            line["bundle_items"] = bundle_items
        data = SaleCreate(external_id=external_id, warehouse_id=self.wh_id, total_amount=str(amount - D(discount)),
                          discount_amount=discount, items=[line],
                          payments=[{"payment_type": "CASH", "amount": str(amount - D(discount))}])
        async with self.session() as s:
            sale, created = await create_sale_idempotent(s, data, cashier_id=None, company_id=self.tid,
                                                         cashier_branch_id=self.branch_id, apply_stock=apply_stock)
            await s.commit()
            return sale.id, created

    async def queued(self, external_id: str) -> dict:
        from apps.sync.models import SyncQueue

        async with self.session() as s:
            row = (await s.execute(select(SyncQueue).where(SyncQueue.external_id == external_id)
                                   .order_by(SyncQueue.id.desc()))).scalars().first()
            return json.loads(row.payload)

    # ------------------------------------------------------------------ 1C dan yuklash va band

    async def test_set_is_loaded_and_its_items_are_held_back(self):
        from apps.product.models import Product, ProductBundleItem

        result = await self.load_gift()
        self.assertEqual((result.created, result.warnings), (1, []))
        async with self.session() as s:
            gift = (await s.execute(select(Product).where(Product.id == self.gift_id))).scalar_one()
            rows = (await s.execute(select(ProductBundleItem.product_id, ProductBundleItem.quantity,
                                           ProductBundleItem.mode).where(ProductBundleItem.bundle_id == gift.id)
                                    .order_by(ProductBundleItem.position))).all()
        self.assertTrue(gift.is_bundle)
        self.assertEqual([tuple(r) for r in rows], [(self.pid["SNICK"], D("2.000"), "SUBTRACT"),
                                                    (self.pid["BOUNTY"], D("1.000"), "SUBTRACT"),
                                                    (self.pid["TOY"], D("1.000"), "ADD")])
        self.assertEqual(await self.stock("GIFT"), D("20"))
        # ombor raqami o'zgarmagan, band alohida: 20 × 2 va 20 × 1; «qo'sh» tovari bandsiz
        self.assertEqual((await self.stock("SNICK"), await self.band("SNICK")), (D("100"), D("40")))
        self.assertEqual((await self.stock("BOUNTY"), await self.band("BOUNTY")), (D("50"), D("20")))
        self.assertEqual((await self.stock("TOY"), await self.band("TOY")), (D("0"), D("0")))
        # o'sha paket qayta kelsa — hech narsa takrorlanmaydi
        again = await self.from_1c("PRODUCT", [self.gift()])
        self.assertEqual((again.errors, await self.stock("GIFT"), await self.band("SNICK")), ([], D("20"), D("40")))
        # son kamaysa band o'zi bo'shaydi; «qo'sh» tovariga tegilmaydi
        await self.from_1c("PRODUCT", [self.gift(quantity=5)])
        self.assertEqual((await self.stock("GIFT"), await self.band("SNICK"), await self.stock("TOY")),
                         (D("5"), D("10"), D("0")))

    async def test_till_sees_stock_minus_the_held_part(self):
        await self.load_gift()
        body = await self.catalog()
        stocks = {s["product_id"]: s for s in body["stocks"]}
        self.assertEqual((stocks[self.pid["SNICK"]]["quantity"], stocks[self.pid["SNICK"]]["reserved"]),
                         ("60.000", "40.000"))
        self.assertEqual((stocks[self.pid["TOY"]]["quantity"], stocks[self.pid["TOY"]]["reserved"]), ("0.000", None))
        self.assertEqual(stocks[self.gift_id]["quantity"], "20.000")
        gift = {p["id"]: p for p in body["products"]}[self.gift_id]
        self.assertTrue(gift["is_bundle"])
        self.assertEqual([(i["product_id"], i["quantity"], i["mode"]) for i in gift["bundle"]["items"]],
                         [(self.pid["SNICK"], "2.000", "SUBTRACT"), (self.pid["BOUNTY"], "1.000", "SUBTRACT"),
                          (self.pid["TOY"], "1.000", "ADD")])
        plain = {p["id"]: p for p in body["products"]}[self.pid["SNICK"]]
        self.assertEqual((plain["is_bundle"], plain["bundle"]), (False, None))

    async def test_old_till_never_gets_the_set_but_gets_the_held_stock(self):
        before = datetime.now() - timedelta(seconds=1)
        await self.load_gift()
        full = await self.catalog(bundles=False)
        self.assertNotIn(self.gift_id, {p["id"] for p in full["products"]})
        self.assertEqual({s["product_id"]: s["quantity"] for s in full["stocks"]}[self.pid["SNICK"]], "60.000")
        delta = await self.catalog(bundles=False, updated_after=before)
        row = {p["id"]: p for p in delta["products"]}[self.gift_id]
        self.assertEqual((row["is_active"], row["is_bundle"], row["bundle"]), (False, False, None))   # kassa yashiradi
        # MXManager (etiketka) to'plamni oladi — sotmaydi
        manager = await self.catalog(bundles=False, agent="MXManager-scale/1.0")
        self.assertTrue({p["id"]: p for p in manager["products"]}[self.gift_id]["is_bundle"])

    async def test_delta_brings_the_item_stock_when_only_the_set_count_changed(self):
        from apps.warehouse.models import Stock

        await self.load_gift()
        # tovar qatori ATAYLAB eski: faqat to'plamning soni o'zgaradi (masalan 1C STOCK bilan)
        old = datetime.now() - timedelta(days=3)
        async with self.session() as s:
            await s.execute(text("UPDATE stocks SET updated_at = :t, created_at = :t"), {"t": old})
            await s.execute(text("UPDATE product_bundle_items SET updated_at = :t, created_at = :t"), {"t": old})
            await s.execute(text("UPDATE products SET updated_at = :t, created_at = :t"), {"t": old})
            await s.commit()
        since = datetime.now() - timedelta(seconds=1)
        self.assertEqual((await self.catalog(updated_after=since))["stocks"], [])
        await self.from_1c("STOCK", [{"product_external_id": "GIFT", "warehouse_external_id": "WH-1", "quantity": 10}])
        async with self.session() as s:
            await s.execute(text("UPDATE stocks SET updated_at = :t WHERE product_id = :p"),
                            {"t": old, "p": self.pid["SNICK"]})
            await s.commit()
        got = {r["product_id"]: r["quantity"] for r in (await self.catalog(updated_after=since))["stocks"]}
        self.assertEqual(got[self.pid["SNICK"]], "80.000")                     # 100 − 10 × 2
        self.assertEqual(got[self.gift_id], "10.000")
        self.assertEqual(got.get(self.pid["TOY"], "0.000"), "0.000")           # «qo'sh» tovari — bandi yo'q

    # ------------------------------------------------------------------ rad etish

    async def test_bad_sets_are_refused_and_not_written_at_all(self):
        from apps.base.errors import explain_sync_error
        from apps.product.models import Product

        cases = {
            "BUNDLE_ITEM_MARKED": [{"product_external_id": "MARKED", "quantity": 1}],
            "BUNDLE_ITEM_NO_PRICE": [{"product_external_id": "NOPRICE", "quantity": 1}],
            "BUNDLE_ITEM_NO_MXIK": [{"product_external_id": "NOMXIK", "quantity": 1}],
            "BUNDLE_ITEM_NOT_FOUND": [{"product_external_id": "YOQ", "quantity": 1}],
            "BUNDLE_NESTED": [{"product_external_id": "GIFT", "quantity": 1}],
            "INVALID_QUANTITY": [{"product_external_id": "SNICK", "quantity": 0}],
            "BUNDLE_MODE_INVALID": [{"product_external_id": "SNICK", "quantity": 1, "mode": "bron"}],
            "BUNDLE_STOCK_SHORT": [{"product_external_id": "FEW", "quantity": 2, "mode": "SUBTRACT"}],
        }
        for code, items in cases.items():
            result = await self.from_1c("PRODUCT", [self.gift(items=items)])
            self.assertEqual(len(result.errors), 1, code)
            self.assertEqual(explain_sync_error(result.errors[0])["code"], code, result.errors[0])
            self.assertEqual((result.created, result.updated), (0, 0), code)
        async with self.session() as s:
            self.assertIsNone((await s.execute(select(Product.id).where(Product.external_id == "GIFT")))
                              .scalar_one_or_none(), "rad etilgan to'plamning o'zi ham yozilmaydi")
        # paketdagi boshqa tovarlar yozilaveradi
        result = await self.from_1c("PRODUCT", [self.gift(items=cases["BUNDLE_ITEM_MARKED"]),
                                                 {"external_id": "NEW", "name": "Yangi tovar"}])
        self.assertEqual((len(result.errors), result.created), (1, 1))
        # to'plam ichida to'plam: avval to'plam yuklanadi, keyin uni boshqa to'plamga solib bo'lmaydi
        await self.load_gift()
        box = {"external_id": "BOX", "name": "Katta quti", "bundle": {
            "quantity": 1, "warehouse_external_id": "WH-1", "items": [{"product_external_id": "GIFT", "quantity": 1}]}}
        self.assertEqual(explain_sync_error((await self.from_1c("PRODUCT", [box])).errors[0])["code"], "BUNDLE_NESTED")

    async def test_short_stock_is_accepted_with_a_warning_when_the_item_may_go_negative(self):
        items = [{"product_external_id": "FREE", "quantity": 2, "mode": "SUBTRACT"}]
        result = await self.from_1c("PRODUCT", [self.gift(quantity=3, items=items)])
        self.assertEqual(result.errors, [])
        self.assertEqual(len(result.warnings), 1)
        self.assertIn("bo'sh qoldiq yetmaydi (bor 1, kerak 6)", result.warnings[0])
        self.assertEqual(await self.band("FREE"), D("6"))
        # «qo'sh» kalitida qoldiq umuman tekshirilmaydi
        result = await self.from_1c("PRODUCT", [self.gift(quantity=500, items=[
            {"product_external_id": "FEW", "quantity": 3, "mode": "ADD"}])])
        self.assertEqual((result.errors, result.warnings), ([], []))
        self.assertEqual((await self.stock("FEW"), await self.band("FEW")), (D("1"), D("0")))

    async def test_items_already_held_by_another_set_are_not_counted_twice(self):
        """Bo'sh qoldiq = qoldiq − BOSHQA to'plamlardagi band: 50 ta bounty, 45 tasi band → 6 ta so'ralsa rad."""
        await self.load_gift(quantity=45, items=[{"product_external_id": "BOUNTY", "quantity": 1}])
        second = {"external_id": "GIFT-2", "name": "Ikkinchi", "bundle": {
            "quantity": 6, "warehouse_external_id": "WH-1", "items": [{"product_external_id": "BOUNTY", "quantity": 1}]}}
        result = await self.from_1c("PRODUCT", [second])
        self.assertIn("have 5, need 6", result.errors[0])
        second["bundle"]["quantity"] = 5
        self.assertEqual((await self.from_1c("PRODUCT", [second])).errors, [])
        self.assertEqual(await self.band("BOUNTY"), D("50"))

    # ------------------------------------------------------------------ sotuv

    async def test_sale_moves_the_set_and_its_held_items_and_is_stamped(self):
        from apps.sale.models import SaleItem
        from apps.warehouse.models import StockMovement

        await self.load_gift()
        split = [{"product_id": self.pid["SNICK"], "price": "18181.82", "discount": 0},
                 {"product_id": self.pid["BOUNTY"], "price": "13636.36", "discount": 0},
                 {"product_id": self.pid["TOY"], "price": "18181.82", "discount": 0},
                 {"product_id": 999999, "price": "1"}, "axlat"]                # buzuq qatorlar sotuvni rad etmaydi
        sale_id, created = await self.sell(quantity=3, bundle_items=split)
        self.assertTrue(created)
        self.assertEqual(await self.stock("GIFT"), D("17"))
        self.assertEqual(await self.stock("SNICK"), D("94"))                   # 3 × 2 chiqdi
        self.assertEqual(await self.stock("BOUNTY"), D("47"))
        self.assertEqual(await self.stock("TOY"), D("0"))                      # «qo'sh» — tegilmagan
        # bo'sh qoldiq o'zgarmagan: 100 − 40 = 60 edi, endi 94 − 34 = 60
        self.assertEqual(await self.band("SNICK"), D("34"))
        async with self.session() as s:
            item = (await s.execute(select(SaleItem).where(SaleItem.sale_id == sale_id))).scalar_one()
            notes = (await s.execute(select(StockMovement.product_id, StockMovement.quantity, StockMovement.note)
                                     .where(StockMovement.document_id == "S-1"))).all()
        snap = item.bundle
        from apps.sale.schemas import SaleItemResponse
        # javob = saqlangan surat (boshqa kassa qaytarishni shundan qiladi) + `total_quantity` (qator miqdori 3)
        shown = SaleItemResponse.model_validate(item).bundle["items"]
        self.assertEqual([{k: v for k, v in i.items() if k != "total_quantity"} for i in shown], snap["items"])
        self.assertEqual([i["total_quantity"] for i in shown], ["6.000", "3.000", "3.000"])
        self.assertTrue(all("total_quantity" not in i for i in snap["items"]))      # hisoblanadi, saqlanmaydi
        # eski kassa bir dona narxini yubormaydi — server sotuv paytidagi do'kon narxini yozadi
        self.assertEqual([D(i["unit_price"]) for i in snap["items"]], [D("10000"), D("15000"), D("20000")])
        self.assertEqual([(i["product_id"], i["quantity"], i["mode"], i.get("price")) for i in snap["items"]],
                         [(self.pid["SNICK"], "2.000", "SUBTRACT", "18181.82"),
                          (self.pid["BOUNTY"], "1.000", "SUBTRACT", "13636.36"),
                          (self.pid["TOY"], "1.000", "ADD", "18181.82")])
        # kassa yuborgan bo'linishga tegilmaydi; `amount` — o'sha qator summasi
        self.assertEqual([(i["amount"], i["discount"]) for i in snap["items"]],
                         [("18181.82", "0"), ("13636.36", "0"), ("18181.82", "0")])
        self.assertEqual({(pid, qty, note) for pid, qty, note in notes},
                         {(self.gift_id, D("-3.000"), None),
                          (self.pid["SNICK"], D("-6.000"), "To'plam ichida: Yangi yil sovg'asi"),
                          (self.pid["BOUNTY"], D("-3.000"), "To'plam ichida: Yangi yil sovg'asi")})
        # 1C ga bitta qator + tamg'a
        line = (await self.queued("S-1"))["items"]
        self.assertEqual(len(line), 1)
        self.assertEqual((line[0]["product_external_id"], line[0]["is_bundle"]), ("GIFT", True))
        self.assertEqual([(b["product_external_id"], b["quantity"], b["total_quantity"], b["mode"])
                          for b in line[0]["bundle_items"]],
                         [("SNICK", "2.000", "6.000", "SUBTRACT"), ("BOUNTY", "1.000", "3.000", "SUBTRACT"),
                          ("TOY", "1.000", "3.000", "ADD")])
        self.assertEqual([(b["amount"], b["discount"]) for b in line[0]["bundle_items"]],
                         [("18181.82", "0"), ("13636.36", "0"), ("18181.82", "0")])
        self.assertEqual([D(b["unit_price"]) for b in line[0]["bundle_items"]], [D("10000"), D("15000"), D("20000")])
        # `price` — bir dona narxi: `amount` ÷ `total_quantity` (suratdagi qator summasi 1C ga chiqmaydi)
        self.assertEqual([b["price"] for b in line[0]["bundle_items"]], ["3030.30", "4545.45", "6060.61"])

    async def test_till_unit_price_wins_over_the_shop_price(self):
        """Yangi kassa bir dona narxini o'zi yuboradi (oflayn sotuvda ham aniq) — server uni almashtirmaydi; yubormagan
        qatorigagina do'kon narxini qo'shadi."""
        from apps.sale.models import SaleItem

        await self.load_gift()
        sale_id, _ = await self.sell(bundle_items=[
            {"product_id": self.pid["SNICK"], "unit_price": "9000.00", "price": "18000.00", "discount": 0},
            {"product_id": self.pid["BOUNTY"], "price": "14000.00", "discount": 0},
            {"product_id": self.pid["TOY"], "unit_price": "18000.00", "price": "18000.00", "discount": 0}])
        async with self.session() as s:
            rows = (await s.execute(select(SaleItem.bundle).where(SaleItem.sale_id == sale_id))).scalar_one()["items"]
        self.assertEqual([(i["unit_price"], i["price"]) for i in rows[::2]], [("9000.00", "18000.00"), ("18000.00", "18000.00")])
        self.assertEqual((D(rows[1]["unit_price"]), rows[1]["price"]), (D("15000"), "14000.00"))

    async def test_server_splits_the_money_when_the_till_did_not(self):
        """Veb-kassa bo'linishni yubormaydi — server o'zi hisoblaydi: do'kon narxlari 20 000 + 15 000 + 20 000 = 55 000,
        to'plam 2 × 50 000 − 4 000 chegirma: har tovar o'z narxida, farq bir xil ulushda chegirma."""
        from apps.product.bundles import SplitLine, split
        from apps.sale.models import SaleItem
        from apps.sale.schemas import SaleItemResponse

        await self.load_gift()
        sale_id, _ = await self.sell(quantity=2, discount=4000)
        async with self.session() as s:
            item = (await s.execute(select(SaleItem).where(SaleItem.sale_id == sale_id))).scalar_one()
        rows = item.bundle["items"]
        want = split(D("100000"), [SplitLine(key=1, quantity=D("4"), unit_price=D("10000")),
                                   SplitLine(key=2, quantity=D("2"), unit_price=D("15000")),
                                   SplitLine(key=3, quantity=D("2"), unit_price=D("20000"))], D("4000"))
        self.assertEqual([(i["price"], i["discount"], i["amount"]) for i in rows],
                         [(str(w.price), str(w.discount), str(w.price)) for w in want])
        self.assertEqual([i["amount"] for i in rows], ["40000.00", "30000.00", "40000.00"])     # do'kon narxi × miqdor
        self.assertEqual(sum(D(i["amount"]) - D(i["discount"]) for i in rows), D("96000"))      # = qator amount − discount
        # ichidagi tovar oddiy qatordagidek o'qiladi: jami miqdor × bir dona narxi = summa (arzon to'plam — farq chegirmada)
        shown = SaleItemResponse.model_validate(item).bundle["items"]
        self.assertEqual([(i["total_quantity"], D(i["unit_price"])) for i in shown],
                         [("4.000", D("10000")), ("2.000", D("15000")), ("2.000", D("20000"))])
        self.assertTrue(all(D(i["total_quantity"]) * D(i["unit_price"]) == D(i["amount"]) for i in shown))
        self.assertEqual([D(i["unit_price"]) for i in rows], [D("10000"), D("15000"), D("20000")])      # suratda saqlangan
        sent = (await self.queued("S-1"))["items"][0]
        self.assertEqual((D(sent["amount"]), D(sent["discount"])), (D("100000"), D("4000")))      # to'plam qatori o'zgarmagan
        self.assertEqual(sum(D(b["amount"]) - D(b["discount"]) for b in sent["bundle_items"]), D("96000"))
        self.assertEqual([D(b["unit_price"]) for b in sent["bundle_items"]], [D("10000"), D("15000"), D("20000")])
        # arzon to'plam: 1C dagi `price` — do'kon narxining o'zi, farq `discount` da; miqdor × narx = summa
        self.assertEqual([b["price"] for b in sent["bundle_items"]], ["10000.00", "15000.00", "20000.00"])
        self.assertTrue(all(D(b["total_quantity"]) * D(b["price"]) == D(b["amount"]) for b in sent["bundle_items"]))

    async def test_shop_price_is_picked_the_way_the_till_picks_it(self):
        from apps.branch.models import Branch
        from apps.product import bundles
        from apps.product.models import Price, Product

        async with self.session() as s:
            other = Branch(name="Ikkinchi", company_id=self.tid, external_id="F-02")
            s.add(other)
            await s.flush()
            ids = {}
            for code in ("OWN", "OTHER", "COMPANY", "GLOBAL", "NONE"):
                p = Product(name=code, external_id=f"P-{code}", unit="dona", company_id=None)
                s.add(p)
                await s.flush()
                ids[code] = p.id
            s.add_all([
                Price(product_id=ids["OWN"], branch_id=self.branch_id, company_id=self.tid, price=D("100")),
                Price(product_id=ids["OWN"], branch_id=other.id, company_id=self.tid, price=D("200")),
                Price(product_id=ids["OWN"], company_id=self.tid, price=D("300")),
                Price(product_id=ids["OTHER"], branch_id=other.id, company_id=self.tid, price=D("200")),
                Price(product_id=ids["OTHER"], company_id=self.tid, price=D("300")),
                Price(product_id=ids["COMPANY"], company_id=self.tid, price=D("300")),
                Price(product_id=ids["COMPANY"], price=D("400")),
                Price(product_id=ids["GLOBAL"], price=D("400")),
                Price(product_id=ids["NONE"], branch_id=self.branch_id, company_id=self.tid, price=D("0")),
            ])
            await s.flush()
            got = await bundles.shop_prices(s, ids.values(), company_id=self.tid, branch_id=self.branch_id)
        self.assertEqual(got, {ids["OWN"]: D("100"), ids["OTHER"]: D("200"), ids["COMPANY"]: D("300"),
                               ids["GLOBAL"]: D("400")})

    async def test_plain_sale_is_exactly_as_before(self):
        from apps.sale.models import SaleItem

        await self.load_gift()
        sale_id, _ = await self.sell("S-PLAIN", code="SNICK", quantity=2, price=10000)
        self.assertEqual(await self.stock("SNICK"), D("98"))
        line = (await self.queued("S-PLAIN"))["items"][0]
        self.assertNotIn("is_bundle", line)
        self.assertNotIn("bundle_items", line)
        async with self.session() as s:
            self.assertIsNone((await s.execute(select(SaleItem.bundle).where(SaleItem.sale_id == sale_id))).scalar_one())

    async def test_imported_sale_is_stamped_but_moves_no_stock(self):
        await self.load_gift()
        await self.sell("S-1C", apply_stock=False)
        self.assertEqual((await self.stock("GIFT"), await self.stock("SNICK")), (D("20"), D("100")))

    # ------------------------------------------------------------------ qaytarish, storno, tahrir

    async def do_return(self, external_id="R-1", quantity=1):
        from apps.sale.schemas import ReturnCreate
        from apps.sale.services import create_return_idempotent

        amount = D("50000") * D(str(quantity))
        data = ReturnCreate(external_id=external_id, sale_external_id="S-1", total_amount=str(amount), items=[
            {"product_id": self.gift_id, "quantity": quantity, "price": 50000, "amount": str(amount)}],
            payments=[{"payment_type": "CASH", "amount": str(amount)}])
        async with self.session() as s:
            ret, _ = await create_return_idempotent(s, data, cashier_id=None, company_id=self.tid)
            await s.commit()
            return ret.id

    async def test_only_whole_sets_come_back_and_bring_their_items(self):
        from fastapi import HTTPException

        from apps.sale.models import SaleReturn, SaleReturnItem
        from apps.sale.services import cancel_return

        await self.load_gift()
        await self.sell(quantity=3)
        with self.assertRaises(HTTPException) as ctx:
            await self.do_return("R-HALF", quantity="0.5")
        self.assertEqual(ctx.exception.detail["code"], "BUNDLE_RETURN_WHOLE")
        self.assertEqual(await self.stock("SNICK"), D("94"))
        return_id = await self.do_return(quantity=2)
        self.assertEqual((await self.stock("GIFT"), await self.stock("SNICK"), await self.stock("BOUNTY"),
                          await self.stock("TOY")), (D("19"), D("98"), D("49"), D("0")))
        line = (await self.queued("R-1"))["items"][0]
        self.assertEqual((line["is_bundle"], line["bundle_items"][0]["total_quantity"]), (True, "4.000"))
        # 3 tadan 2 tasi qaytdi: surat va 1C hujjati SHU qaytarishning pulini aytadi (100 000), sotuvnikini (150 000) emas
        self.assertEqual((sum(D(b["amount"]) for b in line["bundle_items"]), {b["discount"] for b in line["bundle_items"]}),
                         (D("100000"), {"0.00"}))
        async with self.session() as s:
            back = (await s.execute(select(SaleReturnItem.bundle).where(SaleReturnItem.return_id == return_id))).scalar_one()
            sold = (await s.execute(text("SELECT bundle FROM sale_items WHERE bundle IS NOT NULL"))).scalar_one()
        self.assertEqual([(i["price"], i["discount"]) for i in back["items"]], [(i["amount"], "0.00") for i in back["items"]])
        self.assertEqual(sum(D(i["amount"]) for i in back["items"]), D("100000"))
        self.assertEqual([i["unit_price"] for i in back["items"]], [i["unit_price"] for i in sold["items"]])
        self.assertEqual([D(b["unit_price"]) for b in line["bundle_items"]], [D("10000"), D("15000"), D("20000")])
        # 1C hujjatida `price` — bir dona uchun qaytgan summa (`amount` ÷ `total_quantity`, 2 xonagacha)
        self.assertEqual([D(b["price"]) for b in line["bundle_items"]],
                         [(D(b["amount"]) / D(b["total_quantity"])).quantize(D("0.01"), rounding="ROUND_HALF_UP") for b in line["bundle_items"]])
        self.assertEqual(sum(D(i["amount"]) - D(i["discount"]) for i in sold["items"]), D("150000"))    # sotuv surati o'zgarmagan
        async with self.session() as s:
            self.assertIsNotNone((await s.execute(select(SaleReturnItem.bundle)
                                                  .where(SaleReturnItem.return_id == return_id))).scalar_one())
            ret = (await s.execute(select(SaleReturn).where(SaleReturn.id == return_id))).scalar_one()
            await cancel_return(s, ret, cancelled_by="admin", company_id=self.tid)
            await s.commit()
        # qaytarish bekor qilindi — to'plam ham, ichidagi tovarlar ham qayta chiqdi
        self.assertEqual((await self.stock("GIFT"), await self.stock("SNICK"), await self.stock("BOUNTY")),
                         (D("17"), D("94"), D("47")))

    async def test_branch_data_marks_bundle_lines_and_counts_returns(self):
        """1C pull (`GET /branch-data/{kod}/sales`): to'plam qatorida `is_bundle: true`, oddiyda `false`; qaytarilgan
        miqdor haqiqiy (avval bu yo'lda doim 0 edi — 2026-12-05). Javob JSON i aynan 1C oladigani."""
        from apps.branch_data.routes import branch_sales
        from apps.sale.schemas import Sale1CResponse

        await self.load_gift()
        await self.sell(quantity=3)
        await self.sell("S-PLAIN", code="SNICK", price=10000)
        await self.do_return(quantity=2)
        async with self.session() as s:
            rows = await branch_sales("F-01", session=s, current_user=self.cashier, sale_status=None, synced_to_1c=None,
                                      has_debt=None, customer_id=None, date_from=None, date_to=None, skip=0, limit=100,
                                      mark_synced=True)
            data = [Sale1CResponse.model_validate(r, from_attributes=True).model_dump(mode="json") for r in rows]
        by_ext = {d["external_id"]: d["items"][0] for d in data}
        gift, plain = by_ext["S-1"], by_ext["S-PLAIN"]
        self.assertEqual((gift["is_bundle"], D(gift["returned_quantity"])), (True, D("2")))
        self.assertEqual([(i["total_quantity"], D(i["unit_price"])) for i in gift["bundle"]["items"]],      # 3 ta sotilgan
                         [("6.000", D("10000")), ("3.000", D("15000")), ("3.000", D("20000"))])
        # 1C o'qiydigan javobda `price` — BIR DONA narxi (arzon to'plam: do'kon narxi, farq `discount` da)
        self.assertEqual([(i["price"], i["amount"]) for i in gift["bundle"]["items"]],
                         [("10000.00", "60000.00"), ("15000.00", "45000.00"), ("20000.00", "60000.00")])
        self.assertEqual(sum(D(i["amount"]) - D(i["discount"]) for i in gift["bundle"]["items"]), D("150000"))
        # kassa o'qiydigan javob (`/sales/`) o'zgarmagan: `price` — qator summasi (fiskal qaytarish shundan bo'linadi)
        from apps.sale.schemas import SaleResponse
        till = next(SaleResponse.model_validate(r, from_attributes=True).model_dump(mode="json")
                    for r in rows if r.external_id == "S-1")["items"][0]["bundle"]["items"]
        self.assertEqual([i["price"] for i in till], ["60000.00", "45000.00", "60000.00"])
        self.assertEqual([{k: v for k, v in i.items() if k != "price"} for i in till],
                         [{k: v for k, v in i.items() if k != "price"} for i in gift["bundle"]["items"]])
        self.assertEqual((plain["is_bundle"], D(plain["returned_quantity"]), plain["bundle"]), (False, D("0"), None))
        # OpenAPI ham maydonni ko'rsatadi (1C dasturchisi hujjatdan ko'radi)
        import app as app_module
        schema = app_module.app.openapi()["components"]["schemas"]
        item_schema = next(v for k, v in schema.items() if k.startswith("SaleItemResponse"))
        self.assertIn("is_bundle", item_schema["properties"])

    async def test_branch_data_returns_mark_bundle_lines(self):
        """1C pull (`GET /branch-data/{kod}/returns`): qaytarish qatorida `is_bundle: true` va `bundle` surati —
        to'plam qaytarilgani oddiy tovardan ajraladi; oddiy qatorda `false` / `null` (avval bu maydonlar yo'q edi —
        2026-12-07). Javob JSON i aynan 1C oladigani."""
        from apps.branch_data.routes import branch_returns
        from apps.sale.schemas import Return1CResponse, ReturnResponse

        await self.load_gift()
        await self.sell(quantity=3)
        await self.sell("S-PLAIN", code="SNICK", price=10000)
        await self.do_return(quantity=2)
        # oddiy tovardan qaytarish — asl sotuvdan (S-PLAIN), to'plam tamg'asisiz
        from apps.sale.schemas import ReturnCreate
        from apps.sale.services import create_return_idempotent

        async with self.session() as s:
            await create_return_idempotent(s, ReturnCreate(
                external_id="R-PLAIN", sale_external_id="S-PLAIN", total_amount="10000", items=[
                    {"product_id": self.pid["SNICK"], "quantity": 1, "price": 10000, "amount": "10000"}],
                payments=[{"payment_type": "CASH", "amount": "10000"}]), cashier_id=None, company_id=self.tid)
            await s.commit()
        async with self.session() as s:
            rows = await branch_returns("F-01", session=s, current_user=self.cashier, synced_to_1c=None, skip=0,
                                        limit=100, mark_synced=True)
            data = [Return1CResponse.model_validate(r, from_attributes=True).model_dump(mode="json") for r in rows]
            till = [ReturnResponse.model_validate(r, from_attributes=True).model_dump(mode="json") for r in rows]
        by_ext = {d["external_id"]: d["items"][0] for d in data}
        gift, plain = by_ext["R-1"], by_ext["R-PLAIN"]
        # 1C javobida `price` — bir dona uchun qaytgan summa; kassa javobida (`/returns/`) avvalgidek `amount` ning o'zi
        parts = gift["bundle"]["items"]
        self.assertEqual([D(i["price"]) for i in parts],
                         [(D(i["amount"]) / D(i["total_quantity"])).quantize(D("0.01"), rounding="ROUND_HALF_UP") for i in parts])
        self.assertEqual(sum(D(i["amount"]) for i in parts), D("100000"))
        kept = next(d for d in till if d["external_id"] == "R-1")["items"][0]["bundle"]["items"]
        self.assertEqual([i["price"] for i in kept], [i["amount"] for i in kept])
        self.assertEqual([i["amount"] for i in kept], [i["amount"] for i in parts])
        self.assertEqual(gift["is_bundle"], True)
        self.assertIsNotNone(gift["bundle"])
        self.assertEqual({i["product_id"] for i in gift["bundle"]["items"]},
                         {self.pid["SNICK"], self.pid["BOUNTY"], self.pid["TOY"]})
        self.assertEqual([i["total_quantity"] for i in gift["bundle"]["items"]], ["4.000", "2.000", "2.000"])   # 2 ta qaytdi
        self.assertEqual((plain["is_bundle"], plain["bundle"]), (False, None))
        # OpenAPI ham maydonni ko'rsatadi (1C dasturchisi hujjatdan ko'radi)
        import app as app_module
        schema = app_module.app.openapi()["components"]["schemas"]
        item_schema = next(v for k, v in schema.items() if k.startswith("ReturnItem1CResponse"))
        self.assertIn("is_bundle", item_schema["properties"])
        self.assertIn("bundle", item_schema["properties"])

    async def edit(self, sale_id: int, changes: dict, *, source="ADMIN", reason="") -> dict:
        from apps.sale.models import Sale
        from apps.sale.services import update_sale

        async with self.session() as s:
            sale = (await s.execute(select(Sale).where(Sale.id == sale_id))).scalar_one()
            snap = await update_sale(s, sale, changes, changed_by="admin", source=source, reason=reason,
                                     company_id=self.tid)
            await s.commit()
            return snap

    async def lines(self, sale_id: int) -> dict:
        from apps.sale.models import SaleItem

        async with self.session() as s:
            rows = (await s.execute(select(SaleItem).where(SaleItem.sale_id == sale_id))).scalars().all()
            return {row.product_id: row for row in rows}

    async def test_set_count_is_edited_and_the_items_inside_follow(self):
        """Egasining talabi (2026-12-08): to'plamli chek tahrirlanadi — 1 ta o'rniga 10 ta urilgan to'plam 1 taga
        tuzatiladi: to'plam ham, ichidagi «ayir» tovarlari ham omborga qaytadi, pul qayta bo'linadi, 1C ga UPDATE."""
        from apps.sale.models import SaleRevision
        from apps.sale.schemas import SaleItemResponse
        from apps.sync.models import SyncOperation, SyncQueue
        from apps.warehouse.models import StockMovement

        await self.load_gift()
        sale_id, _ = await self.sell(quantity=10)
        self.assertEqual((await self.stock("GIFT"), await self.stock("SNICK"), await self.stock("BOUNTY")),
                         (D("10"), D("80"), D("40")))
        sold = (await self.lines(sale_id))[self.gift_id].bundle
        snap = await self.edit(sale_id, {"items": [{"product_id": self.gift_id, "quantity": 1, "price": 50000,
                                                    "amount": "50000"}]}, reason="10 ta emas, 1 ta")
        self.assertEqual((snap["no_change"], snap["revision"], D(snap["total_amount"])), (False, 1, D("50000")))
        self.assertEqual({"items", "total_amount"} <= set(snap["changed"]), True)
        # 9 ta to'plam va ichidagi «ayir» tovarlari qaytdi (9 × 2, 9 × 1); «qo'sh» tovariga tegilmadi; band ham mos
        self.assertEqual((await self.stock("GIFT"), await self.stock("SNICK"), await self.stock("BOUNTY"),
                          await self.stock("TOY")), (D("19"), D("98"), D("49"), D("0")))
        self.assertEqual(await self.band("SNICK"), D("38"))
        self.assertEqual(sorted((c["product_id"], D(c["delta"]), D(c["new_quantity"])) for c in snap["stock_changes"]),
                         sorted([(self.gift_id, D("9"), D("19")), (self.pid["SNICK"], D("18"), D("98")),
                                 (self.pid["BOUNTY"], D("9"), D("49"))]))
        self.assertEqual({c["product_id"]: c["product_external_id"] for c in snap["stock_changes"]},
                         {self.gift_id: "GIFT", self.pid["SNICK"]: "SNICK", self.pid["BOUNTY"]: "BOUNTY"})
        async with self.session() as s:
            moves = (await s.execute(select(StockMovement.product_id, StockMovement.quantity, StockMovement.note)
                                     .where(StockMovement.document_type == "SALE_EDIT"))).all()
            sent = [json.loads(row.payload) for row in (await s.execute(
                select(SyncQueue).where(SyncQueue.external_id == "S-1", SyncQueue.operation == SyncOperation.UPDATE)
                .order_by(SyncQueue.id))).scalars()]
            history = (await s.execute(select(SaleRevision).where(SaleRevision.sale_id == sale_id))).scalar_one()
        self.assertEqual({(pid, qty) for pid, qty, _ in moves},
                         {(self.gift_id, D("9.000")), (self.pid["SNICK"], D("18.000")), (self.pid["BOUNTY"], D("9.000"))})
        notes = {pid: note for pid, _, note in moves}
        self.assertIn("To'plam ichida: Yangi yil sovg'asi", notes[self.pid["SNICK"]])
        self.assertNotIn("To'plam ichida", notes[self.gift_id])
        # surat: tarkib AYNAN o'sha, pul yangi summaga bo'lingan
        line = (await self.lines(sale_id))[self.gift_id]
        keep = ("product_id", "external_id", "name", "unit", "quantity", "mode", "unit_price")
        self.assertEqual([{k: i.get(k) for k in keep} for i in line.bundle["items"]],
                         [{k: i.get(k) for k in keep} for i in sold["items"]])
        self.assertEqual(sum(D(i["amount"]) - D(i["discount"]) for i in line.bundle["items"]), D("50000"))
        self.assertEqual([i["amount"] for i in line.bundle["items"]], ["20000.00", "15000.00", "20000.00"])
        self.assertEqual([i["total_quantity"] for i in SaleItemResponse.model_validate(line).bundle["items"]],
                         ["2.000", "1.000", "1.000"])
        # 1C ga UPDATE: to'plam qatori belgi va YANGI tarkib miqdori bilan; tarixda oldingi holat ham
        self.assertEqual(len(sent), 1)
        item = sent[0]["items"][0]
        self.assertEqual((item["product_external_id"], item["quantity"], item["is_bundle"]), ("GIFT", "1.000", True))
        self.assertEqual([(b["product_external_id"], b["total_quantity"], b["price"], b["amount"]) for b in item["bundle_items"]],
                         [("SNICK", "2.000", "10000.00", "20000.00"), ("BOUNTY", "1.000", "15000.00", "15000.00"),
                          ("TOY", "1.000", "20000.00", "20000.00")])
        self.assertEqual([b["total_quantity"] for b in history.before["items"][0]["bundle_items"]],
                         ["20.000", "10.000", "10.000"])
        self.assertEqual([b["total_quantity"] for b in history.after["items"][0]["bundle_items"]],
                         ["2.000", "1.000", "1.000"])
        # yana tahrir — yuqoriga (1 → 3): ichidagilar yana chiqadi
        again = await self.edit(sale_id, {"items": [{"product_id": self.gift_id, "quantity": 3, "price": 50000,
                                                     "amount": "150000"}]})
        self.assertEqual(again["revision"], 2)
        self.assertEqual((await self.stock("GIFT"), await self.stock("SNICK"), await self.stock("BOUNTY")),
                         (D("17"), D("94"), D("47")))
        # hech narsa o'zgarmagan tahrir — yozilmaydi
        self.assertTrue((await self.edit(sale_id, {"items": [{"product_id": self.gift_id, "quantity": 3, "price": 50000,
                                                             "amount": "150000"}]}))["no_change"])

    async def test_plain_line_is_edited_next_to_a_set_and_the_set_is_not_touched(self):
        """To'plam bilan bir chekdagi oddiy tovar tahrirlanadi; to'plam qatori o'zgarmasa surati ham AYNAN o'sha
        (kassa yuborgan fiskal bo'linish), ichidagi tovarlarga harakat yozilmaydi."""
        from apps.sale.schemas import SaleCreate
        from apps.sale.services import create_sale_idempotent

        await self.load_gift()
        split = [{"product_id": self.pid["SNICK"], "unit_price": "10000.00", "price": "36363.64", "discount": 0},
                 {"product_id": self.pid["BOUNTY"], "unit_price": "15000.00", "price": "27272.73", "discount": 0},
                 {"product_id": self.pid["TOY"], "unit_price": "20000.00", "price": "36363.63", "discount": 0}]
        gift = {"product_id": self.gift_id, "quantity": 2, "price": 50000, "discount": 0, "amount": "100000"}
        data = SaleCreate(external_id="S-MIX", warehouse_id=self.wh_id, total_amount="130000", discount_amount=0,
                          items=[{**gift, "bundle_items": split},
                                 {"product_id": self.pid["SNICK"], "quantity": 3, "price": 10000, "amount": "30000"}],
                          payments=[{"payment_type": "CASH", "amount": "130000"}])
        async with self.session() as s:
            sale, _ = await create_sale_idempotent(s, data, cashier_id=None, company_id=self.tid,
                                                   cashier_branch_id=self.branch_id)
            await s.commit()
            sale_id = sale.id
        self.assertEqual((await self.stock("GIFT"), await self.stock("SNICK"), await self.stock("BOUNTY")),
                         (D("18"), D("93"), D("48")))                           # snikers: 2 × 2 ichida + 3 alohida
        before = (await self.lines(sale_id))[self.gift_id].bundle
        snap = await self.edit(sale_id, {"items": [gift, {"product_id": self.pid["SNICK"], "quantity": 1, "price": 10000,
                                                          "amount": "10000"}]})
        self.assertEqual([(c["product_id"], D(c["delta"])) for c in snap["stock_changes"]], [(self.pid["SNICK"], D("2"))])
        self.assertEqual((await self.stock("GIFT"), await self.stock("SNICK"), await self.stock("BOUNTY")),
                         (D("18"), D("95"), D("48")))
        rows = await self.lines(sale_id)
        self.assertEqual(rows[self.gift_id].bundle, before)                      # surat tegilmagan
        self.assertIsNone(rows[self.pid["SNICK"]].bundle)
        # bir tahrirda ikkalasi: to'plam 2 → 1 (snikers +2 qaytadi), alohida snikers 1 → 4 (−3 chiqadi)
        both = await self.edit(sale_id, {"items": [{**gift, "quantity": 1, "amount": "50000"},
                                                   {"product_id": self.pid["SNICK"], "quantity": 4, "price": 10000,
                                                    "amount": "40000"}]})
        self.assertEqual(sorted((c["product_id"], D(c["delta"])) for c in both["stock_changes"]),
                         sorted([(self.gift_id, D("1")), (self.pid["SNICK"], D("-3")), (self.pid["SNICK"], D("2")),
                                 (self.pid["BOUNTY"], D("1"))]))
        self.assertEqual((await self.stock("GIFT"), await self.stock("SNICK"), await self.stock("BOUNTY")),
                         (D("19"), D("94"), D("49")))
        # to'plam qatori chekdan olib tashlanadi — hammasi qaytadi, chek oddiy bo'lib qoladi
        gone = await self.edit(sale_id, {"items": [{"product_id": self.pid["SNICK"], "quantity": 4, "price": 10000,
                                                    "amount": "40000"}]})
        self.assertEqual(D(gone["total_amount"]), D("40000"))
        self.assertEqual((await self.stock("GIFT"), await self.stock("SNICK"), await self.stock("BOUNTY")),
                         (D("20"), D("96"), D("50")))
        self.assertEqual(list(await self.lines(sale_id)), [self.pid["SNICK"]])

    async def test_set_edit_uses_what_was_sold_not_the_catalog_and_guards_the_rest(self):
        from apps.sale.services import SaleUpdateError

        await self.load_gift()
        sale_id, _ = await self.sell(quantity=2)
        # tarkib keyin o'zgardi (endi faqat 2 ta bounty) — tahrir SOTILGAN tarkib bilan ishlaydi
        changed = await self.from_1c("PRODUCT", [self.gift(quantity=18, items=[
            {"product_external_id": "BOUNTY", "quantity": 2}])])
        self.assertEqual(changed.errors, [])
        await self.edit(sale_id, {"items": [{"product_id": self.gift_id, "quantity": 1, "price": 50000, "amount": "50000"}]})
        self.assertEqual((await self.stock("SNICK"), await self.stock("BOUNTY")), (D("98"), D("49")))   # +2 va +1 (yangi tarkibda 0 va +2 bo'lardi)
        line = (await self.lines(sale_id))[self.gift_id]
        self.assertEqual([(i["external_id"], i["quantity"]) for i in line.bundle["items"]],
                         [("SNICK", "2.000"), ("BOUNTY", "1.000"), ("TOY", "1.000")])
        # yarimta to'plam bo'lmaydi; chekda yo'q to'plam tahrir bilan qo'shilmaydi (avvalgidek)
        with self.assertRaises(SaleUpdateError) as ctx:
            await self.edit(sale_id, {"items": [{"product_id": self.gift_id, "quantity": "1.5", "price": 50000}]})
        self.assertIn("butun son", str(ctx.exception))
        self.assertEqual(await self.stock("SNICK"), D("98"))
        # sarlavha tahriri (qatorlar yuborilmagan) — surat va ombor o'z holicha
        await self.edit(sale_id, {"discount_amount": 1000})
        self.assertEqual((await self.lines(sale_id))[self.gift_id].bundle, line.bundle)
        self.assertEqual(await self.stock("SNICK"), D("98"))

    async def test_1c_edits_a_set_sale_too(self):
        """1C `SALE_UPDATE`: `amount` yuborilmasa server chegirmani ayirib hisoblaydi — to'plam puli baribir to'g'ri
        bo'linadi (to'langani = soni × narxi − chegirma); 1C ga qaytib yuborilmaydi."""
        from apps.sync.models import SyncOperation, SyncQueue

        await self.load_gift()
        sale_id, _ = await self.sell(quantity=4)
        result = await self.from_1c("SALE_UPDATE", [{"external_id": "S-1", "reason": "1C tuzatdi", "items": [
            {"product_external_id": "GIFT", "quantity": 2, "price": 50000, "discount": 5000}]}])
        self.assertEqual((result.errors, result.updated), ([], 1))
        line = (await self.lines(sale_id))[self.gift_id]
        self.assertEqual((D(line.quantity), D(line.amount), D(line.discount)), (D("2"), D("95000"), D("5000")))
        self.assertEqual(sum(D(i["amount"]) - D(i["discount"]) for i in line.bundle["items"]), D("95000"))
        self.assertEqual((await self.stock("GIFT"), await self.stock("SNICK"), await self.stock("BOUNTY")),
                         (D("18"), D("96"), D("48")))
        async with self.session() as s:
            back = (await s.execute(select(SyncQueue).where(SyncQueue.external_id == "S-1",
                                                            SyncQueue.operation == SyncOperation.UPDATE))).scalars().all()
        self.assertEqual(back, [])

    async def test_storno_brings_everything_back(self):
        from apps.sale.models import Sale
        from apps.sale.services import SaleUpdateError, cancel_sale, update_sale

        await self.load_gift()
        sale_id, _ = await self.sell(quantity=2)
        async with self.session() as s:
            sale = (await s.execute(select(Sale).where(Sale.id == sale_id))).scalar_one()
            snap = await cancel_sale(s, sale, cancelled_by="admin", reason="xato", company_id=self.tid)
            await s.commit()
        self.assertEqual((await self.stock("GIFT"), await self.stock("SNICK"), await self.stock("BOUNTY")),
                         (D("20"), D("100"), D("50")))
        self.assertEqual([(r["product_id"], r["quantity"]) for r in snap["restored_stocks"]],
                         [(self.gift_id, D("2.000")), (self.pid["SNICK"], D("4.000")), (self.pid["BOUNTY"], D("2.000"))])
        # oddiy chekka to'plamni tahrir bilan qo'shib bo'lmaydi
        plain_id, _ = await self.sell("S-PLAIN", code="SNICK", quantity=1, price=10000)
        async with self.session() as s:
            sale = (await s.execute(select(Sale).where(Sale.id == plain_id))).scalar_one()
            with self.assertRaises(SaleUpdateError):
                await update_sale(s, sale, {"items": [{"product_id": self.gift_id, "quantity": 1, "price": 50000}]},
                                  changed_by="admin", source="ADMIN")
            await s.rollback()

    async def test_old_sale_keeps_its_own_contents_after_the_set_changes(self):
        """Tarkib keyin o'zgarsa ham avval sotilgan to'plam eski tarkibi bilan qaytadi."""
        await self.load_gift()
        await self.sell(quantity=1)
        changed = await self.from_1c("PRODUCT", [self.gift(quantity=5, items=[
            {"product_external_id": "BOUNTY", "quantity": 5}])])
        self.assertEqual(changed.errors, [])
        self.assertEqual(await self.band("SNICK"), D("0"))                     # snikers endi to'plamda emas
        await self.do_return(quantity=1)
        self.assertEqual((await self.stock("SNICK"), await self.stock("BOUNTY")), (D("100"), D("50")))

    # ------------------------------------------------------------------ sochib yuborish

    async def test_breaking_frees_held_items_and_adds_the_others(self):
        from apps.base.errors import explain_sync_error

        await self.load_gift()
        doc = {"document_id": "RAZ-1", "product_external_id": "GIFT", "warehouse_external_id": "WH-1", "quantity": 5}
        result = await self.from_1c("BUNDLE_BREAK", [doc])
        self.assertEqual((result.errors, result.created), ([], 1))
        self.assertEqual(await self.stock("GIFT"), D("15"))
        self.assertEqual((await self.stock("SNICK"), await self.band("SNICK")), (D("100"), D("30")))   # band bo'shadi
        self.assertEqual(await self.stock("TOY"), D("5"))                      # «qo'sh»: 0 → 5
        # o'sha hujjat qayta kelsa — takrorlanmaydi
        again = await self.from_1c("BUNDLE_BREAK", [doc])
        self.assertEqual((again.created, again.updated, len(again.warnings)), (0, 1, 1))
        self.assertEqual((await self.stock("GIFT"), await self.stock("TOY")), (D("15"), D("5")))
        # `quantity_after`: PRODUCT bilan kelgan son oldin yetib kelgan bo'lsa ham to'plam ikki marta kamaymaydi
        await self.from_1c("PRODUCT", [self.gift(quantity=12)])
        result = await self.from_1c("BUNDLE_BREAK", [{**doc, "document_id": "RAZ-2", "quantity": 3, "quantity_after": 12}])
        self.assertEqual((result.errors, await self.stock("GIFT"), await self.stock("TOY")), ([], D("12"), D("8")))
        # bor to'plamdan ko'pini sochib bo'lmaydi; to'plam bo'lmagan tovar — rad
        errors = (await self.from_1c("BUNDLE_BREAK", [
            {**doc, "document_id": "RAZ-3", "quantity": 99},
            {**doc, "document_id": "RAZ-4", "product_external_id": "SNICK"},
            {"product_external_id": "GIFT", "quantity": 1}])).errors
        self.assertEqual([explain_sync_error(e)["code"] for e in errors],
                         ["BUNDLE_COUNT_SHORT", "NOT_A_BUNDLE", "REQUIRED_FIELDS"])
        self.assertEqual(await self.stock("GIFT"), D("12"))

    async def test_set_can_be_turned_back_into_a_plain_product(self):
        from apps.product.models import Product

        await self.load_gift()
        result = await self.from_1c("PRODUCT", [self.gift(quantity=None, items=[])])
        self.assertEqual(result.errors, [])
        async with self.session() as s:
            self.assertFalse((await s.execute(select(Product.is_bundle).where(Product.id == self.gift_id))).scalar_one())
        self.assertEqual(await self.band("SNICK"), D("0"))
        # `bundle` kalitisiz oddiy yangilash to'plamga tegmaydi
        await self.load_gift()
        await self.from_1c("PRODUCT", [{"external_id": "GIFT", "name": "Yangi nom"}])
        self.assertEqual(await self.band("SNICK"), D("40"))


if __name__ == "__main__":
    unittest.main()
