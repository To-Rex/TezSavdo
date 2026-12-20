"""«Bir marta ishlaydi, keyin ulanmay qoladi» (egasining shikoyati, 2026-12-03) — haqiqiy qurilmada topilgan sabablar.

Haqiqiy DS-K1T343EFWX V4.48.0 da ko'rilgan va har biri shu yerda qo'riqlanadi:

  * hodisa oqimi HECH QACHON ishlamagan: `__enter__` ikki marta (`AttributeError: args`), bo'lganda ham
    faqat XML o'qilardi — qurilma esa `multipart/mixed` (JSON + JPEG + yurak urishi) beradi;
  * bir nechta ip (oqim, ishlar, panel) bitta Digest holatini bo'lishib, terminal 401 qaytarardi — ko'p
    401 dan keyin IP qulflanadi («ulanmay qoldi»);
  * 403 («bu amal qo'llab-quvvatlanmaydi») «parol noto'g'ri» deb ko'rsatilardi;
  * tarix ENG ESKISIDAN o'qilardi — ko'prik o'chiq paytdagi yangi o'tishlar yo'qolardi;
  * odamlar soni doim 0;
  * soat qat'iy `CST-5:00` bilan yozilardi;
  * bitta terminalga bir nechta oqim ipi ochilardi, to'xtatilgan oqim 30 soniyagacha osilib turardi.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time

import httpx
import pytest

from mxbridge.config import ConfigStore, Settings, TerminalConfig
from mxbridge.events import EventPump
from mxbridge.hikvision import HikvisionTerminal, StreamParser, TerminalError, _ChallengeDigest

from fake_terminal import FakeTerminal, event

BOUNDARY = "MIME_boundary"


def terminal_with(handler) -> HikvisionTerminal:
    transport = httpx.MockTransport(handler)
    terminal = HikvisionTerminal("192.168.1.233", 80, "admin", "parol")
    terminal._build_client = lambda: httpx.Client(          # type: ignore[method-assign]
        base_url="http://192.168.1.233:80", transport=transport, timeout=5,
        auth=_ChallengeDigest("admin", "parol"))
    terminal._client = terminal._build_client()
    return terminal


# --------------------------------------------------------------------------- Digest: har so'rov yangi nonce


class DigestDevice:
    """Eng qat'iy qurilma modeli: har nonce BIR MARTA; eski nonce bilan kelgan so'rov — 401 (xato urinish).

    Haqiqiy terminal nonce'ni qancha qabul qilishi proshivkaga bog'liq — ko'prik eng qat'iysiga ham chidasin.
    """

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.issued: set[str] = set()
        self.used: set[str] = set()
        self.bad_auth = 0            # parol bilan kelgan, lekin rad etilgan so'rovlar (qulflash shundan)
        self.ok = 0
        self.counter = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        header = request.headers.get("authorization", "")
        with self.lock:
            if not header:
                self.counter += 1
                nonce = hashlib.md5(str(self.counter).encode()).hexdigest()
                self.issued.add(nonce)
                return httpx.Response(401, headers={
                    "WWW-Authenticate": f'Digest realm="DS", qop="auth", nonce="{nonce}"'})
            nonce = re.search(r'nonce="([^"]+)"', header).group(1)
            if nonce not in self.issued or nonce in self.used:
                self.bad_auth += 1
                return httpx.Response(401, headers={"WWW-Authenticate": 'Digest realm="DS", qop="auth", nonce="x"'})
            self.used.add(nonce)
            self.ok += 1
        return httpx.Response(200, json={"UserInfoCount": {"userNumber": 1, "bindFaceUserNumber": 0}})


def test_every_request_gets_a_fresh_challenge_so_no_stale_credentials_are_sent():
    device = DigestDevice()
    terminal = terminal_with(device)
    for _ in range(5):
        assert terminal.count_people() == 1
    assert device.ok == 5 and device.bad_auth == 0     # qurilma birorta ham xato urinish sanamadi


def test_parallel_threads_never_produce_rejected_logins():
    """Oqim, ishlar va panel bir vaqtda so'rasa ham — terminal xato urinish sanamaydi (IP qulflanmaydi)."""
    device = DigestDevice()
    terminal = terminal_with(device)
    errors: list[Exception] = []

    def work() -> None:
        for _ in range(10):
            try:
                terminal.count_people()
            except Exception as e:  # noqa: BLE001
                errors.append(e)

    threads = [threading.Thread(target=work) for _ in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    assert not errors and device.ok == 60 and device.bad_auth == 0


# --------------------------------------------------------------------------- xato kodlari va odamlar soni


def test_403_is_not_reported_as_a_wrong_password():
    body = {"statusCode": 4, "statusString": "Invalid Operation", "subStatusCode": "notSupport"}
    terminal = terminal_with(lambda r: httpx.Response(403, json=body))
    with pytest.raises(TerminalError) as e:
        terminal.info()
    assert e.value.code == "FORBIDDEN" and "parol" not in e.value.message.lower()


def test_people_count_reads_the_real_device_shape():
    real = {"UserInfoCount": {"userNumber": 1, "bindFaceUserNumber": 0, "bindCardUserNumber": 0}}
    assert terminal_with(lambda r: httpx.Response(200, json=real)).count_people() == 1


def test_forbidden_answer_still_means_the_terminal_is_online(tmp_path):
    from mxbridge.runtime import Bridge

    store = ConfigStore(tmp_path / "config.json")
    store.save(Settings(server_url="https://test.local"))
    bridge = Bridge(store)
    try:
        bridge.note_health("DS-1", error=TerminalError("terminal bu amalni rad etdi", "FORBIDDEN"))
        assert bridge.health["DS-1"]["state"] == "online"
    finally:
        bridge.close()


# --------------------------------------------------------------------------- hodisa oqimi


def _json_part(data: dict, *, length: bool = True) -> bytes:
    body = json.dumps(data).encode()
    head = f"--{BOUNDARY}\r\nContent-Type: application/json; charset=\"UTF-8\"\r\n"
    if length:
        head += f"Content-Length: {len(body)}\r\n"
    return head.encode() + b"\r\n" + body + b"\r\n"


def _jpeg_part(*, length: bool = True) -> bytes:
    body = b"\xff\xd8\xff\xe0" + bytes(range(256)) * 20 + b"\xff\xd9"
    head = f"--{BOUNDARY}\r\nContent-Type: image/jpeg\r\n"
    if length:
        head += f"Content-Length: {len(body)}\r\n"
    return head.encode() + b"\r\n" + body + b"\r\n"


FACE_EVENT = {   # haqiqiy qurilma oqimidagi shakl (2026-12-03)
    "ipAddress": "192.168.1.233", "dateTime": "2026-12-03T12:20:05+05:00", "eventType": "AccessControllerEvent",
    "AccessControllerEvent": {"majorEventType": 5, "subEventType": 75, "serialNo": 718,
                              "employeeNoString": "mx12", "name": "Ali", "currentVerifyMode": "face",
                              "picturesNumber": 1},
}
HEARTBEAT = {"ipAddress": "192.168.1.233", "dateTime": "2026-12-03T12:20:30+05:00", "eventType": "videoloss",
             "eventState": "inactive"}


def _stream_body(*, length: bool = True) -> bytes:
    return (_json_part(HEARTBEAT, length=length) + _json_part(FACE_EVENT, length=length)
            + _jpeg_part(length=length) + _json_part(HEARTBEAT, length=length))


@pytest.mark.parametrize("length", [True, False])
@pytest.mark.parametrize("size", [1, 7, 64, 100_000])
def test_multipart_stream_yields_the_face_event_only(length, size):
    """JSON hodisa olinadi; JPEG va yurak urishi tashlanadi — bo'laklar istalgan joyda kesilsa ham."""
    data = _stream_body(length=length)
    parser = StreamParser(f"multipart/mixed; boundary={BOUNDARY}")
    events = []
    for i in range(0, len(data), size):
        events += parser.feed(data[i:i + size])
    events += parser.feed(f"--{BOUNDARY}\r\n".encode())          # keyingi qism boshlanishi
    assert len(events) == 1
    item = events[0]
    assert (item["serialNo"], item["employeeNoString"], item["minor"], item["major"]) == ("718", "mx12", 75, 5)
    assert item["time"] == "2026-12-03T12:20:05+05:00" and item["currentVerifyMode"] == "face"


def test_old_xml_stream_still_works():
    xml = ("<EventNotificationAlert><dateTime>2026-12-03T10:00:00+05:00</dateTime><AccessControllerEvent>"
           "<majorEventType>5</majorEventType><subEventType>75</subEventType><serialNo>9</serialNo>"
           "<employeeNoString>mx1</employeeNoString></AccessControllerEvent></EventNotificationAlert>").encode()
    parser = StreamParser("application/xml")
    events = parser.feed(xml[:30]) + parser.feed(xml[30:])
    assert [e["serialNo"] for e in events] == ["9"]


@pytest.mark.parametrize("ctype", ["image/jpeg", "application/json"])
def test_broken_stream_does_not_grow_memory(ctype):
    """Chegarasiz axlat (rasm ham, JSON ham) buferda to'planmaydi — K1: xotira < 60 MB."""
    parser = StreamParser(f"multipart/mixed; boundary={BOUNDARY}")
    parser.feed(f"--{BOUNDARY}\r\nContent-Type: {ctype}\r\n\r\n".encode())
    for _ in range(50):
        parser.feed(b"\x00" * 100_000)                         # chegarasiz, uzunligi noma'lum axlat
        assert len(parser.buf) <= StreamParser.MAX_BUFFER + 100_000
    assert len(parser.buf) < 1000


def test_big_picture_is_skipped_without_buffering():
    """Yuz rasmi (Content-Length bilan) bo'laklab kelsa ham buferga olinmaydi; keyingi hodisa o'qiladi."""
    picture = b"\xff\xd8" + b"\x01" * 1_000_000 + b"\xff\xd9"
    data = (f"--{BOUNDARY}\r\nContent-Type: image/jpeg\r\nContent-Length: {len(picture)}\r\n\r\n".encode()
            + picture + b"\r\n" + _json_part(FACE_EVENT) + f"--{BOUNDARY}\r\n".encode())
    parser = StreamParser(f"multipart/mixed; boundary={BOUNDARY}")
    events, biggest = [], 0
    for i in range(0, len(data), 65536):
        events += parser.feed(data[i:i + 65536])
        biggest = max(biggest, len(parser.buf))
    assert [e["serialNo"] for e in events] == ["718"]
    assert biggest < 200_000


def test_stream_events_reads_the_real_device_stream():
    """Ilgari bu yerda `AttributeError: args` bo'lardi — oqim hech qachon ishlamagan."""
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/ISAPI/Event/notification/alertStream"
        return httpx.Response(200, headers={"content-type": f"multipart/mixed; boundary={BOUNDARY}"},
                              content=_stream_body())

    terminal = terminal_with(lambda r: httpx.Response(200))
    terminal._build_stream_client = lambda: httpx.Client(    # type: ignore[method-assign]
        base_url="http://192.168.1.233:80", transport=httpx.MockTransport(handler))
    events = list(terminal.stream_events())
    assert [e["serialNo"] for e in events] == ["718"]


def test_stream_auth_error_and_offline_are_reported_clearly():
    terminal = terminal_with(lambda r: httpx.Response(200))
    terminal._build_stream_client = lambda: httpx.Client(    # type: ignore[method-assign]
        base_url="http://t", transport=httpx.MockTransport(lambda r: httpx.Response(401)))
    with pytest.raises(TerminalError) as e:
        list(terminal.stream_events())
    assert e.value.code == "AUTH_FAILED"

    def down(request):
        raise httpx.ConnectError("No route to host", request=request)

    terminal._stream_client = None
    terminal._build_stream_client = lambda: httpx.Client(    # type: ignore[method-assign]
        base_url="http://t", transport=httpx.MockTransport(down))
    with pytest.raises(TerminalError) as e:
        list(terminal.stream_events())
    assert e.value.code == "TERMINAL_OFFLINE"
    assert terminal._stream_client is None                    # buzuq klient qolmadi — keyingisi toza


def test_closed_driver_stream_ends_quietly():
    def down(request):
        raise httpx.ReadError("Bad file descriptor", request=request)

    terminal = terminal_with(lambda r: httpx.Response(200))
    terminal._build_stream_client = lambda: httpx.Client(    # type: ignore[method-assign]
        base_url="http://t", transport=httpx.MockTransport(down))
    terminal.close()
    assert list(terminal.stream_events()) == []               # ataylab yopilgan — xato emas


def test_stream_has_a_silence_limit():
    """Terminal har ~25 s yurak urishi yuboradi — 90 s jimlik = o'lik ulanish (ilgari abadiy kutardi)."""
    from mxbridge.hikvision import STREAM_TIMEOUT

    assert STREAM_TIMEOUT is not None and STREAM_TIMEOUT.read is not None and 30 < STREAM_TIMEOUT.read <= 120


# --------------------------------------------------------------------------- tarix: eng yangisidan


class History:
    """`AcsEvent`: 717 yozuv, sahifada 30 tadan; `timeReverseOrder` bo'lsa eng yangisidan."""

    def __init__(self, total: int = 717) -> None:
        self.total = total
        self.requests: list[dict] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        cond = json.loads(request.content)["AcsEventCond"]
        self.requests.append(cond)
        serials = list(range(1, self.total + 1))
        if cond.get("timeReverseOrder"):
            serials.reverse()
        pos, size = cond["searchResultPosition"], min(cond["maxResults"], 30)
        page = serials[pos:pos + size]
        more = pos + size < len(serials)
        return httpx.Response(200, json={"AcsEvent": {
            "searchID": cond["searchID"], "totalMatches": len(serials), "numOfMatches": len(page),
            "responseStatusStrg": "MORE" if more else "OK",
            "InfoList": [{"major": 5, "minor": 75, "time": f"2026-12-03T10:{n % 60:02d}:00+05:00",
                          "serialNo": n, "employeeNoString": "mx1"} for n in page]}})


def test_backfill_reads_the_newest_events_after_the_cursor():
    device = History()
    events = terminal_with(device).events_since("700", limit=200)
    assert [int(e["serialNo"]) for e in events] == list(range(701, 718))   # o'sish tartibida
    assert len(device.requests) == 1 and device.requests[0]["timeReverseOrder"] is True


def test_history_without_cursor_returns_the_latest_records():
    device = History()
    events = terminal_with(device).events_since(None, limit=100)
    assert [int(e["serialNo"]) for e in events] == list(range(618, 718))
    assert len(device.requests) == 4                       # 30 + 30 + 30 + 10


def test_backfill_pages_until_the_cursor():
    device = History()
    events = terminal_with(device).events_since("600", limit=200)
    assert [int(e["serialNo"]) for e in events] == list(range(601, 718))
    assert len(device.requests) == 4


# --------------------------------------------------------------------------- soat


TIME_XML = ('<?xml version="1.0" encoding="UTF-8"?>\n<Time version="2.0" xmlns="http://www.isapi.org/ver20/XMLSchema">'
            '\n<timeMode>NTP</timeMode>\n<localTime>2026-12-03T12:14:24+05:00</localTime>'
            '\n<timeZone>CST-5:00:00</timeZone>\n</Time>')


def test_set_time_keeps_the_device_time_zone():
    sent = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(200, text=TIME_XML)
        sent["body"] = request.content.decode()
        return httpx.Response(200, text="<ResponseStatus><statusCode>1</statusCode></ResponseStatus>")

    from datetime import datetime, timedelta, timezone

    terminal_with(handler).set_time(datetime(2026, 12, 3, 12, 30, 0, tzinfo=timezone(timedelta(hours=5))))
    body = sent["body"]
    assert "<timeZone>CST-5:00:00</timeZone>" in body                  # mintaqa qurilmaniki
    assert "<localTime>2026-12-03T12:30:00+05:00</localTime>" in body
    assert "<timeMode>manual</timeMode>" in body


# --------------------------------------------------------------------------- oqim iplari


class BlockingTerminal(FakeTerminal):
    """Oqim ochiq turadi (hodisa kelmaydi) — faqat `interrupt_stream` uzadi."""

    def __init__(self, serial: str) -> None:
        super().__init__(serial=serial)
        self.open_streams = 0
        self.max_open = 0
        self.history_calls = 0
        self._cut = threading.Event()
        self._guard = threading.Lock()

    def interrupt_stream(self) -> None:
        self._cut.set()

    def close(self) -> None:
        super().close()
        self._cut.set()

    def events_since(self, after_serial, limit=100):
        self.history_calls += 1
        return []

    def stream_events(self):
        with self._guard:
            self.open_streams += 1
            self.max_open = max(self.max_open, self.open_streams)
        try:
            self._cut.wait(30)
            self._cut.clear()
            return
            yield  # noqa: B901 — generator
        finally:
            with self._guard:
                self.open_streams -= 1


def _bridge(tmp_path, monkeypatch, terminals: dict):
    from mxbridge.runtime import Bridge

    store = ConfigStore(tmp_path / "config.json")
    settings = Settings(server_url="https://test.local")
    settings.terminals = [TerminalConfig(serial=s, host="10.0.0.1", username="admin", password="p")
                          for s in terminals]
    store.save(settings)
    monkeypatch.setattr("mxbridge.runtime.driver_for",
                        lambda vendor, host, port, user, pwd, serial="": terminals[serial])
    return Bridge(store)


def test_stopping_a_pump_closes_its_stream_at_once(tmp_path, monkeypatch):
    terminal = BlockingTerminal("DS-1")
    bridge = _bridge(tmp_path, monkeypatch, {"DS-1": terminal})
    try:
        bridge.start_pumps()
        for _ in range(100):
            if terminal.open_streams:
                break
            time.sleep(0.01)
        thread = bridge._pump_threads["DS-1"]
        started = time.monotonic()
        bridge._pumps["DS-1"].stop()
        thread.join(2)
        assert not thread.is_alive() and time.monotonic() - started < 1.5      # ilgari 30 s gacha
    finally:
        bridge.close()


def test_one_stream_per_terminal_even_when_restarted(tmp_path, monkeypatch):
    terminal = BlockingTerminal("DS-1")
    bridge = _bridge(tmp_path, monkeypatch, {"DS-1": terminal})
    try:
        bridge.start_pumps()
        bridge.start_pumps()                                   # takror chaqiruv — ikkinchi ip yo'q
        for _ in range(3):
            with bridge._lock:
                pump = bridge._pumps.pop("DS-1")
            pump.stop()
            bridge.start_pumps()                               # eski ip chiqqach yangisi
            time.sleep(0.05)
        assert terminal.max_open == 1
        alive = [t for t in bridge._threads if t.is_alive() and t.name == "events-DS-1"]
        assert len(alive) == 1
    finally:
        bridge.close()


def test_history_is_filled_after_every_reconnect(tmp_path, monkeypatch):
    """Oqim uzilsa — qayta ulanishdan oldin tarix o'qiladi (uzilish paytidagi kirishlar yo'qolmaydi)."""
    monkeypatch.setattr("mxbridge.events.backoff", lambda attempt, low, high: 0.01)
    terminal = BlockingTerminal("DS-1")
    bridge = _bridge(tmp_path, monkeypatch, {"DS-1": terminal})
    try:
        bridge.start_pumps()
        for _ in range(3):
            for _ in range(200):
                if terminal.open_streams:
                    break
                time.sleep(0.01)
            terminal.interrupt_stream()                        # uzilish
            time.sleep(0.05)
        for _ in range(200):
            if terminal.history_calls >= 3:
                break
            time.sleep(0.01)
        assert terminal.history_calls >= 3
    finally:
        bridge.close()


def test_pump_wait_wakes_up_when_stopped():
    pump = EventPump(FakeTerminal(), store=None)              # type: ignore[arg-type]
    threading.Timer(0.05, pump.stop).start()
    started = time.monotonic()
    assert pump.wait(30) is True and time.monotonic() - started < 1.0


def test_events_from_the_fake_still_flow(tmp_path, monkeypatch):
    """Oddiy holat o'zgarmagan: hodisa navbatga tushadi."""
    terminal = FakeTerminal(serial="DS-1", events=[event(5, "mx3")])
    bridge = _bridge(tmp_path, monkeypatch, {"DS-1": terminal})
    try:
        bridge.start_pumps()
        for _ in range(200):
            if bridge.events.count():
                break
            time.sleep(0.01)
        assert bridge.events.count() == 1
    finally:
        bridge.close()
