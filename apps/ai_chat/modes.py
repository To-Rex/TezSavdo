"""Javob uslubi (rejim): Oddiy / Normal / Ekspert — KIM BILAN gaplashayotgani uchun, tejash uchun EMAS.

Uchala rejimda yordamchi bir xil ishlaydi: o'sha vositalar, o'sha tekshiruv, o'sha aniqlik va to'liqlik. Farqi — faqat
tushuntirish uslubi: Oddiy — texnik bo'lmagan odamga kundalik so'zlar bilan qisqa va lo'nda; Normal — avvalgidek;
Ekspert — mutaxassisga chuqur va mukammal.

Qanday yetadi: rejim har FOYDALANUVCHI xabarida saqlanadi (`ai_chat_messages.answer_mode`) va modelga boradigan tarixda
o'sha xabar oxiriga qisqa ko'rsatma bo'lib qo'shiladi (`note`). Tizim matni o'zgarmaydi — provayder keshi (bir xil rolli
foydalanuvchilar bo'lishadigan prefiks) buzilmaydi; tarix ham har yurishda bir xil (ko'rsatma saqlangan rejimdan yasaladi).
Rejimsiz eski xabarlar — ko'rsatmasiz (avvalgidek). Foydalanuvchi tanlovi eslab qolinadi (`ai_settings`, `mode:<egasi>`).
"""
from __future__ import annotations

from typing import Optional

SIMPLE, NORMAL, EXPERT = "SIMPLE", "NORMAL", "EXPERT"
MODES = (SIMPLE, NORMAL, EXPERT)
DEFAULT = NORMAL
TITLES = {SIMPLE: "Oddiy", NORMAL: "Normal", EXPERT: "Ekspert"}
HINTS = {
    SIMPLE: "Hamma tushunadigan qilib: kundalik so'zlar, atamasiz, qisqa va lo'nda",
    NORMAL: "Odatdagidek: aniq, kerakli atamalar bilan, ortiqcha gapsiz",
    EXPERT: "Mutaxassisga: chuqur va mukammal — maydonlar, chekka holatlar, sabablar, to'liq misollar",
}

_NOTES = {
    SIMPLE: ("[Javob uslubi — ODDIY. Suhbatdosh texnik bo'lmagan oddiy odam. Ma'lumotni boshqa uslublardagidek TO'LIQ tekshir "
             "(vositalar, hujjatlar) — faqat tushuntirishni soddalashtir: kundalik so'zlar, atamalarsiz (zarur atama bo'lsa — "
             "qavs ichida oddiy so'z bilan izohla), qisqa jumlalar, kerak bo'lsa hayotiy misol. Kod, JSON, manzil va maydon "
             "nomlarini faqat so'ralsa ber. Qisqa va lo'nda, lekin muhim narsani tashlab ketma va faktni soddalashtirib buzma.]"),
    NORMAL: "[Javob uslubi — NORMAL: odatdagi qoidalar.]",
    EXPERT: ("[Javob uslubi — EKSPERT. Suhbatdosh tajribali mutaxassis (dasturchi, integrator, tahlilchi). Chuqur va mukammal "
             "javob ber: aniq atamalar; maydonlar, turlari va majburiyligi; chekka holatlar va cheklovlar; xato kodlari va "
             "sabablari; nima uchun shunday ishlashi; to'liq misollar (so'rov / javob). Bu uslub umumiy «qisqa javob» qoidasidan "
             "ustun, lekin suv qo'shma. Ruxsatlar va ichki tuzilish maxfiyligi o'zgarmaydi.]"),
}


# Ovozli suhbat (real vaqtli call sahifasi): javob ovoz bilan o'qiladi. Tizim matniga QO'SHILMAYDI (kesh buzilmasin) —
# faqat shu yurishning oxirgi foydalanuvchi xabariga ko'rsatma bo'lib qo'shiladi (`agent._history(voice=True)`).
VOICE_NOTE = (
    "[Ovozli suhbat — javobing ovoz bilan o'qiladi. O'zbek tilida (lotin yozuvida), tabiiy va ravon gapirish uslubida "
    "yoz: birinchi jumlada javobning o'zi; oddiy savolga 1–3 qisqa jumla yetarli, batafsil tushuntirish so'ralsa "
    "4–6 jumla — bitta bog'langan matn (kerak bo'lsa qisqa paragraflar). Jadval, markdown belgilari, kod blok, uzun "
    "ro'yxat va havolalar ishlatma. Sonlarni gapirishga qulay yoz (masalan 1 250 000 so'm). Faqat savolga javob ber, "
    "ortiqcha kirish so'zlarisiz.]"
)


def voice_note() -> str:
    """Ovozli suhbat uchun qisqa ko'rsatma (bo'sh joy yo'q)."""
    return VOICE_NOTE


def normalize(value) -> Optional[str]:
    """Tanilgan rejim yoki None (noma'lum / bo'sh)."""
    v = str(value or "").strip().upper()
    return v if v in MODES else None


def note(mode: Optional[str]) -> str:
    """Modelga boradigan xabar oxiridagi ko'rsatma; rejimsiz (eski) xabar — bo'sh."""
    return _NOTES.get(normalize(mode) or "", "")


def setting_key(owner: Optional[int]) -> str:
    return f"mode:{owner if owner is not None else 0}"


async def preference(session, owner: Optional[int]) -> str:
    """Foydalanuvchining eslab qolingan tanlovi (yo'q — NORMAL). O'qib bo'lmasa — standart."""
    from apps.ai_chat import usage
    try:
        return normalize((await usage.get_setting(session, setting_key(owner))).get("mode")) or DEFAULT
    except Exception:  # noqa: BLE001 — sozlama o'qilmasa suhbat to'xtamaydi
        await session.rollback()
        return DEFAULT


async def remember(session, owner: Optional[int], mode: str, username: str = "") -> None:
    """Tanlovni yozadi (chaqiruvchi commit qiladi)."""
    from apps.ai_chat import usage
    await usage.set_setting(session, setting_key(owner), {"mode": mode}, username)


def options() -> list[dict]:
    return [{"key": m, "title": TITLES[m], "hint": HINTS[m]} for m in MODES]
