"""Platforma rasmlari — bir kompaniya yuklagan tovar rasmi shu shtrix-kodli tovari bor boshqa kompaniyalarga taklif
qilinadi (platforma egasining qarori). Mahalliy tovarlar uchun eng aniq va bepul manba: rasm — aynan shu tovarniki.

Qanday ishlaydi:
- MARKAZIY bazada indeks (`shared_product_images`): shtrix-kod → qaysi kompaniya, qaysi tovar, nomi, rasm versiyasi,
  rasm xeshi. Tenant bazalari alohida bo'lgani uchun qidiruv shu indeksdan — bitta SQL.
- Indeks o'zi yangilanadi: `images.save_product_image` / `delete_product_image` hook'lari (`on_saved`/`on_deleted`),
  va `sync_all()` — hamma kompaniyani bir aylanib chiqadi (startup'da fonda, kuniga bir marta; SUPERADMIN tugmasi) —
  avval yuklangan rasmlar va keyin qo'shilgan shtrix-kodlar ham kiradi.
- Faqat HAQIQIY shtrix-kodlar (EAN/UPC) ulashiladi: do'konning ichki kodlari (`2…` — tarozi/ichki) har do'konda har
  xil tovarni bildiradi, shuning uchun indeksga kirmaydi.
- Nima ulashiladi: rasm, tovar nomi, shtrix-kod. Narx, qoldiq va manba kompaniya nomi boshqalarga ko'rinmaydi
  (rasm `/retail-admin/products/pool-image/{id}/…` orqali beriladi — manzilda kompaniya raqami yo'q).
- Har kompaniya o'z rasmlarini ulashishni o'chira oladi (`image_pool_tenants.share = false`) — standart: yoqilgan.
- Qo'yish — manba fayllarining nusxasi (`apply`): qayta siqish yo'q, tarmoq yo'q. Nusxa ham indeksga kiradi (xeshi
  bir xil — takror ko'rsatilmaydi), manba keyin rasmini o'chirsa ham boshqalar foydalana oladi.
- Shtrix-kod mos, lekin tovar nomlari umuman o'xshamasa (kod noto'g'ri biriktirilgan bo'lishi mumkin) — AUTO vazifada
  ham o'zi qo'yilmaydi, tasdiq kutadi (`AUTO_SCORE`).
"""
from __future__ import annotations

import asyncio
import hashlib
import io
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import Boolean, DateTime, Index, Integer, String, Text, UniqueConstraint, func, select, text
from sqlalchemy.orm import Mapped, mapped_column

from apps.product import images
from config import tenancy
from config.tasks import spawn
from config.tenancy import ControlBase

SOURCE_NAME = "Platforma (boshqa do‘kon)"
LICENSE = "Platformadagi boshqa do‘kon yuklagan rasm"
MAX_CANDIDATES = 4
AUTO_SCORE = 0.4                    # nomlar shundan kam o'xshasa — avtomatik qo'yilmaydi
LOCK_KEY = 85014404766547           # pg_try_advisory_lock: sync_all bir vaqtda bitta jarayonda
SYNC_EVERY = timedelta(hours=20)
URL = "/retail-admin/products/pool-image/{id}/{size}"


class SharedProductImage(ControlBase):
    __tablename__ = "shared_product_images"
    __table_args__ = (UniqueConstraint("barcode", "tenant_id", "product_id", name="uq_shared_product_images"),
                      Index("ix_shared_product_images_tenant_product", "tenant_id", "product_id"))

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    barcode: Mapped[str] = mapped_column(String(20), nullable=False, index=True)       # bosh nollarsiz
    tenant_id: Mapped[int] = mapped_column(Integer, nullable=False)
    product_id: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False, default="")
    version: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)       # products.image_updated_at
    hash: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)             # `large` fayl xeshi (bor bo'lsa)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)


class ImagePoolTenant(ControlBase):
    """Kompaniya sozlamasi: o'z rasmlarini boshqalarga taklif qilish (qator yo'q — yoqilgan)."""
    __tablename__ = "image_pool_tenants"

    tenant_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    share: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class ImagePoolState(ControlBase):
    __tablename__ = "image_pool_state"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    synced_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    tenants: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    images: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    message: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)


NOT_OPTED_OUT = "tenant_id NOT IN (SELECT tenant_id FROM image_pool_tenants WHERE share = false)"


# ======================= SHTRIX-KOD =======================
def canon(code) -> str:
    """Ulashsa bo'ladigan shtrix-kodning yagona yozuvi (bosh nollarsiz) yoki "" — ichki/noto'g'ri kod.
    Ichki kodlar: 13 xonali `2…` (tarozi/do'kon ichki) va 8 xonali `2…`; ular platformada yagona emas."""
    c = "".join(ch for ch in str(code or "") if ch.isdigit())
    if len(c) not in (8, 12, 13, 14) or (c.startswith("2") and len(c) in (8, 13)) or (c.startswith("02") and len(c) == 14):
        return ""
    bare = c.lstrip("0")
    return bare if len(bare) >= 6 else ""


def canons(barcodes) -> list[str]:
    out: list[str] = []
    for b in barcodes or ():
        c = canon(b)
        if c and c not in out:
            out.append(c)
    return out[:12]


# ======================= INDEKSNI YURITISH =======================
async def register(tenant_id: int, product_id: int, name: str, barcodes, version: Optional[datetime], image_hash: Optional[str] = None) -> int:
    """Tovar rasmini indeksga yozadi (shu tovarning avvalgi yozuvlari almashtiriladi). Qaytadi: yozilgan kodlar soni."""
    codes = canons(barcodes)
    async with tenancy.control_engine.begin() as conn:
        await conn.execute(text("DELETE FROM shared_product_images WHERE tenant_id = :t AND product_id = :p"),
                           {"t": tenant_id, "p": product_id})
        for c in codes:
            await conn.execute(text(
                "INSERT INTO shared_product_images (barcode, tenant_id, product_id, name, version, hash, created_at) "
                "VALUES (:b, :t, :p, :n, :v, :h, :now) ON CONFLICT ON CONSTRAINT uq_shared_product_images DO NOTHING"),
                {"b": c, "t": tenant_id, "p": product_id, "n": (name or "")[:500], "v": version, "h": image_hash, "now": datetime.now()})
    return len(codes)


async def unregister(tenant_id: int, product_id: int) -> None:
    async with tenancy.control_engine.begin() as conn:
        await conn.execute(text("DELETE FROM shared_product_images WHERE tenant_id = :t AND product_id = :p"),
                           {"t": tenant_id, "p": product_id})


async def _barcodes_of(product) -> Optional[list[str]]:
    """Tovarning shtrix-kodlari (o'z sessiyasi orqali); sessiyasiz obyekt (test qo'g'irchog'i) — None."""
    from sqlalchemy.ext.asyncio import async_object_session

    from apps.product.models import ProductBarcode
    session = async_object_session(product)
    if session is None:
        return None
    return [b for (b,) in (await session.execute(select(ProductBarcode.barcode).where(ProductBarcode.product_id == product.id))).all() if b]


async def on_saved(tenant_id: int, product, large: Optional[bytes] = None, image_hash: Optional[str] = None) -> None:
    """`images.save_product_image` dan keyin: rasm indeksga. Xatosi yuklashni buzmaydi (chaqiruvchi yutadi)."""
    barcodes = await _barcodes_of(product)
    if barcodes is None:
        return
    if image_hash is None and large:
        image_hash = hashlib.sha1(large).hexdigest()
    await register(tenant_id, product.id, product.name or "", barcodes, product.image_updated_at, image_hash)


async def on_deleted(tenant_id: int, product) -> None:
    from sqlalchemy.ext.asyncio import async_object_session
    if async_object_session(product) is not None:
        await unregister(tenant_id, product.id)


async def sync_tenant(tenant_id: int) -> int:
    """Bitta kompaniyaning rasmli tovarlarini indeks bilan tenglashtiradi (qo'shadi, eskirganini o'chiradi; xesh saqlanadi)."""
    from apps.product.models import Product, ProductBarcode
    async with tenancy.tenant_session(tenant_id) as s:
        rows = (await s.execute(
            select(Product.id, Product.name, Product.image_updated_at, ProductBarcode.barcode)
            .join(ProductBarcode, ProductBarcode.product_id == Product.id)
            .where(Product.deleted_at.is_(None), Product.image_updated_at.is_not(None)))).all()
    want: dict[tuple[str, int], tuple[str, Optional[datetime]]] = {}
    for pid, name, version, barcode in rows:
        c = canon(barcode)
        if c:
            want[(c, pid)] = ((name or "")[:500], version)
    async with tenancy.control_engine.begin() as conn:
        have = {(b, p): (i, n, v) for i, b, p, n, v in (await conn.execute(text(
            "SELECT id, barcode, product_id, name, version FROM shared_product_images WHERE tenant_id = :t"), {"t": tenant_id})).all()}
        gone = [have[k][0] for k in have if k not in want]
        if gone:
            await conn.execute(text("DELETE FROM shared_product_images WHERE id = ANY(:ids)"), {"ids": gone})
        new = [{"b": b, "t": tenant_id, "p": p, "n": n, "v": v, "now": datetime.now()} for (b, p), (n, v) in want.items() if (b, p) not in have]
        if new:
            await conn.execute(text(
                "INSERT INTO shared_product_images (barcode, tenant_id, product_id, name, version, created_at) "
                "VALUES (:b, :t, :p, :n, :v, :now) ON CONFLICT ON CONSTRAINT uq_shared_product_images DO NOTHING"), new)
        changed = [{"i": have[k][0], "n": n, "v": v} for k, (n, v) in want.items() if k in have and (have[k][1], have[k][2]) != (n, v)]
        for row in changed:
            # rasm almashgan (versiya boshqa) — eski xesh endi to'g'ri emas
            await conn.execute(text("UPDATE shared_product_images SET name = :n, hash = CASE WHEN version IS DISTINCT FROM :v THEN NULL ELSE hash END, "
                                    "version = :v WHERE id = :i"), row)
    return len(want)


async def sync_all(force: bool = False) -> dict:
    """Hamma faol kompaniya bo'yicha indeksni tenglashtiradi. `force=False` — oxirgisi yaqinda bo'lgan bo'lsa o'tkazadi."""
    async with tenancy.control_engine.connect() as conn:
        conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
        await conn.execute(text("INSERT INTO image_pool_state (id, tenants, images) VALUES (1, 0, 0) ON CONFLICT (id) DO NOTHING"))
        last = (await conn.execute(text("SELECT synced_at FROM image_pool_state WHERE id = 1"))).scalar()
        if not force and last is not None and datetime.now() - last < SYNC_EVERY:
            return {"status": "FRESH", "tenants": 0, "images": 0}
        if not (await conn.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": LOCK_KEY})).scalar():
            return {"status": "BUSY", "tenants": 0, "images": 0}
        try:
            done = total = 0
            failed: list[str] = []
            for t in await tenancy.list_tenants():
                try:
                    total += await sync_tenant(t.id)
                    done += 1
                except Exception as e:  # noqa: BLE001 — bitta kompaniya bazasi yiqiq bo'lsa qolganlari davom etadi
                    failed.append(f"#{t.id}: {str(e).splitlines()[0][:60] if str(e) else type(e).__name__}")
            await conn.execute(text("UPDATE image_pool_state SET synced_at = :now, tenants = :t, images = :i, message = :m WHERE id = 1"),
                               {"now": datetime.now(), "t": done, "i": total, "m": ("; ".join(failed)[:300] or None)})
            return {"status": "OK", "tenants": done, "images": total, "failed": failed}
        finally:
            try:
                await conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": LOCK_KEY})
            except Exception:  # noqa: BLE001
                pass


async def _sync_logged(delay: float) -> None:
    try:
        await asyncio.sleep(delay)
        res = await sync_all()
        if res["status"] == "OK":
            print(f"[+] Platforma rasmlari indeksi: {res['tenants']} kompaniya, {res['images']} yozuv")
    except Exception as e:  # noqa: BLE001 — startup'ni to'xtatmaydi
        print(f"[!] Platforma rasmlari indeksini yangilab bo'lmadi: {e}")


def schedule_sync(delay: float = 45.0) -> "asyncio.Task[None]":
    """Startup'da fonda (kechikib): avval yuklangan rasmlar ham indeksga kiradi."""
    return spawn(_sync_logged(delay), name="image-pool-sync")


# ======================= KOMPANIYA SOZLAMASI =======================
async def sharing(tenant_id: int) -> bool:
    async with tenancy.control_session() as s:
        row = await s.get(ImagePoolTenant, tenant_id)
    return row is None or bool(row.share)


async def set_sharing(tenant_id: int, share: bool, by: str) -> None:
    async with tenancy.control_session() as s:
        row = await s.get(ImagePoolTenant, tenant_id)
        if row is None:
            row = ImagePoolTenant(tenant_id=tenant_id)
            s.add(row)
        row.share, row.updated_by, row.updated_at = bool(share), (by or "")[:100], datetime.now()
        await s.commit()


# ======================= QIDIRUV =======================
def _candidate(row, score: Optional[float] = None) -> dict:
    c = {"source": "platform", "source_name": SOURCE_NAME, "barcode": row.barcode, "name": row.name or "", "brand": "",
         "quantity": "", "image_url": URL.format(id=row.id, size="large"), "thumb_url": URL.format(id=row.id, size="thumb"),
         "license": LICENSE, "pool_id": row.id, "match": "BARCODE"}
    if score is not None:
        c["score"] = score
    return c


async def lookup(tenant_id: Optional[int], barcodes, name: str = "") -> list[dict]:
    """Boshqa kompaniyalar shu shtrix-kod(lar)ga yuklagan rasmlar — nomzodlar (yangi rasm oldinda, bir xil rasm bitta).
    `name` berilsa har nomzodga `score` — tovar nomlari qanchalik o'xshashligi (0..1)."""
    codes = canons(barcodes)
    if not codes or tenant_id is None:
        return []
    async with tenancy.control_session() as s:
        rows = (await s.execute(text(
            "SELECT id, barcode, tenant_id, product_id, name, version, hash FROM shared_product_images "
            f"WHERE barcode = ANY(:codes) AND tenant_id <> :t AND {NOT_OPTED_OUT} "
            "ORDER BY version DESC NULLS LAST, id DESC LIMIT 24"), {"codes": codes, "t": tenant_id})).all()
    tokens = None
    if name and name.strip():
        from apps.product import image_search
        tokens = image_search.parse_name(name)
    out, seen = [], set()
    for r in rows:
        key = r.hash or f"{r.tenant_id}:{r.product_id}"
        if key in seen:
            continue
        seen.add(key)
        score = None
        if tokens:
            from apps.product import image_search
            score = image_search.name_similarity(tokens, r.name or "")
        out.append(_candidate(r, score))
        if len(out) >= MAX_CANDIDATES:
            break
    if tokens:
        out.sort(key=lambda c: -(c.get("score") or 0))
    return out


async def matching(tenant_id: int, barcodes) -> set[str]:
    """Berilgan kodlardan qaysilariga (yagona yozuvda) boshqa kompaniyalarda rasm bor."""
    codes = sorted({c for c in (canon(b) for b in barcodes) if c})
    found: set[str] = set()
    async with tenancy.control_session() as s:
        for i in range(0, len(codes), 5000):
            rows = (await s.execute(text(
                f"SELECT DISTINCT barcode FROM shared_product_images WHERE barcode = ANY(:codes) AND tenant_id <> :t AND {NOT_OPTED_OUT}"),
                {"codes": codes[i:i + 5000], "t": tenant_id})).all()
            found.update(r[0] for r in rows)
    return found


async def stats(tenant_id: Optional[int]) -> dict:
    """Karta uchun: boshqalar ulashgan rasmlar soni, shu kompaniyaning ulushi, oxirgi tenglashtirish."""
    async with tenancy.control_session() as s:
        others = int((await s.execute(text(
            f"SELECT count(DISTINCT (tenant_id, product_id)) FROM shared_product_images WHERE tenant_id <> :t AND {NOT_OPTED_OUT}"),
            {"t": tenant_id if tenant_id is not None else -1})).scalar() or 0)
        mine = int((await s.execute(text("SELECT count(DISTINCT product_id) FROM shared_product_images WHERE tenant_id = :t"),
                                    {"t": tenant_id if tenant_id is not None else -1})).scalar() or 0)
        state = await s.get(ImagePoolState, 1)
        total = int((await s.execute(select(func.count()).select_from(SharedProductImage))).scalar() or 0)
    return {"others": others, "mine": mine, "total": total, "synced_at": state.synced_at if state else None,
            "tenants": state.tenants if state else 0, "message": (state.message or "") if state else ""}


# ======================= RASMNI OLISH / QO'YISH =======================
async def _row(pool_id: int):
    async with tenancy.control_session() as s:
        return (await s.execute(text(
            f"SELECT id, barcode, tenant_id, product_id, name, version, hash FROM shared_product_images WHERE id = :i AND {NOT_OPTED_OUT}"),
            {"i": pool_id})).first()


async def fetch(pool_id: int, size: str) -> Optional[bytes]:
    """Nomzod rasmi baytlari (admin ko'rishi uchun). Manba fayli yo'qolgan bo'lsa yozuv indeksdan chiqariladi."""
    row = await _row(pool_id)
    if row is None or size not in images.SIZES:
        return None
    data = await images.fetch(row.tenant_id, row.product_id, size)
    if data is None and size == "large":
        await unregister(row.tenant_id, row.product_id)
    return data


async def source_files(pool_id: int):
    """Platformadagi rasmning yozuvi va fayllari (large / thumb / card) — `apply` va galereyaga qo'shish uchun.
    Xato — ValueError (o'zbekcha); manba fayli yo'qolgan bo'lsa yozuv indeksdan chiqariladi."""
    row = await _row(pool_id)
    if row is None:
        raise ValueError("Bu rasm endi mavjud emas (egasi o'chirgan yoki ulashishni to'xtatgan)")
    files: dict[str, bytes] = {}
    for size in images.SIZES:
        data = await images.fetch(row.tenant_id, row.product_id, size)
        if data is None:
            if size == "large":
                await unregister(row.tenant_id, row.product_id)
            raise ValueError("Manba rasmi topilmadi — boshqa nomzodni tanlang")
        files[size] = data
    return row, files


async def apply(tenant_id: int, product, pool_id: int, by: str = "") -> dict:
    """Platformadagi rasmni tovarga qo'yadi — manba fayllarining nusxasi. Chaqiruvchi commit qiladi.
    Xato — ValueError (o'zbekcha). Qaytadi: meta (`save_product_image` kabi: width, height, large_kb …)."""
    row, files = await source_files(pool_id)
    try:
        for size in images.SIZES:
            await asyncio.to_thread(images.store().put, images.object_key(tenant_id, product.id, size), files[size], "image/webp")
    except Exception as e:  # noqa: BLE001
        raise ValueError(f"Rasm omboriga yozilmadi: {str(e)[:160]}")
    product.image_updated_at = datetime.now().replace(microsecond=0)

    def dims() -> tuple[int, int]:
        from PIL import Image
        with Image.open(io.BytesIO(files["large"])) as im:
            return im.size
    try:
        width, height = await asyncio.to_thread(dims)
    except Exception:  # noqa: BLE001
        width = height = 0
    image_hash = row.hash or hashlib.sha1(files["large"]).hexdigest()
    try:
        await on_saved(tenant_id, product, image_hash=image_hash)
        if not row.hash:
            async with tenancy.control_engine.begin() as conn:      # manba yozuviga ham xesh — nusxa bilan takror ko'rinmasin
                await conn.execute(text("UPDATE shared_product_images SET hash = :h WHERE tenant_id = :t AND product_id = :p AND hash IS NULL"),
                                   {"h": image_hash, "t": row.tenant_id, "p": row.product_id})
    except Exception:  # noqa: BLE001 — indeks xatosi qo'yishni buzmaydi
        pass
    return {"width": width, "height": height, "large_bytes": len(files["large"]), "thumb_bytes": len(files["thumb"]),
            "card_bytes": len(files["card"]), "large_kb": round(len(files["large"]) / 1024),
            "thumb_kb": round(len(files["thumb"]) / 1024), "uploaded_by": by, "source_bytes": len(files["large"]), "format": "WEBP"}
