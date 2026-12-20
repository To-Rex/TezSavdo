"""Backend bilan aloqa: ro'yxatga yozilish, ish kaliti, WebSocket, buyruqlar.

Oqim (docs/FITNESS_FACE_TERMINAL.md, 4.7a va K39):

  1. birinchi ishga tushish: `POST /bridge/enroll` — o'z raqami va siri bilan `PENDING` qator (B57);
  2. har 5 soniyada (uzoq kutsa 60 soniyagacha) `POST /bridge/enroll/status` — «meni bog'lashdimi?»,
     shu bilan birga ko'rgan terminallarini bildiradi (B58);
  3. bog'langach **bir marta** ish kaliti `mxfb_live_…` keladi, ro'yxatga olish siri bekor bo'ladi;
  4. doimiy `WSS /ws`: `hello` → kutayotgan ishlar → jonli (`job`, `ping`), javob (`ack`, `status`, `pong`).

Server 401 qaytarsa (kalit bekor qilingan / uzilgan) — ko'prik to'xtamaydi, `PENDING` ga qaytadi (K14, K41).
"""
from __future__ import annotations

import logging
import random
import secrets
from dataclasses import dataclass, field

import httpx

from . import __version__
from .config import Settings
from .ws import WebSocket

log = logging.getLogger(__name__)

API = "/api/v1/fitness/bridge"
RECONNECT_MIN, RECONNECT_MAX = 1.0, 30.0        # K13
ENROLL_MIN, ENROLL_MAX = 5.0, 60.0              # K39


class AuthRevoked(Exception):
    """Server kalitni tanimadi (401) — qayta ro'yxatga yozilish kerak (K41)."""


class UploadRejected(OSError):
    """Server rasmni qabul qilmadi — sababi bilan (masalan rozilik belgilanmagan). Saytda shu matn chiqadi."""

    def __init__(self, message: str, code: str = "PHOTO_REJECTED") -> None:
        super().__init__(message)
        self.message = message
        self.code = code


class ServerError(OSError):
    """Server so'rovni rad etdi (4xx/5xx). `code` — barqaror xato kodi (docs/API_ERRORS.md)."""

    def __init__(self, message: str, *, status: int = 0, code: str = "") -> None:
        super().__init__(message)
        self.status, self.code = status, code


@dataclass
class BridgeInfo:
    """Saytga yuboriladigan muhit ma'lumoti (K42 — joylashuvni ko'prik yubormaydi)."""

    hostname: str = ""
    os_name: str = ""
    terminals: list[dict] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {"hostname": self.hostname, "os": self.os_name, "version": __version__,
                "terminals": self.terminals}


class BridgeClient:
    """Server bilan gaplashadigan yagona joy. Barcha so'rovlar `https` (K14).

    `settings` — `Bridge` ning jonli obyekti: kalit olinganda u `work_key` ni o'rnatadi va
    keyingi so'rovlar darhol o'sha kalit bilan ketadi (nusxa emas, havola).
    """

    def __init__(self, settings: Settings, *, timeout: float = 25.0) -> None:
        self.settings = settings
        self.timeout = timeout
        self._http = httpx.Client(base_url=settings.server_url.rstrip("/"), timeout=timeout,
                                  headers={"Accept": "application/json"})

    def rebind(self, settings: Settings) -> None:
        """Sozlama almashtirildi (yangi server manzili yoki kalit) — mijozni qayta bog'laydi."""
        self.settings = settings
        try:
            self._http.close()
        except Exception:  # noqa: BLE001
            pass
        self._http = httpx.Client(base_url=settings.server_url.rstrip("/"), timeout=self.timeout,
                                  headers={"Accept": "application/json"})

    def close(self) -> None:
        try:
            self._http.close()
        except Exception:  # noqa: BLE001
            pass

    # ------------------------------------------------------------------ kalit

    def _auth(self) -> dict[str, str]:
        if not self.settings.work_key:
            raise AuthRevoked("ish kaliti yo'q")
        return {"Authorization": f"Bearer {self.settings.work_key}"}

    def _request(self, method: str, path: str, *, auth: bool = True, **kwargs) -> dict:
        headers = self._auth() if auth else {}
        try:
            resp = self._http.request(method, API + path, headers=headers, **kwargs)
        except httpx.HTTPError as e:
            raise OSError(f"serverga ulanib bo'lmadi: {e}") from e
        if resp.status_code == 401:
            raise AuthRevoked("kalit bekor qilingan yoki uzilgan")
        if resp.status_code >= 400:
            detail, code = "", ""
            try:
                error = resp.json().get("error") or {}
                detail = error.get("message") or resp.text[:200]
                code = str(error.get("code") or "")
            except (ValueError, AttributeError):
                detail = resp.text[:200]
            raise ServerError(f"server xatosi {resp.status_code}: {detail}", status=resp.status_code, code=code)
        if not resp.content:
            return {}
        try:
            return resp.json()
        except ValueError:
            return {}

    # ------------------------------------------------------------------ ro'yxatga yozilish

    def enroll(self, info: BridgeInfo, *, serials: list | None = None) -> None:
        """`PENDING` qator yaratadi. Sir faqat xeshi serverda qoladi (B57)."""
        if not self.settings.bridge_uid:
            self.settings.bridge_uid = secrets.token_hex(16)
        if not self.settings.enroll_secret:
            self.settings.enroll_secret = secrets.token_urlsafe(32)
        body = {"uid": self.settings.bridge_uid,
                "secret": self.settings.enroll_secret,
                "info": info.as_dict()}
        if serials:
            body["serials"] = serials
        self._request("POST", "/enroll", auth=False, json=body)

    def enroll_status(self, info: BridgeInfo, *, serials: list | None = None) -> dict | None:
        """«Meni bog'lashdimi?» — bog'langan bo'lsa ish kaliti keladi (B58), aks holda `None`."""
        if not self.settings.bridge_uid or not self.settings.enroll_secret:
            return None
        body = {"uid": self.settings.bridge_uid, "secret": self.settings.enroll_secret,
                "info": info.as_dict()}
        if serials:
            body["serials"] = serials
        out = self._request("POST", "/enroll/status", auth=False, json=body)
        if out.get("linked") and out.get("work_key"):
            return out
        return None

    # ------------------------------------------------------------------ ish yo'llari

    def status(self, payload: dict) -> None:
        """Holat: versiya, terminallar, yetkazilmagan hodisalar soni, oxirgi xato (B35, K34)."""
        self._request("POST", "/status", json=payload)

    def heartbeat(self) -> None:
        """Kalit hali amaldami — eng yengil so'rov (holatni o'zgartirmaydi)."""
        self._request("POST", "/heartbeat", json={})

    def fetch_jobs(self) -> tuple[list[dict], list[dict]]:
        """WebSocket ishlamaganda zaxira (B29). Qaytadi: (holat ishlari, bir martalik buyruqlar)."""
        out = self._request("GET", "/jobs", timeout=self.timeout + 5)
        return list(out.get("jobs") or []), list(out.get("commands") or [])

    def ack(self, results: list[dict]) -> None:
        """Bajarilgan ishlar natijasi (B30, K21)."""
        if results:
            self._request("POST", "/jobs/ack", json={"results": results})

    def report_terminals(self, terminals: list[dict]) -> None:
        """Tarmoqda ko'rilgan terminallar (B32)."""
        self._request("POST", "/terminals/report", json={"terminals": terminals})

    def push_events(self, events: list[dict]) -> list[str]:
        """Hodisalar to'plami (B20). Qaytadi: server qabul qilgan `serialNo` lar."""
        return self.push_events_detail(events)[0]

    def push_events_detail(self, events: list[dict]) -> tuple[list[str], list[tuple[str, str]]]:
        """Hodisalar to'plami. Qaytadi: (qabul qilinganlar, server so'ragan suratlar `(terminal, serial_no)`).

        `pictures` — qo'shimcha maydon (2026-12-03); eski server bermaydi — surat so'ralmaydi.
        """
        if not events:
            return [], []
        out = self._request("POST", "/events", json={"events": events})
        wanted = []
        for item in out.get("pictures") or []:
            if isinstance(item, dict) and item.get("terminal") and item.get("serial_no"):
                wanted.append((str(item["terminal"]), str(item["serial_no"])))
        return [str(s) for s in (out.get("accepted") or [])], wanted

    def upload_event_photo(self, terminal: str, serial_no: str, jpeg: bytes) -> dict:
        """Hodisa surati (server so'raganda). Server mazmun uchun 4xx bermaydi — javobda `ok`/`skipped`."""
        try:
            resp = self._http.post(API + "/events/photo", params={"terminal": terminal, "serial_no": serial_no},
                                   headers={**self._auth(), "Content-Type": "image/jpeg"},
                                   content=jpeg, timeout=self.timeout)
        except httpx.HTTPError as e:
            raise OSError(f"serverga ulanib bo'lmadi: {e}") from e
        if resp.status_code == 401:
            raise AuthRevoked("kalit bekor qilingan")
        if resp.status_code == 404:
            return {"ok": False, "skipped": "old_server"}        # server hali suratni qabul qilmaydi
        if resp.status_code >= 400:
            raise OSError(f"surat yuklanmadi: {resp.status_code}")
        try:
            return resp.json() if isinstance(resp.json(), dict) else {"ok": True}
        except ValueError:
            return {"ok": True}

    def fetch_photo(self, customer_id: int, version: str) -> bytes:
        """A'zo yuz rasmi (B31) — faqat shu ko'prikka, kalit bilan."""
        try:
            resp = self._http.get(API + f"/photos/{int(customer_id)}", params={"v": version},
                                  headers=self._auth(), timeout=self.timeout)
        except httpx.HTTPError as e:
            raise OSError(f"serverga ulanib bo'lmadi: {e}") from e
        if resp.status_code == 401:
            raise AuthRevoked("kalit bekor qilingan")
        if resp.status_code == 404:
            raise FileNotFoundError(f"rasm topilmadi: {customer_id}")
        if resp.status_code >= 400:
            raise OSError(f"rasm olinmadi: {resp.status_code}")
        return resp.content

    def capture_upload(self, request_id: str, jpeg: bytes) -> None:
        """Terminalda olingan rasm (B34)."""
        resp = self._http.post(API + f"/captures/{request_id}",
                               headers=self._auth(),
                               files={"file": ("face.jpg", jpeg, "image/jpeg")},
                               timeout=self.timeout)
        if resp.status_code == 401:
            raise AuthRevoked("kalit bekor qilingan")
        if resp.status_code >= 400:
            # server sababni aytadi (rozilik yo'q, rasm yaroqsiz …) — o'sha matn saytga qaytadi
            code, message = "PHOTO_REJECTED", ""
            try:
                error = resp.json().get("error") or {}
                if isinstance(error, dict):
                    code = str(error.get("code") or code)
                    message = str(error.get("message") or "")
            except ValueError:
                pass
            raise UploadRejected(message or f"rasm serverda saqlanmadi ({resp.status_code})", code)

    # ------------------------------------------------------------------ WebSocket

    def ws_url(self) -> str:
        base = self.settings.server_url.rstrip("/")
        if base.startswith("https://"):
            base = "wss://" + base[len("https://"):]
        elif base.startswith("http://"):
            base = "ws://" + base[len("http://"):]
        return base + API + "/ws"

    def connect_ws(self) -> WebSocket:
        ws = WebSocket(self.ws_url(), headers=self._auth())
        ws.connect()
        return ws


def backoff(attempt: int, *, low: float, high: float) -> float:
    """O'sib boruvchi oraliq + kichik tasodifiy siljish (bir vaqtda ulanishning oldini oladi)."""
    delay = min(high, low * (2 ** max(0, attempt - 1)))
    return delay + random.uniform(0, min(1.0, delay * 0.1))
