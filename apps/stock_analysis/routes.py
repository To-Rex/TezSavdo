"""Qoldiq analizi API: 1C qoldiq ro'yxatini admin paneldagi Excel o'rniga JSON bilan yuboradi
(`POST /stock-analysis/`) — qatorlar fayldagidek o'qiladi, baza bilan solishtiriladi va natija admin panelning
«Qoldiq analizi» bo'limida (`/retail-admin/analysis/{id}`) Excel analizlari qatorida ko'rinadi. Bazadagi tovar va
qoldiqlar o'zgarmaydi — faqat analiz saqlanadi. Natijani 1C o'zi ham o'qiy oladi (`GET`). Huquq — admin panelning
«Qoldiq analizi» bo'limi bilan bir xil: yozish — u yerda fayl yuklay oladiganlar, o'qish — bo'limni ko'radiganlar."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from apps.base.scoping import is_superadmin
from apps.retail_admin.di import access_of
from apps.stock_analysis import service
from apps.stock_analysis.models import StockAnalysis, StockAnalysisRow
from apps.stock_analysis.schemas import StockAnalysisIn, StockAnalysisOut, StockAnalysisRowOut
from apps.user.di import get_current_user_by_token
from apps.user.models import User
from apps.warehouse.models import Warehouse
from config.database import get_async_session
from config.limits import clamp_limit

router = APIRouter(prefix="/stock-analysis", tags=["Stock analysis"])

SECTION = "analysis"
WRITE_DENIED = "Qoldiq analizini yuborish huquqi yo'q (admin panel «Qoldiq analizi» bo'limida yozish huquqi kerak)"
READ_DENIED = "Qoldiq analizini ko'rish huquqi yo'q (admin panel «Qoldiq analizi» bo'limi)"
DEFAULT_TITLE = "1C API"
ROWS_PAGE = 1000


def _cid(user: User) -> Optional[int]:
    """Kompaniya: SUPERADMIN cheklanmaydi (admin paneldagi kabi)."""
    return None if is_superadmin(user) else user.company_id


def _naive(value: Optional[datetime]) -> Optional[datetime]:
    """Zonali vaqt server vaqtiga o'tkazilib zonasiz qilinadi — analiz vaqtlari zonasiz saqlanadi."""
    if value is None or value.tzinfo is None:
        return value
    return value.astimezone().replace(tzinfo=None)


def _display_name(user: User) -> str:
    return " ".join(x for x in [user.first_name, user.last_name] if x) or user.username


def _summary(head: StockAnalysis) -> dict:
    try:
        return json.loads(head.summary or "{}")
    except ValueError:
        return {}


def _out(head: StockAnalysis, duplicate: bool = False) -> StockAnalysisOut:
    summary = _summary(head)
    summary.pop("payload_sha256", None)
    return StockAnalysisOut(
        id=head.id, external_id=head.external_id, source=service.SOURCE_LABELS.get(head.source, head.source or "Excel"),
        title=head.file_name, warehouse_id=head.warehouse_id, warehouse_name=head.warehouse_name,
        counted_at=head.counted_at, created_at=head.created_at, uploaded_by=head.uploaded_by,
        uploaded_by_name=head.uploaded_by_name, note=head.note, rows_total=head.rows_total, summary=summary,
        url=f"/retail-admin/analysis/{head.id}", duplicate=duplicate,
    )


def _scoped(query, user: User):
    """O'z kompaniyasi + kompaniyasiz (umumiy) analizlar; SUPERADMIN — hammasi."""
    cid = _cid(user)
    query = query.where(StockAnalysis.deleted_at.is_(None))
    if cid is not None:
        query = query.where((StockAnalysis.company_id == cid) | StockAnalysis.company_id.is_(None))
    return query


async def _by_external(session: AsyncSession, company_id: Optional[int], external_id: str) -> Optional[StockAnalysis]:
    company = StockAnalysis.company_id.is_(None) if company_id is None else StockAnalysis.company_id == company_id
    return (await session.execute(
        select(StockAnalysis).where(StockAnalysis.external_id == external_id, company,
                                    StockAnalysis.deleted_at.is_(None)).limit(1)
    )).scalars().first()


def _repeat(head: StockAnalysis, digest: str) -> StockAnalysisOut:
    """Shu raqam bilan avval yaratilgan analiz: ma'lumot bir xil — o'shani qaytaradi, boshqa — 409."""
    if _summary(head).get("payload_sha256") != digest:
        raise HTTPException(status_code=409, detail=(
            f"«{head.external_id}» raqami bilan boshqa ma'lumot allaqachon analiz qilingan (#{head.id}). "
            f"Yangi analiz uchun boshqa external_id yuboring"))
    return _out(head, duplicate=True)


async def _get_head(session: AsyncSession, analysis_id: int, user: User) -> StockAnalysis:
    head = (await session.execute(_scoped(select(StockAnalysis).where(StockAnalysis.id == analysis_id), user))).scalars().first()
    if head is None:
        raise HTTPException(status_code=404, detail="Analiz topilmadi")
    return head


@router.post("/", response_model=StockAnalysisOut)
@router.post("", response_model=StockAnalysisOut, include_in_schema=False)
async def create_stock_analysis(
    data: StockAnalysisIn,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """1C qoldiq ro'yxatini (Excel shablonining qatorlari — JSON) baza bilan solishtiradi va analizni saqlaydi:
    kamomat / ortiqcha, narx, tannarx, MXIK, shtrix-kod, bayroqlar, birlik, nom, kategoriya, PLU farqlari. Natija
    admin panelda «Qoldiq analizi» ro'yxatida (manba «1C API»), har qatorda «Izlash» bilan. Tovar va qoldiqlar
    o'zgarmaydi. `external_id` bilan qayta yuborish xavfsiz: xuddi shu ma'lumot — avvalgi analiz qaytadi
    (`duplicate: true`), boshqa ma'lumot — 409. Huquq: admin panel «Qoldiq analizi» bo'limida yozish."""
    if access_of(current_user).get(SECTION) != "rw":
        raise HTTPException(status_code=403, detail=WRITE_DENIED)
    cid = _cid(current_user)
    external_id = (data.external_id or "").strip() or None
    wh_code = (data.warehouse_external_id or "").strip()
    wh = None
    if data.warehouse_id is not None or wh_code:
        wq = select(Warehouse).where(Warehouse.deleted_at.is_(None))
        wq = wq.where(Warehouse.id == data.warehouse_id) if data.warehouse_id is not None else wq.where(Warehouse.external_id == wh_code)
        if cid is not None:
            wq = wq.where((Warehouse.company_id == cid) | Warehouse.company_id.is_(None))
        wh = (await session.execute(wq.order_by(Warehouse.id).limit(1))).scalars().first()
        if wh is None:
            raise HTTPException(status_code=404, detail="Ombor topilmadi")
    counted_at = _naive(data.counted_at)
    digest = service.payload_hash(data.items, wh.id if wh else None, counted_at)
    if external_id:
        existing = await _by_external(session, cid, external_id)
        if existing is not None:
            return _repeat(existing, digest)

    parsed = await asyncio.to_thread(service.parse_items, data.items)
    if not parsed.rows:
        raise HTTPException(status_code=400, detail="; ".join(parsed.errors[:5]) or "Qatorlar bo'sh")
    try:
        head = await service.save_analysis(
            session, parsed, file_name=(data.title or "").strip() or DEFAULT_TITLE, company_id=cid,
            warehouse_id=wh.id if wh else None, warehouse_name=wh.name if wh else None,
            user_id=current_user.id, user_name=_display_name(current_user), counted_at=counted_at,
            note=data.note, source=service.SOURCE_API, external_id=external_id, payload_sha256=digest,
        )
    except IntegrityError:
        # Bir vaqtda shu raqam bilan ikkinchi so'rov — birinchisi saqlangan
        await session.rollback()
        existing = await _by_external(session, cid, external_id) if external_id else None
        if existing is None:
            raise
        return _repeat(existing, digest)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)[:500])
    return _out(head)


@router.get("/", response_model=list[StockAnalysisOut])
@router.get("", response_model=list[StockAnalysisOut], include_in_schema=False)
async def list_stock_analyses(
    external_id: Optional[str] = Query(None, description="1C hujjat / so'rov raqami bo'yicha"),
    source: Optional[str] = Query(None, description="1C_API — faqat API orqali kelganlar; EXCEL — faqat admin paneldagi fayllar"),
    limit: int = Query(50, description="Nechta (yangi → eski)"),
    offset: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Qoldiq analizlari (Excel va 1C API), yangisi birinchi — xulosasi bilan."""
    if SECTION not in access_of(current_user):
        raise HTTPException(status_code=403, detail=READ_DENIED)
    query = _scoped(select(StockAnalysis), current_user)
    if external_id and external_id.strip():
        query = query.where(StockAnalysis.external_id == external_id.strip())
    src = (source or "").strip().upper()
    if src == service.SOURCE_API:
        query = query.where(StockAnalysis.source == service.SOURCE_API)
    elif src == "EXCEL":
        query = query.where(StockAnalysis.source.is_(None))
    rows = (await session.execute(
        query.order_by(StockAnalysis.id.desc()).offset(offset).limit(clamp_limit(limit, 500))
    )).scalars().all()
    return [_out(h) for h in rows]


@router.get("/{analysis_id}", response_model=StockAnalysisOut)
async def get_stock_analysis(
    analysis_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Bitta analiz: sarlavha va xulosa (kamomat / ortiqcha soni, birligi, qiymati, muammolar)."""
    if SECTION not in access_of(current_user):
        raise HTTPException(status_code=403, detail=READ_DENIED)
    return _out(await _get_head(session, analysis_id, current_user))


@router.get("/{analysis_id}/rows", response_model=list[StockAnalysisRowOut])
async def list_stock_analysis_rows(
    analysis_id: int,
    kind: Optional[str] = Query(None, description="shortage · surplus · match · no_qty · not_found · db_only (vergul bilan bir nechta)"),
    issue: Optional[str] = Query(None, description="Muammo kodi: price, cost, mxik, barcode_new, …"),
    q: Optional[str] = Query(None, description="Kod, nom yoki shtrix-kod bo'yicha qidiruv"),
    limit: int = Query(ROWS_PAGE, description=f"Nechta (≤ {ROWS_PAGE * 5})"),
    offset: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Analiz qatorlari: 1C va baza qoldig'i, farq, narxlar, muammolar. Tartib — farq qiymati bo'yicha
    (kattasi birinchi), keyin qator raqami."""
    if SECTION not in access_of(current_user):
        raise HTTPException(status_code=403, detail=READ_DENIED)
    head = await _get_head(session, analysis_id, current_user)
    query = select(StockAnalysisRow).where(StockAnalysisRow.analysis_id == head.id)
    kinds = [k.strip() for k in (kind or "").split(",") if k.strip() in service.KIND_LABELS]
    if kinds:
        query = query.where(StockAnalysisRow.kind.in_(kinds))
    if issue and issue.strip() in service.ISSUE_LABELS:
        query = query.where(StockAnalysisRow.issues.contains(f'"{issue.strip()}"'))
    if q and q.strip():
        like = f"%{q.strip()}%"
        query = query.where(or_(StockAnalysisRow.name.ilike(like), StockAnalysisRow.code.ilike(like),
                                StockAnalysisRow.data.ilike(like)))
    rows = (await session.execute(
        query.order_by(func.coalesce(func.abs(StockAnalysisRow.diff_value), -1).desc(), StockAnalysisRow.row_no,
                       StockAnalysisRow.id)
        .offset(offset).limit(clamp_limit(limit, ROWS_PAGE * 5))
    )).scalars().all()
    out = []
    for r in rows:
        try:
            issues = json.loads(r.issues or "[]")
        except ValueError:
            issues = []
        out.append(StockAnalysisRowOut(
            id=r.id, row_no=r.row_no, kind=r.kind, kind_label=service.KIND_LABELS.get(r.kind, r.kind),
            match_by=r.match_by, product_id=r.product_id, code=r.code, name=r.name, file_qty=r.file_qty,
            db_qty=r.db_qty, diff=r.diff, file_price=r.file_price, db_price=r.db_price, file_cost=r.file_cost,
            db_cost=r.db_cost, diff_value=r.diff_value, issues=issues,
            issue_labels=[service.ISSUE_LABELS.get(i, i) for i in issues],
        ))
    return out
