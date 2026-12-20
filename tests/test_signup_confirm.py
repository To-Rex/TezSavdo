"""Yangi mijozni do'konda tasdiqlash (`apps/customer/signup_confirm.py`): Telegram mijoz boti, do'kon ilovasi (Mini App),
alohida mobil ilova, kassa QR skani, admin sozlamalari — soxta Telegram API bilan, real PostgreSQL.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_signup_confirm.py' -v

Tekshiriladi: standart holatda hech narsa o'zgarmagani (qoida yo'q — yangi mijoz darhol ochiladi); qoida yoqilganda
yangi odam mijoz ham, 1C yozuvi ham BO'LMAYDI — `WAITING`; kassa QR ni skanerlagach mijoz ochiladi (1C sozlangan bo'lsa
avval 1C da), botga «tasdiqlandi» xabari boradi; filial qoidasi shu filial (va filialsiz) orqali kelganlarga tegadi;
egasining qarori — har ulanish tasdiqlanadi: ro'yxatdagi / bog'langan mijoz ham, botdan chiqib / uzilib qayta ulanish
ham, faol ulanish qayta so'ralmaydi; 1C xato bersa odam kutishda qoladi; boshqa kompaniyaning qoidasi ta'sir qilmaydi.
"""
import asyncio
import json
import os
import time
import unittest
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from urllib.parse import urlencode

from fastapi import HTTPException, Response
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from starlette.requests import Request

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")
TOKEN = "111111111:AAHshopTOKENshopTOKENshopTOKENshopTOK"
KNOWN = "+998901112233"            # kompaniya mijozlari ro'yxatida bor raqam
NEW = "+998935550001"              # hech qayerda yo'q raqam


class FakeTelegram:
    """Soxta Bot API: chaqiruvlar yoziladi; `fail[chat_id] = kod` — shu chatga yuborish xato beradi."""
    calls: list = []
    fail: dict = {}
    _mid = 900

    def __init__(self, token):
        self.token = token

    async def _rec(self, method, **p):
        FakeTelegram.calls.append((method, p))

    async def get_me(self):
        return {"id": 111111111, "username": "market_shop_bot", "first_name": "Do'kon"}

    async def set_webhook(self, url, secret):
        await self._rec("setWebhook", url=url)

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
        await self._rec("editMessageText", chat_id=chat_id, text=text)

    async def edit_reply_markup(self, chat_id, message_id, reply_markup=None):
        await self._rec("editMessageReplyMarkup", chat_id=chat_id)

    async def send_photo(self, chat_id, photo, caption=None, reply_markup=None, *, filename="banner.jpg", mime="image/jpeg"):
        await self._rec("sendPhoto", chat_id=chat_id, photo=photo, caption=caption, reply_markup=reply_markup, filename=filename)
        FakeTelegram._mid += 1
        return {"message_id": FakeTelegram._mid}

    async def set_my_commands(self, commands):
        pass

    async def set_my_description(self, description):
        pass

    async def set_my_short_description(self, short_description):
        pass

    async def set_chat_menu_button(self, menu_button, chat_id=None):
        pass

    async def answer_callback(self, callback_query_id, text=None, show_alert=False):
        await self._rec("answerCallbackQuery", id=callback_query_id, text=text, show_alert=show_alert)

    async def delete_message(self, chat_id, message_id):
        await self._rec("deleteMessage", chat_id=chat_id, message_id=message_id)


def sent(chat_id):
    return [p for m, p in FakeTelegram.calls if m == "sendMessage" and p["chat_id"] == chat_id]


def photos(chat_id):
    return [p for m, p in FakeTelegram.calls if m == "sendPhoto" and p["chat_id"] == chat_id]


def keys(markup):
    """Pastki menyu tugmalari matni."""
    return [b["text"] for row in (markup or {}).get("keyboard", []) for b in row]


def inline(markup):
    return [b.get("callback_data") or (b.get("web_app") or {}).get("url") for row in (markup or {}).get("inline_keyboard", []) for b in row]


def req(path, query: str = ""):
    return Request({"type": "http", "http_version": "1.1", "method": "GET", "scheme": "https", "server": ("market.test", 443), "client": ("127.0.0.1", 0),
                    "root_path": "", "path": path, "raw_path": path.encode(), "query_string": query.encode(), "headers": [(b"host", b"market.test")]})


def init_data(user_id, first="Vali"):
    from apps.customer_bot.webapp import sign
    pairs = {"auth_date": str(int(time.time())), "query_id": "AAE1", "user": json.dumps({"id": user_id, "first_name": first})}
    return urlencode({**pairs, "hash": sign(TOKEN, pairs)})


class UnitTests(unittest.TestCase):
    def test_rules(self):
        from apps.customer.signup_confirm import Rules
        off = Rules()
        self.assertFalse(off.any)
        self.assertFalse(off.required(None) or off.required(5))
        everyone = Rules(everyone=True)
        self.assertTrue(everyone.required(None) and everyone.required(5) and everyone.any)
        some = Rules(branches=frozenset({3, 7}))
        self.assertTrue(some.any)
        # Filial noma'lum (oddiy /start, ilovada tanlov yo'q) va qaysidir filialda qoida bor — qat'iyrog'i: tasdiq kerak
        self.assertEqual([some.required(b) for b in (3, 7, 4, None, 0)], [True, True, False, True, True])

    def test_waiting_menu_and_texts(self):
        from apps.customer_bot import ui
        self.assertEqual([ui.wait_action(t) for t in (ui.BTN_WAIT_QR, ui.BTN_WAIT_CHECK, ui.BTN_STORES, ui.BTN_QR, "/qr", "/stores", "salom", "")],
                         ["qr", "check", "stores", "qr", "qr", "stores", None, None])
        menu = keys(ui.wait_menu())
        self.assertEqual(menu, [ui.BTN_WAIT_QR, ui.BTN_WAIT_CHECK, ui.BTN_STORES])
        for closed in (ui.BTN_SHOP, ui.BTN_ORDERS, ui.BTN_BALANCE, ui.BTN_CASHBACK):       # hali mijoz emas — do'kon bo'limlari yo'q
            self.assertNotIn(closed, menu)
        self.assertEqual(inline(ui.wait_qr_keyboard()), ["qr", "chk"])
        text_ = ui.confirm_wait("Shop <Market>", "Chilonzor")
        self.assertIn("Shop &lt;Market&gt;", text_)
        self.assertIn("Chilonzor", text_)
        self.assertIn("kassirga", text_)
        self.assertIn("Tasdiqlandi", ui.confirmed("Vali", "Shop"))

    def test_routes_and_sections(self):
        from apps.retail_admin import customer_confirm_pages, di
        paths = {r.path for r in customer_confirm_pages.router.routes}
        self.assertEqual(paths, {"/retail-admin/customer-bot/confirm", "/retail-admin/customer-app/confirm",
                                 "/retail-admin/customers/signup-request/{request_id}/confirm",
                                 "/retail-admin/customer-bot/signup-request/{request_id}/confirm",
                                 "/retail-admin/customer-app/signup-request/{request_id}/confirm",
                                 "/retail-admin/branches/{branch_id}/customer-confirm"})
        # Har yo'l o'z sahifasining bo'limi huquqi bilan ishlaydi
        self.assertEqual(di.section_of("/retail-admin/customer-bot/confirm"), "customer-bot")
        self.assertEqual(di.section_of("/retail-admin/customer-app/confirm"), "customer-app")
        self.assertEqual(di.section_of("/retail-admin/branches/4/customer-confirm"), "branches")

    def test_error_code_is_documented(self):
        from apps.customer import signup_confirm
        self.assertEqual(signup_confirm.ERROR_CODE, "CONFIRM_REQUIRED")
        for path in ("docs/API_ERRORS.md", "docs/CUSTOMER_APP.md", "docs/CUSTOMER_MOBILE_API.md", "docs/TELEGRAM_SHOP.md", "docs/API_CHANGELOG.md"):
            with open(path, encoding="utf-8") as fh:
                self.assertIn("CONFIRM_REQUIRED", fh.read(), path)
        with open("static/tgapp/shop.js", encoding="utf-8") as fh:
            js = fh.read()
        for needle in ("CONFIRM_REQUIRED", "needConfirm", "qr_svg", "Do\\'konda tasdiqlang"):
            self.assertIn(needle, js, needle)

    def test_kassa_contract_is_untouched(self):
        """Kassa yo'li o'zgarmagan: o'sha manzil, o'sha so'rov shakli, o'sha sarlavha va QR imzosi."""
        from apps.customer import mobile_routes, routes
        self.assertEqual(routes.ATTACH_RESULT_HEADER, "X-Attach-Result")
        self.assertEqual(set(routes.AttachByQr.model_fields), {"qr_payload"})
        self.assertIn("/customers/attach-by-qr", {r.path for r in routes.router.routes})
        self.assertEqual((routes._QR_TTL_SECONDS, mobile_routes.QR_TTL_SECONDS), (60, 60))
        self.assertEqual(routes._qr_signer.loads(mobile_routes._qr_signer.dumps({"a": 5}), max_age=60), {"a": 5})


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class SignupConfirmTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.url = make_url(TEST_POSTGRES_URL).set(drivername="postgresql+asyncpg")
        self.env = patch.dict(os.environ, {"CONTROL_DATABASE_URL": self.url.render_as_string(hide_password=False),
                                           "PYTHON_DOTENV_DISABLED": "1", "PUBLIC_BASE_URL": ""})
        self.env.start()
        self.addCleanup(self.env.stop)
        from config import tenancy
        import apps  # noqa: F401
        import app  # noqa: F401
        from apps.customer_bot import bot as bot_module
        from apps.customer_bot import service
        from apps.telegram_courier import api as tg

        self.api_patch = patch.object(tg, "api_for", FakeTelegram)
        self.api_patch.start()
        self.addCleanup(self.api_patch.stop)
        FakeTelegram.calls.clear()
        FakeTelegram.fail.clear()
        service._profiled.clear()
        bot_module._prompted.clear()
        self.tenancy = tenancy
        self.admin_engine = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.databases = []
        tenancy.rebind_control(await self.new_db("ctl"))
        await tenancy.ensure_control_schema()
        self.tid = (await tenancy.create_tenant("Shop Market", db_url=await self.new_db("t1"))).id
        self.tid2 = (await tenancy.create_tenant("Other Shop", db_url=await self.new_db("t2"))).id
        self.seed1 = await self.seed(self.tid, "Ali", KNOWN)
        self.seed2 = await self.seed(self.tid2, "Ali boshqa do'konda", KNOWN)

    async def seed(self, tid, name, phone):
        from apps.branch.models import Branch
        from apps.customer.models import Customer
        from apps.user.models import User, UserType

        async with self.tenancy.tenant_session(tid) as s:
            b1, b2 = Branch(name="Yunusobod", company_id=tid, external_id="F-01"), Branch(name="Chilonzor", company_id=tid, external_id="F-02")
            s.add_all([b1, b2])
            await s.flush()
            customer = Customer(name=name, phone_number=phone, company_id=tid, external_id=f"C-{tid}")
            adm = User(username=f"admin{tid}", email=f"a{tid}@c.uz", password="x", user_type=UserType.ADMIN, company_id=tid)
            s.add_all([customer, adm])
            await s.commit()
            return SimpleNamespace(b1=b1.id, b2=b2.id, customer=customer.id, adm=adm)

    async def asyncTearDown(self):
        from apps.customer_bot import poller
        poller.stop_all()
        await self.drain()
        await self.tenancy.dispose_all()
        self.tenancy._tenant_cache.clear()
        self.tenancy._runtime_ensured.clear()
        async with self.admin_engine.connect() as conn:
            for name in self.databases:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await self.admin_engine.dispose()

    async def new_db(self, tag):
        name = f"test_sconf_{tag}_{uuid.uuid4().hex[:10]}"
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

    # ------------------------------------------------------------------ yordamchilar

    async def rules(self, tid=None, *, everyone=False, branches=()):
        from apps.customer import signup_confirm
        async with self.tenancy.control_session() as cs:
            out = await signup_confirm.save_rules(cs, tid or self.tid, everyone=everyone, branch_ids=branches, by=1)
            await cs.commit()
            return out

    async def own_bot(self, **settings):
        from apps.customer_bot import service
        async with self.tenancy.control_session() as cs:
            bot = await service.save_token(cs, self.tid, TOKEN, created_by=1)
            await service.start_bot(cs, bot, mode="WEBHOOK", public_base="https://market.test")
            for key, value in settings.items():
                setattr(bot, key, value)
            await cs.commit()
            return bot

    async def update(self, upd):
        from apps.customer_bot.bot import handle_update
        await handle_update(self.tid, upd)
        await self.drain()

    @staticmethod
    def msg(chat_id, text_, first="Vali"):
        return {"update_id": 1, "message": {"message_id": 5, "chat": {"id": chat_id, "type": "private"},
                                            "from": {"id": chat_id, "first_name": first, "username": "vali"}, "text": text_}}

    @staticmethod
    def contact(chat_id, phone, first="Vali", last="Karimov"):
        return {"update_id": 2, "message": {"message_id": 6, "chat": {"id": chat_id, "type": "private"}, "from": {"id": chat_id, "first_name": first},
                                            "contact": {"phone_number": phone, "first_name": first, "last_name": last, "user_id": chat_id}}}

    @staticmethod
    def cb(chat_id, data, cq_id="q1"):
        return {"update_id": 3, "callback_query": {"id": cq_id, "data": data, "from": {"id": chat_id, "first_name": "Vali"},
                                                   "message": {"message_id": 77, "chat": {"id": chat_id, "type": "private"}}}}

    async def link(self, chat_id):
        from apps.customer_bot.control_models import CustomerBotLink
        async with self.tenancy.control_session() as cs:
            return (await cs.execute(select(CustomerBotLink).where(CustomerBotLink.tenant_id == self.tid, CustomerBotLink.chat_id == chat_id))).scalar_one_or_none()

    async def account(self, phone):
        from apps.customer.control_models import CustomerAccount
        async with self.tenancy.control_session() as cs:
            return (await cs.execute(select(CustomerAccount).where(CustomerAccount.phone == phone))).scalar_one_or_none()

    async def request(self, phone, tid=None):
        from apps.customer.control_models import CustomerSignupRequest
        account = await self.account(phone)
        if account is None:
            return None
        async with self.tenancy.control_session() as cs:
            return (await cs.execute(select(CustomerSignupRequest).where(
                CustomerSignupRequest.tenant_id == (tid or self.tid), CustomerSignupRequest.account_id == account.id))).scalar_one_or_none()

    async def company_links(self, phone, tid=None):
        from apps.customer.control_models import CustomerCompanyLink
        account = await self.account(phone)
        if account is None:
            return []
        async with self.tenancy.control_session() as cs:
            return list((await cs.execute(select(CustomerCompanyLink).where(
                CustomerCompanyLink.account_id == account.id, CustomerCompanyLink.tenant_id == (tid or self.tid),
                CustomerCompanyLink.status == "ACTIVE"))).scalars().all())

    async def customers(self, phone, tid=None):
        from apps.customer.models import Customer
        async with self.tenancy.tenant_session(tid or self.tid) as s:
            return list((await s.execute(select(Customer).where(Customer.phone_number == phone).order_by(Customer.id))).scalars().all())

    def cashier(self, branch_id=None):
        from apps.user.models import UserType
        return SimpleNamespace(user_type=UserType.CASHIER, branch_id=branch_id or self.seed1.b1, company_id=self.tid, company_rel=None, id=7,
                               username="kassir1", first_name="Dilnoza", last_name="Karimova", user_1c_login="", user_1c_password="")

    async def scan(self, phone, *, branch_id=None):
        """Kassa mijoz QR ini skanerladi (`POST /customers/attach-by-qr`) → (mijoz, `X-Attach-Result`)."""
        from apps.customer.routes import AttachByQr, _qr_signer, attach_customer_by_qr
        account = await self.account(phone)
        resp = Response()
        async with self.tenancy.tenant_session(self.tid) as s:
            customer = await attach_customer_by_qr(AttachByQr(qr_payload=_qr_signer.dumps({"a": account.id})), resp, session=s,
                                                   current_user=self.cashier(branch_id))
        await self.drain()
        return customer, resp.headers.get("X-Attach-Result")

    def client(self):
        import httpx

        import app as app_module
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app_module.app), base_url="https://market.test")

    async def enable_app(self, **settings):
        from apps.customer_app import service
        async with self.tenancy.control_session() as cs:
            row = await service.ensure(cs, self.tid, created_by=1)
            row.enabled = True
            for key, value in settings.items():
                setattr(row, key, value)
            await cs.commit()
            return row.code

    async def token(self, phone, name=None) -> dict:
        from apps.customer import mobile_service
        from apps.customer.control_models import CustomerAccount
        async with self.tenancy.control_session() as cs:
            account = (await cs.execute(select(CustomerAccount).where(CustomerAccount.phone == phone))).scalar_one_or_none()
            if account is None:
                account = CustomerAccount(phone=phone, name=name)
                cs.add(account)
                await cs.commit()
                await cs.refresh(account)
            return {"Authorization": "Bearer " + mobile_service.account_tokens(account)["access_token"]}

    # ------------------------------------------------------------------ standart holat

    async def test_default_is_off_and_nothing_changes(self):
        """Qoida yo'q: yangi odam botda ham, ilovada ham avvalgidek DARHOL mijoz bo'ladi; so'rov qatori ochilmaydi."""
        from apps.customer import signup_confirm
        from apps.customer.control_models import CustomerSignupRequest, CustomerSignupRule

        self.assertFalse((await signup_confirm.rules_of(self.tid)).any)
        self.assertFalse(await signup_confirm.required(self.tid, self.seed1.b1))
        await self.own_bot()
        await self.update(self.msg(3001, f"/start b{self.seed1.b2}"))
        await self.update(self.contact(3001, NEW))
        link = await self.link(3001)
        self.assertEqual((link.status, link.via), ("ACTIVE", "CREATED"))
        self.assertEqual(len(await self.customers(NEW)), 1)
        self.assertIn("Ro'yxatdan o'tdingiz", sent(3001)[-2]["text"])
        code = await self.enable_app()
        async with self.client() as c:
            r = await c.post(f"/api/v1/mobile/app/{code}/join", headers=await self.token("+998935550009", "Olim"), json={})
            self.assertEqual((r.status_code, r.json()["status"]), (200, "CREATED"))
            conf = (await c.get(f"/api/v1/mobile/app/{code}")).json()
            self.assertEqual((conf["signup_confirm"], conf["signup_confirm_branches"]), (False, []))
        async with self.tenancy.control_session() as cs:
            self.assertEqual((await cs.execute(select(CustomerSignupRequest))).scalars().all(), [])
            self.assertEqual((await cs.execute(select(CustomerSignupRule))).scalars().all(), [])

    # ------------------------------------------------------------------ Telegram bot

    async def test_bot_new_person_waits_until_the_till_scans(self):
        from apps.company.models import Company
        from apps.customer import routes as customer_routes
        from apps.customer import signup_confirm

        await self.rules(everyone=True)
        await self.own_bot()
        async with self.tenancy.tenant_session(self.tid) as s:          # 1C sozlangan kompaniya
            comp = await s.get(Company, self.tid)
            comp.base_url, comp.onec_login, comp.onec_password = "http://1c.test", "u", "p"
            await s.commit()

        onec = AsyncMock(return_value="K-501")
        with patch.object(customer_routes, "create_client_in_1c", onec):
            await self.update(self.msg(3101, "/start"))
            await self.update(self.contact(3101, NEW))
            # Mijoz ham, 1C yozuvi ham OCHILMADI — faqat markaziy hisob va «tasdiq kutilmoqda»
            self.assertEqual(onec.await_count, 0)
            self.assertEqual(await self.customers(NEW), [])
            self.assertEqual(await self.company_links(NEW), [])
            account = await self.account(NEW)
            self.assertEqual((account.status, account.name), ("ACTIVE", "Vali Karimov"))
            link = await self.link(3101)
            self.assertEqual((link.status, link.account_id, link.customer_id, link.phone, link.via), ("WAITING", account.id, None, NEW, None))
            request = await self.request(NEW)
            self.assertEqual((request.status, request.source, request.name, request.customer_id), ("WAITING", "BOT", "Vali Karimov", None))
            # Yo'riqnoma + QR (kassa skanerlaydigan imzo, hisobga), menyuda faqat QR / Tekshirish / Do'konlar
            wait = sent(3101)[-1]
            self.assertIn("Deyarli tayyor", wait["text"])
            self.assertIn("kassirga", wait["text"])
            self.assertEqual(keys(wait["reply_markup"]), ["🔲 QR kodni ko'rsatish", "🔄 Tekshirish", "📍 Do'konlar"])
            qr = photos(3101)[-1]
            self.assertTrue(qr["photo"].startswith(b"\x89PNG"))
            self.assertIn("ulanishingiz tasdiqlanadi", qr["caption"])
            self.assertEqual(inline(qr["reply_markup"]), ["qr", "chk"])

            # Kutayotganda do'kon bo'limlari ochilmaydi — har yozganida yo'riqnoma; QR va do'konlar ishlaydi
            for text_ in ("💳 Hisobim", "/orders", "🛍 Do'kon", "salom"):
                await self.update(self.msg(3101, text_))
                self.assertIn("Deyarli tayyor", sent(3101)[-1]["text"], text_)
            before = len(photos(3101))
            await self.update(self.msg(3101, "🔲 QR kodni ko'rsatish"))
            await self.update(self.cb(3101, "qr", "qq"))
            self.assertEqual(len(photos(3101)), before + 2)
            await self.update(self.msg(3101, "📍 Do'konlar"))
            self.assertIn("Yunusobod", sent(3101)[-1]["text"])
            self.assertEqual(inline(sent(3101)[-1]["reply_markup"]), [])            # sukut do'kon tanlanmaydi — hali mijoz emas
            await self.update(self.cb(3101, "os:0", "qo"))                          # eski tugma — bo'lim ochilmaydi
            self.assertIn("Deyarli tayyor", sent(3101)[-1]["text"])
            await self.update(self.msg(3101, "/start"))                             # raqam qayta so'ralmaydi
            self.assertNotIn("request_contact", json.dumps(sent(3101)[-1]["reply_markup"]))
            self.assertEqual((await self.link(3101)).status, "WAITING")
            # Ism raqam ulashilgandagi bo'yicha qoladi (keyingi xabarlarda Telegram faqat «Vali» ni beradi)
            self.assertEqual(((await self.request(NEW)).name, (await self.account(NEW)).name), ("Vali Karimov", "Vali Karimov"))
            self.assertEqual(await self.customers(NEW), [])
            self.assertEqual(onec.await_count, 0)

            # Kassa QR ni skanerladi → mijoz ochildi (avval 1C da), sarlavha avvalgidek CREATED
            with patch.object(customer_routes, "onec_configured", return_value=True):
                customer, result = await self.scan(NEW, branch_id=self.seed1.b2)
        self.assertEqual((result, customer.name, customer.phone_number, customer.external_id), ("CREATED", "Vali Karimov", NEW, "K-501"))
        self.assertEqual(onec.await_count, 1)
        self.assertEqual(onec.await_args.kwargs["phone"], NEW)
        self.assertEqual(len(await self.customers(NEW)), 1)
        # Botda: chat faollashdi, «tasdiqlandi» xabari va do'kon tugmasi keldi
        link = await self.link(3101)
        self.assertEqual((link.status, link.via, link.customer_id), ("ACTIVE", "CONFIRMED", customer.id))
        self.assertIsNotNone(link.linked_at)
        done = sent(3101)[-2]
        self.assertIn("Tasdiqlandi", done["text"])
        self.assertIn("🛍 Do'kon", keys(done["reply_markup"]))
        self.assertIn(f"https://market.test/tgapp/{self.tid}?c={self.tid}", inline(sent(3101)[-1]["reply_markup"]))
        request = await self.request(NEW)
        self.assertEqual((request.status, request.via, request.customer_id, request.confirmed_by, request.confirmed_branch_id),
                         ("CONFIRMED", "QR", customer.id, "Dilnoza Karimova", self.seed1.b2))
        self.assertIsNotNone(request.confirmed_at)
        cl = (await self.company_links(NEW))[0]
        self.assertEqual((cl.customer_id, cl.last_branch_id), (customer.id, self.seed1.b2))
        # Endi oddiy mijoz: menyu ishlaydi, qayta skan — EXISTING, ortiqcha xabar yo'q
        await self.update(self.msg(3101, "💳 Hisobim"))
        self.assertIn("Balans", sent(3101)[-1]["text"])
        count = len(sent(3101))
        _, again = await self.scan(NEW)
        self.assertEqual(again, "EXISTING")
        self.assertEqual(len(sent(3101)), count)
        async with self.tenancy.control_session() as cs:
            self.assertEqual((await signup_confirm.waiting_counts(cs, self.tid))["total"], 0)

    async def admin_confirm(self, request_id, *, section="customer-bot", user=None, next_url="/retail-admin/customer-bot"):
        """Admin paneldagi «Tasdiqlash» tugmasi (`POST /retail-admin/signup-request/{id}/confirm`)."""
        from apps.retail_admin import customer_confirm_pages as CP

        fn = {"customers": CP.customers_confirm_request,
              "customer-app": CP.customer_app_confirm_request}.get(section, CP.customer_bot_confirm_request)
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as cs:
            return await fn(request_id, next=next_url, session=s, control=cs, user=user or self.seed1.adm)

    async def test_admin_panel_can_confirm_the_waiting_request(self):
        """Admin panel: «Tasdiqlash» — kassa QR skanerisiz xuddi shu natija (egasining talabi 2026-12-10):
        mijoz ochiladi (1C sozlangan bo'lsa avval 1C da), hisob bog'lanadi, so'rov `CONFIRMED` (via `ADMIN`),
        botdagi kutayotgan chat faollashadi va «tasdiqlandi» xabari boradi."""
        from apps.company.models import Company
        from apps.customer import routes as customer_routes

        await self.rules(everyone=True)
        await self.own_bot()
        async with self.tenancy.tenant_session(self.tid) as s:
            comp = await s.get(Company, self.tid)
            comp.base_url, comp.onec_login, comp.onec_password = "http://1c.test", "u", "p"
            await s.commit()

        await self.update(self.msg(3105, "/start"))
        await self.update(self.contact(3105, NEW))
        waiting = await self.request(NEW)
        self.assertEqual(waiting.status, "WAITING")
        self.assertEqual((await self.customers(NEW), await self.company_links(NEW)), ([], []))

        # Admin sahifasida «Tasdiqlash» tugmasi shu so'rov uchun ko'rinadi
        from apps.retail_admin import di
        from apps.retail_admin.customer_bot_pages import customer_bot_page
        di._current_section.set("customer-bot")
        async with self.tenancy.tenant_session(self.tid) as ts, self.tenancy.control_session() as cs:
            html = (await customer_bot_page(req("/retail-admin/customer-bot"), session=ts, control=cs,
                                            user=self.seed1.adm)).body.decode()
        self.assertIn(f'action="/retail-admin/customer-bot/signup-request/{waiting.id}/confirm"', html)
        self.assertIn('name="next"', html)
        self.assertIn("kassa QR skanerining o‘rnini bosadi", html)

        onec = AsyncMock(return_value="K-777")
        with patch.object(customer_routes, "create_client_in_1c", onec), \
                patch.object(customer_routes, "onec_configured", return_value=True):
            resp = await self.admin_confirm(waiting.id)
        await self.drain()
        self.assertEqual(resp.status_code, 303)
        self.assertIn("msg=", resp.headers["location"])
        self.assertIn("#tasdiqlash", resp.headers["location"])

        # Mijoz ochildi (1C kodi bilan), hisob bog'landi
        one = (await self.customers(NEW))[0]
        self.assertEqual((one.name, one.phone_number, one.external_id), ("Vali Karimov", NEW, "K-777"))
        self.assertEqual(onec.await_count, 1)
        self.assertEqual(len(await self.company_links(NEW)), 1)
        # So'rov yopildi — ADMIN izohi bilan
        row = await self.request(NEW)
        self.assertEqual((row.status, row.via, row.customer_id, row.confirmed_by),
                         ("CONFIRMED", "ADMIN", one.id, "admin1"))
        self.assertIsNotNone(row.confirmed_at)
        # Botda: chat faollashdi, «tasdiqlandi» xabari va do'kon tugmasi
        link = await self.link(3105)
        self.assertEqual((link.status, link.via, link.customer_id), ("ACTIVE", "CONFIRMED", one.id))
        self.assertIn("Tasdiqlandi", sent(3105)[-2]["text"])
        self.assertIn("🛍 Do'kon", keys(sent(3105)[-2]["reply_markup"]))
        # Endi oddiy mijoz — menyu ishlaydi, qayta tasdiqlash «yopilgan» deb rad etiladi
        await self.update(self.msg(3105, "💳 Hisobim"))
        self.assertIn("Balans", sent(3105)[-1]["text"])
        again = await self.admin_confirm(row.id)
        self.assertIn("err=", again.headers["location"])
        async with self.tenancy.control_session() as cs:
            self.assertEqual((await __import__("apps.customer.signup_confirm", fromlist=["x"]).waiting_counts(cs, self.tid))["total"], 0)

    async def test_customers_page_shows_and_confirms_waiting_people(self):
        """Egasining talabi (2026-12-11): tasdiqlanmagan odam **«Mijozlar ro'yxati»ning ichida** oddiy item bo'lib
        ko'rinadi (kichik «Tasdiq kutilmoqda» belgisi bilan), tasdiqlash esa o'sha item menyusida — alohida panel
        ham, alohida sahifa ham kerak emas."""
        from apps.retail_admin.routes import customers_page

        await self.rules(everyone=True)
        await self.own_bot()
        await self.update(self.msg(3110, "/start"))
        await self.update(self.contact(3110, NEW))
        waiting = await self.request(NEW)

        async def customers_html(user=None, query=""):
            async with self.tenancy.tenant_session(self.tid) as ts, self.tenancy.control_session() as cs:
                resp = await customers_page(req("/retail-admin/customers", query), session=ts, control=cs,
                                            user=user or self.seed1.adm)
            return resp.body.decode()

        html = await customers_html()
        self.assertNotIn('id="tasdiqlash"', html)                          # alohida panel YO'Q
        self.assertNotIn("Tasdiq kutayotganlar", html)
        # ro'yxatning ichida, belgisi bilan
        self.assertIn(f'data-wait-id="{waiting.id}"', html)
        self.assertIn('class="cust-wait"', html)
        self.assertIn("Tasdiq kutilmoqda", html)
        self.assertIn(NEW, html)
        self.assertIn("Vali Karimov", html)
        # tasdiqlash — item menyusida
        self.assertIn(f'action="/retail-admin/customers/signup-request/{waiting.id}/confirm"', html)
        self.assertIn("Tasdiqlash", html)
        # karta ko'rinishida ham xuddi shunday (item + menyu)
        grid = await customers_html(query="view=grid")
        self.assertIn(f'data-wait-id="{waiting.id}"', grid)
        self.assertIn(f'action="/retail-admin/customers/signup-request/{waiting.id}/confirm"', grid)
        self.assertIn("Tasdiq kutilmoqda", grid)
        self.assertEqual(await self.customers(NEW), [])                    # hali mijoz emas

        resp = await self.admin_confirm(waiting.id, section="customers", next_url="/retail-admin/customers")
        self.assertEqual(resp.status_code, 303)
        self.assertIn("msg=", resp.headers["location"])
        self.assertTrue(resp.headers["location"].startswith("/retail-admin/customers"))
        one = (await self.customers(NEW))[0]
        row = await self.request(NEW)
        self.assertEqual((row.status, row.via, row.customer_id), ("CONFIRMED", "ADMIN", one.id))

        html = await customers_html()
        self.assertNotIn(f'data-wait-id="{waiting.id}"', html)             # kutayotgan item qolmadi
        self.assertIn(NEW, html)                                          # endi ro'yxatda oddiy mijoz
        self.assertIn(one.name, html)

    async def test_admin_confirm_needs_write_rights(self):
        """«Tasdiqlash» faqat `customer-bot` / `customer-app` bo'limida YOZUVCHI rolga; ko'ruvchiga rad."""
        from apps.customer import signup_confirm
        from apps.user.models import UserType
        from types import SimpleNamespace

        await self.rules(everyone=True)
        await self.own_bot()
        await self.update(self.msg(3106, "/start"))
        await self.update(self.contact(3106, NEW))
        req = await self.request(NEW)
        reader = SimpleNamespace(user_type=UserType.SUPERVISOR, admin_sections=None, company_id=self.tid,
                                 branch_id=None, id=9, username="sup", first_name="Sup", last_name="X")
        resp = await self.admin_confirm(req.id, user=reader)
        self.assertIn("err=", resp.headers["location"])
        self.assertEqual((await self.request(NEW)).status, "WAITING")     # tegilmadi
        self.assertEqual(await self.customers(NEW), [])
        # notanish / boshqa holatdagi so'rov — xato
        bad = await self.admin_confirm(999999)
        self.assertIn("err=", bad.headers["location"])

    async def test_bad_name_with_the_till_rule_asks_the_name_first(self):
        """Ism yaroqsiz + «do'konda tasdiqlash» yoqilgan: avval ISM so'raladi (hisob ham, so'rov ham yaroqsiz ism bilan
        ochilmasin), keyin odatdagi tasdiq kutiladi. Yaroqli ismdan keyin QR ishlaydi — kassa odamni to'g'ri ism bilan
        ochadi (egasining talabi 2026-12-07)."""
        await self.rules(everyone=True)
        await self.own_bot()
        await self.update(self.msg(3301, "/start", first="😀😀"))
        await self.update(self.contact(3301, "+998935550021", first="😀😀"))
        link = await self.link(3301)
        self.assertEqual((link.status, link.phone, link.account_id), ("ASKNAME", "+998935550021", None))
        self.assertIn("Ismingizni yozib yuboring", sent(3301)[-1]["text"])
        self.assertIsNone(await self.account("+998935550021"))
        self.assertIsNone(await self.request("+998935550021"))
        # Yaroqli ism → endi tasdiq kutiladi (hisob SHU ism bilan)
        await self.update(self.msg(3301, "Zilola  Yusupova"))
        link = await self.link(3301)
        self.assertEqual(link.status, "WAITING")
        account = await self.account("+998935550021")
        self.assertEqual(account.name, "Zilola Yusupova")
        self.assertEqual((await self.request("+998935550021")).name, "Zilola Yusupova")
        self.assertEqual(await self.customers("+998935550021"), [])
        # Kassa skanerlaydi → mijoz to'g'ri ism bilan ochiladi
        customer, result = await self.scan("+998935550021")
        self.assertEqual((result, customer.name), ("CREATED", "Zilola Yusupova"))

    async def test_branch_rule_applies_only_to_that_branch(self):
        await self.rules(branches=[self.seed1.b2])
        await self.own_bot()
        # b2 havolasi bilan kelgan — tasdiq kutadi
        await self.update(self.msg(3201, f"/start b{self.seed1.b2}"))
        await self.update(self.contact(3201, "+998935550011"))
        self.assertEqual((await self.link(3201)).status, "WAITING")
        self.assertIn("Chilonzor", sent(3201)[-1]["text"])                     # qaysi do'konga borish aytiladi
        self.assertEqual((await self.request("+998935550011")).branch_id, self.seed1.b2)
        self.assertEqual(await self.customers("+998935550011"), [])
        # Filialsiz kelgan (oddiy /start) — qaysi do'konga borishi noma'lum: qat'iyrog'i, tasdiq kutadi
        await self.update(self.msg(3202, "/start"))
        await self.update(self.contact(3202, "+998935550012"))
        self.assertEqual((await self.link(3202)).status, "WAITING")
        self.assertEqual(await self.customers("+998935550012"), [])
        self.assertIsNone((await self.request("+998935550012")).branch_id)
        # Qoidasiz filial havolasi bilan kelgan — avvalgidek darhol
        await self.update(self.msg(3203, f"/start b{self.seed1.b1}"))
        await self.update(self.contact(3203, "+998935550013"))
        link = await self.link(3203)
        self.assertEqual((link.status, link.via), ("ACTIVE", "CREATED"))
        self.assertEqual(len(await self.customers("+998935550013")), 1)
        self.assertIsNone(await self.request("+998935550013"))
        # Boshqa kompaniyaning qoidasi ta'sir qilmaydi
        from apps.customer import signup_confirm
        self.assertFalse(await signup_confirm.required(self.tid2, self.seed1.b2))
        self.assertFalse(await signup_confirm.required(self.tid2, None))
        await self.rules(self.tid2, everyone=True)
        self.assertTrue(await signup_confirm.required(self.tid, None))
        self.assertTrue(await signup_confirm.required(self.tid2, None))
        self.assertFalse(await signup_confirm.required(self.tid, self.seed1.b1))

    async def test_known_customer_is_asked_to_confirm_too(self):
        """Egasining qarori: har ulanish tasdiqlanadi — raqami ro'yxatda bor mijoz (LINKED) ham, hisobi allaqachon
        bog'langan (EXISTING, masalan admin / kassa mijozni telefon bilan yaratgan) ham. Kassa QR ni skanerlagach
        o'sha mijozga ulanadi — dublikat ochilmaydi."""
        from apps.customer import mobile_service

        await self.rules(everyone=True)
        await self.own_bot()
        await self.update(self.msg(3301, "/start", first="Ali"))
        await self.update(self.contact(3301, KNOWN, first="Ali", last=None))
        link = await self.link(3301)
        self.assertEqual((link.status, link.customer_id), ("WAITING", None))
        self.assertIn("Deyarli tayyor", sent(3301)[-1]["text"])
        self.assertEqual(len(photos(3301)), 1)                                       # QR keldi
        self.assertEqual((await self.request(KNOWN)).status, "WAITING")
        self.assertEqual(await self.company_links(KNOWN), [])
        # «Tekshirish» — mijoz ro'yxatda bor, lekin bu tasdiq emas
        await self.update(self.cb(3301, "chk", "c1"))
        self.assertEqual((await self.link(3301)).status, "WAITING")
        customer, result = await self.scan(KNOWN)
        self.assertEqual((result, customer.id), ("LINKED", self.seed1.customer))
        link = await self.link(3301)
        self.assertEqual((link.status, link.via, link.customer_id), ("ACTIVE", "CONFIRMED", self.seed1.customer))
        self.assertIn("Tasdiqlandi", sent(3301)[-2]["text"])
        self.assertEqual(len(await self.customers(KNOWN)), 1)

        # Hisobi allaqachon bog'langan odam (EXISTING) ham yangi chatda kutadi
        phone = "+998935550015"
        async with self.tenancy.tenant_session(self.tid) as s:
            from apps.customer.models import Customer
            made = Customer(name="Bobur", phone_number=phone, company_id=self.tid)
            s.add(made)
            await s.commit()
            made_id = made.id
        await mobile_service.ensure_account_and_link(phone, self.tid, made_id, "Bobur")
        self.assertEqual(len(await self.company_links(phone)), 1)
        await self.update(self.msg(3302, "/start"))
        await self.update(self.contact(3302, phone, first="Bobur", last=None))
        self.assertEqual((await self.link(3302)).status, "WAITING")
        _, result = await self.scan(phone)
        self.assertEqual(result, "EXISTING")
        link = await self.link(3302)
        self.assertEqual((link.status, link.customer_id), ("ACTIVE", made_id))

    async def test_reconnecting_after_leaving_asks_again(self):
        """Ulanish tasdiqlangan; mijoz botdan chiqdi (yoki admin uzdi) va qayta ulanmoqda — yana do'konda tasdiq.
        Faol chat esa qayta /start yoki raqam ulashganda qayta so'ralmaydi."""
        from apps.customer_bot.control_models import CustomerBotLink
        from apps.retail_admin import di
        from apps.retail_admin.customer_bot_pages import customer_bot_unlink

        await self.rules(everyone=True)
        await self.own_bot()
        await self.update(self.msg(3311, "/start"))
        await self.update(self.contact(3311, KNOWN, first="Ali", last=None))
        await self.scan(KNOWN)
        self.assertEqual((await self.link(3311)).status, "ACTIVE")
        self.assertEqual((await self.request(KNOWN)).status, "CONFIRMED")
        # Faol chat: /start va raqamni qayta ulashish — tasdiq so'ralmaydi
        await self.update(self.msg(3311, "/start"))
        await self.update(self.contact(3311, KNOWN, first="Ali", last=None))
        self.assertEqual((await self.link(3311)).status, "ACTIVE")
        self.assertEqual((await self.request(KNOWN)).status, "CONFIRMED")
        # Botdan chiqdi → qayta ulanmoqda: tasdiq qaytadan
        await self.update(self.cb(3311, "out:yes", "o1"))
        self.assertEqual((await self.link(3311)).status, "UNLINKED")
        await self.update(self.msg(3311, "/start"))
        await self.update(self.contact(3311, KNOWN, first="Ali", last=None))
        self.assertEqual((await self.link(3311)).status, "WAITING")
        request = await self.request(KNOWN)
        self.assertEqual((request.status, request.confirmed_at), ("WAITING", None))
        await self.update(self.cb(3311, "chk", "c2"))
        self.assertEqual((await self.link(3311)).status, "WAITING")       # eski tasdiq yaramaydi
        await self.scan(KNOWN)
        self.assertEqual((await self.link(3311)).status, "ACTIVE")
        # Admin uzdi → qayta ulanmoqda: yana tasdiq
        di._current_section.set("customer-bot")
        link = await self.link(3311)
        async with self.tenancy.tenant_session(self.tid), self.tenancy.control_session() as cs:
            await customer_bot_unlink(link.id, control=cs, user=self.seed1.adm)
        await self.update(self.msg(3311, "/start"))
        await self.update(self.contact(3311, KNOWN, first="Ali", last=None))
        self.assertEqual((await self.link(3311)).status, "WAITING")
        # Boshqa Telegram akkauntdan o'sha raqam — yangi ulanish, u ham kutadi
        await self.update(self.msg(3312, "/start"))
        await self.update(self.contact(3312, KNOWN, first="Ali", last=None))
        self.assertEqual((await self.link(3312)).status, "WAITING")
        await self.scan(KNOWN)
        async with self.tenancy.control_session() as cs:
            rows = (await cs.execute(select(CustomerBotLink.chat_id, CustomerBotLink.status).where(
                CustomerBotLink.tenant_id == self.tid, CustomerBotLink.chat_id.in_((3311, 3312))))).all()
        self.assertEqual(sorted(st for _, st in rows), ["ACTIVE", "UNLINKED"])  # bitta hisob — bitta chat

    async def test_recheck_when_staff_adds_the_customer_by_phone_or_rule_is_turned_off(self):
        from apps.customer.models import Customer

        await self.rules(everyone=True)
        await self.own_bot()
        # 1) Kassir QR emas, telefon raqami bilan qo'shdi — bu tasdiq EMAS (ro'yxatdagi mijoz ham tasdiqlanadi):
        #    odam kutishda qoladi; kassa QR ni skanerlagach o'sha mijozga ulanadi (dublikat yo'q)
        await self.update(self.msg(3401, "/start"))
        await self.update(self.contact(3401, "+998935550021"))
        await self.update(self.msg(3401, "🔄 Tekshirish"))
        self.assertEqual((await self.link(3401)).status, "WAITING")
        self.assertIn("Deyarli tayyor", sent(3401)[-1]["text"])
        async with self.tenancy.tenant_session(self.tid) as s:
            staff_made = Customer(name="Vali aka", phone_number="+998935550021", company_id=self.tid, external_id="K-9")
            s.add(staff_made)
            await s.commit()
            staff_id = staff_made.id
        await self.update(self.cb(3401, "chk", "qc"))
        self.assertEqual((await self.link(3401)).status, "WAITING")
        self.assertIn("Deyarli tayyor", sent(3401)[-1]["text"])
        _, result = await self.scan("+998935550021")
        self.assertEqual(result, "LINKED")
        link = await self.link(3401)
        self.assertEqual((link.status, link.via, link.customer_id), ("ACTIVE", "CONFIRMED", staff_id))
        self.assertIn("Tasdiqlandi", sent(3401)[-2]["text"])
        request = await self.request("+998935550021")
        self.assertEqual((request.status, request.via, request.customer_id), ("CONFIRMED", "QR", staff_id))
        self.assertEqual(len(await self.customers("+998935550021")), 1)             # dublikat ochilmadi

        # 2) Qoida o'chirildi → kutayotgan odam keyingi tekshiruvda avvalgi tartibda ro'yxatdan o'tadi
        await self.update(self.msg(3402, "/start"))
        await self.update(self.contact(3402, "+998935550022"))
        self.assertEqual((await self.link(3402)).status, "WAITING")
        await self.rules(everyone=False)
        await self.update(self.msg(3402, "🔄 Tekshirish"))
        link = await self.link(3402)
        self.assertEqual((link.status, link.via), ("ACTIVE", "CREATED"))
        self.assertIn("Ro'yxatdan o'tdingiz", sent(3402)[-2]["text"])
        made = await self.customers("+998935550022")
        self.assertEqual([c.name for c in made], ["Vali Karimov"])              # raqam ulashilgandagi ism bilan
        self.assertEqual((await self.request("+998935550022")).status, "CONFIRMED")

        # 3) Ro'yxatdan o'tish umuman yopilgan — tasdiqlash qoidasi rol o'ynamaydi: avvalgi «do'konga murojaat qiling»
        await self.rules(everyone=True)
        async with self.tenancy.control_session() as cs:
            from apps.customer_bot import service
            (await service.get_bot(cs, self.tid)).signup = False
            await cs.commit()
        await self.update(self.msg(3403, "/start"))
        await self.update(self.contact(3403, "+998935550023"))
        self.assertIn("topilmadi", sent(3403)[-1]["text"])
        self.assertEqual((await self.link(3403)).status, "PENDING")
        self.assertIsNone(await self.account("+998935550023"))
        self.assertEqual(photos(3403), [])

    async def test_1c_failure_at_the_till_keeps_the_person_waiting(self):
        from apps.customer import routes as customer_routes

        await self.rules(everyone=True)
        await self.own_bot()
        await self.update(self.msg(3501, "/start"))
        await self.update(self.contact(3501, "+998935550031"))
        with patch.object(customer_routes, "onec_configured", return_value=True), \
                patch.object(customer_routes, "create_client_in_1c", AsyncMock(side_effect=HTTPException(status_code=502, detail="1C xatosi"))):
            with self.assertRaises(HTTPException):
                await self.scan("+998935550031")
        await self.drain()
        self.assertEqual(await self.customers("+998935550031"), [])
        self.assertEqual((await self.link(3501)).status, "WAITING")
        self.assertEqual((await self.request("+998935550031")).status, "WAITING")
        self.assertNotIn("Tasdiqlandi", " ".join(p["text"] for p in sent(3501)))

    async def test_confirmed_while_the_bot_is_blocked_or_stopped(self):
        """Xabar yetmasa ham tasdiq yo'qolmaydi: mijoz ochilgan, chat bog'langan; botni ochganda oddiy mijoz."""
        from apps.customer_bot import service

        await self.rules(everyone=True)
        await self.own_bot()
        await self.update(self.msg(3601, "/start"))
        await self.update(self.contact(3601, "+998935550041"))
        FakeTelegram.fail[3601] = 403                                   # mijoz botni bloklagan
        customer, result = await self.scan("+998935550041")
        self.assertEqual(result, "CREATED")
        link = await self.link(3601)
        self.assertEqual((link.status, link.customer_id, link.via), ("BLOCKED", customer.id, "CONFIRMED"))
        FakeTelegram.fail.clear()
        await self.update(self.msg(3601, "💳 Hisobim"))
        self.assertEqual((await self.link(3601)).status, "ACTIVE")
        self.assertIn("Balans", sent(3601)[-1]["text"])
        # Bot to'xtatilgan — xabarsiz, lekin chat bog'lanadi
        await self.update(self.msg(3602, "/start"))
        await self.update(self.contact(3602, "+998935550042"))
        async with self.tenancy.control_session() as cs:
            await service.stop_bot(cs, await service.get_bot(cs, self.tid))
            await cs.commit()
        count = len(sent(3602))
        customer2, _ = await self.scan("+998935550042")
        link = await self.link(3602)
        self.assertEqual((link.status, link.customer_id), ("ACTIVE", customer2.id))
        self.assertEqual(len(sent(3602)), count)

    # ------------------------------------------------------------------ do'kon ilovasi (Mini App)

    async def test_mini_app_shows_the_qr_instead_of_opening(self):
        await self.rules(everyone=True)
        await self.own_bot()
        await self.update(self.msg(3701, "/start"))
        await self.update(self.contact(3701, "+998935550051"))
        url = f"/api/v1/telegram/shop/{self.tid}/session"
        async with self.client() as c:
            r = await c.post(url, json={"init_data": init_data(3701)})
            body = r.json()
            self.assertEqual((r.status_code, body["error"]["code"]), (403, "CONFIRM_REQUIRED"))
            self.assertIsInstance(body["detail"], str)
            self.assertIn("kassirga", body["detail"])
            det = body["error"]["details"]
            self.assertEqual((det["bot"], det["company"], det["expires_in"]), ("market_shop_bot", "Shop Market", 60))
            self.assertIn("<svg", det["qr_svg"])
            self.assertNotIn("access_token", r.text)                    # token berilmaydi — do'kon ochilmaydi
            self.assertNotIn("request_contact", json.dumps([p["reply_markup"] for p in sent(3701)[-1:]]))   # raqam qayta so'ralmaydi
            self.assertEqual((await self.link(3701)).status, "WAITING")
            # Kassa skanerladi → ilova keyingi so'rovda ochiladi
            customer, _ = await self.scan("+998935550051")
            r = await c.post(url, json={"init_data": init_data(3701), "prompt": False})
            self.assertEqual(r.status_code, 200, r.text)
            self.assertTrue(r.json()["access_token"])
            self.assertEqual(r.json()["company"]["customer_id"], customer.id)

            # Kassir telefon bilan qo'shgan bo'lsa ham — tasdiq kassa skanerida (ilova kutishda qoladi)
            from apps.customer.models import Customer
            await self.update(self.msg(3702, "/start"))
            await self.update(self.contact(3702, "+998935550052"))
            r = await c.post(url, json={"init_data": init_data(3702)})
            self.assertEqual(r.json()["error"]["code"], "CONFIRM_REQUIRED")
            async with self.tenancy.tenant_session(self.tid) as s:
                s.add(Customer(name="Sardor", phone_number="+998935550052", company_id=self.tid))
                await s.commit()
            r = await c.post(url, json={"init_data": init_data(3702), "prompt": False})
            self.assertEqual(r.json()["error"]["code"], "CONFIRM_REQUIRED")
            await self.scan("+998935550052")
            r = await c.post(url, json={"init_data": init_data(3702), "prompt": False})
            await self.drain()
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual((await self.link(3702)).status, "ACTIVE")
            self.assertIn("Tasdiqlandi", sent(3702)[-2]["text"])
            # Raqam ulashmagan odam — avvalgidek NOT_LINKED
            r = await c.post(url, json={"init_data": init_data(3799)})
            self.assertEqual(r.json()["error"]["code"], "NOT_LINKED")

    # ------------------------------------------------------------------ alohida mobil ilova

    async def test_app_join_waits_for_the_till(self):
        from apps.customer import routes as customer_routes

        await self.rules(branches=[self.seed1.b1])
        code = await self.enable_app()
        phone = "+998935550061"
        headers = await self.token(phone)
        onec = AsyncMock(return_value="K-777")
        async with self.client() as c:
            conf = (await c.get(f"/api/v1/mobile/app/{code}")).json()
            self.assertEqual((conf["signup"], conf["signup_confirm"], conf["signup_confirm_branches"]), (True, False, [self.seed1.b1]))
            with patch.object(customer_routes, "create_client_in_1c", onec):
                r = await c.post(f"/api/v1/mobile/app/{code}/join", headers=headers,
                                 json={"name": "Nodira Aliyeva", "branch_id": self.seed1.b1, "platform": "android"})
                body = r.json()
                self.assertEqual((r.status_code, body["error"]["code"]), (403, "CONFIRM_REQUIRED"), r.text)
                self.assertIsInstance(body["detail"], str)
                self.assertEqual(body["error"]["details"], {"company_name": "Shop Market", "qr_path": "/api/v1/mobile/qr", "qr_ttl": 60, "retry_after": 5})
                self.assertEqual(await self.customers(phone), [])
                self.assertEqual(await self.company_links(phone), [])
                request = await self.request(phone)
                self.assertEqual((request.status, request.source, request.branch_id, request.name), ("WAITING", "APP", self.seed1.b1, "Nodira Aliyeva"))
                from apps.customer_app.control_models import CustomerAppUser
                async with self.tenancy.control_session() as cs:
                    self.assertEqual((await cs.execute(select(CustomerAppUser))).scalars().all(), [])
                # Qayta so'rash (ilova kutyapti) — o'sha holat, dublikat yo'q
                r = await c.post(f"/api/v1/mobile/app/{code}/join", headers=headers, json={"branch_id": self.seed1.b1})
                self.assertEqual(r.json()["error"]["code"], "CONFIRM_REQUIRED")
                # Ilova QR ni mavjud yo'ldan oladi (kompaniyaga bog'lanmagan hisobda ham ishlaydi)
                qr = await c.get("/api/v1/mobile/qr", headers=headers)
                self.assertEqual((qr.status_code, qr.json()["expires_in"]), (200, 60))
                self.assertEqual(onec.await_count, 0)
                # Kassa skanerladi (1C sozlangan) → mijoz 1C kodi bilan ochildi
                from apps.customer.routes import AttachByQr, attach_customer_by_qr
                resp = Response()
                with patch.object(customer_routes, "onec_configured", return_value=True):
                    async with self.tenancy.tenant_session(self.tid) as s:
                        customer = await attach_customer_by_qr(AttachByQr(qr_payload=qr.json()["qr_payload"]), resp, session=s, current_user=self.cashier())
                await self.drain()
            self.assertEqual((resp.headers["X-Attach-Result"], customer.external_id, customer.name), ("CREATED", "K-777", "Nodira Aliyeva"))
            self.assertEqual(onec.await_count, 1)
            # Ilova keyingi so'rovda kiradi
            r = await c.post(f"/api/v1/mobile/app/{code}/join", headers=headers, json={"branch_id": self.seed1.b1, "platform": "android"})
            self.assertEqual((r.status_code, r.json()["status"], r.json()["created"]), (200, "EXISTING", False), r.text)
            self.assertEqual(r.json()["company"]["customer_id"], customer.id)
            async with self.tenancy.control_session() as cs:
                users = (await cs.execute(select(CustomerAppUser))).scalars().all()
            self.assertEqual([(u.via, u.customer_id, u.platform) for u in users], [("CONFIRMED", customer.id, "android")])
            request = await self.request(phone)
            self.assertEqual((request.status, request.via, request.confirmed_by), ("CONFIRMED", "QR", "Dilnoza Karimova"))
            # Boshqa filialni tanlagan yangi odam — qoida tegmaydi: darhol
            r = await c.post(f"/api/v1/mobile/app/{code}/join", headers=await self.token("+998935550062"), json={"branch_id": self.seed1.b2})
            self.assertEqual((r.status_code, r.json()["status"]), (200, "CREATED"))
            # Ro'yxatda bor mijoz ham ilovada birinchi ulanishda tasdiqlanadi; tasdiqdan keyin — o'sha mijoz
            await self.rules(everyone=True)
            known = await self.token(KNOWN)
            r = await c.post(f"/api/v1/mobile/app/{code}/join", headers=known, json={})
            self.assertEqual((r.status_code, r.json()["error"]["code"]), (403, "CONFIRM_REQUIRED"))
            self.assertEqual((await self.request(KNOWN)).source, "APP")
            await self.scan(KNOWN)
            r = await c.post(f"/api/v1/mobile/app/{code}/join", headers=known, json={})
            self.assertEqual((r.status_code, r.json()["status"], r.json()["company"]["customer_id"]),
                             (200, "EXISTING", self.seed1.customer))
            # Ilovada allaqachon ulangan hisob har ochilishda qayta so'ralmaydi (jurnalda bor)
            r = await c.post(f"/api/v1/mobile/app/{code}/join", headers=headers, json={})
            self.assertEqual((r.status_code, r.json()["status"]), (200, "EXISTING"))
            r = await c.post(f"/api/v1/mobile/app/{code}/join", headers=known, json={})
            self.assertEqual(r.status_code, 200)
            # Ro'yxatdan o'tish yopiq — avvalgi javob (tasdiqlash emas)
            await self.enable_app(signup=False)
            r = await c.post(f"/api/v1/mobile/app/{code}/join", headers=await self.token("+998935550063"), json={})
            self.assertEqual((r.status_code, r.json()["error"]["code"]), (403, "SIGNUP_CLOSED"))

    async def test_deleted_account_and_unlinked_chat_leave_the_waiting_list(self):
        from apps.customer import mobile_service, signup_confirm
        from apps.customer.control_models import CustomerAccount
        from apps.retail_admin import di
        from apps.retail_admin.customer_bot_pages import customer_bot_unlink

        await self.rules(everyone=True)
        await self.own_bot()
        await self.update(self.msg(3801, "/start"))
        await self.update(self.contact(3801, "+998935550071"))
        await self.update(self.msg(3802, "/start"))
        await self.update(self.contact(3802, "+998935550072"))
        async with self.tenancy.control_session() as cs:
            self.assertEqual((await signup_confirm.waiting_counts(cs, self.tid)), {"BOT": 2, "APP": 0, "total": 2})
        # Admin kutayotgan chatni uzdi
        di._current_section.set("customer-bot")
        link = await self.link(3801)
        async with self.tenancy.tenant_session(self.tid), self.tenancy.control_session() as cs:
            await customer_bot_unlink(link.id, control=cs, user=self.seed1.adm)
        self.assertEqual((await self.link(3801)).status, "UNLINKED")
        self.assertEqual((await self.request("+998935550071")).status, "CANCELLED")
        # Hisob o'chirildi
        async with self.tenancy.control_session() as cs:
            account = (await cs.execute(select(CustomerAccount).where(CustomerAccount.phone == "+998935550072"))).scalar_one()
            account_id = account.id
            await mobile_service.delete_account(cs, account)
            await cs.commit()
        async with self.tenancy.control_session() as cs:
            self.assertEqual((await signup_confirm.waiting_counts(cs, self.tid))["total"], 0)
            self.assertEqual((await signup_confirm.request_of(cs, self.tid, account_id)).status, "CANCELLED")
        # Uzilgan odam qayta kelsa — yana kutadi (so'rov qayta ochiladi)
        await self.update(self.msg(3801, "/start"))
        await self.update(self.contact(3801, "+998935550071"))
        self.assertEqual((await self.link(3801)).status, "WAITING")
        self.assertEqual((await self.request("+998935550071")).status, "WAITING")

    # ------------------------------------------------------------------ admin panel

    async def test_admin_settings_pages_and_branch_toggle(self):
        from apps.customer import signup_confirm
        from apps.retail_admin import di
        from apps.retail_admin.customer_app_pages import customer_app_page, customer_app_settings
        from apps.retail_admin.customer_bot_pages import customer_bot_page, customer_bot_settings
        from apps.retail_admin.customer_confirm_pages import branch_customer_confirm, customer_app_confirm, customer_bot_confirm
        from apps.retail_admin.routes import branches_page
        from apps.user.models import User, UserType

        adm = self.seed1.adm
        ceo = User(username="ceo", email="c@c.uz", password="x", user_type=UserType.CEO, company_id=self.tid)
        manager = User(username="mgr", email="m@c.uz", password="x", user_type=UserType.MANAGER, company_id=self.tid)
        await self.own_bot()

        async def save(fn, user=None, **kwargs):
            async with self.tenancy.tenant_session(self.tid) as ts, self.tenancy.control_session() as cs:
                return (await fn(session=ts, control=cs, user=user or adm, **kwargs)).headers["location"]

        async def bot_page(user=None):
            di._current_section.set("customer-bot")
            async with self.tenancy.tenant_session(self.tid) as ts, self.tenancy.control_session() as cs:
                return (await customer_bot_page(req("/retail-admin/customer-bot"), session=ts, control=cs, user=user or adm)).body.decode()

        async def app_page(user=None):
            di._current_section.set("customer-app")
            async with self.tenancy.tenant_session(self.tid) as ts, self.tenancy.control_session() as cs:
                return (await customer_app_page(req("/retail-admin/customer-app"), session=ts, control=cs, user=user or adm)).body.decode()

        async def branches(user=None):
            di._current_section.set("branches")
            async with self.tenancy.tenant_session(self.tid) as ts:
                return (await branches_page(req("/retail-admin/branches"), session=ts, user=user or adm)).body.decode()

        # Boshida o'chiq; karta ikkala sahifada bor
        for html in (await bot_page(), await app_page()):
            for needle in ('id="tasdiqlash"', "Do‘konda tasdiqlash", "Hamma yangi mijoz do‘konda tasdiqlansin", "Yunusobod", "Chilonzor",
                           'name="branches"', ">o‘chiq<"):
                self.assertIn(needle, html, needle)
        self.assertIn('action="/retail-admin/customer-bot/confirm"', await bot_page())
        self.assertIn('action="/retail-admin/customer-app/confirm"', await app_page())
        self.assertNotIn("mijoz tasdig‘i", await branches())

        # Filial bo'yicha yoqish (bot sahifasidan) — begona / mavjud bo'lmagan filial e'tiborsiz
        di._current_section.set("customer-bot")
        loc = await save(customer_bot_confirm, everyone="", branches=[self.seed1.b2, 99999])
        self.assertIn("msg=", loc)
        self.assertTrue(loc.endswith("#tasdiqlash"))
        rules = await signup_confirm.rules_of(self.tid)
        self.assertEqual((rules.everyone, rules.branches), (False, frozenset({self.seed1.b2})))
        html = await bot_page()
        self.assertIn("1 ta filialda", html)
        self.assertIn(f'value="{self.seed1.b2}" checked', html)
        self.assertNotIn(f'value="{self.seed1.b1}" checked', html)
        self.assertIn("1 ta filialda", await app_page())                       # qoida ikkala kanal uchun umumiy
        html = await branches()
        self.assertEqual(html.count(">mijoz tasdig‘i<"), 1)                    # faqat qoidasi yoqilgan filialda belgi
        self.assertIn("yoqilgan — o‘chirish", html)
        self.assertIn("o‘chiq — yoqish", html)
        self.assertIn(f'action="/retail-admin/branches/{self.seed1.b1}/customer-confirm"', html)

        # Bot / ilova sozlamalari formasi tasdiqlash qoidasiga tegmaydi
        async with self.tenancy.tenant_session(self.tid), self.tenancy.control_session() as cs:
            await customer_bot_settings(signup="on", signup_1c="on", notify_orders="on", notify_sales="on", welcome_text="", control=cs, user=adm)
        di._current_section.set("customer-app")
        async with self.tenancy.tenant_session(self.tid), self.tenancy.control_session() as cs:
            await customer_app_settings(title="", color="", signup="on", signup_1c="on", android_url="", ios_url="", control=cs, user=adm)
        self.assertEqual((await signup_confirm.rules_of(self.tid)).branches, frozenset({self.seed1.b2}))

        # «Filiallar» sahifasidagi tugma: yoqish / o'chirish
        di._current_section.set("branches")
        self.assertIn("msg=", await save(branch_customer_confirm, branch_id=self.seed1.b1, on="1"))
        self.assertEqual((await signup_confirm.rules_of(self.tid)).branches, frozenset({self.seed1.b1, self.seed1.b2}))
        self.assertIn("msg=", await save(branch_customer_confirm, branch_id=self.seed1.b2, on=""))
        self.assertEqual((await signup_confirm.rules_of(self.tid)).branches, frozenset({self.seed1.b1}))
        self.assertIn("err=", await save(branch_customer_confirm, branch_id=99999, on="1"))
        # Menejer filiallarni o'zgartira olmaydi (bo'lim unga faqat ko'rish), lekin bot / ilova sahifasidan qoidani yoza oladi
        self.assertIn("err=", await save(branch_customer_confirm, user=manager, branch_id=self.seed1.b2, on="1"))
        di._current_section.set("customer-app")
        self.assertIn("msg=", await save(customer_app_confirm, user=manager, everyone="on", branches=[]))
        rules = await signup_confirm.rules_of(self.tid)
        self.assertEqual((rules.everyone, rules.branches), (True, frozenset()))
        self.assertIn("hamma uchun yoqilgan", await app_page())
        self.assertIn("mijoz tasdig‘i", await branches())
        # Faqat ko'radigan rol — yoza olmaydi, forma tugmasiz
        self.assertIn("err=", await save(customer_app_confirm, user=ceo, everyone="", branches=[]))
        di._current_section.set("customer-bot")
        self.assertIn("err=", await save(customer_bot_confirm, user=ceo, everyone="", branches=[]))
        self.assertTrue((await signup_confirm.rules_of(self.tid)).everyone)
        html = await bot_page(ceo)
        self.assertIn('name="everyone" checked disabled', html)

        # Tasdiq kutayotganlar ro'yxati (ikkala sahifada), bot ro'yxatida holat yorlig'i
        await self.update(self.msg(3901, f"/start b{self.seed1.b2}"))
        await self.update(self.contact(3901, "+998935550081"))
        html = (await bot_page()).replace("&#39;", "'")
        for needle in ("Tasdiq kutayotganlar", "1 ta tasdiq kutmoqda", "+998935550081", "Vali Karimov", "Telegram bot", "Chilonzor",
                       "do'konda tasdiq kutmoqda", "1 ta do‘konda tasdiq kutmoqda"):
            self.assertIn(needle, html, needle)
        self.assertIn("+998935550081", await app_page())
        await self.scan("+998935550081")
        html = await bot_page()
        self.assertNotIn("Tasdiq kutayotganlar", html)
        self.assertIn("do'konda tasdiqlandi", html.replace("&#39;", "'"))

        # Hammasini o'chirish → avvalgi holat
        self.assertIn("msg=", await save(customer_bot_confirm, everyone="", branches=[]))
        self.assertFalse((await signup_confirm.rules_of(self.tid)).any)
        await self.update(self.msg(3902, "/start"))
        await self.update(self.contact(3902, "+998935550082"))
        self.assertEqual(((await self.link(3902)).status, (await self.link(3902)).via), ("ACTIVE", "CREATED"))


if __name__ == "__main__":
    unittest.main()
