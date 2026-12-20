from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from apps.desktop_update.models import APP_KINDS

# Ruxsat etilgan dastur kalitlari — ro'yxat bitta joyda (`models.APP_KINDS`)
_APP_PATTERN = rf"^({'|'.join(APP_KINDS)})$"


class VersionInfoResponse(BaseModel):
    """Desktop ilova auto-update tekshiruvi uchun javob."""

    app: str = Field("pos", description="Qaysi dastur: `pos` — kassa (Windows), `godex` — MXManager, `food` — MX Food (Windows).", examples=["pos"])
    version: str = Field(description="Joriy (eng oxirgi faol) reliz versiyasi.", examples=["1.4.2"])
    url: str = Field(description="ZIP yuklab olish manzili: proxy rejimida backendning /api/v1/app/download (kassadan boshqa dasturda `?app=…` bilan), presigned/public rejimida MinIO havolasi.", examples=["https://api.mxsoft.uz/api/v1/app/download"])
    notes: Optional[str] = Field(None, description="Reliz izohi (nima o'zgardi).", examples=["Chek chop etish tuzatildi"])
    mandatory: bool = Field(False, description="Majburiy yangilanish — ilova yangilamasdan ishlamaydi.")
    # CR8 — qo'shimcha, hammasi ixtiyoriy (eski kassa / MXManager ularni o'qimaydi)
    release_id: Optional[int] = Field(None, description="Reliz yozuvi id (`desktop_app_versions.id`).", examples=[12])
    sha256: Optional[str] = Field(None, description="Tarqatilayotgan ZIP ning SHA-256 (hex, kichik harf). Eski relizda "
                                                    "birinchi so'rovdan keyin to'ladi; null — hali hisoblanmagan.",
                                  examples=["9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08"])
    size_bytes: Optional[int] = Field(None, description="ZIP hajmi (bayt).", examples=[52428800])
    release_url: Optional[str] = Field(None, description="Aynan SHU relizga mahkamlangan manzil (`/app/download?…&release_id=`): "
                                                         "yuklab olish davomida yangi reliz chiqsa yoki bu reliz olib qo'yilsa "
                                                         "boshqa fayl kelmaydi (olib qo'yilsa 404). presigned / public rejimida "
                                                         "`url` ning o'zi (u ham shu obyektga ishora qiladi).",
                                       examples=["https://market.mxsoft.uz/api/v1/app/download?app=food&release_id=12"])


class VersionRegister(BaseModel):
    """ZIP allaqachon MinIO'ga yuklangan bo'lsa — versiyani ro'yxatga olish."""

    app: str = Field("pos", pattern=_APP_PATTERN, description="Qaysi dastur: `pos` — kassa (Windows), `godex` — MXManager, `food` — MX Food (Windows).", examples=["pos"])
    version: str = Field(min_length=1, max_length=50, pattern=r"^[0-9A-Za-z][0-9A-Za-z.\-+_]*$", description="Versiya raqami (harf/raqam bilan boshlanadi; . - + _ ruxsat). Shu dasturning faol relizlari orasida unikal — takrorlansa 400.", examples=["1.4.2"])
    object_key: str = Field(min_length=1, max_length=500, description="MinIO bucket ichidagi ZIP obyekt kaliti (CI yuklagan); mavjud bo'lmasa 400.", examples=["updates/app-1.4.2.zip"])
    notes: Optional[str] = Field(None, description="Reliz izohi.", examples=["Chek chop etish tuzatildi"])
    mandatory: bool = Field(False, description="Majburiy yangilanish.")

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "version": "1.4.2",
                    "object_key": "updates/app-1.4.2.zip",
                    "notes": "Chek chop etish tuzatildi",
                    "mandatory": False,
                }
            ]
        }
    )


class VersionRecordResponse(BaseModel):
    """Reliz yozuvi (POST /api/v1/app/version, /version/upload va GET /version/history)."""

    id: int = Field(description="Reliz yozuvi id (kattasi — eng oxirgi).", examples=[12])
    app: str = Field("pos", description="Qaysi dastur: `pos` — kassa, `godex` — MXManager, `food` — MX Food.", examples=["pos"])
    version: str = Field(description="Versiya raqami.", examples=["1.4.2"])
    object_key: str = Field(description="MinIO obyekt kaliti.", examples=["updates/app-1.4.2.zip"])
    notes: Optional[str] = Field(None, description="Reliz izohi.", examples=["Chek chop etish tuzatildi"])
    mandatory: bool = Field(description="Majburiy yangilanish.", examples=[False])
    created_at: datetime = Field(description="E'lon qilingan vaqt.", examples=["2026-09-09T12:30:00"])
    sha256: Optional[str] = Field(None, description="ZIP ning SHA-256 (hex).")
    size_bytes: Optional[int] = Field(None, description="ZIP hajmi (bayt).")
