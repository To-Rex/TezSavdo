"""Kashbek xizmati: qoidalar bo'yicha sotuvdan bonus hisoblash.

Qoidalar (`cashback_rules`) — filial yoki butun kompaniya uchun:
- `scope=ALL` — butun savat (shart: savat miqdori/summasi);
- `scope=CATEGORY` / `PRODUCT` — qator bo'yicha (shart: qator miqdori/summasi).
Har qatorga eng katta mos bonus olinadi (ikki marta hisoblanmaydi); agar
qatorga mos maxsus qoida bo'lmasa — `ALL` qoidalari savat jamiga qo'llanadi.
Bonus `customers.bonus_balance`ga yoziladi (qarzdan alohida) va
`customer_bonus_transactions`da iz qoladi. Bir sotuv — bir marta
(`CB-<sale.external_id>`). Har hisoblangan bonus — alohida partiya, muddati kompaniya sozlamasidan
(`apps/cashback/expiry.py`: muddatsiz / olingan kunidan N kun-oy / davr oxirida kuyadi).
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional

from sqlalchemy import func, select, update as sa_update
from sqlalchemy.ext.asyncio import AsyncSession

from apps.cashback.models import CashbackRule, CustomerBonusTransaction
from apps.customer.models import Customer
from apps.product.models import Product
from apps.sale.models import SaleItem

_TWO = Decimal("0.01")


def money(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(_TWO, ROUND_HALF_UP)


def rule_bonus(rule: CashbackRule, base: Decimal) -> Decimal:
    """Qoida bo'yicha bonus: fiks summa ustun, aks holda foiz."""
    if rule.fixed_amount is not None and Decimal(rule.fixed_amount) > 0:
        return money(rule.fixed_amount)
    if rule.percent is not None and Decimal(rule.percent) > 0:
        return money(base * Decimal(rule.percent) / Decimal("100"))
    return Decimal("0")


def qualifies(rule: CashbackRule, qty: Decimal, amount: Decimal) -> bool:
    """Shart: berilgan minimalar (miqdor/summa) bajarilganmi."""
    if rule.min_qty is not None and Decimal(rule.min_qty) > 0 and qty < Decimal(rule.min_qty):
        return False
    if rule.min_amount is not None and Decimal(rule.min_amount) > 0 and amount < Decimal(rule.min_amount):
        return False
    return True


INDIVIDUAL = "INDIVIDUAL"
CORPORATE = "CORPORATE"


def rule_applies_to(rule: CashbackRule, customer_kind: Optional[str]) -> bool:
    """Qoida shu turdagi mijozga tegishlimi: ALL (yoki eski bo'sh) — hammaga; aks holda tur mos kelishi kerak.
    `customer_kind=None` — tur hisobga olinmaydi (hamma faol qoidalar)."""
    rk = (getattr(rule, "customer_kind", None) or "ALL").upper()
    if customer_kind is None or rk == "ALL":
        return True
    return rk == (customer_kind or INDIVIDUAL).upper()


async def resolve_customer_kind(customer_id: Optional[int], tenant_id: Optional[int] = None) -> str:
    """Mijoz turi — markaziy bazadan: kompaniyadagi faol bog'lanish → hisob `kind` CORPORATE yoki bog'lanishda
    `role`/`parent_customer_id` (korporativ xodim) bo'lsa CORPORATE, aks holda INDIVIDUAL. Bog'lanish yo'q yoki
    markaziy baza yetib bo'lmasa — INDIVIDUAL (kassadagi `is_corporate=false` bilan bir xil qoida)."""
    if customer_id is None:
        return INDIVIDUAL
    try:
        from config import tenancy
        from apps.customer.control_models import CustomerAccount, CustomerCompanyLink

        tid = tenant_id if tenant_id is not None else tenancy.current_tenant_id()
        if tid is None:
            return INDIVIDUAL
        async with tenancy.control_session() as control:
            rows = (await control.execute(
                select(CustomerCompanyLink.role, CustomerCompanyLink.parent_customer_id, CustomerAccount.kind)
                .join(CustomerAccount, CustomerAccount.id == CustomerCompanyLink.account_id, isouter=True)
                .where(CustomerCompanyLink.tenant_id == tid, CustomerCompanyLink.customer_id == customer_id,
                       CustomerCompanyLink.status == "ACTIVE")
            )).all()
    except Exception:  # noqa: BLE001 — markaziy baza yo'q (testlar, skript) → jismoniy
        return INDIVIDUAL
    for role, parent_id, kind in rows:
        if (kind or "").upper() == CORPORATE or role or parent_id:
            return CORPORATE
    return INDIVIDUAL


async def active_rules(session: AsyncSession, branch_id: Optional[int] = None,
                       now: Optional[datetime] = None, customer_kind: Optional[str] = None) -> list[CashbackRule]:
    """Faol qoidalar: o'chirilmagan, is_active, muddat ichida, filial mos (yoki barcha filiallar), mijoz turi mos
    (`customer_kind` berilsa: ALL qoidalar + shu tur qoidalari; berilmasa tur hisobga olinmaydi)."""
    now = now or datetime.now()
    rules = (await session.execute(
        select(CashbackRule)
        .where(CashbackRule.deleted_at.is_(None), CashbackRule.is_active == True)  # noqa: E712
        .order_by(CashbackRule.id)
    )).scalars().all()
    out: list[CashbackRule] = []
    for rule in rules:
        if rule.branch_id is not None and rule.branch_id != branch_id:
            continue
        if not rule_applies_to(rule, customer_kind):
            continue
        if rule.starts_at is not None and now < rule.starts_at:
            continue
        if rule.ends_at is not None and now > rule.ends_at:
            continue
        out.append(rule)
    return out


async def accrue_for_sale(session: AsyncSession, sale) -> Decimal:
    """Sotuvdan kashbek hisoblaydi va bonus balansiga yozadi (bir sotuvga bir marta).
    Chaqiruvchi `session.commit()` qiladi. Qaytaradi: hisoblangan bonus (0 — yo'q)."""
    if sale.customer_id is None:
        return Decimal("0")
    ext = f"CB-{sale.external_id}"
    exists = (await session.execute(
        select(CustomerBonusTransaction.id).where(
            CustomerBonusTransaction.external_id == ext))).first()
    if exists is not None:
        return Decimal("0")
    # Mijoz turi (jismoniy / korporativ) — qoidalar shunga qarab tanlanadi
    kind = await resolve_customer_kind(sale.customer_id)
    rules = await active_rules(session, sale.branch_id, customer_kind=kind)
    if not rules:
        return Decimal("0")
    items = (await session.execute(
        select(SaleItem.product_id, SaleItem.quantity, SaleItem.amount)
        .where(SaleItem.sale_id == sale.id))).all()
    if not items:
        return Decimal("0")
    # Bonus bilan to'langan qismga kashbek berilmaydi: faqat haqiqatan to'langan (pul/qarz) ulush asos bo'ladi —
    # qatorlar va savat jami shu ulushga qisqartiriladi (BONUS to'lovi apps/cashback/payment.py).
    from apps.cashback.payment import paid_with_bonus
    sale_total = Decimal(sale.total_amount or 0)
    bonus_paid = await paid_with_bonus(session, sale.id)
    if sale_total <= 0 or bonus_paid >= sale_total:
        return Decimal("0")
    share = (sale_total - bonus_paid) / sale_total if bonus_paid > 0 else Decimal("1")
    if share != 1:
        items = [(pid, qty, Decimal(amount) * share) for pid, qty, amount in items]
    product_ids = {row[0] for row in items}
    categories = dict((await session.execute(
        select(Product.id, Product.category_id).where(Product.id.in_(product_ids)))).all())
    specific = [r for r in rules if r.scope in ("PRODUCT", "CATEGORY")]
    bonus = Decimal("0")
    specific_hit = False
    for pid, qty, amount in items:
        best = Decimal("0")
        for rule in specific:
            if rule.scope == "PRODUCT" and rule.product_id != pid:
                continue
            if rule.scope == "CATEGORY" and (rule.category_id is None
                                             or rule.category_id != categories.get(pid)):
                continue
            if not qualifies(rule, Decimal(qty), Decimal(amount)):
                continue
            best = max(best, rule_bonus(rule, Decimal(amount)))
        if best > 0:
            specific_hit = True
            bonus += best
    if not specific_hit:
        total_qty = sum((Decimal(row[1]) for row in items), Decimal("0"))
        total_amount = money(sale_total * share)
        for rule in rules:
            if rule.scope != "ALL":
                continue
            if not qualifies(rule, total_qty, total_amount):
                continue
            bonus = max(bonus, rule_bonus(rule, total_amount))
    bonus = money(bonus)
    if bonus <= 0:
        return Decimal("0")
    # Mijoz qulfi ostida: avval muddati o'tgani kuyadi (partiyalar balansga teng), keyin yangi partiya ochiladi
    from apps.cashback import expiry

    customer = (await session.execute(
        select(Customer).where(Customer.id == sale.customer_id).with_for_update())).scalar_one_or_none()
    if customer is None:
        return Decimal("0")
    now = expiry.current_time()
    pol = await expiry.policy(session, customer.company_id)
    await expiry.settle(session, customer, pol=pol, now=now)
    tx = CustomerBonusTransaction(
        customer_id=sale.customer_id, sale_id=sale.id, external_id=ext,
        kind="ACCRUAL", amount=bonus,
        note=f"Kashbek: sotuv {sale.external_id}",
    )
    session.add(tx)
    # Balans UPDATE dan OLDIN o'qiladi (ORM ifodani obyektga ham qo'llaydi — payment._correction dagi kabi)
    before = money(customer.bonus_balance)
    await session.execute(
        sa_update(Customer).where(Customer.id == sale.customer_id)
        .values(bonus_balance=Customer.bonus_balance + bonus))
    customer.bonus_balance = before + bonus
    await session.flush()
    await expiry.credit(session, customer, tx, bonus, pol=pol, now=now)
    await queue_for_1c(session, tx)
    return bonus


async def queue_for_1c(session: AsyncSession, tx: CustomerBonusTransaction) -> None:
    """Bonus harakatini 1C navbatiga qo'yadi (`BONUS` / CREATE) — sotuv, qaytarish va qarz to'lovi kabi.
    Payload: `external_id` (CB-<sotuv>), mijoz va sotuvning 1C kodlari, filial, tur, summa, vaqt. Pull rejimida
    (`GET /cashback/transactions?synced_to_1c=false`) 1C tortib olsa navbat yozuvi DONE bo'ladi."""
    import json

    from apps.branch.models import Branch
    from apps.sale.models import Sale
    from apps.sync import gate
    from apps.sync.models import SyncEntityType, SyncOperation, SyncQueue, SyncStatus

    customer = await session.get(Customer, tx.customer_id)
    sale = await session.get(Sale, tx.sale_id) if tx.sale_id is not None else None
    branch_ext = None
    if sale is not None and sale.branch_id is not None:
        branch_ext = await session.scalar(select(Branch.external_id).where(Branch.id == sale.branch_id))
    # Kirim bo'lsa — shu harakat ochgan partiyaning kuyish payti (muddatsiz yoki eski partiyaga qaytgan — null)
    expires = None
    if tx.amount is not None and Decimal(tx.amount) > 0:
        from apps.cashback.models import CustomerBonusLot
        expires = await session.scalar(select(func.min(CustomerBonusLot.expires_at)).where(CustomerBonusLot.tx_id == tx.id))
    if await gate.may_enqueue(session, customer.company_id if customer else None):
        session.add(SyncQueue(
            entity_type=SyncEntityType.BONUS, entity_id=tx.id, external_id=tx.external_id or f"CB-{tx.id}",
            operation=SyncOperation.CREATE,
            payload=json.dumps(bonus_payload(tx, customer, sale, branch_ext, expires), ensure_ascii=False),
            status=SyncStatus.PENDING, company_id=customer.company_id if customer else None,
        ))


def bonus_payload(tx: CustomerBonusTransaction, customer, sale, branch_external_id: str | None,
                  expires_at: Optional[datetime] = None) -> dict:
    """1C ga boradigan / pull'da qaytadigan bitta bonus harakati — bir xil maydonlar. `expires_at` — kirim
    (musbat harakat) qachon kuyadi: shu ondan boshlab ishlatib bo'lmaydi; null — muddatsiz."""
    return {
        "id": tx.id,
        "external_id": tx.external_id or f"CB-{tx.id}",
        "customer_id": tx.customer_id,
        "customer_external_id": getattr(customer, "external_id", None),
        "sale_id": tx.sale_id,
        "sale_external_id": getattr(sale, "external_id", None) if sale is not None else None,
        "branch_id": getattr(sale, "branch_id", None) if sale is not None else None,
        "branch_external_id": branch_external_id,
        "kind": tx.kind,
        "amount": str(tx.amount),
        "note": tx.note,
        "created_at": tx.created_at.isoformat() if tx.created_at else None,
        "expires_at": expires_at.isoformat() if expires_at else None,
        "synced_to_1c": bool(tx.synced_to_1c),
        "onec_document_id": tx.onec_document_id,
    }


async def accrue_after_sale(session: AsyncSession, sale) -> Decimal:
    """Sotuv commit bo'lgandan KEYIN kashbekni alohida tranzaksiyada hisoblaydi.

    Sotuv yaratilgan hamma yo'llar (`POST /sales/`, `POST /sync/pos`, buyurtma
    qabuli) shu funksiyani chaqiradi — kashbek xatosi sotuvga ta'sir qilmaydi:
    rollback, log va 0 qaytadi."""
    try:
        bonus = await accrue_for_sale(session, sale)
        await session.commit()
    except Exception as exc:  # noqa: BLE001
        await session.rollback()
        print(f"[!] kashbek hisoblanmadi ({getattr(sale, 'external_id', '?')}): {exc}")
        bonus = Decimal("0")
    _receipt_to_telegram(sale, bonus)
    return bonus


def _receipt_to_telegram(sale, bonus: Decimal) -> None:
    """Mijozli sotuv — mijozning Telegramiga chek (mijoz boti, `apps/customer_bot/notify.py`). Fon vazifa, alohida
    sessiya: xatosi sotuvga ham, kashbekka ham tegmaydi."""
    try:
        if not getattr(sale, "customer_id", None):
            return
        from apps.customer_bot import notify as bot_notify
        from config import tenancy
        from config.tasks import spawn
        spawn(bot_notify.sale_receipt_safe(tenancy.current_tenant_id(), sale.id, bonus))
    except Exception:  # noqa: BLE001
        pass
