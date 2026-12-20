"""Filial chek shabloni: menejer yoki asosiy kassir kassa dasturidan «Hammaga
yuklash» qiladi (PUT), filialdagi har bir kassa o'ziga tortadi (GET).

Har PUT yangi versiya qatori — tarix o'chirilmaydi. GET `after_version` bilan
chaqirilsa va filialning amaldagi versiyasi undan yangi bo'lmasa, javob faqat
`version` va `changed: false` — logotip baytlari behuda yurmaydi.
PUT dan keyin jonli kanalga `{"type": "receipt_template", "branch_id", "version"}`
hodisasi ketadi — ulangan kassalar darhol tortib oladi.
"""
import json
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.base.scoping import company_branch_ids, is_superadmin, user_branch_id
from apps.branch.models import Branch
from apps.receipt_template.models import BranchReceiptTemplate
from apps.receipt_template.schemas import ReceiptTemplateIn, ReceiptTemplateOut, ReceiptTemplateVersionOut
from apps.realtime.bus import publish
from apps.user.di import get_current_user_by_token
from apps.user.models import User, UserType
from config import tenancy
from config.database import get_async_session
from config.limits import clamp_limit

router = APIRouter(
    prefix="/receipt-templates",
    tags=["Receipt templates"],
)

# Kim yuklaydi: rahbar tasdig'idagi bilan bir xil to'plam + asosiy kassir.
PUBLISH_TYPES = (UserType.SUPERADMIN, UserType.ADMIN, UserType.MANAGER, UserType.CEO)
LOGO_ALIGNS = ("left", "center", "right")
# Logotip base64 uchun yuqori chegara (~1.5 MB rasm) — chek logotipi uchun ortiqcha ham.
MAX_LOGO_CHARS = 2_000_000
MAX_TEMPLATE_CHARS = 400_000


def can_publish(user: User) -> bool:
    return user.user_type in PUBLISH_TYPES or bool(getattr(user, "is_main_cashier", False))


async def _resolve_branch(session: AsyncSession, user: User, requested: int | None, *, for_write: bool) -> int:
    """Qaysi filial: biriktirilgan filial, yoki (biriktirilmagan rahbar uchun)
    so'rovda ko'rsatilgani — faqat o'z kompaniyasining filiali."""
    own = user_branch_id(user)
    if requested is None:
        if own is None:
            raise HTTPException(status_code=400, detail="Filial ko'rsatilmagan: bu hisob filialga biriktirilmagan, branch_id bering")
        return int(own)
    requested = int(requested)
    if own is not None and requested != int(own):
        # Filialga biriktirilgan hisob — asosiy kassir yoki filial menejeri —
        # faqat o'z filiali bilan ishlaydi; kompaniya bo'ylab rahbar emas.
        if for_write or user.user_type not in PUBLISH_TYPES:
            raise HTTPException(status_code=403, detail="Faqat o'z filialingiz")
    if not is_superadmin(user):
        allowed = (await session.execute(
            select(Branch.id).where(Branch.id == requested, Branch.id.in_(company_branch_ids(user)))
        )).scalar_one_or_none()
    else:
        allowed = (await session.execute(select(Branch.id).where(Branch.id == requested))).scalar_one_or_none()
    if allowed is None:
        raise HTTPException(status_code=404, detail="Filial topilmadi")
    return requested


def _newest(branch_id: int):
    return (
        select(BranchReceiptTemplate)
        .where(BranchReceiptTemplate.branch_id == branch_id, BranchReceiptTemplate.deleted_at.is_(None))
        .order_by(BranchReceiptTemplate.version.desc())
        .limit(1)
    )


def _out(row: BranchReceiptTemplate, *, full: bool) -> ReceiptTemplateOut:
    if not full:
        return ReceiptTemplateOut(branch_id=row.branch_id, version=row.version, changed=False,
                                  has_logo=row.has_logo, uploaded_by_name=row.uploaded_by_name,
                                  uploaded_at=row.created_at, note=row.note)
    return ReceiptTemplateOut(
        branch_id=row.branch_id, version=row.version, changed=True,
        template=json.loads(row.template), logo=row.logo or "", logo_align=row.logo_align,
        logo_scale=row.logo_scale, has_logo=row.has_logo, uploaded_by_name=row.uploaded_by_name,
        uploaded_at=row.created_at, note=row.note,
    )


@router.get("/branch", response_model=ReceiptTemplateOut)
async def get_branch_template(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    branch_id: int | None = None,
    after_version: int = 0,
):
    """Filialning amaldagi chek shabloni. Kassa `after_version` (o'zidagi versiya) bilan
    so'raydi: yangisi bo'lmasa `changed: false` va versiya raqami, bo'lsa to'liq paket.
    404 — bu filialga hali hech kim yuklamagan."""
    bid = await _resolve_branch(session, current_user, branch_id, for_write=False)
    row = (await session.execute(_newest(bid))).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Bu filial uchun chek shabloni yuklanmagan")
    return _out(row, full=row.version > int(after_version or 0))


@router.get("/branch/history", response_model=list[ReceiptTemplateVersionOut])
async def branch_template_history(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    branch_id: int | None = None,
    limit: int = 50,
):
    """Filial shablonining versiyalari (yangi → eski): kim, qachon, izoh."""
    limit = clamp_limit(limit)
    bid = await _resolve_branch(session, current_user, branch_id, for_write=False)
    rows = (await session.execute(
        select(BranchReceiptTemplate)
        .where(BranchReceiptTemplate.branch_id == bid, BranchReceiptTemplate.deleted_at.is_(None))
        .order_by(BranchReceiptTemplate.version.desc()).limit(limit)
    )).scalars().all()
    return [ReceiptTemplateVersionOut(version=r.version, has_logo=r.has_logo, uploaded_by_name=r.uploaded_by_name,
                                      uploaded_at=r.created_at, note=r.note) for r in rows]


@router.put("/branch", response_model=ReceiptTemplateOut)
async def publish_branch_template(
    payload: ReceiptTemplateIn,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """«Hammaga yuklash»: MANAGER/ADMIN/SUPERADMIN/CEO yoki asosiy kassir. Yangi versiya
    yoziladi (eskilari qoladi), jonli kanalga `receipt_template` hodisasi ketadi."""
    if not can_publish(current_user):
        raise HTTPException(status_code=403, detail="Chek shablonini faqat menejer, admin yoki asosiy kassir yuklaydi")
    if payload.logo_align not in LOGO_ALIGNS:
        raise HTTPException(status_code=400, detail="logo_align: left, center yoki right")
    if len(payload.logo) > MAX_LOGO_CHARS:
        raise HTTPException(status_code=400, detail="Logotip juda katta (base64 2 000 000 belgidan oshmasin)")
    template_json = json.dumps(payload.template, ensure_ascii=False, separators=(",", ":"))
    if len(template_json) > MAX_TEMPLATE_CHARS:
        raise HTTPException(status_code=400, detail="Shablon juda katta")
    bid = await _resolve_branch(session, current_user, payload.branch_id, for_write=True)
    last = (await session.execute(
        select(func.max(BranchReceiptTemplate.version)).where(BranchReceiptTemplate.branch_id == bid)
    )).scalar() or 0
    row = BranchReceiptTemplate(
        branch_id=bid,
        version=int(last) + 1,
        template=template_json,
        logo=payload.logo or "",
        logo_align=payload.logo_align,
        logo_scale=float(payload.logo_scale),
        has_logo=bool(payload.logo),
        uploaded_by=current_user.id,
        uploaded_by_name=(getattr(current_user, "username", None) or getattr(current_user, "name", None) or None),
        note=(payload.note or None),
        created_at=datetime.now(),
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    try:
        await publish(tenancy.effective_tenant_id(), {"type": "receipt_template", "branch_id": bid, "version": row.version})
    except Exception:  # jonli kanal yo'q bo'lsa ham yuklash o'z kuchida
        pass
    return _out(row, full=True)
