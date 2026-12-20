"""Yaroqlilik muddati ro'yxati — sahifa (API) va MX Manager paneli uchun BITTA hisob.

Qoida `apps/expiring/routes.py` da qolgan: sana kaskadi filial → kompaniya → umumiy (narx kabi),
`days_left` manfiy bo'lsa muddati o'tgan. Bu modul faqat hisobni ajratadi, shunda admin panelning
«MX Manager → Yaroqlilik» tabi ham aynan shu natijani oladi (ikki joyda takrorlanmasin).
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Optional

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.product.models import Product, ProductBarcode, ProductExpiry


async def list_items(
    session: AsyncSession,
    *,
    company_id: Optional[int],
    branch_id: Optional[int],
    scope: str = "all",
    days: int = 7,
    q: str = "",
    limit: int = 2000,
) -> dict[str, Any]:
    """`scope`: expired | soon | all. `branch_id` — filial qatori; `None` — kompaniya/umumiy."""
    today = date.today()
    soon_end = today + timedelta(days=days)
    norm = (scope or "all").strip().lower()
    if norm not in ("expired", "soon", "all"):
        norm = "all"
    bid = branch_id if branch_id and branch_id > 0 else None

    # Filial qatori + kompaniya/umumiy qatorlari (bitta so'rov)
    conds = []
    if bid is not None:
        conds.append(ProductExpiry.branch_id == bid)
    comp_cond = ProductExpiry.branch_id.is_(None)
    if company_id is not None:
        comp_cond = and_(comp_cond, or_(ProductExpiry.company_id == company_id,
                                        ProductExpiry.company_id.is_(None)))
    conds.append(comp_cond)
    rows = (await session.execute(
        select(ProductExpiry).where(or_(*conds), ProductExpiry.end_date.isnot(None))
    )).scalars().all()

    # Kaskad: filial (2) > kompaniya (1) > umumiy (0); bir darajada — eng erta sana
    eff: dict[int, tuple[int, ProductExpiry]] = {}
    for row in rows:
        rank = 2 if (bid is not None and row.branch_id == bid) else (1 if row.company_id is not None else 0)
        prev = eff.get(row.product_id)
        if prev is None or rank > prev[0] or (rank == prev[0] and row.end_date < prev[1].end_date):
            eff[row.product_id] = (rank, row)

    def state_of(end: date) -> str:
        if end < today:
            return "expired"
        return "soon" if end <= soon_end else "ok"

    counts = {"expired": 0, "soon": 0}
    selected: list[ProductExpiry] = []
    for _rank, row in eff.values():
        st = state_of(row.end_date)
        if st == "expired":
            counts["expired"] += 1
        elif st == "soon":
            counts["soon"] += 1
        if norm == "expired" and st != "expired":
            continue
        if norm == "soon" and st != "soon":
            continue
        selected.append(row)
    selected.sort(key=lambda r: (r.end_date, r.product_id))

    pids = [r.product_id for r in selected]
    products: dict[int, tuple] = {}
    barcodes: dict[int, list[str]] = {}
    if pids:
        products = {
            r[0]: r for r in (await session.execute(
                select(Product.id, Product.name, Product.external_id, Product.unit)
                .where(Product.id.in_(pids), Product.deleted_at.is_(None),
                       Product.is_active == True)  # noqa: E712
            )).all()
        }
        for pid, code in (await session.execute(
                select(ProductBarcode.product_id, ProductBarcode.barcode)
                .where(ProductBarcode.product_id.in_(pids)))).all():
            barcodes.setdefault(pid, []).append(code)

    needle = (q or "").strip().lower()
    items: list[dict] = []
    for row in selected:
        prod = products.get(row.product_id)
        if prod is None:
            continue
        codes = barcodes.get(row.product_id, [])
        if needle:
            hay = f"{prod[1]} {prod[2] or ''} {' '.join(codes)}".lower()
            if needle not in hay:
                continue
        st = state_of(row.end_date)
        items.append({
            "product_id": prod[0],
            "name": prod[1],
            "external_id": prod[2],
            "barcodes": codes,
            "unit": prod[3],
            "production_date": row.production_date.isoformat() if row.production_date else None,
            "end_date": row.end_date.isoformat(),
            "days_left": (row.end_date - today).days,
            "status": st,
        })
        if len(items) >= limit:
            break

    return {
        "today": today.isoformat(),
        "scope": norm,
        "days": days,
        "branch_id": bid,
        "counts": counts,
        "items": items,
    }
