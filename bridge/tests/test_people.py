"""Terminaldagi odamlar — panel «Odamlar» tabi va saytdagi solishtirish (egasining talabi, 2026-12-03).

Haqiqiy DS-K1T343EFWX: `UserInfo/Search` har yozuvda `faceURL`, `numOfFace` / `numOfFP` / `numOfCard`, `Valid`
va `password` ham beradi — parol HECH QACHON olinmaydi; bir so'rovda ko'pi bilan 30 kishi; `fuzzySearch` ism
bo'yicha ishlaydi; bitta odam `EmployeeNoList` bilan topiladi.
"""
from __future__ import annotations

import base64
import json

import httpx

from mxbridge import control, ui
from mxbridge.hikvision import HikvisionTerminal

JPEG = b"\xff\xd8\xff\xe0" + b"\x02" * 500 + b"\xff\xd9"


def person(n: int, **extra) -> dict:
    return {"employeeNo": str(n) if n < 1000 else f"mx{n}", "name": f"Odam {n}", "userType": "normal",
            "Valid": {"enable": True, "beginTime": "2026-12-01T00:00:00", "endTime": "2036-11-30T23:59:59"},
            "numOfFace": 1, "numOfFP": 0, "numOfCard": 0, "password": "MAXFIY-123",
            "faceURL": f"http://192.168.1.233/LOCALS/pic/enrlFace/0/{n:010d}.jpg@WEB0", **extra}


class Device:
    """`UserInfo/Search` simulyatori: 30 tadan sahifa, `fuzzySearch`, `EmployeeNoList`."""

    def __init__(self, people: list[dict]) -> None:
        self.people = people
        self.conds: list[dict] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path.startswith("/LOCALS/"):
            return httpx.Response(200, content=JPEG, headers={"content-type": "image/jpeg"})
        cond = json.loads(request.content)["UserInfoSearchCond"]
        self.conds.append(cond)
        rows = self.people
        if cond.get("fuzzySearch"):
            rows = [p for p in rows if cond["fuzzySearch"].lower() in p["name"].lower()]
        wanted = cond.get("EmployeeNoList") or cond.get("employeeNoList")
        if wanted:
            rows = [p for p in rows if p["employeeNo"] in {w["employeeNo"] for w in wanted}]
        pos, size = cond["searchResultPosition"], min(cond["maxResults"], 30)
        page = rows[pos:pos + size]
        return httpx.Response(200, json={"UserInfoSearch": {
            "searchID": cond["searchID"], "totalMatches": len(rows), "numOfMatches": len(page),
            "responseStatusStrg": "MORE" if pos + size < len(rows) else "OK", "UserInfo": page}})


def terminal_with(handler) -> HikvisionTerminal:
    transport = httpx.MockTransport(handler)
    term = HikvisionTerminal("192.168.1.233", 80, "admin", "parol")
    term._build_client = lambda: httpx.Client(base_url="http://192.168.1.233:80", transport=transport, timeout=5)
    term._client = term._build_client()
    return term


def test_page_has_what_the_panel_needs_and_never_the_password():
    device = Device([person(1), person(1532)])
    page = terminal_with(device).people_page(0, 30)
    assert page["total"] == 2 and page["more"] is False
    first = page["people"][0]
    assert first == {"employee_no": "1", "name": "Odam 1", "begin": "2026-12-01T00:00:00",
                     "end": "2036-11-30T23:59:59", "enabled": True, "faces": 1, "fingerprints": 0, "cards": 0,
                     "user_type": "normal", "face": "/LOCALS/pic/enrlFace/0/0000000001.jpg@WEB0"}
    assert "MAXFIY-123" not in json.dumps(page)


def test_pages_search_and_roster():
    device = Device([person(n) for n in range(1, 76)])
    term = terminal_with(device)
    first = term.people_page(0, 50)
    assert len(first["people"]) == 30 and first["more"] is True and first["total"] == 75   # terminal chegarasi
    assert term.people_page(0, 30, search="odam 7")["total"] == 7                          # 7, 70–75
    assert device.conds[-1]["fuzzySearch"] == "odam 7"
    roster = term.roster()
    assert [r["employee_no"] for r in roster] == [str(n) for n in range(1, 76)]
    ids = {c["searchID"] for c in device.conds[-3:]}
    assert len(ids) == 1                                       # bitta qidiruv sahifalab


def test_single_face_is_fetched_by_number():
    term = terminal_with(Device([person(1), person(2, faceURL="")]))
    assert term.face("1") == JPEG
    assert term.face("2") is None                              # yuzi yo'q
    assert term.face("404") is None                            # terminalda yo'q


def test_control_marks_our_members_and_sends_compact_roster():
    term = terminal_with(Device([person(1), person(1532)]))
    page = control.people(term, position=0, limit=30)
    assert [(p["employee_no"], p["ours"]) for p in page["people"]] == [("1", False), ("mx1532", True)]
    roster = control.roster(term)
    assert roster["total"] == 2 and roster["people"][1]["ours"] is True
    assert "face" not in roster["people"][0] and roster["people"][0]["has_face"] is True   # yo'l saytga ketmaydi
    face = control.face(term, "1")
    assert face["ok"] and base64.b64decode(face["face"]) == JPEG
    missing = control.face(term, "404")
    assert missing["ok"] is False and missing["code"] == "FACE_NOT_FOUND"


def test_unreachable_terminal_gives_a_clear_answer():
    def down(request):
        raise httpx.ConnectError("No route to host", request=request)

    out = control.people(terminal_with(down))
    assert out["ok"] is False and "javob bermayapti" in out["error"]


def test_panel_offers_the_people_tab():
    assert "TERMINAL_PEOPLE" in ui.PANEL_ACTIONS
    page = (ui.Path(ui.__file__).parent / "ui_page.html").read_text(encoding="utf-8")
    for needle in ('data-tab="people"', 'id="people-q"', "loadPeople", "describePerson", "Qo‘lda qo‘shilgan"):
        assert needle in page, needle


def test_runtime_runs_the_people_commands(tmp_path, monkeypatch):
    from mxbridge.config import ConfigStore, Settings, TerminalConfig
    from mxbridge.runtime import Bridge

    term = terminal_with(Device([person(1)]))
    store = ConfigStore(tmp_path / "config.json")
    settings = Settings(server_url="https://test.local")
    settings.terminals = [TerminalConfig(serial="DS-1", host="10.0.0.5", username="admin", password="p")]
    store.save(settings)
    monkeypatch.setattr("mxbridge.runtime.driver_for", lambda *a, **k: term)
    bridge = Bridge(store)
    try:
        for kind, payload in (("TERMINAL_PEOPLE", {"search": "Odam"}), ("TERMINAL_ROSTER", {}),
                              ("TERMINAL_FACE", {"employee_no": "1"})):
            reply = bridge.handle_command({"type": kind, "request_id": "r", "payload": {"serial": "DS-1", **payload}})
            assert reply["ok"] is True, (kind, reply)
        assert reply["face"]
    finally:
        bridge.close()
