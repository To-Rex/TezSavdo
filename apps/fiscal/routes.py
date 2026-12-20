from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession

from apps.base.scoping import is_superadmin, scope_sales, scoped_sale_ids
from apps.fiscal.fiscal_service import FiscalService
from apps.fiscal.models import FiscalReceipt, FiscalReceiptStatus
from apps.fiscal import problems
from apps.fiscal.schemas import (FiscalEventsIn, FiscalEventsOut, FiscalReceiptManualUpdate, FiscalReceiptResponse,
                                 FiscalResultIn, OriginalReceipt, PendingReturnLine, PendingReturnOut, ReturnFiscalResponse)
from apps.marking.models import MarkingCode, MarkingCodeStatus
from apps.product.models import Product
from apps.sale.models import RETURN_STATUS_CANCELLED, FiscalStatus, PaymentType, Sale, SaleReturn
from apps.user.di import get_current_user_by_token
from apps.user.models import User, UserType
from config.database import get_async_session
from config.limits import clamp_limit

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
    limit = clamp_limit(limit)
    query = select(FiscalReceipt).order_by(FiscalReceipt.id.desc())
    if not is_superadmin(current_user):
        query = query.where(FiscalReceipt.sale_id.in_(scoped_sale_ids(current_user)))
    if receipt_status is not None:
        query = query.where(FiscalReceipt.status == receipt_status)
    if sale_id is not None:
        query = query.where(FiscalReceipt.sale_id == sale_id)
    rows = (await session.execute(query.offset(skip).limit(limit))).scalars().all()
    # Sotuvning kassa raqami (external_id) ham — kassa o'z yozuvini shu bilan topadi
    ids = {r.sale_id for r in rows}
    ext = dict((await session.execute(
        select(Sale.id, Sale.external_id).where(Sale.id.in_(ids)))).all()) if ids else {}
    out = []
    for r in rows:
        item = FiscalReceiptResponse.model_validate(r)
        item.sale_external_id = ext.get(r.sale_id)
        out.append(item)
    return out


@router.get("/pending", response_model=list[str])
async def pending_fiscal_externals(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    limit: int = 500,
):
    """Kassa uchun: fiskal chek hali kutilayotgan (PENDING) sotuvlarning kassa raqamlari.

    Admin panelda rad etilgan chek «qayta yuborishga» qaytarilsa, u shu ro'yxatga
    tushadi; kassa navbatdagi urinishda ro'yxatni oladi va o'zidagi FAILED yozuvni
    PENDING qilib qayta yuboradi. Faqat o'z kompaniyasi doirasida."""
    limit = clamp_limit(limit)
    query = (select(Sale.external_id).join(FiscalReceipt, FiscalReceipt.sale_id == Sale.id)
             .where(FiscalReceipt.status == FiscalReceiptStatus.PENDING, Sale.deleted_at.is_(None)))
    query = scope_sales(query, current_user)
    rows = (await session.execute(query.order_by(Sale.id.desc()).limit(limit))).scalars().all()
    return [r for r in rows if r]


@router.get("/pending-returns", response_model=list[PendingReturnOut])
async def pending_fiscal_returns(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    limit: int = 200,
):
    """Kassa uchun: fiskal qaytarish cheki hali kutilayotgan (PENDING) qaytarishlar —
    har biri modulga `refund` yuborishga yetarli ma'lumot bilan: asl sotuv chekining
    rekvizitlari (`refundInfo`), qatorlar, naqd/karta, markirovka kodlari.

    Admin panelda rad etilgan qaytarish «qayta yuborishga» qaytarilsa shu yerga tushadi;
    kassa navbatdagi urinishda ro'yxatni oladi. Faqat o'z kompaniyasi doirasida."""
    limit = clamp_limit(limit)
    query = select(SaleReturn).where(SaleReturn.fiscal_status == "PENDING", SaleReturn.deleted_at.is_(None),
                                     SaleReturn.status != RETURN_STATUS_CANCELLED)
    if not is_superadmin(current_user):
        query = query.where(SaleReturn.sale_id.in_(scoped_sale_ids(current_user)))
    query = query.options(selectinload(SaleReturn.items), selectinload(SaleReturn.payments), selectinload(SaleReturn.sale_rel))
    rows = (await session.execute(query.order_by(SaleReturn.id.desc()).limit(limit))).scalars().all()
    if not rows:
        return []
    pids = {i.product_id for r in rows for i in r.items}
    names = dict((await session.execute(select(Product.id, Product.name).where(Product.id.in_(pids)))).all()) if pids else {}
    codes: dict[int, list[str]] = {}
    for sid, code in (await session.execute(
            select(MarkingCode.sale_id, MarkingCode.code)
            .where(MarkingCode.sale_id.in_({r.sale_id for r in rows}), MarkingCode.status == MarkingCodeStatus.RETURNED)
            .order_by(MarkingCode.id))).all():
        codes.setdefault(sid, []).append(code)
    out = []
    for r in rows:
        sale = r.sale_rel
        receipt = sale.fiscal_receipt if sale is not None else None
        original = None
        if receipt is not None and receipt.status == FiscalReceiptStatus.SUCCESS:
            original = OriginalReceipt(terminal_id=receipt.terminal_id, receipt_seq=receipt.receipt_seq,
                                       fiscal_time=receipt.fiscal_time, fiscal_sign=receipt.fiscal_sign)
        cash = sum(float(p.amount) for p in r.payments if p.payment_type == PaymentType.CASH)
        card = sum(float(p.amount) for p in r.payments if p.payment_type not in (PaymentType.CASH, PaymentType.DEBT))
        if not r.payments:
            cash = float(r.total_amount)  # to'lov qatorlari yozilmagan — naqd qaytarilgan deb olinadi
        out.append(PendingReturnOut(
            external_id=r.external_id, sale_external_id=sale.external_id if sale is not None else None,
            sale_receipt=original,
            items=[PendingReturnLine(product_id=i.product_id, name=names.get(i.product_id) or f"№{i.product_id}",
                                     quantity=float(i.quantity), price=float(i.price), amount=float(i.amount),
                                     bundle=getattr(i, "bundle", None))
                   for i in r.items],
            cash=cash, card=card, marking_codes=codes.get(r.sale_id, []),
        ))
    return out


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


# ---------- Kassa fiskal moduli natijasi ----------
_SALE_STATUS = {
    FiscalReceiptStatus.SUCCESS: FiscalStatus.DONE,
    FiscalReceiptStatus.FAILED: FiscalStatus.FAILED,
    FiscalReceiptStatus.PENDING: FiscalStatus.PENDING,
    FiscalReceiptStatus.NOT_REQUIRED: FiscalStatus.NOT_REQUIRED,
}


async def _scoped_sale(session: AsyncSession, current_user: User, external_id: str) -> Sale:
    sale = (await session.execute(
        scope_sales(select(Sale).where(Sale.external_id == external_id.strip()), current_user)
    )).scalar_one_or_none()
    if sale is None:
        raise HTTPException(status_code=404, detail="Sale not found")
    return sale


@router.put("/sales/{external_id}", response_model=FiscalReceiptResponse)
async def report_sale_fiscal(
    external_id: str,
    data: FiscalResultIn,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Kassa fiskal moduli (E-POS Communicator) natijasini sotuvga yozish.

    Kassa `fastSale` javobini shu yerga yuboradi: terminal, chek raqami, fiskal belgi,
    vaqt, QR havola. `status` SUCCESS → sotuv `fiscal_status` DONE, FAILED → FAILED,
    PENDING → PENDING (kassa keyin qayta uriniladi). Yozuv bo'lmasa yaratiladi, bo'lsa
    yangilanadi (idempotent — bir natija ikki marta kelsa ham bitta yozuv). Sotuv
    `external_id` bo'yicha, faqat o'z kompaniyasi doirasida topiladi (404 aks holda).
    """
    sale = await _scoped_sale(session, current_user, external_id)
    receipt = (await session.execute(
        select(FiscalReceipt).where(FiscalReceipt.sale_id == sale.id).order_by(FiscalReceipt.id.desc()).limit(1)
    )).scalar_one_or_none()
    if receipt is None:
        receipt = FiscalReceipt(sale_id=sale.id, status=FiscalReceiptStatus.PENDING)
        session.add(receipt)
    receipt.status = data.status
    for field in ("terminal_id", "receipt_seq", "fiscal_sign", "fiscal_time", "qr_code", "response"):
        value = getattr(data, field)
        if value is not None:
            setattr(receipt, field, value)
    if data.receipt_seq is not None:
        receipt.fiscal_number = data.receipt_seq
    if data.attempts is not None:
        receipt.attempts = max(receipt.attempts or 0, data.attempts)
    else:
        receipt.attempts = (receipt.attempts or 0) + 1
    sale.fiscal_status = _SALE_STATUS[data.status]
    await session.commit()
    await session.refresh(receipt)
    return receipt


@router.get("/sales/{external_id}", response_model=FiscalReceiptResponse)
async def get_sale_fiscal(
    external_id: str,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Sotuvning fiskal chek yozuvi (kassa qayta chop etish / holatni bilish uchun)."""
    sale = await _scoped_sale(session, current_user, external_id)
    receipt = (await session.execute(
        select(FiscalReceipt).where(FiscalReceipt.sale_id == sale.id).order_by(FiscalReceipt.id.desc()).limit(1)
    )).scalar_one_or_none()
    if receipt is None:
        raise HTTPException(status_code=404, detail="Fiscal receipt not found")
    return receipt


@router.put("/returns/{external_id}", response_model=ReturnFiscalResponse)
async def report_return_fiscal(
    external_id: str,
    data: FiscalResultIn,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Qaytarish chekining fiskal natijasi (Communicator `refund`) — qaytarish
    `external_id` bo'yicha, o'z kompaniyasi doirasida. Maydonlar sotuvdagi kabi."""
    ret = (await session.execute(
        select(SaleReturn).where(SaleReturn.external_id == external_id.strip())
        .where(SaleReturn.sale_id.in_(scoped_sale_ids(current_user)) if not is_superadmin(current_user) else True)
    )).scalar_one_or_none()
    if ret is None:
        raise HTTPException(status_code=404, detail="Return not found")
    ret.fiscal_status = _SALE_STATUS[data.status].value
    if data.receipt_seq is not None:
        ret.fiscal_number = data.receipt_seq
    for field, attr in (("terminal_id", "terminal_id"), ("fiscal_sign", "fiscal_sign"),
                        ("fiscal_time", "fiscal_time"), ("qr_code", "qr_code"), ("response", "fiscal_response")):
        value = getattr(data, field)
        if value is not None:
            setattr(ret, attr, value)
    await session.commit()
    await session.refresh(ret)
    return ReturnFiscalResponse(
        return_id=ret.id, external_id=ret.external_id, fiscal_status=ret.fiscal_status,
        fiscal_number=ret.fiscal_number, terminal_id=ret.terminal_id, fiscal_sign=ret.fiscal_sign,
        fiscal_time=ret.fiscal_time, qr_code=ret.qr_code,
    )


@router.post("/events", response_model=FiscalEventsOut)
async def report_fiscal_events(
    data: FiscalEventsIn,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Kassa E-POS (fiskal modul) bilan MUAMMOLARINI va aloqa holatini bildiradi (har qanday rol, o'z tokeni bilan).

    Kassa buni FONDA yuboradi — sotuv kutmaydi: muammoli yozuvlar (`events`: modul javob bermadi, rad etdi, kassa
    yubormadi) va `link` (aloqa bor / yo'q, qachondan beri, nechta chek kutmoqda). `key` bo'yicha idempotent — qayta
    kelgan yozuv yangilanadi. Sotuvga, chek holatiga va urinishlar soniga ta'sir qilmaydi; hali PENDING turgan chekning
    `response` matni sabab bilan to'ldiriladi. Admin panel: «Fiskal cheklar → E-POS muammolari»."""
    from apps.branch.models import Branch
    from apps.device.models import Device
    from config import tenancy

    if not (data.device_name or "").strip() and (data.device_uuid or "").strip():
        # Kassa nomini yubormaydi — «Qurilmalar»dagi nomi olinadi (`POST /devices/checkin` yozgan)
        data.device_name = (await session.execute(
            select(Device.name).where(Device.device_uuid == data.device_uuid.strip()).limit(1))).scalar_one_or_none()
    keys = await problems.ingest(session, current_user, device_uuid=data.device_uuid, device_name=data.device_name,
                                 app_version=data.app_version, events=data.events)
    branch_name = None
    if data.link is not None and current_user.branch_id:
        branch_name = (await session.execute(select(Branch.name).where(Branch.id == current_user.branch_id))).scalar_one_or_none()
    await session.commit()
    if data.link is not None:
        try:      # aloqa holati markaziy bazada — uning xatosi yozilgan muammolarni bekor qilmaydi
            await problems.save_link(tenancy.effective_tenant_id(), current_user, device_uuid=data.device_uuid,
                                     device_name=data.device_name, app_version=data.app_version, link=data.link,
                                     branch_name=branch_name)
        except Exception:  # noqa: BLE001
            pass
    return FiscalEventsOut(saved=len(keys), keys=keys)
