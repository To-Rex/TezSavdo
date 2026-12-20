"""Mijoz ilovasi narxi: oddiy narx (filial → kompaniya → umumiy) ustiga hozir faol aksiyalar.

Kassa (POS) bilan bir xil manba — `promotions`: alohida «eski narx» maydoni yuritilmaydi.

- **Sotiladigan narx (`price`)** — tovarga tushadigan eng arzon «Tovarga chegirma» (PRODUCT) aksiyasi: foiz, summa
  yoki belgilangan narx; `old_price` — chegirmagacha (oddiy) narx. Aksiya yo'q — `old_price` yo'q (`price` avvalgidek).
- Aksiya faol: `is_active`, o'chirilmagan, kompaniyaniki yoki umumiy, filiali `NULL` yoki so'ralgan filial, sana
  oralig'ida (tugash kuni ham kiradi), hafta kuni va vaqt oralig'ida. Qamrov: tovarlar / kategoriyalar / hamma.
- Miqdor shartli aksiya (`min_qty` > 1), N+M, to'plam — bir dona narxini o'zgartirmaydi (savatga bog'liq); ular
  yorliq bo'lib chiqadi («2+1», «−10% (kamida 3 ta)»). Savat summasi aksiyasi tovarga bog'lanmaydi.
- Bir nechta aksiya mos kelsa — eng past narx; teng bo'lsa ustuvorlik (`priority`) kattasi, keyin kichik id.
- Pul 0.01, HALF_UP. Natija 0 dan katta va oddiy narxdan kichik bo'lsagina chegirma hisoblanadi.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Iterable, Optional

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from apps.product.models import Product
from apps.promotion import rules
from apps.promotion.models import Promotion

_TWO = Decimal("0.01")
LABEL_MAX = 20


@dataclass
class Offer:
    price: Decimal                     # sotiladigan narx (aksiya bo'lsa — chegirmali)
    old_price: Optional[Decimal] = None
    promotion_id: Optional[int] = None
    promotion_name: Optional[str] = None
    branch_id: Optional[int] = None    # oddiy narx qaysi filialdan (kompaniya/umumiy — None)

    @property
    def discounted(self) -> bool:
        return self.old_price is not None and self.old_price > self.price

    @property
    def percent(self) -> int:
        if not self.discounted:
            return 0
        return int(((Decimal(1) - self.price / self.old_price) * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


@dataclass
class ActivePromo:
    id: int
    name: str
    kind: str
    scope: str
    discount_type: str
    value: Decimal
    min_qty: Decimal
    priority: int
    product_ids: set[int] = field(default_factory=set)
    category_ids: set[int] = field(default_factory=set)
    label: str = ""

    def covers(self, product_id: int, category_id: Optional[int]) -> bool:
        if self.scope == "ALL":
            return True
        if self.scope == "CATEGORIES":
            return category_id is not None and category_id in self.category_ids
        return product_id in self.product_ids

    @property
    def sets_unit_price(self) -> bool:
        return self.kind == "PRODUCT" and Decimal(str(self.min_qty or 0)) <= 1

    def unit_price(self, base: Decimal) -> Optional[Decimal]:
        v = Decimal(str(self.value or 0))
        if self.discount_type == "PERCENT":
            out = base * (Decimal(100) - v) / Decimal(100)
        elif self.discount_type == "AMOUNT":
            out = base - v
        else:                                    # FIXED_PRICE
            out = v
        out = out.quantize(_TWO, rounding=ROUND_HALF_UP)
        return out if Decimal(0) < out < base else None


def _label_for(p: Promotion) -> str:
    """Bir dona narxini o'zgartirmaydigan aksiya uchun qisqa yorliq (≤ 20 belgi)."""
    text = rules.rule_text(kind=p.kind, discount_type=getattr(p.discount_type, "value", p.discount_type), value=p.value,
                           buy_qty=p.buy_qty, get_qty=p.get_qty, get_discount_percent=p.get_discount_percent,
                           min_qty=p.min_qty, min_amount=p.min_amount, max_discount=p.max_discount, max_uses=0)
    return text if len(text) <= LABEL_MAX else "Aksiya"


def _in_schedule(p: Promotion, now: datetime) -> bool:
    days = rules.normalize_days(p.days_of_week)
    if days and str(now.isoweekday()) not in days.split(","):
        return False
    tf, tt = rules.normalize_time(p.time_from), rules.normalize_time(p.time_to)
    hm = now.strftime("%H:%M")
    return not ((tf and hm < tf) or (tt and hm >= tt))


async def load_promotions(session: AsyncSession, tid: int, branch_id: Optional[int],
                          now: Optional[datetime] = None) -> list[ActivePromo]:
    """Hozir faol, tovarga tegishli aksiyalar (CART — tovarga bog'lanmagani uchun kirmaydi)."""
    now = now or datetime.now()
    day0 = now.replace(hour=0, minute=0, second=0, microsecond=0)
    q = (select(Promotion).options(selectinload(Promotion.products), selectinload(Promotion.categories))
         .where(Promotion.deleted_at.is_(None), Promotion.is_active.is_(True), Promotion.kind != "CART",
                or_(Promotion.company_id == tid, Promotion.company_id.is_(None)),
                or_(Promotion.start_date.is_(None), Promotion.start_date < day0 + timedelta(days=1)),
                or_(Promotion.end_date.is_(None), Promotion.end_date >= day0)))
    q = q.where(or_(Promotion.branch_id.is_(None), Promotion.branch_id == branch_id)) if branch_id is not None \
        else q.where(Promotion.branch_id.is_(None))
    out = []
    for p in (await session.execute(q.order_by(Promotion.id))).scalars().all():
        if not _in_schedule(p, now):
            continue
        out.append(ActivePromo(
            id=p.id, name=(p.receipt_text or p.name or "").strip() or p.name, kind=p.kind, scope=p.scope,
            discount_type=str(getattr(p.discount_type, "value", p.discount_type)), value=Decimal(str(p.value or 0)),
            min_qty=Decimal(str(p.min_qty or 0)), priority=int(p.priority or 0),
            product_ids={x.product_id for x in p.products}, category_ids={x.category_id for x in p.categories},
            label=_label_for(p)))
    return out


async def category_map(session: AsyncSession, product_ids: Iterable[int]) -> dict[int, Optional[int]]:
    ids = list(set(product_ids))
    out: dict[int, Optional[int]] = {}
    for i in range(0, len(ids), 5000):
        chunk = ids[i:i + 5000]
        out.update(dict((await session.execute(select(Product.id, Product.category_id).where(Product.id.in_(chunk)))).all()))
    return out


def apply(base: dict[int, tuple[Decimal, Optional[int]]], categories: dict[int, Optional[int]],
          promos: list[ActivePromo]) -> tuple[dict[int, Offer], dict[int, list[str]]]:
    """(tovar → Offer, tovar → aksiya yorliqlari). `base`: tovar → (oddiy narx, narx filiali)."""
    offers: dict[int, Offer] = {}
    labels: dict[int, list[str]] = {}
    for pid, (price, branch) in base.items():
        price = Decimal(str(price))
        offer = Offer(price=price, branch_id=branch)
        best: Optional[tuple[Decimal, int, int, ActivePromo]] = None
        cat = categories.get(pid)
        for promo in promos:
            if not promo.covers(pid, cat):
                continue
            if promo.sets_unit_price:
                unit = promo.unit_price(price)
                if unit is not None:
                    key = (unit, -promo.priority, promo.id, promo)
                    if best is None or key[:3] < best[:3]:
                        best = key
            elif promo.label and promo.label not in labels.get(pid, []):
                labels.setdefault(pid, []).append(promo.label)
        if best is not None:
            promo = best[3]
            offer = Offer(price=best[0], old_price=price, promotion_id=promo.id, promotion_name=promo.name, branch_id=branch)
        offers[pid] = offer
    return offers, labels


async def offers_for(session: AsyncSession, tid: int, branch_id: Optional[int],
                     base: dict[int, tuple[Decimal, Optional[int]]], *, now: Optional[datetime] = None,
                     ) -> tuple[dict[int, Offer], dict[int, list[str]]]:
    """Berilgan tovarlar (oddiy narxlari bilan) uchun aksiya narxi va yorliqlar."""
    if not base:
        return {}, {}
    promos = await load_promotions(session, tid, branch_id, now)
    if not promos:
        return {pid: Offer(price=Decimal(str(p)), branch_id=b) for pid, (p, b) in base.items()}, {}
    need_cats = any(p.scope == "CATEGORIES" for p in promos)
    cats = await category_map(session, base.keys()) if need_cats else {}
    return apply(base, cats, promos)


def clean_labels(raw) -> list[str]:
    """Admin yorliqlari: matn, bo'sh emas, ≤ 20 belgi, takrorsiz (tartib saqlanadi)."""
    out: list[str] = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, str):
            continue
        text = item.strip()
        if text and len(text) <= LABEL_MAX and text not in out:
            out.append(text)
    return out
