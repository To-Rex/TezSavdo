from datetime import datetime

from fastapi import APIRouter, Body, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from apps.base.scoping import (
    is_superadmin,
    scope_by_branch,
    scope_returns,
    scope_sales,
)
from apps.branch.models import Branch
from apps.sale.models import (
    Cashbox,
    Payment,
    PaymentType,
    Sale,
    SaleReturn,
    SaleStatus,
    SaleRevision,
)
from apps.sale.schemas import (
    CashboxCreate,
    CashboxResponse,
    CashboxUpdate,
    ReturnCreate,
    ReturnResponse,
    SaleCancelRequest,
    SaleCancelResponse,
    SaleCreate,
    SaleResponse,
    SaleRevisionResponse,
    SaleUpdateRequest,
    SaleUpdateResponse,
)
from apps.sale.services import (
    SaleCancelError,
    SaleUpdateError,
    cancel_sale,
    cashier_may_cancel,
    cashier_may_edit,
    update_sale,
    create_return_idempotent,
    create_sale_idempotent,
    get_sale_by_external_id,
)
from apps.sync.models import SyncDirection, SyncLog
from apps.user.di import get_current_user_by_token
from apps.user.models import User, UserType
from config.database import get_async_session

router = APIRouter(
    prefix="/sales",
    tags=["Sales"],
)

returns_router = APIRouter(
    prefix="/returns",
    tags=["Returns"],
)

cashbox_router = APIRouter(
    prefix="/cashboxes",
    tags=["Cashboxes"],
)

_SALE_ROLES = [
    UserType.SUPERADMIN,
    UserType.ADMIN,
    UserType.MANAGER,
    UserType.CASHIER,
    UserType.SALESMAN,
]


def _require_sale_role(current_user: User):
    if current_user.user_type not in _SALE_ROLES:
        raise HTTPException(status_code=403, detail="Not enough permissions")


def _sale_query():
    return select(Sale).options(selectinload(Sale.items), selectinload(Sale.payments))


def _debt_exists():
    """Sotuvda nasiya (DEBT) qatori bormi — 'qarzga olingan' belgisi."""
    return (
        select(Payment.id)
        .where(Payment.sale_id == Sale.id, Payment.payment_type == PaymentType.DEBT)
        .exists()
    )


def _return_query():
    return select(SaleReturn).options(
        selectinload(SaleReturn.items), selectinload(SaleReturn.payments)
    )


async def _check_cashbox_branch(session: AsyncSession, current_user: User, branch_id):
    """Kassani faqat o'z kompaniyasi filialiga biriktirish mumkin."""
    if branch_id is None or is_superadmin(current_user):
        return
    branch = await session.scalar(
        select(Branch).where(
            Branch.id == branch_id, Branch.company_id == current_user.company_id
        )
    )
    if branch is None:
        raise HTTPException(status_code=404, detail="Branch not found")


# ---------- Sales ----------
@router.post("/", response_model=SaleResponse, status_code=status.HTTP_201_CREATED)
async def create_sale(
    data: SaleCreate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    _require_sale_role(current_user)
    try:
        sale, created = await create_sale_idempotent(
            session,
            data,
            cashier_id=current_user.id,
            company_id=current_user.company_id,
            cashier_branch_id=current_user.branch_id,
        )
        if created:
            await session.commit()
    except IntegrityError:
        # Parallel POS so'rovi bir xil external_id bilan — mavjudini qaytaramiz
        await session.rollback()
        sale = await get_sale_by_external_id(session, data.external_id)
        if not sale:
            raise HTTPException(status_code=409, detail="Duplicate sale conflict")

    result = await session.execute(_sale_query().where(Sale.id == sale.id))
    return result.scalar_one()


@router.get("/", response_model=list[SaleResponse])
async def list_sales(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    branch_id: int | None = None,
    cashbox_id: int | None = None,
    customer_id: int | None = None,
    sale_status: SaleStatus | None = None,
    synced_to_1c: bool | None = None,
    has_debt: bool | None = None,
    skip: int = 0,
    limit: int = 100,
):
    query = scope_sales(_sale_query().order_by(Sale.id.desc()), current_user)
    if has_debt is not None:
        query = query.where(_debt_exists() if has_debt else ~_debt_exists())
    if branch_id is not None:
        query = query.where(Sale.branch_id == branch_id)
    if cashbox_id is not None:
        query = query.where(Sale.cashbox_id == cashbox_id)
    if customer_id is not None:
        query = query.where(Sale.customer_id == customer_id)
    if sale_status is not None:
        query = query.where(Sale.status == sale_status)
    if synced_to_1c is not None:
        query = query.where(Sale.synced_to_1c == synced_to_1c)
    result = await session.execute(query.offset(skip).limit(limit))
    return result.scalars().all()


@router.get("/by-external-id/{external_id}", response_model=SaleResponse)
async def get_sale_by_external(
    external_id: str,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    result = await session.execute(
        scope_sales(_sale_query().where(Sale.external_id == external_id), current_user)
    )
    sale = result.scalar_one_or_none()
    if not sale:
        raise HTTPException(status_code=404, detail="Sale not found")
    return sale


@router.get("/{sale_id}", response_model=SaleResponse)
async def get_sale(
    sale_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    result = await session.execute(
        scope_sales(_sale_query().where(Sale.id == sale_id), current_user)
    )
    sale = result.scalar_one_or_none()
    if not sale:
        raise HTTPException(status_code=404, detail="Sale not found")
    return sale


@router.post("/{sale_id}/cancel", response_model=SaleCancelResponse)
async def cancel_sale_endpoint(
    sale_id: int,
    data: SaleCancelRequest | None = Body(default=None),
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Sotuvni bekor qilish (storno). Sotuv o'chirilmaydi: status CANCELLED,
    tovar omborga qaytadi, mijoz qarzi yopiladi, 1C ga CANCEL boradi.

    Kassir/sotuvchi — faqat o'z sotuvini, SALE_CANCEL_WINDOW_MINUTES ichida;
    menejer/admin — kompaniyasidagi istalgan sotuvni. Qaytarish hujjati bor
    sotuv bekor qilinmaydi (400). Qayta chaqirilsa — o'zgarish yo'q,
    `already_cancelled: true`.
    """
    _require_sale_role(current_user)
    data = data or SaleCancelRequest()
    result = await session.execute(
        scope_sales(_sale_query().where(Sale.id == sale_id), current_user)
    )
    sale = result.scalar_one_or_none()
    if not sale:
        raise HTTPException(status_code=404, detail="Sale not found")
    if current_user.user_type in (UserType.CASHIER, UserType.SALESMAN):
        why = cashier_may_cancel(sale, current_user.id)
        if why and sale.status != SaleStatus.CANCELLED:
            raise HTTPException(status_code=403, detail=why)
    try:
        snapshot = await cancel_sale(
            session,
            sale,
            cancelled_by=current_user.username or f"user:{current_user.id}",
            reason=data.reason,
            cancelled_at=data.cancelled_at,
            onec_document_id=data.onec_document_id,
            company_id=current_user.company_id,
        )
    except SaleCancelError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not snapshot["already_cancelled"]:
        session.add(
            SyncLog(
                entity_type="SALE_CANCEL",
                entity_id=str(sale.id),
                direction=SyncDirection.TO_1C,
                status="DONE",
                message=(
                    f"{current_user.username} bekor qildi {sale.external_id}"
                    + (f": {data.reason.strip()}" if data.reason.strip() else "")
                ),
                company_id=current_user.company_id,
            )
        )
    await session.commit()
    return snapshot


@router.patch("/{sale_id}", response_model=SaleUpdateResponse)
async def update_sale_endpoint(
    sale_id: int,
    data: SaleUpdateRequest,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Sotuvni tahrirlash. Faqat yuborilgan maydonlar o'zgaradi; items/payments
    berilsa to'liq almashadi (farq qoldiq va qarzga qo'llanadi). Oldingi holat
    sale_revisions da saqlanadi (GET /sales/{id}/history). 1C ga UPDATE boradi.

    Kassir/sotuvchi — faqat o'z sotuvini, SALE_CANCEL_WINDOW_MINUTES ichida;
    menejer/admin — istalganini. Bekor qilingan yoki qaytarish hujjati bor
    sotuv tahrirlanmaydi. `revision` berilsa joriy versiya bilan solishtiriladi.
    """
    _require_sale_role(current_user)
    result = await session.execute(
        scope_sales(_sale_query().where(Sale.id == sale_id), current_user)
    )
    sale = result.scalar_one_or_none()
    if not sale:
        raise HTTPException(status_code=404, detail="Sale not found")
    if current_user.user_type in (UserType.CASHIER, UserType.SALESMAN):
        why = cashier_may_edit(sale, current_user.id)
        if why:
            raise HTTPException(status_code=403, detail=why)
    changes = data.model_dump(exclude_unset=True, exclude={"reason", "revision"})
    try:
        snapshot = await update_sale(
            session, sale, changes,
            changed_by=current_user.username or f"user:{current_user.id}",
            source="api", reason=data.reason, expected_revision=data.revision,
            company_id=current_user.company_id,
        )
    except SaleUpdateError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not snapshot["no_change"]:
        session.add(
            SyncLog(
                entity_type="SALE_UPDATE",
                entity_id=str(sale.id),
                direction=SyncDirection.TO_1C,
                status="DONE",
                message=(f"{current_user.username} tahrirladi {sale.external_id} → rev {snapshot['revision']}: "
                         + ", ".join(snapshot["changed"])
                         + (f" ({data.reason.strip()})" if data.reason.strip() else "")),
                company_id=current_user.company_id,
            )
        )
    await session.commit()
    return snapshot


@router.get("/{sale_id}/history", response_model=list[SaleRevisionResponse])
async def sale_history(
    sale_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Sotuvning tahrir tarixi: har versiya uchun kim, qachon, nega, nima o'zgargani
    va oldingi/keyingi to'liq holat. Eng eskisi birinchi."""
    allowed = (await session.execute(
        scope_sales(select(Sale.id).where(Sale.id == sale_id), current_user)
    )).first()
    if not allowed:
        raise HTTPException(status_code=404, detail="Sale not found")
    rows = (await session.execute(
        select(SaleRevision).where(SaleRevision.sale_id == sale_id).order_by(SaleRevision.revision)
    )).scalars().all()
    return rows


# ---------- Returns ----------
@returns_router.post("/", response_model=ReturnResponse, status_code=status.HTTP_201_CREATED)
async def create_return(
    data: ReturnCreate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    _require_sale_role(current_user)
    try:
        sale_return, created = await create_return_idempotent(
            session,
            data,
            cashier_id=current_user.id,
            company_id=current_user.company_id,
        )
        if created:
            await session.commit()
    except IntegrityError:
        await session.rollback()
        result = await session.execute(
            _return_query().where(SaleReturn.external_id == data.external_id)
        )
        sale_return = result.scalar_one_or_none()
        if not sale_return:
            raise HTTPException(status_code=409, detail="Duplicate return conflict")

    result = await session.execute(_return_query().where(SaleReturn.id == sale_return.id))
    return result.scalar_one()


@returns_router.get("/", response_model=list[ReturnResponse])
async def list_returns(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    sale_id: int | None = None,
    skip: int = 0,
    limit: int = 100,
):
    query = scope_returns(_return_query().order_by(SaleReturn.id.desc()), current_user)
    if sale_id is not None:
        query = query.where(SaleReturn.sale_id == sale_id)
    result = await session.execute(query.offset(skip).limit(limit))
    return result.scalars().all()


@returns_router.get("/{return_id}", response_model=ReturnResponse)
async def get_return(
    return_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    result = await session.execute(
        scope_returns(_return_query().where(SaleReturn.id == return_id), current_user)
    )
    sale_return = result.scalar_one_or_none()
    if not sale_return:
        raise HTTPException(status_code=404, detail="Return not found")
    return sale_return


# ---------- Cashboxes ----------
@cashbox_router.post("/", response_model=CashboxResponse, status_code=status.HTTP_201_CREATED)
async def create_cashbox(
    data: CashboxCreate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    if current_user.user_type not in [UserType.SUPERADMIN, UserType.ADMIN, UserType.MANAGER]:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    payload = data.model_dump()
    await _check_cashbox_branch(session, current_user, payload.get("branch_id"))
    cashbox = Cashbox(**payload)
    session.add(cashbox)
    await session.commit()
    await session.refresh(cashbox)
    return cashbox


@cashbox_router.get("/", response_model=list[CashboxResponse])
async def list_cashboxes(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    branch_id: int | None = None,
    is_active: bool | None = None,
    skip: int = 0,
    limit: int = 100,
):
    query = scope_by_branch(
        select(Cashbox).where(Cashbox.deleted_at.is_(None)), Cashbox, current_user
    )
    if branch_id is not None:
        query = query.where(Cashbox.branch_id == branch_id)
    if is_active is not None:
        query = query.where(Cashbox.is_active == is_active)
    result = await session.execute(query.offset(skip).limit(limit))
    return result.scalars().all()


@cashbox_router.put("/{cashbox_id}", response_model=CashboxResponse)
async def update_cashbox(
    cashbox_id: int,
    data: CashboxUpdate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    if current_user.user_type not in [UserType.SUPERADMIN, UserType.ADMIN, UserType.MANAGER]:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    result = await session.execute(
        scope_by_branch(select(Cashbox).where(Cashbox.id == cashbox_id), Cashbox, current_user)
    )
    cashbox = result.scalar_one_or_none()
    if not cashbox:
        raise HTTPException(status_code=404, detail="Cashbox not found")
    payload = data.model_dump(exclude_unset=True)
    if "branch_id" in payload:
        await _check_cashbox_branch(session, current_user, payload["branch_id"])
    for field, value in payload.items():
        setattr(cashbox, field, value)
    await session.commit()
    await session.refresh(cashbox)
    return cashbox


@cashbox_router.delete("/{cashbox_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_cashbox(
    cashbox_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    if current_user.user_type != UserType.SUPERADMIN:
        raise HTTPException(status_code=403, detail="Only superadmin can delete cashboxes")
    result = await session.execute(select(Cashbox).where(Cashbox.id == cashbox_id))
    cashbox = result.scalar_one_or_none()
    if not cashbox:
        raise HTTPException(status_code=404, detail="Cashbox not found")
    cashbox.deleted_at = datetime.now()
    await session.commit()
