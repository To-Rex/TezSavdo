"""Keshbek muddati (apps/cashback/expiry.py) — real PostgreSQL.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_bonus_expiry.py' -v

Tekshiriladi: sana hisobi (kun/oy, oy oxiri, davrlar); ROLLING — har bir keshbek o'z kunida kuyadi (10-noyabr →
10-dekabr oxiri, 12-noyabr → 12-dekabr oxiri), EXPIRE harakati, balans, 1C navbati; muddati o'tgan bonus fon vazifa
kechiksa ham to'lovga yaramaydi (409, iz qolmaydi) va ko'rsatiladigan balansga kirmaydi; sarf eng avval kuyadigan
partiyadan, storno bonusni o'z partiyasiga o'sha muddat bilan qaytaradi, partiyasi kuyib bo'lgan bo'lsa — qisqa
qo'shimcha muddat; kuyib bo'lgan keshbek stornoda ikkinchi marta qaytarib olinmaydi; PERIOD — davr oxirida hammasi
bitta harakat bilan kuyadi (kun va kalendar oy); sozlama o'zgarsa yig'ilgan keshbek muddati o'zgarish kunidan
sanaladi, eski (partiyasiz) balanslar ham, NONE — hech narsa kuymaydi; balans qo'lda o'zgargan bo'lsa partiyalar
o'zi tuzaladi; admin sahifa va forma, `/cashback/settings`, pull `expires_at`, kassa `summary`, katalog `settings`.
"""
import json
import unittest
from datetime import date, datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import select

from tests import test_bonus_payment as M
from tests.test_customer_payments_page import req

D = Decimal


def at(day: str, clock: str = "12:00") -> datetime:
    return datetime.fromisoformat(f"{day}T{clock}:00")


class BonusExpiryMathTests(unittest.TestCase):
    def test_dates(self):
        from apps.cashback import expiry as E

        rolling_m = E.Policy(E.ROLLING, 1, E.MONTH, at("2026-11-01"))
        self.assertEqual(E.expires_at(rolling_m, at("2026-11-10", "09:15")), at("2026-12-11", "00:00"))
        self.assertEqual(E.valid_until(E.expires_at(rolling_m, at("2026-11-12"))), date(2026, 12, 12))
        # oy oxiri: 31-yanvar + 1 oy = 28-fevral (2027 kabisa emas)
        self.assertEqual(E.valid_until(E.expires_at(rolling_m, at("2027-01-31"))), date(2027, 2, 28))
        rolling_d = E.Policy(E.ROLLING, 30, E.DAY, at("2026-11-01"))
        self.assertEqual(E.valid_until(E.expires_at(rolling_d, at("2026-11-10", "23:59"))), date(2026, 12, 10))
        # Davr 10 kun, 1-noyabrdan: 7-kuni olingan 10-kuni oxirida kuyadi; 11-kuni olingani — 20-kuni
        period_d = E.Policy(E.PERIOD, 10, E.DAY, at("2026-11-01", "15:00"))
        self.assertEqual(E.expires_at(period_d, at("2026-11-07")), at("2026-11-11", "00:00"))
        self.assertEqual(E.expires_at(period_d, at("2026-11-10", "23:59")), at("2026-11-11", "00:00"))
        self.assertEqual(E.expires_at(period_d, at("2026-11-11", "00:00")), at("2026-11-21", "00:00"))
        self.assertEqual(E.period_bounds(period_d, at("2026-11-25")), (date(2026, 11, 21), date(2026, 11, 30)))
        # Oylik davr: qaysi kuni olingan bo'lmasin oy oxirida
        period_m = E.Policy(E.PERIOD, 1, E.MONTH, at("2026-11-18"))
        for day in ("2026-11-18", "2026-11-30"):
            self.assertEqual(E.expires_at(period_m, at(day)), at("2026-12-01", "00:00"))
        self.assertEqual(E.expires_at(period_m, at("2026-12-01", "00:00")), at("2027-01-01", "00:00"))
        self.assertEqual(E.period_bounds(period_m, at("2026-11-20")), (date(2026, 11, 1), date(2026, 11, 30)))
        # 3 oylik davr sozlama yoqilgan oydan boshlanadi: noyabr–yanvar, fevral–aprel
        quarter = E.Policy(E.PERIOD, 3, E.MONTH, at("2026-11-18"))
        self.assertEqual(E.period_bounds(quarter, at("2027-01-31")), (date(2026, 11, 1), date(2027, 1, 31)))
        self.assertEqual(E.expires_at(quarter, at("2027-02-01")), at("2027-05-01", "00:00"))
        # Muddatsiz
        self.assertIsNone(E.expires_at(E.Policy(), at("2026-11-10")))
        self.assertFalse(E.Policy(E.ROLLING, 0, E.DAY).active)
        self.assertEqual(E.days_left(at("2026-12-11", "00:00"), at("2026-12-10", "23:00")), 0)
        self.assertEqual(E.days_left(at("2026-12-11", "00:00"), at("2026-12-03", "08:00")), 7)
        self.assertEqual(E.grace_expires_at(rolling_d, at("2026-12-12", "10:00")), at("2026-12-20", "00:00"))
        self.assertIsNone(E.grace_expires_at(E.Policy(), at("2026-12-12")))

    def test_normalize_and_labels(self):
        from apps.cashback import expiry as E

        self.assertEqual(E.normalize("none", "", "month"), ("NONE", 0, "MONTH"))
        self.assertEqual(E.normalize("ROLLING", " 30 ", "day"), ("ROLLING", 30, "DAY"))
        self.assertEqual(E.normalize("period", 1, "MONTH"), ("PERIOD", 1, "MONTH"))
        for bad in (("WEEKLY", 1, "DAY"), ("ROLLING", "", "DAY"), ("ROLLING", 0, "DAY"), ("ROLLING", 3651, "DAY"),
                    ("PERIOD", 121, "MONTH"), ("ROLLING", "1.5", "DAY"), ("ROLLING", 5, "WEEK")):
            with self.assertRaises(ValueError, msg=str(bad)):
                E.normalize(*bad)
        self.assertEqual(E.describe(E.Policy()), "Kashbek muddatsiz saqlanadi")
        self.assertIn("30 kun", E.describe(E.Policy(E.ROLLING, 30, E.DAY)))
        self.assertEqual(E.describe(E.Policy(E.PERIOD, 1, E.MONTH)), "Har oy oxirida ishlatilmagan kashbek kuyadi")
        self.assertIn("10 kunlik davr", E.describe(E.Policy(E.PERIOD, 10, E.DAY)))
        self.assertEqual(E.Policy(E.ROLLING, 30, E.DAY).as_dict()["mode"], "ROLLING")
        self.assertEqual(E.Policy().as_dict(), {"mode": "NONE", "value": 0, "unit": "DAY", "label": "Kashbek muddatsiz saqlanadi"})


class BonusExpiryTests(M.BonusPaymentTests):
    def clock(self, day: str, time_: str = "12:00"):
        """Muddat hisobining soatini shu paytga qo'yadi (with ichida)."""
        return patch("apps.cashback.expiry.current_time", return_value=at(day, time_))

    async def set_policy(self, mode, value=0, unit="DAY"):
        from apps.cashback import expiry as E
        from apps.company.models import Company

        async with self.Session() as s:
            company = await s.get(Company, self.company_id)
            changed = await E.apply_policy(s, company, mode, value, unit)
            await s.commit()
            return changed

    async def sweep(self):
        from apps.cashback import expiry as E

        async with self.Session() as s:
            return await E.sweep_tenant(s)

    async def lots(self, customer_id=None):
        return [tuple(r) for r in await self.rows(
            "SELECT source, amount, remaining, expired, expires_at FROM customer_bonus_lots WHERE customer_id = :c ORDER BY id",
            c=customer_id or self.customer_id)]

    async def summary(self):
        from apps.customer.routes import get_customer_summary

        async with self.Session() as s:
            return await get_customer_summary(self.customer_id, session=s, current_user=self.user())

    async def cancel(self, sale):
        from apps.sale.models import Sale
        from apps.sale.services import cancel_sale

        async with self.Session() as s:
            locked = (await s.execute(select(Sale).where(Sale.id == sale.id))).scalar_one()
            snap = await cancel_sale(s, locked, cancelled_by="admin", reason="test", company_id=self.company_id)
            await s.commit()
            return snap

    async def earn_two(self):
        """1 oylik ROLLING (1-noyabrdan); 10-noyabr 1 000 va 12-noyabr 2 000 so'm kashbek (1% qoida)."""
        await self.schema()
        await self.seed_bonus(balance="0", rule_percent="1")
        with self.clock("2026-11-01"):
            self.assertTrue(await self.set_policy("ROLLING", 1, "MONTH"))
        with self.clock("2026-11-10"):
            await self.create(self.sale_data("S-10", total="100000", bonus="0"))
        with self.clock("2026-11-12"):
            await self.create(self.sale_data("S-12", total="200000", bonus="0"))

    async def test_rolling_each_cashback_burns_on_its_own_day(self):
        await self.earn_two()
        self.assertEqual(await self.lots(), [
            ("ACCRUAL", D("1000.00"), D("1000.00"), D("0.00"), at("2026-12-11", "00:00")),
            ("ACCRUAL", D("2000.00"), D("2000.00"), D("0.00"), at("2026-12-13", "00:00"))])
        # 1C navbati: ACCRUAL payloadida kuyish payti
        payloads = [json.loads(p) for (p,) in await self.rows("SELECT payload FROM sync_queue WHERE entity_type = 'BONUS' ORDER BY id")]
        self.assertEqual([p["expires_at"] for p in payloads], ["2026-12-11T00:00:00", "2026-12-13T00:00:00"])
        # 10-dekabr kechqurun: hammasi joyida, eng yaqin kuyish — 1 000 so'm, 10.12 gacha
        with self.clock("2026-12-10", "23:30"):
            got = await self.summary()
            self.assertEqual((got.bonus_balance, got.bonus_expiring, got.bonus_valid_until), (D("3000.00"), D("1000.00"), date(2026, 12, 10)))
            self.assertIn("1 oy", got.bonus_expiry_label)
            self.assertEqual((await self.sweep())["customers"], 0)
        # 11-dekabr 00:30, fon vazifa hali ishlamagan: ko'rsatiladigan balans allaqachon 2 000
        with self.clock("2026-12-11", "00:30"):
            got = await self.summary()
            self.assertEqual((got.bonus_balance, got.bonus_expiring, got.bonus_valid_until), (D("2000.00"), D("2000.00"), date(2026, 12, 12)))
            self.assertEqual(await self.balance(), D("3000.00"))
            result = await self.sweep()
            self.assertEqual((result["customers"], result["expired"]), (1, D("1000.00")))
            self.assertEqual((await self.sweep())["customers"], 0, "ikkinchi aylanish hech narsa kuydirmaydi")
        self.assertEqual(await self.balance(), D("2000.00"))
        rows = await self.bonus_rows()
        self.assertEqual(rows[-1][:2], ("EXPIRE", D("-1000.00")))
        self.assertTrue(rows[-1][2].startswith("CBE-"))
        note = (await self.rows("SELECT note, sale_id FROM customer_bonus_transactions WHERE kind = 'EXPIRE'"))[0]
        self.assertEqual(tuple(note), ("Kashbek muddati tugadi (10.12.2026 gacha edi)", None))
        last = json.loads((await self.rows("SELECT payload FROM sync_queue WHERE entity_type = 'BONUS' ORDER BY id DESC LIMIT 1"))[0][0])
        self.assertEqual((last["kind"], last["amount"], last["expires_at"]), ("EXPIRE", "-1000.00", None))
        # 13-dekabr: ikkinchisi ham kuyadi
        with self.clock("2026-12-13", "00:01"):
            self.assertEqual((await self.sweep())["expired"], D("2000.00"))
        self.assertEqual(await self.balance(), D("0.00"))
        self.assertEqual([l[2:4] for l in await self.lots()], [(D("0.00"), D("1000.00")), (D("0.00"), D("2000.00"))])
        # Balans = harakatlar yig'indisi
        self.assertEqual((await self.rows("SELECT sum(amount) FROM customer_bonus_transactions"))[0][0], D("0.00"))

    async def test_expired_bonus_cannot_pay_even_before_the_sweep(self):
        await self.earn_two()
        with self.clock("2026-12-11", "08:00"):
            with self.assertRaises(HTTPException) as cm:
                await self.create(self.sale_data("S-X", total="3000", bonus="3000"), accrue=False)
            self.assertEqual((cm.exception.status_code, cm.exception.detail["code"]), (409, "BONUS_INSUFFICIENT"))
            self.assertEqual(cm.exception.detail["details"]["balance"], "2000.00")
            # Rad etilgan sotuv iz qoldirmaydi — kuyish ham yozilmagan (fon vazifa yozadi)
            self.assertEqual(await self.balance(), D("3000.00"))
            self.assertEqual([r[0] for r in await self.bonus_rows()], ["ACCRUAL", "ACCRUAL"])
            # Amaldagi 2 000 bilan to'lov o'tadi: shu tranzaksiyada avval kuyish, keyin sarf
            await self.create(self.sale_data("S-OK", total="2000", bonus="2000"), accrue=False)
        self.assertEqual(await self.balance(), D("0.00"))
        self.assertEqual([r[:2] for r in await self.bonus_rows()][2:], [("EXPIRE", D("-1000.00")), ("SPEND", D("-2000.00"))])

    async def test_spend_takes_soonest_and_cancel_restores_same_expiry(self):
        await self.earn_two()
        with self.clock("2026-11-20"):
            sale = await self.create(self.sale_data("S-P", total="1500", bonus="1500"), accrue=False)
        # Avval ertaroq kuyadigan 1 000, keyin ikkinchisidan 500
        self.assertEqual([l[2] for l in await self.lots()], [D("0.00"), D("1500.00")])
        uses = await self.rows("SELECT amount, returned FROM customer_bonus_lot_uses ORDER BY id")
        self.assertEqual([tuple(u) for u in uses], [(D("1000.00"), D("0.00")), (D("500.00"), D("0.00"))])
        # Storno o'sha kuni: har qism o'z partiyasiga, o'sha muddati bilan qaytadi
        with self.clock("2026-11-21"):
            snap = await self.cancel(sale)
        self.assertEqual(snap["bonus_refunded"], D("1500.00"))
        self.assertEqual(await self.lots(), [
            ("ACCRUAL", D("1000.00"), D("1000.00"), D("0.00"), at("2026-12-11", "00:00")),
            ("ACCRUAL", D("2000.00"), D("2000.00"), D("0.00"), at("2026-12-13", "00:00"))])
        # Yana sarf, storno esa birinchi partiya kuyib bo'lgach (12-dekabr): 1 000 — 7 kunlik yangi partiya,
        # 500 — hali tirik ikkinchi partiyaga
        with self.clock("2026-11-22"):
            sale2 = await self.create(self.sale_data("S-P2", total="1500", bonus="1500"), accrue=False)
        with self.clock("2026-12-12", "10:00"):
            snap = await self.cancel(sale2)
            self.assertEqual(snap["bonus_refunded"], D("1500.00"))
            self.assertEqual(await self.balance(), D("3000.00"))
            self.assertEqual(await self.lots(), [
                ("ACCRUAL", D("1000.00"), D("0.00"), D("0.00"), at("2026-12-11", "00:00")),
                ("ACCRUAL", D("2000.00"), D("2000.00"), D("0.00"), at("2026-12-13", "00:00")),
                ("REFUND", D("1000.00"), D("1000.00"), D("0.00"), at("2026-12-20", "00:00"))])
            got = await self.summary()
            self.assertEqual((got.bonus_balance, got.bonus_expiring, got.bonus_valid_until), (D("3000.00"), D("2000.00"), date(2026, 12, 12)))
        # Qo'shimcha muddat ham o'tadi
        with self.clock("2026-12-20", "00:05"):
            self.assertEqual((await self.sweep())["expired"], D("3000.00"))
        self.assertEqual(await self.balance(), D("0.00"))
        self.assertEqual([r[:2] for r in await self.bonus_rows()][-2:], [("EXPIRE", D("-2000.00")), ("EXPIRE", D("-1000.00"))])

    async def test_cancel_does_not_revoke_cashback_that_already_burned(self):
        from apps.sale.models import Sale

        await self.earn_two()
        async with self.Session() as s:
            first = (await s.execute(select(Sale).where(Sale.external_id == "S-10"))).scalar_one()
            second = (await s.execute(select(Sale).where(Sale.external_id == "S-12"))).scalar_one()
        with self.clock("2026-12-11", "09:00"):
            # S-10 kashbeki (1 000) kuyib bo'lgan: storno uni ikkinchi marta olmaydi
            snap = await self.cancel(first)
            self.assertEqual(snap["bonus_revoked"], D("0"))
            self.assertEqual(await self.balance(), D("2000.00"))
            # S-12 kashbeki tirik: storno uni o'z partiyasidan qaytarib oladi
            snap = await self.cancel(second)
            self.assertEqual(snap["bonus_revoked"], D("2000.00"))
        self.assertEqual(await self.balance(), D("0.00"))
        self.assertEqual([l[2:4] for l in await self.lots()], [(D("0.00"), D("1000.00")), (D("0.00"), D("0.00"))])

    async def test_period_mode_burns_everything_at_the_period_end(self):
        await self.schema()
        await self.seed_bonus(balance="0", rule_percent="1")
        # 10 kunlik davr 1-noyabrdan: 7-noyabrda olingan 10-noyabr oxirida kuyadi
        with self.clock("2026-11-01", "09:00"):
            await self.set_policy("PERIOD", 10, "DAY")
        with self.clock("2026-11-07"):
            await self.create(self.sale_data("S-1", total="100000", bonus="0"))
        with self.clock("2026-11-10", "22:00"):
            await self.create(self.sale_data("S-2", total="50000", bonus="0"))
            got = await self.summary()
            self.assertEqual((got.bonus_balance, got.bonus_expiring, got.bonus_valid_until), (D("1500.00"), D("1500.00"), date(2026, 11, 10)))
        with self.clock("2026-11-11", "00:10"):
            await self.create(self.sale_data("S-3", total="70000", bonus="0"))   # yangi davr; hisoblashdan oldin eskisi kuyadi
        self.assertEqual(await self.balance(), D("700.00"))
        kinds = [r[:2] for r in await self.bonus_rows()]
        self.assertEqual(kinds, [("ACCRUAL", D("1000.00")), ("ACCRUAL", D("500.00")), ("EXPIRE", D("-1500.00")), ("ACCRUAL", D("700.00"))])
        self.assertEqual((await self.lots())[-1][4], at("2026-11-21", "00:00"))
        # Oylik davrga o'tish (18-noyabr): yig'ilgan 700 ham oy oxirida; noyabrda olingan hammasi 1-dekabrda kuyadi
        with self.clock("2026-11-18"):
            self.assertTrue(await self.set_policy("PERIOD", 1, "MONTH"))
        with self.clock("2026-11-30", "21:00"):
            await self.create(self.sale_data("S-4", total="30000", bonus="0"))
        self.assertEqual({l[4] for l in await self.lots() if l[2] > 0}, {at("2026-12-01", "00:00")})
        with self.clock("2026-12-01", "00:00"):
            result = await self.sweep()
        self.assertEqual((result["customers"], result["expired"]), (1, D("1000.00")))
        self.assertEqual(await self.balance(), D("0.00"))
        self.assertEqual((await self.bonus_rows())[-1][:2], ("EXPIRE", D("-1000.00")), "bitta sana — bitta harakat")

    async def test_policy_change_recounts_legacy_and_none_never_burns(self):
        from apps.cashback import expiry as E

        await self.schema()
        await self.seed_bonus(balance="30000", rule_percent="")
        await self.exec_sql("INSERT INTO customers (name, external_id, company_id, balance, bonus_balance, created_at) "
                            "VALUES ('Vali', 'C-2', :c, 0, 8000, now())", c=self.company_id)
        other = (await self.rows("SELECT id FROM customers WHERE external_id = 'C-2'"))[0][0]
        # Muddatsiz (standart): eski balans partiyasiz; birinchi sarfda OPENING partiya ochiladi, muddati yo'q
        with self.clock("2026-11-05"):
            await self.create(self.sale_data("S-1", total="5000", bonus="5000"), accrue=False)
        self.assertEqual(await self.lots(), [("OPENING", D("30000.00"), D("25000.00"), D("0.00"), None)])
        self.assertEqual(await self.lots(other), [])
        with self.clock("2030-01-01"):
            self.assertEqual(await self.sweep(), {"active": False, "opened": 0, "customers": 0, "expired": D("0")})
        # 30 kunlik muddat yoqiladi (10-noyabr): hamma yig'ilgan keshbek — partiyasiz balans ham — shu kundan sanaladi
        with self.clock("2026-11-10"):
            self.assertTrue(await self.set_policy("ROLLING", 30, "DAY"))
            self.assertFalse(await self.set_policy("ROLLING", "30", "day"), "o'zgarmagan sozlama hech narsaga tegmaydi")
        self.assertEqual([l[4] for l in await self.lots()], [at("2026-12-11", "00:00")])
        self.assertEqual(await self.lots(other), [("OPENING", D("8000.00"), D("8000.00"), D("0.00"), at("2026-12-11", "00:00"))])
        # Qisqartirish (20-noyabr, 5 kun): o'zgarish kunidan — birdan kuyib ketmaydi
        with self.clock("2026-11-20"):
            self.assertTrue(await self.set_policy("ROLLING", 5, "DAY"))
            self.assertEqual((await self.sweep())["customers"], 0)
        self.assertEqual([l[4] for l in await self.lots()], [at("2026-11-26", "00:00")])
        # Balans qo'lda o'zgargan (tozalash, SQL): partiyalar o'zi tuzaladi — kamiga yechadi, ortig'iga partiya ochadi
        await self.exec_sql("UPDATE customers SET bonus_balance = 20000 WHERE id = :i", i=self.customer_id)
        await self.exec_sql("UPDATE customers SET bonus_balance = 9500 WHERE id = :i", i=other)
        with self.clock("2026-11-22"):
            result = await self.sweep()
            self.assertEqual((result["opened"], result["customers"]), (1, 0))
            await self.create(self.sale_data("S-2", total="1000", bonus="1000"), accrue=False)
        self.assertEqual([l[1:3] for l in await self.lots()], [(D("30000.00"), D("19000.00"))])
        self.assertEqual([l[1:5] for l in await self.lots(other)], [
            (D("8000.00"), D("8000.00"), D("0.00"), at("2026-11-26", "00:00")),
            (D("1500.00"), D("1500.00"), D("0.00"), at("2026-11-28", "00:00"))])
        # Muddatsizga qaytarish: hech narsa kuymaydi; qayta yoqish — yana shu kundan
        with self.clock("2026-11-24"):
            self.assertTrue(await self.set_policy("NONE"))
        self.assertEqual({l[4] for l in await self.lots()} | {l[4] for l in await self.lots(other)}, {None})
        with self.clock("2027-06-01"):
            self.assertFalse((await self.sweep())["active"])
            got = await self.summary()
            self.assertEqual((got.bonus_balance, got.bonus_expiring, got.bonus_valid_until, got.bonus_expiry_label), (D("19000.00"), D("0"), None, None))
            # Eski qoida bo'yicha muddati o'tib bo'lganlar almashtirish paytida kuyadi, qolgani yangi qoidaga o'tadi
            self.assertTrue(await self.set_policy("ROLLING", 10, "DAY"))
        with self.clock("2027-06-20"):
            self.assertTrue(await self.set_policy("PERIOD", 1, "MONTH"))
        self.assertEqual((await self.balance(), (await self.rows("SELECT bonus_balance FROM customers WHERE id = :i", i=other))[0][0]),
                         (D("0.00"), D("0.00")))
        self.assertEqual((await self.rows("SELECT count(*), sum(amount) FROM customer_bonus_transactions WHERE kind = 'EXPIRE'"))[0],
                         (2, D("-28500.00")))
        async with self.Session() as s:
            pol = await E.policy(s, self.company_id)
        self.assertEqual((pol.mode, pol.value, pol.unit, pol.since), ("PERIOD", 1, "MONTH", at("2027-06-20")))

    async def test_return_credit_keeps_expiry_and_burned_part_is_not_reclaimed(self):
        from apps.sale.models import SaleReturn
        from apps.sale.schemas import ReturnCreate
        from apps.sale.services import cancel_return, create_return_idempotent

        await self.earn_two()
        with self.clock("2026-11-20"):
            sale = await self.create(self.sale_data("S-P", total="100000", bonus="3000"), accrue=False)
        self.assertEqual(await self.balance(), D("0.00"))
        ret = ReturnCreate(external_id="R-1", sale_id=sale.id, total_amount="3000", discount_amount="0",
                           items=[{"product_id": self.product_id, "quantity": "0.03", "price": "100000", "amount": "3000"}],
                           payments=[{"payment_type": "BONUS", "amount": "3000"}])
        with self.clock("2026-12-05"):
            async with self.Session() as s:
                sale_return, _ = await create_return_idempotent(s, ret, cashier_id=None, company_id=self.company_id)
                await s.commit()
        # Bonus o'z partiyalariga, o'sha muddat bilan qaytdi
        self.assertEqual([(l[2], l[4]) for l in await self.lots()], [(D("1000.00"), at("2026-12-11", "00:00")), (D("2000.00"), at("2026-12-13", "00:00"))])
        # 12-dekabr: 1 000 kuygan; qaytarish bekor qilinsa faqat tirik 2 000 qayta yechiladi
        with self.clock("2026-12-12", "09:00"):
            async with self.Session() as s:
                r = (await s.execute(select(SaleReturn).where(SaleReturn.id == sale_return.id))).scalar_one()
                snap = await cancel_return(s, r, cancelled_by="admin", company_id=self.company_id)
                await s.commit()
        self.assertEqual(snap["bonus_reclaimed"], D("3000.00") - D("1000.00"))
        self.assertEqual(await self.balance(), D("0.00"))

    async def test_admin_page_form_and_api(self):
        from apps.cashback.routes import cashback_settings as api_settings, list_bonus_transactions
        from apps.retail_admin import di
        from apps.retail_admin.routes import cashback_expiry_settings, cashback_page
        from apps.sync.schemas import CatalogSettings
        from apps.user.models import UserType

        await self.earn_two()
        admin = SimpleNamespace(id=1, company_id=self.company_id, user_type=UserType.ADMIN, username="admin", branch_id=None)
        di._current_section.set("cashback")
        with self.clock("2026-12-05"):
            async with self.Session() as s:
                html = (await cashback_page(req("/retail-admin/cashback"), session=s, user=admin)).body.decode()
            for needle in ("Kashbek muddati", 'action="/retail-admin/cashback/expiry"', 'data-mode="ROLLING"', 'data-value="1"',
                           'data-unit="MONTH"', "7 kunda kuyadi", "10.12.2026 gacha", "12.12.2026 gacha", 'id="dlg-cb-exp"',
                           "3-qadam · Saqlanadi", "Dastur ishlayapti", "Har bir xarid summasidan <b>1%</b> kashbek qaytadi",
                           "Kashbek tarixi", 'data-kind="ACCRUAL"', "Ko‘p beriladigan savollar"):
                self.assertIn(needle, html, needle)
            # Forma: xato qiymat rad etiladi, sozlama o'zgarmaydi
            async with self.Session() as s:
                loc = (await cashback_expiry_settings(req("/retail-admin/cashback"), bonus_expiry_mode="ROLLING", bonus_expiry_value="0",
                                                      bonus_expiry_unit="DAY", session=s, user=admin)).headers["location"]
            self.assertIn("err=", loc)
            self.assertIn("dlg=expiry", loc, "xato bo'lsa o'sha oyna qayta ochiladi")
            async with self.Session() as s:
                loc = (await cashback_expiry_settings(req("/retail-admin/cashback"), bonus_expiry_mode="ROLLING", bonus_expiry_value="1",
                                                      bonus_expiry_unit="MONTH", session=s, user=admin)).headers["location"]
            self.assertIn("o%27zgarmadi", loc.replace("%E2%80%98", "%27").replace("o'zgarmadi", "o%27zgarmadi"))
            # API: sozlama va har kirimning kuyish payti
            async with self.Session() as s:
                conf = await api_settings(session=s, current_user=self.user())
                self.assertEqual((conf.expiry.mode, conf.expiry.value, conf.expiry.unit), ("ROLLING", 1, "MONTH"))
                self.assertEqual((conf.bonus_pay_enabled, conf.expiry.period_end), (True, None))
                txs = await list_bonus_transactions(session=s, current_user=self.user(), synced_to_1c=None, mark_synced=False,
                                                    customer_id=None, sale_id=None, kind=None, date_from=None, date_to=None, skip=0, limit=100)
            self.assertEqual([(t.kind, t.expires_at) for t in txs], [("ACCRUAL", at("2026-12-13", "00:00")), ("ACCRUAL", at("2026-12-11", "00:00"))])
            # Forma: davr usuliga o'tish
            async with self.Session() as s:
                loc = (await cashback_expiry_settings(req("/retail-admin/cashback"), bonus_expiry_mode="PERIOD", bonus_expiry_value="1",
                                                      bonus_expiry_unit="MONTH", session=s, user=admin)).headers["location"]
            self.assertIn("msg=", loc)
            async with self.Session() as s:
                conf = await api_settings(session=s, current_user=self.user())
                html = (await cashback_page(req("/retail-admin/cashback"), session=s, user=admin)).body.decode()
            self.assertEqual((conf.expiry.mode, conf.expiry.period_start, conf.expiry.period_end),
                             ("PERIOD", at("2026-12-01", "00:00"), at("2027-01-01", "00:00")))
            self.assertIn('data-period-start="2026-12-01"', html)
            self.assertIn("31.12.2026 gacha", html)
            self.assertIn("Oy oxirigacha", html)
            self.assertIn("01.12.2026 — 31.12.2026", html)
        # Faqat o'qiy oladigan rol o'zgartira olmaydi
        viewer = SimpleNamespace(id=2, company_id=self.company_id, user_type=UserType.CASHIER, username="kassir", branch_id=self.b1)
        async with self.Session() as s:
            loc = (await cashback_expiry_settings(req("/retail-admin/cashback"), bonus_expiry_mode="NONE", bonus_expiry_value="",
                                                  bonus_expiry_unit="DAY", session=s, user=viewer)).headers["location"]
        self.assertIn("err=", loc)
        self.assertEqual(CatalogSettings(bonus_expiry_mode="PERIOD", bonus_expiry_value=1, bonus_expiry_unit="MONTH").model_dump()["bonus_expiry_mode"], "PERIOD")


    async def test_page_states_empty_program_and_read_only_role(self):
        from apps.retail_admin import di
        from apps.retail_admin.routes import cashback_page
        from apps.user.models import UserType

        await self.schema()
        await self.seed_bonus(balance="0", rule_percent="")
        admin = SimpleNamespace(id=1, company_id=self.company_id, user_type=UserType.ADMIN, username="admin", branch_id=None)
        di._current_section.set("cashback")
        # Qoida yo'q: dastur «yig'ilmayapti» deb ochiq aytadi, muddatsiz, to'lash yoqilgan; KPI'da kuyish yo'q
        async with self.Session() as s:
            html = (await cashback_page(req("/retail-admin/cashback"), session=s, user=admin)).body.decode()
        for needle in ("Kashbek yig‘ilmayapti", "Qoida yo‘q", "Hali kashbek qoidasi yo‘q", "Muddatsiz", 'data-mode="NONE"',
                       "Hali harakat yo‘q", 'id="dlg-cb-new"', ">Sozlash<"):
            self.assertIn(needle, html, needle)
        for absent in ("kunda kuyadi", 'id="cb-hist-chips"'):
            self.assertNotIn(absent, html, absent)
        # Faqat o'qiy oladigan rol: sozlamalar ko'rinadi, lekin saqlash tugmasi va qoida oynalari yo'q.
        # `cashback` bo'limi `ro` bo'lgan yagona rol avval CASHIER edi — kassir endi faqat kassada (2026-12-08),
        # shuning uchun ko'rish huquqi ATAYLAB `admin_sections` bilan beriladi (ADMIN, bo'lim `ro`).
        viewer = SimpleNamespace(id=2, company_id=self.company_id, user_type=UserType.ADMIN, username="ro",
                                 branch_id=self.b1, admin_sections={"cashback": "ro"})
        async with self.Session() as s:
            html = (await cashback_page(req("/retail-admin/cashback"), session=s, user=viewer)).body.decode()
        self.assertIn(">Ko‘rish<", html)
        self.assertNotIn('id="dlg-cb-new"', html)
        self.assertNotIn('<button type="submit">Saqlash</button>', html)


for _name in [n for n in dir(M.BonusPaymentTests) if n.startswith("test_")]:
    setattr(BonusExpiryTests, _name, None)


if __name__ == "__main__":
    unittest.main()
