"""Kitchen v2 hodisalari — ko'rinish (visibility) qoidalari, konvert, cursor va durable outbox.

Bitta manba uchta yo'l uchun: `GET /kitchen/v2/events` (HTTP replay), `WSS /kitchen/v2/ws` (replay + jonli) va
jonli kanalga nashr. Qoidalar (spec A5/B6):
- tenant: faqat o'z kompaniyasi (kanal tenant bo'yicha, bu yerda qayta tekshirilmaydi);
- filial: faqat ulanishning filiali; kompaniya miqyosidagi hodisa (`branch_id = NULL`) — faqat shu resursni
  o'qishga ruxsati bor rollarga (`COMPANY_WIDE`);
- COOK — o'z bo'limlari (station) hodisalari + bo'limsiz oshxona signallari (`COOK_UNSCOPED_EVENTS`);
- WAITER — `kitchen.item.ready` faqat o'ziga yo'naltirilgani (`target_user_id`);
- rolga bog'liq turlar (`ROLE_EVENTS`): sotuv/kassa/smena hodisalari oshpazga bormaydi;
- noma'lum tur — default-deny (`KNOWN_EVENTS`).

Hodisa — o'zgarish signali: id'lar va versiya, PII/moliya yo'q. `resource_type` qaysi obyektning `version`i
ekanini aytadi, `invalidate` — Flutter qayta o'qiydigan ro'yxatlar (maslahat, vakolat emas).
"""
from __future__ import annotations

import base64
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Iterable, Optional

from sqlalchemy import and_, or_
from sqlalchemy.ext.asyncio import AsyncSession

from apps.kitchen.v2.models import KitchenEvent

PROTOCOL_VERSION = 1

# tur → (resource_type, invalidate ro'yxati)
EVENT_CATALOG: dict[str, tuple[str, tuple[str, ...]]] = {
    "order.changed": ("order", ("order", "open_orders", "map")),
    "ticket.changed": ("ticket", ("queue", "ticket", "order")),
    "kitchen.item.ready": ("order", ("order", "open_orders")),
    "availability.changed": ("availability", ("availability", "menu")),
    "occupancy.changed": ("place", ("map", "open_orders")),
    "reservation.changed": ("reservation", ("reservations", "map")),
    "layout.changed": ("layout", ("map", "layout")),
    "kitchen.day.closed": ("day", ("day", "availability")),
    "kitchen.day.reopened": ("day", ("day", "availability")),
    "attendance.changed": ("attendance", ("attendance",)),
    "print.job.changed": ("print_job", ("print_jobs", "order")),
    "image.ready": ("image", ("catalog",)),
    "catalog.changed": ("catalog", ("catalog", "menu")),
    "settings.changed": ("settings", ("settings",)),
    # Kassir oqimlari (spec B5): sotuv/qaytarish, mijoz balansi, sotuv nuqtasi (smena), to'lov kassasi
    "sale.changed": ("sale", ("sales", "sale", "till_summary", "order")),
    "customer.balance.changed": ("customer", ("customer", "customers")),
    "sales_station.changed": ("sales_station", ("sales_station", "stations")),
    "cashbox.changed": ("cashbox", ("cashboxes", "payment_accounts")),
}
KNOWN_EVENTS = frozenset(EVENT_CATALOG)

# COOK: bo'limsiz (station_id NULL) hodisalardan faqat shular
COOK_UNSCOPED_EVENTS = ("ticket.changed", "kitchen.item.ready", "availability.changed", "kitchen.day.closed",
                        "kitchen.day.reopened", "layout.changed")

# Rolga bog'liq turlar: ro'yxatda bo'lmagan tur — hamma rolga (filial/bo'lim qoidalari bilan)
ROLE_EVENTS: dict[str, frozenset[str]] = {
    "sale.changed": frozenset({"OWNER", "MANAGER", "CASHIER"}),
    "customer.balance.changed": frozenset({"OWNER", "MANAGER", "CASHIER", "WAITER"}),
    "sales_station.changed": frozenset({"OWNER", "MANAGER", "CASHIER"}),
    "cashbox.changed": frozenset({"OWNER", "MANAGER", "CASHIER"}),
}
# Kompaniya miqyosida (branch_id NULL) bo'lishi mumkin bo'lgan turlar
COMPANY_WIDE = frozenset({"customer.balance.changed", "cashbox.changed", "catalog.changed", "settings.changed", "image.ready"})


# ---------- cursor ----------
def encode_cursor(last_id: int) -> str:
    return base64.urlsafe_b64encode(f"id:{last_id}".encode()).decode().rstrip("=")


def decode_cursor(cursor: Optional[str]) -> Optional[int]:
    if not cursor:
        return None
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
        kind, value = raw.split(":", 1)
        if kind != "id":
            raise ValueError
        return int(value)
    except Exception as exc:  # noqa: BLE001
        from apps.kitchen.v2 import errors as E
        raise E.bad("CURSOR_INVALID", "cursor yaroqsiz — ro'yxatni boshidan so'rang") from exc


def event_id_of(event_id: Any) -> Optional[int]:
    """`evt-123` → 123 (jonli xabardan)."""
    try:
        s = str(event_id or "")
        return int(s[4:]) if s.startswith("evt-") else None
    except ValueError:
        return None


# ---------- ko'rinish ----------
@dataclass
class Scope:
    """Bitta ulanish / so'rovning ruxsat doirasi."""
    tenant_id: Optional[int]
    user_id: int
    role: str                      # OWNER | MANAGER | CASHIER | WAITER | COOK | STOREKEEPER
    branch_id: Optional[int]
    station_ids: set[int] = field(default_factory=set)

    @classmethod
    def of(cls, ctx) -> "Scope":
        return cls(tenant_id=ctx.tenant_id, user_id=ctx.user_id, role=str(getattr(ctx.role, "value", ctx.role)),
                   branch_id=ctx.branch_id, station_ids=set(ctx.station_ids or ()))

    def company_wide_types(self) -> frozenset[str]:
        return frozenset(t for t in COMPANY_WIDE if self.role in ROLE_EVENTS.get(t, {self.role}))


def visible(scope: Scope, ev: Any) -> bool:
    """Hodisa (KitchenEvent yoki jonli dict) shu doiraga ko'rinadimi — HTTP va WS uchun bitta qoida."""
    g = (lambda k: ev.get(k)) if isinstance(ev, dict) else (lambda k: getattr(ev, k, None))
    type_ = g("type")
    if type_ not in KNOWN_EVENTS:
        return False
    roles = ROLE_EVENTS.get(type_)
    if roles is not None and scope.role not in roles:
        return False
    branch = g("branch_id")
    if branch is None:
        if type_ not in COMPANY_WIDE:
            return False
    elif scope.branch_id is None or int(branch) != int(scope.branch_id):
        return False
    if scope.role == "COOK":
        station = g("station_id")
        if station is not None:
            if int(station) not in scope.station_ids:
                return False
        elif type_ not in COOK_UNSCOPED_EVENTS:
            return False
    if scope.role == "WAITER" and type_ == "kitchen.item.ready":
        target = g("target_user_id")
        if target is None or int(target) != int(scope.user_id):
            return False
    return True


def sql_filter(scope: Scope):
    """`visible()` ning SQL ko'rinishi — replay va HTTP events uchun (bir xil natija)."""
    allowed_types = [t for t in KNOWN_EVENTS if scope.role in ROLE_EVENTS.get(t, {scope.role})]
    clauses = [KitchenEvent.type.in_(allowed_types)]
    cw = list(scope.company_wide_types())
    branch_clause = KitchenEvent.branch_id == scope.branch_id
    if cw:
        branch_clause = or_(branch_clause, and_(KitchenEvent.branch_id.is_(None), KitchenEvent.type.in_(cw)))
    clauses.append(branch_clause)
    if scope.role == "COOK":
        clauses.append(or_(KitchenEvent.station_id.in_(sorted(scope.station_ids) or [-1]),
                           and_(KitchenEvent.station_id.is_(None), KitchenEvent.type.in_(COOK_UNSCOPED_EVENTS))))
    if scope.role == "WAITER":
        clauses.append(or_(KitchenEvent.type != "kitchen.item.ready", KitchenEvent.target_user_id == scope.user_id))
    return and_(*clauses)


# ---------- konvert ----------
def _iso(dt: Any) -> Optional[str]:
    if isinstance(dt, datetime):
        return dt.isoformat(timespec="seconds")
    return str(dt) if dt else None


def envelope(ev: KitchenEvent) -> dict[str, Any]:
    """Tekis konvert (EventOut bilan mos) — HTTP, WS replay va jonli nashr bir xil."""
    rt, inv = EVENT_CATALOG.get(ev.type, (None, ()))
    return {
        "type": ev.type, "event_id": f"evt-{ev.id}", "cursor": encode_cursor(ev.id) if ev.id else None,
        "branch_id": ev.branch_id, "station_id": ev.station_id, "order_id": ev.order_id, "ticket_id": ev.ticket_id,
        "version": ev.version, "resource_type": rt, "operation_id": ev.operation_id,
        "target_user_id": ev.target_user_id, "occurred_at": _iso(ev.occurred_at),
        "payload": dict(ev.payload or {}), "invalidate": list(inv),
    }


# ---------- durable outbox (ctx'siz yo'llar: sotuv, qaytarish, mijoz balansi, kassa, smena) ----------
def outbox(session: AsyncSession, type_: str, *, branch_id: Optional[int], station_id: Optional[int] = None,
           order_id: Optional[int] = None, ticket_id: Optional[int] = None, version: Optional[int] = None,
           target_user_id: Optional[int] = None, payload: Optional[dict] = None, dedupe_key: Optional[str] = None,
           ) -> Optional[KitchenEvent]:
    """Hodisani domen yozuvi bilan BIR tranzaksiyada `kitchen_events` ga qo'shadi; commitdan keyin jonli kanalga
    `apps/realtime/emitter.py` chiqaradi (yoki kitchen `publish_pending`). `dedupe_key` — bir tranzaksiyada bir xil
    hodisa ikki marta yozilmasin (masalan, bir mijoz balansi bir necha marta o'zgarsa)."""
    if type_ not in KNOWN_EVENTS:
        raise ValueError(f"noma'lum hodisa turi: {type_}")
    if dedupe_key:
        seen = session.info.setdefault("rt_outbox_seen", set())
        if dedupe_key in seen:
            return None
        seen.add(dedupe_key)
    ev = KitchenEvent(branch_id=branch_id, station_id=station_id, type=type_, order_id=order_id, ticket_id=ticket_id,
                      target_user_id=target_user_id, version=version, payload=payload or {},
                      occurred_at=datetime.now().astimezone())
    session.add(ev)
    return ev


def filter_visible(scope: Scope, rows: Iterable[KitchenEvent]) -> list[KitchenEvent]:
    return [r for r in rows if visible(scope, r)]
