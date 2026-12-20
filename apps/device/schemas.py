from datetime import datetime
from typing import Any, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator


class DeviceBase(BaseModel):
    name: str = Field(..., max_length=100, description="Qurilma nomi (kassa/telefon).", examples=["Kassa-1 Samsung A52"])
    device_uuid: str = Field(..., max_length=255, description="Qurilmaning unikal identifikatori (ilova generatsiya qiladi); takrorlansa 400.", examples=["a3f5c2e1-7b8d-4c9e-9f10-2d3e4f5a6b7c"])
    platform: Optional[str] = Field(None, max_length=50, description="Platforma (erkin matn: android, ios, windows); admin panelda filtr.", examples=["android"])
    model: Optional[str] = Field(None, max_length=100, description="Qurilma modeli.", examples=["Samsung SM-A525F"])
    os_version: Optional[str] = Field(None, max_length=50, description="Operatsion tizim versiyasi.", examples=["Android 14"])
    app_version: Optional[str] = Field(None, max_length=50, description="O'rnatilgan ilova versiyasi.", examples=["2.4.1"])
    is_active: bool = Field(True, description="Faol qurilma; ro'yxatda ?is_active bo'yicha filtr.")
    last_seen: Optional[datetime] = Field(None, description="Oxirgi faollik vaqti (ilova yuboradi).", examples=["2026-09-09T12:30:00"])
    user_id: Optional[int] = Field(None, description="Qurilma egasi — foydalanuvchi id (o'z kompaniyasi xodimi, aks holda 404). Bo'sh — biriktirilmagan.", examples=[193])


class DeviceCreate(DeviceBase):
    """POST /api/v1/devices/ (SUPERADMIN/ADMIN/MANAGER)."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "name": "Kassa-1 Samsung A52",
                    "device_uuid": "a3f5c2e1-7b8d-4c9e-9f10-2d3e4f5a6b7c",
                    "platform": "android",
                    "model": "Samsung SM-A525F",
                    "os_version": "Android 14",
                    "app_version": "2.4.1",
                    "is_active": True,
                    "last_seen": "2026-09-09T12:30:00",
                    "user_id": 193,
                }
            ]
        }
    )


class DeviceUpdate(BaseModel):
    """PUT /api/v1/devices/{device_id}: faqat yuborilgan maydonlar o'zgaradi (SUPERADMIN/ADMIN/MANAGER)."""

    name: Optional[str] = Field(None, max_length=100, description="Qurilma nomi.", examples=["Kassa-1 Samsung A52"])
    device_uuid: Optional[str] = Field(None, max_length=255, description="Qurilmaning unikal identifikatori.", examples=["a3f5c2e1-7b8d-4c9e-9f10-2d3e4f5a6b7c"])
    platform: Optional[str] = Field(None, max_length=50, description="Platforma (android, ios, windows).", examples=["android"])
    model: Optional[str] = Field(None, max_length=100, description="Qurilma modeli.", examples=["Samsung SM-A525F"])
    os_version: Optional[str] = Field(None, max_length=50, description="Operatsion tizim versiyasi.", examples=["Android 14"])
    app_version: Optional[str] = Field(None, max_length=50, description="O'rnatilgan ilova versiyasi.", examples=["2.4.1"])
    is_active: Optional[bool] = Field(None, description="Faol qurilma.", examples=[True])
    last_seen: Optional[datetime] = Field(None, description="Oxirgi faollik vaqti.", examples=["2026-09-09T12:30:00"])
    user_id: Optional[int] = Field(None, description="Qurilma egasi — foydalanuvchi id (o'z kompaniyasi xodimi, aks holda 404).", examples=[193])

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "name": "Kassa-1 Samsung A52",
                    "device_uuid": "a3f5c2e1-7b8d-4c9e-9f10-2d3e4f5a6b7c",
                    "platform": "android",
                    "model": "Samsung SM-A525F",
                    "os_version": "Android 14",
                    "app_version": "2.4.1",
                    "is_active": True,
                    "last_seen": "2026-09-09T12:30:00",
                    "user_id": 193,
                }
            ]
        }
    )


class DeviceResponse(DeviceBase):
    id: int = Field(description="Qurilma id.", examples=[8])
    created_at: datetime = Field(description="Ro'yxatga olingan vaqt.", examples=["2026-09-09T12:30:00"])

    model_config = ConfigDict(from_attributes=True)


def _clip(limit: int):
    """Uzun qiymat 422 bermasin — ustun uzunligigacha qisqartiriladi (kassa qurilma nomini o'zi tanlamaydi)."""
    def run(value):
        if value is None:
            return None
        text = str(value).strip()
        return text[:limit] or None
    return run


class DeviceCheckIn(BaseModel):
    """POST /api/v1/devices/checkin — kassa (har qanday rol) o'zini bildiradi: qurilma yozuvi yaratiladi yoki
    yangilanadi (`device_uuid` bo'yicha), `last_seen` hozirgi vaqt; `start=true` — ish sessiyasi ham yoziladi."""

    device_uuid: str = Field(..., min_length=1, max_length=255, description="Qurilmaning (o'rnatilgan ilovaning) barqaror identifikatori — kassa sotuv va stansiyada ishlatadigan `device_id`.", examples=["17623456789011234"])
    name: Optional[str] = Field(None, description="Qurilma nomi (kompyuter nomi yoki «Android kassa»). Bo'sh — avvalgisi qoladi; yangi qurilmada «Kassa <id oxiri>».", examples=["KASSA-1"])
    platform: Optional[str] = Field(None, description="Platforma: windows, android, …", examples=["windows"])
    model: Optional[str] = Field(None, description="Qurilma modeli (ma'lum bo'lsa).", examples=["Samsung SM-A525F"])
    os_version: Optional[str] = Field(None, description="Operatsion tizim versiyasi.", examples=["Windows 10 Pro 10.0 (Build 19045)"])
    app_version: Optional[str] = Field(None, description="Ilova versiyasi.", examples=["1.6.3"])
    app: Optional[str] = Field("mxsale", description="Qaysi ilova — ish sessiyasida va admin panel filtrida.", examples=["mxsale"])
    start: bool = Field(False, description="true — ish boshlandi (tizimga kirish yoki ilova ishga tushishi): ish sessiyasi yoziladi. false — «hali shu yerdaman» (faqat `last_seen`).")
    is_testing: bool = Field(False, description="Sinov (debug) yig'masi — sessiya «test» deb belgilanadi.")

    _name = field_validator("name", mode="before")(_clip(100))
    _platform = field_validator("platform", mode="before")(_clip(50))
    _model = field_validator("model", mode="before")(_clip(100))
    _os = field_validator("os_version", mode="before")(_clip(50))
    _appv = field_validator("app_version", mode="before")(_clip(50))
    _app = field_validator("app", mode="before")(_clip(250))

    @field_validator("device_uuid", mode="before")
    @classmethod
    def _uuid(cls, value):
        return str(value or "").strip()

    model_config = ConfigDict(json_schema_extra={"examples": [{
        "device_uuid": "17623456789011234", "name": "KASSA-1", "platform": "windows",
        "os_version": "Windows 10 Pro 10.0 (Build 19045)", "app_version": "1.6.3", "app": "mxsale", "start": True,
    }]})


class DeviceCheckInResponse(BaseModel):
    device_id: int = Field(description="Qurilma yozuvi id.", examples=[8])
    created: bool = Field(description="true — qurilma shu so'rovda birinchi marta ro'yxatga olindi.")
    session_id: Optional[int] = Field(None, description="Yozilgan ish sessiyasi id (`start=true` bo'lsa); takror (bir necha daqiqa ichida) yoki `start=false` — null.", examples=[301])
    last_seen: datetime = Field(description="Server yozgan oxirgi faollik vaqti.", examples=["2026-11-12T20:30:00"])


class TillLogsIn(BaseModel):
    """POST /api/v1/devices/logs — kassa o'z xatolar jurnalining yozuvlarini fonda yuboradi. Mazmun uchun rad etilmaydi:
    yaroqsiz / juda uzun yozuv serverda kesiladi yoki tashlab ketiladi (kaliti baribir «qabul qilindi» bo'lib qaytadi)."""

    device_uuid: str = Field("", description="Qurilma identifikatori (`/devices/checkin` dagi bilan bir xil).", examples=["17623456789011234"])
    device_name: Optional[str] = Field(None, description="Qurilma nomi; bo'sh — «Qurilmalar»dagi nomi olinadi.", examples=["KASSA-1"])
    platform: Optional[str] = Field(None, examples=["windows"])
    os_version: Optional[str] = Field(None, examples=["Windows 10 Pro 10.0 (Build 19045)"])
    app_version: Optional[str] = Field(None, examples=["1.6.9"])
    entries: list[Any] = Field(default_factory=list, description=(
        "Jurnal yozuvlari, ko'pi bilan 200 ta (ortig'i keyingi so'rovda). Har biri: `key` — kassa bergan kalit (qayta kelsa "
        "ikkinchi marta yozilmaydi), `at` — kassa soati, `kind` — tur (flutter, dart, startup, abort, scanner, …), "
        "`message` — matn, `stack` — chaqiruvlar izi (bo'lsa)."),
        examples=[[{"key": "17623456789011234:1765101600000:1", "at": "2026-12-07T10:00:00", "kind": "scanner",
                    "message": "skan tashlab yuborildi: qaytarish oynasi skanerni bo'shatmagan"}]])

    @field_validator("device_uuid", mode="before")
    @classmethod
    def _uuid(cls, value):
        return str(value or "").strip()

    @field_validator("device_name", "platform", "os_version", "app_version", mode="before")
    @classmethod
    def _text(cls, value):
        return None if value is None else str(value).strip()

    @field_validator("entries", mode="before")
    @classmethod
    def _list(cls, value):
        return value if isinstance(value, list) else []


class TillLogsOut(BaseModel):
    saved: int = Field(description="Qabul qilingan yozuvlar soni.", examples=[1])
    keys: list[str] = Field(description="Qabul qilingan kalitlar — kassa ularni yuborilgan deb belgilaydi.")

