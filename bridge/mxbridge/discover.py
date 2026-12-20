"""Terminalni tarmoqdan topish va seriya raqamini PAROLSIZ o'qish.

Bu bog'lashning asosiy belgisi (Q12, docs 3-bo'lim): SUPERADMIN saytga terminal seriya raqamini
oldindan kiritadi; ko'prik bog'lanmasdan, hali parol kiritilmagan paytda shu raqamni ko'rishi kerak.

Hikvision qurilma qidiruvi (SADP) — UDP 37020, XML. So'rov `<Probe><Types>inquiry</Types></Probe>`
multicast `239.255.255.250:37020` ga (va zaxira — broadcast) yuboriladi; qurilma **parolsiz**
`<ProbeMatch>` bilan javob beradi: `DeviceSN`, `IPv4Address`, `DeviceDescription` (model),
`SoftwareVersion`, `HttpPort`. Javob odatda o'sha multicast guruhiga keladi, shuning uchun qidiruv
paytida (bir necha soniya) 37020 port tinglanadi; band bo'lsa (masalan, ochiq SADP dasturi) —
vaqtinchalik port bilan urinadi.

Avvalgi nusxa 4 ta nol bayt yuborardi — qurilma bunday so'rovga javob bermaydi (0-bosqichdagi
«SADP javob bermadi» natijasi shundan). Yangi so'rov haqiqiy terminalda tekshiriladi: `--discover`.

Qidiruv faqat O'QIYDI — qurilmada hech narsa o'zgarmaydi.
"""
from __future__ import annotations

import logging
import re
import socket
import struct
import uuid
import xml.etree.ElementTree as ET
from dataclasses import dataclass

log = logging.getLogger(__name__)

SADP_PORT = 37020
SADP_GROUP = "239.255.255.250"
BROADCAST_TIMEOUT = 3.0


@dataclass
class FoundTerminal:
    """Tarmoqda topilgan terminal."""

    serial: str = ""
    host: str = ""
    model: str = ""
    firmware: str = ""
    http_port: int = 80
    source: str = "sadp"        # sadp | http | manual

    def as_dict(self) -> dict:
        return {"serial": self.serial, "host": self.host, "model": self.model,
                "firmware": self.firmware, "source": self.source}


def probe_message() -> bytes:
    """SADP qidiruv so'rovi (faqat o'qish)."""
    return ('<?xml version="1.0" encoding="utf-8"?><Probe><Uuid>%s</Uuid><Types>inquiry</Types></Probe>'
            % str(uuid.uuid4()).upper()).encode()


def parse_sadp(data: bytes) -> dict:
    """SADP javobidan maydonlarni ajratadi. XML bo'lmasa — matn ichidan qidiradi (eski proshivkalar)."""
    out: dict = {}
    if not data:
        return out
    text = data.decode("utf-8", errors="ignore").strip()
    if text.startswith("<"):
        try:
            root = ET.fromstring(text)
        except ET.ParseError:
            root = None
        if root is not None:
            values = {node.tag.split("}")[-1]: (node.text or "").strip() for node in root.iter()}
            if values.get("Types", "").lower() == "inquiry" and "DeviceSN" not in values:
                return {}                     # o'zimizning (yoki boshqa dasturning) so'rovi — javob emas
            mapping = {"serial": "DeviceSN", "host": "IPv4Address", "model": "DeviceDescription",
                       "firmware": "SoftwareVersion", "http_port": "HttpPort"}
            for key, tag in mapping.items():
                if values.get(tag):
                    out[key] = values[tag]
            if not out.get("model") and values.get("DeviceType"):
                out["model"] = values["DeviceType"]
            return out
    # zaxira: ikkilik javob ichidagi ASCII bo'laklar
    ascii_text = re.sub(r"[^\x20-\x7e]+", " ", text)
    serial = re.search(r"\b(DS-[A-Z0-9]{6,60})\b", ascii_text)
    if serial:
        out["serial"] = serial.group(1)
    model = re.search(r"\b(DS-K1T[0-9A-Z]{3,12})\b", ascii_text)
    if model:
        out["model"] = model.group(1)
    firmware = re.search(r"\bV\d+\.\d+\.\d+\b", ascii_text)
    if firmware:
        out["firmware"] = firmware.group(0)
    ip = re.search(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", ascii_text)
    if ip:
        out["host"] = ip.group(0)
    return out


def _socket() -> socket.socket:
    """37020 ni tinglaydigan soket (multicast guruhida). Band bo'lsa — vaqtinchalik port."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    if hasattr(socket, "SO_REUSEPORT"):
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
        except OSError:
            pass
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    try:
        sock.bind(("", SADP_PORT))
    except OSError:
        sock.bind(("", 0))
    try:
        membership = struct.pack("4sl", socket.inet_aton(SADP_GROUP), socket.INADDR_ANY)
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, membership)
    except OSError:
        pass                                  # multicast yo'q — broadcast / to'g'ridan-to'g'ri javob qoladi
    try:
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
    except OSError:
        pass
    return sock


def discover(timeout: float = BROADCAST_TIMEOUT, *, host: str | None = None) -> list[FoundTerminal]:
    """Tarmoqdagi terminallarni topadi (multicast + broadcast yoki bitta manzil).

    Ko'prik doimiy port ochmaydi (K12): soket faqat qidiruv paytida (bir necha soniya) ochiq turadi.
    """
    found: dict[str, FoundTerminal] = {}
    try:
        sock = _socket()
    except OSError as e:      # tarmoq yo'q / ruxsat yo'q — jim (qo'lda kiritish qoladi)
        log.debug("discover: soket ochilmadi — %s", e)
        return []
    try:
        sock.settimeout(0.5)
        message = probe_message()
        targets = [(host, SADP_PORT)] if host else [(SADP_GROUP, SADP_PORT), ("255.255.255.255", SADP_PORT)]
        for target in targets:
            try:
                sock.sendto(message, target)
            except OSError as e:
                log.debug("discover: %s ga yuborilmadi — %s", target[0], e)
        import time

        deadline = time.monotonic() + max(0.5, timeout)
        while time.monotonic() < deadline:
            try:
                data, addr = sock.recvfrom(65535)
            except socket.timeout:
                continue
            except OSError:
                break
            fields = parse_sadp(data)
            serial = str(fields.get("serial") or "").strip()
            if not serial or serial in found:
                continue
            try:
                port = int(fields.get("http_port") or 80)
            except (TypeError, ValueError):
                port = 80
            found[serial] = FoundTerminal(serial=serial, host=fields.get("host") or addr[0],
                                          model=fields.get("model", ""), firmware=fields.get("firmware", ""),
                                          http_port=port)
    finally:
        sock.close()
    return list(found.values())


def probe_http(host: str, port: int = 80, *, username: str = "", password: str = "",
               timeout: float = 5.0) -> FoundTerminal | None:
    """Zaxira yo'l: `deviceInfo` dan seriya raqamini o'qish (odatda parol kerak)."""
    from .hikvision import HikvisionTerminal, TerminalError

    terminal = HikvisionTerminal(host, port, username, password, timeout=timeout)
    try:
        info = terminal.info()
    except TerminalError as e:
        log.debug("probe_http %s: %s", host, e.message)
        return None
    finally:
        terminal.close()
    if not info.serial:
        return None
    return FoundTerminal(serial=info.serial, host=host, model=info.model,
                         firmware=info.firmware, source="http")


def match_expected(found: list[FoundTerminal], expected: set[str]) -> list[FoundTerminal]:
    """Topilganlardan kutilgan seriya raqamlariga mos keladiganini ajratadi (Q12, B60).

    Server baribir o'zi tekshiradi; bu faqat ko'prik tomonidagi qulaylik.
    """
    return [t for t in found if t.serial in expected]
