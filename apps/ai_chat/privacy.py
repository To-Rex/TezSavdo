"""Shaxsiy ma'lumotni niqoblash: AI provayderga (tashqi xizmatga) ketadigan vosita natijalarida.

Kompaniya sozlamasi (`ai_settings`, kalit `privacy`: `{"mask": "OFF" | "CONTACTS" | "STRICT"}`), standart — OFF
(hech narsa o'zgarmaydi). Yoqilganda yordamchi o'qigan ma'lumot MODELGA niqoblangan holda boradi:

  * CONTACTS — aloqa va hujjat ma'lumotlari: telefon, email, manzil, pasport / JSHSHIR, karta raqami, tug'ilgan sana
    (ustun nomi bo'yicha) + matn ichidagi telefon, email va karta raqamlari (naqsh bo'yicha);
  * STRICT — yuqoridagilar + odam ismi ustunlari (full_name, first_name, last_name, customer_name…); so'rov odamlar
    jadvaliga (mijozlar, foydalanuvchilar…) tegsa oddiy `name` ustuni ham ism hisoblanadi (tovar nomi niqoblanmaydi).

Sahifadagi «batafsil» jadvalda foydalanuvchining o'zi haqiqiy ma'lumotni ko'radi (u baribir o'z roli doirasida
ko'ra oladi) — niqob faqat tashqariga ketadigan nusxada. Foydalanuvchi o'zi yozgan xabar va biriktirgan fayl
niqoblanmaydi. Model niqoblangan qiymatni ko'radi, shuning uchun javobida ham niqoblangan holda chiqadi.
"""
from __future__ import annotations

import re
from typing import Any

OFF, CONTACTS, STRICT = "OFF", "CONTACTS", "STRICT"
LEVELS = {OFF: "O'chiq — ma'lumot o'zgarmagan holda boradi",
          CONTACTS: "Aloqa ma'lumotlari — telefon, email, manzil, pasport, karta niqoblanadi",
          STRICT: "Qat'iy — aloqa ma'lumotlari va odam ismlari niqoblanadi"}

_CONTACT_COL = re.compile(
    r"(phone|telefon|(^|_)tel(_|$)|mobile|whatsapp|telegram_(id|chat|username)|e_?mail|pass?port|pinfl|jshshir|"
    r"card_(number|no|pan)|(^|_)pan($|_)|address|manzil|birth|tugilgan|(^|_)dob($|_))", re.I)
_NAME_COL = re.compile(
    r"(^|_)(full_?name|first_?name|last_?name|middle_?name|sur_?name|patronymic|fio|customer_name|client_name|"
    r"owner_name|contact_name|contact_person|recipient_name|user_?name)($|_)", re.I)
_PLAIN_NAME = re.compile(r"^(name|title_name|customer|client|cashier|seller|courier)$", re.I)
PEOPLE_TABLES = re.compile(r"\b(customers|users|customer_accounts|kitchen_staff|telegram_courier_links|working_sessions)\b", re.I)
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE = re.compile(r"(?<![\d.])\+?998[\s\-()]*\d{2}[\s\-()]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2}(?!\d)")
_CARD = re.compile(r"(?<!\d)(?:8600|9860|5614|6262)[\s\-]?\d{4}[\s\-]?\d{4}[\s\-]?\d{4}(?!\d)")


def level_of(setting: dict | None) -> str:
    value = str((setting or {}).get("mask") or OFF).upper()
    return value if value in LEVELS else OFF


def _mask(value: Any) -> Any:
    """Qiymatni niqoblaydi: boshi va oxiridan bir-ikki belgi qoladi (qatorlarni farqlash uchun)."""
    if value is None or value == "":
        return value
    text = str(value)
    if "@" in text:
        name, _, domain = text.partition("@")
        return (name[:1] or "•") + "•••@" + domain
    if len(text) <= 4:
        return "•••"
    return text[:2] + "•" * min(len(text) - 4, 6) + text[-2:]


def _mask_name(value: Any) -> Any:
    if value is None or value == "":
        return value
    return " ".join((w[:1] + "•••") for w in str(value).split()[:3])


def mask_text(text: str) -> str:
    """Matn ichidagi telefon, email va karta raqamlarini niqoblaydi."""
    text = _EMAIL.sub(lambda m: _mask(m.group(0)), text)
    text = _CARD.sub(lambda m: m.group(0)[:4] + " •••• •••• " + m.group(0)[-4:], text)
    return _PHONE.sub(lambda m: "+998•••••••" + re.sub(r"\D", "", m.group(0))[-2:], text)


def _column_masker(name: str, level: str, people: bool = False):
    if _CONTACT_COL.search(name):
        return _mask
    if level == STRICT and (_NAME_COL.search(name) or (people and _PLAIN_NAME.match(name))):
        return _mask_name
    return None


def apply(content: Any, level: str, people: bool = False) -> tuple[Any, list[str]]:
    """Vosita natijasini niqoblaydi. (yangi natija, niqoblangan ustun / kalit nomlari). Asl obyekt o'zgarmaydi.
    `people` — so'rov odamlar jadvaliga tegadi (`PEOPLE_TABLES`): STRICT rejimda `name` ustuni ham ism."""
    if level not in (CONTACTS, STRICT):
        return content, []
    touched: list[str] = []

    def note(name: str) -> None:
        if name not in touched:
            touched.append(name)

    def walk(node: Any) -> Any:
        if isinstance(node, str):
            return mask_text(node)
        if isinstance(node, list):
            return [walk(x) for x in node]
        if not isinstance(node, dict):
            return node
        columns, rows = node.get("columns"), node.get("rows")
        if isinstance(columns, list) and isinstance(rows, list):      # SQL natijasi: ustun nomi bo'yicha
            maskers = [_column_masker(str(c), level, people) for c in columns]
            for c, fn in zip(columns, maskers):
                if fn is not None:
                    note(str(c))
            out_rows = []
            for row in rows:
                if not isinstance(row, (list, tuple)):
                    out_rows.append(walk(row))
                    continue
                out_rows.append([fn(v) if (fn := maskers[i] if i < len(maskers) else None) is not None else walk(v)
                                 for i, v in enumerate(row)])
            return {**{k: walk(v) for k, v in node.items() if k not in ("columns", "rows")}, "columns": columns, "rows": out_rows}
        out = {}
        for key, value in node.items():
            fn = _column_masker(str(key), level) if isinstance(value, (str, int, float)) and not isinstance(value, bool) else None
            if fn is not None and value not in ("", None):
                note(str(key))
                out[key] = fn(value)
            else:
                out[key] = walk(value)
        return out

    return walk(content), touched
