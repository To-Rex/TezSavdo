"""API kalit → JWT almashinuvi (1C va boshqa xizmatlar uchun, usersiz)."""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from apps.user.jwt_handler import create_access_token
from config import tenancy

from . import service as apikey_service

router = APIRouter(prefix="/authentication", tags=["Authentication"])


class ApiKeyLogin(BaseModel):
    api_key: str = Field(min_length=8, max_length=120, description="Xom API kalit (mx1c_… bilan boshlanadi).")


@router.post("/api-key-login")
async def api_key_login(data: ApiKeyLogin):
    """API kalitni JWT access_token'ga almashtiradi.

    Kalit ma'lum kompaniyaga bog'langan — token ichida `tid` bo'ladi, keyingi
    so'rovlar oddiy token kabi ishlaydi. `users` jadvaliga tegilmaydi.
    Bloklangan/muddati o'tgan kalit — 401."""
    async with tenancy.control_session() as control:
        key = await apikey_service.authenticate(control, data.api_key)
        if key is None:
            raise HTTPException(status_code=401, detail="API kalit noto'g'ri, bloklangan yoki muddati o'tgan")
        tenant = await control.get(tenancy.Tenant, key.company_id)
        if tenant is None or tenant.status != "active":
            raise HTTPException(status_code=403, detail="Kompaniya topilmadi yoki faol emas")
        key.last_used_at = datetime.now()
        await control.commit()
        token = create_access_token({
            "sub": f"apikey:{key.id}",
            "tid": key.company_id,
            "user_type": "ADMIN",
            "username": f"apikey:{key.name}",
            "api_key_id": key.id,
        })
    return {
        "access_token": token,
        "key_name": key.name,
        "company_id": key.company_id,
        "company_name": tenant.name,
    }
