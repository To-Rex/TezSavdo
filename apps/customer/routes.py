from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, status
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

import asyncio
import base64
import json
import time

from apps.api_log import service as api_log

from apps.base.scoping import (
    bind_company,
    check_company_field,
    company_ok,
    is_superadmin,
    scope_company,
    scope_sales,
)
from apps.branch.models import Branch
from apps.customer.models import Customer, CustomerTransaction, CustomerTransactionType
from apps.customer.services import DEFAULT_CURRENCY, apply_customer_balance
from apps.sale.models import Cashbox, Payment, PaymentType, Sale
from apps.sale.schemas import SaleResponse
from apps.sync.models import SyncEntityType, SyncOperation, SyncQueue, SyncStatus
from apps.customer.schemas import (
    CustomerCreate,
    CustomerResponse,
    CustomerTransactionCreate,
    CustomerTransactionResponse,
    CustomerUpdate,
    CustomerVia1CCreate,
)
from apps.sync.services import _blank_to_none, _norm_code
from apps.user.di import get_current_user_by_token
from apps.user.models import User, UserType
from config.database import get_async_session

router = APIRouter(
    prefix="/customers",
    tags=["Customers"],
)

_WRITE_ROLES = [
    UserType.SUPERADMIN,
    UserType.ADMIN,
    UserType.MANAGER,
    UserType.CASHIER,
    UserType.SALESMAN,
]


def _require_write(current_user: User):
    if current_user.user_type not in _WRITE_ROLES:
        raise HTTPException(status_code=403, detail="Not enough permissions")


async def _resolve_cashbox(
    session: AsyncSession, cashbox_id: int | None, current_user: User
) -> int | None:
    """Kassa: berilgani tekshiriladi, berilmasa kassir filialidagi
    YAGONA kassa olinadi (bir nechta bo'lsa taxmin qilinmaydi)."""
    if cashbox_id is not None:
        cashbox = (await session.execute(
            select(Cashbox).where(Cashbox.id == cashbox_id, Cashbox.deleted_at.is_(None))
        )).scalar_one_or_none()
        if cashbox is None:
            raise HTTPException(
                status_code=400, detail=f"Cashboxes not found: [{cashbox_id}]"
            )
        if not is_superadmin(current_user) and cashbox.branch_id is not None:
            branch = (await session.execute(
                select(Branch).where(Branch.id == cashbox.branch_id)
            )).scalar_one_or_none()
            if branch is not None and not company_ok(current_user, branch.company_id):
                raise HTTPException(
                    status_code=400, detail=f"Cashboxes not found: [{cashbox_id}]"
                )
        return cashbox_id

    if current_user.branch_id is None:
        return None
    candidates = [
        r[0] for r in (await session.execute(
            select(Cashbox.id).where(
                Cashbox.branch_id == current_user.branch_id,
                Cashbox.deleted_at.is_(None),
            ).limit(2)
        )).all()
    ]
    return candidates[0] if len(candidates) == 1 else None


async def _cashbox_external_id(
    session: AsyncSession, cashbox_id: int | None
) -> str | None:
    if cashbox_id is None:
        return None
    row = (await session.execute(
        select(Cashbox.external_id).where(Cashbox.id == cashbox_id)
    )).first()
    return row[0] if row else None


def _tx_balance_delta(tx_type: CustomerTransactionType, amount: Decimal) -> Decimal:
    # SALE — qarz oshadi (balans kamayadi), PAYMENT/RETURN/BONUS — balans oshadi
    if tx_type == CustomerTransactionType.SALE:
        return -amount
    if tx_type in (
        CustomerTransactionType.PAYMENT,
        CustomerTransactionType.RETURN,
        CustomerTransactionType.BONUS,
    ):
        return amount
    return amount  # CORRECTION: ishorasi bilan beriladi


def onec_configured(current_user: User) -> bool:
    """Shu foydalanuvchi uchun 1C sozlanganmi (kompaniya manzili + login/parol)."""
    company = current_user.company_rel
    return bool(
        company is not None
        and (company.base_url or "").strip()
        and current_user.user_1c_login
        and current_user.user_1c_password
    )


async def create_client_in_1c(
    current_user: User,
    *,
    client_name: str,
    address: str | None = None,
    phone: str | None = None,
    comment: str | None = None,
) -> str:
    """Mijozni 1C da ochadi va u bergan `external_id` ni qaytaradi.

    Har qanday muvaffaqiyatsizlikda HTTPException otiladi — chaqiruvchi
    bazaga hech narsa yozmasligi kerak. So'rovning o'zi API loglariga
    tushadi (fon vazifasi, so'rov uni kutmaydi).
    """
    company = current_user.company_rel
    if company is None or not (company.base_url or "").strip():
        raise HTTPException(
            status_code=400,
            detail="Kompaniya uchun 1C manzili (base_url) sozlanmagan",
        )
    if not current_user.user_1c_login or not current_user.user_1c_password:
        raise HTTPException(
            status_code=400,
            detail="Foydalanuvchi uchun 1C login/parol sozlanmagan",
        )

    target_url = f"{company.base_url.rstrip('/')}/{ONEC_ADD_CLIENT_PATH}"
    body = {
        "client_name": client_name.strip(),
        "address": (address or "").strip(),
        "phone": (phone or "").strip(),
        "comment": (comment or "").strip(),
    }

    started = time.perf_counter()
    try:
        async with AsyncClient(timeout=ONEC_TIMEOUT) as client:
            resp = await client.post(
                target_url,
                json=body,
                headers={
                    "Authorization": _basic_auth_header(
                        current_user.user_1c_login, current_user.user_1c_password
                    ),
                    "Content-Type": "application/json",
                },
            )
    except Exception as e:
        asyncio.create_task(api_log.log_outgoing(
            method="POST", url=target_url, status_code=None,
            duration_ms=(time.perf_counter() - started) * 1000,
            request_body=body, error=str(e)[:300], note="add_client",
        ))
        raise HTTPException(
            status_code=502, detail=f"1C javob bermadi ({target_url}): {str(e)[:200]}"
        )

    asyncio.create_task(api_log.log_outgoing(
        method="POST", url=target_url, status_code=resp.status_code,
        duration_ms=(time.perf_counter() - started) * 1000,
        request_body=body, response_body=resp.text, note="add_client",
    ))

    if resp.status_code >= 400:
        raise HTTPException(
            status_code=502,
            detail=f"1C xatosi (HTTP {resp.status_code}): {resp.text[:300]}",
        )
    try:
        answer = resp.json()
    except Exception:
        raise HTTPException(
            status_code=502, detail=f"1C javobi JSON emas: {resp.text[:300]}"
        )
    if answer.get("error"):
        raise HTTPException(status_code=400, detail=f"1C rad etdi: {answer['error']}")

    external_id = _norm_code(answer.get("external_id"))
    if not external_id:
        raise HTTPException(
            status_code=502,
            detail=f"1C external_id qaytarmadi: {str(answer)[:300]}",
        )
    return external_id


@router.post("/", response_model=CustomerResponse, status_code=status.HTTP_201_CREATED)
async def create_customer(
    data: CustomerCreate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    _require_write(current_user)
    payload = data.model_dump()
    payload["company_id"] = bind_company(current_user, payload.get("company_id"))
    payload["phone_number"] = _blank_to_none(payload.get("phone_number"))
    payload["card_number"] = _blank_to_none(payload.get("card_number"))
    payload["external_id"] = _norm_code(payload.get("external_id"))

    # Kompaniyada 1C sozlangan bo'lsa — mijoz avval 1C da ochiladi va
    # o'sha kod bilan yoziladi. Kod allaqachon berilgan bo'lsa (1C dan
    # kelgan yozuv) yoki 1C sozlanmagan bo'lsa — avvalgidek ishlaydi.
    if payload.get("external_id") is None and onec_configured(current_user):
        payload["external_id"] = await create_client_in_1c(
            current_user,
            client_name=payload["name"],
            address=payload.get("address"),
            phone=payload.get("phone_number"),
            comment="MXSell orqali yaratildi",
        )
        existing = (await session.execute(
            select(Customer).where(Customer.external_id == payload["external_id"])
        )).scalar_one_or_none()
        if existing is not None:
            # 1C shu kodni qayta berdi — dublikat o'rniga mavjudini yangilaymiz
            for field in ("name", "phone_number", "card_number", "address"):
                value = payload.get(field)
                if value:
                    setattr(existing, field, value)
            existing.deleted_at = None
            await session.commit()
            await session.refresh(existing)
            return existing

    customer = Customer(**payload)
    session.add(customer)
    try:
        await session.commit()
    except IntegrityError as e:
        await session.rollback()
        raise HTTPException(
            status_code=400, detail=f"Mijozni saqlashda ziddiyat: {str(e.orig)[:200]}"
        )
    await session.refresh(customer)
    return customer


ONEC_ADD_CLIENT_PATH = "hs/api/Orders/add_client"
ONEC_TIMEOUT = 30.0


def _basic_auth_header(login: str, password: str) -> str:
    return "Basic " + base64.b64encode(f"{login}:{password}".encode()).decode()


@router.post(
    "/via-1c", response_model=CustomerResponse, status_code=status.HTTP_201_CREATED
)
async def create_customer_via_1c(
    data: CustomerVia1CCreate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Mijozni avval 1C da ochadi, so'ng MXSell ga o'sha kod bilan yozadi.

    1C manzili foydalanuvchi kompaniyasidan (`companies.base_url`), Basic
    auth esa foydalanuvchining 1C login/paroli bilan olinadi — ya'ni kim
    yuborsa, o'sha kompaniyaning 1C bazasida ochiladi.

    1C xato qaytarsa mijoz **yaratilmaydi** — ikkala tizimda ham yozuv
    paydo bo'lmaydi. Muvaffaqiyatda esa 1C bergan `external_id` bilan
    yoziladi, shuning uchun keyingi sotuvlar to'g'ri bog'lanadi.
    """
    _require_write(current_user)

    external_id = await create_client_in_1c(
        current_user,
        client_name=data.client_name,
        address=data.address,
        phone=data.phone,
        comment=data.comment,
    )

    # 1C bergan kod bilan yozamiz; shu kod allaqachon bo'lsa — yangilaymiz
    customer = (await session.execute(
        select(Customer).where(Customer.external_id == external_id)
    )).scalar_one_or_none()

    phone = _blank_to_none(data.phone)
    card = _blank_to_none(data.card_number)
    address = _blank_to_none(data.address)

    if customer is None:
        customer = Customer(
            external_id=external_id,
            name=data.client_name.strip(),
            phone_number=phone,
            card_number=card,
            address=address,
            company_id=current_user.company_id,
        )
        session.add(customer)
    else:
        if not company_ok(current_user, customer.company_id):
            raise HTTPException(
                status_code=400,
                detail=f"'{external_id}' kodli mijoz boshqa kompaniyaga tegishli",
            )
        customer.name = data.client_name.strip()
        customer.phone_number = phone or customer.phone_number
        customer.card_number = card or customer.card_number
        customer.address = address or customer.address
        customer.deleted_at = None

    try:
        await session.commit()
    except IntegrityError as e:
        await session.rollback()
        raise HTTPException(
            status_code=400,
            detail=f"Mijozni saqlashda ziddiyat: {str(e.orig)[:200]}",
        )
    await session.refresh(customer)
    return customer


@router.get("/", response_model=list[CustomerResponse])
async def list_customers(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    search: str | None = None,
    phone: str | None = None,
    card_number: str | None = None,
    skip: int = 0,
    limit: int = 100,
):
    query = scope_company(
        select(Customer).where(Customer.deleted_at.is_(None)), Customer, current_user
    )
    if search:
        query = query.where(Customer.name.ilike(f"%{search}%"))
    if phone:
        query = query.where(Customer.phone_number == phone)
    if card_number:
        query = query.where(Customer.card_number == card_number)
    result = await session.execute(query.offset(skip).limit(limit))
    return result.scalars().all()


@router.get("/{customer_id}", response_model=CustomerResponse)
async def get_customer(
    customer_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    result = await session.execute(select(Customer).where(Customer.id == customer_id))
    customer = result.scalar_one_or_none()
    if not customer or not company_ok(current_user, customer.company_id):
        raise HTTPException(status_code=404, detail="Customer not found")
    return customer


@router.put("/{customer_id}", response_model=CustomerResponse)
async def update_customer(
    customer_id: int,
    data: CustomerUpdate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    _require_write(current_user)
    result = await session.execute(select(Customer).where(Customer.id == customer_id))
    customer = result.scalar_one_or_none()
    if not customer or not company_ok(current_user, customer.company_id):
        raise HTTPException(status_code=404, detail="Customer not found")
    payload = data.model_dump(exclude_unset=True)
    check_company_field(current_user, payload)
    for field, value in payload.items():
        setattr(customer, field, value)
    await session.commit()
    await session.refresh(customer)
    return customer


@router.delete("/{customer_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_customer(
    customer_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    if current_user.user_type != UserType.SUPERADMIN:
        raise HTTPException(status_code=403, detail="Only superadmin can delete customers")
    result = await session.execute(select(Customer).where(Customer.id == customer_id))
    customer = result.scalar_one_or_none()
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")
    # Soft delete — tranzaksiya tarixi saqlanadi, POS tombstone oladi
    customer.deleted_at = datetime.now()
    await session.commit()


# ---------- Transactions ----------
@router.post(
    "/transactions",
    response_model=CustomerTransactionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_customer_transaction(
    data: CustomerTransactionCreate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    _require_write(current_user)
    result = await session.execute(
        select(Customer).where(Customer.id == data.customer_id).with_for_update()
    )
    customer = result.scalar_one_or_none()
    if not customer or not company_ok(current_user, customer.company_id):
        raise HTTPException(status_code=404, detail="Customer not found")

    payload = data.model_dump()
    payload["currency"] = (payload.get("currency") or DEFAULT_CURRENCY).strip().upper()
    payload["cashbox_id"] = await _resolve_cashbox(
        session, payload.get("cashbox_id"), current_user
    )

    transaction = CustomerTransaction(**payload)
    session.add(transaction)

    # Balans: eski `balance` (UZS) va multivalyuta jadvali birga yangilanadi
    await apply_customer_balance(
        session,
        customer,
        _tx_balance_delta(data.transaction_type, data.amount),
        payload["currency"],
    )
    await session.flush()

    # Qarz to'lovi 1C ga ham yetkaziladi (sotuv/qaytarish kabi)
    if data.transaction_type == CustomerTransactionType.PAYMENT:
        cashbox_code = await _cashbox_external_id(session, transaction.cashbox_id)
        session.add(
            SyncQueue(
                entity_type=SyncEntityType.PAYMENT,
                entity_id=transaction.id,
                external_id=f"TX-{transaction.id}",
                operation=SyncOperation.CREATE,
                payload=json.dumps(
                    {
                        "external_id": f"TX-{transaction.id}",
                        "customer_id": customer.id,
                        "customer_external_id": customer.external_id,
                        "amount": str(transaction.amount),
                        "currency": transaction.currency,
                        "payment_type": transaction.payment_type,
                        "cashbox_id": transaction.cashbox_id,
                        "cashbox_external_id": cashbox_code,
                        "note": transaction.note,
                        "paid_at": transaction.created_at.isoformat()
                        if transaction.created_at
                        else None,
                    },
                    ensure_ascii=False,
                ),
                status=SyncStatus.PENDING,
                company_id=customer.company_id or current_user.company_id,
            )
        )

    await session.commit()
    await session.refresh(transaction)
    return transaction


@router.get("/{customer_id}/sales", response_model=list[SaleResponse])
async def list_customer_sales(
    customer_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    has_debt: bool | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    skip: int = 0,
    limit: int = 100,
):
    """Mijoz nima sotib olgan: tovarlari, sanasi va qarzga olganmi.

    Har sotuvda `items[]` (nima olgan), `sold_at` (qachon), `payments[]`
    hamda `debt_amount` / `paid_amount` — ya'ni qancha qarzga qolgani
    darrov ko'rinadi. `has_debt=true` — faqat nasiya xaridlar.
    """
    customer = (await session.execute(
        select(Customer).where(Customer.id == customer_id)
    )).scalar_one_or_none()
    if not customer or not company_ok(current_user, customer.company_id):
        raise HTTPException(status_code=404, detail="Customer not found")

    query = scope_sales(
        select(Sale)
        .options(selectinload(Sale.items), selectinload(Sale.payments))
        .where(Sale.customer_id == customer_id)
        .order_by(Sale.id.desc()),
        current_user,
    )
    if has_debt is not None:
        debt_exists = (
            select(Payment.id)
            .where(Payment.sale_id == Sale.id, Payment.payment_type == PaymentType.DEBT)
            .exists()
        )
        query = query.where(debt_exists if has_debt else ~debt_exists)
    if date_from is not None:
        query = query.where(Sale.created_at >= date_from)
    if date_to is not None:
        query = query.where(Sale.created_at <= date_to)

    result = await session.execute(query.offset(skip).limit(limit))
    return result.scalars().all()


@router.get("/{customer_id}/transactions", response_model=list[CustomerTransactionResponse])
async def list_customer_transactions(
    customer_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    skip: int = 0,
    limit: int = 200,
):
    owner = await session.execute(select(Customer).where(Customer.id == customer_id))
    customer = owner.scalar_one_or_none()
    if not customer or not company_ok(current_user, customer.company_id):
        raise HTTPException(status_code=404, detail="Customer not found")
    result = await session.execute(
        select(CustomerTransaction)
        .where(CustomerTransaction.customer_id == customer_id)
        .order_by(CustomerTransaction.id.desc())
        .offset(skip)
        .limit(limit)
    )
    return result.scalars().all()
