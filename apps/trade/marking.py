"""Tashqi savdo paneli — markirovka kodlari (`/trade/marking`, `/trade/marking-output`).

Kodlar `marking_codes` (tenant bazasida) — kassa va 1C yozadigan yagona registr.
Bu modul panelning amallari: **qabul** (`receive`, IN_STOCK), **hisobdan chiqarish**
(`write_off`, WRITTEN_OFF + kim/qachon/sabab) va xatoni **tiklash** (`restore`).
Har yozuvdan keyin `trade.marking` hodisasi tarqaladi — ochiq sahifalar o'zi
yangilanadi (sahifa qayta yuklanmaydi).

Qoidalar:
  * faqat IN_STOCK kod chiqariladi; SOLD/RETURNED/allaqachon chiqarilgan — sabab bilan o'tkazib yuboriladi;
  * sabab ro'yxatdan (`REASONS`); izoh ixtiyoriy, 255 belgigacha;
  * qayta qabul qilish kodni yana IN_STOCK qiladi va chiqim izini tozalaydi;
  * yozish huquqi — `WRITE_ROLES` (omborchi, menejer, direktor, admin).
"""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta
from typing import Iterable, Optional

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.marking.models import MarkingCode, MarkingCodeStatus
from apps.product.models import Product
from apps.sale.models import Sale
from apps.user.models import User
from apps.warehouse.models import Warehouse

PER = 50
MAX_CODES = 1000
MAX_CODE_LEN = 500

STATUS_LABELS = {
    "IN_STOCK": "Omborda",
    "SOLD": "Sotilgan",
    "RETURNED": "Qaytarilgan",
    "WRITTEN_OFF": "Hisobdan chiqarilgan",
}
REASONS = {
    "DAMAGED": "Yaroqsiz / singan",
    "EXPIRED": "Muddati o‘tgan",
    "LOST": "Yo‘qolgan",
    "SUPPLIER": "Ta’minotchiga qaytarildi",
    "OTHER": "Boshqa",
}
WRITE_ROLES = {"SUPERADMIN", "ADMIN", "MANAGER", "CEO", "WAREHOUSE"}

_SPLIT = re.compile(r"[\s,;]+")


def role_of(user: User) -> str:
    return str(getattr(getattr(user, "user_type", None), "value", "") or "")


def can_write(user: Optional[User]) -> bool:
    return bool(user is not None and role_of(user) in WRITE_ROLES)


def clean_codes(codes: Iterable[str]) -> list[str]:
    """Matn/ro'yxat → unikal kodlar (tartib saqlanadi)."""
    seen: set[str] = set()
    out: list[str] = []
    for raw in codes:
        for part in _SPLIT.split(str(raw or "")):
            code = part.strip()
            if not code or code in seen:
                continue
            seen.add(code)
            out.append(code[:MAX_CODE_LEN])
    return out


def codes_from_text(text: str) -> list[str]:
    return clean_codes([text])


def _iso(value: Optional[datetime]) -> Optional[str]:
    return value.isoformat(timespec="seconds") if value else None


def _filters(q: str = "", warehouse_id: Optional[int] = None) -> list:
    cond = []
    q = (q or "").strip()
    if q:
        like = f"%{q}%"
        cond.append(or_(
            MarkingCode.code.ilike(like),
            MarkingCode.gtin.ilike(like),
            MarkingCode.product_id.in_(select(Product.id).where(Product.name.ilike(like))),
        ))
    if warehouse_id:
        cond.append(MarkingCode.warehouse_id == int(warehouse_id))
    return cond


def _row(m: MarkingCode, product: Optional[str], external: Optional[str],
         warehouse: Optional[str], sale_external: Optional[str], author: Optional[str] = None) -> dict:
    return {
        "id": m.id,
        "code": m.code,
        "gtin": m.gtin,
        "product_id": m.product_id,
        "product": product or "",
        "external_id": external or "",
        "warehouse_id": m.warehouse_id,
        "warehouse": warehouse or "",
        "status": str(getattr(m.status, "value", m.status) or ""),
        "received_at": _iso(m.received_at),
        "sold_at": _iso(m.sold_at),
        "sale_external_id": sale_external or "",
        "written_off_at": _iso(m.written_off_at),
        "written_off_by": m.written_off_by,
        "write_off_reason": m.write_off_reason or "",
        "write_off_reason_label": REASONS.get(m.write_off_reason or "", ""),
        "write_off_note": m.write_off_note or "",
        "write_off_author": author or "",
    }


async def _authors(session: AsyncSession, ids: set[int]) -> dict[int, str]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    rows = (await session.execute(
        select(User.id, User.username, User.first_name, User.last_name).where(User.id.in_(ids))
    )).all()
    out = {}
    for uid, username, first, last in rows:
        out[uid] = " ".join(x for x in [first, last] if x) or (username or f"#{uid}")
    return out


async def list_codes(session: AsyncSession, *, status: str = "", q: str = "", page: int = 1,
                     per: int = PER, warehouse_id: Optional[int] = None, reason: str = "",
                     date_from: Optional[date] = None, date_to: Optional[date] = None) -> dict:
    """Kodlar ro'yxati + holat sanoqlari. `WRITTEN_OFF` da sana `written_off_at` bo'yicha filtrlanadi."""
    page = max(1, int(page or 1))
    per = min(200, max(1, int(per or PER)))
    cond = _filters(q, warehouse_id)
    status = (status or "").upper()
    if status not in STATUS_LABELS:
        status = ""
    date_cond = []
    if date_from:
        date_cond.append(MarkingCode.written_off_at >= datetime.combine(date_from, time.min)
                         if status == "WRITTEN_OFF" else MarkingCode.created_at >= datetime.combine(date_from, time.min))
    if date_to:
        date_cond.append(MarkingCode.written_off_at < datetime.combine(date_to + timedelta(days=1), time.min)
                         if status == "WRITTEN_OFF" else MarkingCode.created_at < datetime.combine(date_to + timedelta(days=1), time.min))

    count_cond = [*cond, *date_cond]
    row_cond = list(count_cond)
    if status:
        row_cond.append(MarkingCode.status == status)
    if status == "WRITTEN_OFF" and reason in REASONS:
        row_cond.append(MarkingCode.write_off_reason == reason)

    total = int((await session.execute(
        select(func.count()).select_from(select(MarkingCode.id).where(*row_cond).subquery())
    )).scalar() or 0)
    rows = (await session.execute(
        select(MarkingCode, Product.name, Product.external_id, Warehouse.name, Sale.external_id)
        .outerjoin(Product, Product.id == MarkingCode.product_id)
        .outerjoin(Warehouse, Warehouse.id == MarkingCode.warehouse_id)
        .outerjoin(Sale, Sale.id == MarkingCode.sale_id)
        .where(*row_cond)
        .order_by(MarkingCode.id.desc())
        .offset((page - 1) * per).limit(per)
    )).all()
    ids = {m.written_off_by for m, *_ in rows if m.written_off_by}
    authors = await _authors(session, ids)
    items = [_row(m, pname, ext, wname, sale_ext, authors.get(m.written_off_by))
             for m, pname, ext, wname, sale_ext in rows]

    status_rows = (await session.execute(
        select(MarkingCode.status, func.count(MarkingCode.id)).where(*count_cond)
        .group_by(MarkingCode.status)
    )).all()
    counts = {key: 0 for key in STATUS_LABELS}
    for st, n in status_rows:
        counts[str(getattr(st, "value", st))] = int(n or 0)
    counts["ALL"] = sum(counts.values())

    now = datetime.now()
    today0 = datetime.combine(now.date(), time.min)
    month0 = datetime(now.year, now.month, 1)
    # KPI — filtrdan qat'i nazar (sahifalar orasida sakrab o'zgarmasin)
    in_stock = int((await session.execute(select(func.count(MarkingCode.id)).where(
        MarkingCode.status == MarkingCodeStatus.IN_STOCK))).scalar() or 0)
    written_total = int((await session.execute(select(func.count(MarkingCode.id)).where(
        MarkingCode.status == MarkingCodeStatus.WRITTEN_OFF))).scalar() or 0)
    written_today = int((await session.execute(select(func.count(MarkingCode.id)).where(
        MarkingCode.status == MarkingCodeStatus.WRITTEN_OFF, MarkingCode.written_off_at >= today0))).scalar() or 0)
    written_month = int((await session.execute(select(func.count(MarkingCode.id)).where(
        MarkingCode.status == MarkingCodeStatus.WRITTEN_OFF, MarkingCode.written_off_at >= month0))).scalar() or 0)

    warehouses = (await session.execute(
        select(Warehouse.id, Warehouse.name).order_by(Warehouse.name))).all()
    return {
        "rows": items,
        "counts": counts,
        "kpis": {"in_stock": in_stock, "written_today": written_today,
                 "written_month": written_month, "written_total": written_total},
        "page": page, "per": per,
        "pages": max(1, (total + per - 1) // per), "total": total,
        "status": status, "reason": reason if reason in REASONS else "", "q": (q or "").strip(),
        "warehouses": [{"id": wid, "name": name} for wid, name in warehouses],
        "reasons": [{"key": k, "label": v} for k, v in REASONS.items()],
    }


def _publish(action: str, user: Optional[User], count: int = 0) -> None:
    """Ochiq sahifalar o'zi yangilanishi uchun hodisa (xatosi javobni buzmaydi)."""
    try:
        from apps.realtime import bus
        from config import tenancy
        from config.tasks import spawn
        tid = tenancy.current_tenant_id()
        if tid:
            spawn(bus.publish(tid, {"type": "trade.marking", "action": action, "count": int(count or 0),
                                    "user": (getattr(user, "username", "") or "") if user else ""}))
    except Exception:  # noqa: BLE001 — shina yiqilsa ham yozuv qoladi
        pass


async def warehouses(session: AsyncSession) -> list[dict]:
    rows = (await session.execute(select(Warehouse.id, Warehouse.name).order_by(Warehouse.name))).all()
    return [{"id": wid, "name": name} for wid, name in rows]


async def products(session: AsyncSession, *, q: str = "", limit: int = 20) -> list[dict]:
    query = select(Product.id, Product.name, Product.external_id).where(Product.is_active.is_(True))
    q = (q or "").strip()
    if q:
        like = f"%{q}%"
        query = query.where(or_(Product.name.ilike(like), Product.external_id.ilike(like)))
    rows = (await session.execute(query.order_by(Product.name).limit(min(50, max(1, limit))))).all()
    return [{"id": pid, "name": name, "external_id": ext or ""} for pid, name, ext in rows]


async def receive(session: AsyncSession, *, codes: Iterable[str], user: User,
                  product_id: Optional[int] = None, gtin: Optional[str] = None,
                  warehouse_id: Optional[int] = None) -> dict:
    """Kodlarni qabul qilish (IN_STOCK). Mavjud kod yangilanadi, chiqim izi tozalanadi."""
    raw = list(codes or [])
    items = clean_codes(raw)
    if not items:
        raise ValueError("Kod kiritilmadi")
    if len(items) > MAX_CODES:
        raise ValueError(f"Bir martada ko‘pi bilan {MAX_CODES} kod qabul qilinadi")

    product = None
    if product_id:
        product = await session.get(Product, int(product_id))
        if product is None:
            raise ValueError("Tovar topilmadi")
    warehouse = None
    if warehouse_id:
        warehouse = await session.get(Warehouse, int(warehouse_id))
        if warehouse is None:
            raise ValueError("Ombor topilmadi")

    existing = {m.code: m for m in (await session.execute(
        select(MarkingCode).where(MarkingCode.code.in_(items)))).scalars().all()}
    now = datetime.now()
    created = updated = 0
    for code in items:
        marking = existing.get(code)
        if marking is None:
            session.add(MarkingCode(
                code=code, gtin=(gtin or None), product_id=product.id if product else None,
                warehouse_id=warehouse.id if warehouse else None,
                status=MarkingCodeStatus.IN_STOCK, received_at=now))
            created += 1
            continue
        marking.status = MarkingCodeStatus.IN_STOCK
        marking.received_at = now
        if gtin:
            marking.gtin = gtin
        if product is not None:
            marking.product_id = product.id
        if warehouse is not None:
            marking.warehouse_id = warehouse.id
        marking.written_off_at = None
        marking.written_off_by = None
        marking.write_off_reason = None
        marking.write_off_note = None
        updated += 1
    await session.commit()
    _publish("receive", user, created + updated)
    return {"created": created, "updated": updated, "total": len(items),
            "duplicates": max(0, len(raw) - len(items))}


async def preview(session: AsyncSession, codes: Iterable[str]) -> dict:
    """Skanerlangan kodlar holati (chiqimdan oldin) — tartib saqlanadi."""
    items = clean_codes(codes)
    if not items:
        raise ValueError("Kod kiritilmadi")
    out, unknown, ready = [], [], 0
    by_code = {}
    for rec in (await session.execute(
            select(MarkingCode, Product.name).outerjoin(Product, Product.id == MarkingCode.product_id)
            .where(MarkingCode.code.in_(items)))).all():
        by_code[rec[0].code] = rec
    for code in items:
        rec = by_code.get(code)
        if rec is None:
            unknown.append(code)
            out.append({"code": code, "known": False, "id": None, "product": "",
                        "status": "", "status_label": "Topilmadi"})
            continue
        marking, product = rec
        status = str(getattr(marking.status, "value", marking.status) or "")
        if status == "IN_STOCK":
            ready += 1
        out.append({"code": code, "known": True, "id": marking.id, "product": product or "",
                    "status": status, "status_label": STATUS_LABELS.get(status, status)})
    return {"rows": out, "unknown": unknown, "ready": ready, "total": len(items)}


async def _resolve(session: AsyncSession, codes: Optional[Iterable[str]],
                   ids: Optional[Iterable[int]]) -> list[MarkingCode]:
    cond = []
    items = clean_codes(codes or [])
    id_list = sorted({int(i) for i in (ids or [])})[:MAX_CODES]
    if items:
        cond.append(MarkingCode.code.in_(items))
    if id_list:
        cond.append(MarkingCode.id.in_(id_list))
    if not cond:
        raise ValueError("Kod yoki yozuv tanlanmadi")
    return list((await session.execute(
        select(MarkingCode).where(or_(*cond)).order_by(MarkingCode.id))).scalars().all())


async def write_off(session: AsyncSession, *, user: User, reason: str, note: str = "",
                    codes: Optional[Iterable[str]] = None, ids: Optional[Iterable[int]] = None) -> dict:
    """IN_STOCK kodlarni hisobdan chiqarish. Boshqa holatdagi kodlar o'tkazib yuboriladi (sabab bilan)."""
    reason = (reason or "").upper()
    if reason not in REASONS:
        raise ValueError("Sabab tanlanmadi")
    rows = await _resolve(session, codes, ids)
    if not rows:
        raise ValueError("Kod topilmadi")
    now = datetime.now()
    note = (note or "").strip()[:255]
    written, details = 0, []
    for marking in rows:
        status = str(getattr(marking.status, "value", marking.status) or "")
        if status != "IN_STOCK":
            details.append({"code": marking.code, "ok": False,
                            "why": STATUS_LABELS.get(status, status)})
            continue
        marking.status = MarkingCodeStatus.WRITTEN_OFF
        marking.written_off_at = now
        marking.written_off_by = user.id
        marking.write_off_reason = reason
        marking.write_off_note = note or None
        written += 1
        details.append({"code": marking.code, "ok": True, "why": ""})
    await session.commit()
    _publish("write_off", user, written)
    return {"written": written, "skipped": len(details) - written, "details": details,
            "reason": reason, "reason_label": REASONS.get(reason, "")}


async def restore(session: AsyncSession, *, user: User, codes: Optional[Iterable[str]] = None,
                  ids: Optional[Iterable[int]] = None) -> dict:
    """Xato chiqarilgan kodni omborga qaytarish (IN_STOCK) — izoh/holat tozalanadi."""
    rows = await _resolve(session, codes, ids)
    if not rows:
        raise ValueError("Kod topilmadi")
    restored, details = 0, []
    for marking in rows:
        status = str(getattr(marking.status, "value", marking.status) or "")
        if status != "WRITTEN_OFF":
            details.append({"code": marking.code, "ok": False, "why": STATUS_LABELS.get(status, status)})
            continue
        marking.status = MarkingCodeStatus.IN_STOCK
        marking.written_off_at = None
        marking.written_off_by = None
        marking.write_off_reason = None
        marking.write_off_note = None
        restored += 1
        details.append({"code": marking.code, "ok": True, "why": ""})
    await session.commit()
    _publish("restore", user, restored)
    return {"restored": restored, "skipped": len(details) - restored, "details": details}
