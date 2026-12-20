"""WebSocket kodeki va mijozi — soxta server bilan (haqiqiy tarmoqqa chiqmaydi).

Server tomoni `socket` juftligi bilan yasaladi: bitta uchi mijozga, ikkinchisi testga.
"""
from __future__ import annotations

import base64
import hashlib
import socket
import struct
import threading

import pytest

from mxbridge.ws import (GUID, OP_BINARY, OP_CLOSE, OP_PING, OP_TEXT, FrameReader, WebSocket,
                         WebSocketError, apply_mask, encode_frame)


# --------------------------------------------------------------------------- kodek


def test_frame_roundtrip_text():
    reader = FrameReader()
    reader.feed(encode_frame(OP_TEXT, "salom".encode(), mask=False))
    fin, opcode, payload = reader.next_frame()
    assert (fin, opcode, payload.decode()) == (True, OP_TEXT, "salom")


def test_frame_needs_more_bytes():
    reader = FrameReader()
    frame = encode_frame(OP_TEXT, b"x" * 300, mask=False)      # 126 → 16-bit uzunlik
    reader.feed(frame[:5])
    assert reader.next_frame() is None
    reader.feed(frame[5:])
    assert reader.next_frame()[2] == b"x" * 300


def test_masked_frame_is_unmasked_on_read():
    reader = FrameReader()
    reader.feed(encode_frame(OP_TEXT, b"masked", mask=True))
    assert reader.next_frame()[2] == b"masked"


def test_mask_roundtrip_keeps_bytes():
    key = b"\x01\x02\x03\x04"
    payload = b"abcdefghij"
    assert apply_mask(apply_mask(payload, key), key) == payload
    assert apply_mask(b"", key) == b""


def test_binary_frame_stays_bytes():
    reader = FrameReader()
    reader.feed(encode_frame(OP_BINARY, b"\x00\x01\x02", mask=False))
    fin, opcode, payload = reader.next_frame()
    assert opcode == OP_BINARY and payload == b"\x00\x01\x02"


def test_large_frame_is_refused():
    reader = FrameReader()
    with pytest.raises(WebSocketError):
        reader.feed(b"\x81\x7f" + struct.pack("!Q", 10 ** 9) + b"x")


# --------------------------------------------------------------------------- mijoz


def _server_handshake(sock: socket.socket) -> str:
    """Mijozning so'rovini o'qib, 101 javob qaytaradi; `Sec-WebSocket-Key` ni qaytaradi."""
    data = b""
    while b"\r\n\r\n" not in data:
        data += sock.recv(4096)
    headers = dict(line.split(": ", 1) for line in data.decode().split("\r\n")[1:] if ": " in line)
    key = headers["Sec-WebSocket-Key"]
    accept = base64.b64encode(hashlib.sha1((key + GUID).encode()).digest()).decode()
    sock.sendall(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                  f"Sec-WebSocket-Accept: {accept}\r\n\r\n").encode())
    return key


@pytest.fixture()
def ws_pair(monkeypatch):
    """(mijoz tomoni WebSocket, server sock). `socketpair` — tarmoqqa chiqmaydi."""
    client_sock, server_sock = socket.socketpair()
    monkeypatch.setattr(WebSocket, "_create_socket",
                        staticmethod(lambda host, port, timeout: client_sock))
    ws = WebSocket("ws://test.local/api/v1/fitness/bridge/ws", timeout=2.0)
    yield ws, server_sock
    try:
        ws.close()
    except Exception:  # noqa: BLE001
        pass
    for sock in (client_sock, server_sock):
        try:
            sock.close()
        except OSError:
            pass


def test_client_handshake_and_text_frame(ws_pair):
    ws, server = ws_pair
    done = threading.Event()

    def server_side() -> None:
        _server_handshake(server)
        # mijoz bitta matn kadri yuboradi
        reader = FrameReader()
        while True:
            chunk = server.recv(4096)
            if not chunk:
                return
            reader.feed(chunk)
            frame = reader.next_frame()
            if frame is not None:
                kind, payload = frame[1], frame[2]
                if kind == OP_TEXT:
                    server.sendall(encode_frame(OP_TEXT, b"pong:" + payload, mask=False))
                    done.set()
                    return

    threading.Thread(target=server_side, daemon=True).start()
    ws.connect()
    ws.send_text("salom")
    assert done.wait(3.0)
    assert ws.recv(timeout=3.0) == "pong:salom"


def test_client_answers_server_ping(ws_pair):
    ws, server = ws_pair
    got_pong = threading.Event()
    seen = {"ping": False}

    def server_side() -> None:
        _server_handshake(server)
        server.sendall(encode_frame(OP_PING, b"hi", mask=False))
        seen["ping"] = True
        reader = FrameReader()
        while True:
            chunk = server.recv(4096)
            if not chunk:
                return
            reader.feed(chunk)
            frame = reader.next_frame()
            if frame is not None and frame[1] == 10:      # OP_PONG
                got_pong.set()
                return

    threading.Thread(target=server_side, daemon=True).start()
    ws.connect()
    # `recv()` ping'ni olib, pong qaytaradi — shuning uchun uni chaqirish shart
    for _ in range(20):
        ws.recv(timeout=0.2)
        if got_pong.is_set():
            break
    assert got_pong.is_set(), "mijoz ping'ga pong qaytarmadi"


def test_client_raises_on_close_frame(ws_pair):
    ws, server = ws_pair

    def server_side() -> None:
        _server_handshake(server)
        server.sendall(encode_frame(OP_CLOSE, struct.pack("!H", 1000), mask=False))

    threading.Thread(target=server_side, daemon=True).start()
    ws.connect()
    with pytest.raises(WebSocketError) as err:
        for _ in range(20):
            ws.recv(timeout=0.2)
    assert err.value.status == 1000


def test_refused_handshake_reports_status(ws_pair):
    ws, server = ws_pair

    def server_side() -> None:
        data = b""
        while b"\r\n\r\n" not in data:
            data += server.recv(4096)
        server.sendall(b"HTTP/1.1 401 Unauthorized\r\n\r\n")

    threading.Thread(target=server_side, daemon=True).start()
    with pytest.raises(WebSocketError) as err:
        ws.connect()
    assert err.value.status == 401


def test_recv_returns_none_on_timeout(ws_pair):
    ws, server = ws_pair

    def server_side() -> None:
        _server_handshake(server)

    threading.Thread(target=server_side, daemon=True).start()
    ws.connect()
    assert ws.recv(timeout=0.1) is None               # jim — muddat tugadi, xato emas
