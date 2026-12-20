"""Kitchen v2 transport: rol/filial konteksti, ruxsatlar, Decimal turlari, vaqt, cursor,
`expected_version`, `Idempotency-Key` va hodisalar (outbox).

- Pul JSON'da string `"45000.00"` (2 kasr, HALF_UP), miqdor `"2.500"` (3 kasr).
- Vaqt RFC3339 offset bilan (filial vaqt zonasi — `KITCHEN_TZ`, standart Asia/Tashkent); saqlash UTC.
- Xodim (MANAGER/CASHIER/WAITER/COOK/STOREKEEPER) biriktirilgan filialida ishlaydi; bo'sh —
  403 BRANCH_ASSIGNMENT_REQUIRED; boshqa filial id si — 404. OWNER (CEO/ADMIN/SUPERADMIN) o'z
  kompaniyasi filialini `branch_id` bilan beradi.
- Barcha mutatsiyalar `Idempotency-Key` bilan: bir xil kalit + bir xil body — birinchi javob
  (`Idempotency-Replayed: true`); boshqa body — 409 IDEMPOTENCY_PAYLOAD_MISMATCH; tugamagan —
  409 OPERATION_IN_PROGRESS. Domen yozuvi, hodisa va idempotency javobi bir tranzaksiyada.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from enum import Enum
from typing import Annotated, Any, Awaitable, Callable, Optional
from zoneinfo import ZoneInfo

from fastapi import Header, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, BeforeValidator, PlainSerializer
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from apps.branch.models import Branch
from apps.kitchen.v2 import errors as E
from apps.kitchen.v2.models import KitchenEvent, KitchenIdempotencyKey, KitchenStationMember
from apps.user.models import User, UserType
from config import tenancy

TZ_NAME = os.getenv("KITCHEN_TZ", "Asia/Tashkent")
MONEY_Q = Decimal("0.01")
QTY_Q = Decimal("0.001")
IDEM_HEADER = "Idempotency-Key"
_KEY_RE = re.compile(r"^[A-Za-z0-9._:-]{8,100}$")


# ---------- vaqt ----------
def tz() -> ZoneInfo:
    try:
        return ZoneInfo(TZ_NAME)
    except Exception:  # noqa: BLE001
        return ZoneInfo("Asia/Tashkent")


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=tz())
    return dt.astimezone(tz()).isoformat(timespec="seconds")


def today_local() -> date:
    return now_utc().astimezone(tz()).date()


def parse_dt(value: Any, field_name: str = "vaqt") -> datetime:
    """RFC3339; offset'siz kelsa filial vaqti deb olinadi. Natija UTC."""
    if isinstance(value, datetime):
        dt = value
    else:
        try:
            dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            raise E.bad("INVALID_DATETIME", f"{field_name}: RFC3339 formatida bo'lishi kerak")
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=tz())
    return dt.astimezone(timezone.utc)


# ---------- Decimal turlari ----------
def _dec(value: Any, places: int, name: str) -> Decimal:
    if isinstance(value, float):
        value = repr(value)
    try:
        d = Decimal(str(value).strip())
    except (InvalidOperation, ValueError, AttributeError):
        raise ValueError(f"{name}: son bo'lishi kerak")
    if not d.is_finite():
        raise ValueError(f"{name}: son bo'lishi kerak")
    if d.as_tuple().exponent < -places:
        raise ValueError(f"{name}: {places} tadan ortiq kasr qabul qilinmaydi")
    return d.quantize(Decimal(1).scaleb(-places))


def money_in(value: Any) -> Decimal:
    return _dec(value, 2, "pul")


def qty_in(value: Any) -> Decimal:
    return _dec(value, 3, "miqdor")


def money_str(value: Any) -> str:
    return str(Decimal(str(value or 0)).quantize(MONEY_Q, rounding=ROUND_HALF_UP))


def qty_str(value: Any) -> str:
    return str(Decimal(str(value or 0)).quantize(QTY_Q, rounding=ROUND_HALF_UP))


Money = Annotated[Decimal, BeforeValidator(money_in), PlainSerializer(money_str, return_type=str)]
Qty = Annotated[Decimal, BeforeValidator(qty_in), PlainSerializer(qty_str, return_type=str)]
MoneyOut = Annotated[Decimal, PlainSerializer(money_str, return_type=str)]
QtyOut = Annotated[Decimal, PlainSerializer(qty_str, return_type=str)]
IsoDT = Annotated[Optional[datetime], PlainSerializer(iso, return_type=Optional[str])]


def q2(value: Any) -> Decimal:
    return Decimal(str(value or 0)).quantize(MONEY_Q, rounding=ROUND_HALF_UP)


def q3(value: Any) -> Decimal:
    return Decimal(str(value or 0)).quantize(QTY_Q, rounding=ROUND_HALF_UP)


# ---------- rollar va ruxsatlar ----------
class Role(str, Enum):
    OWNER = "OWNER"
    MANAGER = "MANAGER"
    CASHIER = "CASHIER"
    WAITER = "WAITER"
    COOK = "COOK"
    STOREKEEPER = "STOREKEEPER"


ROLE_MAP: dict[str, Role] = {
    "SUPERADMIN": Role.OWNER, "ADMIN": Role.OWNER, "CEO": Role.OWNER,
    "MANAGER": Role.MANAGER, "CASHIER": Role.CASHIER, "WAITER": Role.WAITER, "COOK": Role.COOK,
    "WAREHOUSE": Role.STOREKEEPER,
}

_MANAGER_PERMS = frozenset({
    "layout.manage", "reservations.manage", "reservations.read", "stations.members", "stations.read",
    "products.kitchen_settings", "days.manage", "days.read", "days.view_movements",
    "orders.open", "orders.send", "orders.read", "orders.assign_waiter", "orders.cancel_item",
    "orders.return.prepaid", "orders.return.postpaid", "orders.reverse", "orders.settle", "places.release", "prebill.request",
    "tickets.reassign", "tickets.read", "queue.read", "attendance.report", "attendance.correct", "attendance.self",
    "print.manage", "print.jobs.read", "images.manage", "catalog.read", "map.read",
    "orders.discount", "settings.read", "settings.manage", "reports.read",
    "catalog.manage", "prices.manage", "customers.read", "customers.create", "customers.edit",
    "orders.self_service",
})
PERMISSIONS: dict[Role, frozenset[str]] = {
    Role.OWNER: _MANAGER_PERMS | frozenset({"stations.manage", "days.receipts", "tickets.claim", "tickets.start_ready",
                                            "kitchen.handover", "branches.list"}),
    Role.MANAGER: _MANAGER_PERMS,
    # Kassir stolsiz savdoni o'zi yuritadi (spec v2 U04): yuboradi va beradi — faqat joysiz buyurtmada (routes_orders)
    # `orders.self_service` (CR11) — stolli o'ziga xizmat hisobi: kassir ochadi, taom kiritadi, to'lov oladi (oshxonasiz)
    Role.CASHIER: frozenset({"orders.open", "orders.read", "orders.send", "kitchen.handover", "orders.settle",
                             "orders.self_service",
                             "prebill.request", "places.release", "orders.return.postpaid", "orders.reverse",
                             "reservations.read", "print.manage", "print.jobs.read", "settings.read",
                             "customers.read", "customers.create",
                             "catalog.read", "map.read", "stations.read", "days.read", "attendance.self"}),
    Role.WAITER: frozenset({"orders.open", "orders.send", "orders.read", "kitchen.handover", "reservations.manage",
                            "reservations.read", "prebill.request", "places.release", "orders.cancel_item",
                            "orders.return.prepaid", "print.jobs.read", "catalog.read", "map.read", "stations.read",
                            "days.read", "attendance.self", "settings.read", "customers.read"}),
    Role.COOK: frozenset({"queue.read", "tickets.claim", "tickets.start_ready", "tickets.read", "days.receipts",
                          "days.read", "days.view_movements", "orders.read", "catalog.read", "stations.read",
                          "attendance.self", "map.read"}),
    Role.STOREKEEPER: frozenset({"images.manage", "catalog.read", "catalog.manage", "stations.read", "attendance.self", "map.read"}),
}


@dataclass
class Ctx:
    user: User
    role: Role
    company_id: Optional[int]
    branch_id: Optional[int]
    tenant_id: Optional[int]
    is_platform: bool = False
    station_ids: list[int] = field(default_factory=list)
    pending_events: list[KitchenEvent] = field(default_factory=list)
    # Hisobot boti kaliti (CR9): rol ruxsatlari shu to'plam bilan kesishadi (None — cheklov yo'q)
    limit: Optional[frozenset] = None

    @property
    def user_id(self) -> int:
        return self.user.id

    @property
    def is_owner(self) -> bool:
        return self.role == Role.OWNER

    @property
    def is_manager_or_owner(self) -> bool:
        return self.role in (Role.OWNER, Role.MANAGER)

    def has(self, perm: str) -> bool:
        return perm in PERMISSIONS.get(self.role, frozenset()) and (self.limit is None or perm in self.limit)

    def require(self, perm: str) -> None:
        if not self.has(perm):
            raise E.forbidden("PERMISSION_DENIED", f"Bu amal uchun ruxsat yo'q ({perm})")

    def require_branch(self) -> int:
        if self.branch_id is None:
            raise E.bad("BRANCH_REQUIRED", "Filial ko'rsatilmagan: `branch_id` bering")
        return self.branch_id

    def permissions(self) -> list[str]:
        perms = PERMISSIONS.get(self.role, frozenset())
        return sorted(perms if self.limit is None else perms & self.limit)


def role_of(user: User) -> Role:
    raw = str(getattr(user.user_type, "value", user.user_type) or "")
    role = ROLE_MAP.get(raw)
    if role is None:
        raise E.forbidden("ROLE_NOT_ALLOWED", f"{raw} roli oshxona (kitchen v2) API'sida ishlamaydi")
    return role


async def company_branch(session: AsyncSession, user: User, branch_id: int) -> Branch:
    """Kompaniyaning faol filiali; boshqa kompaniya / yo'q / bloklangan — 404 (ma'lumot chiqarilmaydi)."""
    q = select(Branch).where(Branch.id == branch_id, Branch.deleted_at.is_(None))
    if user.user_type != UserType.SUPERADMIN:
        q = q.where(Branch.company_id == user.company_id)
    branch = (await session.execute(q)).scalar_one_or_none()
    if branch is None or getattr(branch, "is_blocked", False):
        raise E.not_found("Filial topilmadi")
    return branch


async def resolve_ctx(session: AsyncSession, user: User, branch_id: Optional[int] = None, *,
                      need_branch: bool = True) -> Ctx:
    """Rol + filial konteksti. `branch_id` — so'rov/body'dagi filial (OWNER uchun), xodim uchun o'ziniki."""
    role = role_of(user)
    ctx = Ctx(user=user, role=role, company_id=user.company_id, branch_id=None,
              tenant_id=tenancy.current_tenant_id(), is_platform=(user.user_type == UserType.SUPERADMIN),
              limit=getattr(user, "_delegation_perms", None))
    if role == Role.OWNER:
        if branch_id is not None:
            await company_branch(session, user, int(branch_id))
            ctx.branch_id = int(branch_id)
        elif need_branch:
            raise E.bad("BRANCH_REQUIRED", "Filial ko'rsatilmagan: egasi `branch_id` ni aniq beradi")
    else:
        own = getattr(user, "branch_id", None)
        if own is None:
            raise E.forbidden("BRANCH_ASSIGNMENT_REQUIRED", "Hisobingiz filialga biriktirilmagan — administratorga murojaat qiling")
        if branch_id is not None and int(branch_id) != int(own):
            raise E.not_found("Filial topilmadi")
        ctx.branch_id = int(own)
    if role == Role.COOK:
        ctx.station_ids = list((await session.execute(
            select(KitchenStationMember.station_id).where(KitchenStationMember.user_id == user.id)
        )).scalars().all())
    return ctx


# ---------- cursor ----------
# Hodisa cursor'i (id asosida) — `apps/kitchen/v2/events.py` da; shu nomlar bilan bu yerdan ham import qilinadi
from apps.kitchen.v2.events import decode_cursor, encode_cursor  # noqa: E402,F401


def encode_key_cursor(kind: str, scope: str, key: tuple) -> str:
    """Tartib kaliti bo'yicha opaque cursor (U03): tur + filtr/filial imzosi + kalit qiymatlari."""
    raw = f"{kind}:{scope}:" + ",".join(str(int(v)) for v in key)
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def decode_key_cursor(cursor: Optional[str], kind: str, scope: str) -> Optional[tuple]:
    if not cursor:
        return None
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
        k, sc, vals = raw.split(":", 2)
        if k != kind:
            raise ValueError
        key = tuple(int(v) for v in vals.split(","))
    except Exception:  # noqa: BLE001
        raise E.bad("CURSOR_INVALID", "cursor yaroqsiz — ro'yxatni boshidan so'rang")
    if sc != scope:
        raise E.bad("CURSOR_INVALID", "cursor boshqa filtr/filial uchun berilgan — ro'yxatni boshidan so'rang")
    return key


def scope_sig(*parts: Any) -> str:
    return hashlib.sha256("|".join("" if p is None else str(p) for p in parts).encode()).hexdigest()[:12]


def page(rows: list, limit: int, id_of: Callable[[Any], int] = lambda r: r.id) -> tuple[list, Optional[str]]:
    """`limit + 1` qator olinadi; davomi bo'lsa cursor — oxirgi qaytarilgan id."""
    if len(rows) > limit:
        rows = rows[:limit]
        return rows, encode_cursor(id_of(rows[-1]))
    return rows, None


# ---------- versiya ----------
def check_version(row: Any, expected: Optional[int], what: str = "yozuv") -> None:
    current = int(getattr(row, "version", 0) or 0)
    if expected is None:
        raise E.bad("EXPECTED_VERSION_REQUIRED", f"{what}: `expected_version` majburiy")
    if int(expected) != current:
        raise E.conflict("VERSION_CONFLICT", "Ma'lumot yangilangan. Qayta yuklang.", {"current_version": current})


def bump(row: Any) -> int:
    row.version = int(getattr(row, "version", 0) or 0) + 1
    return row.version


# ---------- hodisalar (outbox) ----------
def emit(ctx: Ctx, session: AsyncSession, type_: str, *, branch_id: Optional[int] = None,
         station_id: Optional[int] = None, order_id: Optional[int] = None, ticket_id: Optional[int] = None,
         version: Optional[int] = None, target_user_id: Optional[int] = None,
         payload: Optional[dict] = None) -> KitchenEvent:
    ev = KitchenEvent(branch_id=branch_id if branch_id is not None else ctx.branch_id, station_id=station_id,
                      type=type_, order_id=order_id, ticket_id=ticket_id, target_user_id=target_user_id,
                      version=version, payload=payload or {}, occurred_at=now_utc())
    session.add(ev)
    ctx.pending_events.append(ev)
    return ev


async def publish_pending(ctx: Ctx) -> None:
    """Commitdan keyin: hodisalar jonli kanalga (signal — PII/moliya yo'q). Kanal bo'lmasa jim.
    Odatda `apps/realtime/emitter.py` commit paytida nashr qilib bo'lgan (`_rt_published`) — bu yerda faqat
    qolganlari (emitter o'rnatilmagan jarayon, skript)."""
    from apps.kitchen.v2.events import envelope
    from apps.realtime.bus import publish

    events, ctx.pending_events = ctx.pending_events, []
    for ev in events:
        if getattr(ev, "_rt_published", False):
            continue
        try:
            ev._rt_published = True
            await publish(ctx.tenant_id, envelope(ev))
        except Exception:  # noqa: BLE001
            pass


# ---------- Idempotency ----------
def canonical(body: Any) -> str:
    if body is None:
        data: Any = {}
    elif isinstance(body, BaseModel):
        data = body.model_dump(mode="json", exclude_unset=False)
    else:
        data = body
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def idem_key(request: Request) -> str:
    key = (request.headers.get(IDEM_HEADER) or "").strip()
    if not key:
        raise E.bad("IDEMPOTENCY_KEY_REQUIRED", f"`{IDEM_HEADER}` sarlavhasi majburiy (UUID)")
    if not _KEY_RE.match(key):
        raise E.bad("IDEMPOTENCY_KEY_INVALID", f"`{IDEM_HEADER}` 8–100 belgi: harf, raqam, . _ : -")
    return key


def _to_json(payload: Any) -> Any:
    if isinstance(payload, BaseModel):
        return payload.model_dump(mode="json")
    if isinstance(payload, list):
        return [_to_json(p) for p in payload]
    if isinstance(payload, dict):
        return {k: _to_json(v) for k, v in payload.items()}
    if isinstance(payload, Decimal):
        return str(payload)
    if isinstance(payload, datetime):
        return iso(payload)
    if isinstance(payload, date):
        return payload.isoformat()
    return payload


MutationResult = tuple[int, Any]   # (http_status, payload) ; payload: BaseModel | dict | None


async def idempotent(request: Request, session: AsyncSession, ctx: Ctx, body: Any,
                     fn: Callable[[str], Awaitable[MutationResult]], *, path: Optional[str] = None,
                     resource: Optional[tuple[str, Callable[[Any], Optional[int]]]] = None) -> JSONResponse:
    """Mutatsiyani idempotent bajaradi. `fn(operation_id)` → (status, payload). Domen yozuvi,
    hodisalar va idempotency javobi bitta tranzaksiyada; xato ham saqlanadi (replay o'sha xatoni beradi)."""
    key = idem_key(request)
    method = request.method.upper()
    route_path = path or request.url.path
    scope = f"{ctx.tenant_id}|{ctx.branch_id}|{ctx.user_id}|{method}|{route_path}|{key}"
    scope_hash = _hash(scope)
    payload_hash = _hash(canonical(body))
    operation_id = f"op-{uuid.uuid4().hex[:20]}"

    row = KitchenIdempotencyKey(scope_hash=scope_hash, branch_id=ctx.branch_id, actor_id=ctx.user_id, method=method,
                                path=route_path, idem_key=key, payload_hash=payload_hash, operation_id=operation_id,
                                status="IN_PROGRESS")
    try:
        async with session.begin_nested():
            session.add(row)
            await session.flush()
    except IntegrityError:
        existing = (await session.execute(
            select(KitchenIdempotencyKey).where(KitchenIdempotencyKey.scope_hash == scope_hash)
        )).scalar_one_or_none()
        if existing is None:
            raise E.conflict("OPERATION_IN_PROGRESS", "Shu amal hali bajarilmoqda — biroz kutib qayta yuboring",
                             retryable=True, headers={"Retry-After": "2"})
        if existing.payload_hash != payload_hash:
            raise E.conflict("IDEMPOTENCY_PAYLOAD_MISMATCH", "Bu Idempotency-Key boshqa so'rov tanasi bilan ishlatilgan")
        if existing.status == "IN_PROGRESS":
            raise E.conflict("OPERATION_IN_PROGRESS", "Shu amal hali bajarilmoqda — biroz kutib qayta yuboring",
                             retryable=True, headers={"Retry-After": "2"})
        headers = {"X-Operation-Id": existing.operation_id, "Idempotency-Replayed": "true"}
        if existing.status == "FAILED":
            err = (existing.response or {}).get("error") or {}
            raise V2ErrorReplay(existing.http_status or 400, err, existing.operation_id)
        if existing.http_status == 204:
            return Response(status_code=204, headers=headers)
        return JSONResponse(status_code=existing.http_status or 200, content=existing.response or {}, headers=headers)

    try:
        async with session.begin_nested():
            status_code, payload = await fn(operation_id)
    except (E.V2Error, HTTPException) as exc:
        err = exc if isinstance(exc, E.V2Error) else E.from_http(exc)
        row.status, row.http_status = "FAILED", err.status
        row.response = err.body("")
        row.finished_at = now_utc()
        ctx.pending_events = []
        await session.commit()
        err.headers = {**err.headers, "X-Operation-Id": operation_id}
        raise err
    content = _to_json(payload) if payload is not None else {}
    row.status, row.http_status, row.response = "SUCCEEDED", status_code, content
    if resource is not None:
        row.resource_type = resource[0]
        try:
            row.resource_id = resource[1](payload)
        except Exception:  # noqa: BLE001
            row.resource_id = None
    for ev in ctx.pending_events:
        ev.operation_id = operation_id
    row.finished_at = now_utc()
    await session.commit()
    await publish_pending(ctx)
    if status_code == 204:
        return Response(status_code=204, headers={"X-Operation-Id": operation_id})
    return JSONResponse(status_code=status_code, content=content, headers={"X-Operation-Id": operation_id})


class V2ErrorReplay(E.V2Error):
    """Saqlangan xato javobining replay'i — birinchi urinishdagi status va kod bilan."""

    def __init__(self, status: int, err: dict, operation_id: str):
        super().__init__(status, str(err.get("code") or "ERROR"), str(err.get("message") or ""), err.get("details") or {},
                         bool(err.get("retryable")), {"X-Operation-Id": operation_id, "Idempotency-Replayed": "true"})


def idem_header_dep(idempotency_key: Optional[str] = Header(None, alias=IDEM_HEADER,
                                                            description="UUID — har mutatsiya uchun majburiy; qayta yuborishda o'sha kalit.")) -> Optional[str]:
    """Faqat OpenAPI'da sarlavhani ko'rsatish uchun; tekshiruv `idempotent()` ichida."""
    return idempotency_key
