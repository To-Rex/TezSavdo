"""Kitchen v2 — kontekst (E01), egasi filiallari (E02), operatsiya tekshiruvi (E03), hodisalar (cursor)."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.branch.models import Branch
from apps.kitchen.v2 import errors as E
from apps.kitchen.v2.models import KitchenEvent, KitchenIdempotencyKey, KitchenStationMember
from apps.kitchen.v2.schemas import BranchOut, ContextOut, EventOut, OperationOut, Page
from apps.kitchen.v2.transport import TZ_NAME, Role, decode_cursor, page, resolve_ctx, role_of
from apps.user.di import get_current_user_by_token
from apps.user.models import User, UserType
from config.database import get_async_session, get_control_session

router = APIRouter()

CAPABILITIES = {"reservations": True, "partial_kitchen": True, "images": True, "print_jobs": True,
                "attendance": True, "daily_portions": True,
                # MX Food o'zgarish so'rovlari (2026-11-21) — hammasi qo'shimcha, eski xatti-harakat o'zgarmagan
                "sale_receipt_jobs": True,          # CR2: POST /sales/{sale_id}/receipt-jobs
                "kitchen_ticket_fallback_route": True,  # CR3: PUT /print/routing/KITCHEN_TICKET
                "station_required": True,           # CR3: settings.tickets.station_required
                "ticket_merge": True,               # CR3: settings.tickets.merge_open_tickets + new_course
                "settle_print_receipt": True,       # CR4: SettleIn.print_receipt
                "day_reopen": True,                 # CR6: POST /days/{id}/reopen
                "bill_units_service_rate": True,    # CR7: chek hujjatida unit, service_rate, cashier_name
                "composite_dishes": True,           # CR10: tarkibli taomlar, /menu/quote, include_composite
                "self_service": True,               # CR11: service_mode=SELF_SERVICE
                "bot_delegation": True,             # CR9: /bot-delegation (faqat o'qish kaliti)
                "kitchen_ticket_order_note": True,
                "day_history": True,
                "company_profile": True,
                "kitchen_top_products": True}


@router.get("/company-profile", summary="Menyu uchun o'z kompaniyasi nomi va logotipi")
async def company_profile(
    request: Request, session: AsyncSession = Depends(get_async_session),
    control: AsyncSession = Depends(get_control_session), user: User = Depends(get_current_user_by_token),
):
    """No company selector: identity comes exclusively from the authenticated tenant/user."""
    from apps.company.models import Company
    from apps.company import logo

    ctx = await resolve_ctx(session, user, need_branch=False)
    ctx.require("catalog.read")
    company = (await session.execute(select(Company).where(
        Company.id == ctx.company_id, Company.deleted_at.is_(None)))).scalar_one_or_none()
    if company is None:
        raise E.not_found("Kompaniya topilmadi")
    urls = await logo.logo_urls(control, [company.id], logo.public_base(request))
    return {"id": company.id, "name": company.name, "logo_url": urls.get(company.id)}


@router.get("/context", response_model=ContextOut, summary="Joriy kitchen konteksti (E01)")
async def context(
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None, description="OWNER tanlagan filial (ixtiyoriy)."),
):
    """Rol (OWNER/MANAGER/CASHIER/WAITER/COOK/STOREKEEPER), filial, ruxsatlar, oshpazning bo'limlari,
    imkoniyatlar. OWNER da `branch_id` null va `can_switch_branch` true bo'lishi mumkin — ish amali
    oldidan filial majburiy."""
    ctx = await resolve_ctx(session, user, branch_id, need_branch=False)
    branch_name = None
    if ctx.branch_id is not None:
        branch_name = (await session.execute(select(Branch.name).where(Branch.id == ctx.branch_id))).scalar_one_or_none()
    return ContextOut(user_id=user.id, company_id=user.company_id, role=ctx.role.value, branch_id=ctx.branch_id,
                      branch_name=branch_name, timezone=TZ_NAME, can_switch_branch=ctx.is_owner,
                      permissions=ctx.permissions(), kitchen_station_ids=ctx.station_ids, workflow_version=2,
                      capabilities=CAPABILITIES, money={"currency": "UZS", "scale": 2})


@router.get("/branches", response_model=Page, summary="Egasi uchun filiallar (E02)")
async def branches(
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_current_user_by_token),
    cursor: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=100),
):
    """Faqat OWNER (CEO/ADMIN/SUPERADMIN): o'z kompaniyasining faol filiallari. Xodim va menejerga 403."""
    if role_of(user) != Role.OWNER:
        raise E.forbidden("PERMISSION_DENIED", "Filiallar ro'yxati faqat egasi uchun")
    q = select(Branch).where(Branch.deleted_at.is_(None))
    if user.user_type != UserType.SUPERADMIN:
        q = q.where(Branch.company_id == user.company_id)
    after = decode_cursor(cursor)
    if after is not None:
        q = q.where(Branch.id > after)
    rows = (await session.execute(q.order_by(Branch.id).limit(limit + 1))).scalars().all()
    rows, nxt = page(rows, limit)
    return Page(items=[BranchOut(id=b.id, name=b.name, timezone=TZ_NAME, is_active=not getattr(b, "is_blocked", False)).model_dump()
                       for b in rows], next_cursor=nxt)


@router.get("/operations/lookup", response_model=OperationOut, summary="Amal natijasini tekshirish (E03)")
async def operations_lookup(
    method: str = Query(..., description="POST / PUT / PATCH / DELETE"),
    path: str = Query(..., description="So'rov yo'li, masalan /api/v1/kitchen/v2/orders/41/items"),
    idempotency_key: str = Query(..., min_length=8, max_length=100),
    branch_id: Optional[int] = Query(None),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_current_user_by_token),
):
    """`Idempotency-Key` bilan yuborilgan amalning holati: IN_PROGRESS | SUCCEEDED | FAILED. Amal egasi o'zinikini,
    OWNER/MANAGER o'z filialidagi har kimnikini ko'radi. Serverga kelmagan yoki boshqa scope — 404 (bir xil)."""
    ctx = await resolve_ctx(session, user, branch_id, need_branch=False)
    q = select(KitchenIdempotencyKey).where(
        KitchenIdempotencyKey.method == method.upper(), KitchenIdempotencyKey.path == path,
        KitchenIdempotencyKey.idem_key == idempotency_key,
    )
    if ctx.is_manager_or_owner:
        if ctx.branch_id is not None:
            q = q.where(KitchenIdempotencyKey.branch_id == ctx.branch_id)
        elif not ctx.is_platform:
            q = q.where(KitchenIdempotencyKey.actor_id == user.id)
    else:
        q = q.where(KitchenIdempotencyKey.actor_id == user.id, KitchenIdempotencyKey.branch_id == ctx.branch_id)
    row = (await session.execute(q.order_by(KitchenIdempotencyKey.id.desc()).limit(1))).scalar_one_or_none()
    if row is None:
        raise E.not_found("Amal topilmadi")
    result = None if row.status == "IN_PROGRESS" else row.response
    return OperationOut(operation_id=row.operation_id, state=row.status, method=row.method, path=row.path,
                        resource={"type": row.resource_type, "id": row.resource_id} if row.resource_type else None,
                        http_status=None if row.status == "IN_PROGRESS" else row.http_status, result=result)


from apps.kitchen.v2.events import COOK_UNSCOPED_EVENTS, Scope, envelope, sql_filter  # noqa: E402,F401 — moslik uchun shu nom


@router.get("/events", response_model=Page, summary="Hodisalar oqimi (cursor, filial/bo'lim bo'yicha filtrlangan)")
async def events(
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
    cursor: Optional[str] = Query(None, description="Oldingi javobdagi `next_cursor` yoki hodisaning `cursor`i."),
    limit: int = Query(100, ge=1, le=500),
):
    """Tranzaksiya ichida yozilgan hodisalar (outbox): `layout.changed`, `reservation.changed`, `occupancy.changed`,
    `order.changed`, `ticket.changed` (bo'lim bo'yicha), `kitchen.item.ready`, `availability.changed`, `kitchen.day.closed`,
    `attendance.changed`, `print.job.changed`, `image.ready`, kassir uchun `sale.changed`, `customer.balance.changed`,
    `sales_station.changed`, `cashbox.changed`. Server filtrlaydi (`apps/kitchen/v2/events.py` — WebSocket bilan bir xil qoida):
    faqat o'z filiali; COOK — o'z bo'limlari (va bo'limsiz) hodisalari; WAITER — o'ziga yo'naltirilgan `kitchen.item.ready`;
    sotuv/kassa/smena hodisalari — OWNER/MANAGER/CASHIER. Cursor tarixdan eski bo'lsa 409 RESYNC_REQUIRED.
    Javobda `resource_type` (qaysi obyektning `version`i), `invalidate` (qayta o'qiladigan ro'yxatlar) va `payload` (id'lar)."""
    ctx = await resolve_ctx(session, user, branch_id)
    after = decode_cursor(cursor)
    scope = Scope.of(ctx)
    q = select(KitchenEvent).where(sql_filter(scope))
    if after is not None:
        oldest = await oldest_event_id(session, ctx.branch_id)
        if oldest is not None and after < oldest - 1:
            raise E.conflict("RESYNC_REQUIRED", "Hodisalar tarixi tugagan — GET snapshot bilan qayta sinxronlang")
        q = q.where(KitchenEvent.id > after)
    rows = (await session.execute(q.order_by(KitchenEvent.id).limit(limit + 1))).scalars().all()
    rows, nxt = page(rows, limit)
    items = [EventOut(**envelope(e)).model_dump() for e in rows]
    return Page(items=items, next_cursor=nxt)


async def oldest_event_id(session: AsyncSession, branch_id: Optional[int]) -> Optional[int]:
    """Filial (yoki kompaniya miqyosi) hodisalar tarixining eng eski id si — cursor eskirganini aniqlash uchun."""
    q = select(KitchenEvent.id).where((KitchenEvent.branch_id == branch_id) | KitchenEvent.branch_id.is_(None))
    return (await session.execute(q.order_by(KitchenEvent.id).limit(1))).scalar_one_or_none()


async def station_ids_of(session: AsyncSession, user_id: int) -> list[int]:
    return list((await session.execute(select(KitchenStationMember.station_id).where(KitchenStationMember.user_id == user_id))).scalars().all())
