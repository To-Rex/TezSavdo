"""Retail admin — «Qarz muddatlari»: mijozlarning ochiq qarzlari qaytarish sanasi bilan (`apps/customer/debt_due.py`).

Kassir qarzga sotuvda qaytarish sanasini va izohni kiritadi (`sales.debt_due_date`, `sales.comment`). Bu sahifa hali
yopilmagan qarz hujjatlarini eng shoshilinchisi birinchi ko'rsatadi: muddati o'tgan, bugun, 7 kun ichida, keyinroq va
muddatsiz — har biri qancha, kimda; filial va qidiruv, saralash, Excel. Qarz hujjat kesimida (mijoz jurnali, FIFO):
mijoz qisman to'lasa avval eng eski qarz yopiladi.

Yozuvchi amallar: sotuvning muddati / izohini o'zgartirish (mijoz «keyingi haftada beraman» desa) va kompaniya
sozlamasi — muddat majburiymi (kassa sanasiz qarzga sotmaydi). Balans, 1C, kassa hisobotlariga tegilmaydi.
"""
from __future__ import annotations

from datetime import date, datetime

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.company.models import Company
from apps.customer import debt_due
from apps.customer.models import Customer
from apps.retail_admin.di import can_write, get_admin_user
from apps.retail_admin.routes import (
    READONLY_ERR,
    _branches_for,
    _cid,
    _export_requested,
    _page,
    _qs,
    _redirect,
    _render,
    _scope_by_company,
    _scope_sales,
    _xlsx_response,
)
from apps.sale.models import Sale, SaleStatus
from apps.user.models import User, UserType
from config.database import get_async_session

router = APIRouter(prefix="/retail-admin", tags=["Retail Admin"], include_in_schema=False)

SECTION = "debt-due"
PER_PAGE = 50
TABS = ("OVERDUE", "TODAY", "SOON", "LATER", "NONE")
SORTS = ("urgent", "amount", "due", "customer", "sold")


def _settings_allowed(user: User) -> bool:
    """«Muddat majburiy» — kompaniya siyosati: faqat rahbariyat (ADMIN / SUPERADMIN) o'zgartiradi."""
    return can_write(user, SECTION) and user.user_type in (UserType.SUPERADMIN, UserType.ADMIN)


async def _company(session: AsyncSession, user: User) -> Company | None:
    q = select(Company).where(Company.deleted_at.is_(None))
    if _cid(user) is not None:
        q = q.where(Company.id == _cid(user))
    return (await session.execute(q.order_by(Company.id).limit(1))).scalars().first()


def _int(value: str) -> int | None:
    raw = (value or "").strip()
    return int(raw) if raw.isdigit() else None


def _matches(row: debt_due.OpenDebt, q: str) -> bool:
    q = q.lower()
    digits = "".join(ch for ch in q if ch.isdigit())
    hay = " ".join(x for x in (row.customer_name, row.phone or "", row.external_id or "", row.comment or "") if x).lower()
    if q in hay:
        return True
    phone = "".join(ch for ch in (row.phone or "") if ch.isdigit())
    return bool(digits) and len(digits) >= 3 and (digits in phone or (row.sale_id is not None and digits == str(row.sale_id)))


def _sorted(rows: list[debt_due.OpenDebt], sort: str, direction: str) -> list[debt_due.OpenDebt]:
    if sort == "urgent":
        out = sorted(rows, key=debt_due.sort_key)
        return out if direction == "asc" else out[::-1]
    keys = {
        "amount": lambda r: (r.outstanding, r.sale_id or 0),
        "due": lambda r: (r.due or date.max, r.sale_id or 0),
        "customer": lambda r: (r.customer_name.lower(), r.sale_id or 0),
        "sold": lambda r: (r.sold_at or datetime.min, r.sale_id or 0),
    }
    return sorted(rows, key=keys[sort], reverse=direction == "desc")


@router.get("/debt-due", response_class=HTMLResponse)
async def debt_due_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    qp = request.query_params
    page = _page(request)
    tab = (qp.get("state") or "").upper()
    if tab not in TABS:
        tab = ""
    q = (qp.get("q") or "").strip()
    branch_id = _int(qp.get("branch_id", ""))
    sort = qp.get("sort", "urgent")
    if sort not in SORTS:
        sort = "urgent"
    direction = qp.get("dir", "asc" if sort in ("urgent", "due", "customer") else "desc")
    if direction not in ("asc", "desc"):
        direction = "asc"

    on = debt_due.today()
    rows = await debt_due.open_debts(session, _scope_by_company(select(Customer), Customer, user), on=on)
    if branch_id is not None:
        rows = [r for r in rows if r.branch_id == branch_id]
    if q:
        rows = [r for r in rows if _matches(r, q)]
    stats = debt_due.summary(rows)                    # holat tablari — qidiruv va filial bo'yicha, holatdan oldin
    shown = [r for r in rows if not tab or r.state == tab]
    shown = _sorted(shown, sort, direction)

    branches = await _branches_for(session, user)
    branch_names = {b.id: b.name for b in branches}
    if _export_requested(qp):
        return await _xlsx_response("qarz_muddatlari.xlsx",
                                    # «Valyuta» — oxirgi ustun: avvalgi ustunlar o'z o'rnida (summalar shu valyutada)
                                    ["Mijoz", "Telefon", "Chek", "Sotilgan", "Filial", "Qarz (hujjat)", "Qolgan qarz",
                                     "Muddat", "Holat", "Kun", "Izoh", "Valyuta"],
                                    [[r.customer_name, r.phone or "", r.external_id or "qo'lda yozilgan qarz",
                                      r.sold_at, branch_names.get(r.branch_id, "") if r.branch_id is not None else "",
                                      r.issued, r.outstanding, r.due, r.label, r.days_text, r.comment or "", r.currency]
                                     for r in shown])

    total = len(shown)
    start = (page - 1) * PER_PAGE
    page_rows = shown[start:start + PER_PAGE]
    company = await _company(session, user)
    return _render(request, "debt_due.html", user,
                   rows=page_rows, total=total, page=page, per_page=PER_PAGE, has_next=start + PER_PAGE < total,
                   stats=stats, states=debt_due.STATES, tabs=TABS, tab=tab, q=q, branch_id=branch_id,
                   branches=branches, branch_names=branch_names,
                   sort=sort, dir=direction, today=on, soon_days=debt_due.SOON_DAYS,
                   can_edit=can_write(user, SECTION), can_settings=_settings_allowed(user),
                   required=bool(company.debt_due_required) if company is not None else True,
                   qs=_qs(request))


def _safe_next(value: str, fallback: str) -> str:
    """Qaytish manzili — faqat panel ichidagi nisbiy yo'l (`/retail-admin` siz)."""
    value = (value or "").strip()
    if value.startswith("/retail-admin/"):
        value = value[len("/retail-admin"):]
    return value if value.startswith("/") and not value.startswith("//") else fallback


@router.post("/debt-due/sales/{sale_id}")
async def debt_due_update(
    sale_id: int,
    debt_due_date: str = Form(""),
    comment: str = Form(None),
    next: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Sotuvning qarz muddatini (bo'sh — muddatsiz) va izohini o'zgartirish. Balansga, 1C ga tegilmaydi."""
    back = _safe_next(next, f"/sales/{sale_id}")
    if not can_write(user, SECTION):
        return _redirect(back, err=READONLY_ERR)
    allowed = (await session.execute(_scope_sales(select(Sale.id).where(Sale.id == sale_id), user))).first()
    sale = await session.get(Sale, sale_id) if allowed else None
    if sale is None:
        return _redirect(back, err="Sotuv topilmadi")
    if sale.customer_id is None:
        return _redirect(back, err="Mijozsiz sotuvda qarz yo'q — muddat qo'yilmaydi")
    # Mijoz ham shu kompaniyaniki bo'lsin (sotuv doirasi filial / kassir bo'yicha — ikkinchi qat himoya)
    own = (await session.execute(_scope_by_company(select(Customer.id).where(Customer.id == sale.customer_id),
                                                   Customer, user))).first()
    if own is None:
        return _redirect(back, err="Sotuv topilmadi")
    if sale.status == SaleStatus.CANCELLED:
        return _redirect(back, err="Bekor qilingan sotuv — qarzi yopilgan")
    raw = (debt_due_date or "").strip()
    due: date | None = None
    if raw:
        try:
            due = date.fromisoformat(raw)
        except ValueError:
            return _redirect(back, err="Sana noto'g'ri (YYYY-MM-DD)")
        sold = (sale.sold_at or sale.created_at).date() if (sale.sold_at or sale.created_at) else None
        if sold is not None and due < sold:
            return _redirect(back, err="Muddat sotuv kunidan oldin bo'lmasin")
    was = sale.debt_due_date
    sale.debt_due_date = due
    if comment is not None:
        sale.comment = debt_due.clean_comment(comment)
    await session.commit()
    if due == was:
        return _redirect(back, msg=f"{sale.external_id}: izoh saqlandi")
    when = due.strftime("%d.%m.%Y") if due else "muddatsiz"
    return _redirect(back, msg=f"{sale.external_id}: qarz muddati — {when}")


@router.post("/debt-due/settings")
async def debt_due_settings(
    debt_due_required: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Kompaniya sozlamasi: qarzga sotuvda qaytarish sanasi majburiymi. Kassaga `/sync/catalog` → `settings` bilan boradi
    (kassa keyingi katalog yangilanishida oladi); server sotuvni bu sabab bilan rad etmaydi — offline sotuv yo'qolmasin."""
    if not _settings_allowed(user):
        return _redirect("/debt-due", err="Bu sozlamani faqat administrator o'zgartiradi")
    company = await _company(session, user)
    if company is None:
        return _redirect("/debt-due", err="Kompaniya topilmadi")
    company.debt_due_required = debt_due_required in ("on", "1", "true", "yes")
    await session.commit()
    return _redirect("/debt-due", msg="Qarz muddati majburiy — kassa sanasiz qarzga sotmaydi"
                     if company.debt_due_required else "Qarz muddati ixtiyoriy qilindi — kassir xohlasa kiritadi")
