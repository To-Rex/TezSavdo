"""Sozlamalar va ularni saqlash.

Qoidalar (docs/FITNESS_FACE_TERMINAL.md):

  * K9 — sozlash oynasi YO'Q: terminal manzili / login / parol saytdan keladi (B62, K40).
    Dasturda faqat server manzili (o'rnatuvchi parametri) va mahalliy holat turadi.
  * K10 — ro'yxatga olish siri, ish kaliti va terminal paroli **shifrlangan** saqlanadi
    (Windows DPAPI); jurnalga yozilmaydi, serverga qaytarib yuborilmaydi.
  * Q4/Q5 — ko'prik faqat o'zi qo'shgan (`mx…`) yozuvlarni boshqaradi.

DPAPI bo'lmasa (Linux, ishlab chiqish) — fayl `0600` ruxsat bilan yoziladi va shifrlash
o'chirilgani jurnalga tushadi. Bu **faqat ishlab chiqish uchun**; Windows'da DPAPI ishlatiladi.
"""
from __future__ import annotations

import base64
import json
import logging
import os
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)

APP_NAME = "MXBridge"
DEFAULT_SERVER = "https://market.mxsoft.uz"

#: DPAPI bayrog'i — shu kompyuterning har qanday hisobi ochadi (xizmat + oyna), boshqa kompyuter — yo'q
CRYPTPROTECT_LOCAL_MACHINE = 0x4

#: Boshqariladigan yozuvlarning xodim raqami prefiksi (Q5) — `mx1532`
EMPLOYEE_PREFIX = "mx"


def app_dir() -> Path:
    """Sozlama va jurnal papkasi: Windows'da `%PROGRAMDATA%\\MXBridge`, boshqasida `~/.mxbridge`."""
    if sys.platform == "win32":
        base = os.environ.get("PROGRAMDATA") or os.environ.get("ALLUSERSPROFILE") or "C:\\ProgramData"
        return Path(base) / APP_NAME
    return Path.home() / f".{APP_NAME.lower()}"


def employee_no(customer_id: int) -> str:
    """Mijoz → terminaldagi xodim raqami. Faqat shu prefiksli yozuvlarga ko'prik tegadi (Q5)."""
    return f"{EMPLOYEE_PREFIX}{int(customer_id)}"


def is_ours(employee_no_value: str) -> bool:
    """Bu yozuv ko'prikniki (ya'ni boshqariladi)mi. `mx` + raqam — boshqa hech narsa."""
    value = str(employee_no_value or "")
    if not value.startswith(EMPLOYEE_PREFIX):
        return False
    return value[len(EMPLOYEE_PREFIX):].isdigit()


# --------------------------------------------------------------------------- shifrlash


def _dpapi() -> object | None:
    """Windows DPAPI (pywin32). Boshqa platformada `None`."""
    if sys.platform != "win32":
        return None
    try:
        import win32crypt  # type: ignore[import-not-found]

        return win32crypt
    except Exception:  # noqa: BLE001 — paket o'rnatilmagan: shifrlashsiz davom etamiz
        return None


def protect(raw: str) -> str:
    """Matnni saqlash uchun shifrlaydi. DPAPI bo'lmasa — `plain:` belgisi bilan."""
    if not raw:
        return ""
    api = _dpapi()
    if api is None:
        return "plain:" + base64.b64encode(raw.encode()).decode()
    # MASHINA darajasida (CRYPTPROTECT_LOCAL_MACHINE): sir shu kompyuterdan chiqmaydi, lekin xizmat
    # (SYSTEM) va oyna (foydalanuvchi) ikkalasi ham o'qiy oladi. Foydalanuvchi darajasida shifrlansa —
    # avval oynada bog'langan ko'prik xizmat o'rnatilgach kalitini o'qiy olmay, qaytadan yozilardi.
    blob = api.CryptProtectData(raw.encode(), APP_NAME, None, None, None,  # type: ignore[attr-defined]
                                CRYPTPROTECT_LOCAL_MACHINE)
    return "dpapi:" + base64.b64encode(blob).decode()


def unprotect(stored: str) -> str:
    """Saqlangan qiymatni ochadi. Buzilgan / begona kalit — bo'sh (xato jimgina)."""
    if not stored:
        return ""
    try:
        kind, _, payload = stored.partition(":")
        data = base64.b64decode(payload)
        if kind == "plain":
            return data.decode()
        if kind == "dpapi":
            api = _dpapi()
            if api is None:
                return ""
            return api.CryptUnprotectData(data, None, None, None, 0)[1].decode()  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001 — buzuq fayl ko'prikni to'xtatmasin
        log.warning("saqlangan sirni ochib bo'lmadi — qayta kiritish kerak")
    return ""


# --------------------------------------------------------------------------- sozlama


#: Terminal yo'nalishi. `BOTH` — zalda bitta terminal: kirish ham, chiqish ham. Ko'prik yo'nalishni
#: o'zi aniqlamaydi (terminal buni bilmaydi) — hodisa `BOTH` bilan ketadi, kirdimi-chiqdimi server hal qiladi.
DIRECTIONS = ("IN", "OUT", "BOTH")


def normalize_direction(value, default: str = "IN") -> str:
    text = str(value or "").strip().upper()
    return text if text in DIRECTIONS else default


@dataclass
class TerminalConfig:
    """Saytdan kelgan terminal sozlamasi (B62 `CONFIGURE_TERMINAL`, K40)."""

    serial: str = ""                # qurilmaning seriya raqami — bog'lashning asosiy belgisi (Q12)
    host: str = ""                  # mahalliy manzil, masalan 192.168.1.64
    port: int = 80
    username: str = ""
    password: str = ""              # shifrlangan holda saqlanadi
    direction: str = "IN"           # IN | OUT | BOTH («Kirish va chiqish» — bitta terminal ikkala tomonga)
    model: str = ""
    firmware: str = ""

    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def out(self) -> dict:
        """Saytga qaytariladigan ko'rinish — parolsiz."""
        data = asdict(self)
        data.pop("password", None)
        data["has_password"] = bool(self.password)
        return data


@dataclass
class Settings:
    """Butun mahalliy holat — bitta JSON faylda."""

    server_url: str = DEFAULT_SERVER
    #: ko'prikning o'z raqami — o'rnatilgandan beri bitta (B59)
    bridge_uid: str = ""
    #: ro'yxatga olish siri (shifrlangan) — yangi sir faqat bog'langach / uzilgach (B59)
    enroll_secret: str = ""
    #: ish kaliti `mxfb_live_…` (shifrlangan) — bog'langach beriladi (B58)
    work_key: str = ""
    company_id: int | None = None
    branch_id: int | None = None
    bridge_id: int | None = None         # serverdagi `fitness_bridges.id`
    bridge_name: str = ""
    #: saytdan kelgan, hali bajarilmagan buyruqlar (`RESYNC`, `UPDATE_NOW`, …)
    pending_commands: list[dict] = field(default_factory=list)
    terminals: list[TerminalConfig] = field(default_factory=list)
    #: oxirgi marta yiqilgan vaqtlar — sekinlashuvchi qayta ishga tushish (K2)
    crash_log: list[float] = field(default_factory=list)
    update_checked_at: float = 0.0
    schema: int = 1

    def terminal(self, serial: str) -> TerminalConfig | None:
        return next((t for t in self.terminals if t.serial == serial), None)


class ConfigStore:
    """Sozlamani o'qish / yozish. Atomar yozadi: yarim yozilgan fayl qolmasin."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (app_dir() / "config.json")

    def load(self) -> Settings:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return Settings()
        except Exception as e:  # noqa: BLE001 — buzuq fayl: toza boshlaymiz
            log.warning("sozlama o'qilmadi (%s) — yangidan boshlanadi", e)
            return Settings()
        if not isinstance(raw, dict):
            return Settings()

        known = {f for f in Settings.__dataclass_fields__}          # noqa: SLF001 — dataclass maydonlari
        data = {k: v for k, v in raw.items() if k in known}
        terminals = []
        for item in raw.get("terminals") or []:
            if isinstance(item, dict):
                allowed = {f for f in TerminalConfig.__dataclass_fields__}   # noqa: SLF001
                terminals.append(TerminalConfig(**{k: v for k, v in item.items() if k in allowed}))
        data["terminals"] = terminals
        data.setdefault("enroll_secret", "")
        data.setdefault("work_key", "")
        settings = Settings(**data)
        # sirlar shifrlangan saqlanadi — xotirada ochiq holda turadi
        settings.enroll_secret = unprotect(raw.get("enroll_secret", ""))
        settings.work_key = unprotect(raw.get("work_key", ""))
        for terminal in settings.terminals:
            terminal.password = unprotect(getattr(terminal, "_password_enc", "") or terminal.password)
        return settings

    def save(self, settings: Settings) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = asdict(settings)
        data["enroll_secret"] = protect(settings.enroll_secret)
        data["work_key"] = protect(settings.work_key)
        data["terminals"] = []
        for terminal in settings.terminals:
            item = asdict(terminal)
            item["password"] = protect(terminal.password)
            data["terminals"].append(item)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, self.path)
