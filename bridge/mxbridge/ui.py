"""MXBridge boshqaruv paneli — kompyuterning o'zida ochiladigan oyna (egasining talabi, 2026-12-03).

**Nega kerak.** Bog'lash terminal **seriya raqamini** talab qiladi (Q12), uni faqat terminalning o'zi
aytadi: SADP har doim javob bermaydi, `GET /ISAPI/System/deviceInfo` esa IP + login + parol bilan
ishonchli ishlaydi. Shuning uchun terminal shu panelda qo'shiladi; bundan tashqari — eshik, tarix,
notanishlar, hafta jadvali, terminal holati.

**Kim yuritadi.** Panel serverini ko'prikni yuritayotgan YAGONA jarayon (`engine.Engine` — xizmat, tray
yoki oyna) ko'taradi; boshqa oynalar shu panelga ulanadi (`instance.py`). Oynani yopish xizmatni
to'xtatmaydi.

**Xavfsizlik.**
  * faqat `127.0.0.1` da tinglaydi; `Host` sarlavhasi tekshiriladi — begona domen 127.0.0.1 ga
    yo'naltirilsa ham (DNS rebinding) sahifa ochilmaydi;
  * har ishga tushishda yangi token: sahifa ham, API ham faqat token bilan (ilgari sahifa tokenni
    tokensiz so'rovga o'zi berib yuborardi — himoya ma'nosiz edi);
  * `Origin` boshqa bo'lsa — rad (brauzerdagi begona sahifa POST yubora olmaydi);
  * parol hech qayerga chiqmaydi: faqat shu kompyuterdagi shifrlangan sozlama faylida.

**Ko'rinish** — `ui_page.html` (bitta fayl, tashqi manba yo'q, oflayn ochiladi).
"""
from __future__ import annotations

import json
import logging
import secrets
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

log = logging.getLogger(__name__)

#: faqat shu manzilda tinglaymiz — boshqa kompyuterdan ochilmasin
HOST = "127.0.0.1"
DEFAULT_PORT = 8099
#: panel orqali bajariladigan terminal amallari (sayt bilan bitta kod — `Bridge.handle_command`)
PANEL_ACTIONS = frozenset({"OPEN_DOOR", "TERMINAL_STATUS", "TERMINAL_HISTORY", "TERMINAL_STRANGERS",
                           "TERMINAL_SCHEDULE", "SET_SCHEDULE", "TERMINAL_REBOOT", "TERMINAL_CAPS",
                           "SET_TIME", "TEST_TERMINAL", "TERMINAL_PEOPLE"})
PAGE_FILE = Path(__file__).with_name("ui_page.html")


# --------------------------------------------------------------------------- terminal qidirish


def probe_terminal(host: str, port: int = 80, username: str = "admin", password: str = "") -> dict:
    """Terminalni so'rab, seriya raqami va modelini oladi (ISAPI `deviceInfo`).

    Qaytadi: `{ok, serial, model, firmware, error, code}`. Xato bo'lsa ham 200 — panelda ko'rsatiladi.
    """
    from .hikvision import HikvisionTerminal, TerminalError

    host = (host or "").strip()
    if not host:
        return {"ok": False, "error": "Manzilni kiriting (masalan 192.168.1.64)", "code": "BAD_HOST"}
    try:
        port = int(port or 80)
    except (TypeError, ValueError):
        return {"ok": False, "error": "Port raqam bo'lishi kerak (odatda 80)", "code": "BAD_HOST"}
    terminal = HikvisionTerminal(host, port, username or "admin", password or "")
    try:
        info = terminal.info()
    except TerminalError as e:
        return {"ok": False, "error": e.message, "code": e.code}
    except Exception as e:  # noqa: BLE001 — tarmoq xatosi panelni buzmasin
        return {"ok": False, "error": str(e)[:200], "code": "PROBE_FAILED"}
    finally:
        try:
            terminal.close()
        except Exception:  # noqa: BLE001
            pass
    if not info.serial:
        return {"ok": False, "error": "Qurilma javob berdi, lekin seriya raqamini bermadi — "
                                     "qurilma sozlamalaridan tekshiring", "code": "NO_SERIAL"}
    return {"ok": True, "serial": info.serial, "model": info.model or "",
            "firmware": info.firmware or "", "host": host, "port": port}


# --------------------------------------------------------------------------- holat


def snapshot(bridge, *, mode: str = "") -> dict:
    """Panelga ko'rsatiladigan holat (parolsiz, faqat o'qish)."""
    settings = bridge.settings
    health = getattr(bridge, "health", None) or {}
    terminals = []
    for cfg in settings.terminals:
        terminals.append({
            "serial": cfg.serial or "", "host": cfg.host or "", "port": cfg.port,
            "username": cfg.username or "", "direction": cfg.direction or "IN",
            "model": cfg.model or "", "firmware": cfg.firmware or "",
            "has_password": bool(cfg.password),
            "health": dict(health.get(cfg.serial or "") or {}),
        })
    linked = bool(settings.work_key)
    return {
        "now": time.time(),
        "mode": mode,
        "linked": linked,
        "server_state": str(getattr(bridge, "server_state", "") or ("connected" if linked else "pending")),
        "server_since": float(getattr(bridge, "server_since", 0) or 0),
        "bridge_id": settings.bridge_id,
        "company_id": settings.company_id,
        "branch_id": settings.branch_id,
        "server_url": settings.server_url,
        "bridge_uid": settings.bridge_uid,
        "has_secret": bool(settings.enroll_secret),
        "terminals": terminals,
        "pending_events": int(getattr(bridge.events, "count", lambda: 0)() or 0),
        "crash_streak": int(getattr(bridge, "crash_streak", 0) or 0),
        "last_error": str(getattr(bridge, "last_error", "") or ""),
        "discovered": [{"serial": t.serial, "host": t.host, "model": t.model, "firmware": t.firmware}
                       for t in (getattr(bridge, "_discovered", None) or [])],
        "app_version": getattr(bridge, "app_version", "") or "",
    }


# --------------------------------------------------------------------------- HTML


def _page(token: str, bridge, *, mode: str = "") -> bytes:
    """Butun panel — bitta HTML (tashqi manba yo'q, oflayn ochiladi)."""
    state = json.dumps(snapshot(bridge, mode=mode), ensure_ascii=False)
    template = PAGE_FILE.read_text(encoding="utf-8")
    page = (template.replace("__TOKEN__", json.dumps(token))
            .replace("__STATE__", _json_for_html(state)))
    return page.encode("utf-8")


def _json_for_html(value: str) -> str:
    """JSON ni HTML ichiga xavfsiz qo'yadi.

    `</script>` yoki `<img onerror=…>` sahifa tuzilishini buzmasligi uchun uch belgi almashtiriladi;
    JSON ma'nosi o'zgarmaydi (`\u003c` JS'da `<`).
    """
    return (value.replace("<", "\\u003c").replace(">", "\\u003e")
            .replace("&", "\\u0026").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))


_DENIED_PAGE = """<!doctype html><html lang="uz"><head><meta charset="utf-8"><title>MXBridge</title>
<style>body{margin:0;height:100vh;display:grid;place-items:center;background:#0b0f0d;color:#c9d6cf;
font:14px/1.6 -apple-system,"Segoe UI",sans-serif;text-align:center}b{color:#eef4f0;font-size:16px}</style>
</head><body><div><b>MXBridge</b><br>Bu oyna faqat MXBridge dasturining o'zidan ochiladi.<br>
Dasturni (yoki tray'dagi «Boshqaruv oynasi»ni) qayta oching.</div></body></html>"""


# --------------------------------------------------------------------------- server


class _Handler(BaseHTTPRequestHandler):
    """Bitta panel — oddiy GET/POST. Har so'rov: `Host`, `Origin` va token tekshiriladi."""

    server_version = "MXBridgeUI"
    bridge: Any = None
    token: str = ""
    mode: str = ""

    # ---- yordamchi

    def log_message(self, fmt: str, *args) -> None:      # noqa: A003 — jim: konsol to'lmasin
        log.debug("ui: " + fmt, *args)

    def _send(self, code: int, body: bytes, ctype: str = "application/json") -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        if ctype == "text/html":
            self.send_header("Content-Security-Policy",
                             "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
                             "connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, value, code: int = 200) -> None:
        self._send(code, json.dumps(value, ensure_ascii=False).encode("utf-8"))

    def _host_ok(self) -> bool:
        """`Host` faqat 127.0.0.1 / localhost (DNS rebinding — begona domen bu yerga kira olmasin)."""
        port = self.server.server_address[1]
        host = (self.headers.get("Host") or "").strip().lower()
        return host in (f"{HOST}:{port}", f"localhost:{port}")

    def _token_ok(self) -> bool:
        if secrets.compare_digest(self.headers.get("X-Token") or "", self.token):
            return True
        query = parse_qs(urlparse(self.path).query)
        return secrets.compare_digest(query.get("t", [""])[0], self.token)

    def _authorized(self) -> bool:
        """Host + Origin + token. Begona sahifa (boshqa origin) o'tolmaydi."""
        if not self._host_ok():
            return False
        origin = self.headers.get("Origin") or ""
        if origin and not origin.startswith(f"http://{HOST}:") and not origin.startswith("http://localhost:"):
            return False
        return self._token_ok()

    def _body(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return {}
        if length <= 0 or length > 65536:
            return {}
        try:
            data = json.loads(self.rfile.read(length) or b"{}")
        except (ValueError, TypeError):
            return {}
        return data if isinstance(data, dict) else {}

    # ---- yo'llar

    def do_GET(self) -> None:                            # noqa: N802 — stdlib nomi
        path = urlparse(self.path).path
        if not self._authorized():
            if path in ("/", "/index.html"):
                return self._send(403, _DENIED_PAGE.encode("utf-8"), "text/html")
            return self._json({"error": "Ruxsat yo'q"}, 403)
        if path in ("/", "/index.html"):
            return self._send(200, _page(self.token, self.bridge, mode=self.mode), "text/html")
        if path == "/api/state":
            return self._json(snapshot(self.bridge, mode=self.mode))
        if path == "/api/ping":
            return self._json({"ok": True, "mode": self.mode})
        if path == "/api/picture":
            return self._picture(parse_qs(urlparse(self.path).query))
        return self._json({"error": "Topilmadi"}, 404)

    def _picture(self, query: dict) -> None:
        """Hodisa surati — terminaldan to'g'ridan-to'g'ri (2026-12-03, egasining talabi).

        Surat shu kompyuterdan tashqariga chiqmaydi va saqlanmaydi (K1 — xotira): brauzer o'zi keshlaydi.
        So'rov faqat SOZLANGAN terminalga, faqat surat yo'liga (`hikvision.picture_path`) va javob surat
        bo'lishi shart — panel orqali terminaldan boshqa narsa o'qib bo'lmaydi.
        """
        from .hikvision import picture_path

        serial = (query.get("serial") or [""])[0]
        path = picture_path((query.get("p") or [""])[0])
        cfg = self.bridge.settings.terminal(serial) if serial else None
        if cfg is None or not path:
            return self._json({"error": "Surat topilmadi"}, 404)
        try:
            data = self.bridge.terminal(cfg).picture(path)
        except Exception as e:  # noqa: BLE001 — terminal o'chirib yuborgan / javob bermadi
            log.debug("surat olinmadi (%s): %s", serial, e)
            return self._json({"error": "Surat olinmadi"}, 404)
        self.send_response(200)
        self.send_header("Content-Type", "image/jpeg")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "private, max-age=86400")      # surat o'zgarmaydi
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_POST(self) -> None:                           # noqa: N802
        if not self._authorized():
            return self._json({"error": "Ruxsat yo'q"}, 403)
        path = urlparse(self.path).path
        data = self._body()
        try:
            if path == "/api/terminals":
                return self._add_terminal(data)
            if path == "/api/terminals/remove":
                return self._remove_terminal(data)
            if path == "/api/scan":
                return self._scan()
            if path == "/api/restart":
                self.bridge.request_restart()
                return self._json({"ok": True})
            if path == "/api/control":
                return self._control(data)
            if path == "/api/logs":
                return self._logs()
        except Exception as e:  # noqa: BLE001 — panel yiqilmasin
            log.warning("ui xatosi (%s): %s", path, e)
            return self._json({"error": str(e)[:200]}, 500)
        return self._json({"error": "Topilmadi"}, 404)

    # ---- amallar

    def _add_terminal(self, data: dict) -> None:
        from .config import TerminalConfig, normalize_direction

        host = str(data.get("host") or "").strip()
        result = probe_terminal(host, data.get("port") or 80,
                                str(data.get("username") or "admin"), str(data.get("password") or ""))
        if not result.get("ok"):
            return self._json({"error": result.get("error") or "Qurilma javob bermadi",
                               "code": result.get("code")})
        bridge = self.bridge
        serial = result["serial"]
        existing = bridge.settings.terminal(serial)
        if existing is None:
            # bir xil manzilda eski yozuv qolgan bo'lsa — yangilanadi, ikkinchisi qo'shilmaydi
            existing = next((t for t in bridge.settings.terminals
                             if t.host == result["host"] and t.host), None)
        if existing is None:
            existing = TerminalConfig(serial=serial)
            bridge.settings.terminals.append(existing)
        existing.serial = serial
        existing.host = result["host"]
        existing.port = int(result.get("port") or 80)
        existing.username = str(data.get("username") or "admin")
        if data.get("password"):
            existing.password = str(data["password"])     # faqat shu kompyuterda (DPAPI bilan shifrlanadi)
        existing.direction = normalize_direction(data.get("direction") or existing.direction)
        existing.model = result.get("model") or existing.model
        existing.firmware = result.get("firmware") or existing.firmware
        bridge.save()
        note = getattr(bridge, "note_health", None)
        if note:
            note(serial)                                   # hozirgina javob berdi — onlayn
        # seriya darhol saytga yuborilsin — bog'lash shu raqamga tayanadi (Q12)
        bridge.request_restart()
        log.info("terminal qo'shildi: %s (%s)", serial, result["host"])
        self._json({"ok": True, "serial": serial, "model": result.get("model") or ""})

    def _remove_terminal(self, data: dict) -> None:
        bridge = self.bridge
        serial = str(data.get("serial") or "")
        before = len(bridge.settings.terminals)
        bridge.settings.terminals = [t for t in bridge.settings.terminals if t.serial != serial]
        bridge.save()
        bridge.request_restart()
        self._json({"ok": True, "removed": before - len(bridge.settings.terminals)})

    def _scan(self) -> None:
        bridge = self.bridge
        found = []
        try:
            found = bridge.discover_fn(timeout=3.0) or []
        except Exception as e:  # noqa: BLE001 — SADP ishlamasa ham panel ishlayveradi
            log.debug("qidiruv bo'lmadi: %s", e)
        bridge._discovered = list(found)                  # noqa: SLF001 — panel ko'rsatishi uchun
        bridge._discovered_at = time.monotonic()          # noqa: SLF001
        self._json({"ok": True, "found": len(found)})

    def _control(self, data: dict) -> None:
        """Terminal boshqaruvi — panelning o'zidan (saytga chiqmasdan), sayt bilan bitta kod."""
        bridge = self.bridge
        if not bridge.settings.terminals:
            return self._json({"error": "Avval terminal qo'shing"}, 400)
        action = str(data.get("action") or "").upper()
        if action not in PANEL_ACTIONS:
            return self._json({"error": f"Noma'lum amal: {action}"}, 400)
        payload = {k: v for k, v in data.items() if k != "action"}
        reply = bridge.handle_command({"type": action, "request_id": "ui", "payload": payload})
        reply.pop("request_id", None)
        reply.pop("type", None)
        if reply.get("ok") is False and not reply.get("error"):
            reply["error"] = reply.get("message") or "Bajarilmadi"
        return self._json(reply)

    def _logs(self) -> None:
        """Jurnalning oxirgi qatorlari — oynaning o'zida ko'rsatiladi.

        Ilgari jurnal tizim dasturida ochilardi: xizmat (SYSTEM) nomidan ochilgan oyna foydalanuvchiga
        ko'rinmasdi.
        """
        from .runtime import tail_log

        lines = tail_log(300)
        if not lines:
            return self._json({"ok": True, "lines": [], "empty": True})
        return self._json({"ok": True, "lines": lines})


def make_server(bridge, *, port: int = DEFAULT_PORT, token: str = "", mode: str = "") -> ThreadingHTTPServer:
    """Panel serverini yaratadi (hali ishga tushirmaydi)."""
    handler = type("BoundHandler", (_Handler,), {"bridge": bridge, "mode": mode,
                                                 "token": token or secrets.token_urlsafe(24)})
    server = ThreadingHTTPServer((HOST, port), handler)
    server.daemon_threads = True
    return server


def serve(bridge, *, port: int = DEFAULT_PORT, open_browser: bool = True) -> None:
    """Panelni ishga tushiradi (bloklaydi). Eski chaqiruvlar uchun — yangi yo'l `engine.launch_window`."""
    port = _free_port(port)
    server = make_server(bridge, port=port)
    token = server.RequestHandlerClass.token
    url = f"http://{HOST}:{port}/?t={token}"
    print(f"MXBridge paneli: {url}")
    print("To'xtatish: Ctrl+C")
    if open_browser:
        _open(url)
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        bridge.close()


def _free_port(start: int) -> int:
    """Band port bo'lsa keyingisini oladi (panel ochilmasdan qolmasin)."""
    import socket

    for port in range(start, start + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind((HOST, port))
                return port
            except OSError:
                continue
    return start


def _open(url: str) -> None:
    import webbrowser

    try:
        webbrowser.open(url, new=1)
    except Exception as e:  # noqa: BLE001 — brauzer ochilmasa manzil konsolda
        log.debug("brauzer ochilmadi: %s", e)
