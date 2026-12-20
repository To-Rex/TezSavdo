"""Tovar galereyasi: bitta tovarga bir nechta rasm.

Asosiy rasm AVVALGI joyida qoladi — `products.image_updated_at` + asosiy fayllar (`apps/product/images.py`): kassa
(`/sync/catalog` `thumb_url`), MXManager, mijoz ilovasi `image_url`, platforma rasmlari, ommaviy qidiruv — hammasi
shu bitta rasmni oladi va ularning hech biri o'zgarmaydi. Galereya shuning USTIGA quriladi:

- qo'shimcha rasm — `product_images` yozuvi + MinIO `products/{tenant}/{product}/g/{id}/{large|thumb|card}.webp`
  (o'sha konveyer: EXIF, WEBP, uch o'lcham); public manzil
  `/api/v1/mobile/companies/{tenant}/products/{product}/images/{id}?size=…&v=…`;
- tovarda asosiy rasm bo'lmasa, birinchi qo'shilgan rasm asosiy bo'ladi (avvalgi yuklash yo'li bilan);
- «asosiy qilish» / birinchi o'ringa surish — rasm fayllari asosiy joyga ko'chadi (versiya o'zgaradi → kassa va
  ilovalar keshi yangilanadi), eski asosiy rasm galereyaga tushadi;
- asosiy rasm o'chirilsa galereyadagi birinchisi asosiy bo'ladi — rasmlari bor tovar rasmsiz qolmaydi;
- bitta tovarga ko'pi bilan `MAX_IMAGES` ta rasm (asosiy bilan), bir xil rasm ikki marta qo'yilmaydi (sha1);
- kassa va MXManager galereyani `/sync/catalog` tovar qatoridagi `images` dan oladi (`sync_items` — faqat
  qo'shimcha rasmi bor tovarda; qatorning `image_url` / `thumb_url` i o'zgarmagan). Qo'shimcha rasm o'zgarsa tovar
  qatori ham «o'zgardi» bo'ladi (`_touch`) — delta va realtime hodisa.

Funksiyalar commit qilmaydi — chaqiruvchi commit qiladi. Xato — HTTPException (o'zbekcha).
"""
from __future__ import annotations

import asyncio
import hashlib
import io
from datetime import datetime, timedelta
from typing import Iterable, Optional

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.product import images
from apps.product.models import ProductImage

MAX_IMAGES = 10                       # asosiy rasm bilan birga
MAIN_ID = 0                           # ro'yxat va tartibda asosiy rasmning belgisi
IMAGE_PATH = "/api/v1/mobile/companies/{tenant_id}/products/{product_id}/images/{image_id}"
LIMIT_ERR = f"Bitta tovarga ko'pi bilan {MAX_IMAGES} ta rasm qo'yiladi — avval keraksizini olib tashlang"
DUPLICATE_ERR = "Bu rasm tovarda allaqachon bor"


# ---------- kalit va manzillar ----------
def object_key(tenant_id: int, product_id: int, image_id: int, size: str) -> str:
    return f"products/{tenant_id}/{product_id}/g/{image_id}/{size}.webp"


def extra_url(tenant_id: Optional[int], product_id: int, image_id: int, at: Optional[datetime], size: str = "large",
              base: Optional[str] = None) -> Optional[str]:
    """Qo'shimcha rasm manzili (public). Tenant noma'lum — None."""
    if tenant_id is None:
        return None
    base = images.public_base() if base is None else base
    path = IMAGE_PATH.format(tenant_id=tenant_id, product_id=product_id, image_id=image_id)
    return f"{base}{path}?size={size}&v={images.version_of(at) or 0}"


def _urls(tenant_id: Optional[int], product_id: int, row, base: Optional[str]) -> dict:
    at = row.created_at
    return {"image_url": extra_url(tenant_id, product_id, row.id, at, "card", base),
            "image_large_url": extra_url(tenant_id, product_id, row.id, at, "large", base),
            "thumb_url": extra_url(tenant_id, product_id, row.id, at, "thumb", base)}


def public_items(tenant_id: Optional[int], product_id: int, image_updated_at: Optional[datetime],
                 extra_rows: Iterable = (), base: Optional[str] = None) -> list[dict]:
    """Mijoz ilovasi uchun tovarning HAMMA rasmlari, tartibda (birinchisi — asosiy): `image_url` (400×400 karta),
    `image_large_url` (≤1200 px), `thumb_url` (300×300). Rasm yo'q — bo'sh ro'yxat."""
    out: list[dict] = []
    if image_updated_at and tenant_id is not None:
        large, thumb = images.image_urls(tenant_id, product_id, image_updated_at, base)
        out.append({"id": MAIN_ID, "image_url": images.card_url(tenant_id, product_id, image_updated_at, base),
                    "image_large_url": large, "thumb_url": thumb})
    if tenant_id is not None:
        for row in extra_rows:
            item = _urls(tenant_id, product_id, row, base)
            item["id"] = row.id
            out.append(item)
    return out


def sync_items(tenant_id: Optional[int], product_id: int, image_updated_at: Optional[datetime],
               extra_rows: Iterable = (), base: Optional[str] = None) -> Optional[list[dict]]:
    """`/sync/catalog` tovar qatoridagi `images` (kassa, MXManager): tovarning HAMMA rasmlari tartibda, birinchisi —
    asosiy. FAQAT qo'shimcha rasmi bor tovarda; bitta rasmli yoki rasmsiz tovarda None — uning rasmi avvalgidek
    qatorning `image_url` / `thumb_url` ida (katalog javobi og'irlashmaydi). Har biri: `image_url` (katta, ≤1200 px)
    va `thumb_url` (300×300) — qatorning o'z maydonlari bilan bir xil ma'noda."""
    extra = list(extra_rows)
    if not extra or tenant_id is None:
        return None
    out: list[dict] = []
    if image_updated_at:
        large, thumb = images.image_urls(tenant_id, product_id, image_updated_at, base)
        out.append({"image_url": large, "thumb_url": thumb})
    for row in extra:
        out.append({"image_url": extra_url(tenant_id, product_id, row.id, row.created_at, "large", base),
                    "thumb_url": extra_url(tenant_id, product_id, row.id, row.created_at, "thumb", base)})
    return out


# ---------- o'qish ----------
async def rows(session: AsyncSession, product_id: int) -> list[ProductImage]:
    """Tovarning qo'shimcha rasmlari, tartibda."""
    return list((await session.execute(
        select(ProductImage).where(ProductImage.product_id == product_id, ProductImage.deleted_at.is_(None))
        .order_by(ProductImage.position, ProductImage.id))).scalars().all())


async def for_products(session: AsyncSession, product_ids: Iterable[int]) -> dict[int, list]:
    """{tovar id: qo'shimcha rasmlari (tartibda)} — faqat rasmi borlar. Qatorlar yengil (`id`, `product_id`,
    `created_at`) — manzil qurishga yetarli, sessiya yopilgach ham ishlatiladi."""
    ids = list({int(i) for i in product_ids})
    out: dict[int, list] = {}
    if not ids:
        return out
    for row in (await session.execute(
            select(ProductImage.id, ProductImage.product_id, ProductImage.created_at)
            .where(ProductImage.product_id.in_(ids), ProductImage.deleted_at.is_(None))
            .order_by(ProductImage.product_id, ProductImage.position, ProductImage.id))).all():
        out.setdefault(row.product_id, []).append(row)
    return out


async def safe_for_products(session: AsyncSession, product_ids: Iterable[int]) -> dict[int, list]:
    """`for_products`, lekin xatosi chaqiruvchini buzmaydi (mijoz katalogi kabi muhim yo'llar uchun): so'rov savepoint
    ichida — jadval hali yo'q bo'lsa ham asosiy tranzaksiya yaroqli qoladi va katalog galereyasiz ketadi."""
    ids = list(product_ids)
    if not ids:
        return {}
    try:
        async with session.begin_nested():
            return await for_products(session, ids)
    except Exception:  # noqa: BLE001
        return {}


async def counts(session: AsyncSession, product_ids: Iterable[int]) -> dict[int, int]:
    """{tovar id: qo'shimcha rasmlar soni} — faqat rasmi borlar (admin ro'yxatidagi nishon)."""
    ids = list({int(i) for i in product_ids})
    if not ids:
        return {}
    got = (await session.execute(
        select(ProductImage.product_id, func.count(ProductImage.id))
        .where(ProductImage.product_id.in_(ids), ProductImage.deleted_at.is_(None))
        .group_by(ProductImage.product_id))).all()
    return {int(pid): int(n) for pid, n in got}


async def safe_counts(session: AsyncSession, product_ids: Iterable[int]) -> dict[int, int]:
    """`counts`, lekin xatosi sahifani buzmaydi (savepoint ichida) — ro'yxat nishonsiz chiqadi."""
    ids = list(product_ids)
    if not ids:
        return {}
    try:
        async with session.begin_nested():
            return await counts(session, ids)
    except Exception:  # noqa: BLE001
        return {}


async def state(session: AsyncSession, tenant_id: Optional[int], product, base: Optional[str] = None) -> dict:
    """Tovar galereyasining to'liq holati (admin panel va xodim API): asosiy rasm (`id` = 0) va qo'shimchalar."""
    extra = await rows(session, product.id)
    items: list[dict] = []
    main_at = getattr(product, "image_updated_at", None)
    if main_at is not None and tenant_id is not None:
        large, thumb = images.image_urls(tenant_id, product.id, main_at, base)
        items.append({"id": MAIN_ID, "main": True, "image_url": large, "thumb_url": thumb,
                      "card_url": images.card_url(tenant_id, product.id, main_at, base),
                      "width": None, "height": None, "size_kb": None, "uploaded_by": None,
                      "created_at": main_at.isoformat(timespec="seconds")})
    for row in extra:
        u = _urls(tenant_id, product.id, row, base)
        items.append({"id": row.id, "main": False, "image_url": u["image_large_url"], "thumb_url": u["thumb_url"],
                      "card_url": u["image_url"], "width": row.width or None, "height": row.height or None,
                      "size_kb": round(row.size_bytes / 1024) if row.size_bytes else None,
                      "uploaded_by": row.uploaded_by,
                      "created_at": row.created_at.isoformat(timespec="seconds") if row.created_at else None})
    return {"product_id": product.id, "max": MAX_IMAGES, "count": len(items), "can_add": len(items) < MAX_IMAGES,
            "has_main": main_at is not None, "items": items}


async def fetch(tenant_id: int, product_id: int, image_id: int, size: str) -> Optional[bytes]:
    """Qo'shimcha rasm baytlari (public manzil uchun); yo'q — None."""
    if size not in images.SIZES or image_id <= 0:
        return None
    try:
        return await asyncio.to_thread(images.store().get, object_key(tenant_id, product_id, image_id, size))
    except Exception:  # noqa: BLE001
        return None


# ---------- ichki: fayllar ----------
def _sha1(data: bytes) -> str:
    return hashlib.sha1(data).hexdigest()


def _dims(large: bytes) -> tuple[int, int]:
    from PIL import Image
    try:
        with Image.open(io.BytesIO(large)) as im:
            return im.size
    except Exception:  # noqa: BLE001
        return 0, 0


def _small_from_large(large: bytes) -> dict[str, bytes]:
    """Yo'qolgan thumbnail / kartani katta rasmdan qayta yasash."""
    files, _meta = images.process(large)
    return {"thumb": files["thumb"], "card": files["card"]}


async def _complete(files: dict[str, Optional[bytes]]) -> Optional[dict[str, bytes]]:
    """Uch o'lcham to'liq bo'lsin: katta rasm yo'q — None; kichiklari yo'q bo'lsa kattasidan yasaladi."""
    large = files.get("large")
    if not large:
        return None
    if not files.get("thumb") or not files.get("card"):
        try:
            small = await asyncio.to_thread(_small_from_large, large)
        except Exception:  # noqa: BLE001
            return None
        files = {**files, "thumb": files.get("thumb") or small["thumb"], "card": files.get("card") or small["card"]}
    return {size: files[size] for size in images.SIZES}          # type: ignore[misc]


async def _row_files(tenant_id: int, product_id: int, image_id: int) -> Optional[dict[str, bytes]]:
    got: dict[str, Optional[bytes]] = {}
    for size in images.SIZES:
        got[size] = await fetch(tenant_id, product_id, image_id, size)
    return await _complete(got)


async def _main_files(tenant_id: int, product_id: int) -> Optional[dict[str, bytes]]:
    got: dict[str, Optional[bytes]] = {}
    for size in images.SIZES:
        got[size] = await images.fetch(tenant_id, product_id, size)
    return await _complete(got)


async def _drop_files(tenant_id: int, product_id: int, image_id: int) -> None:
    for size in images.SIZES:
        try:
            await asyncio.to_thread(images.store().delete, object_key(tenant_id, product_id, image_id, size))
        except Exception:  # noqa: BLE001 — ombordagi fayl yo'q bo'lsa ham yozuv yopiladi
            pass


def _next_version(previous: Optional[datetime]) -> datetime:
    """Asosiy rasmning yangi versiyasi: manzildagi `v` (soniya) albatta o'zgarsin — bir soniya ichida ikki marta
    almashtirilsa ham brauzer va ilova eski rasmni keshdan bermasin."""
    at = datetime.now().replace(microsecond=0)
    if previous is not None and at <= previous:
        at = previous.replace(microsecond=0) + timedelta(seconds=1)
    return at


async def _row(session: AsyncSession, product_id: int, image_id: int) -> ProductImage:
    row = (await session.execute(
        select(ProductImage).where(ProductImage.id == image_id, ProductImage.product_id == product_id,
                                   ProductImage.deleted_at.is_(None)))).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Rasm topilmadi — sahifani yangilang")
    return row


async def _store_row(session: AsyncSession, tenant_id: int, product, files: dict[str, bytes], *, position: int,
                     by: str = "", image_hash: Optional[str] = None) -> ProductImage:
    """Tayyor (WEBP) fayllardan yangi galereya yozuvi. Omborga yozilmasa yozuv ham qolmaydi (502)."""
    width, height = await asyncio.to_thread(_dims, files["large"])
    row = ProductImage(product_id=product.id, position=position, width=width, height=height,
                       size_bytes=len(files["large"]), image_hash=image_hash or _sha1(files["large"]),
                       uploaded_by=(by or "")[:150] or None)
    session.add(row)
    await session.flush()
    try:
        for size in images.SIZES:
            await asyncio.to_thread(images.store().put, object_key(tenant_id, product.id, row.id, size), files[size], "image/webp")
    except Exception as e:  # noqa: BLE001 — MinIO yo'q / ulanmadi
        await _drop_files(tenant_id, product.id, row.id)
        await session.delete(row)
        await session.flush()
        raise HTTPException(status_code=502, detail=f"Rasm omboriga yozilmadi: {str(e)[:160]}")
    return row


async def hashes(session: AsyncSession, tenant_id: int, product) -> set[str]:
    """Tovardagi rasmlarning xeshlari (asosiy rasm bilan) — takrorni aniqlash uchun. Bir nechta rasm ketma-ket
    qo'shilganda bir marta olinib `add(..., seen=…)` ga beriladi."""
    seen = {r.image_hash for r in await rows(session, product.id) if r.image_hash}
    if getattr(product, "image_updated_at", None) is not None:
        large = await images.fetch(tenant_id, product.id, "large")
        if large:
            seen.add(_sha1(large))
    return seen


async def _total(session: AsyncSession, product) -> int:
    extra = (await session.execute(
        select(func.count(ProductImage.id)).where(ProductImage.product_id == product.id,
                                                  ProductImage.deleted_at.is_(None)))).scalar() or 0
    return int(extra) + (1 if getattr(product, "image_updated_at", None) is not None else 0)


async def _next_position(session: AsyncSession, product_id: int) -> int:
    top = (await session.execute(
        select(func.max(ProductImage.position)).where(ProductImage.product_id == product_id,
                                                      ProductImage.deleted_at.is_(None)))).scalar()
    return int(top or 0) + 1


def _touch(product) -> None:
    """Qo'shimcha rasm qo'shildi / olindi / joyi o'zgardi: tovar qatori ham «o'zgardi» bo'ladi — `/sync/catalog`
    deltasi shu tovarni (yangi `images` bilan) qaytaradi va realtime `products` hodisasi ketadi, kassa va
    MXManager galereyani shu zahoti oladi. Asosiy rasm almashganda buni `image_updated_at` o'zi qiladi."""
    try:
        product.updated_at = datetime.now()
    except Exception:  # noqa: BLE001 — ORM bo'lmagan obyekt (test dublyori)
        pass


# ---------- yozish ----------
async def add(session: AsyncSession, tenant_id: int, product, data: bytes, *, by: str = "",
              seen: Optional[set[str]] = None) -> dict:
    """Tovarga yana bitta rasm (xom baytlar — yuklangan fayl yoki internetdan olingan): tovarda asosiy rasm bo'lmasa
    shu rasm asosiy bo'ladi, bo'lsa galereyaga qo'shiladi. Qaytadi: `images.save_product_image` metasi + `main`
    (asosiy bo'ldimi), `id` (asosiy — 0). Chegara va takror — 400."""
    if await _total(session, product) >= MAX_IMAGES:
        raise HTTPException(status_code=400, detail=LIMIT_ERR)
    files, meta = await images.process_async(data)
    return await add_files(session, tenant_id, product, files, by=by, seen=seen, meta=meta)


async def add_files(session: AsyncSession, tenant_id: int, product, files: dict[str, bytes], *, by: str = "",
                    seen: Optional[set[str]] = None, meta: Optional[dict] = None) -> dict:
    """`add`, lekin tayyor (WEBP: large / thumb / card) fayllar bilan — platforma rasmi nusxasi qayta siqilmaydi."""
    if await _total(session, product) >= MAX_IMAGES:
        raise HTTPException(status_code=400, detail=LIMIT_ERR)
    if seen is None:
        seen = await hashes(session, tenant_id, product)
    image_hash = _sha1(files["large"])
    if image_hash in seen:
        raise HTTPException(status_code=400, detail=DUPLICATE_ERR)
    out = dict(meta or {})
    if not out:
        width, height = await asyncio.to_thread(_dims, files["large"])
        out = {"width": width, "height": height, "source_bytes": len(files["large"]), "format": "WEBP",
               "large_bytes": len(files["large"]), "thumb_bytes": len(files["thumb"]), "card_bytes": len(files["card"])}
    out.update(uploaded_by=by, large_kb=round(len(files["large"]) / 1024), thumb_kb=round(len(files["thumb"]) / 1024))
    if getattr(product, "image_updated_at", None) is None:
        await _put_main(tenant_id, product, files)                 # tovarning birinchi rasmi — asosiy
        out.update(main=True, id=MAIN_ID)
    else:
        row = await _store_row(session, tenant_id, product, files, by=by, image_hash=image_hash,
                               position=await _next_position(session, product.id))
        out.update(main=False, id=row.id)
        _touch(product)
    seen.add(image_hash)
    return out


async def _put_main(tenant_id: int, product, files: dict[str, bytes]) -> None:
    """Tayyor fayllarni asosiy rasm joyiga yozadi (`images.save_product_image` ning saqlash qismi: uch o'lcham,
    `image_updated_at` — yangi versiya, platforma rasmlari indeksi)."""
    try:
        for size in images.SIZES:
            await asyncio.to_thread(images.store().put, images.object_key(tenant_id, product.id, size), files[size], "image/webp")
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"Rasm omboriga yozilmadi: {str(e)[:160]}")
    product.image_updated_at = _next_version(getattr(product, "image_updated_at", None))
    try:
        from apps.product import image_pool
        await image_pool.on_saved(tenant_id, product, files["large"])
    except Exception:  # noqa: BLE001 — indeks xatosi rasmni buzmaydi
        pass


async def _promote(session: AsyncSession, tenant_id: int, product, row: ProductImage, *, keep_old: bool) -> Optional[ProductImage]:
    """Galereyadagi rasmni asosiy qiladi. `keep_old` — hozirgi asosiy rasm galereyaga (shu rasm o'rniga) tushadi.
    Qaytadi: galereyaga tushgan eski asosiy rasm yozuvi (bo'lmasa None)."""
    new_files = await _row_files(tenant_id, product.id, row.id)
    if new_files is None:
        raise HTTPException(status_code=404, detail="Rasm fayli omborda topilmadi — uni olib tashlab qayta yuklang")
    demoted: Optional[ProductImage] = None
    if keep_old and getattr(product, "image_updated_at", None) is not None:
        old_files = await _main_files(tenant_id, product.id)
        if old_files is not None:
            demoted = await _store_row(session, tenant_id, product, old_files, position=row.position)
    try:
        await _put_main(tenant_id, product, new_files)
    except HTTPException:
        if demoted is not None:
            await _drop_files(tenant_id, product.id, demoted.id)
        raise
    await _drop_files(tenant_id, product.id, row.id)
    row.deleted_at = datetime.now()
    from apps.product import models_data as product_models
    await product_models.reconcile_product(session, product,
                                          remap=(row.id, demoted.id if demoted is not None else None))
    return demoted


async def remove(session: AsyncSession, tenant_id: int, product, image_id: int) -> None:
    """Rasmni olib tashlash: `image_id` 0 — asosiy rasm (`remove_main`), aks holda galereyadagi rasm."""
    if int(image_id) == MAIN_ID:
        if not await remove_main(session, tenant_id, product):
            raise HTTPException(status_code=404, detail="Tovarda rasm yo'q")
        return
    row = await _row(session, product.id, int(image_id))
    await _drop_files(tenant_id, product.id, row.id)
    row.deleted_at = datetime.now()
    _touch(product)
    from apps.product import models_data as product_models
    await product_models.reconcile_product(session, product)


async def remove_main(session: AsyncSession, tenant_id: int, product) -> bool:
    """Asosiy rasmni olib tashlash. Galereyada rasm bo'lsa birinchisi asosiy bo'ladi (tovar rasmsiz qolmaydi);
    bo'lmasa — avvalgidek `images.delete_product_image`. Qaytadi: asosiy rasm bor edimi."""
    had = getattr(product, "image_updated_at", None) is not None
    extra = await rows(session, product.id)
    if not extra:
        result = await images.delete_product_image(tenant_id, product)
        from apps.product import models_data as product_models
        await product_models.reconcile_product(session, product)
        return result
    await _promote(session, tenant_id, product, extra[0], keep_old=False)
    from apps.product import models_data as product_models
    await product_models.reconcile_product(session, product)
    return had


async def reorder(session: AsyncSession, tenant_id: int, product, ids: Iterable[int]) -> Optional[ProductImage]:
    """Rasmlar tartibi: `ids` — yangi tartibdagi id lar (0 — asosiy rasm). Birinchi turgan rasm asosiy bo'ladi:
    fayllari asosiy joyga ko'chadi, eski asosiy rasm o'z o'rniga galereyaga tushadi. Notanish id lar tashlanadi,
    aytilmaganlari avvalgi tartibida oxiriga qo'shiladi (boshqa oynada o'zgargan ro'yxat ham xato bermaydi).

    Qaytadi: galereyaga tushgan eski asosiy rasm yozuvi (asosiy rasm almashmagan bo'lsa — None). Rang
    bog'lanishi shu qator id siga ko'chadi (`product_dialog`)."""
    current = await rows(session, product.id)
    by_id = {r.id: r for r in current}
    has_main = getattr(product, "image_updated_at", None) is not None
    known = ([MAIN_ID] if has_main else []) + [r.id for r in current]
    order: list[int] = []
    for raw in ids:
        try:
            i = int(raw)
        except (TypeError, ValueError):
            continue
        if i in known and i not in order:
            order.append(i)
    if not order:
        raise HTTPException(status_code=400, detail="Tartib bo'sh — rasmlar ro'yxatini yuboring")
    order += [i for i in known if i not in order]
    demoted: Optional[ProductImage] = None
    if order[0] != MAIN_ID:
        demoted = await _promote(session, tenant_id, product, by_id.pop(order[0]), keep_old=has_main)
        rest: list[int] = []
        for i in order[1:]:
            if i == MAIN_ID:
                if demoted is not None:
                    by_id[demoted.id] = demoted
                    rest.append(demoted.id)
            else:
                rest.append(i)
    else:
        rest = order[1:]
    for position, i in enumerate(rest, start=1):
        by_id[i].position = position
    _touch(product)
    from apps.product import models_data as product_models
    await product_models.reconcile_product(session, product)
    return demoted


async def make_main(session: AsyncSession, tenant_id: int, product, image_id: int) -> Optional[ProductImage]:
    """Galereyadagi rasmni asosiy qilish — birinchi o'ringa suriladi, qolganlarining tartibi saqlanadi.
    Qaytadi: galereyaga tushgan eski asosiy rasm yozuvi (None — asosiy rasm yo'q edi)."""
    row = await _row(session, product.id, int(image_id))
    others = [r.id for r in await rows(session, product.id) if r.id != row.id]
    return await reorder(session, tenant_id, product, [row.id, MAIN_ID, *others])
