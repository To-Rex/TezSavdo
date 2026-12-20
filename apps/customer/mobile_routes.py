"""Mijoz mobil ilovasi API (global — kompaniya tanlashsiz).

Auth telefon+OTP, profil, kompaniya ro'yxati, buyurtmalar va kuryer uchun
yetkazib berish. Barcha yozuvlar markaziy bazada; `users` jadvaliga tegmaydi."""
from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, File, Header, HTTPException, Query, Request, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.user.jwt_handler import verify_access_token
from apps.branch.models import Branch
from apps.company import logo as company_logo
from apps.product import images as product_images
from apps.product import gallery as product_gallery
from apps.cashback.models import CustomerBonusTransaction
from apps.cashback.service import active_rules as cashback_active_rules
from apps.product import brand_images, category_images
from apps.product.models import Brand, Category, Product
from apps.banner import images as banner_images
from apps.banner.models import Banner
from config import tenancy
from config.database import get_control_session
from config.security import JWT_SECRET_KEY
from itsdangerous import URLSafeTimedSerializer

from .control_models import (
    CustomerAccount,
    CustomerAddress,
    CustomerCompanyLink,
    CustomerFavorite,
    CustomerOrder,
    CustomerOrderItem,
    CustomerSupplier,
)
from .models import Customer as TenantCustomer
from . import catalog_service, mobile_service, picking_service, profile_photo, promo_pricing, recommendations as reco
from apps.user import avatar as user_avatar
from .mobile_service import account_by_token
from .paging import cut_page, page_limit

router = APIRouter(prefix="/mobile", tags=["Customer Mobile"])


# ---------- schemalar ----------

class PhoneRequest(BaseModel):
    phone: str = Field(min_length=7, max_length=20)


class VerifyRequest(BaseModel):
    phone: str = Field(min_length=7, max_length=20)
    code: str = Field(min_length=4, max_length=10)


class ProfileUpdate(BaseModel):
    name: Optional[str] = Field(None, max_length=255)
    # Jinsi (MALE | FEMALE, bo'sh — tozalanadi) va yosh: `birth_date` (YYYY-MM-DD) yoki `age` (yil) — sana ustun
    gender: Optional[str] = Field(None, max_length=20)
    birth_date: Optional[str] = Field(None, max_length=20)
    age: Optional[int] = Field(None, ge=0, le=150)


def _account_payload(account) -> dict:
    """`account` bloki — verify va /me bir xil."""
    return {
        "id": account.id,
        "phone": account.phone,
        "name": account.name,
        "role": account.role,
        "kind": account.kind,
        "gender": account.gender,
        "birth_date": account.birth_date.isoformat() if account.birth_date else None,
        "age": account.age,
        # Profil surati (WEBP, token bilan `GET /mobile/me/avatar`); yo'q — null (ilova bosh harfni ko'rsatadi)
        "avatar_url": user_avatar.customer_mobile_url(getattr(account, "avatar_updated_at", None)),
    }


class OrderItemCreate(BaseModel):
    product_external_id: str = Field(min_length=1, max_length=100)
    quantity: Decimal = Field(gt=0)
    # Nomi/narxi ishonilmaydi — server katalogdan oladi (katalog_service).


class OrderCreate(BaseModel):
    tenant_id: int
    customer_id: Optional[int] = None
    branch_id: Optional[int] = None
    items: list[OrderItemCreate] = Field(min_length=1)
    note: Optional[str] = Field(None, max_length=500)
    address: Optional[str] = Field(None, max_length=500)
    lat: Optional[float] = None
    lng: Optional[float] = None


class EmployeeAdd(BaseModel):
    phone: str = Field(min_length=7, max_length=20)
    name: str = Field(min_length=1, max_length=255)
    role: str = Field(pattern="^(HEAD|MANAGER|STAFF)$")


class SupplierCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    phone: Optional[str] = Field(None, max_length=30)
    inn: Optional[str] = Field(None, max_length=50)
    note: Optional[str] = Field(None, max_length=500)


class AdminAccountUpdate(BaseModel):
    role: Optional[str] = Field(None, pattern="^(CUSTOMER|COURIER|SUPPLIER)$")
    kind: Optional[str] = Field(None, pattern="^(INDIVIDUAL|CORPORATE)$")
    status: Optional[str] = Field(None, pattern="^(ACTIVE|BLOCKED)$")


class DeliveryAssign(BaseModel):
    courier_account_id: int


class DeliveryStatusUpdate(BaseModel):
    status: str = Field(pattern="^(ACCEPTED|READY|COURIER|DELIVERED|CANCELLED)$")


class DeliveryLocationUpdate(BaseModel):
    lat: float
    lng: float


class FavoriteToggle(BaseModel):
    tenant_id: int
    product_external_id: str = Field(min_length=1, max_length=100)


class AddressCreate(BaseModel):
    label: Optional[str] = Field(None, max_length=100)
    address: str = Field(min_length=1, max_length=500)


# ---------- auth ----------

@router.post("/auth/request-code", tags=["Customer Auth"])
async def request_code(data: PhoneRequest, session: AsyncSession = Depends(get_control_session)):
    return await mobile_service.request_code(session, data.phone)


@router.post("/auth/verify", tags=["Customer Auth"])
async def verify(data: VerifyRequest, session: AsyncSession = Depends(get_control_session)):
    account = await mobile_service.verify_code(session, data.phone, data.code)
    return {
        **mobile_service.account_tokens(account),
        "account": _account_payload(account),
        "companies": await mobile_service.links_for(session, account.id),
    }


class RefreshRequest(BaseModel):
    refresh_token: Optional[str] = Field(default=None, max_length=2048)


@router.post("/auth/refresh", tags=["Customer Auth"])
async def refresh(
    data: Optional[RefreshRequest] = None,
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    session: AsyncSession = Depends(get_control_session),
):
    """Token juftligini yangilash: body `{"refresh_token": "..."}` (asosiy yo'l)
    yoki `Authorization: Bearer <refresh yoki amaldagi access>` (eski ilovalar)."""
    account = await mobile_service.account_by_refresh(
        session, data.refresh_token if data else None, authorization
    )
    return mobile_service.account_tokens(account)


# ---------- profil va kompaniyalar ----------

@router.get("/me", tags=["Customer Profile"])
async def me(request: Request, authorization: Optional[str] = Header(default=None, alias="Authorization"), session: AsyncSession = Depends(get_control_session)):
    """Hisob va bog'langan kompaniyalar (`companies[].logo_url` — kompaniya logotipi, bo'lmasa null)."""
    account = await account_by_token(session, authorization)
    return {
        "account": _account_payload(account),
        "companies": await mobile_service.links_for(session, account.id, company_logo.public_base(request)),
    }


@router.get("/me/deletion-check", tags=["Customer Profile"])
async def deletion_check(
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    session: AsyncSession = Depends(get_control_session),
):
    """Hisobni o'chirish mumkinmi. `can_delete` false bo'lsa `blockers[]`: DEBT (qarz), CREDIT (kompaniya qarzdor —
    avval oling), BONUS (kashbek ishlatilmagan), OPEN_ORDER (yakunlanmagan buyurtma), UNAVAILABLE (tekshirib bo'lmadi).
    Hamma kompaniyada hammasi 0 bo'lgandagina o'chirish mumkin."""
    account = await account_by_token(session, authorization)
    return await mobile_service.deletion_check(session, account)


class DeleteMe(BaseModel):
    confirm: bool = Field(False, description="`true` — foydalanuvchi o'chirishni tasdiqladi")


@router.delete("/me", tags=["Customer Profile"])
async def delete_me(
    data: DeleteMe,
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    session: AsyncSession = Depends(get_control_session),
):
    """Hisobni o'chirish. Qarz, haq, kashbek bonusi yoki yakunlanmagan buyurtma bo'lsa — 409 `{"detail": {"code":
    "ACCOUNT_HAS_OBLIGATIONS", "blockers": [...]}}`. Muvaffaqiyatda hisob DELETED: tokenlar yaroqsiz, telefon bo'shaydi
    (qayta ro'yxatdan o'tish mumkin), kompaniyalardagi mijoz tarixi saqlanadi."""
    account = await account_by_token(session, authorization)
    if not data.confirm:
        raise HTTPException(status_code=400, detail="O'chirishni tasdiqlang: {\"confirm\": true}")
    check = await mobile_service.deletion_check(session, account)
    if not check["can_delete"]:
        raise HTTPException(status_code=409, detail={"code": "ACCOUNT_HAS_OBLIGATIONS",
                                                     "message": "Hisobni o'chirish uchun hamma kompaniyada qarz, haq va bonus 0 bo'lishi, buyurtmalar yakunlangan bo'lishi kerak",
                                                     "blockers": check["blockers"]})
    await mobile_service.delete_account(session, account)
    await session.commit()
    return {"ok": True, "status": "DELETED", "deleted_at": account.deleted_at.isoformat()}


@router.patch("/me", tags=["Customer Profile"])
async def update_me(
    data: ProfileUpdate,
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    session: AsyncSession = Depends(get_control_session),
):
    """Profil: `name`, `gender` (MALE | FEMALE; bo'sh — tozalanadi), `birth_date` (YYYY-MM-DD) yoki `age` (yil) —
    hammasi global: bog'langan har kompaniyaning mijoz qatoriga ham tarqaladi (kassa/admin panel ko'radi)."""
    from apps.customer.demographics import normalize_gender, resolve_birth_date

    account = await account_by_token(session, authorization)
    fields = data.model_fields_set
    if data.name is not None:
        # Ism global — hamma kompaniyadagi mijoz qatorlariga ham tarqaladi
        await mobile_service.set_account_name(session, account, data.name)
    try:
        gender = normalize_gender(data.gender) if "gender" in fields else ...
        birth = (resolve_birth_date(data.birth_date, data.age) if ("birth_date" in fields or "age" in fields) else ...)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await mobile_service.set_account_demographics(session, account, gender=gender, birth_date=birth)
    await session.commit()
    return {"ok": True, "account": _account_payload(account)}


# ---------- profil surati ----------

@router.get("/me/avatar", tags=["Customer Profile"])
async def my_avatar(
    request: Request,
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    session: AsyncSession = Depends(get_control_session),
):
    """Mening profil suratim — 320×320 WEBP (token talab qiladi, ETag/304). Surat yo'q — 404."""
    account = await account_by_token(session, authorization)
    return await profile_photo.image(request, account)


@router.post("/me/avatar", tags=["Customer Profile"])
async def upload_my_avatar(
    photo: Optional[UploadFile] = File(None),
    file: Optional[UploadFile] = File(None),
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    session: AsyncSession = Depends(get_control_session),
):
    """Profil suratini yuklash / almashtirish (multipart: `photo` yoki `file`; PNG, JPEG, WEBP, GIF; 5 MB gacha).
    Rasm 320×320 WEBP bo'lib saqlanadi; javobda yangilangan `account` (yangi `avatar_url` bilan)."""
    account = await account_by_token(session, authorization)
    upload = photo or file
    if upload is None or not getattr(upload, "filename", None):
        raise HTTPException(status_code=400, detail="Rasm faylini tanlang")
    try:
        data = await upload.read(user_avatar.MAX_BYTES + 1)
        if len(data) > user_avatar.MAX_BYTES:
            raise HTTPException(
                status_code=400,
                detail=f"Profil surati juda katta — chegara {user_avatar.MAX_BYTES // (1024 * 1024)} MB.",
            )
        await profile_photo.store(account, data)
        await session.commit()
    finally:
        for item in (photo, file):
            if item is not None:
                try:
                    await item.close()
                except Exception:  # noqa: BLE001
                    pass
    return {"ok": True, "account": _account_payload(account)}


@router.delete("/me/avatar", tags=["Customer Profile"])
async def delete_my_avatar(
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    session: AsyncSession = Depends(get_control_session),
):
    """Profil suratini olib tashlash — ilova yana bosh harfni ko'rsatadi."""
    account = await account_by_token(session, authorization)
    await profile_photo.remove(account)
    await session.commit()
    return {"ok": True, "account": _account_payload(account)}


# ---------- kassa uchun QR (mijozni skanerlab biriktirish) ----------

QR_TTL_SECONDS = 60
_qr_signer = URLSafeTimedSerializer(JWT_SECRET_KEY, salt="customer-qr")


@router.get("/qr", tags=["Customer Profile"])
async def my_qr(
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    session: AsyncSession = Depends(get_control_session),
):
    """Kassa skanerlashi uchun mijozning QR payload'i — imzolangan va
    60 soniya muddatli (eski skrinshot bilan qayta ishlatib bo'lmaydi)."""
    account = await account_by_token(session, authorization)
    payload = _qr_signer.dumps({"a": account.id})
    return {"qr_payload": payload, "expires_in": QR_TTL_SECONDS}


@router.get("/companies", tags=["Customer Companies"])
async def companies(request: Request, authorization: Optional[str] = Header(default=None, alias="Authorization"), session: AsyncSession = Depends(get_control_session)):
    """Bog'langan kompaniyalar: nomi, faoliyat turi, `logo_url` (kompaniya logotipi — public manzil,
    bo'lmasa null), mijoz qatori, rol, oxirgi tanlangan do'kon."""
    account = await account_by_token(session, authorization)
    return {"companies": await mobile_service.links_for(session, account.id, company_logo.public_base(request))}


@router.get("/companies/{tenant_id}/logo", tags=["Customer Companies"])
async def company_logo_image(
    tenant_id: int,
    request: Request,
    session: AsyncSession = Depends(get_control_session),
):
    """Kompaniya logotipi (rasm) — **public**, token shart emas (brend ochiq). Manzil `companies[].logo_url`
    da keladi (`?v=` versiya bilan — rasm almashsa manzil o'zgaradi). Javob: rasm (PNG/JPEG/WEBP/GIF),
    `Cache-Control: public, max-age=86400`, `ETag`; `If-None-Match` mos kelsa 304. Logotip yo'q — 404."""
    row = await company_logo.get_logo(session, tenant_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Kompaniya logotipi yo'q")
    etag = f'"{row.sha256}"'
    headers = {"Cache-Control": "public, max-age=86400", "ETag": etag, "X-Content-Type-Options": "nosniff"}
    if (request.headers.get("if-none-match") or "").strip() == etag:
        return Response(status_code=304, headers=headers)
    return Response(content=row.content, media_type=row.mime, headers=headers)


@router.get("/companies/{tenant_id}/branches", tags=["Customer Companies"])
async def company_branches(
    tenant_id: int,
    request: Request,
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    session: AsyncSession = Depends(get_control_session),
):
    """Kompaniyaning faol filiallari (do'konlari): id, nomi, 1C kodi, joylashuv (`latitude`/`longitude`,
    admin panelda xaritadan belgilangan; yo'q bo'lsa null — ilova eng yaqin do'konni / xaritani ko'rsatadi).
    Ilova shu ro'yxatdan do'kon tanlaydi va `branch_id`ni katalog/buyurtmaga yuboradi.
    `default_branch_id` — birinchi faol filial (tanlov saqlanmagan bo'lsa ishlatiladi)."""
    account = await account_by_token(session, authorization)
    link = (await session.execute(
        select(CustomerCompanyLink).where(
            CustomerCompanyLink.account_id == account.id,
            CustomerCompanyLink.tenant_id == tenant_id,
            CustomerCompanyLink.status == "ACTIVE",
        )
    )).scalar_one_or_none()
    if link is None:
        raise HTTPException(status_code=404, detail="Kompaniya topilmadi yoki bog'lanmagan")
    tenant = await session.get(tenancy.Tenant, tenant_id)
    if tenant is None or tenant.status != "active":
        raise HTTPException(status_code=400, detail="Kompaniya topilmadi yoki faol emas")
    async with tenancy.tenant_session(tenant_id) as ts:
        rows = (await ts.execute(
            select(Branch.id, Branch.name, Branch.external_id, Branch.latitude, Branch.longitude)
            .where(Branch.deleted_at.is_(None), Branch.is_blocked == False)  # noqa: E712
            .order_by(Branch.id)
        )).all()
    valid_ids = {r[0] for r in rows}
    last_branch_id = link.last_branch_id if link.last_branch_id in valid_ids else None
    return {
        "tenant_id": tenant_id,
        "company_name": tenant.name,
        "logo_url": company_logo.logo_url_for_tenant(tenant, company_logo.public_base(request)),
        "last_branch_id": last_branch_id,
        "default_branch_id": last_branch_id or (rows[0][0] if rows else None),
        "branches": [
            {"id": bid, "name": name, "external_id": ext,
             "latitude": float(lat) if lat is not None else None,
             "longitude": float(lng) if lng is not None else None}
            for bid, name, ext, lat, lng in rows
        ],
    }


async def _order_branch_names(orders) -> dict[tuple[int, int], str]:
    """(tenant_id, branch_id) → filial nomi — buyurtma ro'yxati/detalida ko'rsatish uchun."""
    out: dict[tuple[int, int], str] = {}
    by_tid: dict[int, set[int]] = {}
    for o in orders:
        if getattr(o, "branch_id", None):
            by_tid.setdefault(o.tenant_id, set()).add(o.branch_id)
    for tid, ids in by_tid.items():
        try:
            async with tenancy.tenant_session(tid) as ts:
                for bid, name in (await ts.execute(
                        select(Branch.id, Branch.name).where(Branch.id.in_(ids)))).all():
                    out[(tid, bid)] = name
        except Exception:  # noqa: BLE001 — nom ko'rsatilmasa javob yiqilmasin
            continue
    return out


async def _company_role(session: AsyncSession, account_id: int, tenant_id: int) -> Optional[str]:
    """Hisobning shu kompaniyadagi xodim roli (oddiy mijozda None)."""
    link = (await session.execute(
        select(CustomerCompanyLink).where(
            CustomerCompanyLink.account_id == account_id,
            CustomerCompanyLink.tenant_id == tenant_id,
            CustomerCompanyLink.status == "ACTIVE",
        )
    )).scalar_one_or_none()
    return link.role if link else None


@router.get("/companies/{tenant_id}/employees", tags=["Customer Companies"])
async def list_employees(
    tenant_id: int,
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    session: AsyncSession = Depends(get_control_session),
):
    account = await account_by_token(session, authorization)
    if await _company_role(session, account.id, tenant_id) not in ("HEAD", "MANAGER"):
        raise HTTPException(status_code=403, detail="Faqat rahbar/menejer uchun")
    links = (await session.execute(
        select(CustomerCompanyLink).where(
            CustomerCompanyLink.tenant_id == tenant_id,
            CustomerCompanyLink.role.isnot(None),
        )
    )).scalars().all()
    return {
        "employees": [
            {
                "account_id": link.account_id,
                "customer_id": link.customer_id,
                "name": link.customer_name,
                "role": link.role,
                "status": link.status,
            }
            for link in links
        ]
    }


@router.post("/companies/{tenant_id}/employees", tags=["Customer Companies"])
async def add_employee(
    tenant_id: int,
    data: EmployeeAdd,
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    session: AsyncSession = Depends(get_control_session),
):
    account = await account_by_token(session, authorization)
    link = (await session.execute(
        select(CustomerCompanyLink).where(
            CustomerCompanyLink.account_id == account.id,
            CustomerCompanyLink.tenant_id == tenant_id,
            CustomerCompanyLink.status == "ACTIVE",
        )
    )).scalar_one_or_none()
    if link is None or link.role not in ("HEAD", "MANAGER"):
        raise HTTPException(status_code=403, detail="Faqat rahbar/menejer uchun")
    tenant = await session.get(tenancy.Tenant, tenant_id)
    if tenant is None or tenant.status != "active":
        raise HTTPException(status_code=400, detail="Kompaniya topilmadi yoki faol emas")
    result = await mobile_service.add_employee(
        data.phone, data.name, data.role, tenant_id,
        parent_customer_id=link.parent_customer_id or link.customer_id)
    return {"ok": True, "customer_id": result["customer_id"], "phone": result["phone"]}


@router.delete("/companies/{tenant_id}/employees/{account_id}", tags=["Customer Companies"])
async def remove_employee(
    tenant_id: int,
    account_id: int,
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    session: AsyncSession = Depends(get_control_session),
):
    account = await account_by_token(session, authorization)
    if await _company_role(session, account.id, tenant_id) not in ("HEAD", "MANAGER"):
        raise HTTPException(status_code=403, detail="Faqat rahbar/menejer uchun")
    link = (await session.execute(
        select(CustomerCompanyLink).where(
            CustomerCompanyLink.tenant_id == tenant_id,
            CustomerCompanyLink.account_id == account_id,
            CustomerCompanyLink.role.isnot(None),
        )
    )).scalar_one_or_none()
    if link is None:
        raise HTTPException(status_code=404, detail="Xodim topilmadi")
    link.status = "REMOVED"
    await session.commit()
    return {"ok": True}


@router.get("/companies/{tenant_id}/suppliers", tags=["Customer Companies"])
async def list_suppliers(
    tenant_id: int,
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    session: AsyncSession = Depends(get_control_session),
):
    account = await account_by_token(session, authorization)
    if await _company_role(session, account.id, tenant_id) not in ("HEAD", "MANAGER"):
        raise HTTPException(status_code=403, detail="Faqat rahbar/menejer uchun")
    suppliers = (await session.execute(
        select(CustomerSupplier).where(
            CustomerSupplier.account_id == account.id,
            CustomerSupplier.tenant_id == tenant_id,
            CustomerSupplier.status == "ACTIVE",
        ).order_by(CustomerSupplier.id)
    )).scalars().all()
    return {
        "suppliers": [
            {
                "id": supplier.id,
                "name": supplier.name,
                "phone": supplier.phone,
                "inn": supplier.inn,
                "note": supplier.note,
            }
            for supplier in suppliers
        ]
    }


@router.post("/companies/{tenant_id}/suppliers", tags=["Customer Companies"])
async def add_supplier(
    tenant_id: int,
    data: SupplierCreate,
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    session: AsyncSession = Depends(get_control_session),
):
    account = await account_by_token(session, authorization)
    if await _company_role(session, account.id, tenant_id) not in ("HEAD", "MANAGER"):
        raise HTTPException(status_code=403, detail="Faqat rahbar/menejer uchun")
    supplier = CustomerSupplier(
        account_id=account.id,
        tenant_id=tenant_id,
        name=data.name.strip(),
        phone=mobile_service.normalize_phone(data.phone) if data.phone else None,
        inn=(data.inn or "").strip() or None,
        note=(data.note or "").strip() or None,
    )
    session.add(supplier)
    await session.commit()
    await session.refresh(supplier)
    return {"id": supplier.id, "name": supplier.name}


@router.delete("/companies/{tenant_id}/suppliers/{supplier_id}", tags=["Customer Companies"])
async def remove_supplier(
    tenant_id: int,
    supplier_id: int,
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    session: AsyncSession = Depends(get_control_session),
):
    account = await account_by_token(session, authorization)
    if await _company_role(session, account.id, tenant_id) not in ("HEAD", "MANAGER"):
        raise HTTPException(status_code=403, detail="Faqat rahbar/menejer uchun")
    supplier = await session.get(CustomerSupplier, supplier_id)
    if supplier is None or supplier.account_id != account.id or supplier.tenant_id != tenant_id:
        raise HTTPException(status_code=404, detail="Yetkazib beruvchi topilmadi")
    supplier.status = "REMOVED"
    await session.commit()
    return {"ok": True}


# ---------- katalog, sevimlilar, manzillar, balans ----------

def color_meta(p, pictures: list[dict]) -> list[dict]:
    """Rasm ↔ rang bog'lanishi (`products.image_colors`): har rasmga `colors`, qaytadi — rang variantlari
    (faqat rasmi bor ranglar), tovar ranglari tartibida. Kalit — rasm id (`0` — asosiy rasm).
    `catalog_item` ham, sevimlilar (`list_favorites`) ham shu yerdan oladi — shakl bir xil qolsin."""
    image_colors: dict[str, list[str]] = {}
    for key, names in (getattr(p, "image_colors", None) or {}).items():
        clean = [str(n).strip() for n in (names or []) if str(n).strip()]
        if clean:
            image_colors[str(key)] = clean
    for pic in pictures:
        pic["colors"] = list(image_colors.get(str(pic.get("id", 0)), []))
    variants: list[dict] = []
    seen: set[str] = set()
    for pic in pictures:
        for name in pic.get("colors") or []:
            if name in seen:
                continue
            seen.add(name)
            variants.append({"name": name, "image_id": pic.get("id", 0),
                             "image_url": pic.get("image_url"),
                             "image_large_url": pic.get("image_large_url"),
                             "thumb_url": pic.get("thumb_url")})
    colors = [str(c).strip() for c in (getattr(p, "colors", None) or []) if str(c).strip()]
    if not colors and getattr(p, "color", None):
        colors = [str(p.color).strip()]
    swatches = dict(getattr(p, "color_swatches", None) or {})
    if getattr(p, "color", None) and getattr(p, "color_code", None):
        swatches.setdefault(str(p.color).strip(), str(p.color_code).strip())
    if variants:
        from apps.product import specs as product_specs

        hexes = product_specs.color_hex([v["name"] for v in variants], swatches)
        order = {str(name).strip().lower(): i for i, name in enumerate(colors)}
        variants.sort(key=lambda v: order.get(str(v["name"]).strip().lower(), 10 ** 6))
        for v in variants:
            v["hex"] = hexes.get(v["name"]) or ""
    return variants


def _model_public(p, model: dict, pictures: list[dict]) -> dict:
    """Bitta modelning mini ilova uchun ko'rinishi: suratlar (model `image_ids` va `color_images` bo'yicha),
    rang variantlari, model tavsiflari va tovar tavsiflarining ustidan yozilgan ko'rinishga tayyor qatorlar."""
    from apps.product import models_data as product_models
    from apps.product import specs as product_specs

    colors = list(model.get("colors") or [])
    canon_by_low = {str(c).strip().lower(): str(c).strip() for c in colors if str(c).strip()}
    pic_by_id = {pic.get("id"): pic for pic in pictures if pic.get("id") is not None}

    raw_cimgs = model.get("color_images") or {}
    color_images: dict[str, list[int]] = {}
    cimg_by_low: dict[str, list[int]] = {}
    cimg_all_ids: list[int] = []
    if isinstance(raw_cimgs, dict):
        for raw_cname, raw_ids in raw_cimgs.items():
            cname = str(raw_cname or "").strip()
            if not cname:
                continue
            low = cname.lower()
            canon = canon_by_low.get(low, cname)
            if low not in canon_by_low:
                colors.append(canon)
                canon_by_low[low] = canon
            valid_list: list[int] = []
            for raw_id in (raw_ids or []):
                try:
                    iid = int(raw_id)
                except (TypeError, ValueError):
                    continue
                if iid in pic_by_id and iid not in valid_list:
                    valid_list.append(iid)
                    if iid not in cimg_all_ids:
                        cimg_all_ids.append(iid)
            if valid_list:
                color_images[canon] = valid_list
                cimg_by_low[low] = valid_list

    wanted = set(canon_by_low.keys())
    raw_ids = list(model.get("image_ids") or [])
    ids = set(raw_ids) | set(cimg_all_ids)
    if ids:
        selected = [pic for pic in pictures if pic.get("id") in ids]
        # Agar umumiy `image_ids` berilmay faqat ba'zi ranglarga `color_images` biriktirilgan bo'lsa,
        # qolgan ranglarning umumiy galereyadagi rasmlari ham ko'rinsin
        unbound_wanted = wanted - set(cimg_by_low.keys())
        if not raw_ids and unbound_wanted:
            seen_ids = {pic.get("id") for pic in selected}
            for pic in pictures:
                if pic.get("id") in seen_ids:
                    continue
                pcols = [str(c).strip().lower() for c in (pic.get("colors") or []) if str(c).strip()]
                if any(c in unbound_wanted for c in pcols):
                    selected.append(pic)
                    seen_ids.add(pic.get("id"))
    elif wanted:
        selected = [pic for pic in pictures
                    if not (pic.get("colors") or [])
                    or any(str(c).strip().lower() in wanted for c in (pic.get("colors") or []))]
    else:
        selected = list(pictures)
    if not selected:
        selected = list(pictures)

    model_pics: list[dict] = []
    for pic in selected:
        row = dict(pic)
        pid = pic.get("id")
        if cimg_by_low:
            pic_colors: list[str] = []
            global_lows = {str(c).strip().lower() for c in (pic.get("colors") or []) if str(c).strip()}
            for c in colors:
                clow = str(c).strip().lower()
                if not clow:
                    continue
                if clow in cimg_by_low:
                    if pid in cimg_by_low[clow] and c not in pic_colors:
                        pic_colors.append(c)
                elif clow in global_lows and c not in pic_colors:
                    pic_colors.append(c)
            row["colors"] = pic_colors
        elif wanted:
            row["colors"] = [c for c in (pic.get("colors") or []) if str(c).strip().lower() in wanted]
        model_pics.append(row)

    variants: list[dict] = []
    seen: set[str] = set()
    # Avval modelning o'zida rangga aniq biriktirilgan rasmlar tartibida (birinchi rasm — chip eskizi)
    for c in colors:
        clow = str(c).strip().lower()
        if clow in cimg_by_low and c not in seen:
            first_pic = pic_by_id.get(cimg_by_low[clow][0])
            if first_pic:
                seen.add(c)
                variants.append({"name": c, "image_id": first_pic.get("id", 0),
                                 "image_url": first_pic.get("image_url"),
                                 "image_large_url": first_pic.get("image_large_url"),
                                 "thumb_url": first_pic.get("thumb_url")})
    for pic in model_pics:
        for name in pic.get("colors") or []:
            if name in seen:
                continue
            seen.add(name)
            variants.append({"name": name, "image_id": pic.get("id", 0),
                             "image_url": pic.get("image_url"),
                             "image_large_url": pic.get("image_large_url"),
                             "thumb_url": pic.get("thumb_url")})
    if variants:
        hexes = product_specs.color_hex([v["name"] for v in variants],
                                        getattr(p, "color_swatches", None) or {})
        order = {name: i for i, name in enumerate(colors)}
        variants.sort(key=lambda v: order.get(v["name"], 10 ** 6))
        for v in variants:
            v["hex"] = hexes.get(v["name"]) or ""
    first = model_pics[0] if model_pics else None
    proxy = product_models.model_specs(p, model)
    rows = product_specs.for_display(proxy)
    return {
        "code": model.get("code") or "",
        "name": model.get("name") or "",
        "barcode": model.get("barcode") or None,
        "stock": model.get("stock"),
        "colors": colors,
        "image_ids": list(model.get("image_ids") or []),
        "color_images": color_images,
        "image_url": first.get("image_url") if first else None,
        "image_large_url": first.get("image_large_url") if first else None,
        "thumb_url": first.get("thumb_url") if first else None,
        "images": model_pics,
        "color_variants": variants,
        "description": product_models.clean_text(model.get("description")),
        "description_html": product_models.sanitize_html(model.get("description_html")),
        "highlights": product_specs.highlights(proxy),
        "specs": rows,
    }


def catalog_item(tenant_id: int, p, offer: "promo_pricing.Offer", promo_labels: list[str], cat_names: dict, base: str,
                 gallery=(), *, brand_names: dict | None = None, brand_image_urls: dict | None = None,
                 detailed: bool = False) -> dict:
    """Katalog tovari — katalog, tavsiyalar, qayta buyurtma va tovar sahifasi uchun bir xil shakl.
    Yangi maydonlar ixtiyoriy (eski ilova o'qimaydi).

    `gallery` — tovarning qo'shimcha rasmlari (`product_gallery.for_products`): javobdagi `images` — hamma rasmlar.
    `brand_names` — brend id → nomi (chaqiruvchi bir so'rovda oladi). `highlights` — kartadagi 2–3 qisqa fakt
    (kafolat, o'lcham, davlat…) — `apps/product/specs.highlights`. `detailed=True` — tovar sahifasi uchun to'liq
    `specs` (guruhlangan, ko'rsatishga tayyor qatorlar) ham qo'shiladi — katalog ro'yxatini og'irlashtirmaslik uchun
    faqat bitta tovar so'ralganda."""
    from apps.product import specs as product_specs
    from apps.product import models_data as product_models

    large, thumb = product_images.image_urls(tenant_id, p.id, p.image_updated_at, base)
    labels = promo_pricing.clean_labels(list(getattr(p, "labels", None) or []) + list(promo_labels))
    pictures = product_gallery.public_items(tenant_id, p.id, p.image_updated_at, gallery or (), base)
    color_variants = color_meta(p, pictures)
    # Asosiy rasm yo'q, lekin galereyada bor (kamdan-kam holat) — karta bo'sh qolmasin: birinchi rasm
    first = pictures[0] if pictures and not p.image_updated_at else None

    item = {
        "external_id": p.external_id,
        "name": p.name,
        "unit": p.unit or "dona",
        "is_weighted": p.is_weighted,
        "category_id": p.category_id,
        "category_name": cat_names.get(p.category_id),
        "price": float(offer.price),                                   # sotiladigan (aksiya bo'lsa — chegirmali) narx
        "old_price": float(offer.old_price) if offer.discounted else None,
        "labels": labels,
        # Tovar rasmi (public, `?v=` versiya); yo'q — null. `image_url` — karta (400×400, kesilmagan)
        "image_url": first["image_url"] if first else product_images.card_url(tenant_id, p.id, p.image_updated_at, base),
        "image_large_url": first["image_large_url"] if first else large,
        "thumb_url": first["thumb_url"] if first else thumb,
        # Hamma rasmlar tartibda (birinchisi — asosiy, yuqoridagi uch manzil bilan bir xil); bitta rasmli tovarda bitta
        "images": pictures,
        # Rang variantlari (faqat rasmi bor ranglar): {name, hex, image_id, image_url, image_large_url, thumb_url}.
        # Mini App tovar sahifasida rang tanlash shundan; eski ilovalar o'qimaydi.
        "color_variants": color_variants,
        # Brend va kartadagi qisqa faktlar (kafolat / o'lcham / davlat …) — ixtiyoriy
        "brand_id": p.brand_id,
        "brand_name": (brand_names or {}).get(p.brand_id) if p.brand_id else None,
        "brand_image_url": (brand_image_urls or {}).get(p.brand_id) if p.brand_id else None,
        "highlights": product_specs.highlights(p),
        # Model bor-yo'qligi va tavsif bor-yo'qligi — mini ilova PDP'da to'liq ma'lumotni qachon so'rashini biladi.
        "has_models": bool(getattr(p, "models", None)),
        "has_description": bool(getattr(p, "description", None) or getattr(p, "description_html", None)),
    }
    if detailed:                                   # tovar sahifasi: to'liq tavsiflar (guruhlangan qatorlar)
        item["specs"] = product_specs.for_display(p)
        item["description"] = product_models.clean_text(getattr(p, "description", None))
        item["description_html"] = product_models.sanitize_html(getattr(p, "description_html", None))
        raw_models = product_models.normalize_models(getattr(p, "models", None))
        item["models"] = [_model_public(p, model, pictures) for model in raw_models]
    return item


def category_item(tenant_id: int, c, base: str, *, product_count: Optional[int] = None) -> dict:
    icon = category_images.normalize_icon(getattr(c, "icon", None))
    item = {
        "id": c.id,
        "name": c.name,
        "image_url": category_images.image_url(tenant_id, c.id, getattr(c, "image_updated_at", None), base),
        "color": category_images.normalize_color(getattr(c, "color", None)),
        "icon": icon,
        "icon_svg": category_images.icon_svg(icon),
        "parent_id": getattr(c, "parent_id", None),
    }
    if product_count is not None:
        item["product_count"] = product_count
    return item


async def _linked(session: AsyncSession, authorization: Optional[str], tenant_id: int):
    """Token + kompaniyaga faol bog'lanish + faol kompaniya — (hisob, bog'lanish, kompaniya)."""
    account = await account_by_token(session, authorization)
    link = (await session.execute(
        select(CustomerCompanyLink).where(
            CustomerCompanyLink.account_id == account.id,
            CustomerCompanyLink.tenant_id == tenant_id,
            CustomerCompanyLink.status == "ACTIVE",
        )
    )).scalar_one_or_none()
    if link is None:
        raise HTTPException(status_code=404, detail="Kompaniya topilmadi yoki bog'lanmagan")
    tenant = await session.get(tenancy.Tenant, tenant_id)
    if tenant is None or tenant.status != "active":
        raise HTTPException(status_code=400, detail="Kompaniya topilmadi yoki faol emas")
    return account, link, tenant


@router.get("/companies/{tenant_id}/catalog", tags=["Customer Catalog"])
async def company_catalog(
    tenant_id: int,
    request: Request,
    search: Optional[str] = None,
    category_id: Optional[int] = None,
    limit: int = 100,
    branch_id: Optional[int] = Query(None, description="Filial (do'kon): narx filial kaskadi bo'yicha (filial → kompaniya → umumiy). Berilmasa — oxirgi tanlangan do'kon (`last_branch_id`), u bo'lmasa birinchi faol filial; javobdagi `branch_id` qaysi filial olinganini aytadi."),
    after_id: Optional[int] = Query(None, description="Sahifalash: oldingi javobdagi `last_id` — keyingi sahifa shundan keyin (infinite scroll)"),
    discounted: Annotated[bool, Query(description="1 — faqat chegirmali tovarlar (`old_price > price`), chegirma foizi bo'yicha kamayish tartibida.")] = False,
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    session: AsyncSession = Depends(get_control_session),
):
    """Kompaniya katalogi: tovarlar (narxlari bilan), kategoriyalar, mijoz
    balansi va shu hisobning sevimli tovar kodlari. Narx server tomonda —
    mijozga ishonilmaydi. Sahifalash keyset: `limit` + `after_id`, javobda
    `has_more` va `last_id`. `branch_id` berilmasa do'kon o'zi tanlanadi
    (oxirgi tanlangan → birinchi faol filial) — faqat filial narxlari bo'lgan
    kompaniyada ham katalog bo'sh qolmaydi; filial umuman yo'q bo'lsa istalgan
    filial narxi olinadi. Javobda `branch_id` — qaysi do'kon narxi.

    Tovar: `price` — sotiladigan narx (hozir faol «tovarga chegirma» aksiyasi bo'lsa — chegirmali; buyurtma shundan),
    `old_price` — chegirmagacha narx (aksiya yo'q — null), `labels` — yorliqlar (admin + aksiya: «2+1»…),
    `image_url` — karta rasmi (400×400, kesilmagan), `image_large_url` — katta (≤1200 px), `thumb_url` — 300×300;
    `images` — tovarning hamma rasmlari tartibda (har biri shu uch manzil bilan; birinchisi — asosiy rasm).
    Kategoriya: `image_url` (plitka rasmi) va `color` (`#RRGGBB`) — bo'lmasa null. Hammasi ixtiyoriy maydonlar."""
    account = await account_by_token(session, authorization)
    link = (await session.execute(
        select(CustomerCompanyLink).where(
            CustomerCompanyLink.account_id == account.id,
            CustomerCompanyLink.tenant_id == tenant_id,
            CustomerCompanyLink.status == "ACTIVE",
        )
    )).scalar_one_or_none()
    if link is None:
        raise HTTPException(status_code=404, detail="Kompaniya topilmadi yoki bog'lanmagan")
    tenant = await session.get(tenancy.Tenant, tenant_id)
    if tenant is None or tenant.status != "active":
        raise HTTPException(status_code=400, detail="Kompaniya topilmadi yoki faol emas")
    limit = page_limit(limit, 100, 500)
    async with tenancy.tenant_session(tenant_id) as ts:
        # Do'kon tanlanmagan bo'lsa — oxirgi tanlangan (QR / buyurtma) yoki birinchi faol filial;
        # aniq berilgan `branch_id` avvalgidek ustun (yo'q/bloklangan filial — kaskad kompaniya/umumiy).
        fallback = False
        if branch_id is None:
            branch_id = await catalog_service.default_branch_id(ts, preferred=link.last_branch_id)
            fallback = branch_id is None   # filial umuman yo'q — istalgan filial narxi ham ko'rinsin
        products, offers, promo_labels, categories, has_more = await catalog_service.catalog_offers_page(
            ts, tenant_id, search=(search or "").strip() or None,
            category_id=category_id, limit=limit, branch_id=branch_id, after_id=after_id,
            fallback_any_branch=fallback, discounted=discounted,
        )
        galleries = await product_gallery.safe_for_products(ts, [p.id for p in products])
        from apps.customer_bot import shop_views
        display = await shop_views.effective(ts, tenant_id, branch_id)
        balance = (await ts.execute(
            select(TenantCustomer.balance).where(
                TenantCustomer.id == link.customer_id,
                TenantCustomer.deleted_at.is_(None),
            )
        )).scalar_one_or_none()
        brand_ids = {p.brand_id for p in products if p.brand_id}
        brand_rows = (await ts.execute(select(Brand).where(Brand.id.in_(brand_ids)))).scalars().all() if brand_ids else []
        cat_counts = dict((await ts.execute(
            select(Product.category_id, func.count()).where(
                Product.deleted_at.is_(None),
                Product.is_active == True,  # noqa: E712
                Product.is_bundle.is_(False),
                Product.category_id.is_not(None),
            ).group_by(Product.category_id)
        )).all())
    fav_exts = {f.product_external_id for f in (await session.execute(
        select(CustomerFavorite).where(
            CustomerFavorite.account_id == account.id,
            CustomerFavorite.tenant_id == tenant_id,
        )
    )).scalars().all()}
    cat_names = {c.id: c.name for c in categories}
    base = company_logo.public_base(request)
    brand_names = {b.id: b.name for b in brand_rows}
    brand_image_urls = {
        b.id: brand_images.image_url(tenant_id, b.id, getattr(b, "image_updated_at", None), base)
        for b in brand_rows if getattr(b, "image_updated_at", None)
    }

    def _product(p) -> dict:
        return catalog_item(tenant_id, p, offers[p.id], promo_labels.get(p.id, []), cat_names, base, galleries.get(p.id),
                            brand_names=brand_names, brand_image_urls=brand_image_urls)

    return {
        "tenant_id": tenant_id,
        "company_name": tenant.name,
        "logo_url": company_logo.logo_url_for_tenant(tenant, base),
        "branch_id": branch_id,   # narxlar qaysi do'kon bo'yicha (so'rovdagi yoki o'zi tanlangan)
        "balance": float(balance) if balance is not None else None,
        "categories": [category_item(tenant_id, c, base, product_count=cat_counts.get(c.id, 0)) for c in categories],
        "favorites": sorted(fav_exts),
        # Do'kon ilovasi ko'rinishi (qo'shimcha maydon): kartada / tovar sahifasida nima ko'rinadi.
        # Eski ilovalar o'qimaydi — ular uchun javob avvalgidek qoladi.
        "display": display,
        "products": [_product(p) for p in products],
        "has_more": has_more,
        "last_id": products[-1].id if products else None,
    }


@router.get("/companies/{tenant_id}/products/{product_id}/image", tags=["Customer Catalog"])
async def product_image(
    tenant_id: int,
    product_id: int,
    request: Request,
    size: str = Query("large", pattern="^(large|thumb|card)$", description="large — ≤1200 px; thumb — 300×300 kvadrat; card — 400×400 kvadrat, kesilmagan (mijoz ilovasi kartasi)."),
    session: AsyncSession = Depends(get_control_session),
):
    """Tovar rasmi (WEBP) — **public**, token shart emas. Manzil katalog/sevimlilar javobidagi
    `image_url` / `thumb_url` (`?v=` versiya — rasm almashsa manzil o'zgaradi). `Cache-Control` 1 kun,
    `ETag`; `If-None-Match` mos kelsa 304. Rasm yo'q — 404."""
    tenant = await session.get(tenancy.Tenant, tenant_id)
    if tenant is None or tenant.status != "active":
        raise HTTPException(status_code=404, detail="Kompaniya topilmadi")
    data = await product_images.fetch(tenant_id, product_id, size)
    if data is None:
        raise HTTPException(status_code=404, detail="Tovar rasmi yo'q")
    etag = product_images.etag_of(data)
    headers = {"Cache-Control": "public, max-age=86400", "ETag": etag, "X-Content-Type-Options": "nosniff"}
    if (request.headers.get("if-none-match") or "").strip() == etag:
        return Response(status_code=304, headers=headers)
    return Response(content=data, media_type="image/webp", headers=headers)


@router.get("/companies/{tenant_id}/products/{product_id}/images/{image_id}", tags=["Customer Catalog"])
async def product_gallery_image(
    tenant_id: int,
    product_id: int,
    image_id: int,
    request: Request,
    size: str = Query("large", pattern="^(large|thumb|card)$", description="large — ≤1200 px; thumb — 300×300 kvadrat; card — 400×400 kvadrat, kesilmagan."),
    session: AsyncSession = Depends(get_control_session),
):
    """Tovarning qo'shimcha (galereya) rasmi (WEBP) — **public**, token shart emas. Manzil katalog javobidagi
    `images[]` dan olinadi (`?v=` versiya). Kesh 1 kun, `ETag` / 304. Rasm yo'q yoki olib tashlangan — 404.
    Asosiy rasm avvalgi manzilda: `/companies/{tenant_id}/products/{product_id}/image`."""
    tenant = await session.get(tenancy.Tenant, tenant_id)
    if tenant is None or tenant.status != "active":
        raise HTTPException(status_code=404, detail="Kompaniya topilmadi")
    return await _public_image(request, await product_gallery.fetch(tenant_id, product_id, image_id, size), "Tovar rasmi yo'q")


@router.get("/favorites", tags=["Customer Catalog"])
async def list_favorites(
    request: Request,
    limit: int = 300,
    before_id: Optional[int] = Query(None, description="Sahifalash: oldingi javobdagi `last_id` — keyingi sahifa undan oldingilar"),
    branch_id: Optional[int] = Query(None, description="Filial (do'kon): narx shu filial kaskadi bo'yicha — o'sha kompaniyaning filiali bo'lsa; boshqa kompaniyalar uchun o'z sukut do'koni (oxirgi tanlangan → birinchi faol)."),
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    session: AsyncSession = Depends(get_control_session),
):
    """Sevimli tovarlar — nomi va narxi bilan (kompaniya katalogidan). Yangisi
    birinchi; sahifalash `limit` + `before_id`, javobda `has_more`/`last_id`
    (`last_id` — sevimli yozuvining kursori, tovar kodi emas).

    Narx har kompaniya uchun do'kon bo'yicha: so'rovdagi `branch_id` (shu
    kompaniyaniki bo'lsa) → bog'lanishdagi oxirgi tanlangan do'kon → birinchi
    faol filial → kompaniya/umumiy narx → istalgan filial narxi. Shuning uchun
    faqat filial narxlari bo'lgan kompaniyada ham ro'yxat bo'sh qolmaydi; har
    qatorda `branch_id` — narx qaysi do'kondan (kompaniya/umumiy narxda null).
    Hech qayerda narxi yo'q yoki nofaol tovar ro'yxatga kirmaydi (avvalgidek)."""
    account = await account_by_token(session, authorization)
    limit = page_limit(limit, 300, 500)
    query = (
        select(CustomerFavorite)
        .where(CustomerFavorite.account_id == account.id)
        .order_by(CustomerFavorite.id.desc())
        .limit(limit + 1)
    )
    if before_id:
        query = query.where(CustomerFavorite.id < before_id)
    rows, has_more = cut_page((await session.execute(query)).scalars().all(), limit)
    by_tenant: dict[int, list[str]] = {}
    for fav in rows:
        by_tenant.setdefault(fav.tenant_id, []).append(fav.product_external_id)
    # Har kompaniyadagi oxirgi tanlangan do'kon (QR / buyurtma) — sukut filial uchun
    last_branch: dict[int, Optional[int]] = {}
    if by_tenant:
        links = (await session.execute(
            select(CustomerCompanyLink.tenant_id, CustomerCompanyLink.last_branch_id).where(
                CustomerCompanyLink.account_id == account.id,
                CustomerCompanyLink.tenant_id.in_(by_tenant.keys()),
                CustomerCompanyLink.status == "ACTIVE",
            )
        )).all()
        last_branch = {tid: b for tid, b in links}
    out: list[dict] = []
    for tid, exts in by_tenant.items():
        tenant = await session.get(tenancy.Tenant, tid)
        try:
            async with tenancy.tenant_session(tid) as ts:
                bid = await catalog_service.default_branch_id(
                    ts, requested=branch_id, preferred=last_branch.get(tid))
                prices = await catalog_service.effective_prices_detailed(ts, tid, bid, fallback_any_branch=True)
                prows = (await ts.execute(
                    select(Product.id, Product.external_id, Product.name, Product.unit, Product.image_updated_at,
                           Product.brand_id, Product.colors, Product.color, Product.color_code,
                           Product.image_colors, Product.color_swatches,
                           Product.models.isnot(None),
                           (Product.description.isnot(None) | Product.description_html.isnot(None))).where(
                        Product.external_id.in_(exts),
                        Product.deleted_at.is_(None),
                        Product.is_active == True,  # noqa: E712
                        Product.is_bundle.is_(False),
                    )
                )).all()
                # Aksiya narxi — katalogdagi bilan bir xil (sotiladigan narx + old_price)
                fav_offers, _ = await promo_pricing.offers_for(ts, tid, bid, {r[0]: prices[r[0]] for r in prows if r[0] in prices})
                galleries = await product_gallery.safe_for_products(ts, [r[0] for r in prows])
                brand_ids = {r[5] for r in prows if r[5]}
                brands = {}
                if brand_ids:
                    brands = {b.id: b.name for b in (await ts.execute(
                        select(Brand).where(Brand.id.in_(brand_ids)))).scalars().all()}
        except Exception:  # noqa: BLE001
            continue
        base = company_logo.public_base(request)
        # Sevimlilar tartibida (yangisi birinchi) — kompaniya ichida ham
        order = {ext: i for i, ext in enumerate(exts)}
        for pid, ext, name, unit, image_at, brand_id, p_colors, p_color, p_color_code, p_image_colors, p_swatches, \
                has_models, has_description in sorted(prows, key=lambda r: order.get(r[1], 10**9)):
            if pid not in prices:
                continue
            price, price_branch = prices[pid]
            offer = fav_offers.get(pid)
            image, thumb = product_images.image_urls(tid, pid, image_at, base)
            pictures = product_gallery.public_items(tid, pid, image_at, galleries.get(pid, ()), base)
            variants = color_meta(SimpleNamespace(colors=p_colors, color=p_color, color_code=p_color_code,
                                                  image_colors=p_image_colors, color_swatches=p_swatches), pictures)
            first = pictures[0] if pictures and not image_at else None
            out.append({
                "tenant_id": tid,
                "company_name": tenant.name if tenant else f"#{tid}",
                "product_external_id": ext,
                "name": name,
                "unit": unit or "dona",
                "brand_id": brand_id,
                "brand_name": brands.get(brand_id) if brand_id else None,
                "price": float(offer.price if offer is not None else price),
                "old_price": float(offer.old_price) if offer is not None and offer.discounted else None,
                "branch_id": price_branch,
                "image_url": first["image_url"] if first else product_images.card_url(tid, pid, image_at, base),
                "image_large_url": first["image_large_url"] if first else image,
                "thumb_url": first["thumb_url"] if first else thumb,
                "images": pictures,
                "color_variants": variants,
                "has_models": bool(has_models),
                "has_description": bool(has_description),
            })
    return {"favorites": out, "has_more": has_more, "last_id": rows[-1].id if rows else None}


@router.post("/favorites/toggle", tags=["Customer Catalog"])
async def favorites_toggle(
    data: FavoriteToggle,
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    session: AsyncSession = Depends(get_control_session),
):
    account = await account_by_token(session, authorization)
    link = (await session.execute(
        select(CustomerCompanyLink).where(
            CustomerCompanyLink.account_id == account.id,
            CustomerCompanyLink.tenant_id == data.tenant_id,
            CustomerCompanyLink.status == "ACTIVE",
        )
    )).scalar_one_or_none()
    if link is None:
        raise HTTPException(status_code=404, detail="Kompaniya topilmadi yoki bog'lanmagan")
    ext = data.product_external_id.strip()
    fav = (await session.execute(
        select(CustomerFavorite).where(
            CustomerFavorite.account_id == account.id,
            CustomerFavorite.tenant_id == data.tenant_id,
            CustomerFavorite.product_external_id == ext,
        )
    )).scalar_one_or_none()
    if fav is not None:
        await session.delete(fav)
        await session.commit()
        return {"favorite": False}
    session.add(CustomerFavorite(
        account_id=account.id, tenant_id=data.tenant_id, product_external_id=ext))
    await session.commit()
    return {"favorite": True}


# ---------- kategoriya rasmi, tavsiyalar, bannerlar (mijoz ilovasi — Korzinka uslubi) ----------
async def _public_image(request: Request, data: Optional[bytes], missing: str) -> Response:
    if data is None:
        raise HTTPException(status_code=404, detail=missing)
    etag = product_images.etag_of(data)
    headers = {"Cache-Control": "public, max-age=86400", "ETag": etag, "X-Content-Type-Options": "nosniff"}
    if (request.headers.get("if-none-match") or "").strip() == etag:
        return Response(status_code=304, headers=headers)
    return Response(content=data, media_type="image/webp", headers=headers)


@router.get("/companies/{tenant_id}/categories/{category_id}/image", tags=["Customer Catalog"])
async def category_image(tenant_id: int, category_id: int, request: Request, session: AsyncSession = Depends(get_control_session)):
    """Kategoriya plitkasi rasmi (WEBP, shaffof, ~300×200) — **public**, token shart emas; manzil katalogdagi
    `categories[].image_url` (`?v=` versiya). Kesh 1 kun, ETag/304."""
    tenant = await session.get(tenancy.Tenant, tenant_id)
    if tenant is None or tenant.status != "active":
        raise HTTPException(status_code=404, detail="Kompaniya topilmadi")
    return await _public_image(request, await category_images.fetch(tenant_id, category_id), "Kategoriya rasmi yo'q")


@router.get("/companies/{tenant_id}/brands/{brand_id}/image", tags=["Customer Catalog"])
async def brand_image(tenant_id: int, brand_id: int, request: Request, session: AsyncSession = Depends(get_control_session)):
    """Brend rasmi/logotipi (WEBP, shaffof, ~300×300) — **public**, token shart emas; manzil katalogdagi
    `brand_image_url` (`?v=` versiya). Kesh 1 kun, ETag/304."""
    tenant = await session.get(tenancy.Tenant, tenant_id)
    if tenant is None or tenant.status != "active":
        raise HTTPException(status_code=404, detail="Kompaniya topilmadi")
    return await _public_image(request, await brand_images.fetch(tenant_id, brand_id), "Brend rasmi yo'q")


@router.get("/companies/{tenant_id}/recommendations", tags=["Customer Catalog"])
async def company_recommendations(
    tenant_id: int,
    request: Request,
    branch_id: Annotated[Optional[int], Query(description="Filial (do'kon); berilmasa — katalogdagi kabi sukut do'kon.")] = None,
    cart: Annotated[Optional[str], Query(description="Savatdagi tovarlar `external_id` lari, vergul bilan (`P1,P7`) — javobda qaytmaydi.")] = None,
    limit: Annotated[int, Query(ge=1, le=30)] = 12,
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    session: AsyncSession = Depends(get_control_session),
):
    """Savat ostidagi «Yana nimadir qo'shasizmi?»: birga sotib olinadiganlar (sotuv tarixidan), shu kategoriyadan,
    chegirmalilar, ommabop. Faqat shu filialda narxi bor faol tovarlar; savatdagilar chiqmaydi. Savat bo'sh —
    chegirmali va ommabop. Tovar shakli katalogdagi bilan bir xil (`price`, `old_price`, `labels`, rasmlar)."""
    _account, link, _tenant = await _linked(session, authorization, tenant_id)
    codes = [c.strip() for c in (cart or "").split(",") if c.strip()][:100]
    base = company_logo.public_base(request)
    async with tenancy.tenant_session(tenant_id) as ts:
        fallback = False
        if branch_id is None:
            branch_id = await catalog_service.default_branch_id(ts, preferred=link.last_branch_id)
            fallback = branch_id is None
        detailed = await catalog_service.effective_prices_detailed(ts, tenant_id, branch_id, fallback_any_branch=fallback)
        offers, promo_labels = await promo_pricing.offers_for(ts, tenant_id, branch_id, detailed)
        cart_ids = list((await ts.execute(select(Product.id).where(Product.external_id.in_(codes)))).scalars().all()) if codes else []
        ids = await reco.recommend(ts, tenant_id, branch_id, cart_ids, offers, limit)
        products = {p.id: p for p in (await ts.execute(select(Product).where(Product.id.in_(ids)))).scalars().all()} if ids else {}
        cats = {c.id: c.name for c in (await ts.execute(select(Category).where(
            Category.id.in_({p.category_id for p in products.values() if p.category_id})))).scalars().all()} if products else {}
        galleries = await product_gallery.safe_for_products(ts, list(products))
        from apps.customer_bot import shop_views
        display = await shop_views.effective(ts, tenant_id, branch_id)
    return {"branch_id": branch_id, "display": display,
            "products": [catalog_item(tenant_id, products[pid], offers[pid], promo_labels.get(pid, []), cats, base, galleries.get(pid))
                         for pid in ids if pid in products]}


@router.get("/companies/{tenant_id}/banners", tags=["Customer Catalog"])
async def company_banners(
    tenant_id: int,
    request: Request,
    branch_id: Annotated[Optional[int], Query(description="Filial (do'kon); berilmasa — katalogdagi kabi sukut do'kon.")] = None,
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    session: AsyncSession = Depends(get_control_session),
):
    """«Nima yangiliklar?» — hozir faol bannerlar (`starts_at ≤ hozir ≤ ends_at`, bo'sh chegara — ochiq), kompaniyaning
    hamma filiali uchun va shu filialniki, admin bergan tartibda. Rasmi yo'q banner chiqmaydi.
    `link`: {type: category|product|promotion|url, value} yoki null."""
    from datetime import datetime as _dt

    _account, link, _tenant = await _linked(session, authorization, tenant_id)
    base = company_logo.public_base(request)
    now = _dt.now()
    async with tenancy.tenant_session(tenant_id) as ts:
        if branch_id is None:
            branch_id = await catalog_service.default_branch_id(ts, preferred=link.last_branch_id)
        q = select(Banner).where(Banner.deleted_at.is_(None), Banner.is_active.is_(True), Banner.image_updated_at.is_not(None),
                                 (Banner.company_id == tenant_id) | Banner.company_id.is_(None),
                                 (Banner.starts_at.is_(None)) | (Banner.starts_at <= now),
                                 (Banner.ends_at.is_(None)) | (Banner.ends_at >= now))
        q = q.where((Banner.branch_id.is_(None)) | (Banner.branch_id == branch_id)) if branch_id is not None else q.where(Banner.branch_id.is_(None))
        rows = (await ts.execute(q.order_by(Banner.sort_order, Banner.id))).scalars().all()

    def _iso(dt):
        from apps.kitchen.v2.transport import iso
        return iso(dt) if dt else None

    return {"banners": [{
        "id": b.id, "title": b.title,
        "image_url": banner_images.image_url(tenant_id, b.id, b.image_updated_at, base),
        "link": {"type": b.link_type, "value": b.link_value} if (b.link_type and b.link_value) else None,
        "starts_at": _iso(b.starts_at), "ends_at": _iso(b.ends_at),
    } for b in rows]}


@router.get("/companies/{tenant_id}/banners/{banner_id}/image", tags=["Customer Catalog"])
async def banner_image(tenant_id: int, banner_id: int, request: Request, session: AsyncSession = Depends(get_control_session)):
    """Banner rasmi (WEBP, 3:4, ~600×800) — **public**; manzil `banners[].image_url`. Kesh 1 kun, ETag/304."""
    tenant = await session.get(tenancy.Tenant, tenant_id)
    if tenant is None or tenant.status != "active":
        raise HTTPException(status_code=404, detail="Kompaniya topilmadi")
    return await _public_image(request, await banner_images.fetch(tenant_id, banner_id), "Banner rasmi yo'q")


@router.get("/addresses", tags=["Customer Addresses"])
async def list_addresses(
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    session: AsyncSession = Depends(get_control_session),
):
    account = await account_by_token(session, authorization)
    rows = (await session.execute(
        select(CustomerAddress).where(
            CustomerAddress.account_id == account.id,
            CustomerAddress.status == "ACTIVE",
        ).order_by(CustomerAddress.id.desc())
    )).scalars().all()
    return {
        "addresses": [
            {"id": a.id, "label": a.label, "address": a.address} for a in rows
        ]
    }


@router.post("/addresses", tags=["Customer Addresses"])
async def add_address(
    data: AddressCreate,
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    session: AsyncSession = Depends(get_control_session),
):
    account = await account_by_token(session, authorization)
    address = data.address.strip()
    if not address:
        raise HTTPException(status_code=400, detail="Manzil matni majburiy")
    row = CustomerAddress(
        account_id=account.id,
        label=(data.label or "").strip() or address[:30],
        address=address,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return {"id": row.id, "label": row.label, "address": row.address}


@router.delete("/addresses/{address_id}", tags=["Customer Addresses"])
async def remove_address(
    address_id: int,
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    session: AsyncSession = Depends(get_control_session),
):
    account = await account_by_token(session, authorization)
    row = await session.get(CustomerAddress, address_id)
    if row is None or row.account_id != account.id:
        raise HTTPException(status_code=404, detail="Manzil topilmadi")
    row.status = "REMOVED"
    await session.commit()
    return {"ok": True}


@router.get("/balance", tags=["Customer Profile"])
async def balances(
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    session: AsyncSession = Depends(get_control_session),
):
    """Kompaniya kesimidagi balanslar (qarz manfiy), multivalyuta balanslar,
    kashbek bonusi (alohida) va ta'minotchi belgisi — veb-kabinet bilan bir xil manba."""
    account = await account_by_token(session, authorization)
    rows = await mobile_service.company_balances(session, account.id)
    return {"balances": [
        {
            "tenant_id": r["tenant_id"],
            "company_name": r["company_name"],
            "customer_id": r["customer_id"],
            "customer_name": r["customer_name"],
            "role": r["role"],
            "balance": float(r["balance"]) if r["balance"] is not None else None,
            "balances": {code: float(amount) for code, amount in r["balances"].items()},
            "bonus_balance": float(r["bonus_balance"]),
            "is_supplier": r["is_supplier"],
            "phone_number1": r["phone_number1"],
        }
        for r in rows
    ]}


@router.get("/cashback", tags=["Customer Profile"])
async def cashback_summary(
    tenant_id: int,
    limit: int = 50,
    before_id: Optional[int] = Query(None, description="Sahifalash: oldingi javobdagi `last_id` — keyingi sahifa undan oldingi harakatlar"),
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    session: AsyncSession = Depends(get_control_session),
):
    """Kashbek: bonus balansi (qarzdan alohida), harakatlar (yangisi birinchi,
    sahifalash `limit` + `before_id`, javobda `has_more`/`last_id`) va faol qoidalar."""
    account = await account_by_token(session, authorization)
    limit = page_limit(limit, 50, 500)
    link = (await session.execute(
        select(CustomerCompanyLink).where(
            CustomerCompanyLink.account_id == account.id,
            CustomerCompanyLink.tenant_id == tenant_id,
            CustomerCompanyLink.status == "ACTIVE",
        )
    )).scalar_one_or_none()
    if link is None:
        raise HTTPException(status_code=404, detail="Kompaniya topilmadi yoki bog'lanmagan")
    async with tenancy.tenant_session(tenant_id) as ts:
        customer = await ts.get(TenantCustomer, link.customer_id)
        if customer is None or customer.deleted_at is not None:
            raise HTTPException(status_code=404, detail="Mijoz topilmadi")
        tx_query = (
            select(CustomerBonusTransaction)
            .where(CustomerBonusTransaction.customer_id == link.customer_id)
            .order_by(CustomerBonusTransaction.id.desc()).limit(limit + 1)
        )
        if before_id:
            tx_query = tx_query.where(CustomerBonusTransaction.id < before_id)
        txs, has_more = cut_page((await ts.execute(tx_query)).scalars().all(), limit)
        sale_ids = {tx.sale_id for tx in txs if tx.sale_id is not None}
        from apps.sale.models import Sale as TenantSale
        sale_ext = dict((await ts.execute(select(TenantSale.id, TenantSale.external_id)
                                          .where(TenantSale.id.in_(sale_ids)))).all()) if sale_ids else {}
        # Faqat shu mijoz turiga tegishli qoidalar (jismoniy / korporativ) — ALL + o'z turi
        my_kind = "CORPORATE" if ((account.kind or "").upper() == "CORPORATE" or link.role or link.parent_customer_id) else "INDIVIDUAL"
        rules = await cashback_active_rules(ts, customer_kind=my_kind)
        from apps.cashback import expiry as bonus_expiry, payment as bonus_pay
        pay_conf = await bonus_pay.settings(ts, tenant_id)
        # Keshbek muddati: ishlatsa bo'ladigan qoldiq, yaqin kuyishlar, har kirimning muddati (yozuvsiz)
        bonus_now, burning, expiry_pol = await bonus_expiry.usable(ts, customer)
        lots = await bonus_expiry.lots_by_tx(ts, [tx.id for tx in txs if tx.amount is not None and tx.amount > 0])
        now = bonus_expiry.current_time()

    def tx_expiry(tx) -> dict:
        """Kirim harakati uchun: qachongacha amal qiladi, qanchasi qolgan, holati (ACTIVE / USED / EXPIRED)."""
        lot = lots.get(tx.id)
        if lot is None:
            return {"valid_until": None, "remaining": None, "state": None}
        left = float(lot.remaining or 0)
        burns = lot.expires_at if expiry_pol.active else None
        if lot.expired and float(lot.expired) > 0 and left <= 0:
            state = "EXPIRED"
        elif left <= 0:
            state = "USED"
        elif burns is not None and burns <= now:
            state, left = "EXPIRED", 0.0
        else:
            state = "ACTIVE"
        until = bonus_expiry.valid_until(burns)
        return {"valid_until": until.isoformat() if until else None, "remaining": left, "state": state}

    return {
        "tenant_id": tenant_id,
        "bonus_balance": float(bonus_now),
        # Bonus bilan to'lash: kassada mijoz QR / tanlash orqali; kompaniya sozlamasi
        "pay": {"enabled": pay_conf["enabled"], "max_percent": pay_conf["max_percent"]},
        # Keshbek muddati: qoida, eng yaqin kuyish (`next`) va sana bo'yicha ro'yxat (`upcoming`)
        "expiry": {
            **expiry_pol.as_dict(),
            "next": (bonus_expiry.upcoming_json(burning[:1]) or [None])[0],
            "upcoming": bonus_expiry.upcoming_json(burning),
        },
        "has_more": has_more,
        "last_id": txs[-1].id if txs else None,
        "transactions": [
            {
                "id": tx.id,
                "kind": tx.kind,
                "amount": float(tx.amount),
                "note": tx.note,
                "sale_id": tx.sale_id,
                "sale_external_id": sale_ext.get(tx.sale_id) if tx.sale_id is not None else None,
                "created_at": tx.created_at.isoformat() if tx.created_at else None,
                **tx_expiry(tx),
            }
            for tx in txs
        ],
        "rules": [
            {
                "id": rule.id,
                "name": rule.name,
                "scope": rule.scope,
                "percent": float(rule.percent) if rule.percent is not None else None,
                "fixed_amount": float(rule.fixed_amount) if rule.fixed_amount is not None else None,
                "min_qty": float(rule.min_qty) if rule.min_qty is not None else None,
                "min_amount": float(rule.min_amount) if rule.min_amount is not None else None,
                "starts_at": rule.starts_at.isoformat() if rule.starts_at else None,
                "ends_at": rule.ends_at.isoformat() if rule.ends_at else None,
                "branch_id": rule.branch_id,
                "customer_kind": (rule.customer_kind or "ALL").upper(),
            }
            for rule in rules
        ],
        "customer_kind": my_kind,
    }


# ---------- buyurtmalar ----------

@router.post("/orders", tags=["Customer Orders"])
async def create_order(
    data: OrderCreate,
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    session: AsyncSession = Depends(get_control_session),
):
    account = await account_by_token(session, authorization)
    tenant = await session.get(tenancy.Tenant, data.tenant_id)
    if tenant is None or tenant.status != "active":
        raise HTTPException(status_code=400, detail="Kompaniya topilmadi yoki faol emas")
    # Narx va nomlar kompaniya katalogidan — mijoz yuborgan qiymatlarga ishonilmaydi
    async with tenancy.tenant_session(data.tenant_id) as ts:
        b_id: Optional[int] = data.branch_id if data.branch_id and data.branch_id > 0 else None
        if b_id is not None:
            ok_branch = (await ts.execute(
                select(Branch.id).where(Branch.id == b_id, Branch.deleted_at.is_(None))
            )).scalar_one_or_none()
            if ok_branch is None:
                raise HTTPException(status_code=400, detail="Filial topilmadi")
        rows = await catalog_service.build_order_items(ts, data.tenant_id, [
            {"product_external_id": item.product_external_id, "quantity": item.quantity}
            for item in data.items
        ], branch_id=b_id)
    total = sum((row["amount"] for row in rows), Decimal("0"))
    order = CustomerOrder(
        account_id=account.id,
        tenant_id=data.tenant_id,
        customer_id=data.customer_id,
        branch_id=b_id,
        total_amount=total,
        note=(data.note or "").strip() or None,
        address=(data.address or "").strip() or None,
        lat=Decimal(str(data.lat)) if data.lat is not None else None,
        lng=Decimal(str(data.lng)) if data.lng is not None else None,
    )
    session.add(order)
    await session.flush()
    for row in rows:
        session.add(CustomerOrderItem(order_id=order.id, **row))
    await session.commit()
    await picking_service.notify(order.tenant_id, "created", order)   # yig'uvchi/kassa ilovasi navbatni yangilaydi
    return {"id": order.id, "status": order.status, "total_amount": float(total)}


@router.get("/orders", tags=["Customer Orders"])
async def list_orders(
    limit: int = 100,
    before_id: Optional[int] = Query(None, description="Sahifalash: oldingi javobdagi `last_id` — keyingi sahifa undan oldingi (eskiroq) buyurtmalar"),
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    session: AsyncSession = Depends(get_control_session),
):
    """Buyurtmalar, yangisi birinchi. Sahifalash keyset: `limit` + `before_id`,
    javobda `has_more` va `last_id` (infinite scroll)."""
    account = await account_by_token(session, authorization)
    limit = page_limit(limit, 100, 500)
    query = (
        select(CustomerOrder)
        .where(CustomerOrder.account_id == account.id)
        .order_by(CustomerOrder.id.desc())
        .limit(limit + 1)
    )
    if before_id:
        query = query.where(CustomerOrder.id < before_id)
    orders, has_more = cut_page((await session.execute(query)).scalars().all(), limit)
    names = await _order_branch_names(orders)
    return {
        "has_more": has_more,
        "last_id": orders[-1].id if orders else None,
        "orders": [
            {
                "id": order.id,
                "tenant_id": order.tenant_id,
                "branch_id": order.branch_id,
                "branch_name": names.get((order.tenant_id, order.branch_id)) if order.branch_id else None,
                "status": order.status,
                "total_amount": float(order.total_amount),
                "note": order.note,
                "created_at": order.created_at.isoformat() if order.created_at else None,
            }
            for order in orders
        ]
    }


@router.get("/orders/{order_id}", tags=["Customer Orders"])
async def get_order(
    order_id: int,
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    session: AsyncSession = Depends(get_control_session),
):
    account = await account_by_token(session, authorization)
    order = await session.get(CustomerOrder, order_id)
    if order is None or order.account_id != account.id:
        raise HTTPException(status_code=404, detail="Buyurtma topilmadi")
    items = (await session.execute(
        select(CustomerOrderItem).where(CustomerOrderItem.order_id == order.id)
    )).scalars().all()
    names = await _order_branch_names([order])
    return {
        "id": order.id,
        "tenant_id": order.tenant_id,
        "branch_id": order.branch_id,
        "branch_name": names.get((order.tenant_id, order.branch_id)) if order.branch_id else None,
        "status": order.status,
        "total_amount": float(order.total_amount),
        "ordered_total": float(sum((item.amount for item in items), Decimal("0"))),
        "picked_total": float(order.picked_total) if order.picked_total is not None else None,
        "courier_name": order.courier_name,
        "delivered_at": order.delivered_at.isoformat() if order.delivered_at else None,
        "customer_confirmed_at": order.customer_confirmed_at.isoformat() if order.customer_confirmed_at else None,
        "picking": {
            "picker_name": (order.picker_name or "").split(" ")[0] or None,
            "started_at": order.picking_started_at.isoformat() if order.picking_started_at else None,
            "picked_at": order.picked_at.isoformat() if order.picked_at else None,
            "note": order.pick_note,
            "missing_count": sum(1 for item in items if item.pick_status == "MISSING"),
            "substituted_count": sum(1 for item in items if item.pick_status == "SUBSTITUTED"),
        } if order.picker_id else None,
        "note": order.note,
        "address": order.address,
        "lat": float(order.lat) if order.lat is not None else None,
        "lng": float(order.lng) if order.lng is not None else None,
        "items": [picking_service.customer_item_out(item) for item in items],
    }


@router.post("/orders/{order_id}/cancel", tags=["Customer Orders"])
async def cancel_order(
    order_id: int,
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    session: AsyncSession = Depends(get_control_session),
):
    account = await account_by_token(session, authorization)
    order = await session.get(CustomerOrder, order_id)
    if order is None or order.account_id != account.id:
        raise HTTPException(status_code=404, detail="Buyurtma topilmadi")
    if order.status not in ("NEW", "PICKING"):
        raise HTTPException(status_code=400, detail="Buyurtmani endi bekor qilib bo'lmaydi")
    order.status = "CANCELLED"
    await session.commit()
    await picking_service.notify(order.tenant_id, "cancelled", order)   # yig'uvchi ekranidan tushadi
    return {"ok": True, "status": order.status}


@router.post("/orders/{order_id}/confirm", tags=["Customer Orders"])
async def confirm_order(
    order_id: int,
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    session: AsyncSession = Depends(get_control_session),
):
    """Mijoz yetkazilgan buyurtmani qabul qilganini tasdiqlaydi (`DELIVERED` → `customer_confirmed_at`).
    Telegram kuryeriga «mijoz qabul qildi» xabari boradi. Takror chaqirish — o'sha vaqt."""
    account = await account_by_token(session, authorization)
    order = await session.get(CustomerOrder, order_id)
    if order is None or order.account_id != account.id:
        raise HTTPException(status_code=404, detail="Buyurtma topilmadi")
    if order.status != "DELIVERED":
        raise HTTPException(status_code=400, detail="Buyurtma hali yetkazilmagan")
    already = order.customer_confirmed_at is not None
    if not already:
        from datetime import datetime as _dt
        order.customer_confirmed_at = _dt.now()
        await session.commit()
        await picking_service.notify(order.tenant_id, "confirmed", order)
        from apps.telegram_courier.service import notify_courier
        await notify_courier(order.id, f"✅ Mijoz buyurtma #{order.id} ni qabul qildi. Rahmat!")
    return {"ok": True, "status": order.status, "customer_confirmed_at": order.customer_confirmed_at.isoformat()}


# ---------- kuryer ----------

async def _courier(session: AsyncSession, authorization: Optional[str]):
    account = await account_by_token(session, authorization)
    if account.role != "COURIER":
        raise HTTPException(status_code=403, detail="Faqat kuryer uchun")
    return account


@router.get("/deliveries", tags=["Customer Delivery"])
async def list_deliveries(
    limit: int = 100,
    before_id: Optional[int] = Query(None, description="Sahifalash: oldingi javobdagi `last_id` — keyingi sahifa undan oldingilar"),
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    session: AsyncSession = Depends(get_control_session),
):
    """Kuryer yetkazib berishlari, yangisi birinchi. Sahifalash keyset:
    `limit` + `before_id`, javobda `has_more` va `last_id`."""
    account = await _courier(session, authorization)
    limit = page_limit(limit, 100, 500)
    query = (
        select(CustomerOrder)
        .where(
            CustomerOrder.status.in_(["COURIER", "DELIVERED"]),
            (CustomerOrder.courier_id == account.id)
            | (CustomerOrder.courier_id.is_(None) & (CustomerOrder.status == "COURIER")),
        )
        .order_by(CustomerOrder.id.desc())
        .limit(limit + 1)
    )
    if before_id:
        query = query.where(CustomerOrder.id < before_id)
    orders, has_more = cut_page((await session.execute(query)).scalars().all(), limit)
    return {
        "has_more": has_more,
        "last_id": orders[-1].id if orders else None,
        "deliveries": [
            {
                "id": order.id,
                "tenant_id": order.tenant_id,
                "status": order.status,
                "address": order.address,
                "lat": float(order.lat) if order.lat is not None else None,
                "lng": float(order.lng) if order.lng is not None else None,
                "total_amount": float(order.total_amount),
            }
            for order in orders
        ]
    }


@router.patch("/deliveries/{order_id}/status", tags=["Customer Delivery"])
async def delivery_status(
    order_id: int,
    data: DeliveryStatusUpdate,
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    session: AsyncSession = Depends(get_control_session),
):
    account = await _courier(session, authorization)
    order = await session.get(CustomerOrder, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Yetkazib berish topilmadi")
    if order.courier_id is not None and order.courier_id != account.id:
        raise HTTPException(status_code=403, detail="Bu buyurtma boshqa kuryerniki")
    if order.courier_id is None and data.status in ("COURIER", "DELIVERED"):
        order.courier_id = account.id
    order.status = data.status
    await session.commit()
    return {"ok": True, "status": order.status}


@router.post("/deliveries/{order_id}/location", tags=["Customer Delivery"])
async def delivery_location(
    order_id: int,
    data: DeliveryLocationUpdate,
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    session: AsyncSession = Depends(get_control_session),
):
    account = await _courier(session, authorization)
    order = await session.get(CustomerOrder, order_id)
    if order is None or (order.courier_id is not None and order.courier_id != account.id):
        raise HTTPException(status_code=404, detail="Yetkazib berish topilmadi")
    order.lat = Decimal(str(data.lat))
    order.lng = Decimal(str(data.lng))
    await session.commit()
    return {"ok": True}


# ---------- admin (SUPERADMIN, markaziy) ----------

admin_router = APIRouter(prefix="/mobile-admin", tags=["Customer Mobile Admin"])


async def _superadmin(authorization: Optional[str]) -> dict:
    """Faqat markaziy SUPERADMIN (JWT `sa: true`)."""
    token = (authorization or "").removeprefix("Bearer ").strip()
    payload = verify_access_token(token)
    if not payload or not payload.get("sa"):
        raise HTTPException(status_code=403, detail="Faqat SUPERADMIN uchun")
    return payload


@admin_router.get("/accounts")
async def admin_accounts(
    role: Optional[str] = None,
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    session: AsyncSession = Depends(get_control_session),
):
    await _superadmin(authorization)
    query = select(CustomerAccount).order_by(CustomerAccount.id.desc()).limit(200)
    if role:
        query = query.where(CustomerAccount.role == role)
    accounts = (await session.execute(query)).scalars().all()
    return {
        "accounts": [
            {
                "id": account.id,
                "phone": account.phone,
                "name": account.name,
                "role": account.role,
                "kind": account.kind,
                "status": account.status,
            }
            for account in accounts
        ]
    }


@admin_router.patch("/accounts/{account_id}")
async def admin_account_update(
    account_id: int,
    data: AdminAccountUpdate,
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    session: AsyncSession = Depends(get_control_session),
):
    await _superadmin(authorization)
    account = await session.get(CustomerAccount, account_id)
    if account is None:
        raise HTTPException(status_code=404, detail="Hisob topilmadi")
    if data.role is not None:
        account.role = data.role
    if data.kind is not None:
        # Tur global — bog'langan hamma kompaniya kassalariga ham yetkaziladi
        await mobile_service.set_account_kind(session, account, data.kind)
    if data.status is not None:
        account.status = data.status
    await session.commit()
    return {"ok": True, "role": account.role, "kind": account.kind, "status": account.status}


@admin_router.get("/deliveries")
async def admin_deliveries(
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    session: AsyncSession = Depends(get_control_session),
):
    await _superadmin(authorization)
    orders = (await session.execute(
        select(CustomerOrder)
        .where(CustomerOrder.status.in_(["ACCEPTED", "READY", "COURIER", "DELIVERED"]))
        .order_by(CustomerOrder.id.desc())
        .limit(200)
    )).scalars().all()
    return {
        "deliveries": [
            {
                "id": order.id,
                "tenant_id": order.tenant_id,
                "status": order.status,
                "courier_id": order.courier_id,
                "address": order.address,
                "lat": float(order.lat) if order.lat is not None else None,
                "lng": float(order.lng) if order.lng is not None else None,
            }
            for order in orders
        ]
    }


@admin_router.post("/deliveries/{order_id}/assign")
async def admin_assign_delivery(
    order_id: int,
    data: DeliveryAssign,
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    session: AsyncSession = Depends(get_control_session),
):
    await _superadmin(authorization)
    order = await session.get(CustomerOrder, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Buyurtma topilmadi")
    courier = await session.get(CustomerAccount, data.courier_account_id)
    if courier is None or courier.role != "COURIER" or courier.status != "ACTIVE":
        raise HTTPException(status_code=400, detail="Kuryer topilmadi yoki rol noto'g'ri")
    order.courier_id = courier.id
    order.status = "COURIER"
    await session.commit()
    return {"ok": True, "courier_id": courier.id}
