from pydantic import BaseModel, ConfigDict, Field
from typing import Optional
from datetime import datetime


class AppBase(BaseModel):
    name: str = Field(description="Mobil ilova nomi (unikal); GET /api/v1/apps/latest-version?app_type= shu nom bo'yicha (ilike) qidiradi.", examples=["MX Agent"])
    tag: Optional[str] = Field(None, description="Teg/belgi (ixtiyoriy), admin panelda badge sifatida ko'rinadi.", examples=["android"])


class AppCreate(AppBase):
    """POST /api/v1/apps/ (SUPERADMIN/ADMIN): nom bo'yicha (ilike) mavjud bo'lsa 400."""

    model_config = ConfigDict(json_schema_extra={"examples": [{"name": "MX Agent", "tag": "android"}]})


class AppUpdate(BaseModel):
    """PUT /api/v1/apps/{app_id} (SUPERADMIN/ADMIN)."""

    name: Optional[str] = Field(None, description="Ilova nomi.", examples=["MX Agent"])

    model_config = ConfigDict(json_schema_extra={"examples": [{"name": "MX Agent"}]})


class AppResponse(AppBase):
    id: int = Field(description="Ilova id.", examples=[1])
    created_at: datetime = Field(description="Yaratilgan vaqt.", examples=["2026-09-09T12:30:00"])
    model_config = ConfigDict(from_attributes=True)


class VersionBase(BaseModel):
    version: str = Field(description="Versiya raqami (semver, 20 belgigacha).", examples=["2.4.1"])
    build_number: int = Field(description="Build raqami (butun son, har relizda o'sadi).", examples=[241])
    force_update: bool = Field(False, description="Majburiy yangilanish — ilova eski versiyada ishlashga ruxsat bermaydi.")
    update_url: Optional[str] = Field(None, description="APK/IPA yuklab olish manzili (POST /api/v1/apps/upload-apk qaytargan url yoki tashqi havola).", examples=["/static/uploads/apps/mx-agent-2.4.1.apk"])
    message: Optional[str] = Field(None, description="Yangilanish matni (nima o'zgardi), 1000 belgigacha.", examples=["Xatolar tuzatildi, sinxronizatsiya tezlashdi"])
    title: Optional[str] = Field(None, description="Yangilanish sarlavhasi, 200 belgigacha.", examples=["Yangi versiya 2.4.1"])


class VersionCreate(VersionBase):
    """POST /api/v1/apps/{app_id}/versions (SUPERADMIN/ADMIN). Eng oxirgi qo'shilgani /latest-version da qaytadi."""

    app_id: int = Field(description="Ilova id; URL'dagi {app_id} bilan bir xil bo'lishi shart (aks holda 400).", examples=[1])

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "version": "2.4.1",
                    "build_number": 241,
                    "force_update": False,
                    "update_url": "/static/uploads/apps/mx-agent-2.4.1.apk",
                    "message": "Xatolar tuzatildi, sinxronizatsiya tezlashdi",
                    "title": "Yangi versiya 2.4.1",
                    "app_id": 1,
                }
            ]
        }
    )


class VersionUpdate(BaseModel):
    """PUT /api/v1/apps/versions/{version_id}: faqat yuborilgan maydonlar o'zgaradi (SUPERADMIN/ADMIN)."""

    version: Optional[str] = Field(None, description="Versiya raqami.", examples=["2.4.1"])
    build_number: Optional[int] = Field(None, description="Build raqami.", examples=[241])
    force_update: Optional[bool] = Field(None, description="Majburiy yangilanish.", examples=[False])
    update_url: Optional[str] = Field(None, description="APK/IPA yuklab olish manzili.", examples=["/static/uploads/apps/mx-agent-2.4.1.apk"])
    message: Optional[str] = Field(None, description="Yangilanish matni.", examples=["Xatolar tuzatildi, sinxronizatsiya tezlashdi"])
    title: Optional[str] = Field(None, description="Yangilanish sarlavhasi.", examples=["Yangi versiya 2.4.1"])

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "version": "2.4.1",
                    "build_number": 241,
                    "force_update": False,
                    "update_url": "/static/uploads/apps/mx-agent-2.4.1.apk",
                    "message": "Xatolar tuzatildi, sinxronizatsiya tezlashdi",
                    "title": "Yangi versiya 2.4.1",
                }
            ]
        }
    )


class VersionResponse(VersionBase):
    id: int = Field(description="Versiya yozuvi id.", examples=[15])
    app_id: int = Field(description="Ilova id.", examples=[1])
    created_at: datetime = Field(description="Qo'shilgan vaqt (eng oxirgisi joriy versiya).", examples=["2026-09-09T12:30:00"])
    model_config = ConfigDict(from_attributes=True)
