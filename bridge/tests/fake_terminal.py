"""Soxta terminal — ISAPI simulyatori (K36).

Testlar haqiqiy qurilmaga ulanmaydi. Simulyator Hikvision javoblarini **taxminiy** shaklda beradi;
0-bosqichda yozib olingan haqiqiy javoblar bilan bu fayl yangilanadi (docs 3-bo'lim).
"""
from __future__ import annotations

from datetime import datetime

from mxbridge.hikvision import DeviceInfo, Person, TerminalError

DEVICE_XML = """<?xml version="1.0" encoding="UTF-8"?>
<DeviceInfo xmlns="http://www.hikvision.com/ver20/XMLSchema">
<deviceName>Entrance</deviceName>
<model>DS-K1T343EFWX</model>
<serialNumber>{serial}</serialNumber>
<firmwareVersion>V4.48.0</firmwareVersion>
</DeviceInfo>"""


class FakeTerminal:
    """`TerminalDriver` interfeysini bajaradi, lekin xotirasida ishlaydi."""

    def __init__(self, serial: str = "DS-K1T343EFWX0001", people: dict | None = None,
                 *, fail_face: bool = False, events: list[dict] | None = None) -> None:
        self.serial = serial
        self.people: dict[str, dict] = dict(people or {})
        self.faces: dict[str, bytes] = {}
        self.fail_face = fail_face
        self.calls: list[tuple] = []
        self.events = list(events or [])
        self.closed = False
        self.pictures: dict[str, bytes] = {}          # hodisa raqami → surat (terminal saqlagan)
        self.picture_error: Exception | None = None

    # -- ma'lumot

    def close(self) -> None:
        self.closed = True

    def info(self):
        return DeviceInfo(model="DS-K1T343EFWX", serial=self.serial, firmware="V4.48.0", name="Entrance")

    def count_people(self) -> int:
        self.calls.append(("count",))
        return len(self.people)

    def list_people(self, limit: int = 500, search: str = "") -> list:
        out = []
        for employee_no, item in self.people.items():
            if search and employee_no != search:
                continue
            out.append(Person(employee_no=employee_no, name=item.get("name", ""),
                              begin=item.get("begin"), end=item.get("end")))
        return out[:limit]

    # -- yozish

    def upsert_person(self, employee_no: str, name: str, *, begin=None, end=None) -> None:
        self.calls.append(("upsert", employee_no, begin, end))
        self.people[employee_no] = {"name": name, "begin": begin, "end": end}

    def close_person(self, employee_no: str, name: str = "") -> None:
        self.calls.append(("close", employee_no))
        item = self.people.get(employee_no, {"name": name})
        item["end"] = datetime(2020, 1, 2)
        self.people[employee_no] = item

    def delete_person(self, employee_no: str) -> None:
        self.calls.append(("delete", employee_no))
        self.people.pop(employee_no, None)
        self.faces.pop(employee_no, None)

    # -- rasm

    def set_face(self, employee_no: str, jpeg: bytes) -> None:
        self.calls.append(("face", employee_no, len(jpeg)))
        if self.fail_face:
            raise TerminalError("yuz aniqlanmadi", "PHOTO_REJECTED")
        self.faces[employee_no] = jpeg

    def delete_face(self, employee_no: str) -> None:
        self.calls.append(("face_delete", employee_no))
        self.faces.pop(employee_no, None)

    def capture_face(self) -> bytes:
        return b"\xff\xd8\xff\xe0fakejpeg"

    # -- hodisalar

    def stream_events(self):
        self.calls.append(("stream",))
        for event in self.events:
            yield event
        # oqim tugadi (uzilish kabi) — chaqiruvchi qayta ulanadi

    def events_since(self, after_serial: str | None, limit: int = 100) -> list[dict]:
        self.calls.append(("history", after_serial))
        if not after_serial:
            return self.events[:limit]
        floor = int(after_serial)
        return [e for e in self.events if int(e.get("serialNo", 0)) > floor][:limit]

    def set_time(self, when=None) -> None:
        self.calls.append(("set_time", when))

    # -- hodisa surati

    def picture(self, path: str) -> bytes:
        self.calls.append(("picture", path))
        serial = path.rsplit("/", 1)[-1].split(".")[0]
        if serial not in self.pictures:
            raise TerminalError("surat yo'q", "PICTURE_INVALID", status=404)
        return self.pictures[serial]

    def event_picture(self, serial_no: str):
        self.calls.append(("event_picture", str(serial_no)))
        if self.picture_error is not None:
            raise self.picture_error
        return self.pictures.get(str(serial_no))


def event(serial_no: int, employee_no: str = "mx1", major: int = 5, minor: int = 75,
          time: str = "2026-12-02T10:00:00+05:00") -> dict:
    return {"serialNo": str(serial_no), "employeeNoString": employee_no, "time": time,
            "major": major, "minor": minor, "cardNo": "", "name": "", "currentVerifyMode": "face"}
