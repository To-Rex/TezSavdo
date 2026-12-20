"""Yetkazish fotohisoboti — kuryer buyurtmani topshirgach Telegram botga rasm yuboradi (2026-11-06).

- **Rejim** — kompaniya sozlamasi (`telegram_bots.photo_report`): `OFF` (so'ralmaydi), `ON` (so'raladi, eslatiladi),
  `REQUIRED` (fotohisobot yubormaguncha kuryer yangi buyurtma ololmaydi).
- **Qabul** — rasm (`photo`) yoki rasm-fayl (`document`, image/*): Telegram'dan yuklab olinadi, Pillow bilan WEBP ga
  (`large` ≤ 1600 px, `thumb` ≤ 480 px; EXIF bo'yicha to'g'rilanadi) va tovar rasmlari bilan bir xil omborga (MinIO)
  yoziladi: `delivery/{tenant}/{order}/{photo}_large.webp`, `_thumb.webp`. Saqlab bo'lmasa yozuv baribir qoladi
  (`stored=false`, Telegram `file_id` bilan) — ko'rsatishda bot orqali olib kelinadi va o'shanda saqlanadi.
- **Buyurtma** — `customer_orders.photo_report` (PENDING → DONE), `photo_count`, `photo_reported_at`; bitta
  buyurtmaga `MAX_PER_ORDER` tagacha rasm, bir rasm ikki marta yozilmaydi (`tg_unique_id`).
- **Ko'rish** — xodimlar (admin panel «Fotohisobotlar», xodim API): faqat o'z kompaniyasi; filialga biriktirilgan
  xodim — o'z filiali (va filialsiz) buyurtmalari — `picking_service.in_branch` bilan bir xil qoida.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from typing import Callable, Iterable, Optional

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from apps.customer.control_models import CustomerOrder
from apps.product import images
from apps.telegram_courier import api as tg
from apps.telegram_courier.control_models import PHOTO_MODES, DeliveryPhoto, TelegramBot, TelegramCourierLink

MAX_PER_ORDER = 10
LARGE_MAX = 1600
THUMB_MAX = 480
LARGE_QUALITY = 82
THUMB_QUALITY = 78
SIZES = ("large", "thumb")
TARGET_TTL = timedelta(hours=3)        # «hozir shu buyurtma uchun rasm yuboryapman» holati shuncha yashaydi
PENDING_WINDOW = timedelta(days=3)     # eslatma va majburiylik shu muddatdagi yetkazishlarga
MODE_LABELS = {"OFF": "O‘chirilgan", "ON": "So‘raladi", "REQUIRED": "Majburiy"}
# Xodim API: fotohisobotni ko'ra oladigan rollar (admin panelda bo'lim huquqi — `ROLE_ACCESS`)
VIEW_ROLES = {"SUPERADMIN", "ADMIN", "MANAGER", "CEO", "SUPERVISOR", "WAREHOUSE", "FINANCIST", "CASHIER", "SALESMAN"}


def object_key(tenant_id: int, order_id: int, photo_id: int, size: str) -> str:
    return f"delivery/{tenant_id}/{order_id}/{photo_id}_{size}.webp"


# ---------- rejim ----------
def norm_mode(value: Optional[str]) -> str:
    v = (value or "").strip().upper()
    return v if v in PHOTO_MODES else "ON"


async def mode_of(control: AsyncSession, tid: int) -> str:
    """Kompaniyaning fotohisobot rejimi; bot qatori yo'q — OFF."""
    row = (await control.execute(select(TelegramBot.photo_report).where(TelegramBot.tenant_id == tid))).first()
    return norm_mode(row[0]) if row is not None else "OFF"


# ---------- Telegram xabaridan rasm ----------
def pick_file(msg: dict) -> Optional[dict]:
    """Xabardagi rasm: `photo` (eng katta o'lcham) yoki rasm-fayl `document` (image/*). Yo'q — None."""
    sizes = msg.get("photo") or []
    if sizes:
        best = max(sizes, key=lambda s: (int(s.get("width") or 0) * int(s.get("height") or 0), int(s.get("file_size") or 0)))
        if best.get("file_id"):
            return {"file_id": str(best["file_id"]), "unique_id": str(best.get("file_unique_id") or best["file_id"]),
                    "width": best.get("width"), "height": best.get("height"), "size": best.get("file_size")}
    doc = msg.get("document") or {}
    if doc.get("file_id") and str(doc.get("mime_type") or "").lower().startswith("image/"):
        return {"file_id": str(doc["file_id"]), "unique_id": str(doc.get("file_unique_id") or doc["file_id"]),
                "width": None, "height": None, "size": doc.get("file_size")}
    return None


# ---------- qayta ishlash ----------
def _process(data: bytes) -> tuple[bytes, bytes, int, int]:
    """Baytlar → (large.webp, thumb.webp, eni, bo'yi). Rasm emas / buzilgan — HTTPException 400 (`images.open_image`)."""
    img, _fmt = images.open_image(data)
    if img.mode != "RGB":
        from PIL import Image
        bg = Image.new("RGB", img.size, (255, 255, 255))
        bg.paste(img, mask=img.split()[-1] if img.mode == "RGBA" else None)
        img = bg
    large = img.copy()
    large.thumbnail((LARGE_MAX, LARGE_MAX))
    thumb = img.copy()
    thumb.thumbnail((THUMB_MAX, THUMB_MAX))
    return images.webp(large, LARGE_QUALITY), images.webp(thumb, THUMB_QUALITY), large.width, large.height


async def _fetch_and_store(api: tg.TelegramApi, photo: DeliveryPhoto) -> bool:
    """Telegram'dan yuklab, qayta ishlab omborga yozadi. Muvaffaqiyat — `stored=True` va o'lchamlar."""
    info = await api.get_file(photo.tg_file_id)
    path = (info or {}).get("file_path")
    if not path:
        raise tg.TelegramError("Telegram fayl yo'lini bermadi")
    data = await api.download_file(path)
    large, thumb, w, h = await asyncio.to_thread(_process, data)
    await asyncio.to_thread(images.store().put, object_key(photo.tenant_id, photo.order_id, photo.id, "large"), large, "image/webp")
    await asyncio.to_thread(images.store().put, object_key(photo.tenant_id, photo.order_id, photo.id, "thumb"), thumb, "image/webp")
    photo.stored, photo.width, photo.height, photo.size_bytes = True, w, h, len(large)
    return True


# ---------- yozish ----------
async def pending_orders(control: AsyncSession, tid: int, user_id: int) -> list[CustomerOrder]:
    """Kuryerning fotohisobot kutilayotgan (yetkazilgan, rasm yuborilmagan) buyurtmalari — eskisi birinchi."""
    since = datetime.now() - PENDING_WINDOW
    return list((await control.execute(select(CustomerOrder).where(
        CustomerOrder.tenant_id == tid, CustomerOrder.courier_user_id == user_id, CustomerOrder.status == "DELIVERED",
        CustomerOrder.photo_report == "PENDING", CustomerOrder.delivered_at >= since).order_by(CustomerOrder.id))).scalars().all())


async def add_photo(control: AsyncSession, api: tg.TelegramApi, link: TelegramCourierLink, order: CustomerOrder,
                    file: dict, caption: Optional[str]) -> tuple[Optional[DeliveryPhoto], str]:
    """Rasmni buyurtmaga yozadi → (yozuv, "OK" | "DUPLICATE" | "LIMIT"). Saqlash xatosi yozuvni bekor qilmaydi
    (`stored=false`). Chaqiruvchi commit qiladi."""
    existing = (await control.execute(select(DeliveryPhoto).where(
        DeliveryPhoto.order_id == order.id, DeliveryPhoto.tg_unique_id == file["unique_id"]))).scalar_one_or_none()
    if existing is not None:
        return existing, "DUPLICATE"
    count = int((await control.execute(select(func.count(DeliveryPhoto.id)).where(DeliveryPhoto.order_id == order.id))).scalar() or 0)
    if count >= MAX_PER_ORDER:
        return None, "LIMIT"
    photo = DeliveryPhoto(tenant_id=order.tenant_id, order_id=order.id, branch_id=order.branch_id, courier_user_id=link.user_id,
                          courier_name=link.user_name, chat_id=link.chat_id, tg_file_id=file["file_id"][:255],
                          tg_unique_id=file["unique_id"][:100], width=file.get("width"), height=file.get("height"),
                          size_bytes=file.get("size"), caption=((caption or "").strip()[:500] or None))
    try:
        async with control.begin_nested():
            control.add(photo)
            await control.flush()
    except IntegrityError:                       # parallel yetkazilgan o'sha yangilanish
        return None, "DUPLICATE"
    try:
        await _fetch_and_store(api, photo)
    except Exception as e:  # noqa: BLE001 — rasm Telegram'da qoladi, ko'rsatishda qayta urinib ko'riladi
        print(f"[!] delivery photo #{photo.id} (order {order.id}) saqlanmadi: {type(e).__name__}: {str(e)[:160]}")
    order.photo_count = count + 1
    order.photo_report = "DONE"
    if order.photo_reported_at is None:
        order.photo_reported_at = datetime.now()
    return photo, "OK"


# ---------- o'qish ----------
async def photos_of(control: AsyncSession, order_ids: Iterable[int]) -> dict[int, list[DeliveryPhoto]]:
    ids = list({int(i) for i in order_ids})
    out: dict[int, list[DeliveryPhoto]] = {i: [] for i in ids}
    if ids:
        for p in (await control.execute(select(DeliveryPhoto).where(DeliveryPhoto.order_id.in_(ids)).order_by(DeliveryPhoto.id))).scalars().all():
            out[p.order_id].append(p)
    return out


async def photo_bytes(control: AsyncSession, photo: DeliveryPhoto, size: str) -> Optional[bytes]:
    """Rasm baytlari (WEBP). Omborda yo'q bo'lsa (saqlanmagan / MinIO'da yo'qolgan) — Telegram'dan bot orqali olib
    kelinadi va saqlanadi; bot ham yo'q bo'lsa None."""
    size = size if size in SIZES else "large"
    if photo.stored:
        try:
            data = await asyncio.to_thread(images.store().get, object_key(photo.tenant_id, photo.order_id, photo.id, size))
            if data:
                return data
        except Exception as e:  # noqa: BLE001
            print(f"[!] delivery photo #{photo.id} ombordan o'qilmadi: {str(e)[:120]}")
    try:
        from apps.telegram_courier import service
        rt = await service.runtime(control, photo.tenant_id)
        if rt is None:
            return None
        await _fetch_and_store(rt[1], photo)
        await control.commit()
        return await asyncio.to_thread(images.store().get, object_key(photo.tenant_id, photo.order_id, photo.id, size))
    except Exception as e:  # noqa: BLE001
        print(f"[!] delivery photo #{photo.id} Telegram'dan olinmadi: {type(e).__name__}: {str(e)[:120]}")
        return None


# ---------- ko'rinish (API / admin) ----------
def can_view(user) -> bool:
    return str(getattr(getattr(user, "user_type", None), "value", getattr(user, "user_type", ""))) in VIEW_ROLES


def in_scope(user, tenant_id: Optional[int], row) -> bool:
    """`row` — buyurtma yoki rasm (`tenant_id`, `branch_id`): o'z kompaniyasi; filialli xodim — o'z filiali yoki filialsiz."""
    if tenant_id is not None and row.tenant_id != tenant_id:
        return False
    own = getattr(user, "branch_id", None)
    return own is None or row.branch_id is None or row.branch_id == own


def scope_orders(query, user, tenant_id: Optional[int]):
    """Fotohisobot ro'yxati doirasi: kompaniya + (filialli xodim uchun) o'z filiali va filialsiz buyurtmalar."""
    query = query.where(CustomerOrder.tenant_id == tenant_id)
    own = getattr(user, "branch_id", None)
    if own is not None:
        query = query.where((CustomerOrder.branch_id == own) | CustomerOrder.branch_id.is_(None))
    return query


def photo_out(p: DeliveryPhoto, url_for: Callable[[int, str], str]) -> dict:
    return {"id": p.id, "order_id": p.order_id, "created_at": p.created_at.isoformat() if p.created_at else None,
            "caption": p.caption, "width": p.width, "height": p.height, "courier_name": p.courier_name,
            "url": url_for(p.id, "large"), "thumb_url": url_for(p.id, "thumb")}


def report_out(order: CustomerOrder, photos: Optional[list[DeliveryPhoto]] = None,
               url_for: Optional[Callable[[int, str], str]] = None) -> dict:
    """Buyurtmaning fotohisobot holati: `status` NONE (so'ralmagan) | PENDING | DONE; `photos` berilsa — ro'yxati bilan."""
    out = {"status": order.photo_report or "NONE", "count": int(order.photo_count or 0),
           "reported_at": order.photo_reported_at.isoformat() if order.photo_reported_at else None}
    if photos is not None and url_for is not None:
        out["photos"] = [photo_out(p, url_for) for p in photos]
    return out


def api_url(photo_id: int, size: str) -> str:
    return f"/api/v1/orders/delivery-photos/{photo_id}?size={size}"


def admin_url(photo_id: int, size: str) -> str:
    return f"/retail-admin/delivery-reports/photos/{photo_id}?size={size}"


async def photo_in_scope(control: AsyncSession, photo_id: int, user, tenant_id: Optional[int]) -> DeliveryPhoto:
    photo = await control.get(DeliveryPhoto, photo_id)
    if photo is None or not in_scope(user, tenant_id, photo):
        raise HTTPException(status_code=404, detail="Rasm topilmadi")
    return photo
