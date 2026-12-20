"""Savat ostidagi tavsiyalar («Yana nimadir qo'shasizmi?») — `GET /mobile/companies/{tid}/recommendations`.

Manbalar, ustuvorlik tartibida (dublikatsiz, savatdagilar chiqmaydi, faqat shu filialda narxi bor faol tovarlar):
1. **Birga sotib olinadi** — savatdagi tovarlar bilan bir chekda eng ko'p sotilganlar (oxirgi 90 kun, shu filial);
2. **Shu kategoriyadan** — savatdagi tovarlar kategoriyasidagi boshqa tovarlar (chegirmalisi, keyin ommabopi oldin);
3. **Chegirmalilar** — hozir faol aksiyadagi tovarlar (chegirma foizi bo'yicha);
4. **Ommabop** — filialda oxirgi 30 kunda eng ko'p sotilganlar. Savat bo'sh — 3 va 4.

Tez javob (≤ 300 ms) uchun og'ir so'rovlar — «birga sotilgan» va «ommabop» — jarayon xotirasida keshlanadi (30 daqiqa,
tenant + filial (+ savat) kaliti). Narx/aksiya keshlanmaydi — har so'rovda joriy.
"""
from __future__ import annotations

import time
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from apps.customer.promo_pricing import Offer
from apps.product.models import Product
from apps.sale.models import Sale, SaleItem, SaleStatus

CACHE_TTL = 30 * 60
TOGETHER_DAYS = 90
POPULAR_DAYS = 30
POOL = 60
_cache: dict[tuple, tuple[float, list[int]]] = {}


def clear_cache() -> None:
    _cache.clear()


def _cached(key: tuple) -> Optional[list[int]]:
    hit = _cache.get(key)
    if hit is not None and hit[0] > time.monotonic():
        return hit[1]
    return None


def _store(key: tuple, value: list[int]) -> list[int]:
    if len(_cache) > 5000:                     # xotira chegarasi — eskilari tozalanadi
        now = time.monotonic()
        for k in [k for k, (exp, _v) in _cache.items() if exp <= now][:2500] or list(_cache)[:2500]:
            _cache.pop(k, None)
    _cache[key] = (time.monotonic() + CACHE_TTL, value)
    return value


def _sales_filter(q, branch_id: Optional[int], since: datetime):
    q = q.where(Sale.deleted_at.is_(None), Sale.status != SaleStatus.CANCELLED, Sale.created_at >= since)
    return q.where(Sale.branch_id == branch_id) if branch_id is not None else q


async def popular(session: AsyncSession, tid: int, branch_id: Optional[int]) -> list[int]:
    key = ("popular", tid, branch_id)
    hit = _cached(key)
    if hit is not None:
        return hit
    since = datetime.now() - timedelta(days=POPULAR_DAYS)
    q = _sales_filter(select(SaleItem.product_id, func.count(func.distinct(SaleItem.sale_id)).label("n"))
                      .join(Sale, Sale.id == SaleItem.sale_id), branch_id, since)
    rows = (await session.execute(q.group_by(SaleItem.product_id).order_by(func.count(func.distinct(SaleItem.sale_id)).desc(),
                                                                           SaleItem.product_id).limit(POOL))).all()
    return _store(key, [r[0] for r in rows])


async def bought_together(session: AsyncSession, tid: int, branch_id: Optional[int], cart_ids: list[int]) -> list[int]:
    if not cart_ids:
        return []
    key = ("together", tid, branch_id, tuple(sorted(cart_ids)))
    hit = _cached(key)
    if hit is not None:
        return hit
    since = datetime.now() - timedelta(days=TOGETHER_DAYS)
    other = aliased(SaleItem)
    q = (select(other.product_id, func.count(func.distinct(other.sale_id)))
         .select_from(SaleItem)
         .join(other, (other.sale_id == SaleItem.sale_id) & (other.product_id != SaleItem.product_id))
         .join(Sale, Sale.id == SaleItem.sale_id)
         .where(SaleItem.product_id.in_(cart_ids), other.product_id.not_in(cart_ids)))
    q = _sales_filter(q, branch_id, since)
    rows = (await session.execute(q.group_by(other.product_id).order_by(func.count(func.distinct(other.sale_id)).desc(),
                                                                        other.product_id).limit(POOL))).all()
    return _store(key, [r[0] for r in rows])


async def _active(session: AsyncSession, ids: list[int]) -> set[int]:
    """Faol, o'chirilmagan tovarlar (nomzodlar kichik to'plam — bo'laklab)."""
    out: set[int] = set()
    for i in range(0, len(ids), 5000):
        chunk = ids[i:i + 5000]
        out.update(r[0] for r in (await session.execute(select(Product.id).where(
            Product.id.in_(chunk), Product.deleted_at.is_(None), Product.is_active.is_(True),
            Product.is_bundle.is_(False)))).all())
    return out


async def recommend(session: AsyncSession, tid: int, branch_id: Optional[int], cart_ids: list[int],
                    offers: dict[int, Offer], limit: int) -> list[int]:
    """Tavsiya qilinadigan tovar id lari (tartibda). `offers` — shu filialda narxi bor tovarlar (aksiya bilan)."""
    exclude = set(cart_ids)
    if limit <= 0 or not (set(offers) - exclude):
        return []
    pop = await popular(session, tid, branch_id)
    pop_rank = {pid: i for i, pid in enumerate(pop)}
    candidates: list[list[int]] = []
    if cart_ids:
        candidates.append(await bought_together(session, tid, branch_id, cart_ids))
        cart_cats = {r[0] for r in (await session.execute(select(Product.category_id).where(
            Product.id.in_(cart_ids), Product.category_id.is_not(None)))).all()}
        if cart_cats:
            same = [r[0] for r in (await session.execute(select(Product.id).where(
                Product.category_id.in_(cart_cats), Product.deleted_at.is_(None), Product.is_active.is_(True),
                Product.is_bundle.is_(False)))).all()]
            same = [pid for pid in same if pid in offers and pid not in exclude]
            same.sort(key=lambda pid: (not offers[pid].discounted, pop_rank.get(pid, 10**9), pid))
            candidates.append(same)
    candidates.append(sorted((pid for pid, o in offers.items() if o.discounted and pid not in exclude),
                             key=lambda pid: (-offers[pid].percent, pid)))
    candidates.append(pop)
    ordered: list[int] = []
    seen: set[int] = set(exclude)
    for group in candidates:
        for pid in group:
            if pid not in seen and pid in offers:
                seen.add(pid)
                ordered.append(pid)
    if not ordered:
        return []
    active = await _active(session, ordered[: max(limit * 6, 120)])
    return [pid for pid in ordered if pid in active][:limit]
