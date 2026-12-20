"""Terminal hodisa kodlari — YAGONA jadval (panel tarixi ham, serverga ketadigan tashrif ham shundan).

Ilgari ikki jadval bor edi va bir-biriga zid edi: panel (`control.MINOR`) 21/22/23/24/27/28 ni yuz /
notanish deb ko'rsatardi, serverga tashrif yaratadigan `events.classify` esa ularni bilmasdi. Natijada
panel bir narsani, sayt boshqa narsani ko'rsatardi.

Kodlar Hikvision kirish nazorati hodisalari ro'yxatidan (`major = 5`, HCNetSDK «Access Control Event»):

  * **odam o'tdi** — 1 (karta), 2 (karta + parol), 16 (ko'p bosqichli tasdiq), 38 (barmoq izi),
    75 (yuz);
  * **odam rad etildi** — 3/4/5 (karta + parol xato / kechikdi), 6 (huquq yo'q), 7 (ruxsat vaqti emas),
    8 (muddati o'tgan), 9 (notanish karta), 39 (barmoq izi mos emas), 76 (yuz mos emas);
  * **eshik holati** (odam emas) — 21 qulf ochildi, 22 qulf yopildi, 23/24 chiqish tugmasi, 25/26 eshik
    ochildi / yopildi, 27 eshik ruxsatsiz ochildi, 28 eshik uzoq ochiq qoldi. Bu yozuvlarda xodim
    raqami bo'lmaydi — ularni «notanish yuz» deb ko'rsatish xato edi (qulf har o'tishdan keyin ochilib-
    yopiladi, shuning uchun tarixda ular ko'p).

Haqiqiy qurilmada tekshirish: `python -m mxbridge --events 192.168.1.64 --login admin --password …`
xom hodisalarni (kod, xodim raqami, tasdiqlash usuli) ko'rsatadi — kod jadvali shu bilan solishtiriladi.
Notanish kod yashirilmaydi: panelda «Hodisa #kod» bo'lib ko'rinadi, serverga yuborilmaydi.
"""
from __future__ import annotations

from dataclasses import dataclass

#: kirish nazorati hodisasi
ACCESS_MAJOR = 5

#: o'tish (odam) — kod → (vosita, matn)
PASS: dict[int, tuple[str, str]] = {
    1: ("CARD", "Karta bilan o'tdi"),
    2: ("CARD", "Karta va parol bilan o'tdi"),
    16: ("MULTI", "Ko'p bosqichli tasdiq bilan o'tdi"),
    38: ("FINGERPRINT", "Barmoq izi bilan o'tdi"),
    75: ("FACE", "Yuz bilan o'tdi"),
}

#: rad etildi (odam) — kod → (vosita, matn)
DENIED: dict[int, tuple[str, str]] = {
    3: ("CARD", "Karta paroli xato"),
    4: ("CARD", "Karta paroli kiritilmadi"),
    5: ("CARD", "Karta paroli kechikdi"),
    6: ("CARD", "Ruxsat yo'q"),
    7: ("CARD", "Ruxsat vaqti emas"),
    8: ("CARD", "Muddati o'tgan"),
    9: ("CARD", "Notanish karta"),
    39: ("FINGERPRINT", "Barmoq izi mos kelmadi"),
    76: ("FACE", "Yuz mos kelmadi"),
}

#: eshik holati — odam emas (serverga yuborilmaydi)
DOOR: dict[int, str] = {
    21: "Qulf ochildi",
    22: "Qulf yopildi",
    23: "Chiqish tugmasi bosildi",
    24: "Chiqish tugmasi qo'yib yuborildi",
    25: "Eshik ochildi",
    26: "Eshik yopildi",
    27: "Eshik ruxsatsiz ochildi",
    28: "Eshik uzoq ochiq qoldi",
}

PASS_RESULT, DENIED_RESULT, DOOR_RESULT, UNKNOWN_RESULT = "PASS", "DENIED", "DOOR", "UNKNOWN"


@dataclass(frozen=True)
class Meaning:
    """Bitta hodisaning ma'nosi."""

    result: str          # PASS | DENIED | DOOR | UNKNOWN
    means: str           # FACE | CARD | FINGERPRINT | MULTI | "" (eshik / noma'lum)
    title: str
    person: bool         # odamga tegishli hodisami (eshik holati emas)


def _int(value) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def meaning(event: dict) -> Meaning | None:
    """Hodisa → ma'nosi. Kirish nazorati hodisasi bo'lmasa — `None`.

    Yuz / karta: avval kod, bo'lmasa `currentVerifyMode` (masalan `cardOrFace` rejimida karta kodi
    bilan kelgan yuz o'tishi).
    """
    if _int(event.get("major")) != ACCESS_MAJOR:
        return None
    minor = _int(event.get("minor"))
    mode = str(event.get("currentVerifyMode") or "").lower()
    if minor in PASS:
        means, title = PASS[minor]
        if means == "CARD" and "face" in mode:
            means, title = "FACE", "Yuz bilan o'tdi"
        return Meaning(PASS_RESULT, means, title, True)
    if minor in DENIED:
        means, title = DENIED[minor]
        return Meaning(DENIED_RESULT, means, title, True)
    if minor in DOOR:
        return Meaning(DOOR_RESULT, "", DOOR[minor], False)
    return Meaning(UNKNOWN_RESULT, "", f"Hodisa #{minor}", False)


def employee_of(event: dict) -> str:
    return str(event.get("employeeNoString") or event.get("employeeNo") or "")
