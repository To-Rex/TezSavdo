"""Ta'minotchilar bilan hisob-kitob — 1C O'QIYDIGAN yo'llar (egasining talabi 2026-12-19: «qarzdorlar ro'yxatini 1C
sinxronizatsiya qilib ham olish imkoniyati kerak»).

    GET /api/v1/suppliers/balances      ta'minotchilar va balanslari (qarzdorlik ro'yxati)
    GET /api/v1/suppliers/documents     balansni tashkil qilgan hujjatlar (kirim / qaytarish / to'lov) — solishtirish uchun

Faqat O'QISH. Balansni o'zgartirish — `POST /sync/from-1c`: `STOCK` hujjati sarlavhasi, `SUPPLIER_RETURN`,
`SUPPLIER_PAYMENT` (`apps/customer/supplier_docs.py` — qarz ikki marta hisoblanmaydi).
Ishora hamma joyda BITTA: musbat — kompaniya ta'minotchiga qarzdor, manfiy — ta'minotchi kompaniyaga qarzdor (avans).
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.base.scoping import scope_company
from apps.customer.models import Customer, CustomerBalance, SupplierDocument
from apps.customer.services import DEFAULT_CURRENCY
from apps.user.di import get_current_user_by_token
from apps.user.models import User, UserType
from config.database import get_async_session

router = APIRouter(prefix="/suppliers", tags=["Suppliers"])

# Ta'minotchi qarzi — moliyaviy ma'lumot: 1C kaliti (ADMIN), sinov kaliti (INTEGRATOR) va rahbar rollari. Kassir /
# sotuvchi tokeni bilan ochilmaydi (bu ro'yxatni kengaytirma).
READ_ROLES = {UserType.SUPERADMIN, UserType.ADMIN, UserType.MANAGER, UserType.CEO, UserType.FINANCIST,
              UserType.INTEGRATOR}
WE_OWE, OWES_US = "WE_OWE", "OWES_US"
STATES = ("all", "debt", "advance", "nonzero")
KINDS = ("RECEIPT", "RETURN", "PAYMENT")


def _reader(user: User = Depends(get_current_user_by_token)) -> User:
    if user.user_type not in READ_ROLES:
        raise HTTPException(status_code=403, detail="Ta'minotchi hisob-kitobini ko'rishga ruxsat yo'q")
    return user


class SupplierBalanceRow(BaseModel):
    currency: str = Field(description="Valyuta kodi (UZS, USD …).", examples=["UZS"])
    amount: Decimal = Field(description="Balans shu valyutada: MUSBAT — kompaniya ta'minotchiga qarzdor, MANFIY — "
                                        "ta'minotchi kompaniyaga qarzdor (avans).", examples=[1500000])
    direction: str = Field(description="`WE_OWE` — kompaniya qarzdor; `OWES_US` — ta'minotchi qarzdor.",
                           examples=[WE_OWE])


class SupplierBalanceResponse(BaseModel):
    id: int = Field(description="TezSavdo ichki id si.", examples=[15])
    external_id: Optional[str] = Field(None, description="1C dagi kodi (`CUSTOMER.external_id`).", examples=["1C-C-700"])
    name: str = Field(examples=["MCHJ \"Ta'minot\""])
    phone_number: Optional[str] = Field(None, examples=["+998901112233"])
    balance: Decimal = Field(description="So'mdagi balans (ishora `balances[].amount` bilan bir xil).", examples=[1500000])
    balances: list[SupplierBalanceRow] = Field(
        description="Nol bo'lmagan balanslar valyutalar kesimida (so'm birinchi). Bo'sh — hisob-kitob yopiq.")
    updated_at: Optional[datetime] = Field(None, description="Oxirgi o'zgarish (balans o'zgarsa ham yangilanadi).")


class SupplierDocumentResponse(BaseModel):
    id: int
    kind: str = Field(description="`RECEIPT` — kirim, `RETURN` — ta'minotchiga qaytarish, `PAYMENT` — to'lov.",
                      examples=["RECEIPT"])
    document_id: str = Field(description="Hujjat raqami (1C `document_id` / to'lov `external_id`; dasturning o'z "
                                         "to'lovi — `SP-<raqam>`).", examples=["ПН-000123"])
    supplier_id: int
    supplier_external_id: Optional[str] = Field(None, examples=["1C-C-700"])
    supplier_name: str
    currency: str = Field(examples=["UZS"])
    amount: Decimal = Field(description="Hujjatning ta'minotchi balansiga ta'siri: kirim — musbat (qarz oshdi), "
                                        "qaytarish va to'lov — manfiy (qarz kamaydi). Bekor qilingan hujjatda 0.",
                            examples=[1500000])
    total_amount: Optional[Decimal] = Field(None, description="1C yuborgan hujjat summasi.", examples=[1500000])
    comment: Optional[str] = None
    document_date: Optional[datetime] = None
    source: str = Field(description="`1C` — 1C yuborgan; `APP` — dasturning o'zida kiritilgan to'lov.", examples=["1C"])
    deleted: bool = Field(description="Hujjat bekor qilingan (ta'siri qaytarilgan).", examples=[False])
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


def _direction(amount: Decimal) -> str:
    return WE_OWE if amount > 0 else OWES_US


def _balances(customer: Customer) -> list[SupplierBalanceRow]:
    rows = [(DEFAULT_CURRENCY, Decimal(customer.balance or 0))]
    rows += sorted((b.currency, Decimal(b.amount or 0)) for b in customer.balances if b.currency != DEFAULT_CURRENCY)
    return [SupplierBalanceRow(currency=c, amount=a, direction=_direction(a)) for c, a in rows if a]


def _other(condition):
    """Boshqa valyutadagi balans sharti (so'mdan tashqari — u `customers.balance` da)."""
    return exists().where(CustomerBalance.customer_id == Customer.id, CustomerBalance.currency != DEFAULT_CURRENCY,
                          condition)


@router.get("/balances", response_model=list[SupplierBalanceResponse])
async def supplier_balances(
    state: str = Query("all", description="`all` — hamma ta'minotchi; `debt` — kompaniya qarzdor bo'lganlar; "
                                          "`advance` — ta'minotchi qarzdor (avans berilgan); `nonzero` — balansi "
                                          "nol bo'lmaganlar."),
    search: Optional[str] = Query(None, description="Nom, telefon yoki 1C kodi bo'yicha qidiruv."),
    updated_since: Optional[datetime] = Query(None, description="Faqat shu vaqtdan keyin o'zgarganlar (delta)."),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(_reader),
):
    """**Ta'minotchilar qarzdorligi** — 1C solishtirish / sinxronlash uchun o'qiydi. Har ta'minotchi: 1C kodi, nomi va
    balansi valyutalar kesimida. Ishora: MUSBAT — kompaniya ta'minotchiga qarzdor, MANFIY — ta'minotchi qarzdor.
    Ta'minotchi xaridor ham bo'lsa balans BITTA (ikki tomonlama hisob o'zaro yopilgan). Hech narsa o'zgartirmaydi."""
    if state not in STATES:
        raise HTTPException(status_code=400, detail=f"state: {', '.join(STATES)} dan biri bo'lsin")
    query = scope_company(select(Customer), Customer, user).where(
        Customer.is_supplier.is_(True), Customer.deleted_at.is_(None))
    owe = or_(Customer.balance > 0, _other(CustomerBalance.amount > 0))
    owed = or_(Customer.balance < 0, _other(CustomerBalance.amount < 0))
    if state == "debt":
        query = query.where(owe)
    elif state == "advance":
        query = query.where(owed)
    elif state == "nonzero":
        query = query.where(or_(owe, owed))
    if search and search.strip():
        like = f"%{search.strip()}%"
        query = query.where(or_(Customer.name.ilike(like), Customer.phone_number.ilike(like),
                                Customer.external_id.ilike(like)))
    if updated_since is not None:
        query = query.where(func.coalesce(Customer.updated_at, Customer.created_at) >= updated_since)
    rows = (await session.execute(query.order_by(Customer.id).offset(skip).limit(limit))).scalars().all()
    return [SupplierBalanceResponse(
        id=c.id, external_id=c.external_id, name=c.name, phone_number=c.phone_number,
        balance=Decimal(c.balance or 0), balances=_balances(c), updated_at=c.updated_at or c.created_at,
    ) for c in rows]


@router.get("/documents", response_model=list[SupplierDocumentResponse])
async def supplier_documents(
    supplier_external_id: Optional[str] = Query(None, description="Bitta ta'minotchi (1C kodi)."),
    kind: Optional[str] = Query(None, description="`RECEIPT`, `RETURN` yoki `PAYMENT`."),
    source: Optional[str] = Query(None, description="`1C` yoki `APP` (dasturda kiritilgan to'lovlar)."),
    date_from: Optional[datetime] = Query(None, description="Hujjat sanasi shu vaqtdan (sana yo'q bo'lsa — yozilgan vaqti)."),
    date_to: Optional[datetime] = Query(None, description="Hujjat sanasi shu vaqtgacha (kirmaydi)."),
    updated_since: Optional[datetime] = Query(None, description="Faqat shu vaqtdan keyin o'zgarganlar (delta)."),
    include_deleted: bool = Query(False, description="Bekor qilingan hujjatlar ham (`deleted: true`, `amount: 0`)."),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(_reader),
):
    """**Ta'minotchi hujjatlari** — balansni tashkil qilgan kirim / qaytarish / to'lov hujjatlari (gibrid rejim).
    Faol hujjatlarning `amount` yig'indisi = shu hujjatlar ta'minotchi balansiga yozgan ta'sir; farq chiqsa qaysi
    hujjatda ekanini shu ro'yxatdan topasiz. «1C boshqaradi» rejimida hujjat yuritilmaydi — ro'yxat bo'sh."""
    kind = (kind or "").strip().upper() or None
    if kind and kind not in KINDS:
        raise HTTPException(status_code=400, detail=f"kind: {', '.join(KINDS)} dan biri bo'lsin")
    when = func.coalesce(SupplierDocument.document_date, SupplierDocument.created_at)
    query = scope_company(
        select(SupplierDocument, Customer).join(Customer, Customer.id == SupplierDocument.customer_id), Customer, user)
    if not include_deleted:
        query = query.where(SupplierDocument.deleted_at.is_(None))
    if supplier_external_id and supplier_external_id.strip():
        query = query.where(Customer.external_id == supplier_external_id.strip())
    if kind:
        query = query.where(SupplierDocument.kind == kind)
    if source and source.strip():
        query = query.where(SupplierDocument.source == source.strip().upper())
    if date_from is not None:
        query = query.where(when >= date_from)
    if date_to is not None:
        query = query.where(when < date_to)
    if updated_since is not None:
        query = query.where(func.coalesce(SupplierDocument.updated_at, SupplierDocument.created_at) >= updated_since)
    rows = (await session.execute(query.order_by(SupplierDocument.id).offset(skip).limit(limit))).all()
    return [SupplierDocumentResponse(
        id=d.id, kind=d.kind, document_id=d.document_id, supplier_id=c.id, supplier_external_id=c.external_id,
        supplier_name=c.name, currency=d.currency, amount=Decimal(d.amount or 0), total_amount=d.total_amount,
        comment=d.comment, document_date=d.document_date, source=d.source, deleted=d.deleted_at is not None,
        created_at=d.created_at, updated_at=d.updated_at,
    ) for d, c in rows]
