from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field


class NotificationBase(BaseModel):
    title: str = Field(..., max_length=250, description="Sarlavha (push va ro'yxatda ko'rinadi).", examples=["Yangi aksiya"])
    message: Optional[str] = Field(None, max_length=2000, description="Matn (push body).", examples=["Kolbasa Doktorskaya 10% chegirma bilan"])
    date: Optional[str] = Field(None, max_length=10, description="Sana, DD.MM.YYYY formatidagi matn (1C yuboradi).", examples=["09.09.2026"])  # Format: DD.MM.YYYY
    author: Optional[str] = Field(None, max_length=100, description="Muallif (kim yubordi) — erkin matn.", examples=["1C"])
    user_type: Optional[str] = Field(None, max_length=50, description="Qaysi rolga mo'ljallangan (UserType qiymati: AGENT, CASHIER, ...). Bo'sh — barchaga.", examples=["AGENT"])
    user_1c_id: Optional[int] = Field(None, description="Nishon xodimning 1C kodi (users.user_1c_id); push shu foydalanuvchining fcm_token'iga boradi.", examples=[7])


class NotificationCreate(NotificationBase):
    """POST /api/v1/notifications/create: token bilan (SUPERADMIN/ADMIN — istalgan kompaniya; MANAGER/SUPERVISOR — faqat o'z kompaniyasi)
    yoki tokensiz security_key bilan (1C). Yozuv saqlanadi va nishon xodimlarga FCM push ketadi."""

    company_id: Optional[int] = Field(None, description="Kompaniya id. security_key berilsa kalit kompaniyasi olinadi (nomuvofiq bo'lsa 400); MANAGER/SUPERVISOR uchun o'z kompaniyasi majburan.", examples=[17])
    security_key: Optional[str] = Field(None, max_length=255, description="Kompaniya maxfiy kaliti — tokensiz (1C dan) yuborish uchun; token bo'lsa shart emas. Noto'g'ri bo'lsa 400.", examples=["sk-17-a1b2c3d4e5f6"])
    users_1c_id: Optional[List[int]] = Field(None, description="Bir nechta nishon xodimning 1C kodlari; berilsa user_1c_id o'rniga shu ro'yxatga push ketadi.", examples=[[7, 8]])

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "title": "Yangi aksiya",
                    "message": "Kolbasa Doktorskaya 10% chegirma bilan",
                    "date": "09.09.2026",
                    "author": "1C",
                    "user_type": "AGENT",
                    "user_1c_id": 7,
                    "company_id": 17,
                    "security_key": "sk-17-a1b2c3d4e5f6",
                    "users_1c_id": [7, 8],
                }
            ]
        }
    )


class NotificationUpdate(BaseModel):
    """Bildirishnomani tahrirlash (hozircha alohida endpointda ishlatilmaydi)."""

    title: Optional[str] = Field(None, max_length=250, description="Sarlavha.", examples=["Yangi aksiya"])
    message: Optional[str] = Field(None, max_length=2000, description="Matn.", examples=["Kolbasa Doktorskaya 10% chegirma bilan"])
    date: Optional[str] = Field(None, max_length=10, description="Sana, DD.MM.YYYY.", examples=["09.09.2026"])
    author: Optional[str] = Field(None, max_length=100, description="Muallif.", examples=["1C"])
    user_type: Optional[str] = Field(None, max_length=50, description="Qaysi rolga (UserType qiymati); bo'sh — barchaga.", examples=["AGENT"])
    user_1c_id: Optional[int] = Field(None, description="Nishon xodimning 1C kodi.", examples=[7])
    company_id: Optional[int] = Field(None, description="Kompaniya id.", examples=[17])
    user_id: Optional[int] = Field(None, description="Foydalanuvchi id (bildirishnoma jadvalida bunday ustun yo'q — ishlatilmaydi).", examples=[193])

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "title": "Yangi aksiya",
                    "message": "Kolbasa Doktorskaya 10% chegirma bilan",
                    "date": "09.09.2026",
                    "author": "1C",
                    "user_type": "AGENT",
                    "user_1c_id": 7,
                    "company_id": 17,
                    "user_id": 193,
                }
            ]
        }
    )


class AdminNotificationCreate(BaseModel):
    """POST /api/v1/notifications/send-to-user (SUPERADMIN/ADMIN): bazadagi foydalanuvchi id bo'yicha yuborish.
    company_id/user_1c_id/user_type nishon foydalanuvchidan olinadi, o'qilmagan holat yoziladi, FCM push ketadi."""

    user_id: int = Field(..., description="Nishon foydalanuvchining bazadagi id'si (yo'q bo'lsa 404).", examples=[193])
    title: str = Field(..., max_length=250, description="Sarlavha.", examples=["Smena hisoboti"])
    message: Optional[str] = Field(None, max_length=2000, description="Matn (push body).", examples=["Bugungi smenani yopishni unutmang"])
    date: Optional[str] = Field(None, max_length=10, description="Sana, DD.MM.YYYY.", examples=["09.09.2026"])
    author: Optional[str] = Field(None, max_length=100, description="Muallif.", examples=["Administrator"])

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "user_id": 193,
                    "title": "Smena hisoboti",
                    "message": "Bugungi smenani yopishni unutmang",
                    "date": "09.09.2026",
                    "author": "Administrator",
                }
            ]
        }
    )


class AdminNotificationBy1cIdCreate(BaseModel):
    """POST /api/v1/notifications/send-to-user-1c (SUPERADMIN/ADMIN): xodimning 1C kodi bo'yicha yuborish."""

    user_1c_id: int = Field(..., description="Nishon xodimning 1C kodi (users.user_1c_id); topilmasa 404.", examples=[7])
    company_id: Optional[int] = Field(None, description="Kompaniya id — qidiruvni shu kompaniya bilan cheklash (bir xil 1C kod bir nechta kompaniyada bo'lsa).", examples=[17])
    title: str = Field(..., max_length=250, description="Sarlavha.", examples=["Smena hisoboti"])
    message: Optional[str] = Field(None, max_length=2000, description="Matn (push body).", examples=["Bugungi smenani yopishni unutmang"])
    date: Optional[str] = Field(None, max_length=10, description="Sana, DD.MM.YYYY.", examples=["09.09.2026"])
    author: Optional[str] = Field(None, max_length=100, description="Muallif.", examples=["Administrator"])

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "user_1c_id": 7,
                    "company_id": 17,
                    "title": "Smena hisoboti",
                    "message": "Bugungi smenani yopishni unutmang",
                    "date": "09.09.2026",
                    "author": "Administrator",
                }
            ]
        }
    )


class SecurityKeyNotificationCreate(BaseModel):
    """POST /api/v1/notifications/send-by-key: tokensiz, kompaniya maxfiy kaliti bilan (1C dan) xodimga yuborish."""

    security_key: str = Field(..., max_length=255, description="Kompaniya maxfiy kaliti (GET /api/v1/companies/{id}/security-keys); noto'g'ri bo'lsa 400.", examples=["sk-17-a1b2c3d4e5f6"])
    user_1c_id: int = Field(..., description="Nishon xodimning 1C kodi (users.user_1c_id); topilmasa 404.", examples=[7])
    title: str = Field(..., max_length=250, description="Sarlavha.", examples=["Yangi buyurtma"])
    message: Optional[str] = Field(None, max_length=2000, description="Matn (push body).", examples=["Mijoz K-0001 uchun buyurtma tayyor"])
    date: Optional[str] = Field(None, max_length=10, description="Sana, DD.MM.YYYY.", examples=["09.09.2026"])
    author: Optional[str] = Field(None, max_length=100, description="Muallif.", examples=["1C"])

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "security_key": "sk-17-a1b2c3d4e5f6",
                    "user_1c_id": 7,
                    "title": "Yangi buyurtma",
                    "message": "Mijoz K-0001 uchun buyurtma tayyor",
                    "date": "09.09.2026",
                    "author": "1C",
                }
            ]
        }
    )


class NotificationStatusResponse(BaseModel):
    """Joriy foydalanuvchi uchun o'qilganlik holati."""

    id: int = Field(description="Holat yozuvi id.", examples=[77])
    is_read: bool = Field(description="O'qilganmi.", examples=[True])
    read_at: Optional[datetime] = Field(None, description="O'qilgan vaqt; o'qilmagan bo'lsa bo'sh.", examples=["2026-09-09T12:30:00"])

    model_config = ConfigDict(from_attributes=True)


class NotificationResponse(BaseModel):
    id: int = Field(description="Bildirishnoma id.", examples=[41])
    company_id: Optional[int] = Field(None, description="Kompaniya id; bo'sh — kompaniyaga bog'lanmagan.", examples=[17])
    user_1c_id: Optional[int] = Field(None, description="Nishon xodimning 1C kodi; bo'sh — umumiy.", examples=[7])
    created_at: datetime = Field(description="Yaratilgan vaqt (ro'yxat shu bo'yicha kamayib tartiblanadi).", examples=["2026-09-09T12:30:00"])
    title: str = Field(..., max_length=250, description="Sarlavha.", examples=["Yangi aksiya"])
    message: Optional[str] = Field(None, max_length=2000, description="Matn.", examples=["Kolbasa Doktorskaya 10% chegirma bilan"])
    status: Optional[NotificationStatusResponse] = Field(None, description="Joriy foydalanuvchi uchun o'qilganlik holati (GET /notifications va /notifications/user da to'ldiriladi); yozuv bo'lmasa bo'sh = o'qilmagan.")
    author: Optional[str] = Field(None, description="Muallif.", examples=["1C"])

    model_config = ConfigDict(from_attributes=True)


class NotificationUserStatusBase(BaseModel):
    is_read: bool = Field(False, description="O'qilganmi.")


class NotificationUserStatusCreate(NotificationUserStatusBase):
    """Foydalanuvchi uchun o'qilganlik yozuvi (endpointlarda server o'zi yaratadi: POST /notifications/{id}/read)."""

    notification_id: int = Field(description="Bildirishnoma id.", examples=[41])
    user_id: int = Field(description="Foydalanuvchi id.", examples=[193])

    model_config = ConfigDict(json_schema_extra={"examples": [{"is_read": False, "notification_id": 41, "user_id": 193}]})


class NotificationUserStatusUpdate(NotificationUserStatusBase):
    """O'qilganlik holatini o'zgartirish."""

    model_config = ConfigDict(json_schema_extra={"examples": [{"is_read": True}]})


class NotificationUserStatusResponse(NotificationUserStatusBase):
    """POST /api/v1/notifications/{notification_id}/read javobi."""

    id: int = Field(description="Holat yozuvi id.", examples=[77])
    notification_id: int = Field(description="Bildirishnoma id.", examples=[41])
    user_id: int = Field(description="Foydalanuvchi id.", examples=[193])
    read_at: Optional[datetime] = Field(None, description="O'qilgan vaqt.", examples=["2026-09-09T12:30:00"])
    created_at: datetime = Field(description="Yozuv yaratilgan vaqt.", examples=["2026-09-09T12:30:00"])
    updated_at: Optional[datetime] = Field(None, description="Oxirgi yangilangan vaqt.", examples=["2026-09-09T12:30:00"])

    model_config = ConfigDict(from_attributes=True)


class UnreadCountResponse(BaseModel):
    """GET /api/v1/notifications/unread-count javobi."""

    unread_count: int = Field(description="Joriy foydalanuvchiga tegishli (user_1c_id yoki company_id bo'yicha) o'qilmagan bildirishnomalar soni.", examples=[3])
    model_config = ConfigDict(from_attributes=True)
