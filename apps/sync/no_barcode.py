"""Shtrixsiz tovarlar — 1C → MXManager etiketka navbati (bazaga yozilmaydi).

1C `POST /api/v1/sync/from-1c` ga `entity_type: "NO_BARCODE"` bilan tovar kodlarini
yuboradi. Ro'yxat **jadvalga yozilmaydi**: kompaniya (tenant) bo'yicha Redis'da
(`nobarcode:<tenant>` hash), Redis bo'lmasa jarayon xotirasida turadi.
MXManager `GET /api/v1/sync/no-barcode` bilan oladi — har kodga `products`
jadvalidagi karta (narx, shtrix-kodlar) qo'shib beriladi — va
`POST /api/v1/sync/no-barcode/ack` bilan olganini tasdiqlaydi: yozuv o'chadi.
Qoldiq, narx, sotuvga tegilmaydi.

Idempotentlik: yozuv kaliti `document_id + external_id` (document_id bo'lmasa
faqat kod) — 1C o'sha ro'yxatni qayta yuborsa kutayotgan yozuv almashadi,
ikkilanmaydi (`updated`). MXManager olib ketgach o'sha kod yana kelsa — yangi
yozuv. Yozuv `id` si kalit + yuborilgan vaqt: `ack` faqat aynan olingan
nusxani o'chiradi (olish bilan tasdiq orasida 1C qayta yuborgani qoladi).
Unutilgan navbat NO_BARCODE_TTL_S (standart 30 kun) dan keyin o'z-o'zidan yo'qoladi.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.product.models import Product
from config import tenancy
from config.redis import get_redis

log = logging.getLogger("nobarcode")

KEY_PREFIX = "nobarcode:"
TTL_S = int(os.getenv("NO_BARCODE_TTL_S", str(30 * 24 * 3600)) or 0) or 30 * 24 * 3600
MAX_QUANTITY = 500
MAX_ITEMS = 5000

# Redis yo'q/xato bo'lganda — jarayon xotirasi (tenant -> kalit -> yozuv).
_memory: dict[int, dict[str, dict[str, Any]]] = {}


def _tenant() -> int:
    return int(tenancy.effective_tenant_id() or 0)


def _key(tenant: int) -> str:
    return f"{KEY_PREFIX}{tenant}"


def entry_key(document_id: str | None, external_id: str) -> str:
    """Bir hujjatdagi bir kod uchun bitta yozuv."""
    return hashlib.sha1(f"{document_id or ''}|{external_id}".encode("utf-8")).hexdigest()[:20]


async def _redis():
    try:
        return await get_redis()
    except Exception:
        return None


async def _store(tenant: int, entries: dict[str, dict[str, Any]]) -> bool:
    """Yozuvlarni Redis'ga (bo'lmasa xotiraga) qo'yadi. Redis'ga tushdimi — True."""
    if not entries:
        return True
    r = await _redis()
    if r is not None:
        try:
            key = _key(tenant)
            await r.hset(key, mapping={k: json.dumps(v, ensure_ascii=False) for k, v in entries.items()})
            await r.expire(key, TTL_S)
            return True
        except Exception as exc:  # pragma: no cover - Redis yiqilganda
            log.warning("no-barcode: Redis write failed, keeping in memory: %s", exc)
    _memory.setdefault(tenant, {}).update(entries)
    return False


async def _existing_keys(tenant: int) -> set[str]:
    keys = set(_memory.get(tenant, {}))
    r = await _redis()
    if r is not None:
        try:
            keys |= set(await r.hkeys(_key(tenant)))
        except Exception:
            pass
    return keys


async def all_entries(tenant: int | None = None) -> list[dict[str, Any]]:
    """Tenantning barcha kutayotgan yozuvlari (Redis + xotira), kelish tartibida."""
    tenant = _tenant() if tenant is None else tenant
    found: dict[str, dict[str, Any]] = {}
    r = await _redis()
    if r is not None:
        try:
            raw = await r.hgetall(_key(tenant))
            for k, v in (raw or {}).items():
                try:
                    obj = json.loads(v)
                except Exception:
                    continue
                if isinstance(obj, dict):
                    found[k] = obj
        except Exception:
            pass
    found.update(_memory.get(tenant, {}))
    rows = list(found.values())
    rows.sort(key=lambda e: (float(e.get("ts") or 0), str(e.get("external_id") or "")))
    return rows


async def list_entries(branch_id: int | None = None, tenant: int | None = None) -> list[dict[str, Any]]:
    """Filial uchun ko'rinadigan yozuvlar: filialsiz (hammaga) + shu filialniki; branch_id None — hammasi."""
    rows = await all_entries(tenant)
    if branch_id is None:
        return rows
    return [e for e in rows if e.get("branch_id") in (None, branch_id)]


async def ack(ids: list[str], tenant: int | None = None) -> int:
    """Olingan yozuvlarni o'chiradi — faqat id aynan mos kelsa (qayta yuborilgan yangi nusxa qoladi)."""
    tenant = _tenant() if tenant is None else tenant
    wanted = {str(i) for i in ids if i}
    if not wanted:
        return 0
    removed = 0
    mem = _memory.get(tenant, {})
    for k in [k for k, v in mem.items() if v.get("id") in wanted]:
        mem.pop(k, None)
        removed += 1
    r = await _redis()
    if r is not None:
        try:
            key = _key(tenant)
            raw = await r.hgetall(key)
            drop = []
            for k, v in (raw or {}).items():
                try:
                    obj = json.loads(v)
                except Exception:
                    drop.append(k)
                    continue
                if isinstance(obj, dict) and obj.get("id") in wanted:
                    drop.append(k)
            if drop:
                removed += int(await r.hdel(key, *drop) or 0)
        except Exception as exc:  # pragma: no cover
            log.warning("no-barcode: Redis ack failed: %s", exc)
    return removed


async def count(tenant: int | None = None) -> int:
    return len(await all_entries(tenant))


def _qty(value) -> int | None:
    if value in (None, ""):
        return 1
    try:
        d = Decimal(str(value).replace(",", ".").replace(" ", ""))
    except (InvalidOperation, ValueError):
        return None
    if d <= 0:
        return None
    return int(d.to_integral_value(rounding=ROUND_HALF_UP)) or 1


async def push_no_barcode(
    session: AsyncSession,
    items: list[dict[str, Any]],
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
):
    """Shtrixsiz tovarlar ro'yxati (POST /from-1c, entity_type NO_BARCODE).

    Item: `external_id` (tovarning 1C kodi, majburiy), `quantity` (etiketka soni,
    standart 1, eng ko'pi 500), `name` (tovar bazada topilmasa shu nom bilan
    chiqadi), `document_id` (1C hujjati — idempotentlik kaliti), `branch_external_id`
    (faqat shu filialning MXManager'i ko'rsin; berilmasa kompaniyaning hamma MXManager'lari).
    Bazaga yozilmaydi: navbat Redis/xotirada, MXManager olib `ack` qilgach o'chadi.
    """
    from apps.sync.services import UpsertResult, _norm_code, _resolve_branch_id

    result = UpsertResult()
    if len(items) > MAX_ITEMS:
        result.errors.append(f"too many items: {len(items)} > {MAX_ITEMS}")
        return result
    pending: list[tuple[str, int, str, str | None, int | None]] = []
    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            result.errors.append(f"item[{idx}]: must be an object")
            continue
        code = _norm_code(item.get("external_id") or item.get("product_external_id"))
        if not code:
            result.errors.append(f"item[{idx}]: external_id required")
            continue
        qty = _qty(item.get("quantity"))
        if qty is None:
            result.errors.append(f"{code}: quantity must be a positive number")
            continue
        if qty > MAX_QUANTITY:
            result.warnings.append(f"{code}: quantity {qty} capped to {MAX_QUANTITY}")
            qty = MAX_QUANTITY
        try:
            branch_id = await _resolve_branch_id(session, item, default_branch_id, default_company_id, use_default=False)
        except LookupError as exc:
            result.errors.append(f"{code}: {exc}")
            continue
        except (TypeError, ValueError):
            result.errors.append(f"{code}: branch_id must be a number")
            continue
        name = str(item.get("name") or "").strip()[:255]
        doc = _norm_code(item.get("document_id"))
        pending.append((code, qty, name, doc, branch_id))

    codes = {p[0] for p in pending}
    found: dict[str, str] = {}
    if codes:
        query = select(Product.external_id, Product.name).where(
            Product.external_id.in_(codes), Product.deleted_at.is_(None))
        if default_company_id is not None:
            query = query.where((Product.company_id == default_company_id) | Product.company_id.is_(None))
        found = {r[0]: r[1] for r in (await session.execute(query)).all()}

    tenant = _tenant()
    existing = await _existing_keys(tenant) if pending else set()
    now = time.time()
    created_at = datetime.now().replace(microsecond=0).isoformat()
    entries: dict[str, dict[str, Any]] = {}
    for n, (code, qty, name, doc, branch_id) in enumerate(pending):
        if code not in found and not name:
            result.errors.append(f"{code}: product not found (send `name` to print it by name)")
            continue
        if code not in found:
            result.warnings.append(f"{code}: product not found — will print by the sent name")
        key = entry_key(doc, code)
        stamp = f"{int(now * 1000)}{n:04d}"
        entries[key] = {
            "id": f"{key}:{stamp}",
            "external_id": code,
            "quantity": qty,
            "name": name or found.get(code) or "",
            "document_id": doc,
            "branch_id": branch_id,
            "created_at": created_at,
            "ts": now + n / 1e6,
        }
        if key in existing:
            result.updated += 1
        else:
            result.created += 1
    stored = await _store(tenant, entries)
    if entries and not stored:
        result.warnings.append("queue kept in process memory (Redis unavailable)")
    if entries:
        # jonli hodisa: MXManager «Shtrixsiz tovarlar»ni shu zahoti tortib oladi
        try:
            from apps.realtime.bus import publish
            branches = sorted({e["branch_id"] for e in entries.values() if e.get("branch_id") is not None})
            await publish(tenant or None, {"type": "no_barcode", "added": result.created, "updated": result.updated,
                                           "branch_ids": branches})
        except Exception:  # pragma: no cover
            pass
    return result


def public(entry: dict[str, Any]) -> dict[str, Any]:
    """API javobi uchun yozuv (ichki `ts` siz)."""
    return {k: v for k, v in entry.items() if k != "ts"}
