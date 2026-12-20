"""Kitchen v2 — taom rasmlari (E78–E85), mavjud `apps/product/images.py` konveyeri ustida.

Spec'dagi «presigned storage URL» o'rniga adapter: upload sessiyasi (E78) server manzilini beradi —
`PUT /api/v1/kitchen/v2/images/uploads/{upload_id}/content` (xom baytlar, o'sha Bearer token). Shunda
MinIO/S3 credential yoki ochiq bucket kerak emas; tekshiruv (magic bytes, hajm, SHA-256, decode) va qayta
ishlash (EXIF orientatsiya, metadata strip, WEBP large ≤1200 + thumb 300×300) serverda — `complete` (E80)
sinxron bajaradi va READY/FAILED qaytaradi (worker shart emas).

Ko'rish manzillari imzolangan (HMAC, JWT_SECRET_KEY, 15 daqiqa) — tokensiz `<img>` yuklaydi:
`GET /api/v1/kitchen/v2/images/{id}/content?size=large|thumb&t=<tenant>&exp=<ts>&sig=<hmac>`.
Rasmni taomga biriktirish (E82) — o'sha baytlar tovarning standart rasm o'rniga ham yoziladi
(`products.image_updated_at`) → mijoz ilovasi, admin panel va 1C katalogi bitta rasmni ko'radi.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import secrets
from datetime import timedelta
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from apps.kitchen.v2 import errors as E
from apps.kitchen.v2.models import KitchenImage
from apps.kitchen.v2.schemas import ImageCompleteIn, ImageUploadIn, ProductImageDelete, ProductImagePut
from apps.kitchen.v2.transport import Ctx, bump, check_version, emit, idem_header_dep, idempotent, iso, now_utc, resolve_ctx
from apps.product import images as IMG
from apps.product.models import Product
from apps.user.di import get_current_user_by_token
from apps.user.models import User
from config import tenancy
from config.database import get_async_session
from config.security import JWT_SECRET_KEY

router = APIRouter(dependencies=[Depends(idem_header_dep)])

UPLOAD_TTL = timedelta(minutes=15)
VIEW_TTL = timedelta(minutes=15)
MAX_BYTES = IMG.MAX_UPLOAD_BYTES
PENDING_EXPIRY_DAYS = 7
CONTENT_PATH = "/api/v1/kitchen/v2/images/{image_id}/content"
MAGIC = {"image/jpeg": (b"\xff\xd8\xff",), "image/png": (b"\x89PNG\r\n\x1a\n",), "image/webp": (b"RIFF",)}


def _pending_key(tenant_id: int, upload_id: str) -> str:
    return f"kitchen/uploads/{tenant_id}/{upload_id}"


def _image_key(tenant_id: int, image_id: int, size: str) -> str:
    return f"kitchen/images/{tenant_id}/{image_id}/{size}.webp"


def _sig(tenant_id: int, image_id: int, size: str, exp: int) -> str:
    return hmac.new(JWT_SECRET_KEY.encode(), f"{tenant_id}:{image_id}:{size}:{exp}".encode(), hashlib.sha256).hexdigest()[:40]


def signed_url(tenant_id: int, image_id: int, size: str, *, exp: Optional[int] = None) -> tuple[str, int]:
    exp = exp or int((now_utc() + VIEW_TTL).timestamp())
    return (f"{IMG.public_base()}{CONTENT_PATH.format(image_id=image_id)}?size={size}&t={tenant_id}&exp={exp}&sig={_sig(tenant_id, image_id, size, exp)}", exp)


def image_out(img: KitchenImage, tenant_id: Optional[int]) -> dict:
    out = {"id": img.id, "upload_id": img.upload_id, "branch_id": img.branch_id, "status": img.status, "file_name": img.file_name,
           "content_type": "image/webp" if img.status == "READY" else img.content_type, "size_bytes": img.size_bytes,
           "width": img.width, "height": img.height, "version": img.version, "attached_product_id": img.attached_product_id,
           "original_url": None, "thumbnail_url": None, "expires_at": None, "error_code": img.error_code}
    if img.status == "READY" and tenant_id is not None:
        exp = int((now_utc() + VIEW_TTL).timestamp())
        out["original_url"], _ = signed_url(tenant_id, img.id, "large", exp=exp)
        out["thumbnail_url"], _ = signed_url(tenant_id, img.id, "thumb", exp=exp)
        out["expires_at"] = iso(now_utc() + VIEW_TTL)
    return out


async def _get_image(session: AsyncSession, ctx: Ctx, image_id: int, *, lock: bool = False) -> KitchenImage:
    q = select(KitchenImage).where(KitchenImage.id == image_id, KitchenImage.branch_id == ctx.require_branch(), KitchenImage.status != "DELETED")
    if lock:
        q = q.with_for_update()
    img = (await session.execute(q)).scalar_one_or_none()
    if img is None:
        raise E.not_found("Rasm topilmadi")
    return img


def _store_put(key: str, data: bytes, content_type: str) -> None:
    try:
        IMG.store().put(key, data, content_type)
    except Exception as e:  # noqa: BLE001
        raise E.unavailable("STORAGE_UNAVAILABLE", f"Rasm ombori ishlamayapti: {str(e)[:120]}")


def _store_get(key: str) -> Optional[bytes]:
    try:
        return IMG.store().get(key)
    except Exception as e:  # noqa: BLE001
        raise E.unavailable("STORAGE_UNAVAILABLE", f"Rasm ombori ishlamayapti: {str(e)[:120]}")


def _store_delete(key: str) -> None:
    try:
        IMG.store().delete(key)
    except Exception:  # noqa: BLE001
        pass


# ---------- E78 / E79 / E80 ----------
@router.post("/images/uploads", status_code=201, summary="Rasm upload sessiyasi (E78)")
async def create_upload(
    body: ImageUploadIn, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
):
    """JPEG/PNG/WebP, ≤10 MiB. Javobdagi `upload_url` ga xom baytlarni PUT qiling (o'sha Bearer, `Content-Type`),
    keyin `complete`. Fayl nomi object key bo'lmaydi."""
    ctx = await resolve_ctx(session, user, body.branch_id)
    ctx.require("images.manage")

    async def run(op):
        img = KitchenImage(branch_id=ctx.branch_id, upload_id=f"upload-{secrets.token_urlsafe(16)}", status="PENDING", file_name=body.file_name[:255],
                           content_type=body.content_type, declared_size=body.size_bytes, declared_sha256=body.sha256, uploaded_by=ctx.user_id,
                           expires_at=now_utc() + UPLOAD_TTL, version=1)
        session.add(img)
        await session.flush()
        return 201, {"upload_id": img.upload_id, "image_id": img.id, "status": img.status, "method": "PUT",
                     "upload_url": f"{IMG.public_base()}/api/v1/kitchen/v2/images/uploads/{img.upload_id}/content",
                     "required_headers": {"Content-Type": body.content_type}, "expires_at": iso(img.expires_at), "max_size_bytes": MAX_BYTES}
    return await idempotent(request, session, ctx, body, run, resource=("kitchen_image", lambda p: p["image_id"]))


async def _upload_row(session: AsyncSession, ctx: Ctx, upload_id: str, *, lock: bool = True) -> KitchenImage:
    q = select(KitchenImage).where(KitchenImage.upload_id == upload_id, KitchenImage.branch_id == ctx.require_branch())
    if lock:
        q = q.with_for_update()
    img = (await session.execute(q)).scalar_one_or_none()
    if img is None:
        raise E.not_found("Upload sessiyasi topilmadi")
    return img


@router.put("/images/uploads/{upload_id}/content", status_code=200, summary="Binary faylni yuborish (E79, server adapteri)")
async def put_content(
    upload_id: str, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """Body — xom rasm baytlari (JSON emas). PENDING va muddati o'tmagan sessiya; READY rasm ustiga yozilmaydi.
    Qayta PUT (tarmoq uzilsa) — o'sha pending objectni almashtiradi."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("images.manage")
    img = await _upload_row(session, ctx, upload_id)
    if img.status not in ("PENDING", "FAILED"):
        raise E.conflict("UPLOAD_NOT_PENDING", f"Upload holati {img.status} — qayta yozilmaydi")
    if img.expires_at <= now_utc():
        raise E.conflict("UPLOAD_EXPIRED", "Upload sessiyasi muddati tugadi — yangi sessiya oching")
    ct = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
    if ct and ct != img.content_type:
        raise E.V2Error(415, "IMAGE_TYPE_INVALID", f"Content-Type {ct} sessiyadagi {img.content_type} ga mos emas")
    data = await request.body()
    if len(data) > MAX_BYTES:
        raise E.V2Error(413, "IMAGE_TOO_LARGE", f"Rasm {len(data) // (1024 * 1024)} MB — chegara {MAX_BYTES // (1024 * 1024)} MB")
    if not data:
        raise E.bad("IMAGE_EMPTY", "Bo'sh fayl")
    await asyncio.to_thread(_store_put, _pending_key(ctx.tenant_id, img.upload_id), data, img.content_type)
    img.size_bytes = len(data)
    if img.status == "FAILED":
        img.status, img.error_code = "PENDING", None
        bump(img)
    await session.commit()
    return Response(status_code=200)


@router.post("/images/uploads/{upload_id}/complete", status_code=202, summary="Uploadni yakunlash/tekshirish (E80)")
async def complete_upload(
    upload_id: str, body: ImageCompleteIn, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """Server: object bor-yo'qligi, hajm, SHA-256 (409 IMAGE_CHECKSUM_MISMATCH), magic bytes/decode (415 IMAGE_TYPE_INVALID),
    hajm (413 IMAGE_TOO_LARGE). EXIF/joylashuv olib tashlanadi, orientatsiya to'g'rilanadi, large+thumbnail WEBP.
    Sinxron: javob READY (yoki FAILED + error_code). Qayta chaqirish yangi rasm yaratmaydi."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("images.manage")

    async def run(op):
        img = await _upload_row(session, ctx, upload_id)
        if img.status == "READY":
            return 202, {"image_id": img.id, "status": img.status, "version": img.version}
        if img.status not in ("PENDING", "PROCESSING", "FAILED"):
            raise E.conflict("UPLOAD_NOT_PENDING", f"Upload holati {img.status}")
        data = await asyncio.to_thread(_store_get, _pending_key(ctx.tenant_id, img.upload_id))
        if data is None:
            raise E.conflict("UPLOAD_CONTENT_MISSING", "Fayl hali yuborilmagan — avval upload_url ga PUT qiling")
        if len(data) > MAX_BYTES:
            raise E.V2Error(413, "IMAGE_TOO_LARGE", "Rasm chegaradan katta")
        if len(data) != body.size_bytes or hashlib.sha256(data).hexdigest() != body.sha256:
            raise E.conflict("IMAGE_CHECKSUM_MISMATCH", "Hajm yoki SHA-256 mos emas — faylni qayta yuboring",
                             {"size_bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()})
        if not any(data.startswith(m) for m in MAGIC.get(img.content_type, ())):
            raise E.V2Error(415, "IMAGE_TYPE_INVALID", "Fayl mazmuni e'lon qilingan turga mos emas (JPEG/PNG/WebP)")
        try:
            files, meta = await IMG.process_async(data)
        except Exception as e:  # noqa: BLE001 — HTTPException 400 (rasm o'qilmadi / tur / piksel)
            raise E.V2Error(415, "IMAGE_TYPE_INVALID", f"Rasm o'qilmadi: {getattr(e, 'detail', str(e))[:160]}")
        for size in IMG.SIZES:
            await asyncio.to_thread(_store_put, _image_key(ctx.tenant_id, img.id, size), files[size], "image/webp")
        await asyncio.to_thread(_store_delete, _pending_key(ctx.tenant_id, img.upload_id))
        img.status, img.error_code = "READY", None
        img.size_bytes, img.width, img.height = meta["large_bytes"], meta["width"], meta["height"]
        img.expires_at = now_utc() + timedelta(days=365 * 10)
        bump(img)
        emit(ctx, session, "image.ready", payload={"image_id": img.id})
        return 202, {"image_id": img.id, "status": img.status, "version": img.version, "width": img.width, "height": img.height}
    try:
        return await idempotent(request, session, ctx, body, run)
    except E.V2Error as exc:
        if exc.code == "IMAGE_TYPE_INVALID":   # savepoint qaytarilgan — FAILED belgisi alohida yoziladi (qayta PUT mumkin)
            await session.execute(update(KitchenImage).where(KitchenImage.upload_id == upload_id, KitchenImage.branch_id == ctx.branch_id,
                                                             KitchenImage.status.in_(("PENDING", "PROCESSING")))
                                  .values(status="FAILED", error_code=exc.code, version=KitchenImage.version + 1))
            await session.commit()
        raise


# ---------- E81 + ko'rish ----------
@router.get("/images/{image_id}", summary="Rasm holati va ko'rish URLlari (E81)")
async def get_image(
    image_id: int,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """PENDING/PROCESSING — URL null; FAILED — error_code; READY — imzolangan URL (15 daqiqa; muddati o'tsa shu API qayta beradi)."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("catalog.read")
    return image_out(await _get_image(session, ctx, image_id), ctx.tenant_id)


@router.get("/images/{image_id}/content", summary="Rasm baytlari (imzolangan URL)", include_in_schema=False)
async def image_content(
    image_id: int, request: Request,
    size: str = Query("thumb", pattern="^(large|thumb)$"), t: int = Query(...), exp: int = Query(...), sig: str = Query(...),
):
    """Tokensiz, imzo va muddat tekshiriladi. `Cache-Control` private, ETag."""
    if exp < int(now_utc().timestamp()) or not hmac.compare_digest(sig, _sig(t, image_id, size, exp)):
        raise E.forbidden("IMAGE_URL_INVALID", "Rasm manzili yaroqsiz yoki muddati tugagan — metadata'ni qayta oling")
    data = await asyncio.to_thread(_store_get, _image_key(t, image_id, size))
    if data is None:
        raise E.not_found("Rasm topilmadi")
    etag = IMG.etag_of(data)
    headers = {"Cache-Control": "private, max-age=900", "ETag": etag, "X-Content-Type-Options": "nosniff"}
    if (request.headers.get("if-none-match") or "").strip() == etag:
        return Response(status_code=304, headers=headers)
    return Response(content=data, media_type="image/webp", headers=headers)


# ---------- E82 / E83 / E84 ----------
async def _product(session: AsyncSession, product_id: int, *, lock: bool = False) -> Product:
    q = select(Product).where(Product.id == product_id, Product.deleted_at.is_(None))
    if lock:
        q = q.with_for_update()
    p = (await session.execute(q)).scalar_one_or_none()
    if p is None:
        raise E.not_found("Taom topilmadi")
    return p


async def _attached(session: AsyncSession, branch_id: int, product_id: int, *, lock: bool = False) -> Optional[KitchenImage]:
    q = select(KitchenImage).where(KitchenImage.attached_product_id == product_id, KitchenImage.branch_id == branch_id, KitchenImage.status == "READY")
    if lock:
        q = q.with_for_update()
    return (await session.execute(q.order_by(KitchenImage.id.desc()).limit(1))).scalar_one_or_none()


def _assoc_out(ctx: Ctx, product: Product, img: Optional[KitchenImage]) -> dict:
    out = {"product_id": product.id, "branch_id": ctx.branch_id, "image_id": img.id if img else None, "version": img.version if img else 0,
           "thumbnail_url": None, "original_url": None, "expires_at": None}
    if img is not None:
        exp = int((now_utc() + VIEW_TTL).timestamp())
        out["thumbnail_url"], _ = signed_url(ctx.tenant_id, img.id, "thumb", exp=exp)
        out["original_url"], _ = signed_url(ctx.tenant_id, img.id, "large", exp=exp)
        out["expires_at"] = iso(now_utc() + VIEW_TTL)
    elif getattr(product, "image_updated_at", None) is not None:   # admin/1C orqali yuklangan standart rasm
        out["thumbnail_url"], out["original_url"] = IMG.image_url(ctx.tenant_id, product.id, product.image_updated_at, "thumb"), IMG.image_url(ctx.tenant_id, product.id, product.image_updated_at, "large")
    return out


@router.put("/products/{product_id}/image", summary="Taomga rasm biriktirish (E82)")
async def attach_image(
    product_id: int, body: ProductImagePut, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
):
    """READY va shu filial rasmi shart (400 IMAGE_NOT_READY / 404). Oldingi biriktirish atomar almashadi (eski binary
    o'chirilmaydi). Rasm tovarning standart rasmiga ham yoziladi — mijoz ilovasi/admin bir xil ko'radi.
    `expected_version` — joriy biriktirish versiyasi (rasm yo'q — 0)."""
    ctx = await resolve_ctx(session, user, body.branch_id)
    ctx.require("images.manage")

    async def run(op):
        product = await _product(session, product_id, lock=True)
        current = await _attached(session, ctx.branch_id, product.id, lock=True)
        cur_version = current.version if current else 0
        if int(body.expected_version) != cur_version:
            raise E.conflict("VERSION_CONFLICT", "Rasm biriktirish yangilangan. Qayta yuklang.", {"current_version": cur_version})
        img = await _get_image(session, ctx, body.image_id, lock=True)
        if img.status != "READY":
            raise E.bad("IMAGE_NOT_READY", f"Rasm holati {img.status} — faqat READY biriktiriladi")
        if img.attached_product_id is not None and img.attached_product_id != product.id:
            raise E.conflict("IMAGE_IN_USE", "Rasm boshqa taomga biriktirilgan", {"product_id": img.attached_product_id})
        if current is not None and current.id != img.id:
            current.attached_product_id = None
            bump(current)
        img.attached_product_id = product.id
        bump(img)
        for size in IMG.SIZES:   # tovarning standart rasm o'rni — mijoz ilovasi/admin uchun
            data = await asyncio.to_thread(_store_get, _image_key(ctx.tenant_id, img.id, size))
            if data is not None:
                await asyncio.to_thread(_store_put, IMG.object_key(ctx.tenant_id, product.id, size), data, "image/webp")
            elif size == "card":   # karta variantidan oldingi yuklama — tovarning eski kartasi qolmasin (yangi `large` dan yasaladi)
                await asyncio.to_thread(_store_delete, IMG.object_key(ctx.tenant_id, product.id, size))
        from datetime import datetime
        product.image_updated_at = datetime.now().replace(microsecond=0)
        emit(ctx, session, "image.ready", payload={"image_id": img.id, "product_id": product.id})
        return 200, _assoc_out(ctx, product, img)
    return await idempotent(request, session, ctx, body, run)


@router.get("/products/{product_id}/image", summary="Taom rasmi (E83)")
async def get_product_image(
    product_id: int,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """Rasmsiz — image_id/thumbnail_url null, version 0 (admin/1C orqali yuklangan standart rasm bo'lsa uning manzili)."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("catalog.read")
    product = await _product(session, product_id)
    return _assoc_out(ctx, product, await _attached(session, ctx.branch_id, product.id))


@router.delete("/products/{product_id}/image", summary="Taomdan rasmni ajratish (E84)")
async def detach_image(
    product_id: int, body: ProductImageDelete, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
):
    """Body bilan DELETE. Binary darhol o'chirilmaydi (rasm qayta biriktirilishi mumkin); tovarning standart rasm o'rni tozalanadi."""
    ctx = await resolve_ctx(session, user, body.branch_id)
    ctx.require("images.manage")

    async def run(op):
        product = await _product(session, product_id, lock=True)
        current = await _attached(session, ctx.branch_id, product.id, lock=True)
        cur_version = current.version if current else 0
        if int(body.expected_version) != cur_version:
            raise E.conflict("VERSION_CONFLICT", "Rasm biriktirish yangilangan. Qayta yuklang.", {"current_version": cur_version})
        version = 0
        if current is not None:
            current.attached_product_id = None
            version = bump(current)
            await IMG.delete_product_image(ctx.tenant_id, product)
        emit(ctx, session, "image.ready", payload={"image_id": None, "product_id": product.id})
        return 200, {"product_id": product.id, "branch_id": ctx.branch_id, "image_id": None, "version": version}
    return await idempotent(request, session, ctx, body, run)


@router.delete("/images/{image_id}", status_code=204, summary="Ishlatilmayotgan rasmni o'chirish (E85)")
async def delete_image(
    image_id: int, body: ProductImageDelete, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
):
    """Biriktirilgan bo'lsa 409 IMAGE_IN_USE. Soft delete (DELETED) + objectlar o'chiriladi. Takror — 204."""
    ctx = await resolve_ctx(session, user, body.branch_id)
    ctx.require("images.manage")

    async def run(op):
        img = (await session.execute(select(KitchenImage).where(KitchenImage.id == image_id, KitchenImage.branch_id == ctx.branch_id).with_for_update())).scalar_one_or_none()
        if img is None:
            raise E.not_found("Rasm topilmadi")
        if img.status == "DELETED":
            return 204, None
        if img.attached_product_id is not None:
            raise E.conflict("IMAGE_IN_USE", "Rasm taomga biriktirilgan — avval ajrating", {"product_id": img.attached_product_id})
        check_version(img, body.expected_version, "rasm")
        for size in IMG.SIZES:
            await asyncio.to_thread(_store_delete, _image_key(ctx.tenant_id, img.id, size))
        await asyncio.to_thread(_store_delete, _pending_key(ctx.tenant_id, img.upload_id))
        img.status = "DELETED"
        img.deleted_at = now_utc().replace(tzinfo=None)
        bump(img)
        return 204, None
    return await idempotent(request, session, ctx, body, run)


__all__ = ["router", "signed_url", "image_out", "PENDING_EXPIRY_DAYS", "tenancy"]
