from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from apps.user.schemas import UserResponse


class WorkingSessionBase(BaseModel):
    session: datetime = Field(description="Sessiya (ish boshlash) vaqti, timezone bilan; kunlik eng birinchisi ish boshlanishi hisoblanadi.", examples=["2026-09-09T08:30:00+05:00"])
    device_name: str = Field(description="Qurilma nomi (kassa/telefon).", examples=["Kassa-1"])
    app: str | None = Field(None, description="Qaysi ilova (masalan mx-manager). GET /user/{id}?app= filtrida mx-manager barcha ilovalarni qaytaradi.", examples=["mx-manager"])
    is_testing: bool | None = Field(None, description="Test rejimidagi sessiya (admin panelda 'test' belgisi).", examples=[False])


class WorkingSessionCreate(WorkingSessionBase):
    """POST /api/v1/working-sessions/create: joriy (token) foydalanuvchi uchun sessiya yoziladi."""

    app: str = Field(description="Qaysi ilova (masalan mx-manager).", examples=["mx-manager"])
    is_testing: bool = Field(False, description="Test rejimidagi sessiya.")

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "session": "2026-09-09T08:30:00+05:00",
                    "device_name": "Kassa-1",
                    "app": "mx-manager",
                    "is_testing": False,
                }
            ]
        }
    )


class WorkingSessionResponse(WorkingSessionBase):
    id: int = Field(description="Sessiya id.", examples=[301])
    created_at: datetime = Field(description="Server yozgan vaqt.", examples=["2026-09-09T12:30:00"])
    model_config = ConfigDict(from_attributes=True)


class WorkerSessionResponse(BaseModel):
    """GET /api/v1/working-sessions: kompaniya xodimlarining bugungi eng birinchi sessiyasi."""

    user: UserResponse = Field(description="Xodim.")
    session: WorkingSessionResponse = Field(description="Bugungi eng birinchi sessiyasi.")
    model_config = ConfigDict(from_attributes=True)


class WorkStartTimeResponse(BaseModel):
    """GET /api/v1/working-sessions/user/{user_id}/start-time javobi."""

    session: datetime = Field(description="Bugungi (bo'lmasa kechagi) eng birinchi sessiya vaqti.", examples=["2026-09-09T08:30:00+05:00"])
    is_yesterday: bool = Field(description="true — bugun sessiya yo'q, kechagisi qaytarildi.", examples=[False])
