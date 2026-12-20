"""Kitchen v2 narx siyosati (spec v2 U08): chegirma, xizmat haqi, ofitsiant komissiyasi.

- **Snapshot.** Buyurtmaga birinchi taom yuborilganda filial sozlamasi (xizmat haqi %, komissiya %) va uning versiyasi
  buyurtmaga yoziladi; keyin sozlama o'zgarsa ham yuborilgan buyurtma o'sha snapshot bilan hisoblanadi.
- **Hisob.** items_gross = Σ (to'lanadigan miqdor × narx); chegirma (faqat OWNER/MANAGER) — summa yoki foiz;
  items_net = gross − chegirma; service = items_net × xizmat% ; total = items_net + service;
  komissiya = items_net × komissiya% (ofitsiantsiz/egasining buyurtmasi — 0; xizmat haqidan hisoblanmaydi).
- **Yaxlitlash.** Pul Decimal, 0.01, HALF_UP. Chegirma va xizmat haqi qatorlarga proporsional taqsimlanadi (eng katta
  qoldiq usuli, teng qoldiqda qator id bo'yicha) — qator ulushlari yig'indisi jamiga AYNAN teng.
- **PAID**'da hammasi muzlaydi (recompute qatorlarga tegmaydi); qaytarish/reversal shu muzlagan qiymatdan.
"""
from __future__ import annotations

from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal
from typing import Iterable, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.kitchen.v2.models import KitchenBranchSettings

ZERO = Decimal("0")
CENT = Decimal("0.01")
HUNDRED = Decimal("100")


def q2(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(CENT, rounding=ROUND_HALF_UP)


def percent_of(base: Decimal, rate: Optional[Decimal]) -> Decimal:
    if not rate:
        return ZERO
    return (Decimal(str(base)) * Decimal(str(rate)) / HUNDRED).quantize(CENT, rounding=ROUND_HALF_UP)


def allocate(total: Decimal, weights: Iterable[tuple[int, Decimal]]) -> dict[int, Decimal]:
    """`total` ni og'irliklarga proporsional taqsimlaydi; yig'indi aynan `total` (eng katta qoldiq, keyin id)."""
    rows = [(k, Decimal(str(w))) for k, w in weights]
    out = {k: ZERO for k, _ in rows}
    total = q2(total)
    base = sum((w for _, w in rows if w > 0), ZERO)
    if total <= 0 or base <= 0:
        return out
    raw = {k: (total * w / base) if w > 0 else ZERO for k, w in rows}
    floor = {k: v.quantize(CENT, rounding=ROUND_DOWN) for k, v in raw.items()}
    left = int(((total - sum(floor.values(), ZERO)) / CENT).to_integral_value())
    order = sorted((k for k, w in rows if w > 0), key=lambda k: (-(raw[k] - floor[k]), k))
    for k in order[:max(0, left)]:
        floor[k] += CENT
    out.update(floor)
    return out


# ---------- sozlamalar ----------
async def get_settings(session: AsyncSession, branch_id: int, *, lock: bool = False) -> Optional[KitchenBranchSettings]:
    q = select(KitchenBranchSettings).where(KitchenBranchSettings.branch_id == branch_id)
    if lock:
        q = q.with_for_update().execution_options(populate_existing=True)
    return (await session.execute(q)).scalar_one_or_none()


def settings_out(branch_id: int, s: Optional[KitchenBranchSettings]) -> dict:
    return {
        "branch_id": branch_id, "version": int(s.version) if s else 0,
        "service_charge": {"enabled": bool(s and s.service_charge_enabled),
                           "rate_percent": str(q2(s.service_charge_rate if s else 0))},
        "waiter_commission": {"enabled": bool(s and s.waiter_commission_enabled),
                              "rate_percent": str(q2(s.waiter_commission_rate if s else 0))},
        "carry_forward": {"enabled": bool(s and s.carry_forward_enabled)},
        # CR3: bo'limsiz taomni rad etish va ochiq ticketga qo'shish (ikkalasi standart o'chiq)
        "tickets": {"station_required": bool(s and getattr(s, "station_required", False)),
                    "merge_open_tickets": bool(s and getattr(s, "merge_open_tickets", False))},
        # CR11: kassirning stolli o'ziga xizmat sotuvi; xizmat haqi olinadimi (standart — yo'q)
        "self_service": {"enabled": bool(s and getattr(s, "self_service_enabled", False)),
                         "service_charge": bool(s and getattr(s, "self_service_service_charge", False))},
        "currency": "UZS", "money_scale": 2,
    }


async def snapshot(session: AsyncSession, order) -> None:
    """Birinchi yuborishda: filial sozlamasi buyurtmaga muzlaydi (keyingi o'zgarish yuborilgan buyurtmaga tegmaydi)."""
    if order.pricing_policy_version is not None:
        return
    s = await get_settings(session, order.branch_id)
    order.pricing_policy_version = int(s.version) if s else 0
    order.service_rate = q2(s.service_charge_rate) if (s and s.service_charge_enabled) else ZERO
    order.commission_rate = q2(s.waiter_commission_rate) if (s and s.waiter_commission_enabled) else ZERO


async def snapshot_self_service(session: AsyncSession, order) -> None:
    """O'ziga xizmat hisobi (CR11) ochilganda: yuborish (send) yo'q — narx siyosati shu paytda muzlaydi. Ofitsiant yo'q —
    komissiya 0; xizmat haqi faqat filial sozlamasida «o'ziga xizmatda ham» belgilangan bo'lsa (egasining qarori)."""
    if order.pricing_policy_version is not None:
        return
    s = await get_settings(session, order.branch_id)
    order.pricing_policy_version = int(s.version) if s else 0
    charge = bool(s and s.service_charge_enabled and getattr(s, "self_service_service_charge", False))
    order.service_rate = q2(s.service_charge_rate) if charge else ZERO
    order.commission_rate = ZERO


# ---------- buyurtma hisobi ----------
def recompute_unpaid(order, billable) -> None:
    """To'lanmagan buyurtma: qator summalari, chegirma va xizmat haqi ulushlari, jami va komissiya."""
    lines = [(it, billable(it)) for it in order.items]
    gross_by = {it.id: q2(max(ZERO, q) * q2(it.price)) for it, q in lines}
    gross = sum(gross_by.values(), ZERO)
    if order.discount_percent is not None:
        discount = min(gross, percent_of(gross, order.discount_percent))
    else:
        discount = min(gross, q2(order.discount_amount or 0))
    disc_by = allocate(discount, gross_by.items())
    net_by = {k: gross_by[k] - disc_by.get(k, ZERO) for k in gross_by}
    net = gross - discount
    service = percent_of(net, order.service_rate)
    serv_by = allocate(service, net_by.items())
    for it, _q in lines:
        it.discount = disc_by.get(it.id, ZERO)
        it.amount = net_by.get(it.id, ZERO)
        it.service_amount = serv_by.get(it.id, ZERO)
    order.discount_amount = discount
    order.service_amount = service
    order.total_amount = net + service
    order.commission_amount = percent_of(net, order.commission_rate) if order.waiter_id else ZERO


def totals_out(order) -> dict:
    """Server hisoblagan jamlar (client qayta hisoblamaydi). Moliyaviy — COOK ga berilmaydi."""
    gross = sum((q2(it.amount) + q2(it.discount or 0) for it in order.items), ZERO)
    net = sum((q2(it.amount) for it in order.items), ZERO)
    return {
        "items_gross": str(q2(gross)), "discount_total": str(q2(order.discount_amount or 0)), "items_net": str(q2(net)),
        "service_total": str(q2(order.service_amount or 0)), "total": str(q2(order.total_amount or 0)),
        "waiter_commission": str(q2(order.commission_amount or 0)),
        "discount_percent": str(q2(order.discount_percent)) if order.discount_percent is not None else None,
        "service_rate_percent": str(q2(order.service_rate or 0)), "commission_rate_percent": str(q2(order.commission_rate or 0)),
        "pricing_policy_version": order.pricing_policy_version,
    }


def refund_shares(order, refund_total: Decimal, done_service: Decimal, done_commission: Decimal, *,
                  final: bool) -> tuple[Decimal, Decimal]:
    """Qaytgan summaning xizmat haqi ulushi va kamayadigan komissiya — to'langan summaga proporsional; oxirgi qaytarish
    qolganini oladi (jami muzlagan qiymatdan oshmaydi)."""
    total = q2(order.total_amount or 0)
    service, commission = q2(order.service_amount or 0), q2(order.commission_amount or 0)
    if final or total <= 0:
        return max(ZERO, service - done_service), max(ZERO, commission - done_commission)
    s = min(max(ZERO, service - done_service), q2(service * refund_total / total))
    c = min(max(ZERO, commission - done_commission), q2(commission * (refund_total - s) / max(CENT, total - service)))
    return s, c
