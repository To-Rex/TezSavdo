"""Xabarchi REST API mijozi (https://xabarchiapp.uz/docs).

`X-API-Key: xab_live_…` sarlavhasi; JSON, camelCase. Kalit panelning «API» bo'limida yaratiladi, `sms.send`
(yuborish) va `sms.read` (ro'yxat) ruxsatlari bo'ladi. SMS'lar foydalanuvchining Xabarchi'ga ulangan qurilmasi
(SIM) orqali ketadi — shuning uchun `failReason: no_sim / no_balance` bo'lishi mumkin.

Xato tanasi `{code, message}`: auth_error · forbidden · quota_exceeded (oylik limit) · invalid_phone ·
rate_limited (daqiqada 30 so'rov). Testlarda `transport` (httpx.MockTransport) qo'yiladi.
"""
from __future__ import annotations

import os
from typing import Any, Optional

import httpx

# Hujjatdagi bazaviy manzil; `.env` dagi XABARCHI_API_URL ustun, admin paneldan shlyuz bo'yicha ham o'zgartiriladi
DEFAULT_BASE_URL = os.getenv(
    "XABARCHI_API_URL",
    "https://manager-xabarchi-backend-bula2s-f6aaa1-13-140-185-49.sslip.io/api/v1",
).rstrip("/")
KEY_PREFIX = "xab_live_"
TIMEOUT = 20.0
transport: Optional[httpx.AsyncBaseTransport] = None   # testlar uchun


class XabarchiError(Exception):
    """Xabarchi xatosi — `code` barqaror (auth_error, quota_exceeded …), `message` odam uchun."""

    def __init__(self, code: str, message: str, status: int = 0):
        super().__init__(f"{code}: {message}")
        self.code, self.message, self.status = code, message, status


UZ = {
    "auth_error": "API kalit noto'g'ri, yo'q yoki bekor qilingan",
    "forbidden": "Kalitda bu amal uchun ruxsat yo'q (sms.send / sms.read)",
    "quota_exceeded": "Xabarchi oylik SMS limiti tugagan",
    "invalid_phone": "Telefon raqam formati noto'g'ri",
    "rate_limited": "Daqiqada 30 tadan ortiq so'rov — biroz kutib qayta yuboring",
    "network": "Xabarchi serveriga ulanib bo'lmadi",
}


def explain(err: XabarchiError) -> str:
    return UZ.get(err.code, err.message or err.code)


def mask_key(key: str) -> str:
    """Ko'rsatish uchun: `xab_live_7Kd2…9xRf`."""
    key = (key or "").strip()
    if len(key) <= 14:
        return key[:4] + "…" if key else ""
    return f"{key[:12]}…{key[-4:]}"


def normalize_base(url: Optional[str]) -> str:
    return (url or "").strip().rstrip("/") or DEFAULT_BASE_URL


class XabarchiClient:
    def __init__(self, api_key: str, base_url: Optional[str] = None):
        self.api_key = (api_key or "").strip()
        self.base_url = normalize_base(base_url)

    async def _request(self, method: str, path: str, **kw) -> Any:
        headers = {"X-API-Key": self.api_key, "Accept": "application/json"}
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT, transport=transport) as client:
                resp = await client.request(method, f"{self.base_url}{path}", headers=headers, **kw)
        except httpx.HTTPError as e:
            raise XabarchiError("network", str(e)[:200]) from e
        if resp.status_code >= 400:
            code, message = f"http_{resp.status_code}", resp.text[:300]
            try:
                body = resp.json()
                code = str(body.get("code") or body.get("error") or code)
                message = str(body.get("message") or message)
            except Exception:  # noqa: BLE001 — JSON bo'lmasa HTTP matni qoladi
                pass
            if resp.status_code in (401,) and code.startswith("http_"):
                code = "auth_error"
            if resp.status_code == 403 and code.startswith("http_"):
                code = "forbidden"
            raise XabarchiError(code, message, resp.status_code)
        if not resp.content:
            return None
        try:
            return resp.json()
        except ValueError:
            return None

    async def send(self, to: list[str], text: str, *, priority: str = "transactional",
                   device_id: Optional[str] = None, scheduled_at: Optional[str] = None) -> list[dict]:
        """`POST /public/messages` — 201 va yaratilgan xabarlar massivi (har raqamga bitta)."""
        body: dict[str, Any] = {"to": list(to), "text": text, "priority": priority}
        if device_id:
            body["deviceId"] = device_id
        if scheduled_at:
            body["scheduledAt"] = scheduled_at
        data = await self._request("POST", "/public/messages", json=body)
        if isinstance(data, dict):
            data = data.get("items") or data.get("messages") or [data]
        return [m for m in (data or []) if isinstance(m, dict)]

    async def messages(self, *, status: Optional[str] = None, search: Optional[str] = None,
                       page: int = 1, page_size: int = 20) -> dict:
        """`GET /public/messages` — `items`, `total`, `countsByStatus` (kalitga sms.read kerak)."""
        params: dict[str, Any] = {"page": page, "pageSize": max(1, min(100, page_size))}
        if status:
            params["status"] = status
        if search:
            params["search"] = search
        return await self._request("GET", "/public/messages", params=params) or {}

    async def check(self) -> dict:
        """Kalit ishlayaptimi: `ok` (kalit haqiqiy), `read_scope` (ro'yxat o'qiladi), `counts` (holatlar bo'yicha),
        `error` (o'zbekcha). `forbidden` — kalit haqiqiy, lekin faqat yuborish ruxsati bor."""
        try:
            data = await self.messages(page_size=1)
            return {"ok": True, "read_scope": True, "counts": data.get("countsByStatus") or {}, "total": data.get("total"), "error": None}
        except XabarchiError as e:
            if e.code == "forbidden":
                return {"ok": True, "read_scope": False, "counts": {}, "total": None, "error": None}
            return {"ok": False, "read_scope": False, "counts": {}, "total": None, "error": explain(e), "code": e.code}


def api_for(api_key: str, base_url: Optional[str] = None) -> XabarchiClient:
    """Fabrika — testlar soxta mijoz bilan almashtiradi."""
    return XabarchiClient(api_key, base_url)
