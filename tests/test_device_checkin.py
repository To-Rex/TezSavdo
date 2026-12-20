"""Kassa o'zini bildirishi: `POST /api/v1/devices/checkin` → «Qurilmalar» va «Ish sessiyalari» (real PostgreSQL).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_device_checkin.py' -v

Bu ikki sahifa bo'sh edi: yozuvlarni faqat eski ilova manzillari yaratardi, kassa ularni chaqirmasdi. Endi kassa
tizimga kirganda / ishga tushganda (`start=true`) va ishlab turganda (`start=false`, har 5 daqiqada) o'zini
bildiradi: qurilma `device_uuid` bo'yicha bitta yozuv (yaratiladi, keyin yangilanadi — nom, platforma, versiya,
egasi, `last_seen`); `start=true` — ish sessiyasi, bir necha daqiqa ichidagi takror yozilmaydi. Har qanday rol
chaqira oladi; admin belgisi (`is_active`) saqlanadi; shu bazada yo'q xodim (markaziy SUPERADMIN) — qurilma egasiz,
sessiyasiz. Eski manzillar (`POST /devices/`, `POST /working-sessions/create`) o'zgarmagan. Admin sahifalarida
yozuvlar ko'rinadi: sessiya vaqti server vaqtida, yaqinda ko'ringan qurilmada «onlayn».
"""
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from pydantic import ValidationError
from sqlalchemy import func, select

from tests import test_customer_payments_page as M
from tests import xlsx_util


class DeviceCheckInTests(M.CustomerPaymentsPageTests):
    def cashier(self):
        from apps.user.models import UserType
        return SimpleNamespace(id=self.kassir.id, company_id=self.tid, user_type=UserType.CASHIER, username="kassir1")

    async def checkin(self, user=None, **body):
        from apps.device.routes import device_checkin
        from apps.device.schemas import DeviceCheckIn
        body.setdefault("device_uuid", "17623456789011234")
        async with self.tenancy.tenant_session(self.tid) as s:
            return await device_checkin(DeviceCheckIn(**body), session=s, current_user=user or self.cashier())

    async def rows(self):
        from apps.device.models import Device
        from apps.working_session_tracking.models import WorkingSession
        async with self.tenancy.tenant_session(self.tid) as s:
            devices = (await s.execute(select(Device).order_by(Device.id))).scalars().all()
            sessions = (await s.execute(select(WorkingSession).order_by(WorkingSession.id))).scalars().all()
        return devices, sessions

    async def test_sign_in_registers_device_and_session(self):
        before = datetime.now()
        res = await self.checkin(name="KASSA-1", platform="windows", os_version="Windows 10 Pro 10.0 (Build 19045)",
                                 app_version="1.6.3", app="mxsale", start=True)
        self.assertTrue(res.created)
        self.assertIsNotNone(res.session_id)
        devices, sessions = await self.rows()
        self.assertEqual(len(devices), 1)
        d = devices[0]
        self.assertEqual((d.id, d.name, d.device_uuid, d.platform, d.os_version, d.app_version, d.is_active, d.user_id),
                         (res.device_id, "KASSA-1", "17623456789011234", "windows", "Windows 10 Pro 10.0 (Build 19045)", "1.6.3",
                          True, self.kassir.id))
        self.assertGreaterEqual(d.last_seen, before - timedelta(seconds=1))
        self.assertEqual(len(sessions), 1)
        ws = sessions[0]
        self.assertEqual((ws.id, ws.user_id, ws.device_name, ws.app, ws.is_testing), (res.session_id, self.kassir.id, "KASSA-1", "mxsale", False))
        self.assertLess(abs((ws.session - datetime.now(timezone.utc)).total_seconds()), 30)       # vaqt zonasi bilan, hozir

        # «Hali shu yerdaman» — faqat last_seen; sessiya qo'shilmaydi, yangi qurilma ham
        res2 = await self.checkin(name="KASSA-1", platform="windows", app_version="1.6.4")
        self.assertEqual((res2.created, res2.session_id, res2.device_id), (False, None, res.device_id))
        devices, sessions = await self.rows()
        self.assertEqual((len(devices), len(sessions), devices[0].app_version), (1, 1, "1.6.4"))
        self.assertEqual(devices[0].os_version, "Windows 10 Pro 10.0 (Build 19045)")               # yuborilmagan maydon saqlanadi
        self.assertGreaterEqual(devices[0].last_seen, d.last_seen)

        # Darhol takror «start» (qayta urinish) — ikkinchi sessiya yozilmaydi
        res3 = await self.checkin(name="KASSA-1", start=True)
        self.assertIsNone(res3.session_id)
        self.assertEqual(len((await self.rows())[1]), 1)

    async def test_new_session_later_other_user_and_admin_flag(self):
        from apps.device import service
        from apps.device.models import Device
        from apps.user.models import UserType
        await self.checkin(name="KASSA-1", start=True)
        # Vaqt o'tgach yana kirish — yangi sessiya (takror oynasidan tashqarida)
        async with self.tenancy.tenant_session(self.tid) as s:
            _, created, working = await service.check_in(s, self.cashier(), device_uuid="17623456789011234", name="KASSA-1", start=True,
                                                        now=datetime.now() + service.SESSION_DEDUPE + timedelta(seconds=30))
            self.assertFalse(created)
            self.assertIsNotNone(working)
            await s.commit()
        # Admin qurilmani o'chirib qo'ygan — check-in belgiga tegmaydi
        async with self.tenancy.tenant_session(self.tid) as s:
            dev = (await s.execute(select(Device))).scalar_one()
            dev.is_active = False
            await s.commit()
        # Boshqa xodim shu kassaga o'tirdi: qurilma o'sha, egasi almashadi, unga alohida sessiya
        admin = SimpleNamespace(id=self.adm.id, company_id=self.tid, user_type=UserType.ADMIN, username="admin")
        res = await self.checkin(user=admin, name="KASSA-1", start=True, is_testing=True)
        self.assertFalse(res.created)
        devices, sessions = await self.rows()
        self.assertEqual((len(devices), devices[0].user_id, devices[0].is_active), (1, self.adm.id, False))
        self.assertEqual([(w.user_id, w.is_testing) for w in sessions], [(self.kassir.id, False), (self.kassir.id, False), (self.adm.id, True)])
        # Boshqa qurilma — alohida yozuv; nom berilmasa «Kassa <oxirgi 4 belgi>»
        res = await self.checkin(device_uuid="99998888777766665555", platform="android", model="Samsung SM-A525F", start=True)
        self.assertTrue(res.created)
        devices, sessions = await self.rows()
        self.assertEqual([(d.name, d.platform, d.model) for d in devices], [("KASSA-1", None, None), ("Kassa 5555", "android", "Samsung SM-A525F")])
        self.assertEqual(sessions[-1].device_name, "Kassa 5555")

    async def test_unknown_user_long_values_and_validation(self):
        from apps.device.schemas import DeviceCheckIn
        from apps.user.models import UserType
        # Shu bazada yo'q xodim (markaziy SUPERADMIN): qurilma egasiz yoziladi, sessiya yozilmaydi — xato emas
        root = SimpleNamespace(id=987654, company_id=None, user_type=UserType.SUPERADMIN, username="root")
        res = await self.checkin(user=root, name="X" * 300, os_version="O" * 200, model="  ", start=True)
        self.assertEqual((res.created, res.session_id), (True, None))
        devices, sessions = await self.rows()
        self.assertEqual((devices[0].user_id, len(devices[0].name), len(devices[0].os_version), devices[0].model, len(sessions)),
                         (None, 100, 50, None, 0))
        with self.assertRaises(ValidationError):
            DeviceCheckIn(device_uuid="   ")
        with self.assertRaises(ValidationError):
            DeviceCheckIn(device_uuid="x" * 300)
        self.assertEqual(DeviceCheckIn(device_uuid=" abc ").device_uuid, "abc")

    async def test_old_endpoints_unchanged(self):
        from fastapi import HTTPException
        from apps.device.routes import create_device
        from apps.device.schemas import DeviceCreate
        from apps.user.models import UserType
        from apps.working_session_tracking.routes import create_working_session
        from apps.working_session_tracking.schemas import WorkingSessionCreate
        admin = SimpleNamespace(id=self.adm.id, company_id=self.tid, user_type=UserType.ADMIN, username="admin")
        async with self.tenancy.tenant_session(self.tid) as s:
            dev = await create_device(DeviceCreate(name="Qo'lda", device_uuid="manual-1"), session=s, current_user=admin)
            self.assertEqual(dev.name, "Qo'lda")
            with self.assertRaises(HTTPException) as ctx:                       # kassir avvalgidek qo'lda yarata olmaydi
                await create_device(DeviceCreate(name="K", device_uuid="manual-2"), session=s, current_user=self.cashier())
            self.assertEqual(ctx.exception.status_code, 403)
            ws = await create_working_session(WorkingSessionCreate(session=datetime.now(timezone.utc), device_name="Eski ilova", app="mx-manager"),
                                              session=s, current_user=self.cashier())
            self.assertEqual((ws.device_name, ws.app), ("Eski ilova", "mx-manager"))
        # Qo'lda yaratilgan qurilma keyin o'zini bildirsa — o'sha yozuv yangilanadi
        res = await self.checkin(device_uuid="manual-1", platform="windows")
        self.assertEqual((res.created, res.device_id), (False, dev.id))
        self.assertEqual((await self.rows())[0][0].name, "Qo'lda")                 # nom yuborilmadi — avvalgisi qoldi

    async def test_admin_pages_show_them(self):
        from apps.device.models import Device
        from apps.retail_admin import di
        from apps.retail_admin.routes import devices_page, sessions_page
        from apps.working_session_tracking.models import WorkingSession
        await self.checkin(name="KASSA-1", platform="windows", os_version="Windows 10", app_version="1.6.3", start=True)
        await self.checkin(device_uuid="old-device", name="Eski planshet", platform="android")
        async with self.tenancy.tenant_session(self.tid) as s:
            old = (await s.execute(select(Device).where(Device.device_uuid == "old-device"))).scalar_one()
            old.last_seen = datetime.now() - timedelta(hours=3)
            await s.commit()
            local_hm = (await s.execute(select(WorkingSession))).scalar_one().session.astimezone().strftime("%d.%m.%Y %H:%M")

        async def page(fn, name, query=""):
            di._current_section.set(name)
            async with self.tenancy.tenant_session(self.tid) as s:
                resp = await fn(M.req(f"/retail-admin/{name}", query), session=s, user=self.adm)
                return xlsx_util.text(resp) if query.startswith("format=xlsx") else resp.body.decode()

        html = await page(devices_page, "devices")
        for needle in ("KASSA-1", "17623456789011234", "windows", "Windows 10", "1.6.3", "kassir1", "Eski planshet", "2 ta qurilma"):
            self.assertIn(needle, html)
        self.assertEqual(html.count(">onlayn</span>"), 1)                         # faqat hozir ishlab turgani
        self.assertNotIn("Qurilma yo'q", html)
        self.assertIn("KASSA-1", await page(devices_page, "devices", "platform=windows"))
        self.assertNotIn("Eski planshet", await page(devices_page, "devices", "platform=windows"))
        self.assertIn("KASSA-1", await page(devices_page, "devices", "format=xlsx"))

        html = await page(sessions_page, "sessions")
        for needle in ("kassir1", "KASSA-1", ">mxsale<", "1 ta sessiya", local_hm, ">faol<"):
            self.assertIn(needle, html)
        self.assertNotIn("Sessiya yo'q", html)
        self.assertIn(local_hm[6:10] + "-" + local_hm[3:5] + "-" + local_hm[0:2] + " " + local_hm[11:], await page(sessions_page, "sessions", "format=xlsx"))
        self.assertIn("Sessiya yo'q", await page(sessions_page, "sessions", "app=boshqa"))
        # Boshqa kompaniya admini bu yozuvlarni ko'rmaydi
        from apps.user.models import UserType
        other = SimpleNamespace(id=5, company_id=self.tid + 777, user_type=UserType.ADMIN, username="x", branch_id=None, admin_sections=None)
        di._current_section.set("devices")
        async with self.tenancy.tenant_session(self.tid) as s:
            self.assertNotIn("KASSA-1", (await devices_page(M.req("/retail-admin/devices"), session=s, user=other)).body.decode())
            total = (await s.execute(select(func.count()).select_from(Device))).scalar()
        self.assertEqual(total, 2)


for _name in [n for n in dir(M.CustomerPaymentsPageTests) if n.startswith("test_")]:
    setattr(DeviceCheckInTests, _name, None)


if __name__ == "__main__":
    unittest.main()
