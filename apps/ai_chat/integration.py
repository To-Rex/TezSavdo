"""Integratsiyani o'rganish vositalari (1C dasturchisi uchun): so'rovni sinab ko'rish va kompaniyaning so'rovlar jurnali.

  * `try_request` — 1C so'rovini (`/api/v1/sync/from-1c`) SINOV REJIMIDA bajaradi: ilovaning o'ziga, foydalanuvchining
    o'z sessiyasi bilan ichki so'rov (`apps/sync/dry_run.py` — hammasi tekshiriladi, hech narsa saqlanmaydi). Ruxsatni
    yo'lning o'zi tekshiradi: SUPERADMIN, ADMIN va INTEGRATOR. Yozuv yo'q — tasdiq so'ralmaydi.
    Sinov rejimida bajarib bo'lmaydigan turlar (CUSTOMER, BRANCH, SALE… — `dry_run.SUPPORTED` da yo'qlari) RAD ETILMAYDI:
    ular uchun so'rov HUJJAT BO'YICHA tekshiriladi (`document_check`) — majburiy kalitlar bormi, hujjatda yo'q kalit
    yuborilmaganmi. Mavjud yozuvlarga mosligi (kod topilishi) bu holda tekshirilmaydi — natijada shunday deyiladi.
  * `log` / `entry` — shu KOMPANIYAga kelgan integratsiya so'rovlari (API loglaridan, manbasi 1C): vaqt, manzil, holat,
    xato. Boshqa kompaniyalar yozuvlari hech qachon qaytmaydi. To'liq API loglari sahifasi SUPERADMIN ga xos bo'lib
    qoladi — bu yerda faqat o'z kompaniyasining 1C so'rovlari.
"""
from __future__ import annotations

import asyncio
import json
import time
from datetime import datetime
from typing import Any

import httpx

from apps.api_log import service as api_log

PATH = "/api/v1/sync/from-1c"
METHODS = ("POST", "PATCH", "DELETE")
COOKIE = "retail_admin_token"
BODY_CHARS = 6000


async def try_request(cookies: dict[str, str], host: str, method: str, body: Any) -> dict:
    """So'rovni sinov rejimida yuboradi. Qaytaradi: {status, ok, response} yoki {error}."""
    method = str(method or "POST").upper()
    if method not in METHODS:
        return {"error": "method POST, PATCH yoki DELETE bo'lishi kerak"}
    if not isinstance(body, dict) or not body.get("entity_type") or not isinstance(body.get("items"), list):
        return {"error": "body — {\"entity_type\": \"…\", \"items\": [ … ]} ko'rinishida bo'lishi kerak"}
    checked = document_check(method, body)
    if checked is not None:
        return checked
    token = (cookies or {}).get(COOKIE)
    if not token:
        return {"error": "Sinab ko'rish uchun foydalanuvchi sessiyasi kerak (rejali ishda mavjud emas)"}
    from app import app

    async def call() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://" + (host or "internal"), timeout=60) as client:
            return await client.request(method, PATH, params={"dry_run": "1"}, json=body,
                                        headers={"Authorization": "Bearer " + token, "x-ai-chat": "1"})

    started = time.perf_counter()
    try:
        resp = await asyncio.create_task(call())      # alohida vazifa: ichki so'rov konteksti tashqarisiga sizmaydi
    except Exception as e:  # noqa: BLE001
        return {"error": f"So'rov bajarilmadi: {str(e)[:300] or type(e).__name__}"}
    try:
        data = resp.json()
    except ValueError:
        data = {"text": resp.text[:1000]}
    return {"status": resp.status_code, "ok": resp.status_code == 200, "response": data,
            "elapsed_ms": int((time.perf_counter() - started) * 1000)}


def _key_names(entity) -> tuple[set[str], list[str]]:
    """Hujjatdagi element kalitlari: (ma'lum yuqori darajadagi kalitlar, qat'iy majburiylari)."""
    known, required = set(), []
    for key in entity.keys:
        for name in str(key.name).split("/"):
            top = name.strip().split(".", 1)[0].replace("[]", "").strip()
            if not top:
                continue
            known.add(top)
            nested = "." in name
            if str(key.required).strip().lower() == "ha" and not nested and top not in required:
                required.append(top)
    return known, required


def document_check(method: str, body: dict) -> dict | None:
    """Sinov rejimida bajarilmaydigan tur uchun: so'rovni hujjat bilan solishtirish. Sinov rejimi qo'llanadigan tur
    bo'lsa — None (so'rov haqiqatan bajarib ko'riladi). Noma'lum tur — mavjud turlar ro'yxati bilan xato."""
    from apps.retail_admin import api_docs_1c as docs_1c
    from apps.sync import dry_run

    code = str(body.get("entity_type") or "").upper()
    if code in dry_run.SUPPORTED:
        return None
    entity = docs_1c.BY_CODE.get(code)
    if entity is None:
        return {"error": f"entity_type «{code}» yo'q. Mavjud turlar: {', '.join(docs_1c.BY_CODE)}"}
    known, required = _key_names(entity)
    problems = []
    for n, item in enumerate(body["items"][:200]):
        if not isinstance(item, dict):
            problems.append({"item": n, "problem": "element obyekt ({…}) bo'lishi kerak"})
            continue
        missing = [k for k in required if item.get(k) in (None, "", [])]
        unknown = sorted(k for k in item if k not in known)
        if missing or unknown:
            problems.append({"item": n, **({"missing_required": missing} if missing else {}),
                             **({"not_in_docs": unknown} if unknown else {})})
    out = {"mode": "document_check", "ok": True, "entity_type": code, "method": method, "processed": len(body["items"]),
           "items_with_missing_keys": sum(1 for p in problems if p.get("missing_required") or p.get("problem")),
           "problems": problems[:50], "required_keys": required,
           "note": (f"«{code}» turi sinov rejimida bajarilmaydi (ta'sirini qaytarib bo'lmaydi), shuning uchun so'rov HUJJAT BO'YICHA "
                    "tekshirildi: majburiy kalitlar va hujjatda yo'q kalitlar. Kodlarning mavjud yozuvlarga mosligi tekshirilmadi. "
                    "Kalitlarning ma'nosi va to'liq misol — get_1c_entity.")}
    if method not in entity.methods:
        out["method_note"] = f"Bu tur {method} usulini qo'llamaydi. Mumkin: {', '.join(entity.method_list)}"
    return out


def _mine(row: dict, tenant_id: int | None) -> bool:
    return (tenant_id is not None and row.get("tenant") == tenant_id and row.get("direction") == "in"
            and row.get("source") == api_log.SOURCE_1C)


def _bad(row: dict) -> bool:
    code = row.get("status_code")
    return bool(row.get("error")) or code is None or (isinstance(code, int) and code >= 400) or bool(
        row.get("summary") and isinstance(code, int) and code < 400)


def _brief(row: dict) -> dict:
    ts = row.get("ts")
    out = {"id": row.get("id"), "time": datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S") if ts else None,
           "method": row.get("method"), "path": row.get("path"), "status": row.get("status_code"), "ms": row.get("duration_ms"),
           "problem": _bad(row)}
    for key in ("summary", "error", "query"):
        if row.get(key):
            out[key] = str(row[key])[:400]
    return out


async def log(tenant_id: int | None, *, status: str = "", text: str = "", limit: int = 50) -> dict:
    """Shu kompaniyaning so'nggi integratsiya so'rovlari (yangisi birinchi)."""
    rows = [r for r in await api_log.fetch(limit=api_log.max_entries()) if _mine(r, tenant_id)]
    text = (text or "").lower()
    picked = []
    for r in rows:
        if status == "error" and not _bad(r):
            continue
        if status == "ok" and _bad(r):
            continue
        if text and not any(text in str(r.get(k) or "").lower() for k in ("path", "query", "request_body", "response_body", "summary", "error")):
            continue
        picked.append(_brief(r))
    return {"total": len(rows), "matched": len(picked), "entries": picked[:max(1, min(int(limit or 50), 200))]}


async def entry(tenant_id: int | None, entry_id: str) -> dict | None:
    """Bitta so'rov to'liq (tana va javob) — faqat shu kompaniyaniki bo'lsa."""
    row = await api_log.get_entry(str(entry_id or "").strip())
    if row is None or not _mine(row, tenant_id):
        return None
    out = _brief(row)
    for key in ("request_body", "response_body"):
        body = row.get(key)
        out[key] = (body[:BODY_CHARS] + f"… [kesildi: jami {len(body)} belgi]") if isinstance(body, str) and len(body) > BODY_CHARS else body
    return out


def summary(result: dict) -> str:
    """Sinov natijasining bir qatorlik izohi."""
    if result.get("error"):
        return "Sinov bajarilmadi: " + str(result["error"])[:200]
    if result.get("mode") == "document_check":
        bad = int(result.get("items_with_missing_keys") or 0)
        return (f"Hujjat bo'yicha tekshirildi: {result.get('processed', 0)} ta element — "
                + (f"{bad} tasida majburiy kalit yetishmaydi" if bad else "majburiy kalitlar joyida")
                + " (bu tur sinab bajarilmaydi)")
    data = result.get("response") if isinstance(result.get("response"), dict) else {}
    if not result.get("ok"):
        return f"Sinov: so'rov rad etildi ({result.get('status')}) — " + str(data.get("message") or data.get("detail") or "")[:200]
    errors = len(data.get("errors") or [])
    return (f"Sinov: {data.get('processed', 0)} ta element — {int(data.get('created') or 0) + int(data.get('updated') or 0)} tasi qabul qilinardi"
            + (f", {errors} tasida xato" if errors else "") + " (hech narsa saqlanmadi)")


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=1, default=str)
