"""1C bilan FAQAT O'QISH aloqasi (Tashqi savdo paneli).

`apps.bridge` kabi kompaniya `base_url` + `onec_login/password` bilan Basic auth
qiladi, lekin bu yerda faqat panelga kerakli, aniq ro'yxatdagi yo'llar ochiladi
(`ALLOWED`). Boshqa yo'l, `..`, sxemasi noto'g'ri manzil — rad. GET javoblari
Redis'da qisqa muddat keshlanadi; 1C o'chsa panel lokal ma'lumot bilan ishlaydi.
"""
from __future__ import annotations

import base64
import hashlib
from typing import Any, Optional

from httpx import AsyncClient

from apps.company.models import Company
from config.redis import cache_get, cache_set

TIMEOUT = 25.0
CACHE_TTL = 60

# Ruxsat etilgan 1C yo'llari (Distr frontendi ishlatadigan manager API'lari).
ALLOWED: tuple[str, ...] = (
    "/hs/manager/api/get_sales_by_category",
    "/hs/manager/api/get_report_by_client",
    "/hs/manager/api/GetlistordersAll",
    "/hs/manager/api/GetlistPaymentsAll",
    "/hs/manager/api/GetlistRejectedAll",
    "/hs/manager/api/GetlistPhotoAll",
    "/hs/manager/api/Getmarksbygroup",
    "/hs/manager/api/GetInvoicemarksbygroup",
    "/hs/manager/api/akt_sverka",
    "/hs/manager/api/GetListQueryActivation",
    "/hs/manager/api/ActivationDevice",
    "/hs/manager/api/get_location_all",
    "/hs/manager/api/get_client_info",
    "/hs/manager/api/get_visit_data_by_client",
    "/hs/manager/api/GetClientsbyGroup",
    "/hs/manager/api/Getproductsbygroup",
    "/hs/manager/api/get_employees",
)


class OneCError(Exception):
    """1C sozlanmagan, javob bermadi yoki yo'l ruxsat etilmagan."""


def _auth(login: str, password: str) -> str:
    return "Basic " + base64.b64encode(f"{login}:{password}".encode()).decode()


def _base(company: Company | None) -> str:
    url = (getattr(company, "base_url", "") or "").strip().rstrip("/")
    if not url.startswith(("http://", "https://")):
        raise OneCError("1C manzili sozlanmagan (kompaniya formasida `base_url`)")
    if "://" in url and "@" in url.split("://", 1)[1].split("/", 1)[0]:
        raise OneCError("1C manzilida login/parol bo'lmasin")
    return url


def _check_path(path: str) -> str:
    path = "/" + (path or "").lstrip("/")
    if ".." in path or "\\" in path:
        raise OneCError("Yo'l noto'g'ri")
    if path not in ALLOWED:
        raise OneCError("Bu 1C yo'li panel uchun ochilmagan")
    return path


def _creds(company: Company | None) -> tuple[str, str]:
    login = (getattr(company, "onec_login", "") or "").strip()
    password = (getattr(company, "onec_password", "") or "").strip()
    if not login or not password:
        raise OneCError("1C login/parol sozlanmagan (kompaniya formasida)")
    return login, password


def _request_url(company: Company | None, path: str, params: dict | None = None) -> tuple[str, str]:
    """(to'liq URL, kesh kaliti) — `_get` va keshni tozalash uchun bitta qoida."""
    base = _base(company)
    path = _check_path(path)
    from urllib.parse import urlencode

    query = urlencode({k: v for k, v in (params or {}).items() if v not in (None, "")})
    url = base + path + (("?" + query) if query else "")
    return url, "trade:1c:" + hashlib.sha1(url.encode()).hexdigest()


async def _get(company: Company | None, path: str, params: dict | None, ttl: int) -> Any:
    url, key = _request_url(company, path, params)
    login, password = _creds(company)
    cached = await cache_get(key)
    if cached is not None:
        return cached.get("data")
    try:
        async with AsyncClient(timeout=TIMEOUT) as client:
            resp = await client.get(url, headers={"Authorization": _auth(login, password),
                                                  "Accept": "application/json"})
    except Exception as exc:  # noqa: BLE001 — tarmoq
        raise OneCError(f"1C bilan aloqa yo'q: {type(exc).__name__}") from exc
    if resp.status_code == 401:
        raise OneCError("1C login/parolni rad etdi (401)")
    if resp.status_code != 200:
        raise OneCError(f"1C javobi: HTTP {resp.status_code}")
    try:
        data = resp.json()
    except Exception as exc:  # noqa: BLE001
        raise OneCError("1C JSON qaytarmadi") from exc
    await cache_set(key, {"data": data}, ttl)
    return data


def _rows(data: Any, *keys: str) -> list:
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in (*keys, "results", "data", "orders", "items", "photo_reports", "rejects"):
            value = data.get(key)
            if isinstance(value, list):
                return value
    return []


async def customer_locations(company: Company | None) -> list[dict]:
    data = await _get(company, "/hs/manager/api/get_location_all", None, 120)
    out = []
    for row in _rows(data):
        if not isinstance(row, dict):
            continue
        try:
            lat = float(row.get("latitude"))
            lng = float(row.get("longitude"))
        except (TypeError, ValueError):
            continue
        if not (-90 <= lat <= 90 and -180 <= lng <= 180):
            continue
        out.append({"id": row.get("id"), "name": row.get("name") or "Mijoz",
                    "lat": lat, "lng": lng, "agent": row.get("agent") or "",
                    "comment": row.get("comment") or "", "visit": row.get("visit") or 0})
    return out


async def orders(company: Company | None, date_begin: str, date_end: str) -> list[dict]:
    data = await _get(company, "/hs/manager/api/GetlistordersAll",
                      {"date_begin": date_begin, "date_end": date_end}, 45)
    return [r for r in _rows(data) if isinstance(r, dict)]


async def sales_summary(company: Company | None, branch_id: int, date_begin: str,
                        date_end: str) -> Any:
    """Sotuv xulosasi (1C `get_sales_by_category`): `{total_qty, total_summa, agents[], sales[]}`."""
    return await _get(company, "/hs/manager/api/get_sales_by_category",
                      {"branch_id": branch_id, "date_begin": date_begin, "date_end": date_end}, 60)


async def sales_by_category(company: Company | None, branch_id: int, date_begin: str,
                            date_end: str) -> list[dict]:
    """Kategoriya qatorlari (panel «Sotuvlar» 1C kesimi) — javob ro'yxat yoki xulosa obyekti bo'lishi mumkin."""
    data = await sales_summary(company, branch_id, date_begin, date_end)
    if isinstance(data, dict) and isinstance(data.get("sales"), list):
        return [r for r in data["sales"] if isinstance(r, dict)]
    rows = _rows(data)
    if not rows and isinstance(data, dict):
        rows = list(data.values()) if all(isinstance(v, dict) for v in data.values()) else []
    return [r for r in rows if isinstance(r, dict)]


async def client_info(company: Company | None, client_id: int) -> Optional[dict]:
    data = await _get(company, "/hs/manager/api/get_client_info", {"client_id": client_id}, 120)
    return data if isinstance(data, dict) else None


async def visit_data(company: Company | None, client_id: int) -> Optional[dict]:
    data = await _get(company, "/hs/manager/api/get_visit_data_by_client", {"client_id": client_id}, 90)
    return data if isinstance(data, dict) else None


async def client_bundle(company: Company | None, client_id: int) -> dict:
    info = visits = None
    errors = []
    try:
        info = await client_info(company, client_id)
    except OneCError as exc:
        errors.append(str(exc))
    try:
        visits = await visit_data(company, client_id)
    except OneCError as exc:
        errors.append(str(exc))
    return {"info": info, "visits": visits, "error": "; ".join(dict.fromkeys(errors))}


async def client_image(company: Company | None, path: str) -> tuple[bytes, str]:
    """1C mijoz rasmi — faqat shu kompaniyaning 1C hostidagi yo'l. Boshqa host/sxema — rad."""
    from urllib.parse import urlsplit

    path = (path or "").strip()
    if not path.startswith("/") or ".." in path or "\\" in path or "://" in path:
        raise OneCError("Rasm yo'li noto'g'ri")
    base = _base(company)
    login, password = _creds(company)
    url = base + path
    if urlsplit(url).netloc != urlsplit(base).netloc:
        raise OneCError("Rasm boshqa hostda")
    try:
        async with AsyncClient(timeout=TIMEOUT) as client:
            resp = await client.get(url, headers={"Authorization": _auth(login, password)})
    except Exception as exc:  # noqa: BLE001
        raise OneCError(f"1C rasmi bilan aloqa yo'q: {type(exc).__name__}") from exc
    if resp.status_code != 200:
        raise OneCError(f"1C rasm javobi: HTTP {resp.status_code}")
    ctype = resp.headers.get("content-type", "image/jpeg").split(";")[0].strip()
    if not ctype.startswith("image/"):
        raise OneCError("1C rasm qaytarmadi")
    if len(resp.content) > 8 * 1024 * 1024:
        raise OneCError("Rasm juda katta")
    return resp.content, ctype


async def marks_by_group(company: Company | None) -> Any:
    """Markirovka: mahsulot guruhlari bo'yicha kirim/chiqim/qoldiq hisoboti (1C `Getmarksbygroup`)."""
    return await _get(company, "/hs/manager/api/Getmarksbygroup", None, 120)


async def invoice_marks_by_group(company: Company | None) -> Any:
    """Chiqim markirovkasi: hisob-faktura guruhlari bo'yicha kodlar (1C `GetInvoicemarksbygroup`)."""
    return await _get(company, "/hs/manager/api/GetInvoicemarksbygroup", None, 120)


async def photo_reports(company: Company | None, date_begin: str, date_end: str) -> Any:
    return await _get(company, "/hs/manager/api/GetlistPhotoAll",
                      {"date_begin": date_begin, "date_end": date_end}, 45)


async def payments_all(company: Company | None, date_begin: str, date_end: str) -> Any:
    return await _get(company, "/hs/manager/api/GetlistPaymentsAll",
                      {"date_begin": date_begin, "date_end": date_end}, 45)


async def rejects_all(company: Company | None, date_begin: str, date_end: str) -> Any:
    return await _get(company, "/hs/manager/api/GetlistRejectedAll",
                      {"date_begin": date_begin, "date_end": date_end}, 45)


async def clients_by_group(company: Company | None) -> Any:
    """Mijozlar guruhlari (1C `GetClientsbyGroup`) — balans, agent, oxirgi sotuv."""
    return await _get(company, "/hs/manager/api/GetClientsbyGroup", None, 120)


async def products_by_group(company: Company | None) -> Any:
    """Ombor: tovar guruhlari (1C `Getproductsbygroup`) — qoldiq, bron, markirovka, narx."""
    return await _get(company, "/hs/manager/api/Getproductsbygroup", None, 120)


async def report_by_client(company: Company | None, branch_id: int, date_begin: str, date_end: str) -> Any:
    """Hisobot: agent → guruh → mijoz kesimi (1C `get_report_by_client`)."""
    return await _get(company, "/hs/manager/api/get_report_by_client",
                      {"branch_id": branch_id, "date_begin": date_begin, "date_end": date_end}, 45)


async def akt_sverka(company: Company | None, client_id: int, branch_id: int, valyuta_id: int,
                     date_begin: str, date_end: str) -> Any:
    """Akt sverka — mijoz bilan hisob-kitob (1C `akt_sverka`): hujjatlar, debet/kredit, qoldiq."""
    return await _get(company, "/hs/manager/api/akt_sverka",
                      {"client_id": client_id, "branch_id": branch_id, "valyuta_id": valyuta_id,
                       "date_begin": date_begin, "date_end": date_end}, 45)


async def _post(company: Company | None, path: str, body: dict) -> Any:
    """Ruxsat etilgan yo'lga POST (masalan, qurilmani faollashtirish) — Basic auth, JSON."""
    base = _base(company)
    path = _check_path(path)
    login, password = _creds(company)
    url = base + path
    try:
        async with AsyncClient(timeout=TIMEOUT) as client:
            resp = await client.post(url, headers={"Authorization": _auth(login, password),
                                                   "Accept": "application/json",
                                                   "Content-Type": "application/json"}, json=body)
    except Exception as exc:  # noqa: BLE001
        raise OneCError(f"1C bilan aloqa yo'q: {type(exc).__name__}") from exc
    if resp.status_code == 401:
        raise OneCError("1C login/parolni rad etdi (401)")
    if resp.status_code not in (200, 201, 202, 204):
        raise OneCError(f"1C javobi: HTTP {resp.status_code}")
    if not resp.content:
        return {"ok": True}
    try:
        return resp.json()
    except Exception:  # noqa: BLE001
        return {"ok": True}


async def activation_requests(company: Company | None) -> Any:
    """Qurilmalarni faollashtirish so'rovlari (1C `GetListQueryActivation`)."""
    return await _get(company, "/hs/manager/api/GetListQueryActivation", None, 30)


async def activate_device(company: Company | None, request_id: str) -> Any:
    """Qurilma so'rovini tasdiqlash (1C `ActivationDevice`, POST `{id}`) va keshni tozalash."""
    from config.redis import cache_delete

    result = await _post(company, "/hs/manager/api/ActivationDevice", {"id": request_id})
    try:
        _url, key = _request_url(company, "/hs/manager/api/GetListQueryActivation", None)
        await cache_delete(key)
    except OneCError:
        pass
    return result
