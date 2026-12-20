"""Terminal boshqaruvi — eshik, tarix, notanishlar, jadval (2026-12-03).

Modul **haqiqiy qurilma** bilan tekshirilgan (DS-K1T343EFWX V4.48.0):

    eshik ochish  PUT + XML              200 ✅
    tarix         POST AcsEvent          429 yozuv ✅
    imkoniyatlar  GET System/capabilities 106 bayroq ✅
    jadval        GET UserRightWeekPlanCfg ✅

Testlar tarmoqqa chiqmaydi: drayver soxta (`FakeDriver`). Bu yerda **mantiq** qo'riqlanadi —
natija turlari (`PASS`/`DENIED`), notanishlarni ajratish, xato = natija (500 emas).
"""
from __future__ import annotations

from mxbridge import control


class TerminalError(Exception):
    def __init__(self, message="xato", code="FAILED"):
        super().__init__(message)
        self.message = message
        self.code = code


class FakeDriver:
    """Hikvision drayverining kerakli qismi."""

    def __init__(self, *, events=None, fail=None):
        self.opened = []
        self._events = events or []
        self._fail = fail or {}
        self._time = "2026-12-03T09:00:00+05:00"

    def open_door(self, *, door=1):
        if "open_door" in self._fail:
            raise TerminalError(self._fail["open_door"], "DOOR_UNSUPPORTED")
        self.opened.append(door)

    def info(self):
        if "info" in self._fail:
            raise TerminalError()
        return type("I", (), {"model": "DS-K1T343EFWX", "serial": "DS-TEST",
                              "firmware": "V4.48.0", "name": "Access Controller"})()

    def device_time(self):
        return self._time

    def count_people(self):
        return 3

    def capabilities(self):
        return {"isSupportReboot": True, "isSupportSnapshot": True, "boshqa": True}

    def face_libs(self):
        return [{"id": "1", "type": "blackFD", "name": ""}]

    def events_since(self, after, limit=100):
        if "events" in self._fail:
            raise TerminalError(self._fail["events"])     # matn muhim: panelda ko'rsatiladi
        return self._events

    def week_plan(self, plan=1):
        return {"enable": True, "days": [
            {"week": "Monday", "enable": True,
             "TimeSegment": {"beginTime": "08:00:00", "endTime": "22:00:00"}},
        ]}

    def set_week_plan(self, plan, days, enable=True):
        self.written = {"plan": plan, "days": days, "enable": enable}
        if "plan" in self._fail:
            raise TerminalError(self._fail["plan"], "PLAN_FAILED")

    def reboot(self):
        self.rebooted = True

    def set_time(self, when=None):
        self.synced = when


# --------------------------------------------------------------------------- eshik


def test_open_door_is_reported():
    driver = FakeDriver()
    out = control.open_door(driver)
    assert out["ok"] is True and driver.opened == [1]


def test_open_door_failure_is_a_result_not_an_exception():
    """Terminal yo'lini bermasa — `ok: false`, ko'prik buzilmaydi."""
    driver = FakeDriver(fail={"open_door": "qurilma qo'llamaydi"})
    out = control.open_door(driver)
    assert out["ok"] is False
    assert out["code"] == "DOOR_UNSUPPORTED" and "qo'llamaydi" in out["error"]


# --------------------------------------------------------------------------- holat


def test_status_collects_what_the_panel_shows():
    info = control.status(FakeDriver())
    assert info["ok"] is True
    assert (info["model"], info["serial"], info["users"]) == ("DS-K1T343EFWX", "DS-TEST", 3)
    assert info["device_time"].startswith("2026-12-03")
    # faqat panelga kerakli imkoniyatlar
    assert set(info["supports"]) == {"isSupportReboot", "isSupportSnapshot"}


def test_status_survives_one_broken_field():
    """Bitta so'rov ishlamasa qolgani ko'rinadi — butun holat yo'qolmaydi."""
    class Half(FakeDriver):
        def info(self):
            raise TerminalError("info yo'q")

        def device_time(self):
            raise TerminalError("soat yo'q")

    info = control.status(Half())
    assert info["ok"] is True and info["users"] == 3
    assert info["device_time"] == "" and "info_error" in info


def test_face_libs_lists_black_fd():
    out = control.face_libs(FakeDriver())
    assert out["ok"] is True and out["libs"][0]["type"] == "blackFD"


# --------------------------------------------------------------------------- tarix


def _event(minor, *, employee="mx5", mode="face", serial="1", time="2026-12-03T08:00:00+05:00"):
    return {"major": 5, "minor": minor, "time": time, "serialNo": serial,
            "employeeNoString": employee, "currentVerifyMode": mode}


def test_history_maps_result_and_kind():
    driver = FakeDriver(events=[_event(75), _event(76, employee="", serial="2"),
                                _event(1, employee="mx9", mode="card", serial="3")])
    out = control.history(driver)
    assert out["ok"] is True
    results = [(e["result"], e["kind"], e["stranger"]) for e in out["events"]]
    assert results[0] == ("PASS", "FACE", False)          # 75 — yuz bilan o'tdi
    assert results[1] == ("DENIED", "", True)             # notanish — employee bo'sh
    assert results[2] == ("PASS", "CARD", False)          # 1 — karta bilan o'tdi


def test_door_events_are_not_people():
    """21/22 — qulf ochildi / yopildi (har o'tishdan keyin bo'ladi). Ular «notanish yuz» EMAS."""
    driver = FakeDriver(events=[_event(21, employee="", serial="1"), _event(22, employee="", serial="2")])
    out = control.history(driver)
    assert [(e["result"], e["stranger"], e["person"]) for e in out["events"]] == [
        ("DOOR", False, False), ("DOOR", False, False)]
    assert control.strangers(driver)["strangers"] == []


def test_panel_and_server_read_the_same_table():
    """Panel tarixi va serverga ketadigan tashrif bitta jadvaldan: biri «o'tdi» desa, ikkinchisi ham."""
    from mxbridge.events import classify

    for minor, employee, panel, server in [(75, "mx5", "PASS", "FACE_OK"), (1, "mx5", "PASS", "CARD_OK"),
                                           (76, "mx5", "DENIED", "FACE_DENIED"), (76, "", "DENIED", "STRANGER"),
                                           (21, "", "DOOR", None), (22, "", "DOOR", None),
                                           (999, "mx5", "UNKNOWN", None)]:
        event = _event(minor, employee=employee, mode="card" if minor == 1 else "face")
        assert control.history(FakeDriver(events=[event]))["events"][0]["result"] == panel, minor
        assert classify(event) == server, minor


def test_history_is_newest_first():
    driver = FakeDriver(events=[_event(75, serial="1", time="2026-12-03T08:00:00+05:00"),
                                _event(75, serial="2", time="2026-12-03T09:00:00+05:00")])
    out = control.history(driver)
    assert [e["serial_no"] for e in out["events"]] == ["2", "1"]


def test_unknown_minor_is_shown_not_hidden():
    """Yangi proshivka kodi — yozuv baribir ko'rinadi (`UNKNOWN`), yashirilmaydi."""
    out = control.history(FakeDriver(events=[_event(999)]))
    assert out["events"][0]["result"] == "UNKNOWN"


def test_history_ignores_other_major_types():
    """Kirish nazorati emas (alarm va boshqa) — ro'yxatga tushmaydi."""
    event = {"major": 2, "minor": 1, "time": "2026-12-03T08:00:00+05:00", "serialNo": "1"}
    out = control.history(FakeDriver(events=[event]))
    assert out["events"] == []


def test_history_failure_returns_empty_list():
    out = control.history(FakeDriver(fail={"events": "terminal o'chiq"}))
    assert out["ok"] is False and out["events"] == []


# --------------------------------------------------------------------------- notanishlar


def test_strangers_are_events_without_a_person():
    driver = FakeDriver(events=[
        _event(75, employee="mx5", serial="1"),                  # a'zo — kirmaydi
        _event(21, employee="", serial="2"),                     # qulf ochildi — odam emas, kirmaydi
        _event(76, employee="", serial="3"),                     # notanish yuz (mos kelmadi)
        _event(9, employee="", serial="4", mode="card"),         # notanish karta
    ])
    out = control.strangers(driver)
    assert out["ok"] is True
    assert sorted(e["serial_no"] for e in out["strangers"]) == ["3", "4"]
    assert out["denied"] == 2


def test_strangers_respects_the_limit():
    driver = FakeDriver(events=[_event(76, employee="", serial=str(i)) for i in range(20)])
    out = control.strangers(driver, limit=5)
    assert len(out["strangers"]) == 5


# --------------------------------------------------------------------------- jadval


def test_schedule_reads_the_segments():
    out = control.schedule(FakeDriver())
    assert out["ok"] is True
    day = out["days"][0]
    assert (day["week"], day["begin"], day["end"]) == ("Monday", "08:00:00", "22:00:00")


def test_schedule_write_normalises_the_time():
    """`HH:MM` kelsa `HH:MM:SS` ga to'ldiriladi — terminal shu shaklni kutadi."""
    driver = FakeDriver()
    out = control.set_schedule(driver, days=[{"week": "Monday", "begin": "08:00",
                                              "end": "22:00", "enabled": True}])
    assert out["ok"] is True
    seg = driver.written["days"][0]["TimeSegment"]
    assert (seg["beginTime"], seg["endTime"]) == ("08:00:00", "22:00:00")


def test_schedule_write_needs_at_least_one_day():
    out = control.set_schedule(FakeDriver(), days=[])
    assert out["ok"] is False and out["code"] == "PLAN_EMPTY"


def test_schedule_write_failure_is_reported():
    out = control.set_schedule(FakeDriver(fail={"plan": "qurilma rad etdi"}),
                              days=[{"week": "Monday"}])
    assert out["ok"] is False and "rad etdi" in out["error"]


# --------------------------------------------------------------------------- qo'shimcha


def test_reboot_and_time_are_reported():
    driver = FakeDriver()
    assert control.reboot(driver)["ok"] is True and driver.rebooted is True
    assert control.sync_time(driver)["ok"] is True and driver.synced is not None


# --------------------------------------------------------------------------- xato matni (2026-12-03)

def test_network_error_is_explained_not_blamed_on_the_password():
    """Terminal tarmoqda bo'lmasa — panel aniq sabab aytadi, «parol» haqida gapirmaydi."""
    driver = FakeDriver(fail={"events": "terminalga ulanib bo'lmadi: [Errno 65] No route to host"})
    out = control.history(driver)
    assert out["ok"] is False
    assert "parol" not in out["error"].lower(), out["error"]
    assert "javob bermayapti" in out["error"]


def test_door_network_error_is_explained():
    driver = FakeDriver(fail={"open_door": "ReadError: [Errno 9] Bad file descriptor"})
    out = control.open_door(driver)
    assert out["ok"] is False and "javob bermayapti" in out["error"]


def test_real_device_rejection_keeps_its_own_text():
    """Qurilma o'z sababini aytsa (masalan «qurilma qo'llamaydi») — o'sha matn qoladi."""
    driver = FakeDriver(fail={"open_door": "qurilma bu amalni qo'llamaydi"})
    out = control.open_door(driver)
    assert "qo'llamaydi" in out["error"]
