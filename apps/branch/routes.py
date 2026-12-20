from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.base.scoping import bind_company, check_company_field, company_ok, scope_company
from apps.branch.models import Branch
from apps.station.models import PosStation
from apps.branch.schemas import BranchCreate, BranchLocationUpdate, BranchResponse, BranchUpdate
from apps.company.models import Company
from apps.user.di import get_current_user_by_token, invalidate_branch_sessions
from apps.user.models import User, UserType
from config.database import get_async_session
from config.limits import clamp_limit

router = APIRouter(
    prefix="/branches",
    tags=["Branches"],
)


async def _check_branch_external_id(
    session: AsyncSession, external_id, exclude_id: int | None = None
):
    """1C kodini normalizatsiya qilib unikallikka tekshiradi."""
    from apps.sync.services import _norm_code

    external_id = _norm_code(external_id)
    if not external_id:
        return None
    query = select(Branch).where(Branch.external_id == external_id)
    if exclude_id is not None:
        query = query.where(Branch.id != exclude_id)
    if (await session.execute(query)).scalar_one_or_none():
        raise HTTPException(
            status_code=400,
            detail=f"Branch external_id '{external_id}' already exists",
        )
    return external_id


@router.post("/", response_model=BranchResponse, status_code=status.HTTP_201_CREATED)
async def create_branch(
    branch_data: BranchCreate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    if current_user.user_type not in [UserType.SUPERADMIN, UserType.ADMIN]:
        raise HTTPException(status_code=403, detail="Not enough permissions")

    payload = branch_data.model_dump()
    payload["company_id"] = bind_company(current_user, payload.get("company_id"))
    payload["external_id"] = await _check_branch_external_id(
        session, payload.get("external_id")
    )
    if payload["company_id"] is not None:
        if not (0 <= payload["company_id"] <= 2147483647):
            raise HTTPException(status_code=400, detail="Invalid company_id")
        result = await session.execute(
            select(Company).where(Company.id == payload["company_id"])
        )
        if not result.scalar_one_or_none():
            raise HTTPException(status_code=400, detail="Company not found")

    new_branch = Branch(**payload)
    session.add(new_branch)
    await session.flush()
    # Har filial kamida bitta sotuv nuqtasi bilan ochiladi
    session.add(PosStation(name="Kassa 1", branch_id=new_branch.id))
    await session.commit()
    await session.refresh(new_branch)
    return new_branch


@router.get("/", response_model=list[BranchResponse])
async def list_branches(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    skip: int = 0,
    limit: int = 100,
):
    limit = clamp_limit(limit)
    query = scope_company(select(Branch), Branch, current_user)
    result = await session.execute(query.offset(skip).limit(limit))
    return result.scalars().all()


@router.get("/{branch_id}", response_model=BranchResponse)
async def get_branch(
    branch_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    result = await session.execute(select(Branch).where(Branch.id == branch_id))
    branch = result.scalar_one_or_none()
    if not branch or not company_ok(current_user, branch.company_id):
        raise HTTPException(status_code=404, detail="Branch not found")
    return branch


@router.put("/{branch_id}", response_model=BranchResponse)
async def update_branch(
    branch_id: int,
    branch_update: BranchUpdate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    if current_user.user_type not in [UserType.SUPERADMIN, UserType.ADMIN]:
        raise HTTPException(status_code=403, detail="Not enough permissions")

    result = await session.execute(select(Branch).where(Branch.id == branch_id))
    branch = result.scalar_one_or_none()
    if not branch or not company_ok(current_user, branch.company_id):
        raise HTTPException(status_code=404, detail="Branch not found")

    check_company_field(current_user, branch_update.model_dump(exclude_unset=True))
    update_payload = branch_update.model_dump(exclude_unset=True)
    if "external_id" in update_payload:
        update_payload["external_id"] = await _check_branch_external_id(
            session, update_payload["external_id"], exclude_id=branch_id
        )
    if branch_update.company_id is not None:
        if not (0 <= branch_update.company_id <= 2147483647):
            raise HTTPException(status_code=400, detail="Invalid company_id")
        company_result = await session.execute(
            select(Company).where(Company.id == branch_update.company_id)
        )
        if not company_result.scalar_one_or_none():
            raise HTTPException(status_code=400, detail="Company not found")

    for field, value in update_payload.items():
        setattr(branch, field, value)

    await session.commit()
    await session.refresh(branch)
    # Filial xodimlarining keshlangan sessiyasi eskirdi — kassa yangi
    # sozlamani (fiskal modul, 1C kodi) darhol olsin.
    await invalidate_branch_sessions(session, branch.id)
    return branch


@router.put("/{branch_id}/location", response_model=BranchResponse)
async def set_branch_location(
    branch_id: int,
    data: BranchLocationUpdate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Filial joylashuvini belgilash (xaritadan tanlangan nuqta): `latitude` + `longitude`;
    ikkalasi `null` — joylashuv olib tashlanadi. SUPERADMIN yoki o'z kompaniyasining ADMIN'i.
    Mijoz ilovasi `GET /mobile/companies/{id}/branches` da oladi."""
    if current_user.user_type not in [UserType.SUPERADMIN, UserType.ADMIN]:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    branch = (await session.execute(select(Branch).where(Branch.id == branch_id))).scalar_one_or_none()
    if not branch or not company_ok(current_user, branch.company_id):
        raise HTTPException(status_code=404, detail="Branch not found")
    branch.latitude = data.latitude
    branch.longitude = data.longitude
    await session.commit()
    await session.refresh(branch)
    await invalidate_branch_sessions(session, branch.id)
    return branch


@router.delete("/{branch_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_branch(
    branch_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    if current_user.user_type != UserType.SUPERADMIN:
        raise HTTPException(
            status_code=403, detail="Only superadmin can delete branches"
        )

    result = await session.execute(select(Branch).where(Branch.id == branch_id))
    branch = result.scalar_one_or_none()
    if not branch:
        raise HTTPException(status_code=404, detail="Branch not found")

    await session.delete(branch)
    await session.commit()
