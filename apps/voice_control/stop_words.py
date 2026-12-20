"""Ovozli boshqaruv: TTS o‘qiyotganda «to‘xta» buyrug‘ini ko‘p tilli aniqlash.

TTS paytida brauzer `SpeechRecognition` ikkinchi marta ochilmaydi (Chrome ikkita sessiyani
bir-birini bekor qiladi). Buning o‘rniga qisqa VAD bo‘lagi shu yerga yuboriladi va matn
faqat to‘xtatish so‘zlari lug‘ati bilan solishtiriladi — boshqa gap buyruq bo‘lib ketmaydi.

`is_stop_phrase` — sof funksiya (bazasiz, tarmoqsiz); `language_plan` — mavjud tinyasr
tillari ichidan tekshirish tartibini tanlaydi.
"""
from __future__ import annotations

import re

_APOS = "'’‘`ʻʼʹ"
_STRIP = re.compile(r"[^a-z0-9а-яёўқғҳұңөүәһі' ]+", re.I)
_SPACES = re.compile(r"\s+")

# Aniq so‘zlar (normalizatsiyadan keyin: apostrof yo‘q, kichik harf)
STOP_WORDS = {
    "toxta", "toxtang", "toxtating", "toxtat", "toxtatsin", "toxtab", "toxtasin",
    "tohta", "tokhta", "tuxta", "tuhta", "toqta", "tokta", "toktat", "tokto", "dokta",
    "tox", "toh", "toxt", "toxtov", "tuxtov", "toxtash", "tuxtash",
    "тўхта", "тухта", "тўхтанг", "тухтанг", "тўхтатинг", "тухтатинг",
    "тўхтат", "тухтат", "тўхтаб", "тухтаб", "тўхтасин", "тухтасин", "тўхташ", "тухташ",
    "bas", "boldi", "yetar", "yetadi", "yetsin", "tamom", "tugat", "tugating",
    "stop", "stopit", "stops", "stopped", "stopp", "halt", "wait", "cancel", "enough",
    "quiet", "silence", "pause", "freeze", "stfu",
    "стоп", "стопп", "хватит", "перестань", "перестаньте", "прекрати", "прекратите",
    "остановись", "остановитесь", "замолчи", "молчи", "тихо", "тише", "довольно",
    "отмена", "отмени", "погоди", "подожди",
    "hvatit", "khvatit", "xvatit", "perestan", "perestante", "prekrati", "prekratite",
    "ostanovis", "ostanovys", "ostanovites", "zamolchi", "molchi", "tixo", "tishe",
    "dovolno", "otmena", "otmeni", "pogodi", "podojdi", "podozhdi",
    "тоқта", "токта", "тоқтаңыз", "токто", "токтот", "докта",
    "dur", "durdur", "sus", "yeter", "tamam", "bes", "ист", "бас",
}
STOP_STEMS = (
    "toxta", "tohta", "tokhta", "tuxta", "tuhta", "toxtat", "toxtang", "toqta", "tokta", "tokto", "dokta",
    "тўхта", "тухта",
    "stop", "stopp", "halt", "wait", "cancel", "enough", "quiet", "silence", "pause", "freeze",
    "yeter", "durdur", "tamam", "tugat", "yetar", "yetsin",
    "ostanov", "perestan", "prekrati", "zamolchi", "molchi", "hvatit", "khvatit", "xvatit",
    "tixo", "tishe", "dovolno", "otmen", "pogodi", "podojdi", "podozhdi",
    "тоқта", "токта", "токто", "докта", "останов", "перестан", "прекрат", "замолч", "хватит", "отмен",
)
STOP_FILLERS = {
    "iltimos", "please", "pls", "plz", "hey", "ey", "эй", "voy", "пожалуйста",
    "endi", "now", "hozir", "darhol", "tez", "mayli", "ok", "okay", "just",
    "ну", "давай", "сейчас", "chi", "чи", "a", "minute", "секунду",
    "deb", "de", "deyish", "deydi", "qoy", "qoying", "bol", "boling", "turing", "tur", "tursin",
    "qil", "qilib", "qiling", "gapir", "gapirma", "gapirmang", "gapirish", "gapirishni", "ku", "da",
}
STOP_PHRASES = {
    "toxtab tur", "toxta endi", "toxta iltimos", "stop now", "stop it", "stop talking",
    "stop please", "please stop", "shut up", "hold on", "never mind", "wait a minute",
    "wait a second", "just stop", "стоп пожалуйста", "перестань говорить",
    "хватит говорить", "тихо тихо",
}


def stop_key(text: str) -> str:
    s = str(text or "").lower()
    s = re.sub(r"[" + re.escape(_APOS) + r"]", "'", s)
    s = _STRIP.sub(" ", s)
    s = s.replace("'", "")
    return _SPACES.sub(" ", s).strip()


def _edit_distance(a: str, b: str) -> int:
    if abs(len(a) - len(b)) > 1:
        return 2
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (0 if ca == cb else 1))
        prev = cur
    return prev[-1]


def is_stop_token(tok: str) -> bool:
    if not tok:
        return False
    if tok in STOP_WORDS:
        return True
    for st in STOP_STEMS:
        if tok == st:
            return True
        if len(st) >= 4 and len(tok) >= len(st) and tok.startswith(st):
            return True
        if len(st) >= 5 and len(tok) >= 4 and abs(len(tok) - len(st)) <= 1 and _edit_distance(tok, st) <= 1:
            return True
    return False


def is_stop_phrase(text: str) -> bool:
    """Matn faqat to‘xtatish so‘zi (va to‘ldiruvchilar)dan iboratmi.

    Boshqa so‘zlar qatnashsa (masalan, oddiy savol yoki TTS ovozi) — False. Shu bilan TTS
    paytida «boshqa gap eshitilmaydi» qoidasi saqlanadi.
    """
    key = stop_key(text)
    if not key:
        return False
    if key in STOP_PHRASES:
        return True
    kept = [t for t in key.split(" ") if t and t not in STOP_FILLERS]
    if not kept:
        return False
    kept_key = " ".join(kept)
    if kept_key in STOP_PHRASES:
        return True
    if len(kept) == 1:
        return is_stop_token(kept[0])
    if len(kept) > 3:
        return False
    # ASR ba'zan «to'x ta» / «to x ta» kabi bo'lib yozadi — qo'shib ham tekshiramiz
    joined = "".join(kept)
    if is_stop_token(joined):
        return True
    return all(is_stop_token(t) for t in kept)


def language_plan(requested: str, available: list[str] | tuple[str, ...] | None) -> list[str]:
    """Tinyasr tillari ichidan tekshirish tartibi (avval so‘ralgan til, keyin qo‘shni tillar)."""
    avail = [str(x).strip() for x in (available or []) if str(x).strip()]
    by_low = {a.lower(): a for a in avail}

    def pick(*needles: str) -> str | None:
        # avval ANIQ moslik (masalan, «uz-latn» ni «uz-latin-russian» deb adashtirmasin),
        # keyin qismiy moslik
        for needle in needles:
            if needle in by_low:
                return by_low[needle]
        for needle in needles:
            for low, original in by_low.items():
                if low.startswith(needle) or needle in low:
                    return original
        return None

    req = str(requested or "").strip().lower()
    plan: list[str] = []

    def add(code: str | None) -> None:
        if code and code not in plan:
            plan.append(code)

    if req == "ru":
        add(pick("russian", "ru"))
        add(pick("en"))
        add(pick("uz-latn", "uz-latin"))
    elif req == "en":
        add(pick("en"))
        add(pick("uz-latn", "uz-latin"))
        add(pick("russian"))
    else:
        add(pick("uz-latn"))
        add(pick("russian"))
        add(pick("en"))
        add(pick("uz-cyrl"))
    if not plan:
        # Model hali yuklanmagan bo‘lsa — standart tinyasr kodlari (xato bo‘lsa route o‘tkazadi)
        plan = [req if req in ("uz", "ru", "en") else "uz", "en", "ru"]
    return plan[:3]
