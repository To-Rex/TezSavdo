"""Nasiya tovar tamg'alari (`nasiya_product_tags`) — 1 tovar → cheksiz tamg'a.

Tamg'a generatori foydalanuvchining ishlab turgan algoritmi (o'zgartirilmagan):
`part1` (2 xona) + `part2` (2 xona) + soniya (milodiy 1-yildan) + `part3` (7 xona).

To'qnashuvga qarshi: `code` global UNIQUE; `doc_id` — 1C hujjat id si va bitta hujjatda
bir nechta tamg'a bo'lgani uchun yagona EMAS (bir xil `doc_id` bir nechta tamg'ada qaytadi);
generatsiyada to'qnashuv bo'lsa kod avtomatik qayta yaratiladi (retry). Mahalliy
yaratilgan tamg'ada `doc_id = NULL`, 1C dan kelgani yoki keyin biriktirilganida
`doc_id` yoziladi. Har yozuv `realtime` orqali `nasiya_tags` yangilanishini
yuboradi (emitter jadvalni kuzatadi), ochiq sahifalar o'zi yangilanadi.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Iterable, Optional

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from apps.nasiya.models import ProductTag
from apps.product.models import Product

MAX_CODE_LEN = 64
MAX_DOC_ID_LEN = 100
MAX_IMEI_LEN = 32
MAX_GENERATE = 10000
MAX_UPLOAD = 20000
PER_PAGE = 50


@dataclass(frozen=True)
class TagEntry:
    """Yuklanadigan bitta tamg'a: kod, hujjat va ixtiyoriy qurilma ma'lumotlari (1C, 2026-12-19).
    `imei1` / `imei2` — qurilma identifikatorlari; `created_at` — 1C aytgan yaratilgan vaqt
    (berilmasa — server vaqti; mavjud tamg'ada berilmasa — avvalgi qiymat qoladi)."""
    code: str
    doc_id: Optional[str] = None
    imei1: Optional[str] = None
    imei2: Optional[str] = None
    created_at: Optional[datetime] = None


def _err(status: int, code: str, message: str, **details) -> HTTPException:
    return HTTPException(status_code=status, detail={
        "code": code, "message": message,
        "details": {k: v for k, v in details.items() if v is not None},
    })


def _iso(value: Any) -> Optional[str]:
    return value.isoformat(timespec="seconds") if isinstance(value, datetime) else None


def generate_code(*, now: Optional[datetime] = None, rng=random) -> str:
    """Foydalanuvchining ishlab turgan generatori — format O'ZGARTIRILMAYDI.

    ``part1 = random.randint(10, 99)``
    ``part2 = random.randint(10, 99)``
    ``seconds = (datetime.now() - datetime(1, 1, 1)).days * 86400 + delta.seconds``
    ``part3 = random.randint(1000000, 9999999)``
    ``f"{part1}{part2}{seconds}{part3}"``
    """
    current = now or datetime.now()
    delta = current - datetime(1, 1, 1)
    seconds = delta.days * 86400 + delta.seconds
    part1 = rng.randint(10, 99)
    part2 = rng.randint(10, 99)
    part3 = rng.randint(1000000, 9999999)
    return f"{part1}{part2}{seconds}{part3}"


def clean_code(value: Any) -> str:
    """Tamg'a kodini tozalash; yaroqsiz bo'lsa ValueError."""
    if isinstance(value, bool) or value is None:
        raise ValueError("Tamg'a kodi bo'sh")
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = str(value).strip()
    if not text:
        raise ValueError("Tamg'a kodi bo'sh")
    if len(text) > MAX_CODE_LEN:
        raise ValueError(f"Tamg'a kodi juda uzun (ko'pi {MAX_CODE_LEN} belgi)")
    if not text.isprintable() or any(ch.isspace() for ch in text):
        raise ValueError("Tamg'a kodida bo'shliq yoki boshqaruv belgisi bo'lishi mumkin emas")
    return text


def clean_doc_id(value: Any) -> Optional[str]:
    """1C hujjat id si: bo'sh — None (mahalliy), aks holda tozalangan matn."""
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError("doc_id noto'g'ri")
    text = str(value).strip()
    if not text:
        return None
    if len(text) > MAX_DOC_ID_LEN:
        raise ValueError(f"doc_id juda uzun (ko'pi {MAX_DOC_ID_LEN} belgi)")
    if not text.isprintable():
        raise ValueError("doc_id noto'g'ri")
    return text


def clean_imei(value: Any, field: str = "imei1") -> Optional[str]:
    """IMEI (1 yoki 2) — ixtiyoriy matn, ≤ 32 belgi, bo'shliqsiz; bo'sh — None."""
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise ValueError(f"{field} noto'g'ri")
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = str(value).strip()
    if not text:
        return None
    if len(text) > MAX_IMEI_LEN:
        raise ValueError(f"{field} juda uzun (ko'pi {MAX_IMEI_LEN} belgi)")
    if not text.isprintable() or any(ch.isspace() for ch in text):
        raise ValueError(f"{field} da bo'shliq yoki boshqaruv belgisi bo'lishi mumkin emas")
    return text


def clean_created_at(value: Any, field: str = "created_at") -> Optional[datetime]:
    """1C aytgan yaratilgan vaqt: ISO sana/vaqt (`YYYY-MM-DD`, `YYYY-MM-DDTHH:MM:SS`) yoki datetime."""
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise ValueError(f"{field} noto'g'ri")
    if isinstance(value, datetime):
        return value.replace(tzinfo=None) if value.tzinfo is not None else value
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)
    text = str(value).strip()
    if not text:
        return None
    normalized = text.replace("Z", "+00:00") if text.endswith("Z") else text
    try:
        parsed = datetime.fromisoformat(normalized)
        return parsed.replace(tzinfo=None) if parsed.tzinfo is not None else parsed
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d %H:%M:%S", "%d.%m.%Y %H:%M:%S", "%d.%m.%Y", "%Y/%m/%d %H:%M:%S", "%Y/%m/%d"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    raise ValueError(f"{field} noto'g'ri — YYYY-MM-DD yoki YYYY-MM-DDTHH:MM:SS kutilgan")


def tag_out(tag: ProductTag, *, product_name: Optional[str] = None) -> dict:
    return {
        "id": tag.id,
        "product_id": tag.product_id,
        "product_name": product_name,
        "code": tag.code,
        "doc_id": tag.doc_id,
        "has_doc": bool(tag.doc_id),
        "imei1": tag.imei1,
        "imei2": tag.imei2,
        "created_by": tag.created_by,
        "created_at": _iso(tag.created_at),
        "updated_at": _iso(tag.updated_at),
    }


async def _product_or_404(session: AsyncSession, product_id: int) -> Product:
    product = (await session.execute(
        select(Product).where(Product.id == int(product_id), Product.deleted_at.is_(None))
    )).scalar_one_or_none()
    if product is None:
        raise _err(404, "PRODUCT_NOT_FOUND", "Tovar topilmadi")
    return product


# =============================================================== generatsiya
async def generate_tags(
    session: AsyncSession,
    product_id: int,
    *,
    count: int = 1,
    doc_id: Any = None,
    user_id: Optional[int] = None,
) -> dict:
    """Mahalliy tamg'alar yaratish — algoritm o'zgarmaydi, to'qnashuvda retry."""
    product = await _product_or_404(session, product_id)
    try:
        count = int(count or 1)
    except (TypeError, ValueError):
        raise _err(400, "TAG_COUNT_INVALID", "Tamg'alar soni noto'g'ri")
    if count < 1:
        raise _err(400, "TAG_COUNT_INVALID", "Tamg'alar soni 1 dan katta bo'lsin")
    if count > MAX_GENERATE:
        raise _err(400, "TAG_COUNT_INVALID", f"Bir martada ko'pi bilan {MAX_GENERATE} ta tamg'a yaratiladi")
    try:
        doc = clean_doc_id(doc_id)
    except ValueError as exc:
        raise _err(400, "TAG_DOC_ID_INVALID", str(exc))
    # `doc_id` bitta hujjatning id si — bitta hujjatda bir nechta tamg'a bo'ladi,
    # shuning uchun bir nechta tamg'aga bir xil `doc_id` berish mumkin.
    created: list[dict] = []
    # Bir marta INSERT qilinadigan qatorlar chegarasi: asyncpg bitta so'rovda ko'pi bilan
    # 32 767 parametr oladi (har qatorda 7 ustun) — 500 tadan bo'lib yozamiz.
    chunk_size = 500
    retries = 0
    failed_attempts = 0
    while len(created) < count:
        need = count - len(created)
        take = min(chunk_size, need)
        now = datetime.now()
        batch: list[dict] = []
        seen: set[str] = set()
        while len(batch) < take:
            code = generate_code()
            if code in seen:
                continue
            seen.add(code)
            batch.append({
                "product_id": product.id,
                "code": code,
                "doc_id": doc,
                "created_by": user_id,
                "created_at": now,
                "updated_at": None,
                "deleted_at": None,
            })
        # Kod to'qnashsa — o'sha qator jimgina o'tkaziladi va keyingi urinishda qayta yaratiladi.
        stmt = pg_insert(ProductTag).values(batch).on_conflict_do_nothing(
            index_elements=[ProductTag.code]
        ).returning(
            ProductTag.id, ProductTag.product_id, ProductTag.code, ProductTag.doc_id,
            ProductTag.created_by, ProductTag.created_at,
        )
        rows = (await session.execute(stmt)).all()
        for row in rows:
            created.append({
                "id": row.id, "product_id": row.product_id, "product_name": product.name,
                "code": row.code, "doc_id": row.doc_id, "has_doc": bool(row.doc_id),
                "imei1": None, "imei2": None,
                "created_by": row.created_by, "created_at": _iso(row.created_at),
                "updated_at": None,
            })
        retries += len(batch) - len(rows)
        if rows:
            failed_attempts = 0
        else:
            failed_attempts += 1
            if failed_attempts >= 30:
                raise _err(500, "TAG_COLLISION",
                           "Tamg'a kodini yaratib bo'lmadi — to'qnashuvlar ketma-ket takrorlandi")
    created.sort(key=lambda r: r["id"])
    return {
        "product_id": product.id,
        "product_name": product.name,
        "created": len(created),
        "tags": created,
        "retries": retries,
    }


# =============================================================== yuklash / doc_id
def _line_entries(line: str) -> list[dict]:
    """Bitta matn qatori → xom yozuv(lar): `kod`, `kod | doc_id | imei1 | imei2 | created_at`
    (yoki vergul / tab bilan), yoki bo'shliq bilan ajratilgan bir nechta kod."""
    line = line.strip()
    if not line:
        return []
    sep = next((s for s in ("|", "\t", ",") if s in line), None)
    if sep:
        parts = [p.strip() for p in line.split(sep)]
        if not parts[0]:
            return []
        return [{
            "code": parts[0],
            "doc_id": parts[1] if len(parts) > 1 else None,
            "imei1": parts[2] if len(parts) > 2 else None,
            "imei2": parts[3] if len(parts) > 3 else None,
            "created_at": parts[4] if len(parts) > 4 else None,
        }]
    return [{"code": token} for token in line.split() if token]


def _first(raw: dict, keys: tuple[str, ...]) -> Any:
    for key in keys:
        if key in raw and raw.get(key) not in (None, ""):
            return raw.get(key)
    return None


_IMEI1_KEYS = ("imei1", "imei_1", "imei", "IMEI1")
_IMEI2_KEYS = ("imei2", "imei_2", "IMEI2")
_CREATED_KEYS = ("created_at", "createdAt", "external_created_at", "date_created", "created")


def parse_tag_entries(
    *,
    text: Optional[str] = None,
    tags: Any = None,
    codes: Any = None,
    default_doc_id: Any = None,
    default_imei1: Any = None,
    default_imei2: Any = None,
    default_created_at: Any = None,
) -> tuple[list[TagEntry], list[dict]]:
    """Matn / ro'yxat → [TagEntry] va noto'g'ri yozuvlar. `imei1` / `imei2` / `created_at` ixtiyoriy:
    `tags[]` ichidagi obyektlarda ham, buyum darajasidagi standart qiymatda ham bo'lishi mumkin."""
    try:
        default_doc = clean_doc_id(default_doc_id)
    except ValueError as exc:
        raise _err(400, "TAG_DOC_ID_INVALID", str(exc))
    try:
        default_i1 = clean_imei(default_imei1, "imei1")
        default_i2 = clean_imei(default_imei2, "imei2")
    except ValueError as exc:
        raise _err(400, "TAG_IMEI_INVALID", str(exc))
    try:
        default_created = clean_created_at(default_created_at)
    except ValueError as exc:
        raise _err(400, "TAG_CREATED_AT_INVALID", str(exc))

    raw_entries: list[dict] = []
    if text:
        for line in str(text).replace("\r\n", "\n").replace("\r", "\n").split("\n"):
            low = line.strip().lower()
            if not low or low.startswith("#"):
                continue
            if low in ("code", "kod", "tamga", "tamg'a", "doc_id", "code,doc_id", "kod,doc_id"):
                continue
            raw_entries.extend(_line_entries(line))
    for source in (tags, codes):
        if source is None:
            continue
        if isinstance(source, (str, int, float, dict)):
            source = [source]
        if not isinstance(source, (list, tuple)):
            raise _err(400, "TAG_UPLOAD_INVALID", "tags ro'yxat yoki matn bo'lsin")
        for element in source:
            if isinstance(element, dict):
                raw_entries.append({
                    "code": _first(element, ("code", "tag", "value", "tamga", "kod")),
                    "doc_id": _first(element, ("doc_id", "document_id")),
                    "imei1": _first(element, _IMEI1_KEYS),
                    "imei2": _first(element, _IMEI2_KEYS),
                    "created_at": _first(element, _CREATED_KEYS),
                })
            elif isinstance(element, str):
                raw_entries.extend(_line_entries(element))
            else:
                raw_entries.append({"code": element})

    entries: list[TagEntry] = []
    index_by_code: dict[str, int] = {}
    errors: list[dict] = []
    for raw in raw_entries:
        raw_code = raw.get("code")
        try:
            code = clean_code(raw_code)
        except ValueError as exc:
            errors.append({"code": str(raw_code)[:MAX_CODE_LEN], "error": str(exc)})
            continue
        try:
            raw_doc = raw.get("doc_id")
            doc = clean_doc_id(raw_doc) if raw_doc not in (None, "") else default_doc
            raw_i1 = raw.get("imei1")
            imei1 = clean_imei(raw_i1, "imei1") if raw_i1 not in (None, "") else default_i1
            raw_i2 = raw.get("imei2")
            imei2 = clean_imei(raw_i2, "imei2") if raw_i2 not in (None, "") else default_i2
            raw_created = raw.get("created_at")
            created = clean_created_at(raw_created) if raw_created not in (None, "") else default_created
        except ValueError as exc:
            errors.append({"code": code, "error": str(exc)})
            continue
        entry = TagEntry(code=code, doc_id=doc, imei1=imei1, imei2=imei2, created_at=created)
        if code in index_by_code:
            idx = index_by_code[code]
            old = entries[idx]
            entries[idx] = TagEntry(
                code=code,
                doc_id=doc if doc is not None else old.doc_id,
                imei1=imei1 if imei1 is not None else old.imei1,
                imei2=imei2 if imei2 is not None else old.imei2,
                created_at=created if created is not None else old.created_at,
            )
            continue
        index_by_code[code] = len(entries)
        entries.append(entry)
    return entries, errors


def parse_entries(
    *,
    text: Optional[str] = None,
    tags: Any = None,
    codes: Any = None,
    default_doc_id: Any = None,
    default_imei1: Any = None,
    default_imei2: Any = None,
    default_created_at: Any = None,
) -> tuple[list[tuple[str, Optional[str]]], list[dict]]:
    """Eski ko'rinishdagi qisqa parser (kod, doc_id) — mavjud chaqiruvchilar uchun saqlangan."""
    rich, errors = parse_tag_entries(
        text=text, tags=tags, codes=codes, default_doc_id=default_doc_id,
        default_imei1=default_imei1, default_imei2=default_imei2, default_created_at=default_created_at,
    )
    return [(entry.code, entry.doc_id) for entry in rich], errors


def _entry_list(entries: Any) -> list[TagEntry]:
    """`upload_tags` kirishi: TagEntry, (kod, doc_id) yoki (kod, doc_id, imei1, imei2, created_at)."""
    out: list[TagEntry] = []
    for raw in entries or []:
        if isinstance(raw, TagEntry):
            out.append(raw)
            continue
        if isinstance(raw, (tuple, list)):
            try:
                code = clean_code(raw[0] if len(raw) > 0 else None)
                doc = clean_doc_id(raw[1] if len(raw) > 1 else None)
                imei1 = clean_imei(raw[2] if len(raw) > 2 else None, "imei1")
                imei2 = clean_imei(raw[3] if len(raw) > 3 else None, "imei2")
                created = clean_created_at(raw[4] if len(raw) > 4 else None)
            except ValueError as exc:
                raise _err(400, "TAG_UPLOAD_INVALID", str(exc))
            out.append(TagEntry(code, doc, imei1, imei2, created))
            continue
        try:
            out.append(TagEntry(clean_code(raw)))
        except ValueError as exc:
            raise _err(400, "TAG_UPLOAD_INVALID", str(exc))
    return out


async def _apply_entries(
    session: AsyncSession,
    product: Product,
    entries: list[TagEntry],
    *,
    user_id: Optional[int] = None,
) -> dict:
    """Kodlarni tovarga biriktirish: bor — doc_id/IMEI/sana yangilanadi, yo'q — yaratiladi."""
    entries = _entry_list(entries)
    if not entries:
        return {"created": 0, "updated": 0, "unchanged": 0, "errors": []}
    codes = [e.code for e in entries]
    existing_by_code: dict[str, ProductTag] = {}
    for i in range(0, len(codes), 1000):
        chunk = codes[i:i + 1000]
        # O'chirilgan (soft-delete) kod ham olinadi — qayta yuklashda o'sha qator tiklanadi
        # (code UNIQUE butun jadval bo'yicha, maydon takrorlanmasin).
        for tag in (await session.execute(
            select(ProductTag).where(ProductTag.code.in_(chunk))
        )).scalars().all():
            existing_by_code[tag.code] = tag

    now = datetime.now()
    created = updated = unchanged = 0
    errors: list[dict] = []
    for entry in entries:
        code, doc = entry.code, entry.doc_id
        tag = existing_by_code.get(code)
        if tag is not None:
            if tag.product_id != product.id:
                errors.append({"code": code, "error": "Tamg'a boshqa tovarga biriktirilgan"})
                continue
            if tag.deleted_at is not None:
                tag.deleted_at = None
                tag.doc_id = doc
                if entry.imei1 is not None:
                    tag.imei1 = entry.imei1
                if entry.imei2 is not None:
                    tag.imei2 = entry.imei2
                if entry.created_at is not None:
                    tag.created_at = entry.created_at
                tag.updated_at = now
                updated += 1
                continue
            changed = False
            if doc is not None and doc != tag.doc_id:
                tag.doc_id = doc
                changed = True
            if entry.imei1 is not None and entry.imei1 != tag.imei1:
                tag.imei1 = entry.imei1
                changed = True
            if entry.imei2 is not None and entry.imei2 != tag.imei2:
                tag.imei2 = entry.imei2
                changed = True
            if entry.created_at is not None and entry.created_at != tag.created_at:
                tag.created_at = entry.created_at
                changed = True
            if changed:
                tag.updated_at = now
                updated += 1
            else:
                unchanged += 1
            continue

        tag = ProductTag(
            product_id=product.id, code=code, doc_id=doc,
            imei1=entry.imei1, imei2=entry.imei2,
            created_by=user_id, created_at=entry.created_at or now,
        )
        session.add(tag)
        existing_by_code[code] = tag
        created += 1
    if created or updated:
        await session.flush()
    return {"created": created, "updated": updated, "unchanged": unchanged, "errors": errors}


async def upload_tags(
    session: AsyncSession,
    product_id: int,
    *,
    entries: list[Any],
    parse_errors: Optional[list[dict]] = None,
    user_id: Optional[int] = None,
) -> dict:
    product = await _product_or_404(session, product_id)
    normalized = _entry_list(entries)
    if len(normalized) > MAX_UPLOAD:
        raise _err(400, "TAG_UPLOAD_TOO_MANY",
                   f"Bir martada ko'pi bilan {MAX_UPLOAD} ta tamg'a yuklanadi")
    result = await _apply_entries(session, product, normalized, user_id=user_id)
    errors = list(parse_errors or []) + result["errors"]
    return {
        "product_id": product.id,
        "product_name": product.name,
        "created": result["created"],
        "updated": result["updated"],
        "unchanged": result["unchanged"],
        "total": len(normalized),
        "skipped": len(errors),
        "errors": errors,
    }


_UNSET = object()


async def update_tag(
    session: AsyncSession,
    tag_id: int,
    *,
    doc_id: Any = _UNSET,
    imei1: Any = _UNSET,
    imei2: Any = _UNSET,
    created_at: Any = _UNSET,
    product_id: Optional[int] = None,
) -> ProductTag:
    """Tamg'ani tahrirlash: doc_id, IMEI 1/2, yaratilgan sana (faqat yuborilgan maydonlar)."""
    q = select(ProductTag).where(ProductTag.id == int(tag_id), ProductTag.deleted_at.is_(None))
    if product_id is not None:
        q = q.where(ProductTag.product_id == int(product_id))
    tag = (await session.execute(q)).scalar_one_or_none()
    if tag is None:
        raise _err(404, "TAG_NOT_FOUND", "Tamg'a topilmadi")
    changed = False
    if doc_id is not _UNSET:
        try:
            doc = clean_doc_id(doc_id)
        except ValueError as exc:
            raise _err(400, "TAG_DOC_ID_INVALID", str(exc))
        if doc != tag.doc_id:
            tag.doc_id = doc
            changed = True
    if imei1 is not _UNSET:
        try:
            value = clean_imei(imei1, "imei1")
        except ValueError as exc:
            raise _err(400, "TAG_IMEI_INVALID", str(exc))
        if value != tag.imei1:
            tag.imei1 = value
            changed = True
    if imei2 is not _UNSET:
        try:
            value = clean_imei(imei2, "imei2")
        except ValueError as exc:
            raise _err(400, "TAG_IMEI_INVALID", str(exc))
        if value != tag.imei2:
            tag.imei2 = value
            changed = True
    if created_at is not _UNSET:
        try:
            value = clean_created_at(created_at)
        except ValueError as exc:
            raise _err(400, "TAG_CREATED_AT_INVALID", str(exc))
        if value is not None and value != tag.created_at:
            tag.created_at = value
            changed = True
    if changed:
        tag.updated_at = datetime.now()
        await session.flush()
    return tag


async def assign_doc_id(
    session: AsyncSession,
    tag_id: int,
    doc_id: Any,
    *,
    product_id: Optional[int] = None,
) -> ProductTag:
    return await update_tag(session, tag_id, doc_id=doc_id, product_id=product_id)


async def delete_tag(session: AsyncSession, tag_id: int, *, product_id: Optional[int] = None) -> ProductTag:
    q = select(ProductTag).where(ProductTag.id == int(tag_id), ProductTag.deleted_at.is_(None))
    if product_id is not None:
        q = q.where(ProductTag.product_id == int(product_id))
    tag = (await session.execute(q)).scalar_one_or_none()
    if tag is None:
        raise _err(404, "TAG_NOT_FOUND", "Tamg'a topilmadi")
    now = datetime.now()
    tag.deleted_at = now
    tag.updated_at = now
    await session.flush()
    return tag


# =============================================================== o'qish
async def counts_by_product(session: AsyncSession, product_ids: Iterable[int]) -> dict[int, dict]:
    ids = sorted({int(pid) for pid in product_ids if pid is not None})
    if not ids:
        return {}
    rows = (await session.execute(
        select(
            ProductTag.product_id,
            func.count(ProductTag.id),
            func.count(ProductTag.id).filter(ProductTag.doc_id.isnot(None)),
        )
        .where(ProductTag.product_id.in_(ids), ProductTag.deleted_at.is_(None))
        .group_by(ProductTag.product_id)
    )).all()
    return {int(pid): {"tag_count": int(total or 0), "doc_count": int(with_doc or 0)}
            for pid, total, with_doc in rows}


async def list_tags(
    session: AsyncSession,
    product_id: int,
    *,
    q: str = "",
    doc: str = "",
    page: int = 1,
    per: int = PER_PAGE,
) -> dict:
    product = await _product_or_404(session, product_id)
    page = max(1, int(page or 1))
    per = min(200, max(1, int(per or PER_PAGE)))
    cond = [ProductTag.product_id == product.id, ProductTag.deleted_at.is_(None)]
    doc_key = (doc or "").strip().lower()
    if doc_key in ("with", "with_doc", "1", "true"):
        cond.append(ProductTag.doc_id.isnot(None))
    elif doc_key in ("without", "without_doc", "0", "false"):
        cond.append(ProductTag.doc_id.is_(None))
    query = (q or "").strip()
    if query:
        like = f"%{query}%"
        cond.append(or_(ProductTag.code.ilike(like), ProductTag.doc_id.ilike(like),
                        ProductTag.imei1.ilike(like), ProductTag.imei2.ilike(like)))
    total = int((await session.execute(
        select(func.count(ProductTag.id)).where(*cond)
    )).scalar() or 0)
    rows = (await session.execute(
        select(ProductTag).where(*cond).order_by(ProductTag.id.desc())
        .offset((page - 1) * per).limit(per)
    )).scalars().all()
    counts_row = (await session.execute(
        select(
            func.count(ProductTag.id),
            func.count(ProductTag.id).filter(ProductTag.doc_id.isnot(None)),
        ).where(ProductTag.product_id == product.id, ProductTag.deleted_at.is_(None))
    )).one()
    all_count = int(counts_row[0] or 0)
    doc_count = int(counts_row[1] or 0)
    return {
        "product": {"id": product.id, "name": product.name, "external_id": product.external_id},
        "rows": [tag_out(t, product_name=product.name) for t in rows],
        "total": total,
        "page": page,
        "per": per,
        "pages": max(1, (total + per - 1) // per),
        "counts": {
            "all": all_count,
            "with_doc": doc_count,
            "without_doc": max(0, all_count - doc_count),
        },
        "q": query,
        "doc": doc_key,
    }


async def tags_for_product(session: AsyncSession, product_id: int, *, limit: int = 100) -> dict:
    """Tovar kartasida ko'rsatish uchun faol tamg'alar (eng yangisi birinchi): kod, doc_id, IMEI 1/2, sana."""
    limit = min(500, max(1, int(limit or 100)))
    pid = int(product_id)
    total = int((await session.execute(
        select(func.count(ProductTag.id)).where(ProductTag.product_id == pid, ProductTag.deleted_at.is_(None))
    )).scalar() or 0)
    rows = (await session.execute(
        select(ProductTag).where(ProductTag.product_id == pid, ProductTag.deleted_at.is_(None))
        .order_by(ProductTag.id.desc()).limit(limit)
    )).scalars().all()
    return {"rows": [tag_out(t) for t in rows], "total": total, "shown": len(rows), "limit": limit}


async def product_summaries(
    session: AsyncSession,
    *,
    q: str = "",
    page: int = 1,
    per: int = 30,
) -> dict:
    page = max(1, int(page or 1))
    per = min(100, max(1, int(per or 30)))
    base = select(Product.id).where(Product.deleted_at.is_(None))
    query = (q or "").strip()
    if query:
        like = f"%{query}%"
        base = base.where(or_(
            Product.name.ilike(like),
            Product.external_id.ilike(like),
            Product.id.in_(select(ProductTag.product_id).where(
                ProductTag.deleted_at.is_(None), or_(
                    ProductTag.code.ilike(like), ProductTag.doc_id.ilike(like),
                    ProductTag.imei1.ilike(like), ProductTag.imei2.ilike(like)))),
        ))
    total = int((await session.execute(
        select(func.count()).select_from(base.subquery())
    )).scalar() or 0)
    rows = (await session.execute(
        select(
            Product,
            func.count(ProductTag.id),
            func.count(ProductTag.id).filter(ProductTag.doc_id.isnot(None)),
        )
        .outerjoin(ProductTag, (ProductTag.product_id == Product.id) & ProductTag.deleted_at.is_(None))
        .where(Product.id.in_(base))
        .group_by(Product.id)
        .order_by(Product.name, Product.id)
        .offset((page - 1) * per).limit(per)
    )).all()
    return {
        "rows": [{
            "id": product.id,
            "name": product.name,
            "external_id": product.external_id,
            "unit": product.unit,
            "tag_count": int(tag_count or 0),
            "doc_count": int(doc_count or 0),
        } for product, tag_count, doc_count in rows],
        "total": total,
        "page": page,
        "per": per,
        "pages": max(1, (total + per - 1) // per),
    }
