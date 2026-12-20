"""Alohida mijoz ilovasi API — `/api/v1/mobile/app/{code}` (docs/CUSTOMER_APP.md).

Ikki yo'l, qolgani umumiy mobil API (`apps/customer/mobile_routes.py`) — o'zgarmagan:

    GET  /mobile/app/{code}         ochiq: ilova sozlamasi (kompaniya, nom, logotip, rang)
    POST /mobile/app/{code}/join    mijoz tokeni bilan: hisobni shu kompaniyaga qo'shish (har ochilishda chaqirsa bo'ladi)

Kirish o'sha — `POST /mobile/auth/request-code` → `/mobile/auth/verify` (SMS kod). Xatolar umumiy formatda
(`apps/base/errors.py`): barqaror kod `error.code` da.
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from apps.company import logo as company_logo
from apps.customer import mobile_service, signup_confirm
from apps.customer.mobile_routes import _account_payload
from apps.customer.mobile_service import account_by_token
from apps.customer_app import service
from config.database import get_control_session

router = APIRouter(prefix="/mobile/app", tags=["Customer App"])
RETRY_AFTER_SECONDS = 5      # `CONFIRM_REQUIRED`: ilova `join` ni shu oraliqda qayta so'raydi


def _error(status: int, code: str, message: str, **details) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message, "details": details})


async def _app(control: AsyncSession, code: str):
    found = await service.by_code(control, code)
    if found is None:
        raise _error(404, "APP_NOT_FOUND", "Ilova topilmadi yoki o'chirilgan")
    return found


@router.get("/{code}", summary="Alohida ilova sozlamasi (ochiq)")
async def app_config(code: str, request: Request, response: Response, control: AsyncSession = Depends(get_control_session)):
    """**Ochiq — token shart emas.** Ilova ishga tushganda oladi: `tenant_id` (keyingi hamma so'rovlar shu bilan),
    `company_name`, `title` (ilova nomi), `business_type` (RETAIL | KITCHEN), `logo_url` (yo'q — null), `color`
    (#RRGGBB yoki null), `signup` (ro'yxatda yo'q odam o'zi ro'yxatdan o'ta oladimi), `signup_confirm` (yangi mijoz
    do'konda — kassada QR orqali — tasdiqlanadimi; `signup_confirm_branches` — faqat shu filiallar orqali kelganlar),
    `android_url` / `ios_url`. Kalit noto'g'ri yoki ilova o'chirilgan — 404 `APP_NOT_FOUND`."""
    row, tenant = await _app(control, code)
    response.headers["Cache-Control"] = "public, max-age=60"
    return service.config(row, tenant, company_logo.public_base(request), await signup_confirm.rules(control, row.tenant_id))


class JoinRequest(BaseModel):
    name: Optional[str] = Field(None, max_length=255, description="Yangi mijoz ismi (hisobda ism bo'lmasa shu olinadi)")
    branch_id: Optional[int] = Field(None, ge=1, description="Mijoz tanlagan do'kon — sukut filial bo'ladi")
    platform: Optional[str] = Field(None, max_length=20, description="android | ios — faqat jurnal uchun")
    app_version: Optional[str] = Field(None, max_length=30, description="Ilova versiyasi — faqat jurnal uchun")


@router.post("/{code}/join", summary="Hisobni ilova kompaniyasiga qo'shish")
async def app_join(
    code: str,
    request: Request,
    data: Optional[JoinRequest] = None,
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    control: AsyncSession = Depends(get_control_session),
):
    """Kirgan (SMS kod) hisobni shu ilova kompaniyasiga qo'shadi. Takror chaqirish xavfsiz — ilova har ochilganda
    chaqirsa bo'ladi. Javob: `status` — `EXISTING` (allaqachon bog'langan) | `LINKED` (telefon bo'yicha mijoz topildi) |
    `CREATED` (yangi mijoz ochildi); `company` — `GET /mobile/companies` dagi yozuv shakli; `account`; `app`.

    Xatolar: 404 `APP_NOT_FOUND`; 403 `SIGNUP_CLOSED` — raqam mijozlar ro'yxatida yo'q va kompaniya o'zi ro'yxatdan
    o'tishni yopgan; 403 `ACCOUNT_BLOCKED`; 503 `SIGNUP_UNAVAILABLE` — yangi mijozni hozir ochib bo'lmadi (1C javob
    bermadi) — keyinroq qayta urinish mumkin; 403 `CONFIRM_REQUIRED` — kompaniya har yangi ulanishni do'konda tasdiqlaydi (ro'yxatdagi mijozni ham):
    mijoz hali ochilmagan, ilova `GET /mobile/qr` dagi QR ni ko'rsatadi (kassir skanerlaydi) va shu so'rovni
    `error.details.retry_after` soniyada qayta yuborib turadi — tasdiqlangach 200 qaytadi."""
    account = await account_by_token(control, authorization)
    row, tenant = await _app(control, code)
    data = data or JoinRequest()
    joined = await service.enter(control, row, account, name=data.name, branch_id=data.branch_id,
                                 platform=data.platform, app_version=data.app_version)
    if joined.waiting:
        from apps.customer.mobile_routes import QR_TTL_SECONDS
        raise _error(403, signup_confirm.ERROR_CODE, signup_confirm.MESSAGE, company_name=tenant.name,
                     qr_path="/api/v1/mobile/qr", qr_ttl=QR_TTL_SECONDS, retry_after=RETRY_AFTER_SECONDS)
    if joined.status == "NOT_FOUND":
        raise _error(403, "SIGNUP_CLOSED", "Telefon raqamingiz mijozlar ro'yxatida yo'q. Do'konga murojaat qiling.",
                     company_name=tenant.name)
    if joined.status == "BLOCKED":
        raise _error(403, "ACCOUNT_BLOCKED", "Hisob bloklangan")
    if not joined.ok:
        raise _error(503, "SIGNUP_UNAVAILABLE", "Hozir ro'yxatdan o'tkazib bo'lmadi. Birozdan keyin qayta urinib ko'ring.")
    await control.commit()
    await control.refresh(account)
    base = company_logo.public_base(request)
    links = [c for c in await mobile_service.links_for(control, account.id, base) if c["tenant_id"] == row.tenant_id]
    company = next((c for c in links if c["customer_id"] == joined.customer_id), links[0] if links else None)
    from apps.customer_bot import register as name_check

    return {
        "status": joined.status,
        "created": joined.status == "CREATED",
        # Ism yaroqsiz (faqat raqam / emoji / salomlashish): mijoz baribir yaratildi (eski ilova uchun xatti-harakat
        # o'zgarmaydi), lekin YANGI ilova shu maydonni ko'rib o'z formasida ism so'raydi va `name` bilan qayta
        # yuboradi (`PATCH /mobile/profile` ham ishlaydi). `None` — ism joyida.
        "name_problem": name_check.name_problem(account.name),
        "company": company,
        "account": _account_payload(account),
        "app": service.config(row, tenant, base, await signup_confirm.rules(control, row.tenant_id)),
    }
