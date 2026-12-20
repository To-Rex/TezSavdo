"""Sotish huquqi (`users.can_sell`) — real PostgreSQL.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_can_sell.py' -v

Standart — HA (mavjud xodimlar avvalgidek sotaveradi). O'chirilsa: onlayn sotuv yo'llari 403 `SALE_NOT_ALLOWED`;
kassaning offline navbati (`/sync/pos`) sotuvni BARIBIR qabul qiladi (bo'lib o'tgan sotuv yo'qolmasin) va jurnalda
belgilaydi; mijozni biriktirish va boshqa ishlar o'zgarmaydi; faqat CASHIER / SALESMAN / EXTERNAL_SELLER ga tegadi.
Admin panel: alohida `sell_present` belgisi — uni yubormagan forma huquqni o'zgartirmaydi.
"""
import unittest
from decimal import Decimal
from unittest.mock import patch
from urllib.parse import urlencode

from fastapi import HTTPException
from sqlalchemy import select
from starlette.requests import Request

from tests import test_customer_payments_page as M


def form_req(path: str, data: dict) -> Request:
    body = urlencode(data, doseq=True).encode()

    async def receive():
        return {"type": "http.request", "body": body, "more_body": False}

    return Request({"type": "http", "http_version": "1.1", "method": "POST", "scheme": "https", "server": ("market.test", 443),
                    "client": ("127.0.0.1", 0), "root_path": "", "path": path, "raw_path": path.encode(), "query_string": b"",
                    "headers": [(b"host", b"market.test"), (b"content-type", b"application/x-www-form-urlencoded")]}, receive)


@unittest.skipUnless(M.TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class CanSellTests(M.CustomerPaymentsPageTests):
    for _name in [n for n in dir(M.CustomerPaymentsPageTests) if n.startswith("test_")]:
        vars()[_name] = None
    del _name

    async def asyncSetUp(self):
        await super().asyncSetUp()
        from apps.product.models import Product
        from apps.user.models import User, UserType
        async with self.tenancy.tenant_session(self.tid) as s:
            p = Product(name="Non", company_id=self.tid, external_id="P-1")
            self.manager = User(username="menejer", email="m@c.uz", password="x", user_type=UserType.MANAGER, company_id=self.tid)
            s.add_all([p, self.manager])
            await s.flush()
            self.product_id = p.id
            await s.commit()
        self.events = []

        async def fake_publish(tid, event):
            self.events.append((tid, event))
        p = patch("apps.realtime.bus.publish", fake_publish)
        p.start()
        self.addCleanup(p.stop)

    async def kassir_row(self):
        from apps.user.models import User
        async with self.tenancy.tenant_session(self.tid) as s:
            return await s.get(User, self.kassir.id)

    async def set_can_sell(self, value: bool):
        from apps.user.models import User
        async with self.tenancy.tenant_session(self.tid) as s:
            (await s.get(User, self.kassir.id)).can_sell = value
            await s.commit()
        self.kassir.can_sell = value

    def sale(self, ext):
        from apps.sale.schemas import SaleCreate
        return SaleCreate(**{"external_id": ext, "branch_id": self.branch_id, "cashbox_id": self.cashbox.id,
                             "items": [{"product_id": self.product_id, "quantity": "1", "price": "5000", "amount": "5000"}],
                             "payments": [{"payment_type": "CASH", "amount": "5000", "cashbox_id": self.cashbox.id}],
                             "total_amount": "5000", "discount_amount": "0"})

    def test_cache_and_schema_defaults(self):
        from apps.user.di import _cache_to_user, _user_to_cache
        from apps.user.models import User, UserType
        from apps.user.schemas import UserResponse

        u = User(id=7, username="k", email="k@x.uz", user_type=UserType.CASHIER, can_sell=False)
        data = _user_to_cache(u)
        self.assertIs(data["can_sell"], False)
        self.assertIs(_cache_to_user(data).can_sell, False)
        data.pop("can_sell")                                                   # eski kesh yozuvi — kalit yo'q
        self.assertIs(_cache_to_user(data).can_sell, True)
        self.assertIs(UserResponse.model_fields["can_sell"].default, True)

    async def test_default_is_true_and_rule_only_for_sellers(self):
        from apps.sale.routes import may_sell
        from apps.user.models import UserType

        self.assertIs((await self.kassir_row()).can_sell, True)               # mavjud / yangi xodim — sota oladi
        await self.set_can_sell(False)
        self.assertFalse(may_sell(self.kassir))
        for t in (UserType.SALESMAN, UserType.EXTERNAL_SELLER):
            self.assertFalse(may_sell(type("U", (), {"user_type": t, "can_sell": False})()))
        for t in (UserType.MANAGER, UserType.ADMIN, UserType.CEO, UserType.SUPERADMIN):
            self.assertTrue(may_sell(type("U", (), {"user_type": t, "can_sell": False})()))   # boshqa rollarga tegmaydi

    async def test_online_sale_refused_offline_queue_kept(self):
        from apps.sale.models import Sale
        from apps.sale.routes import create_sale
        from apps.sync.models import SyncLog
        from apps.sync.routes import pos_sync
        from apps.sync.schemas import PosSyncRequest

        await self.set_can_sell(False)
        async with self.tenancy.tenant_session(self.tid) as s:
            with self.assertRaises(HTTPException) as ctx:
                await create_sale(self.sale("S-ON"), session=s, current_user=self.kassir)
        self.assertEqual((ctx.exception.status_code, ctx.exception.detail["code"]), (403, "SALE_NOT_ALLOWED"))
        # Offline navbat: kassada bo'lib o'tgan sotuv yo'qolmaydi — qabul, jurnalda belgi
        async with self.tenancy.tenant_session(self.tid) as s:
            res = await pos_sync(PosSyncRequest(device_uuid="till-1", sales=[self.sale("S-OFF")], returns=[]),
                                 session=s, current_user=self.kassir)
        self.assertEqual(res.sales[0].status, "created")
        async with self.tenancy.tenant_session(self.tid) as s:
            exts = set((await s.execute(select(Sale.external_id))).scalars().all())
            log = (await s.execute(select(SyncLog).where(SyncLog.entity_type == "POS_BATCH").order_by(SyncLog.id.desc()))).scalars().first()
        self.assertEqual(exts, {"S-OFF"})
        self.assertIn("sotish huquqi o'chirilgan", log.message)
        # Huquq qaytdi — onlayn ham, jurnal ham odatdagidek
        await self.set_can_sell(True)
        async with self.tenancy.tenant_session(self.tid) as s:
            out = await create_sale(self.sale("S-ON"), session=s, current_user=self.kassir)
        self.assertEqual(out.external_id, "S-ON")
        async with self.tenancy.tenant_session(self.tid) as s:
            await pos_sync(PosSyncRequest(device_uuid="till-1", sales=[self.sale("S-OFF2")], returns=[]), session=s, current_user=self.kassir)
            log = (await s.execute(select(SyncLog).where(SyncLog.entity_type == "POS_BATCH").order_by(SyncLog.id.desc()))).scalars().first()
        self.assertNotIn("sotish huquqi", log.message)
        # Menejer — huquq belgisidan qat'i nazar sotadi
        async with self.tenancy.tenant_session(self.tid) as s:
            self.assertEqual((await create_sale(self.sale("S-MGR"), session=s, current_user=self.manager)).external_id, "S-MGR")

    async def test_admin_panel_switch(self):
        from apps.retail_admin import di
        from apps.retail_admin.routes import user_create, user_update, users_page
        from apps.user.models import User

        di._current_section.set("users")
        async with self.tenancy.tenant_session(self.tid) as s:
            html = (await users_page(M.req("/retail-admin/users"), session=s, user=self.adm)).body.decode()
        self.assertIn('name="can_sell" value="1" checked', html)                       # yangi xodimga standart — yoqiq
        self.assertIn('name="sell_present" value="1"', html)
        self.assertIn('data-can_sell="1"', html)
        self.assertIn("Sotish huquqi", html)

        # Eski forma (belgisiz) — huquqni o'zgartirmaydi; ulagich bilan — o'chadi va kassaga jonli xabar ketadi
        async with self.tenancy.tenant_session(self.tid) as s:
            await user_update(self.kassir.id, form_req(f"/retail-admin/users/{self.kassir.id}/update",
                                                       {"main_present": "1", "first_name": "Bek"}), session=s, user=self.adm)
        self.assertIs((await self.kassir_row()).can_sell, True)
        self.assertEqual(self.events, [])
        async with self.tenancy.tenant_session(self.tid) as s:
            await user_update(self.kassir.id, form_req(f"/retail-admin/users/{self.kassir.id}/update",
                                                       {"main_present": "1", "sell_present": "1", "first_name": "Bek"}),
                              session=s, user=self.adm)
        self.assertIs((await self.kassir_row()).can_sell, False)
        self.assertEqual([(t, e["type"], e["user_id"]) for t, e in self.events], [(self.tid, "user", self.kassir.id)])
        async with self.tenancy.tenant_session(self.tid) as s:
            html = (await users_page(M.req("/retail-admin/users", "sell=0"), session=s, user=self.adm)).body.decode()
        self.assertIn("Sotish o'chiq", html)
        self.assertIn('data-can_sell="0"', html)
        self.assertIn(f'href="/retail-admin/users/{self.kassir.id}"', html)
        self.assertNotIn(f'href="/retail-admin/users/{self.manager.id}"', html)            # filtr: faqat o'chiqlari

        # Yaratish: belgisiz forma — sota oladi; ulagich o'chiq — sota olmaydi
        async with self.tenancy.tenant_session(self.tid) as s:
            for name, extra in (("yangi1", {}), ("yangi2", {"sell_present": "1", "can_sell": ""}), ("yangi3", {"sell_present": "1", "can_sell": "1"})):
                await user_create(username=name, email=f"{name}@c.uz", password="Qwerty1", user_type="CASHIER",
                                  branch_id=str(self.branch_id), company_id="", first_name="", last_name="", phone_number="",
                                  manager_id="", user_1c_id="", user_1c_login="", is_main_cashier="", can_discount="",
                                  can_sell=extra.get("can_sell", ""), sell_present=extra.get("sell_present", ""),
                                  user_1c_password="", warehouse_ids=[], default_warehouse_id="", session=s, user=self.adm)
        async with self.tenancy.tenant_session(self.tid) as s:
            rows = dict((await s.execute(select(User.username, User.can_sell).where(User.username.in_(["yangi1", "yangi2", "yangi3"])))).all())
        self.assertEqual(rows, {"yangi1": True, "yangi2": False, "yangi3": True})

    async def test_user_detail_page_keeps_the_form_contract(self):
        """Xodim kartasi qayta qurilgan (2026-12-05): forma yo'llari, maydon nomlari va yashirin belgilar avvalgidek."""
        from apps.retail_admin import di
        from apps.retail_admin.routes import user_detail

        di._current_section.set("users")
        async with self.tenancy.tenant_session(self.tid) as s:
            html = (await user_detail(self.kassir.id, M.req(f"/retail-admin/users/{self.kassir.id}"),
                                      session=s, user=self.adm)).body.decode()
        for part in (f'action="/retail-admin/users/{self.kassir.id}/update"', f'action="/retail-admin/users/{self.kassir.id}/admin-access"',
                     'name="first_name"', 'name="last_name"', 'name="email"', 'name="phone_number"', 'name="user_type"',
                     'name="user_status"', 'name="branch_id"', 'name="manager_id"', 'name="user_1c_id"', 'name="user_1c_login"',
                     'name="user_1c_password"', 'name="password"', 'name="is_main_cashier" value="1"', 'name="can_discount" value="1"',
                     'name="can_sell" value="1" checked', 'name="main_present" value="1"', 'name="sell_present" value="1"',
                     'name="warehouses_present" value="1"', "data-wh-block", 'name="sec_', "Sotish huquqi"):
            self.assertIn(part, html)
        self.assertEqual(html.count("<form"), html.count("</form>"))

    async def test_manager_api_toggle_and_self_edit_refused(self):
        from apps.user.schemas import UserUpdate
        from apps.user.user_manager_routes import update_user

        async with self.tenancy.tenant_session(self.tid) as s:
            out = await update_user(self.kassir.id, UserUpdate(can_sell=False), session=s, current_user=self.manager)
        self.assertIs(out.can_sell, False)
        self.assertEqual([e["user_id"] for _t, e in self.events], [self.kassir.id])
        async with self.tenancy.tenant_session(self.tid) as s:                        # o'ziga huquq bera olmaydi
            with self.assertRaises(HTTPException) as ctx:
                await update_user(self.kassir.id, UserUpdate(can_sell=True), session=s, current_user=await self.kassir_row())
        self.assertEqual(ctx.exception.status_code, 403)
        async with self.tenancy.tenant_session(self.tid) as s:                        # boshqa maydon — xabar yo'q
            await update_user(self.kassir.id, UserUpdate(first_name="Bekzod"), session=s, current_user=self.manager)
        self.assertEqual(len(self.events), 1)


if __name__ == "__main__":
    unittest.main()
