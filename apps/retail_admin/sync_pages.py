"""Retail admin — 1C sinxronizatsiya jurnali (router: `common.router`)."""
from __future__ import annotations

from apps.retail_admin.common import *  # noqa: F401,F403

@router.get("/sync", response_class=HTMLResponse)
async def sync_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    page = _page(request)
    status_filter = request.query_params.get("status", "")
    entity_filter = request.query_params.get("entity", "")
    query = select(SyncQueue)
    if _cid(user) is not None:
        query = query.where(
            (SyncQueue.company_id == _cid(user)) | (SyncQueue.company_id.is_(None)))
    if status_filter:
        query = query.where(SyncQueue.status == status_filter)
    if entity_filter:
        query = query.where(SyncQueue.entity_type == entity_filter)
    q = request.query_params.get("q", "").strip()
    if q:
        query = query.where(
            SyncQueue.external_id.ilike(f"%{q}%")
            | SyncQueue.error.ilike(f"%{q}%")
            | cast(SyncQueue.entity_id, String).ilike(f"%{q}%")
        )

    order, sort, direction = _sorting(request, {
        "id": SyncQueue.id, "entity": SyncQueue.entity_type,
        "status": SyncQueue.status, "attempts": SyncQueue.attempts,
        "created": SyncQueue.created_at, "processed": SyncQueue.processed_at,
    }, "id")

    total = await _count_query(session, query)
    if _export_requested(request.query_params):
        all_rows = (await session.execute(query.order_by(order).limit(10000))).scalars().all()
        return await _xlsx_response(
            "sinxronizatsiya.xlsx",
            ["ID", "Obyekt", "Obyekt ID", "1C kodi", "Amal", "Holat", "Urinish",
             "Xato", "Yaratilgan", "Bajarilgan"],
            [[r.id, r.entity_type.value, r.entity_id, r.external_id or "",
              r.operation.value, r.status.value, r.attempts, (r.error or "")[:500],
              r.created_at.strftime("%Y-%m-%d %H:%M") if r.created_at else "",
              r.processed_at.strftime("%Y-%m-%d %H:%M") if r.processed_at else ""]
             for r in all_rows],
        )

    rows = (await session.execute(
        query.order_by(order).offset((page - 1) * PER_PAGE).limit(PER_PAGE + 1)
    )).scalars().all()
    counts_query = select(SyncQueue.status, func.count(SyncQueue.id))
    if _cid(user) is not None:
        counts_query = counts_query.where(
            (SyncQueue.company_id == _cid(user)) | (SyncQueue.company_id.is_(None)))
    counts = dict((await session.execute(counts_query.group_by(SyncQueue.status))).all())
    logs = (await session.execute(
        select(SyncLog).order_by(SyncLog.id.desc()).limit(30)
    )).scalars().all()
    # Faqat ko'rinish uchun («hammasi joyidami»): 1C yoqilganmi, oxirgi yuborilgan va eng eski kutayotgan hujjat vaqti
    scope = select(SyncQueue)
    if _cid(user) is not None:
        scope = scope.where((SyncQueue.company_id == _cid(user)) | (SyncQueue.company_id.is_(None)))
    last_done = (await session.execute(scope.with_only_columns(SyncQueue.processed_at).where(
        SyncQueue.status == SyncStatus.DONE).order_by(SyncQueue.id.desc()).limit(1))).scalar_one_or_none()
    oldest_wait = (await session.execute(scope.with_only_columns(SyncQueue.created_at).where(
        SyncQueue.status == SyncStatus.PENDING).order_by(SyncQueue.id).limit(1))).scalar_one_or_none()
    from apps.sync import gate
    return _render(request, "sync.html", user,
                   queue=rows[:PER_PAGE], has_next=len(rows) > PER_PAGE, page=page,
                   status_filter=status_filter, entity_filter=entity_filter,
                   q=q, total=total,
                   entity_types=[e.value for e in SyncEntityType],
                   statuses=[st.value for st in SyncStatus],
                   counts={k.value if hasattr(k, "value") else k: v for k, v in counts.items()},
                   logs=logs, sort=sort, dir=direction, qs=_qs(request),
                   onec_on=await gate.is_enabled(session), last_done=last_done, oldest_wait=oldest_wait,
                   now=datetime.now())

@router.post("/sync/{queue_id}/retry")
async def sync_retry(
    queue_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/sync", err=READONLY_ERR)
    item = (await session.execute(select(SyncQueue).where(SyncQueue.id == queue_id))).scalar_one_or_none()
    if item and _company_ok(user, item.company_id):
        item.status = SyncStatus.PENDING
        item.error = None
        await session.commit()
    return _redirect("/sync", msg="Qayta navbatga qo'yildi")

__all__ = ['sync_page', 'sync_retry']
