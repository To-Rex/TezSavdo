"""Kassaning E-POS (fiskal modul) bilan muammolari serverda: `POST /fiscal/events`, «E-POS muammolari» va
«Hamma kassalar» sahifalari (real PostgreSQL).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest tests.test_fiscal_events -v

Qo'riqlanadigan qoidalar: yo'l faqat ko'rish uchun yozadi — chek holati va urinishlar soni o'zgarmaydi (faqat hali PENDING
chekning sababi to'ldiriladi, administrator izohi saqlanadi); kalit bo'yicha idempotent; yaroqsiz yoki juda uzun yozuv
so'rovni yiqitmaydi; token niqoblanadi va xom so'rov / javobni faqat SUPERADMIN ko'radi; boshqa kompaniya ko'rmaydi;
«Hamma kassalar» faqat SUPERADMIN ga.
"""
import os
import unittest
from datetime import datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


class ProblemsUnitTests(unittest.TestCase):
    def test_reasons_are_read_from_the_tills_and_the_modules_words(self):
        from apps.fiscal import problems as P

        c = P.classify
        self.assertEqual(c("UNREACHABLE", "PENDING", "Connection refused", "IKPU (MXIK) kodi yo'q satrlar chekka kirmadi: Non"), "UNREACHABLE")
        self.assertEqual(c("NOT_SENT", "NOT_REQUIRED", "Fiskal chek yuborilmadi: kassir E-POS'ni shu sotuv uchun o'chirgan", None), "OFF")
        self.assertEqual(c("NOT_SENT", "FAILED", "Nasiya (qarzga) sotuv: fiskal chek avtomatik berilmaydi", None), "DEBT")
        self.assertEqual(c("NOT_SENT", "FAILED", "«Suv»: o'ram kodi (packageCode) topilmadi", None), "PACKAGE")
        self.assertEqual(c("NOT_SENT", "NOT_REQUIRED", None, "Fiskal chek shart emas: hech bir tovarda IKPU (MXIK) kodi yo'q — Non"), "NO_IKPU")
        self.assertEqual(c("NOT_SENT", "FAILED", "timeout (20 urinish)", "20 urinishdan so'ng to'xtatildi"), "GAVE_UP")
        self.assertEqual(c("NOT_SENT", "PENDING", "Communicator javob bermadi", None), "UNREACHABLE")
        self.assertEqual(c("REFUSED", "PENDING", "Смена не открыта", None), "SHIFT")
        self.assertEqual(c("REFUSED", "FAILED", "неверная сумма НДС", "IKPU (MXIK) kodi yo'q satrlar chekka kirmadi: Non"), "VAT")
        self.assertEqual(c("REFUSED", "FAILED", "Fiskal modul chek raqamini qaytarmadi", None), "NO_NUMBER")
        self.assertEqual(c("REFUSED", "FAILED", "Неверный код маркировки", None), "MARKING")
        self.assertEqual(c("REFUSED", "FAILED", "что-то ещё", None), "OTHER")
        self.assertLessEqual({c("REFUSED", None, "x", None)}, set(P.REASONS))
        self.assertEqual(set(P.REASON_HINTS), set(P.REASONS))

    def test_token_is_masked_and_till_card_tones(self):
        from apps.fiscal import problems as P

        self.assertEqual(P.mask('{"method": "fastSale", "token": "SECRET-123", "x": 1}'), '{"method": "fastSale", "token": "••••", "x": 1}')
        self.assertNotIn("abc", P.mask("token=abc&method=x"))
        self.assertIsNone(P.mask(None))
        now = datetime(2026, 11, 25, 12, 0)
        row = lambda **kw: SimpleNamespace(**{"link": "OK", "pending": 0, "last_problem": None, "message": None, "down_since": None,   # noqa: E731
                                              "reported_at": now - timedelta(minutes=2), "tenant_id": 1, "id": 1, **kw})
        self.assertEqual(P.till_view(row(), now)["tone"], "ok")
        down = P.till_view(row(link="DOWN", message="Connection refused", down_since=now - timedelta(minutes=40)), now)
        self.assertEqual((down["tone"], down["since"], down["detail"]), ("bad", "40 daqiqa beri", "Connection refused"))
        self.assertEqual(P.till_view(row(pending=3), now)["tone"], "warn")
        self.assertEqual(P.till_view(row(last_problem="НДС"), now)["tone"], "warn")
        stale = P.till_view(row(link="DOWN", reported_at=now - timedelta(hours=3)), now)
        self.assertEqual((stale["tone"], stale["live_tone"], stale["stale"]), ("mute", "bad", True))


if TEST_POSTGRES_URL:
    from tests import test_customer_payments_page as M   # klass nomi modulga olinmaydi — ota testlar bu yerda qayta yurmasin

    req = M.req

    class FiscalEventsTests(M.CustomerPaymentsPageTests):
        for _name in [n for n in dir(M.CustomerPaymentsPageTests) if n.startswith("test_")]:
            vars()[_name] = None
        del _name

        async def asyncSetUp(self):
            await super().asyncSetUp()
            from apps.fiscal.models import FiscalReceipt, FiscalReceiptStatus
            from apps.sale.models import Sale
            from apps.user.models import User, UserType

            async with self.tenancy.tenant_session(self.tid) as s:
                sales = [Sale(external_id=f"S-{i}", total_amount=Decimal("48000"), branch_id=self.branch_id) for i in (1, 2)]
                s.add_all(sales)
                await s.flush()
                s.add_all([FiscalReceipt(sale_id=sales[0].id, status=FiscalReceiptStatus.PENDING, attempts=1),
                           FiscalReceipt(sale_id=sales[1].id, status=FiscalReceiptStatus.PENDING, attempts=2,
                                         response="requeued by admin; was: НДС")])
                await s.commit()
                self.sale1, self.sale2 = sales[0].id, sales[1].id
            self.root = User(id=900, username="root", email="r@c.uz", password="x", user_type=UserType.SUPERADMIN)
            self.at = datetime.now().replace(microsecond=0) - timedelta(minutes=5)

        def event(self, n, **kw):
            from apps.fiscal.schemas import FiscalEventIn
            base = dict(key=f"dev-1:{n}:1764050000000", at=self.at, method="fastSale", outcome="UNREACHABLE", status="PENDING",
                        error="Connection refused", duration_ms=3004, amount=48000,
                        request='{"method": "fastSale", "token": "SECRET-123"}', response=None)
            return FiscalEventIn(**{**base, **kw})

        async def send(self, events, link=None, user=None, device="dev-1"):
            from apps.fiscal.routes import report_fiscal_events
            from apps.fiscal.schemas import FiscalEventsIn
            async with self.tenancy.tenant_session(self.tid) as s:
                return await report_fiscal_events(
                    FiscalEventsIn(device_uuid=device, device_name="KASSA-1", app_version="1.6.6", link=link, events=events),
                    session=s, current_user=user or self.api_user())

        async def rows(self, model, *where):
            from sqlalchemy import select
            async with self.tenancy.tenant_session(self.tid) as s:
                return (await s.execute(select(model).where(*where).order_by(model.id))).scalars().all()

        async def page(self, query="", user=None):
            from apps.retail_admin import di
            from apps.retail_admin.fiscal_problem_pages import fiscal_problems_page
            di._current_section.set("fiscal")
            async with self.tenancy.tenant_session(self.tid) as s:
                resp = await fiscal_problems_page(req("/retail-admin/fiscal/problems", query), session=s, user=user or self.adm)
            return resp

        async def test_problems_are_stored_once_and_never_touch_the_receipt_state(self):
            from apps.fiscal.models import FiscalEvent, FiscalReceipt, FiscalReceiptStatus

            out = await self.send([
                self.event(1, external_id="S-1"),
                self.event(2, external_id="S-2", error="Communicator HTTP 502"),
                self.event(3, external_id="S-9", outcome="REFUSED", status="FAILED", error="неверная сумма НДС", response='{"error": true}'),
                self.event(4, external_id="S-8", outcome="NOT_SENT", status="FAILED", error="Nasiya (qarzga) sotuv: fiskal chek avtomatik berilmaydi",
                           request=None, duration_ms=0),
                self.event(5, outcome="OK", status="DONE", error=None),                    # muammo emas — yozilmaydi, lekin qabul qilinadi
                self.event(6, outcome="BOSHQA"),                                           # noma'lum natija — tashlab ketiladi
                self.event(7, external_id="S-7", outcome="REFUSED", status="FAILED", error="x" * 9000),
            ])
            self.assertEqual((out.saved, len(out.keys)), (7, 7))
            rows = await self.rows(FiscalEvent)
            self.assertEqual([(r.external_id, r.outcome, r.reason, r.sale_id) for r in rows],
                             [("S-1", "UNREACHABLE", "UNREACHABLE", self.sale1), ("S-2", "UNREACHABLE", "UNREACHABLE", self.sale2),
                              ("S-9", "REFUSED", "VAT", None), ("S-8", "NOT_SENT", "DEBT", None), ("S-7", "REFUSED", "OTHER", None)])
            self.assertEqual((rows[0].company_id, rows[0].branch_id, rows[0].username, rows[0].device_name, rows[0].app_version),
                             (self.tid, self.branch_id, "kassir1", "KASSA-1", "1.6.6"))
            self.assertEqual(rows[0].request, '{"method": "fastSale", "token": "••••"}')    # token — niqobda
            self.assertLess(len(rows[4].error), 2100)                                          # uzun matn kesilgan
            self.assertIn("qisqartirildi", rows[4].error)

            receipts = {r.sale_id: r for r in await self.rows(FiscalReceipt)}
            self.assertEqual((receipts[self.sale1].status, receipts[self.sale1].attempts, receipts[self.sale1].response),
                             (FiscalReceiptStatus.PENDING, 1, "Connection refused"))            # faqat sabab to'ldi
            self.assertEqual(receipts[self.sale2].response, "requeued by admin; was: НДС")       # administrator izohi saqlandi

            # qayta kelgan yozuv — yangilanadi (kassa javobni o'qigach to'ldiradi), ikkinchi qator ochilmaydi
            again = await self.send([self.event(1, external_id="S-1", outcome="REFUSED", status="FAILED", error="Смена не открыта")])
            self.assertEqual(again.keys, ["dev-1:1:1764050000000"])
            rows = await self.rows(FiscalEvent)
            self.assertEqual((len(rows), rows[0].outcome, rows[0].reason, rows[0].status), (5, "REFUSED", "SHIFT", "FAILED"))

            # boshqa kompaniya xodimi yuborgan sotuv raqami bu kompaniyaning sotuviga bog'lanmaydi
            stranger = SimpleNamespace(id=77, company_id=self.tid + 1000, branch_id=None, user_type=self.kassir.user_type, username="begona")
            await self.send([self.event(20, external_id="S-1")], user=stranger, device="dev-x")
            other = (await self.rows(FiscalEvent, FiscalEvent.device_uuid == "dev-x"))[0]
            self.assertEqual((other.company_id, other.sale_id), (self.tid + 1000, None))

        async def test_link_state_lives_in_the_central_table(self):
            from sqlalchemy import select

            from apps.fiscal import problems as P
            from apps.fiscal.control_models import FiscalLink
            from apps.fiscal.schemas import FiscalLinkIn

            since = self.at - timedelta(minutes=30)
            await self.send([], link=FiscalLinkIn(state="down", message="Connection refused", at=self.at, down_since=since, pending=3,
                                                  last_problem=None, address="http://127.0.0.1:8347"))
            async with self.tenancy.control_session() as c:
                row = (await c.execute(select(FiscalLink))).scalar_one()
            self.assertEqual((row.tenant_id, row.device_uuid, row.link, row.pending, row.branch_name, row.username, row.down_since),
                             (self.tid, "dev-1", "DOWN", 3, "Chilonzor", "kassir1", since))
            view = (await P.tills(self.tid))[0]
            self.assertEqual((view["tone"], view["title"]), ("bad", "E-POS javob bermayapti"))
            await self.send([], link=FiscalLinkIn(state="ok", at=self.at, pending=0, last_problem="НДС"))
            async with self.tenancy.control_session() as c:
                rows = (await c.execute(select(FiscalLink))).scalars().all()
            self.assertEqual((len(rows), rows[0].link, rows[0].message, rows[0].down_since, rows[0].last_problem), (1, "OK", None, None, "НДС"))
            self.assertEqual(await P.tills(self.tid + 5), [])

            # Kassa nom yubormasa — «Qurilmalar»dagi nomi olinadi
            from apps.device.models import Device
            from apps.fiscal.routes import report_fiscal_events
            from apps.fiscal.schemas import FiscalEventsIn
            async with self.tenancy.tenant_session(self.tid) as s:
                s.add(Device(name="OMBOR-KASSA", device_uuid="dev-2"))
                await s.commit()
                await report_fiscal_events(FiscalEventsIn(device_uuid="dev-2", link=FiscalLinkIn(state="ok")), session=s,
                                           current_user=self.api_user())
            async with self.tenancy.control_session() as c:
                named = (await c.execute(select(FiscalLink).where(FiscalLink.device_uuid == "dev-2"))).scalar_one()
            self.assertEqual(named.device_name, "OMBOR-KASSA")

        async def test_problems_page_scope_raw_bodies_and_excel(self):
            from apps.fiscal.schemas import FiscalLinkIn
            from tests.xlsx_util import table

            await self.send([self.event(1, external_id="S-1"),
                             self.event(2, external_id="S-9", outcome="REFUSED", status="FAILED", error="неверная сумма НДС",
                                        response='{"error": true, "message": "НДС"}'),
                             self.event(3, external_id="S-8", outcome="NOT_SENT", status="NOT_REQUIRED",
                                        error="Fiskal chek yuborilmadi: kassir E-POS'ni shu sotuv uchun o'chirgan", request=None)],
                            link=FiscalLinkIn(state="down", message="Connection refused", at=self.at, down_since=self.at, pending=1))
            html = (await self.page()).body.decode()
            for text in ("KASSA-1", "E-POS javob bermayapti", "QQS yoki summa xatosi", "Kassir E-POS", "неверная сумма НДС",
                         f"/retail-admin/sales/{self.sale1}", "kutmoqda"):
                self.assertIn(text, html, text)
            self.assertNotIn("SECRET-123", html)
            self.assertNotIn('&#34;method&#34;', html)                                         # xom so'rov — ADMIN ga yo'q
            self.assertNotIn("Hamma kassalar", html)
            root = (await self.page(user=self.root)).body.decode()
            self.assertIn("&#34;method&#34;: &#34;fastSale&#34;", root)                        # SUPERADMIN ko'radi (token niqobda)
            self.assertNotIn("SECRET-123", root)
            self.assertIn("Hamma kassalar", root)

            only = (await self.page("reason=VAT")).body.decode()
            self.assertIn("неверная сумма НДС", only)
            self.assertNotIn("kassir E-POS&#39;ni shu sotuv", only.split("<table>", 1)[1])
            self.assertIn("Muammo yo‘q", (await self.page("date_to=2020-01-01&date_from=2019-12-01")).body.decode())

            stranger = SimpleNamespace(id=5, username="x", user_type=self.adm.user_type, company_id=self.tid + 1000, admin_sections=None,
                                       branch_id=None)
            foreign = (await self.page(user=stranger)).body.decode()
            self.assertNotIn("неверная сумма НДС", foreign)                                    # boshqa kompaniya ko'rmaydi
            self.assertNotIn("KASSA-1", foreign)

            xlsx = await self.page("format=xlsx")
            sheet = table(xlsx)
            self.assertEqual(sheet[0][:8], ["Vaqt", "Kassa", "Filial", "Kassir", "Amal", "Hujjat", "Natija", "Sabab"])
            self.assertEqual(len(sheet), 3)                                                    # kassir o'chirgani — muammo emas
            self.assertIn("QQS yoki summa xatosi", [r[7] for r in sheet[1:]])
            self.assertNotIn("Kassir E-POS'ni o'chirgan", [r[7] for r in sheet[1:]])
            off = table(await self.page("format=xlsx&reason=OFF"))                             # so'ralsa — alohida chiqadi
            self.assertEqual([r[7] for r in off[1:]], ["Kassir E-POS'ni o'chirgan"])

        async def test_all_tills_page_is_for_the_superadmin_only(self):
            from apps.fiscal.schemas import FiscalLinkIn
            from apps.retail_admin import di
            from apps.retail_admin.fiscal_problem_pages import fiscal_tills_open, fiscal_tills_page

            await self.send([], link=FiscalLinkIn(state="down", message="Connection refused", at=self.at, down_since=self.at, pending=2))
            di._current_section.set("fiscal")
            denied = await fiscal_tills_page(req("/retail-admin/fiscal/tills"), user=self.adm)
            self.assertEqual(denied.status_code, 303)
            self.assertTrue(denied.headers["location"].startswith("/retail-admin/fiscal/problems?err="))
            denied = await fiscal_tills_open(tenant_id=self.tid, device="dev-1", user=self.adm)
            self.assertTrue(denied.headers["location"].startswith("/retail-admin/fiscal/problems?err="))
            self.assertNotIn("set-cookie", denied.headers)                                   # kompaniya almashmaydi
            html = (await fiscal_tills_page(req("/retail-admin/fiscal/tills"), user=self.root)).body.decode()
            for text in ("KASSA-1", "E-POS javob bermayapti", "Connection refused", "Chilonzor"):
                self.assertIn(text, html, text)
            none = (await fiscal_tills_page(req("/retail-admin/fiscal/tills", "only=stale"), user=self.root)).body.decode()
            self.assertIn("Kassa yo‘q", none)
            resp = await fiscal_tills_open(tenant_id=self.tid, device="dev-1", user=self.root)
            self.assertEqual((resp.status_code, resp.headers["location"]), (303, "/retail-admin/fiscal/problems?device=dev-1"))
            self.assertIn(f"={self.tid}", resp.headers["set-cookie"])
            missing = await fiscal_tills_open(tenant_id=self.tid + 999, device="dev-1", user=self.root)
            self.assertIn("/retail-admin/fiscal/tills", missing.headers["location"])


if __name__ == "__main__":
    unittest.main()
