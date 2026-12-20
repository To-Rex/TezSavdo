"""Mahalliy rasm bazasi — Open Food / Beauty / Products / Pet Food Facts'ning rasmiy to'liq eksportidan qurilgan
indeks (MARKAZIY bazada, hamma kompaniya uchun umumiy). Rasm qidiruvini tez va cheklovsiz qiladi.

Nega kerak: Open Food Facts API limiti — tovar o'qish 15 so'rov/daqiqa, qidiruv 10 so'rov/daqiqa (IP bo'yicha), va
hujjatida «bir necha yuzdan ko'p tovar kerak bo'lsa — ma'lumotni CSV fayl qilib yuklab oling» deyilgan. 13 ming
tovarli katalogni API orqali tekshirish soatlab ketadi va IP bloklanishi mumkin. Bu modul o'sha eksportni
(`…/data/en.<baza>.org.products.csv.gz`) bir marta yuklab, faqat rasmi bor tovarlarning kerakli ustunlarini
(`off_products`: shtrix-kod, nom, brend, miqdor, rasm yo'li) saqlaydi. Shundan keyin:
- shtrix-kod bo'yicha qidiruv — bitta SQL (tarmoqsiz, limitsiz);
- nom bo'yicha qidiruv — to'liq matnli indeks: lotin va kirill yozuvi birga, so'z o'zagi bo'yicha, bir nechta urinish.

Baza yuklanmagan bo'lsa hech narsa o'zgarmaydi — qidiruv avvalgidek API orqali ishlaydi (`ready()` False).

Yuklash — ALOHIDA JARAYON (`python -m apps.product.off_index`): ~1.5 GB arxiv oqim bilan o'qiladi (diskka yozilmaydi),
qatorlar `off_products_load` ga COPY qilinadi, indekslar qurilgach bitta tranzaksiyada almashtiriladi — eski baza
yuklash tugaguncha ishlab turadi, xato bo'lsa o'zgarmaydi. Holat `off_index_state` da (bitta qator): admin sahifa
shundan o'qiydi. Bir vaqtda bitta yuklash (advisory lock). Rasmlar CC BY-SA, manzillari o'sha ruxsat etilgan hostlar.
"""
from __future__ import annotations

import asyncio
import gzip
import io
import os
import re
import sys
import time
import urllib.request
from datetime import datetime, timedelta
from typing import Callable, Iterator, Optional

from sqlalchemy import BigInteger, Boolean, DateTime, Index, Integer, String, Text, select, text
from sqlalchemy.orm import Mapped, mapped_column

from apps.product import image_lookup
from config import tenancy
from config.tenancy import ControlBase

# (kalit, nom, eksport manzili, rasm hosti)
SOURCES: tuple[tuple[str, str, str, str], ...] = (
    ("off", "Open Food Facts", "https://static.openfoodfacts.org/data/en.openfoodfacts.org.products.csv.gz", "images.openfoodfacts.org"),
    ("obf", "Open Beauty Facts", "https://static.openbeautyfacts.org/data/en.openbeautyfacts.org.products.csv.gz", "images.openbeautyfacts.org"),
    ("opf", "Open Products Facts", "https://static.openproductsfacts.org/data/en.openproductsfacts.org.products.csv.gz", "images.openproductsfacts.org"),
    ("opff", "Open Pet Food Facts", "https://static.openpetfoodfacts.org/data/en.openpetfoodfacts.org.products.csv.gz", "images.openpetfoodfacts.org"),
)
SOURCE_NAMES = {key: name for key, name, _u, _h in SOURCES}
SOURCE_IDS = {"off": "openfoodfacts", "obf": "openbeautyfacts", "opf": "openproductsfacts", "opff": "openpetfoodfacts"}
IMAGE_BASE = {key: f"https://{host}/images/products/" for key, _n, _u, host in SOURCES}
SOURCE_ORDER = {key: i for i, (key, *_rest) in enumerate(SOURCES)}

FTS = "to_tsvector('simple', coalesce(name,'') || ' ' || coalesce(brands,''))"
BATCH = 20000
LOCK_KEY = 85014404766546          # pg_try_advisory_lock: bir vaqtda bitta yuklash (boshqa modullarnikidan farqli)
STALE_AFTER = timedelta(minutes=5)
MIN_ROWS = 500_000                 # asosiy manba bundan kam qator bersa (uzilgan yuklab olish) — eski baza almashtirilmaydi
CACHE_SECONDS = 20.0
NAME_LIMIT = 80
# Admin sahifadagi ogohlantirish uchun (to'liq yuklashda o'lchangan taxminiy qiymatlar)
SIZE_HINT = "0.7 GB"
TIME_HINT = "odatda 5–10 daqiqa"


class OffProduct(ControlBase):
    """Ochiq bazadagi rasmli tovar: faqat qidiruvga kerakli ustunlar. `img` — `…/images/products/` dan keyingi yo'l."""
    __tablename__ = "off_products"
    __table_args__ = (Index("ix_off_products_fts", text(FTS), postgresql_using="gin"),)

    code: Mapped[str] = mapped_column(String(20), primary_key=True)
    src: Mapped[str] = mapped_column(String(4), primary_key=True)
    name: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    brands: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    quantity: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    img: Mapped[str] = mapped_column(Text, nullable=False)


class OffIndexState(ControlBase):
    """Mahalliy rasm bazasining holati — bitta qator (id = 1)."""
    __tablename__ = "off_index_state"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="NONE")      # NONE | RUNNING | READY | FAILED
    rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)                 # bazadagi (tayyor) qatorlar
    loaded: Mapped[int] = mapped_column(Integer, nullable=False, default=0)               # joriy yuklashda o'qilgan qatorlar
    bytes_done: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    bytes_total: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    cancel: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    heartbeat_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)      # oxirgi MUVAFFAQIYATLI yuklash
    started_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    message: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)


# ======================= HOLAT =======================
_cache: dict = {"key": None, "at": 0.0, "value": None}


def invalidate() -> None:
    _cache.update(key=None, at=0.0, value=None)


async def status(force: bool = False) -> dict:
    """Baza holati (20 soniya keshlanadi): `ready` — qidiruvda ishlatsa bo'ladi; `running`/`stale` — yuklash ketmoqda /
    to'xtab qolgan. Jadval yo'q yoki baza javob bermasa — `ready=False` (qidiruv API orqali ishlayveradi)."""
    key = str(tenancy.control_engine.url)
    if not force and _cache["key"] == key and time.monotonic() - _cache["at"] < CACHE_SECONDS:
        return _cache["value"]
    value = {"status": "NONE", "rows": 0, "loaded": 0, "ready": False, "running": False, "stale": False, "percent": 0,
             "bytes_done": 0, "bytes_total": 0, "started_at": None, "finished_at": None, "message": "", "started_by": ""}
    try:
        async with tenancy.control_session() as s:
            st = await s.get(OffIndexState, 1)
        if st is not None:
            last = st.heartbeat_at or st.started_at
            stale = st.status == "RUNNING" and (last is None or datetime.now() - last > STALE_AFTER)
            value.update(status=st.status, rows=st.rows, loaded=st.loaded, ready=st.rows > 0,
                         running=st.status == "RUNNING" and not stale, stale=stale,
                         bytes_done=st.bytes_done, bytes_total=st.bytes_total,
                         percent=round(st.bytes_done * 100 / st.bytes_total, 1) if st.bytes_total else 0,
                         started_at=st.started_at, finished_at=st.finished_at, message=st.message or "",
                         started_by=st.started_by or "")
    except Exception:  # noqa: BLE001 — jadval hali yo'q / baza band: API yo'li ishlaydi
        pass
    _cache.update(key=key, at=time.monotonic(), value=value)
    return value


async def ready() -> bool:
    return bool((await status())["ready"])


# ======================= QIDIRUV =======================
def _candidate(src: str, code: str, name, brands, quantity, img: str) -> Optional[dict]:
    image = IMAGE_BASE[src] + img if "://" not in img else img
    if not image_lookup.allowed_image_url(image):
        return None
    return {"source": SOURCE_IDS[src], "source_name": SOURCE_NAMES[src], "barcode": code,
            "name": (name or "").strip(), "brand": (brands or "").strip(), "quantity": (quantity or "").strip(),
            "image_url": image, "thumb_url": image.replace(".400.", ".200.") if ".400." in image else image,
            "license": image_lookup.LICENSE}


def code_variants(code: str) -> list[str]:
    """Bitta shtrix-kodning bazada uchrashi mumkin yozuvlari. Manba kodlarni 8 yoki 13 xonaga (GTIN-14 — 14) nol bilan
    to'ldirib saqlaydi; kassadagi kod bosh nolli yoki nolsiz bo'lishi mumkin."""
    bare = code.lstrip("0") or code
    out = []
    for v in (code, bare, bare.zfill(8), bare.zfill(12), bare.zfill(13), bare.zfill(14)):
        if v not in out:
            out.append(v)
    return out


async def by_barcodes(barcodes: list[str]) -> list[dict]:
    """Shtrix-kodlar bo'yicha nomzodlar (`image_lookup.lookup` nomzodi bilan bir xil shaklda) — bitta SQL."""
    codes: list[str] = []
    for b in barcodes:
        c = image_lookup.normalize_barcode(b)
        if len(c) >= 8 and c not in codes:
            codes.append(c)
    codes = codes[:image_lookup.MAX_BARCODES]
    if not codes:
        return []
    wanted = {v: i for i, c in enumerate(codes) for v in code_variants(c)}
    async with tenancy.control_session() as s:
        rows = (await s.execute(select(OffProduct).where(OffProduct.code.in_(list(wanted))))).scalars().all()
    rows.sort(key=lambda r: (wanted.get(r.code, 99), SOURCE_ORDER.get(r.src, 9)))
    out, seen = [], set()
    for r in rows:
        c = _candidate(r.src, r.code, r.name, r.brands, r.quantity, r.img)
        if c and c["image_url"] not in seen:
            seen.add(c["image_url"])
            out.append(c)
    return out


_WORD = re.compile(r"[0-9a-zа-яёўқғҳ]+")


def _lexemes(form: str) -> str:
    """Bitta so'z shakli → tsquery bo'lagi: uzun so'z o'zagi prefiks bilan (`княжеск:*`), defisli — «kitkat | (kit & kat)»."""
    parts = _WORD.findall(form.lower())
    if not parts:
        return ""

    def one(w: str) -> str:
        if len(w) >= 6:
            return w[:-2] + ":*"
        return (w[:-1] + ":*") if len(w) == 5 else w
    if len(parts) == 1:
        return one(parts[0])
    return f"({one(''.join(parts))} | ({' & '.join(one(p) for p in parts)}))"


def _group(forms: list[str]) -> str:
    seen: list[str] = []
    for f in forms:
        for v in (f, f.replace("ё", "е")):
            lx = _lexemes(v)
            if lx and lx not in seen:
                seen.append(lx)
    return "(" + " | ".join(seen) + ")" if seen else ""


async def by_name(tokens: list, limit: int = NAME_LIMIT) -> list[dict]:
    """Nom bo'yicha xom nomzodlar (baholash `image_search` da). `tokens` — `image_search.parse_name` natijasi.
    Avval hamma o'ziga xos so'z (brend, nom) birga uchragan tovarlar; kam bo'lsa — brendi uchraganlar. Har so'z
    lotin va kirill yozuvida, o'zagi bo'yicha qidiriladi; tartib — nechta so'z mos kelganiga qarab."""
    specific = [t for t in tokens if not t.generic][:5]
    if not specific:
        return []
    groups = [g for g in (_group([t.orig, t.ru, t.en]) for t in specific) if g]
    brands = [g for g in (_group([t.orig, t.ru, t.en]) for t in specific if t.brand) if g]
    rank = [g for g in (_group([t.ru, t.en] if not t.unit else [t.ru]) for t in tokens) if g]
    if not groups:
        return []
    # 1) hamma o'ziga xos so'z birga; 2) faqat brend (qolgan so'zlar tartibga ta'sir qiladi). Brendsiz natija kerak
    #    emas — baholashda baribir tushib qoladi.
    attempts = list(dict.fromkeys((" & ".join(groups), "(" + " | ".join(brands or groups[:1]) + ")")))
    sql = text(f"SELECT src, code, name, brands, quantity, img FROM off_products "
               f"WHERE {FTS} @@ to_tsquery('simple', :q) "
               f"ORDER BY ts_rank({FTS}, to_tsquery('simple', :r)) DESC LIMIT :n")
    out: list[dict] = []
    async with tenancy.control_session() as s:
        await s.execute(text("SET LOCAL statement_timeout = '4s'"))
        for q in attempts:
            try:
                rows = (await s.execute(sql, {"q": q, "r": " | ".join(rank or groups), "n": limit})).all()
            except Exception:  # noqa: BLE001 — juda umumiy so'z (vaqt chegarasi): bu urinish tashlab ketiladi
                await s.rollback()
                break
            for src, code, name, brands, quantity, img in rows:
                c = _candidate(src, code, name, brands, quantity, img)
                if c:
                    c["source"] += "-name"
                    c["source_name"] += " (nom bo‘yicha)"
                    c["title"] = " ".join(x for x in (c["name"], c["brand"], c["quantity"]) if x)
                    c["page_url"] = f"https://world.{IMAGE_BASE[src].split('images.')[1].split('/')[0]}/product/{code}"
                    out.append(c)
            if len(out) >= 8:
                break
    return out


# ======================= YUKLASH (alohida jarayon) =======================
class _Counting:
    """Oqimdan o'qilgan (siqilgan) baytlarni sanaydi — jarayon foizi uchun."""

    def __init__(self, raw):
        self.raw, self.n = raw, 0

    def read(self, size=-1):
        data = self.raw.read(size)
        self.n += len(data)
        return data

    def readable(self):
        return True

    def close(self):
        try:
            self.raw.close()
        except Exception:  # noqa: BLE001
            pass


def open_url(url: str):
    """(oqim, hajm) — testlar `load(opener=…)` bilan almashtiradi."""
    req = urllib.request.Request(url, headers={"User-Agent": image_lookup.USER_AGENT})
    resp = urllib.request.urlopen(req, timeout=90)  # noqa: S310 — manzillar SOURCES dan, https
    return resp, int(resp.headers.get("Content-Length") or 0)


def parse_rows(fileobj, src: str) -> Iterator[tuple]:
    """Eksport (gzip, TAB bilan ajratilgan) → (code, src, name, brands, quantity, img). Faqat rasmi shu manba hostida
    bo'lgan va shtrix-kodi 8–14 raqamli qatorlar. Ustunlar sarlavhadan topiladi (tartibi o'zgarsa ham ishlaydi)."""
    stream = io.TextIOWrapper(gzip.GzipFile(fileobj=fileobj), encoding="utf-8", errors="replace", newline="\n")
    header = stream.readline().rstrip("\r\n").split("\t")
    try:
        i_code, i_name, i_img = (header.index(c) for c in ("code", "product_name", "image_url"))
    except ValueError:
        raise ValueError("Eksport fayli kutilgan ko'rinishda emas (ustunlar topilmadi)")
    # Brend va miqdor hamma eksportda ham bo'lavermaydi (kosmetika/boshqa bazalarda `brands` yo'q) — bo'lmasa bo'sh
    i_brand = next((header.index(c) for c in ("brands", "brands_en", "brands_tags") if c in header), None)
    i_qty = header.index("quantity") if "quantity" in header else None
    need = max(i for i in (i_code, i_name, i_qty, i_brand, i_img) if i is not None) + 1
    base = IMAGE_BASE[src]
    for line in stream:
        f = line.split("\t", need)
        if len(f) < need:
            continue
        img = f[i_img].strip()
        if not img.startswith(base) or img.startswith(base + "invalid"):
            continue
        code = f[i_code].strip()
        if not code.isdigit() or not 8 <= len(code) <= 14:
            continue
        clean = lambda v, n: v.replace("\x00", "").strip()[:n] or None   # noqa: E731
        yield (code, src, clean(f[i_name], 300), clean(f[i_brand], 200) if i_brand is not None else None,
               clean(f[i_qty], 80) if i_qty is not None else None, img[len(base):][:300])


async def _set_state(conn, **values) -> None:
    cols = ", ".join(f"{k} = :{k}" for k in values)
    await conn.execute(text(f"UPDATE off_index_state SET {cols} WHERE id = 1"), values)


async def _ensure_state(conn) -> None:
    await conn.execute(text("INSERT INTO off_index_state (id, status, rows, loaded, bytes_done, bytes_total, cancel) "
                            "VALUES (1, 'NONE', 0, 0, 0, 0, false) ON CONFLICT (id) DO NOTHING"))


async def load(*, sources: Optional[tuple] = None, opener: Optional[Callable] = None, min_rows: int = 0, by: str = "") -> dict:
    """Eksportlarni yuklab `off_products` ni yangilaydi. Qaytadi: {"status", "rows", "message"}.
    Asosiy manba (ro'yxatdagi birinchisi) yuklanmasa — FAILED, eski baza o'zgarmaydi; qo'shimcha manba xatosi faqat
    xabarda. `min_rows` — asosiy manbadan kutilgan eng kam qator (uzilgan yuklab olishdan himoya)."""
    sources = sources or SOURCES
    opener = opener or open_url
    invalidate()
    async with tenancy.control_engine.connect() as conn:
        conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
        raw = (await conn.get_raw_connection()).driver_connection
        if not (await conn.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": LOCK_KEY})).scalar():
            return {"status": "BUSY", "rows": 0, "message": "Boshqa yuklash ketmoqda"}
        notes: list[str] = []
        total = 0
        try:
            await conn.execute(text("SET statement_timeout = 0"))
            await _ensure_state(conn)
            await _set_state(conn, status="RUNNING", loaded=0, bytes_done=0, bytes_total=0, cancel=False,
                             started_at=datetime.now(), heartbeat_at=datetime.now(), message="Boshlanmoqda…",
                             **({"started_by": by} if by else {}))
            await conn.execute(text("DROP TABLE IF EXISTS off_products_load"))
            await conn.execute(text("CREATE TABLE off_products_load (LIKE off_products INCLUDING DEFAULTS)"))
            done_bytes = 0
            for n, (src, name, url, _host) in enumerate(sources):
                count = 0
                try:
                    stream, size = await asyncio.to_thread(opener, url)
                    counter = _Counting(stream)
                    await _set_state(conn, bytes_total=done_bytes + size, message=f"{name}: yuklab olinmoqda…")
                    batch: list[tuple] = []
                    rows = parse_rows(counter, src)
                    while True:
                        batch = await asyncio.to_thread(lambda: [r for _i, r in zip(range(BATCH), rows)])
                        if not batch:
                            break
                        await raw.copy_records_to_table("off_products_load", records=batch,
                                                        columns=["code", "src", "name", "brands", "quantity", "img"])
                        count += len(batch)
                        total += len(batch)
                        await _set_state(conn, loaded=total, bytes_done=done_bytes + counter.n, heartbeat_at=datetime.now(),
                                         message=f"{name}: {count:,} ta tovar".replace(",", " "))
                        if (await conn.execute(text("SELECT cancel FROM off_index_state WHERE id = 1"))).scalar():
                            raise asyncio.CancelledError("cancel")
                    counter.close()
                    done_bytes += size or counter.n
                except asyncio.CancelledError:
                    raise
                except Exception as e:  # noqa: BLE001
                    if n == 0:
                        raise RuntimeError(f"{name}: {str(e)[:200] or type(e).__name__}")
                    notes.append(f"{name} yuklanmadi ({str(e)[:80] or type(e).__name__})")
                    await conn.execute(text("DELETE FROM off_products_load WHERE src = :s"), {"s": src})
                    total -= count
                    continue
                if n == 0 and count < min_rows:
                    raise RuntimeError(f"{name}: atigi {count} ta qator keldi — yuklab olish uzilgan ko'rinadi, baza almashtirilmadi")
                notes.append(f"{name} {count:,}".replace(",", " "))
            await _set_state(conn, message="Indekslar qurilmoqda…", heartbeat_at=datetime.now())
            try:
                await conn.execute(text("ALTER TABLE off_products_load ADD CONSTRAINT off_products_load_pkey PRIMARY KEY (code, src)"))
            except Exception:  # noqa: BLE001 — eksportda takror kod: bittasi qoldiriladi
                await conn.execute(text("DELETE FROM off_products_load a USING off_products_load b "
                                        "WHERE a.code = b.code AND a.src = b.src AND a.ctid < b.ctid"))
                await conn.execute(text("ALTER TABLE off_products_load ADD CONSTRAINT off_products_load_pkey PRIMARY KEY (code, src)"))
            await _set_state(conn, heartbeat_at=datetime.now())
            await conn.execute(text(f"CREATE INDEX off_products_load_fts ON off_products_load USING gin ({FTS})"))
            await conn.execute(text("ANALYZE off_products_load"))
            rows_n = int((await conn.execute(text("SELECT count(*) FROM off_products_load"))).scalar() or 0)
            await raw.execute("BEGIN; DROP TABLE IF EXISTS off_products; "
                              "ALTER TABLE off_products_load RENAME TO off_products; "
                              "ALTER INDEX off_products_load_pkey RENAME TO off_products_pkey; "
                              "ALTER INDEX off_products_load_fts RENAME TO ix_off_products_fts; COMMIT;")
            message = "; ".join(notes)[:500]
            await _set_state(conn, status="READY", rows=rows_n, loaded=rows_n, finished_at=datetime.now(),
                             heartbeat_at=datetime.now(), message=message, cancel=False)
            return {"status": "READY", "rows": rows_n, "message": message}
        except BaseException as e:  # noqa: BLE001 — bekor qilish ham shu yerda: eski baza joyida qoladi
            cancelled = isinstance(e, asyncio.CancelledError)
            message = "Yuklash to'xtatildi — avvalgi baza o'zgarmadi" if cancelled else f"Xato: {str(e)[:400] or type(e).__name__}"
            try:
                await raw.execute("ROLLBACK") if raw.is_in_transaction() else None
                await conn.execute(text("DROP TABLE IF EXISTS off_products_load"))
                had = int((await conn.execute(text("SELECT rows FROM off_index_state WHERE id = 1"))).scalar() or 0)
                await _set_state(conn, status="READY" if had and cancelled else ("FAILED" if not cancelled else "NONE"),
                                 message=message, heartbeat_at=datetime.now(), cancel=False)
            except Exception:  # noqa: BLE001
                pass
            if isinstance(e, (KeyboardInterrupt, SystemExit)):
                raise
            return {"status": "CANCELLED" if cancelled else "FAILED", "rows": 0, "message": message}
        finally:
            invalidate()
            try:
                await conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": LOCK_KEY})
            except Exception:  # noqa: BLE001
                pass


_proc: Optional[asyncio.subprocess.Process] = None


async def _spawn_process(by: str) -> None:
    """Yuklashni alohida jarayonda boshlaydi (CPU va xotira veb-jarayondan tashqarida)."""
    global _proc
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    _proc = await asyncio.create_subprocess_exec(sys.executable, "-m", "apps.product.off_index", by, cwd=root,
                                                 stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)


async def start(by: str) -> None:
    """Admin tugmasi: holatni RUNNING qilib, yuklash jarayonini ishga tushiradi. Ketayotgan bo'lsa — ValueError."""
    st = await status(force=True)
    if st["running"]:
        raise ValueError("Baza hozir yuklanmoqda — tugashini kuting")
    async with tenancy.control_engine.begin() as conn:
        await _ensure_state(conn)
        await _set_state(conn, status="RUNNING", loaded=0, bytes_done=0, bytes_total=0, cancel=False, started_by=by[:100],
                         started_at=datetime.now(), heartbeat_at=datetime.now(), message="Navbatda…")
    invalidate()
    try:
        await _spawn_process(by)
    except Exception as e:  # noqa: BLE001
        async with tenancy.control_engine.begin() as conn:
            await _set_state(conn, status="FAILED", message=f"Jarayon ishga tushmadi: {str(e)[:300]}")
        invalidate()
        raise ValueError(f"Yuklash jarayoni ishga tushmadi: {str(e)[:160]}")


async def request_cancel() -> None:
    async with tenancy.control_engine.begin() as conn:
        await _ensure_state(conn)
        st = (await conn.execute(text("SELECT status, heartbeat_at, rows FROM off_index_state WHERE id = 1"))).one()
        if st[0] == "RUNNING" and (st[1] is None or datetime.now() - st[1] > STALE_AFTER):
            # Jarayon o'lgan (server qayta ishga tushgan) — bayroqni o'qiydigan hech kim yo'q
            await _set_state(conn, status="READY" if st[2] else "NONE", cancel=False,
                             message="Yuklash to'xtab qolgan edi — bekor qilindi")
            await conn.execute(text("DROP TABLE IF EXISTS off_products_load"))      # yarim qolgan yuklash joyni band qilmasin
        else:
            await _set_state(conn, cancel=True)
    invalidate()


def main() -> None:
    try:
        os.nice(10)
    except Exception:  # noqa: BLE001
        pass
    by = sys.argv[1] if len(sys.argv) > 1 else ""

    async def run() -> dict:
        await tenancy.ensure_control_schema()
        return await load(min_rows=MIN_ROWS, by=by)
    result = asyncio.run(run())
    print(f"[off_index] {result['status']}: {result['rows']} qator. {result['message']}")
    sys.exit(0 if result["status"] == "READY" else 1)


if __name__ == "__main__":
    main()
