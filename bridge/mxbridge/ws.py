"""WebSocket mijozi — faqat standart kutubxona (qo'shimcha paket yuborilmaydi).

Naqsh `MXManager/mx_manager/scale/ws.py` dan olingan va shu loyihaga moslashtirilgan:
kadr kodeki modul darajasida — test server tomoni bo'lib ishlay oladi.

    ws = WebSocket("wss://market.mxsoft.uz/api/v1/fitness/bridge/ws", headers={"Authorization": "Bearer …"})
    ws.connect()                     # HTTP upgrade; rad etilsa — WebSocketError(status=401)
    ready = ws.recv(timeout=25.0)    # str | bytes | None (muddat ichida hech narsa kelmadi)
    ws.send_text('{"type":"ack"}')
    ws.close()

Mijoz kadrlari RFC bo'yicha maskalanadi, serverning ping'iga darhol pong qaytadi, close kadri
ulanishni tugatadi (WebSocketError, status = close kodi). Bo'lingan xabarlar yig'iladi.
"""
from __future__ import annotations

import base64
import hashlib
import os
import socket
import ssl
import struct
import urllib.parse

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
OP_CONT, OP_TEXT, OP_BINARY, OP_CLOSE, OP_PING, OP_PONG = 0x0, 0x1, 0x2, 0x8, 0x9, 0xA
MAX_FRAME = 16 * 1024 * 1024        # 16 MB — hodisa to'plami va ack javoblari uchun yetarli


class WebSocketError(Exception):
    """Handshake rad etildi (`status` — HTTP kodi) yoki ulanish tugadi (`status` — close kodi)."""

    def __init__(self, message: str, status: int = 0) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


# --------------------------------------------------------------------------- kadr kodeki


def encode_frame(opcode: int, payload: bytes = b"", mask: bool = True, fin: bool = True) -> bytes:
    head = bytes([(0x80 if fin else 0) | (opcode & 0x0F)])
    n = len(payload)
    mask_bit = 0x80 if mask else 0
    if n < 126:
        head += bytes([mask_bit | n])
    elif n < 65536:
        head += bytes([mask_bit | 126]) + struct.pack("!H", n)
    else:
        head += bytes([mask_bit | 127]) + struct.pack("!Q", n)
    if not mask:
        return head + payload
    key = os.urandom(4)
    return head + key + apply_mask(payload, key)


def apply_mask(payload: bytes, key: bytes) -> bytes:
    if not payload:
        return b""
    reps = len(payload) // 4 + 1
    stream = int.from_bytes(key * reps, "big") >> (8 * (reps * 4 - len(payload)))
    return (int.from_bytes(payload, "big") ^ stream).to_bytes(len(payload), "big")


class FrameReader:
    """Kadrlarni oqimdan yig'adi; to'liq kadr bo'lmasa `None` qaytaradi (qo'shimcha bayt kutamiz)."""

    def __init__(self) -> None:
        self.buf = b""

    def feed(self, chunk: bytes) -> None:
        self.buf += chunk
        # uzunlik sarlavhasi to'liq kelsa — darhol tekshiramiz (16 MB dan katta kadrni kutmaymiz)
        if len(self.buf) >= 10:
            length = self._declared_length()
            if length is not None and length > MAX_FRAME:
                raise WebSocketError("kadr juda katta", status=1009)
        if len(self.buf) > MAX_FRAME:
            raise WebSocketError("kadr juda katta", status=1009)

    def _declared_length(self) -> int | None:
        """Sarlavhadagi uzunlik (to'liq bo'lmasa — `None`)."""
        if len(self.buf) < 2:
            return None
        length = self.buf[1] & 0x7F
        if length == 126:
            return struct.unpack("!H", self.buf[2:4])[0] if len(self.buf) >= 4 else None
        if length == 127:
            return struct.unpack("!Q", self.buf[2:10])[0] if len(self.buf) >= 10 else None
        return length

    def next_frame(self) -> tuple[bool, int, bytes] | None:
        """(fin, opcode, payload) yoki to'liq kadr yo'q bo'lsa `None`."""
        if len(self.buf) < 2:
            return None
        b0, b1 = self.buf[0], self.buf[1]
        fin, opcode = bool(b0 & 0x80), b0 & 0x0F
        masked, length = bool(b1 & 0x80), b1 & 0x7F
        pos = 2
        if length == 126:
            if len(self.buf) < 4:
                return None
            length = struct.unpack("!H", self.buf[2:4])[0]
            pos = 4
        elif length == 127:
            if len(self.buf) < 10:
                return None
            length = struct.unpack("!Q", self.buf[2:10])[0]
            pos = 10
        if length > MAX_FRAME:
            raise WebSocketError("kadr juda katta", status=1009)
        key = b""
        if masked:
            if len(self.buf) < pos + 4:
                return None
            key = self.buf[pos:pos + 4]
            pos += 4
        if len(self.buf) < pos + length:
            return None
        payload = self.buf[pos:pos + length]
        self.buf = self.buf[pos + length:]
        if masked:
            payload = apply_mask(payload, key)
        return fin, opcode, payload


# --------------------------------------------------------------------------- mijoz


class WebSocket:
    """Bloklovchi (sinxron) WebSocket mijozi. Ko'prik uni alohida oqimda ishlatadi."""

    def __init__(self, url: str, *, headers: dict[str, str] | None = None,
                 timeout: float = 30.0, verify: bool = True) -> None:
        self.url = url
        self.headers = dict(headers or {})
        self.timeout = timeout
        self.verify = verify
        self.sock: socket.socket | ssl.SSLSocket | None = None
        self.reader = FrameReader()
        self.fragments: list[bytes] = []
        self._closed = False

    @staticmethod
    def _create_socket(host: str, port: int, timeout: float):
        """TCP ulanish. Testda almashtiriladi (`socketpair`) — tarmoqqa chiqmasin."""
        return socket.create_connection((host, port), timeout=timeout)

    # -- ulanish

    def connect(self) -> None:
        parts = urllib.parse.urlsplit(self.url)
        if parts.scheme not in ("ws", "wss"):
            raise WebSocketError(f"noto'g'ri manzil: {self.url}")
        secure = parts.scheme == "wss"
        host = parts.hostname or ""
        port = parts.port or (443 if secure else 80)
        path = parts.path or "/"
        if parts.query:
            path += "?" + parts.query

        raw = self._create_socket(host, port, self.timeout)
        if secure:
            ctx = ssl.create_default_context()
            if not self.verify:
                ctx.check_hostname = False
                ctx.verify_mode = ssl.CERT_NONE
            raw = ctx.wrap_socket(raw, server_hostname=host)
        raw.settimeout(self.timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        request = [
            f"GET {path} HTTP/1.1",
            f"Host: {host}:{port}",
            "Upgrade: websocket",
            "Connection: Upgrade",
            f"Sec-WebSocket-Key: {key}",
            "Sec-WebSocket-Version: 13",
        ]
        request += [f"{name}: {value}" for name, value in self.headers.items()]
        raw.sendall(("\r\n".join(request) + "\r\n\r\n").encode())

        head = self._read_until(raw, b"\r\n\r\n")
        status_line, *header_lines = head.decode("latin-1").split("\r\n")
        parts_status = status_line.split(" ", 2)
        code = int(parts_status[1]) if len(parts_status) > 1 and parts_status[1].isdigit() else 0
        if code != 101:
            raw.close()
            raise WebSocketError(f"ulanish rad etildi: {status_line}", status=code)
        accept = ""
        for line in header_lines:
            name, _, value = line.partition(":")
            if name.strip().lower() == "sec-websocket-accept":
                accept = value.strip()
        expected = base64.b64encode(hashlib.sha1((key + GUID).encode()).digest()).decode()
        if accept and accept != expected:
            raw.close()
            raise WebSocketError("server javobi noto'g'ri (accept mos emas)")
        self.sock = raw

    def _read_until(self, sock: socket.socket | ssl.SSLSocket, marker: bytes) -> bytes:
        data = b""
        while marker not in data:
            chunk = sock.recv(4096)
            if not chunk:
                raise WebSocketError("ulanish yopildi (handshake)")
            data += chunk
            if len(data) > 64_000:
                raise WebSocketError("javob sarlavhasi juda katta")
        head, _, rest = data.partition(marker)
        if rest:
            # server bitta paketda 101 javobi bilan birga kadr ham yuborishi mumkin — yo'qotmaymiz
            self.reader.feed(rest)
        return head


    # -- o'qish / yozish

    def recv(self, timeout: float = 1.0) -> str | bytes | None:
        if self.sock is None:
            raise WebSocketError("ulanmagan")
        self.sock.settimeout(timeout)
        while True:
            frame = self.reader.next_frame()
            if frame is not None:
                fin, opcode, payload = frame
                if opcode == OP_CLOSE:
                    code = struct.unpack("!H", payload[:2])[0] if len(payload) >= 2 else 1000
                    self._closed = True
                    raise WebSocketError("server yopdi", status=code)
                if opcode == OP_PING:
                    self._send_frame(OP_PONG, payload)
                    continue
                if opcode == OP_PONG:
                    continue
                if opcode == OP_CONT:
                    self.fragments.append(payload)
                    if fin:
                        data, self.fragments = b"".join(self.fragments), []
                        return self._decode(opcode_of_first=None, data=data)
                    continue
                if not fin:
                    self.fragments = [payload]
                    continue
                return self._decode(opcode_of_first=opcode, data=payload)
            try:
                chunk = self.sock.recv(65536)
            except socket.timeout:
                return None
            if not chunk:
                self._closed = True
                raise WebSocketError("ulanish uzildi")
            self.reader.feed(chunk)

    @staticmethod
    def _decode(opcode_of_first: int | None, data: bytes) -> str | bytes:
        if opcode_of_first == OP_BINARY:
            return data
        return data.decode("utf-8", errors="replace")

    def send_text(self, text: str) -> None:
        self._send_frame(OP_TEXT, text.encode())

    def send_bytes(self, data: bytes) -> None:
        self._send_frame(OP_BINARY, data)

    def _send_frame(self, opcode: int, payload: bytes) -> None:
        if self.sock is None:
            raise WebSocketError("ulanmagan")
        self.sock.sendall(encode_frame(opcode, payload, mask=True))

    def close(self) -> None:
        if self.sock is None:
            return
        try:
            self._send_frame(OP_CLOSE, struct.pack("!H", 1000))
        except Exception:  # noqa: BLE001
            pass
        try:
            self.sock.close()
        except Exception:  # noqa: BLE001
            pass
        self.sock = None
        self._closed = True
