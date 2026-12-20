"""Drayver interfeysi — Hikvision birinchi, Dahua / ZKTeco keyin shu interfeysga qo'shiladi (K7).

Backend hech qachon konkret ishlab chiqaruvchini bilmaydi: u faqat `fitness_terminal_*` jadvallari
va buyruqlar bilan ishlaydi. Yangi ishlab chiqaruvchi qo'shilsa backend o'zgarmaydi.
"""
from __future__ import annotations

from datetime import datetime
from typing import Protocol, runtime_checkable


class DriverError(Exception):
    """Drayver xatosi — saytga ketadigan barqaror kod bilan (K19)."""

    def __init__(self, message: str, code: str = "UNKNOWN") -> None:
        super().__init__(message)
        self.message = message
        self.code = code


@runtime_checkable
class TerminalDriver(Protocol):
    """Bitta terminal bilan ishlash uchun eng kichik shartlar to'plami."""

    serial: str

    def close(self) -> None: ...

    def info(self) -> object:
        """Model, seriya raqami, proshivka."""

    def count_people(self) -> int: ...

    def list_people(self, limit: int = 500, search: str = "") -> list:
        """Ro'yxatdagi yozuvlar (biz faqat `mx…` lariga tegamiz — Q5)."""

    def upsert_person(self, employee_no: str, name: str, *, begin: datetime | None = None,
                      end: datetime | None = None) -> None:
        """Odamni qo'shadi yoki muddatini yangilaydi (OPEN holati)."""

    def close_person(self, employee_no: str, name: str = "") -> None:
        """Vaqtincha yopadi: yozuv va rasm qoladi, muddat o'tgan qilinadi (CLOSED)."""

    def delete_person(self, employee_no: str) -> None:
        """Butunlay o'chiradi, sig'im bo'shaydi (ABSENT)."""

    def set_face(self, employee_no: str, jpeg: bytes) -> None: ...

    def delete_face(self, employee_no: str) -> None: ...

    def capture_face(self) -> bytes: ...

    def stream_events(self):
        """Uzoq ochiq oqim — har hodisa dict (`serialNo`, `employeeNoString`, `time`, …)."""

    def events_since(self, after_serial: str | None, limit: int = 100) -> list[dict]:
        """Tarixdan o'tkazib yuborilgan hodisalar (K30)."""

    def set_time(self, when: datetime | None = None) -> None: ...

    def picture(self, path: str) -> bytes:
        """Terminal saqlagan hodisa surati (`pictureURL` yo'li) — JPEG."""

    def event_picture(self, serial_no: str) -> bytes | None:
        """Hodisa raqami bo'yicha surat (bo'lmasa / terminal o'chirib yuborgan bo'lsa — `None`)."""


def driver_for(vendor: str, *args, **kwargs) -> TerminalDriver:
    """Ishlab chiqaruvchi bo'yicha drayver. Noma'lum — xato (jimgina noto'g'ri drayver ishlatilmaydi)."""
    name = (vendor or "hikvision").strip().lower()
    if name in ("hikvision", "hik", "ds-k1t343"):
        from .hikvision import HikvisionTerminal

        return HikvisionTerminal(*args, **kwargs)
    raise DriverError(f"qo'llab-quvvatlanmaydigan terminal ishlab chiqaruvchisi: {vendor!r}", "UNKNOWN")
