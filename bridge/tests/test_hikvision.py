"""ISAPI drayveri: XML/JSON o'qish, xato kodlari, so'rov tanasi — tarmoqsiz.

`httpx.MockTransport` haqiqiy qurilma o'rnida. Bu testlar **shaklni** qo'riqlaydi; haqiqiy
qurilmada 0-bosqichda tekshiriladi (docs 3-bo'lim).
"""
from __future__ import annotations

import json

import httpx
import pytest

from mxbridge.hikvision import (DeviceInfo, Endpoints, HikvisionTerminal, TerminalError,
                                parse_device_info, _error_code, _error_text, _normal_event, _split_event)

DEVICE = """<?xml version="1.0" encoding="UTF-8"?>
<DeviceInfo xmlns="http://www.hikvision.com/ver20/XMLSchema">
<deviceName>Asosiy kirish</deviceName>
<model>DS-K1T343EFWX</model>
<serialNumber>DS-K1T343EFWX20260101VSSS12345</serialNumber>
<firmwareVersion>V4.48.0 build260128</firmwareVersion>
</DeviceInfo>"""


def terminal_with(handler, **kwargs) -> HikvisionTerminal:
    """Soxta transport bilan drayver.

    Diqqat: `_reset_client()` klientni **qayta yasaydi** — soxta transport yo'qolmasin uchun
    `_build_client` ni ham soxta transport bilan almashtiramiz (2026-12-03 tuzatishi).
    """
    transport = httpx.MockTransport(handler)
    terminal = HikvisionTerminal("192.168.1.64", 80, "admin", "parol", **kwargs)
    terminal._build_client = lambda: httpx.Client(          # type: ignore[method-assign]
        base_url="http://192.168.1.64:80", transport=transport, timeout=5)
    terminal._client = terminal._build_client()
    return terminal


# --------------------------------------------------------------------------- deviceInfo


def test_device_info_is_parsed():
    info = parse_device_info(DEVICE)
    assert (info.model, info.serial, info.firmware, info.name) == (
        "DS-K1T343EFWX", "DS-K1T343EFWX20260101VSSS12345", "V4.48.0 build260128", "Asosiy kirish")


def test_broken_device_info_returns_empty_not_crash():
    assert parse_device_info("<buzuq") == DeviceInfo()


def test_info_request_goes_to_the_right_path():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        return httpx.Response(200, text=DEVICE)

    info = terminal_with(handler).info()
    assert seen["path"] == "/ISAPI/System/deviceInfo"
    assert info.serial.startswith("DS-K1T343")


# --------------------------------------------------------------------------- xatolar (K19)


def test_wrong_password_maps_to_auth_failed():
    terminal = terminal_with(lambda r: httpx.Response(401))
    with pytest.raises(TerminalError) as err:
        terminal.info()
    assert err.value.code == "AUTH_FAILED"


def test_unreachable_terminal_maps_to_offline():
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("yo'q", request=request)

    with pytest.raises(TerminalError) as err:
        terminal_with(boom).info()
    assert err.value.code == "TERMINAL_OFFLINE"


def test_full_terminal_is_recognised():
    body = {"statusCode": 6, "statusString": "Max user quantity exceeded"}
    terminal = terminal_with(lambda r: httpx.Response(400, json=body))
    with pytest.raises(TerminalError) as err:
        terminal.upsert_person("mx1", "Ali")
    assert err.value.code == "TERMINAL_FULL"


def test_rejected_face_maps_to_photo_rejected():
    terminal = terminal_with(lambda r: httpx.Response(400, json={"statusString": "face quality low"}))
    with pytest.raises(TerminalError) as err:
        terminal.set_face("mx1", b"\xff\xd8jpeg")
    assert err.value.code == "PHOTO_REJECTED"


def test_error_text_from_json_and_xml():
    assert "Max user" in _error_text(httpx.Response(400, json={"statusString": "Max user quantity"}))
    xml = "<ResponseStatus><statusCode>4</statusCode><statusString>Invalid</statusString></ResponseStatus>"
    text = _error_text(httpx.Response(400, text=xml))
    assert "Invalid" in text


# --------------------------------------------------------------------------- odam


def test_upsert_creates_when_missing_and_modifies_when_present():
    sent: list[tuple[str, dict]] = []
    people: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/UserInfo/Search"):
            return httpx.Response(200, json={"UserInfoSearch": {"UserInfo": people}})
        body = json.loads(request.content)
        sent.append((request.method, body))
        if request.method == "POST":
            people.append(body["UserInfo"])
        return httpx.Response(200, json={"statusCode": 1, "statusString": "OK"})

    terminal = terminal_with(handler)
    terminal.upsert_person("mx1", "Ali")
    terminal.upsert_person("mx1", "Ali")
    assert [method for method, _ in sent] == ["POST", "PUT"]


def test_upsert_sends_the_validity_window():
    """B13 — muddat terminalning o'zida yozilishi shart."""
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/UserInfo/Search"):
            return httpx.Response(200, json={"UserInfoSearch": {"UserInfo": []}})
        captured.update(json.loads(request.content)["UserInfo"]["Valid"])
        return httpx.Response(200, json={"statusCode": 1})

    from datetime import datetime

    terminal_with(handler).upsert_person("mx1", "Ali", begin=datetime(2026, 12, 1),
                                         end=datetime(2027, 1, 31, 23, 59, 59))
    assert captured["beginTime"] == "2026-12-01T00:00:00"
    assert captured["endTime"] == "2027-01-31T23:59:59"
    assert captured["enable"] is True


def test_close_person_expires_instead_of_disabling():
    """Q4/B13 — `Valid.enable=false` «cheklanmagan» degani, shuning uchun muddat o'tgan qilinadi."""
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/UserInfo/Search"):
            return httpx.Response(200, json={"UserInfoSearch": {"UserInfo": [{"employeeNo": "mx1", "name": "Ali"}]}})
        captured.update(json.loads(request.content)["UserInfo"]["Valid"])
        return httpx.Response(200, json={"statusCode": 1})

    terminal_with(handler).close_person("mx1", "Ali")
    assert captured["enable"] is True
    assert captured["endTime"].startswith("2020-01-02")


def test_close_person_missing_on_terminal_is_a_no_op():
    """Terminalda yo'q odamni «yopish» — o'zgartirish so'rovi yuborilmaydi (xato ham emas)."""
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if request.url.path.endswith("/UserInfo/Search"):
            return httpx.Response(200, json={"UserInfoSearch": {"UserInfo": []}})
        return httpx.Response(400, json={"statusCode": 6, "statusString": "employeeNo not exist"})

    terminal_with(handler).close_person("mx404", "Yo'q")
    assert all(path.endswith("/UserInfo/Search") for path in calls)


def test_delete_sends_the_employee_number():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured.update(json.loads(request.content))
        return httpx.Response(200, json={"statusCode": 1})

    terminal_with(handler).delete_person("mx7")
    assert captured["UserInfoDelCond"]["EmployeeNoList"] == [{"employeeNo": "mx7"}]


def test_person_list_is_parsed():
    payload = {"UserInfoSearch": {"UserInfo": [
        {"employeeNo": "mx1", "name": "Ali", "Valid": {"beginTime": "2026-01-01", "endTime": "2027-01-01"}},
        {"employeeNo": "director", "name": "Direktor"},
    ]}}
    terminal = terminal_with(lambda r: httpx.Response(200, json=payload))
    people = terminal.list_people()
    assert [p.employee_no for p in people] == ["mx1", "director"]
    assert people[0].end == "2027-01-01"


def test_count_people_reads_any_shape():
    for payload in ({"UserInfoCount": {"userInfoCount": 42}}, {"UserInfoCount": {"totalMatches": 42}},
                    {"userInfoCount": 42}):
        terminal = terminal_with(lambda r, p=payload: httpx.Response(200, json=p))
        assert terminal.count_people() == 42


# --------------------------------------------------------------------------- hodisalar


def test_alert_stream_blocks_are_split():
    xml = ('<EventNotificationAlert><serialNo>7</serialNo></EventNotificationAlert>'
           '<EventNotificationAlert><serialNo>8</serialNo></EventNotificationAlert>')
    first, rest = _split_event(xml)
    assert "<serialNo>7</serialNo>" in first
    assert "<serialNo>8</serialNo>" in rest
    second, rest2 = _split_event(rest)
    assert "<serialNo>8</serialNo>" in second
    assert rest2 == ""


def test_partial_block_waits_for_more():
    block, rest = _split_event("<EventNotificationAlert><serialNo>7")
    assert block is None and rest.startswith("<EventNotificationAlert>")


def test_normal_event_keeps_only_what_we_need():
    item = _normal_event({"serialNo": 5, "employeeNoString": "mx3", "time": "2026-12-02T10:00:00",
                          "major": 5, "minor": 1, "name": "Ali", "extra_junk": "x"})
    assert set(item) == {"serialNo", "employeeNoString", "time", "major", "minor", "cardNo", "name",
                         "currentVerifyMode", "pictureURL"}
    assert "extra_junk" not in item
    # surat — faqat terminaldagi YO'L (xost / parol yo'q); serverga ketadigan hodisada umuman yo'q
    with_picture = _normal_event({"serialNo": 6, "pictureURL": "http://u:p@10.0.0.5/LOCALS/pic/a.jpeg@WEB0"})
    assert with_picture["pictureURL"] == "/LOCALS/pic/a.jpeg@WEB0"
    from mxbridge.events import enrich

    assert "pictureURL" not in (enrich({**with_picture, "major": 5, "minor": 76}) or {})


# --------------------------------------------------------------------------- endpointlar


def test_endpoints_live_in_one_place():
    """0-bosqich natijasiga ko'ra faqat shu sinf o'zgaradi (3-bo'lim)."""
    ep = Endpoints()
    assert ep.device_info == "/ISAPI/System/deviceInfo"
    assert ep.user_record.endswith("format=json")
    assert "blackFD" in ep.face_delete
    assert ep.alert_stream.startswith("/ISAPI/Event/notification/")


# --------------------------------------------------------------------------- buzuq klient tiklanishi
#
# Egasining shikoyati (2026-12-03): qurilma ulangan turib «Eshikni ochish», «Tarix»,
# «Notanishlar» — «login yoki parol noto'g'ri» derdi. Sabab: httpx hovuzidagi bitta buzuq
# ulanish abadiy qolib, keyingi har so'rov shunda yiqilardi. Endi transport xatosida klient
# yangilanadi va so'rov BIR MARTA takrorlanadi.

def test_transport_error_resets_the_client_and_retries():
    """Buzuq ulanish birinchi so'rovda yiqilsa — klient yangilanadi, so'rov o'tadi."""
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        if calls["n"] == 1:
            raise httpx.ReadError("[Errno 9] Bad file descriptor", request=request)
        return httpx.Response(200, text=DEVICE)

    terminal = terminal_with(handler)
    info = terminal.info()                      # xato bo'lmasligi kerak
    assert info.model == "DS-K1T343EFWX"
    assert calls["n"] == 2, "bitta qayta urinish bo'lishi kerak"


def test_retry_happens_only_once(monkeypatch):
    """Ikkinchi urinish ham yiqilsa — cheksiz sikl yo'q, xato qaytadi."""
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        raise httpx.ReadError("hali ham buzuq", request=request)

    terminal = terminal_with(handler)
    with pytest.raises(TerminalError) as e:
        terminal.info()
    assert e.value.code == "TERMINAL_OFFLINE"
    assert calls["n"] == 2, f"ko'pi bilan 2 urinish (hozir {calls['n']})"


def test_word_login_wrong_no_longer_used_for_transport_errors():
    """Transport xatosi «login yoki parol» deb ko'rsatilmaydi — sabab boshqa."""
    def handler(request):
        raise httpx.ConnectError("[Errno 65] No route to host", request=request)

    terminal = terminal_with(handler)
    with pytest.raises(TerminalError) as e:
        terminal.info()
    assert e.value.code == "TERMINAL_OFFLINE"
    assert "login" not in e.value.message.lower()


def test_auth_error_still_says_the_password_was_rejected():
    """401 esa haqiqatan parol haqida — lekin aniqroq matn bilan."""
    terminal = terminal_with(lambda request: httpx.Response(401, text="unauthorized"))
    with pytest.raises(TerminalError) as e:
        terminal.info()
    assert e.value.code == "AUTH_FAILED"
    assert "parol" in e.value.message.lower()


def test_client_is_rebuilt_after_an_error():
    """`_reset_client` yangi obyekt yasaydi va eskisini yopadi."""
    terminal = terminal_with(lambda request: httpx.Response(200, text=DEVICE))
    before = terminal._client
    assert terminal._reset_client() is True
    assert terminal._client is not before
    assert terminal._client.is_closed is False


def test_close_survives_a_reset_in_progress():
    """`close()` klient `None` bo'lsa ham yiqilmaydi."""
    terminal = terminal_with(lambda request: httpx.Response(200, text=DEVICE))
    terminal._client = None
    terminal.close()                            # xato bo'lmasligi kerak
