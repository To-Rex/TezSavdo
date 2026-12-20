"""Retail admin — oshxona v2 sahifalari: bo'limlar, kun, bronlar/qavatlar, davomat, chop, buyurtma (real PostgreSQL).

Sahifalar bevosita chaqiriladi (Starlette Request sun'iy scope bilan); POST'lar v2 API funksiyalari orqali o'tadi.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:5432/postgres \
        uv run python -m unittest discover -s tests -p 'test_kitchen_v2_admin.py' -v
"""
import os
import unittest
import uuid
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from starlette.requests import Request

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


def req(path: str, query: str = "") -> Request:
    scope = {"type": "http", "http_version": "1.1", "method": "GET", "scheme": "http", "server": ("test", 80), "client": ("127.0.0.1", 0),
             "root_path": "", "path": path, "raw_path": path.encode(), "query_string": query.encode(), "headers": [(b"host", b"test")]}
    return Request(scope)


def redirected(resp) -> tuple[str, dict]:
    """RedirectResponse → (yo'l, query dict: msg/err)."""
    url = urlparse(resp.headers["location"])
    return url.path, {k: v[0] for k, v in parse_qs(url.query).items()}


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class KitchenV2AdminTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.url = make_url(TEST_POSTGRES_URL).set(drivername="postgresql+asyncpg")
        self.env = patch.dict(os.environ, {"CONTROL_DATABASE_URL": self.url.render_as_string(hide_password=False), "PYTHON_DOTENV_DISABLED": "1"})
        self.env.start()
        self.addCleanup(self.env.stop)
        from config import tenancy
        import apps  # noqa: F401
        import app  # noqa: F401 — admin routerlar va shablon filtrlari

        self.tenancy = tenancy
        self.admin = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.databases = []
        tenancy.rebind_control(await self.new_db("ctl"))
        await tenancy.ensure_control_schema()
        self.tid = (await tenancy.create_tenant("Kitchen V2 admin", db_url=await self.new_db("tenant"))).id
        from apps.branch.models import Branch
        from apps.product.models import Price, Product
        from apps.user.models import User, UserType

        async with tenancy.tenant_session(self.tid) as s:
            b = Branch(name="Chilonzor", company_id=self.tid, external_id="F-01")
            s.add(b)
            await s.flush()
            self.b1 = b.id
            self.adm = User(username="admin", email="a@k.uz", password="x", user_type=UserType.ADMIN, company_id=self.tid)
            self.manager = User(username="manager", email="m@k.uz", password="x", user_type=UserType.MANAGER, company_id=self.tid, branch_id=b.id)
            self.cook = User(username="cook", email="c@k.uz", password="x", first_name="Alisher", user_type=UserType.COOK, company_id=self.tid, branch_id=b.id)
            self.waiter = User(username="waiter", email="w@k.uz", password="x", first_name="Bobur", user_type=UserType.WAITER, company_id=self.tid, branch_id=b.id)
            self.cashier = User(username="cashier", email="k@k.uz", password="x", user_type=UserType.CASHIER, company_id=self.tid, branch_id=b.id)
            suv = Product(name="Suv", external_id="SUV")
            s.add_all([self.adm, self.manager, self.cook, self.waiter, self.cashier, suv])
            await s.flush()
            s.add(Price(product_id=suv.id, price=Decimal("5000"), company_id=self.tid, branch_id=None))
            await s.commit()
            self.suv = suv.id

    async def asyncTearDown(self):
        await self.tenancy.dispose_all()
        self.tenancy._tenant_cache.clear()
        self.tenancy._runtime_ensured.clear()
        async with self.admin.connect() as conn:
            for name in self.databases:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await self.admin.dispose()

    async def new_db(self, tag):
        name = f"test_kv2adm_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    async def page(self, fn, user, path, query="", *path_args):
        from apps.retail_admin import di
        di._current_section.set("kitchen")
        async with self.tenancy.tenant_session(self.tid) as s:
            resp = await fn(*path_args, req(path, query), session=s, user=user)
        self.assertEqual(resp.status_code, 200, path)
        return resp.body.decode()

    async def post(self, fn, user, *args, **form):
        from apps.retail_admin import di
        di._current_section.set("kitchen")
        async with self.tenancy.tenant_session(self.tid) as s:
            resp = await fn(*args, session=s, user=user, **form)
        self.assertEqual(resp.status_code, 303)
        return redirected(resp)

    async def test_admin_pages_and_actions(self):
        from apps.retail_admin.kitchen_pages import (hall_create, kitchen_order_cancel, kitchen_order_page, kitchen_orders_page, kitchen_page,
                                                     table_create)
        from apps.retail_admin.kitchen_v2_pages import (attendance_page, day_open, day_receipt, days_page, floor_create, floors_page, order_release,
                                                        print_page, print_pairing, print_routing, printer_create, product_setting_save,
                                                        reservation_create, reservations_page, station_create, station_members,
                                                        station_update, stations_page)
        from apps.kitchen.v2.routes_orders import open_order, send_items
        from apps.kitchen.v2.schemas import OrderItemsIn, OrderLineIn, OrderOpenIn
        from apps.kitchen.models import KitchenHall, KitchenOrder, KitchenTable
        from apps.kitchen.v2.models import KitchenEvent, KitchenFloor, KitchenStation

        A, M = self.adm, self.manager
        b = str(self.b1)

        # --- Qavat + xona + joy (v1 sahifa, v2 maydonlari) ---
        path, q = await self.post(floor_create, A, name="1-qavat", sort_order="1", branch=b)
        self.assertIn("qo'shildi", q["msg"])
        async with self.tenancy.tenant_session(self.tid) as s:
            floor = (await s.execute(select(KitchenFloor))).scalar_one()
        path, q = await self.post(hall_create, A, name="Zal", branch_id=b, note="", floor_id=str(floor.id))
        self.assertIn("msg", q)
        async with self.tenancy.tenant_session(self.tid) as s:
            hall = (await s.execute(select(KitchenHall))).scalar_one()
            self.assertEqual(hall.floor_id, floor.id)
        path, q = await self.post(table_create, A, hall_id=str(hall.id), name="So'ri 1", seats="6", count="1", place_type="SUPA")
        self.assertIn("msg", q)
        async with self.tenancy.tenant_session(self.tid) as s:
            table = (await s.execute(select(KitchenTable))).scalar_one()
            self.assertEqual(table.place_type, "SUPA")
            self.assertGreaterEqual(len((await s.execute(select(KitchenEvent).where(KitchenEvent.type == "layout.changed"))).scalars().all()), 3)   # v2 outbox
        html = await self.page(kitchen_page, A, "/retail-admin/kitchen", f"branch={b}")
        self.assertIn("1-qavat", html)                                                 # xona sarlavhasida qavat
        self.assertIn("so&#39;ri", html)                                               # joy turi (Jinja autoescape)
        html = await self.page(floors_page, A, "/retail-admin/kitchen/floors", f"branch={b}")
        self.assertIn("1-qavat", html)
        self.assertIn(">1<", html)                                                     # 1 xona biriktirilgan

        # --- Bo'limlar: egasi yaratadi, menejer rad; a'zolar; taom sozlamasi ---
        path, q = await self.post(station_create, M, name="Grill", branch=b)
        self.assertIn("PERMISSION_DENIED", q["err"])
        path, q = await self.post(station_create, A, name="Grill", branch=b)
        self.assertEqual(q["msg"], "Bo'lim «Grill» yaratildi")
        async with self.tenancy.tenant_session(self.tid) as s:
            st = (await s.execute(select(KitchenStation))).scalar_one()
        path, q = await self.post(station_update, A, st.id, name="Grill & Kabob", is_active="", expected_version="1", branch=b)
        self.assertEqual(q["msg"], "Saqlandi")
        path, q = await self.post(station_update, A, st.id, name="x", is_active="", expected_version="1", branch=b)
        self.assertIn("VERSION_CONFLICT", q["err"])

        class FormReq:
            async def form(self):
                from starlette.datastructures import FormData
                return FormData([("user_ids", str(self.cook_id))])
        fr = FormReq(); fr.cook_id = self.cook.id
        path, q = await self.post(station_members, M, st.id, fr, expected_version="1", branch=b)
        self.assertIn("1 oshpaz", q["msg"])
        path, q = await self.post(product_setting_save, M, self.suv, station_id=str(st.id), qty_step="1", availability_mode="FINITE", returnable_to_stock="1",
                                  expected_version="0", branch=b, q="Suv")
        self.assertEqual(q["msg"], "Taom sozlamasi saqlandi")
        html = await self.page(stations_page, M, "/retail-admin/kitchen/stations", f"branch={b}")
        self.assertIn("Grill &amp; Kabob", html)
        self.assertIn("Alisher", html)
        self.assertIn("Suv", html)

        # --- Oshxona kuni: ochish, kirim (admin = OWNER ruxsati), sahifa ---
        path, q = await self.post(day_open, M, business_date=date.today().isoformat(), branch=b)
        self.assertIn("ochildi", q["msg"])
        from apps.kitchen.v2.models import KitchenDay
        async with self.tenancy.tenant_session(self.tid) as s:
            day = (await s.execute(select(KitchenDay))).scalar_one()
        path, q = await self.post(day_receipt, M, day.id, product_id=str(self.suv), station_id="", quantity="10", reason="Ertalab", expected_version="0", branch=b)
        self.assertIn("PERMISSION_DENIED", q["err"])                                   # menejer kirim kirita olmaydi (API: days.receipts)
        path, q = await self.post(day_receipt, A, day.id, product_id=str(self.suv), station_id="", quantity="10", reason="Ertalab", expected_version="0", branch=b)
        self.assertIn("mavjud: 10.000", q["msg"])
        html = await self.page(days_page, M, "/retail-admin/kitchen/days", f"branch={b}")
        self.assertIn("10.000", html)
        self.assertIn("Kunni yopish", html)

        # --- Bron ---
        tomorrow = (date.today() + timedelta(days=1)).isoformat()      # ertaga — bugungi stolga buyurtma ochishga xalaqit bermasin
        path, q = await self.post(reservation_create, M, place_id=str(table.id), customer_name="Ali", phone="+998901112233", guests="4",
                                  starts_at=f"{tomorrow}T19:00", duration_min="120", note="", branch=b)
        self.assertIn("Ali", q["msg"])
        html = await self.page(reservations_page, M, "/retail-admin/kitchen/reservations", f"branch={b}&date={tomorrow}")
        self.assertIn("Ali", html)
        self.assertIn("So&#39;ri 1", html)

        # --- Chop: ulash kodi, printer (agent yo'q → xato), yo'nalish ---
        path, q = await self.post(print_pairing, self.cashier, device_name="Kassa PC", branch=b)
        self.assertIn("faqat ko", q["err"])                                              # kassir — bo'limda faqat ko'rish
        path, q = await self.post(print_pairing, M, device_name="Kassa PC", branch=b)
        self.assertIn("Ulash kodi:", q["msg"])
        path, q = await self.post(printer_create, M, agent_id="999", name="P", connection_kind="NETWORK", address="10.0.0.5", port="9100", queue_name="", paper_width_mm="80", branch=b)
        self.assertIn("AGENT_INVALID", q["err"])
        path, q = await self.post(print_routing, M, target=f"station:{st.id}", enabled="1", printer_id="", copies="1", expected_version="0", branch=b)
        self.assertIn("PRINTER_REQUIRED", q["err"])
        path, q = await self.post(print_routing, M, target=f"station:{st.id}", enabled="", printer_id="", copies="1", expected_version="0", branch=b)
        self.assertEqual(q["msg"], "Chop yo'nalishi saqlandi")
        html = await self.page(print_page, M, "/retail-admin/kitchen/print", f"branch={b}")
        self.assertIn("Kassa PC", html)

        # --- Davomat sahifasi (policy yo'q — ogohlantirish) ---
        html = await self.page(attendance_page, M, "/retail-admin/kitchen/attendance", f"branch={b}")
        self.assertIn("belgilanmagan", html)

        # --- V2 buyurtma: ro'yxat/tafsilot, v1 bekor rad, release ---
        from types import SimpleNamespace
        class FakeReq:
            def __init__(self):
                self.method, self.headers = "POST", {"Idempotency-Key": str(uuid.uuid4())}
                self.url = SimpleNamespace(path="/k", scheme="https", netloc="t", query="")
                self.state = SimpleNamespace()
        async with self.tenancy.tenant_session(self.tid) as s:
            await open_order(OrderOpenIn(external_id="ORD-A1", place_id=table.id, guests=2), FakeReq(), session=s, user=self.waiter)
        async with self.tenancy.tenant_session(self.tid) as s:
            order = (await s.execute(select(KitchenOrder).where(KitchenOrder.external_id == "ORD-A1"))).scalar_one()
            await send_items(order.id, OrderItemsIn(expected_version=1, items=[OrderLineIn(client_line_id="a", product_id=self.suv, quantity="2")]), FakeReq(),
                             session=s, user=self.waiter, branch_id=None)
        html = await self.page(kitchen_orders_page, M, "/retail-admin/kitchen/orders", f"branch={b}&flow=2")
        self.assertIn("ORD-A1", html)
        self.assertIn("to&#39;lanmagan", html)
        html = await self.page(kitchen_order_page, M, "/retail-admin/kitchen/orders/%d" % order.id, "", order.id)
        self.assertIn("Oshxona ticketlari", html)
        self.assertIn("Joyni bo'shatish", html)
        path, q = await self.post(kitchen_order_cancel, M, order.id, reason="x")
        self.assertIn("v2 buyurtma", q["err"])
        path, q = await self.post(order_release, M, order.id)
        self.assertIn("UNFINISHED_ITEMS", q["err"])                                    # taom hali tayyor emas — v2 qoidasi
        html = await self.page(kitchen_page, M, "/retail-admin/kitchen", f"branch={b}")
        self.assertIn('class="kt busy', html)                                           # v2 buyurtma joyni band ko'rsatadi


    async def test_settings_and_report_pages(self):
        """Spec v2 U08/U13: admin paneldan restoran sozlamalari (v2 API orqali) va restoran hisoboti."""
        from apps.kitchen.v2 import pricing as PRC
        from apps.retail_admin.kitchen_v2_pages import report_page, settings_page, settings_save

        A, b = self.adm, str(self.b1)
        html = await self.page(settings_page, A, "/retail-admin/kitchen/settings", f"branch={b}")
        self.assertIn("Restoran sozlamalari", html)
        self.assertIn("Ofitsiant komissiyasi", html)
        path, q = await self.post(settings_save, A, service_enabled="1", service_rate="10", commission_enabled="1", commission_rate="2,5",
                                  carry_forward="1", expected_version="0", branch=b)
        self.assertIn("saqlandi", q["msg"])
        async with self.tenancy.tenant_session(self.tid) as s:
            st = PRC.settings_out(self.b1, await PRC.get_settings(s, self.b1))
        self.assertEqual((st["version"], st["service_charge"], st["waiter_commission"]["rate_percent"], st["carry_forward"]["enabled"]),
                         (1, {"enabled": True, "rate_percent": "10.00"}, "2.50", True))
        path, q = await self.post(settings_save, A, service_enabled="", service_rate="0", commission_enabled="", commission_rate="0",
                                  carry_forward="", expected_version="0", branch=b)                    # eskirgan versiya
        self.assertIn("VERSION_CONFLICT", q["err"])
        html = await self.page(settings_page, A, "/retail-admin/kitchen/settings", f"branch={b}")
        self.assertIn("10.00 %", html)
        html = await self.page(report_page, A, "/retail-admin/kitchen/report", f"branch={b}")
        self.assertIn("Restoran hisoboti", html)
        self.assertIn("Hisoblar (kassalar)", html)
        self.assertIn("Davrda to&#39;lov yo&#39;q", html)

        # MX Food CR3 / CR11: ticket va o'ziga xizmat — alohida forma, stavkalarga tegmaydi (va aksincha)
        from apps.retail_admin.kitchen_v2_pages import settings_flow_save
        html = await self.page(settings_page, A, "/retail-admin/kitchen/settings", f"branch={b}")
        self.assertIn("Ticketlar va o'ziga xizmat", html)
        path, q = await self.post(settings_flow_save, A, station_required="1", merge_open_tickets="", self_service_enabled="1",
                                  self_service_charge="", expected_version="1", branch=b)
        self.assertEqual(q["msg"], "Saqlandi")
        async with self.tenancy.tenant_session(self.tid) as s:
            st = PRC.settings_out(self.b1, await PRC.get_settings(s, self.b1))
        self.assertEqual((st["tickets"], st["self_service"], st["service_charge"]["rate_percent"], st["carry_forward"]["enabled"]),
                         ({"station_required": True, "merge_open_tickets": False}, {"enabled": True, "service_charge": False}, "10.00", True))
        path, q = await self.post(settings_save, A, service_enabled="1", service_rate="12", commission_enabled="1", commission_rate="2,5",
                                  carry_forward="1", expected_version="2", branch=b)
        async with self.tenancy.tenant_session(self.tid) as s:
            st = PRC.settings_out(self.b1, await PRC.get_settings(s, self.b1))
        self.assertEqual((st["service_charge"]["rate_percent"], st["tickets"]["station_required"], st["self_service"]["enabled"]), ("12.00", True, True))

    async def test_day_reopen_from_panel(self):
        """CR6: yopilgan bugungi kun — «Kunni qayta ochish» (v2 `reopen_day` orqali), sababsiz rad."""
        from apps.kitchen.v2.models import KitchenDay
        from apps.retail_admin.kitchen_v2_pages import day_close, day_open, day_reopen, days_page

        A, b = self.adm, str(self.b1)
        await self.post(day_open, A, business_date="", branch=b)
        async with self.tenancy.tenant_session(self.tid) as s:
            day = (await s.execute(select(KitchenDay))).scalar_one()
        path, q = await self.post(day_close, A, day.id, reason="Kun yakuni", confirm_write_off="1", expected_version=str(day.version), branch=b)
        self.assertIn("Kun yopildi", q["msg"])
        html = await self.page(days_page, A, "/retail-admin/kitchen/days", f"branch={b}")
        self.assertIn("openDlg('dlg-reopen')", html)                                     # ochiq kun yo'q — bugungi kun, tugma bor
        path, q = await self.post(day_reopen, A, day.id, reason="", expected_version=str(day.version + 1), branch=b)
        self.assertIn("Sababini yozing", q["err"])
        path, q = await self.post(day_reopen, A, day.id, reason="Xato yopildi", expected_version=str(day.version + 1), branch=b)
        self.assertIn("qayta ochildi", q["msg"])
        async with self.tenancy.tenant_session(self.tid) as s:
            self.assertEqual((await s.get(KitchenDay, day.id)).status, "OPEN")
        html = await self.page(days_page, A, "/retail-admin/kitchen/days", f"branch={b}")
        self.assertNotIn("openDlg('dlg-reopen')", html)
        self.assertIn("openDlg('dlg-close')", html)


if __name__ == "__main__":
    unittest.main()
