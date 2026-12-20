"""Oshxona v2 hisobotlari (`summary`, `top-products`): storno qilingan sotuv va bekor qilingan qaytarish (real PostgreSQL).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest tests.test_kitchen_v2_report_storno -v

Storno (`cancel_sale`) va qaytarishni bekor qilish (`cancel_return`) haqiqiy yo'l bilan bajariladi: sotuvga bog'langan
oshxona buyurtmasi ham `CANCELLED` (moliyasi) bo'ladi, hisobot esa ularni retail hisobotlaridagi kabi olmaydi.
Oddiy (storno'siz) hisob avvalgidek.
"""
import unittest
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select

from tests import test_kitchen_v2_change_requests as CR
from tests.test_kitchen_v2_orders import FakeRequest, body


class KitchenReportStornoTests(CR.KitchenChangeRequestTests):
    # Asos klassdan faqat baza va yordamchilar olinadi — uning testlari bu yerda qayta yurmaydi
    for _name in [n for n in dir(CR.KitchenChangeRequestTests) if n.startswith("test_")]:
        vars()[_name] = None
    del _name

    async def asyncSetUp(self):
        await super().asyncSetUp()
        # Testda Redis yo'q: `publish()` xotira shinasiga tushsin, har nashrda 1 s timeout kutmasin
        from unittest.mock import AsyncMock, patch
        for target in ("apps.realtime.bus.get_redis", "apps.kitchen.v2.routes_ws.get_redis"):
            p = patch(target, AsyncMock(return_value=None))
            p.start()
            self.addCleanup(p.stop)

    async def reports(self):
        from apps.kitchen.v2.routes_settings import summary, top_products

        today = date.today()
        args = dict(date_from=today, date_to=today, timezone="Asia/Tashkent", branch_id=None)
        return (await self.call(summary, self.manager, **args),
                await self.call(top_products, self.manager, **args, limit=10, sort="quantity"))

    async def test_cancelled_sale_leaves_both_reports(self):
        from apps.kitchen.v2.schemas import OrderLineIn
        from apps.sale.models import Sale, SaleStatus
        from apps.sale.services import cancel_sale

        await self.seed_kitchen()
        keep, _ = await self.takeaway("KEEP", [OrderLineIn(client_line_id="a", product_id=self.suv, quantity="2")])
        gone, _ = await self.takeaway("GONE", [OrderLineIn(client_line_id="a", product_id=self.suv, quantity="3")])
        await self.pay(keep["id"], print_receipt=False)
        paid = await self.pay(gone["id"], print_receipt=False)

        rep, top = await self.reports()                                   # storno'gacha — avvalgidek ikkala sotuv
        self.assertEqual((rep["settled_orders"], rep["sales_total"]), (2, "25000.00"))
        self.assertEqual(sum(Decimal(a["received"]) for a in rep["accounts"]), Decimal("25000"))
        self.assertEqual(top["items"][0]["sold_quantity"], "5.000")

        async with self.tenancy.tenant_session(self.tid) as s:
            sale = await s.get(Sale, paid["sale"]["id"])
            await cancel_sale(s, sale, cancelled_by="test", reason="Xato kiritildi", company_id=self.tid)
            await s.commit()
        async with self.tenancy.tenant_session(self.tid) as s:
            self.assertEqual((await s.get(Sale, paid["sale"]["id"])).status, SaleStatus.CANCELLED)
        self.assertEqual((await self.order_row(gone["id"])).financial_status, "CANCELLED")   # buyurtma ham bekor

        rep, top = await self.reports()
        self.assertEqual((rep["settled_orders"], rep["sales_total"], rep["items_net"]), (1, "10000.00", "10000.00"))
        self.assertEqual(sum(Decimal(a["received"]) for a in rep["accounts"]), Decimal("10000"))
        self.assertEqual(rep["service_modes"][0]["orders"], 1)
        self.assertEqual(top["items"][0]["sold_quantity"], "2.000")
        self.assertEqual(top["totals"], {"sold_amount": "10000.00", "returned_amount": "0.00", "net_amount": "10000.00"})

    async def test_cancelled_return_leaves_summary_and_top_products(self):
        from apps.kitchen.v2.routes_orders import get_order, reverse_items, settle
        from apps.kitchen.v2.schemas import OrderLineIn, RateIn, ReversalIn, ReversalLineIn, SettleIn, SettlePaymentIn
        from apps.sale.models import RETURN_STATUS_CANCELLED, SaleReturn
        from apps.sale.services import cancel_return

        await self.seed_kitchen()
        await self.settings(service_charge=RateIn(enabled=True, rate_percent=Decimal("10")))
        o, _ = await self.takeaway("RET", [OrderLineIn(client_line_id="a", product_id=self.shashlik, quantity="2")])
        cur = await self.call(get_order, self.cashier, o["id"], branch_id=None)
        self.assertEqual(cur["total_amount"], "55000.00")                 # 2 × 25 000 + 10% xizmat
        r = body(await self.call(settle, self.cashier, o["id"], SettleIn(
            expected_version=cur["version"], customer_id=self.customer, debt_due_date=date.today() + timedelta(days=5),
            payments=[SettlePaymentIn(payment_type="DEBT", amount=cur["total_amount"])]), FakeRequest(), branch_id=None))
        item = next(i for i in r["order"]["items"] if i["product_id"] == self.shashlik)
        before, top_before = await self.reports()

        # Qaytarish (qarzdan): hisobotda ko'rinadi — avvalgidek
        body(await self.call(reverse_items, self.cashier, o["id"], ReversalIn(
            expected_version=r["order"]["version"], reason="Mijoz voz kechdi", items=[
                ReversalLineIn(item_id=item["id"], from_state="WAITING", quantity="1", disposition="RELEASE")]),
            FakeRequest(), branch_id=None))
        mid, top_mid = await self.reports()
        self.assertEqual((mid["returns_total"], mid["debt_reduced_by_returns"], mid["service_refunded"]),
                         ("27500.00", "27500.00", "2500.00"))
        self.assertEqual(top_mid["totals"]["returned_amount"], "27500.00")
        self.assertEqual(top_mid["items"][0]["returned_quantity"], "1.000")

        # Qaytarish bekor qilindi (storno) — hisobot qaytarishdan oldingi holatiga qaytadi
        async with self.tenancy.tenant_session(self.tid) as s:
            sr = (await s.execute(select(SaleReturn).where(SaleReturn.sale_id == r["sale"]["id"]))).scalar_one()
            await cancel_return(s, sr, cancelled_by="test", reason="Xato qaytarish", company_id=self.tid)
            await s.commit()
        async with self.tenancy.tenant_session(self.tid) as s:
            self.assertEqual((await s.get(SaleReturn, sr.id)).status, RETURN_STATUS_CANCELLED)
        after, top_after = await self.reports()
        for key in ("settled_orders", "sales_total", "items_net", "service_total", "returns_total", "refund_total",
                    "service_refunded", "debt_issued", "debt_reduced_by_returns", "outstanding_debt", "waiter_commission",
                    "accounts", "waiters", "service_modes"):
            self.assertEqual(after[key], before[key], key)
        self.assertEqual(after["returns_total"], "0.00")
        self.assertEqual(top_after["totals"], top_before["totals"])
        self.assertEqual(top_after["items"][0]["returned_quantity"], "0.000")
        self.assertEqual(top_after["items"][0]["net_quantity"], "2.000")


if __name__ == "__main__":
    unittest.main()
