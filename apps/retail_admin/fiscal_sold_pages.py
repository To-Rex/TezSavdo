"""Admin panel — «Fiskal cheklar → Sotilgan kodlar» (`/retail-admin/fiscal/sold-codes`): fiskal modul «muomaladan
chiqarilgan (sotilgan)» deb topgan markirovka kodlari — qaysi tovar, qaysi kod, qachon, qaysi kassada va chek nima bo'ldi;
tovarlar kesimi (yetkazib beruvchi bilan gaplashish uchun), filtrlar, Excel.

Ma'lumot — kassa yuborgan muammolardan (`apps/fiscal/sold_codes.py`), yangi jadvalsiz. «Fiskal cheklar» bo'limini
ko'radigan har rol ko'radi; sahifa faqat o'qiydi.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.ext.asyncio import AsyncSession

from apps.fiscal import problems as P
from apps.fiscal import sold_codes as S
from apps.retail_admin.di import get_admin_user
from apps.retail_admin.fiscal_problem_pages import _branch_names
from apps.retail_admin.routes import (PER_PAGE, _cid, _export_requested, _page, _parse_date, _qs, _render,
                                      _scoped_sale_ids_subq, _xlsx_response)
from apps.user.models import User
from config.database import get_async_session

router = APIRouter(prefix="/retail-admin", include_in_schema=False)

TOP_PRODUCTS = 12
EXPORT_LIMIT = 10000


def _matches(e: S.SoldCode, q: str) -> bool:
    hay = " ".join([e.title, e.name, e.gtin, e.code, e.external_id or "", e.device_name or "", e.username or ""]).lower()
    return all(word in hay for word in q.lower().split())


@router.get("/fiscal/sold-codes", response_class=HTMLResponse)
async def fiscal_sold_codes_page(request: Request, session: AsyncSession = Depends(get_async_session),
                                 user: User = Depends(get_admin_user)):
    """Modul «sotilgan» deb topgan markirovka kodlari. Sana berilmasa — oxirgi 7 kun."""
    qp, page, cid = request.query_params, _page(request), _cid(user)
    q, how, device, gtin = qp.get("q", "").strip()[:100], qp.get("how", ""), qp.get("device", "").strip(), qp.get("gtin", "").strip()
    how = how if how in S.HOWS else ""
    only_exact = qp.get("exact", "") == "1"
    date_from, date_to = _parse_date(qp.get("date_from")), _parse_date(qp.get("date_to"))
    defaulted = date_from is None and date_to is None
    if defaulted:
        date_from = (datetime.now() - timedelta(days=S.DEFAULT_DAYS - 1)).replace(hour=0, minute=0, second=0, microsecond=0)

    found = await S.load(session, cid, date_from=date_from, date_to=date_to)             # davrdagi hammasi
    scope = _scoped_sale_ids_subq(user) if cid is not None else None
    products = await S.by_product(session, found, since=date_from, sale_scope=scope)
    rows = [e for e in found
            if (not how or e.how == how) and (not device or e.device_uuid == device) and (not gtin or e.gtin == gtin)
            and (not only_exact or e.certain) and (not q or _matches(e, q))]
    devices = {}
    for e in found:
        devices.setdefault(e.device_uuid, e.device_name or e.device_uuid[:8])

    if _export_requested(qp):
        rows = rows[:EXPORT_LIMIT]
        names = await _branch_names(session, {e.branch_id for e in rows})
        states = await P.receipt_states(session, [e.sale_id for e in rows])
        return await _xlsx_response(
            "sotilgan-kodlar.xlsx",
            ["Vaqt", "Tovar", "GTIN", "Markirovka kodi", "Aniqlik", "Nima bo'ldi", "Hujjat", "Chek hozir", "Kassa", "Filial",
             "Kassir", "Summa"],
            [[e.at, e.title, e.gtin, e.code, "aniq" if e.certain else f"taxminiy ({e.others} koddan biri)", S.HOWS[e.how],
              e.external_id or "", (P.NOW_TITLES.get(states.get(e.sale_id, "")) or ("",))[0], e.device_name or e.device_uuid,
              names.get(e.branch_id, ""), e.username or "", e.amount] for e in rows])

    total = len(rows)
    shown = rows[(page - 1) * PER_PAGE: page * PER_PAGE]
    names = await _branch_names(session, {e.branch_id for e in shown})
    states = await P.receipt_states(session, [e.sale_id for e in shown])
    today = datetime.now().date()
    exact = [e for e in found if e.certain]
    return _render(
        request, "fiscal_sold.html", user, ftab="sold",
        rows=[{"e": e, "branch": names.get(e.branch_id, ""), "how": S.HOWS[e.how], "now": P.NOW_TITLES.get(states.get(e.sale_id, ""))}
              for e in shown],
        total=total, page=page, has_next=page * PER_PAGE < total,
        products=products[:TOP_PRODUCTS], product_count=len(products), more_products=max(0, len(products) - TOP_PRODUCTS),
        kpi_today=sum(1 for e in exact if e.at.date() == today), kpi_codes=len(exact), kpi_maybe=len(found) - len(exact),
        kpi_dropped=sum(1 for e in found if e.how == "DROPPED"),
        kpi_refused=len({e.external_id for e in found if e.how == "REFUSED" and e.external_id}),
        hows=S.HOWS, how_hints=S.HOW_HINTS, how=how, q=q, device=device, devices=devices, gtin=gtin, only_exact=only_exact,
        date_from=date_from.strftime("%Y-%m-%d") if date_from else "", date_to=qp.get("date_to", ""), defaulted=defaulted,
        days=S.DEFAULT_DAYS, truncated=len(found) >= S.MAX_EVENTS, qs=_qs(request))
