"""O'zbek lotin ↔ kirill transliteratsiyasi — faqat QIDIRUV uchun. Tasnif nomlari asosan kirillda
(«Совутилган лаҳм мол гўшти»), brendlar ko'pincha lotinda («Promeat»); foydalanuvchi qaysi alifboda
yozmasin topilishi kerak. Maqsad aniqlik emas, «topib berish»: har so'z uchun bir nechta variant
qaytariladi (asl, kirill, lotin), qidiruv ularni OR bilan tekshiradi."""
from __future__ import annotations

import re

APOSTROPHES = "'ʻʼ‘’`´"
_APOS_RE = re.compile(f"[{APOSTROPHES}]")
_LATIN_RE = re.compile(r"[a-z]")
_CYR_RE = re.compile(r"[а-яёўқғҳ]")
_VOWELS_LAT = set("aeiouʻ")  # ʻ — oʻ/gʻ dan keyin ham unli kabi

# Lotin → kirill: uzun birikmalar oldin (tartib muhim: oʻ/gʻ «yo» dan oldin, aks holda yoʻq → ёʻq).
_LAT_MULTI = [
    ("yoʻ", "йў"),  # yoʻq → йўқ (aks holda «yo» → ё bo'lib ketadi)
    ("oʻ", "ў"), ("gʻ", "ғ"),
    ("sh", "ш"), ("ch", "ч"), ("yo", "ё"), ("yu", "ю"), ("ya", "я"), ("ye", "е"), ("ts", "ц"),
]
_LAT_SINGLE = {
    "a": "а", "b": "б", "d": "д", "f": "ф", "g": "г", "h": "ҳ", "i": "и", "j": "ж", "k": "к", "l": "л",
    "m": "м", "n": "н", "o": "о", "p": "п", "q": "қ", "r": "р", "s": "с", "t": "т", "u": "у", "v": "в",
    "x": "х", "y": "й", "z": "з", "c": "ц", "w": "в", "ʻ": "",
}
# Kirill → lotin
_CYR_MAP = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo", "ж": "j", "з": "z", "и": "i",
    "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t",
    "у": "u", "ф": "f", "х": "x", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sh", "ъ": "ʻ", "ы": "i", "ь": "",
    "э": "e", "ю": "yu", "я": "ya", "ў": "oʻ", "қ": "q", "ғ": "gʻ", "ҳ": "h",
}


def normalize(word: str) -> str:
    """Kichik harf, apostrofning barcha ko'rinishi → ʻ."""
    return _APOS_RE.sub("ʻ", (word or "").strip().lower())


def to_cyrillic(word: str, h_as_x: bool = False) -> str:
    """Lotin so'z → kirill. `h_as_x` — «h» ni ҳ emas х deb olish (ko'pchilik x o'rniga h yozadi)."""
    w = normalize(word)
    out = []
    i = 0
    while i < len(w):
        for lat, cyr in _LAT_MULTI:
            if w.startswith(lat, i):
                out.append(cyr)
                i += len(lat)
                break
        else:
            ch = w[i]
            if ch == "e":
                # so'z boshida yoki unlidan keyin — э (электр, поэма), aks holda е (театр)
                out.append("э" if i == 0 or w[i - 1] in _VOWELS_LAT else "е")
            elif ch == "h" and h_as_x:
                out.append("х")
            else:
                out.append(_LAT_SINGLE.get(ch, ch))
            i += 1
    return "".join(out)


def to_latin(word: str, apostrophe: str = "ʻ") -> str:
    """Kirill so'z → lotin; `apostrophe` — oʻ/gʻ dagi belgi (ʻ yoki ')."""
    w = normalize(word)
    out = []
    for i, ch in enumerate(w):
        if ch == "е" and i == 0:
            out.append("ye")
        else:
            out.append(_CYR_MAP.get(ch, ch))
    return "".join(out).replace("ʻ", apostrophe)


def variants(word: str) -> list[str]:
    """Qidiruv uchun so'z variantlari: asl (normallashgan) + boshqa alifbodagi ko'rinishlari.
    Bo'sh/takror yo'q; birinchi element — asl so'z (mavjud xatti-harakat saqlanadi)."""
    base = normalize(word)
    if not base:
        return []
    out = [base]
    if _LATIN_RE.search(base):
        out += [to_cyrillic(base), to_cyrillic(base, h_as_x=True)]
    if _CYR_RE.search(base):
        out += [to_latin(base, "ʻ"), to_latin(base, "'")]
    seen: list[str] = []
    for v in out:
        if v and v not in seen:
            seen.append(v)
    return seen
