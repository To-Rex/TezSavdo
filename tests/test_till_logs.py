"""Kassa xatolari serverda: `POST /devices/logs` va «Kassa xatolari» sahifasi (real PostgreSQL).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest tests.test_till_logs -v

Qo'riqlanadigan qoidalar: yozuv mazmuni uchun rad javobi yo'q (yaroqsiz / uzun yozuv so'rovni yiqitmaydi va kaliti qaytadi —
kassa uni abadiy qayta yubormasin); kalit bo'yicha idempotent; parol / token niqoblanadi; bitta qurilmaga sutkalik chegara;
sahifa faqat SUPERADMIN ga.
"""
import os
import unittest
from datetime import datetime, timedelta

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


class TillLogUnitTests(unittest.TestCase):
    def test_bad_entries_are_dropped_but_acknowledged(self):
        from apps.device import logs as L

        long_key = "k" * 300
        rows, keys = L._rows([
            {"key": "d:1", "at": "2026-12-07T10:00:00", "kind": "Scanner!", "message": "skan tashlab yuborildi", "stack": None},
            {"key": "d:1", "message": "takror kalit"},                       # bir so'rovda ikki marta — bittasi
            {"key": "d:2", "kind": "dart", "message": "   "},                # bo'sh matn — saqlanmaydi, kaliti qaytadi
            {"key": long_key, "message": "kalit juda uzun"},                 # saqlanmaydi, kaliti qaytadi
            {"message": "kalitsiz"}, "satr", None, 42,                       # tashlab ketiladi
            {"key": "d:3", "at": "bugun", "message": "x" * 9000, "stack": "s" * 20000},
        ])
        self.assertEqual(keys, ["d:1", "d:2", long_key, "d:3"])
        self.assertEqual([(r["key"], r["kind"]) for r in rows], [("d:1", "scanner"), ("d:3", "other")])
        self.assertEqual(rows[0]["at"], datetime(2026, 12, 7, 10, 0))
        self.assertLess(abs((rows[1]["at"] - datetime.now()).total_seconds()), 5)       # o'qilmagan vaqt — server soati
        self.assertLess(len(rows[1]["message"]), L.MAX_MESSAGE + 60)
        self.assertLess(len(rows[1]["stack"]), L.MAX_STACK + 60)
        self.assertIn("qisqartirildi", rows[1]["message"])
        self.assertEqual(len(L._rows([{"key": f"d:{i}", "message": "m"} for i in range(500)])[0]), L.MAX_BATCH)

    def test_secrets_are_masked(self):
        from apps.device import logs as L

        text = L.mask('DioException: Authorization: Bearer eyJhbGciOi.abc-DEF_123 {"password": "qwerty12", "x": 1} token=abc123')
        for secret in ("eyJhbGciOi", "qwerty12", "abc123"):
            self.assertNotIn(secret, text)
        self.assertIn("Bearer ••••", text)
        self.assertEqual(L.mask("oddiy xato matni"), "oddiy xato matni")
        self.assertIsNone(L.mask(None))

    def test_schema_never_rejects_the_shape(self):
        from apps.device.schemas import TillLogsIn

        data = TillLogsIn.model_validate({"device_uuid": 123, "device_name": None, "entries": "yo'q", "boshqa": 1})
        self.assertEqual((data.device_uuid, data.entries), ("123", []))
        self.assertEqual(TillLogsIn.model_validate({}).device_uuid, "")


if TEST_POSTGRES_URL:
    from tests import test_customer_payments_page as M   # klass nomi modulga olinmaydi — ota testlar bu yerda qayta yurmasin

    req = M.req

    class TillLogsTests(M.CustomerPaymentsPageTests):
        for _name in [n for n in dir(M.CustomerPaymentsPageTests) if n.startswith("test_")]:
            vars()[_name] = None
        del _name

        async def asyncSetUp(self):
            await super().asyncSetUp()
            from apps.device import logs as L
            from apps.user.models import User, UserType

            self.root = User(id=900, username="root", email="r@c.uz", password="x", user_type=UserType.SUPERADMIN)
            self.at = datetime.now().replace(microsecond=0) - timedelta(minutes=1)
            self._cap, self._tenant_cap = L.DAILY_CAP, L.TENANT_DAILY_CAP
            self.addCleanup(lambda: (setattr(L, "DAILY_CAP", self._cap), setattr(L, "TENANT_DAILY_CAP", self._tenant_cap)))

        def entry(self, n, **kw):
            return {"key": f"dev-1:{n}", "at": self.at.isoformat(), "kind": "dart", "message": f"xato {n}", **kw}

        async def send(self, entries, device="dev-1", user=None, **kw):
            from apps.device.routes import device_logs
            from apps.device.schemas import TillLogsIn
            async with self.tenancy.tenant_session(self.tid) as s:
                return await device_logs(TillLogsIn(device_uuid=device, app_version="1.6.9", platform="windows",
                                                    entries=entries, **kw), session=s, current_user=user or self.api_user())

        async def rows(self):
            from sqlalchemy import select
            from apps.device.control_models import TillLog
            async with self.tenancy.control_session() as c:
                return (await c.execute(select(TillLog).order_by(TillLog.id))).scalars().all()

        async def page(self, query="", user=None):
            from apps.retail_admin import di
            from apps.retail_admin.till_log_pages import till_logs_page
            di._current_section.set("api-logs")
            return await till_logs_page(req("/retail-admin/till-logs", query), user=user or self.root)

        async def test_entries_are_stored_once_with_who_and_where(self):
            out = await self.send([
                self.entry(1, kind="scanner", message="skan tashlab yuborildi: qaytarish oynasi skanerni bo'shatmagan"),
                self.entry(2, stack="#0 main (package:app/main.dart:10)", message='Xato {"password": "sir123"}'),
                self.entry(3, message=""),
            ], device_name="KASSA-1")
            self.assertEqual((out.saved, out.keys), (3, ["dev-1:1", "dev-1:2", "dev-1:3"]))
            rows = await self.rows()
            self.assertEqual([(r.key, r.kind) for r in rows], [("dev-1:1", "scanner"), ("dev-1:2", "dart")])
            first = rows[0]
            self.assertEqual((first.tenant_id, first.company_id, first.device_uuid, first.device_name, first.username,
                              first.branch_id, first.app_version, first.platform, first.at),
                             (self.tid, self.tid, "dev-1", "KASSA-1", "kassir1", self.branch_id, "1.6.9", "windows", self.at))
            self.assertNotIn("sir123", rows[1].message)
            self.assertEqual(rows[1].stack, "#0 main (package:app/main.dart:10)")

            again = await self.send([self.entry(1, message="boshqa matn"), self.entry(4)])     # qayta kelgan kalit — yozilmaydi
            self.assertEqual(again.keys, ["dev-1:1", "dev-1:4"])
            rows = await self.rows()
            self.assertEqual([r.key for r in rows], ["dev-1:1", "dev-1:2", "dev-1:4"])
            self.assertIn("qaytarish oynasi", rows[0].message)

        async def test_empty_and_odd_requests_do_not_fail(self):
            self.assertEqual((await self.send([])).saved, 0)
            self.assertEqual((await self.send([self.entry(1)], device="")).keys, ["dev-1:1"])     # qurilmasiz — saqlanmaydi
            self.assertEqual((await self.send(["x", 1, None, {"message": "kalitsiz"}])).keys, [])
            self.assertEqual(await self.rows(), [])

        async def test_one_till_cannot_flood_the_table(self):
            from apps.device import logs as L

            L.DAILY_CAP = 3
            out = await self.send([self.entry(i) for i in range(5)])
            self.assertEqual(len(out.keys), 5)                                   # hammasi «qabul qilindi» — kassa qayta yubormaydi
            self.assertEqual(len(await self.rows()), 3)
            await self.send([self.entry(9)])
            self.assertEqual(len(await self.rows()), 3)
            await self.send([self.entry(1, key="dev-2:1")], device="dev-2")      # boshqa kassaning o'z chegarasi
            self.assertEqual(len(await self.rows()), 4)
            L.TENANT_DAILY_CAP = 5                                               # kompaniya chegarasi: qurilma raqamini almashtirish yordam bermaydi
            await self.send([self.entry(i, key=f"dev-3:{i}") for i in range(3)], device="dev-3")
            self.assertEqual(len(await self.rows()), 5)
            await self.send([self.entry(1, key="dev-4:1")], device="dev-4")
            self.assertEqual(len(await self.rows()), 5)

        async def test_old_entries_are_purged(self):
            from sqlalchemy import update
            from apps.device import logs as L
            from apps.device.control_models import TillLog

            await self.send([self.entry(1), self.entry(2)])
            async with self.tenancy.control_session() as c:
                await c.execute(update(TillLog).where(TillLog.key == "dev-1:1")
                                .values(created_at=datetime.now() - timedelta(days=L.KEEP_DAYS + 1)))
                await c.commit()
            L._last_purge[0] = 0.0
            await self.send([self.entry(3)])
            self.assertEqual([r.key for r in await self.rows()], ["dev-1:2", "dev-1:3"])

        async def test_page_is_for_the_superadmin_only_and_filters_work(self):
            await self.send([self.entry(1, kind="scanner", message="skan tashlab yuborildi"),
                             self.entry(2, kind="dart", message="Null check operator", stack="#0 a\n#1 b"),
                             self.entry(3, kind="start", message="v1.6.9 windows")], device_name="KASSA-1")
            await self.send([self.entry(7, kind="dart", message="ikkinchi kassa")], device="dev-2", device_name="KASSA-2")

            denied = await self.page(user=self.adm)
            self.assertEqual(denied.status_code, 303)
            self.assertNotIn("till-logs", denied.headers["location"])

            html = (await self.page()).body.decode()
            for text in ("Kassa xatolari", "KASSA-1", "KASSA-2", "skan tashlab yuborildi", "Null check operator", "#0 a", "kassir1",
                         "4 ta yozuv", "Skaner", "Dastur xatosi"):
                self.assertIn(text, html, text)
            only = (await self.page("kind=scanner")).body.decode()
            self.assertIn("skan tashlab yuborildi", only)
            self.assertNotIn("Null check operator", only)
            self.assertIn("1 ta yozuv", only)
            self.assertIn("3 ta yozuv", (await self.page("kind=problems")).body.decode())         # «ishga tushdi» muammo emas
            till = (await self.page("device=dev-2")).body.decode()
            self.assertIn("ikkinchi kassa", till)
            self.assertNotIn("Null check operator", till)
            self.assertIn("1 ta yozuv", (await self.page("q=null+check")).body.decode())
            self.assertIn("Yozuv yo‘q", (await self.page(f"tenant={self.tid + 99}")).body.decode())
            self.assertIn("Yozuv yo‘q", (await self.page("date_to=2020-01-01&date_from=2020-01-01")).body.decode())
