"""Retail admin — «Bannerlar»: mijoz ilovasidagi «Nima yangiliklar?» kartalari.

Banner: sarlavha, rasm (3:4, server ~600×800 WEBP qiladi — `apps/banner/images.py`), havola (kategoriya / tovar /
aksiya / https manzil), ko'rinish oralig'i (boshlanish–tugash), tartib, filial (bo'sh — hamma filial), faol/to'xtatilgan.
Mijoz ilovasiga `GET /api/v1/mobile/companies/{tid}/banners` orqali faqat hozir faol, rasmi bor bannerlar chiqadi.
Yozuv o'chirilmaydi — `deleted_at`.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.banner import images as banner_images
from apps.banner.models import LINK_TYPES, Banner
from apps.branch.models import Branch
from apps.product.models import Category, Product
from apps.promotion.models import Promotion
from apps.retail_admin.di import can_write, get_admin_user
from apps.retail_admin.routes import READONLY_ERR, _branches_for, _cid, _company_ok, _render, _scope_by_company
from apps.retail_admin.routes import _redirect as _base_redirect
from apps.user.models import User
from config import tenancy
from config.database import get_async_session

router = APIRouter(prefix="/retail-admin", tags=["Retail Admin"], include_in_schema=False)

MAX_UPLOAD = 10 * 1024 * 1024


def _redirect(path: str, msg: Optional[str] = None, err: Optional[str] = None):
    """Xom matn — umumiy `_redirect` o'zi kodlaydi (sarlavhadagi `#`, `&`, `%` manzilni buzmaydi)."""
    return _base_redirect(path, msg=msg or None, err=err or None)
LINK_LABELS = {"category": "Kategoriya", "product": "Tovar", "promotion": "Aksiya", "url": "Havola (https)"}


def status_of(b: Banner, now: datetime) -> tuple[str, str]:
    """(holat kodi, matn): ACTIVE | SCHEDULED | ENDED | PAUSED | NO_IMAGE."""
    if not b.is_active:
        return "PAUSED", "To'xtatilgan"
    if not b.image_updated_at:
        return "NO_IMAGE", "Rasmsiz"
    if b.starts_at and b.starts_at > now:
        return "SCHEDULED", "Rejada"
    if b.ends_at and b.ends_at < now:
        return "ENDED", "Tugagan"
    return "ACTIVE", "Ko'rinmoqda"


def _dt(value: str) -> Optional[datetime]:
    """`datetime-local` (2026-11-01T09:00) yoki sana (2026-11-01); bo'sh — None. Noto'g'ri — ValueError."""
    text = (value or "").strip()
    if not text:
        return None
    return datetime.fromisoformat(text).replace(second=0, microsecond=0) if "T" in text or " " in text \
        else datetime.fromisoformat(text + "T00:00")


def _dt_input(dt: Optional[datetime]) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M") if dt else ""


async def _scoped(session: AsyncSession, user: User, banner_id: int) -> Optional[Banner]:
    b = (await session.execute(select(Banner).where(Banner.id == banner_id, Banner.deleted_at.is_(None)))).scalar_one_or_none()
    return b if b is not None and _company_ok(user, b.company_id) else None


async def _link(session: AsyncSession, user: User, link_type: str, link_value: str) -> tuple[Optional[str], Optional[str]]:
    """Havolani tekshiradi va saqlanadigan ko'rinishga keltiradi. Xato — ValueError (o'zbekcha matn).

    category / promotion — id; product — tovarning 1C kodi (`external_id`, ilova katalogi shu bilan taniydi;
    tovar id si kiritilsa — uning 1C kodiga almashtiriladi); url — faqat https."""
    kind = (link_type or "").strip().lower()
    value = (link_value or "").strip()
    if not kind:
        return None, None
    if kind not in LINK_TYPES:
        raise ValueError("Havola turi noto'g'ri")
    if not value:
        raise ValueError("Havola qiymatini kiriting")
    cid = _cid(user)
    if kind == "url":
        if not value.lower().startswith("https://") or len(value) > 500 or " " in value:
            raise ValueError("Havola https:// bilan boshlanishi kerak (500 belgigacha, bo'shliqsiz)")
        return kind, value
    if kind == "category":
        if not value.isdigit():
            raise ValueError("Kategoriya id si son bo'lishi kerak")
        cat = (await session.execute(select(Category).where(Category.id == int(value), Category.deleted_at.is_(None)))).scalar_one_or_none()
        if cat is None or (cid is not None and cat.company_id not in (None, cid)):
            raise ValueError(f"Kategoriya {value} topilmadi")
        return kind, str(cat.id)
    if kind == "promotion":
        if not value.isdigit():
            raise ValueError("Aksiya id si son bo'lishi kerak")
        promo = (await session.execute(select(Promotion).where(Promotion.id == int(value), Promotion.deleted_at.is_(None)))).scalar_one_or_none()
        if promo is None or not _company_ok(user, promo.company_id):
            raise ValueError(f"Aksiya {value} topilmadi")
        return kind, str(promo.id)
    # product
    q = select(Product).where(Product.deleted_at.is_(None))
    if cid is not None:
        q = q.where((Product.company_id == cid) | Product.company_id.is_(None))
    product = (await session.execute(q.where(Product.external_id == value).limit(1))).scalar_one_or_none()
    if product is None and value.isdigit():
        product = (await session.execute(q.where(Product.id == int(value)))).scalar_one_or_none()
    if product is None:
        raise ValueError(f"Tovar «{value}» topilmadi (1C kodi yoki id)")
    if not product.external_id:
        raise ValueError(f"«{product.name}» tovarining 1C kodi yo'q — ilova uni havola orqali ocholmaydi")
    return kind, product.external_id


async def _branch(session: AsyncSession, user: User, branch_id: str) -> Optional[int]:
    text = (branch_id or "").strip()
    if not text:
        return None
    if not text.isdigit() or int(text) not in {b.id for b in await _branches_for(session, user)}:
        raise ValueError("Filial topilmadi")
    return int(text)


async def _apply_form(session: AsyncSession, user: User, b: Banner, *, title: str, link_type: str, link_value: str,
                      starts_at: str, ends_at: str, sort_order: str, branch_id: str, is_active: str) -> None:
    title = (title or "").strip()
    if not title:
        raise ValueError("Sarlavhani kiriting")
    if len(title) > 200:
        raise ValueError("Sarlavha 200 belgigacha")
    try:
        start, end = _dt(starts_at), _dt(ends_at)
    except ValueError:
        raise ValueError("Sana formati noto'g'ri")
    if start and end and end < start:
        raise ValueError("Tugash vaqti boshlanishdan oldin bo'lmasin")
    try:
        order = int((sort_order or "0").strip() or 0)
    except ValueError:
        raise ValueError("Tartib raqami butun son bo'lishi kerak")
    kind, value = await _link(session, user, link_type, link_value)
    b.title = title
    b.link_type, b.link_value = kind, value
    b.starts_at, b.ends_at = start, end
    b.sort_order = max(-100000, min(100000, order))
    b.branch_id = await _branch(session, user, branch_id)
    b.is_active = bool(is_active)


async def _read_upload(file: Optional[UploadFile]) -> Optional[bytes]:
    if file is None or not (file.filename or "").strip():
        return None
    data = await file.read(MAX_UPLOAD + 1)
    return data or None


@router.get("/banners", response_class=HTMLResponse)
async def banners_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    now = datetime.now()
    rows = (await session.execute(_scope_by_company(select(Banner).where(Banner.deleted_at.is_(None)), Banner, user)
                                  .order_by(Banner.sort_order, Banner.id))).scalars().all()
    tid = tenancy.current_tenant_id()
    branches = await _branches_for(session, user)
    categories = (await session.execute(_scope_by_company(select(Category).where(Category.deleted_at.is_(None)), Category, user)
                                        .order_by(Category.name))).scalars().all()
    promotions = (await session.execute(_scope_by_company(select(Promotion).where(Promotion.deleted_at.is_(None)), Promotion, user)
                                        .order_by(Promotion.id.desc()).limit(300))).scalars().all()
    branch_names = dict((await session.execute(select(Branch.id, Branch.name))).all())
    cat_names = {c.id: c.name for c in categories}
    promo_names = {p.id: p.name for p in promotions}
    product_ext = [b.link_value for b in rows if b.link_type == "product" and b.link_value]
    product_names = dict((await session.execute(select(Product.external_id, Product.name).where(
        Product.external_id.in_(product_ext))))) if product_ext else {}

    def link_text(b: Banner) -> str:
        if not b.link_type:
            return ""
        v = b.link_value or ""
        if b.link_type == "category":
            return f"Kategoriya: {cat_names.get(int(v), '#' + v) if v.isdigit() else v}"
        if b.link_type == "promotion":
            return f"Aksiya: {promo_names.get(int(v), '#' + v) if v.isdigit() else v}"
        if b.link_type == "product":
            return f"Tovar: {product_names.get(v, v)}"
        return v

    items = [{
        "b": b, "status": status_of(b, now), "image": banner_images.image_url(tid, b.id, b.image_updated_at),
        "link_text": link_text(b), "branch": branch_names.get(b.branch_id, "Hamma filial") if b.branch_id else "Hamma filial",
        "starts_input": _dt_input(b.starts_at), "ends_input": _dt_input(b.ends_at),
    } for b in rows]
    counts = {k: sum(1 for i in items if i["status"][0] == k) for k in ("ACTIVE", "SCHEDULED", "ENDED", "PAUSED", "NO_IMAGE")}
    return _render(request, "banners.html", user, items=items, counts=counts, branches=branches, categories=categories,
                   promotions=promotions, link_types=LINK_TYPES, link_labels=LINK_LABELS, has_tenant=tid is not None)


@router.post("/banners")
async def banner_create(
    title: str = Form(""),
    link_type: str = Form(""),
    link_value: str = Form(""),
    starts_at: str = Form(""),
    ends_at: str = Form(""),
    sort_order: str = Form("0"),
    branch_id: str = Form(""),
    is_active: str = Form(""),
    file: Optional[UploadFile] = File(None),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/banners", err=READONLY_ERR)
    tid = tenancy.current_tenant_id()
    if tid is None:
        return _redirect("/banners", err="Avval kompaniya tanlang")
    data = await _read_upload(file)
    if not data:
        return _redirect("/banners", err="Banner rasmini tanlang")
    b = Banner(company_id=user.company_id, created_by=(user.username or "")[:150] or None)
    try:
        await _apply_form(session, user, b, title=title, link_type=link_type, link_value=link_value, starts_at=starts_at,
                          ends_at=ends_at, sort_order=sort_order, branch_id=branch_id, is_active=is_active)
    except ValueError as e:
        return _redirect("/banners", err=str(e))
    session.add(b)
    await session.flush()
    try:
        await banner_images.save(tid, b, data)
    except HTTPException as e:
        await session.rollback()
        return _redirect("/banners", err=str(e.detail))
    await session.commit()
    return _redirect("/banners", msg=f"Banner «{b.title}» qo'shildi")


@router.post("/banners/{banner_id}/update")
async def banner_update(
    banner_id: int,
    title: str = Form(""),
    link_type: str = Form(""),
    link_value: str = Form(""),
    starts_at: str = Form(""),
    ends_at: str = Form(""),
    sort_order: str = Form("0"),
    branch_id: str = Form(""),
    is_active: str = Form(""),
    file: Optional[UploadFile] = File(None),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/banners", err=READONLY_ERR)
    b = await _scoped(session, user, banner_id)
    if b is None:
        return _redirect("/banners", err="Banner topilmadi")
    try:
        await _apply_form(session, user, b, title=title, link_type=link_type, link_value=link_value, starts_at=starts_at,
                          ends_at=ends_at, sort_order=sort_order, branch_id=branch_id, is_active=is_active)
    except ValueError as e:
        await session.rollback()
        return _redirect("/banners", err=str(e))
    data = await _read_upload(file)
    if data:
        tid = tenancy.current_tenant_id()
        if tid is None:
            await session.rollback()
            return _redirect("/banners", err="Avval kompaniya tanlang")
        try:
            await banner_images.save(tid, b, data)
        except HTTPException as e:
            await session.rollback()
            return _redirect("/banners", err=str(e.detail))
    await session.commit()
    return _redirect("/banners", msg="Saqlandi")


@router.post("/banners/{banner_id}/toggle")
async def banner_toggle(banner_id: int, session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    if not can_write(user):
        return _redirect("/banners", err=READONLY_ERR)
    b = await _scoped(session, user, banner_id)
    if b is None:
        return _redirect("/banners", err="Banner topilmadi")
    b.is_active = not b.is_active
    await session.commit()
    return _redirect("/banners", msg="Banner yoqildi" if b.is_active else "Banner to'xtatildi")


@router.post("/banners/{banner_id}/delete")
async def banner_delete(banner_id: int, session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    if not can_write(user):
        return _redirect("/banners", err=READONLY_ERR)
    b = await _scoped(session, user, banner_id)
    if b is None:
        return _redirect("/banners", err="Banner topilmadi")
    b.deleted_at = datetime.now()
    b.is_active = False
    await session.commit()
    return _redirect("/banners", msg=f"Banner «{b.title}» o'chirildi")
