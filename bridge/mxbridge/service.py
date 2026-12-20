"""Windows xizmati va sekinlashuvchi qayta ishga tushish (K2).

Muhim qoida (docs, K2 va egasining tuzatishi): yiqilganda dastur **to'xtamaydi** — qayta ishga
tushish oraliqi o'sib boradi (1 → 5 → 15 daqiqa), chunki to'xtagan dasturni saytdan yoqib bo'lmaydi
va kimdir zalga borishi kerak bo'lardi. Har yiqilish soni va oxirgi xato saytga yuboriladi.

Windows'da: `pythonservice.exe` (pywin32) yoki NSSM orqali. Boshqa platformada — oddiy jarayon
(faqat ishlab chiqish uchun).
"""
from __future__ import annotations

import logging
import sys
import time
from typing import Callable

log = logging.getLogger(__name__)

SERVICE_NAME = "MXBridge"
SERVICE_TITLE = "MXBridge — yuz terminali ko'prigi"

#: Yiqilishdan keyin kutish oraliqlari (sekundda). Oxirgisi takrorlanadi.
CRASH_DELAYS = (60, 300, 900)
#: Shu oraliqdan uzoq ishlagan bo'lsa — hisoblagich nolga tushadi (vaqtinchalik xato)
HEALTHY_AFTER = 600


def crash_delay(streak: int) -> int:
    """`streak` — ketma-ket yiqilishlar soni. Oraliq o'sadi, lekin hech qachon to'xtamaydi."""
    if streak <= 1:
        return CRASH_DELAYS[0]
    return CRASH_DELAYS[min(streak - 1, len(CRASH_DELAYS) - 1)]


def prune_crashes(stamps: list[float], *, now: float | None = None) -> list[float]:
    """`HEALTHY_AFTER` dan eski yiqilishlarni tashlaydi (uzoq ishlagan — xato takrorlanmagan)."""
    now = now if now is not None else time.time()
    return [t for t in stamps if now - t < HEALTHY_AFTER]


#: davr normal tugagach (qayta ishga tushirish, uzish) keyingisigacha qisqa tanaffus
CYCLE_PAUSE = 1.0


class Supervisor:
    """Ishchi jarayonni ushlab turadi: yiqilsa sekinlashuvchi oraliq bilan qayta ishga tushiradi.

    `run_once` normal qaytsa — bu «davr tugadi» (qayta ishga tushirish, uzish, kalit bekor): keyingi
    davr darhol boshlanadi. To'xtash faqat `request_stop()` yoki `should_stop()` bilan — aks holda
    saytdan «Qayta ishga tushirish» bosilganda dastur butunlay o'chib qolardi.

    `on_status(streak, message)` — saytga yuborish uchun (K34). Hech qachon `raise` qilmaydi.
    """

    def __init__(self, run_once: Callable[[], None], *, on_status: Callable[[int, str], None] | None = None,
                 sleep: Callable[[float], None] = time.sleep,
                 should_stop: Callable[[], bool] | None = None) -> None:
        self.run_once = run_once
        self.on_status = on_status
        self.sleep = sleep
        self.should_stop = should_stop or (lambda: False)
        self.stop_requested = False
        self.streak = 0
        self.last_error = ""

    def request_stop(self) -> None:
        self.stop_requested = True

    def _stopping(self) -> bool:
        try:
            return self.stop_requested or bool(self.should_stop())
        except Exception:  # noqa: BLE001
            return self.stop_requested

    def loop(self) -> None:
        while not self._stopping():
            started = time.time()
            try:
                self.run_once()
                if time.time() - started > HEALTHY_AFTER and self.streak:
                    self.streak, self.last_error = 0, ""
                    if self.on_status:
                        try:
                            self.on_status(0, "")
                        except Exception:  # noqa: BLE001
                            pass
                # davr tugadi — to'xtash so'ralmagan bo'lsa keyingisi
                if not self._stopping():
                    self.sleep(CYCLE_PAUSE)
                continue
            except Exception as e:  # noqa: BLE001 — xizmat hech qachon o'lmaydi
                self.streak = 1 if time.time() - started > HEALTHY_AFTER else self.streak + 1
                self.last_error = f"{type(e).__name__}: {str(e)[:300]}"
                delay = crash_delay(self.streak)
                log.error("ishchi yiqildi (%d-marta), %d soniyadan keyin qayta — %s",
                          self.streak, delay, self.last_error)
                if self.on_status:
                    try:
                        self.on_status(self.streak, self.last_error)
                    except Exception:  # noqa: BLE001 — holat yuborilmasa ham qayta ishga tushamiz
                        pass
                # kutish bo'laklarga bo'linadi: xizmat to'xtatilsa darhol chiqamiz
                deadline = time.time() + delay
                while not self._stopping() and time.time() < deadline:
                    self.sleep(min(5.0, deadline - time.time()))


#: xizmat menejeri `.exe` ni shu argument bilan ishga tushiradi (argumentsiz `.exe` — oyna)
SERVICE_HOST_ARG = "--service-host"


def service_command() -> tuple[str, str]:
    """Xizmat menejeri chaqiradigan dastur va argumentlar.

    `.exe` (PyInstaller): `MXBridge.exe --service-host`. Ishlab chiqishda: `python -m mxbridge --service-host`.
    Ilgari xizmat `.exe` ni ARGUMENTSIZ ishga tushirardi — u esa endi oyna rejimi: Windows'ning 0-sessiyasida
    (ko'rinmas ish stoli) oyna ochishga urinib qolardi.
    """
    if getattr(sys, "frozen", False):
        return sys.executable, SERVICE_HOST_ARG
    return sys.executable, f"-m mxbridge {SERVICE_HOST_ARG}"


def install_service(*, start: bool = True) -> tuple[bool, str]:
    """Windows xizmatini o'rnatadi (avtomatik ishga tushadi, yiqilsa qayta ko'tariladi). (ok, xabar).

    Ilgari `win32serviceutil.HandleCommandLine` chaqirilardi — u buyruq qatoridagi `--install-service` ni
    tanimay, faqat yordam matnini chiqarib chiqib ketardi: xizmat umuman o'rnatilmasdi.
    """
    if sys.platform != "win32":
        return False, "Xizmat faqat Windows'da o'rnatiladi (Linux/macOS: systemd yoki `--run`)."
    try:
        import win32service  # type: ignore[import-not-found]
        import win32serviceutil  # type: ignore[import-not-found]
    except Exception:  # noqa: BLE001
        return False, "pywin32 topilmadi — NSSM bilan `MXBridge.exe --run` ni xizmat qilib o'rnating."
    exe, args = service_command()
    try:
        try:
            win32serviceutil.StopService(SERVICE_NAME)
            win32serviceutil.RemoveService(SERVICE_NAME)          # eski o'rnatish (boshqa yo'l bilan) bo'lsa
        except Exception:  # noqa: BLE001 — yo'q edi
            pass
        win32serviceutil.InstallService(
            "mxbridge.service.MXBridgeService", SERVICE_NAME, SERVICE_TITLE,
            startType=win32service.SERVICE_AUTO_START, exeName=exe, exeArgs=args,
            description="Yuz terminali bilan TezSavdo serveri orasidagi ko'prik (MXBridge)",
        )
    except Exception as e:  # noqa: BLE001
        text = str(e)
        if "5," in text or "Access is denied" in text or "denied" in text.lower():
            return False, "Ruxsat yetmadi — dasturni «Administrator sifatida» ishga tushiring."
        return False, f"Xizmat o'rnatilmadi: {text[:200]}"
    _set_recovery()
    if start:
        try:
            win32serviceutil.StartService(SERVICE_NAME)
        except Exception as e:  # noqa: BLE001
            return True, f"Xizmat o'rnatildi, lekin ishga tushmadi: {str(e)[:160]}"
    return True, "MXBridge xizmati o'rnatildi va ishga tushdi — kompyuter yonganda o'zi ishlaydi."


def _set_recovery() -> None:
    """Xizmat yiqilsa Windows uni qayta ko'taradi (1, 5, 15 daqiqadan keyin) — dastur ichidagi
    Supervisor'ga qo'shimcha himoya (jarayonning o'zi o'lgan holat uchun)."""
    import subprocess

    try:
        subprocess.run(["sc", "failure", SERVICE_NAME, "reset=", "86400",
                        "actions=", "restart/60000/restart/300000/restart/900000"],
                       capture_output=True, timeout=15, check=False)       # noqa: S603,S607
    except Exception as e:  # noqa: BLE001
        log.debug("xizmatni tiklash sozlamasi qo'yilmadi: %s", e)


def remove_service() -> tuple[bool, str]:
    if sys.platform != "win32":
        return False, "Xizmat faqat Windows'da bor."
    try:
        import win32serviceutil  # type: ignore[import-not-found]
    except Exception:  # noqa: BLE001
        return False, "pywin32 topilmadi."
    try:
        try:
            win32serviceutil.StopService(SERVICE_NAME)
        except Exception:  # noqa: BLE001 — to'xtagan bo'lishi mumkin
            pass
        win32serviceutil.RemoveService(SERVICE_NAME)
    except Exception as e:  # noqa: BLE001
        return False, f"Olib tashlab bo'lmadi: {str(e)[:200]}"
    return True, "MXBridge xizmati olib tashlandi."


def host_service() -> None:
    """Xizmat menejeri chaqirganda (`--service-host`): jarayon xizmat sifatida ro'yxatdan o'tadi."""
    import servicemanager  # type: ignore[import-not-found]

    servicemanager.Initialize()
    servicemanager.PrepareToHostSingle(_service_class())
    servicemanager.StartServiceCtrlDispatcher()


def _service_class():
    """pywin32 `ServiceFramework` — faqat Windows'da import qilinadi."""
    import win32service  # type: ignore[import-not-found]
    import win32serviceutil  # type: ignore[import-not-found]

    class MXBridgeService(win32serviceutil.ServiceFramework):
        _svc_name_ = SERVICE_NAME
        _svc_display_name_ = SERVICE_TITLE
        _svc_description_ = "Yuz terminali bilan TezSavdo backend orasidagi ko'prik"

        def SvcStop(self) -> None:                       # noqa: N802 — pywin32 nomi
            self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING)   # noqa: N802
            from .engine import stop_service

            stop_service()

        def SvcDoRun(self) -> None:                      # noqa: N802 — pywin32 nomi
            from .engine import run_service

            run_service()

    return MXBridgeService
