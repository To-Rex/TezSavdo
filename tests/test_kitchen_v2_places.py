"""Kitchen v2 — 1-bosqich: kontekst/rol/filial qoidasi, qavat/hudud/joy, xarita, bron, seating,
Idempotency-Key, expected_version, hodisalar, operatsiya tekshiruvi (real PostgreSQL).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:5432/postgres \
        uv run python -m unittest discover -s tests -p 'test_kitchen_v2_places.py' -v
"""
import json
import os
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


class FakeRequest:
    def __init__(self, method: str, path: str, key: str | None = None):
        self.method = method
        self.headers = {"Idempotency-Key": key} if key else {}
        self.url = SimpleNamespace(path=path, scheme="https", netloc="market.test", query="")
        self.state = SimpleNamespace()


def body(resp) -> dict:
    return json.loads(resp.body)


def key() -> str:
    return str(uuid.uuid4())


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class KitchenV2PlacesTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.url = make_url(TEST_POSTGRES_URL).set(drivername="postgresql+asyncpg")
        self.env = patch.dict(os.environ, {
            "CONTROL_DATABASE_URL": self.url.render_as_string(hide_password=False),
            "PYTHON_DOTENV_DISABLED": "1",
        })
        self.env.start()
        self.addCleanup(self.env.stop)
        from config import tenancy
        import apps  # noqa: F401

        self.tenancy = tenancy
        self.admin = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.databases: list[str] = []
        tenancy.rebind_control(await self.new_db("ctl"))
        await tenancy.ensure_control_schema()
        self.tenant = await tenancy.create_tenant("Kitchen V2", db_url=await self.new_db("tenant"))
        self.tid = self.tenant.id
        await self.seed()

    async def asyncTearDown(self):
        await self.tenancy.dispose_all()
        self.tenancy._tenant_cache.clear()
        self.tenancy._runtime_ensured.clear()
        async with self.admin.connect() as conn:
            for name in self.databases:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await self.admin.dispose()

    async def new_db(self, tag: str) -> str:
        name = f"test_kv2_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    async def seed(self):
        from apps.branch.models import Branch
        from apps.kitchen.models import KitchenHall
        from apps.user.models import User, UserType

        async with self.tenancy.tenant_session(self.tid) as s:
            b1 = Branch(name="Chilonzor", company_id=self.tid, external_id="F-01")
            b2 = Branch(name="Yunusobod", company_id=self.tid, external_id="F-02")
            s.add_all([b1, b2])
            await s.flush()
            users = {
                "owner": User(username="owner", email="o@k.uz", password="x", user_type=UserType.CEO, company_id=self.tid),
                "manager": User(username="manager", email="m@k.uz", password="x", user_type=UserType.MANAGER, company_id=self.tid, branch_id=b1.id),
                "waiter": User(username="waiter", email="w@k.uz", password="x", first_name="Javohir", user_type=UserType.WAITER, company_id=self.tid, branch_id=b1.id),
                "waiter2": User(username="waiter2", email="w2@k.uz", password="x", user_type=UserType.WAITER, company_id=self.tid, branch_id=b2.id),
                "cook": User(username="cook", email="c@k.uz", password="x", user_type=UserType.COOK, company_id=self.tid, branch_id=b1.id),
                "nobranch": User(username="nob", email="n@k.uz", password="x", user_type=UserType.WAITER, company_id=self.tid),
                "salesman": User(username="sm", email="s@k.uz", password="x", user_type=UserType.SALESMAN, company_id=self.tid, branch_id=b1.id),
            }
            s.add_all(users.values())
            s.add(KitchenHall(name="Legacy umumiy", company_id=self.tid, branch_id=None))   # v2'da ko'rinmaydi
            await s.commit()
            self.b1, self.b2 = b1.id, b2.id
            self.users = {k: u for k, u in users.items()}

    def u(self, name):
        return self.users[name]

    # ---- yordamchilar ----
    async def call(self, fn, user, *args, **kw):
        async with self.tenancy.tenant_session(self.tid) as s:
            return await fn(*args, session=s, user=user, **kw)

    async def test_context_roles_and_branch_rule(self):
        from apps.kitchen.v2.errors import V2Error
        from apps.kitchen.v2.routes_core import branches, context

        c = await self.call(context, self.u("waiter"), branch_id=None)
        self.assertEqual((c.role, c.branch_id, c.can_switch_branch), ("WAITER", self.b1, False))
        self.assertIn("orders.send", c.permissions)
        self.assertNotIn("orders.settle", c.permissions)
        c = await self.call(context, self.u("owner"), branch_id=None)
        self.assertEqual((c.role, c.branch_id, c.can_switch_branch), ("OWNER", None, True))
        c = await self.call(context, self.u("owner"), branch_id=self.b2)
        self.assertEqual((c.branch_id, c.branch_name), (self.b2, "Yunusobod"))
        c = await self.call(context, self.u("cook"), branch_id=None)
        self.assertEqual((c.role, c.kitchen_station_ids), ("COOK", []))
        with self.assertRaises(V2Error) as ctx:
            await self.call(context, self.u("salesman"), branch_id=None)
        self.assertEqual(ctx.exception.code, "ROLE_NOT_ALLOWED")
        with self.assertRaises(V2Error) as ctx:
            await self.call(context, self.u("nobranch"), branch_id=None)
        self.assertEqual(ctx.exception.code, "BRANCH_ASSIGNMENT_REQUIRED")
        with self.assertRaises(V2Error) as ctx:
            await self.call(context, self.u("waiter"), branch_id=self.b2)
        self.assertEqual(ctx.exception.status, 404)
        with self.assertRaises(V2Error) as ctx:
            await self.call(context, self.u("owner"), branch_id=999)
        self.assertEqual(ctx.exception.status, 404)

        r = await self.call(branches, self.u("owner"), cursor=None, limit=50)
        self.assertEqual([b["name"] for b in r.items], ["Chilonzor", "Yunusobod"])
        with self.assertRaises(V2Error):
            await self.call(branches, self.u("manager"), cursor=None, limit=50)

    async def test_layout_versions_idempotency_and_events(self):
        from apps.kitchen.v2.errors import V2Error
        from apps.kitchen.v2.routes_core import events, operations_lookup
        from apps.kitchen.v2.routes_places import (create_floor, create_hall, create_place, list_floors, list_halls,
                                                   patch_floor, patch_hall, patch_place)
        from apps.kitchen.v2.schemas import FloorIn, FloorPatch, HallIn, HallPatch, PlaceIn, PlacePatch

        manager = self.u("manager")
        k1 = key()
        r = await self.call(create_floor, manager, FloorIn(name="Yuqori", sort_order=2), FakeRequest("POST", "/api/v1/kitchen/v2/floors", k1))
        self.assertEqual(r.status_code, 201)
        floor = body(r)
        self.assertEqual((floor["branch_id"], floor["version"]), (self.b1, 1))
        self.assertTrue(r.headers["x-operation-id"].startswith("op-"))
        # Replay: bir xil kalit + body → o'sha javob
        r2 = await self.call(create_floor, manager, FloorIn(name="Yuqori", sort_order=2), FakeRequest("POST", "/api/v1/kitchen/v2/floors", k1))
        self.assertEqual((body(r2), r2.headers.get("idempotency-replayed")), (floor, "true"))
        # Bir xil kalit, boshqa body → 409
        with self.assertRaises(V2Error) as ctx:
            await self.call(create_floor, manager, FloorIn(name="Boshqa", sort_order=2), FakeRequest("POST", "/api/v1/kitchen/v2/floors", k1))
        self.assertEqual(ctx.exception.code, "IDEMPOTENCY_PAYLOAD_MISMATCH")
        # Kalitsiz → 400; ofitsiant → 403
        with self.assertRaises(V2Error) as ctx:
            await self.call(create_floor, manager, FloorIn(name="X"), FakeRequest("POST", "/api/v1/kitchen/v2/floors"))
        self.assertEqual(ctx.exception.code, "IDEMPOTENCY_KEY_REQUIRED")
        with self.assertRaises(V2Error) as ctx:
            await self.call(create_floor, self.u("waiter"), FloorIn(name="X"), FakeRequest("POST", "/api/v1/kitchen/v2/floors", key()))
        self.assertEqual(ctx.exception.code, "PERMISSION_DENIED")
        # OWNER filial bermasa 400
        with self.assertRaises(V2Error) as ctx:
            await self.call(create_floor, self.u("owner"), FloorIn(name="X"), FakeRequest("POST", "/api/v1/kitchen/v2/floors", key()))
        self.assertEqual(ctx.exception.code, "BRANCH_REQUIRED")
        floors = await self.call(list_floors, self.u("waiter"), branch_id=None, cursor=None, limit=50)
        self.assertEqual([f["name"] for f in floors.items], ["Yuqori"])
        self.assertEqual((await self.call(list_floors, self.u("waiter2"), branch_id=None, cursor=None, limit=50)).items, [])

        # Versiya: noto'g'ri → 409, to'g'ri → +1
        with self.assertRaises(V2Error) as ctx:
            await self.call(patch_floor, manager, floor["id"], FloorPatch(expected_version=5, name="2-qavat"),
                            FakeRequest("PATCH", f"/api/v1/kitchen/v2/floors/{floor['id']}", key()), branch_id=None)
        self.assertEqual((ctx.exception.code, ctx.exception.details), ("VERSION_CONFLICT", {"current_version": 1}))
        # Xato ham idempotent — o'sha kalit o'sha xatoni qaytaradi
        kf = key()
        for _ in range(2):
            with self.assertRaises(V2Error) as ctx:
                await self.call(patch_floor, manager, floor["id"], FloorPatch(expected_version=5, name="2-qavat"),
                                FakeRequest("PATCH", f"/api/v1/kitchen/v2/floors/{floor['id']}", kf), branch_id=None)
            self.assertEqual(ctx.exception.code, "VERSION_CONFLICT")
        r = await self.call(patch_floor, manager, floor["id"], FloorPatch(expected_version=1, name="2-qavat"),
                            FakeRequest("PATCH", f"/api/v1/kitchen/v2/floors/{floor['id']}", key()), branch_id=None)
        self.assertEqual((body(r)["name"], body(r)["version"]), ("2-qavat", 2))

        # Hudud (qavat bilan) va joylar; legacy filialsiz hudud ko'rinmaydi
        r = await self.call(create_hall, manager, HallIn(floor_id=floor["id"], name="Katta zal", sort_order=1),
                            FakeRequest("POST", "/api/v1/kitchen/v2/halls", key()))
        hall = body(r)
        self.assertEqual((hall["floor_id"], hall["branch_id"]), (floor["id"], self.b1))
        halls = await self.call(list_halls, manager, branch_id=None, floor_id=None, cursor=None, limit=50)
        self.assertEqual([h["name"] for h in halls.items], ["Katta zal"])
        r = await self.call(create_place, manager, PlaceIn(hall_id=hall["id"], name="So'ri 3", place_type="SUPA", seats=6, sort_order=3),
                            FakeRequest("POST", "/api/v1/kitchen/v2/places", key()), branch_id=None)
        place = body(r)
        self.assertEqual((place["place_type"], place["floor_id"], place["seats"]), ("SUPA", floor["id"], 6))
        with self.assertRaises(V2Error) as ctx:
            await self.call(create_place, manager, PlaceIn(hall_id=hall["id"], name="so'ri 3"),
                            FakeRequest("POST", "/api/v1/kitchen/v2/places", key()), branch_id=None)
        self.assertEqual(ctx.exception.code, "PLACE_NAME_TAKEN")
        r = await self.call(patch_place, manager, place["id"], PlacePatch(expected_version=1, seats=8),
                            FakeRequest("PATCH", f"/api/v1/kitchen/v2/places/{place['id']}", key()), branch_id=None)
        self.assertEqual((body(r)["seats"], body(r)["version"]), (8, 2))
        # Faol hududli qavatni deaktivatsiya → 409
        with self.assertRaises(V2Error) as ctx:
            await self.call(patch_floor, manager, floor["id"], FloorPatch(expected_version=2, is_active=False),
                            FakeRequest("PATCH", f"/api/v1/kitchen/v2/floors/{floor['id']}", key()), branch_id=None)
        self.assertEqual(ctx.exception.code, "FLOOR_IN_USE")
        r = await self.call(patch_hall, manager, hall["id"], HallPatch(expected_version=1, name="VIP hudud"),
                            FakeRequest("PATCH", f"/api/v1/kitchen/v2/halls/{hall['id']}", key()), branch_id=None)
        self.assertEqual(body(r)["name"], "VIP hudud")

        # Hodisalar: filial bo'yicha, cursor bilan
        ev = await self.call(events, self.u("waiter"), branch_id=None, cursor=None, limit=100)
        types = [e["type"] for e in ev.items]
        self.assertTrue(types and set(types) == {"layout.changed"}, types)
        first_cursor = ev.items[0]["cursor"]
        ev2 = await self.call(events, self.u("waiter"), branch_id=None, cursor=first_cursor, limit=100)
        self.assertEqual(len(ev2.items), len(ev.items) - 1)
        self.assertEqual((await self.call(events, self.u("waiter2"), branch_id=None, cursor=None, limit=100)).items, [])

        # Operatsiya tekshiruvi
        op = await self.call(operations_lookup, manager, method="POST", path="/api/v1/kitchen/v2/floors", idempotency_key=k1, branch_id=None)
        self.assertEqual((op.state, op.http_status, op.result["id"], op.resource), ("SUCCEEDED", 201, floor["id"], {"type": "floor", "id": floor["id"]}))
        with self.assertRaises(V2Error) as ctx:
            await self.call(operations_lookup, self.u("waiter2"), method="POST", path="/api/v1/kitchen/v2/floors", idempotency_key=k1, branch_id=None)
        self.assertEqual(ctx.exception.status, 404)

    async def test_reservations_and_map(self):
        from apps.kitchen.models import KitchenOrder
        from apps.kitchen.v2.errors import V2Error
        from apps.kitchen.v2.models import KitchenSeating
        from apps.kitchen.v2.routes_places import (cancel_reservation, create_hall, create_place, create_reservation,
                                                   get_map, list_reservations, patch_reservation)
        from apps.kitchen.v2.schemas import HallIn, PlaceIn, ReasonVersionIn, ReservationIn, ReservationPatch

        waiter, manager = self.u("waiter"), self.u("manager")
        hall = body(await self.call(create_hall, manager, HallIn(name="Zal"), FakeRequest("POST", "/p", key())))
        p1 = body(await self.call(create_place, manager, PlaceIn(hall_id=hall["id"], name="1"), FakeRequest("POST", "/p", key()), branch_id=None))
        p2 = body(await self.call(create_place, manager, PlaceIn(hall_id=hall["id"], name="2", place_type="ROOM"), FakeRequest("POST", "/p", key()), branch_id=None))
        p3 = body(await self.call(create_place, manager, PlaceIn(hall_id=hall["id"], name="3"), FakeRequest("POST", "/p", key()), branch_id=None))

        now = datetime.now(timezone.utc)
        # Joriy bron (p1) → RESERVED; kelajak bron (p2) → FREE + next_reservation; p3 band (seating + buyurtma)
        r = await self.call(create_reservation, waiter, ReservationIn(place_id=p1["id"], customer_name="Ali", phone="+998901234567", guests=4,
                                                                      starts_at=now - timedelta(minutes=10), estimated_ends_at=now + timedelta(hours=2)),
                            FakeRequest("POST", "/r", key()), branch_id=None)
        res1 = body(r)
        self.assertEqual((res1["status"], res1["guests"]), ("CONFIRMED", 4))
        self.assertTrue(res1["starts_at"].endswith("+05:00"))
        fut = body(await self.call(create_reservation, waiter, ReservationIn(place_id=p2["id"], customer_name="Vali", guests=2,
                                                                             starts_at=now + timedelta(hours=3), estimated_ends_at=now + timedelta(hours=5)),
                                   FakeRequest("POST", "/r", key()), branch_id=None))
        # Kesishuv → 409; yondosh [end,…) → OK
        with self.assertRaises(V2Error) as ctx:
            await self.call(create_reservation, waiter, ReservationIn(place_id=p1["id"], customer_name="Boshqa", guests=2,
                                                                      starts_at=now + timedelta(hours=1), estimated_ends_at=now + timedelta(hours=3)),
                            FakeRequest("POST", "/r", key()), branch_id=None)
        self.assertEqual(ctx.exception.code, "RESERVATION_CONFLICT")
        adj = body(await self.call(create_reservation, waiter, ReservationIn(place_id=p1["id"], customer_name="Keyingi", guests=2,
                                                                             starts_at=now + timedelta(hours=2), estimated_ends_at=now + timedelta(hours=4)),
                                   FakeRequest("POST", "/r", key()), branch_id=None))
        with self.assertRaises(V2Error) as ctx:   # end <= start
            await self.call(create_reservation, waiter, ReservationIn(place_id=p3["id"], customer_name="X", guests=1,
                                                                      starts_at=now + timedelta(hours=1), estimated_ends_at=now + timedelta(hours=1)),
                            FakeRequest("POST", "/r", key()), branch_id=None)
        self.assertEqual(ctx.exception.code, "RESERVATION_INTERVAL_INVALID")

        async with self.tenancy.tenant_session(self.tid) as s:
            order = KitchenOrder(external_id="KO-v2-1", company_id=self.tid, branch_id=self.b1, table_id=p3["id"], status="OPEN",
                                 workflow_version=2, waiter_id=waiter.id, waiter_name="Javohir", total_amount=Decimal("225000"),
                                 financial_status="UNPAID", occupancy_status="OCCUPIED", items=[])
            s.add(order)
            await s.flush()
            seat = KitchenSeating(branch_id=self.b1, place_id=p3["id"], order_id=order.id, status="OCCUPIED")
            s.add(seat)
            order.seating_id = seat.id
            await s.commit()

        m = await self.call(get_map, waiter, branch_id=None, floor_id=None, hall_id=None, place_type=None, status="ALL", search=None, cursor=None, limit=50)
        by = {i.name: i for i in m.items}
        self.assertEqual(m.counts, {"all": 3, "free": 1, "busy": 1, "reserved": 1})
        self.assertEqual(by["1"].status, "RESERVED")
        self.assertEqual((by["1"].reservation.id, by["1"].reservation.overdue), (res1["id"], False))
        self.assertEqual(by["1"].next_reservation.id, adj["id"])
        self.assertEqual((by["2"].status, by["2"].next_reservation.id, by["2"].reservation), ("FREE", fut["id"], None))
        self.assertEqual((by["3"].status, by["3"].order.total_amount, by["3"].order.financial_status, by["3"].order.waiter_name),
                         ("BUSY", Decimal("225000.00"), "UNPAID", "Javohir"))
        self.assertEqual(m.model_dump(mode="json")["items"][2]["order"]["total_amount"], "225000.00")   # JSON'da string
        self.assertIsNotNone(by["3"].seating_id)
        busy = await self.call(get_map, waiter, branch_id=None, floor_id=None, hall_id=None, place_type=None, status="BUSY", search=None, cursor=None, limit=50)
        self.assertEqual(([i.name for i in busy.items], busy.counts["all"]), (["3"], 3))   # counts filtrdan oldin
        rooms = await self.call(get_map, waiter, branch_id=None, floor_id=None, hall_id=None, place_type="ROOM", status="ALL", search=None, cursor=None, limit=50)
        self.assertEqual([i.name for i in rooms.items], ["2"])

        # Bron tahriri va bekor qilish; faqat CONFIRMED
        r = await self.call(patch_reservation, waiter, res1["id"], ReservationPatch(expected_version=1, guests=5),
                            FakeRequest("PATCH", "/r", key()), branch_id=None)
        self.assertEqual((body(r)["guests"], body(r)["version"]), (5, 2))
        with self.assertRaises(V2Error) as ctx:   # kesishuvga ko'chirish
            await self.call(patch_reservation, waiter, adj["id"], ReservationPatch(expected_version=1, starts_at=now + timedelta(minutes=30)),
                            FakeRequest("PATCH", "/r", key()), branch_id=None)
        self.assertEqual(ctx.exception.code, "RESERVATION_CONFLICT")
        r = await self.call(cancel_reservation, waiter, adj["id"], ReasonVersionIn(expected_version=1, reason="Mijoz kelmaydi"),
                            FakeRequest("POST", "/r", key()), branch_id=None)
        self.assertEqual((body(r)["status"], body(r)["cancel_reason"]), ("CANCELLED", "Mijoz kelmaydi"))
        with self.assertRaises(V2Error) as ctx:
            await self.call(cancel_reservation, waiter, adj["id"], ReasonVersionIn(expected_version=2, reason="yana"),
                            FakeRequest("POST", "/r", key()), branch_id=None)
        self.assertEqual(ctx.exception.code, "RESERVATION_NOT_CONFIRMED")
        lst = await self.call(list_reservations, waiter, branch_id=None, place_id=p1["id"], date=None, status="CONFIRMED", cursor=None, limit=50)
        self.assertEqual([x["id"] for x in lst.items], [res1["id"]])
        # Boshqa filial ofitsianti ko'rmaydi
        with self.assertRaises(V2Error) as ctx:
            await self.call(patch_reservation, self.u("waiter2"), res1["id"], ReservationPatch(expected_version=2, guests=1),
                            FakeRequest("PATCH", "/r", key()), branch_id=None)
        self.assertEqual(ctx.exception.status, 404)


if __name__ == "__main__":
    unittest.main()
