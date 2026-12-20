from datetime import datetime
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Response, status
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

import asyncio
import base64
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
from apps.customer.demographics import resolve_birth_date
from apps.customer.models import Customer, CustomerTransaction, CustomerTransactionType
from apps.customer.control_models import CustomerAccount, CustomerCompanyLink
from apps.customer.history import (
    CustomerHistoryEntry, CustomerSummary, customer_history, customer_summary, parse_kinds,
)
from apps.customer.mobile_service import ensure_account_and_link
from apps.customer import debt
from apps.customer.services import (
    customer_balance_in,
    find_transaction_by_key,
    normalize_idempotency_key,
    record_customer_transaction,
    transaction_fingerprint,
)
from apps.sale.models import Cashbox, Payment, PaymentType, Sale
from apps.sale.schemas import SaleResponse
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
from config import tenancy
from config.database import get_control_session
from config.database import get_async_session
from config.limits import clamp_limit
from config.security import JWT_SECRET_KEY
from config.tasks import spawn
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from pydantic import BaseModel, Field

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
            # Boshqa filial kassasiga jim yozilmaydi (sotuv/qaytarishdagi qoida bilan bir xil):
            # filialli kassir faqat o'z filiali yoki umumiy (filialsiz) kassaga qarz to'lovi oladi
            if current_user.branch_id is not None and cashbox.branch_id != current_user.branch_id:
                own = (await session.execute(
                    select(Branch).where(Branch.id == current_user.branch_id)
                )).scalar_one_or_none()

                def _label(b) -> str:
                    return f"{b.external_id or b.id} ({b.name})" if b is not None else str(current_user.branch_id)

                raise HTTPException(
                    status_code=400,
                    detail=f"cashbox {cashbox.id} ({cashbox.name}) belongs to branch {_label(branch)}, "
                           f"but the payment is for branch {_label(own)}. Use a cashbox of the payment's own branch.",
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


def _onec_credentials(current_user: User, company=None) -> tuple[str, str]:
    """Kompaniya 1C hisobi ustun; bo'sh bo'lsa — foydalanuvchining shaxsiy logini.

    `company` berilishi mumkin: SUPERADMIN joriy tenant kompaniyasi nomidan
    mijoz yaratganda o'z `company_rel`i bo'lmaydi.
    """
    company = company or current_user.company_rel
    login = (getattr(company, "onec_login", "") or "").strip() if company else ""
    password = (getattr(company, "onec_password", "") or "").strip() if company else ""
    if login and password:
        return login, password
    return (current_user.user_1c_login or "", current_user.user_1c_password or "")


def onec_configured(current_user: User, company=None) -> bool:
    """Shu foydalanuvchi/kompaniya uchun 1C sozlanganmi (manzil + login/parol)."""
    company = company or current_user.company_rel
    login, password = _onec_credentials(current_user, company)
    return bool(company is not None and (company.base_url or "").strip() and login and password)


async def create_client_in_1c(
    current_user: User,
    *,
    client_name: str,
    address: str | None = None,
    phone: str | None = None,
    comment: str | None = None,
    company=None,
    kind: str | None = None,
    role: str | None = None,
    is_active: bool | None = None,
    card_number: str | None = None,
    parent_external_id: str | None = None,
    external_id: str | None = None,
    is_supplier: bool | None = None,
    phone_number1: str | None = None,
    gender: str | None = None,
    birth_date=None,
) -> str:
    """Mijozni 1C da ochadi yoki tahrirlaydi va kodini qaytaradi.

    `external_id` berilmasa — `add_client` (yangi mijoz). Berilsa — mavjud
    mijoz `edit_client` orqali tahrirlanadi; body'ga `external_id` qo'shiladi.
    Har qanday muvaffaqiyatsizlikda HTTPException otiladi. So'rovning o'zi API
    loglariga tushadi (fon vazifasi, so'rov uni kutmaydi).

    `kind` (INDIVIDUAL/CORPORATE), `role` (HEAD/MANAGER/STAFF yoki
    CUSTOMER/COURIER/SUPPLIER), `is_active`, `card_number`, `parent_external_id`,
    `is_supplier` (ta'minotchi) — 1C interfeysiga qo'shimcha kalitlar; berilmasa
    yuborilmaydi.
    1C `message="exists"` + `external_id` qaytarsa, bu xato emas — mavjud kod
    qaytariladi, chaqiruvchi uni lokal mijozga biriktiradi.
    """
    company = company or current_user.company_rel
    if company is None or not (company.base_url or "").strip():
        raise HTTPException(
            status_code=400,
            detail="Kompaniya uchun 1C manzili (base_url) sozlanmagan",
        )
    login_1c, password_1c = _onec_credentials(current_user, company)
    if not login_1c or not password_1c:
        raise HTTPException(
            status_code=400,
            detail="1C login/parol sozlanmagan (kompaniya yoki foydalanuvchi hisobida)",
        )

    base = (company.base_url or "").strip().rstrip("/")
    if not base.lower().startswith(("http://", "https://")):
        base = "http://" + base
    request_external_id = _norm_code(external_id) if external_id else None
    target_path = (ONEC_EDIT_CLIENT_PATH if request_external_id
                   else ONEC_ADD_CLIENT_PATH)
    target_url = f"{base}/{target_path}"
    note = "edit_client" if request_external_id else "add_client"
    # 1C interfeysi: name, phone_number, address, comment, qr_kod.
    # Har bir maydon bitta nom bilan yuboriladi (dublikat eski nomlar olib tashlangan).
    name_clean = client_name.strip()
    phone_clean = (phone or "").strip()
    body = {
        "name": name_clean,
        "phone_number": phone_clean,
        "address": (address or "").strip(),
        "comment": (comment or "").strip(),
        "qr_kod": "",
    }
    if request_external_id:
        body["external_id"] = request_external_id
    if kind:
        body["kind"] = str(kind).strip().upper()
    if role:
        body["role"] = str(role).strip().upper()
    if is_active is not None:
        body["is_active"] = bool(is_active)
    if card_number:
        body["card_number"] = str(card_number).strip()
    if parent_external_id:
        body["parent_external_id"] = str(parent_external_id).strip()
    if is_supplier is not None:
        body["is_supplier"] = bool(is_supplier)
    if phone_number1 and str(phone_number1).strip():
        body["phone_number1"] = str(phone_number1).strip()   # qo'shimcha telefon — faqat aloqa
    if gender:
        body["gender"] = str(gender).strip().upper()          # MALE | FEMALE (1C bilmasa e'tiborsiz qoldiradi)
    if birth_date:
        body["birth_date"] = birth_date.isoformat() if hasattr(birth_date, "isoformat") else str(birth_date)
    onec_company_id = (getattr(company, "onec_id", "") or "").strip()
    if onec_company_id:
        # 1C HTTP xizmati tashkilotni shu kod bo'yicha ajratadi (eski nomlar ham qo'shiladi)
        body["organization_id"] = onec_company_id
        body["company_id"] = onec_company_id

    started = time.perf_counter()
    http_method = "PATCH" if request_external_id else "POST"
    try:
        async with AsyncClient(timeout=ONEC_TIMEOUT) as client:
            send = client.patch if request_external_id else client.post
            resp = await send(
                target_url,
                json=body,
                headers={
                    "Authorization": _basic_auth_header(login_1c, password_1c),
                    "Content-Type": "application/json",
                },
            )
    except Exception as e:
        spawn(api_log.log_outgoing(
            method=http_method, url=target_url, status_code=None,
            duration_ms=(time.perf_counter() - started) * 1000,
            request_body=body, error=str(e)[:300], note=note,
        ))
        raise HTTPException(
            status_code=502, detail=f"1C javob bermadi ({target_url}): {str(e)[:200]}"
        )

    spawn(api_log.log_outgoing(
        method=http_method, url=target_url, status_code=resp.status_code,
        duration_ms=(time.perf_counter() - started) * 1000,
        request_body=body, response_body=resp.text, note=note,
    ))

    # Javobni HTTP statusdan oldin o'qiymiz: 1C "exists" holatida HTTP 400
    # bilan ham JSON qaytarishi mumkin — undagi external_id mavjud kod.
    answer = None
    try:
        answer = resp.json()
    except Exception:
        answer = None

    response_external_id = None
    if isinstance(answer, dict):
        # 1C javobdagi kod turli nomlarda kelishi mumkin — hammasini sinaymiz
        response_external_id = _norm_code(
            answer.get("external_id") or answer.get("code") or answer.get("kod")
            or answer.get("client_id") or answer.get("id") or answer.get("Код")
        )
        if answer.get("error"):
            # 1C "kontragent mavjud" deb javob berishi mumkin: bu xato emas —
            # mavjud kontragentning kodi qaytadi, uni lokal mijozga biriktiramiz.
            # Misol: {"error":"Bu kontragent mavjud! phone_number: ...",
            #         "message":"exists","external_id":"67"}
            message = str(answer.get("message") or "").strip().lower()
            error_text = str(answer.get("error") or "").strip().lower()
            already_exists = (
                message in ("exists", "existing", "already_exists", "already exists")
                or any(marker in error_text for marker in
                       ("mavjud", "существ", "уже есть", "already exists", "already_exists"))
            )
            if already_exists and response_external_id:
                # Tahrirlashda boshqa kod qaytsa — telefon boshqa kontragentga
                # tegishli; uni joriy mijozga biriktirmaymiz.
                if (request_external_id
                        and response_external_id != request_external_id):
                    raise HTTPException(
                        status_code=400,
                        detail=(f"1C: telefon boshqa kontragentga tegishli "
                                f"(kod {response_external_id})"),
                    )
                return response_external_id
            if resp.status_code < 400:
                raise HTTPException(status_code=400, detail=f"1C rad etdi: {answer['error']}")

    if resp.status_code >= 400:
        raise HTTPException(
            status_code=502,
            detail=f"1C xatosi (HTTP {resp.status_code}): {resp.text[:300]}",
        )
    if not isinstance(answer, dict):
        raise HTTPException(
            status_code=502, detail=f"1C javobi JSON emas: {resp.text[:300]}"
        )
    if not response_external_id:
        # edit_client ba'zi 1C bazalarida kodni qaytarmaydi — so'ralgan kodni
        # muvaffaqiyatli tahrir sifatida qaytaramiz.
        if request_external_id:
            return request_external_id
        raise HTTPException(
            status_code=502,
            detail=f"1C mijoz kodini qaytarmadi: {str(answer)[:300]}",
        )
    return response_external_id


async def delete_client_in_1c(
    current_user: User,
    *,
    external_id: str,
    company=None,
) -> None:
    """1C da mavjud mijozni `delete_client` (DELETE) orqali o'chiradi.

    Body'da `external_id` yuboriladi. 1C "topilmadi" desa — allaqachon
    o'chirilgan deb muvaffaqiyat hisoblanadi. Boshqa xatolarda HTTPException.
    """
    company = company or current_user.company_rel
    if company is None or not (company.base_url or "").strip():
        raise HTTPException(
            status_code=400,
            detail="Kompaniya uchun 1C manzili (base_url) sozlanmagan",
        )
    login_1c, password_1c = _onec_credentials(current_user, company)
    if not login_1c or not password_1c:
        raise HTTPException(
            status_code=400,
            detail="1C login/parol sozlanmagan (kompaniya yoki foydalanuvchi hisobida)",
        )
    code = _norm_code(external_id)
    if not code:
        raise HTTPException(status_code=400, detail="1C mijoz kodi berilmagan")

    base = (company.base_url or "").strip().rstrip("/")
    if not base.lower().startswith(("http://", "https://")):
        base = "http://" + base
    target_url = f"{base}/{ONEC_DELETE_CLIENT_PATH}"
    body = {"external_id": code}
    onec_company_id = (getattr(company, "onec_id", "") or "").strip()
    if onec_company_id:
        body["organization_id"] = onec_company_id
        body["company_id"] = onec_company_id

    started = time.perf_counter()
    try:
        async with AsyncClient(timeout=ONEC_TIMEOUT) as client:
            resp = await client.request(
                "DELETE",
                target_url,
                json=body,
                headers={
                    "Authorization": _basic_auth_header(login_1c, password_1c),
                    "Content-Type": "application/json",
                },
            )
    except Exception as e:
        spawn(api_log.log_outgoing(
            method="DELETE", url=target_url, status_code=None,
            duration_ms=(time.perf_counter() - started) * 1000,
            request_body=body, error=str(e)[:300], note="delete_client",
        ))
        raise HTTPException(
            status_code=502, detail=f"1C javob bermadi ({target_url}): {str(e)[:200]}"
        )

    spawn(api_log.log_outgoing(
        method="DELETE", url=target_url, status_code=resp.status_code,
        duration_ms=(time.perf_counter() - started) * 1000,
        request_body=body, response_body=resp.text, note="delete_client",
    ))

    answer = None
    try:
        answer = resp.json()
    except Exception:
        answer = None
    if isinstance(answer, dict) and answer.get("error"):
        error_text = str(answer.get("error") or "").strip().lower()
        already_gone = any(marker in error_text for marker in
                           ("topilmadi", "не найден", "not found", "mavjud emas"))
        if already_gone:
            return
        if resp.status_code < 400:
            raise HTTPException(status_code=400, detail=f"1C rad etdi: {answer['error']}")
    if resp.status_code >= 400:
        raise HTTPException(
            status_code=502,
            detail=f"1C xatosi (HTTP {resp.status_code}): {resp.text[:300]}",
        )


@router.post("/", response_model=CustomerResponse, status_code=status.HTTP_201_CREATED)
async def create_customer(
    data: CustomerCreate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    _require_write(current_user)
    payload = data.model_dump()
    client_comment = (payload.pop("comment", None) or "").strip()
    kind = (payload.pop("kind", None) or "INDIVIDUAL")
    kind = str(kind).strip().upper()
    if kind not in ("INDIVIDUAL", "CORPORATE"):
        kind = "INDIVIDUAL"
    link_role = "HEAD" if kind == "CORPORATE" else None
    payload["company_id"] = bind_company(current_user, payload.get("company_id"))
    payload["phone_number"] = _blank_to_none(payload.get("phone_number"))
    payload["phone_number1"] = _blank_to_none(payload.get("phone_number1"))
    payload["card_number"] = _blank_to_none(payload.get("card_number"))
    payload["external_id"] = _norm_code(payload.get("external_id"))
    # Ta'minotchi bayrog'i: berilmasa yangi mijozda false, mavjudida o'zgarmaydi
    supplier_flag = payload.pop("is_supplier", None)
    payload["is_supplier"] = bool(supplier_flag)
    # Jinsi/yoshi: `age` saqlanmaydi — tug'ilgan sanaga aylanadi (aniq sana ustun)
    try:
        payload["birth_date"] = resolve_birth_date(payload.get("birth_date"), payload.pop("age", None))
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))

    # Kompaniyada 1C sozlangan bo'lsa — mijoz avval 1C da ochiladi va
    # o'sha kod bilan yoziladi. Kod allaqachon berilgan bo'lsa (1C dan
    # kelgan yozuv) yoki 1C sozlanmagan bo'lsa — avvalgidek ishlaydi.
    if payload.get("external_id") is None and onec_configured(current_user):
        payload["external_id"] = await create_client_in_1c(
            current_user,
            client_name=payload["name"],
            address=payload.get("address"),
            phone=payload.get("phone_number"),
            comment=client_comment or "TezSavdo orqali yaratildi",
            kind=kind,
            role=link_role or "CUSTOMER",
            is_active=True,
            card_number=payload.get("card_number"),
            is_supplier=payload["is_supplier"],
            phone_number1=payload.get("phone_number1"),
            gender=payload.get("gender"),
            birth_date=payload.get("birth_date"),
        )
        existing = (await session.execute(
            select(Customer).where(Customer.external_id == payload["external_id"])
        )).scalar_one_or_none()
        if existing is not None:
            # 1C shu kodni qayta berdi — dublikat o'rniga mavjudini yangilaymiz
            for field in ("name", "phone_number", "phone_number1", "card_number", "address", "gender", "birth_date"):
                value = payload.get(field)
                if value:
                    setattr(existing, field, value)
            if supplier_flag is not None:
                existing.is_supplier = bool(supplier_flag)
            existing.deleted_at = None
            await session.commit()
            await session.refresh(existing)
            spawn(ensure_account_and_link(
                existing.phone_number or "", tenancy.current_tenant_id() or 0,
                existing.id, existing.name, role=link_role, kind=kind,
                gender=existing.gender, birth_date=existing.birth_date))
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
    # Telefon berilgan bo'lsa — global mobil hisob ochiladi; keyin mijoz shu
    # raqam bilan ilovaga kira oladi. Fon'da: xato bo'lsa ham POS buzilmaydi.
    spawn(ensure_account_and_link(
        customer.phone_number or "", tenancy.current_tenant_id() or 0,
        customer.id, customer.name, role=link_role, kind=kind,
        gender=customer.gender, birth_date=customer.birth_date))
    return customer


_QR_TTL_SECONDS = 60
_qr_signer = URLSafeTimedSerializer(JWT_SECRET_KEY, salt="customer-qr")


class AttachByQr(BaseModel):
    qr_payload: str = Field(min_length=10, max_length=500)


# Kassa javob sarlavhasida natija: kassir «yangi mijoz qo'shildi» / «mavjud mijoz tanlandi» ni ko'radi.
ATTACH_RESULT_HEADER = "X-Attach-Result"


async def attach_account(session: AsyncSession, tenant_id: int, account, user: User, linked_ids: list[int],
                         *, branch_id: Optional[int] = None, company=None,
                         comment: str = "TezSavdo kassa: QR orqali biriktirildi") -> tuple[Customer, str]:
    """Global hisobni kompaniya mijoziga bog'laydi: bog'langan → telefon → yangi (1C sozlangan bo'lsa avval 1C da).

    Mantiq QR kassa (`attach_customer_by_qr`) va admin panelidagi «Tasdiqlash» tugmasi uchun BITTA yo'l.
    `linked_ids` — hisobning shu kompaniyadagi faol bog'lanishlari (markaziy bazadan, chaqiruvchi oladi).
    `company` — kompaniya yozuvi (berilmasa `user.company_rel` dan; admin yo'li o'z sessiyasidan beradi —
    detached foydalanuvchida lazy-load bo'lmasin). `comment` — 1C dagi mijoz izohi. Commit — chaqiruvchida.
    Qaytadi: (mijoz, natija) — `EXISTING` / `LINKED` / `CREATED`."""
    phone, account_name = account.phone, account.name
    kind = account.kind or "INDIVIDUAL"
    customer = None
    result = "EXISTING"
    if linked_ids:
        customer = (await session.execute(
            select(Customer).where(Customer.id.in_(linked_ids), Customer.deleted_at.is_(None))
            .order_by(Customer.id)
        )).scalars().first()
    if customer is None:
        result = "LINKED"
        digits = phone.lstrip("+")
        customer = (await session.execute(
            select(Customer).where(
                Customer.phone_number.in_([phone, digits]),
                Customer.deleted_at.is_(None),
            ).order_by(Customer.id)
        )).scalars().first()
    if customer is None:
        result = "CREATED"
        name = (account_name or "").strip() or "Mijoz"
        external_id = None
        if onec_configured(user, company):
            external_id = await create_client_in_1c(
                user, client_name=name, phone=phone, comment=comment, kind=kind, company=company,
                role="HEAD" if kind == "CORPORATE" else "CUSTOMER", is_active=True,
            )
            customer = (await session.execute(
                select(Customer).where(Customer.external_id == external_id)
            )).scalar_one_or_none()
            if customer is not None:          # 1C shu kodni qayta berdi — mavjudini tiklaymiz
                customer.deleted_at = None
                customer.phone_number = customer.phone_number or phone
        if customer is None:
            customer = Customer(name=name, phone_number=phone, company_id=tenant_id, external_id=external_id)
            session.add(customer)
        await session.flush()
    # Global hisob ↔ kompaniya bog'lanishi (idempotent; nom snapshot yangilanadi).
    # Filial — mijoz ilovasida sukut do'kon sifatida eslab qolinadi.
    await ensure_account_and_link(phone, tenant_id, customer.id, customer.name, branch_id=branch_id)
    return customer, result


@router.post("/attach-by-qr", response_model=CustomerResponse)
async def attach_customer_by_qr(
    data: AttachByQr,
    response: Response,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Kassa skanerladi: mijozning QR'i → global hisob → shu kompaniyaga bog'lash.

    QR imzolangan va 60 soniya muddatli — eski skrinshot bilan qayta ishlatib
    bo'lmaydi. Bog'lanish idempotent: mijoz kompaniyada bor bo'lsa o'shani
    qaytaradi, yo'q bo'lsa ochadi. Korporativ hisoblar ham shu yo'l bilan
    bog'lanadi (kind saqlanadi).

    Mijoz qidirish tartibi: (1) shu hisobning kompaniyadagi faol bog'lanishi;
    (2) telefon bo'yicha (bir nechta bo'lsa — eng eskisi, 500 emas); (3) yo'q bo'lsa
    yangi mijoz — kompaniyada 1C sozlangan bo'lsa avval 1C da ochiladi (oddiy
    `POST /customers/` kabi), 1C kodi bilan yoziladi. Natija `X-Attach-Result`
    sarlavhasida: `EXISTING` (allaqachon bog'langan), `LINKED` (kompaniyada bor edi,
    endi hisobga bog'landi), `CREATED` (yangi mijoz).

    Kompaniya «do'konda tasdiqlash» ni yoqqan bo'lsa (Telegram bot / alohida ilovada yangi odam darhol mijoz bo'lmaydi)
    aynan shu skan ro'yxatdan o'tishni yakunlaydi: mijoz shu yerda ochiladi, keyin `signup_confirm.confirmed_at_till`
    kutayotgan so'rovni yopadi va mijozga botda xabar beradi. Javob va sarlavha o'zgarmagan (`CREATED`)."""
    _require_write(current_user)
    try:
        info = _qr_signer.loads(data.qr_payload.strip(), max_age=_QR_TTL_SECONDS)
        account_id = int(info.get("a") or 0)
    except (BadSignature, SignatureExpired, TypeError, ValueError, AttributeError):
        raise HTTPException(
            status_code=400, detail="QR eskirgan yoki noto'g'ri — mijoz QR'ni qayta yaratsin")
    if account_id <= 0:
        raise HTTPException(status_code=400, detail="QR noto'g'ri")
    tid = tenancy.current_tenant_id()
    if tid is None:
        raise HTTPException(status_code=400, detail="Kompaniya aniqlanmadi")
    async with tenancy.control_session() as control:
        account = await control.get(CustomerAccount, account_id)
        if account is None or account.status != "ACTIVE":
            raise HTTPException(status_code=404, detail="Mijoz topilmadi yoki bloklangan")
        linked_ids = (await control.execute(
            select(CustomerCompanyLink.customer_id).where(
                CustomerCompanyLink.account_id == account_id,
                CustomerCompanyLink.tenant_id == tid,
                CustomerCompanyLink.status == "ACTIVE",
            ).order_by(CustomerCompanyLink.id.desc())
        )).scalars().all()

    customer, result = await attach_account(session, tid, account, current_user, list(linked_ids),
                                           branch_id=current_user.branch_id)
    await session.commit()
    await session.refresh(customer)
    # Bu odam botda / alohida ilovada do'konda tasdiq kutayotgan bo'lsa (`signup_confirm`): so'rov yopiladi va botga
    # «tasdiqlandi» xabari boradi — fon vazifasi, xatosi kassa javobini buzmaydi.
    from apps.customer import signup_confirm
    spawn(signup_confirm.confirmed_at_till(tid, account_id, customer.id, by=signup_confirm.actor_name(current_user),
                                           branch_id=current_user.branch_id))
    response.headers[ATTACH_RESULT_HEADER] = result
    return customer


ONEC_ADD_CLIENT_PATH = "hs/api/Orders/add_client"
ONEC_EDIT_CLIENT_PATH = "hs/api/Orders/edit_client"
ONEC_DELETE_CLIENT_PATH = "hs/api/Orders/delete_client"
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
    """Mijozni avval 1C da ochadi, so'ng TezSavdo ga o'sha kod bilan yozadi.

    1C manzili foydalanuvchi kompaniyasidan (`companies.base_url`), Basic
    auth esa foydalanuvchining 1C login/paroli bilan olinadi — ya'ni kim
    yuborsa, o'sha kompaniyaning 1C bazasida ochiladi.

    1C xato qaytarsa mijoz **yaratilmaydi** — ikkala tizimda ham yozuv
    paydo bo'lmaydi. Muvaffaqiyatda esa 1C bergan `external_id` bilan
    yoziladi, shuning uchun keyingi sotuvlar to'g'ri bog'lanadi.
    """
    _require_write(current_user)

    kind = (data.kind or "INDIVIDUAL").strip().upper()
    if kind not in ("INDIVIDUAL", "CORPORATE"):
        kind = "INDIVIDUAL"
    link_role = "HEAD" if kind == "CORPORATE" else None
    external_id = await create_client_in_1c(
        current_user,
        client_name=data.client_name,
        address=data.address,
        phone=data.phone,
        comment=data.comment,
        kind=kind,
        role=link_role or "CUSTOMER",
        is_active=True,
        card_number=data.card_number,
        is_supplier=bool(data.is_supplier),
        phone_number1=data.phone_number1,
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
            is_supplier=bool(data.is_supplier),
            phone_number1=_blank_to_none(data.phone_number1),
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
        if data.phone_number1 is not None:
            customer.phone_number1 = _blank_to_none(data.phone_number1)
        if data.is_supplier is not None:
            customer.is_supplier = bool(data.is_supplier)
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
    spawn(ensure_account_and_link(
        customer.phone_number or "", tenancy.current_tenant_id() or 0,
        customer.id, customer.name, role=link_role, kind=kind))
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
    limit = clamp_limit(limit)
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
    # `age` yoki `birth_date` yuborilsa — tug'ilgan sana yangilanadi (ikkalasi bo'sh — tozalanadi)
    if "age" in payload or "birth_date" in payload:
        try:
            payload["birth_date"] = resolve_birth_date(payload.get("birth_date"), payload.pop("age", None))
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))
    for field, value in payload.items():
        setattr(customer, field, value)
    await session.commit()
    await session.refresh(customer)
    if customer.phone_number:
        spawn(ensure_account_and_link(
            customer.phone_number, tenancy.current_tenant_id() or 0,
            customer.id, customer.name,
            gender=customer.gender if "gender" in payload else None,
            birth_date=customer.birth_date if "birth_date" in payload else None))
    return customer


@router.delete("/{customer_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_customer(
    customer_id: int,
    session: AsyncSession = Depends(get_async_session),
    control: AsyncSession = Depends(get_control_session),
    current_user: User = Depends(get_current_user_by_token),
):
    if current_user.user_type != UserType.SUPERADMIN:
        raise HTTPException(status_code=403, detail="Only superadmin can delete customers")
    result = await session.execute(select(Customer).where(Customer.id == customer_id))
    customer = result.scalar_one_or_none()
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")
    if customer.deleted_at is not None:
        return

    tid = tenancy.current_tenant_id()
    if customer.external_id and tid is not None:
        from apps.company.models import Company
        company = await session.get(Company, tid)
        if company is not None:
            try:
                if onec_configured(current_user, company):
                    await delete_client_in_1c(
                        current_user, external_id=customer.external_id, company=company)
            except HTTPException:
                raise
            except Exception as e:  # noqa: BLE001
                raise HTTPException(
                    status_code=502,
                    detail=f"1C: mijozni o'chirishda xato: {str(e)[:200]}",
                )

    # Soft delete — tranzaksiya tarixi saqlanadi, POS tombstone oladi
    customer.deleted_at = datetime.now()
    await session.commit()

    if tid is not None:
        try:
            from apps.customer.control_models import CustomerCompanyLink
            links = (await control.execute(
                select(CustomerCompanyLink).where(
                    CustomerCompanyLink.tenant_id == tid,
                    CustomerCompanyLink.customer_id == customer_id,
                )
            )).scalars().all()
            changed = False
            for link in links:
                if link.status != "INACTIVE":
                    link.status = "INACTIVE"
                    changed = True
            if changed:
                await control.commit()
        except Exception:  # noqa: BLE001
            pass


# ---------- Transactions ----------
def _idempotency_key(header_value: str | None, body_value: str | None) -> str | None:
    """Kalit sarlavhadan yoki tanadan; ikkalasi ham kelsa bir xil bo'lishi shart."""
    try:
        from_header = normalize_idempotency_key(header_value)
        from_body = normalize_idempotency_key(body_value)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if from_header and from_body and from_header != from_body:
        raise HTTPException(status_code=400, detail="Idempotency-Key invalid: header and body differ")
    return from_header or from_body


async def _debt_guard(session: AsyncSession, customer: Customer, amount, currency) -> Decimal:
    """B01: PAYMENT summasi musbat, 2 xona, qolgan qarzdan oshmaydi (`apps/customer/debt.py`)."""
    await debt.check_debt_collection(session, customer, amount, currency)
    return debt.collection_amount(amount)


async def _transaction_result(session: AsyncSession, transaction, customer: Customer, operation: str):
    """POST javobi: tranzaksiya + amal holati + mijozning yangilangan balansi + server vaqti.
    (ORM obyektiga faqat javob uchun atributlar qo'yiladi — bazaga yozilmaydi.)"""
    transaction.operation = operation
    transaction.balance_after = await customer_balance_in(session, customer, transaction.currency)
    transaction.server_time = datetime.now()
    return transaction


async def _replay_by_key(session, key: str, fingerprint: str, customer: Customer, response: Response):
    """Kalit avval ishlatilgan: tana bir xil — avvalgi natija (200), boshqa — 409."""
    existing = await find_transaction_by_key(session, key)
    if existing is None:
        return None
    if existing.customer_id != customer.id or existing.idempotency_hash != fingerprint:
        raise HTTPException(
            status_code=409,
            detail="Idempotency-Key already used with a different request (same key, different body)",
        )
    response.status_code = status.HTTP_200_OK
    return await _transaction_result(session, existing, customer, "REPLAYED")


@router.post(
    "/transactions",
    response_model=CustomerTransactionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_customer_transaction(
    data: CustomerTransactionCreate,
    response: Response,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    idempotency_key: str | None = Header(
        None, alias="Idempotency-Key",
        description="Idempotentlik kaliti (1–100 belgi, masalan UUID). Tanadagi `idempotency_key` bilan teng kuchli; "
                    "qayta yuborishda XUDDI SHU kalit: bir xil tana → avvalgi natija (200, REPLAYED), boshqa tana → 409.",
    ),
):
    """Mijoz balansi harakati — odatda qarz to'lovi (PAYMENT). Operator (`cashier_id`) va vaqt server tomonidan.

    **Idempotentlik** (`Idempotency-Key` sarlavhasi yoki `idempotency_key` tanada): bir kalit + bir xil tana →
    avvalgi tranzaksiya (HTTP 200, `operation: REPLAYED`, ikkinchi pul yozuvi yo'q); bir kalit + boshqa tana →
    409 IDEMPOTENCY_CONFLICT; parallel bir xil so'rovlar — mijoz qatori qulflanadi, bitta yozuv. Timeoutdan keyin
    natija: xuddi shu kalit bilan qayta yuborish yoki `GET /customers/transactions/by-key/{key}`. Kalit tranzaksiya
    bilan birga cheksiz saqlanadi. Kalitsiz so'rov — avvalgidek (eski kassa).

    **Filial qoidasi:** `cashbox_id` filialli kassirning o'z filiali kassasi yoki umumiy (filialsiz) kassa bo'lishi
    shart — boshqa filial kassasi 400 CASHBOX_BRANCH_MISMATCH; begona kompaniya/yo'q kassa 400 CASHBOX_NOT_FOUND.
    Berilmasa kassir filialidagi YAGONA kassa olinadi; kalitli PAYMENT'da kassa aniqlanmasa 400 CASHBOX_REQUIRED
    (kalitsiz eski so'rovda avvalgidek kassasiz yoziladi).

    **Qarz chegarasi (PAYMENT):** summa musbat va 2 xona (422 AMOUNT_INVALID); mijozning shu valyutadagi qolgan qarzi
    (`−balance`) dan oshmasin — 409 DEBT_EXCEEDED; qarz yo'q yoki mijoz haqdor — 409 NO_OUTSTANDING_DEBT (avans
    yaratilmaydi). `error.details`: `outstanding_debt`, `requested_amount`, `currency`. Tekshiruv mijoz qulfi ostida —
    parallel undirishlardan faqat qarzga sig'gani o'tadi; kalit bilan qayta yuborilgan muvaffaqiyatli so'rov rad
    etilmaydi (avval replay).

    **Hisob (PAYMENT):** kassa faol bo'lsin (400 PAYMENT_ACCOUNT_INACTIVE); kassa turi (`cashboxes.type`) bo'lsa
    `payment_type` undan olinadi, yuborilgani mos kelmasa 400 PAYMENT_TYPE_MISMATCH (CARD kassaga CASH deb yozilmaydi).

    Javob: tranzaksiya (`id`, `external_id` = TX-{id}), `operation`, `balance_after` (mijozning shu valyutadagi
    yangilangan balansi: musbat — haqdor, manfiy — qarzdor), `server_time`, `branch_id`, `cashier_id`/`cashier_name`.
    """
    _require_write(current_user)
    key = _idempotency_key(idempotency_key, data.idempotency_key)
    result = await session.execute(
        select(Customer).where(Customer.id == data.customer_id).with_for_update()
    )
    customer = result.scalar_one_or_none()
    if not customer or not company_ok(current_user, customer.company_id):
        raise HTTPException(status_code=404, detail="Customer not found")

    payload = data.model_dump()
    payload.pop("customer_id", None)  # mijoz obyekt sifatida beriladi
    payload.pop("idempotency_key", None)
    # Boshqa valyutada to'lov maydonlari — faqat yuborilganda: yubormagan (eski) so'rovning izi avvalgidek qoladi,
    # shunda deploydan oldin boshlangan qayta urinish ham o'z kaliti bilan topiladi (409 bo'lmaydi).
    received = {name: payload.pop(name, None) for name in ("received_currency", "received_amount", "received_rate")}
    if received["received_currency"] not in (None, "") or received["received_amount"] is not None:
        from apps.currency import money as currency_money
        try:
            received["received_currency"] = currency_money.normalize(received["received_currency"])
        except currency_money.CurrencyError as e:
            raise HTTPException(status_code=400, detail={"code": "CURRENCY_INVALID", "message": f"received_currency: {e}"})
        if received["received_amount"] is None:
            raise HTTPException(status_code=400, detail={
                "code": "CURRENCY_INVALID", "message": "received_currency bilan received_amount ham yuborilsin"})
        payload.update(received)
    # So'rov izi — kelgan ko'rinishida (kassa aniqlanishidan oldin), kalit bilan birga saqlanadi
    fingerprint = transaction_fingerprint(customer_id=data.customer_id, **payload) if key else None
    if key:
        # Mijoz qulfi ostida: parallel kelgan ikkinchi so'rov birinchisi commit qilgach shu yerda topadi
        replay = await _replay_by_key(session, key, fingerprint, customer, response)
        if replay is not None:
            return replay

    payload["cashbox_id"] = await _resolve_cashbox(
        session, payload.get("cashbox_id"), current_user
    )
    if key and payload["cashbox_id"] is None and data.transaction_type == CustomerTransactionType.PAYMENT:
        raise HTTPException(status_code=400, detail="Cashbox required for a debt payment")
    if data.transaction_type == CustomerTransactionType.PAYMENT:
        # B02: hisob haqiqati — faol kassa, to'lov turi kassa turidan (mos kelmasa rad)
        payload["cashbox_id"], payload["payment_type"] = await debt.resolve_payment_account(
            session, payload["cashbox_id"], payload.get("payment_type"))
        # B01: undirish qolgan qarzdan oshmasin — mijoz qulfi ostida, yozuv bilan bitta tranzaksiyada
        payload["amount"] = await _debt_guard(session, customer, data.amount, payload.get("currency"))

    # Tranzaksiya + balans (UZS va multivalyuta) + PAYMENT bo'lsa 1C navbati —
    # admin panel bilan bir xil yo'l (apps/customer/services.py)
    transaction = await record_customer_transaction(
        session, customer, company_id=current_user.company_id,
        idempotency_key=key, idempotency_hash=fingerprint, cashier_id=current_user.id, **payload,
    )

    try:
        await session.commit()
    except IntegrityError:
        # Unikal kalit indeksi: xuddi shu kalit boshqa yo'ldan (boshqa mijoz / qulfsiz raqobat) yozilgan
        await session.rollback()
        if key:
            customer = (await session.execute(select(Customer).where(Customer.id == data.customer_id))).scalar_one()
            replay = await _replay_by_key(session, key, fingerprint, customer, response)
            if replay is not None:
                return replay
        raise
    await session.refresh(transaction)
    await session.refresh(customer)
    response.status_code = status.HTTP_201_CREATED
    return await _transaction_result(session, transaction, customer, "CREATED")


async def _transaction_for_user(session: AsyncSession, transaction, current_user: User):
    if transaction is None:
        raise HTTPException(status_code=404, detail="Transaction not found")
    customer = (await session.execute(
        select(Customer).where(Customer.id == transaction.customer_id)
    )).scalar_one_or_none()
    if customer is None or not company_ok(current_user, customer.company_id):
        raise HTTPException(status_code=404, detail="Transaction not found")
    return transaction


@router.get("/transactions/by-key/{key}", response_model=CustomerTransactionResponse)
async def get_transaction_by_key(
    key: str,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Timeoutdan keyin natijani tekshirish: shu `Idempotency-Key` bilan yozilgan tranzaksiya.
    404 TRANSACTION_NOT_FOUND — bu kalit bilan hech narsa yozilmagan (so'rov serverga yetmagan):
    klient xuddi shu kalit bilan qayta yuborishi xavfsiz. Faqat o'z kompaniyasi mijozlari."""
    transaction = await find_transaction_by_key(session, key.strip())
    return await _transaction_for_user(session, transaction, current_user)


@router.get("/transactions/{transaction_id}", response_model=CustomerTransactionResponse)
async def get_transaction(
    transaction_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Bitta tranzaksiya id bo'yicha (javobdagi `id`; `external_id` = TX-{id}). Faqat o'z kompaniyasi mijozlari."""
    transaction = (await session.execute(
        select(CustomerTransaction).where(CustomerTransaction.id == transaction_id)
    )).scalar_one_or_none()
    return await _transaction_for_user(session, transaction, current_user)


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
    limit = clamp_limit(limit)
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
    sales = result.scalars().all()
    # Har qatorda `returned_quantity` — kassa xarid tarixida qaytarilganini ko'rsatadi
    from apps.sale.services import returned_by_sale_product

    returned = await returned_by_sale_product(session, [s.id for s in sales])
    for sale in sales:
        for item in sale.items:
            item.returned_quantity = returned.get((sale.id, item.product_id), Decimal("0"))
    return sales


@router.get("/{customer_id}/summary", response_model=CustomerSummary)
async def get_customer_summary(
    customer_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Mijoz haqida umumiy ma'lumot — kassadagi mijoz kartasining boshi: aloqa (telefonlar, manzil),
    1C kodi, ta'minotchi/korporativ belgilari, balans (qarz / haqdorlik), kashbek bonusi va hamma vaqt
    bo'yicha yig'indilar: xaridlar (soni, jami, qarzga olingani, birinchi/oxirgi), qaytarishlar
    (soni, jami, qarzdan ayirilgani), qarz to'lovlari (soni, jami, oxirgisi). Tarix — `/history`."""
    customer = (await session.execute(
        select(Customer).where(Customer.id == customer_id)
    )).scalar_one_or_none()
    if not customer or not company_ok(current_user, customer.company_id):
        raise HTTPException(status_code=404, detail="Customer not found")
    return await customer_summary(session, customer, scope_sale=lambda q: scope_sales(q, current_user))


@router.get("/{customer_id}/history", response_model=list[CustomerHistoryEntry])
async def list_customer_history(
    customer_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    kinds: str | None = None,
    has_debt: bool | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    skip: int = 0,
    limit: int = 100,
):
    """Mijozning hamma harakatlari bitta ro'yxatda, yangisi birinchi: xaridlar (`SALE`, qatorlarida
    keyin qaytarilgan miqdor bilan), qaytarishlar (`RETURN` — qarzdan ayirilgani / pul berilgani) va
    qarz to'lovlari (`PAYMENT`). Kassadagi «Xaridlar tarixi» shu yerdan oladi.

    `kinds` — vergul bilan: `SALE,RETURN,PAYMENT` (berilmasa hammasi); `has_debt` faqat xaridlarga
    (true — nasiya, false — to'liq to'langan); `date_from`/`date_to`; `skip`/`limit` birlashgan ro'yxatga.
    """
    limit = clamp_limit(limit)
    customer = (await session.execute(
        select(Customer).where(Customer.id == customer_id)
    )).scalar_one_or_none()
    if not customer or not company_ok(current_user, customer.company_id):
        raise HTTPException(status_code=404, detail="Customer not found")
    try:
        wanted = parse_kinds(kinds)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return await customer_history(
        session, customer_id, kinds=wanted, has_debt=has_debt, date_from=date_from, date_to=date_to,
        skip=skip, limit=limit, scope_sale=lambda q: scope_sales(q, current_user),
    )


@router.get("/{customer_id}/transactions", response_model=list[CustomerTransactionResponse])
async def list_customer_transactions(
    customer_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    skip: int = 0,
    limit: int = 200,
):
    limit = clamp_limit(limit)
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
