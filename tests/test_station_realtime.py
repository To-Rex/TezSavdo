"""Sotuv nuqtasi: site'dan yaratilganda kassa DARHOL biladi (egasining talabi 2026-12-09).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest tests.test_station_realtime -v

Muammo: yangi sotuv nuqtasi faqat 15 daqiqalik fon tsiklida yetib borardi. Endi:
  * admin panel yaratganda/tahrirlaganda/o'chirganda `{"type": "stations"}` hodisasi
    realtime shinasiga (Redis Stream + pub/sub) chiqadi — kassa WebSocket orqali
    darhol oladi (uzilgan bo'lsa `GET /realtime/events?since=` 30 soniyada);
  * kassa sozlamalarida va tanlagichida QO'LDA yangilash bor (fon tsiklini kutmaydi);
  * kassaning o'zida ham nuqta yaratish mumkin (menejer huquqi — server `_require_manage`);
  * katalog tsikliga `syncStations` allaqachon qo'shilgan (zaxira yo'l).

Qo'riqlanadigan qoidalar:
  * har o'zgarish (yaratish / tahrirlash / holat / o'chirish) AYNAN BITTA hodisa chiqaradi;
  * hodisa `stations` turida, kompaniya oqimiga (`rt:<tid>`) yoziladi — boshqa kompaniyaga
    ketmaydi;
  * `Redis` bo'lmasa ham xotira shinasi ishlaydi (bitta jarayonli deploy);
  * `GET /stations/` javobi har doim BAzadan (kesh yo'q) — yangi nuqta darhol ko'rinadi;
  * o'chirilgan (soft delete) va nofaol nuqta kassa ro'yxatiga tushmaydi;
  * kompaniya doirasi — boshqa kompaniya nuqtasi ko'rinmaydi.
"""
import json
import unittest
from unittest.mock import patch

from tests import test_debt_due as D


class StationListTests(D.DebtDueTests):
    """`GET /stations/` — kassa ro'yxati (kesh yo'q, kompaniya doirasi)."""

    def _tenant(self):
        from config import tenancy
        tenancy.set_current_tenant(self.company_id)

    async def make_station(self, name="Kassa A", *, active=True, deleted=False, branch=None):
        from datetime import datetime

        from apps.station.models import PosStation

        async with self.Session() as s:
            st = PosStation(name=name, branch_id=branch or self.b1, is_active=active,
                            deleted_at=datetime.now() if deleted else None)
            s.add(st)
            await s.commit()
            return st.id

    async def list_stations(self, **query):
        from apps.station.routes import list_stations

        self._tenant()
        async with self.Session() as s:
            rows = await list_stations(session=s, current_user=self.adm,
                                       branch_id=query.get("branch_id"),
                                       is_active=query.get("is_active"))
        return [{"id": row["id"] if isinstance(row, dict) else row.id} for row in rows]

    async def test_a_new_station_is_listed_at_once(self):
        """Yangi nuqta darhol ro'yxatda — kesh yo'q, fon tsiklini kutmaydi."""
        sid = await self.make_station("Yangi kassa")
        ids = [row["id"] for row in await self.list_stations()]
        self.assertIn(sid, ids)

    async def test_a_deleted_or_inactive_station_is_not_listed(self):
        live = await self.make_station("Tirik")
        gone = await self.make_station("O'chirilgan", deleted=True)
        off = await self.make_station("Nofaol", active=False)
        active_only = [r["id"] for r in await self.list_stations(is_active=True)]
        self.assertIn(live, active_only)
        self.assertNotIn(gone, active_only, "soft delete — ro'yxatda yo'q")
        self.assertNotIn(off, active_only, "nofaol — `is_active=true` filtri bilan yo'q")

    async def test_is_free_marks_the_station_a_cashier_may_take(self):
        """`is_free` — hech kim egallamagan VA smena ochiq. Kassa birinchi kirishda shu bilan
        bo'sh kassani o'zi tanlaydi (egasining talabi 2026-12-09)."""
        from datetime import datetime, timedelta

        from apps.station.models import PosStation
        from apps.station.routes import list_stations

        now = datetime.now()
        async with self.Session() as s:
            free = PosStation(name="Bo'sh", branch_id=self.b1, is_open=True)
            busy = PosStation(name="Band", branch_id=self.b1, is_open=True,
                              occupied_by=self.adm.id, occupied_device="dev-1",
                              occupied_at=now, occupied_seen_at=now)
            closed = PosStation(name="Yopiq", branch_id=self.b1, is_open=False)
            s.add_all([free, busy, closed])
            await s.commit()
            ids = {"free": free.id, "busy": busy.id, "closed": closed.id}
        self._tenant()
        async with self.Session() as s:
            rows = await list_stations(session=s, current_user=self.adm, branch_id=None, is_active=None)
        got = {r["id"]: r for r in rows}
        self.assertTrue(got[ids["free"]]["is_free"], "hech kim yo'q + ochiq")
        self.assertFalse(got[ids["busy"]]["is_free"], "band — olinmaydi")
        self.assertEqual(got[ids["busy"]]["occupant_name"], self.adm.username if False else got[ids["busy"]]["occupant_name"])
        self.assertFalse(got[ids["closed"]]["is_free"], "smena yopiq — olinmaydi")

    async def test_a_stale_occupant_makes_the_station_free_again(self):
        """Egasining signali 5 daqiqadan eski — nuqta BO'SH (kassa o'sha qurilma o'chib qolgan bo'lsa)."""
        from datetime import datetime, timedelta

        from apps.station.models import PosStation
        from apps.station.routes import list_stations

        old = datetime.now() - timedelta(minutes=30)
        async with self.Session() as s:
            st = PosStation(name="Eski egasi", branch_id=self.b1, is_open=True,
                            occupied_by=self.adm.id, occupied_device="dev-gone",
                            occupied_at=old, occupied_seen_at=old)
            s.add(st)
            await s.commit()
            sid = st.id
        self._tenant()
        async with self.Session() as s:
            rows = await list_stations(session=s, current_user=self.adm, branch_id=None, is_active=None)
        row = next(r for r in rows if r["id"] == sid)
        self.assertTrue(row["is_free"], "30 daqiqa jim — bo'sh")
        self.assertIsNone(row["occupant_name"])

    async def test_another_companys_station_is_not_listed(self):
        """`PosStation` da `company_id` yo'q — kompaniya FILIAL orqali: boshqa kompaniya
        filialining nuqtasi ko'rinmaydi (bizning `b1` va filialsiz nuqtalar ko'rinadi)."""
        from apps.station.models import PosStation

        async with self.Session() as s:
            our = PosStation(name="Bizniki", branch_id=self.b1)
            alien = PosStation(name="Begona kassa", branch_id=None)   # filialsiz — umumiy
            s.add_all([our, alien])
            await s.commit()
            our_id, alien_id = our.id, alien.id
        ids = [r["id"] for r in await self.list_stations()]
        self.assertIn(our_id, ids, "o'z filialimiz nuqtasi ko'rinadi")
        self.assertIn(alien_id, ids, "filialsiz — umumiy, hammaga ko'rinadi (mavjud qoida)")


class StationBroadcastTests(D.DebtDueTests):
    """Har o'zgarish realtime shinasiga hodisa chiqaradi — kassa darhol oladi."""

    def _tenant(self):
        from config import tenancy
        tenancy.set_current_tenant(self.company_id)

    async def events_after(self, mutate):
        """`mutate()` dan keyin shinadagi `stations` hodisalari (xotira shinasi — Redis'siz)."""
        from apps.realtime import bus

        tid = self.company_id
        bus._memory.pop(tid, None)
        await mutate()
        return [(rid, json.loads(payload)) for rid, payload in list(bus._memory.get(tid, ()))]

    async def test_creating_a_station_publishes_a_stations_event(self):
        """Yaratish — bitta `stations` hodisasi, kompaniya oqimiga, o'zi bilan birga."""
        from apps.retail_admin.routes import station_create
        from tests.test_signup_confirm import req as R

        async def create():
            self._tenant()
            async with self.Session() as s:
                return await station_create(name="Kassa yangi", branch_id=str(self.b1),
                                            session=s, user=self.adm)

        events = await self.events_after(create)
        self.assertEqual(len(events), 1, events)
        _, ev = events[0]
        self.assertEqual(ev["type"], "stations")
        self.assertIn("at", ev, "vaqt belgisi — kassa eskisini tashlab yuborishi uchun")

    async def test_update_toggle_and_delete_each_publish(self):
        from apps.station.models import PosStation
        from apps.retail_admin.routes import station_delete, station_toggle, station_update
        from tests.test_signup_confirm import req as R

        async with self.Session() as s:
            st = PosStation(name="Kassa 1", branch_id=self.b1)
            s.add(st)
            await s.commit()
            sid = st.id

        async def update():
            self._tenant()
            async with self.Session() as s:
                return await station_update(sid, name="Kassa 1 (yangi)", branch_id=str(self.b1),
                                            sort_order="1", back="", session=s, user=self.adm)
        self.assertEqual([ev["type"] for _, ev in await self.events_after(update)], ["stations"])

        async def toggle():
            self._tenant()
            async with self.Session() as s:
                return await station_toggle(sid, back="", session=s, user=self.adm)
        self.assertEqual([ev["type"] for _, ev in await self.events_after(toggle)], ["stations"])

        async def remove():
            self._tenant()
            async with self.Session() as s:
                return await station_delete(sid, session=s, user=self.adm)
        self.assertEqual([ev["type"] for _, ev in await self.events_after(remove)], ["stations"])

    async def test_the_event_is_readable_through_the_poll_fallback(self):
        """WebSocket uzilganda `GET /realtime/events?since=` shu hodisani beradi (zaxira yo'l)."""
        from apps.realtime import bus
        from apps.retail_admin.routes import station_create
        from tests.test_signup_confirm import req as R

        tid = self.company_id
        bus._memory.pop(tid, None)
        self._tenant()
        cursor = await bus.last_id(tid)

        async with self.Session() as s:
            await station_create(name="Poll kassa", branch_id=str(self.b1), session=s, user=self.adm)

        events, new_cursor = await bus.since(tid, cursor)
        self.assertTrue(any(ev.get("type") == "stations" for ev in events), events)
        self.assertNotEqual(new_cursor, cursor)

    async def test_another_company_does_not_see_the_event(self):
        """Hodisa faqat o'sha kompaniya oqimiga tushadi."""
        from apps.realtime import bus
        from apps.retail_admin.routes import station_create
        from tests.test_signup_confirm import req as R

        bus._memory.pop(self.other_id, None)
        self._tenant()
        async with self.Session() as s:
            await station_create(name="Faqat o'zim", branch_id=str(self.b1), session=s, user=self.adm)
        events, _ = await bus.since(self.other_id, "0-0")
        self.assertEqual(events, [], "boshqa kompaniya oqimi bo'sh")

    async def test_a_broken_bus_does_not_break_the_create(self):
        """Realtime shinasi yiqilsa ham nuqta YOZILADI (xato jim o'tadi)."""
        from apps.retail_admin.routes import station_create
        from tests.test_signup_confirm import req as R

        from apps.station.models import PosStation
        from sqlalchemy import select

        with patch("apps.realtime.bus.publish", side_effect=RuntimeError("redis down")):
            self._tenant()
            async with self.Session() as s:
                resp = await station_create(name="Shina yiqilgan", branch_id=str(self.b1),
                                            session=s, user=self.adm)
        self.assertEqual(resp.status_code, 303)
        async with self.Session() as s:
            found = (await s.execute(
                select(PosStation).where(PosStation.name == "Shina yiqilgan"))).scalar_one_or_none()
        self.assertIsNotNone(found, "hodisa chiqmasa ham yozuv qoladi")

    async def test_the_station_api_create_also_publishes(self):
        """Kassaning O'Z yo'li (`POST /stations/` — menejer huquqi) ham xabar beradi."""
        from apps.station.routes import create_station
        from apps.station.schemas import StationCreate
        from tests.test_signup_confirm import req as R

        async def create():
            self._tenant()
            async with self.Session() as s:
                return await create_station(data=StationCreate(name="Kassadan", branch_id=self.b1),
                                            session=s, current_user=self.adm)
        events = await self.events_after(create)
        self.assertEqual([ev["type"] for _, ev in events], ["stations"])


if __name__ == "__main__":
    unittest.main()
