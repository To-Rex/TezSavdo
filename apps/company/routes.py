from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from apps.base.scoping import is_superadmin
from apps.branch.models import Branch
from apps.company import logo as company_logo
from apps.company.models import Company, SecurityKey
from apps.company.schemas import (
    CompanyCreate,
    CompanyUpdate,
    CompanyResponse,
    CompanyWithBranchesResponse,
    SecurityKeyCreate,
    SecurityKeyUpdate,
    SecurityKeyResponse,
)
from apps.user.models import User, UserType
from apps.user.di import get_current_user_by_token
from apps.activity.services.activity_service import ActivityService
from config.database import get_async_session, get_control_session
from config.limits import clamp_limit


async def _attach_logo_urls(control: AsyncSession, companies, request: Request | None) -> None:
    """Javobdagi `logo_url` — markaziy `tenants.logo_updated_at` dan (rasm tortilmaydi)."""
    urls = await company_logo.logo_urls(control, [c.id for c in companies], company_logo.public_base(request))
    for c in companies:
        c.logo_url = urls.get(c.id)


def _require_company_admin(current_user: User, company_id: int) -> None:
    """SUPERADMIN — istalgan kompaniya; ADMIN — faqat o'z kompaniyasi (update_company bilan bir xil)."""
    if current_user.user_type not in [UserType.SUPERADMIN, UserType.ADMIN]:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    if not is_superadmin(current_user) and company_id != current_user.company_id:
        raise HTTPException(status_code=404, detail="Company not found")

router = APIRouter(
    prefix="/companies",
    tags=["Companies"],
)


# --- Company CRUD ---

@router.post("/", response_model=CompanyResponse, status_code=status.HTTP_201_CREATED)
async def create_company(
    company_data: CompanyCreate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    if current_user.user_type not in [UserType.SUPERADMIN, UserType.ADMIN]:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    
    # Multi-tenant: yangi kompaniya = markaziy yozuv + o'z bazasi
    # (CREATE DATABASE + migratsiya). Nom markaziy ro'yxatda takrorlanmasin.
    from config import tenancy
    from config.database import SCALE_INDEXES

    for t in await tenancy.list_tenants(active_only=False):
        if (t.name or "").strip().lower() == company_data.name.strip().lower():
            raise HTTPException(status_code=400, detail="Company with this name already exists")
    try:
        tenant = await tenancy.create_tenant(company_data.name, scale_indexes=SCALE_INDEXES)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except RuntimeError as e:
        # Baza tayyorlanmadi (migratsiya o'tmadi): sababi javobda — jim 500 emas.
        raise HTTPException(status_code=500, detail=f"Kompaniya bazasi tayyorlanmadi: {str(e)[:300]}")
    async with tenancy.tenant_session(tenant.id) as ts:
        new_company = (await ts.execute(select(Company).where(Company.id == tenant.id))).scalar_one()
        for field, value in company_data.model_dump().items():
            if field != "name" and value is not None:
                setattr(new_company, field, value)
        await ts.commit()
        await ts.refresh(new_company)
    ActivityService.log("company_created", {
        "uz": f"Yangi kompaniya ro'yxatdan o'tdi {new_company.name}",
        "ru": f"Новая компания зарегистрирована {new_company.name}",
        "en": f"New company registered {new_company.name}",
    })
    return new_company


@router.get("/", response_model=list[CompanyWithBranchesResponse])
async def list_companies(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    control: AsyncSession = Depends(get_control_session),
    current_user: User = Depends(get_current_user_by_token),
    skip: int = 0,
    limit: int = 100,
):
    limit = clamp_limit(limit)
    query = select(Company).options(selectinload(Company.branches))
    if not is_superadmin(current_user):
        # Kompaniya izolyatsiyasi: har kim faqat o'z kompaniyasini ko'radi
        query = query.where(Company.id == current_user.company_id)
    result = await session.execute(query.offset(skip).limit(limit))
    companies = result.scalars().all()
    await _attach_logo_urls(control, companies, request)
    return companies


@router.get("/{company_id}", response_model=CompanyWithBranchesResponse)
async def get_company(
    company_id: int,
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    control: AsyncSession = Depends(get_control_session),
    current_user: User = Depends(get_current_user_by_token),
):
    if not is_superadmin(current_user) and company_id != current_user.company_id:
        raise HTTPException(status_code=404, detail="Company not found")
    result = await session.execute(
        select(Company)
        .options(selectinload(Company.branches))
        .where(Company.id == company_id)
    )
    company = result.scalar_one_or_none()
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")
    await _attach_logo_urls(control, [company], request)
    return company


@router.put("/{company_id}/logo", response_model=CompanyResponse)
async def upload_company_logo(
    company_id: int,
    request: Request,
    file: UploadFile = File(..., description="Logotip rasmi: PNG, JPEG, WEBP yoki GIF, 2 MB gacha (SVG qabul qilinmaydi)."),
    session: AsyncSession = Depends(get_async_session),
    control: AsyncSession = Depends(get_control_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Kompaniya logotipini yuklash / almashtirish (multipart `file`). SUPERADMIN — istalgan kompaniya,
    ADMIN — o'z kompaniyasi. Logotip mijoz ilovasi (`/mobile/companies[].logo_url`), veb-kabinet va
    admin panelda ko'rinadi. Javob — kompaniya (`logo_url` yangi versiya bilan)."""
    _require_company_admin(current_user, company_id)
    company = (await session.execute(
        select(Company).options(selectinload(Company.branches)).where(Company.id == company_id)
    )).scalar_one_or_none()
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")
    data = await file.read(company_logo.LOGO_MAX_BYTES + 1)
    await company_logo.save_logo(control, company_id, data, file_name=file.filename or "",
                                 uploaded_by=getattr(current_user, "username", "") or "")
    await _attach_logo_urls(control, [company], request)
    ActivityService.log("company_updated", {
        "uz": f"Kompaniya logotipi yangilandi {company.name}",
        "ru": f"Логотип компании обновлён {company.name}",
        "en": f"Company logo updated {company.name}",
    })
    return company


@router.delete("/{company_id}/logo", status_code=status.HTTP_204_NO_CONTENT)
async def delete_company_logo(
    company_id: int,
    control: AsyncSession = Depends(get_control_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Kompaniya logotipini olib tashlash (SUPERADMIN yoki o'z kompaniyasining ADMIN'i). Yo'q bo'lsa 404."""
    _require_company_admin(current_user, company_id)
    if not await company_logo.delete_logo(control, company_id):
        raise HTTPException(status_code=404, detail="Kompaniya logotipi yo'q")


@router.put("/{company_id}", response_model=CompanyResponse)
async def update_company(
    company_id: int,
    company_update: CompanyUpdate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    if current_user.user_type not in [UserType.SUPERADMIN, UserType.ADMIN]:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    if not is_superadmin(current_user) and company_id != current_user.company_id:
        raise HTTPException(status_code=404, detail="Company not found")

    result = await session.execute(select(Company).where(Company.id == company_id))
    company = result.scalar_one_or_none()
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")

    update_data = company_update.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(company, field, value)
    
    await session.commit()
    await session.refresh(company)
    ActivityService.log("company_updated", {
        "uz": f"Kompaniya ma'lumotlari yangilandi {company.name}",
        "ru": f"Данные компании обновлены {company.name}",
        "en": f"Company info updated {company.name}",
    })
    return company


@router.delete("/{company_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_company(
    company_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    if current_user.user_type != UserType.SUPERADMIN:
        raise HTTPException(status_code=403, detail="Only superadmin can delete companies")
    
    result = await session.execute(select(Company).where(Company.id == company_id))
    company = result.scalar_one_or_none()
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")
    
    ActivityService.log("company_deleted", {
        "uz": f"Kompaniya o'chirildi {company.name}",
        "ru": f"Компания удалена {company.name}",
        "en": f"Company deleted {company.name}",
    })
    await session.delete(company)
    await session.commit()


# --- SecurityKey CRUD ---

@router.post("/{company_id}/security-keys", response_model=SecurityKeyResponse, status_code=status.HTTP_201_CREATED)
async def create_security_key(
    company_id: int,
    key_data: SecurityKeyCreate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    if current_user.user_type not in [UserType.SUPERADMIN, UserType.ADMIN]:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    if not is_superadmin(current_user) and company_id != current_user.company_id:
        raise HTTPException(status_code=404, detail="Company not found")

    if key_data.company_id != company_id:
        raise HTTPException(status_code=400, detail="Company ID mismatch")
    
    # Verify company exists
    company_result = await session.execute(select(Company).where(Company.id == company_id))
    company = company_result.scalar_one_or_none()
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")
    
    # Check if key already exists
    existing_result = await session.execute(select(SecurityKey).where(SecurityKey.key == key_data.key))
    existing = existing_result.scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=400, detail="Security key already exists")
    
    new_key = SecurityKey(**key_data.model_dump())
    session.add(new_key)
    await session.commit()
    await session.refresh(new_key)
    return new_key


@router.get("/{company_id}/security-keys", response_model=list[SecurityKeyResponse])
async def list_security_keys(
    company_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    if not is_superadmin(current_user) and company_id != current_user.company_id:
        raise HTTPException(status_code=404, detail="Company not found")
    result = await session.execute(select(SecurityKey).where(SecurityKey.company_id == company_id))
    return result.scalars().all()


@router.get("/security-keys/{key_id}", response_model=SecurityKeyResponse)
async def get_security_key(
    key_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    result = await session.execute(select(SecurityKey).where(SecurityKey.id == key_id))
    key = result.scalar_one_or_none()
    if not key or (
        not is_superadmin(current_user) and key.company_id != current_user.company_id
    ):
        raise HTTPException(status_code=404, detail="Security key not found")
    return key


@router.put("/security-keys/{key_id}", response_model=SecurityKeyResponse)
async def update_security_key(
    key_id: int,
    key_update: SecurityKeyUpdate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    if current_user.user_type not in [UserType.SUPERADMIN, UserType.ADMIN]:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    
    result = await session.execute(select(SecurityKey).where(SecurityKey.id == key_id))
    key = result.scalar_one_or_none()
    if not key or (
        not is_superadmin(current_user) and key.company_id != current_user.company_id
    ):
        raise HTTPException(status_code=404, detail="Security key not found")

    update_data = key_update.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(key, field, value)
    
    await session.commit()
    await session.refresh(key)
    return key


@router.delete("/security-keys/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_security_key(
    key_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    if current_user.user_type != UserType.SUPERADMIN:
        raise HTTPException(status_code=403, detail="Only superadmin can delete security keys")
    
    result = await session.execute(select(SecurityKey).where(SecurityKey.id == key_id))
    key = result.scalar_one_or_none()
    if not key:
        raise HTTPException(status_code=404, detail="Security key not found")
    
    await session.delete(key)
    await session.commit()
