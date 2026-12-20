"""1C → TezSavdo: nasiya tariflari (`CREDIT_TARIFF`) va nasiya shartnomalari (`INSTALLMENT`).

- `CREDIT_TARIFF` — `external_id` bo'yicha idempotent upsert (`name`, `percent`, `months`, `is_active`).
- `INSTALLMENT` — shartnoma + to'lov grafigi; `external_id` (yoki `id`/`number`) bo'yicha idempotent.
  Mijoz `customer_id` yoki `customer_external_id` bilan, tarif `tariff_id` yoki `tariff_external_id`
  bilan topiladi. Sotuv `sale_external_id`/`sale_id` berilgan bo'lsa bog'lanadi (majburiy emas).
  Grafik berilmasa — `financed_amount`, `months`, `first_payment_date` bo'yicha quriladi.
  Qayta yuborilganda mavjud grafik qatorlari yangilanadi (to'langan qism berilmasa saqlanadi).
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.branch.models import Branch
from apps.customer.models import Customer
from apps.nasiya import calc, tags as tag_store
from apps.nasiya.models import (
    CreditTariff,
    InstallmentContract,
    InstallmentSchedule,
)
from apps.product.models import Product
from apps.sale.models import Sale


def _result():
    from apps.sync.services import UpsertResult
    return UpsertResult()


def _code(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    return text[:100] or None


def _dec(value: Any, field: str, *, default: Decimal | None = None) -> Decimal:
    if value in (None, ""):
        if default is not None:
            return default
        raise ValueError(f"{field} majburiy")
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f"{field} noto'g'ri")
    if not number.is_finite():
        raise ValueError(f"{field} noto'g'ri")
    return calc.q2(number)


def _date(value: Any) -> Optional[date]:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if not text:
        return None
    if len(text) == 8 and text.isdigit():
        return date(int(text[:4]), int(text[4:6]), int(text[6:8]))
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        raise ValueError(f"sana noto'g'ri: {text}")


async def upsert_credit_tariffs(
    session: AsyncSession,
    items: list[dict],
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
):
    """`CREDIT_TARIFF` — 1C kredit tariflari."""
    result = _result()
    for raw in items:
        label = _code(raw.get("external_id")) or str(raw.get("name") or "?")[:100]
        try:
            name = str(raw.get("name") or "").strip()
            if not name:
                raise ValueError("name majburiy")
            percent = calc.normalize_percent(raw.get("percent", raw.get("foiz", 0)))
            months = calc.normalize_months(raw.get("months", raw.get("month_count", 1)))
            external_id = _code(raw.get("external_id"))
            tariff = None
            if external_id:
                tariff = (await session.execute(
                    select(CreditTariff).where(CreditTariff.external_id == external_id)
                )).scalar_one_or_none()
            if tariff is None:
                tariff = (await session.execute(
                    select(CreditTariff).where(CreditTariff.name == name[:120],
                                               CreditTariff.deleted_at.is_(None))
                    .order_by(CreditTariff.id).limit(1)
                )).scalar_one_or_none()
            created = tariff is None
            if tariff is None:
                tariff = CreditTariff()
                session.add(tariff)
            tariff.name = name[:120]
            tariff.percent = percent
            tariff.months = months
            tariff.external_id = external_id or tariff.external_id
            if "is_active" in raw:
                tariff.is_active = bool(raw.get("is_active"))
            tariff.deleted_at = None
            await session.flush()
            if created:
                result.created += 1
            else:
                result.updated += 1
        except ValueError as exc:
            result.errors.append(f"credit tariff {label}: {exc}")
    return result


async def _resolve_customer(session: AsyncSession, raw: dict) -> Customer | None:
    if raw.get("customer_id") not in (None, ""):
        try:
            cid = int(raw["customer_id"])
        except (TypeError, ValueError):
            return None
        return (await session.execute(
            select(Customer).where(Customer.id == cid, Customer.deleted_at.is_(None))
        )).scalar_one_or_none()
    ext = _code(raw.get("customer_external_id"))
    if ext:
        return (await session.execute(
            select(Customer).where(Customer.external_id == ext, Customer.deleted_at.is_(None))
        )).scalar_one_or_none()
    return None


async def _resolve_tariff(session: AsyncSession, raw: dict) -> CreditTariff | None:
    if raw.get("tariff_id") not in (None, ""):
        try:
            tid = int(raw["tariff_id"])
        except (TypeError, ValueError):
            return None
        return (await session.execute(
            select(CreditTariff).where(CreditTariff.id == tid, CreditTariff.deleted_at.is_(None))
        )).scalar_one_or_none()
    ext = _code(raw.get("tariff_external_id"))
    if ext:
        return (await session.execute(
            select(CreditTariff).where(CreditTariff.external_id == ext, CreditTariff.deleted_at.is_(None))
        )).scalar_one_or_none()
    return None


async def _resolve_product(session: AsyncSession, raw: dict) -> Product | None:
    if raw.get("product_id") not in (None, ""):
        try:
            pid = int(raw["product_id"])
        except (TypeError, ValueError):
            return None
        return (await session.execute(
            select(Product).where(Product.id == pid, Product.deleted_at.is_(None))
        )).scalar_one_or_none()
    ext = _code(raw.get("product_external_id") or raw.get("product_code"))
    if ext:
        return (await session.execute(
            select(Product).where(Product.external_id == ext, Product.deleted_at.is_(None))
            .order_by(Product.id).limit(1)
        )).scalar_one_or_none()
    return None


def _tag_entries(raw: dict) -> tuple[object, Optional[str]]:
    """1C elementidan tamg'a ro'yxati va standart doc_id ni ajratadi."""
    raw_tags = None
    for key in ("tags", "nasiya_tags", "product_tags", "tamgas", "tamga", "codes", "tag"):
        if key in raw and raw.get(key) not in (None, ""):
            raw_tags = raw.get(key)
            break
    if raw_tags is None:
        return [], raw.get("doc_id")
    if isinstance(raw_tags, (str, int, float)):
        raw_tags = [raw_tags]
    default_doc = raw.get("doc_id", raw.get("document_id"))
    return raw_tags, default_doc


def _item_value(raw: dict, keys: tuple[str, ...]) -> Any:
    for key in keys:
        if key in raw and raw.get(key) not in (None, ""):
            return raw.get(key)
    return None


async def _apply_product_tags(session: AsyncSession, product: Product, raw: dict,
                              result, *, label: str, default_doc: Optional[str] = None) -> None:
    raw_tags, own_doc = _tag_entries(raw)
    doc = default_doc if default_doc not in (None, "") else own_doc
    try:
        entries, parse_errors = tag_store.parse_tag_entries(
            tags=raw_tags, default_doc_id=doc,
            default_imei1=_item_value(raw, ("imei1", "imei_1", "imei")),
            default_imei2=_item_value(raw, ("imei2", "imei_2")),
            default_created_at=_item_value(raw, ("created_at", "createdAt", "external_created_at")),
        )
    except Exception as exc:  # noqa: BLE001
        detail = getattr(exc, "detail", None)
        message = detail.get("message") if isinstance(detail, dict) else str(detail or exc)
        result.errors.append(f"product tag {label}: {message}")
        return
    if not entries and not parse_errors:
        return
    try:
        applied = await tag_store.upload_tags(
            session, product.id, entries=entries, parse_errors=parse_errors)
    except Exception as exc:  # noqa: BLE001
        detail = getattr(exc, "detail", None)
        message = detail.get("message") if isinstance(detail, dict) else str(detail or exc)
        result.errors.append(f"product tag {label}: {message}")
        return
    result.created += applied["created"]
    result.updated += applied["updated"] + applied["unchanged"]
    for err in applied["errors"][:50]:
        result.errors.append(f"product tag {label} ({err.get('code')}): {err.get('error')}")


async def upsert_product_tags(
    session: AsyncSession,
    items: list[dict],
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
):
    """`PRODUCT_TAG` — 1C dan tovar tamg'alari (tovar + kod + ixtiyoriy doc_id)."""
    result = _result()
    for raw in items:
        if not isinstance(raw, dict):
            result.errors.append(f"product tag: invalid item: {raw}")
            continue
        label = (_code(raw.get("product_external_id") or raw.get("product_code"))
                 or str(raw.get("product_id") or raw.get("code") or raw.get("tag") or "?"))[:100]
        try:
            product = await _resolve_product(session, raw)
            if product is None:
                raise ValueError("tovar topilmadi (product_id yoki product_external_id)")
            await _apply_product_tags(session, product, raw, result, label=label)
        except ValueError as exc:
            result.errors.append(f"product tag {label}: {exc}")
    return result


async def upsert_installments(
    session: AsyncSession,
    items: list[dict],
    default_company_id: int | None = None,
    default_branch_id: int | None = None,
):
    """`INSTALLMENT` — 1C nasiya shartnomalari va to'lov grafigi."""
    result = _result()
    for raw in items:
        label = _code(raw.get("external_id") or raw.get("id") or raw.get("number")) or "?"
        try:
            external_id = _code(raw.get("external_id") or raw.get("id") or raw.get("number"))
            if not external_id:
                raise ValueError("external_id majburiy")
            customer = await _resolve_customer(session, raw)
            if customer is None:
                raise ValueError("mijoz topilmadi (customer_id yoki customer_external_id)")
            tariff = await _resolve_tariff(session, raw) if (
                raw.get("tariff_id") not in (None, "") or raw.get("tariff_external_id")) else None
            if (raw.get("tariff_id") not in (None, "") or raw.get("tariff_external_id")) and tariff is None:
                raise ValueError("tarif topilmadi")
            tariff_name = str(raw.get("tariff_name") or (tariff.name if tariff else "") or "").strip() or None
            percent_raw = raw.get("percent")
            if percent_raw in (None, "") and tariff is not None:
                percent_raw = tariff.percent
            percent = calc.normalize_percent(percent_raw or 0)
            months_raw = raw.get("months")
            if months_raw in (None, "") and tariff is not None:
                months_raw = tariff.months
            months = calc.normalize_months(months_raw or 1)

            total_raw = raw.get("total_amount", raw.get("total", raw.get("amount")))
            paid_raw = raw.get("paid_amount", raw.get("paid", raw.get("initial_payment", 0)))
            financed_raw = raw.get("financed_amount", raw.get("financed", raw.get("consignment", raw.get("consignation"))))
            paid = _dec(paid_raw, "paid_amount", default=Decimal("0"))
            if financed_raw in (None, ""):
                if total_raw in (None, ""):
                    raise ValueError("total_amount yoki financed_amount majburiy")
                total = _dec(total_raw, "total_amount")
                financed = calc.q2(total - paid)
            else:
                financed = _dec(financed_raw, "financed_amount")
                total = _dec(total_raw, "total_amount", default=calc.q2(financed + paid))
            if total < 0 or paid < 0 or financed < 0:
                raise ValueError("summalar manfiy bo'lmasin")
            if abs((paid + financed) - total) > Decimal("0.01"):
                raise ValueError("paid_amount + financed_amount = total_amount bo'lsin")
            first_date = _date(raw.get("first_payment_date") or raw.get("payment_start") or raw.get("when_to_pay"))
            end_date = _date(raw.get("end_date"))

            existing = (await session.execute(
                select(InstallmentContract).where(InstallmentContract.external_id == external_id)
            )).scalar_one_or_none()
            created = existing is None
            contract = existing or InstallmentContract(external_id=external_id)

            # Filial
            branch_id = contract.branch_id
            if raw.get("branch_id") not in (None, ""):
                try:
                    branch_id = int(raw["branch_id"])
                except (TypeError, ValueError):
                    branch_id = branch_id
            elif _code(raw.get("branch_external_id")):
                branch = (await session.execute(
                    select(Branch).where(Branch.external_id == _code(raw.get("branch_external_id")))
                )).scalar_one_or_none()
                if branch is not None:
                    branch_id = branch.id
            elif branch_id is None:
                branch_id = default_branch_id

            # Sotuvga bog'lash (ixtiyoriy)
            sale_id = contract.sale_id
            if raw.get("sale_id") not in (None, ""):
                try:
                    sid = int(raw["sale_id"])
                except (TypeError, ValueError):
                    sid = None
                if sid is not None:
                    sale = await session.get(Sale, sid)
                    if sale is not None:
                        sale_id = sale.id
            elif _code(raw.get("sale_external_id")):
                sale = (await session.execute(
                    select(Sale).where(Sale.external_id == _code(raw.get("sale_external_id")))
                )).scalar_one_or_none()
                if sale is not None:
                    sale_id = sale.id

            # Grafik: kelgan bo'lsa shundan, bo'lmasa hisobdan
            raw_schedule = raw.get("schedule") or raw.get("payment_schedule") or raw.get("payments_schedule")
            schedule_rows: list[dict] = []
            if isinstance(raw_schedule, list) and raw_schedule:
                for index, row in enumerate(raw_schedule, start=1):
                    if not isinstance(row, dict):
                        continue
                    due = _date(row.get("due_date") or row.get("date"))
                    if due is None:
                        raise ValueError(f"grafik #{index}: sana kerak")
                    amount = _dec(row.get("amount", row.get("sum")), f"grafik #{index} summasi")
                    paid_row = row.get("paid_amount", row.get("paid"))
                    schedule_rows.append({
                        "seq": int(row.get("seq") or index), "due_date": due, "amount": amount,
                        "paid_amount": None if paid_row in (None, "") else _dec(paid_row, "grafik to'lovi", default=Decimal("0")),
                        "status": str(row.get("status") or "").upper() or None,
                        "paid_at": row.get("paid_at"),
                    })
            elif financed > 0 and first_date is not None:
                schedule = calc.build_schedule(financed, months, first_date)
                schedule_rows = [{"seq": r["seq"], "due_date": r["due_date"], "amount": r["amount"],
                                  "paid_amount": None, "status": None, "paid_at": None}
                                 for r in schedule["rows"]]
                end_date = end_date or schedule["end_date"]

            monthly = raw.get("monthly_amount", raw.get("monthly"))
            if monthly in (None, "") and schedule_rows:
                monthly = schedule_rows[0]["amount"]
            monthly_amount = _dec(monthly, "monthly_amount", default=Decimal("0"))

            status = str(raw.get("status") or ("CLOSED" if schedule_rows and all(
                Decimal(r["amount"]) <= Decimal(r["paid_amount"] or 0) for r in schedule_rows) else "ACTIVE")).upper()
            if status not in ("ACTIVE", "CLOSED", "CANCELLED"):
                status = "ACTIVE"

            contract.customer_id = customer.id
            contract.branch_id = branch_id
            contract.sale_id = sale_id
            contract.tariff_id = tariff.id if tariff is not None else contract.tariff_id
            contract.tariff_name = tariff_name or contract.tariff_name
            contract.percent = percent
            contract.months = months
            contract.total_amount = total
            contract.paid_amount = paid
            contract.financed_amount = financed
            contract.monthly_amount = monthly_amount
            contract.first_payment_date = first_date or contract.first_payment_date
            contract.end_date = end_date or (schedule_rows[-1]["due_date"] if schedule_rows else contract.end_date)
            contract.status = status
            contract.source = "1C"
            contract.comment = (str(raw.get("comment") or "").strip()[:500]) or contract.comment
            contract.synced_to_1c = True
            contract.onec_document_id = _code(raw.get("onec_document_id") or raw.get("document_id")) or contract.onec_document_id
            if not created and contract.deleted_at is not None:
                contract.deleted_at = None
            if created:
                session.add(contract)
            await session.flush()

            # Tovar qatorlaridagi tamg'alar (ixtiyoriy): 1C shartnoma hujjati bilan birga yuborsa
            raw_items = raw.get("items") or raw.get("products")
            if isinstance(raw_items, list) and raw_items:
                raw_doc = raw.get("doc_id", raw.get("document_id"))
                for item in raw_items:
                    if not isinstance(item, dict):
                        continue
                    if not any(k in item for k in ("tags", "nasiya_tags", "product_tags",
                                                   "tamgas", "tamga", "codes", "tag")):
                        continue
                    item_label = _code(item.get("product_external_id") or item.get("product_code")) or str(
                        item.get("product_id") or "?")
                    product = await _resolve_product(session, item)
                    if product is None:
                        result.errors.append(f"installment {label} item {item_label}: tovar topilmadi")
                        continue
                    tag_result = _result()
                    await _apply_product_tags(
                        session, product, item, tag_result, label=f"{label}/{item_label}",
                        default_doc=raw_doc)
                    result.errors.extend(tag_result.errors)

            if schedule_rows:
                existing_rows = {row.seq: row for row in (await session.execute(
                    select(InstallmentSchedule).where(InstallmentSchedule.contract_id == contract.id)
                )).scalars().all()}
                keep: set[int] = set()
                for row in schedule_rows:
                    seq = row["seq"]
                    keep.add(seq)
                    current = existing_rows.get(seq)
                    if current is None:
                        current = InstallmentSchedule(contract_id=contract.id, seq=seq,
                                                      due_date=row["due_date"], amount=row["amount"],
                                                      paid_amount=row["paid_amount"] or Decimal("0"))
                        session.add(current)
                    else:
                        current.due_date = row["due_date"]
                        current.amount = row["amount"]
                    if row["paid_amount"] is not None:
                        current.paid_amount = row["paid_amount"]
                    if row["status"] is not None:
                        current.status = row["status"]
                    else:
                        if Decimal(current.paid_amount or 0) >= Decimal(row["amount"]):
                            current.status = "PAID"
                        elif Decimal(current.paid_amount or 0) > 0:
                            current.status = "PARTIAL"
                        else:
                            current.status = "PENDING"
                    if row["paid_at"] not in (None, ""):
                        try:
                            current.paid_at = datetime.fromisoformat(str(row["paid_at"]))
                        except ValueError:
                            pass
                    elif current.status == "PAID" and current.paid_at is None:
                        current.paid_at = datetime.now()
                for seq, stale in existing_rows.items():
                    if seq not in keep:
                        await session.delete(stale)
                await session.flush()

            if created:
                result.created += 1
            else:
                result.updated += 1
        except ValueError as exc:
            result.errors.append(f"installment {label}: {exc}")
    return result
