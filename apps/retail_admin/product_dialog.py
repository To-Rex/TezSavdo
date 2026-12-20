"""Tovar dialogi: rasmlar va ularning rangga bog'lanishi (egasining talabi 2026-12-10).

Dialog (`products.html` → `dlg-new` / `dlg-edit`) bitta formada yuboradi:
  * `image_files` — yangi fayllar (bir nechta; tartib `newimg_color_<i>` bilan bir xil);
  * `img_color_<id>` — mavjud rasmning ranglari (vergul bilan; `0` — asosiy rasm);
  * `newimg_color_<i>` — yangi faylning ranglari (shu tartibda);
  * `remove_images` — olib tashlanadigan mavjud rasmlar (`0` — asosiy);
  * `main_image` — asosiy qilish: `id:<id>` yoki `new:<i>`.

Ranglar `products.image_colors` ga yoziladi: `{"0": ["Qizil"], "<image_id>": ["Ko‘k"]}` — keyingi
bosqichlarda «rangi tanlanganda mos rasm» uchun. Bo'sh bo'lsa rasm avvalgidek ko'rinadi (kassa,
MXManager, katalog javoblari o'zgarmaydi).

**Rang rasm bilan birga yuradi** (yumshatma): asosiy rasm almashsa uning ranglari `0` kalitiga,
eski asosiy galereyaga tushsa — yangi qator id siga ko'chadi; asosiy rasm olib tashlanib o'rniga
galereyadagi rasm ko'tarilsa — o'sha rasmning ranglari `0` ga o'tadi. Aks holda rang bog'lanishi
jimgina boshqa rasmga «yopishib» qolardi.

Fayllar avvalgi konveyerdan o'tadi (`gallery.add`: EXIF, WEBP, uch o'lcham). Bitta faylning xatosi
qolganlarini to'xtatmaydi — sabab `errors` da qaytadi. Chaqiruvchi commit qiladi.
"""
from __future__ import annotations

from typing import Iterable, Optional

from fastapi import HTTPException, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from apps.product import gallery
from apps.product import images as product_images
from apps.product import specs as product_specs

MAX_COLORS = 6
# Palitradagi nomning kanonik yozilishi — «qizil» va «Qizil» bitta rang bo'lib qolsin
_CANON = {name.lower(): name for name in product_specs.palette_names()}


def _colors(form, key: str) -> list[str]:
    """Ranglar ro'yxati: vergul bilan; takror (katta-kichik harf farqisiz) tashlanadi, palitra nomi
    kanonik yozilishga keltiriladi."""
    raw = form.get(key)
    if raw is None:
        return []
    names = [str(x).strip()[:60] for x in str(raw).split(",")]
    out: dict[str, str] = {}
    for name in names:
        if not name:
            continue
        low = name.lower()
        if low in out:
            continue
        out[low] = _CANON.get(low, name)
    return list(out.values())[:MAX_COLORS]


def _ids(form, key: str) -> list[int]:
    out: list[int] = []
    for raw in str(form.get(key) or "").split(","):
        text = raw.strip()
        if not text.isdigit():
            continue
        value = int(text)
        if value not in out:
            out.append(value)
    return out


def _has_choice(form) -> bool:
    """Forma rasm bo'limini biladimi (eski forma bu maydonlarni yubormaydi — tegilmaydi)."""
    return any(str(k).startswith("img_color_") or str(k).startswith("newimg_color_") for k in form) \
        or "main_image" in form or "remove_images" in form


async def _state_ids(session: AsyncSession, tenant_id: int, product) -> set[int]:
    state = await gallery.state(session, tenant_id, product)
    return {int(item["id"]) for item in state["items"]}


async def save(session: AsyncSession, tenant_id: Optional[int], product, files: Iterable[UploadFile] | None,
               form, *, by: str = "") -> dict:
    """Rasmlarni qo'shadi / olib tashlaydi, asosiy rasmni tanlaydi va rang bog'lanishini yozadi.

    Qaytadi: `{"added": [id...], "errors": ["fayl: sabab", ...], "colors": {...}}`.
    `product.image_colors` yangilanadi (commit — chaqiruvchida).
    """
    if tenant_id is None:
        raise HTTPException(status_code=400, detail="Kompaniya aniqlanmadi")
    errors: list[str] = []
    mapping: dict[str, list[str]] = {
        str(key): [str(x)[:60] for x in value][:MAX_COLORS]
        for key, value in (getattr(product, "image_colors", None) or {}).items()
        if isinstance(value, (list, tuple)) and value
    }

    # 1) Mavjud rasmlarning ranglari — forma yuborgan bo'lsa to'liq almashtiriladi (bo'sh — o'chadi).
    for key in list(form.keys()):
        name = str(key)
        if not name.startswith("img_color_"):
            continue
        ident = name[len("img_color_"):]
        if not ident.isdigit():
            continue
        colors = _colors(form, name)
        if colors:
            mapping[str(int(ident))] = colors
        else:
            mapping.pop(str(int(ident)), None)

    # 2) Olib tashlash — asosiy rasm o'rniga galereyadagi birinchi rasm ko'tariladi: uning ranglari `0` ga o'tadi.
    for image_id in _ids(form, "remove_images"):
        before = await _state_ids(session, tenant_id, product)
        try:
            await gallery.remove(session, tenant_id, product, image_id)
        except HTTPException as exc:
            errors.append(f"rasm #{image_id}: {exc.detail}")
            continue
        after = await _state_ids(session, tenant_id, product)
        if image_id == gallery.MAIN_ID:
            promoted = before - after - {gallery.MAIN_ID}
            if len(promoted) == 1:
                moved = mapping.pop(str(next(iter(promoted))), None)
                if moved:
                    mapping[str(gallery.MAIN_ID)] = moved
        else:
            mapping.pop(str(image_id), None)

    # 3) Yangi fayllar — xato boshqalarni to'xtatmaydi (kassa/1C katalogi baribir yoziladi).
    added: list[int] = []
    new_ids: dict[int, int] = {}          # yuklash tartibi → haqiqiy galereya id (model bog'lanishi uchun)
    seen = await gallery.hashes(session, tenant_id, product)
    for index, upload in enumerate(list(files or [])):
        name = (getattr(upload, "filename", "") or "rasm")[:80]
        data = await upload.read(product_images.MAX_UPLOAD_BYTES + 1)
        if not data:
            continue
        try:
            result = await gallery.add(session, tenant_id, product, data, by=by, seen=seen)
        except HTTPException as exc:
            errors.append(f"{name}: {exc.detail}")
            if exc.detail == gallery.LIMIT_ERR:
                break                                    # chegara — qolganlari ham sig'maydi
            continue
        image_id = int(result["id"])
        added.append(image_id)
        new_ids[index] = image_id
        colors = _colors(form, f"newimg_color_{index}")
        if colors:
            mapping[str(image_id)] = colors

    # 4) Asosiy rasm — ranglar rasm bilan birga ko'chadi (eski asosiy → galereya qatori, yangi → `0`).
    choice = str(form.get("main_image") or "").strip()
    target: Optional[int] = None
    if choice.startswith("new:"):
        try:
            index = int(choice[4:])
        except ValueError:
            index = -1
        target = new_ids.get(index)
    elif choice.startswith("id:"):
        try:
            target = int(choice[3:])
        except ValueError:
            target = None
    if target is not None and target != gallery.MAIN_ID:
        known = await _state_ids(session, tenant_id, product)
        if target in known:
            demoted = await gallery.make_main(session, tenant_id, product, target)
            new_main_colors = mapping.pop(str(target), None)
            old_main_colors = mapping.pop(str(gallery.MAIN_ID), None)
            if demoted is not None and old_main_colors:
                mapping[str(demoted.id)] = old_main_colors
            if new_main_colors:
                mapping[str(gallery.MAIN_ID)] = new_main_colors
        else:
            errors.append("Asosiy rasm: rasm topilmadi (ro'yxat o'zgargan)")

    allowed = await _state_ids(session, tenant_id, product)
    mapping = {key: value for key, value in mapping.items() if key.isdigit() and int(key) in allowed}
    product.image_colors = mapping or None
    return {"added": added, "new_ids": new_ids, "errors": errors, "colors": mapping}
