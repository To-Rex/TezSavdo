"""Terminal hodisalari oqimi va uzilishga chidamli navbat (K27–K31).

Qoidalar:

  * K27 — uzoq ochiq oqim (`alertStream`); uzilsa 1 → 30 soniya oraliqda qayta ulanadi.
  * K28 — faqat kerakli hodisalar yuboriladi (o'tdi, rad etildi, notanish); xizmat hodisalari tashlanadi.
  * K29 — hodisa avval **mahalliy navbatga** yoziladi, keyin serverga; server «qabul qildi» demaguncha
    navbatdan o'chirilmaydi. Yetkazish darhol (to'plab kutmaydi).
  * K30 — ko'prik o'chiq bo'lgan vaqt: yonganda oxirgi **qabul qilingan** `serialNo` dan keyingi
    hodisalar terminal tarixidan o'qiladi. Oxirgi `serialNo` faqat server tasdig'idan keyin saqlanadi.
  * K31 — bir hodisa ikki marta yuborilishi mumkin: server takrorni o'zi tashlaydi (B20).
"""
from __future__ import annotations

import logging
import threading
import time
from datetime import datetime

from . import codes
from .config import is_ours
from .driver import TerminalDriver
from .hikvision import TerminalError
from .server import AuthRevoked, BridgeClient, backoff
from .store import EventStore

log = logging.getLogger(__name__)

BATCH = 200                     # B20: bir so'rovda ko'pi bilan 200 ta
PUSH_INTERVAL = 2.0             # navbatni tekshirish oralig'i (hodisa bo'lmasa — hech narsa yuborilmaydi)
RETRY_AFTER = 30.0              # yuborib bo'lmasa — shuncha kutib qayta urinish
BACKFILL_LIMIT = 200            # tarixdan bir marta olinadigan hodisa

#: Hodisa kodlari — YAGONA jadval `codes.py` da (panel tarixi bilan bir xil). Bu yerdagi qoida faqat
#: «serverga nima ketadi»: odamning o'tishi / rad etilishi; eshik holati va noma'lum kod — yo'q (K28).
ACCESS_MAJOR = codes.ACCESS_MAJOR


def classify(event: dict) -> str | None:
    """Hodisa turi → `FACE_OK` / `CARD_OK` / `FACE_DENIED` / `STRANGER` / `None` (tashlanadi).

    Q5: terminalga qo'lda qo'shilgan begona yozuv (`mx` + raqam emas) bizning hodisa emas.
    Yuz bilan o'tish — `FACE_OK`; karta, barmoq izi, ko'p bosqichli tasdiq — `CARD_OK` (tashrif
    usuli «karta / boshqa vosita»).
    """
    found = codes.meaning(event)
    if found is None or not found.person:
        return None                           # eshik holati, noma'lum kod, boshqa major
    employee_no = codes.employee_of(event)
    if found.result == codes.DENIED_RESULT:
        if not employee_no:
            return "STRANGER"
        return "FACE_DENIED" if is_ours(employee_no) else None
    if not employee_no:
        return "STRANGER"
    if not is_ours(employee_no):
        return None                           # begona yozuv — bizga kerak emas
    return "FACE_OK" if found.means == "FACE" else "CARD_OK"


def enrich(event: dict, direction: str = "IN") -> dict | None:
    """Hodisaga tur va yo'nalish qo'shadi; keraksiz bo'lsa `None`."""
    kind = classify(event)
    if kind is None:
        return None
    return {
        "serial_no": str(event.get("serialNo") or ""),
        "employee_no": str(event.get("employeeNoString") or ""),
        "time": str(event.get("time") or ""),
        "kind": kind,
        "direction": direction,
        "card_no": str(event.get("cardNo") or ""),
    }


def normalize_time(value: str) -> str:
    """Terminal vaqti → ISO (mintaqa bilan). Buzuq bo'lsa — hozirgi vaqt (hodisa yo'qolmasin)."""
    text = str(value or "").strip()
    if not text:
        return datetime.now().astimezone().isoformat(timespec="seconds")
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).isoformat(timespec="seconds")
    except ValueError:
        return text


class EventPump:
    """Bitta terminal: oqim → navbat → server. Uzilishda o'zi tiklanadi."""

    def __init__(self, terminal: TerminalDriver, store: EventStore, direction: str = "IN") -> None:
        self.terminal = terminal
        self.store = store
        self.direction = direction
        self.attempt = 0
        self.stopped = False                 # drayver almashtirilganda eski oqim ipi shu bilan chiqadi
        self._wake = threading.Event()

    def stop(self) -> None:
        """Oqimni to'xtatadi: kutayotgan ip darhol uyg'onadi, ochiq ulanish uziladi.

        Ilgari faqat `stopped = True` qo'yilardi — eski ip 30 soniyagacha kutib, ochiq oqim esa keyingi
        hodisagacha osilib turardi; shu payt yangi ip ochilib, bitta terminalga ikki-uch oqim ulanardi
        (foydalanuvchi logida shunday ko'rindi). Endi eski oqim darhol yopiladi.
        """
        self.stopped = True
        self._wake.set()
        interrupt = getattr(self.terminal, "interrupt_stream", None)
        if interrupt is not None:
            try:
                interrupt()
            except Exception:  # noqa: BLE001
                pass

    def wait(self, seconds: float) -> bool:
        """Qayta ulanishdan oldingi tanaffus. `True` — to'xtatildi."""
        return self._wake.wait(max(0.0, seconds)) or self.stopped

    def enqueue(self, event: dict) -> bool:
        """Bitta hodisani navbatga yozadi. Keraksiz / takror — `False`."""
        item = enrich(event, self.direction)
        if item is None:
            return False
        return self.store.push(self.terminal.serial, item["serial_no"], normalize_time(item["time"]), item)

    def backfill(self) -> int:
        """K30: ko'prik o'chiq bo'lgan vaqtdagi hodisalarni terminal tarixidan olib, navbatga qo'shadi."""
        try:
            cursor = self.store.cursor(self.terminal.serial)
            events = self.terminal.events_since(cursor, limit=BACKFILL_LIMIT)
        except TerminalError as e:
            # aloqa yo'q — oqimning o'zi ham shuni aytadi (logni ikki baravar to'ldirmaymiz)
            level = logging.DEBUG if e.code == "TERMINAL_OFFLINE" else logging.WARNING
            log.log(level, "%s: tarix o'qilmadi — %s", self.terminal.serial, e.message)
            return 0
        except Exception as e:  # noqa: BLE001 — tarix bo'lmasa ham oqim ishlayversin
            log.warning("%s: tarix o'qilmadi — %s", self.terminal.serial, e)
            return 0
        added = 0
        for event in events:
            if self.enqueue(event):
                added += 1
        if added:
            log.info("%s: tarixdan %d hodisa navbatga qo'shildi", self.terminal.serial, added)
        return added

    def pump_once(self) -> float:
        """Oqimga ulanib, hodisalarni navbatga yozadi. Uzilganda oraliqni qaytaradi (qayta ulanish uchun)."""
        try:
            for event in self.terminal.stream_events():
                self.attempt = 0
                if self.stopped:
                    return 0.0
                if self.enqueue(event):
                    log.debug("%s: hodisa %s", self.terminal.serial, event.get("serialNo"))
        except Exception as e:  # noqa: BLE001 — har qanday uzilish (tarmoq, terminal qayta yondi): qayta ulanamiz
            if self.stopped:
                return 0.0
            self.attempt += 1
            delay = backoff(self.attempt, low=1.0, high=30.0)
            message = e.message if isinstance(e, TerminalError) else f"{type(e).__name__}: {e}"
            log.warning("%s: hodisa oqimi uzildi (%.1fs dan keyin) — %s", self.terminal.serial, delay, message)
            return delay
        return 1.0


class EventSender:
    """Navbatni serverga yetkazadi. Faqat server tasdig'idan keyin navbatdan o'chiradi (K29)."""

    def __init__(self, store: EventStore, client: BridgeClient) -> None:
        self.store = store
        self.client = client
        self._retry_at = 0.0

    def send_once(self) -> int:
        """Bir to'plam yuboradi. Qaytadi: qabul qilingan hodisalar soni (0 — navbat bo'sh yoki xato)."""
        if time.monotonic() < self._retry_at:
            return 0
        batch = self.store.batch(BATCH)
        if not batch:
            return 0
        payload = [{"terminal": e.terminal, "serial_no": e.serial_no, "time": e.happened_at, **e.payload}
                   for e in batch]
        wanted: list[tuple[str, str]] = []
        try:
            detail = getattr(self.client, "push_events_detail", None)
            if detail is not None:
                accepted, wanted = detail(payload)
            else:
                accepted = self.client.push_events(payload)
        except AuthRevoked:
            raise
        except OSError as e:
            self._retry_at = time.monotonic() + RETRY_AFTER
            self.store.bump([e.id for e in batch])
            log.warning("hodisalar yuborilmadi (navbatda %d): %s", self.store.count(), e)
            return 0
        # server qabul qilganlarini navbatdan o'chiradi; qabul qilinmaganlari qoladi
        by_terminal: dict[str, list[str]] = {}
        for serial in accepted:
            for event in batch:
                if event.serial_no == serial:
                    by_terminal.setdefault(event.terminal, []).append(serial)
                    break
        for terminal, serials in by_terminal.items():
            self.store.ack(terminal, serials)
        if wanted:
            # server bu hodisalarning suratini so'radi — alohida ipda terminaldan olib yuklanadi
            self.store.queue_pictures(wanted)
        if len(accepted) < len(batch):
            log.info("navbatda %d hodisa qoldi (server hammasini qabul qilmadi)", len(batch) - len(accepted))
        return len(accepted)


class PictureSender:
    """Server so'ragan hodisa suratlari: terminaldan olib serverga yuklaydi (2026-12-03).

    Qaysi hodisaning surati kerakligini SERVER hal qiladi (sozlama: faqat notanish va rad etilgan — standart,
    yoki hammasi). Surat ko'prikda saqlanmaydi — har safar terminaldan olinadi. Navbat (`pending_pictures`)
    uzilishga chidamli: server yoki terminal javob bermasa oraliq o'sib boradi (1 daqiqa → 1 soat), ikki
    kundan eski yoki 8 marta o'tmagan so'rov tashlanadi (terminal suratni o'zi ham o'chiradi).
    """

    PER_ROUND = 5

    def __init__(self, store: EventStore, client: BridgeClient, driver_for_serial) -> None:
        self.store = store
        self.client = client
        self.driver_for_serial = driver_for_serial     # seriya → drayver (yoki None — terminal olib tashlangan)

    @staticmethod
    def delay(tries: int) -> float:
        return min(3600.0, 60.0 * (2 ** max(0, tries)))

    def send_once(self) -> int:
        """Bir davra. Qaytadi: yuklangan (yoki server «kerak emas» degan) suratlar soni."""
        done = 0
        for terminal, serial_no, tries in self.store.pictures_due(self.PER_ROUND):
            driver = self.driver_for_serial(terminal)
            if driver is None:
                self.store.picture_done(terminal, serial_no)     # terminal endi yo'q
                continue
            try:
                jpeg = driver.event_picture(serial_no)
            except TerminalError as e:
                log.debug("%s: %s surati olinmadi — %s", terminal, serial_no, e.message)
                self.store.picture_retry(terminal, serial_no, self.delay(tries))
                continue
            except Exception as e:  # noqa: BLE001 — terminal bilan har qanday muammo: keyinroq
                log.debug("%s: %s surati olinmadi — %s", terminal, serial_no, e)
                self.store.picture_retry(terminal, serial_no, self.delay(tries))
                continue
            if not jpeg:
                self.store.picture_done(terminal, serial_no)     # terminalda surat yo'q
                continue
            try:
                self.client.upload_event_photo(terminal, serial_no, jpeg)
            except AuthRevoked:
                raise
            except OSError as e:
                log.debug("%s: %s surati yuklanmadi — %s", terminal, serial_no, e)
                self.store.picture_retry(terminal, serial_no, self.delay(tries))
                continue
            self.store.picture_done(terminal, serial_no)
            done += 1
        return done
