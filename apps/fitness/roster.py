"""Terminaldagi odamlar ↔ sayt ro'yxati — solishtirish (egasining talabi, 2026-12-03). SOF qoida.

Sayt qaysi a'zoni terminalga yozganini o'zi biladi (`fitness_terminal_people`: kerakli holat, muddat,
yetkazildimi). Ko'prik terminaldagi HAQIQIY ro'yxatni o'qiydi (`TERMINAL_ROSTER`) va shu yerda farq chiqadi:

  * **extra** — terminalda bor, sayt kutmaydi: qo'lda qo'shilgan odam (`manual`, Q5 — unga tegilmaydi),
    `mx…` raqamli lekin saytda yozuvi yo'q (`unknown_member`), sayt olib tashlagan bo'lishi kerak edi
    (`should_be_removed`);
  * **missing** — sayt yetkazilgan deb hisoblaydi, terminalda yo'q (o'chib ketgan / qo'lda o'chirilgan);
  * **mismatch** — ikkalasida bor, lekin muddat farq qiladi (`end_differs`) yoki yopiq bo'lishi kerak edi,
    terminalda hali kira oladi (`not_closed` — xavfli: yopiq odam o'tib ketadi);
  * **pending** — sayt hali yetkazmagan (ko'prik navbatida) — farq emas, ma'lumot uchun.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional

OPEN, CLOSED, ABSENT = "OPEN", "CLOSED", "ABSENT"

STATE_LABELS = {OPEN: "Ochiq", CLOSED: "Yopiq", ABSENT: "Terminalda yo'q"}

#: terminal holati sababi (`access.state_for` / `rules.evaluate_checkin` kodlari) → odam tilida
REASON_LABELS = {
    "ok": "Kira oladi", "inside": "Zalda — chiqishi uchun ochiq", "no_active_subscription": "Faol abonement yo'q",
    "member_inactive": "A'zo bloklangan", "cancelled": "Abonement bekor qilingan",
    "frozen": "Muzlatilgan", "not_started": "Abonement hali boshlanmagan",
    "first_visit_expired": "Birinchi tashrif muddati o'tgan", "debt": "Qarz", "visits": "Tashriflar tugagan",
    "expired": "Abonement muddati o'tgan", "time": "Tarif vaqti emas", "no_photo": "Rasm yo'q",
    "no_consent": "Rozilik belgilanmagan", "face_disabled": "Yuz terminali o'chirilgan", "deleted": "Mijoz o'chirilgan",
    "kept_too_long": "Uzoq yopiq — terminaldan olib tashlangan", "blocked": "Bloklangan",
    # xodim (2026-12-04, `access.staff_state`)
    "staff": "Xodim — kira oladi", "staff_off": "Terminalga biriktirilmagan", "staff_blocked": "Xodim bloklangan",
    "staff_deleted": "Xodim o'chirilgan",
}

#: a'zo terminalga TUSHMASA — nima qilish kerak (a'zo kartasi va «Terminalga tushmaganlar» ro'yxati)
REASON_HINTS = {
    "no_active_subscription": "Abonement soting — shundan keyin terminalga o'zi tushadi",
    "expired": "Abonementni yangilang",
    "visits": "Tashriflar tugagan — yangi abonement soting",
    "cancelled": "Abonement bekor qilingan — yangisini soting",
    "member_inactive": "A'zo bloklangan — kartada blokni oling",
    "frozen": "Abonement muzlatilgan — muzlatish tugagach o'zi ochiladi",
    "not_started": "Abonement hali boshlanmagan — boshlanish kuni o'zi ochiladi",
    "first_visit_expired": "«Birinchi tashrifdan» kutish muddati o'tgan",
    "debt": "Qarz chegaradan oshgan yoki muddati o'tgan — qarzni yoping",
    "time": "Tarif vaqti emas — vaqti kelganda o'zi ochiladi",
    "no_photo": "Rasm yuklang yoki terminalda suratga oling",
    "no_consent": "«Rozilik olindi» ni belgilang",
    "face_disabled": "«Terminallar» sahifasida yuz terminalini yoqing",
    "deleted": "Mijoz o'chirilgan",
    "staff_off": "«Terminalga biriktirish» ni yoqing",
    "staff_blocked": "Xodim bloklangan — «Xodimlar» sahifasida faollashtiring",
    "staff_deleted": "Xodim o'chirilgan",
}


def reason_hint(code: Optional[str]) -> str:
    return REASON_HINTS.get(code or "", "")


EXTRA_TITLES = {"manual": "Terminalga qo'lda qo'shilgan", "unknown_member": "Saytda yozuvi yo'q",
                "should_be_removed": "Sayt olib tashlagan, terminalda qolgan"}
MISMATCH_TITLES = {"end_differs": "Muddat farq qiladi", "not_closed": "Yopiq bo'lishi kerak, terminalda ochiq"}

TOLERANCE = timedelta(minutes=2)


def reason_label(code: Optional[str]) -> str:
    return REASON_LABELS.get(code or "ok", code or "")


def is_member_number(employee_no: str) -> bool:
    text = str(employee_no or "")
    return text.startswith("mx") and text[2:].isdigit()      # a'zo ham, xodim ham (`people.py`)


@dataclass(frozen=True)
class SiteRow:
    """Saytning shu terminal uchun qatori (`fitness_terminal_people`)."""

    employee_no: str
    customer_id: Optional[int]
    name: str
    state: str
    valid_to: Optional[datetime]
    applied: bool                 # ko'prik yetkazganini tasdiqlagan (`applied_rev >= rev`)
    user_id: Optional[int] = None  # xodim qatori (2026-12-04) — `customer_id` bo'sh


def _parse(value) -> Optional[datetime]:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.astimezone().replace(tzinfo=None) if parsed.tzinfo else parsed


def compare(site: list[SiteRow], terminal: list[dict], *, now: datetime) -> dict:
    """Farqlar. Qaytadi: `{"extra", "missing", "mismatch", "pending", "matched", "on_terminal"}`."""
    on_terminal: dict[str, dict] = {}
    for person in terminal:
        number = str(person.get("employee_no") or "")
        if number and number not in on_terminal:
            on_terminal[number] = person
    site_by_no = {row.employee_no: row for row in site}
    extra: list[dict] = []
    for number, person in on_terminal.items():
        row = site_by_no.get(number)
        if row is None:
            kind = "unknown_member" if is_member_number(number) else "manual"
        elif row.state == ABSENT and row.applied:
            kind = "should_be_removed"
        else:
            continue
        extra.append({"employee_no": number, "name": str(person.get("name") or (row.name if row else "")),
                      "kind": kind, "title": EXTRA_TITLES[kind], "end": person.get("end") or "",
                      "faces": int(person.get("faces") or 0), "fingerprints": int(person.get("fingerprints") or 0),
                      "cards": int(person.get("cards") or 0), "has_face": bool(person.get("has_face")),
                      "customer_id": row.customer_id if row else None, "user_id": row.user_id if row else None})
    missing, mismatch, pending, matched = [], [], [], 0
    for row in site:
        if row.state == ABSENT:
            continue
        if not row.applied:
            pending.append({"employee_no": row.employee_no, "name": row.name, "customer_id": row.customer_id,
                            "user_id": row.user_id, "state": row.state})
            continue
        person = on_terminal.get(row.employee_no)
        if person is None:
            missing.append({"employee_no": row.employee_no, "name": row.name, "customer_id": row.customer_id,
                            "user_id": row.user_id, "state": row.state,
                            "state_title": STATE_LABELS.get(row.state, row.state)})
            continue
        end = _parse(person.get("end"))
        if row.state == CLOSED and end is not None and end > now:
            mismatch.append(_mismatch(row, person, "not_closed"))
        elif row.state == OPEN and row.valid_to is not None and end is not None \
                and abs(end - row.valid_to) > TOLERANCE:
            mismatch.append(_mismatch(row, person, "end_differs"))
        else:
            matched += 1
    extra.sort(key=lambda p: (p["kind"] != "should_be_removed", p["name"].lower()))
    missing.sort(key=lambda p: p["name"].lower())
    mismatch.sort(key=lambda p: (p["kind"] != "not_closed", p["name"].lower()))
    return {"extra": extra, "missing": missing, "mismatch": mismatch, "pending": pending, "matched": matched,
            "on_terminal": len(on_terminal)}


def _mismatch(row: SiteRow, person: dict, kind: str) -> dict:
    return {"employee_no": row.employee_no, "name": row.name, "customer_id": row.customer_id,
            "user_id": row.user_id, "kind": kind,
            "title": MISMATCH_TITLES[kind], "site_end": row.valid_to.isoformat(timespec="seconds") if row.valid_to else "",
            "terminal_end": str(person.get("end") or ""), "state": row.state}
