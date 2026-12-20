"""Hikvision ISAPI drayveri (DS-K1T343EFWX / MinMoe oilasi).

**Diqqat.** Har so'rov nomi va maydoni Hikvision hujjatlaridan olingan, lekin **haqiqiy qurilmada
hali sinalmagan** (`docs/FITNESS_FACE_TERMINAL.md`, 3-bo'lim). Shuning uchun:

  * barcha so'rovlar bitta joyda — `Endpoints` da, tekshiruv natijasiga ko'ra oson almashtiriladi;
  * kutilmagan javob shakli xato bermaydi: `_json()` imkon qadar yumshoq o'qiydi;
  * `probe()` — 0-bosqich sinovi: qaysi so'rov ishlayotganini jadval bo'lib qaytaradi.

Kirish — HTTP Digest (`httpx.DigestAuth`). Ko'prik terminalga faqat mahalliy tarmoqdan murojaat
qiladi; hech qanday kiruvchi port ochilmaydi (K12).
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from xml.etree import ElementTree as ET

import httpx

log = logging.getLogger(__name__)

DEFAULT_TIMEOUT = 15.0
CAPTURE_TIMEOUT = 30.0            # yuz rasmini terminalga yuklash sekinroq
#: terminal kamerasidan suratga olish: terminal odam kamera oldiga kelguncha kutadi (haqiqiy qurilmada ~7 s)
CAPTURE_WAIT = 45.0
CAPTURE_POLL = 1.0
#: alertStream — uzoq ochiq ulanish. Terminal har ~25 soniyada «yurak urishi» (`videoloss`) yuboradi
#: (haqiqiy DS-K1T343EFWX, 2026-12-03), shuning uchun 90 soniya jimlik = ulanish o'lgan (Wi-Fi uzildi,
#: terminal qayta yondi) → qayta ulanamiz. Ilgari muddat yo'q edi — o'lik ulanishda abadiy kutardi.
STREAM_TIMEOUT = httpx.Timeout(10.0, read=90.0)
#: bir sahifada tarix yozuvlari (qurilma ko'pi bilan 30 tadan beradi — `numOfMatches`)
ACS_PAGE = 30
#: hodisa surati — terminalda ~30–50 KB (haqiqiy DS-K1T343EFWX, 2026-12-03); kattasi surat emas
PICTURE_MAX = 2 * 1024 * 1024
#: odamlar ro'yxati — terminal bir so'rovda ko'pi bilan 30 kishi beradi; to'liq ro'yxat chegarasi
PEOPLE_PAGE = 30
ROSTER_MAX = 5000


class _ChallengeDigest(httpx.DigestAuth):
    """Har so'rov o'z «challenge»i bilan (oldingi `nonce` qayta ishlatilmaydi).

    Haqiqiy qurilmada ko'rildi (2026-12-03): bir nechta ip (hodisa oqimi, ishlar, panel) bitta
    `DigestAuth` holatini bo'lishsa `nc` hisoblagichi tartibsiz ketadi — terminal buni takror so'rov deb
    401 qaytaradi, ko'p 401 dan keyin esa IP ni bir muddat QULFLAYDI. Natija: «bir marta ishlaydi, keyin
    ulanmaydi», panelda «parol noto'g'ri» (parol to'g'ri bo'lsa ham). Shu sabab: oldingi nonce
    unutiladi — birinchi so'rov hisobga olinmaydigan (parolsiz) 401 oladi, ikkinchisi yangi nonce bilan.
    """

    def auth_flow(self, request):
        self._last_challenge = None
        yield from super().auth_flow(request)


class TerminalError(Exception):
    """Terminal xatosi — tushunarli kod bilan (K19).

    `code` — saytga ketadigan barqaror kod: `PHOTO_REJECTED`, `TERMINAL_FULL`, `TERMINAL_OFFLINE`,
    `AUTH_FAILED`, `UNKNOWN`.
    """

    def __init__(self, message: str, code: str = "UNKNOWN", *, status: int = 0, raw: str = "") -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status = status
        self.raw = raw[:600]


@dataclass(frozen=True)
class Endpoints:
    """ISAPI manzillari — bitta joyda (3-bo'limdagi jadval bilan bir xil tartib)."""

    device_info = "/ISAPI/System/deviceInfo"
    time = "/ISAPI/System/time"
    user_record = "/ISAPI/AccessControl/UserInfo/Record?format=json"
    user_modify = "/ISAPI/AccessControl/UserInfo/Modify?format=json"
    user_delete = "/ISAPI/AccessControl/UserInfo/Delete?format=json"
    user_search = "/ISAPI/AccessControl/UserInfo/Search?format=json"
    user_count = "/ISAPI/AccessControl/UserInfo/Count?format=json"
    face_record = "/ISAPI/Intelligent/FDLib/FaceDataRecord?format=json"
    face_search = "/ISAPI/Intelligent/FDLib/FDSearch?format=json"
    face_delete = "/ISAPI/Intelligent/FDLib/FDSearch/Delete?format=json&FDID=1&faceLibType=blackFD"
    capture = "/ISAPI/AccessControl/CaptureFaceData"
    capture_progress = "/ISAPI/AccessControl/CaptureFaceData/Progress"
    acs_event = "/ISAPI/AccessControl/AcsEvent?format=json"
    alert_stream = "/ISAPI/Event/notification/alertStream"
    capabilities_user = "/ISAPI/AccessControl/UserInfo/capabilities?format=json"
    capabilities_face = "/ISAPI/Intelligent/FDLib/capabilities?format=json"
    #: eshikni masofadan ochish — **XML** tana bilan (`<RemoteControlDoor><cmd>open</cmd>`).
    #: Haqiqiy DS-K1T343EFWX da sinaldi (2026-12-03): `PUT` + XML = 200.
    door_control = "/ISAPI/AccessControl/RemoteControl/door/{door}"
    #: yuz kutubxonalari (blackFD — odamlar, infraredFD — tiriklik)
    face_libs = "/ISAPI/Intelligent/FDLib?format=json"
    #: hafta jadvali (qaysi kun, qaysi soat) — o'qish va yozish
    week_plan = "/ISAPI/AccessControl/UserRightWeekPlanCfg/{plan}?format=json"
    #: qurilma imkoniyatlari (nima bor / nima yo'q)
    device_capabilities = "/ISAPI/System/capabilities"
    #: terminalni qayta ishga tushirish
    reboot = "/ISAPI/System/reboot"


@dataclass
class DeviceInfo:
    model: str = ""
    serial: str = ""
    firmware: str = ""
    name: str = ""


@dataclass
class Person:
    """Terminaldagi yozuv (biz uchun muhimi — xodim raqami va muddat)."""

    employee_no: str
    name: str = ""
    begin: str | None = None
    end: str | None = None
    enabled: bool = True


class HikvisionTerminal:
    """Bitta terminal bilan ishlash. Ip/port/login/parol saytdan keladi (K40)."""

    def __init__(self, host: str, port: int = 80, username: str = "", password: str = "",
                 *, timeout: float = DEFAULT_TIMEOUT, serial: str = "") -> None:
        self.host = host
        self.port = int(port or 80)
        self.username = username
        self.password = password
        self.timeout = timeout
        self.serial = serial            # kutilgan seriya raqami (bog'lash belgisi, Q12)
        self.ep = Endpoints()
        #: so'rovlar NAVBAT bilan (bir vaqtda bittadan): terminal ISAPI parallel Digest so'rovlarni
        #: yoqtirmaydi (`_ChallengeDigest`), terminal o'zi ham sekin — navbat hech narsani sekinlashtirmaydi
        self._lock = threading.RLock()
        self._client = self._build_client()
        #: hodisa oqimi — ALOHIDA klient: uzoq ochiq ulanish oddiy so'rovlarni to'smasin va oqim uzilsa
        #: oddiy so'rovlarning ulanishlari yopilib ketmasin
        self._stream_client: httpx.Client | None = None
        self._stream_socket = None       # ochiq oqim soketi — `close()` uni darhol uzadi
        #: hodisa suratlari — ALOHIDA ulanish va navbat: surat sekin keladi (haqiqiy qurilmada ~1–2,5 s),
        #: panelda o'nlab surat yuklanganda eshik ochish va boshqa buyruqlar ularning ortida kutmasin
        self._picture_client: httpx.Client | None = None
        self._picture_lock = threading.Lock()
        self._closed = False

    def _build_client(self) -> httpx.Client:
        """Ulanish hovuzi. Qayta qurish uchun alohida (`_reset_client`)."""
        auth = _ChallengeDigest(self.username, self.password) if self.username else None
        return httpx.Client(
            base_url=f"http://{self.host}:{self.port}", auth=auth, timeout=self.timeout,
            headers={"Accept": "application/json"}, follow_redirects=False,
            limits=httpx.Limits(max_connections=2, max_keepalive_connections=1),
        )

    # ------------------------------------------------------------------ asos

    def close(self) -> None:
        self._closed = True
        self.interrupt_stream()
        for client in (self._client, self._stream_client, self._picture_client):
            try:
                if client is not None:
                    client.close()
            except Exception:  # noqa: BLE001
                pass

    def __enter__(self) -> "HikvisionTerminal":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    #: qayta yuborsa zarari yo'q usullar (bir xil natija) — POST (odam yaratish) bunga kirmaydi
    IDEMPOTENT = frozenset({"GET", "HEAD", "PUT", "DELETE", "OPTIONS"})

    def _request(self, method: str, path: str, **kwargs) -> httpx.Response:
        """ISAPI so'rovi. Buzilgan ulanishdan keyin klientni yangilab **bir marta** qayta urinadi.

        Nega kerak: `httpx.Client` ulanish hovuzini saqlaydi. Terminal bilan aloqa uzilsa
        (yoki oqim yopilganda `Bad file descriptor` bersa) hovuzdagi ulanish buzuq qoladi va
        **keyingi har so'rov** shu buzuq ulanishda yiqilardi (egasining shikoyati, 2026-12-03).

        Qachon qayta urinilmaydi:
          * **vaqt tugasa** — terminal javob bermayapti; qayta urinish kutishni ikki baravar qilardi
            (o'chiq terminalda har ish 15 emas, 30 soniya);
          * **POST** so'rov yuborilib bo'lgandan keyin uzilsa — terminal uni bajargan bo'lishi mumkin
            (odam ikki marta yaratilardi). POST faqat ulanishning o'zi bo'lmaganda qayta yuboriladi.
        """
        kwargs.setdefault("timeout", self.timeout)
        with self._lock:
            return self._request_locked(method, path, **kwargs)

    def _picture_request(self, method: str, path: str, **kwargs) -> httpx.Response:
        """Surat yo'li: o'z ulanishi va navbati bilan (`_request` qoidalari bilan bir xil)."""
        kwargs.setdefault("timeout", self.timeout)
        with self._picture_lock:
            if self._picture_client is None:
                self._picture_client = self._build_client()
            return self._request_locked(method, path, lane="pictures", **kwargs)

    def _lane_client(self, lane: str) -> httpx.Client:
        return self._picture_client if lane == "pictures" else self._client   # type: ignore[return-value]

    def _request_locked(self, method: str, path: str, *, lane: str = "main", **kwargs) -> httpx.Response:
        try:
            return self._lane_client(lane).request(method, path, **kwargs)
        except httpx.TimeoutException as first:
            self._reset_client(lane)
            raise self._offline(first) from first
        except (httpx.TransportError, httpx.HTTPError) as first:
            sent = not isinstance(first, httpx.ConnectError)
            if not self._reset_client(lane) or (sent and method.upper() not in self.IDEMPOTENT):
                raise self._offline(first) from first
        # klient yangilandi — bitta qayta urinish (cheksiz sikl yo'q)
        try:
            return self._lane_client(lane).request(method, path, **kwargs)
        except httpx.ConnectError as e:
            raise self._offline(e) from e
        except httpx.TimeoutException as e:
            raise TerminalError("terminal javob bermadi (muddat tugadi)", "TERMINAL_OFFLINE") from e
        except httpx.HTTPError as e:
            raise TerminalError(str(e), "TERMINAL_OFFLINE") from e

    def _reset_client(self, lane: str = "main") -> bool:
        """Buzilgan ulanish hovuzini tashlab, yangi klient yasaydi. `False` — imkonsiz."""
        try:
            old = self._lane_client(lane)
            try:
                if old is not None:
                    old.close()
            except Exception:  # noqa: BLE001 — buzuq klientni yopish ham xato berishi mumkin
                pass
            fresh = self._build_client()
            if lane == "pictures":
                self._picture_client = fresh
            else:
                self._client = fresh
            return True
        except Exception:  # noqa: BLE001
            return False

    @staticmethod
    def _offline(error: Exception) -> "TerminalError":
        if isinstance(error, httpx.TimeoutException):
            return TerminalError("terminal javob bermadi (muddat tugadi)", "TERMINAL_OFFLINE")
        return TerminalError(f"terminalga ulanib bo'lmadi: {error}", "TERMINAL_OFFLINE")

    def _check(self, resp: httpx.Response) -> httpx.Response:
        if resp.status_code == 401:
            raise TerminalError("terminal login yoki parolni rad etdi — parolni tekshiring. Ko'p xato "
                                "urinishdan keyin terminal bir muddat qulflanadi (odatda 30 daqiqa)",
                                "AUTH_FAILED", status=resp.status_code)
        if resp.status_code == 403:
            # 403 — «bu amal ruxsat etilmagan / qo'llab-quvvatlanmaydi» (ISAPI `Invalid Operation`), parol EMAS
            raise TerminalError(f"terminal bu amalni rad etdi: {_error_text(resp)}", "FORBIDDEN",
                                status=resp.status_code, raw=resp.text)
        if resp.status_code >= 400:
            raise TerminalError(_error_text(resp), _error_code(resp), status=resp.status_code, raw=resp.text)
        return resp

    def _json(self, resp: httpx.Response) -> dict:
        try:
            data = resp.json()
            return data if isinstance(data, dict) else {}
        except (ValueError, json.JSONDecodeError):
            # XML javob (eski proshivkalar) — matndan statusCode ni o'qiymiz
            return {"raw": resp.text[:2000]}

    # ------------------------------------------------------------------ ma'lumot va sinov

    def info(self) -> DeviceInfo:
        """`GET /ISAPI/System/deviceInfo` — XML qaytaradi."""
        resp = self._check(self._request("GET", self.ep.device_info))
        return parse_device_info(resp.text)

    def probe(self) -> dict:
        """0-bosqich sinovi: qaysi so'rov ishlaydi va qanday javob beradi.

        Har so'rov alohida bajariladi; xato boshqasini to'xtatmaydi. Natija jadval bo'lib qaytadi —
        `docs/FITNESS_FACE_TERMINAL.md` 3-bo'limini to'ldirish uchun.
        """
        out: dict[str, Any] = {"model": "", "serial": "", "firmware": "", "checks": []}

        def run(name: str, fn) -> None:
            started = time.perf_counter()
            try:
                value = fn()
                out["checks"].append({"name": name, "ok": True, "ms": int((time.perf_counter() - started) * 1000),
                                      "result": value})
            except TerminalError as e:
                out["checks"].append({"name": name, "ok": False, "ms": int((time.perf_counter() - started) * 1000),
                                      "code": e.code, "error": e.message})

        def device() -> dict:
            info = self.info()
            out["model"], out["serial"], out["firmware"] = info.model, info.serial, info.firmware
            return {"model": info.model, "serial": info.serial, "firmware": info.firmware}

        run("deviceInfo", device)
        run("men capabilities", lambda: self._json(self._check(self._request("GET", self.ep.user_count))))
        run("yuz capabilities", lambda: self._json(self._check(self._request("GET", self.ep.capabilities_face))))
        run("odamlar soni", self.count_people)
        run("odamlar ro'yxati", lambda: [p.employee_no for p in self.list_people(limit=5)])
        run("soat", lambda: self._check(self._request("GET", self.ep.time)).text[:200])
        return out

    # ------------------------------------------------------------------ odamlar

    def count_people(self) -> int:
        """Terminaldagi odamlar soni.

        Haqiqiy qurilma javobi: `{"UserInfoCount": {"userNumber": 1, "bindFaceUserNumber": …}}` —
        ilgari `UserInfoCount` ning o'zi (dict) songa aylantirilib, natija doim 0 edi.
        """
        resp = self._check(self._request("GET", self.ep.user_count))
        data = self._json(resp)
        for key in ("userNumber", "UserInfoCount", "userInfoCount", "totalMatches", "numOfMatches"):
            value = _dig(data, key)
            if isinstance(value, dict):
                value = value.get("userNumber")
            if value is None:
                continue
            try:
                return int(value)
            except (TypeError, ValueError):
                continue
        return 0

    def list_people(self, limit: int = 500, search: str = "") -> list[Person]:
        """`POST /ISAPI/AccessControl/UserInfo/Search` — sahifalab o'qiydi."""
        body: dict[str, Any] = {"UserInfoSearchCond": {"searchID": "mx", "searchResultPosition": 0,
                                                       "maxResults": min(int(limit), 500)}}
        if search:
            body["UserInfoSearchCond"]["employeeNoList"] = [{"employeeNo": search}]
        resp = self._check(self._request("POST", self.ep.user_search, json=body))
        data = self._json(resp)
        raw = _dig(data, "UserInfoSearch") or {}
        people = []
        for item in (raw.get("UserInfo") or []):
            if not isinstance(item, dict):
                continue
            valid = item.get("Valid") or {}
            people.append(Person(
                employee_no=str(item.get("employeeNo") or ""),
                name=str(item.get("name") or ""),
                begin=_ts(valid.get("beginTime")),
                end=_ts(valid.get("endTime")),
                enabled=bool(valid.get("enable", True)),
            ))
        return people

    # ------------------------------------------------------------------ terminaldagi odamlar (2026-12-03)

    def people_page(self, position: int = 0, limit: int = PEOPLE_PAGE, search: str = "", *,
                    search_id: str = "") -> dict:
        """Terminaldagi odamlar — bir sahifa (`UserInfo/Search`), ism / raqam bo'yicha qidiruv bilan.

        Haqiqiy qurilma (2026-12-03): har yozuvda `faceURL` (yuz rasmi — `/LOCALS/pic/enrlFace/…`, ~20 KB),
        `numOfFace` / `numOfFP` / `numOfCard`, `Valid`; `fuzzySearch` ism bo'yicha ishlaydi. Yozuvda
        `password` maydoni ham bor — u HECH QACHON olinmaydi (`_person_row` faqat kerakli maydonlarni oladi).
        """
        cond: dict[str, Any] = {"searchID": search_id or f"pp{int(time.time() * 1000) % 10_000_000}",
                                "searchResultPosition": max(0, int(position)),
                                "maxResults": max(1, min(int(limit), PEOPLE_PAGE))}
        text = str(search or "").strip()[:32]
        if text:
            cond["fuzzySearch"] = text
        data = self._json(self._check(self._request("POST", self.ep.user_search, json={"UserInfoSearchCond": cond})))
        raw = _dig(data, "UserInfoSearch") or {}
        people = [_person_row(i) for i in (raw.get("UserInfo") or []) if isinstance(i, dict)]
        total = _int_or(raw.get("totalMatches"), len(people))
        more = str(raw.get("responseStatusStrg") or "").upper() == "MORE"
        return {"people": people, "total": total, "position": int(position), "more": more}

    def roster(self, *, cap: int = ROSTER_MAX) -> list[dict]:
        """Terminaldagi HAMMA odam (sahifalab) — sayt o'z ro'yxati bilan solishtirishi uchun."""
        out: list[dict] = []
        search_id = f"ro{int(time.time() * 1000) % 10_000_000}"
        while len(out) < cap:
            page = self.people_page(len(out), PEOPLE_PAGE, search_id=search_id)
            if not page["people"]:
                break
            out.extend(page["people"])
            if not page["more"]:
                break
        return out[:cap]

    def face(self, employee_no: str) -> bytes | None:
        """Bitta odamning terminaldagi yuz rasmi (yo'q bo'lsa — `None`). Surat yo'lida (eshik kutmaydi)."""
        body = {"UserInfoSearchCond": {"searchID": "face", "searchResultPosition": 0, "maxResults": 1,
                                       "EmployeeNoList": [{"employeeNo": str(employee_no)}]}}
        data = self._json(self._check(self._picture_request("POST", self.ep.user_search, json=body)))
        items = (_dig(data, "UserInfoSearch") or {}).get("UserInfo") or []
        row = next((_person_row(i) for i in items if isinstance(i, dict)
                    and str(i.get("employeeNo") or "") == str(employee_no)), None)
        if row is None or not row["face"]:
            return None
        try:
            return self.picture(row["face"])
        except TerminalError as e:
            if e.status == 404 or e.code == "PICTURE_INVALID":
                return None
            raise

    def upsert_person(self, employee_no: str, name: str, *, begin: datetime | None = None,
                      end: datetime | None = None, door: int = 1) -> None:
        """Odam qo'shadi yoki o'zgartiradi (mavjud bo'lsa `Modify`).

        `Valid.beginTime/endTime` — terminalning o'zida amal qiladigan muddat. Aynan shu muddat
        ko'prik o'chiq bo'lganda ham muddati o'tgan odamni o'tkazmaydi (B13).
        """
        body = {"UserInfo": {
            "employeeNo": str(employee_no),
            "name": name[:32] or employee_no,
            "userType": "normal",
            "Valid": {
                "enable": True,
                "beginTime": _fmt(begin) or "2020-01-01T00:00:00",
                "endTime": _fmt(end) or "2037-12-31T23:59:59",
                "timeType": "local",
            },
            "doorRight": str(door),
            "RightPlan": [{"doorNo": door, "planTemplateNo": "1"}],
        }}
        existing = self._find(employee_no)
        if existing is None:
            self._check(self._request("POST", self.ep.user_record, json=body))
        else:
            self._check(self._request("PUT", self.ep.user_modify, json=body))

    def delete_person(self, employee_no: str) -> None:
        body = {"UserInfoDelCond": {"EmployeeNoList": [{"employeeNo": str(employee_no)}]}}
        self._check(self._request("PUT", self.ep.user_delete, json=body))

    def close_person(self, employee_no: str, name: str = "") -> None:
        """Vaqtincha yopish (CLOSE): muddatni o'tgan sana qilib qo'yadi (Q4).

        `Valid.enable = false` **ishlatilmaydi** — bu odatda «muddat cheklanmagan» degani.
        Odam terminalda umuman yo'q bo'lsa — yopadigan narsa yo'q (xato emas).
        """
        if self._find(employee_no) is None:
            return
        body = {"UserInfo": {
            "employeeNo": str(employee_no),
            "name": (name or employee_no)[:32],
            "userType": "normal",
            "Valid": {"enable": True, "beginTime": "2020-01-01T00:00:00",
                      "endTime": "2020-01-02T00:00:00", "timeType": "local"},
        }}
        self._check(self._request("PUT", self.ep.user_modify, json=body))

    def _find(self, employee_no: str) -> Person | None:
        people = self.list_people(limit=10, search=employee_no)
        return next((p for p in people if p.employee_no == employee_no), None)

    # ------------------------------------------------------------------ yuz rasmi

    def set_face(self, employee_no: str, jpeg: bytes, *, face_lib: str = "1") -> None:
        """Yuz rasmini yuklaydi — multipart: JSON + JPEG (`FaceDataRecord`)."""
        meta = {"faceLibType": "blackFD", "FDID": face_lib, "FPID": str(employee_no)}
        files = {
            "FaceDataRecord": (None, json.dumps(meta), "application/json"),
            "img": (f"{employee_no}.jpg", jpeg, "image/jpeg"),
        }
        resp = self._request("POST", self.ep.face_record, files=files, timeout=CAPTURE_TIMEOUT)
        try:
            self._check(resp)
        except TerminalError as e:
            # rasm sifati bilan bog'liq rad javoblari — tushunarli kod (K19)
            if e.status in (400, 422) or "face" in (e.raw or "").lower():
                raise TerminalError(f"terminal rasmni qabul qilmadi: {e.message}", "PHOTO_REJECTED",
                                    status=e.status, raw=e.raw) from e
            raise

    def delete_face(self, employee_no: str) -> None:
        body = {"FPID": str(employee_no), "faceLibType": "blackFD"}
        try:
            self._check(self._request("PUT", self.ep.face_delete, json=body))
        except TerminalError as e:
            if e.status == 404:          # rasm yo'q — buxato emas
                return
            raise

    def capture_face(self) -> bytes:
        """Terminal kamerasidan a'zo surati (`CaptureFaceData`) — JPEG.

        Haqiqiy DS-K1T343EFWX V4.48.0 (2026-12-03): so'rov tanasi **XML** bo'lishi shart — bo'sh POST
        `badXmlFormat` bilan rad etilardi (saytdagi «Terminalda suratga olish» shu sabab hech ishlamagan).
        Terminal odam kamera oldiga kelguncha javobni ushlab turadi (~15 s; yuz ko'rinmasa `captureTimeout`),
        keyin
        `<faceDataUrl>…/LOCALS/pic/web_face_enrollpic.jpg…</faceDataUrl><captureProgress>100</captureProgress>`
        qaytaradi; rasm shu manzildan olinadi. Boshqa proshivkalar rasmni darhol (`image/*`) yoki JSON ichida
        beradi, yoki jarayon tugamay qaytadi — unda `…/Progress` kuzatiladi.

        Suratga olish SURAT yo'lida (alohida ulanish): odam kamera oldiga kelguncha eshik ochish kutmaydi.
        """
        xml = ('<CaptureFaceDataCond version="2.0" xmlns="http://www.isapi.org/ver20/XMLSchema">'
               '<captureInfrared>false</captureInfrared><dataType>url</dataType></CaptureFaceDataCond>')
        deadline = time.monotonic() + CAPTURE_WAIT
        try:
            resp = self._picture_request("POST", self.ep.capture, content=xml.encode(),
                                         headers={"Content-Type": "application/xml", "Accept": "*/*"},
                                         timeout=CAPTURE_WAIT)
        except TerminalError as e:
            if "muddat" in e.message:
                raise TerminalError("terminal yuzni topmadi — a'zo kamera qarshisida turib qayta urinsin",
                                    "CAPTURE_TIMEOUT") from e
            raise
        if resp.status_code in (400, 403):
            if "capturetimeout" in (resp.text or "").lower():
                # haqiqiy qurilma: ~15 s ichida yuz ko'rinmasa `captureTimeout` (Device Error)
                raise TerminalError("terminal 15 soniya ichida yuzni ko'rmadi — a'zo kamera qarshisida, "
                                    "yuzi ochiq turib qayta urinsin", "CAPTURE_TIMEOUT",
                                    status=resp.status_code, raw=resp.text)
            raise TerminalError(f"terminal suratga olishni rad etdi: {_error_text(resp)}", "CAPTURE_FAILED",
                                status=resp.status_code, raw=resp.text)
        self._check(resp)
        ctype = resp.headers.get("content-type", "").lower()
        if ctype.startswith("image/"):
            return _jpeg_or_fail(resp.content)
        found = _capture_state(resp.text)
        while not found["url"] and found["progress"] < 100 and time.monotonic() < deadline:
            time.sleep(CAPTURE_POLL)                  # boshqa proshivka: jarayon tugamay qaytgan
            found = _capture_state(self._check(self._picture_request(
                "GET", self.ep.capture_progress, timeout=DEFAULT_TIMEOUT)).text)
        if found["image"]:
            return _jpeg_or_fail(found["image"])
        if not found["url"]:
            raise TerminalError("terminal yuzni topmadi — a'zo kamera qarshisida turib qayta urinsin",
                                "CAPTURE_TIMEOUT" if found["progress"] < 100 else "CAPTURE_FAILED", raw=resp.text)
        return _jpeg_or_fail(self.picture(found["url"]))

    # ------------------------------------------------------------------ hodisalar

    def _build_stream_client(self) -> httpx.Client:
        """Hodisa oqimi uchun alohida klient (o'z Digest holati va ulanishi bilan)."""
        return self._build_client()

    def interrupt_stream(self) -> None:
        """Ochiq hodisa oqimini DARHOL uzadi (boshqa ipdan chaqiriladi).

        Klientni yopish o'qiyotgan ipni uyg'otmaydi — u keyingi yurak urishigacha (~25 s) kutib qolardi,
        shu payt yangi oqim ochilib terminalda ikki obunachi bo'lardi. `shutdown` o'qishni darhol tugatadi.
        """
        sock, self._stream_socket = self._stream_socket, None
        if sock is not None:
            try:
                import socket as _socket

                sock.shutdown(_socket.SHUT_RDWR)
            except OSError:
                pass

    def _drop_stream_client(self) -> None:
        client, self._stream_client = self._stream_client, None
        if client is not None:
            try:
                client.close()
            except Exception:  # noqa: BLE001
                pass

    def stream_events(self):
        """`alertStream` — uzoq ochiq ulanish (K27). Har hodisa dict bo'lib `yield` qilinadi.

        Haqiqiy DS-K1T343EFWX (2026-12-03) oqimi — `multipart/mixed; boundary=MIME_boundary`:
        har qism JSON (`AccessControllerEvent`), yuz o'tganda ketidan JPEG qism(lar), har ~25 soniyada
        «yurak urishi» (`eventType: videoloss`). Eski proshivkalar — XML `<EventNotificationAlert>`.
        Ikkalasi ham shu yerda o'qiladi (`StreamParser`).

        Oqim tugasa / uzilsa generator tugaydi yoki `TerminalError` beradi — chaqiruvchi qayta ulanadi
        (K27: 1 → 30 soniya oraliq). 90 soniya hech narsa kelmasa ulanish o'lgan deb hisoblanadi.
        Ilgari bu yerda `__enter__` ikki marta chaqirilib (`AttributeError: args`) oqim HECH QACHON
        ishlamagan, bo'lganda ham faqat XML o'qilardi.
        """
        if self._closed:
            return
        if self._stream_client is None:
            self._stream_client = self._build_stream_client()
        client = self._stream_client
        try:
            with client.stream("GET", self.ep.alert_stream, timeout=STREAM_TIMEOUT,
                               headers={"Accept": "*/*"}) as resp:
                if resp.status_code == 401:
                    raise TerminalError("terminal login yoki parolni rad etdi (sozlamada tekshiring)",
                                        "AUTH_FAILED", status=401)
                if resp.status_code >= 400:
                    resp.read()
                    raise TerminalError(_error_text(resp), _error_code(resp), status=resp.status_code)
                self._stream_socket = _socket_of(resp)
                if self._closed:
                    return
                parser = StreamParser(resp.headers.get("content-type", ""))
                for chunk in resp.iter_bytes():
                    for event in parser.feed(chunk):
                        yield event
                    if self._closed:
                        return
        except httpx.TimeoutException as e:
            self._drop_stream_client()
            raise TerminalError("hodisa oqimi jim qoldi — qayta ulanamiz", "TERMINAL_OFFLINE") from e
        except httpx.HTTPError as e:
            # uzilgan ulanish klientda qolmasin — keyingi ulanish toza klient bilan
            self._drop_stream_client()
            if self._closed:
                return                      # ataylab uzildi (drayver yopildi) — xato emas
            raise self._offline(e) from e
        finally:
            self._stream_socket = None

    def events_since(self, after_serial: str | None, limit: int = 100) -> list[dict]:
        """Terminal tarixidan hodisalar (`AcsEvent`) — ko'prik o'chiq bo'lgan vaqt uchun (K30) va panel tarixi.

        Haqiqiy qurilmada (2026-12-03, 717 yozuv): standart tartib — ENG ESKISIDAN, ko'pi bilan 30 tadan.
        Ilgari birinchi sahifa olinib, kursordan keyingilar shundan tanlanardi — natijada doim eng eski
        yozuvlar keldi, yangi o'tishlar (ko'prik o'chiq paytdagi) yo'qolardi. Endi `timeReverseOrder`
        bilan ENG YANGISIDAN sahifalab o'qiymiz va kursorga (yoki `limit` ga) yetganda to'xtaymiz.

        Qaytadi: o'sish tartibida (eskisi birinchi) — kursor shu tartibda oldinga suriladi.
        """
        limit = max(1, int(limit))
        try:
            floor = int(after_serial) if after_serial not in (None, "") else None
        except (TypeError, ValueError):
            floor = None
        out: list[dict] = []
        seen: set[str] = set()
        position = 0
        search_id = f"mx{int(time.time() * 1000) % 10_000_000}"
        while len(out) < limit:
            body: dict[str, Any] = {"AcsEventCond": {
                "searchID": search_id, "searchResultPosition": position,
                "maxResults": min(ACS_PAGE, limit - len(out)) if floor is None else ACS_PAGE,
                "major": 0, "minor": 0, "timeReverseOrder": True,
            }}
            data = self._json(self._check(self._request("POST", self.ep.acs_event, json=body)))
            raw = _dig(data, "AcsEvent") or {}
            items = [i for i in (raw.get("InfoList") or []) if isinstance(i, dict)]
            if not items:
                break
            reached = False
            for item in items:
                event = _normal_event(item)
                serial = event["serialNo"]
                if floor is not None and _serial_int(serial) <= floor:
                    reached = True          # eng yangisidan ketyapmiz — bundan keyingilari eskiroq
                    break
                if serial and serial in seen:
                    continue
                seen.add(serial)
                out.append(event)
                if len(out) >= limit:
                    break
            position += len(items)
            status = str(raw.get("responseStatusStrg") or "").upper()
            if reached or status != "MORE":
                break
        out.reverse()
        return out

    # ------------------------------------------------------------------ hodisa surati (2026-12-03)

    def picture(self, path: str) -> bytes:
        """Terminal saqlagan hodisa surati. `path` — hodisadagi `pictureURL` (yoki uning yo'li).

        Haqiqiy qurilma: `http://<ip>/LOCALS/pic/acsLinkCap/202612_00/03_085030_30076_0.jpeg@WEB…` —
        Digest bilan oddiy GET, javob `image/jpeg`. So'rov HAR DOIM shu terminalga ketadi (manzildagi xost
        e'tiborsiz) va javob surat bo'lmasa rad etiladi — panel orqali boshqa ma'lumot o'qib bo'lmaydi.
        """
        clean = picture_path(path)
        if not clean:
            raise TerminalError("surat manzili noto'g'ri", "PICTURE_INVALID")
        resp = self._check(self._picture_request("GET", clean, timeout=DEFAULT_TIMEOUT,
                                                 headers={"Accept": "image/jpeg,image/*"}))
        ctype = resp.headers.get("content-type", "").lower()
        data = resp.content
        if not ctype.startswith("image/") or not data or len(data) > PICTURE_MAX:
            raise TerminalError("terminal surat qaytarmadi", "PICTURE_INVALID")
        return data

    def event_picture(self, serial_no: str) -> bytes | None:
        """Hodisa raqami bo'yicha surat: `AcsEvent` (`beginSerialNo = endSerialNo`) → `pictureURL` → surat.

        Jonli oqim hodisasida surat manzili yo'q (faqat JPEG qism) — shuning uchun raqam bo'yicha topiladi
        (haqiqiy qurilmada tekshirilgan). Surat yo'q yoki terminal uni allaqachon o'chirgan — `None`.
        """
        try:
            number = int(str(serial_no))
        except (TypeError, ValueError):
            return None
        body = {"AcsEventCond": {"searchID": f"ph{number}", "searchResultPosition": 0, "maxResults": 5,
                                 "major": 0, "minor": 0, "beginSerialNo": number, "endSerialNo": number}}
        data = self._json(self._check(self._picture_request("POST", self.ep.acs_event, json=body)))
        items = (_dig(data, "AcsEvent") or {}).get("InfoList") or []
        url = next((str(i.get("pictureURL") or "") for i in items
                    if isinstance(i, dict) and _serial_int(i.get("serialNo")) == number), "")
        if not url:
            return None
        try:
            return self.picture(url)
        except TerminalError as e:
            if e.status == 404 or e.code == "PICTURE_INVALID":
                return None                  # terminal eski suratni o'chirgan
            raise

    def set_time(self, when: datetime | None = None) -> None:
        """Terminal soatini kompyuter soatiga tenglash (K20).

        Haqiqiy qurilma (2026-12-03): `GET System/time` → `<localTime>2026-12-03T12:14:24+05:00</localTime>`,
        `<timeZone>CST-5:00:00</timeZone>`; aynan shu XML qaytarilsa 200. Shuning uchun qurilmaning o'z
        XML'ini olib, faqat `localTime` (mintaqa siljishi bilan) va `timeMode` ni almashtiramiz — vaqt
        mintaqasini o'zimiz yozmaymiz (ilgari `CST-5:00` qat'iy yozilardi — boshqa mintaqada soat siljirdi).
        """
        when = (when or datetime.now()).astimezone()
        stamp = when.isoformat(timespec="seconds")
        current = self._check(self._request("GET", self.ep.time, timeout=DEFAULT_TIMEOUT)).text or ""
        if "<localTime>" in current:
            xml = re.sub(r"<localTime>.*?</localTime>", f"<localTime>{stamp}</localTime>", current, count=1, flags=re.S)
            xml = re.sub(r"<timeMode>.*?</timeMode>", "<timeMode>manual</timeMode>", xml, count=1, flags=re.S)
        else:
            xml = f"<Time><timeMode>manual</timeMode><localTime>{stamp}</localTime></Time>"
        self._check(self._request("PUT", self.ep.time, content=xml.encode(),
                                  headers={"Content-Type": "application/xml"}))

    # ------------------------------------------------------------------ eshik (2026-12-03)

    def open_door(self, *, door: int = 1) -> None:
        """Eshikni masofadan ochadi — qabulxonadan turib.

        ISAPI bu yerda **XML** kutadi (`RemoteControlDoor`), JSON emas: haqiqiy qurilmada
        JSON tana `MessageParametersLack` bilan rad etilgan, XML esa 200 qaytargan.
        `PUT` — yagona ishlaydigan usul (`POST` = 400), shuning uchun u qat'iy yozilgan.
        """
        xml = ('<?xml version="1.0" encoding="UTF-8"?>'
               '<RemoteControlDoor><cmd>open</cmd></RemoteControlDoor>')
        resp = self._request("PUT", self.ep.door_control.format(door=int(door)),
                             content=xml.encode(), headers={"Content-Type": "application/xml"},
                             timeout=DEFAULT_TIMEOUT)
        self._check(resp)

    def device_time(self) -> str:
        """Terminalning hozirgi vaqti (ISO). Panel soatni tekshirish uchun."""
        resp = self._check(self._request("GET", self.ep.time, timeout=DEFAULT_TIMEOUT))
        try:
            root = ET.fromstring(resp.text)
        except ET.ParseError:
            return ""
        for node in root.iter():
            if node.tag.split("}")[-1] == "localTime" and (node.text or "").strip():
                return node.text.strip()
        return ""

    def capabilities(self) -> dict:
        """Qurilma nimalarni qo'llab-quvvatlaydi (`isSupport*` bayroqlari)."""
        resp = self._check(self._request("GET", self.ep.device_capabilities, timeout=DEFAULT_TIMEOUT))
        out: dict[str, bool] = {}
        try:
            root = ET.fromstring(resp.text)
        except ET.ParseError:
            return out
        for node in root.iter():
            tag = node.tag.split("}")[-1]
            if tag.startswith("isSupport") and (node.text or "").strip():
                out[tag] = node.text.strip().lower() == "true"
        return out

    def face_libs(self) -> list[dict]:
        """Yuz kutubxonalari (`blackFD` — odamlar, `infraredFD` — tiriklik)."""
        resp = self._check(self._request("GET", self.ep.face_libs, timeout=DEFAULT_TIMEOUT))
        data = self._json(resp)
        items = _dig(data, "FDLib") or []
        return [{"id": str(i.get("FDID") or ""), "type": str(i.get("faceLibType") or ""),
                 "name": str(i.get("name") or "")} for i in items if isinstance(i, dict)]

    def week_plan(self, plan: int = 1) -> dict:
        """Hafta jadvali: qaysi kun, qaysi soatda kirish mumkin (o'qish)."""
        resp = self._check(self._request("GET", self.ep.week_plan.format(plan=int(plan)),
                                         timeout=DEFAULT_TIMEOUT))
        data = self._json(resp)
        cfg = _dig(data, "UserRightWeekPlanCfg") or {}
        return {"enable": bool(cfg.get("enable")), "plan": int(plan),
                "days": cfg.get("WeekPlanCfg") or []}

    def set_week_plan(self, plan: int, days: list[dict], *, enable: bool = True) -> None:
        """Hafta jadvalini yozadi: `[{week, dayBegin, dayEnd}, …]`."""
        body = {"UserRightWeekPlanCfg": {"enable": bool(enable), "WeekPlanCfg": days}}
        self._check(self._request("PUT", self.ep.week_plan.format(plan=int(plan)), json=body,
                                  timeout=DEFAULT_TIMEOUT))

    def reboot(self) -> None:
        """Terminalni qayta ishga tushirish (`System/reboot`)."""
        self._check(self._request("PUT", self.ep.reboot, timeout=DEFAULT_TIMEOUT))


# --------------------------------------------------------------------------- yordamchilar


def parse_device_info(xml: str) -> DeviceInfo:
    """`deviceInfo` XML'idan model / seriya / proshivka / nom.

    Namespace qurilmaga qarab farq qiladi (`isapi.org` — haqiqiy DS-K1T343, `hikvision.com` — eski
    proshivkalar), shuning uchun teglar **namespace'siz** qidiriladi: `{*}` prefiksi.
    Buni 0-bosqichda haqiqiy qurilmada aniqladik.
    """
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return DeviceInfo()

    def get(tag: str) -> str:
        for node in root.iter():
            if node.tag.split("}")[-1] == tag and (node.text or "").strip():
                return node.text.strip()
        return ""

    return DeviceInfo(model=get("model"), serial=get("serialNumber"),
                      firmware=get("firmwareVersion"), name=get("deviceName"))


def _dig(data: dict, key: str) -> Any:
    """Chuqurroq qidirish: `{ResponseStatus:{...}, UserInfoSearch:{...}}` — kalit ichkarida bo'lishi mumkin."""
    if not isinstance(data, dict):
        return None
    if key in data:
        return data[key]
    for value in data.values():
        if isinstance(value, dict):
            found = _dig(value, key)
            if found is not None:
                return found
    return None


def _fmt(value: datetime | None) -> str:
    """Terminal kutadigan vaqt shakli: `2026-12-02T10:00:00` (mintaqasiz, mahalliy)."""
    return value.strftime("%Y-%m-%dT%H:%M:%S") if value else ""


def _ts(value: Any) -> str | None:
    """Terminal vaqtini ISO ga keltiradi; bo'sh — `None`."""
    text = str(value or "").strip()
    return text or None


def _serial_int(value: Any) -> int:
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return 0


def _error_text(resp: httpx.Response) -> str:
    """Terminal xatosidan qisqa, tushunarli matn."""
    text = ""
    try:
        data = resp.json()
        status = _dig(data, "statusString") or _dig(data, "errorMsg")
        code = _dig(data, "statusCode") or _dig(data, "subStatusCode")
        text = " ".join(str(x) for x in (code, status) if x)
    except (ValueError, json.JSONDecodeError):
        m = re.search(r"<statusString>(.*?)</statusString>", resp.text or "")
        s = re.search(r"<subStatusCode>(.*?)</subStatusCode>", resp.text or "")
        text = " ".join(x for x in (s.group(1) if s else "", m.group(1) if m else "") if x)
    return text.strip() or f"terminal xatosi ({resp.status_code})"


def _error_code(resp: httpx.Response) -> str:
    raw = (resp.text or "").lower()
    if "full" in raw or "exceed" in raw or "capacity" in raw:
        return "TERMINAL_FULL"
    return "UNKNOWN"


class StreamParser:
    """`alertStream` baytlarini hodisalarga ajratadi (bo'laklar istalgan joyda kesilgan bo'lishi mumkin).

    * `multipart/mixed; boundary=X` — qismlar `--X` bilan ajraladi, har qismda sarlavhalar + tana
      (`Content-Length` bo'lsa shuncha bayt, aks holda keyingi chegaragacha). JSON qism — hodisa yoki
      yurak urishi; `image/*` qism BUFERGA OLINMAYDI — o'qilgan zahoti tashlanadi (rasm saytga oqimdan
      ketmaydi, K1: xotira).
    * boshqa (eski proshivka) — XML `<EventNotificationAlert>` bloklari.

    Bufer `bytearray` va chegaralangan: macOS'da o'sib boruvchi `bytes` nusxalari xotirani OS ga
    qaytarmasdi (5 MB axlatda ~100 MB) — K1 chegarasi (60 MB) buzilardi.
    """

    MAX_BUFFER = 1024 * 1024          # bitta JSON/XML qism shundan katta bo'lmaydi (odatda ~1 KB)

    def __init__(self, content_type: str = "") -> None:
        m = re.search(r'boundary="?([^";\s]+)"?', content_type or "", re.I)
        self.boundary = ("--" + m.group(1)).encode() if m else b""
        self.buf = bytearray()
        self._skip = 0                # rasm tanasidan hali tashlanadigan baytlar (`Content-Length` bilan)
        self._drop = False            # uzunligi noma'lum rasm — keyingi chegaragacha tashlanadi
        self._text = ""

    def feed(self, chunk: bytes) -> list[dict]:
        if not chunk:
            return []
        if not self.boundary:
            return self._feed_xml(chunk)
        if self._skip:
            n = min(self._skip, len(chunk))
            self._skip -= n
            chunk = chunk[n:]
            if not chunk:
                return []
        self.buf += chunk
        out: list[dict] = []
        while self._step(out):
            pass
        return out

    def _keep_tail(self) -> None:
        """Chegara hali kelmagan: faqat oxiri qoladi (u chegaraning boshi bo'lishi mumkin)."""
        keep = len(self.boundary)
        if len(self.buf) > keep:
            del self.buf[:-keep]

    def _step(self, out: list[dict]) -> bool:
        """Buferdan bitta qismni ajratadi. `False` — ko'proq bayt kerak."""
        buf, boundary = self.buf, self.boundary
        if self._drop:
            idx = buf.find(boundary)
            if idx < 0:
                self._keep_tail()
                return False
            del buf[:idx]
            self._drop = False
        start = buf.find(boundary)
        if start < 0:
            self._keep_tail()
            return False
        if start:
            del buf[:start]
        head_start = len(boundary)
        head_end, sep = buf.find(b"\r\n\r\n", head_start), 4
        if head_end < 0:
            head_end, sep = buf.find(b"\n\n", head_start), 2
        if head_end < 0:
            if len(buf) > 64 * 1024:     # sarlavha bunchalik uzun bo'lmaydi — buzuq oqim
                buf.clear()
            return False
        headers = _part_headers(bytes(buf[head_start:head_end]))
        body_start = head_end + sep
        ctype = headers.get("content-type", "").lower()
        length = headers.get("content-length", "")
        size = int(length) if length.isdigit() else -1
        if ctype.startswith("image/") or size > self.MAX_BUFFER:
            # rasm (yoki aql bovar qilmas kattalik) — tana o'qilmaydi
            if size >= 0:
                available = len(buf) - body_start
                if available >= size:
                    del buf[:body_start + size]
                    return True
                self._skip = size - available
                buf.clear()
                return False
            del buf[:body_start]
            self._drop = True
            return True
        if size >= 0:
            if len(buf) < body_start + size:
                return False
            body = bytes(buf[body_start:body_start + size])
            del buf[:body_start + size]
        else:
            end = buf.find(boundary, body_start)
            if end < 0:
                if len(buf) > self.MAX_BUFFER:
                    buf.clear()
                return False
            body = bytes(buf[body_start:end])
            del buf[:end]
        event = _part_event(ctype, body)
        if event is not None:
            out.append(event)
        return True

    def _feed_xml(self, chunk: bytes) -> list[dict]:
        self._text += chunk.decode("utf-8", errors="replace")
        out: list[dict] = []
        while True:
            block, self._text = _split_event(self._text)
            if block is None:
                break
            event = _parse_event(block)
            if event is not None:
                out.append(event)
        if len(self._text) > self.MAX_BUFFER:
            self._text = ""
        return out


def _socket_of(resp: httpx.Response):
    """Javob ulanishining soketi (bo'lmasa `None`) — oqimni boshqa ipdan uzish uchun."""
    try:
        stream = resp.extensions.get("network_stream")
        return stream.get_extra_info("socket") if stream is not None else None
    except Exception:  # noqa: BLE001
        return None


def _part_headers(raw: bytes) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in raw.decode("latin-1", errors="replace").splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            out[key.strip().lower()] = value.strip()
    return out


def _part_event(content_type: str, body: bytes) -> dict | None:
    """Bitta qism → hodisa (yoki `None`: rasm, yurak urishi, kirish nazoratiga aloqasi yo'q)."""
    ctype = (content_type or "").lower()
    if ctype.startswith("image/"):
        return None
    text = body.decode("utf-8", errors="replace").strip()
    if not text:
        return None
    if text.startswith("<"):
        return _parse_event(text)
    try:
        data = json.loads(text)
    except (ValueError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    inner = data.get("AccessControllerEvent")
    if not isinstance(inner, dict):
        return None                     # `videoloss` yurak urishi va boshqa hodisalar
    item = dict(inner)
    item.setdefault("dateTime", data.get("dateTime"))
    if not str(item.get("serialNo") or ""):
        return None
    return _normal_event(item)


def _split_event(buf: str) -> tuple[str | None, str]:
    """`alertStream` — hodisalar `<EventNotificationAlert>` bloklarida, ba'zan bo'sh satr bilan ajratilgan.

    Qaytadi: (to'liq blok yoki None, qolgan bufer).
    """
    marker = "</EventNotificationAlert>"
    end = buf.find(marker)
    if end < 0:
        return None, buf
    block = buf[:end + len(marker)]
    start = block.find("<EventNotificationAlert")
    if start > 0:
        block = block[start:]
    return block, buf[end + len(marker):]


def _parse_event(block: str) -> dict | None:
    """XML blok → soddalashtirilgan dict. Muhim maydonlar: `serialNo`, `employeeNoString`, vaqt, turi."""
    try:
        root = ET.fromstring(block)
    except ET.ParseError:
        return None
    event = _normal_event_xml(root)
    return event if event else None


def _normal_event_xml(root) -> dict | None:
    def text(tag: str) -> str:
        for node in root.iter():
            if node.tag.split("}")[-1] == tag and (node.text or "").strip():
                return node.text.strip()
        return ""

    serial_no = text("serialNo")
    if not serial_no:
        return None
    return _normal_event({
        "serialNo": serial_no,
        "employeeNoString": text("employeeNoString") or text("employeeNo"),
        "time": text("dateTime") or text("time"),
        "major": text("majorEventType") or text("major"),
        "minor": text("subEventType") or text("minor"),
        "cardNo": text("cardNo"),
        "name": text("name"),
        "currentVerifyMode": text("currentVerifyMode"),
    })


def picture_path(value: Any) -> str:
    """`pictureURL` → shu terminaldagi yo'l (`/LOCALS/…`). Noto'g'ri — bo'sh satr.

    Xost tashlanadi (so'rov baribir sozlangan terminalga), `..` va boshqa sxemalar rad etiladi.
    """
    from urllib.parse import urlsplit

    text = str(value or "").strip()
    if not text or len(text) > 512 or "\\" in text:
        return ""
    parts = urlsplit(text)
    if parts.scheme not in ("", "http", "https"):
        return ""
    path = parts.path or ""
    if not path.startswith("/") or ".." in path or path.startswith("//"):
        return ""
    return path + (f"?{parts.query}" if parts.query else "")


def _capture_state(text: str) -> dict:
    """`CaptureFaceData` javobi (XML yoki JSON): rasm manzili, jarayon foizi, ichiga qo'yilgan rasm (base64)."""
    import base64

    out: dict[str, Any] = {"url": "", "progress": 0, "image": b""}
    body = text or ""
    if body.lstrip().startswith("<"):
        url = re.search(r"<faceDataUrl>\s*([^<]+?)\s*</faceDataUrl>", body)
        progress = re.search(r"<captureProgress>\s*(\d+)\s*</captureProgress>", body)
        out["url"] = picture_path(url.group(1)) if url else ""
        out["progress"] = int(progress.group(1)) if progress else 0
        return out
    try:
        data = json.loads(body) if body else {}
    except (ValueError, json.JSONDecodeError):
        return out
    out["url"] = picture_path(_dig(data, "faceDataUrl") or "")
    out["progress"] = _int_or(_dig(data, "captureProgress"))
    for key in ("faceImage", "imageData", "picData"):
        value = _dig(data, key)
        if isinstance(value, str) and value:
            try:
                out["image"] = base64.b64decode(value)
                break
            except ValueError:
                continue
    return out


def _jpeg_or_fail(data: bytes) -> bytes:
    """Rasm haqiqatan JPEG / PNG bo'lsin — aks holda saytga buzuq «rasm» ketardi."""
    if data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n":
        return data
    raise TerminalError("terminal rasm qaytarmadi", "CAPTURE_FAILED")


def _person_row(item: dict) -> dict:
    """Terminal yozuvi → panel / sayt uchun qator. Faqat shu maydonlar (parol va boshqalar olinmaydi)."""
    valid = item.get("Valid") if isinstance(item.get("Valid"), dict) else {}
    return {
        "employee_no": str(item.get("employeeNo") or ""),
        "name": str(item.get("name") or "")[:64],
        "begin": _ts(valid.get("beginTime")) or "",
        "end": _ts(valid.get("endTime")) or "",
        "enabled": bool(valid.get("enable", True)),
        "faces": _int_or(item.get("numOfFace")),
        "fingerprints": _int_or(item.get("numOfFP")),
        "cards": _int_or(item.get("numOfCard")),
        "user_type": str(item.get("userType") or "")[:20],
        "face": picture_path(item.get("faceURL")),
    }


def _normal_event(item: dict) -> dict:
    """Terminal hodisasidan bizga kerakli maydonlar (xom JSON saytga to'liq ketmaydi)."""
    return {
        "pictureURL": picture_path(item.get("pictureURL")),
        "serialNo": str(item.get("serialNo") or ""),
        "employeeNoString": str(item.get("employeeNoString") or item.get("employeeNo") or ""),
        "time": str(item.get("time") or item.get("dateTime") or ""),
        "major": _int_or(item.get("major"), item.get("majorEventType")),
        "minor": _int_or(item.get("minor"), item.get("subEventType")),
        "cardNo": str(item.get("cardNo") or ""),
        "name": str(item.get("name") or ""),
        "currentVerifyMode": str(item.get("currentVerifyMode") or ""),
    }


def _int_or(*values: Any) -> int:
    for value in values:
        if value is None or value == "":
            continue
        try:
            return int(value)
        except (TypeError, ValueError):
            continue
    return 0
