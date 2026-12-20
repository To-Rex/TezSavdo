"""Hodisa suratlari — panelda va saytda (egasining talabi, 2026-12-03).

Terminal har o'tishda surat saqlaydi (haqiqiy DS-K1T343EFWX: `pictureURL`, JPEG ~30–50 KB). Qoidalar:

  * panel suratni terminaldan TO'G'RIDAN-TO'G'RI ko'rsatadi — kompyuterdan chiqmaydi, ko'prikda saqlanmaydi;
  * saytga faqat SERVER so'ragan suratlar ketadi (sozlama: standart — notanish va rad etilgan);
  * so'rov faqat sozlangan terminalga, faqat surat yo'liga; javob surat bo'lmasa — rad;
  * navbat uzilishga chidamli: oraliq o'sib boradi, eskirgan so'rov tashlanadi, bo'sh navbat diskka tegmaydi.
"""
from __future__ import annotations

import json
import time

import httpx
import pytest

from fake_server import FakeServer
from fake_terminal import FakeTerminal, event
from mxbridge import control
from mxbridge.events import EventPump, EventSender, PictureSender
from mxbridge.hikvision import HikvisionTerminal, TerminalError
from mxbridge.server import AuthRevoked, BridgeClient
from mxbridge.config import Settings
from mxbridge.store import EventStore, PICTURE_MAX_AGE, PICTURE_MAX_TRIES

JPEG = b"\xff\xd8\xff\xe0" + b"\x01" * 2000 + b"\xff\xd9"


def terminal_with(handler) -> HikvisionTerminal:
    transport = httpx.MockTransport(handler)
    term = HikvisionTerminal("192.168.1.233", 80, "admin", "parol")
    term._build_client = lambda: httpx.Client(base_url="http://192.168.1.233:80", transport=transport, timeout=5)
    term._client = term._build_client()
    return term


def client_for(server: FakeServer) -> BridgeClient:
    client = BridgeClient(Settings(server_url="https://test.local", work_key="mxfb_live_ok"))
    client._http = httpx.Client(base_url="https://test.local", transport=server.transport(), timeout=5)
    return client


# --------------------------------------------------------------------------- drayver


def test_event_picture_is_found_by_its_number_and_fetched_from_the_terminal_only():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.url.host, request.url.path))
        if request.url.path.endswith("/AcsEvent"):
            cond = json.loads(request.content)["AcsEventCond"]
            assert (cond["beginSerialNo"], cond["endSerialNo"]) == (948, 948)
            return httpx.Response(200, json={"AcsEvent": {"InfoList": [
                {"serialNo": 948, "pictureURL": "http://10.9.9.9/LOCALS/pic/acsLinkCap/03_085030_30076_0.jpeg@WEB0"}]}})
        return httpx.Response(200, content=JPEG, headers={"content-type": "image/jpeg"})

    assert terminal_with(handler).event_picture("948") == JPEG
    # manzildagi begona xost e'tiborsiz — so'rov sozlangan terminalga ketdi
    assert seen[-1] == ("192.168.1.233", "/LOCALS/pic/acsLinkCap/03_085030_30076_0.jpeg@WEB0")


@pytest.mark.parametrize("answer", [
    {"AcsEvent": {"InfoList": [{"serialNo": 5}]}},                           # surat yo'q
    {"AcsEvent": {"InfoList": [{"serialNo": 6, "pictureURL": "/LOCALS/x.jpg"}]}},   # boshqa hodisa
    {"AcsEvent": {}},
])
def test_event_without_a_picture_gives_none(answer):
    assert terminal_with(lambda r: httpx.Response(200, json=answer)).event_picture("5") is None


def test_picture_already_removed_by_the_terminal_gives_none():
    def handler(request):
        if request.url.path.endswith("/AcsEvent"):
            return httpx.Response(200, json={"AcsEvent": {"InfoList": [{"serialNo": 7, "pictureURL": "/LOCALS/7.jpg"}]}})
        return httpx.Response(404, text="not found")

    assert terminal_with(handler).event_picture("7") is None


def test_picture_must_be_an_image():
    """Panel orqali terminaldan surat bo'lmagan narsani o'qib bo'lmaydi."""
    term = terminal_with(lambda r: httpx.Response(200, json={"secret": "x"}))
    with pytest.raises(TerminalError) as e:
        term.picture("/LOCALS/pic/a.jpeg")
    assert e.value.code == "PICTURE_INVALID"
    with pytest.raises(TerminalError):
        term.picture("/../ISAPI/Security/users")


# --------------------------------------------------------------------------- panel


def test_history_rows_carry_the_picture_path_but_server_events_do_not():
    class Driver:
        def events_since(self, after, limit=100):
            return [{"serialNo": "9", "employeeNoString": "", "time": "2026-12-03T10:00:00+05:00",
                     "major": 5, "minor": 76, "pictureURL": "/LOCALS/pic/9.jpeg"}]

    rows = control.history(Driver())["events"]
    assert rows[0]["picture"] == "/LOCALS/pic/9.jpeg" and rows[0]["stranger"] is True
    strangers = control.strangers(Driver())["strangers"]
    assert strangers[0]["picture"] == "/LOCALS/pic/9.jpeg"


# --------------------------------------------------------------------------- saytga yuborish


def test_server_asked_pictures_are_queued_and_uploaded(tmp_path, fake_server):
    store = EventStore(tmp_path / "e.db")
    terminal = FakeTerminal(serial="DS-1")
    terminal.pictures = {"5": JPEG}
    try:
        pump = EventPump(terminal, store, "IN")
        pump.enqueue(event(5, ""))                       # notanish
        fake_server.want_pictures = True
        client = client_for(fake_server)
        assert EventSender(store, client).send_once() == 1
        assert store.pictures_count() == 1               # server so'radi — navbatga
        sender = PictureSender(store, client, lambda serial: terminal if serial == "DS-1" else None)
        assert sender.send_once() == 1
        assert fake_server.event_photos[("DS-1", "5")] == JPEG
        assert store.pictures_count() == 0
    finally:
        store.close()


def test_no_pictures_when_the_server_does_not_ask(tmp_path, fake_server):
    """Standart server (yoki eski server) surat so'ramaydi — hech narsa navbatga tushmaydi."""
    store = EventStore(tmp_path / "e.db")
    try:
        EventPump(FakeTerminal(serial="DS-1"), store, "IN").enqueue(event(5, ""))
        assert EventSender(store, client_for(fake_server)).send_once() == 1
        assert store.pictures_count() == 0
    finally:
        store.close()


def test_failures_wait_longer_and_old_requests_are_dropped(tmp_path, fake_server):
    store = EventStore(tmp_path / "e.db")
    terminal = FakeTerminal(serial="DS-1")
    terminal.picture_error = TerminalError("javob yo'q", "TERMINAL_OFFLINE")
    try:
        store.queue_pictures([("DS-1", "5"), ("DS-1", "6"), ("DS-GONE", "7")])
        sender = PictureSender(store, client_for(fake_server), lambda s: terminal if s == "DS-1" else None)
        assert sender.send_once() == 0
        assert store.pictures_due(10) == []              # ikkalasi keyinroqqa surildi, yo'q terminalniki tashlandi
        assert store.pictures_count() == 2
        assert PictureSender.delay(0) == 60 and PictureSender.delay(10) == 3600
        # terminal suratni o'chirgan — so'rov yopiladi, serverga hech narsa ketmaydi
        terminal.picture_error = None
        due = store.pictures_due(10, now=time.time() + 7200)
        assert len(due) == 2
        for _, serial, _ in due:
            store.picture_retry("DS-1", serial, -7200)  # vaqti keldi
        assert sender.send_once() == 0 and store.pictures_count() == 0
        assert fake_server.event_photos == {}
        # eski / ko'p urinilgan so'rovlar o'zi tashlanadi
        store.queue_pictures([("DS-1", "8")])
        assert store.pictures_due(10, now=time.time() + PICTURE_MAX_AGE + 1) == []
        store.queue_pictures([("DS-1", "9")])
        for _ in range(PICTURE_MAX_TRIES):
            store.picture_retry("DS-1", "9", -1)
        assert store.pictures_due(10) == [] and store.pictures_count() == 0
    finally:
        store.close()


def test_server_storage_down_keeps_the_picture_for_later(tmp_path, fake_server):
    store = EventStore(tmp_path / "e.db")
    terminal = FakeTerminal(serial="DS-1")
    terminal.pictures = {"5": JPEG}
    fake_server.photo_status = 503
    try:
        store.queue_pictures([("DS-1", "5")])
        sender = PictureSender(store, client_for(fake_server), lambda s: terminal)
        assert sender.send_once() == 0
        assert store.pictures_count() == 1               # qoldi — keyinroq qayta
        fake_server.revoked = True
        store.picture_retry("DS-1", "5", -1000)
        with pytest.raises(AuthRevoked):                 # kalit bekor — asosiy ip hal qiladi
            sender.send_once()
    finally:
        store.close()


def test_empty_picture_queue_does_not_touch_the_disk(tmp_path):
    """K1 — fon ipi har 10 soniyada tekshiradi; bo'sh navbat faylga yozmasin."""
    store = EventStore(tmp_path / "e.db")
    try:
        before = store._db.total_changes
        for _ in range(50):
            assert store.pictures_due(5) == []
        assert store._db.total_changes == before
    finally:
        store.close()


def test_queue_does_not_grow_without_limit(tmp_path, monkeypatch):
    from mxbridge import store as store_module

    monkeypatch.setattr(store_module, "PICTURE_QUEUE_LIMIT", 3)
    store = EventStore(tmp_path / "e.db")
    try:
        assert store.queue_pictures([("DS-1", str(n)) for n in range(3)]) == 3
        assert store.queue_pictures([("DS-1", "99")]) == 0
        assert store.queue_pictures([("DS-1", "0")]) == 0          # takror ham qo'shilmaydi
    finally:
        store.close()


def test_pictures_do_not_wait_behind_slow_terminal_commands():
    """Surat sekin (haqiqiy qurilmada ~1–2,5 s) — u alohida ulanishda: panelda o'nlab surat yuklanayotganda
    eshik ochish navbat kutmaydi va aksincha."""
    import threading

    release = threading.Event()

    def handler(request):
        if request.url.path.startswith("/ISAPI/System/deviceInfo"):
            release.wait(5)                              # sekin buyruq (asosiy yo'l band)
            return httpx.Response(200, text="<DeviceInfo/>")
        return httpx.Response(200, content=JPEG, headers={"content-type": "image/jpeg"})

    term = terminal_with(handler)
    slow = threading.Thread(target=term.info)
    slow.start()
    time.sleep(0.1)
    started = time.monotonic()
    assert term.picture("/LOCALS/pic/1.jpeg") == JPEG    # asosiy yo'l bo'shashini kutmadi
    assert time.monotonic() - started < 1.0
    release.set()
    slow.join(5)
    term.close()
