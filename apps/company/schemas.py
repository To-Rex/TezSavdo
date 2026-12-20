from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict, Field

from apps.branch.schemas import BranchResponse


class CompanyBase(BaseModel):
    name: str = Field(..., max_length=255, description="Kompaniya nomi (unikal; markaziy tenant ro'yxatida takrorlansa 400).", examples=["MX Soft"])
    inn: Optional[str] = Field(None, max_length=50, description="STIR (INN), unikal; ixtiyoriy.", examples=["305123456"])
    base_url: Optional[str] = Field("", max_length=500, description="Kompaniyaning 1C HTTP-servis manzili: bridge (/api/v1/bridge/...) va mijozni 1C da ochish shu manzilga kompaniya (yoki xodim) 1C hisobi bilan boradi. Bo'sh — 1C ulanmagan.", examples=["http://1c.mxsoft.uz/retail"])
    asl_belgi_token: Optional[str] = Field("", max_length=500, description="ASL Belgisi (markirovka) API tokeni; bo'sh — integratsiya ulanmagan.", examples=["asl-7f3a9c1e2b"])
    onec_id: Optional[str] = Field("", max_length=100, description="1C dagi tashkilot kodi (add_client so'rovida organization_id/company_id sifatida yuboriladi).", examples=["1C-ORG-01"])
    onec_login: Optional[str] = Field("", max_length=100, description="Kompaniyaning 1C HTTP-servisi logini (Basic auth); bo'sh — xodimning shaxsiy logini ishlatiladi.", examples=["kassa_1c"])


class CompanyCreate(CompanyBase):
    """POST /api/v1/companies/ (SUPERADMIN/ADMIN): yangi kompaniya = yangi tenant bazasi
    (markaziy yozuv → CREATE DATABASE company_<id>_db → migratsiya). Bir necha soniya oladi."""

    # Faqat yozish uchun — javobda (CompanyResponse) ko'rinmaydi.
    onec_password: Optional[str] = Field("", max_length=255, description="Kompaniyaning 1C HTTP-servisi paroli (Basic auth) — javobda qaytmaydi.")

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "name": "MX Soft",
                    "inn": "305123456",
                    "base_url": "http://1c.mxsoft.uz/retail",
                    "asl_belgi_token": "asl-7f3a9c1e2b",
                }
            ]
        }
    )


class CompanyUpdate(BaseModel):
    """PUT /api/v1/companies/{company_id}: faqat yuborilgan maydonlar o'zgaradi. ADMIN faqat o'z kompaniyasini."""

    name: Optional[str] = Field(None, max_length=255, description="Kompaniya nomi (unikal).", examples=["MX Soft"])
    inn: Optional[str] = Field(None, max_length=50, description="STIR (INN), unikal.", examples=["305123456"])
    base_url: Optional[str] = Field(None, max_length=500, description="1C HTTP-servis manzili (bridge va mijoz yaratish uchun).", examples=["http://1c.mxsoft.uz/retail"])
    asl_belgi_token: Optional[str] = Field(None, max_length=500, description="ASL Belgisi (markirovka) API tokeni.", examples=["asl-7f3a9c1e2b"])
    onec_id: Optional[str] = Field(None, max_length=100, description="1C tashkilot kodi.", examples=["1C-ORG-01"])
    onec_login: Optional[str] = Field(None, max_length=100, description="Kompaniyaning 1C HTTP-servisi logini.", examples=["kassa_1c"])
    onec_password: Optional[str] = Field(None, max_length=255, description="Kompaniyaning 1C paroli (yozish uchun; javobda qaytmaydi).")

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "name": "MX Soft",
                    "inn": "305123456",
                    "base_url": "http://1c.mxsoft.uz/retail",
                    "asl_belgi_token": "asl-7f3a9c1e2b",
                }
            ]
        }
    )


class CompanyResponse(CompanyBase):
    id: int = Field(description="Kompaniya id = tenant id (JWT tid).", examples=[17])
    created_at: datetime = Field(description="Yaratilgan vaqt.", examples=["2026-09-09T12:30:00"])
    business_type: str = Field(
        "RETAIL",
        description="Faoliyat turi: `RETAIL` (magazin/supermarket) yoki `KITCHEN` (oshxona). Kassa shunga qarab rejimini tanlaydi; API'lar ikkalasida bir xil.",
        examples=["RETAIL"],
    )
    logo_url: Optional[str] = Field(
        None,
        description="Kompaniya logotipi (public rasm manzili, token shart emas; `?v=` — versiya). Yuklash: `PUT /api/v1/companies/{id}/logo` (multipart `file`), o'chirish: `DELETE …/logo`. Logotip yo'q — null.",
        examples=["https://market.mxsoft.uz/api/v1/mobile/companies/17/logo?v=1761750000"],
    )

    model_config = ConfigDict(from_attributes=True)


class CompanyWithBranchesResponse(CompanyResponse):
    branches: list[BranchResponse] = Field([], description="Kompaniya filiallari.")


class SecurityKeyBase(BaseModel):
    key: str = Field(..., max_length=255, description="Kompaniya maxfiy kaliti: 1C/tashqi tizim tokensiz bildirishnoma yuborishda (POST /api/v1/notifications/create, /send-by-key) avtorizatsiya uchun. Tizimda unikal; har kompaniyada bitta.", examples=["sk-17-a1b2c3d4e5f6"])
    company_id: int = Field(description="Kompaniya id; URL'dagi {company_id} bilan bir xil bo'lishi shart (aks holda 400).", examples=[17])


class SecurityKeyCreate(SecurityKeyBase):
    """POST /api/v1/companies/{company_id}/security-keys (SUPERADMIN/ADMIN)."""

    model_config = ConfigDict(json_schema_extra={"examples": [{"key": "sk-17-a1b2c3d4e5f6", "company_id": 17}]})


class SecurityKeyUpdate(BaseModel):
    """PUT /api/v1/companies/security-keys/{key_id}."""

    key: Optional[str] = Field(None, max_length=255, description="Yangi maxfiy kalit.", examples=["sk-17-a1b2c3d4e5f6"])

    model_config = ConfigDict(json_schema_extra={"examples": [{"key": "sk-17-a1b2c3d4e5f6"}]})


class SecurityKeyResponse(SecurityKeyBase):
    id: int = Field(description="Kalit yozuvi id.", examples=[3])

    model_config = ConfigDict(from_attributes=True)
