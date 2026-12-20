"""Retail admin — tovar galereyasi: bitta tovarga bir nechta rasm (`apps/product/gallery.py`).

Bo'lim `products` (yo'l `/retail-admin/products/{id}/gallery…`) — ko'rish / yozish huquqi tovarlar bo'limi bilan bir
xil. «Tovarlar» ro'yxatidagi rasm dialogi va tovar kartasi shu yo'llar bilan ishlaydi (umumiy qism
`templates/retail_admin/_product_gallery.html`):

    GET  /products/{id}/gallery                    galereya holati (JSON): asosiy rasm (`id` = 0) + qo'shimchalar
    POST /products/{id}/gallery                    rasm(lar) qo'shish (multipart `files`, bir nechta bo'lishi mumkin)
    POST /products/{id}/gallery/{image_id}/delete  olib tashlash (0 — asosiy: keyingisi asosiy bo'ladi)
    POST /products/{id}/gallery/{image_id}/main    asosiy qilish
    POST /products/{id}/gallery/order              tartib (`ids` — vergul bilan, birinchisi asosiy bo'ladi)

Sahifadagi skript `fetch` bilan chaqiradi (`X-Requested-With: fetch` → JSON javob, sahifa qayta yuklanmaydi); oddiy
forma yuborilsa — avvalgi rasm yo'llari kabi xabar bilan qaytaradi. Asosiy rasmning eski yo'llari
(`/products/{id}/image`, `/image/delete`, `/image-from-url`, `/image-from-pool`) o'z joyida.
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from apps.product import gallery
from apps.product import images as product_images
from apps.retail_admin.di import can_view, can_write, get_admin_user
from apps.retail_admin.routes import READONLY_ERR, _product_image_target, _redirect, _scoped_product
from apps.user.models import User
from config import tenancy
from config.database import get_async_session

router = APIRouter(prefix="/retail-admin", tags=["Retail Admin"], include_in_schema=False)

NO_TENANT_ERR = "Kompaniya aniqlanmadi — yuqoridagi menyudan kompaniyani tanlang"


def _wants_json(request: Request) -> bool:
    headers = request.headers
    return headers.get("x-requested-with", "").lower() == "fetch" or "application/json" in headers.get("accept", "")


def _fail(request: Request, target: str, err: str, status: int = 400):
    if _wants_json(request):
        return JSONResponse({"ok": False, "error": err}, status_code=status)
    return _redirect(target, err=err)


async def _done(request: Request, session: AsyncSession, user: User, product, target: str, msg: str, **more):
    """Amaldan keyingi javob: skriptga — galereyaning yangi holati, formaga — xabar bilan qaytish."""
    if _wants_json(request):
        return JSONResponse({"ok": True, "message": msg, **more, **await _state(session, user, product)})
    return _redirect(target, msg=msg)


async def _state(session: AsyncSession, user: User, product) -> dict:
    data = await gallery.state(session, tenancy.current_tenant_id(), product)
    data["writable"] = bool(can_write(user, "products"))
    data["name"] = product.name or ""
    return data


async def _open(request: Request, session: AsyncSession, user: User, product_id: int, back: str, next_qs: str):
    """Yozuvchi yo'llarning umumiy boshi: (tovar, tenant, qaytish manzili) yoki tayyor xato javobi."""
    target = _product_image_target(product_id, back, next_qs)
    if not can_write(user):
        return None, None, target, _fail(request, target, READONLY_ERR, 403)
    product = await _scoped_product(session, user, product_id)
    if not product:
        return None, None, target, _fail(request, "/products", "Tovar topilmadi", 404)
    tid = tenancy.current_tenant_id()
    if tid is None:
        return None, None, target, _fail(request, target, NO_TENANT_ERR)
    return product, tid, target, None


@router.get("/products/{product_id}/gallery")
async def product_gallery_state(
    product_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Tovar rasmlari ro'yxati (JSON): asosiy rasm (`id` = 0, `main`) va qo'shimchalar tartibda; `max` — chegara,
    `can_add`, `writable`. Hech narsa o'zgarmaydi."""
    if not can_view(user, "products"):
        return JSONResponse({"ok": False, "error": "Ruxsat yo'q"}, status_code=403)
    product = await _scoped_product(session, user, product_id)
    if not product:
        return JSONResponse({"ok": False, "error": "Tovar topilmadi"}, status_code=404)
    return JSONResponse({"ok": True, **await _state(session, user, product)})


@router.post("/products/{product_id}/gallery")
async def product_gallery_add(
    product_id: int,
    request: Request,
    files: list[UploadFile] = File(...),
    back: str = Form(""),
    next: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Tovarga rasm(lar) qo'shish: tovarda asosiy rasm bo'lmasa birinchi fayl asosiy bo'ladi, qolganlari galereyaga.
    Har fayl avvalgi konveyerdan o'tadi (EXIF, WEBP, katta + thumbnail + karta). Yaroqsiz / takror fayl qolganlarini
    to'xtatmaydi — javobda `errors` (fayl nomi bilan). Chegara — tovarga `gallery.MAX_IMAGES` ta rasm."""
    product, tid, target, bad = await _open(request, session, user, product_id, back, next)
    if bad is not None:
        return bad
    seen = await gallery.hashes(session, tid, product)
    added, errors = 0, []
    for upload in files:
        name = (getattr(upload, "filename", "") or "rasm")[:80]
        data = await upload.read(product_images.MAX_UPLOAD_BYTES + 1)
        try:
            await gallery.add(session, tid, product, data, by=user.username, seen=seen)
            added += 1
        except HTTPException as e:
            errors.append(f"{name}: {e.detail}")
            if e.detail == gallery.LIMIT_ERR:
                break                                   # chegaraga yetdi — qolgan fayllar ham sig'maydi
    if not added:
        return _fail(request, target, "Rasm: " + ("; ".join(errors) or "fayl tanlanmagan"))
    await session.commit()
    msg = f"{added} ta rasm qo'shildi" + (f" · qo'shilmadi: {'; '.join(errors)}" if errors else "")
    return await _done(request, session, user, product, target, msg, added=added, errors=errors)


@router.post("/products/{product_id}/gallery/order")
async def product_gallery_order(
    product_id: int,
    request: Request,
    ids: str = Form(...),
    back: str = Form(""),
    next: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Rasmlar tartibini saqlash: `ids` — rasm id lari yangi tartibda, vergul bilan (0 — asosiy rasm). Birinchi
    turgan rasm asosiy bo'ladi (kassa, ilova va katalog shuni ko'rsatadi)."""
    product, tid, target, bad = await _open(request, session, user, product_id, back, next)
    if bad is not None:
        return bad
    try:
        await gallery.reorder(session, tid, product, [x for x in ids.replace(";", ",").split(",") if x.strip()])
    except HTTPException as e:
        return _fail(request, target, f"Rasm: {e.detail}", e.status_code)
    await session.commit()
    return await _done(request, session, user, product, target, "Rasmlar tartibi saqlandi")


@router.post("/products/{product_id}/gallery/{image_id}/main")
async def product_gallery_main(
    product_id: int,
    image_id: int,
    request: Request,
    back: str = Form(""),
    next: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Galereyadagi rasmni asosiy qilish: u birinchi o'ringa o'tadi, avvalgi asosiy rasm galereyada qoladi."""
    product, tid, target, bad = await _open(request, session, user, product_id, back, next)
    if bad is not None:
        return bad
    try:
        await gallery.make_main(session, tid, product, image_id)
    except HTTPException as e:
        return _fail(request, target, f"Rasm: {e.detail}", e.status_code)
    await session.commit()
    return await _done(request, session, user, product, target, "Asosiy rasm almashtirildi")


@router.post("/products/{product_id}/gallery/{image_id}/delete")
async def product_gallery_delete(
    product_id: int,
    image_id: int,
    request: Request,
    back: str = Form(""),
    next: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Tovarning bitta rasmini olib tashlash. `image_id` 0 — asosiy rasm: qo'shimcha rasm bo'lsa birinchisi asosiy bo'ladi."""
    product, tid, target, bad = await _open(request, session, user, product_id, back, next)
    if bad is not None:
        return bad
    try:
        await gallery.remove(session, tid, product, image_id)
    except HTTPException as e:
        return _fail(request, target, f"Rasm: {e.detail}", e.status_code)
    await session.commit()
    promoted: Optional[bool] = image_id == gallery.MAIN_ID and product.image_updated_at is not None
    return await _done(request, session, user, product, target,
                       "Rasm olib tashlandi — keyingi rasm asosiy bo'ldi" if promoted else "Rasm olib tashlandi")
