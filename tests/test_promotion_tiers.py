"""Pog'onali narx (TIERED) — bitta aksiyada cheksiz pog'ona (egasining talabi 2026-12-09).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest tests.test_promotion_tiers -v

Misollar egasidan: kartoshka — 1 kg 12 000, 2 kg dan 10 000, 3 kg dan 8 000, 10 kg dan 5 000.

Qo'riqlanadigan qoidalar:
  * **sof qoida** (`rules.tier_price`): miqdorga mos **ENG KATTA** `min_qty` pog'onasi; hech biri mos
    kelmasa `None` (chaqiruvchi oddiy narxni qoldiradi); miqdor 0/manfiy — `None`;
  * `normalize_tiers`: kichikdan katta, takror `min_qty` — oxirgisi, dict/matn ham qabul;
  * `validate_rule`: kamida bitta pog'ona, min_qty > 0, narx > 0, **narx pasayib borishi**, birinchi
    pog'ona 1 dan, qamrov PRODUCTS/CATEGORIES, `MAX_TIERS` chegarasi;
  * **vektorlar** (`tests/data/tier_vectors.json`) — kassa va veb-kassa ham AYNAN shu faylni ishlatadi:
    bitta joyda o'zgarsa ikkalasi ham buziladi (bu qoidani yumshatma);
  * API: yaratish/tahrirlash pog'onalar bilan; javobda kichikdan katta; delta sync uchun `updated_at`;
  * admin panel: forma maydonlari (`tier_qty[]` / `tier_price[]`), tahrirlash JSON'ida `tiers`;
  * 1C: `tiers` bilan upsert, noto'g'ri pog'ona `errors[]` ga (yozilmaydi);
  * **mavjud turlar 100% o'zgarmagan** — `PRODUCT`, `BUY_X_GET_Y`, `CART`, `BUNDLE` avvalgidek.
"""
import json
import pathlib
import unittest
from decimal import Decimal

from tests import test_debt_due as D

VECTORS = pathlib.Path(__file__).parent / "data" / "tier_vectors.json"


def tiers_of(*pairs):
    from apps.promotion import rules
    return rules.normalize_tiers(list(pairs))


class TierRuleTests(unittest.TestCase):
    """Bazasiz — sof qoida (server; kassa va veb-kassa shu qoidani takrorlaydi)."""

    def test_the_biggest_matching_tier_wins(self):
        """Kartoshka: 1 kg 12 000, 2 kg dan 10 000, 3 kg dan 8 000, 10 kg dan 5 000."""
        from apps.promotion import rules

        t = tiers_of((1, 12000), (2, 10000), (3, 8000), (10, 5000))
        self.assertEqual(rules.tier_price(t, 1), Decimal("12000"))
        self.assertEqual(rules.tier_price(t, "1.5"), Decimal("12000"))
        self.assertEqual(rules.tier_price(t, 2), Decimal("10000"))
        self.assertEqual(rules.tier_price(t, "2.999"), Decimal("10000"))
        self.assertEqual(rules.tier_price(t, 3), Decimal("8000"))
        self.assertEqual(rules.tier_price(t, 9), Decimal("8000"))
        self.assertEqual(rules.tier_price(t, 10), Decimal("5000"))
        self.assertEqual(rules.tier_price(t, 1000), Decimal("5000"))

    def test_a_quantity_below_the_first_tier_has_no_tier_price(self):
        """Birinchi pog'ona 2 dan boshlansa, 1 kg — oddiy narx (`None`)."""
        from apps.promotion import rules

        self.assertIsNone(rules.tier_price(tiers_of((2, 10000)), 1))
        self.assertEqual(rules.tier_price(tiers_of((2, 10000)), 2), Decimal("10000"))

    def test_zero_and_negative_quantity_are_none(self):
        from apps.promotion import rules

        t = tiers_of((1, 12000))
        self.assertIsNone(rules.tier_price(t, 0))
        self.assertIsNone(rules.tier_price(t, -5))
        self.assertIsNone(rules.tier_price(t, ""))
        self.assertIsNone(rules.tier_price([], 5))

    def test_normalize_sorts_and_keeps_the_last_duplicate(self):
        from apps.promotion import rules

        self.assertEqual(tiers_of((3, 8000), (1, 12000), (2, 10000)),
                         [(Decimal("1"), Decimal("12000")),
                          (Decimal("2"), Decimal("10000")),
                          (Decimal("3"), Decimal("8000"))])
        # takror min_qty — OXIRGISI qoladi (forma tahririda odatdagi xatti-harakat)
        self.assertEqual(tiers_of((1, 12000), (1, 11000)), [(Decimal("1"), Decimal("11000"))])

    def test_normalize_accepts_dicts_objects_and_text(self):
        from apps.promotion import rules

        self.assertEqual(rules.normalize_tiers([{"min_qty": 2, "price": 10000}]),
                         [(Decimal("2"), Decimal("10000"))])
        self.assertEqual(rules.normalize_tiers("1:12000; 3:8000"),
                         [(Decimal("1"), Decimal("12000")), (Decimal("3"), Decimal("8000"))])
        # obyekt (model qatori) shakli
        class Row:
            min_qty = Decimal("1")
            price = Decimal("9000")
        self.assertEqual(rules.normalize_tiers([Row()]), [(Decimal("1"), Decimal("9000"))])

    def test_tiers_must_fall_in_price(self):
        """Narx miqdor oshgani sari PASAYISHI kerak — aks holda katta miqdor qimmatroq bo'lardi."""
        from apps.promotion import rules

        self.assertIsNone(rules.validate_rule(kind="TIERED", discount_type="FIXED_PRICE", value=0,
                                              tiers=[(1, 12000), (2, 10000), (3, 8000)]))
        err = rules.validate_rule(kind="TIERED", discount_type="FIXED_PRICE", value=0,
                                  tiers=[(1, 10000), (2, 12000)])
        self.assertIn("must fall", err)
        err = rules.validate_rule(kind="TIERED", discount_type="FIXED_PRICE", value=0,
                                  tiers=[(1, 10000), (2, 10000)])
        self.assertIn("must fall", err)

    def test_validation_needs_tiers_positive_prices_and_a_start_at_one(self):
        from apps.promotion import rules

        self.assertIn("at least one tier",
                      rules.validate_rule(kind="TIERED", discount_type="FIXED_PRICE", value=0, tiers=[]))
        self.assertIn("min_qty must be > 0",
                      rules.validate_rule(kind="TIERED", discount_type="FIXED_PRICE", value=0,
                                          tiers=[(0, 12000)]))
        self.assertIn("price must be > 0",
                      rules.validate_rule(kind="TIERED", discount_type="FIXED_PRICE", value=0,
                                          tiers=[(1, 0)]))
        self.assertIn("first tier must start at 1",
                      rules.validate_rule(kind="TIERED", discount_type="FIXED_PRICE", value=0,
                                          tiers=[(2, 12000)]))
        self.assertIn("scope must be PRODUCTS or CATEGORIES",
                      rules.validate_rule(kind="TIERED", discount_type="FIXED_PRICE", value=0,
                                          tiers=[(1, 12000)], scope="ALL"))

    def test_the_tier_count_is_capped(self):
        from apps.promotion import rules

        many = [(i + 1, 100_000 - i) for i in range(rules.MAX_TIERS + 1)]
        self.assertIn("at most", rules.validate_rule(kind="TIERED", discount_type="FIXED_PRICE",
                                                     value=0, tiers=many))

    def test_tier_text_is_one_line(self):
        from apps.promotion import rules

        text = rules.rule_text(kind="TIERED", discount_type="FIXED_PRICE", value=0,
                               tiers=[(1, 12000), (2, 10000)])
        self.assertEqual(text, "1+ → 12 000 · 2+ → 10 000 so'm")
        self.assertEqual(rules.rule_text(kind="TIERED", discount_type="FIXED_PRICE", value=0, tiers=[]),
                         "pog'onali narx")

    def test_the_kind_is_normalised_from_aliases(self):
        from apps.promotion import rules

        for alias in ("TIERED", "tier", "Tiers", "pogona", "TIERED_PRICE", "step", "qty_price"):
            self.assertEqual(rules.normalize_kind(alias), "TIERED", alias)

    def test_existing_kinds_are_untouched(self):
        """PRODUCT/BUY_X_GET_Y/CART/BUNDLE qoidalari 100% avvalgidek."""
        from apps.promotion import rules

        self.assertEqual(rules.rule_text(kind="PRODUCT", discount_type="PERCENT", value=10), "−10%")
        self.assertEqual(rules.rule_text(kind="PRODUCT", discount_type="FIXED_PRICE", value=8500,
                                         min_qty=3), "8 500 so'm narxda (kamida 3 ta)")
        self.assertEqual(rules.rule_text(kind="BUY_X_GET_Y", discount_type="PERCENT", value=0,
                                         buy_qty=2, get_qty=1), "2+1")
        self.assertEqual(rules.rule_text(kind="BUNDLE", discount_type="FIXED_PRICE", value=20000),
                         "to'plam 20 000 so'm")
        self.assertIsNone(rules.validate_rule(kind="PRODUCT", discount_type="PERCENT", value=10))


class TierVectorTests(unittest.TestCase):
    """Vektorlar — kassa (`promotion_engine.dart`) va veb-kassa (`retail.js`) AYNAN shu faylni o'qiydi."""

    def test_the_vector_file_matches_the_server_rule(self):
        from apps.promotion import rules

        cases = json.loads(VECTORS.read_text())
        self.assertGreaterEqual(len(cases), 15)
        for case in cases:
            tiers = [(Decimal(str(q)), Decimal(str(p))) for q, p in case["tiers"]]
            qty = Decimal(case["qty"])
            price = rules.tier_price(tiers, qty)
            if price is None:
                self.assertEqual(Decimal(case["price"]), Decimal(case["unit_price"]), case)
                self.assertEqual(case["discount"], 0, case)
                continue
            self.assertEqual(price, Decimal(case["price"]), case)
            unit = Decimal(case["price"])
            net = int((unit * qty).to_integral_value(rounding="ROUND_HALF_UP"))
            self.assertEqual(net, case["net"], case)
            self.assertEqual(max(0, case["gross"] - net), case["discount"], case)


class WebposTierTests(unittest.TestCase):
    """Veb-kassa (`static/webpos/retail.js`) — Node bilan HAQIQIY hisob, aynan backend vektorlari bilan.

    Egasi kassada ko'rgan chegirma bilan veb-kassadagi chegirma BIR XIL bo'lishi shart: ikki hisob ikki
    joyda takrorlanadi (`promotion_engine.dart` / `retail.js`), shu sabab ikkalasi ham shu vektor faylni
    o'qiydi. Bu test `candTiered` ni izolyatsiyada emas, faylning O'Z kodidan chiqarib ishlatadi.
    """

    def _node(self):
        import shutil
        return shutil.which("node")

    def test_the_webpos_tier_rule_matches_the_vectors(self):
        import subprocess
        import tempfile

        node = self._node()
        if not node:
            self.skipTest("node yo'q")
        root = pathlib.Path(__file__).parent.parent
        script = """
const fs = require('fs');
const src = fs.readFileSync(process.argv[2], 'utf8');
const vectors = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
// `retail.js` ichidan faqat hisob bo'lagini olamiz: shimoliy qismi DOM/IndexedDB talab qiladi.
const start = src.indexOf('function tierPriceOf(');
const end = src.indexOf('function candBuyXGetY(');
if (start < 0 || end < 0) { console.error('tierPriceOf/candTiered topilmadi'); process.exit(2); }
const code = src.slice(start, end);
const factory = new Function(code + '; return { tierPriceOf, candTiered };');
const { tierPriceOf, candTiered } = factory();
let bad = [];
for (const v of vectors) {
  const tiers = v.tiers.map(t => ({ q: Number(t[0]), p: Math.round(Number(t[1])) }));
  const p = { tiers, maxDiscount: 0 };
  const units = Number(v.qty);
  const gross = v.gross;
  const unitPrice = Number(v.unit_price);
  const out = candTiered(p, [{ key: 'a', units, unitPrice, gross }]);
  const got = out.a || 0;
  if (got !== v.discount) bad.push({ qty: v.qty, tiers: v.tiers, got, expected: v.discount });
}
if (bad.length) { console.error(JSON.stringify(bad.slice(0, 3), null, 1)); process.exit(1); }
console.log('OK ' + vectors.length);
"""
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as fh:
            fh.write(script)
            script_path = fh.name
        try:
            res = subprocess.run(
                [node, script_path, str(root / "static" / "webpos" / "retail.js"), str(VECTORS)],
                capture_output=True, text=True, timeout=60)
        finally:
            pathlib.Path(script_path).unlink(missing_ok=True)
        self.assertEqual(res.returncode, 0, res.stderr[-800:])
        self.assertIn("OK", res.stdout)

    def test_the_file_ships_the_tier_rule(self):
        src = (pathlib.Path(__file__).parent.parent / "static" / "webpos" / "retail.js").read_text()
        self.assertIn("function tierPriceOf(", src)
        self.assertIn("function candTiered(", src)
        self.assertIn('p.kind === "TIERED" ? candTiered(p, matching)', src)
        self.assertIn("tiers: (r.tiers || [])", src)


class PromotionTierDbTests(D.DebtDueTests):
    """Real PostgreSQL — API, admin panel, 1C."""

    async def _promo(self, **kw):
        from apps.promotion.models import DiscountType, Promotion, PromotionTier

        tiers = kw.pop("tiers", [(1, 12000), (2, 10000), (3, 8000)])
        name = kw.pop("name", "Kartoshka pog'onali")
        async with self.Session() as s:
            p = Promotion(name=name, company_id=self.company_id,
                          kind="TIERED", discount_type=DiscountType.FIXED_PRICE, value=Decimal("0"), **kw)
            s.add(p)
            await s.flush()
            for q, price in tiers:
                s.add(PromotionTier(promotion_id=p.id, min_qty=Decimal(str(q)),
                                    price=Decimal(str(price))))
            await s.commit()
            return p.id

    async def test_tiers_are_stored_and_ordered(self):
        """Pog'onalar saqlanadi va kichikdan katta qaytadi (kassa shu tartibga tayanadi)."""
        from sqlalchemy import select
        from sqlalchemy.orm import selectinload

        from apps.promotion.models import Promotion, PromotionTier

        pid = await self._promo(tiers=[(10, 5000), (1, 12000), (3, 8000)])
        async with self.Session() as s:
            promo = (await s.execute(
                select(Promotion).options(selectinload(Promotion.tiers))
                .where(Promotion.id == pid))).scalar_one()
            rows = (await s.execute(
                select(PromotionTier.min_qty, PromotionTier.price)
                .where(PromotionTier.promotion_id == pid)
                .order_by(PromotionTier.min_qty))).all()
        self.assertEqual([(Decimal(str(r[0])), Decimal(str(r[1]))) for r in rows],
                         [(Decimal("1"), Decimal("12000")), (Decimal("3"), Decimal("8000")),
                          (Decimal("10"), Decimal("5000"))])
        self.assertEqual(promo.kind, "TIERED")

    async def test_rule_text_and_kind_label(self):
        from sqlalchemy import select
        from sqlalchemy.orm import selectinload

        from apps.promotion.models import Promotion

        pid = await self._promo()
        async with self.Session() as s:
            promo = (await s.execute(
                select(Promotion).options(selectinload(Promotion.tiers))
                .where(Promotion.id == pid))).scalar_one()
            text, label = promo.rule_text, promo.kind_label
        self.assertEqual(text, "1+ → 12 000 · 2+ → 10 000 · 3+ → 8 000 so'm")
        self.assertEqual(label, "Pog'onali narx")

    async def test_a_cascade_delete_removes_the_tiers(self):
        """Aksiya o'chirilsa (`deleted_at` — soft) pog'onalar qoladi; BAZADAN o'chirilsa — birga ketadi."""
        from sqlalchemy import func, select

        from apps.promotion.models import Promotion, PromotionTier

        pid = await self._promo()
        async with self.Session() as s:
            promo = (await s.execute(select(Promotion).where(Promotion.id == pid))).scalar_one()
            await s.delete(promo)          # hard delete (test) — cascade
            await s.commit()
        async with self.Session() as s:
            left = (await s.execute(
                select(func.count()).select_from(PromotionTier)
                .where(PromotionTier.promotion_id == pid))).scalar()
        self.assertEqual(left, 0)

    # ------------------------------------------------------------------ admin forma

    async def test_the_admin_form_saves_tiers(self):
        """Forma: `tier_qty[]` / `tier_price[]` juftliklari — tartibga solinadi va saqlanadi."""
        from sqlalchemy import select

        from apps.promotion.models import Promotion, PromotionTier
        from apps.retail_admin.routes import promotion_create
        from tests.test_signup_confirm import req as R

        form = {
            "name": "Kartoshka", "kind": "TIERED", "scope": "PRODUCTS", "discount_type": "FIXED_PRICE",
            "value": "0", "external_id": "", "branch_id": "", "receipt_text": "",
            "start_date": "", "end_date": "", "days": [], "time_from": "", "time_to": "",
            "buy_qty": "0", "get_qty": "0", "get_discount_percent": "100", "min_qty": "0",
            "min_amount": "0", "max_discount": "0", "max_uses": "0", "gift_qty": "0",
            "priority": "0", "gift_product_id": "", "mix_and_match": "", "customer_only": "",
            "stackable": "", "product_ids": [str(self.product_id)],
            "category_ids": [], "tier_qty": ["3", "1", "2"], "tier_price": ["8000", "12000", "10000"],
        }
        request = _Req(form)
        resp = await promotion_create(request=request, name="Kartoshka", session=self.Session(),
                                      user=self.adm)
        self.assertEqual(resp.status_code, 303)
        self.assertIn("msg=", resp.headers["location"])
        async with self.Session() as s:
            promo = (await s.execute(
                select(Promotion).where(Promotion.name == "Kartoshka"))).scalar_one()
            rows = (await s.execute(
                select(PromotionTier.min_qty, PromotionTier.price)
                .where(PromotionTier.promotion_id == promo.id)
                .order_by(PromotionTier.min_qty))).all()
        self.assertEqual([(Decimal(str(r[0])), Decimal(str(r[1]))) for r in rows],
                         [(Decimal("1"), Decimal("12000")), (Decimal("2"), Decimal("10000")),
                          (Decimal("3"), Decimal("8000"))])

    async def test_a_falling_price_violation_is_refused_by_the_form(self):
        """Forma ham server qoidasini tekshiradi — narx oshib ketsa hech narsa yozilmaydi."""
        from sqlalchemy import func, select

        from apps.promotion.models import Promotion
        from apps.retail_admin.routes import promotion_create

        form = {
            "name": "Xato pog'ona", "kind": "TIERED", "scope": "PRODUCTS", "discount_type": "FIXED_PRICE",
            "value": "0", "external_id": "", "branch_id": "", "receipt_text": "", "start_date": "",
            "end_date": "", "days": [], "time_from": "", "time_to": "", "buy_qty": "0", "get_qty": "0",
            "get_discount_percent": "100", "min_qty": "0", "min_amount": "0", "max_discount": "0",
            "max_uses": "0", "gift_qty": "0", "priority": "0", "gift_product_id": "", "mix_and_match": "",
            "customer_only": "", "stackable": "", "product_ids": [str(self.product_id)],
            "category_ids": [], "tier_qty": ["1", "2"], "tier_price": ["10000", "12000"],
        }
        request = _Req(form)
        resp = await promotion_create(request=request, name="Xato pog'ona", session=self.Session(),
                                      user=self.adm)
        self.assertIn("err=", resp.headers["location"])
        async with self.Session() as s:
            self.assertEqual((await s.execute(
                select(func.count()).select_from(Promotion)
                .where(Promotion.name == "Xato pog'ona"))).scalar(), 0)

    async def test_the_edit_json_carries_the_tiers(self):
        from apps.retail_admin.routes import promotion_edit_json
        from tests.test_signup_confirm import req as R

        pid = await self._promo()
        resp = await promotion_edit_json(pid, session=self.Session(), user=self.adm)
        data = json.loads(resp.body)
        self.assertEqual([(Decimal(t["min_qty"]), Decimal(t["price"])) for t in data["tiers"]],
                         [(Decimal("1"), Decimal("12000")), (Decimal("2"), Decimal("10000")),
                          (Decimal("3"), Decimal("8000"))])

    async def test_updating_replaces_the_tiers(self):
        """Tahrirlashda pog'onalar TO'LIQ almashtiriladi (eski qatorlar qolmaydi)."""
        from sqlalchemy import select

        from apps.promotion.models import Promotion, PromotionTier
        from apps.retail_admin.routes import promotion_update
        from tests.test_signup_confirm import req as R

        pid = await self._promo()
        form = {
            "lists_present": "0", "name": "Kartoshka yangi", "kind": "TIERED", "scope": "PRODUCTS",
            "discount_type": "FIXED_PRICE", "value": "0", "external_id": "", "branch_id": "",
            "receipt_text": "", "start_date": "", "end_date": "", "days": [], "time_from": "",
            "time_to": "", "buy_qty": "0", "get_qty": "0", "get_discount_percent": "100",
            "min_qty": "0", "min_amount": "0", "max_discount": "0", "max_uses": "0", "gift_qty": "0",
            "priority": "0", "gift_product_id": "", "mix_and_match": "", "customer_only": "",
            "stackable": "", "product_ids": [], "category_ids": [],
            "tier_qty": ["1", "5"], "tier_price": ["11000", "4000"],
        }
        request = _Req(form)
        resp = await promotion_update(pid, request=request, name="Kartoshka yangi",
                                      session=self.Session(), user=self.adm)
        self.assertIn("msg=", resp.headers["location"])
        async with self.Session() as s:
            rows = (await s.execute(
                select(PromotionTier.min_qty, PromotionTier.price)
                .where(PromotionTier.promotion_id == pid)
                .order_by(PromotionTier.min_qty))).all()
        self.assertEqual([(Decimal(str(r[0])), Decimal(str(r[1]))) for r in rows],
                         [(Decimal("1"), Decimal("11000")), (Decimal("5"), Decimal("4000"))])

    # ------------------------------------------------------------------ 1C / katalog

    async def test_onec_upsert_accepts_tiers(self):
        """1C `tiers` bilan yuboradi; qayta yuborilsa almashtiriladi (idempotent)."""
        from sqlalchemy import select

        from apps.promotion.models import Promotion, PromotionTier
        from apps.sync.services import upsert_promotions

        async with self.Session() as s:
            res = await upsert_promotions(s, [{
                "external_id": "1C-TIER-1", "name": "Kartoshka 1C", "kind": "TIERED",
                "discount_type": "FIXED_PRICE", "value": 0, "scope": "PRODUCTS",
                "tiers": [{"min_qty": 1, "price": 12000}, {"min_qty": 3, "price": 8000}],
                "product_external_ids": ["P-1"],
            }], default_company_id=self.company_id)
            await s.commit()
        self.assertEqual((res.created, res.errors), (1, []), res.errors)
        async with self.Session() as s:
            promo = (await s.execute(
                select(Promotion).where(Promotion.external_id == "1C-TIER-1"))).scalar_one()
            rows = (await s.execute(
                select(PromotionTier.min_qty, PromotionTier.price)
                .where(PromotionTier.promotion_id == promo.id)
                .order_by(PromotionTier.min_qty))).all()
        self.assertEqual([(Decimal(str(r[0])), Decimal(str(r[1]))) for r in rows],
                         [(Decimal("1"), Decimal("12000")), (Decimal("3"), Decimal("8000"))])
        # qayta yuborish — yangi pog'onalar bilan ALMASHTIRADI (idempotent)
        async with self.Session() as s:
            res = await upsert_promotions(s, [{
                "external_id": "1C-TIER-1", "name": "Kartoshka 1C", "tiers": [{"min_qty": 1, "price": 9999}],
            }], default_company_id=self.company_id)
            await s.commit()
        self.assertEqual(res.errors, [])
        async with self.Session() as s:
            rows = (await s.execute(
                select(PromotionTier.min_qty, PromotionTier.price)
                .where(PromotionTier.promotion_id == promo.id))).all()
        self.assertEqual([(Decimal(str(r[0])), Decimal(str(r[1]))) for r in rows],
                         [(Decimal("1"), Decimal("9999"))])

    async def test_onec_updates_existing_promotion_without_tiers_and_localizes_errors(self):
        """Mavjud aksiyani `tiers` bo'lmasdan yangilash 500 (MissingGreenlet) bermaydi; xato — o'zbekcha."""
        from sqlalchemy import select

        from apps.base.errors import explain_sync_error
        from apps.promotion.models import Promotion, PromotionTier
        from apps.sync.services import upsert_promotions

        async with self.Session() as s:
            res = await upsert_promotions(s, [{
                "external_id": "1C-TIER-UPD", "name": "Kartoshka", "kind": "TIERED",
                "discount_type": "FIXED_PRICE", "value": 0,
                "tiers": [{"min_qty": 1, "price": 12000}, {"min_qty": 3, "price": 8000}],
            }], default_company_id=self.company_id)
            await s.commit()
        self.assertEqual((res.created, res.errors), (1, []), res.errors)

        # 1C `tiers` yubormaydi — mavjud pog'onalar saqlanib qoladi (avval bu yerda MissingGreenlet / 500 edi)
        async with self.Session() as s:
            res = await upsert_promotions(s, [{
                "external_id": "1C-TIER-UPD", "name": "Kartoshka yangi",
                "discount_type": "FIXED_PRICE", "value": 0,
            }], default_company_id=self.company_id)
            await s.commit()
        self.assertEqual((res.updated, res.errors), (1, []), res.errors)
        async with self.Session() as s:
            promo = (await s.execute(select(Promotion).where(Promotion.external_id == "1C-TIER-UPD"))).scalar_one()
            self.assertEqual(promo.name, "Kartoshka yangi")
            rows = (await s.execute(
                select(PromotionTier.min_qty, PromotionTier.price)
                .where(PromotionTier.promotion_id == promo.id).order_by(PromotionTier.min_qty))).all()
        self.assertEqual([(Decimal(str(q)), Decimal(str(p))) for q, p in rows],
                         [(Decimal("1"), Decimal("12000")), (Decimal("3"), Decimal("8000"))])

        # oddiy (eski uslubdagi) aksiyani yangilash — `kind`/`tiers` yo'q
        async with self.Session() as s:
            res = await upsert_promotions(s, [{
                "external_id": "1C-PLAIN-1", "name": "Oddiy", "discount_type": "PERCENT", "value": 10,
            }], default_company_id=self.company_id)
            await s.commit()
            self.assertEqual((res.created, res.errors), (1, []), res.errors)
        async with self.Session() as s:
            res = await upsert_promotions(s, [{
                "external_id": "1C-PLAIN-1", "name": "Oddiy yangi", "discount_type": "PERCENT", "value": 15,
            }], default_company_id=self.company_id)
            await s.commit()
        self.assertEqual((res.updated, res.errors), (1, []), res.errors)

        # 1C ga qaytadigan xato matni o'zbekcha va aniq (raw `errors_raw` o'zgarmaydi)
        async with self.Session() as s:
            bad = await upsert_promotions(s, [{
                "external_id": "1C-BAD-1", "name": "Xato", "kind": "TIERED",
                "discount_type": "FIXED_PRICE", "value": 0,
                "tiers": [{"min_qty": 1, "price": 10000}, {"min_qty": 2, "price": 12000}],
            }], default_company_id=self.company_id)
        self.assertTrue(bad.errors and "must fall" in bad.errors[0])
        problem = explain_sync_error(bad.errors[0])
        self.assertEqual((problem["entity"], problem["item"], problem["code"]), ("aksiya", "1C-BAD-1", "INVALID_VALUE"))
        self.assertIn("pasayishi kerak", problem["message"])
        self.assertNotIn("must fall", problem["message"])

    async def test_onec_rejects_a_bad_tier_set(self):
        from sqlalchemy import select

        from apps.promotion.models import Promotion
        from apps.sync.services import upsert_promotions

        async with self.Session() as s:
            res = await upsert_promotions(s, [{
                "external_id": "1C-TIER-BAD", "name": "Xato", "kind": "TIERED",
                "discount_type": "FIXED_PRICE", "value": 0,
                "tiers": [{"min_qty": 1, "price": 10000}, {"min_qty": 2, "price": 12000}],
            }], default_company_id=self.company_id)
            await s.commit()
        self.assertTrue(res.errors and "must fall" in res.errors[0], res.errors)
        async with self.Session() as s:
            self.assertIsNone((await s.execute(
                select(Promotion).where(Promotion.external_id == "1C-TIER-BAD"))).scalar_one_or_none())

    async def test_the_catalog_payload_carries_the_tiers(self):
        """Kassa `/sync/catalog` orqali oladi — `tiers` javobda bo'lishi shart (kassa kontrakti)."""
        from sqlalchemy import select
        from sqlalchemy.orm import selectinload

        from apps.promotion.models import Promotion
        from apps.promotion.schemas import PromotionResponse

        pid = await self._promo()
        async with self.Session() as s:
            promo = (await s.execute(
                select(Promotion).options(selectinload(Promotion.tiers),
                                          selectinload(Promotion.products),
                                          selectinload(Promotion.categories))
                .where(Promotion.id == pid))).scalar_one()
            payload = PromotionResponse.model_validate(promo).model_dump(mode="json")
        self.assertEqual([(Decimal(t["min_qty"]), Decimal(t["price"])) for t in payload["tiers"]],
                         [(Decimal("1"), Decimal("12000")), (Decimal("2"), Decimal("10000")),
                          (Decimal("3"), Decimal("8000"))])
        self.assertEqual(payload["kind"], "TIERED")


class _Req:
    """`promotion_create`/`promotion_update` `await request.form()` kutadi."""

    def __init__(self, data: dict):
        self._data = _MultiForm(data)

    async def form(self):
        return self._data


class _MultiForm:
    """`request.form()` o'rnini bosuvchi: `getlist` bilan (pog'ona juftliklari uchun kerak)."""

    def __init__(self, data: dict):
        self._data = {k: ([v] if not isinstance(v, list) else list(v)) for k, v in data.items()}

    def get(self, key, default=None):
        values = self._data.get(key)
        return values[0] if values else default

    def getlist(self, key):
        return list(self._data.get(key) or [])

    def __iter__(self):
        return iter(self._data)


if __name__ == "__main__":
    unittest.main()
