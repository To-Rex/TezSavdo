"""Nasiya savdo servisi: tariflar, nasiya sotuv (shartnoma + grafik) va to'lovlar.

Barcha moliyaviy oqimlar mavjud yadro orqali ketadi:
  * sotuv — `create_sale_idempotent` (qoldiq, mijoz qarzi, kassa, 1C SALE navbati);
  * to'lov — `record_customer_transaction` (PAYMENT, mijoz balansi, 1C PAYMENT navbati).
Nasiya moduli ularning ustiga shartnoma, to'lov grafigi va tarif ma'lumotlarini yozadi.
"""
from __future__ import annotations

import json
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Optional
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.branch.models import Branch
from apps.customer import debt
from apps.customer.models import Customer, CustomerTransactionType
from apps.customer.services import record_customer_transaction
from apps.nasiya import calc
from apps.nasiya.models import (
    CreditTariff,
    InstallmentContract,
    InstallmentPayment,
    InstallmentSchedule,
)
from apps.product.bundles import shop_prices
from apps.product.models import Product
from apps.sale.models import Cashbox, PaymentType, Sale, SaleItem, SaleStatus
from apps.sale.schemas import PaymentCreate, SaleCreate, SaleItemCreate
from apps.sale.services import create_sale_idempotent
from apps.sync import gate
from apps.sync.models import SyncEntityType, SyncOperation, SyncQueue, SyncStatus
from apps.user.models import User
from apps.warehouse.models import Warehouse

Q2 = Decimal("0.01")


def _err(status: int, code: str, message: str, **details) -> HTTPException:
    return HTTPException(status_code=status, detail={
        "code": code, "message": message,
        "details": {k: v for k, v in details.items() if v is not None},
    })


def role_of(user: Optional[User]) -> str:
    return str(getattr(getattr(user, "user_type", None), "value", "") or "")


#: Nasiya bo'yicha yozish huquqi (panel va mobil API) — tashqi savdo yozuv rollari bilan bir qator
WRITE_ROLES = {"SUPERADMIN", "ADMIN", "MANAGER", "CEO", "SALESMAN"}


def can_write(user: Optional[User]) -> bool:
    return bool(user is not None and role_of(user) in WRITE_ROLES)


def _iso(value: Any) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat(timespec="seconds")
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


# =============================================================== tariflar
async def list_tariffs(session: AsyncSession, *, include_inactive: bool = False) -> list[CreditTariff]:
    q = select(CreditTariff).where(CreditTariff.deleted_at.is_(None))
    if not include_inactive:
        q = q.where(CreditTariff.is_active.is_(True))
    return list((await session.execute(q.order_by(CreditTariff.name, CreditTariff.id))).scalars().all())


async def save_tariff(session: AsyncSession, payload: dict, *, tariff_id: int | None = None) -> CreditTariff:
    name = str(payload.get("name") or "").strip()
    if not name:
        raise _err(400, "TARIFF_NAME_REQUIRED", "Tarif nomi majburiy")
    try:
        percent = calc.normalize_percent(payload.get("percent"))
        months = calc.normalize_months(payload.get("months"))
    except ValueError as exc:
        raise _err(400, "TARIFF_INVALID", str(exc))
    external_id = (payload.get("external_id") or "").strip() or None
    if external_id:
        clash = (await session.execute(
            select(CreditTariff).where(CreditTariff.external_id == external_id,
                                       CreditTariff.id != (tariff_id or 0))
        )).scalar_one_or_none()
        if clash is not None:
            raise _err(409, "TARIFF_EXTERNAL_ID_TAKEN", f"external_id {external_id} allaqachon mavjud")
    tariff = None
    if tariff_id is not None:
        tariff = (await session.execute(
            select(CreditTariff).where(CreditTariff.id == tariff_id, CreditTariff.deleted_at.is_(None))
        )).scalar_one_or_none()
        if tariff is None:
            raise _err(404, "TARIFF_NOT_FOUND", "Tarif topilmadi")
    if tariff is None:
        tariff = CreditTariff()
        session.add(tariff)
    tariff.name = name[:120]
    tariff.percent = percent
    tariff.months = months
    tariff.external_id = external_id
    tariff.is_active = bool(payload.get("is_active", True))
    await session.flush()
    return tariff


async def deactivate_tariff(session: AsyncSession, tariff_id: int) -> CreditTariff:
    tariff = (await session.execute(
        select(CreditTariff).where(CreditTariff.id == tariff_id, CreditTariff.deleted_at.is_(None))
    )).scalar_one_or_none()
    if tariff is None:
        raise _err(404, "TARIFF_NOT_FOUND", "Tarif topilmadi")
    tariff.is_active = False
    tariff.deleted_at = datetime.now()
    await session.flush()
    return tariff


def tariff_out(t: CreditTariff) -> dict:
    return {
        "id": t.id, "name": t.name, "external_id": t.external_id,
        "percent": float(Decimal(t.percent or 0)), "months": int(t.months or 1),
        "is_active": bool(t.is_active),
    }


# =============================================================== yordamchilar
async def _base_lines(session: AsyncSession, raw_items: list[dict], *, company_id: int | None,
                      branch_id: int | None) -> list[dict]:
    """Tovar qatorlariga asosiy narxni qo'shadi: qatorda berilgan bo'lsa shu, aks holda do'kon narxi."""
    if not raw_items:
        raise _err(400, "ITEMS_REQUIRED", "Kamida bitta tovar qatori kerak")
    ids = {int(it["product_id"]) for it in raw_items}
    products = {p.id: p for p in (await session.execute(
        select(Product).where(Product.id.in_(ids), Product.deleted_at.is_(None))
    )).scalars().all()}
    missing = sorted(ids - set(products))
    if missing:
        raise _err(400, "PRODUCT_NOT_FOUND", f"Tovarlar topilmadi: {missing}", product_ids=missing)
    need_prices = {int(it["product_id"]) for it in raw_items if it.get("price") in (None, "")}
    prices = await shop_prices(session, need_prices, company_id=company_id, branch_id=branch_id) if need_prices else {}
    lines: list[dict] = []
    for it in raw_items:
        pid = int(it["product_id"])
        given = it.get("price")
        base_price = Decimal(str(given)) if given not in (None, "") else prices.get(pid)
        if base_price is None or Decimal(str(base_price)) <= 0:
            raise _err(400, "PRICE_NOT_FOUND", f"Tovar narxi topilmadi (#{pid})", product_id=pid)
        lines.append({
            "product_id": pid,
            "quantity": it.get("quantity"),
            "base_price": base_price,
            "name": products[pid].name,
            "external_id": products[pid].external_id,
            "unit": products[pid].unit,
        })
    return lines


async def _resolve_tariff(session: AsyncSession, tariff_id: int | None, override_percent: Any,
                          override_months: Any) -> tuple[CreditTariff | None, Decimal, int]:
    tariff = None
    if tariff_id is not None:
        tariff = (await session.execute(
            select(CreditTariff).where(CreditTariff.id == tariff_id, CreditTariff.deleted_at.is_(None))
        )).scalar_one_or_none()
        if tariff is None:
            raise _err(404, "TARIFF_NOT_FOUND", "Tarif topilmadi")
    try:
        percent = calc.effective_percent(override_percent,
                                         tariff.percent if tariff is not None else Decimal("0"))
        raw_months = override_months if override_months not in (None, "") else (
            tariff.months if tariff is not None else None)
        if raw_months in (None, ""):
            raise ValueError("oylar soni yoki tarif kerak")
        months = calc.normalize_months(raw_months)
    except ValueError as exc:
        raise _err(400, "INSTALLMENT_INVALID", str(exc))
    return tariff, percent, months


def _initial_payments(raw_payments: list[dict], *, default_cashbox_id: int | None) -> tuple[list[dict], Decimal]:
    out: list[dict] = []
    total = Decimal("0")
    for raw in raw_payments or []:
        ptype_raw = str(raw.get("payment_type") or "CASH").strip().upper()
        if ptype_raw == PaymentType.DEBT.value:
            raise _err(400, "INSTALLMENT_PAYMENT_INVALID",
                       "Boshlang'ich to'lovda DEBT qatori bo'lmaydi — qolgan qism avtomatik nasiyaga ketadi")
        try:
            ptype = PaymentType(ptype_raw)
        except ValueError:
            raise _err(400, "INSTALLMENT_PAYMENT_INVALID", f"To'lov turi noto'g'ri: {ptype_raw}")
        try:
            amount = calc.q2(raw.get("amount"))
        except Exception:  # noqa: BLE001
            raise _err(400, "INSTALLMENT_PAYMENT_INVALID", "To'lov summasi noto'g'ri")
        if amount <= 0:
            raise _err(400, "INSTALLMENT_PAYMENT_INVALID", "To'lov summasi 0 dan katta bo'lsin")
        total += amount
        out.append({"payment_type": ptype, "amount": amount,
                    "cashbox_id": raw.get("cashbox_id") if raw.get("cashbox_id") is not None else default_cashbox_id})
    return out, calc.q2(total)


async def preview_contract(session: AsyncSession, payload: dict, *, company_id: int | None,
                           branch_id: int | None) -> dict:
    """Sotuvni saqlamasdan hisob-kitob (tovar narxlari, jami, boshlang'ich to'lov, grafik)."""
    tariff, percent, months = await _resolve_tariff(
        session, payload.get("tariff_id"), payload.get("percent"), payload.get("months"))
    use_branch = payload.get("branch_id") or branch_id
    raw_items = [dict(it) for it in payload.get("items") or []]
    lines = await _base_lines(session, raw_items, company_id=company_id, branch_id=use_branch)
    try:
        recalculated = calc.recalc_items(lines, percent)
    except ValueError as exc:
        raise _err(400, "INSTALLMENT_INVALID", str(exc))
    total = recalculated["total"]
    _payments, paid = _initial_payments(payload.get("payments") or [], default_cashbox_id=payload.get("cashbox_id"))
    if paid > total:
        raise _err(400, "PAYMENT_EXCEEDS_TOTAL", "Boshlang'ich to'lov jamidan katta")
    financed = calc.q2(total - paid)
    first_date = payload.get("first_payment_date")
    if not isinstance(first_date, date):
        try:
            first_date = date.fromisoformat(str(first_date))
        except Exception:  # noqa: BLE001
            raise _err(400, "INSTALLMENT_INVALID", "Birinchi to'lov sanasi kerak")
    schedule = None
    if financed > 0:
        try:
            schedule = calc.build_schedule(financed, months, first_date)
        except (ValueError, KeyError) as exc:
            raise _err(400, "INSTALLMENT_INVALID", str(exc))
    return {
        "tariff": tariff_out(tariff) if tariff else None,
        "percent": float(percent),
        "months": months,
        "lines": [{
            "product_id": line["product_id"], "name": line.get("name"),
            "quantity": float(line["quantity"]), "base_price": float(line["base_price"]),
            "price": float(line["price"]), "amount": float(line["amount"]),
        } for line in recalculated["lines"]],
        "total_amount": float(total),
        "paid_amount": float(paid),
        "financed_amount": float(financed),
        "monthly_amount": float(schedule["monthly_amount"]) if schedule else 0.0,
        "first_payment_date": _iso(payload.get("first_payment_date")),
        "end_date": _iso(schedule["end_date"]) if schedule else None,
        "schedule": [{
            "seq": row["seq"], "due_date": _iso(row["due_date"]), "amount": float(row["amount"]),
            "paid_amount": 0.0, "status": "PENDING",
        } for row in (schedule["rows"] if schedule else [])],
    }


def _contract_queue_payload(contract: InstallmentContract, sale: Sale, customer: Customer,
                            lines: list[dict], schedule_rows: list[dict], branch: Branch | None) -> dict:
    return {
        "external_id": contract.external_id,
        "sale_external_id": sale.external_id,
        "customer_id": customer.id,
        "customer_external_id": customer.external_id,
        "branch_id": contract.branch_id,
        "branch_external_id": branch.external_id if branch is not None else None,
        "tariff_id": contract.tariff_id,
        "tariff_name": contract.tariff_name,
        "percent": str(Decimal(contract.percent or 0).quantize(Q2)),
        "months": int(contract.months or 1),
        "total_amount": str(Decimal(contract.total_amount).quantize(Q2)),
        "paid_amount": str(Decimal(contract.paid_amount).quantize(Q2)),
        "financed_amount": str(Decimal(contract.financed_amount).quantize(Q2)),
        "monthly_amount": str(Decimal(contract.monthly_amount).quantize(Q2)),
        "first_payment_date": _iso(contract.first_payment_date),
        "end_date": _iso(contract.end_date),
        "comment": contract.comment,
        "items": [{
            "product_id": line["product_id"], "product_external_id": line.get("external_id"),
            "name": line.get("name"), "unit": line.get("unit"),
            "quantity": str(line["quantity"]), "base_price": str(Decimal(line["base_price"]).quantize(Q2)),
            "price": str(Decimal(line["price"]).quantize(Q2)),
            "amount": str(Decimal(line["amount"]).quantize(Q2)),
        } for line in lines],
        "schedule": [{
            "seq": row["seq"], "due_date": _iso(row["due_date"]),
            "amount": str(Decimal(row["amount"]).quantize(Q2)),
        } for row in schedule_rows],
    }


async def create_contract(session: AsyncSession, payload: dict, actor: User, *,
                          company_id: int | None) -> tuple[InstallmentContract, bool]:
    """Nasiya sotuvini bitta tranzaksiyada yozadi: sotuv + qarz + shartnoma + grafik + 1C navbat.

    `external_id` (shartnoma) yoki `sale_external_id` bo'yicha idempotent — qayta yuborilsa
    mavjud shartnoma qaytadi, ikkinchi sotuv yaratilmaydi. Chaqiruvchi commit qiladi.
    """
    contract_ext = (payload.get("external_id") or "").strip() or None
    sale_ext = (payload.get("sale_external_id") or "").strip() or None
    if contract_ext:
        existing = (await session.execute(
            select(InstallmentContract).where(InstallmentContract.external_id == contract_ext)
        )).scalar_one_or_none()
        if existing is not None:
            return existing, False
    if sale_ext:
        existing_sale = (await session.execute(
            select(Sale).where(Sale.external_id == sale_ext)
        )).scalar_one_or_none()
        if existing_sale is not None:
            existing = (await session.execute(
                select(InstallmentContract).where(InstallmentContract.sale_id == existing_sale.id)
            )).scalar_one_or_none()
            if existing is not None:
                return existing, False

    customer = (await session.execute(
        select(Customer).where(Customer.id == int(payload["customer_id"]), Customer.deleted_at.is_(None))
    )).scalar_one_or_none()
    if customer is None:
        raise _err(400, "CUSTOMER_NOT_FOUND", "Mijoz topilmadi")

    tariff, percent, months = await _resolve_tariff(
        session, payload.get("tariff_id"), payload.get("percent"), payload.get("months"))
    first_date = payload.get("first_payment_date")
    if not isinstance(first_date, date):
        try:
            first_date = date.fromisoformat(str(first_date))
        except Exception:  # noqa: BLE001
            raise _err(400, "INSTALLMENT_INVALID", "Birinchi to'lov sanasi kerak")

    branch_id = payload.get("branch_id") or getattr(actor, "branch_id", None)
    lines = await _base_lines(session, payload.get("items") or [], company_id=company_id, branch_id=branch_id)
    try:
        recalculated = calc.recalc_items(lines, percent)
    except ValueError as exc:
        raise _err(400, "INSTALLMENT_INVALID", str(exc))
    calc_lines = recalculated["lines"]
    total = recalculated["total"]

    initial_payments, paid_total = _initial_payments(
        payload.get("payments") or [], default_cashbox_id=payload.get("cashbox_id"))
    if paid_total > total:
        raise _err(400, "PAYMENT_EXCEEDS_TOTAL", "Boshlang'ich to'lov jamidan katta")
    financed = calc.q2(total - paid_total)
    if financed <= 0:
        raise _err(400, "INSTALLMENT_NOTHING_DUE", "Nasiyaga qoldiq yo'q — to'liq to'langan")
    try:
        schedule = calc.build_schedule(financed, months, first_date)
    except ValueError as exc:
        raise _err(400, "INSTALLMENT_INVALID", str(exc))

    sale_external = sale_ext or f"N-{uuid4().hex[:16]}"
    contract_external = contract_ext or f"NS-{sale_external}"
    clash = (await session.execute(
        select(InstallmentContract).where(InstallmentContract.external_id == contract_external)
    )).scalar_one_or_none()
    if clash is not None:
        return clash, False

    sale_items = [SaleItemCreate(product_id=line["product_id"], quantity=line["quantity"],
                                 price=line["price"], discount=Decimal("0"), amount=line["amount"])
                  for line in calc_lines]
    sale_payments = [PaymentCreate(payment_type=p["payment_type"], amount=p["amount"],
                                   cashbox_id=p.get("cashbox_id")) for p in initial_payments]
    sale_payments.append(PaymentCreate(payment_type=PaymentType.DEBT, amount=financed,
                                       cashbox_id=payload.get("cashbox_id")))
    comment = (payload.get("comment") or "").strip()[:500] or None
    sale_create = SaleCreate(
        external_id=sale_external,
        branch_id=payload.get("branch_id"),
        warehouse_id=payload.get("warehouse_id"),
        cashbox_id=payload.get("cashbox_id"),
        customer_id=customer.id,
        total_amount=total,
        discount_amount=Decimal("0"),
        debt_due_date=first_date,
        comment=comment,
        sold_at=payload.get("sold_at"),
        items=sale_items,
        payments=sale_payments,
        marking_codes=list(payload.get("marking_codes") or []),
    )
    try:
        sale, sale_created = await create_sale_idempotent(
            session, sale_create, cashier_id=getattr(actor, "id", None), company_id=company_id,
            cashier_branch_id=getattr(actor, "branch_id", None),
            require_fiscal=False, origin="NASIYA",
        )
    except ValueError as exc:
        raise _err(400, "INSTALLMENT_INVALID", str(exc))
    if not sale_created:
        existing_contract = (await session.execute(
            select(InstallmentContract).where(InstallmentContract.sale_id == sale.id)
        )).scalar_one_or_none()
        if existing_contract is not None:
            return existing_contract, False
        raise _err(409, "SALE_ALREADY_EXISTS",
                   f"Bu sale_external_id bilan sotuv allaqachon mavjud: {sale.external_id}")

    contract = InstallmentContract(
        external_id=contract_external,
        sale_id=sale.id,
        customer_id=customer.id,
        branch_id=sale.branch_id,
        tariff_id=tariff.id if tariff is not None else None,
        tariff_name=tariff.name if tariff is not None else None,
        percent=percent,
        months=months,
        total_amount=total,
        paid_amount=paid_total,
        financed_amount=financed,
        monthly_amount=schedule["monthly_amount"],
        first_payment_date=first_date,
        end_date=schedule["end_date"],
        status="ACTIVE",
        source="LOCAL",
        comment=comment,
        created_by=getattr(actor, "id", None),
    )
    session.add(contract)
    await session.flush()
    for row in schedule["rows"]:
        session.add(InstallmentSchedule(
            contract_id=contract.id, seq=row["seq"], due_date=row["due_date"], amount=row["amount"],
        ))
    await session.flush()

    if await gate.may_enqueue(session, company_id):
        branch = await session.get(Branch, contract.branch_id) if contract.branch_id else None
        session.add(SyncQueue(
            entity_type=SyncEntityType.INSTALLMENT,
            entity_id=contract.id,
            external_id=contract.external_id,
            operation=SyncOperation.CREATE,
            payload=json.dumps(
                _contract_queue_payload(contract, sale, customer, calc_lines, schedule["rows"], branch),
                ensure_ascii=False,
            ),
            status=SyncStatus.PENDING,
            company_id=company_id,
        ))
    else:
        contract.synced_to_1c = True
    return contract, True


# =============================================================== to'lovlar
def _payment_queue_payload(payment: InstallmentPayment, contract: InstallmentContract,
                           customer: Customer, tx, remaining: Decimal) -> dict:
    return {
        "external_id": f"IP-{payment.id}",
        "contract_id": contract.id,
        "contract_external_id": contract.external_id,
        "sale_external_id": contract.external_id,
        "customer_id": customer.id,
        "customer_external_id": customer.external_id,
        "amount": str(Decimal(payment.amount).quantize(Q2)),
        "payment_type": payment.payment_type,
        "cashbox_id": payment.cashbox_id,
        "customer_transaction_id": payment.customer_transaction_id,
        "transaction_external_id": f"TX-{tx.id}" if tx is not None else None,
        "paid_at": _iso(payment.created_at or datetime.now()),
        "remaining_amount": str(Decimal(remaining).quantize(Q2)),
        "contract_status": contract.status,
    }


async def receive_payment(session: AsyncSession, contract_id: int, payload: dict, actor: User, *,
                          company_id: int | None) -> tuple[InstallmentPayment, InstallmentContract, bool]:
    """Nasiya to'lovini qabul qiladi: mijoz jurnali (PAYMENT) + grafikning eng eski qatorlariga taqsimlaydi.

    Summa qolgan nasiyadan oshmasligi shart; `Idempotency-Key` yo'q — takroriy to'lov alohida
    to'lov sifatida yoziladi (summa qolgan qoldiq bilan cheklanadi). Chaqiruvchi commit qiladi.
    """
    contract = (await session.execute(
        select(InstallmentContract).where(InstallmentContract.id == contract_id).with_for_update()
    )).scalar_one_or_none()
    if contract is None or contract.deleted_at is not None:
        raise _err(404, "CONTRACT_NOT_FOUND", "Nasiya shartnomasi topilmadi")
    if contract.status != "ACTIVE":
        raise _err(400, "CONTRACT_NOT_ACTIVE", f"Shartnoma faol emas ({contract.status})")
    customer = (await session.execute(
        select(Customer).where(Customer.id == contract.customer_id).with_for_update()
    )).scalar_one_or_none()
    if customer is None:
        raise _err(400, "CUSTOMER_NOT_FOUND", "Mijoz topilmadi")

    rows = list((await session.execute(
        select(InstallmentSchedule).where(InstallmentSchedule.contract_id == contract.id)
        .order_by(InstallmentSchedule.seq)
    )).scalars().all())
    remaining = calc.q2(sum((row.remaining for row in rows), Decimal("0")))
    if remaining <= 0:
        contract.status = "CLOSED"
        contract.closed_at = contract.closed_at or datetime.now()
        raise _err(400, "CONTRACT_CLOSED", "Shartnoma allaqachon yopilgan — qolgan summa yo'q")
    try:
        amount = calc.q2(payload.get("amount"))
    except Exception:  # noqa: BLE001
        raise _err(400, "AMOUNT_INVALID", "To'lov summasi noto'g'ri")
    if amount <= 0:
        raise _err(400, "AMOUNT_INVALID", "To'lov summasi 0 dan katta bo'lsin")
    if amount > remaining:
        raise _err(400, "AMOUNT_EXCEEDS_REMAINING",
                   f"To'lov ({amount}) qolgan nasiyadan ({remaining}) katta",
                   remaining_amount=str(remaining), requested_amount=str(amount))

    try:
        mob = await debt.check_debt_collection(session, customer, amount, "UZS")
    except HTTPException as exc:
        raise exc
    # hisob haqiqati: faol kassa, to'lov turi kassa turiga mos (B02)
    try:
        cashbox_id, payment_type = await debt.resolve_payment_account(
            session, payload.get("cashbox_id"), payload.get("payment_type"))
    except HTTPException:
        raise
    note = (payload.get("note") or "").strip()[:500] or f"Nasiya {contract.external_id}"

    transaction = await record_customer_transaction(
        session, customer,
        transaction_type=CustomerTransactionType.PAYMENT,
        amount=amount,
        currency="UZS",
        company_id=company_id,
        cashbox_id=cashbox_id,
        payment_type=payment_type,
        note=note,
        cashier_id=getattr(actor, "id", None),
    )

    left = amount
    now = datetime.now()
    for row in rows:
        if left <= 0:
            break
        row_remaining = row.remaining
        if row_remaining <= 0:
            continue
        take = min(left, row_remaining)
        new_paid = calc.q2(Decimal(row.paid_amount or 0) + take)
        row.paid_amount = new_paid
        left = calc.q2(left - take)
        if row.remaining <= 0:
            row.status = "PAID"
            row.paid_at = now
        else:
            row.status = "PARTIAL"

    remaining_after = calc.q2(remaining - amount)
    if remaining_after <= 0:
        contract.status = "CLOSED"
        contract.closed_at = now

    payment = InstallmentPayment(
        contract_id=contract.id,
        customer_transaction_id=transaction.id,
        amount=amount,
        payment_type=payment_type,
        cashbox_id=cashbox_id,
        note=note,
        created_by=getattr(actor, "id", None),
    )
    session.add(payment)
    await session.flush()
    payment.created_at = payment.created_at or now

    if await gate.may_enqueue(session, company_id):
        session.add(SyncQueue(
            entity_type=SyncEntityType.INSTALLMENT_PAYMENT,
            entity_id=payment.id,
            external_id=f"IP-{payment.id}",
            operation=SyncOperation.CREATE,
            payload=json.dumps(
                _payment_queue_payload(payment, contract, customer, transaction, remaining_after),
                ensure_ascii=False,
            ),
            status=SyncStatus.PENDING,
            company_id=company_id,
        ))
    else:
        payment.synced_to_1c = True
    return payment, contract, True


# =============================================================== o'qish/serializatsiya
def schedule_out(row: InstallmentSchedule, *, today: date | None = None) -> dict:
    today = today or date.today()
    remaining = row.remaining
    status = row.status
    if status != "PAID" and remaining > 0 and row.due_date < today:
        overdue = True
    else:
        overdue = False
    return {
        "id": row.id, "seq": row.seq, "due_date": _iso(row.due_date),
        "amount": float(Decimal(row.amount or 0)),
        "paid_amount": float(Decimal(row.paid_amount or 0)),
        "remaining_amount": float(remaining),
        "status": status, "overdue": overdue, "paid_at": _iso(row.paid_at),
    }


def contract_out(contract: InstallmentContract, customer_name: str | None = None, *,
                 remaining: Decimal | None = None) -> dict:
    return {
        "id": contract.id, "external_id": contract.external_id,
        "sale_id": contract.sale_id, "customer_id": contract.customer_id,
        "customer_name": customer_name,
        "branch_id": contract.branch_id,
        "tariff_id": contract.tariff_id, "tariff_name": contract.tariff_name,
        "percent": float(Decimal(contract.percent or 0)),
        "months": int(contract.months or 1),
        "total_amount": float(Decimal(contract.total_amount or 0)),
        "paid_amount": float(Decimal(contract.paid_amount or 0)),
        "financed_amount": float(Decimal(contract.financed_amount or 0)),
        "monthly_amount": float(Decimal(contract.monthly_amount or 0)),
        "remaining_amount": float(remaining) if remaining is not None else None,
        "first_payment_date": _iso(contract.first_payment_date),
        "end_date": _iso(contract.end_date),
        "status": contract.status, "source": contract.source,
        "comment": contract.comment,
        "synced_to_1c": bool(contract.synced_to_1c),
        "created_at": _iso(contract.created_at),
        "closed_at": _iso(contract.closed_at),
    }


def payment_out(p: InstallmentPayment) -> dict:
    return {
        "id": p.id, "contract_id": p.contract_id,
        "amount": float(Decimal(p.amount or 0)),
        "payment_type": p.payment_type, "cashbox_id": p.cashbox_id,
        "customer_transaction_id": p.customer_transaction_id,
        "note": p.note, "synced_to_1c": bool(p.synced_to_1c),
        "created_at": _iso(p.created_at),
    }


async def _remaining_by_contracts(session: AsyncSession, ids: list[int]) -> dict[int, Decimal]:
    if not ids:
        return {}
    rows = (await session.execute(
        select(InstallmentSchedule.contract_id, InstallmentSchedule.amount, InstallmentSchedule.paid_amount)
        .where(InstallmentSchedule.contract_id.in_(ids))
    )).all()
    out: dict[int, Decimal] = {}
    for cid, amount, paid in rows:
        out[cid] = out.get(cid, Decimal("0")) + max(Decimal("0"), Decimal(amount or 0) - Decimal(paid or 0))
    return {cid: calc.q2(v) for cid, v in out.items()}


async def list_contracts(session: AsyncSession, *, status: str = "", q: str = "", page: int = 1,
                         per: int = 30) -> dict:
    cond = [InstallmentContract.deleted_at.is_(None)]
    if status and status.upper() in ("ACTIVE", "CLOSED", "CANCELLED"):
        cond.append(InstallmentContract.status == status.upper())
    if q:
        like = f"%{q.strip()}%"
        cond.append(or_(
            InstallmentContract.external_id.ilike(like),
            Customer.name.ilike(like), Customer.phone_number.ilike(like),
        ))
    base = (select(func.count(InstallmentContract.id), func.coalesce(func.sum(InstallmentContract.financed_amount), 0))
            .join(Customer, Customer.id == InstallmentContract.customer_id).where(*cond))
    count, total = (await session.execute(base)).one()
    rows = (await session.execute(
        select(InstallmentContract, Customer.name)
        .join(Customer, Customer.id == InstallmentContract.customer_id)
        .where(*cond).order_by(InstallmentContract.id.desc())
        .offset(max(0, (page - 1) * per)).limit(per)
    )).all()
    remaining = await _remaining_by_contracts(session, [c.id for c, _ in rows])
    out_rows = [contract_out(c, name, remaining=remaining.get(c.id, Decimal("0"))) for c, name in rows]
    return {"rows": out_rows, "count": int(count or 0), "total": float(Decimal(total or 0)),
            "page": page, "per": per, "pages": max(1, (int(count or 0) + per - 1) // per)}


async def contract_detail(session: AsyncSession, contract_id: int) -> dict | None:
    pair = (await session.execute(
        select(InstallmentContract, Customer)
        .join(Customer, Customer.id == InstallmentContract.customer_id)
        .where(InstallmentContract.id == contract_id, InstallmentContract.deleted_at.is_(None))
    )).first()
    if pair is None:
        return None
    contract, customer = pair
    rows = list((await session.execute(
        select(InstallmentSchedule).where(InstallmentSchedule.contract_id == contract.id)
        .order_by(InstallmentSchedule.seq)
    )).scalars().all())
    payments = list((await session.execute(
        select(InstallmentPayment).where(InstallmentPayment.contract_id == contract.id)
        .order_by(InstallmentPayment.id.desc())
    )).scalars().all())
    remaining = calc.q2(sum((r.remaining for r in rows), Decimal("0")))
    sale = await session.get(Sale, contract.sale_id) if contract.sale_id else None
    sale_items = []
    if sale is not None:
        sale_items = list((await session.execute(
            select(SaleItem).where(SaleItem.sale_id == sale.id).order_by(SaleItem.id)
        )).scalars().all())
    return {
        "contract": contract_out(contract, customer.name, remaining=remaining),
        "customer": {
            "id": customer.id, "name": customer.name, "phone_number": customer.phone_number,
            "balance": float(Decimal(customer.balance or 0)),
        },
        "sale": {
            "id": sale.id, "external_id": sale.external_id,
            "status": getattr(sale.status, "value", sale.status),
            "total_amount": float(Decimal(sale.total_amount or 0)),
            "created_at": _iso(sale.created_at),
            "items": [{
                "product_id": i.product_id, "product_name": i.product_name,
                "quantity": float(Decimal(i.quantity or 0)),
                "price": float(Decimal(i.price or 0)),
                "amount": float(Decimal(i.amount or 0)),
            } for i in sale_items],
        } if sale is not None else None,
        "schedule": [schedule_out(r) for r in rows],
        "payments": [payment_out(p) for p in payments],
    }


async def dashboard_stats(session: AsyncSession) -> dict:
    today = date.today()
    contracts = list((await session.execute(
        select(InstallmentContract).where(InstallmentContract.deleted_at.is_(None))
    )).scalars().all())
    active = [c for c in contracts if c.status == "ACTIVE"]
    active_ids = [c.id for c in active]
    remaining = await _remaining_by_contracts(session, active_ids)
    overdue = Decimal("0")
    overdue_count = 0
    if active_ids:
        rows = list((await session.execute(
            select(InstallmentSchedule).where(InstallmentSchedule.contract_id.in_(active_ids))
        )).scalars().all())
        overdue_rows: dict[int, Decimal] = {}
        for r in rows:
            if r.remaining > 0 and r.due_date < today:
                overdue_rows[r.contract_id] = overdue_rows.get(r.contract_id, Decimal("0")) + r.remaining
        overdue = calc.q2(sum(overdue_rows.values(), Decimal("0")))
        overdue_count = len(overdue_rows)
    return {
        "active_count": len(active),
        "total_count": len(contracts),
        "portfolio_financed": float(calc.q2(sum((Decimal(c.financed_amount or 0) for c in active), Decimal("0")))),
        "outstanding": float(calc.q2(sum(remaining.values(), Decimal("0")))),
        "overdue_amount": float(overdue),
        "overdue_count": overdue_count,
        "closed_count": len([c for c in contracts if c.status == "CLOSED"]),
    }


async def options(session: AsyncSession, *, company_id: int | None, branch_id: int | None) -> dict:
    """Panel formasi uchun ro'yxatlar: tovarlar (do'kon narxi bilan), mijozlar, filial/ombor/kassa."""
    products = list((await session.execute(
        select(Product).where(Product.deleted_at.is_(None), Product.is_active.is_(True))
        .order_by(Product.name).limit(400)
    )).scalars().all())
    prices = await shop_prices(session, [p.id for p in products], company_id=company_id, branch_id=branch_id)
    from apps.nasiya import tags as tag_store
    tag_counts = await tag_store.counts_by_product(session, [p.id for p in products])
    customers = list((await session.execute(
        select(Customer).where(Customer.deleted_at.is_(None)).order_by(Customer.name).limit(400)
    )).scalars().all())
    branches = list((await session.execute(
        select(Branch).where(Branch.deleted_at.is_(None)).order_by(Branch.name)
    )).scalars().all())
    warehouses = list((await session.execute(
        select(Warehouse).where(Warehouse.deleted_at.is_(None)).order_by(Warehouse.name)
    )).scalars().all())
    cashboxes = list((await session.execute(
        select(Cashbox).where(Cashbox.deleted_at.is_(None), Cashbox.is_active.is_(True)).order_by(Cashbox.id)
    )).scalars().all())
    return {
        "products": [{
            "id": p.id, "name": p.name, "unit": p.unit,
            "price": float(prices[p.id]) if p.id in prices else None,
            "external_id": p.external_id,
            "tag_count": tag_counts.get(p.id, {}).get("tag_count", 0),
            "doc_count": tag_counts.get(p.id, {}).get("doc_count", 0),
        } for p in products],
        "customers": [{
            "id": c.id, "name": c.name, "phone_number": c.phone_number,
            "balance": float(Decimal(c.balance or 0)),
        } for c in customers],
        "branches": [{"id": b.id, "name": b.name} for b in branches],
        "warehouses": [{"id": w.id, "name": w.name, "branch_id": w.branch_id, "is_main": bool(w.is_main)} for w in warehouses],
        "cashboxes": [{
            "id": c.id, "name": c.name, "type": c.type, "branch_id": c.branch_id,
        } for c in cashboxes],
    }
