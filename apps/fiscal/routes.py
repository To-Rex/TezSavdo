from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.base.scoping import is_superadmin, scoped_sale_ids
from apps.fiscal.fiscal_service import FiscalService
from apps.fiscal.models import FiscalReceipt, FiscalReceiptStatus
from apps.fiscal.schemas import FiscalReceiptManualUpdate, FiscalReceiptResponse
from apps.sale.models import FiscalStatus, Sale
from apps.user.di import get_current_user_by_token
from apps.user.models import User, UserType
from config.database import get_async_session

router = APIRouter(
    prefix="/fiscal",
    tags=["Fiscal"],
)

_WRITE_ROLES = [UserType.SUPERADMIN, UserType.ADMIN, UserType.MANAGER]


def _require_write(current_user: User):
    if current_user.user_type not in _WRITE_ROLES:
        raise HTTPException(status_code=403, detail="Not enough permissions")


@router.get("/receipts", response_model=list[FiscalReceiptResponse])
async def list_fiscal_receipts(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    receipt_status: FiscalReceiptStatus | None = None,
    sale_id: int | None = None,
    skip: int = 0,
    limit: int = 200,
):
    query = select(FiscalReceipt).order_by(FiscalReceipt.id.desc())
    if not is_superadmin(current_user):
        query = query.where(FiscalReceipt.sale_id.in_(scoped_sale_ids(current_user)))
    if receipt_status is not None:
        query = query.where(FiscalReceipt.status == receipt_status)
    if sale_id is not None:
        query = query.where(FiscalReceipt.sale_id == sale_id)
    result = await session.execute(query.offset(skip).limit(limit))
    return result.scalars().all()


@router.post("/receipts/{receipt_id}/retry", response_model=FiscalReceiptResponse)
async def retry_fiscal_receipt(
    receipt_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Fiskalizatsiyani qayta urinish. Integratsiya ulangach real API chaqiradi."""
    _require_write(current_user)
    query = select(FiscalReceipt).where(FiscalReceipt.id == receipt_id)
    if not is_superadmin(current_user):
        query = query.where(FiscalReceipt.sale_id.in_(scoped_sale_ids(current_user)))
    result = await session.execute(query)
    receipt = result.scalar_one_or_none()
    if not receipt:
        raise HTTPException(status_code=404, detail="Fiscal receipt not found")

    service = FiscalService()
    response = await service.fiscalize(receipt)
    receipt.attempts += 1
    if response.get("success"):
        receipt.status = FiscalReceiptStatus.SUCCESS
    receipt.response = str(response)
    await session.commit()
    await session.refresh(receipt)
    return receipt


@router.put("/receipts/{receipt_id}", response_model=FiscalReceiptResponse)
async def update_fiscal_receipt(
    receipt_id: int,
    data: FiscalReceiptManualUpdate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Qo'lda holat kiritish (masalan, fiskal modul o'zi chek bergan bo'lsa)."""
    _require_write(current_user)
    query = select(FiscalReceipt).where(FiscalReceipt.id == receipt_id)
    if not is_superadmin(current_user):
        query = query.where(FiscalReceipt.sale_id.in_(scoped_sale_ids(current_user)))
    result = await session.execute(query)
    receipt = result.scalar_one_or_none()
    if not receipt:
        raise HTTPException(status_code=404, detail="Fiscal receipt not found")

    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(receipt, field, value)

    if data.status is not None:
        sale_result = await session.execute(select(Sale).where(Sale.id == receipt.sale_id))
        sale = sale_result.scalar_one_or_none()
        if sale:
            if data.status == FiscalReceiptStatus.SUCCESS:
                sale.fiscal_status = FiscalStatus.DONE
            elif data.status == FiscalReceiptStatus.FAILED:
                sale.fiscal_status = FiscalStatus.FAILED

    await session.commit()
    await session.refresh(receipt)
    return receipt
