"""Ish davri, qayta ulanish, buyruqlar va qidiruv — 2026-12-02 tuzatishlari.

Har test bitta topilgan muammoni qo'riqlaydi:

  * ko'prik seriya raqamini serverga yubormasdi — bog'lab bo'lmasdi;
  * saytdan «Qayta ishga tushirish» yoki kalit bekor qilinishi dasturni butunlay to'xtatardi;
  * buyruq javobida `request_id` yo'q edi (TEST_TERMINAL) — sayt natijani ko'rmasdi;
  * CAPTURE umuman bajarilmasdi;
  * vaqtinchalik xato (terminal o'chiq) ishni «bajarildi» qilib qo'yardi — odam terminalga tushmasdi;
  * rasm har ishda qayta yuklanardi (K23);
  * bitta 401 javobi parollarni o'chirib yuborardi.
"""
from __future__ import annotations

from fake_terminal import FakeTerminal
from mxbridge.discover import FoundTerminal, parse_sadp
from mxbridge.hikvision import TerminalError
from mxbridge.service import Supervisor
from test_runtime import make_bridge


# --------------------------------------------------------------------------- bog'lanish


def test_enroll_reports_terminals_seen_on_the_network(tmp_path, fake_server):
    bridge, _ = make_bridge(tmp_path, fake_server)
    bridge.settings.terminals = []
    bridge.discover_fn = lambda timeout=3.0: [FoundTerminal(serial="DS-K1T343EFWX20230101AB1234567",
                                                            host="192.168.1.233", model="DS-K1T343EFWX")]
    try:
        bridge.enroll_once()
    finally:
        bridge.close()
    sent = fake_server.enrolled["serials"]
    assert [t["serial"] for t in sent] == ["DS-K1T343EFWX20230101AB1234567"]
    assert sent[0]["host"] == "192.168.1.233"


def test_taken_uid_is_replaced(tmp_path, fake_server):
    fake_server.uid_taken = True
    bridge, _ = make_bridge(tmp_path, fake_server)
    try:
        bridge.settings.bridge_uid = "eski-raqam-123"
        bridge.settings.enroll_secret = ""
        assert bridge.enroll_once() is False
        assert bridge.settings.bridge_uid == ""          # keyingi urinishda yangi raqam yaratiladi
        bridge.enroll_once()
    finally:
        bridge.close()
    assert fake_server.enrolled["uid"] and fake_server.enrolled["uid"] != "eski-raqam-123"


def test_single_401_does_not_wipe_the_key(tmp_path, fake_server):
    """Bitta xato javob kalit va parollarni o'chirmasin — avval qayta tekshiriladi."""
    bridge, _ = make_bridge(tmp_path, fake_server, linked=True)
    try:
        bridge._on_revoked()                             # server hozir kalitni taniydi
    finally:
        bridge.close()
    assert bridge.settings.work_key == "mxfb_live_ok"
    assert bridge.settings.terminals[0].password == "p"
    assert fake_server.heartbeats == 1


# --------------------------------------------------------------------------- davr va to'xtash


def test_supervisor_starts_a_new_cycle_after_a_normal_end():
    calls = []
    stop = {"now": False}

    def run_once():
        calls.append(1)
        if len(calls) == 3:
            stop["now"] = True

    Supervisor(run_once, sleep=lambda s: None, should_stop=lambda: stop["now"]).loop()
    assert len(calls) == 3                              # RESTART / uzishdan keyin dastur o'chib qolmaydi


def test_restart_command_reopens_everything(tmp_path, fake_server):
    bridge, _ = make_bridge(tmp_path, fake_server, linked=True)
    try:
        before = bridge._gen
        reply = bridge.handle_command({"type": "RESTART", "request_id": "r-restart"})
        assert reply["ok"] and reply["request_id"] == "r-restart"
        assert bridge._stop.is_set()
        assert bridge._begin_cycle() is True
        assert bridge._gen == before + 1 and not bridge._stop.is_set()
    finally:
        bridge.close()


def test_shutdown_stops_for_good(tmp_path, fake_server):
    bridge, _ = make_bridge(tmp_path, fake_server, linked=True)
    try:
        bridge.request_shutdown()
        assert bridge._begin_cycle() is False
        assert bridge.shutting_down
    finally:
        bridge.close()


# --------------------------------------------------------------------------- buyruqlar


def test_every_command_reply_carries_its_request_id(tmp_path, fake_server):
    bridge, _ = make_bridge(tmp_path, fake_server, linked=True)
    try:
        reply = bridge.handle_command({"type": "TEST_TERMINAL", "request_id": "r-test",
                                       "payload": {"serial": "DS-1"}})
    finally:
        bridge.close()
    assert reply["request_id"] == "r-test"
    assert reply["ok"] is True and reply["serial"] == "DS-1"


def test_capture_uploads_the_photo(tmp_path, fake_server):
    bridge, _ = make_bridge(tmp_path, fake_server, linked=True)
    try:
        reply = bridge._run_command({"type": "CAPTURE", "request_id": "r-cap",
                                     "payload": {"serial": "DS-1", "customer_id": 3}})
    finally:
        bridge.close()
    assert reply["ok"] is True and reply["request_id"] == "r-cap"
    assert "r-cap" in fake_server.captures


def test_fallback_cycle_runs_jobs_and_commands_over_http(tmp_path, fake_server):
    """WebSocket ishlamasa ham ishlar va buyruqlar oddiy HTTP bilan bajariladi (B29)."""
    terminal = FakeTerminal(serial="DS-1")
    bridge, _ = make_bridge(tmp_path, fake_server, linked=True, terminals={"DS-1": terminal})
    fake_server.jobs = [{"terminal": "DS-1", "type": "UPSERT", "employee_no": "mx3", "rev": 1, "name": "Ali"}]
    fake_server.commands = [{"type": "TEST_TERMINAL", "request_id": "r-1", "payload": {"serial": "DS-1"}}]
    try:
        bridge._fallback_cycle()
    finally:
        bridge.close()
    assert "mx3" in terminal.people
    by_request = {a.get("request_id"): a for a in fake_server.acked if a.get("request_id")}
    assert by_request["r-1"]["ok"] is True
    assert any(a.get("employee_no") == "mx3" and a["ok"] for a in fake_server.acked)


# --------------------------------------------------------------------------- ishlar


def test_offline_terminal_job_is_retried_not_marked_done(tmp_path, fake_server):
    terminal = FakeTerminal(serial="DS-1")

    def offline(*args, **kwargs):
        raise TerminalError("terminalga ulanib bo'lmadi", "TERMINAL_OFFLINE")

    terminal.upsert_person = offline                    # type: ignore[assignment]
    bridge, _ = make_bridge(tmp_path, fake_server, linked=True, terminals={"DS-1": terminal})
    try:
        results = bridge.run_jobs([{"terminal": "DS-1", "type": "UPSERT", "employee_no": "mx3", "rev": 4}])
    finally:
        bridge.close()
    assert results[0]["ok"] is False and results[0]["retry"] is True


def test_unconfigured_terminal_job_waits_for_setup(tmp_path, fake_server):
    bridge, _ = make_bridge(tmp_path, fake_server, linked=True)
    try:
        results = bridge.run_jobs([{"terminal": "DS-NEW", "type": "UPSERT", "employee_no": "mx1", "rev": 1}])
    finally:
        bridge.close()
    assert results[0]["code"] == "TERMINAL_NOT_FOUND" and results[0]["retry"] is True


def test_photo_is_uploaded_once_across_batches(tmp_path, fake_server):
    """K23 — rasm faqat versiyasi o'zgarganda; bajaruvchi ishlar to'plamlari orasida eslab qoladi."""
    fake_server.photos[3] = b"\xff\xd8jpeg"
    terminal = FakeTerminal(serial="DS-1")
    bridge, _ = make_bridge(tmp_path, fake_server, linked=True, terminals={"DS-1": terminal})
    job = {"terminal": "DS-1", "type": "UPSERT", "employee_no": "mx3", "name": "Ali", "photo_version": "v1"}
    try:
        bridge.run_jobs([{**job, "rev": 1}])
        bridge.run_jobs([{**job, "rev": 2}])            # muddat o'zgardi, rasm o'sha
        bridge.handle_command({"type": "RESYNC", "request_id": "r-rs"})
        bridge.run_jobs([{**job, "rev": 3}])            # to'liq qayta sinxron — rasm qaytadan
    finally:
        bridge.close()
    assert [c[0] for c in terminal.calls].count("face") == 2


def test_acks_go_out_in_chunks(tmp_path, fake_server):
    terminal = FakeTerminal(serial="DS-1")
    bridge, _ = make_bridge(tmp_path, fake_server, linked=True, terminals={"DS-1": terminal})
    sent: list[int] = []
    jobs = [{"terminal": "DS-1", "type": "UPSERT", "employee_no": f"mx{n}", "rev": 1} for n in range(1, 46)]
    try:
        bridge.run_jobs(jobs, ack=lambda chunk: sent.append(len(chunk)))
    finally:
        bridge.close()
    assert sent == [20, 20, 5]


# --------------------------------------------------------------------------- qidiruv (SADP)


def test_sadp_probe_match_is_parsed():
    xml = ('<?xml version="1.0" encoding="UTF-8"?><ProbeMatch><Uuid>X</Uuid><Types>inquiry</Types>'
           '<DeviceType>DS-K1T343EFWX</DeviceType><DeviceDescription>DS-K1T343EFWX</DeviceDescription>'
           '<DeviceSN>DS-K1T343EFWX20230101AB1234567</DeviceSN><HttpPort>80</HttpPort>'
           '<IPv4Address>192.168.1.233</IPv4Address><SoftwareVersion>V4.48.0build240101</SoftwareVersion>'
           '</ProbeMatch>').encode()
    fields = parse_sadp(xml)
    assert fields["serial"] == "DS-K1T343EFWX20230101AB1234567"
    assert fields["host"] == "192.168.1.233"
    assert fields["model"] == "DS-K1T343EFWX"
    assert fields["firmware"].startswith("V4.48.0")


def test_own_probe_is_not_a_terminal():
    """Qidiruv so'rovimiz multicast orqali o'zimizga ham qaytadi — u terminal emas."""
    assert parse_sadp(b'<?xml version="1.0"?><Probe><Uuid>A</Uuid><Types>inquiry</Types></Probe>') == {}


# --------------------------------------------------------------------------- tekshiruvdan keyin (2026-12-02)


def test_offline_terminal_is_tried_once_per_batch(tmp_path, fake_server):
    """Bitta o'chiq terminal: birinchi ishdan keyin qolganiga urinilmaydi (soatlab kutmaydi)."""
    terminal = FakeTerminal(serial="DS-1")
    tries = []

    def offline(*args, **kwargs):
        tries.append(1)
        raise TerminalError("javob yo'q", "TERMINAL_OFFLINE")

    terminal.upsert_person = offline                    # type: ignore[assignment]
    bridge, _ = make_bridge(tmp_path, fake_server, linked=True, terminals={"DS-1": terminal})
    jobs = [{"terminal": "DS-1", "type": "UPSERT", "employee_no": f"mx{n}", "rev": 1} for n in range(1, 51)]
    try:
        results = bridge.run_jobs(jobs)
    finally:
        bridge.close()
    assert len(tries) == 1
    assert all(r["retry"] and r["code"] == "TERMINAL_OFFLINE" for r in results)
    assert len(results) == 50


def test_job_queue_keeps_only_the_latest_per_person():
    from mxbridge.runtime import JobQueue

    q = JobQueue()
    q.put([{"terminal": "DS-1", "employee_no": "mx1", "rev": 3, "type": "UPSERT"}])
    q.put([{"terminal": "DS-1", "employee_no": "mx1", "rev": 3, "type": "UPSERT"},     # qayta yuborildi
           {"terminal": "DS-1", "employee_no": "mx1", "rev": 2, "type": "CLOSE"},      # eskisi — e'tiborsiz
           {"terminal": "DS-1", "employee_no": "mx2", "rev": 1, "type": "UPSERT"}])
    items = q.take(timeout=0.01)
    assert sorted((i["employee_no"], i["rev"]) for i in items) == [("mx1", 3), ("mx2", 1)]
    assert q.take(timeout=0.01) == []


def test_jobs_message_runs_on_the_job_thread(tmp_path, fake_server):
    """WebSocket dan kelgan ishlar alohida ipda — o'qish to'xtamaydi, natija HTTP bilan tasdiqlanadi."""
    import time as _time

    terminal = FakeTerminal(serial="DS-1")
    bridge, _ = make_bridge(tmp_path, fake_server, linked=True, terminals={"DS-1": terminal})
    try:
        bridge._on_message(None, {"type": "jobs", "jobs": [
            {"terminal": "DS-1", "type": "UPSERT", "employee_no": "mx3", "rev": 1, "name": "Ali"}]})
        deadline = _time.monotonic() + 3
        while _time.monotonic() < deadline and not fake_server.acked:
            _time.sleep(0.02)
    finally:
        bridge.close()
    assert "mx3" in terminal.people
    assert fake_server.acked and fake_server.acked[0]["ok"] is True


def test_photo_server_error_is_retried_not_done(tmp_path, fake_server):
    """Rasmni olib bo'lmasa (server 5xx) — odam yuzsiz «bajarildi» bo'lib qolmaydi."""
    import httpx

    terminal = FakeTerminal(serial="DS-1")
    bridge, _ = make_bridge(tmp_path, fake_server, linked=True, terminals={"DS-1": terminal})
    original = fake_server.handler

    def broken(request: httpx.Request) -> httpx.Response:
        if "/bridge/photos/" in request.url.path:
            return httpx.Response(503, json={"error": {"code": "PHOTO_UNAVAILABLE"}})
        return original(request)

    bridge.client._http = httpx.Client(base_url="https://test.local", transport=httpx.MockTransport(broken),
                                       timeout=5)
    try:
        results = bridge.run_jobs([{"terminal": "DS-1", "type": "UPSERT", "employee_no": "mx3", "rev": 1,
                                    "photo_version": "v1"}])
    finally:
        bridge.close()
    assert results[0]["ok"] is False and results[0]["code"] == "PHOTO_UNAVAILABLE" and results[0]["retry"]


def test_reconfigure_stops_the_old_event_stream(tmp_path, fake_server):
    from mxbridge.events import EventPump

    bridge, _ = make_bridge(tmp_path, fake_server, linked=True)
    try:
        pump = EventPump(FakeTerminal(serial="DS-1"), bridge.events, "IN")
        bridge._pumps["DS-1"] = pump
        bridge.handle_command({"type": "CONFIGURE_TERMINAL", "request_id": "r",
                               "payload": {"serial": "DS-1", "host": "10.0.0.5"}})
        assert pump.stopped is True
        other = EventPump(FakeTerminal(serial="DS-2"), bridge.events, "IN")
        bridge._pumps["DS-2"] = other
        bridge.unlink()
        assert other.stopped is True
    finally:
        bridge.close()
