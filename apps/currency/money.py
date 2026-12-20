"""Valyuta hisobi — sof yordamchilar (bazaga tegmaydi).

Qoidalar (`docs/MULTI_CURRENCY.md`):
* asosiy valyuta — so'm (`BASE = "UZS"`); kurs — 1 birlik valyuta necha so'm;
* mavjud summa ustunlari (`total_amount`, `price`, `amount`, …) HAR DOIM so'mda — hisobotlar, keshbek, fiskal chek va
  eski 1C maydonlari shularga qaraydi; valyutadagi qiymat yonida turadi (`*_cur`, `currency`, `currency_rate`);
* so'mdagi sotuvda `*_cur` bo'sh qoladi va hamma narsa avvalgidek ishlaydi;
* yaxlitlash yo'q — faqat pulning o'z aniqligi (2 kasr: tiyin / sent).
"""
from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Optional

BASE = "UZS"
ONE = Decimal("1")
CENT = Decimal("0.01")
CODE_RE = re.compile(r"^[A-Z0-9]{2,10}$")
# 860 — so'mning ISO raqamli kodi (1C «Код валюты» ni shunday yuborishi mumkin)
_ALIASES = {"SUM": BASE, "SOM": BASE, "SO'M": BASE, "SOʻM": BASE, "SO‘M": BASE, "SO’M": BASE, "СУМ": BASE, "СЎМ": BASE,
            "UZB": BASE, "860": BASE}
MAX_RATE = Decimal("1000000000")

# Ko'p uchraydigan valyutalar: nom va belgi (kassa va admin panelda ko'rsatish uchun; ro'yxatda yo'g'i — kodning o'zi)
KNOWN: dict[str, tuple[str, str]] = {
    "UZS": ("So'm", "so'm"),
    "USD": ("AQSh dollari", "$"),
    "EUR": ("Yevro", "€"),
    "RUB": ("Rossiya rubli", "₽"),
    "KZT": ("Qozog'iston tengesi", "₸"),
    "CNY": ("Xitoy yuani", "¥"),
    "GBP": ("Funt sterling", "£"),
    "TRY": ("Turk lirasi", "₺"),
    "KGS": ("Qirg'iz somi", "с"),
    "TJS": ("Tojik somoniysi", "SM"),
    "AED": ("BAA dirhami", "AED"),
}

# Dunyo valyutalari — O'zbekiston Markaziy banki kurs e'lon qiladigan qolgan valyutalar (kod → nom; `apps/currency/cbu.py`).
# Kod baribir ERKIN: ro'yxatda yo'q valyutaga ham kurs kiritish mumkin — bu ro'yxat faqat nom va tanlov uchun.
WORLD: dict[str, str] = {
    "AFN": "Afg'oniston afg'onisi",
    "AMD": "Armaniston drami",
    "ARS": "Argentina pesosi",
    "AUD": "Avstraliya dollari",
    "AZN": "Ozarbayjon manati",
    "BDT": "Bangladesh takasi",
    "BHD": "Bahrayn dinori",
    "BND": "Bruney dollari",
    "BRL": "Braziliya reali",
    "BYN": "Belorus rubli",
    "CAD": "Kanada dollari",
    "CHF": "Shveytsariya franki",
    "CUP": "Kuba pesosi",
    "CZK": "Chexiya kronasi",
    "DKK": "Daniya kronasi",
    "DZD": "Jazoir dinori",
    "EGP": "Misr funti",
    "GEL": "Gruziya larisi",
    "HKD": "Gongkong dollari",
    "HUF": "Vengriya forinti",
    "IDR": "Indoneziya rupiyasi",
    "ILS": "Isroil shekeli",
    "INR": "Hindiston rupiyasi",
    "IQD": "Iroq dinori",
    "IRR": "Eron riali",
    "ISK": "Islandiya kronasi",
    "JOD": "Iordaniya dinori",
    "JPY": "Yaponiya iyenasi",
    "KHR": "Kambodja riyeli",
    "KRW": "Koreya Respublikasi voni",
    "KWD": "Quvayt dinori",
    "LAK": "Laos kipisi",
    "LBP": "Livan funti",
    "LYD": "Liviya dinori",
    "MAD": "Marokash dirhami",
    "MDL": "Moldaviya leyi",
    "MMK": "Myanma kyati",
    "MNT": "Mongoliya tugriki",
    "MXN": "Meksika pesosi",
    "MYR": "Malayziya ringgiti",
    "NOK": "Norvegiya kronasi",
    "NZD": "Yangi Zelandiya dollari",
    "OMR": "Ummon riali",
    "PHP": "Filippin pesosi",
    "PKR": "Pokiston rupiyasi",
    "PLN": "Polsha zlotiysi",
    "QAR": "Qatar riali",
    "RON": "Ruminiya leyi",
    "RSD": "Serbiya dinori",
    "SAR": "Saudiya Arabistoni riali",
    "SDG": "Sudan funti",
    "SEK": "Shvetsiya kronasi",
    "SGD": "Singapur dollari",
    "SYP": "Suriya funti",
    "THB": "Tailand bati",
    "TMT": "Turkmaniston manati",
    "TND": "Tunis dinori",
    "UAH": "Ukraina grivnasi",
    "UYU": "Urugvay pesosi",
    "VES": "Venesuela bolivari",
    "VND": "Vetnam dongi",
    "XDR": "SDR (XVF maxsus qarz olish huquqi)",
    "YER": "Yaman riali",
    "ZAR": "Janubiy Afrika randi",
}


class CurrencyError(ValueError):
    """Valyuta maydonidagi yaroqsiz qiymat — matni foydalanuvchiga / 1C ga ko'rsatiladi."""


def normalize(code) -> str:
    """Valyuta kodi: bo'sh → so'm; katta harf; «SUM» kabi taxalluslar → UZS. Yaroqsiz kod — CurrencyError."""
    text = str(code or "").strip().upper()
    if not text:
        return BASE
    text = _ALIASES.get(text, text)
    if not CODE_RE.match(text):
        raise CurrencyError(f"valyuta kodi noto'g'ri: {code!r} (masalan USD, EUR)")
    return text


def is_base(code) -> bool:
    try:
        return normalize(code) == BASE
    except CurrencyError:
        return False


def name_of(code: str, custom: Optional[str] = None) -> str:
    return (custom or "").strip() or KNOWN.get(code, (WORLD.get(code, code), code))[0]


def symbol_of(code: str) -> str:
    return KNOWN.get(code, (code, code))[1]


def parse_number(value) -> Decimal:
    """Son: 12850, 12850.5, "12 850,50", "12850.500000" — vergul ham, nuqta ham kasr ajratgich (minglik ajratgichsiz
    yoki bo'shliq bilan). Pul maydonlaridagi «600.000 = 600 ming» taxmini bu yerda YO'Q — kurs aniq o'qiladi."""
    if isinstance(value, bool) or value is None:
        raise CurrencyError(f"son kutilgan: {value!r}")
    if isinstance(value, Decimal):
        return value
    if isinstance(value, (int, float)):
        return Decimal(str(value))
    text = str(value).strip().replace(" ", "").replace(" ", "").replace(" ", "").replace("_", "")
    if text.count(",") == 1 and "." not in text:
        text = text.replace(",", ".")
    try:
        number = Decimal(text)
    except (InvalidOperation, ValueError):
        raise CurrencyError(f"son kutilgan: {value!r}")
    if not number.is_finite():
        raise CurrencyError(f"son kutilgan: {value!r}")
    return number


def parse_rate(value, multiplier=None) -> Decimal:
    """Kurs (1 birlik valyuta necha so'm). `multiplier` — 1C dagi «kratnost»: kurs shuncha birlik uchun berilgan
    (masalan 100 RUB = 14 200 so'm → rate 14200, multiplier 100 → 142). Natija 6 kasrgacha; 0 dan katta bo'lishi shart."""
    rate = parse_number(value)
    if multiplier not in (None, "", 1, "1"):
        mult = parse_number(multiplier)
        if mult <= 0:
            raise CurrencyError(f"kratnost 0 dan katta bo'lishi kerak: {multiplier!r}")
        rate = rate / mult
    if rate >= MAX_RATE:
        raise CurrencyError(f"kurs juda katta: {value!r}")
    rate = rate.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
    if rate <= 0:
        raise CurrencyError(f"kurs 0 dan katta bo'lishi kerak: {value!r}")
    return rate


def q2(value) -> Decimal:
    """Pul aniqligi: 2 kasr (tiyin / sent)."""
    return Decimal(str(value or 0)).quantize(CENT, rounding=ROUND_HALF_UP)


def to_base(amount_cur, rate) -> Decimal:
    """Valyutadagi summa → so'm (2 kasr)."""
    return q2(Decimal(str(amount_cur or 0)) * Decimal(str(rate or ONE)))


def from_base(amount, rate) -> Decimal:
    """So'mdagi summa → valyuta (2 kasr). Kurs 0 / bo'sh bo'lsa — o'zi (so'm)."""
    rate = Decimal(str(rate or ONE))
    if rate <= 0:
        return q2(amount)
    return q2(Decimal(str(amount or 0)) / rate)


def trim(value) -> str:
    """Kursni ko'rsatish: ortiqcha nollarsiz («12850.5», «142»)."""
    text = format(Decimal(str(value)).normalize(), "f")
    return text if "." not in text else text.rstrip("0").rstrip(".")
