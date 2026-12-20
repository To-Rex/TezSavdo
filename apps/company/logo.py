"""Kompaniya logotipi: tekshirish, saqlash, manzil.

Rasm turi fayl kengaytmasi yoki mijoz aytgan Content-Type bo'yicha emas, **mazmuni**
(magic bytes) bo'yicha aniqlanadi: PNG, JPEG, WEBP, GIF. SVG va boshqa turlar rad etiladi.
Hajm chegarasi 2 MB. Saqlash — markaziy `tenant_logos` (baytlar) + `tenants.logo_updated_at`
(yengil belgi; tenant keshi va `links_for` shundan `logo_url` hosil qiladi, rasm tortmaydi).

`logo_url` — public manzil `/api/v1/mobile/companies/{id}/logo?v=<versiya>`: token shart emas
(brend ochiq), `v` o'zgarganda ilova keshi yangilanadi. `PUBLIC_BASE_URL` berilgan bo'lsa
to'liq manzil, aks holda so'rovning o'z bazasi; ikkalasi bo'lmasa nisbiy yo'l.
"""
from __future__ import annotations

import hashlib
import os
from datetime import datetime
from typing import Optional

from fastapi import HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.company.control_models import TenantLogo
from config import tenancy

LOGO_MAX_BYTES = 2 * 1024 * 1024
ALLOWED_MIMES = ("image/png", "image/jpeg", "image/webp", "image/gif")
LOGO_PATH = "/api/v1/mobile/companies/{tenant_id}/logo"


def detect_mime(data: bytes) -> Optional[str]:
    """Magic bytes bo'yicha rasm turi; noma'lum — None."""
    if not data:
        return None
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    return None


def validate_logo(data: bytes) -> str:
    """Rasmni tekshiradi, MIME qaytaradi; xato — 400 (o'zbekcha)."""
    if not data:
        raise HTTPException(status_code=400, detail="Logotip fayli bo'sh")
    if len(data) > LOGO_MAX_BYTES:
        raise HTTPException(status_code=400, detail=f"Logotip juda katta: {len(data) // 1024} KB — chegara {LOGO_MAX_BYTES // (1024 * 1024)} MB")
    mime = detect_mime(data)
    if mime not in ALLOWED_MIMES:
        raise HTTPException(status_code=400, detail="Logotip PNG, JPEG, WEBP yoki GIF rasm bo'lishi kerak (SVG qabul qilinmaydi)")
    return mime


def public_base(request: Optional[Request] = None) -> str:
    """To'liq manzil uchun asos: PUBLIC_BASE_URL → so'rov bazasi → bo'sh (nisbiy yo'l)."""
    base = os.getenv("PUBLIC_BASE_URL", "").strip().rstrip("/")
    if base:
        return base
    if request is not None:
        # Reverse-proxy ortida sxema: X-Forwarded-Proto bo'lsa shu
        proto = (request.headers.get("x-forwarded-proto") or request.url.scheme or "https").split(",")[0].strip()
        host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc or "").split(",")[0].strip()
        if host:
            return f"{proto}://{host}"
    return ""


def version_of(updated_at: Optional[datetime]) -> Optional[int]:
    return int(updated_at.timestamp()) if updated_at else None


def logo_url(tenant_id: int, updated_at: Optional[datetime], base: str = "") -> Optional[str]:
    """Logotip manzili; logotip yo'q (`updated_at` None) — None."""
    if not updated_at:
        return None
    return f"{base}{LOGO_PATH.format(tenant_id=tenant_id)}?v={version_of(updated_at)}"


def logo_url_for_tenant(tenant, base: str = "") -> Optional[str]:
    """Keshdagi/ORM Tenant qatoridan (`logo_updated_at` bo'lsa) manzil."""
    if tenant is None:
        return None
    return logo_url(tenant.id, getattr(tenant, "logo_updated_at", None), base)


async def get_logo(control: AsyncSession, tenant_id: int) -> Optional[TenantLogo]:
    return (await control.execute(select(TenantLogo).where(TenantLogo.tenant_id == tenant_id))).scalar_one_or_none()


async def save_logo(control: AsyncSession, tenant_id: int, data: bytes, *, file_name: str = "", uploaded_by: str = "") -> TenantLogo:
    """Yangi logotip (bor bo'lsa almashtiriladi); `tenants.logo_updated_at` yangilanadi, tenant keshi
    qayta o'qiladi. Chaqiruvchi commit qilmaydi — bu funksiya o'zi commit qiladi (ikki jadval birga)."""
    mime = validate_logo(data)
    tenant = (await control.execute(select(tenancy.Tenant).where(tenancy.Tenant.id == tenant_id))).scalar_one_or_none()
    if tenant is None:
        raise HTTPException(status_code=404, detail="Kompaniya topilmadi")
    now = datetime.now().replace(microsecond=0)
    row = await get_logo(control, tenant_id)
    if row is None:
        row = TenantLogo(tenant_id=tenant_id)
        control.add(row)
    row.content = data
    row.mime = mime
    row.size = len(data)
    row.sha256 = hashlib.sha256(data).hexdigest()
    row.file_name = (file_name or "")[:255]
    row.uploaded_by = (uploaded_by or "")[:150]
    row.updated_at = now
    tenant.logo_updated_at = now
    await control.commit()
    await tenancy.refresh_tenants(force=True)
    return row


async def delete_logo(control: AsyncSession, tenant_id: int) -> bool:
    """Logotipni olib tashlash; yo'q bo'lsa False. Commit qiladi, tenant keshi yangilanadi."""
    row = await get_logo(control, tenant_id)
    tenant = (await control.execute(select(tenancy.Tenant).where(tenancy.Tenant.id == tenant_id))).scalar_one_or_none()
    if row is None and (tenant is None or getattr(tenant, "logo_updated_at", None) is None):
        return False
    if row is not None:
        await control.delete(row)
    if tenant is not None:
        tenant.logo_updated_at = None
    await control.commit()
    await tenancy.refresh_tenants(force=True)
    return True


async def logo_urls(control: AsyncSession, tenant_ids, base: str = "") -> dict[int, Optional[str]]:
    """Bir nechta kompaniya uchun `logo_url` (markaziy `tenants` dan, rasmlar tortilmaydi)."""
    ids = [t for t in set(tenant_ids) if t is not None]
    if not ids:
        return {}
    rows = (await control.execute(
        select(tenancy.Tenant.id, tenancy.Tenant.logo_updated_at).where(tenancy.Tenant.id.in_(ids))
    )).all()
    return {tid: logo_url(tid, upd, base) for tid, upd in rows}
