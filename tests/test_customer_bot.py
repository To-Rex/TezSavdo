"""Telegram mijoz boti: o'z boti va umumiy bot, raqam ulashib OTP'siz kirish (mavjud mijoz / yangi mijoz / 1C ga yuborish /
ruxsat yo'q / 1C xatosi), menyu bo'limlari, buyurtma va xarid xabarlari, bloklash, chiqish, do'kon ilovasi (Mini App)
kirishi (`initData` imzosi), qo'shimcha API (QR, qarzlar, tarix, tovarlar), admin sahifasi — soxta Telegram API bilan,
real PostgreSQL.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_customer_bot.py' -v
"""
import asyncio
import json
import os
import time
import unittest
import uuid
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from urllib.parse import urlencode

from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from starlette.requests import Request

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")
TOKEN = "111111111:AAHshopTOKENshopTOKENshopTOKENshopTOK"
GLOBAL_TOKEN = "222222222:AAHglobalSHOPglobalSHOPglobalSHOPglo"
COURIER_TOKEN = "333333333:AAHcourierTOKcourierTOKcourierTOKcou"
BOT_IDS = {TOKEN: 111111111, GLOBAL_TOKEN: 222222222, COURIER_TOKEN: 333333333}
NAMES = {TOKEN: "market_shop_bot", GLOBAL_TOKEN: "mx_shops_bot", COURIER_TOKEN: "mx_courier_bot"}


class FakeTelegram:
    """Soxta Bot API: chaqiruvlar yoziladi; `fail[chat_id] = kod` — shu chatga yuborish xato beradi."""
    calls: list = []
    fail: dict = {}
    _mid = 500

    def __init__(self, token):
        self.token = token

    async def _rec(self, method, **p):
        FakeTelegram.calls.append((method, {**p, "_token": self.token}))

    async def get_me(self):
        await self._rec("getMe")
        return {"id": BOT_IDS.get(self.token, 999), "username": NAMES.get(self.token, "x_bot"), "first_name": "Do'kon"}

    async def set_webhook(self, url, secret):
        await self._rec("setWebhook", url=url, secret=secret)

    async def delete_webhook(self):
        await self._rec("deleteWebhook")

    async def get_webhook_info(self):
        return {"url": "", "pending_update_count": 0}

    async def get_updates(self, offset, timeout=25):
        return []

    async def send_message(self, chat_id, text, reply_markup=None):
        code = FakeTelegram.fail.get(chat_id)
        if code:
            from apps.telegram_courier.api import TelegramError
            raise TelegramError("Forbidden: bot was blocked by the user", code)
        await self._rec("sendMessage", chat_id=chat_id, text=text, reply_markup=reply_markup)
        FakeTelegram._mid += 1
        return {"message_id": FakeTelegram._mid}

    async def edit_message_text(self, chat_id, message_id, text, reply_markup=None):
        await self._rec("editMessageText", chat_id=chat_id, message_id=message_id, text=text, reply_markup=reply_markup)

    async def edit_reply_markup(self, chat_id, message_id, reply_markup=None):
        await self._rec("editMessageReplyMarkup", chat_id=chat_id, message_id=message_id, reply_markup=reply_markup)

    async def send_photo(self, chat_id, photo, caption=None, reply_markup=None, *, filename="banner.jpg", mime="image/jpeg"):
        await self._rec("sendPhoto", chat_id=chat_id, photo=photo, caption=caption, reply_markup=reply_markup, filename=filename, mime=mime)
        FakeTelegram._mid += 1
        return {"message_id": FakeTelegram._mid}

    async def set_my_commands(self, commands):
        await self._rec("setMyCommands", commands=commands)

    async def set_my_description(self, description):
        await self._rec("setMyDescription", description=description)

    async def set_my_short_description(self, short_description):
        await self._rec("setMyShortDescription", short_description=short_description)

    async def set_chat_menu_button(self, menu_button, chat_id=None):
        await self._rec("setChatMenuButton", menu_button=menu_button, chat_id=chat_id)

    async def answer_callback(self, callback_query_id, text=None, show_alert=False):
        await self._rec("answerCallbackQuery", id=callback_query_id, text=text, show_alert=show_alert)

    async def delete_message(self, chat_id, message_id):
        await self._rec("deleteMessage", chat_id=chat_id, message_id=message_id)


def sent(chat_id):
    return [p for m, p in FakeTelegram.calls if m == "sendMessage" and p["chat_id"] == chat_id]


def calls(method, chat_id=None):
    return [p for m, p in FakeTelegram.calls if m == method and (chat_id is None or p.get("chat_id") == chat_id)]


def answer(cq_id):
    return [p for m, p in FakeTelegram.calls if m == "answerCallbackQuery" and p["id"] == cq_id][-1]


def buttons(markup):
    out = []
    for row in (markup or {}).get("inline_keyboard", []):
        for b in row:
            out.append(b.get("callback_data") or b.get("url") or (b.get("web_app") or {}).get("url"))
    return out


def req(path, query: str = ""):
    return Request({"type": "http", "http_version": "1.1", "method": "GET", "scheme": "https", "server": ("market.test", 443), "client": ("127.0.0.1", 0),
                    "root_path": "", "path": path, "raw_path": path.encode(), "query_string": query.encode(), "headers": [(b"host", b"market.test")]})


def post_req(path, data: dict):
    """Form (`application/x-www-form-urlencoded`) bilan POST so'rovi — `request.form()` o'qishi uchun."""
    body = urlencode(data).encode()
    async def receive():
        return {"type": "http.request", "body": body, "more_body": False}
    return Request({"type": "http", "http_version": "1.1", "method": "POST", "scheme": "https", "server": ("market.test", 443),
                    "client": ("127.0.0.1", 0), "root_path": "", "path": path, "raw_path": path.encode(), "query_string": b"",
                    "headers": [(b"host", b"market.test"), (b"content-type", b"application/x-www-form-urlencoded"),
                                (b"content-length", str(len(body)).encode())]}, receive=receive)


def init_data(token, user_id, *, first="Ali", age=0, tamper=False):
    from apps.customer_bot.webapp import sign
    pairs = {"auth_date": str(int(time.time()) - age), "query_id": "AAE1", "user": json.dumps({"id": user_id, "first_name": first})}
    h = sign(token, pairs)
    if tamper:
        pairs["user"] = json.dumps({"id": user_id + 1, "first_name": first})
    return urlencode({**pairs, "hash": h})


class UnitTests(unittest.TestCase):
    def test_init_data_signature(self):
        from apps.customer_bot import webapp
        ok = webapp.verify(init_data(TOKEN, 42), TOKEN)
        self.assertEqual(ok["user"]["id"], 42)
        for bad in (init_data(TOKEN, 42, tamper=True), init_data(GLOBAL_TOKEN, 42), init_data(TOKEN, 42, age=2 * 86400), "", "user=1&hash=00"):
            with self.assertRaises(webapp.InitDataError):
                webapp.verify(bad, TOKEN)

    def test_start_param_and_links(self):
        from apps.customer_bot import bot, service, ui
        self.assertEqual(bot.parse_start("b5"), 5)
        self.assertEqual(bot.parse_start("c17-b3"), 3)       # eski umumiy bot havolasi: kompaniya qismi e'tiborsiz
        self.assertIsNone(bot.parse_start("hello"))
        self.assertIsNone(bot.parse_start("c17"))
        self.assertIsNone(ui.app_url("http://localhost:8002", 5, 5))
        self.assertEqual(ui.app_url("https://m.test/", 0, 17, "order-9"), "https://m.test/tgapp/0?c=17&p=order-9")
        self.assertEqual(ui.action_of("💳 Hisobim"), "balance")
        self.assertEqual(ui.action_of("/orders@market_shop_bot"), "orders")
        own = SimpleNamespace(bot_username="market_shop_bot")
        self.assertEqual(service.bot_link(own), "https://t.me/market_shop_bot")
        self.assertEqual(service.bot_link(own, 2), "https://t.me/market_shop_bot?start=b2")
        self.assertIsNone(service.bot_link(None))

    def test_section_and_roles(self):
        from apps.retail_admin import di
        self.assertIn("customer-bot", di.SECTIONS)
        self.assertEqual(di.ROLE_ACCESS["ADMIN"]["customer-bot"], "rw")
        self.assertEqual(di.ROLE_ACCESS["MANAGER"]["customer-bot"], "rw")
        self.assertNotIn("customer-bot", di.ROLE_ACCESS["CASHIER"])
        self.assertEqual(di.section_of("/retail-admin/customer-bot/settings"), "customer-bot")

    def test_no_code_login_in_bot_or_mini_app(self):
        """Egasining qarori: bot va do'kon ilovasida kod (OTP) bilan kirish yo'q — faqat raqam ulashish. Kod bilan
        kirish mobil ilova yo'llarida (`/mobile/auth/...`) qoladi; bot kodi va ilova skripti ularga murojaat qilmaydi."""
        import glob

        code_login = ("request-code", "request_code", "auth/verify", "verify_code", "send_otp", "CustomerOtp",
                      "sms_providers", "apps.sms", "sms_service")
        files = sorted(glob.glob("apps/customer_bot/*.py")) + ["static/tgapp/shop.js", "templates/tgapp/shop.html",
                                                               "apps/retail_admin/customer_bot_pages.py"]
        self.assertGreater(len(files), 10)
        for path in files:
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
            for needle in code_login:
                self.assertNotIn(needle, text, f"{path}: {needle}")
        with open("static/tgapp/shop.js", encoding="utf-8") as fh:
            js = fh.read()
        self.assertNotIn("/mobile/auth", js)
        # Mobil ilova uchun kod bilan kirish joyida
        from apps.customer import mobile_routes
        paths = {r.path for r in mobile_routes.router.routes}
        self.assertTrue({"/mobile/auth/request-code", "/mobile/auth/verify", "/mobile/auth/refresh"} <= paths)

    def test_name_cleanup(self):
        from apps.customer_bot.register import DEFAULT_NAME, clean_name
        self.assertEqual(clean_name("  Ali ", "Valiyev"), "Ali Valiyev")
        self.assertEqual(clean_name(None, ""), DEFAULT_NAME)

    def test_name_check(self):
        """Ism tekshiruvi (egasining talabi 2026-12-07): o'zbek ismlari o'tadi, faqat raqam / emoji / salomlashish
        o'tmaydi. Qoida qasddan KENG — yolg'on rad bermasin."""
        from apps.customer_bot.register import name_ok, name_problem, tidy_name

        for good in ("Ali Valiyev", "Али Валиев", "O'ktam", "Abdulla-Zoda", "Ali", "A", "A. Valiyev",
                     "G'ulomov Abdulla", "Ёқуб", "Ҳаким", "O‘ktam Karimov", "Muxtor-Sheroz"):
            self.assertTrue(name_ok(good), f"{good!r} o'tishi kerak")
        for bad, code in (("", "empty"), ("   ", "empty"), ("😀😀😀", "no_letter"), ("12345", "no_letter"),
                          ("!!!", "no_letter"), ("---", "no_letter"), ("+998901112233", "no_letter"),
                          ("Ali 123", "bad_chars"), ("😀 Ali", "bad_chars"), ("A@b", "bad_chars"),
                          ("salom", "hello"), ("Hello!", "hello"), ("x" * 121, "too_long")):
            self.assertEqual(name_problem(bad), code, f"{bad!r}")
        # `tidy_name` hech narsani rad etmaydi — faqat bo'shliqlar va uzunlik
        self.assertEqual(tidy_name("  Ali   Valiyev "), "Ali Valiyev")
        self.assertEqual(tidy_name(None), "")


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class CustomerBotTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.url = make_url(TEST_POSTGRES_URL).set(drivername="postgresql+asyncpg")
        self.env = patch.dict(os.environ, {"CONTROL_DATABASE_URL": self.url.render_as_string(hide_password=False),
                                           "PYTHON_DOTENV_DISABLED": "1", "PUBLIC_BASE_URL": ""})
        self.env.start()
        self.addCleanup(self.env.stop)
        from config import tenancy
        import apps  # noqa: F401
        import app  # noqa: F401
        from apps.customer_bot import service
        from apps.telegram_courier import api as tg

        self.api_patch = patch.object(tg, "api_for", FakeTelegram)
        self.api_patch.start()
        self.addCleanup(self.api_patch.stop)
        FakeTelegram.calls.clear()
        FakeTelegram.fail.clear()
        service._profiled.clear()
        from apps.customer_bot import bot as bot_module
        bot_module._prompted.clear()
        self.tenancy = tenancy
        self.admin_engine = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.databases = []
        tenancy.rebind_control(await self.new_db("ctl"))
        await tenancy.ensure_control_schema()
        self.tid = (await tenancy.create_tenant("Shop Market", db_url=await self.new_db("t1"))).id
        self.seed1 = await self.seed(self.tid, "Ali", "+998901112233")

    async def seed(self, tid, name, phone):
        from apps.branch.models import Branch
        from apps.customer.models import Customer
        from apps.product.models import Price, Product
        from apps.sale.models import Cashbox
        from apps.user.models import User, UserType

        async with self.tenancy.tenant_session(tid) as s:
            b1, b2 = Branch(name="Yunusobod", company_id=tid, external_id="F-01"), Branch(name="Chilonzor", company_id=tid, external_id="F-02")
            s.add_all([b1, b2])
            await s.flush()
            k1 = Cashbox(name="Kassa 1", external_id="K-01", branch_id=b1.id, type="CASH")
            customer = Customer(name=name, phone_number=phone, company_id=tid, external_id=f"C-{tid}")
            product = Product(name="Non", company_id=tid, external_id="P-1")
            adm = User(username=f"admin{tid}", email=f"a{tid}@c.uz", password="x", user_type=UserType.ADMIN, company_id=tid)
            s.add_all([k1, customer, product, adm])
            await s.flush()
            s.add(Price(product_id=product.id, branch_id=None, company_id=tid, price=Decimal("10000")))
            await s.commit()
            return SimpleNamespace(b1=b1.id, b2=b2.id, k1=k1.id, customer=customer.id, product=product.id, adm=adm)

    async def asyncTearDown(self):
        from apps.customer_bot import poller
        from apps.telegram_courier import poller as courier_poller
        poller.stop_all()
        courier_poller.stop_all()
        await self.drain()
        await self.tenancy.dispose_all()
        self.tenancy._tenant_cache.clear()
        self.tenancy._runtime_ensured.clear()
        async with self.admin_engine.connect() as conn:
            for name in self.databases:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await self.admin_engine.dispose()

    async def new_db(self, tag):
        name = f"test_cbot_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin_engine.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    async def drain(self):
        from config import tasks
        for _ in range(6):
            pending = [t for t in list(tasks._tasks) if not t.done()]
            if not pending:
                return
            await asyncio.gather(*pending, return_exceptions=True)

    async def update(self, bot_tid, upd):
        from apps.customer_bot.bot import handle_update
        await handle_update(bot_tid, upd)
        await self.drain()

    @staticmethod
    def msg(chat_id, text, first="Ali", username="ali"):
        return {"update_id": 1, "message": {"message_id": 5, "chat": {"id": chat_id, "type": "private"},
                                            "from": {"id": chat_id, "first_name": first, "username": username}, "text": text}}

    @staticmethod
    def contact(chat_id, phone, *, user_id=None, first="Ali", last=None):
        return {"update_id": 2, "message": {"message_id": 6, "chat": {"id": chat_id, "type": "private"}, "from": {"id": chat_id, "first_name": first},
                                            "contact": {"phone_number": phone, "first_name": first, "last_name": last,
                                                        "user_id": chat_id if user_id is None else user_id}}}

    @staticmethod
    def cb(chat_id, data, cq_id="q1", message_id=77):
        return {"update_id": 3, "callback_query": {"id": cq_id, "data": data, "from": {"id": chat_id},
                                                   "message": {"message_id": message_id, "chat": {"id": chat_id, "type": "private"}}}}

    async def own_bot(self):
        from apps.customer_bot import service
        async with self.tenancy.control_session() as cs:
            bot = await service.save_token(cs, self.tid, TOKEN, created_by=1)
            await service.start_bot(cs, bot, mode="WEBHOOK", public_base="https://market.test")
            await cs.commit()
            return bot

    async def link(self, tid, chat_id):
        from apps.customer_bot.control_models import CustomerBotLink
        async with self.tenancy.control_session() as cs:
            return (await cs.execute(select(CustomerBotLink).where(CustomerBotLink.tenant_id == tid, CustomerBotLink.chat_id == chat_id))).scalar_one_or_none()

    async def customers(self, tid):
        from apps.customer.models import Customer
        async with self.tenancy.tenant_session(tid) as s:
            return list((await s.execute(select(Customer).order_by(Customer.id))).scalars().all())

    async def make_order(self, account_id, tid, status="NEW", customer_id=None):
        from apps.customer.control_models import CustomerOrder, CustomerOrderItem
        async with self.tenancy.control_session() as cs:
            o = CustomerOrder(account_id=account_id, tenant_id=tid, customer_id=customer_id, status=status, total_amount=Decimal("20000"),
                              address="Yunusobod 4")
            cs.add(o)
            await cs.flush()
            cs.add(CustomerOrderItem(order_id=o.id, product_external_id="P-1", name="Non", quantity=Decimal("2"), price=Decimal("10000"), amount=Decimal("20000")))
            await cs.commit()
            return o

    async def order(self, oid):
        from apps.customer.control_models import CustomerOrder
        async with self.tenancy.control_session() as cs:
            return await cs.get(CustomerOrder, oid)

    # ------------------------------------------------------------------ o'z boti
    async def test_own_bot_contact_login_menu_and_notifications(self):
        from apps.customer.control_models import CustomerAccount, CustomerCompanyLink
        from apps.customer.mobile_routes import _qr_signer
        from apps.customer_bot import service
        from apps.telegram_courier.api import TelegramError

        async with self.tenancy.control_session() as cs:
            with self.assertRaises(TelegramError):
                await service.save_token(cs, self.tid, "bad-token", created_by=1)
        bot = await self.own_bot()
        self.assertEqual((bot.status, bot.mode, bot.bot_username, bot.app_base), ("RUNNING", "WEBHOOK", "market_shop_bot", "https://market.test"))
        self.assertTrue(bot.webhook_url.startswith(f"https://market.test/api/v1/telegram/shop/{self.tid}/webhook/"))
        menu = calls("setChatMenuButton")[-1]
        self.assertEqual((menu["chat_id"], menu["menu_button"]["type"]), (None, "web_app"))
        self.assertEqual(menu["menu_button"]["web_app"]["url"], f"https://market.test/tgapp/{self.tid}?c={self.tid}")

        # /start (filial QR bilan) → salomlashish + «Raqamni ulashish»
        await self.update(self.tid, self.msg(2001, f"/start b{self.seed1.b2}"))
        first = sent(2001)[-1]
        self.assertIn("Shop Market", first["text"])
        self.assertTrue(first["reply_markup"]["keyboard"][0][0]["request_contact"])
        self.assertEqual((await self.link(self.tid, 2001)).status, "PENDING")
        # Menyuga yozsa — avval raqam so'raladi
        await self.update(self.tid, self.msg(2001, "💳 Hisobim"))
        self.assertIn("Raqamni ulashish", sent(2001)[-1]["text"])
        # Boshqa odamning kontakti — rad
        await self.update(self.tid, self.contact(2001, "+998901112233", user_id=5555))
        self.assertIn("o'z raqamingizni", sent(2001)[-1]["text"])
        # O'z kontakti — kompaniyada bor mijoz → bog'lanadi (filial QR dagi do'kon sukut bo'ladi)
        await self.update(self.tid, self.contact(2001, "998901112233"))
        link = await self.link(self.tid, 2001)
        self.assertEqual((link.status, link.via, link.customer_id, link.phone), ("ACTIVE", "LINKED", self.seed1.customer, "+998901112233"))
        async with self.tenancy.control_session() as cs:
            acc = (await cs.execute(select(CustomerAccount).where(CustomerAccount.phone == "+998901112233"))).scalar_one()
            cl = (await cs.execute(select(CustomerCompanyLink).where(CustomerCompanyLink.account_id == acc.id))).scalar_one()
        self.assertEqual((link.account_id, cl.tenant_id, cl.customer_id, cl.last_branch_id), (acc.id, self.tid, self.seed1.customer, self.seed1.b2))
        texts = [p["text"] for p in sent(2001)[-2:]]
        self.assertIn("Ulandingiz", texts[0])
        self.assertIn(f"https://market.test/tgapp/{self.tid}?c={self.tid}", buttons(sent(2001)[-1]["reply_markup"]))
        self.assertEqual(len(await self.customers(self.tid)), 1)      # yangi mijoz ochilmadi

        # Menyu bo'limlari
        await self.update(self.tid, self.msg(2001, "💳 Hisobim"))
        self.assertIn("Balans", sent(2001)[-1]["text"])
        self.assertIn("qarz yo'q", sent(2001)[-1]["text"])
        await self.update(self.tid, self.msg(2001, "/orders"))
        self.assertIn("Hali buyurtma yo'q", sent(2001)[-1]["text"])
        await self.update(self.tid, self.msg(2001, "🎁 Keshbek"))
        self.assertIn("Keshbek", sent(2001)[-1]["text"])
        await self.update(self.tid, self.msg(2001, "📍 Do'konlar"))
        stores = sent(2001)[-1]
        self.assertIn("Yunusobod", stores["text"])
        self.assertIn(f"br:{self.seed1.b1}", buttons(stores["reply_markup"]))
        await self.update(self.tid, self.cb(2001, f"br:{self.seed1.b1}", "qb"))
        self.assertIn("Yunusobod", answer("qb")["text"])
        await self.update(self.tid, self.msg(2001, "🔲 Kassa uchun QR"))
        photo = calls("sendPhoto", 2001)[-1]
        self.assertEqual((photo["filename"], photo["mime"]), ("qr.png", "image/png"))
        self.assertTrue(photo["photo"].startswith(b"\x89PNG"))
        await self.update(self.tid, self.msg(2001, "nima gap"))
        self.assertIn("Bot nima qiladi", sent(2001)[-1]["text"])

        # Buyurtma xabarlari (picking_service.notify orqali) — tugmalar hodisaga qarab
        from apps.customer import picking_service
        o = await self.make_order(acc.id, self.tid, "NEW", self.seed1.customer)
        await picking_service.notify(self.tid, "created", o)
        await self.drain()
        m = sent(2001)[-1]
        self.assertIn(f"#{o.id}", m["text"])
        self.assertIn(f"oc:{o.id}", buttons(m["reply_markup"]))
        self.assertIn(f"https://market.test/tgapp/{self.tid}?c={self.tid}&p=order-{o.id}", buttons(m["reply_markup"]))
        # Bekor qilish: so'rov → tasdiq → CANCELLED
        await self.update(self.tid, self.cb(2001, f"oc:{o.id}", "qc1"))
        self.assertIn(f"ocy:{o.id}", buttons(calls("editMessageReplyMarkup", 2001)[-1]["reply_markup"]))
        await self.update(self.tid, self.cb(2001, f"ocy:{o.id}", "qc2"))
        self.assertEqual((await self.order(o.id)).status, "CANCELLED")
        self.assertIn("bekor qilindi", answer("qc2")["text"])
        # Yetkazildi → «Qabul qildim» → customer_confirmed_at
        o2 = await self.make_order(acc.id, self.tid, "DELIVERED", self.seed1.customer)
        await picking_service.notify(self.tid, "delivered", o2, courier_name="Bekzod")
        await self.drain()
        self.assertIn(f"ok:{o2.id}", buttons(sent(2001)[-1]["reply_markup"]))
        await self.update(self.tid, self.cb(2001, f"ok:{o2.id}", "qk"))
        self.assertIsNotNone((await self.order(o2.id)).customer_confirmed_at)
        # Begona buyurtmaga tegib bo'lmaydi
        async with self.tenancy.control_session() as cs:
            stranger = CustomerAccount(phone="+998911234567", name="Begona")
            cs.add(stranger)
            await cs.commit()
        o3 = await self.make_order(stranger.id, self.tid, "NEW")
        await self.update(self.tid, self.cb(2001, f"ocy:{o3.id}", "qx"))
        self.assertEqual((await self.order(o3.id)).status, "NEW")
        self.assertTrue(answer("qx")["show_alert"])
        # Buyurtmalar ro'yxati
        await self.update(self.tid, self.msg(2001, "📦 Buyurtmalarim"))
        self.assertIn(f"#{o2.id}", sent(2001)[-1]["text"])
        # Sozlama o'chiq — xabar bormaydi
        async with self.tenancy.control_session() as cs:
            row = await service.get_bot(cs, self.tid)
            row.notify_orders = False
            await cs.commit()
        before = len(sent(2001))
        await picking_service.notify(self.tid, "ready", o2)
        await self.drain()
        self.assertEqual(len(sent(2001)), before)

        # QR payload — kassa skanerlaydigan imzo (mobil ilova bilan bir xil)
        self.assertEqual(_qr_signer.loads(_qr_signer.dumps({"a": acc.id}), max_age=60)["a"], acc.id)

        # Mijoz botni bloklagan → BLOCKED; qayta yozsa ACTIVE
        async with self.tenancy.control_session() as cs:
            row = await service.get_bot(cs, self.tid)
            row.notify_orders = True
            await cs.commit()
        FakeTelegram.fail[2001] = 403
        await picking_service.notify(self.tid, "ready", o2)
        await self.drain()
        self.assertEqual((await self.link(self.tid, 2001)).status, "BLOCKED")
        FakeTelegram.fail.clear()
        await self.update(self.tid, self.msg(2001, "/help"))
        self.assertEqual((await self.link(self.tid, 2001)).status, "ACTIVE")

        # Chiqish
        await self.update(self.tid, self.cb(2001, "out:yes", "qo"))
        self.assertEqual((await self.link(self.tid, 2001)).status, "UNLINKED")
        await self.update(self.tid, self.msg(2001, "/orders"))
        self.assertIn("Raqamni ulashish", sent(2001)[-1]["text"])

    async def test_signup_rules_and_1c(self):
        from apps.company.models import Company
        from apps.customer_bot import service
        from fastapi import HTTPException

        await self.own_bot()
        # 1) Yangi raqam, 1C sozlanmagan — TezSavdo da yangi mijoz (Telegram ismi bilan)
        await self.update(self.tid, self.msg(2101, "/start"))
        await self.update(self.tid, self.contact(2101, "+998935550001", first="Vali", last="Karimov"))
        link = await self.link(self.tid, 2101)
        self.assertEqual((link.status, link.via), ("ACTIVE", "CREATED"))
        new = [c for c in await self.customers(self.tid) if c.phone_number == "+998935550001"]
        self.assertEqual((len(new), new[0].name, new[0].external_id), (1, "Vali Karimov", None))
        self.assertIn("Ro'yxatdan o'tdingiz", sent(2101)[-2]["text"])
        # Qayta ulashsa — o'sha mijoz (EXISTING), dublikat yo'q
        await self.update(self.tid, self.contact(2101, "+998935550001", first="Vali"))
        self.assertEqual(len([c for c in await self.customers(self.tid) if c.phone_number == "+998935550001"]), 1)

        # 2) 1C sozlangan: avval 1C da (add_client), o'sha kod bilan yoziladi
        async with self.tenancy.tenant_session(self.tid) as s:
            comp = await s.get(Company, self.tid)
            comp.base_url, comp.onec_login, comp.onec_password = "http://1c.test", "u", "p"
            await s.commit()
        with patch("apps.customer.routes.create_client_in_1c", AsyncMock(return_value="K-77")) as onec:
            await self.update(self.tid, self.msg(2102, "/start"))
            await self.update(self.tid, self.contact(2102, "+998935550002", first="Olim"))
        self.assertEqual(onec.await_count, 1)
        self.assertEqual(onec.await_args.kwargs["phone"], "+998935550002")
        self.assertIn("Telegram bot", onec.await_args.kwargs["comment"])
        made = [c for c in await self.customers(self.tid) if c.phone_number == "+998935550002"]
        self.assertEqual((len(made), made[0].external_id), (1, "K-77"))
        # 1C javob bermadi — mijoz ochilmaydi, «keyinroq» deyiladi, xato sahifada
        with patch("apps.customer.routes.create_client_in_1c", AsyncMock(side_effect=HTTPException(502, "1C javob bermadi"))):
            await self.update(self.tid, self.msg(2103, "/start"))
            await self.update(self.tid, self.contact(2103, "+998935550003"))
        self.assertIn("birozdan keyin", sent(2103)[-1]["text"])
        self.assertFalse([c for c in await self.customers(self.tid) if c.phone_number == "+998935550003"])
        self.assertEqual((await self.link(self.tid, 2103)).status, "PENDING")
        async with self.tenancy.control_session() as cs:
            self.assertIn("1C", (await service.get_bot(cs, self.tid)).last_error)
        # «1C ga yuborish» o'chiq — 1C chaqirilmaydi
        async with self.tenancy.control_session() as cs:
            row = await service.get_bot(cs, self.tid)
            row.signup_1c = False
            await cs.commit()
        with patch("apps.customer.routes.create_client_in_1c", AsyncMock(return_value="K-88")) as onec:
            await self.update(self.tid, self.contact(2103, "+998935550003"))
        self.assertEqual(onec.await_count, 0)
        self.assertEqual((await self.link(self.tid, 2103)).via, "CREATED")

        # 3) Ro'yxatdan o'tkazish o'chiq — faqat bor mijozlar
        async with self.tenancy.control_session() as cs:
            row = await service.get_bot(cs, self.tid)
            row.signup = False
            await cs.commit()
        await self.update(self.tid, self.msg(2104, "/start"))
        await self.update(self.tid, self.contact(2104, "+998935550004"))
        self.assertIn("topilmadi", sent(2104)[-1]["text"])
        self.assertFalse([c for c in await self.customers(self.tid) if c.phone_number == "+998935550004"])
        # chet el raqami
        await self.update(self.tid, self.contact(2104, "+79991234567"))
        self.assertIn("+998", sent(2104)[-1]["text"])

    async def test_bad_telegram_name_asks_for_the_name(self):
        """Telegram profilidagi ism yaroqsiz (faqat emoji / raqam / salomlashish) — bot ISMNI SO'RAYDI.

        Egасиning talabi (2026-12-07): mijoz kartochkasiga, 1C ga va kassa ro'yxatiga `😀😀😀` yoki `12345` yozilmasin.
        Raqam saqlanadi (`ASKNAME`), hech narsa yaratilmaydi; yaroqli ism yozilgach oqim davom etadi.
        """
        from apps.customer.control_models import CustomerAccount
        from apps.customer_bot import ui

        await self.own_bot()
        # 1) Faqat emoji — ism so'raladi, mijoz ham, hisob ham YO'Q
        await self.update(self.tid, self.msg(2301, "/start", first="😀😀😀", username="emoji"))
        await self.update(self.tid, self.contact(2301, "+998935560001", first="😀😀😀"))
        link = await self.link(self.tid, 2301)
        self.assertEqual((link.status, link.phone, link.account_id), ("ASKNAME", "+998935560001", None))
        self.assertIn("Ismingizni yozib yuboring", sent(2301)[-1]["text"])
        self.assertFalse([c for c in await self.customers(self.tid) if c.phone_number == "+998935560001"])
        async with self.tenancy.control_session() as cs:
            self.assertIsNone((await cs.execute(select(CustomerAccount).where(
                CustomerAccount.phone == "+998935560001"))).scalar_one_or_none())
        # 2) Yaroqsiz javob — yana so'raladi, hech narsa o'zgarmaydi
        await self.update(self.tid, self.msg(2301, "12345"))
        self.assertIn("oddiy harflar bilan", sent(2301)[-1]["text"])
        self.assertEqual((await self.link(self.tid, 2301)).status, "ASKNAME")
        # 3) Yaroqli ism — oqim davom etadi, mijoz shu ism bilan ochiladi
        await self.update(self.tid, self.msg(2301, "  Ali   Valiyev "))
        link = await self.link(self.tid, 2301)
        self.assertEqual((link.status, link.via, link.phone), ("ACTIVE", "CREATED", "+998935560001"))
        made = [c for c in await self.customers(self.tid) if c.phone_number == "+998935560001"]
        self.assertEqual((len(made), made[0].name), (1, "Ali Valiyev"))
        self.assertIn("Ro'yxatdan o'tdingiz", sent(2301)[-2]["text"])

        # 4) Yaroqli Telegram ismi — so'ralmaydi (avvalgidek, regressiya yo'q)
        await self.update(self.tid, self.msg(2302, "/start", first="Али", username="ali"))
        await self.update(self.tid, self.contact(2302, "+998935560002", first="Али", last="Валиев"))
        self.assertEqual((await self.link(self.tid, 2302)).status, "ACTIVE")
        self.assertEqual([c.name for c in await self.customers(self.tid) if c.phone_number == "+998935560002"],
                         ["Али Валиев"])

        # 5) Ro'yxatdagi mijoz — ismi bazada bor, so'ralmaydi (Telegram ismi buzuq bo'lsa ham)
        await self.update(self.tid, self.msg(2303, "/start", first="12345", username="x"))
        await self.update(self.tid, self.contact(2303, "+998901112233", first="12345"))
        link = await self.link(self.tid, 2303)
        self.assertEqual((link.status, link.via, link.customer_id), ("ACTIVE", "LINKED", self.seed1.customer))

        # 6) `/start` ism kutilayotgan chatda raqamni qayta so'ramaydi — ismni eslatadi
        await self.update(self.tid, self.msg(2304, "/start", first="😀", username="e4"))
        await self.update(self.tid, self.contact(2304, "+998935560004", first="😀"))
        await self.update(self.tid, self.msg(2304, "/start"))
        self.assertEqual((await self.link(self.tid, 2304)).status, "ASKNAME")
        self.assertIn("Ismingizni yozib yuboring", sent(2304)[-1]["text"])

    async def test_sale_receipt_and_cashback_hook(self):
        from apps.cashback import service as cashback_service
        from apps.customer_bot import notify
        from apps.sale.schemas import SaleCreate
        from apps.sale.services import create_sale_idempotent

        await self.own_bot()
        await self.update(self.tid, self.msg(2201, "/start"))
        await self.update(self.tid, self.contact(2201, "+998901112233"))
        due = date.today() + timedelta(days=7)
        data = SaleCreate(**{"external_id": "S-1", "branch_id": self.seed1.b1, "cashbox_id": self.seed1.k1, "customer_id": self.seed1.customer,
                             "items": [{"product_id": self.seed1.product, "quantity": "3", "price": "10000", "amount": "30000"}],
                             "payments": [{"payment_type": "CASH", "amount": "10000", "cashbox_id": self.seed1.k1},
                                          {"payment_type": "DEBT", "amount": "20000", "cashbox_id": self.seed1.k1}],
                             "total_amount": "30000", "discount_amount": "0", "debt_due_date": due.isoformat()})
        async with self.tenancy.tenant_session(self.tid) as s:
            sale, _ = await create_sale_idempotent(s, data, cashier_id=None, company_id=self.tid)
            await s.commit()
        async with self.tenancy.control_session() as cs:
            self.assertEqual(await notify.sale_receipt(cs, self.tid, sale.id, Decimal("300")), 1)
            await cs.commit()
        receipt = sent(2201)[-1]["text"]
        for needle in ("Xaridingiz uchun rahmat", "Non × 3", "30 000", "Qarzga: <b>20 000", due.strftime("%d.%m.%Y"), "Keshbek: <b>+300", "qarz <b>20 000"):
            self.assertIn(needle, receipt, needle)
        # Kashbek ilgagi (sotuvning hamma yo'li) — fon vazifa orqali yuboradi
        before = len(sent(2201))
        async with self.tenancy.tenant_session(self.tid):
            cashback_service._receipt_to_telegram(sale, Decimal("0"))
        await self.drain()
        self.assertEqual(len(sent(2201)), before + 1)
        # Mijozsiz sotuv / mobil buyurtma sotuvi / sozlama o'chiq — chek yo'q
        async with self.tenancy.tenant_session(self.tid):
            cashback_service._receipt_to_telegram(SimpleNamespace(id=sale.id, customer_id=None), Decimal("0"))
        data2 = data.model_copy(update={"external_id": "MO-5"})
        async with self.tenancy.tenant_session(self.tid) as s:
            mo, _ = await create_sale_idempotent(s, data2, cashier_id=None, company_id=self.tid)
            await s.commit()
        async with self.tenancy.control_session() as cs:
            self.assertEqual(await notify.sale_receipt(cs, self.tid, mo.id, Decimal("0")), 0)
            row = await __import__("apps.customer_bot.service", fromlist=["x"]).get_bot(cs, self.tid)
            row.notify_sales = False
            await cs.commit()
            self.assertEqual(await notify.sale_receipt(cs, self.tid, sale.id, Decimal("0")), 0)

        # Mini App: qarzlar (muddati bilan) va xaridlar tarixi, tovarlar kod bo'yicha
        from apps.customer import mobile_service
        from apps.customer.control_models import CustomerAccount
        from apps.customer_bot import routes
        async with self.tenancy.control_session() as cs:
            acc = (await cs.execute(select(CustomerAccount).where(CustomerAccount.phone == "+998901112233"))).scalar_one()
        auth = "Bearer " + mobile_service.account_tokens(acc)["access_token"]
        debts = await routes.debts(self.tid, authorization=auth)
        self.assertTrue(any(d["due_date"] == due.isoformat() and d["outstanding"] == 20000 for d in debts["debts"]))
        hist = await routes.history(self.tid, skip=0, limit=20, authorization=auth)
        self.assertEqual(hist["entries"][-1]["items"][0]["name"], "Non")
        prods = await routes.products_by_code(self.tid, req("/api/v1/telegram/shop/products"), codes="P-1,NOPE", branch_id=None, authorization=auth)
        self.assertEqual([(p["external_id"], p["price"]) for p in prods["products"]], [("P-1", 10000.0)])
        svg = await routes.qr_svg(authorization=auth)
        self.assertIn(b"<svg", svg.body)

    async def test_mini_app_session_and_page(self):
        from fastapi import HTTPException

        from apps.customer_bot import app_routes, routes
        from apps.user.jwt_handler import verify_access_token

        await self.own_bot()
        await self.update(self.tid, self.msg(2301, "/start"))
        await self.update(self.tid, self.contact(2301, "+998901112233"))
        out = await routes.session(self.tid, routes.SessionRequest(init_data=init_data(TOKEN, 2301)), req("/api/v1/telegram/shop/x/session"))
        payload = verify_access_token(out["access_token"])
        self.assertEqual(payload["customer_account_id"], out["account"]["id"])
        self.assertEqual((out["company"]["tenant_id"], out["company"]["customer_id"], out["bot"]["username"]), (self.tid, self.seed1.customer, "market_shop_bot"))
        self.assertEqual([c["tenant_id"] for c in out["companies"]], [self.tid])
        for bad, code in ((init_data(TOKEN, 2301, tamper=True), 401), (init_data(GLOBAL_TOKEN, 2301), 401), (init_data(TOKEN, 9999), 403)):
            with self.assertRaises(HTTPException) as ctx:
                await routes.session(self.tid, routes.SessionRequest(init_data=bad), req("/x"))
            self.assertEqual(ctx.exception.status_code, code)
        # Sahifa
        page = await app_routes.shop_app(req(f"/tgapp/{self.tid}"), self.tid)
        html = page.body.decode()
        for needle in (f'data-bot="{self.tid}"', "telegram-web-app.js", "/static/tgapp/shop.js?v=", "/static/tgapp/shop.css?v="):
            self.assertIn(needle, html)
        self.assertEqual(page.headers["cache-control"], "no-store")
        with open("static/tgapp/shop.js", encoding="utf-8") as fh:
            js = fh.read()
        for needle in ("/telegram/shop/", "/mobile/orders", "/mobile/companies/", "MainButton", "initData"):
            self.assertIn(needle, js)

        # Webhook: sir noto'g'ri — 404; to'g'ri — qayta ishlanadi
        async with self.tenancy.control_session() as cs:
            secret = (await __import__("apps.customer_bot.service", fromlist=["x"]).get_bot(cs, self.tid)).webhook_secret
        body = SimpleNamespace(json=AsyncMock(return_value=self.msg(2302, "/start")))
        with self.assertRaises(HTTPException):
            await routes.webhook(self.tid, "wrong", body, x_secret=None)
        self.assertEqual(await routes.webhook(self.tid, secret, body, x_secret=secret), {"ok": True})
        self.assertTrue(sent(2302))

    async def test_without_phone_share_nothing_is_sent_or_created(self):
        """Raqamini ulashmagan odam: bot faqat tugmani eslatadi, do'kon ilovasi ochilmaydi (NOT_LINKED); SMS / kod
        yuborilmaydi, hisob ham, mijoz ham ochilmaydi."""
        from fastapi import HTTPException

        from apps.customer.control_models import CustomerAccount, CustomerOtp
        from apps.customer_bot import routes
        from apps.sms.control_models import SmsMessage

        await self.own_bot()
        before = len(await self.customers(self.tid))
        for text_ in ("/start", "salom", "🛍 Do'kon", "/orders", "+998935551234", "123456"):
            await self.update(self.tid, self.msg(2501, text_, first="Sardor"))
            self.assertTrue(sent(2501)[-1]["reply_markup"]["keyboard"][0][0]["request_contact"], text_)
        await self.update(self.tid, self.cb(2501, "os:0", "qn"))
        self.assertTrue(answer("qn")["show_alert"])
        with self.assertRaises(HTTPException) as ctx:
            await routes.session(self.tid, routes.SessionRequest(init_data=init_data(TOKEN, 2501)), req("/x"))
        self.assertEqual((ctx.exception.status_code, ctx.exception.detail["code"]), (403, "NOT_LINKED"))
        self.assertNotIn("access_token", str(ctx.exception.detail))
        async with self.tenancy.control_session() as cs:
            self.assertEqual((await cs.execute(select(CustomerOtp))).scalars().all(), [])
            self.assertEqual((await cs.execute(select(SmsMessage))).scalars().all(), [])
            self.assertEqual((await cs.execute(select(CustomerAccount))).scalars().all(), [])
        self.assertEqual(len(await self.customers(self.tid)), before)
        self.assertEqual((await self.link(self.tid, 2501)).status, "PENDING")

    async def test_not_linked_screen_contract_over_http(self):
        """Haqiqiy HTTP javobi (umumiy xato formati): raqam ulashilmagan → 403, kod `error.code = NOT_LINKED` da (ilova
        shunga qarab «Telefon raqamingizni ulashing» sahifasini ko'rsatadi — `detail` oddiy matn), `error.details` da bot
        nomi; bot chatga «Raqamni ulashish» tugmasini yuboradi (90 soniyada bir marta), chat «raqam kutilmoqda» bo'ladi.
        `prompt: false` (ilova natijani kutyapti) — hech narsa yozilmaydi. Raqam ulashilgach — 200 va tokenlar."""
        import httpx

        import app as app_module

        await self.own_bot()
        url = f"/api/v1/telegram/shop/{self.tid}/session"
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app_module.app), base_url="https://market.test") as client:
            r = await client.post(url, json={"init_data": init_data(TOKEN, 2601)})
            await self.drain()
            body = r.json()
            self.assertEqual(r.status_code, 403)
            self.assertIsInstance(body["detail"], str)
            self.assertEqual(body["error"]["code"], "NOT_LINKED")
            self.assertEqual(body["error"]["details"], {"bot": "market_shop_bot"})
            self.assertIn("telefon raqamingizni ulashing", body["detail"])
            prompt = sent(2601)[-1]
            self.assertIn("Raqamni ulashish", prompt["text"])
            self.assertTrue(prompt["reply_markup"]["keyboard"][0][0]["request_contact"])
            self.assertEqual((await self.link(self.tid, 2601)).status, "PENDING")
            # Qayta ochilsa — chat xabarga to'lmaydi
            await client.post(url, json={"init_data": init_data(TOKEN, 2601)})
            self.assertEqual(len(sent(2601)), 1)
            # Kutish so'rovi — faqat o'qiydi
            r = await client.post(url, json={"init_data": init_data(TOKEN, 2602), "prompt": False})
            self.assertEqual((r.status_code, r.json()["error"]["code"]), (403, "NOT_LINKED"))
            self.assertEqual(sent(2602), [])
            self.assertIsNone(await self.link(self.tid, 2602))
            # Imzo noto'g'ri — boshqa kod (ilova «qayta oching» deydi)
            r = await client.post(url, json={"init_data": init_data(TOKEN, 2601, tamper=True)})
            self.assertEqual((r.status_code, r.json()["error"]["code"]), (401, "BAD_INIT_DATA"))
            # Raqam ulashildi (ilovadagi tugma ham, chatdagi tugma ham botga shu kontaktni yuboradi) → kirish ochiladi
            await self.update(self.tid, self.contact(2601, "+998901112233"))
            r = await client.post(url, json={"init_data": init_data(TOKEN, 2601), "prompt": False})
            self.assertEqual(r.status_code, 200)
            self.assertTrue(r.json()["access_token"])
            self.assertEqual(r.json()["company"]["tenant_id"], self.tid)
        with open("static/tgapp/shop.js", encoding="utf-8") as fh:
            js = fh.read()
        for needle in ("env.code", "NOT_LINKED", "requestContact", "Telefon raqamingizni ulashing", "Raqamni ulashish"):
            self.assertIn(needle, js, needle)

    async def test_no_shared_bot_for_customers(self):
        """Egasining qarori: mijozlar uchun umumiy bot yo'q — har kompaniya o'z botini ulaydi. Umumiy bot yo'llari va
        funksiyalari yo'q; undan qolgan yozuvlar (`retire_shared`) yopiladi: umumiy botning o'zi o'chiriladi (webhook'i
        olib tashlanadi), uni tanlagan kompaniya «bot ulanmagan» holatiga qaytadi (sozlamalari va mijozlari saqlanadi);
        bitta bot ikki kompaniyaga ulanmaydi; eski `c<TID>-b<FILIAL>` havolasi filialni tanlayveradi."""
        from fastapi import HTTPException

        from apps.apikey.service import encrypt_key
        from apps.customer_bot import routes, service
        from apps.customer_bot.bot import handle_update
        from apps.customer_bot.control_models import CustomerBot, CustomerBotLink
        from apps.retail_admin import customer_bot_pages, di
        from apps.telegram_courier.api import TelegramError

        for gone in ("use_shared_bot", "use_own_bot", "get_global_bot", "shared_companies", "is_shared", "GLOBAL_TID"):
            self.assertFalse(hasattr(service, gone), gone)
        paths = {r.path for r in customer_bot_pages.router.routes}
        self.assertFalse([p for p in paths if "global" in p or "use-shared" in p or "use-own" in p], paths)
        self.assertFalse(os.path.exists("templates/retail_admin/customer_bot_global.html"))

        # Eski yozuvlar: umumiy bot (tenant 0) va uni tanlagan kompaniya
        async with self.tenancy.control_session() as cs:
            cs.add(CustomerBot(tenant_id=0, kind="GLOBAL", token_enc=encrypt_key(GLOBAL_TOKEN), mode="WEBHOOK", status="RUNNING",
                               webhook_secret="g-secret", webhook_url="https://market.test/x", bot_username="mx_shops_bot"))
            cs.add(CustomerBot(tenant_id=self.tid, kind="SHARED", token_enc="", mode="SHARED", status="RUNNING", webhook_secret="",
                               signup=False, welcome_text="Salom"))
            cs.add(CustomerBotLink(tenant_id=self.tid, chat_id=2801, status="ACTIVE", account_id=None, phone="+998901112233"))
            await cs.commit()
        # Yopilguncha ham ishlamaydi: bot hisoblanmaydi
        async with self.tenancy.control_session() as cs:
            self.assertIsNone(await service.runtime(cs, self.tid))
        await handle_update(0, self.msg(2801, "/start"))
        self.assertEqual(sent(2801), [])
        with self.assertRaises(HTTPException) as ctx:
            await routes.session(0, routes.SessionRequest(init_data=init_data(GLOBAL_TOKEN, 2801)), req("/x"))
        self.assertEqual(ctx.exception.status_code, 404)
        with self.assertRaises(HTTPException):
            await routes.webhook(0, "g-secret", SimpleNamespace(json=AsyncMock(return_value={})), x_secret="g-secret")

        async with self.tenancy.control_session() as cs:
            self.assertEqual(await service.retire_shared(cs), 2)
            await cs.commit()
            self.assertEqual(await service.retire_shared(cs), 0)          # takror — zararsiz
            self.assertIsNone(await service.get_bot(cs, 0))
            row = await service.get_bot(cs, self.tid)
            self.assertEqual((row.kind, row.status, row.mode, row.token_enc, row.signup, row.welcome_text), ("OWN", "STOPPED", "WEBHOOK", "", False, "Salom"))
            self.assertEqual(len((await cs.execute(select(CustomerBotLink).where(CustomerBotLink.tenant_id == self.tid))).scalars().all()), 1)
        self.assertTrue([p for m, p in FakeTelegram.calls if m == "deleteWebhook" and p["_token"] == GLOBAL_TOKEN])

        # Admin sahifa: faqat o'z botini ulash; «umumiy bot» so'zi yo'q
        di._current_section.set("customer-bot")
        async with self.tenancy.tenant_session(self.tid) as ts, self.tenancy.control_session() as cs:
            html = (await customer_bot_pages.customer_bot_page(req("/retail-admin/customer-bot"), session=ts, control=cs, user=self.seed1.adm)).body.decode()
        for needle in ("Bot ulanmagan", "O‘z botimni ulash (token)", "@BotFather"):
            self.assertIn(needle, html, needle)
        for absent in ("Umumiy", "umumiy bot", "/customer-bot/global", "use-shared", "use-own"):
            self.assertNotIn(absent, html, absent)

        # Kompaniya o'z botini ulaydi — sozlamalari saqlangan; boshqa kompaniya shu botni ulay olmaydi
        bot = await self.own_bot()
        self.assertEqual((bot.kind, bot.status, bot.signup), ("OWN", "RUNNING", False))
        t2 = (await self.tenancy.create_tenant("Ikkinchi Do'kon", db_url=await self.new_db("t2"))).id
        async with self.tenancy.control_session() as cs:
            with self.assertRaises(TelegramError) as err:
                await service.save_token(cs, t2, TOKEN, created_by=1)
            self.assertIn("boshqa kompaniyaga", err.exception.description)
            other = await service.save_token(cs, t2, GLOBAL_TOKEN, created_by=1)      # o'zining alohida boti — bo'ladi
            self.assertEqual((other.kind, other.tenant_id), ("OWN", t2))
            await cs.rollback()
        # Eski umumiy bot havolasi (`c…-b…`) — filial tanlanadi, kompaniya bot egasi
        await self.update(self.tid, self.msg(2802, f"/start c999-b{self.seed1.b2}"))
        link = await self.link(self.tid, 2802)
        self.assertEqual((link.status, link.branch_id), ("PENDING", self.seed1.b2))

    async def test_courier_and_customer_bot_tokens_do_not_mix(self):
        from apps.customer_bot import service
        from apps.telegram_courier import service as courier
        from apps.telegram_courier.api import TelegramError

        async with self.tenancy.control_session() as cs:
            await courier.save_token(cs, self.tid, COURIER_TOKEN, created_by=1)
            await cs.commit()
            with self.assertRaises(TelegramError):
                await service.save_token(cs, self.tid, COURIER_TOKEN, created_by=1)
            await service.save_token(cs, self.tid, TOKEN, created_by=1)
            await cs.commit()
            with self.assertRaises(TelegramError):
                await courier.save_token(cs, self.tid, TOKEN, created_by=1)

    async def test_shop_view_settings_are_per_company_and_branch(self):
        """Do'kon ilovasi ko'rinishi: kompaniya sozlamasi ustiga filial sozlamasi qo'yiladi; admin sahifasida
        jonli ko'rinish; katalog javobida qo'shimcha `display`; reset — yuqoridagi qiymatga qaytadi."""
        from apps.customer import mobile_routes
        from apps.customer_bot import routes as shop_routes, shop_views
        from apps.retail_admin.customer_bot_pages import (customer_bot_page, customer_bot_views,
                                                          customer_bot_views_reset)
        from apps.retail_admin import di
        from apps.user.models import User, UserType

        di._current_section.set("customer-bot")
        adm = self.seed1.adm
        await self.own_bot()
        await self.update(self.tid, self.msg(3101, "/start"))
        await self.update(self.tid, self.contact(3101, "+998901112233"))
        out = await shop_routes.session(self.tid, shop_routes.SessionRequest(init_data=init_data(TOKEN, 3101)), req("/x"))
        token = f"Bearer {out['access_token']}"
        # Mini App kirish javobida ham ko'rinish sozlamasi (standart — hammasi ko'rinadi)
        self.assertTrue(all(out["display"]["card"].values()), out["display"])
        self.assertTrue(all(out["display"]["pdp"].values()), out["display"])

        async def catalog(branch_id=None):
            async with self.tenancy.control_session() as cs:
                return await mobile_routes.company_catalog(
                    self.tid, req(f"/api/v1/mobile/companies/{self.tid}/catalog"),
                    search=None, category_id=None, limit=100, branch_id=branch_id, after_id=None,
                    discounted=False, authorization=token, session=cs)

        # Standart: hamma narsa ko'rinadi (mavjud xatti-harakat o'zgarmaydi)
        data = await catalog(self.seed1.b1)
        self.assertTrue(all(data["display"]["card"].values()), data["display"])
        self.assertTrue(all(data["display"]["pdp"].values()), data["display"])

        # Kompaniya sozlamasi: faqat brend ko'rinadi (qolgan kartada o'chirilgan)
        async with self.tenancy.tenant_session(self.tid) as ts:
            await customer_bot_views(post_req("/x", {"branch_id": "0", "card_brand": "on"}),
                                     branch_id=0, session=ts, user=adm)
            await ts.commit()
        data = await catalog(self.seed1.b1)
        self.assertEqual(data["display"]["card"], {"image": False, "brand": True, "price": False,
                                                   "old_price": False, "labels": False, "highlights": False,
                                                   "unit": False})
        self.assertFalse(any(data["display"]["pdp"].values()))     # forma pdp ni ham to'liq yozgan

        # Filial sozlamasi kompaniya ustiga qo'yiladi
        async with self.tenancy.tenant_session(self.tid) as ts:
            await customer_bot_views(post_req("/x", {"branch_id": str(self.seed1.b2), "pdp_specs": "on", "pdp_labels": "on"}),
                                     branch_id=self.seed1.b2, session=ts, user=adm)
            await ts.commit()
        data = await catalog(self.seed1.b1)
        self.assertTrue(data["display"]["card"]["brand"])          # kompaniya qiymati
        self.assertFalse(data["display"]["pdp"]["specs"])          # filial boshqa
        data = await catalog(self.seed1.b2)
        self.assertFalse(data["display"]["card"]["brand"])         # filialda to'liq yozilgan
        self.assertTrue(data["display"]["pdp"]["specs"])
        self.assertTrue(data["display"]["pdp"]["labels"])

        # Admin sahifasi: filial qamrovi, jonli ko'rinish va reset tugmasi
        async with self.tenancy.tenant_session(self.tid) as ts, self.tenancy.control_session() as cs:
            html = (await customer_bot_page(req("/retail-admin/customer-bot", f"vb={self.seed1.b2}"),
                                            session=ts, control=cs, user=adm)).body.decode()
        for needle in ("Do‘kon ilovasida ko‘rinish", "Katalogdagi tovar", "Tovar sahifasi", "Mijoz shunday ko‘radi",
                       "cb-pv-card", "cb-pv-pdp", "Hammasini ko‘rsatish", "Umumiy sozlamaga qaytarish",
                       f"vb={self.seed1.b2}", "cb-vdot",
                       'data-pv="card.image"', 'data-pv="card.price"', 'data-pv="pdp.image"', 'data-pv="pdp.price"',
                       'data-pv-off="card.image"'):
            self.assertIn(needle, html, needle)
        self.assertIn('name="pdp_specs" data-pv-toggle="pdp.specs" checked', html)
        self.assertNotIn('name="card_brand" data-pv-toggle="card.brand" checked', html)

        # Reset: filial sozlamasi olib tashlanadi — kompaniya qiymati qaytadi
        async with self.tenancy.tenant_session(self.tid) as ts:
            loc = (await customer_bot_views_reset(branch_id=self.seed1.b2, session=ts, user=adm)).headers["location"]
            await ts.commit()
        self.assertIn(f"vb={self.seed1.b2}", loc)
        data = await catalog(self.seed1.b2)
        self.assertTrue(data["display"]["card"]["brand"])
        self.assertFalse(data["display"]["pdp"]["specs"])
        async with self.tenancy.tenant_session(self.tid) as ts:
            self.assertNotIn(self.seed1.b2, await shop_views.saved_scopes(ts, self.tid))

        # Faqat ko'radigan rol: sozlash yo'q, lekin ko'rinish ko'rinadi
        ceo = User(username="ceo-views", email="ceov@c.uz", password="x", user_type=UserType.CEO, company_id=self.tid)
        async with self.tenancy.tenant_session(self.tid) as ts, self.tenancy.control_session() as cs:
            html = (await customer_bot_page(req("/retail-admin/customer-bot", "vb=0"), session=ts, control=cs, user=ceo)).body.decode()
            loc = (await customer_bot_views(post_req("/x", {"branch_id": "0"}), branch_id=0, session=ts, user=ceo)).headers["location"]
        self.assertIn("Ko‘rish rejimi", html)
        self.assertIn("err=", loc)

    async def test_admin_page(self):
        from apps.customer_bot import service
        from apps.retail_admin import di
        from apps.retail_admin.customer_bot_pages import (customer_bot_page, customer_bot_settings, customer_bot_start,
                                                          customer_bot_token, customer_bot_unlink)
        from apps.user.models import User, UserType

        di._current_section.set("customer-bot")
        adm = self.seed1.adm

        async def page(query="", user=None):
            async with self.tenancy.tenant_session(self.tid) as ts, self.tenancy.control_session() as cs:
                return await customer_bot_page(req("/retail-admin/customer-bot", query), session=ts, control=cs, user=user or adm)

        html = (await page()).body.decode()
        for needle in ("Bot ulanmagan", "Botni ulash", "O‘z botimni ulash (token)", "Havola hali yo‘q", "Avval botni ulang"):
            self.assertIn(needle, html, needle)
        async with self.tenancy.tenant_session(self.tid), self.tenancy.control_session() as cs:
            loc = (await customer_bot_token(token="bad", control=cs, user=adm)).headers["location"]
        self.assertIn("dlg=token", loc)
        async with self.tenancy.tenant_session(self.tid), self.tenancy.control_session() as cs:
            await customer_bot_token(token=TOKEN, control=cs, user=adm)
        async with self.tenancy.tenant_session(self.tid), self.tenancy.control_session() as cs:
            loc = (await customer_bot_start(req("/x"), mode="WEBHOOK", public_base="https://market.test", control=cs, user=adm)).headers["location"]
        self.assertIn("msg=", loc)
        await self.update(self.tid, self.msg(2401, "/start"))
        await self.update(self.tid, self.contact(2401, "+998901112233", first="Ali"))
        html = (await page()).body.decode()
        for needle in ("Bot ishlayapti", "@market_shop_bot", "https://t.me/market_shop_bot", f"https://t.me/market_shop_bot?start=b{self.seed1.b2}",
                       "<svg", "Yangi mijozni 1C ga yuborish", "1 ta ulangan", "mijoz topildi", "+998901112233", "Chop etish", "Excel"):
            self.assertIn(needle, html, needle)
        # Sozlamalar (belgilanmagan — o'chiq)
        async with self.tenancy.tenant_session(self.tid), self.tenancy.control_session() as cs:
            await customer_bot_settings(signup="on", signup_1c="", notify_orders="on", notify_sales="", welcome_text=" Salom! ", control=cs, user=adm)
        async with self.tenancy.control_session() as cs:
            row = await service.get_bot(cs, self.tid)
        self.assertEqual((row.signup, row.signup_1c, row.notify_orders, row.notify_sales, row.welcome_text), (True, False, True, False, "Salom!"))
        await self.update(self.tid, self.msg(2402, "/start"))
        self.assertIn("Salom!", sent(2402)[-1]["text"])
        # Qidiruv, holat filtri, Excel
        self.assertIn("+998901112233", (await page("q=9011")).body.decode())
        self.assertNotIn("+998901112233", (await page("status=BLOCKED")).body.decode())
        xl = await page("format=xlsx")
        self.assertIn("spreadsheetml", xl.headers["content-type"])
        # Uzish
        link = await self.link(self.tid, 2401)
        async with self.tenancy.tenant_session(self.tid), self.tenancy.control_session() as cs:
            await customer_bot_unlink(link.id, control=cs, user=adm)
        self.assertEqual((await self.link(self.tid, 2401)).status, "UNLINKED")
        # Faqat ko'radigan rol (CEO) — boshqaruv tugmalari yo'q
        ceo = User(username="ceo", email="c@c.uz", password="x", user_type=UserType.CEO, company_id=self.tid)
        html = (await page(user=ceo)).body.decode()
        self.assertIn("Bot ishlayapti", html)
        for absent in ('id="dlg-token"', 'action="/retail-admin/customer-bot/stop"', 'action="/retail-admin/customer-bot/links/'):
            self.assertNotIn(absent, html, absent)
        async with self.tenancy.tenant_session(self.tid), self.tenancy.control_session() as cs:
            loc = (await customer_bot_settings(signup="", signup_1c="", notify_orders="", notify_sales="", welcome_text="", control=cs, user=ceo)).headers["location"]
        self.assertIn("err=", loc)


if __name__ == "__main__":
    unittest.main()
