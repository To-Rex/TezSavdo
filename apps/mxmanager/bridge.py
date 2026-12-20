"""MXManager bilan masofadan gaplashish — server tomondagi ko'prik (egasining talabi 2026-12-09).

**Nega server orqali:** MXManager o'z API'sini `127.0.0.1:8580` da ko'taradi. Admin panel brauzerda
ochiladi; brauzer to'g'ridan-to'g'ri `127.0.0.1` ga murojaat qilsa — **foydalanuvchining O'Z
kompyuteridagi** dasturga uradi, do'kondagi dasturga emas. Shuning uchun so'rov serverdan ketadi:
server qurilma manziliga (`url`) ulanadi va `X-Api-Key` ni o'zi qo'shadi (kalit brauzerga chiqmaydi).

**Xavfsizlik (yumshatma):**
  * faqat `http` / `https` — `file:`, `ftp:` va boshqalar rad (`url_problem`);
  * `url` da login/parol bo'lmasin; `localhost` / `127.0.0.1` **ruxsat** (dastur server bilan bir
    mashinada bo'lsa — normal holat), lekin **ichki tarmoq manzillari** ham ruxsat: do'kondagi dastur
    shunday ochiladi. Bu ataylab — egasi o'z qurilmalarini qo'shadi, begona emas;
  * javob hajmi `MAX_BYTES` bilan kesiladi (katta PNG oqimi serverni yemasin);
  * vaqt chegarasi `TIMEOUT` — osilib qolgan dastur panelni kutdirmasin;
  * API'ga faqat **ruxsat etilgan yo'llar** (`ALLOWED`): shablonlar, chop etish, mahsulotlar,
    kelganlar, shtrixsiz, tarozi, printer, ishlar. Boshqa yo'l — rad.

**Kalit:** `decrypt_key` bilan ochiladi va faqat shu yerda ishlatiladi — javobda, logda, sahifada
ko'rinmaydi.
"""
from __future__ import annotations

import json
from typing import Any, Optional
from urllib.parse import urlsplit

import httpx

from apps.mxmanager.models import MxManagerDevice, decrypt_key

TIMEOUT = 12.0          # soniya — dastur javob bermasa panel kutmasin
MAX_BYTES = 6 * 1024 * 1024   # 6 MB (preview PNG, PDF)

#: Ruxsat etilgan yo'llar (MXManager `http_api.py` dagi marshrutlar). Ro'yxatda yo'q — rad.
ALLOWED: tuple[str, ...] = (
    "health", "profile", "printer", "printers", "page-printer", "fonts", "variables",
    "templates", "jobs",
    "scale/status", "scale/preview", "scale/sync", "scale/export",
    "inbox", "inbox/sync", "nobarcode", "nobarcode/sync", "nobarcode/print", "nobarcode/remove",
    "products",
    "print", "print/product", "print/products", "print/batch", "print/raw", "print/image",
)

#: Faqat o'qish — GET
READ = frozenset({"health", "profile", "printer", "printers", "page-printer", "fonts", "variables", "templates", "jobs",
                  "scale/status", "scale/preview", "inbox", "nobarcode", "products"})


class BridgeError(Exception):
    """Ko'prik xatosi — sahifaga odam tilida ko'rsatiladi (`message`)."""

    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.message = message
        self.status = status


def url_problem(url: str) -> Optional[str]:
    """Manzil yaroqlimi — xato matni yoki `None`. Faqat http/https, host bor."""
    text = (url or "").strip()
    if not text:
        return "Manzil bo'sh"
    try:
        parts = urlsplit(text)
    except ValueError:
        return "Manzil noto'g'ri"
    if parts.scheme not in ("http", "https"):
        return "Manzil http:// yoki https:// bilan boshlansin"
    if not parts.hostname:
        return "Manzilda server nomi yo'q (masalan http://192.168.1.50:8580)"
    if parts.username or parts.password:
        return "Manzilda login/parol bo'lmasin"
    return None


def _base(device: MxManagerDevice) -> str:
    problem = url_problem(device.url)
    if problem:
        raise BridgeError(f"«{device.name}»: {problem}", 400)
    return device.url.strip().rstrip("/")


def _norm_path(path: str) -> str:
    """`/api/templates/5` → `templates/5`; ruxsat ro'yxati bilan solishtiriladi.

    `..` / `.` bo'laklari RAD ETILADI (`templates/5/../../x` `/api/` dan chiqib ketardi) — bu
    tekshiruvni yumshatma. Bo'sh bo'laklar tashlanadi.
    """
    clean = "/".join(p for p in path.strip().lstrip("/").split("/") if p)
    if clean.startswith("api/"):
        clean = clean[4:]
    return clean


def _has_dotdot(clean: str) -> bool:
    return any(part in (".", "..") for part in clean.split("/"))


def path_allowed(path: str, method: str = "GET") -> bool:
    """Yo'l ruxsat etilganmi — aniq moslik yoki prefiks (`templates/5/preview`).

    GET — `READ` ro'yxati (`templates`, `products`, `inbox`, `scale/preview` …); yozuv — `ALLOWED`.
    Ikki bo'lakli yo'l (`scale/preview`) ham to'g'ri solishtiriladi — avval faqat birinchi bo'lak
    olinardi va `scale/preview` rad etilardi.
    """
    clean = _norm_path(path)
    if _has_dotdot(clean):
        return False
    # Sozlamalar — faqat `/api/settings` (GET o'qish, PUT yozish); ichki yo'llar yo'q.
    if clean == "settings":
        return method.upper() in ("GET", "PUT")
    if clean.startswith("settings/"):
        return False
    allowed = READ if method.upper() == "GET" else ALLOWED
    return any(clean == ok or clean.startswith(ok + "/") for ok in allowed)


async def call(device: MxManagerDevice, method: str, path: str, *,
               body: Optional[dict] = None, params: Optional[dict] = None,
               raw_response: bool = False, content_type: Optional[str] = None) -> Any:
    """Qurilmaga bitta so'rov. Qaytadi: JSON (yoki `raw_response` — baytlar + turi).

    Xato — `BridgeError` (odam tilida): ulanmadi / vaqt tugadi / dastur rad etdi.
    """
    if not device.enabled:
        raise BridgeError(f"«{device.name}» o'chirilgan — panelda yoqing", 409)
    clean = _norm_path(path)
    if not path_allowed(clean, method):
        raise BridgeError(f"Bu amal ruxsat etilmagan: {path}", 400)
    base = _base(device)
    headers = {"Accept": "application/json, image/png, application/pdf, */*"}
    key = decrypt_key(device.api_key_enc)
    if key:
        headers["X-Api-Key"] = key
    if body is not None:
        headers["Content-Type"] = content_type or "application/json"
    url = f"{base}/api/{clean}"
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=False) as client:
            resp = await client.request(
                method.upper(), url, headers=headers, params=params,
                content=json.dumps(body, ensure_ascii=False).encode() if body is not None else None,
            )
    except httpx.ConnectError:
        raise BridgeError(
            f"«{device.name}» bilan bog'lanib bo'lmadi — dastur yoniqmi va manzil to'g'rimi? ({device.url})",
            502)
    except httpx.TimeoutException:
        raise BridgeError(f"«{device.name}» javob bermadi (vaqt tugadi)", 504)
    except httpx.HTTPError as e:
        raise BridgeError(f"«{device.name}»: {type(e).__name__}: {str(e)[:120]}", 502)

    if resp.status_code == 401:
        raise BridgeError(f"«{device.name}»: API kalit noto'g'ri (dasturdagi kalitni tekshiring)", 401)
    if resp.status_code >= 400:
        detail = ""
        try:
            detail = (resp.json() or {}).get("error") or ""
        except Exception:  # noqa: BLE001 — JSON emas
            detail = resp.text[:200]
        raise BridgeError(f"«{device.name}» rad etdi ({resp.status_code}): {detail or 'sabab ko‘rsatilmadi'}",
                          resp.status_code if resp.status_code < 500 else 502)

    content = resp.content
    if len(content) > MAX_BYTES:
        raise BridgeError(f"«{device.name}» juda katta javob qaytardi", 502)
    if raw_response:
        return {"content": content, "media_type": resp.headers.get("Content-Type", "application/octet-stream")}
    if not content:
        return {}
    try:
        return json.loads(content)
    except ValueError:
        return {"raw": content.decode("utf-8", "replace")[:4000]}


async def health(device: MxManagerDevice) -> dict:
    """Qurilma tirikmi — panel ro'yxatida «tirik / javob bermayapti»."""
    try:
        data = await call(device, "GET", "health")
        return {"ok": True, "data": data, "error": ""}
    except BridgeError as e:
        return {"ok": False, "data": None, "error": e.message}
