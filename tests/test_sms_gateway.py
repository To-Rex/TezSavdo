"""SMS shlyuzi (Xabarchi): kompaniya kaliti / umumiy shlyuz, yuborish va audit, buyurtma hodisalari, OTP, env'dan
ko'chish, admin sahifalari — soxta Xabarchi (httpx.MockTransport) bilan, real PostgreSQL.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_sms_gateway.py' -v
"""
import json
import os
import unittest
import uuid
from decimal import Decimal
from unittest.mock import patch

import httpx
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from starlette.requests import Request

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")
OWN_KEY = "xab_live_OWNkeyOWNkeyOWNkey1234"
GLOBAL_KEY = "xab_live_GLOBALkeyGLOBALkey5678"
SEND_ONLY_KEY = "xab_live_SENDonlySENDonly9999"
BAD_KEY = "xab_live_BADkeyBADkeyBADkey0000"


class FakeXabarchi:
    """Soxta Xabarchi API: so'rovlar yoziladi; kalitga qarab javob."""
    calls: list[dict] = []
    fail_next: dict | None = None     # {"code": ..., "status": ...} — keyingi POST shu xato bilan tushadi
    _id = 400

    @classmethod
    def handler(cls, request: httpx.Request) -> httpx.Response:
        key = request.headers.get("X-API-Key", "")
        body = json.loads(request.content.decode()) if request.content else None
        cls.calls.append({"method": request.method, "path": request.url.path, "query": dict(request.url.params), "key": key, "body": body})
        if key == BAD_KEY or not key:
            return httpx.Response(401, json={"code": "auth_error", "message": "invalid api key"})
        if request.method == "GET":
            if key == SEND_ONLY_KEY:
                return httpx.Response(403, json={"code": "forbidden", "message": "missing sms.read"})
            return httpx.Response(200, json={"items": [], "total": 3, "countsByStatus": {"all": 42, "failed": 3, "queued": 5, "sent": 8, "delivered": 26}})
        if cls.fail_next:
            f, cls.fail_next = cls.fail_next, None
            return httpx.Response(f.get("status", 429), json={"code": f["code"], "message": f.get("message", f["code"])})
        out = []
        for to in body["to"]:
            cls._id += 1
            out.append({"id": cls._id, "to": to, "text": body["text"], "status": "queued", "priority": body.get("priority"),
                        "segments": max(1, (len(body["text"]) + 159) // 160), "createdAt": "2026-11-02T09:41:03Z"})
        return httpx.Response(201, json=out)

    @classmethod
    def posts(cls):
        return [c for c in cls.calls if c["method"] == "POST"]


def req(path, query: str = ""):
    return Request({"type": "http", "http_version": "1.1", "method": "GET", "scheme": "https", "server": ("market.test", 443),
                    "client": ("127.0.0.1", 0), "root_path": "", "path": path, "raw_path": path.encode(),
                    "query_string": query.encode(), "headers": [(b"host", b"market.test")]})


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class SmsGatewayTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.url = make_url(TEST_POSTGRES_URL).set(drivername="postgresql+asyncpg")
        self.env = patch.dict(os.environ, {"CONTROL_DATABASE_URL": self.url.render_as_string(hide_password=False),
                                           "PYTHON_DOTENV_DISABLED": "1", "XABARCHI_API_KEY": "", "SMS_PROVIDER": "log"})
        self.env.start()
        self.addCleanup(self.env.stop)
        from config import tenancy
        import apps  # noqa: F401
        import app  # noqa: F401
        from apps.sms import xabarchi
        from apps.customer import sms_providers

        self.transport_patch = patch.object(xabarchi, "transport", httpx.MockTransport(FakeXabarchi.handler))
        self.transport_patch.start()
        self.addCleanup(self.transport_patch.stop)
        # eski env yo'li testda o'chiq (log) — umumiy shlyuz bo'lmasa dev_code qaytadi
        self.legacy_patch = patch.multiple(sms_providers, XABARCHI_API_KEY="", SMS_PROVIDER="log")
        self.legacy_patch.start()
        self.addCleanup(self.legacy_patch.stop)
        FakeXabarchi.calls.clear()
        FakeXabarchi.fail_next = None
        FakeXabarchi._id = 400
        self.tenancy = tenancy
        self.admin = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.databases = []
        tenancy.rebind_control(await self.new_db("ctl"))
        await tenancy.ensure_control_schema()
        self.tid = (await tenancy.create_tenant("Lola Market", db_url=await self.new_db("tenant"))).id
        from apps.customer.control_models import CustomerAccount, CustomerOrder
        from apps.user.models import User, UserType
        async with tenancy.tenant_session(self.tid) as s:
            self.adm = User(username="admin", email="a@c.uz", password="x", user_type=UserType.ADMIN, company_id=self.tid)
            s.add(self.adm)
            await s.commit()
        async with tenancy.control_session() as cs:
            acc = CustomerAccount(phone="+998901112233", name="Ali")
            cs.add(acc)
            await cs.flush()
            order = CustomerOrder(account_id=acc.id, tenant_id=self.tid, status="ACCEPTED", total_amount=Decimal("27000"), address="Yunusobod 4")
            cs.add(order)
            await cs.commit()
            self.account_id, self.oid = acc.id, order.id

    async def asyncTearDown(self):
        await self.tenancy.dispose_all()
        self.tenancy._tenant_cache.clear()
        self.tenancy._runtime_ensured.clear()
        async with self.admin.connect() as conn:
            for name in self.databases:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await self.admin.dispose()

    async def new_db(self, tag):
        name = f"test_sms_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    async def order(self):
        from apps.customer.control_models import CustomerOrder
        async with self.tenancy.control_session() as cs:
            return await cs.get(CustomerOrder, self.oid)

    # ---- kalit va rejimlar ----
    async def test_save_key_checks_encrypts_and_enables(self):
        from apps.sms import service
        from apps.sms.xabarchi import XabarchiError

        async with self.tenancy.control_session() as cs:
            with self.assertRaises(XabarchiError) as ctx:
                await service.save_key(cs, self.tid, BAD_KEY, created_by=None)
            self.assertEqual(ctx.exception.code, "auth_error")
            self.assertIsNone(await service.get_gateway(cs, self.tid))          # xato — hech narsa saqlanmadi
            with self.assertRaises(XabarchiError):
                await service.save_key(cs, self.tid, "qisqa", created_by=None)
            gw = await service.save_key(cs, self.tid, OWN_KEY, device_id=" dev-1 ", created_by=self.adm.id)
            await cs.commit()
        self.assertEqual((gw.kind, gw.status, gw.key_hint, gw.device_id, gw.base_url), ("OWN", "ENABLED", "xab_live_OWN…1234", "dev-1", ""))
        self.assertNotIn(OWN_KEY, gw.api_key_enc)
        self.assertEqual(service.key_of(gw), OWN_KEY)
        self.assertEqual(FakeXabarchi.calls[-1]["path"], "/api/v1/public/messages")   # tekshiruv — ro'yxat so'rovi
        # faqat yuborish ruxsati bo'lgan kalit ham qabul qilinadi
        async with self.tenancy.control_session() as cs:
            gw = await service.save_key(cs, self.tid, SEND_ONLY_KEY, created_by=None)
            self.assertEqual(gw.key_hint, "xab_live_SEN…9999")
            check = await service.live_check(gw)
        self.assertEqual((check["ok"], check["read_scope"]), (True, False))

    async def test_runtime_own_shared_global(self):
        from apps.sms import service

        async with self.tenancy.control_session() as cs:
            self.assertIsNone(await service.runtime(cs, self.tid))
            gw = await service.save_key(cs, self.tid, OWN_KEY, created_by=None)
            pair = await service.runtime(cs, self.tid)
            self.assertEqual((pair[0].tenant_id, pair[1].tenant_id), (self.tid, self.tid))
            # umumiyga o'tdi, lekin umumiy shlyuz yo'q → SMS ketmaydi
            await service.use_shared(cs, self.tid, created_by=None)
            self.assertTrue(service.is_shared(gw))
            self.assertIsNone(await service.runtime(cs, self.tid))
            g = await service.save_key(cs, service.GLOBAL_TID, GLOBAL_KEY, created_by=None)
            self.assertEqual(g.kind, "GLOBAL")
            pair = await service.runtime(cs, self.tid)
            self.assertEqual((pair[0].tenant_id, pair[1].tenant_id, service.key_of(pair[1])), (self.tid, 0, GLOBAL_KEY))
            await service.set_enabled(cs, g, False)
            self.assertIsNone(await service.runtime(cs, self.tid))        # SUPERADMIN o'chirdi
            await service.set_enabled(cs, g, True)
            # kompaniya o'zi uchun o'chirdi
            await service.set_enabled(cs, gw, False)
            self.assertIsNone(await service.runtime(cs, self.tid))
            await service.set_enabled(cs, gw, True)
            # o'z kalitiga qaytish — kalit saqlangan edi
            self.assertTrue(await service.use_own(cs, gw))
            self.assertEqual((gw.kind, gw.status, service.key_of(gw)), ("OWN", "ENABLED", OWN_KEY))
            await service.forget_key(cs, gw)
            self.assertEqual((gw.status, gw.api_key_enc), ("DISABLED", ""))
            with self.assertRaises(Exception):
                await service.set_enabled(cs, gw, True)                     # kalitsiz yoqib bo'lmaydi
            await cs.commit()

    # ---- yuborish ----
    async def test_send_records_message_and_counters(self):
        from apps.sms import service
        from apps.sms.control_models import SmsMessage

        async with self.tenancy.control_session() as cs:
            await service.save_key(cs, self.tid, OWN_KEY, device_id="dev-1", created_by=None)
            msg = await service.send(cs, self.tid, "90 123-45-67", "Salom!", kind="TEST", priority="urgent", created_by=self.adm.id)
            await cs.commit()
        self.assertEqual((msg.status, msg.phone, msg.kind, msg.priority, msg.provider_message_id, msg.provider_status, msg.segments, msg.gateway_tenant_id),
                         ("SENT", "+998901234567", "TEST", "urgent", "401", "queued", 1, self.tid))
        post = FakeXabarchi.posts()[-1]
        self.assertEqual((post["key"], post["body"]), (OWN_KEY, {"to": ["+998901234567"], "text": "Salom!", "priority": "urgent", "deviceId": "dev-1"}))
        # Xabarchi xatosi → FAILED, sabab o'zbekcha, hisoblagich
        FakeXabarchi.fail_next = {"code": "quota_exceeded", "status": 429}
        async with self.tenancy.control_session() as cs:
            bad = await service.send(cs, self.tid, "+998901234567", "Yana", kind="MANUAL")
            none = await service.send(cs, self.tid, "123", "Noto'g'ri raqam", kind="MANUAL")
            await cs.commit()
            gw = await service.get_gateway(cs, self.tid)
            self.assertEqual((gw.sent_count, gw.failed_count), (1, 2))
            self.assertIn("invalid_phone", gw.last_error)                   # oxirgi xato
        self.assertEqual(bad.status, "FAILED")
        self.assertIn("oylik SMS limiti", bad.fail_reason)
        self.assertEqual((none.status, none.fail_reason[:13]), ("FAILED", "invalid_phone"))
        self.assertEqual(len(FakeXabarchi.posts()), 2)                     # noto'g'ri raqam Xabarchi'ga bormadi
        # Umumiy shlyuz orqali: ikkala qator hisoblanadi, kalit — umumiy
        async with self.tenancy.control_session() as cs:
            await service.save_key(cs, service.GLOBAL_TID, GLOBAL_KEY, created_by=None)
            await service.use_shared(cs, self.tid, created_by=None)
            shared_msg = await service.send(cs, self.tid, "+998909998877", "Umumiy orqali", kind="MANUAL")
            await cs.commit()
            gw, g = await service.get_gateway(cs, self.tid), await service.get_global(cs)
            self.assertEqual((shared_msg.gateway_tenant_id, FakeXabarchi.posts()[-1]["key"], gw.sent_count, g.sent_count), (0, GLOBAL_KEY, 2, 1))
            rows = (await cs.execute(select(SmsMessage).where(SmsMessage.tenant_id == self.tid))).scalars().all()
            self.assertEqual(len(rows), 4)
            st = await service.stats(cs, self.tid)
            self.assertEqual((st["sent_today"], st["failed_today"], st["total"]), (2, 2, 4))
            self.assertEqual(len(await service.recent(cs, self.tid, status="FAILED")), 2)
        # Shlyuz o'chiq — None, hech narsa yozilmaydi
        async with self.tenancy.control_session() as cs:
            await service.set_enabled(cs, await service.get_gateway(cs, self.tid), False)
            self.assertIsNone(await service.send(cs, self.tid, "+998901234567", "x"))
            await cs.commit()

    # ---- buyurtma hodisalari ----
    async def test_order_notifications_follow_flags(self):
        from apps.sms import service
        from apps.customer import picking_service

        order = await self.order()
        async with self.tenancy.control_session() as cs:
            self.assertIsNone(await service.notify_order(cs, self.tid, "ready", order))     # shlyuz yo'q
            gw = await service.save_key(cs, self.tid, OWN_KEY, created_by=None)
            ready = await service.notify_order(cs, self.tid, "ready", order)
            self.assertIsNone(await service.notify_order(cs, self.tid, "courier", order, courier_name="Bekzod"))  # bayroq o'chiq
            self.assertIsNone(await service.notify_order(cs, self.tid, "picking", order))   # bunday hodisa yo'q
            await service.update_settings(cs, gw, sender_name="Lola", notify_courier=True, notify_delivered=True)
            courier = await service.notify_order(cs, self.tid, "courier", order, courier_name="Bekzod")
            delivered = await service.notify_order(cs, self.tid, "delivered", order)
            await cs.commit()
        self.assertEqual((ready.status, ready.phone, ready.kind, ready.ref_kind, ready.ref_id), ("SENT", "+998901112233", "ORDER_READY", "ORDER", self.oid))
        self.assertEqual(ready.text, f"Lola Market: #{self.oid} buyurtmangiz tayyor — tez orada kuryer yetkazadi.")   # kompaniya nomi
        self.assertEqual(courier.text, f"Lola: #{self.oid} buyurtmangiz kuryerda (Bekzod) — yo'lda.")                 # yuboruvchi nomi
        self.assertEqual((courier.kind, delivered.kind), ("ORDER_COURIER", "ORDER_DELIVERED"))
        self.assertIn("yetkazildi", delivered.text)
        # picking_service.notify → fon vazifa → SMS (xato oqimni buzmaydi)
        import asyncio
        before = len(FakeXabarchi.posts())
        await picking_service.notify(self.tid, "ready", order)
        for _ in range(20):
            await asyncio.sleep(0.05)
            if len(FakeXabarchi.posts()) > before:
                break
        self.assertEqual(len(FakeXabarchi.posts()), before + 1)
        await picking_service.notify(self.tid, "item", order)                 # SMS'siz hodisa — jim
        await asyncio.sleep(0.05)
        self.assertEqual(len(FakeXabarchi.posts()), before + 1)

    # ---- OTP ----
    async def test_otp_uses_global_gateway_or_falls_back(self):
        from apps.sms import service
        from apps.customer import mobile_service
        from apps.sms.control_models import SmsMessage

        self.assertFalse(await service.otp_configured())
        self.assertFalse(await service.send_otp("+998901112233", "TezSavdo tasdiqlash kodi: 123456"))
        self.assertFalse(await mobile_service.sms_configured())
        async with self.tenancy.control_session() as cs:
            res = await mobile_service.request_code(cs, "+998901112233")
        self.assertIn("dev_code", res)                                         # shlyuz yo'q — kod javobda
        async with self.tenancy.control_session() as cs:
            await service.save_key(cs, service.GLOBAL_TID, GLOBAL_KEY, created_by=None)
            await cs.commit()
        self.assertTrue(await service.otp_configured())
        self.assertTrue(await mobile_service.sms_configured())
        self.assertTrue(await service.send_otp("+998901112233", "TezSavdo tasdiqlash kodi: 654321"))
        async with self.tenancy.control_session() as cs:
            row = (await cs.execute(select(SmsMessage).order_by(SmsMessage.id.desc()).limit(1))).scalar_one()
        self.assertEqual((row.tenant_id, row.gateway_tenant_id, row.kind, row.priority, row.status), (0, 0, "OTP", "urgent", "SENT"))
        self.assertEqual(FakeXabarchi.posts()[-1]["key"], GLOBAL_KEY)

    async def test_demo_phones_get_the_fixed_code(self):
        """Ikkala demo raqam (+998901234567, +998901234568) — kod har doim 123456; boshqalar tasodifiy (avvalgidek)."""
        from apps.customer import mobile_service as ms

        self.assertEqual(ms.DEMO_OTP_PHONES, frozenset({"+998901234567", "+998901234568"}))
        self.assertEqual(ms.demo_phones("901112233", "998 90 111-22-44, +998901112255;"),
                         frozenset({"+998901112233", "+998901112244", "+998901112255"}))
        self.assertEqual(ms.demo_phones("", ""), frozenset())                    # o'chirilgan
        for phone in ("+998901234567", "90 123 45 68"):
            async with self.tenancy.control_session() as cs:
                res = await ms.request_code(cs, phone)
            self.assertEqual(res["dev_code"], "123456")
            async with self.tenancy.control_session() as cs:
                account = await ms.verify_code(cs, phone, "123456")
            self.assertEqual(account.phone, ms.normalize_phone(phone))
        with patch("apps.customer.mobile_service.secrets.randbelow", return_value=42):
            async with self.tenancy.control_session() as cs:
                res = await ms.request_code(cs, "+998901234569")                 # qo'shni raqam — demo emas
        self.assertEqual(res["dev_code"], "000042")
        async with self.tenancy.control_session() as cs:
            with self.assertRaises(Exception):
                await ms.verify_code(cs, "+998901234569", "123456")

    async def test_bootstrap_from_env_runs_once(self):
        from apps.sms import service

        with patch.dict(os.environ, {"XABARCHI_API_KEY": GLOBAL_KEY}):
            async with self.tenancy.control_session() as cs:
                self.assertTrue(await service.bootstrap_from_env(cs))
                await cs.commit()
                self.assertFalse(await service.bootstrap_from_env(cs))
                g = await service.get_global(cs)
        self.assertEqual((g.kind, g.status, service.key_of(g), g.key_hint), ("GLOBAL", "ENABLED", GLOBAL_KEY, "xab_live_GLO…5678"))

    # ---- admin sahifalari ----
    async def test_admin_pages_render(self):
        from apps.retail_admin import di
        from apps.retail_admin.sms_pages import sms_global_page, sms_page
        from apps.sms import service
        from apps.user.models import User, UserType

        di._current_section.set("sms")
        async with self.tenancy.tenant_session(self.tid), self.tenancy.control_session() as cs:
            html = (await sms_page(req("/retail-admin/sms"), control=cs, user=self.adm)).body.decode()
            self.assertIn("O‘z kalitimni ulash", html)
            self.assertNotIn("Umumiy shlyuzni yoqish", html)                 # umumiy kalit yo'q
            await service.save_key(cs, service.GLOBAL_TID, GLOBAL_KEY, created_by=None)
            await service.use_shared(cs, self.tid, created_by=None)
            await service.send(cs, self.tid, "+998901234567", "Sinov", kind="TEST")
            await cs.commit()
            html = (await sms_page(req("/retail-admin/sms"), control=cs, user=self.adm)).body.decode()
            for needle in ("umumiy shlyuz", "O‘z kalitimga o‘tish", "+998901234567", "Sinov", "yuborildi", "Buyurtma tayyor"):
                self.assertIn(needle, html)
            self.assertNotIn("Umumiy shlyuzni boshqarish", html)            # ADMIN ko'rmaydi
            resp = await sms_global_page(req("/retail-admin/sms/global"), control=cs, user=self.adm)
            self.assertEqual(resp.status_code, 303)                           # faqat SUPERADMIN
            sup = User(username="root", email="r@c.uz", password="x", user_type=UserType.SUPERADMIN)
            html = (await sms_global_page(req("/retail-admin/sms/global"), control=cs, user=sup)).body.decode()
            for needle in ("Lola Market", "xab_live_GLO…5678", "Umumiy shlyuzni tanlagan kompaniyalar", "/retail-admin/sms/global/test"):
                self.assertIn(needle, html)


    async def test_company_page_shows_otp_sms_of_its_customers_to_lead_roles_only(self):
        """Tasdiqlash kodi SMS'lari (tenant 0) kompaniya sahifasida: faqat o'z mijozlariga ketganlari, faqat
        SUPERADMIN/ADMIN/MANAGER/SUPERVISOR ga, matni kod bilan; boshqa rol va begona raqam (kodi) ko'rinmaydi."""
        from apps.customer.control_models import CustomerAccount, CustomerCompanyLink
        from apps.customer.models import Customer
        from apps.retail_admin import di
        from apps.retail_admin.sms_pages import can_see_otp, sms_page
        from apps.sms import service
        from apps.user.models import User, UserType

        self.assertEqual(di.ROLE_ACCESS["SUPERVISOR"]["sms"], "ro")
        self.assertEqual({r for r in ("SUPERADMIN", "ADMIN", "MANAGER", "SUPERVISOR", "CEO", "CASHIER", "FINANCIST")
                          if can_see_otp(User(user_type=UserType[r]))}, {"SUPERADMIN", "ADMIN", "MANAGER", "SUPERVISOR"})
        # Kompaniya mijozlari: Vali — telefoni kompaniya ro'yxatida (boshqacha yozilgan); Ali — hisobi kompaniyaga bog'langan
        async with self.tenancy.tenant_session(self.tid) as s:
            vali = Customer(name="Vali Karimov", company_id=None, phone_number="90 555-44-33")
            ali = Customer(name="Ali Valiyev", company_id=None, phone_number=None)
            s.add_all([vali, ali])
            await s.commit()
            vali_id, ali_id = vali.id, ali.id
        async with self.tenancy.control_session() as cs:
            cs.add(CustomerCompanyLink(account_id=self.account_id, tenant_id=self.tid, customer_id=ali_id, status="ACTIVE"))
            await service.save_key(cs, service.GLOBAL_TID, GLOBAL_KEY, created_by=None)
            await service.use_shared(cs, self.tid, created_by=None)
            await service.send(cs, self.tid, "+998901234567", "Lola Market: #1240 buyurtmangiz tayyor", kind="ORDER_READY")
            await cs.commit()
        self.assertTrue(await service.send_otp("+998905554433", "TezSavdo tasdiqlash kodi: 111222"))   # Vali
        self.assertTrue(await service.send_otp("+998901112233", "TezSavdo tasdiqlash kodi: 333444"))   # Ali (bog'langan hisob)
        self.assertTrue(await service.send_otp("+998977770000", "TezSavdo tasdiqlash kodi: 555666"))   # begona — boshqa kompaniya mijozi
        FakeXabarchi.fail_next = {"code": "quota_exceeded", "status": 429}
        self.assertFalse(await service.send_otp("+998905554433", "TezSavdo tasdiqlash kodi: 777888"))  # Vali, yuborilmadi

        async with self.tenancy.control_session() as cs:
            people = await service.company_otp_phones(cs, self.tid)
        self.assertEqual(people, {"+998905554433": {"customer_id": vali_id, "name": "Vali Karimov"},
                                  "+998901112233": {"customer_id": ali_id, "name": "Ali Valiyev"}})

        di._current_section.set("sms")

        async def page(role, query=""):
            user = self.adm if role == "ADMIN" else User(username=role.lower(), email=f"{role}@c.uz", password="x",
                                                          user_type=UserType[role], company_id=self.tid)
            async with self.tenancy.tenant_session(self.tid), self.tenancy.control_session() as cs:
                return (await sms_page(req("/retail-admin/sms", query), control=cs, user=user)).body.decode()

        for role in ("ADMIN", "MANAGER", "SUPERVISOR", "SUPERADMIN"):
            html = await page(role)
            for needle in ("+998905554433", "+998901112233", "Vali Karimov", f"/retail-admin/customers/{vali_id}", "Ali Valiyev",
                           "TezSavdo tasdiqlash kodi: 111222", "TezSavdo tasdiqlash kodi: 333444", "TezSavdo tasdiqlash kodi: 777888",
                           '<option value="OTP"', "+998901234567", "quota_exceeded"):
                self.assertIn(needle, html, f"{role}: {needle}")
            for foreign in ("555666", "+998977770000"):      # boshqa kompaniya mijozi: raqami ham, kodi ham chiqmaydi
                self.assertNotIn(foreign, html, f"{role}: {foreign}")
        # Menejer: jurnalni (kodlari bilan) ko'radi, lekin sahifada boshqa hech narsa qila olmaydi
        from apps.retail_admin.di import ROLE_ACCESS, can_write
        from apps.retail_admin import sms_pages

        self.assertEqual({r: ROLE_ACCESS[r]["sms"] for r in ("ADMIN", "MANAGER", "CEO", "SUPERVISOR")},
                         {"ADMIN": "rw", "MANAGER": "ro", "CEO": "ro", "SUPERVISOR": "ro"})
        manager = User(username="manager", email="m@c.uz", password="x", user_type=UserType.MANAGER, company_id=self.tid)
        self.assertFalse(can_write(manager))
        self.assertTrue(can_write(self.adm))
        html = await page("MANAGER")
        self.assertIn("TezSavdo tasdiqlash kodi: 111222", html)
        for control in ('action="/retail-admin/sms/test"', 'action="/retail-admin/sms/enable"', 'action="/retail-admin/sms/disable"',
                        'action="/retail-admin/sms/use-own"', 'action="/retail-admin/sms/use-shared"', 'action="/retail-admin/sms/forget-key"',
                        ">Saqlash</button>"):
            self.assertNotIn(control, html, control)
        admin_html = await page("ADMIN")
        self.assertIn(">Saqlash</button>", admin_html)                 # administratorda boshqaruv joyida
        async with self.tenancy.tenant_session(self.tid), self.tenancy.control_session() as cs:
            before = await service.get_gateway(cs, self.tid)
            state = (before.status, before.sender_name) if before is not None else None
            for call in (sms_pages.sms_settings(req("/retail-admin/sms/settings"), control=cs, user=manager),
                         sms_pages.sms_forget_key(control=cs, user=manager), sms_pages.sms_use_own(control=cs, user=manager),
                         sms_pages.sms_use_shared(control=cs, user=manager)):
                resp = await call
                self.assertEqual(resp.status_code, 303)
                self.assertIn("err=", resp.headers["location"])        # har amal rad etiladi
            after = await service.get_gateway(cs, self.tid)
            self.assertEqual((after.status, after.sender_name) if after is not None else None, state)
        # Tur filtri: faqat tasdiqlash kodlari; holat filtri bilan — yuborilmagani
        html = await page("ADMIN", "kind=OTP")
        self.assertIn("+998905554433", html)
        self.assertNotIn("+998901234567", html)
        html = await page("ADMIN", "kind=OTP&status=FAILED")
        self.assertIn("quota_exceeded", html)
        self.assertNotIn("+998901112233", html)
        # Boshqa rol (CEO sahifani ko'radi) — kodli SMS'lar yo'q, filtrda ham yo'q; o'z SMS'lari avvalgidek
        for query in ("", "kind=OTP"):
            html = await page("CEO", query)
            self.assertIn("+998901234567", html)
            for hidden in ("+998905554433", "+998901112233", "tasdiqlash kodi: ", "111222", "333444", '<option value="OTP"'):
                self.assertNotIn(hidden, html, hidden)


class XabarchiClientTests(unittest.IsolatedAsyncioTestCase):
    """Mijoz birligi: xato tanasi, maskalash, raqam normalizatsiyasi — bazasiz."""

    async def test_errors_and_helpers(self):
        from apps.sms import xabarchi
        from apps.sms.service import norm_phone

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/boom"):
                raise httpx.ConnectError("down")
            return httpx.Response(429, json={"code": "rate_limited", "message": "slow down"})

        with patch.object(xabarchi, "transport", httpx.MockTransport(handler)):
            client = xabarchi.XabarchiClient("k", "https://x.test/api/v1/")
            with self.assertRaises(xabarchi.XabarchiError) as ctx:
                await client.send(["+998901234567"], "hi")
            self.assertEqual((ctx.exception.code, ctx.exception.status), ("rate_limited", 429))
            self.assertIn("30", xabarchi.explain(ctx.exception))
            check = await client.check()
            self.assertEqual((check["ok"], check["code"]), (False, "rate_limited"))
            with self.assertRaises(xabarchi.XabarchiError) as ctx:
                await client._request("GET", "/boom")
            self.assertEqual(ctx.exception.code, "network")
        self.assertEqual(xabarchi.mask_key("xab_live_7Kd2mQ9xRf4wABCD"), "xab_live_7Kd…ABCD")
        self.assertEqual(xabarchi.normalize_base(""), xabarchi.DEFAULT_BASE_URL)
        self.assertEqual(norm_phone("90 123 45 67"), "+998901234567")
        self.assertEqual(norm_phone("8901234567"), "+998901234567")
        self.assertEqual(norm_phone("+7 999 123-45-67"), "+79991234567")
        self.assertIsNone(norm_phone("123"))


if __name__ == "__main__":
    unittest.main()
