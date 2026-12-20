"""Telegram kuryer boti: token (getMe), ishga tushirish/to'xtatish (webhook), kuryer kod bilan ulanishi, READY buyurtma
taklifi, «Olaman» (atomar, boshqalarning xabari tahrirlanadi), «Yetkazildi», mijoz tasdig'i → kuryerga xabar,
qaytarish, /orders va /my, admin sahifasi — soxta Telegram API bilan, real PostgreSQL.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:5432/postgres \
        uv run python -m unittest discover -s tests -p 'test_telegram_courier.py' -v
"""
import os
import unittest
import uuid
from decimal import Decimal
from unittest.mock import patch

from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from starlette.requests import Request

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")
TOKEN = "123456789:AAHfakeTOKENfakeTOKENfakeTOKENfakeTOK"
GLOBAL_TOKEN = "987654321:AAHglobalTOKENglobalTOKENglobalTOKEN"


class FakeTelegram:
    """Soxta Bot API: yuborilgan xabarlar va chaqiruvlar yoziladi; message_id ketma-ket."""
    calls: list[tuple[str, dict]] = []
    fail_next: str | None = None
    _mid = 100

    def __init__(self, token):
        self.token = token

    async def _rec(self, method, **p):
        if FakeTelegram.fail_next == method:
            FakeTelegram.fail_next = None
            from apps.telegram_courier.api import TelegramError
            raise TelegramError("soxta xato", 400)
        FakeTelegram.calls.append((method, {**p, "_token": self.token}))

    async def get_me(self):
        await self._rec("getMe")
        return {"id": 999, "username": "mx_courier_bot", "first_name": "MX Kuryer"}

    async def set_webhook(self, url, secret):
        await self._rec("setWebhook", url=url, secret=secret)
        return True

    async def delete_webhook(self):
        await self._rec("deleteWebhook")
        return True

    async def get_webhook_info(self):
        await self._rec("getWebhookInfo")
        wh = [p for m, p in FakeTelegram.calls if m == "setWebhook"]
        return {"url": wh[-1]["url"] if wh else "", "pending_update_count": 0}

    async def get_updates(self, offset, timeout=25):
        return []

    async def send_message(self, chat_id, text, reply_markup=None):
        await self._rec("sendMessage", chat_id=chat_id, text=text, reply_markup=reply_markup)
        FakeTelegram._mid += 1
        return {"message_id": FakeTelegram._mid, "chat": {"id": chat_id}}

    async def edit_message_text(self, chat_id, message_id, text, reply_markup=None):
        await self._rec("editMessageText", chat_id=chat_id, message_id=message_id, text=text, reply_markup=reply_markup)
        return True

    async def edit_reply_markup(self, chat_id, message_id, reply_markup=None):
        await self._rec("editMessageReplyMarkup", chat_id=chat_id, message_id=message_id, reply_markup=reply_markup)
        return True

    async def send_photo(self, chat_id, photo, caption=None, reply_markup=None):
        await self._rec("sendPhoto", chat_id=chat_id, photo=photo, caption=caption, reply_markup=reply_markup)
        FakeTelegram._mid += 1
        return {"message_id": FakeTelegram._mid, "chat": {"id": chat_id}}

    async def set_my_commands(self, commands):
        await self._rec("setMyCommands", commands=commands)
        return True

    async def set_my_description(self, description):
        await self._rec("setMyDescription", description=description)
        return True

    async def set_my_short_description(self, short_description):
        await self._rec("setMyShortDescription", short_description=short_description)
        return True

    async def answer_callback(self, callback_query_id, text=None, show_alert=False):
        await self._rec("answerCallbackQuery", id=callback_query_id, text=text, show_alert=show_alert)
        return True

    async def delete_message(self, chat_id, message_id):
        await self._rec("deleteMessage", chat_id=chat_id, message_id=message_id)
        return True


def sent_to(chat_id):
    return [p for m, p in FakeTelegram.calls if m == "sendMessage" and p["chat_id"] == chat_id]


def edits_for(chat_id):
    return [p for m, p in FakeTelegram.calls if m == "editMessageText" and p["chat_id"] == chat_id]


def calls_of(method, chat_id=None):
    return [p for m, p in FakeTelegram.calls if m == method and (chat_id is None or p.get("chat_id") == chat_id)]


def answer(cq_id):
    return [p for m, p in FakeTelegram.calls if m == "answerCallbackQuery" and p["id"] == cq_id][-1]


def buttons(markup):
    return [b.get("callback_data") or b.get("url") for row in (markup or {}).get("inline_keyboard", []) for b in row]


def req(path, query: str = ""):
    return Request({"type": "http", "http_version": "1.1", "method": "GET", "scheme": "https", "server": ("market.test", 443), "client": ("127.0.0.1", 0),
                    "root_path": "", "path": path, "raw_path": path.encode(), "query_string": query.encode(), "headers": [(b"host", b"market.test")]})


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class TelegramCourierTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.url = make_url(TEST_POSTGRES_URL).set(drivername="postgresql+asyncpg")
        self.env = patch.dict(os.environ, {"CONTROL_DATABASE_URL": self.url.render_as_string(hide_password=False), "PYTHON_DOTENV_DISABLED": "1", "PUBLIC_BASE_URL": ""})
        self.env.start()
        self.addCleanup(self.env.stop)
        from config import tenancy
        import apps  # noqa: F401
        import app  # noqa: F401
        from apps.telegram_courier import api as tg

        self.api_patch = patch.object(tg, "api_for", FakeTelegram)
        self.api_patch.start()
        self.addCleanup(self.api_patch.stop)
        FakeTelegram.calls.clear()
        FakeTelegram.fail_next = None
        self.tenancy = tenancy
        self.admin = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.databases = []
        tenancy.rebind_control(await self.new_db("ctl"))
        await tenancy.ensure_control_schema()
        self.tid = (await tenancy.create_tenant("Courier Market", db_url=await self.new_db("tenant"))).id
        from apps.branch.models import Branch
        from apps.customer.control_models import CustomerAccount, CustomerCompanyLink, CustomerOrder, CustomerOrderItem
        from apps.customer.models import Customer
        from apps.user.models import User, UserType

        async with tenancy.tenant_session(self.tid) as s:
            b1, b2 = Branch(name="Yunusobod", company_id=self.tid, external_id="F-01"), Branch(name="Chilonzor", company_id=self.tid, external_id="F-02")
            s.add_all([b1, b2])
            await s.flush()
            self.b1, self.b2 = b1.id, b2.id
            self.adm = User(username="admin", email="a@c.uz", password="x", user_type=UserType.ADMIN, company_id=self.tid)
            self.c1 = User(username="kuryer1", email="k1@c.uz", password="x", first_name="Bekzod", user_type=UserType.DELIVERER, company_id=self.tid, branch_id=b1.id)
            self.c2 = User(username="kuryer2", email="k2@c.uz", password="x", first_name="Jasur", user_type=UserType.DELIVERER, company_id=self.tid, branch_id=b1.id)
            self.c3 = User(username="kuryer3", email="k3@c.uz", password="x", first_name="Olim", user_type=UserType.DELIVERER, company_id=self.tid, branch_id=b2.id)
            customer = Customer(name="Ali", phone_number="+998901112233", company_id=self.tid)
            s.add_all([self.adm, self.c1, self.c2, self.c3, customer])
            await s.commit()
            self.customer_id = customer.id
        async with tenancy.control_session() as cs:
            acc = CustomerAccount(phone="+998901112233", name="Ali")
            cs.add(acc)
            await cs.flush()
            cs.add(CustomerCompanyLink(account_id=acc.id, tenant_id=self.tid, customer_id=self.customer_id))
            order = CustomerOrder(account_id=acc.id, tenant_id=self.tid, customer_id=self.customer_id, branch_id=self.b1, status="ACCEPTED",
                                  total_amount=Decimal("27000"), address="Yunusobod 4, 12-uy", lat=Decimal("41.3"), lng=Decimal("69.28"), note="Eshik oldiga")
            cs.add(order)
            await cs.flush()
            cs.add_all([CustomerOrderItem(order_id=order.id, product_external_id="A", name="Olma", quantity=Decimal("2"), price=Decimal("10000"), amount=Decimal("20000")),
                        CustomerOrderItem(order_id=order.id, product_external_id="C", name="Choy", quantity=Decimal("1"), price=Decimal("7000"), amount=Decimal("7000"))])
            await cs.commit()
            self.account_id, self.oid = acc.id, order.id

    async def asyncTearDown(self):
        from apps.telegram_courier import poller
        poller.stop_all()
        await self.tenancy.dispose_all()
        self.tenancy._tenant_cache.clear()
        self.tenancy._runtime_ensured.clear()
        async with self.admin.connect() as conn:
            for name in self.databases:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await self.admin.dispose()

    async def new_db(self, tag):
        name = f"test_tgc_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    async def update(self, upd):
        from apps.telegram_courier.service import handle_update
        async with self.tenancy.tenant_session(self.tid):
            await handle_update(self.tid, upd)

    @staticmethod
    def msg(chat_id, text, first_name="Bekzod", username="bek"):
        return {"update_id": 1, "message": {"message_id": 5, "chat": {"id": chat_id, "type": "private"}, "from": {"id": chat_id, "first_name": first_name, "username": username}, "text": text}}

    @staticmethod
    def cb(chat_id, data, cq_id="q1"):
        return {"update_id": 2, "callback_query": {"id": cq_id, "data": data, "from": {"id": chat_id}, "message": {"message_id": 7, "chat": {"id": chat_id, "type": "private"}}}}

    async def order(self):
        from apps.customer.control_models import CustomerOrder
        async with self.tenancy.control_session() as cs:
            return await cs.get(CustomerOrder, self.oid)

    async def test_full_flow(self):
        from apps.customer.control_models import CustomerOrder
        from apps.telegram_courier import service
        from apps.telegram_courier.api import TelegramError
        from apps.telegram_courier.control_models import TelegramCourierLink

        async with self.tenancy.control_session() as cs:
            with self.assertRaises(TelegramError):
                await service.save_token(cs, self.tid, "bad-token", created_by=self.adm.id)
            bot = await service.save_token(cs, self.tid, TOKEN, created_by=self.adm.id)
            await cs.commit()
            self.assertEqual((bot.bot_username, bot.status, bot.mode), ("mx_courier_bot", "STOPPED", "WEBHOOK"))
            with self.assertRaises(TelegramError):   # webhook — faqat https
                await service.start_bot(cs, bot, mode="WEBHOOK", public_base="http://localhost:8002")
            await service.start_bot(cs, bot, mode="WEBHOOK", public_base="https://market.test")
            await cs.commit()
            self.assertEqual(bot.status, "RUNNING")
            self.assertTrue(bot.webhook_url.startswith(f"https://market.test/api/v1/telegram/courier/{self.tid}/webhook/"))
            self.assertEqual([m for m, _ in FakeTelegram.calls if m == "setWebhook"], ["setWebhook"])
            live = await service.live_status(bot)
            self.assertEqual((live["ok"], live["username"], live["webhook_url"]), (True, "mx_courier_bot", bot.webhook_url))
            # Kodlar: c1 va c2 (Yunusobod), c3 (Chilonzor)
            code1 = await service.create_pairing_code(cs, self.tid, self.c1, created_by=self.adm.id)
            code2 = await service.create_pairing_code(cs, self.tid, self.c2, created_by=self.adm.id)
            code3 = await service.create_pairing_code(cs, self.tid, self.c3, created_by=self.adm.id)
            await cs.commit()

        # Ulanish: noto'g'ri kod, keyin to'g'ri; c2 — /start KOD bilan; c3 — kodni yozib
        await self.update(self.msg(1001, "/start"))
        self.assertIn("6 xonali", sent_to(1001)[-1]["text"])
        await self.update(self.msg(1001, "000000"))
        self.assertIn("noto'g'ri", sent_to(1001)[-1]["text"])
        await self.update(self.msg(1001, code1))
        self.assertIn("Bekzod", sent_to(1001)[-1]["text"])
        await self.update(self.msg(1002, f"/start {code2}", first_name="Jasur", username="jasur"))
        await self.update(self.msg(1003, code3, first_name="Olim", username="olim"))
        await self.update(self.msg(1009, code1, first_name="Begona"))   # ishlatilgan kod — boshqa chatdan
        self.assertIn("noto'g'ri", sent_to(1009)[-1]["text"])
        async with self.tenancy.control_session() as cs:
            links = await service.links_of(cs, self.tid)
            self.assertEqual({(l.chat_id, l.user_name, l.user_branch_id) for l in links}, {(1001, "Bekzod", self.b1), (1002, "Jasur", self.b1), (1003, "Olim", self.b2)})

        # Hali READY emas — /orders bo'sh; READY → taklif faqat Yunusobod kuryerlariga
        await self.update(self.msg(1001, "/orders"))
        self.assertIn("yo'q", sent_to(1001)[-1]["text"])
        async with self.tenancy.control_session() as cs:
            o = await cs.get(CustomerOrder, self.oid)
            self.assertEqual(await service.offer_order(cs, o), 0)      # ACCEPTED — taklif yo'q
            o.status = "READY"
            await cs.commit()
        n = await service.offer_order_safe(self.oid)
        self.assertEqual(n, 2)
        offer = sent_to(1001)[-1]
        self.assertIn(f"#{self.oid}", offer["text"])
        self.assertIn("Olma × 2", offer["text"])
        self.assertIn("27 000", offer["text"])
        self.assertIn("Yunusobod", offer["text"])
        self.assertEqual(offer["reply_markup"]["inline_keyboard"][0][0]["callback_data"], f"take:{self.oid}")
        self.assertFalse([p for p in sent_to(1003) if f"#{self.oid}" in p["text"]])   # boshqa filial

        # Ulanmagan chat bosdi → ogohlantirish; c2 oldi; c1 kech qoldi
        await self.update(self.cb(5555, f"take:{self.oid}"))
        self.assertTrue([p for m, p in FakeTelegram.calls if m == "answerCallbackQuery" and p["show_alert"]])
        await self.update(self.cb(1002, f"take:{self.oid}", "q2"))
        o = await self.order()
        self.assertEqual((o.status, o.courier_user_id, o.courier_name), ("COURIER", self.c2.id, "Jasur"))
        self.assertTrue(any("Jasur" in p["text"] and "oldi" in p["text"] for p in edits_for(1001)))   # c1 xabari: Jasur oldi
        mine = edits_for(1002)[-1]
        self.assertIn("Sizning", mine["text"])
        self.assertEqual(mine["reply_markup"]["inline_keyboard"][0][0]["callback_data"], f"cdone:{self.oid}")   # tasdiqlash so'raladi
        await self.update(self.cb(1001, f"take:{self.oid}", "q3"))
        ans = [p for m, p in FakeTelegram.calls if m == "answerCallbackQuery" and p["id"] == "q3"][0]
        self.assertIn("Jasur", ans["text"])
        # /my — c2 da bitta
        await self.update(self.msg(1002, "/my", first_name="Jasur"))
        self.assertIn("Sizning buyurtmangiz", sent_to(1002)[-1]["text"])
        # Qaytarish → READY, qayta taklif; keyin c1 oladi
        await self.update(self.cb(1002, f"drop:{self.oid}", "q4"))
        self.assertEqual((await self.order()).status, "READY")
        self.assertTrue([p for p in sent_to(1001)[-2:] if f"#{self.oid}" in p["text"]])
        await self.update(self.cb(1001, f"take:{self.oid}", "q5"))
        self.assertEqual((await self.order()).courier_user_id, self.c1.id)
        # Yetkazildi — faqat egasi
        await self.update(self.cb(1002, f"done:{self.oid}", "q6"))
        self.assertEqual((await self.order()).status, "COURIER")
        await self.update(self.cb(1001, f"done:{self.oid}", "q7"))
        o = await self.order()
        self.assertEqual(o.status, "DELIVERED")
        self.assertIsNotNone(o.delivered_at)
        async with self.tenancy.control_session() as cs:
            l1 = (await cs.execute(select(TelegramCourierLink).where(TelegramCourierLink.chat_id == 1001))).scalar_one()
            self.assertEqual(l1.deliveries, 1)

        # Mijoz tasdiqlaydi → kuryerga xabar
        from apps.customer import mobile_routes
        with patch.object(mobile_routes, "account_by_token") as fake_acc:
            from apps.customer.control_models import CustomerAccount
            async def _acc(session, authorization=None):
                return await session.get(CustomerAccount, self.account_id)
            fake_acc.side_effect = _acc
            async with self.tenancy.tenant_session(self.tid), self.tenancy.control_session() as cs:
                r = await mobile_routes.confirm_order(self.oid, authorization="Bearer x", session=cs)
        self.assertTrue(r["customer_confirmed_at"])
        self.assertIn("qabul qildi", sent_to(1001)[-1]["text"])

        # Logout va to'xtatish
        await self.update(self.msg(1003, "/logout", first_name="Olim"))
        async with self.tenancy.control_session() as cs:
            self.assertEqual(len(await service.links_of(cs, self.tid)), 2)
            bot = await service.get_bot(cs, self.tid)
            await service.stop_bot(cs, bot)
            await cs.commit()
            self.assertEqual((bot.status, bot.webhook_url), ("STOPPED", None))
            self.assertIn("deleteWebhook", [m for m, _ in FakeTelegram.calls])
            o = await cs.get(CustomerOrder, self.oid)
            o.status, o.courier_user_id, o.courier_name = "READY", None, None
            await cs.commit()
            self.assertEqual(await service.offer_order(cs, o), 0)      # bot to'xtagan — taklif yo'q

        # Admin sahifasi
        from apps.retail_admin import di
        from apps.retail_admin.telegram_pages import telegram_page
        di._current_section.set("telegram")
        async with self.tenancy.tenant_session(self.tid) as ts, self.tenancy.control_session() as cs:
            resp = await telegram_page(req("/retail-admin/telegram"), session=ts, control=cs, user=self.adm)
        html = resp.body.decode()
        self.assertEqual(resp.status_code, 200)
        for needle in ("mx_courier_bot", "Bekzod", "Jasur", "Yunusobod 4", "Ishga tushirish"):
            self.assertIn(needle, html)

    async def test_admin_page_states_and_code_dialog(self):
        """Admin sahifa: ulanmagan → ikki yo'l; o'z boti ulangach «Ishga tushirish»; kod berilganda oyna — kod,
        tayyor havola (t.me/<bot>?start=KOD) va QR, faqat haqiqiy va amaldagi kod uchun; xato bo'lsa o'sha oyna."""
        from urllib.parse import parse_qs, urlsplit

        from apps.retail_admin import di
        from apps.retail_admin.telegram_pages import telegram_code, telegram_page, telegram_start, telegram_token
        from apps.telegram_courier import service
        from apps.user.models import User, UserType

        di._current_section.set("telegram")

        async def page(query="", user=None):
            async with self.tenancy.tenant_session(self.tid) as ts, self.tenancy.control_session() as cs:
                return (await telegram_page(req("/retail-admin/telegram", query), session=ts, control=cs, user=user or self.adm)).body.decode()

        # 1) Bot ulanmagan: uch qadam, holat ochiq aytiladi, o'z botini ulash yo'li bor; kuryerlar ro'yxati shu yerda
        html = await page()
        for needle in ("Bot ulanmagan", "1-qadam · Bot", "2-qadam · Kuryerlar", "3-qadam · Yetkazish", "O‘z botimni ulash (token)",
                       'id="dlg-token"', "0 ta ulangan", "Bekzod", "Kod berish", "Ko‘p beriladigan savollar"):
            self.assertIn(needle, html, needle)
        self.assertNotIn('id="dlg-code"', html)
        # 2) Noto'g'ri token — xato bilan o'sha oyna qayta ochiladi
        async with self.tenancy.tenant_session(self.tid), self.tenancy.control_session() as cs:
            loc = (await telegram_token(token="bad-token", control=cs, user=self.adm)).headers["location"]
        self.assertIn("dlg=token", loc)
        self.assertIn("err=", loc)
        async with self.tenancy.tenant_session(self.tid), self.tenancy.control_session() as cs:
            loc = (await telegram_token(token=TOKEN, control=cs, user=self.adm)).headers["location"]
        self.assertIn("msg=", loc)
        html = await page()
        for needle in ("Bot to‘xtatilgan", "@mx_courier_bot", "Ishga tushirish", 'id="dlg-start"', 'value="WEBHOOK"', 'value="POLLING"',
                       "Tokenni almashtirish", "Texnik ma’lumot"):
            self.assertIn(needle, html, needle)
        # Webhook http manzilda ishga tushmaydi — xato «ishga tushirish» oynasida
        async with self.tenancy.tenant_session(self.tid), self.tenancy.control_session() as cs:
            loc = (await telegram_start(req("/retail-admin/telegram/start"), mode="WEBHOOK", public_base="http://localhost:8002",
                                        control=cs, user=self.adm)).headers["location"]
        self.assertIn("dlg=start", loc)
        async with self.tenancy.tenant_session(self.tid), self.tenancy.control_session() as cs:
            loc = (await telegram_start(req("/retail-admin/telegram/start"), mode="WEBHOOK", public_base="https://market.test",
                                        control=cs, user=self.adm)).headers["location"]
        self.assertIn("msg=", loc)
        html = await page()
        for needle in ("Bot ishlayapti", "To‘xtatish", "https://t.me/mx_courier_bot"):
            self.assertIn(needle, html, needle)
        # 3) Kod berish: javob manzilida kod va xodim; sahifa oynani ochadi — kod, havola, QR
        async with self.tenancy.tenant_session(self.tid) as ts, self.tenancy.control_session() as cs:
            loc = (await telegram_code(user_id=str(self.c1.id), session=ts, control=cs, user=self.adm)).headers["location"]
        qs = parse_qs(urlsplit(loc).query)
        code = qs["code"][0]
        self.assertEqual((len(code), code.isdigit(), qs["uid"][0]), (6, True, str(self.c1.id)))
        html = await page(f"code={code}&uid={self.c1.id}")
        for needle in ('id="dlg-code"', "Bekzod uchun kod", f'id="tg-code-value">{code}<', f"https://t.me/mx_courier_bot?start={code}",
                       "<svg", "kod kutilmoqda", "Yangi kod"):
            self.assertIn(needle, html, needle)
        # Boshqa xodim, noto'g'ri yoki yaroqsiz kod — oyna chiqmaydi (manzilga qo'lda yozilgan kod ko'rsatilmaydi)
        wrong = f"{(int(code) + 1) % 10**6:06d}"
        for query in (f"code={code}&uid={self.c2.id}", f"code={wrong}&uid={self.c1.id}", f"code=abc&uid={self.c1.id}", f"code={code}"):
            self.assertNotIn('id="dlg-code"', await page(query), query)
        # Kuryer kod bilan ulandi — kod ishlatilgan, oyna qayta ochilmaydi, kuryer «ulangan»
        await self.update({"update_id": 1, "message": {"message_id": 5, "chat": {"id": 1001, "type": "private"},
                                                         "from": {"id": 1001, "first_name": "Bekzod", "username": "bek"}, "text": f"/start {code}"}})
        html = await page(f"code={code}&uid={self.c1.id}")
        self.assertNotIn('id="dlg-code"', html)
        for needle in ("1 ta ulangan", "@bek", 'class="tg-state ok"', "Sinov xabari"):
            self.assertIn(needle, html, needle)
        # 4) Faqat o'qiy oladigan rol: holat va ro'yxatlar ko'rinadi, boshqaruv tugmalari va oynalar yo'q
        viewer = User(username="ceo", email="c@c.uz", password="x", user_type=UserType.CEO, company_id=self.tid)
        if di.ROLE_ACCESS.get("CEO", {}).get("telegram") == "ro":
            html = await page(user=viewer)
            self.assertIn("Bot ishlayapti", html)
            for absent in ('id="dlg-token"', 'action="/retail-admin/telegram/codes"', 'class="tg-how"', "Tokenni almashtirish",
                           ">To‘xtatish<", 'action="/retail-admin/telegram/stop"'):
                self.assertNotIn(absent, html, absent)
        async with self.tenancy.control_session() as cs:
            self.assertEqual((await service.stats(cs, self.tid))["links"], 1)

    async def test_shared_global_bot(self):
        """Umumiy bot: A kompaniyasi uni yoqadi, B o'z botida qoladi; bitta kuryer chati ikkalasida; takliflar to'g'ri
        token bilan ketadi, tugmalar buyurtma orqali kompaniyani topadi, kod boshqa kompaniyaniki bo'lsa rad etiladi."""
        from apps.branch.models import Branch
        from apps.customer.control_models import CustomerAccount, CustomerOrder, CustomerOrderItem
        from apps.telegram_courier import service
        from apps.telegram_courier.control_models import TelegramBot
        from apps.user.models import User, UserType

        # B kompaniyasi — o'z boti
        tid_b = (await self.tenancy.create_tenant("Own Shop", db_url=await self.new_db("t2"))).id
        async with self.tenancy.tenant_session(tid_b) as s:
            s.add(Branch(name="Sergeli", company_id=tid_b, external_id="F-01"))
            kb = User(username="kuryerb", email="kb@c.uz", password="x", first_name="Sardor", user_type=UserType.DELIVERER, company_id=tid_b)
            s.add(kb)
            await s.commit()
        async with self.tenancy.control_session() as cs:
            acc = await cs.get(CustomerAccount, self.account_id)
            ob = CustomerOrder(account_id=acc.id, tenant_id=tid_b, customer_id=1, status="READY", total_amount=Decimal("5000"), address="Sergeli 1")
            cs.add(ob)
            await cs.flush()
            cs.add(CustomerOrderItem(order_id=ob.id, product_external_id="N", name="Non", quantity=Decimal("1"), price=Decimal("5000"), amount=Decimal("5000")))
            oid_b = ob.id
            # Umumiy bot hali yo'q — A yoqa olmaydi (admin handler tekshiradi); SUPERADMIN token kiritadi
            self.assertIsNone(await service.get_global_bot(cs))
            g = await service.save_token(cs, service.GLOBAL_TID, GLOBAL_TOKEN, created_by=None)
            self.assertEqual((g.tenant_id, g.kind, g.status), (0, "GLOBAL", "STOPPED"))
            await service.start_bot(cs, g, mode="WEBHOOK", public_base="https://market.test")
            self.assertTrue(g.webhook_url.endswith(f"/telegram/courier/0/webhook/{g.webhook_secret}"))
            # A — umumiy bot; B — o'z boti
            a = await service.use_shared_bot(cs, self.tid, created_by=self.adm.id)
            self.assertEqual((a.kind, a.mode, a.status, a.token_enc), ("SHARED", "SHARED", "RUNNING", ""))
            b = await service.save_token(cs, tid_b, TOKEN, created_by=None)
            await service.start_bot(cs, b, mode="WEBHOOK", public_base="https://market.test")
            code_a1 = await service.create_pairing_code(cs, self.tid, self.c1, created_by=None)
            code_a3 = await service.create_pairing_code(cs, self.tid, self.c3, created_by=None)
            code_b = await service.create_pairing_code(cs, tid_b, kb, created_by=None)
            await cs.commit()
            self.assertEqual(await service.shared_tenant_ids(cs), [self.tid])
            rt = await service.runtime(cs, self.tid)
            self.assertEqual(rt[1].token, GLOBAL_TOKEN)                      # A xabarlari umumiy bot tokeni bilan
            self.assertEqual((await service.runtime(cs, tid_b))[1].token, TOKEN)

        async def g_update(upd):
            async with self.tenancy.tenant_session(self.tid):
                await service.handle_update(service.GLOBAL_TID, upd)

        # Kuryer 3001 umumiy botga: B kodi — rad (B o'z botida), A kodi — ulandi, kompaniya nomi bilan
        await g_update(self.msg(3001, "/start"))
        self.assertIn("6 xonali", sent_to(3001)[-1]["text"])
        await g_update(self.msg(3001, f"/start {code_b}"))
        self.assertIn("Own Shop", sent_to(3001)[-1]["text"])
        self.assertIn("foydalanmaydi", sent_to(3001)[-1]["text"])
        await g_update(self.msg(3001, code_a1))
        last = sent_to(3001)[-1]
        self.assertIn("Bekzod", last["text"])
        self.assertIn("Courier Market", last["text"])
        self.assertEqual(last["_token"], GLOBAL_TOKEN)
        # Shu kuryer B ning o'z botiga ham ulanadi (bitta chat_id, ikki bot) — umumiy bot B ni ko'rmaydi
        async with self.tenancy.tenant_session(tid_b):
            await service.handle_update(tid_b, self.msg(3001, code_b, first_name="Sardor"))
        self.assertEqual(sent_to(3001)[-1]["_token"], TOKEN)
        await g_update(self.msg(3001, "/orders"))
        self.assertIn("yo'q", sent_to(3001)[-1]["text"])                    # A da READY yo'q; B buyurtmasi umumiy botda chiqmaydi
        async with self.tenancy.control_session() as cs:
            self.assertEqual(await service.offer_order(cs, await cs.get(CustomerOrder, oid_b)), 1)   # B — o'z boti orqali
            await cs.commit()
        self.assertEqual(sent_to(3001)[-1]["_token"], TOKEN)
        self.assertNotIn("🏪", sent_to(3001)[-1]["text"])                     # o'z botida kompaniya nomi shart emas

        # A buyurtmasi READY → umumiy bot orqali, kompaniya nomi bilan; faqat Yunusobod kuryeri (3001), Olim ulanmagan
        async with self.tenancy.control_session() as cs:
            o = await cs.get(CustomerOrder, self.oid)
            o.status = "READY"
            await cs.commit()
        self.assertEqual(await service.offer_order_safe(self.oid), 1)
        offer = sent_to(3001)[-1]
        self.assertEqual(offer["_token"], GLOBAL_TOKEN)
        self.assertIn("🏪 Courier Market", offer["text"])
        self.assertEqual(offer["reply_markup"]["inline_keyboard"][0][0]["callback_data"], f"take:{self.oid}")

        # Tugmalar umumiy botda: B buyurtmasini olish — rad; A buyurtmasini olish → COURIER; yetkazildi
        await g_update(self.cb(3001, f"take:{oid_b}", "g1"))
        ans = [p for m, p in FakeTelegram.calls if m == "answerCallbackQuery" and p["id"] == "g1"][0]
        self.assertTrue(ans["show_alert"])
        await g_update(self.cb(3001, f"take:{self.oid}", "g2"))
        o = await self.order()
        self.assertEqual((o.status, o.courier_user_id, o.courier_name), ("COURIER", self.c1.id, "Bekzod"))
        await g_update(self.msg(3001, "/my"))
        self.assertIn("Sizning buyurtmangiz", sent_to(3001)[-1]["text"])
        await g_update(self.cb(3001, f"done:{self.oid}", "g3"))
        self.assertEqual((await self.order()).status, "DELIVERED")

        # Olim (Chilonzor) ulanadi; A umumiy botni o'chiradi → taklif yo'q; qayta yoqadi → bor; umumiy bot to'xtasa → yo'q
        await g_update(self.msg(3003, code_a3, first_name="Olim"))
        self.assertIn("Olim", sent_to(3003)[-1]["text"])
        async with self.tenancy.control_session() as cs:
            o = await cs.get(CustomerOrder, self.oid)
            o.status, o.courier_user_id, o.courier_name, o.branch_id, o.delivered_at = "READY", None, None, None, None
            a = await service.get_bot(cs, self.tid)
            await service.stop_bot(cs, a)
            await cs.commit()
            self.assertEqual((a.kind, a.status), ("SHARED", "STOPPED"))
            self.assertEqual(await service.offer_order(cs, o), 0)
            self.assertEqual(await service.shared_tenant_ids(cs), [])
            await service.start_bot(cs, a, mode="", public_base="")
            self.assertEqual(await service.offer_order(cs, o), 2)          # filialsiz buyurtma — ikkala kuryer
            g = await service.get_global_bot(cs)
            await service.stop_bot(cs, g)
            await cs.commit()
            self.assertIsNone(await service.runtime(cs, self.tid))
            self.assertEqual(await service.offer_order(cs, o), 0)
            # Umumiy bot to'xtagan — kuryer xabari e'tiborsiz (webhook/poller shu qatorni tekshiradi), xato yo'q
            # A o'z botiga qaytadi: tokeni yo'q → False; token kiritsa OWN
            self.assertFalse(await service.use_own_bot(cs, a))
            self.assertEqual((a.kind, a.status, a.mode), ("OWN", "STOPPED", "WEBHOOK"))
            a = await service.save_token(cs, self.tid, TOKEN, created_by=None)
            self.assertEqual(a.kind, "OWN")
            await cs.commit()
            self.assertEqual(len(await service.shared_companies(cs)), 0)
            # B umumiy botga o'tsa — o'z boti to'xtaydi, tokeni qoladi
            b = await service.use_shared_bot(cs, tid_b, created_by=None)
            self.assertEqual((b.kind, b.status, bool(b.token_enc), b.bot_username), ("SHARED", "RUNNING", True, "mx_courier_bot"))
            self.assertIn("deleteWebhook", [m for m, p in FakeTelegram.calls[-3:]])
            rows = await service.shared_companies(cs)
            self.assertEqual([(r["name"], r["status"], r["links"]) for r in rows], [("Own Shop", "RUNNING", 1)])
            self.assertTrue(await service.use_own_bot(cs, b))
            await cs.commit()

        # Admin sahifalari: kompaniya (umumiy bot tanlovi) va SUPERADMIN umumiy bot sahifasi
        from apps.retail_admin import di
        from apps.retail_admin.telegram_pages import telegram_global_page, telegram_page
        di._current_section.set("telegram")
        async with self.tenancy.control_session() as cs:
            await service.use_shared_bot(cs, self.tid, created_by=None)
            await cs.commit()
        async with self.tenancy.tenant_session(self.tid) as ts, self.tenancy.control_session() as cs:
            html = (await telegram_page(req("/retail-admin/telegram"), session=ts, control=cs, user=self.adm)).body.decode()
            self.assertIn("umumiy bot", html)
            self.assertIn("O‘z botimga o‘tish", html)
            self.assertNotIn("Umumiy botni boshqarish", html)          # ADMIN ko'rmaydi
            resp = await telegram_global_page(req("/retail-admin/telegram/global"), control=cs, user=self.adm)
            self.assertEqual(resp.status_code, 303)                     # faqat SUPERADMIN
            sup = User(username="root", email="r@c.uz", password="x", user_type=UserType.SUPERADMIN)
            html = (await telegram_global_page(req("/retail-admin/telegram/global"), control=cs, user=sup)).body.decode()
            self.assertIn("Courier Market", html)
            self.assertIn("Umumiy botni tanlagan kompaniyalar", html)
            self.assertIn("/retail-admin/telegram/global/start", html)
        async with self.tenancy.control_session() as cs:
            self.assertEqual((await cs.execute(select(TelegramBot.kind).where(TelegramBot.tenant_id == 0))).scalar_one(), "GLOBAL")


    async def test_bot_ui(self):
        """Ko'rinish: bot profili (buyruqlar, tavsif), logotipli banner, pastki menyu, sahifali ro'yxat, «Batafsil»,
        ro'yxatdan olish, «Yetkazildi»/«Qaytarish» tasdig'i, hisob, profil va chiqish; eski tugmalar ham ishlaydi."""
        import io
        from PIL import Image
        from apps.company.logo import save_logo
        from apps.customer.control_models import CustomerOrder, CustomerOrderItem
        from apps.telegram_courier import service, ui
        from apps.telegram_courier.control_models import TelegramCourierLink

        self.assertEqual(ui.action_of("/orders@mx_courier_bot"), "orders")
        self.assertEqual(ui.action_of("tayyor buyurtmalar"), "orders")
        self.assertEqual(ui.action_of(ui.BTN_TODAY), "today")
        self.assertIsNone(ui.action_of("salom"))
        self.assertIsNone(ui.welcome_banner(b"not an image"))

        buf = io.BytesIO()
        Image.new("RGBA", (300, 120), (220, 30, 60, 255)).save(buf, "PNG")
        async with self.tenancy.control_session() as cs:
            await save_logo(cs, self.tid, buf.getvalue())
        async with self.tenancy.control_session() as cs:
            bot = await service.save_token(cs, self.tid, TOKEN, created_by=None)
            await service.start_bot(cs, bot, mode="WEBHOOK", public_base="https://market.test")
            code1 = await service.create_pairing_code(cs, self.tid, self.c1, created_by=None)
            code2 = await service.create_pairing_code(cs, self.tid, self.c2, created_by=None)
            await cs.commit()
        self.assertIn("orders", [c["command"] for c in calls_of("setMyCommands")[-1]["commands"]])
        self.assertIn("Courier Market", calls_of("setMyDescription")[-1]["description"])

        # Ulanish: banner (logotipdan JPEG) + xush kelibsiz + pastki menyu
        await self.update(self.msg(1001, f"/start {code1}"))
        photo = calls_of("sendPhoto", 1001)[-1]
        self.assertTrue(photo["photo"].startswith(b"\xff\xd8"))
        self.assertIn("Bekzod", photo["caption"])
        self.assertIn("Courier Market", photo["caption"])
        last = sent_to(1001)[-1]
        self.assertIn("Ulandi", last["text"])
        self.assertEqual(last["reply_markup"]["keyboard"][0][0]["text"], ui.BTN_ORDERS)
        await self.update(self.msg(1002, code2, first_name="Jasur"))

        # 7 ta tayyor buyurtma (Yunusobod) — ro'yxat 2 sahifa
        oids = [self.oid]
        async with self.tenancy.control_session() as cs:
            (await cs.get(CustomerOrder, self.oid)).status = "READY"
            for i in range(6):
                o = CustomerOrder(account_id=self.account_id, tenant_id=self.tid, branch_id=self.b1, status="READY",
                                  total_amount=Decimal("1000") * (i + 1), address=f"Manzil {i}")
                cs.add(o)
                await cs.flush()
                cs.add(CustomerOrderItem(order_id=o.id, name="Non", quantity=Decimal("1"), price=o.total_amount, amount=o.total_amount))
                oids.append(o.id)
            await cs.commit()
        await self.update(self.msg(1001, ui.BTN_ORDERS))
        lst = sent_to(1001)[-1]
        self.assertIn("7 ta", lst["text"])
        self.assertIn("Yunusobod 4, 12-uy", lst["text"])
        self.assertIn(f"lt:{oids[0]}:0", buttons(lst["reply_markup"]))
        self.assertIn(f"card:{oids[0]}", buttons(lst["reply_markup"]))
        self.assertIn("pg:1", buttons(lst["reply_markup"]))
        await self.update(self.cb(1001, "pg:1", "p1"))
        page2 = edits_for(1001)[-1]
        self.assertIn("6.", page2["text"])
        self.assertIn(f"lt:{oids[6]}:1", buttons(page2["reply_markup"]))
        self.assertNotIn(f"lt:{oids[0]}:1", buttons(page2["reply_markup"]))

        # «Batafsil» — to'liq karta («Olaman» + xarita); keyin ro'yxatdan olish → shu karta «sizning»ga aylanadi
        await self.update(self.cb(1001, f"card:{oids[0]}", "c1"))
        card = sent_to(1001)[-1]
        self.assertIn("Tayyor buyurtma", card["text"])
        self.assertIn("📞 +998901112233", card["text"])
        self.assertIn("Olma × 2", card["text"])
        self.assertEqual(buttons(card["reply_markup"])[0], f"take:{oids[0]}")
        self.assertTrue(buttons(card["reply_markup"])[1].startswith("https://maps.google.com/"))
        n_sent = len(sent_to(1001))
        await self.update(self.cb(1001, f"lt:{oids[0]}:0", "l1"))
        self.assertEqual((await self.order()).courier_user_id, self.c1.id)
        self.assertEqual(len(sent_to(1001)), n_sent)                         # karta bor edi — tahrirlandi
        self.assertTrue(any("Sizning buyurtmangiz" in p["text"] for p in edits_for(1001)))
        self.assertIn("6 ta", edits_for(1001)[-1]["text"])                   # ro'yxat yangilandi
        # Kartasiz olish — «sizning buyurtmangiz» kartasi yuboriladi
        await self.update(self.cb(1001, f"lt:{oids[1]}:0", "l2"))
        self.assertIn("Sizning buyurtmangiz", sent_to(1001)[-1]["text"])
        self.assertEqual(buttons(sent_to(1001)[-1]["reply_markup"])[-1], f"cdrop:{oids[1]}")
        # Jasur kech qoldi
        await self.update(self.cb(1002, f"lt:{oids[1]}:0", "l3"))
        self.assertTrue(answer("l3")["show_alert"])
        self.assertIn("Bekzod", answer("l3")["text"])

        # «Yetkazildi» → tasdiq → «Yo'q» (tugmalar qaytadi) → yana → «Ha»
        await self.update(self.cb(1002, f"cdone:{oids[0]}", "d0"))
        self.assertTrue(answer("d0")["show_alert"])                          # boshqaniki
        await self.update(self.cb(1001, f"cdone:{oids[0]}", "d1"))
        self.assertEqual(buttons(calls_of("editMessageReplyMarkup", 1001)[-1]["reply_markup"]), [f"done:{oids[0]}", f"back:{oids[0]}"])
        self.assertEqual((await self.order()).status, "COURIER")
        await self.update(self.cb(1001, f"back:{oids[0]}", "d2"))
        self.assertEqual(buttons(calls_of("editMessageReplyMarkup", 1001)[-1]["reply_markup"])[0], f"cdone:{oids[0]}")
        await self.update(self.cb(1001, f"done:{oids[0]}", "d3"))
        o = await self.order()
        self.assertEqual(o.status, "DELIVERED")
        self.assertIn("yetkazildi", edits_for(1001)[-1]["text"])
        # «Qaytarish» → tasdiq → «Ha» → READY, eski karta tugmasiz
        await self.update(self.cb(1001, f"cdrop:{oids[1]}", "r1"))
        self.assertEqual(buttons(calls_of("editMessageReplyMarkup", 1001)[-1]["reply_markup"])[0], f"drop:{oids[1]}")
        await self.update(self.cb(1001, f"drop:{oids[1]}", "r2"))
        async with self.tenancy.control_session() as cs:
            self.assertEqual((await cs.get(CustomerOrder, oids[1])).status, "READY")
        self.assertTrue(any("navbatga qaytarildi" in p["text"] for p in edits_for(1001)))

        # Hisob, /my (bo'sh), profil va chiqish
        await self.update(self.msg(1001, ui.BTN_TODAY))
        today = sent_to(1001)[-1]["text"]
        self.assertIn("Bugungi hisobim", today)
        self.assertIn("Yetkazildi: <b>1 ta</b> · 27 000 so'm", today)
        self.assertIn("Olinmagan tayyor: 6 ta", today)
        await self.update(self.msg(1001, "/my"))
        self.assertIn("yo'q", sent_to(1001)[-1]["text"])
        await self.update(self.msg(1001, ui.BTN_PROFILE))
        prof = sent_to(1001)[-1]
        for needle in ("Bekzod", "Courier Market", "Yunusobod", "Yetkazgan: 1 ta"):
            self.assertIn(needle, prof["text"])
        self.assertEqual(buttons(prof["reply_markup"]), ["out:ask"])
        await self.update(self.cb(1001, "out:ask", "o1"))
        self.assertEqual(buttons(calls_of("editMessageReplyMarkup", 1001)[-1]["reply_markup"]), ["out:yes", "out:no"])
        await self.update(self.cb(1001, "out:yes", "o2"))
        self.assertEqual(sent_to(1001)[-1]["reply_markup"], {"remove_keyboard": True})
        async with self.tenancy.control_session() as cs:
            self.assertEqual((await cs.execute(select(TelegramCourierLink.status).where(TelegramCourierLink.chat_id == 1001))).scalar_one(), "UNLINKED")
        await self.update(self.msg(1001, ui.BTN_ORDERS))
        self.assertIn("ulanmagansiz", sent_to(1001)[-1]["text"])
        await self.update(self.cb(1001, "pg:0", "o3"))
        self.assertTrue(answer("o3")["show_alert"])

    async def test_webhook_route_checks_secret(self):
        from fastapi import HTTPException
        from apps.telegram_courier import service
        from apps.telegram_courier.routes import webhook

        async with self.tenancy.control_session() as cs:
            bot = await service.save_token(cs, self.tid, TOKEN, created_by=None)
            await service.start_bot(cs, bot, mode="WEBHOOK", public_base="https://market.test")
            await cs.commit()
            secret = bot.webhook_secret

        class R:
            def __init__(self, body): self._b = body
            async def json(self): return self._b

        with self.assertRaises(HTTPException) as ctx:
            await webhook(self.tid, "wrong", R({}), x_secret=None)
        self.assertEqual(ctx.exception.status_code, 404)
        with self.assertRaises(HTTPException) as ctx:
            await webhook(self.tid, secret, R({}), x_secret="other")
        self.assertEqual(ctx.exception.status_code, 404)
        async with self.tenancy.tenant_session(self.tid):
            r = await webhook(self.tid, secret, R(self.msg(2001, "/start")), x_secret=secret)
        self.assertEqual(r, {"ok": True})
        self.assertIn("6 xonali", sent_to(2001)[-1]["text"])


if __name__ == "__main__":
    unittest.main()
