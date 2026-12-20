"""Terminal boshqaruvi — eshik, holat, tarix, notanishlar, jadval (egasining talabi, 2026-12-03).

Bu modul **terminal bilan to'g'ridan-to'g'ri** gaplashadigan amallar to'plami. Ular **lokal**
(ko'prik kompyuterida) ishlaydi va saytga faqat natija yuboriladi — sayt terminalga to'g'ridan-to'g'ri
kirmaydi (terminal internetga chiqmaydi).

**Haqiqiy qurilmada tekshirilgan** (DS-K1T343EFWX, V4.48.0, 2026-12-03):

| Amal | ISAPI | Holat |
|---|---|---|
| Eshikni ochish | `PUT AccessControl/RemoteControl/door/1` + XML | ✅ 200 |
| Qurilma imkoniyatlari | `GET System/capabilities` | ✅ 106 bayroq |
| Yuz kutubxonalari | `GET Intelligent/FDLib` | ✅ `blackFD`, `infraredFD` |
| Hafta jadvali | `GET/PUT AccessControl/UserRightWeekPlanCfg/1` | ✅ |
| Hodisalar tarixi | `POST AccessControl/AcsEvent` | ✅ 429 yozuv |
| Odamlar | `UserInfo/Search` | ✅ |
| Soat | `GET/PUT System/time` | ✅ |

**Yo'q** (qurilma `notSupport` qaytardi — soxta imkoniyat ko'rsatilmaydi): yuz ball chegarasi,
`Door/status`, `AuthConfig`, `FaceRecognitionCfg`. Panel faqat haqiqatan bor narsani ko'rsatadi.

Muhim qoidalar:

  * **parol shu yerda** — faqat `settings.terminals` da (shifrlangan), saytga chiqmaydi;
  * **xato = natija**: terminal javob bermasa ham 500 emas — `{ok: false, code, error}` qaytadi;
  * **faqat o'qish** amallari hech narsani o'zgartirmaydi.
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from . import codes

log = logging.getLogger(__name__)

#: Hodisa kodlari — YAGONA jadval `codes.py` da (serverga ketadigan tashrif bilan bir xil).
MAJOR_ACCESS = codes.ACCESS_MAJOR


def _error(e: Exception, default: str) -> str:
    """Xatoni foydalanuvchi tiliga o'giradi.

    Uzilish (`No route to host`, `Bad file descriptor`, `timed out`) — **parol muammosi emas**:
    terminal tarmoqda javob bermayapti. Panelda «login yoki parol noto'g'ri» deb ko'rsatish
    odamni chalg'itardi (egasining shikoyati, 2026-12-03).
    """
    # `TerminalError.message` bo'lishi mumkin; oddiy xatoda — `str(e)`
    text = str(getattr(e, "message", "") or "") or str(e or "")
    low = text.lower()
    if any(word in low for word in ("no route to host", "network is unreachable",
                                    "connection refused", "bad file descriptor",
                                    "connecterror", "unreachable", "timed out",
                                    "muddat tugadi", "ulanib bo'lmadi", "javob bermadi")):
        return ("Terminal javob bermayapti — tarmoqda ko'rinmayapti. Qurilma yoniqmi va "
                "IP manzil to'g'rimi tekshiring (Sozlash → manzil).")
    return text[:200] or default


# --------------------------------------------------------------------------- eshik


def open_door(driver, *, door: int = 1) -> dict:
    """Eshikni masofadan ochadi (qabulxonadan turib)."""
    try:
        driver.open_door(door=door)
    except Exception as e:  # noqa: BLE001 — natija, xato emas
        return {"ok": False, "code": getattr(e, "code", "DOOR_FAILED"),
                "error": _error(e, "Eshik ochilmadi")}
    log.info("eshik ochildi (door=%s)", door)
    return {"ok": True, "door": int(door)}


# --------------------------------------------------------------------------- holat


def status(driver) -> dict:
    """Qurilma holati: model, seriya, proshivka, soat, odamlar soni, imkoniyatlar."""
    out: dict[str, Any] = {"ok": True}
    try:
        info = driver.info()
        out.update({"model": info.model, "serial": info.serial, "firmware": info.firmware,
                    "name": info.name})
    except Exception as e:  # noqa: BLE001 — holatning bir qismi yetmasa ham qolgani ko'rinadi
        out["info_error"] = _error(e, "Ma'lumot olinmadi")
    try:
        out["device_time"] = driver.device_time()
    except Exception:  # noqa: BLE001
        out["device_time"] = ""
    try:
        out["users"] = driver.count_people()
    except Exception:  # noqa: BLE001
        out["users"] = None
    try:
        caps = driver.capabilities()
        # panelda faqat biz ishlatadiganlar
        out["supports"] = {k: v for k, v in caps.items()
                           if k in ("isSupportReboot", "isSupportSnapshot", "isSupportPreview",
                                    "isSupportUsersConfig", "isSupportSubscribeEvent")}
    except Exception:  # noqa: BLE001
        out["supports"] = {}
    return out


def face_libs(driver) -> dict:
    """Yuz kutubxonalari (`blackFD` — odamlar)."""
    try:
        return {"ok": True, "libs": driver.face_libs()}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "code": getattr(e, "code", "LIBS_FAILED"),
                "error": _error(e, "Kutubxona o'qilmadi"), "libs": []}


# --------------------------------------------------------------------------- tarix


def history(driver, *, limit: int = 100) -> dict:
    """Kirish/chiqish tarixi (`AcsEvent`).

    Har yozuv: kim (`employee_no`), qachon, natija (o'tdi / rad etildi), tur (yuz / karta),
    yo'nalish. Notanish yuz — `employee_no` bo'sh va `stranger: true`.

    Qurilma 429 ta yozuvni berdi — vaqt bo'yicha **teskari** tartibda qaytaramiz (eng yangisi
    birinchi), panel shuni kutadi.
    """
    try:
        events = driver.events_since(None, limit=min(int(limit), 200))
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "code": getattr(e, "code", "HISTORY_FAILED"),
                "error": _error(e, "Tarix o'qilmadi"), "events": []}
    rows = []
    for event in events:
        found = codes.meaning(event)
        if found is None:
            continue
        employee = codes.employee_of(event)
        rows.append({
            "serial_no": str(event.get("serialNo") or ""),
            "employee_no": employee,
            "name": str(event.get("name") or "")[:60],
            "time": str(event.get("time") or ""),
            "minor": int(event.get("minor") or 0),
            "result": found.result,        # PASS | DENIED | DOOR | UNKNOWN
            "title": found.title,
            # vosita faqat odam o'tganda mazmunli (rad etilganda sababning o'zi javob)
            "kind": found.means if found.result == codes.PASS_RESULT else "",
            "door": event.get("doorNo"),
            # notanish — ODAM hodisasi, lekin xodim raqami yo'q (eshik holati notanish emas)
            "stranger": found.person and not employee,
            "person": found.person,
            # terminal saqlagan surat yo'li — panel `/api/picture` orqali ko'rsatadi (kompyuterdan chiqmaydi)
            "picture": str(event.get("pictureURL") or ""),
        })
    rows.sort(key=lambda r: r["time"], reverse=True)
    return {"ok": True, "events": rows, "total": len(rows)}


def strangers(driver, *, limit: int = 30) -> dict:
    """Notanish yuzlar — `employee_no` bo'sh bo'lgan urinishlar (terminalda ro'yxatga olinmagan)."""
    out = history(driver, limit=max(int(limit) * 4, 100))
    if not out.get("ok"):
        return out
    rows = [e for e in out["events"] if e["stranger"]][: int(limit)]     # eshik holati kirmaydi
    denied = [e for e in rows if e["result"] == "DENIED"]
    return {"ok": True, "strangers": rows, "denied": len(denied)}


# --------------------------------------------------------------------------- terminaldagi odamlar (2026-12-03)


def people(driver, *, position: int = 0, limit: int = 30, search: str = "") -> dict:
    """Terminaldagi odamlar — bir sahifa (panel «Odamlar» tabi). Har qatorda yuz rasmi yo'li va belgi:
    `ours` — sayt a'zosi (`mx…`), aks holda terminalga qo'lda qo'shilgan (Q5 — unga tegilmaydi)."""
    from .config import is_ours

    try:
        page = driver.people_page(position=int(position or 0), limit=int(limit or 30), search=str(search or ""))
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "code": getattr(e, "code", "PEOPLE_FAILED"),
                "error": _error(e, "Ro'yxat o'qilmadi"), "people": []}
    for row in page["people"]:
        row["ours"] = is_ours(row["employee_no"])
    return {"ok": True, **page}


def roster(driver) -> dict:
    """Terminaldagi HAMMA odam — sayt o'z ro'yxati bilan solishtiradi. Yuz rasmi yo'li yuborilmaydi
    (saytga keraksiz), rasmning o'zi — faqat alohida so'ralganda (`face`)."""
    from .config import is_ours

    try:
        rows = driver.roster()
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "code": getattr(e, "code", "PEOPLE_FAILED"),
                "error": _error(e, "Ro'yxat o'qilmadi"), "people": []}
    people = [{"employee_no": r["employee_no"], "name": r["name"], "begin": r["begin"], "end": r["end"],
               "faces": r["faces"], "fingerprints": r["fingerprints"], "cards": r["cards"],
               "has_face": bool(r["face"]), "ours": is_ours(r["employee_no"])} for r in rows]
    return {"ok": True, "people": people, "total": len(people)}


def face(driver, employee_no: str) -> dict:
    """Bitta odamning terminaldagi yuz rasmi (saytda bosilganda ko'rsatish uchun, base64)."""
    import base64

    employee_no = str(employee_no or "").strip()[:32]
    if not employee_no:
        return {"ok": False, "code": "FACE_NOT_FOUND", "error": "Odam ko'rsatilmagan"}
    try:
        jpeg = driver.face(employee_no)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "code": getattr(e, "code", "FACE_FAILED"), "error": _error(e, "Rasm olinmadi")}
    if not jpeg:
        return {"ok": False, "code": "FACE_NOT_FOUND", "error": "Bu odamning yuz rasmi terminalda yo'q"}
    return {"ok": True, "employee_no": employee_no, "face": base64.b64encode(jpeg).decode("ascii")}


# --------------------------------------------------------------------------- jadval


def schedule(driver, *, plan: int = 1) -> dict:
    """Hafta jadvali — qaysi kun, qaysi soatda kirish mumkin."""
    try:
        data = driver.week_plan(plan)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "code": getattr(e, "code", "PLAN_FAILED"),
                "error": _error(e, "Jadval o'qilmadi"), "days": []}
    days = []
    for d in (data.get("days") or []):
        if not isinstance(d, dict):
            continue
        seg = d.get("TimeSegment") if isinstance(d.get("TimeSegment"), dict) else {}
        days.append({
            "week": d.get("week"),
            "begin": seg.get("beginTime") or d.get("dayBegin") or "00:00",
            "end": seg.get("endTime") or d.get("dayEnd") or "24:00",
            "enabled": str(d.get("enable", "")).lower() in ("true", "1"),
        })
    return {"ok": True, "enable": data.get("enable", True), "plan": plan, "days": days}


def set_schedule(driver, *, plan: int = 1, days: list[dict], enable: bool = True) -> dict:
    """Jadvalni yozadi. Har kun `{week, begin, end, enabled}`."""
    clean = []
    for day in days or []:
        week = str(day.get("week") or "").strip()
        if not week:
            continue
        begin = str(day.get("begin") or "00:00")[:8]
        end = str(day.get("end") or "24:00")[:8]
        # terminal `HH:MM:SS` kutadi — `HH:MM` kelsa to'ldiramiz
        begin = begin if begin.count(":") == 2 else begin + ":00"
        end = end if end.count(":") == 2 else end + ":00"
        clean.append({
            "week": week,
            "enable": bool(day.get("enabled", True)),
            "TimeSegment": {"beginTime": begin, "endTime": end},
        })
    if not clean:
        return {"ok": False, "code": "PLAN_EMPTY", "error": "Kamida bitta kun kerak"}
    try:
        driver.set_week_plan(plan, clean, enable=enable)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "code": getattr(e, "code", "PLAN_FAILED"),
                "error": _error(e, "Jadval yozilmadi")}
    return {"ok": True, "days": len(clean)}


# --------------------------------------------------------------------------- qo'shimcha


def reboot(driver) -> dict:
    """Terminalni qayta ishga tushirish (`System/reboot`)."""
    try:
        driver.reboot()
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "code": getattr(e, "code", "REBOOT_FAILED"),
                "error": _error(e, "Qayta yuklab bo'lmadi")}
    return {"ok": True}


def sync_time(driver) -> dict:
    """Terminal soatini kompyuterniki bilan tenglashtiradi."""
    try:
        driver.set_time(datetime.now())
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "code": getattr(e, "code", "TIME_FAILED"),
                "error": _error(e, "Soat tenglashtirilmadi")}
    return {"ok": True, "time": datetime.now().isoformat(timespec="seconds")}
