"""Ro'yxatga yozilish, kalit, WebSocket — soxta server bilan (B57–B59, K39).

Tashqi tarmoqqa chiqmaydi: `httpx.MockTransport` ishlatiladi.
"""
from __future__ import annotations

import httpx
import pytest

from mxbridge.config import Settings
from mxbridge.server import AuthRevoked, BridgeClient, BridgeInfo, backoff


def client_for(server, settings: Settings | None = None) -> BridgeClient:
    settings = settings or Settings(server_url="https://test.local")
    client = BridgeClient(settings)
    client._http = httpx.Client(base_url=settings.server_url, transport=server.transport(),
                                headers={"Accept": "application/json"}, timeout=5)
    return client


def test_first_enroll_creates_uid_and_secret(fake_server):
    settings = Settings(server_url="https://test.local")
    client = client_for(fake_server, settings)
    client.enroll(BridgeInfo(hostname="PC-1", os_name="Windows 10"))
    assert settings.bridge_uid and settings.enroll_secret        # o'zi yaratdi
    assert fake_server.enrolled["uid"] == settings.bridge_uid
    assert fake_server.enrolled["info"]["hostname"] == "PC-1"


def test_secret_is_stable_while_pending(fake_server):
    """Kutish paytida sir o'sha qoladi — ro'yxatda bitta ko'prik bitta qator (B59)."""
    settings = Settings(server_url="https://test.local")
    client = client_for(fake_server, settings)
    info = BridgeInfo(hostname="PC-1")
    client.enroll(info)
    first = settings.enroll_secret
    assert client.enroll_status(info) is None                   # hali bog'lanmagan
    client.enroll(info)                                          # qayta yozilish
    assert settings.enroll_secret == first
    assert settings.bridge_uid == fake_server.enrolled["uid"]


def test_linked_returns_work_key_once(fake_server):
    fake_server.linked = {"work_key": "mxfb_live_abc", "bridge_id": 7, "company_id": 18, "branch_id": 3}
    settings = Settings(server_url="https://test.local")
    client = client_for(fake_server, settings)
    info = BridgeInfo(hostname="PC-1")
    client.enroll(info)
    out = client.enroll_status(info)
    assert out["work_key"] == "mxfb_live_abc"
    # chaqiruvchi kalitni olib, sirni tozalaydi (B58)
    settings.work_key = out["work_key"]
    settings.enroll_secret = ""
    assert settings.work_key


def test_revoked_key_raises(fake_server):
    fake_server.revoked = True
    settings = Settings(server_url="https://test.local", work_key="mxfb_live_old")
    client = client_for(fake_server, settings)
    with pytest.raises(AuthRevoked):
        client.status({"version": "0.1.0"})


def test_status_and_events_reach_the_server(fake_server):
    settings = Settings(server_url="https://test.local", work_key="mxfb_live_ok")
    client = client_for(fake_server, settings)
    client.status({"version": "0.1.0", "undeclared_events": 0})
    accepted = client.push_events([{"terminal": "DS-1", "serial_no": "5", "kind": "FACE_OK"}])
    assert fake_server.statuses[0]["version"] == "0.1.0"
    assert accepted == ["5"]


def test_photo_is_fetched_with_the_key(fake_server):
    fake_server.photos[1532] = b"\xff\xd8jpeg"
    settings = Settings(server_url="https://test.local", work_key="mxfb_live_ok")
    client = client_for(fake_server, settings)
    assert client.fetch_photo(1532, "v1") == b"\xff\xd8jpeg"
    with pytest.raises(FileNotFoundError):
        client.fetch_photo(999, "v1")


def test_backoff_grows_and_is_capped():
    delays = [backoff(attempt, low=1.0, high=30.0) for attempt in range(1, 8)]
    assert delays[0] < 2.0
    assert delays[-1] <= 31.0
    assert all(0 < d for d in delays)
    # o'sib boradi (tasodifiy siljish hisobga olinsa ham)
    assert delays[2] > delays[0]


def test_ws_url_is_derived_from_server_url():
    settings = Settings(server_url="https://market.mxsoft.uz", work_key="mxfb_live_x")
    client = BridgeClient(settings)
    assert client.ws_url() == "wss://market.mxsoft.uz/api/v1/fitness/bridge/ws"
    settings.server_url = "http://127.0.0.1:8002"
    assert client.ws_url() == "ws://127.0.0.1:8002/api/v1/fitness/bridge/ws"
