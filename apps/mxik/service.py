"""Tasnif shablonini (`docs/shablon.xlsx` tuzilmasi) o'qish va markaziy `mxik_codes`
jadvaliga upsert qilish. Ustunlar joyi bo'yicha (A…O) — shablon sarlavhalari 2 qatorli
(1-qator asosiy nomlar, 2-qator «Biriktirilgan»/«Tavsiya» ostidagi ўлчов гуруҳи/бирлиги/қадоқлар);
ma'lumot sarlavhadan keyingi qatorlardan boshlanadi. G ustuni 17 raqamli MXIK kodi bo'lmagan
qator o'tkazib yuboriladi (hisobga olinadi). Kod bo'yicha upsert: bor bo'lsa yangilanadi."""
from __future__ import annotations

import asyncio
import io
import re
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import and_, func, literal_column, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from apps.mxik import translit
from apps.mxik.models import MxikCode

# Shablon ustunlari → jadval ustunlari (0 = A)
COLUMNS = [
    "group_name", "class_name", "position_name", "subposition_name", "brand_name", "attribute_name",
    "code", "name", "barcode", "strict_unit_group", "strict_unit", "strict_packages",
    "recommended_unit_group", "recommended_unit", "benefit_id",
]
HEADER_MARK = "МХИК КОДИ"
_CODE_RE = re.compile(r"^\d{17}$")
BATCH = 500


@dataclass
class ImportResult:
    processed: int = 0
    created: int = 0
    updated: int = 0
    skipped: int = 0
    errors: list[str] = field(default_factory=list)


def _cell(v) -> str | None:
    if v is None:
        return None
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    s = str(v).strip()
    return s or None


def _code(v) -> str | None:
    """17 raqamli kod; Excel raqam qilib saqlagan bo'lsa (bosh nollari yo'qolgan) — 17 gacha to'ldiriladi."""
    if v is None:
        return None
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    s = str(v).strip().replace(" ", "")
    if isinstance(v, int) and len(s) < 17:
        s = s.zfill(17)
    return s if _CODE_RE.match(s) else None


def parse_template(data: bytes) -> tuple[list[dict], ImportResult]:
    """Shablon baytlari → qatorlar (jadval ustunlari bilan) + hisob (skipped/errors)."""
    try:
        import openpyxl  # noqa: WPS433 — faqat import paytida kerak
    except ImportError as e:  # pragma: no cover
        raise RuntimeError("openpyxl o'rnatilmagan") from e
    result = ImportResult()
    try:
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as e:  # noqa: BLE001 — xlsx emas / buzilgan
        result.errors.append(f"Fayl o'qilmadi (xlsx kutiladi): {str(e)[:120]}")
        return [], result
    ws = wb.worksheets[0]
    rows: dict[str, dict] = {}
    header_seen = False
    for r in ws.iter_rows(values_only=True):
        cells = list(r) + [None] * (len(COLUMNS) - len(r))
        if not header_seen:
            if any(isinstance(c, str) and HEADER_MARK in c.upper() for c in cells):
                header_seen = True
            continue
        if all(c is None or str(c).strip() == "" for c in cells[:len(COLUMNS)]):
            continue
        # 2-qator sarlavha (ўлчов гуруҳи…) — kodi yo'q, o'tkazib yuboriladi
        code = _code(cells[6])
        result.processed += 1
        if code is None:
            if any(isinstance(c, str) and c.strip().upper() in ("ЎЛЧОВ ГУРУҲИ", "ЎЛЧОВ БИРЛИГИ", "ҚАДОҚЛАР") for c in cells):
                result.processed -= 1  # sarlavhaning davomi — hisobga kirmaydi
                continue
            result.skipped += 1
            continue
        row = {col: _cell(cells[i]) for i, col in enumerate(COLUMNS)}
        row["code"] = code
        row["name"] = row["name"] or ""
        rows[code] = row  # bitta faylda takror kod — oxirgisi g'olib
    if not header_seen:
        result.errors.append(f"Sarlavha topilmadi: «{HEADER_MARK}» ustuni bo'lgan qator kutiladi")
    return list(rows.values()), result


async def upsert_codes(session: AsyncSession, rows: list[dict], result: ImportResult | None = None) -> ImportResult:
    """Kod bo'yicha upsert; created/updated Postgres'ning xmax hiylasi bilan ajratiladi."""
    result = result or ImportResult()
    now = datetime.now()
    for i in range(0, len(rows), BATCH):
        chunk = [{**r, "created_at": now, "updated_at": now} for r in rows[i:i + BATCH]]
        stmt = pg_insert(MxikCode).values(chunk)
        stmt = stmt.on_conflict_do_update(
            index_elements=[MxikCode.code],
            set_={c: getattr(stmt.excluded, c) for c in COLUMNS if c != "code"} | {"updated_at": now},
        ).returning(literal_column("(xmax = 0)"))
        for (inserted,) in (await session.execute(stmt)).all():
            if inserted:
                result.created += 1
            else:
                result.updated += 1
    return result


async def import_template(session: AsyncSession, data: bytes) -> ImportResult:
    rows, result = await asyncio.to_thread(parse_template, data)  # openpyxl: 440 ming qator, loop bloklanmaydi
    if rows:
        await upsert_codes(session, rows, result)
        await session.commit()
        # Yangi kodlar kelgan: hamma kompaniyaning IKPU'siz tovarlari fonda qayta tekshiriladi
        try:
            from apps.mxik import autofill
            autofill.schedule_sweep("tasnif")
        except Exception as e:  # noqa: BLE001
            print(f"[!] MXIK avto-to'ldirish rejalashtirilmadi: {e}")
    invalidate_count()
    return result


_COUNT_CACHE: list = [0.0, None]  # [vaqt, qiymat] — 440 ming qatorni har sahifada sanamaslik uchun


def invalidate_count() -> None:
    _COUNT_CACHE[0] = 0.0
    _COUNT_CACHE[1] = None


async def count_codes(session: AsyncSession) -> int:
    """Kodlar soni — 60 soniya keshlanadi (import'dan keyin darhol yangilanadi)."""
    import time as _time
    if _COUNT_CACHE[1] is not None and _time.monotonic() - _COUNT_CACHE[0] < 60:
        return _COUNT_CACHE[1]
    value = await _count_codes_db(session)
    _COUNT_CACHE[0] = _time.monotonic()
    _COUNT_CACHE[1] = value
    return value


async def _count_codes_db(session: AsyncSession) -> int:
    return int((await session.execute(select(func.count()).select_from(MxikCode))).scalar() or 0)


_TEXT_COLUMNS = (MxikCode.name, MxikCode.brand_name, MxikCode.position_name, MxikCode.subposition_name)


def _word_condition(word: str):
    """So'z nom / brend / pozitsiya / subpozitsiya ichida — qaysi alifboda yozilgan bo'lsa ham:
    asl so'z bilan birga kirill va lotin ko'rinishlari ham tekshiriladi (OR)."""
    forms = translit.variants(word) or [word]
    return or_(*[col.ilike(f"%{v}%") for v in forms for col in _TEXT_COLUMNS])


def search_filter(q: str):
    """Qidiruv sharti. Raqam: kod boshi yoki shtrix-kod (Tasnif'dagi bosh nollar e'tiborga olinmaydi).
    Matn: har bir so'z nom / brend / pozitsiya / subpozitsiya ichida uchrashi kerak (AND); so'z lotin
    yoki kirillda yozilgani farq qilmaydi («mol go'shti» ham «мол гўшти» ni topadi, «Промеат» — «Promeat» ni)."""
    if q.isdigit():
        conds = [MxikCode.code.like(f"{q}%"), MxikCode.barcode == q]
        bare = q.lstrip("0")
        if bare:
            conds.append(func.ltrim(MxikCode.barcode, "0") == bare)
        return or_(*conds)
    return and_(*[_word_condition(w) for w in q.split()])


async def search_codes(session: AsyncSession, q: str, limit: int = 50) -> list[MxikCode]:
    q = (q or "").strip()
    query = select(MxikCode)
    if q:
        query = query.where(search_filter(q))
    return list((await session.execute(query.order_by(MxikCode.code).limit(limit))).scalars().all())


async def get_code(session: AsyncSession, code: str | None) -> MxikCode | None:
    """Tasnif yozuvi kod bo'yicha (tovar kartasida nomini ko'rsatish uchun)."""
    code = (code or "").strip()
    return await session.get(MxikCode, code) if code else None
