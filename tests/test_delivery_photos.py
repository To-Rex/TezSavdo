"""Yetkazish fotohisoboti (Telegram kuryer boti → xodimlar): «Yetkazildi» dan keyin so'rov, rasm qabul qilish
(photo / rasm-fayl, izoh, dublikat, chegara), saqlash (WEBP large/thumb; Telegram xatosida keyin olib kelish),
eslatmalar, majburiy rejim, o'chirilgan rejim; xodim API va admin panel — kompaniya va filial doirasi, rollar.
Soxta Telegram API, xotira ombori, real PostgreSQL.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_delivery_photos.py' -v
"""
import io
import os
import unittest
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import select

from tests import test_telegram_courier as TC
from tests.test_telegram_courier import TOKEN, FakeTelegram, answer, buttons, calls_of, edits_for, req, sent_to

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


def jpeg(w=2000, h=1500, color=(40, 120, 200)) -> bytes:
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, "JPEG", quality=80)
    return buf.getvalue()


class PhotoTelegram(FakeTelegram):
    """Soxta Bot API + fayllar: `getFile` / yuklab olish (JPEG). `fail_download` — Telegram vaqtincha bermaydi."""
    fail_download = False
    files: dict[str, bytes] = {}

    async def get_file(self, file_id):
        await self._rec("getFile", file_id=file_id)
        return {"file_id": file_id, "file_path": f"photos/{file_id}.jpg"}

    async def download_file(self, file_path, *, max_bytes=20 * 1024 * 1024):
        await self._rec("downloadFile", file_path=file_path)
        if PhotoTelegram.fail_download:
            from apps.telegram_courier.api import TelegramError
            raise TelegramError("soxta: fayl olinmadi", 502)
        return PhotoTelegram.files.get(file_path) or jpeg()


def photo_msg(chat_id, uid, caption=None, first_name="Bekzod"):
    m = {"message_id": 9, "chat": {"id": chat_id, "type": "private"}, "from": {"id": chat_id, "first_name": first_name},
         "photo": [{"file_id": f"{uid}-s", "file_unique_id": f"{uid}s", "width": 90, "height": 67, "file_size": 1200},
                   {"file_id": f"{uid}-l", "file_unique_id": uid, "width": 1280, "height": 960, "file_size": 91000}]}
    if caption:
        m["caption"] = caption
    return {"update_id": 3, "message": m}


def doc_msg(chat_id, uid, mime="image/jpeg"):
    return {"update_id": 4, "message": {"message_id": 10, "chat": {"id": chat_id, "type": "private"}, "from": {"id": chat_id},
                                        "document": {"file_id": f"{uid}-d", "file_unique_id": uid, "mime_type": mime, "file_size": 50000}}}


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class DeliveryPhotoTests(TC.TelegramCourierTests):
    """Fixture — `TelegramCourierTests` niki (modul orqali); uning testlari bu yerda o'chirilgan (fayl oxirida)."""

    async def asyncSetUp(self):
        await super().asyncSetUp()
        from apps.product import images
        from apps.telegram_courier import api as tg

        self.photo_patch = patch.object(tg, "api_for", PhotoTelegram)
        self.photo_patch.start()
        self.addCleanup(self.photo_patch.stop)
        PhotoTelegram.fail_download = False
        PhotoTelegram.files = {}
        self.store = images.MemoryImageStore()
        images.use_store(self.store)
        self.addCleanup(images.use_store, None)

    # ---------- yordamchilar ----------
    async def boot(self, *couriers):
        """Bot ishga tushadi, kuryerlar ulanadi: (xodim, chat_id)."""
        from apps.telegram_courier import service
        async with self.tenancy.control_session() as cs:
            bot = await service.save_token(cs, self.tid, TOKEN, created_by=None)
            await service.start_bot(cs, bot, mode="WEBHOOK", public_base="https://market.test")
            codes = [(await service.create_pairing_code(cs, self.tid, u, created_by=None), chat) for u, chat in couriers]
            await cs.commit()
        for code, chat in codes:
            await self.update(self.msg(chat, code))

    async def new_order(self, branch_id=None, status="READY", amount="5000"):
        from apps.customer.control_models import CustomerOrder, CustomerOrderItem
        async with self.tenancy.control_session() as cs:
            o = CustomerOrder(account_id=self.account_id, tenant_id=self.tid, customer_id=self.customer_id,
                              branch_id=self.b1 if branch_id is None else branch_id, status=status, total_amount=Decimal(amount), address="Manzil X")
            cs.add(o)
            await cs.flush()
            cs.add(CustomerOrderItem(order_id=o.id, name="Non", quantity=Decimal("1"), price=o.total_amount, amount=o.total_amount))
            await cs.commit()
            oid = o.id
        if status == "READY":
            from apps.telegram_courier import service
            await service.offer_order_safe(oid)            # haqiqiy oqim: filial kuryerlariga taklif kartasi
        return oid

    async def ready(self, oid=None):
        from apps.customer.control_models import CustomerOrder
        from apps.telegram_courier import service
        async with self.tenancy.control_session() as cs:
            (await cs.get(CustomerOrder, oid or self.oid)).status = "READY"
            await cs.commit()
        await service.offer_order_safe(oid or self.oid)

    async def get(self, oid=None):
        from apps.customer.control_models import CustomerOrder
        async with self.tenancy.control_session() as cs:
            return await cs.get(CustomerOrder, oid or self.oid)

    async def photos(self, oid=None):
        from apps.telegram_courier.control_models import DeliveryPhoto
        async with self.tenancy.control_session() as cs:
            return list((await cs.execute(select(DeliveryPhoto).where(DeliveryPhoto.order_id == (oid or self.oid)).order_by(DeliveryPhoto.id))).scalars().all())

    async def link(self, chat_id):
        from apps.telegram_courier.control_models import TelegramCourierLink
        async with self.tenancy.control_session() as cs:
            return (await cs.execute(select(TelegramCourierLink).where(TelegramCourierLink.chat_id == chat_id))).scalar_one()

    async def set_mode(self, mode):
        from apps.telegram_courier import service
        async with self.tenancy.control_session() as cs:
            await service.set_photo_mode(cs, await service.get_bot(cs, self.tid), mode)
            await cs.commit()

    async def deliver(self, chat_id, oid, tag="x"):
        await self.update(self.cb(chat_id, f"take:{oid}", f"{tag}t"))
        await self.update(self.cb(chat_id, f"done:{oid}", f"{tag}d"))

    # ---------- bot oqimi ----------
    async def test_photo_report_flow(self):
        from apps.telegram_courier import photos, ui

        await self.boot((self.c1, 1001), (self.c3, 1003))
        await self.ready()
        # Ulanmagan chat rasm yubordi — kod so'raladi
        await self.update(photo_msg(7777, "zz"))
        self.assertIn("ulanmagansiz", sent_to(7777)[-1]["text"])
        # Hali yetkazilmagan — rasm qabul qilinmaydi
        await self.update(photo_msg(1001, "early"))
        self.assertIn("kutilayotgan buyurtma yo'q", sent_to(1001)[-1]["text"])
        self.assertEqual(await self.photos(), [])

        await self.deliver(1001, self.oid)
        o = await self.get()
        self.assertEqual((o.status, o.photo_report, o.photo_count), ("DELIVERED", "PENDING", 0))
        self.assertIn("fotohisobot yuboring", answer("xd")["text"])
        card = edits_for(1001)[-1]
        self.assertIn("Fotohisobot", card["text"])
        self.assertEqual(buttons(card["reply_markup"]), [f"ph:{self.oid}"])
        prompt = sent_to(1001)[-1]
        self.assertIn(f"Buyurtma #{self.oid} — fotohisobot", prompt["text"])
        self.assertNotIn("majburiy", prompt["text"])
        self.assertEqual((await self.link(1001)).photo_order_id, self.oid)

        # 1-rasm (izoh bilan): eng katta o'lcham olinadi, WEBP large/thumb saqlanadi
        await self.update(photo_msg(1001, "u1", "Eshik oldida qoldirildi"))
        shots = await self.photos()
        self.assertEqual(len(shots), 1)
        p = shots[0]
        self.assertEqual((p.tg_file_id, p.tg_unique_id, p.caption, p.stored, p.branch_id, p.courier_user_id, p.courier_name),
                         ("u1-l", "u1", "Eshik oldida qoldirildi", True, self.b1, self.c1.id, "Bekzod"))
        self.assertEqual((p.width, p.height), (1600, 1200))                       # 2000×1500 → ≤1600
        large = self.store.objects[photos.object_key(self.tid, self.oid, p.id, "large")]
        thumb = self.store.objects[photos.object_key(self.tid, self.oid, p.id, "thumb")]
        self.assertTrue(large[:4] == b"RIFF" and large[8:12] == b"WEBP" and thumb[8:12] == b"WEBP")
        self.assertLess(len(thumb), len(large))
        o = await self.get()
        self.assertEqual((o.photo_report, o.photo_count), ("DONE", 1))
        self.assertIsNotNone(o.photo_reported_at)
        ok = sent_to(1001)[-1]
        self.assertIn("Fotohisobot qabul qilindi", ok["text"])
        self.assertIn("(1 ta rasm)", ok["text"])
        self.assertEqual(buttons(ok["reply_markup"]), [f"phd:{self.oid}"])

        # O'sha rasm qayta keldi (Telegram qayta yetkazdi) — dublikat yo'q
        await self.update(photo_msg(1001, "u1"))
        self.assertIn("allaqachon", sent_to(1001)[-1]["text"])
        self.assertEqual((await self.get()).photo_count, 1)
        # 2-rasm fayl sifatida (document image/*); rasm bo'lmagan fayl — yordam matni, yozilmaydi
        await self.update(doc_msg(1001, "u2"))
        self.assertIn("(2 ta rasm)", sent_to(1001)[-1]["text"])
        await self.update(doc_msg(1001, "pdf", mime="application/pdf"))
        self.assertIn("Qanday ishlaydi", sent_to(1001)[-1]["text"])
        self.assertEqual([x.tg_unique_id for x in await self.photos()], ["u1", "u2"])

        # Boshqa kuryer bu buyurtmaga rasm biriktira olmaydi
        await self.update(self.cb(1003, f"ph:{self.oid}", "o1"))
        self.assertTrue(answer("o1")["show_alert"])
        # «Tugatdim» — nishon tozalanadi; keyingi rasm uchun buyurtma yo'q
        await self.update(self.cb(1001, f"phd:{self.oid}", "f1"))
        self.assertIn("yopildi", answer("f1")["text"])
        self.assertIsNone((await self.link(1001)).photo_order_id)
        await self.update(photo_msg(1001, "u3"))
        self.assertIn("kutilayotgan buyurtma yo'q", sent_to(1001)[-1]["text"])
        # «📸» tugmasi bilan yana qo'shish mumkin; chegara (2 ta) to'lgach rad
        await self.update(self.cb(1001, f"ph:{self.oid}", "a1"))
        self.assertIn("rasm yuboring", answer("a1")["text"])
        with patch.object(photos, "MAX_PER_ORDER", 2):
            await self.update(photo_msg(1001, "u4"))
        self.assertIn("chegaraga yetdi", sent_to(1001)[-1]["text"])
        self.assertEqual((await self.get()).photo_count, 2)
        self.assertIn("fotohisobot", ui.HELP)

    async def test_storage_failure_is_recovered_later(self):
        from apps.telegram_courier import photos

        await self.boot((self.c1, 1001))
        await self.ready()
        await self.deliver(1001, self.oid)
        PhotoTelegram.fail_download = True
        await self.update(photo_msg(1001, "f1"))
        p = (await self.photos())[0]
        self.assertFalse(p.stored)                                                 # yozuv bor, rasm hali Telegram'da
        self.assertEqual(((await self.get()).photo_report, (await self.get()).photo_count), ("DONE", 1))
        self.assertIn("qabul qilindi", sent_to(1001)[-1]["text"])
        async with self.tenancy.control_session() as cs:
            row = await cs.get(type(p), p.id)
            self.assertIsNone(await photos.photo_bytes(cs, row, "thumb"))          # hali ham olinmaydi — None, xato emas
        PhotoTelegram.fail_download = False
        async with self.tenancy.control_session() as cs:
            row = await cs.get(type(p), p.id)
            data = await photos.photo_bytes(cs, row, "thumb")                      # ko'rsatishda olib kelinadi va saqlanadi
        self.assertEqual(data[8:12], b"WEBP")
        self.assertTrue((await self.photos())[0].stored)

    async def test_required_mode_reminders_and_off(self):
        from apps.telegram_courier import ui

        await self.boot((self.c1, 1001))
        await self.set_mode("REQUIRED")
        await self.ready()
        b = await self.new_order()
        c = await self.new_order()
        await self.deliver(1001, self.oid, "r")
        self.assertIn("majburiy", sent_to(1001)[-1]["text"])
        # Fotohisobotsiz yangi buyurtma olinmaydi
        await self.update(self.cb(1001, f"take:{b}", "t2"))
        self.assertIn("Avval fotohisobot yuboring", answer("t2")["text"])
        self.assertTrue(answer("t2")["show_alert"])
        self.assertEqual((await self.get(b)).status, "READY")
        # Eslatmalar: «Mening buyurtmalarim» (tugma bilan; oxirgi xabar avvalgidek) va «Hisobim»
        await self.update(self.msg(1001, ui.BTN_MY))
        mine = sent_to(1001)
        self.assertIn("Fotohisobot kutilmoqda", mine[-2]["text"])
        self.assertEqual(buttons(mine[-2]["reply_markup"]), [f"ph:{self.oid}"])
        self.assertEqual(mine[-1]["text"], ui.NO_MINE)
        await self.update(self.msg(1001, ui.BTN_TODAY))
        self.assertIn("Fotohisobot kutilmoqda: <b>1 ta</b>", sent_to(1001)[-1]["text"])
        # «Tugatdim» rasm yubormasdan — rad
        await self.update(self.cb(1001, f"phd:{self.oid}", "n1"))
        self.assertTrue(answer("n1")["show_alert"])
        # Rasm yuborildi → endi oladi
        await self.update(photo_msg(1001, "q1"))
        await self.update(self.cb(1001, f"take:{b}", "t3"))
        self.assertEqual((await self.get(b)).status, "COURIER")
        await self.update(self.msg(1001, ui.BTN_TODAY))
        self.assertNotIn("Fotohisobot kutilmoqda", sent_to(1001)[-1]["text"])

        # ON rejimi: ikkita kutilayotgan — nishon yo'q bo'lsa tanlash so'raladi
        await self.set_mode("ON")
        await self.update(self.cb(1001, f"done:{b}", "d2"))
        await self.update(self.cb(1001, f"take:{c}", "t4"))                        # ON — to'smaydi
        await self.update(self.cb(1001, f"done:{c}", "d3"))
        async with self.tenancy.control_session() as cs:                           # nishon muddati o'tgan deb olamiz
            from apps.telegram_courier.control_models import TelegramCourierLink
            l = (await cs.execute(select(TelegramCourierLink).where(TelegramCourierLink.chat_id == 1001))).scalar_one()
            l.photo_order_id = l.photo_order_at = None
            await cs.commit()
        await self.update(photo_msg(1001, "q2"))
        ask = sent_to(1001)[-1]
        self.assertIn("qaysi buyurtma uchun", ask["text"])
        self.assertEqual(buttons(ask["reply_markup"]), [f"ph:{b}", f"ph:{c}"])
        self.assertEqual(await self.photos(b), [])
        await self.update(self.cb(1001, f"ph:{c}", "p1"))
        await self.update(photo_msg(1001, "q2"))
        self.assertEqual([x.tg_unique_id for x in await self.photos(c)], ["q2"])
        # Bitta kutilayotgan qolganda — o'zi topiladi
        async with self.tenancy.control_session() as cs:
            l = (await cs.execute(select(TelegramCourierLink).where(TelegramCourierLink.chat_id == 1001))).scalar_one()
            l.photo_order_id = l.photo_order_at = None
            await cs.commit()
        await self.update(photo_msg(1001, "q3"))
        self.assertEqual([x.tg_unique_id for x in await self.photos(b)], ["q3"])

        # OFF: so'ralmaydi, buyurtma belgilanmaydi
        await self.set_mode("OFF")
        d = await self.new_order()
        before = len(sent_to(1001))
        await self.deliver(1001, d, "o")
        self.assertIsNone((await self.get(d)).photo_report)
        self.assertEqual(len(sent_to(1001)), before)                               # qo'shimcha so'rov xabari yo'q
        self.assertEqual(buttons(edits_for(1001)[-1]["reply_markup"]), [])
        self.assertNotIn("fotohisobot", answer("od")["text"])

    # ---------- xodimlar ko'rishi ----------
    async def test_staff_api_and_admin_scope(self):
        from apps.customer.order_routes import delivery_photo, delivery_reports, desk_order_detail
        from apps.retail_admin import di
        from apps.retail_admin.delivery_report_pages import delivery_report_photo, delivery_reports_page
        from apps.retail_admin.routes import customer_order_detail_page
        from apps.retail_admin.telegram_pages import telegram_page, telegram_photo_mode
        from apps.telegram_courier import photos
        from apps.user.models import User, UserType

        await self.boot((self.c1, 1001), (self.c3, 1003))
        await self.ready()
        other = await self.new_order(branch_id=self.b2)                             # Chilonzor — Olim yetkazadi
        await self.deliver(1001, self.oid, "a")
        await self.update(photo_msg(1001, "s1", "Mijoz qo'lida"))
        await self.update(photo_msg(1001, "s2"))
        await self.deliver(1003, other, "b")                                        # fotohisobot kutilmoqda
        pid = (await self.photos())[0].id

        def staff(role, branch=None):
            return SimpleNamespace(id=900, user_type=role, branch_id=branch, company_id=self.tid, username="x")

        async def api_list(user, **kw):
            async with self.tenancy.tenant_session(self.tid), self.tenancy.control_session() as cs:
                return await delivery_reports(control=cs, user=user, **{"status": "ALL", "date_from": None, "date_to": None,
                                                                        "branch_id": None, "courier_user_id": None, "limit": 30, "before_id": None, **kw})

        # Menejer (filialsiz) — kompaniyadagi hammasi
        res = await api_list(staff(UserType.MANAGER))
        self.assertEqual([o["id"] for o in res["orders"]], [other, self.oid])
        self.assertEqual(res["summary"], {"delivered": 2, "with_report": 1, "pending": 1, "photos": 2})
        mine = res["orders"][1]
        self.assertEqual((mine["courier_name"], mine["delivery_report"]["status"], mine["delivery_report"]["count"]), ("Bekzod", "DONE", 2))
        self.assertEqual(mine["delivery_report"]["photos"][0]["thumb_url"], f"/api/v1/orders/delivery-photos/{pid}?size=thumb")
        self.assertEqual(mine["delivery_report"]["photos"][0]["caption"], "Mijoz qo'lida")
        self.assertEqual(res["orders"][0]["delivery_report"], {"status": "PENDING", "count": 0, "reported_at": None, "photos": []})
        # Omborchi (Yunusobod) va supervisor (Chilonzor) — faqat o'z filiali
        self.assertEqual([o["id"] for o in (await api_list(staff(UserType.WAREHOUSE, self.b1)))["orders"]], [self.oid])
        sup_b2 = await api_list(staff(UserType.SUPERVISOR, self.b2))
        self.assertEqual(([o["id"] for o in sup_b2["orders"]], sup_b2["summary"]["photos"]), ([other], 0))
        # Filtrlar
        self.assertEqual([o["id"] for o in (await api_list(staff(UserType.MANAGER), status="PENDING"))["orders"]], [other])
        self.assertEqual([o["id"] for o in (await api_list(staff(UserType.MANAGER), courier_user_id=self.c1.id))["orders"]], [self.oid])
        self.assertEqual((await api_list(staff(UserType.MANAGER), date_to="2020-01-01"))["orders"], [])
        # Kuryer / oddiy foydalanuvchi — ruxsat yo'q
        for role in (UserType.DELIVERER, UserType.USER):
            with self.assertRaises(HTTPException) as ctx:
                await api_list(staff(role))
            self.assertEqual(ctx.exception.status_code, 403)

        async def api_photo(user, tid=None):
            async with self.tenancy.tenant_session(tid or self.tid), self.tenancy.control_session() as cs:
                return await delivery_photo(pid, size="thumb", control=cs, user=user)

        img = await api_photo(staff(UserType.WAREHOUSE, self.b1))
        self.assertEqual((img.media_type, img.body[8:12]), ("image/webp", b"WEBP"))
        with self.assertRaises(HTTPException) as ctx:                               # boshqa filial xodimi
            await api_photo(staff(UserType.SUPERVISOR, self.b2))
        self.assertEqual(ctx.exception.status_code, 404)
        async with self.tenancy.control_session() as cs:                           # boshqa kompaniya
            with self.assertRaises(HTTPException):
                await photos.photo_in_scope(cs, pid, staff(UserType.ADMIN), self.tid + 999)
        # Kassa «Buyurtmalar» tafsiloti — rasmlar bilan
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as cs:
            det = await desk_order_detail(self.oid, session=s, control=cs, user=staff(UserType.CASHIER, self.b1))
        self.assertEqual((det["delivery_report"]["status"], len(det["delivery_report"]["photos"])), ("DONE", 2))

        # ----- admin panel -----
        def admin(role, branch=None):
            return User(username=f"u{role.value}", email="u@c.uz", password="x", user_type=role, company_id=self.tid, branch_id=branch)

        self.assertEqual({r for r, a in di.ROLE_ACCESS.items() if "delivery-reports" in a},
                         {"SUPERADMIN", "ADMIN", "MANAGER", "CEO", "SUPERVISOR", "FINANCIST", "CASHIER", "WAREHOUSE"})
        di._current_section.set("delivery-reports")

        async def page(user, query=""):
            r = req("/retail-admin/delivery-reports")
            r.scope["query_string"] = query.encode()
            async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as cs:
                return (await delivery_reports_page(r, session=s, control=cs, user=user)).body.decode()

        html = await page(self.adm)
        for needle in ("Fotohisobotlar", f"Buyurtma #{self.oid}", f"Buyurtma #{other}", "2 ta rasm", "kutilmoqda", "Bekzod", "Olim",
                       f"/retail-admin/delivery-reports/photos/{pid}?size=thumb", "Yunusobod", "Chilonzor", "Kompaniyaning barcha filiallari"):
            self.assertIn(needle, html)
        html = await page(admin(UserType.WAREHOUSE, self.b1))
        self.assertIn(f"Buyurtma #{self.oid}", html)
        self.assertNotIn(f"Buyurtma #{other}", html)                                # boshqa filial ko'rinmaydi
        self.assertIn("Filial: <b>Yunusobod</b>", html)
        html = await page(admin(UserType.SUPERVISOR, self.b2), "status=DONE&all=1")
        self.assertIn("Yetkazilgan buyurtma topilmadi", html)
        self.assertNotIn(f"Buyurtma #{self.oid}", html)
        self.assertIn(f"Buyurtma #{other}", await page(self.adm, "status=PENDING&all=1"))
        self.assertIn(f"Buyurtma #{self.oid}", await page(self.adm, f"q=%23{self.oid}&all=1"))

        async with self.tenancy.tenant_session(self.tid), self.tenancy.control_session() as cs:
            r = await delivery_report_photo(pid, size="large", control=cs, user=admin(UserType.WAREHOUSE, self.b1))
            self.assertEqual((r.status_code, r.media_type, r.body[8:12]), (200, "image/webp", b"WEBP"))
            with self.assertRaises(HTTPException):
                await delivery_report_photo(pid, size="large", control=cs, user=admin(UserType.SUPERVISOR, self.b2))

        # Buyurtma kartasi va Telegram sahifasi
        di._current_section.set("customer-orders")
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as cs:
            html = (await customer_order_detail_page(self.oid, req(f"/retail-admin/customer-orders/{self.oid}"), session=s, control=cs, user=self.adm)).body.decode()
        for needle in ("Yetkazish fotohisoboti", "2 ta rasm", f"/retail-admin/delivery-reports/photos/{pid}?size=thumb", "Mijoz qo&#39;lida"):
            self.assertIn(needle, html)
        di._current_section.set("telegram")
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as cs:
            html = (await telegram_page(req("/retail-admin/telegram"), session=s, control=cs, user=self.adm)).body.decode()
            for needle in ("📸 Fotohisobot", 'name="mode" value="ON" checked', "1 ta rasm kutilmoqda", "📷 2", "/retail-admin/telegram/photo-mode"):
                self.assertIn(needle, html)
            resp = await telegram_photo_mode(mode="REQUIRED", control=cs, user=self.adm)
            self.assertIn("majburiy", resp.headers["location"])
            resp = await telegram_photo_mode(mode="BAD", control=cs, user=self.adm)
            self.assertIn("err=", resp.headers["location"])
        async with self.tenancy.control_session() as cs:
            self.assertEqual(await photos.mode_of(cs, self.tid), "REQUIRED")
            self.assertEqual(await photos.mode_of(cs, self.tid + 999), "OFF")       # boti yo'q kompaniya


# Ota-klass testlari bu yerda qayta ishlamasin (ular o'z faylida ishlaydi)
for _name in dir(TC.TelegramCourierTests):
    if _name.startswith("test_") and _name not in DeliveryPhotoTests.__dict__:
        setattr(DeliveryPhotoTests, _name, None)


if __name__ == "__main__":
    unittest.main()
