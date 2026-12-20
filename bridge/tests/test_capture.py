"""Terminal kamerasidan a'zo surati (egasining shikoyati, 2026-12-03: «A'zolar terminalga yuklanmayapti»).

Sabab: saytdagi «Terminalda suratga olish» bo'sh POST yuborardi, haqiqiy DS-K1T343EFWX V4.48.0 esa XML kutadi
(`badXmlFormat`) — a'zoning rasmi hech qachon saqlanmagan, rasmsiz a'zo terminalga yuborilmaydi. Haqiqiy
qurilmada: XML (`dataType=url`) → odam kelguncha ~15 s kutadi → `faceDataUrl` + `captureProgress=100` (rasm
~13 KB JPEG); yuz ko'rinmasa — `captureTimeout` (Device Error).
"""
from __future__ import annotations

import json
import time

import httpx
import pytest

from mxbridge import hikvision
from mxbridge.hikvision import HikvisionTerminal, TerminalError
from test_runtime import make_bridge

JPEG = b"\xff\xd8\xff\xe0" + b"\x03" * 800 + b"\xff\xd9"
DONE = ('<CaptureFaceData version="2.0" xmlns="http://www.isapi.org/ver20/XMLSchema">'
        '<faceDataUrl>http://192.168.1.233/LOCALS/pic/web_face_enrollpic.jpg@WEB000000002373</faceDataUrl>'
        '<captureProgress>100</captureProgress></CaptureFaceData>')
TIMEOUT = ('<?xml version="1.0" encoding="UTF-8"?><ResponseStatus version="1.0" '
           'xmlns="http://www.hikvision.com/ver10/XMLSchema"><statusCode>3</statusCode>'
           '<statusString>Device Error</statusString><subStatusCode>captureTimeout</subStatusCode></ResponseStatus>')


def terminal_with(handler) -> HikvisionTerminal:
    transport = httpx.MockTransport(handler)
    term = HikvisionTerminal("192.168.1.233", 80, "admin", "parol")
    term._build_client = lambda: httpx.Client(base_url="http://192.168.1.233:80", transport=transport, timeout=5)
    term._client = term._build_client()
    return term


def test_capture_sends_xml_and_downloads_the_picture():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path, request.headers.get("content-type", ""), request.content))
        if request.url.path == "/ISAPI/AccessControl/CaptureFaceData":
            return httpx.Response(200, text=DONE, headers={"content-type": "application/xml"})
        return httpx.Response(200, content=JPEG, headers={"content-type": "image/jpeg"})

    assert terminal_with(handler).capture_face() == JPEG
    method, path, ctype, body = seen[0]
    assert (method, path, ctype) == ("POST", "/ISAPI/AccessControl/CaptureFaceData", "application/xml")
    assert b"<dataType>url</dataType>" in body and b"<captureInfrared>false</captureInfrared>" in body
    assert seen[1][1] == "/LOCALS/pic/web_face_enrollpic.jpg@WEB000000002373"


def test_nobody_in_front_of_the_camera_is_a_clear_message():
    term = terminal_with(lambda r: httpx.Response(400, text=TIMEOUT, headers={"content-type": "application/xml"}))
    with pytest.raises(TerminalError) as e:
        term.capture_face()
    assert e.value.code == "CAPTURE_TIMEOUT" and "kamera" in e.value.message
    assert "parol" not in e.value.message


def test_other_refusal_is_reported_with_the_device_reason():
    bad = TIMEOUT.replace("captureTimeout", "deviceBusy")
    term = terminal_with(lambda r: httpx.Response(400, text=bad))
    with pytest.raises(TerminalError) as e:
        term.capture_face()
    assert e.value.code == "CAPTURE_FAILED" and "deviceBusy" in e.value.message


def test_unfinished_capture_is_followed_until_the_picture_is_ready(monkeypatch):
    monkeypatch.setattr(hikvision, "CAPTURE_POLL", 0.0)
    progress = iter(['<CaptureFaceData><captureProgress>40</captureProgress></CaptureFaceData>', DONE])

    def handler(request):
        if request.url.path.endswith("/CaptureFaceData"):
            return httpx.Response(200, text='<CaptureFaceData><captureProgress>0</captureProgress></CaptureFaceData>')
        if request.url.path.endswith("/Progress"):
            return httpx.Response(200, text=next(progress))
        return httpx.Response(200, content=JPEG, headers={"content-type": "image/jpeg"})

    assert terminal_with(handler).capture_face() == JPEG


def test_firmware_that_returns_the_image_directly_or_in_json():
    import base64

    direct = terminal_with(lambda r: httpx.Response(200, content=JPEG, headers={"content-type": "image/jpeg"}))
    assert direct.capture_face() == JPEG
    inline = terminal_with(lambda r: httpx.Response(200, json={"CaptureFaceData": {
        "captureProgress": 100, "faceImage": base64.b64encode(JPEG).decode()}}))
    assert inline.capture_face() == JPEG


def test_a_non_image_is_never_passed_on():
    def handler(request):
        if request.url.path.endswith("/CaptureFaceData"):
            return httpx.Response(200, text=DONE)
        return httpx.Response(200, content=b"<html>xato</html>", headers={"content-type": "image/jpeg"})

    with pytest.raises(TerminalError) as e:
        terminal_with(handler).capture_face()
    assert e.value.code == "CAPTURE_FAILED"


def test_capture_does_not_block_door_commands():
    """Terminal odamni ~15 s kutadi — bu orada eshik ochish navbat kutmasin (alohida ulanish)."""
    import threading

    release = threading.Event()

    def handler(request):
        if request.url.path.endswith("/CaptureFaceData"):
            release.wait(5)
            return httpx.Response(400, text=TIMEOUT)
        return httpx.Response(200, text="<ResponseStatus><statusCode>1</statusCode></ResponseStatus>")

    term = terminal_with(handler)
    worker = threading.Thread(target=lambda: pytest.raises(TerminalError, term.capture_face))
    worker.start()
    time.sleep(0.1)
    started = time.monotonic()
    term.open_door()
    assert time.monotonic() - started < 1.0
    release.set()
    worker.join(5)


def test_server_refusal_reaches_the_site_with_its_reason(tmp_path, fake_server):
    """Ilgari «rasm yuklanmadi: 400» — endi server sababi (masalan rozilik yo'q) saytda ko'rinadi."""
    fake_server.capture_error = {"code": "FACE_CONSENT_REQUIRED",
                                 "message": "A'zoning yuz rasmidan foydalanishga roziligi belgilanmagan"}
    bridge, _ = make_bridge(tmp_path, fake_server, linked=True)
    try:
        reply = bridge._run_command({"type": "CAPTURE", "request_id": "r-cap", "payload": {"serial": "DS-1"}})
    finally:
        bridge.close()
    assert reply["ok"] is False and reply["code"] == "FACE_CONSENT_REQUIRED"
    assert "roziligi" in reply["message"]


def test_capture_failure_on_the_terminal_reaches_the_site(tmp_path, fake_server):
    bridge, factory = make_bridge(tmp_path, fake_server, linked=True)

    def no_face():
        raise TerminalError("terminal 15 soniya ichida yuzni ko'rmadi — a'zo kamera qarshisida turib qayta urinsin",
                            "CAPTURE_TIMEOUT")

    factory.terminals["DS-1"].capture_face = no_face
    try:
        reply = bridge._run_command({"type": "CAPTURE", "request_id": "r-cap", "payload": {"serial": "DS-1"}})
    finally:
        bridge.close()
    assert reply["ok"] is False and reply["code"] == "CAPTURE_TIMEOUT" and "kamera" in reply["message"]
    assert "r-cap" not in fake_server.captures
