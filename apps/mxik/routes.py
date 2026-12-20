"""Tasnif (MXIK) ma'lumotnomasi — markaziy bazada, kompaniya tovarlariga tegmaydi."""
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from apps.mxik import fill, service
from apps.mxik import suggest as suggest_service
from apps.mxik.schemas import MxikSuggestionOut, MxikCodeOut, MxikFillResult, MxikImportResult
from apps.user.di import get_current_user_by_token
from apps.user.models import User, UserType
from config.database import get_async_session, get_control_session
from apps.base.scoping import is_superadmin
from config.limits import clamp_limit

router = APIRouter(prefix="/mxik", tags=["MXIK (Tasnif)"])

_IMPORT_ROLES = (UserType.SUPERADMIN, UserType.ADMIN)
MAX_UPLOAD = 60 * 1024 * 1024


@router.post("/import", response_model=MxikImportResult)
async def import_mxik(
    file: UploadFile = File(..., description="Tasnif shabloni (xlsx) — docs/shablon.xlsx tuzilmasida"),
    session: AsyncSession = Depends(get_control_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Tasnif (MXIK/IKPU) klassifikatorini Excel shablonidan MARKAZIY `mxik_codes`
    jadvaliga yuklash (ADMIN/SUPERADMIN). Kod (G ustuni, 17 raqam) bo'yicha upsert:
    yangisi yoziladi, bori yangilanadi, hech narsa o'chirilmaydi. Kompaniya
    tovarlariga (`products`) ta'sir qilmaydi — bu alohida ma'lumotnoma."""
    if current_user.user_type not in _IMPORT_ROLES:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="Bo'sh fayl")
    if len(data) > MAX_UPLOAD:
        raise HTTPException(status_code=413, detail="Fayl juda katta (60 MB gacha)")
    result = await service.import_template(session, data)
    return MxikImportResult(**result.__dict__)


@router.get("", response_model=list[MxikCodeOut])
async def search_mxik(
    q: str = "",
    limit: int = 50,
    session: AsyncSession = Depends(get_control_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Ma'lumotnomada qidirish: raqam — kod boshi yoki shtrix-kod (bosh nollarsiz ham); matn — nom, brend,
    pozitsiya bo'yicha, har so'z alohida (AND). Lotin yoki kirillda yozish farq qilmaydi: «mol go'shti» ham
    «мол гўшти» ni, «Промеат» «Promeat» ni topadi."""
    limit = clamp_limit(limit)
    return await service.search_codes(session, q, limit=max(1, min(limit, 500)))


@router.get("/count", response_model=int)
async def count_mxik(
    session: AsyncSession = Depends(get_control_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Ma'lumotnomadagi kodlar soni."""
    return await service.count_codes(session)


@router.post("/fill-products", response_model=MxikFillResult)
async def fill_products(
    dry_run: bool = True,
    tenant: AsyncSession = Depends(get_async_session),
    control: AsyncSession = Depends(get_control_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Kompaniya tovarlarining BO'SH yoki NOTO'G'RI FORMATDAGI (17 ta raqam bo'lmagan, masalan
    MXIK katagiga skan qilib qo'yilgan markirovka kodi) `mxik_code`ini Tasnif ma'lumotnomasidan
    shtrix-kod bo'yicha to'ldirish (ADMIN/SUPERADMIN). `dry_run=true` (standart) — faqat reja:
    bir ma'noli mosliklar, noaniqlar (ikki xil MXIK), topilmaganlar, `bad` — noto'g'ri formatdagilar
    holati bilan. `dry_run=false` — bir ma'noli mosliklar yoziladi (MXIK hali ham bo'sh yoki noto'g'ri
    formatda bo'lsa), jurnalga MXIK_FILL tushadi (almashtirilgan eski qiymatlar bilan).
    Faqat haqiqiy GS1 kodlar (nazorat raqami to'g'ri; 2xx… ichki kodlar emas) ishlatiladi;
    to'g'ri 17 raqamli MXIK o'zgarmaydi, hech narsa o'chirilmaydi."""
    if current_user.user_type not in _IMPORT_ROLES:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    company_id = None if is_superadmin(current_user) else current_user.company_id
    plan = await fill.plan_fill(tenant, control, company_id)
    if not dry_run and plan.matched:
        await fill.apply_fill(tenant, plan, current_user.username, company_id)
    return MxikFillResult(
        matched=[m.__dict__ for m in plan.matched],
        ambiguous=[{"product_id": a.product_id, "product_name": a.product_name, "candidates": [c.__dict__ for c in a.candidates]} for a in plan.ambiguous],
        unmatched=plan.unmatched, no_gtin=plan.no_gtin, applied=plan.applied, fixed=plan.fixed,
        bad=[{"product_id": b.product_id, "product_name": b.product_name, "old_code": b.old_code, "reason": b.reason,
              "status": b.status, "new_code": b.new_code, "mxik_name": b.mxik_name, "barcode": b.barcode,
              "candidates": [c.__dict__ for c in b.candidates]} for b in plan.bad],
    )


@router.get("/suggest", response_model=list[MxikSuggestionOut])
async def suggest_mxik(
    name: str = "",
    barcodes: str = "",
    limit: int = 3,
    session: AsyncSession = Depends(get_control_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Tovarga eng yaqin Tasnif (MXIK) kodlari — TAKLIF, avtomatik yozilmaydi. `name` — tovar nomi (lotin yoki
    kirill), `barcodes` — vergul bilan shtrix-kodlar. Avval shtrix-kod aynan mosligi (score 100), keyin nom
    o'xshashligi (so'zlar kesishuvi, brend); admin paneldagi «Tasnif ▾» tanlagichi shu takliflarni ko'rsatadi."""
    limit = clamp_limit(limit)
    codes = [b.strip() for b in barcodes.split(",") if b.strip()]
    return [s.as_dict() for s in await suggest_service.suggest(session, name.strip()[:200], codes, limit=max(1, min(limit, 10)))]
