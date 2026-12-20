"""Reset auditi yozuvlari — faqat tozalash paytida ishlaydi (normal so'rovlarda emas).

`capture_sales` o'chirishdan OLDIN sotuvlar snapshotini oladi; `record_reset`
tranzaksiya ichida audit qatorini qo'shadi (chaqiruvchi commit qiladi).
"""
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.audit.models import ResetAudit
from apps.sale.models import Sale

# Haddan tashqari katta bazada ham xotirani cheklash (audit uchun 200k yetarli;
# keyingi resetlar yangi qator yozadi).
_SALES_CAP = 200_000


def _iso(value) -> Optional[str]:
    return value.isoformat(sep=" ", timespec="seconds") if value else None


async def capture_sales(session: AsyncSession, branch_id: Optional[int] = None) -> list[dict]:
    """O'chirilishidan OLDIN sotuvlarning ID/manba snapshoti (JSONB uchun tayyor)."""
    q = select(Sale.id, Sale.external_id, Sale.sold_at, Sale.total_amount, Sale.branch_id)
    if branch_id is not None:
        q = q.where(Sale.branch_id == branch_id)
    # Eng yangi sotuvlar birinchi (cheklovga tushsa, eng so'nggilari saqlanadi —
    # ularni qidirish ehtimoli yuqori; to'liq son `counts.sales` da).
    rows = (await session.execute(q.order_by(Sale.id.desc()).limit(_SALES_CAP))).all()
    return [
        {
            "id": r[0],
            "external_id": r[1],
            "sold_at": _iso(r[2]),
            "total": str(r[3]) if r[3] is not None else None,
            "branch_id": r[4],
        }
        for r in rows
    ]


def record_reset(
    session: AsyncSession,
    *,
    kind: str,
    scope: str,
    actor: Optional[str] = None,
    counts: Optional[dict] = None,
    sales: Optional[list[dict]] = None,
    branch_id: Optional[int] = None,
    branch_name: Optional[str] = None,
) -> None:
    """Audit qatorini joriy tranzaksiyaga qo'shadi (commit — chaqiruvchida)."""
    session.add(ResetAudit(
        kind=kind,
        scope=scope or "",
        actor=actor,
        counts=counts or {},
        sales=sales or [],
        branch_id=branch_id,
        branch_name=branch_name,
    ))
