from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field


class LocationBase(BaseModel):
    latitude: float = Field(..., ge=-90, le=90, description="Kenglik (WGS84), -90..90.", examples=[41.311081])
    longitude: float = Field(..., ge=-180, le=180, description="Uzunlik (WGS84), -180..180.", examples=[69.240562])
    device_name: Optional[str] = Field(None, max_length=100, description="Nuqtani yuborgan qurilma nomi.", examples=["Samsung A52"])
    is_active: bool = Field(True, description="Faol nuqta; ro'yxatda ?is_active bo'yicha filtr.")


class LocationCreate(LocationBase):
    """POST /api/v1/locations/: bitta GPS nuqtasini qo'lda yozish."""

    user_id: int = Field(description="Nuqta kimniki — foydalanuvchi id (mavjud bo'lishi shart, aks holda 404).", examples=[193])

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "latitude": 41.311081,
                    "longitude": 69.240562,
                    "device_name": "Samsung A52",
                    "is_active": True,
                    "user_id": 193,
                }
            ]
        }
    )


class LocationUpdate(BaseModel):
    """PUT /api/v1/locations/{location_id}: faqat yuborilgan maydonlar o'zgaradi."""

    latitude: Optional[float] = Field(None, ge=-90, le=90, description="Kenglik (WGS84), -90..90.", examples=[41.311081])
    longitude: Optional[float] = Field(None, ge=-180, le=180, description="Uzunlik (WGS84), -180..180.", examples=[69.240562])
    device_name: Optional[str] = Field(None, max_length=100, description="Qurilma nomi.", examples=["Samsung A52"])
    is_active: Optional[bool] = Field(None, description="Faol nuqta.", examples=[True])
    user_id: Optional[int] = Field(None, description="Foydalanuvchi id.", examples=[193])

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "latitude": 41.311081,
                    "longitude": 69.240562,
                    "device_name": "Samsung A52",
                    "is_active": True,
                    "user_id": 193,
                }
            ]
        }
    )


class LocationRead(LocationBase):
    id: int = Field(description="Nuqta id.", examples=[5012])
    user_id: int = Field(description="Foydalanuvchi id.", examples=[193])
    created_at: datetime = Field(description="Server yozgan vaqt; kunlik tarix (/user-history/{user_id}) shu bo'yicha.", examples=["2026-09-09T12:30:00"])

    model_config = ConfigDict(from_attributes=True)


class LocationBatchItem(BaseModel):
    """Bitta GPS nuqtasi (ilova oflayn to'plab, keyin ommaviy yuboradi)."""

    latitude: float = Field(..., ge=-90, le=90, description="Kenglik (WGS84), -90..90.", examples=[41.311081])
    longitude: float = Field(..., ge=-180, le=180, description="Uzunlik (WGS84), -180..180.", examples=[69.240562])
    device_name: Optional[str] = Field(None, max_length=100, description="Qurilma nomi; bo'sh bo'lsa 'Unknown'.", examples=["Samsung A52"])
    speed: Optional[float] = Field(0.0, description="Tezlik (GPS bergan qiymat); bo'lmasa 0.", examples=[4.2])
    bearing: Optional[float] = Field(0.0, description="Harakat yo'nalishi (bearing), gradus; bo'lmasa 0.", examples=[135.0])
    accuracy: Optional[float] = Field(0.0, description="GPS aniqligi (metr); bo'lmasa 0.", examples=[8.5])
    altitude: Optional[float] = Field(0.0, description="Balandlik (metr); bo'lmasa 0.", examples=[420.0])
    timestamp: Optional[datetime] = Field(None, description="Nuqta olingan vaqt (ISO 8601); bo'lmasa server vaqti.", examples=["2026-09-09T12:30:00"])


class LocationBatchRequest(BaseModel):
    """POST /api/v1/locations/batch: dala xodimi (AGENT, DELIVERER, MERCHANDISER, SUPERVISOR, VENDOR_AGENT)
    nuqtalarini ommaviy yuboradi — har biri WebSocket update_location kabi rahbarlar zanjiriga uzatiladi va bazaga yoziladi."""

    locations: List[LocationBatchItem] = Field(description="Nuqtalar ro'yxati (vaqt tartibida).")

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "locations": [
                        {
                            "latitude": 41.311081,
                            "longitude": 69.240562,
                            "device_name": "Samsung A52",
                            "speed": 4.2,
                            "bearing": 135.0,
                            "accuracy": 8.5,
                            "altitude": 420.0,
                            "timestamp": "2026-09-09T12:30:00",
                        },
                        {
                            "latitude": 41.311420,
                            "longitude": 69.241105,
                            "device_name": "Samsung A52",
                            "speed": 3.8,
                            "bearing": 140.0,
                            "accuracy": 6.0,
                            "altitude": 421.0,
                            "timestamp": "2026-09-09T12:31:00",
                        },
                    ]
                }
            ]
        }
    )
