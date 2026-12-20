"""Bitta terminal — kirish ham, chiqish ham («Kirish va chiqish»). SOF qoida (bazasiz).

Egasining talabi (2026-12-03): zalda ikkita emas, BITTA yuz terminali bo'lishi mumkin — odam kirganda ham,
chiqqanda ham shu terminalga qaraydi. Ikkinchi o'quvchi qo'shilmaydi (egasining qarori).

Terminal o'zi yo'nalishni BILMAYDI: bitta kamera, hodisada yo'nalish maydoni yo'q — faqat «o'quvchi
raqami» (`cardReaderNo`, doim 1) va eshik raqami (haqiqiy DS-K1T343EFWX V4.48.0 da tekshirilgan). Shu
sabab yo'nalishni SERVER a'zoning oxirgi tashrifidan aniqlaydi:

  * zalda ochiq tashrifi bor (kirgan, hali chiqmagan, `auto_checkout_hours` o'tmagan) → CHIQISH;
  * yo'q → KIRISH (oddiy kirish yo'li: baho, tashrif, limit).

Takroriy skaner: kamera oldida turgan odam bir necha marta o'qiladi. Kirgandan yoki chiqqandan keyin
`passage_gap_minutes` ichidagi skaner hech narsani o'zgartirmaydi — faqat jurnalga yoziladi (aks holda
kirgan zahoti «chiqib» ketardi).

Chiqishda skaner qilinmasa (birov bilan birga chiqib ketdi) — tashrif `auto_checkout_hours` dan keyin
o'zi yopilgan hisoblanadi, keyingi skaner yana kirish bo'ladi.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional

IN, OUT, BOTH = "IN", "OUT", "BOTH"
DIRECTIONS = (IN, OUT, BOTH)
TITLES = {IN: "Kirish", OUT: "Chiqish", BOTH: "Kirish va chiqish"}

ENTER, EXIT, REPEAT = "ENTER", "EXIT", "REPEAT"
#: takroriy skaner — jurnaldagi sabab kodi
REPEAT_REASON = "repeat_scan"


def normalize_direction(value, default: str = IN) -> str:
    """Saytdan / ko'prikdan kelgan qiymat → `IN` | `OUT` | `BOTH` (noma'lum — `default`)."""
    text = str(value or "").strip().upper()
    return text if text in DIRECTIONS else default


@dataclass(frozen=True)
class LastVisit:
    """A'zoning hodisa vaqtigacha bo'lgan oxirgi (bekor qilinmagan) tashrifi."""

    checked_in_at: datetime
    checked_out_at: Optional[datetime] = None


@dataclass(frozen=True)
class Passage:
    action: str                 # ENTER | EXIT | REPEAT
    direction: str              # IN | OUT — jurnalga shu yoziladi (hisobotlar avvalgidek)
    reason: str = ""


def is_open(last: Optional[LastVisit], *, now: datetime, max_stay: timedelta) -> bool:
    """Zalda: tashrif ochiq va `max_stay` (`auto_checkout_hours`) hali o'tmagan."""
    if last is None or last.checked_out_at is not None:
        return False
    return last.checked_in_at <= now < last.checked_in_at + max_stay


def is_stale(last: Optional[LastVisit], *, now: datetime, max_stay: timedelta) -> bool:
    """Ochiq qolib ketgan eski tashrif (chiqishda skaner qilinmagan) — hisobga olinmaydi."""
    return last is not None and last.checked_out_at is None and now >= last.checked_in_at + max_stay


def inside_until(last: Optional[LastVisit], *, now: datetime, max_stay: timedelta) -> Optional[datetime]:
    """Zalda bo'lsa — qachongacha shunday hisoblanadi (avtomatik chiqish vaqti), aks holda `None`."""
    if not is_open(last, now=now, max_stay=max_stay):
        return None
    return last.checked_in_at + max_stay        # type: ignore[union-attr]


def resolve(last: Optional[LastVisit], *, now: datetime, gap: timedelta, max_stay: timedelta) -> Passage:
    """Bitta terminaldagi o'tish: kirish, chiqish yoki takroriy skaner."""
    if is_open(last, now=now, max_stay=max_stay):
        if now - last.checked_in_at < gap:                     # type: ignore[union-attr]
            return Passage(REPEAT, IN, REPEAT_REASON)          # kirishdagi takroriy skaner
        return Passage(EXIT, OUT)
    if last is not None and last.checked_out_at is not None:
        since = now - last.checked_out_at
        if timedelta(0) <= since < gap:
            return Passage(REPEAT, OUT, REPEAT_REASON)         # chiqishdagi takroriy skaner
    return Passage(ENTER, IN)


def denied_direction(last: Optional[LastVisit], *, now: datetime, max_stay: timedelta) -> str:
    """Rad etilgan urinish qaysi tomonga edi: zalda bo'lsa — chiqishga (xodim ko'rishi kerak)."""
    return OUT if is_open(last, now=now, max_stay=max_stay) else IN
