"""Ko'prikning ish sikli: ro'yxatga yozilish → bog'lanish → WebSocket → ishlar va hodisalar.

Bu modul qismlarni bog'laydi, lekin ularning hech birini takrorlamaydi:

    config.py    sozlama va sirlar
    store.py     hodisalar navbati
    server.py    backend bilan aloqa (enroll, kalit, WSS)
    hikvision.py terminal drayveri (ISAPI)
    discover.py  terminalni tarmoqdan topish (SADP, parolsiz)
    sync.py      ishlarni bajarish
    events.py    hodisalar oqimi va yetkazish
    update.py    yangilanish

Qoidalar:

  * K1 — jim turganda CPU < 1 %, xotira < 60 MB. Server ishni WebSocket orqali «itarib» beradi,
    terminal hodisalarni oqim bilan beradi. Zaxira so'rov (`GET /jobs`) faqat WebSocket ishlamaganda.
  * Aloqa uzilishi — XATO EMAS: ko'prik o'zi qayta ulanadi (1 → 30 soniya). Xizmat menejeri
    (`service.Supervisor`) faqat haqiqiy dastur xatosida ishga tushadi (1 → 5 → 15 daqiqa).
  * K39 — bog'lanmagan ko'prik o'zi ro'yxatga yoziladi va tarmoqda ko'rgan terminallarini bildiradi
    (bog'lashning asosiy belgisi — seriya raqami, Q12).
  * K41 — kalit bekor qilinsa (ikki marta tekshiriladi) kalit va parollar o'chadi, ko'prik yana
    «bog'lanmagan» bo'ladi va o'zi qayta ro'yxatga yoziladi. Dastur TO'XTAMAYDI.
"""
from __future__ import annotations

import json
import logging
import os
import platform
import socket
import threading
import time
from typing import Any, Callable

from . import __version__, update
from .config import ConfigStore, Settings, TerminalConfig, app_dir, normalize_direction
from .discover import FoundTerminal, discover
from .driver import driver_for
from .events import EventPump, EventSender, PictureSender, normalize_time  # noqa: F401 — tashqi testlar uchun
from .server import AuthRevoked, BridgeClient, BridgeInfo, ServerError, backoff
from .store import EventStore
from .sync import JobRunner, sort_jobs

log = logging.getLogger(__name__)

PING_EVERY = 25.0            # WebSocket jim turmasin
STATUS_EVERY = 300.0         # holat: har 5 daqiqada (K34)
SEND_TICK = 1.0              # navbatni tekshirish (hodisa bo'lsa 1 soniyada serverda)
FALLBACK_EVERY = 30.0        # WebSocket ishlamaganda `GET /jobs` oralig'i
DISCOVER_EVERY = 300.0       # bog'lanmagan ko'prik tarmoqni shuncha soniyada bir qidiradi
ACK_CHUNK = 20               # ish natijalari shuncha-shunchadan yuboriladi (sayt jarayonni ko'rsin)
PICTURE_EVERY = 10.0         # server so'ragan hodisa suratlari navbatini tekshirish (bo'sh bo'lsa diskka tegmaydi)
REVOKE_CONFIRM_AFTER = 5.0   # 401 dan keyin qayta tekshirish (bitta xato javob kalitni o'chirmasin)

COMMANDS = {"CAPTURE", "RESYNC", "SET_TIME", "CONFIGURE_TERMINAL", "TEST_TERMINAL",
            "DISCOVER", "RESTART", "UPDATE_NOW", "SEND_LOGS", "UNLINK",
            # terminal boshqaruvi (2026-12-03): eshik, holat, tarix, notanishlar, jadval
            "OPEN_DOOR", "DOOR_STATUS", "TERMINAL_STATUS", "TERMINAL_HISTORY",
            "TERMINAL_STRANGERS", "TERMINAL_SCHEDULE", "SET_SCHEDULE", "TERMINAL_REBOOT",
            "TERMINAL_PEOPLE", "TERMINAL_ROSTER", "TERMINAL_FACE",
            "TERMINAL_CAPS"}
#: terminal butunlay javob bermayotgani (yoki parol noto'g'ri) — qolgan ishlari unga urinmasdan qaytariladi
TERMINAL_DOWN = frozenset({"TERMINAL_OFFLINE", "AUTH_FAILED"})


def _friendly(text: str) -> str:
    """Terminal xatosini foydalanuvchi tiliga o'giradi.

    Uzilish (`No route to host`, `Bad file descriptor`, `timed out`) — **parol muammosi emas**:
    terminal tarmoqda javob bermayapti. Panelda «login yoki parol noto'g'ri» deb ko'rsatish
    odamni chalg'itardi (egasining shikoyati, 2026-12-03).
    """
    low = (text or "").lower()
    if any(word in low for word in ("no route to host", "network is unreachable",
                                    "connection refused", "bad file descriptor",
                                    "connect", "unreachable", "timed out", "muddat tugadi",
                                    "ulanib bo\'lmadi", "javob bermadi")):
        return ("Terminal javob bermayapti — tarmoqda ko'rinmayapti. Qurilma yoniqmi, "
                "IP manzil to'g'rimi tekshiring (Sozlash → manzil).")
    return text or "Bajarilmadi"


class JobQueue:
    """Bajariladigan ishlar: bitta odam (terminal + raqam) uchun faqat ENG SO'NGGI ish turadi.

    Server tasdiqlanmagan ishni qayta yuborsa (yoki holat o'zgarsa) navbat o'smaydi — eskisi
    almashtiriladi. Ishlar alohida ipda bajariladi: WebSocket o'qish, hodisalar va sayt buyruqlari
    uzoq ish (yuzlab rasm) paytida ham to'xtamaydi.
    """

    def __init__(self) -> None:
        self._items: dict[tuple[str, str], dict] = {}
        self._cond = threading.Condition()

    def put(self, jobs: list[dict]) -> None:
        with self._cond:
            for job in jobs:
                key = (str(job.get("terminal") or ""), str(job.get("employee_no") or ""))
                current = self._items.get(key)
                if current is None or int(job.get("rev") or 0) >= int(current.get("rev") or 0):
                    self._items[key] = job
            self._cond.notify_all()

    def take(self, timeout: float) -> list[dict]:
        with self._cond:
            if not self._items:
                self._cond.wait(timeout)
            items = list(self._items.values())
            self._items.clear()
            return items

    def clear(self) -> None:
        with self._cond:
            self._items.clear()

    def __len__(self) -> int:
        with self._cond:
            return len(self._items)


class Bridge:
    """Butun ko'prik — bitta obyekt. `run_once()` bitta ulanish davri."""

    def __init__(self, store: ConfigStore | None = None, *, events_path=None) -> None:
        self.store = store or ConfigStore()
        self.settings: Settings = self.store.load()
        # navbat sozlama fayli yonida turadi — testda vaqtinchalik papka beriladi
        self.events = EventStore(events_path or (self.store.path.parent / "events.db"))
        self.client = BridgeClient(self.settings)
        self._pumps: dict[str, EventPump] = {}
        self._pump_threads: dict[str, threading.Thread] = {}   # har terminalga BITTA oqim ipi
        self._threads: list[threading.Thread] = []
        self._lock = threading.RLock()       # drayver / bajaruvchi lug'atlari ikki ipdan ishlatiladi
        self.jobs = JobQueue()
        self._job_thread: threading.Thread | None = None
        self._job_error: BaseException | None = None
        self._drivers: dict[str, Any] = {}
        self._driver_signature: dict[str, tuple] = {}   # kesh sozlamaga bog'lanadi
        self._runners: dict[str, JobRunner] = {}
        self._sender = EventSender(self.events, self.client)
        self._pictures = PictureSender(self.events, self.client, self._driver_for_serial)
        self._picture_thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._shutdown = False
        self._restart = False
        self._gen = 0                        # har qayta ishga tushishda oshadi — eski oqimlar to'xtaydi
        self._last_status = 0.0
        self._discovered: list[FoundTerminal] = []
        self._discovered_at = 0.0
        self.crash_streak = 0                # Supervisor yozadi — saytga holat bilan boradi (K34)
        self.app_version = __version__
        #: server bilan aloqa — panel shuni ko'rsatadi: starting | pending | connected | connecting | offline
        self.server_state, self.server_since = "starting", time.time()
        #: har terminalning HAQIQIY holati (oxirgi urinishdan): {serial: {state, at, error}}
        #: state: online | offline | auth (parol xato). Panel «IP kiritilgan»ni «onlayn» deb ko'rsatmasin.
        self.health: dict[str, dict] = {}
        self.last_error = ""
        self.discover_fn: Callable[..., list[FoundTerminal]] = discover    # testda soxtasi beriladi
        self.revoke_confirm_after = REVOKE_CONFIRM_AFTER

    # ------------------------------------------------------------------ hayot sikli

    def close(self) -> None:
        self._shutdown = True
        self._stop.set()
        threads = list(self._threads)
        self._close_drivers()                # ochiq oqimlar uziladi — oqim iplari tezda chiqadi
        for thread in threads:
            thread.join(timeout=2.0)
        self.client.close()
        self.events.close()

    def _close_drivers(self) -> None:
        with self._lock:
            for pump in self._pumps.values():
                pump.stop()                      # eski oqim ipi darhol chiqadi, ochiq oqim uziladi
            for driver in list(self._drivers.values()):
                try:
                    driver.close()
                except Exception:  # noqa: BLE001
                    pass
            self._drivers.clear()
            self._driver_signature.clear()       # yangi davr — kesh noldan
            self._pumps.clear()
            self._runners.clear()

    def save(self) -> None:
        self.store.save(self.settings)

    def request_restart(self) -> None:
        """Qayta ishga tushirish (sayt `RESTART`, tray «Qayta ulanish»): joriy davr tugaydi, Supervisor
        uni qaytadan boshlaydi — drayverlar, oqimlar va ulanish yangidan ochiladi."""
        self._restart = True
        self._stop.set()

    def request_shutdown(self) -> None:
        """Butunlay to'xtash (xizmat to'xtatildi / tray «Chiqish»)."""
        self._shutdown = True
        self._stop.set()

    @property
    def shutting_down(self) -> bool:
        return self._shutdown

    def _begin_cycle(self) -> bool:
        """Yangi davr boshida: qayta ishga tushirish so'ralgan bo'lsa — hammasi yangidan. `False` — to'xtash."""
        if self._shutdown:
            return False
        if self._restart or self._stop.is_set():
            self._restart = False
            self._gen += 1
            self._close_drivers()
            self.jobs.clear()                    # server yangi ulanishda hammasini qaytadan beradi
            self._stop.clear()
        return True

    def _wait(self, seconds: float) -> bool:
        """Kutish (to'xtash so'ralsa darhol chiqadi). `True` — to'xtash so'raldi."""
        return self._stop.wait(max(0.0, seconds))

    def info(self) -> BridgeInfo:
        """Saytga yuboriladigan ma'lumot. Joylashuvni ko'prik yubormaydi (K42)."""
        return BridgeInfo(hostname=socket.gethostname(),
                          os_name=f"{platform.system()} {platform.release()}",
                          terminals=self.seen_terminals())

    def seen_terminals(self) -> list[dict]:
        """Ko'rilgan terminallar: tarmoqda topilganlar + saytdan sozlanganlar (seriya bo'yicha bittadan)."""
        out: dict[str, dict] = {}
        for found in self._discovered:
            out[found.serial] = {"serial": found.serial, "host": found.host, "model": found.model,
                                 "firmware": found.firmware}
        for cfg in self.settings.terminals:
            if cfg.serial:
                item = out.setdefault(cfg.serial, {"serial": cfg.serial})
                item.update({"host": cfg.host or item.get("host", ""), "model": cfg.model or item.get("model", ""),
                             "firmware": cfg.firmware or item.get("firmware", ""), "direction": cfg.direction})
        return list(out.values())

    def refresh_discovery(self, *, force: bool = False) -> list[FoundTerminal]:
        """Tarmoqni qidirish (SADP). Natija keshlanadi — har so'rovda tarmoqqa chiqilmaydi."""
        now = time.monotonic()
        if force or not self._discovered_at or now - self._discovered_at >= DISCOVER_EVERY:
            try:
                self._discovered = self.discover_fn(timeout=3.0)
            except Exception as e:  # noqa: BLE001 — qidiruv bo'lmasa ham ko'prik ishlayveradi
                log.debug("qidiruv bo'lmadi: %s", e)
            self._discovered_at = now
            if self._discovered:
                log.info("tarmoqda terminal(lar): %s", ", ".join(t.serial for t in self._discovered))
        return self._discovered

    # ------------------------------------------------------------------ terminal

    def terminal(self, cfg: TerminalConfig):
        """Drayverni keshlab qaytaradi (har ishda qayta ulanmasin).

        Kesh **sozlamaga bog'lanadi**: manzil, port, login yoki parol o'zgarsa eski drayver
        yangilanadi. Aks holda saytdan/panelda parol almashtirilsa, ko'prik eski parol bilan
        urinib «login yoki parol noto'g'ri» derdi (egasining shikoyati, 2026-12-03).
        """
        key = cfg.serial or cfg.host
        signature = (cfg.host, int(cfg.port or 80), cfg.username or "", cfg.password or "")
        with self._lock:
            driver = self._drivers.get(key)
            if driver is not None and self._driver_signature.get(key) == signature:
                return driver
            if driver is not None:
                # sozlama o'zgargan — eski ulanish, oqim va bajaruvchi yopiladi
                self._drop_terminal(key, driver)
            driver = driver_for("hikvision", cfg.host, cfg.port, cfg.username, cfg.password,
                                serial=cfg.serial)
            self._drivers[key] = driver
            self._driver_signature[key] = signature
            self._runners.pop(key, None)         # yangi drayver — bajaruvchi qaytadan
            return driver

    def _drop_terminal(self, key: str, driver) -> None:
        """Bitta terminalning drayveri, oqimi va bajaruvchisini yopadi (sozlama o'zgarganda)."""
        try:
            pump = self._pumps.pop(key, None)
            if pump is not None:
                pump.stop()
        except Exception:  # noqa: BLE001
            pass
        try:
            driver.close()
        except Exception:  # noqa: BLE001
            pass
        self._drivers.pop(key, None)
        self._driver_signature.pop(key, None)

    def _driver_for_serial(self, serial: str):
        """Hodisa suratini olish uchun: seriya → drayver (terminal olib tashlangan bo'lsa — `None`)."""
        cfg = self.settings.terminal(serial)
        return self.terminal(cfg) if cfg is not None and cfg.host else None

    def runner(self, cfg: TerminalConfig) -> JobRunner:
        """Har terminal uchun bitta bajaruvchi — rasm versiyasi va `rev` eslab qolinadi (K23)."""
        key = cfg.serial or cfg.host
        with self._lock:
            run = self._runners.get(key)
            if run is None:
                run = JobRunner(self.terminal(cfg), fetch_photo=self._fetch_photo)
                self._runners[key] = run
            return run

    def start_pumps(self) -> None:
        """Har terminal (kirish ham, chiqish ham) uchun hodisa oqimini fonda ochadi (K27, B24) va
        ko'prik o'chiq bo'lgan vaqt tarixini to'ldiradi (K30)."""
        for cfg in self.settings.terminals:
            if not cfg.serial or not cfg.host:
                continue
            with self._lock:
                if cfg.serial in self._pumps:
                    continue
                old = self._pump_threads.get(cfg.serial)
            if old is not None and old.is_alive():
                # eski ip to'xtatilgan (`pump.stop()` oqimni uzadi) — chiqishini kutamiz, aks holda
                # terminalga bir vaqtda ikki oqim ulanardi (ilgari logda shunday ko'rindi)
                old.join(timeout=5.0)
                if old.is_alive():
                    log.warning("%s: eski hodisa oqimi hali yopilmadi — yangisi keyinroq ochiladi", cfg.serial)
                    continue
            driver = self.terminal(cfg)
            pump = EventPump(driver, self.events, cfg.direction or "IN")
            gen = self._gen
            thread = threading.Thread(target=self._pump_loop, args=(pump, gen), daemon=True,
                                      name=f"events-{cfg.serial}")
            with self._lock:
                self._pumps[cfg.serial] = pump
                self._pump_threads[cfg.serial] = thread
                self._threads = [t for t in self._threads if t.is_alive()] + [thread]
            thread.start()

    def _pump_loop(self, pump: EventPump, gen: int) -> None:
        def alive() -> bool:
            return not self._shutdown and gen == self._gen and not pump.stopped

        try:
            while alive():
                # K30: HAR (qayta) ulanishdan oldin tarix to'ldiriladi — oqim uzilgan paytdagi o'tishlar
                # terminal tarixida turibdi. Ilgari faqat ip boshida bir marta edi: Wi-Fi bir daqiqa
                # uzilsa, o'sha daqiqadagi kirishlar saytga hech qachon yetmasdi.
                pump.backfill()
                if not alive():
                    return
                delay = pump.pump_once()
                if not alive() or pump.wait(delay):
                    return
        except Exception as e:  # noqa: BLE001 — dastur yopilayotgan payt (navbat yopildi) yoki kutilmagan xato
            if not self._shutdown:
                log.warning("%s: hodisa oqimi to'xtadi — %s", pump.terminal.serial, e)
                with self._lock:
                    if self._pumps.get(pump.terminal.serial) is pump:
                        self._pumps.pop(pump.terminal.serial, None)      # keyingi davrda qayta ochiladi

    # ------------------------------------------------------------------ ishlar

    def run_jobs(self, jobs: list[dict], *, ack: Callable[[list[dict]], None] | None = None) -> list[dict]:
        """Kelgan ishlarni bajaradi (K21–K24). `ack` berilsa — natijalar `ACK_CHUNK` dan yuboriladi."""
        results: list[dict] = []
        pending: list[dict] = []

        def done(item: dict) -> None:
            results.append(item)
            pending.append(item)
            if ack is not None and len(pending) >= ACK_CHUNK:
                ack(list(pending))
                pending.clear()

        by_terminal: dict[str, list[dict]] = {}
        for job in sort_jobs(jobs):
            by_terminal.setdefault(str(job.get("terminal") or ""), []).append(job)
        for serial, terminal_jobs in by_terminal.items():
            cfg = self.settings.terminal(serial)
            if cfg is None or not cfg.host:
                for job in terminal_jobs:
                    done({"terminal": serial, "employee_no": str(job.get("employee_no") or ""),
                          "rev": int(job.get("rev") or 0), "ok": False, "code": "TERMINAL_NOT_FOUND",
                          "retry": True, "message": "bu terminal ko'prikda sozlanmagan (saytda «Sozlash»)"})
                continue
            run = self.runner(cfg)
            down: dict | None = None
            for job in terminal_jobs:
                if down is not None:
                    # terminal javob bermayapti / parol noto'g'ri — qolganiga urinmaymiz (soatlab kutib
                    # qolmaslik va terminalning «noto'g'ri kirish» qulfini ishga tushirmaslik uchun)
                    done({"terminal": serial, "employee_no": str(job.get("employee_no") or ""),
                          "rev": int(job.get("rev") or 0), "ok": False, "code": down["code"], "retry": True,
                          "message": down.get("message", "")})
                    continue
                try:
                    result = run.run(job).as_dict()
                    done(result)
                    if not result.get("ok") and result.get("code") in TERMINAL_DOWN:
                        down = result
                except Exception as e:  # noqa: BLE001 — bitta ish qolganini to'xtatmasin
                    done({"terminal": serial, "employee_no": str(job.get("employee_no") or ""),
                          "rev": int(job.get("rev") or 0), "ok": False, "code": "BRIDGE_ERROR", "retry": True,
                          "message": f"{type(e).__name__}: {str(e)[:300]}"})
        if ack is not None and pending:
            ack(list(pending))
        return results

    def _fetch_photo(self, customer_id: int, version: str) -> bytes:
        return self.client.fetch_photo(customer_id, version)

    # ------------------------------------------------------------------ buyruqlar

    def handle_command(self, message: dict) -> dict:
        """Saytdan kelgan bir martalik buyruq (B62, K40). Natija qaytadi (`request_id` bilan)."""
        kind = str(message.get("type") or "").upper()
        request_id = str(message.get("request_id") or "")
        payload = message.get("payload") if isinstance(message.get("payload"), dict) else {}
        reply = self._command(kind, payload)
        reply.setdefault("type", "ack")
        reply["request_id"] = request_id
        return reply

    def _command(self, kind: str, payload: dict) -> dict:
        def ok(**extra) -> dict:
            return {"type": "ack", "ok": True, **extra}

        def bad(code: str, text: str) -> dict:
            return {"type": "ack", "ok": False, "code": code, "message": text}

        try:
            if kind == "CONFIGURE_TERMINAL":
                return self._configure(payload)
            if kind == "TEST_TERMINAL":
                return self._test(payload)
            if kind == "CAPTURE":
                return self._capture(payload)
            if kind == "SET_TIME":
                cfg = self.settings.terminal(str(payload.get("serial") or ""))
                if cfg is None:
                    return bad("TERMINAL_NOT_FOUND", "terminal sozlanmagan")
                self.terminal(cfg).set_time()
                return ok(message="vaqt to'g'rilandi")
            if kind == "DISCOVER":
                found = self.refresh_discovery(force=True)
                self.report_terminals()
                return ok(terminals=[t.as_dict() for t in found])
            if kind == "RESYNC":
                for run in self._runners.values():
                    run.forget()              # rasm ham qaytadan yuklansin
                self.report_terminals()
                return ok(message="hamma yozuv qaytadan yuboriladi")
            if kind == "SEND_LOGS":
                return ok(lines=tail_log())
            if kind == "UPDATE_NOW":
                release = update.fetch_latest(self.settings.server_url)
                if release is None:
                    return bad("UNKNOWN", "yangilanish topilmadi")
                if not update.is_newer(release.version):
                    return ok(message="allaqachon oxirgi versiya")
                target = update.install_target()
                if not update.download(release, target.with_suffix(".part.exe")):
                    return bad("UNKNOWN", "yuklab olib bo'lmadi yoki sha256 mos kelmadi")
                return ok(message=f"{release.version} yuklandi, keyingi qayta ishga tushishda o'rnatiladi")
            if kind == "RESTART":
                self.request_restart()
                return ok(message="qayta ishga tushirilmoqda")
            if kind == "UNLINK":
                self.unlink()
                self._stop.set()
                return ok(message="uzildi")
            # ---------------------------------------------------------- terminal boshqaruvi (2026-12-03)
            if kind in ("OPEN_DOOR", "DOOR_STATUS", "TERMINAL_STATUS", "TERMINAL_HISTORY",
                        "TERMINAL_STRANGERS", "TERMINAL_SCHEDULE", "SET_SCHEDULE",
                        "TERMINAL_REBOOT", "TERMINAL_CAPS", "TERMINAL_PEOPLE", "TERMINAL_ROSTER",
                        "TERMINAL_FACE"):
                reply = self._control(kind, payload, ok=ok, bad=bad)
                serial = str(reply.get("serial") or payload.get("serial") or "")
                inner_ok = reply.get("ok") and not reply.get("error") and not reply.get("info_error")
                self.note_health(serial, code="" if inner_ok else str(reply.get("code") or "TERMINAL_OFFLINE"),
                                 message=str(reply.get("error") or reply.get("info_error") or ""),
                                 users=reply.get("users") if isinstance(reply.get("users"), int) else None)
                return reply
        except Exception as e:  # noqa: BLE001 — buyruq xatosi ko'prikni to'xtatmasin
            code = getattr(e, "code", "") or "UNKNOWN"
            log.warning("%s buyrug'i xato: %s", kind, e)
            return bad(code, _friendly(str(getattr(e, "message", e) or e))[:300])
        return bad("UNKNOWN", f"noma'lum buyruq: {kind}")

    def _control(self, kind: str, payload: dict, *, ok, bad) -> dict:
        """Terminal boshqaruvi — eshik, holat, tarix, jadval (2026-12-03).

        Har amal **lokal** bajariladi: sayt terminalga kirmaydi, ko'prik kiradi. Natija
        `control.py` dan keladi va o'zgarishsiz qaytariladi (panel uni ko'rsatadi).
        """
        from . import control

        serial = str(payload.get("serial") or "")
        cfg = self.settings.terminal(serial) if serial else None
        if cfg is None:
            # seriya berilmagan — bitta terminal bo'lsa o'sha ishlatiladi
            if len(self.settings.terminals) == 1 and not serial:
                cfg = self.settings.terminals[0]
            else:
                return bad("TERMINAL_NOT_FOUND", "terminal sozlanmagan yoki seriyasi ko'rsatilmagan")
        driver = self.terminal(cfg)
        door = int(payload.get("door") or 1)

        if kind == "OPEN_DOOR":
            return ok(**control.open_door(driver, door=door), serial=cfg.serial)
        if kind == "DOOR_STATUS":
            result = control.status(driver)
            return ok(**result, serial=cfg.serial)
        if kind == "TERMINAL_STATUS":
            return ok(**control.status(driver), serial=cfg.serial)
        if kind == "TERMINAL_CAPS":
            return ok(**control.face_libs(driver), capabilities=driver.capabilities(), serial=cfg.serial)
        if kind == "TERMINAL_HISTORY":
            return ok(**control.history(driver, limit=int(payload.get("limit") or 100)), serial=cfg.serial)
        if kind == "TERMINAL_STRANGERS":
            return ok(**control.strangers(driver, limit=int(payload.get("limit") or 30)), serial=cfg.serial)
        if kind == "TERMINAL_SCHEDULE":
            return ok(**control.schedule(driver, plan=int(payload.get("plan") or 1)), serial=cfg.serial)
        if kind == "SET_SCHEDULE":
            days = payload.get("days") if isinstance(payload.get("days"), list) else []
            return ok(**control.set_schedule(driver, plan=int(payload.get("plan") or 1), days=days,
                                             enable=bool(payload.get("enable", True))), serial=cfg.serial)
        if kind == "TERMINAL_REBOOT":
            return ok(**control.reboot(driver), serial=cfg.serial)
        if kind == "TERMINAL_PEOPLE":
            return ok(**control.people(driver, position=int(payload.get("position") or 0),
                                       limit=int(payload.get("limit") or 30),
                                       search=str(payload.get("search") or "")), serial=cfg.serial)
        if kind == "TERMINAL_ROSTER":
            return ok(**control.roster(driver), serial=cfg.serial)
        if kind == "TERMINAL_FACE":
            return ok(**control.face(driver, str(payload.get("employee_no") or "")), serial=cfg.serial)
        return bad("UNKNOWN", f"noma'lum buyruq: {kind}")

    def _configure(self, payload: dict) -> dict:
        """Terminalni sozlash: manzil, login, parol (B62). Parol faqat shu kompyuterda qoladi (DPAPI)."""
        serial = str(payload.get("serial") or "")
        cfg = self.settings.terminal(serial)
        if cfg is None:
            cfg = TerminalConfig(serial=serial)
            self.settings.terminals.append(cfg)
        cfg.host = str(payload.get("host") or cfg.host)
        try:
            cfg.port = int(payload.get("port") or cfg.port or 80)
        except (TypeError, ValueError):
            cfg.port = 80
        cfg.username = str(payload.get("username") or cfg.username or "admin")
        if payload.get("password"):
            cfg.password = str(payload["password"])       # faqat xotirada; faylga shifrlab yoziladi
        cfg.direction = normalize_direction(payload.get("direction") or cfg.direction)
        # eski drayver, bajaruvchi va oqim yopiladi — yangi manzil/parol bilan qayta ulanadi
        key = serial or cfg.host
        with self._lock:
            old = self._drivers.pop(key, None)
            self._runners.pop(key, None)
            old_pump = self._pumps.pop(key, None)
        if old_pump is not None:
            old_pump.stop()
        if old is not None:
            try:
                old.close()
            except Exception:  # noqa: BLE001
                pass
        self.save()
        # darhol sinab ko'ramiz — resepshn natijani kutmoqda (K40)
        try:
            info = self.terminal(cfg).info()
        except Exception as e:  # noqa: BLE001
            return {"type": "ack", "ok": False, "code": "TERMINAL_OFFLINE",
                    "message": f"sozlama saqlandi, lekin terminal javob bermadi: {str(e)[:200]}"}
        if info.serial and serial and info.serial.upper() != serial.upper() \
                and not info.serial.upper().endswith(serial.upper()) and not serial.upper().endswith(info.serial.upper()):
            return {"type": "ack", "ok": False, "code": "TERMINAL_NOT_FOUND",
                    "message": f"bu manzilda boshqa terminal: {info.serial} (kutilgan {serial})"}
        cfg.model, cfg.firmware = info.model, info.firmware
        if not cfg.serial:
            cfg.serial = info.serial
        self.save()
        self.start_pumps()
        return {"type": "ack", "ok": True,
                "terminal": {**cfg.out(), "model": info.model, "firmware": info.firmware, "serial": info.serial}}

    def _test(self, payload: dict) -> dict:
        serial = str(payload.get("serial") or "")
        cfg = self.settings.terminal(serial)
        if cfg is None or not cfg.host:
            return {"type": "ack", "ok": False, "code": "TERMINAL_NOT_FOUND",
                    "message": "terminal sozlanmagan — avval «Sozlash»"}
        driver = self.terminal(cfg)
        try:
            info = driver.info()
            users = driver.count_people()
        except Exception as e:  # noqa: BLE001
            self.note_health(cfg.serial, error=e)
            raise
        self.note_health(cfg.serial, users=users)
        return {"type": "ack", "ok": True, "model": info.model, "firmware": info.firmware,
                "serial": info.serial, "count": users}

    def _capture(self, payload: dict) -> dict:
        """Terminalda suratga olish va serverga yuborish (B34). Natija rasm yuklangach qaytadi."""
        cfg = self.settings.terminal(str(payload.get("serial") or ""))
        if cfg is None or not cfg.host:
            return {"type": "ack", "ok": False, "code": "TERMINAL_NOT_FOUND", "message": "terminal sozlanmagan"}
        request_id = str(payload.get("request_id") or "")
        jpeg = self.terminal(cfg).capture_face()        # xato — `TerminalError` (CAPTURE_TIMEOUT / CAPTURE_FAILED …)
        self.client.capture_upload(request_id or self._current_request, jpeg)
        log.info("%s: a'zo surati olindi va yuborildi (%d KB)", cfg.serial, max(1, len(jpeg) // 1024))
        return {"type": "ack", "ok": True, "message": "rasm yuborildi"}

    _current_request = ""

    # ------------------------------------------------------------------ uzish

    def unlink(self) -> None:
        """Uzish (K41): kalit, sir va parollar o'chadi, `PENDING` bo'lib qayta ro'yxatga yoziladi.

        Ko'prik raqami (`bridge_uid`) qoladi — u o'rnatilgandan beri bitta (B59).
        """
        self.settings.work_key = ""
        self.settings.enroll_secret = ""
        for cfg in self.settings.terminals:
            cfg.password = ""
        self.settings.bridge_id = None
        self.settings.company_id = None
        self.settings.branch_id = None
        self.save()
        self._close_drivers()

    def _confirm_revoked(self) -> bool:
        """401 keldi — kalitni o'chirishdan oldin yana bir marta so'raladi (bitta xato javob, masalan
        server qayta ishga tushayotgan payt, parollarni o'chirib yubormasin)."""
        if self._wait(self.revoke_confirm_after):
            return False
        try:
            self.client.heartbeat()
        except AuthRevoked:
            return True
        except OSError:
            return False
        return False

    def _on_revoked(self) -> None:
        if self._confirm_revoked():
            log.info("kalit bekor qilingan — ko'prik qayta ro'yxatga yoziladi")
            self.unlink()

    # ------------------------------------------------------------------ holat

    def report_status(self, *, force: bool = False, ws=None) -> None:
        now = time.monotonic()
        if not force and now - self._last_status < STATUS_EVERY:
            return
        self._last_status = now
        payload = {
            "version": __version__,
            "undeclared_events": self.events.count(),
            "crash_streak": self.crash_streak,
            "last_error": self.last_error,
            "terminals": [{"serial": t.serial, "online": self._online(t)} for t in self.settings.terminals
                          if t.serial and t.host],
        }
        if ws is not None:
            try:
                ws.send_text(json.dumps({"type": "status", **payload}, ensure_ascii=False))
                return
            except Exception:  # noqa: BLE001 — WebSocket uzilgan bo'lsa HTTP orqali
                pass
        try:
            self.client.status(payload)
        except AuthRevoked:
            raise
        except OSError as e:
            log.debug("holat yuborilmadi: %s", e)

    def report_terminals(self) -> None:
        """Tarmoqda ko'rilgan terminallar (B32) — server saytga kiritilgan seriyalarni ishga tushiradi."""
        terminals = self.seen_terminals()
        if not terminals:
            return
        try:
            self.client.report_terminals(terminals)
        except (OSError, AuthRevoked) as e:
            log.debug("terminal ro'yxati yuborilmadi: %s", e)

    def _online(self, cfg: TerminalConfig) -> bool:
        try:
            users = self.terminal(cfg).count_people()
        except Exception as e:  # noqa: BLE001
            self.note_health(cfg.serial, error=e)
            return False
        self.note_health(cfg.serial, users=users)
        return True

    def note_health(self, serial: str, *, error: Exception | None = None, code: str = "",
                    message: str = "", users: int | None = None) -> None:
        """Terminal holatini eslab qoladi (panel uchun). Xato kodi bo'yicha: parol xato yoki aloqa yo'q."""
        if not serial:
            return
        code = code or str(getattr(error, "code", "") or "")
        entry = dict(self.health.get(serial) or {})
        entry["at"] = time.time()
        if error is None and not code:
            entry.update(state="online", error="")
            if users is not None:
                entry["users"] = int(users)
        elif code == "AUTH_FAILED" or "parol" in (message or "").lower():
            entry.update(state="auth", error=message or str(getattr(error, "message", "") or error or ""))
        elif code in ("TERMINAL_OFFLINE", "") or "javob bermayapti" in (message or ""):
            entry.update(state="offline", error=_friendly(message or str(getattr(error, "message", "") or error or "")))
        else:
            # terminal javob berdi, lekin amalni rad etdi — aloqa bor
            entry.update(state="online", error="")
        self.health[serial] = entry

    def _set_server(self, state: str) -> None:
        if state != self.server_state:
            self.server_state, self.server_since = state, time.time()

    # ------------------------------------------------------------------ bog'lanish (K39)

    def ensure_linked(self) -> bool:
        """Bog'lanmaguncha kutadi (K39). Bog'langan — `True`."""
        if self.settings.work_key:
            return True
        self._set_server("pending")
        attempt = 0
        while not self._stop.is_set():
            attempt += 1
            if self.enroll_once():
                return True
            if self._wait(backoff(attempt, low=5.0, high=60.0)):
                return False
        return False

    def enroll_once(self) -> bool:
        """Bitta urinish: ro'yxatga yozilish yoki «meni bog'lashdimi?». `True` — kalit olindi."""
        try:
            self.refresh_discovery()
            info = self.info()
            serials = info.terminals
            if not self.settings.bridge_uid or not self.settings.enroll_secret:
                self.client.enroll(info, serials=serials)
                self.save()
                log.info("ko'prik ro'yxatga yozildi, saytda bog'lash kutilmoqda (uid=%s)", self.settings.bridge_uid)
                return False
            try:
                out = self.client.enroll_status(info, serials=serials)
            except AuthRevoked:
                # server bu sirni tanimadi (muddati o'tdi / uzilgan) — o'sha raqam va sir bilan qayta yoziladi
                self.client.enroll(info, serials=serials)
                self.save()
                return False
            if out is None:
                return False
            self.settings.work_key = str(out.get("work_key") or "")
            self.settings.bridge_id = out.get("bridge_id")
            self.settings.company_id = out.get("company_id")
            self.settings.branch_id = out.get("branch_id")
            self.settings.enroll_secret = ""       # sir bekor bo'ladi (B58) — kalit fayldan o'qiladi
            self.save()
            log.info("ko'prik bog'landi (bridge_id=%s)", self.settings.bridge_id)
            return True
        except ServerError as e:
            if e.code == "BRIDGE_UID_TAKEN":
                # raqam band (masalan sozlama fayli qisman tiklangan) — yangi raqam va sir bilan yoziladi
                log.warning("ko'prik raqami band — yangi raqam olinadi")
                self.settings.bridge_uid = ""
                self.settings.enroll_secret = ""
                self.save()
            else:
                log.debug("bog'lanish tekshiruvi: %s", e)
            return False
        except OSError as e:
            log.debug("bog'lanish tekshiruvi: %s", e)
            return False

    # ------------------------------------------------------------------ asosiy sikl

    def run_once(self) -> None:
        """Bitta davr: bog'lanish → terminallar → WebSocket (uzilsa o'zi qayta ulanadi).

        Normal qaytish — «davr tugadi» (qayta ishga tushirish, uzish yoki to'xtash). Supervisor keyingi
        davrni boshlaydi. Faqat kutilmagan dastur xatosi `raise` bo'ladi.
        """
        if not self._begin_cycle():
            return
        if not self.ensure_linked():
            return
        self.refresh_discovery()
        self.report_terminals()
        self.start_pumps()
        self._ensure_picture_thread()
        try:
            self.report_status(force=True)
            self._sender.send_once()
        except AuthRevoked:
            self._on_revoked()
            return
        except OSError:
            pass                              # server hozir yo'q — quyida qayta ulanamiz
        attempt = 0
        last_fallback = 0.0
        while not self._stop.is_set():
            try:
                ws = self.client.connect_ws()
            except AuthRevoked:
                self._on_revoked()
                return
            except Exception as e:  # noqa: BLE001 — tarmoq / server: zaxira yo'l va qayta urinish
                attempt += 1
                self._set_server("offline" if attempt >= 3 else "connecting")
                log.info("WebSocket ulanmadi (%s) — zaxira yo'l", str(e)[:200])
                try:
                    if time.monotonic() - last_fallback >= FALLBACK_EVERY:
                        last_fallback = time.monotonic()
                        self._fallback_cycle()
                except AuthRevoked:
                    self._on_revoked()
                    return
                except OSError as err:
                    log.debug("zaxira yo'l ham ishlamadi: %s", err)
                if self._wait(backoff(attempt, low=1.0, high=30.0)):
                    return
                continue
            attempt = 0
            self._set_server("connected")
            self._ensure_job_thread()
            try:
                self._ws_loop(ws)
            except AuthRevoked:
                self._on_revoked()
                return
            except Exception as e:  # noqa: BLE001 — ulanish uzildi: qayta ulanamiz
                log.info("WebSocket uzildi: %s", str(e)[:200])
                self._set_server("connecting")
            finally:
                try:
                    ws.close()
                except Exception:  # noqa: BLE001
                    pass
            if self._wait(1.0):
                return

    def _ws_loop(self, ws) -> None:
        last_ping = time.monotonic()
        while not self._stop.is_set():
            msg = ws.recv(timeout=SEND_TICK)
            if msg is not None and not isinstance(msg, bytes):
                try:
                    data = json.loads(msg)
                except ValueError:
                    data = None
                if isinstance(data, dict):
                    self._on_message(ws, data)
            self._tick(ws)
            if time.monotonic() - last_ping >= PING_EVERY:
                last_ping = time.monotonic()
                ws.send_text('{"type":"pong"}')

    def _tick(self, ws=None) -> None:
        """Jim paytdagi ish: navbatdagi hodisalarni yuborish (bo'sh bo'lsa so'rov yo'q) va holat."""
        if self._job_error is not None:
            error, self._job_error = self._job_error, None
            raise error
        while self._sender.send_once():
            pass
        self.report_status(ws=ws)

    def _ensure_job_thread(self) -> None:
        """Ishlarni bajaradigan ip (bitta). Davr tugaganda o'zi chiqadi."""
        if self._job_thread is not None and self._job_thread.is_alive():
            return
        gen = self._gen
        self._job_error = None
        self._job_thread = threading.Thread(target=self._job_loop, args=(gen,), daemon=True, name="jobs")
        self._threads = [t for t in self._threads if t.is_alive()] + [self._job_thread]
        self._job_thread.start()

    def _ensure_picture_thread(self) -> None:
        """Hodisa suratlari ipi (bitta). Suratni terminaldan olish va yuklash WebSocket'ni to'smasin."""
        if self._picture_thread is not None and self._picture_thread.is_alive():
            return
        gen = self._gen
        self._picture_thread = threading.Thread(target=self._picture_loop, args=(gen,), daemon=True,
                                                name="pictures")
        self._threads = [t for t in self._threads if t.is_alive()] + [self._picture_thread]
        self._picture_thread.start()

    def _picture_loop(self, gen: int) -> None:
        while not self._shutdown and gen == self._gen and not self._stop.is_set():
            sent = 0
            try:
                sent = self._pictures.send_once()
            except AuthRevoked:
                return                         # kalitni asosiy ip tekshiradi (hodisa / ish yo'li)
            except Exception as e:  # noqa: BLE001 — navbat yopildi (dastur yopilmoqda) yoki kutilmagan
                if self._shutdown:
                    return
                log.debug("hodisa suratlari: %s", e)
            if not sent and self._stop.wait(PICTURE_EVERY):
                return

    def _job_loop(self, gen: int) -> None:
        while not self._shutdown and gen == self._gen and not self._stop.is_set():
            jobs = self.jobs.take(timeout=1.0)
            if not jobs:
                continue
            try:
                self.run_jobs(jobs, ack=self.client.ack)
            except AuthRevoked as e:
                self._job_error = e            # asosiy ip ko'radi va kalitni tekshiradi
                return
            except Exception as e:  # noqa: BLE001 — tasdiq yuborilmadi: server ishni qayta yuboradi
                log.warning("ishlar natijasi yuborilmadi: %s", e)

    def _fallback_cycle(self) -> None:
        """WebSocket ishlamaganda: hodisalar, ishlar va buyruqlar oddiy HTTP bilan (B29)."""
        while self._sender.send_once():
            pass
        jobs, commands = self.client.fetch_jobs()
        for command in commands:
            reply = self._run_command(command)
            self.client.ack([reply])
        if jobs:
            self.run_jobs(jobs, ack=self.client.ack)

    def _run_command(self, data: dict) -> dict:
        self._current_request = str(data.get("request_id") or "")
        payload = data.get("payload") if isinstance(data.get("payload"), dict) else {}
        if str(data.get("type") or "").upper() == "CAPTURE":
            payload = {**payload, "request_id": self._current_request}
        return self.handle_command({**data, "payload": payload})

    def _on_message(self, ws, data: dict) -> None:
        kind = str(data.get("type") or "")
        if kind == "jobs" or kind == "job":
            jobs = list(data.get("jobs") or []) if kind == "jobs" else [data.get("job") or data]
            if jobs:
                self.jobs.put(jobs)              # alohida ipda — WebSocket o'qish to'xtamaydi
                self._ensure_job_thread()
            return
        if kind.upper() in COMMANDS:
            reply = self._run_command(data)
            try:
                ws.send_text(json.dumps(reply, ensure_ascii=False))
            except Exception:  # noqa: BLE001 — WebSocket uzilgan: HTTP orqali
                self.client.ack([reply])
            return
        if kind == "ping":
            ws.send_text('{"type":"pong"}')
            return
        if kind == "hello":
            self.adopt_terminals(data.get("terminals"))

    def adopt_terminals(self, items) -> int:
        """Saytdagi yo'nalishni oladi (`hello`): sayt — terminal sozlamasining egasi.

        Ilgari `hello` e'tiborsiz qolardi — yo'nalish faqat «Sozlash» buyrug'i bilan kelardi. Endi har
        ulanishda sayt bilan tenglashadi (masalan «Kirish va chiqish» saytda yoqilsa). Manzil, login va
        parolga tegilmaydi. Qaytadi: o'zgargan terminallar soni.
        """
        changed = 0
        for item in items if isinstance(items, list) else []:
            if not isinstance(item, dict):
                continue
            cfg = self.settings.terminal(str(item.get("serial") or ""))
            if cfg is None or not item.get("direction"):
                continue
            direction = normalize_direction(item.get("direction"), cfg.direction)
            if direction == cfg.direction:
                continue
            log.info("%s: yo'nalish saytdan — %s → %s", cfg.serial, cfg.direction, direction)
            cfg.direction = direction
            with self._lock:
                pump = self._pumps.get(cfg.serial)
            if pump is not None:
                pump.direction = direction            # oqim uzilmaydi — keyingi hodisa yangi yo'nalish bilan
            changed += 1
        if changed:
            self.save()
        return changed


def tail_log(lines: int = 200) -> list[str]:
    """Oxirgi jurnal qatorlari (K40 `SEND_LOGS`). Parol / kalit / rasm yozilmaydi (K33)."""
    path = app_dir() / "mxbridge.log"
    try:
        with path.open("rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            fh.seek(max(0, size - 64_000))
            text = fh.read().decode("utf-8", errors="replace")
        return text.splitlines()[-int(lines):]
    except OSError:
        return []


def run_service() -> None:
    """Xizmat jarayoni — `engine.run_service` (bitta nusxa qulfi bilan)."""
    from .engine import run_service as _run

    _run()


def stop_service() -> None:
    """Windows xizmati to'xtatilganda (`SvcStop`)."""
    from .engine import stop_service as _stop

    _stop()
