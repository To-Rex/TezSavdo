"""Retail admin panel — Jinja2 asosidagi server-rendered frontend.

Mavjud API va SQLAdmin (/admin) ga tegmaydi — alohida /retail-admin prefiksi.

Rollar:
  SUPERADMIN — hamma narsa (kompaniyalar, barcha ma'lumotlar);
  ADMIN      — faqat o'z kompaniyasi doirasida boshqaradi;
  MANAGER    — o'z kompaniyasi doirasida faqat ko'radi.
"""

import csv
import io
import os
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import (
    HTMLResponse,
    JSONResponse,
    RedirectResponse,
    Response,
    StreamingResponse,
)
from fastapi.templating import Jinja2Templates
from sqlalchemy import String, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from apps.api_log import service as api_log
from apps.api_log.routes import filter_logs as filter_api_logs
from apps.app_store.services import minio_storage
from apps.branch.models import Branch
from apps.company.models import Company
from apps.desktop_update.models import DesktopAppVersion
from apps.customer.models import Customer, CustomerTransaction, CustomerTransactionType
from apps.fiscal.models import FiscalReceipt, FiscalReceiptStatus
from apps.marking.models import MarkingCode, MarkingCodeStatus
from apps.product.models import Brand, Category, Price, Product, ProductBarcode
from apps.product.routes import BARCODE_CACHE_PREFIX
from apps.base.scoping import visible_product_ids
from apps.promotion.models import DiscountType, Promotion, PromotionProduct
from apps.retail_admin.di import (
    ALLOWED_ROLES,
    COOKIE_NAME,
    can_write,
    get_admin_user,
    is_superadmin,
)
from apps.sale.models import Cashbox, Sale, SaleReturn, SaleRevision, SaleStatus
from apps.sale.services import SaleCancelError, cancel_sale
from apps.branch.reset import preview_branch_reset, reset_branch
from apps.sync.models import SyncDirection, SyncEntityType, SyncLog, SyncQueue, SyncStatus
from apps.sync.services import SCALE_PLU_MAX, UpsertResult, _norm_code, apply_scale_slots, apply_stock_transfer
from apps.user.authentication import authenticate
from apps.user.jwt_handler import create_access_token
from apps.user.models import User, UserStatus, UserType
from apps.warehouse.models import MovementType, Stock, StockMovement, Warehouse
from apps.warehouse.services import apply_stock_change
from config.database import get_async_session
from config.redis import cache_delete
from config.security import get_password_hash

router = APIRouter(prefix="/retail-admin", tags=["Retail Admin"], include_in_schema=False)

templates = Jinja2Templates(directory="templates")


def _money(value) -> str:
    if value is None:
        return "0"
    try:
        d = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return str(value)
    s = f"{d:,.2f}".replace(",", " ")
    return s[:-3] if s.endswith(".00") else s


templates.env.filters["money"] = _money

PER_PAGE = 25
READONLY_ERR = "Sizda faqat ko'rish huquqi bor (MANAGER)"
SCOPE_ERR = "Bu yozuv sizning kompaniyangizga tegishli emas"

# ADMIN yaratishi mumkin bo'lgan rollar (o'zidan yuqorini yaratolmaydi)
ADMIN_CREATABLE_ROLES = ["MANAGER", "CASHIER", "SALESMAN", "WAREHOUSE"]
SUPERADMIN_CREATABLE_ROLES = ["ADMIN"] + ADMIN_CREATABLE_ROLES


def _dec(value: str | None, default: str = "0") -> Decimal:
    raw = (value or default).replace(" ", "").replace(",", ".").strip() or default
    return Decimal(raw)


def _page(request: Request) -> int:
    try:
        return max(1, int(request.query_params.get("page", "1")))
    except ValueError:
        return 1


def _qs(request: Request):
    """Template'larda joriy filtrlashni saqlagan holda link qurish uchun.
    Sort/filtr o'zgarganda page qayta 1 ga tushadi (page aniq berilmasa)."""
    def build(**over):
        params = {k: v for k, v in request.query_params.items() if v != ""}
        if "page" not in over:
            params.pop("page", None)
        for k, v in over.items():
            if v is None or v == "":
                params.pop(k, None)
            else:
                params[k] = str(v)
        return urlencode(params)
    return build


def _sorting(request: Request, allowed: dict, default_key: str, default_dir: str = "desc",
             key_param: str = "sort", dir_param: str = "dir"):
    """?sort= va ?dir= parametrlaridan xavfsiz ORDER BY.

    key_param/dir_param — bitta sahifada bir nechta jadval saralanadigan holat uchun.
    """
    sort = request.query_params.get(key_param, default_key)
    if sort not in allowed:
        sort = default_key
    direction = request.query_params.get(dir_param, default_dir)
    direction = "asc" if direction == "asc" else "desc"
    col = allowed[sort]
    return (col.asc() if direction == "asc" else col.desc()), sort, direction


def _parse_date(value: str | None):
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        return None


async def _count_query(session: AsyncSession, query) -> int:
    return (await session.execute(
        select(func.count()).select_from(query.order_by(None).subquery())
    )).scalar() or 0


def _csv_response(filename: str, header: list[str], rows: list[list]) -> Response:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(header)
    writer.writerows(rows)
    return Response(
        content="﻿" + buf.getvalue(),  # BOM — Excel UTF-8 uchun
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _render(request: Request, name: str, user: User | None, **ctx):
    ctx.update(
        request=request,
        user=user,
        is_sa=bool(user and is_superadmin(user)),
        writable=bool(user and can_write(user)),
        msg=request.query_params.get("msg"),
        err=request.query_params.get("err"),
    )
    return templates.TemplateResponse(request, f"retail_admin/{name}", ctx)


def _redirect(path: str, msg: str | None = None, err: str | None = None):
    url = f"/retail-admin{path}"
    if msg:
        url += ("&" if "?" in url else "?") + "msg=" + msg
    if err:
        url += ("&" if "?" in url else "?") + "err=" + err
    return RedirectResponse(url=url, status_code=303)


# ---------- Rolga qarab ma'lumot ko'lami (multi-tenant scoping) ----------
def _cid(user: User) -> int | None:
    """Scoping uchun kompaniya: SUPERADMIN hech qachon cheklanmaydi."""
    return None if is_superadmin(user) else user.company_id


def _scope_by_company(query, model, user: User):
    """SUPERADMIN hammasini ko'radi; kompaniyali admin — o'z kompaniyasi
    yozuvlari + kompaniyasiz (umumiy) yozuvlarni."""
    cid = _cid(user)
    if cid is not None:
        return query.where(
            (model.company_id == cid) | (model.company_id.is_(None))
        )
    return query


def _company_ok(user: User, company_id) -> bool:
    """Yozuv ustida ishlash mumkinmi (o'z kompaniyasi yoki umumiy yozuv)."""
    cid = _cid(user)
    return cid is None or company_id is None or company_id == cid


def _company_branch_ids_subq(user: User):
    return select(Branch.id).where(Branch.company_id == _cid(user)).scalar_subquery()


def _company_user_ids_subq(user: User):
    return select(User.id).where(User.company_id == _cid(user)).scalar_subquery()


def _scope_sales(query, user: User):
    if _cid(user) is not None:
        return query.where(
            Sale.branch_id.in_(_company_branch_ids_subq(user))
            | Sale.cashier_id.in_(_company_user_ids_subq(user))
        )
    return query


def _scoped_sale_ids_subq(user: User):
    return _scope_sales(select(Sale.id), user).scalar_subquery()


async def _branches_for(session: AsyncSession, user: User) -> list[Branch]:
    query = select(Branch).order_by(Branch.name)
    if _cid(user) is not None:
        query = query.where(Branch.company_id == _cid(user))
    return (await session.execute(query)).scalars().all()


# ---------------- Auth ----------------
@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    return templates.TemplateResponse(
        request, "retail_admin/login.html",
        {"request": request, "err": request.query_params.get("err")},
    )


@router.post("/login")
async def login_submit(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
    session: AsyncSession = Depends(get_async_session),
):
    user = await authenticate(email, password, None, session)
    if user is None or user.user_type not in ALLOWED_ROLES:
        return _redirect("/login", err="Login yoki parol noto'g'ri (admin roli kerak)")
    token = create_access_token({"sub": str(user.id), "username": user.username,
                                 "user_type": user.user_type.value})
    response = RedirectResponse(url="/retail-admin/", status_code=303)
    response.set_cookie(COOKIE_NAME, token, httponly=True, samesite="lax", max_age=60 * 60 * 12)
    return response


@router.get("/logout")
async def logout():
    response = RedirectResponse(url="/retail-admin/login", status_code=303)
    response.delete_cookie(COOKIE_NAME)
    return response


# ---------------- Dashboard ----------------
@router.get("/", response_class=HTMLResponse)
async def dashboard(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)

    async def _count(query):
        return (await session.execute(select(func.count()).select_from(query.subquery()))).scalar() or 0

    products_count = await _count(
        _scope_by_company(select(Product.id).where(Product.deleted_at.is_(None)), Product, user))
    customers_count = await _count(
        _scope_by_company(select(Customer.id).where(Customer.deleted_at.is_(None)), Customer, user))
    warehouses_count = await _count(
        _scope_by_company(select(Warehouse.id).where(Warehouse.deleted_at.is_(None)), Warehouse, user))

    # Bekor qilingan sotuvlar hisobga kirmaydi
    sales_today = (await session.execute(
        _scope_sales(
            select(func.count(Sale.id), func.coalesce(func.sum(Sale.total_amount), 0))
            .where(Sale.created_at >= today, Sale.status != SaleStatus.CANCELLED),
            user,
        )
    )).first()

    queue_query = select(SyncQueue.status, func.count(SyncQueue.id))
    if _cid(user) is not None:
        queue_query = queue_query.where(
            (SyncQueue.company_id == _cid(user)) | (SyncQueue.company_id.is_(None)))
    queue_counts = dict((await session.execute(queue_query.group_by(SyncQueue.status))).all())

    last_sales = (await session.execute(
        _scope_sales(select(Sale), user).order_by(Sale.id.desc()).limit(8)
    )).scalars().all()
    last_logs = (await session.execute(
        select(SyncLog).order_by(SyncLog.id.desc()).limit(8)
    )).scalars().all()

    # 7 kunlik savdo grafigi
    week_ago = today - timedelta(days=6)
    day_rows = dict((await session.execute(
        _scope_sales(
            select(func.date(Sale.created_at), func.coalesce(func.sum(Sale.total_amount), 0))
            .where(Sale.created_at >= week_ago, Sale.status != SaleStatus.CANCELLED),
            user,
        ).group_by(func.date(Sale.created_at))
    )).all())
    chart = []
    for i in range(7):
        day = (week_ago + timedelta(days=i)).date()
        chart.append({"label": day.strftime("%d.%m"), "value": day_rows.get(day, 0)})
    chart_max = max((c["value"] for c in chart), default=0) or 1
    for c in chart:
        c["pct"] = round(float(c["value"]) / float(chart_max) * 100)

    # Kam qoldiq (10 dan kam) — ogohlantirish kartasi
    low_query = (
        select(Stock, Product.name, Warehouse.name)
        .join(Product, Product.id == Stock.product_id)
        .join(Warehouse, Warehouse.id == Stock.warehouse_id)
        .where(Stock.quantity < 10, Product.deleted_at.is_(None))
    )
    if _cid(user) is not None:
        low_query = low_query.where(
            (Product.company_id == _cid(user)) | (Product.company_id.is_(None)))
    low_stock = (await session.execute(
        low_query.order_by(Stock.quantity).limit(8)
    )).all()

    return _render(request, "dashboard.html", user,
                   chart=chart, low_stock=low_stock,
                   products_count=products_count,
                   customers_count=customers_count,
                   warehouses_count=warehouses_count,
                   sales_today_count=sales_today[0] if sales_today else 0,
                   sales_today_sum=sales_today[1] if sales_today else 0,
                   queue_counts={k.value if hasattr(k, "value") else k: v for k, v in queue_counts.items()},
                   last_sales=last_sales,
                   last_logs=last_logs)


# ---------------- Companies (faqat SUPERADMIN) ----------------
@router.get("/companies", response_class=HTMLResponse)
async def companies_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not is_superadmin(user):
        return _redirect("/", err="Kompaniyalar faqat SUPERADMIN uchun")
    qp = request.query_params
    q = qp.get("q", "").strip()
    order_by, sort, direction = _sorting(request, {
        "id": Company.id, "name": Company.name, "created": Company.created_at,
    }, "id", "asc")

    cquery = select(Company).options(selectinload(Company.branches)).order_by(order_by)
    if q:
        cquery = cquery.where(Company.name.ilike(f"%{q}%") | Company.base_url.ilike(f"%{q}%"))
    companies = (await session.execute(cquery)).scalars().all()
    user_counts = dict((await session.execute(
        select(User.company_id, func.count(User.id)).group_by(User.company_id)
    )).all())
    from apps.company.models import SecurityKey as _SK
    keys = (await session.execute(select(_SK))).scalars().all()
    keys_by_company = {}
    for k in keys:
        keys_by_company.setdefault(k.company_id, []).append(k)
    if qp.get("format") == "csv":
        return _csv_response(
            "companies.csv", ["ID", "Nomi", "1C manzili", "Filiallar", "Foydalanuvchilar"],
            [[c.id, c.name, c.base_url or "", len(c.branches),
              user_counts.get(c.id, 0)] for c in companies],
        )

    return _render(request, "companies.html", user,
                   companies=companies, user_counts=user_counts,
                   keys_by_company=keys_by_company,
                   q=q, sort=sort, dir=direction, qs=_qs(request))


@router.post("/companies/create")
async def company_create(
    name: str = Form(...),
    inn: str = Form(""),
    base_url: str = Form(""),
    asl_belgi_token: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not is_superadmin(user):
        return _redirect("/", err="Faqat SUPERADMIN")
    session.add(Company(name=name.strip(), inn=inn.strip() or None,
                        base_url=base_url.strip(), asl_belgi_token=asl_belgi_token.strip()))
    try:
        await session.commit()
    except Exception as e:
        await session.rollback()
        return _redirect("/companies", err=f"Xato: {str(e)[:120]}")
    return _redirect("/companies", msg="Kompaniya qo'shildi")


@router.post("/companies/{company_id}/update")
async def company_update(
    company_id: int,
    name: str = Form(...),
    inn: str = Form(""),
    base_url: str = Form(""),
    asl_belgi_token: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not is_superadmin(user):
        return _redirect("/", err="Faqat SUPERADMIN")
    company = (await session.execute(select(Company).where(Company.id == company_id))).scalar_one_or_none()
    if not company:
        return _redirect("/companies", err="Kompaniya topilmadi")
    company.name = name.strip()
    company.inn = inn.strip() or None
    company.base_url = base_url.strip()
    company.asl_belgi_token = asl_belgi_token.strip()
    await session.commit()
    return _redirect("/companies", msg="Saqlandi")


# ---------------- Branches ----------------
@router.get("/branches", response_class=HTMLResponse)
async def branches_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    qp = request.query_params
    q = qp.get("q", "").strip()
    company_filter = qp.get("company", "")

    order_by, sort, direction = _sorting(request, {
        "id": Branch.id, "name": Branch.name,
        "external_id": Branch.external_id, "company": Branch.company_id,
    }, "id", "asc")

    query = select(Branch).order_by(order_by)
    if _cid(user) is not None:
        query = query.where(Branch.company_id == _cid(user))
    elif company_filter:
        if company_filter == "none":
            query = query.where(Branch.company_id.is_(None))
        elif company_filter.isdigit():
            query = query.where(Branch.company_id == int(company_filter))
    if q:
        query = query.where(Branch.name.ilike(f"%{q}%") | Branch.external_id.ilike(f"%{q}%"))

    branches = (await session.execute(query)).scalars().all()
    companies = []
    if is_superadmin(user):
        companies = (await session.execute(select(Company).order_by(Company.name))).scalars().all()
    company_names = dict((await session.execute(select(Company.id, Company.name))).all())

    if qp.get("format") == "csv":
        return _csv_response(
            "branches.csv", ["ID", "Nomi", "1C kodi", "Kompaniya"],
            [[b.id, b.name, b.external_id or "", company_names.get(b.company_id, "")]
             for b in branches],
        )

    return _render(request, "branches.html", user,
                   branches=branches, companies=companies, company_names=company_names,
                   q=q, company_filter=company_filter, sort=sort, dir=direction,
                   qs=_qs(request))


@router.post("/branches/create")
async def branch_create(
    name: str = Form(...),
    external_id: str = Form(""),
    company_id: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/branches", err=READONLY_ERR)
    cid = int(company_id) if (is_superadmin(user) and company_id) else user.company_id
    ext = _norm_code(external_id) or None
    if ext and (await session.execute(
            select(Branch).where(Branch.external_id == ext))).scalar_one_or_none():
        return _redirect("/branches", err=f"1C kodi '{ext}' allaqachon band")
    session.add(Branch(name=name.strip(), external_id=ext, company_id=cid))
    await session.commit()
    return _redirect("/branches", msg="Filial qo'shildi")


@router.get("/branches/{branch_id}/reset", response_class=HTMLResponse)
async def branch_reset_page(
    branch_id: int,
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Filialni tozalash — avval nima o'chishini ko'rsatadi, tasdiq so'raydi."""
    if not is_superadmin(user):
        return _redirect("/branches", err="Filialni tozalash faqat SUPERADMIN uchun")
    branch = (await session.execute(select(Branch).where(Branch.id == branch_id))).scalar_one_or_none()
    if not branch:
        return _redirect("/branches", err="Filial topilmadi")
    preview = await preview_branch_reset(session, branch_id)
    company = None
    if branch.company_id:
        company = (await session.execute(
            select(Company).where(Company.id == branch.company_id))).scalar_one_or_none()
    return _render(request, "branch_reset.html", user,
                   branch=branch, company=company, preview=preview)


@router.post("/branches/{branch_id}/reset")
async def branch_reset_apply(
    branch_id: int,
    confirm_name: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Tozalashning o'zi. Faqat SUPERADMIN, filial nomi qo'lda yozilib
    tasdiqlanganda. Bitta tranzaksiya; natija sync_logs ga yoziladi."""
    if not is_superadmin(user):
        return _redirect("/branches", err="Filialni tozalash faqat SUPERADMIN uchun")
    branch = (await session.execute(select(Branch).where(Branch.id == branch_id))).scalar_one_or_none()
    if not branch:
        return _redirect("/branches", err="Filial topilmadi")
    if confirm_name.strip() != (branch.name or "").strip():
        return _redirect(f"/branches/{branch_id}/reset",
                         err="Tasdiqlash uchun filial nomi aynan yozilishi kerak")
    try:
        before = await reset_branch(session, branch_id)
        session.add(SyncLog(
            entity_type="BRANCH_RESET",
            entity_id=str(branch_id),
            direction=SyncDirection.FROM_1C,
            status="DONE",
            message=(
                f"{user.username} filialni tozaladi: sotuv={before.sales}, "
                f"qaytarish={before.returns}, narx={before.prices}, qoldiq={before.stocks}, "
                f"harakat={before.movements}, qarz={before.debt_transactions}, "
                f"1C navbati={before.pending_sync}"
            ),
            company_id=branch.company_id,
        ))
        await session.commit()
    except Exception as e:  # noqa: BLE001 — hech narsa yarim holda qolmasin
        await session.rollback()
        return _redirect(f"/branches/{branch_id}/reset", err=f"Tozalash bekor qilindi: {str(e)[:150]}")
    return _redirect(
        "/branches",
        msg=(f"«{branch.name}» tozalandi: {before.sales} sotuv, {before.prices} narx, "
             f"{before.stocks} qoldiq qatori o'chirildi. Kassalarda «yangilash» bosilsin."),
    )


@router.post("/branches/{branch_id}/update")
async def branch_update(
    branch_id: int,
    name: str = Form(...),
    external_id: str = Form(""),
    company_id: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/branches", err=READONLY_ERR)
    branch = (await session.execute(select(Branch).where(Branch.id == branch_id))).scalar_one_or_none()
    if not branch:
        return _redirect("/branches", err="Filial topilmadi")
    if not _company_ok(user, branch.company_id):
        return _redirect("/branches", err=SCOPE_ERR)
    ext = _norm_code(external_id) or None
    if ext and (await session.execute(
            select(Branch).where(Branch.external_id == ext, Branch.id != branch_id)
    )).scalar_one_or_none():
        return _redirect("/branches", err=f"1C kodi '{ext}' allaqachon band")
    # Kompaniyani almashtirish — faqat SUPERADMIN uchun (kompaniyali admin
    # o'z doirasidan tashqariga filial ko'chira olmaydi)
    if is_superadmin(user):
        new_cid = int(company_id) if company_id.strip() else None
        if new_cid is not None:
            company = (await session.execute(
                select(Company).where(Company.id == new_cid)
            )).scalar_one_or_none()
            if company is None:
                return _redirect("/branches", err="Kompaniya topilmadi")
        branch.company_id = new_cid

    branch.name = name.strip()
    branch.external_id = ext
    await session.commit()
    return _redirect("/branches", msg="Saqlandi")


# ---------------- Users ----------------
@router.get("/users", response_class=HTMLResponse)
async def users_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    qp = request.query_params
    role_filter = qp.get("role", "")
    status_filter = qp.get("status", "")
    company_filter = qp.get("company", "")
    branch_filter = qp.get("branch", "")
    q = qp.get("q", "").strip()

    order_by, sort, direction = _sorting(request, {
        "id": User.id,
        "username": User.username,
        "email": User.email,
        "role": User.user_type,
        "company": User.company_id,
        "status": User.user_status,
        "created": User.created_at,
    }, "id")

    query = select(User).order_by(order_by)
    if _cid(user) is not None:
        query = query.where(User.company_id == _cid(user))
    elif company_filter:
        # SUPERADMIN uchun kompaniya filtri ("none" — kompaniyasizlar)
        if company_filter == "none":
            query = query.where(User.company_id.is_(None))
        elif company_filter.isdigit():
            query = query.where(User.company_id == int(company_filter))
    if branch_filter:
        if branch_filter == "none":
            query = query.where(User.branch_id.is_(None))
        elif branch_filter.isdigit():
            query = query.where(User.branch_id == int(branch_filter))
    if role_filter:
        query = query.where(User.user_type == role_filter)
    if status_filter:
        query = query.where(User.user_status == status_filter)
    if q:
        query = query.where(
            User.username.ilike(f"%{q}%")
            | User.email.ilike(f"%{q}%")
            | User.first_name.ilike(f"%{q}%")
            | User.last_name.ilike(f"%{q}%")
            | User.phone_number.ilike(f"%{q}%")
        )

    branches = await _branches_for(session, user)
    companies = []
    if is_superadmin(user):
        companies = (await session.execute(select(Company).order_by(Company.name))).scalars().all()
    company_names = dict((await session.execute(select(Company.id, Company.name))).all())
    branch_names = dict((await session.execute(select(Branch.id, Branch.name))).all())

    if qp.get("format") == "csv":
        rows = (await session.execute(query.limit(5000))).scalars().all()
        return _csv_response(
            "users.csv",
            ["ID", "Username", "Email", "Ism", "Familiya", "Telefon", "Rol",
             "Holat", "Kompaniya", "Filial", "1C kodi", "Yaratilgan"],
            [[u.id, u.username, u.email or "", u.first_name or "", u.last_name or "",
              u.phone_number or "", u.user_type.value,
              u.user_status.value if u.user_status else "",
              company_names.get(u.company_id, ""), branch_names.get(u.branch_id, ""),
              u.user_1c_id or "",
              u.created_at.strftime("%d.%m.%Y %H:%M") if u.created_at else ""]
             for u in rows],
        )

    users = (await session.execute(query.limit(300))).scalars().all()
    roles = SUPERADMIN_CREATABLE_ROLES if is_superadmin(user) else ADMIN_CREATABLE_ROLES
    all_roles = sorted({u.user_type.value for u in users} | set(roles))
    managers = await _managers_for(session, user)
    return _render(request, "users.html", user,
                   users=users, branches=branches, companies=companies,
                   company_names=company_names, branch_names=branch_names,
                   roles=roles, managers=managers,
                   all_roles=all_roles, role_filter=role_filter,
                   status_filter=status_filter, company_filter=company_filter,
                   branch_filter=branch_filter, q=q,
                   sort=sort, dir=direction, qs=_qs(request))


@router.post("/users/create")
async def user_create(
    username: str = Form(...),
    email: str = Form(...),
    password: str = Form(...),
    user_type: str = Form(...),
    branch_id: str = Form(""),
    company_id: str = Form(""),
    first_name: str = Form(""),
    last_name: str = Form(""),
    phone_number: str = Form(""),
    manager_id: str = Form(""),
    user_1c_id: str = Form(""),
    user_1c_login: str = Form(""),
    user_1c_password: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/users", err=READONLY_ERR)
    allowed = SUPERADMIN_CREATABLE_ROLES if is_superadmin(user) else ADMIN_CREATABLE_ROLES
    if user_type not in allowed:
        return _redirect("/users", err=f"Bu rolni yaratish huquqingiz yo'q: {user_type}")
    if len(password) < 6:
        return _redirect("/users", err="Parol kamida 6 belgi bo'lsin")
    cid = int(company_id) if (is_superadmin(user) and company_id) else user.company_id
    session.add(User(
        username=username.strip(),
        email=email.strip(),
        password=get_password_hash(password),
        user_type=UserType(user_type),
        user_status=UserStatus.ACTIVE,
        company_id=cid,
        branch_id=int(branch_id) if branch_id else None,
        first_name=first_name.strip() or None,
        last_name=last_name.strip() or None,
        phone_number=phone_number.strip() or None,
        manager_id=int(manager_id) if manager_id else None,
        user_1c_id=int(user_1c_id) if user_1c_id.isdigit() else None,
        user_1c_login=user_1c_login.strip() or None,
        user_1c_password=user_1c_password.strip() or None,
    ))
    try:
        await session.commit()
    except Exception as e:
        await session.rollback()
        return _redirect("/users", err=f"Xato (username/email band?): {str(e)[:100]}")
    return _redirect("/users", msg="Foydalanuvchi yaratildi")


async def _managed_user(session: AsyncSession, user: User, target_id: int) -> User | None:
    target = (await session.execute(select(User).where(User.id == target_id))).scalar_one_or_none()
    if not target:
        return None
    if not is_superadmin(user):
        # ADMIN faqat o'z kompaniyasidagi, o'zidan past rollarni boshqaradi
        if target.company_id != user.company_id:
            return None
        if target.user_type.value not in ADMIN_CREATABLE_ROLES:
            return None
    elif target.user_type == UserType.SUPERADMIN and target.id != user.id:
        return None  # SUPERADMIN boshqa SUPERADMINni bloklamaydi
    return target


@router.post("/users/{user_id}/toggle-status")
async def user_toggle_status(
    user_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/users", err=READONLY_ERR)
    target = await _managed_user(session, user, user_id)
    if not target:
        return _redirect("/users", err="Bu foydalanuvchini boshqarish huquqingiz yo'q")
    target.user_status = (
        UserStatus.BLOCKED if target.user_status == UserStatus.ACTIVE else UserStatus.ACTIVE
    )
    await session.commit()
    await cache_delete(f"user:session:{target.id}", f"user:login:{target.username.lower()}",
                       f"user:login:{(target.email or '').lower()}")
    return _redirect("/users", msg="Holat o'zgartirildi")


@router.post("/users/{user_id}/reset-password")
async def user_reset_password(
    user_id: int,
    password: str = Form(...),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/users", err=READONLY_ERR)
    if len(password) < 6:
        return _redirect("/users", err="Parol kamida 6 belgi bo'lsin")
    target = await _managed_user(session, user, user_id)
    if not target:
        return _redirect("/users", err="Bu foydalanuvchini boshqarish huquqingiz yo'q")
    target.password = get_password_hash(password)
    await session.commit()
    await cache_delete(f"user:login:{target.username.lower()}",
                       f"user:login:{(target.email or '').lower()}")
    return _redirect("/users", msg="Parol yangilandi")


# ---------------- Products ----------------
@router.get("/products", response_class=HTMLResponse)
async def products_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    page = _page(request)
    qp = request.query_params
    search = qp.get("search", "").strip()
    category_id = qp.get("category_id", "")
    brand_id = qp.get("brand_id", "")
    status = qp.get("status", "")       # '' | active | inactive
    flag = qp.get("flag", "")           # '' | marked | weighted
    priced = qp.get("priced", "")       # '' | yes | no  — narx kiritilganmi

    query = _scope_by_company(
        select(Product)
        .options(selectinload(Product.barcodes), selectinload(Product.prices))
        .where(Product.deleted_at.is_(None)),
        Product, user,
    )
    if search:
        query = query.where(
            Product.name.ilike(f"%{search}%")
            | Product.external_id.ilike(f"%{search}%")
            | Product.id.in_(select(ProductBarcode.product_id).where(
                ProductBarcode.barcode.ilike(f"%{search}%")).scalar_subquery())
        )
    if category_id:
        query = query.where(Product.category_id == int(category_id))
    if brand_id:
        query = query.where(Product.brand_id == int(brand_id))
    if priced in ("yes", "no"):
        # Narx kiritilgan tovarlargina kassada ko'rinadi — panelda ham ajratamiz
        # Panel kompaniyani boshqaradi — bu yerda filial qatlami qo'llanmaydi
        priced_ids = (
            select(Price.product_id).scalar_subquery() if is_superadmin(user)
            else visible_product_ids(user, branch_scoped=False)
        )
        query = (query.where(Product.id.in_(priced_ids)) if priced == "yes"
                 else query.where(Product.id.notin_(priced_ids)))
    if status == "active":
        query = query.where(Product.is_active == True)  # noqa: E712
    elif status == "inactive":
        query = query.where(Product.is_active == False)  # noqa: E712
    if flag == "marked":
        query = query.where(Product.is_marked == True)  # noqa: E712
    elif flag == "weighted":
        query = query.where(Product.is_weighted == True)  # noqa: E712

    order, sort, direction = _sorting(request, {
        "id": Product.id, "name": Product.name, "created": Product.created_at,
        "external_id": Product.external_id, "unit": Product.unit,
        "vat": Product.vat_rate, "active": Product.is_active,
    }, "id")
    total = await _count_query(session, query)
    rows = (await session.execute(
        query.order_by(order).offset((page - 1) * PER_PAGE).limit(PER_PAGE + 1)
    )).scalars().all()

    if qp.get("format") == "csv":
        csv_rows = []
        for p in (await session.execute(query.order_by(order).limit(10000))).scalars().all():
            base_price = next((pr.price for pr in p.prices if pr.branch_id is None), "")
            csv_rows.append([p.id, p.name, p.external_id or "",
                             "|".join(b.barcode for b in p.barcodes),
                             base_price, p.unit, p.vat_rate,
                             "ha" if p.is_active else "yo'q"])
        return _csv_response("tovarlar.csv",
                             ["ID", "Nomi", "1C kodi", "Shtrix-kodlar", "Narx", "Birlik", "QQS", "Aktiv"],
                             csv_rows)

    categories = (await session.execute(
        _scope_by_company(select(Category).where(Category.deleted_at.is_(None)), Category, user)
        .order_by(Category.name)
    )).scalars().all()
    brands = (await session.execute(
        _scope_by_company(select(Brand).where(Brand.deleted_at.is_(None)), Brand, user)
        .order_by(Brand.name)
    )).scalars().all()
    return _render(request, "products.html", user, brands=brands,
                   products=rows[:PER_PAGE], has_next=len(rows) > PER_PAGE,
                   page=page, search=search, categories=categories,
                   category_id=category_id, brand_id=brand_id, status=status,
                   flag=flag, priced=priced,
                   total=total, sort=sort, dir=direction, qs=_qs(request))


@router.post("/products/create")
async def product_create(
    request: Request,
    name: str = Form(...),
    external_id: str = Form(""),
    unit: str = Form("dona"),
    vat_rate: str = Form("0"),
    barcode: str = Form(""),
    price: str = Form(""),
    category_id: str = Form(""),
    brand_id: str = Form(""),
    sku: str = Form(""),
    mxik_code: str = Form(""),
    gtin: str = Form(""),
    is_marked: str = Form(""),
    is_weighted: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/products", err=READONLY_ERR)
    product = Product(
        name=name.strip(),
        external_id=external_id.strip() or None,
        unit=unit.strip() or "dona",
        vat_rate=_dec(vat_rate),
        category_id=int(category_id) if category_id else None,
        brand_id=int(brand_id) if brand_id else None,
        sku=sku.strip() or None,
        mxik_code=mxik_code.strip() or None,
        gtin=gtin.strip() or None,
        is_marked=bool(is_marked),
        is_weighted=bool(is_weighted),
        company_id=user.company_id,
    )
    session.add(product)
    try:
        await session.flush()
        if barcode.strip():
            session.add(ProductBarcode(product_id=product.id, barcode=barcode.strip()))
        if price.strip():
            session.add(Price(product_id=product.id, price=_dec(price),
                              company_id=_cid(user)))
        await session.commit()
    except Exception as e:
        await session.rollback()
        return _redirect("/products", err=f"Xato: {str(e)[:120]}")
    return _redirect("/products", msg="Tovar qo'shildi")


async def _scoped_product(session: AsyncSession, user: User, product_id: int) -> Product | None:
    product = (await session.execute(
        select(Product)
        .options(selectinload(Product.barcodes), selectinload(Product.prices))
        .where(Product.id == product_id)
    )).scalar_one_or_none()
    if product and not _company_ok(user, product.company_id):
        return None
    return product


@router.get("/products/{product_id}", response_class=HTMLResponse)
async def product_detail(
    product_id: int,
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    product = await _scoped_product(session, user, product_id)
    if not product:
        return _redirect("/products", err="Tovar topilmadi")
    categories = (await session.execute(
        _scope_by_company(select(Category).where(Category.deleted_at.is_(None)), Category, user)
        .order_by(Category.name)
    )).scalars().all()
    branches = await _branches_for(session, user)
    brands = (await session.execute(
        _scope_by_company(select(Brand).where(Brand.deleted_at.is_(None)), Brand, user)
        .order_by(Brand.name)
    )).scalars().all()
    stocks = (await session.execute(
        select(Stock, Warehouse.name)
        .join(Warehouse, Warehouse.id == Stock.warehouse_id)
        .where(Stock.product_id == product_id)
    )).all()
    return _render(request, "product_detail.html", user,
                   p=product, categories=categories, branches=branches,
                   brands=brands, stocks=stocks)


@router.post("/products/{product_id}/update")
async def product_update(
    product_id: int,
    name: str = Form(...),
    unit: str = Form("dona"),
    vat_rate: str = Form("0"),
    category_id: str = Form(""),
    brand_id: str = Form(""),
    sku: str = Form(""),
    mxik_code: str = Form(""),
    gtin: str = Form(""),
    is_marked: str = Form(""),
    is_weighted: str = Form(""),
    is_active: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect(f"/products/{product_id}", err=READONLY_ERR)
    product = await _scoped_product(session, user, product_id)
    if not product:
        return _redirect("/products", err="Tovar topilmadi")
    product.name = name.strip()
    product.unit = unit.strip() or "dona"
    product.vat_rate = _dec(vat_rate)
    product.category_id = int(category_id) if category_id else None
    product.brand_id = int(brand_id) if brand_id else None
    product.sku = sku.strip() or None
    product.mxik_code = mxik_code.strip() or None
    product.gtin = gtin.strip() or None
    product.is_marked = bool(is_marked)
    product.is_weighted = bool(is_weighted)
    product.is_active = bool(is_active)
    await session.commit()
    for bc in product.barcodes:
        await cache_delete(f"{BARCODE_CACHE_PREFIX}{bc.barcode}")
    return _redirect(f"/products/{product_id}", msg="Saqlandi")


@router.post("/products/{product_id}/barcode")
async def product_add_barcode(
    product_id: int,
    barcode: str = Form(...),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect(f"/products/{product_id}", err=READONLY_ERR)
    product = await _scoped_product(session, user, product_id)
    if not product:
        return _redirect("/products", err="Tovar topilmadi")
    exists = (await session.execute(
        select(ProductBarcode).where(ProductBarcode.barcode == barcode.strip())
    )).scalar_one_or_none()
    if exists:
        return _redirect(f"/products/{product_id}", err="Bu shtrix-kod band")
    session.add(ProductBarcode(product_id=product_id, barcode=barcode.strip()))
    product.updated_at = datetime.now()
    await session.commit()
    return _redirect(f"/products/{product_id}", msg="Shtrix-kod qo'shildi")


@router.post("/products/{product_id}/price")
async def product_set_price(
    product_id: int,
    price: str = Form(""),
    branch_id: str = Form(""),
    scale_plu: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect(f"/products/{product_id}", err=READONLY_ERR)
    product = await _scoped_product(session, user, product_id)
    if not product:
        return _redirect("/products", err="Tovar topilmadi")
    if not price.strip() and not scale_plu.strip():
        return _redirect(f"/products/{product_id}", err="Narx yoki tarozi slotini kiriting")
    bid = int(branch_id) if branch_id else None
    # Narx egasi: filial narxida filial kompaniyasi, aks holda admin kompaniyasi
    price_cid = _cid(user)
    if bid is not None:
        branch_row = (await session.execute(
            select(Branch).where(Branch.id == bid))).scalar_one_or_none()
        if branch_row is not None and branch_row.company_id is not None:
            price_cid = branch_row.company_id
    query = select(Price).where(Price.product_id == product_id)
    if bid is None:
        query = query.where(
            Price.branch_id.is_(None),
            Price.company_id.is_(None) if price_cid is None
            else Price.company_id == price_cid,
        )
    else:
        query = query.where(Price.branch_id == bid)
    if price.strip():
        row = (await session.execute(query)).scalar_one_or_none()
        if row:
            row.price = _dec(price)
        else:
            session.add(Price(product_id=product_id, branch_id=bid, price=_dec(price),
                              company_id=price_cid))
    # Tarozi sloti — kompaniya bo'yicha (bo'sh satr = tegilmaydi, 0 = bo'shatish)
    if scale_plu.strip():
        if price_cid is None:
            return _redirect(f"/products/{product_id}", err="Tarozi sloti uchun kompaniya kerak")
        raw = scale_plu.strip()
        if not raw.isdigit() or int(raw) > SCALE_PLU_MAX:
            return _redirect(f"/products/{product_id}", err=f"Tarozi sloti 1–{SCALE_PLU_MAX} oralig'ida bo'lishi kerak")
        slot_result = UpsertResult()
        await apply_scale_slots(session, {(price_cid, product_id): (int(raw) or None)},
                                slot_result, datetime.now())
        if slot_result.errors:
            await session.rollback()
            return _redirect(f"/products/{product_id}", err=f"Slot band: {slot_result.errors[0]}")
    product.updated_at = datetime.now()
    await session.commit()
    for bc in product.barcodes:
        await cache_delete(f"{BARCODE_CACHE_PREFIX}{bc.barcode}")
    return _redirect(f"/products/{product_id}", msg="Saqlandi")


@router.post("/products/{product_id}/delete")
async def product_delete(
    product_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/products", err=READONLY_ERR)
    product = await _scoped_product(session, user, product_id)
    if not product:
        return _redirect("/products", err="Tovar topilmadi")
    product.deleted_at = datetime.now()
    await session.commit()
    for bc in product.barcodes:
        await cache_delete(f"{BARCODE_CACHE_PREFIX}{bc.barcode}")
    return _redirect("/products", msg="Tovar o'chirildi (soft)")


# ---------------- Catalog: categories & brands ----------------
@router.get("/catalog", response_class=HTMLResponse)
async def catalog_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    qp = request.query_params
    q = qp.get("q", "").strip()

    cat_order, cat_sort, cat_dir = _sorting(request, {
        "id": Category.id, "name": Category.name, "external_id": Category.external_id,
    }, "name", "asc", key_param="csort", dir_param="cdir")
    brand_order, brand_sort, brand_dir = _sorting(request, {
        "id": Brand.id, "name": Brand.name, "external_id": Brand.external_id,
    }, "name", "asc", key_param="bsort", dir_param="bdir")

    cat_query = _scope_by_company(
        select(Category).where(Category.deleted_at.is_(None)), Category, user)
    brand_query = _scope_by_company(
        select(Brand).where(Brand.deleted_at.is_(None)), Brand, user)
    if q:
        cat_query = cat_query.where(
            Category.name.ilike(f"%{q}%") | Category.external_id.ilike(f"%{q}%"))
        brand_query = brand_query.where(
            Brand.name.ilike(f"%{q}%") | Brand.external_id.ilike(f"%{q}%"))

    categories = (await session.execute(cat_query.order_by(cat_order))).scalars().all()
    brands = (await session.execute(brand_query.order_by(brand_order))).scalars().all()

    # Har bir kategoriya/brend bo'yicha tovarlar soni
    cat_counts = dict((await session.execute(
        _scope_by_company(
            select(Product.category_id, func.count()).where(Product.deleted_at.is_(None)),
            Product, user,
        ).group_by(Product.category_id)
    )).all())
    brand_counts = dict((await session.execute(
        _scope_by_company(
            select(Product.brand_id, func.count()).where(Product.deleted_at.is_(None)),
            Product, user,
        ).group_by(Product.brand_id)
    )).all())
    cat_names = {c.id: c.name for c in categories}

    if qp.get("format") == "csv":
        what = qp.get("what", "categories")
        if what == "brands":
            return _csv_response(
                "brendlar.csv", ["ID", "Nomi", "1C kodi", "Tovarlar"],
                [[b.id, b.name, b.external_id or "", brand_counts.get(b.id, 0)] for b in brands])
        return _csv_response(
            "kategoriyalar.csv", ["ID", "Nomi", "1C kodi", "Ota kategoriya", "Tovarlar"],
            [[c.id, c.name, c.external_id or "", cat_names.get(c.parent_id, ""),
              cat_counts.get(c.id, 0)] for c in categories])

    return _render(request, "catalog.html", user, categories=categories, brands=brands,
                   q=q, cat_counts=cat_counts, brand_counts=brand_counts,
                   cat_names=cat_names,
                   cat_sort=cat_sort, cat_dir=cat_dir,
                   brand_sort=brand_sort, brand_dir=brand_dir, qs=_qs(request))


@router.post("/catalog/category")
async def category_create(
    name: str = Form(...),
    parent_id: str = Form(""),
    external_id: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/catalog", err=READONLY_ERR)
    session.add(Category(name=name.strip(), company_id=user.company_id,
                         parent_id=int(parent_id) if parent_id else None,
                         external_id=external_id.strip() or None))
    await session.commit()
    return _redirect("/catalog", msg="Kategoriya qo'shildi")


@router.post("/catalog/brand")
async def brand_create(
    name: str = Form(...),
    external_id: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/catalog", err=READONLY_ERR)
    session.add(Brand(name=name.strip(), company_id=user.company_id,
                      external_id=external_id.strip() or None))
    await session.commit()
    return _redirect("/catalog", msg="Brend qo'shildi")


# ---------------- Warehouses & stocks ----------------
@router.get("/warehouses", response_class=HTMLResponse)
async def warehouses_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    qp = request.query_params
    q = qp.get("q", "").strip()
    branch_filter = qp.get("branch", "")

    order_by, sort, direction = _sorting(request, {
        "id": Warehouse.id, "name": Warehouse.name,
        "external_id": Warehouse.external_id, "branch": Warehouse.branch_id,
    }, "id", "asc")

    query = _scope_by_company(
        select(Warehouse).where(Warehouse.deleted_at.is_(None)), Warehouse, user
    ).order_by(order_by)
    if branch_filter:
        if branch_filter == "none":
            query = query.where(Warehouse.branch_id.is_(None))
        elif branch_filter.isdigit():
            query = query.where(Warehouse.branch_id == int(branch_filter))
    if q:
        query = query.where(
            Warehouse.name.ilike(f"%{q}%") | Warehouse.external_id.ilike(f"%{q}%")
        )

    warehouses = (await session.execute(query)).scalars().all()
    branches = await _branches_for(session, user)
    branch_names = dict((await session.execute(select(Branch.id, Branch.name))).all())

    if qp.get("format") == "csv":
        return _csv_response(
            "warehouses.csv", ["ID", "Nomi", "1C kodi", "Filial"],
            [[w.id, w.name, w.external_id or "", branch_names.get(w.branch_id, "")]
             for w in warehouses],
        )

    return _render(request, "warehouses.html", user, warehouses=warehouses,
                   branches=branches, branch_names=branch_names,
                   q=q, branch_filter=branch_filter, sort=sort, dir=direction,
                   qs=_qs(request))


@router.post("/warehouses/create")
async def warehouse_create(
    name: str = Form(...),
    branch_id: str = Form(""),
    external_id: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/warehouses", err=READONLY_ERR)
    session.add(Warehouse(
        name=name.strip(),
        branch_id=int(branch_id) if branch_id else user.branch_id,
        external_id=external_id.strip() or None,
        company_id=user.company_id,
    ))
    await session.commit()
    return _redirect("/warehouses", msg="Ombor qo'shildi")


@router.get("/warehouses/{warehouse_id}", response_class=HTMLResponse)
async def warehouse_detail(
    warehouse_id: int,
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    warehouse = (await session.execute(
        select(Warehouse).where(Warehouse.id == warehouse_id)
    )).scalar_one_or_none()
    if not warehouse or not _company_ok(user, warehouse.company_id):
        return _redirect("/warehouses", err="Ombor topilmadi")
    qp = request.query_params
    page = _page(request)
    q = qp.get("q", "").strip()
    stock_filter = qp.get("stock", "")      # '' | in | out (qoldiq bor / nol)
    mtype = qp.get("mtype", "")

    stock_query = (
        select(Stock, Product.name)
        .join(Product, Product.id == Stock.product_id)
        .where(Stock.warehouse_id == warehouse_id)
    )
    if q:
        stock_query = stock_query.where(
            Product.name.ilike(f"%{q}%") | Product.external_id.ilike(f"%{q}%"))
    if stock_filter == "in":
        stock_query = stock_query.where(Stock.quantity > 0)
    elif stock_filter == "out":
        stock_query = stock_query.where(Stock.quantity <= 0)

    stock_order, sort, direction = _sorting(request, {
        "name": Product.name, "qty": Stock.quantity, "product": Stock.product_id,
    }, "name", "asc")

    move_query = (
        select(StockMovement, Product.name)
        .join(Product, Product.id == StockMovement.product_id)
        .where(StockMovement.warehouse_id == warehouse_id)
    )
    if mtype:
        move_query = move_query.where(StockMovement.movement_type == mtype)

    if qp.get("format") == "csv":
        if qp.get("what") == "movements":
            rows = (await session.execute(
                move_query.order_by(StockMovement.id.desc()).limit(10000))).all()
            return _csv_response(
                f"harakatlar_{warehouse.name}.csv",
                ["ID", "Tovar", "Miqdor", "Turi", "Hujjat turi", "Hujjat", "Izoh", "Vaqt"],
                [[m.id, pname, m.quantity, m.movement_type.value,
                  m.document_type or "", m.document_id or "", m.note or "",
                  m.created_at.strftime("%Y-%m-%d %H:%M") if m.created_at else ""]
                 for m, pname in rows])
        rows = (await session.execute(stock_query.order_by(stock_order).limit(50000))).all()
        return _csv_response(
            f"qoldiqlar_{warehouse.name}.csv", ["Tovar ID", "Tovar", "Qoldiq"],
            [[st.product_id, pname, st.quantity] for st, pname in rows])

    stock_total = await _count_query(session, stock_query)
    stocks = (await session.execute(
        stock_query.order_by(stock_order)
        .offset((page - 1) * PER_PAGE).limit(PER_PAGE + 1)
    )).all()
    movements = (await session.execute(
        move_query.order_by(StockMovement.id.desc()).limit(50)
    )).all()
    products = (await session.execute(
        _scope_by_company(select(Product).where(Product.deleted_at.is_(None)), Product, user)
        .order_by(Product.name).limit(500)
    )).scalars().all()
    # Ko'chirish uchun: shu kompaniyaning boshqa omborlari
    others_q = select(Warehouse).where(Warehouse.id != warehouse_id, Warehouse.deleted_at.is_(None))
    if _cid(user) is not None:
        others_q = others_q.where(
            (Warehouse.company_id == _cid(user)) | Warehouse.company_id.is_(None))
    other_warehouses = (await session.execute(others_q.order_by(Warehouse.name))).scalars().all()
    return _render(request, "warehouse_detail.html", user,
                   w=warehouse, stocks=stocks[:PER_PAGE],
                   has_next=len(stocks) > PER_PAGE, page=page,
                   stock_total=stock_total, q=q, stock_filter=stock_filter,
                   mtype=mtype, movements=movements,
                   products=products, movement_types=[m.value for m in MovementType],
                   other_warehouses=other_warehouses,
                   sort=sort, dir=direction, qs=_qs(request))


@router.post("/warehouses/{warehouse_id}/transfer")
async def warehouse_transfer(
    warehouse_id: int,
    product_id: int = Form(...),
    quantity: str = Form(...),
    to_warehouse_id: int = Form(...),
    note: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Paneldan ko'chirish — API bilan bir xil hujjat mantig'i, hujjat
    raqami avtomatik (ADMIN-...), tarixda ikkala omborda ko'rinadi."""
    if not can_write(user):
        return _redirect(f"/warehouses/{warehouse_id}", err=READONLY_ERR)
    warehouse = (await session.execute(
        select(Warehouse).where(Warehouse.id == warehouse_id)
    )).scalar_one_or_none()
    if not warehouse or not _company_ok(user, warehouse.company_id):
        return _redirect("/warehouses", err="Ombor topilmadi")
    doc = {
        "document_id": f"ADMIN-{datetime.now():%Y%m%d%H%M%S}-{user.id}",
        "from_warehouse_id": warehouse_id,
        "to_warehouse_id": to_warehouse_id,
        "note": note.strip() or f"Admin panel: {user.username}",
        "items": [{"product_id": product_id, "quantity": quantity.strip()}],
    }
    try:
        result = await apply_stock_transfer(session, doc, default_company_id=_cid(user))
        if result.errors:
            await session.rollback()
            return _redirect(f"/warehouses/{warehouse_id}", err=f"Ko'chirilmadi: {result.errors[0][:150]}")
        session.add(SyncLog(
            entity_type="STOCK_TRANSFER", entity_id=result.document_id,
            direction=SyncDirection.FROM_1C, status="DONE",
            message=f"{result.from_warehouse_external_id} -> {result.to_warehouse_external_id}: "
                    f"{result.moved} products, by {user.username} (panel)",
            company_id=_cid(user),
        ))
        await session.commit()
    except Exception as e:  # noqa: BLE001
        await session.rollback()
        return _redirect(f"/warehouses/{warehouse_id}", err=f"Xato: {str(e)[:120]}")
    return _redirect(f"/warehouses/{warehouse_id}",
                     msg=f"Ko'chirildi: {result.stocks[0]['quantity']} → {result.to_warehouse_external_id or to_warehouse_id}")


@router.post("/warehouses/{warehouse_id}/adjust")
async def warehouse_adjust(
    warehouse_id: int,
    product_id: int = Form(...),
    quantity: str = Form(...),
    movement_type: str = Form("ADJUSTMENT"),
    note: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect(f"/warehouses/{warehouse_id}", err=READONLY_ERR)
    warehouse = (await session.execute(
        select(Warehouse).where(Warehouse.id == warehouse_id)
    )).scalar_one_or_none()
    if not warehouse or not _company_ok(user, warehouse.company_id):
        return _redirect("/warehouses", err="Ombor topilmadi")
    try:
        await apply_stock_change(
            session,
            product_id=product_id,
            warehouse_id=warehouse_id,
            delta=_dec(quantity),
            movement_type=MovementType(movement_type),
            document_type="ADMIN",
            note=note.strip() or f"Admin panel: {user.username}",
        )
        await session.commit()
    except Exception as e:
        await session.rollback()
        return _redirect(f"/warehouses/{warehouse_id}", err=f"Xato: {str(e)[:120]}")
    return _redirect(f"/warehouses/{warehouse_id}", msg="Qoldiq o'zgartirildi")


# ---------------- Customers ----------------
@router.get("/customers", response_class=HTMLResponse)
async def customers_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    page = _page(request)
    qp = request.query_params
    search = qp.get("search", "").strip()
    debt = qp.get("debt", "")
    query = _scope_by_company(
        select(Customer).where(Customer.deleted_at.is_(None)), Customer, user
    )
    if search:
        query = query.where(
            Customer.name.ilike(f"%{search}%")
            | Customer.phone_number.ilike(f"%{search}%")
            | Customer.card_number.ilike(f"%{search}%")
        )
    if debt == "1":
        query = query.where(Customer.balance < 0)

    order, sort, direction = _sorting(request, {
        "id": Customer.id, "name": Customer.name, "balance": Customer.balance,
    }, "id")
    total = await _count_query(session, query)
    rows = (await session.execute(
        query.order_by(order).offset((page - 1) * PER_PAGE).limit(PER_PAGE + 1)
    )).scalars().all()

    if qp.get("format") == "csv":
        csv_rows = [[c.id, c.name, c.phone_number or "", c.card_number or "", c.balance]
                    for c in (await session.execute(query.order_by(order).limit(10000))).scalars().all()]
        return _csv_response("mijozlar.csv",
                             ["ID", "Nomi", "Telefon", "Karta", "Balans"], csv_rows)

    return _render(request, "customers.html", user,
                   customers=rows[:PER_PAGE], has_next=len(rows) > PER_PAGE,
                   page=page, search=search, debt=debt, total=total,
                   sort=sort, dir=direction, qs=_qs(request))


@router.post("/customers/create")
async def customer_create(
    name: str = Form(...),
    phone_number: str = Form(""),
    card_number: str = Form(""),
    external_id: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/customers", err=READONLY_ERR)
    session.add(Customer(
        name=name.strip(),
        phone_number=phone_number.strip() or None,
        card_number=card_number.strip() or None,
        external_id=external_id.strip() or None,
        company_id=user.company_id,
    ))
    try:
        await session.commit()
    except Exception as e:
        await session.rollback()
        return _redirect("/customers", err=f"Xato: {str(e)[:120]}")
    return _redirect("/customers", msg="Mijoz qo'shildi")


@router.get("/customers/{customer_id}", response_class=HTMLResponse)
async def customer_detail(
    customer_id: int,
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    customer = (await session.execute(
        select(Customer).where(Customer.id == customer_id)
    )).scalar_one_or_none()
    if not customer or not _company_ok(user, customer.company_id):
        return _redirect("/customers", err="Mijoz topilmadi")
    transactions = (await session.execute(
        select(CustomerTransaction)
        .where(CustomerTransaction.customer_id == customer_id)
        .order_by(CustomerTransaction.id.desc())
        .limit(50)
    )).scalars().all()
    return _render(request, "customer_detail.html", user,
                   c=customer, transactions=transactions,
                   tx_types=[t.value for t in CustomerTransactionType])


@router.post("/customers/{customer_id}/tx")
async def customer_add_tx(
    customer_id: int,
    transaction_type: str = Form(...),
    amount: str = Form(...),
    note: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect(f"/customers/{customer_id}", err=READONLY_ERR)
    customer = (await session.execute(
        select(Customer).where(Customer.id == customer_id).with_for_update()
    )).scalar_one_or_none()
    if not customer or not _company_ok(user, customer.company_id):
        return _redirect("/customers", err="Mijoz topilmadi")
    tx_type = CustomerTransactionType(transaction_type)
    amount_d = _dec(amount)
    session.add(CustomerTransaction(
        customer_id=customer_id, transaction_type=tx_type, amount=amount_d,
        note=note.strip() or f"Admin panel: {user.username}",
    ))
    if tx_type == CustomerTransactionType.SALE:
        customer.balance = Decimal(customer.balance) - amount_d
    else:
        customer.balance = Decimal(customer.balance) + amount_d
    await session.commit()
    return _redirect(f"/customers/{customer_id}", msg="Tranzaksiya qo'shildi")


# ---------------- Promotions ----------------
@router.get("/promotions", response_class=HTMLResponse)
async def promotions_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    qp = request.query_params
    q = qp.get("q", "").strip()
    branch_id = qp.get("branch_id", "")
    active_filter = qp.get("active", "")
    type_filter = qp.get("type", "")

    query = _scope_by_company(
        select(Promotion).options(selectinload(Promotion.products))
        .where(Promotion.deleted_at.is_(None)),
        Promotion, user,
    )
    if q:
        query = query.where(Promotion.name.ilike(f"%{q}%") | Promotion.external_id.ilike(f"%{q}%"))
    if branch_id == "none":
        query = query.where(Promotion.branch_id.is_(None))
    elif branch_id.isdigit():
        query = query.where(Promotion.branch_id == int(branch_id))
    if active_filter in ("1", "0"):
        query = query.where(Promotion.is_active.is_(active_filter == "1"))
    if type_filter in [d.value for d in DiscountType]:
        query = query.where(Promotion.discount_type == DiscountType(type_filter))

    order, sort, direction = _sorting(request, {
        "id": Promotion.id, "name": Promotion.name, "value": Promotion.value,
        "start": Promotion.start_date, "end": Promotion.end_date,
        "active": Promotion.is_active,
    }, "id")

    promotions = (await session.execute(query.order_by(order))).scalars().all()
    branches = await _branches_for(session, user)
    branch_names = dict((await session.execute(select(Branch.id, Branch.name))).all())

    if qp.get("format") == "csv":
        return _csv_response(
            "aksiyalar.csv",
            ["ID", "Nomi", "1C kodi", "Turi", "Qiymat", "Boshlanish", "Tugash",
             "Filial", "Tovarlar", "Holat"],
            [[p.id, p.name, p.external_id or "", p.discount_type.value, p.value,
              p.start_date.strftime("%Y-%m-%d") if p.start_date else "",
              p.end_date.strftime("%Y-%m-%d") if p.end_date else "",
              branch_names.get(p.branch_id, ""), len(p.products),
              "aktiv" if p.is_active else "noaktiv"] for p in promotions],
        )

    promo_products = (await session.execute(
        _scope_by_company(select(Product).where(Product.deleted_at.is_(None)), Product, user)
        .order_by(Product.name).limit(500)
    )).scalars().all()
    return _render(request, "promotions.html", user,
                   promotions=promotions, promo_products=promo_products,
                   branches=branches, branch_names=branch_names,
                   q=q, branch_id=branch_id, active_filter=active_filter,
                   type_filter=type_filter,
                   sort=sort, dir=direction, qs=_qs(request),
                   discount_types=[d.value for d in DiscountType])


@router.post("/promotions/create")
async def promotion_create(
    request: Request,
    name: str = Form(...),
    discount_type: str = Form("PERCENT"),
    value: str = Form(...),
    start_date: str = Form(""),
    end_date: str = Form(""),
    branch_id: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/promotions", err=READONLY_ERR)
    form = await request.form()
    product_ids = [int(v) for v in form.getlist("product_ids") if str(v).isdigit()]
    promotion = Promotion(
        name=name.strip(),
        discount_type=DiscountType(discount_type),
        value=_dec(value),
        start_date=_parse_date(start_date),
        end_date=_parse_date(end_date),
        company_id=user.company_id,
        branch_id=int(branch_id) if branch_id else None,
    )
    session.add(promotion)
    await session.flush()
    for product_id in set(product_ids):
        session.add(PromotionProduct(promotion_id=promotion.id, product_id=product_id))
    await session.commit()
    return _redirect("/promotions", msg="Aksiya qo'shildi")


@router.post("/promotions/{promotion_id}/toggle")
async def promotion_toggle(
    promotion_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/promotions", err=READONLY_ERR)
    promotion = (await session.execute(
        select(Promotion).where(Promotion.id == promotion_id)
    )).scalar_one_or_none()
    if promotion and _company_ok(user, promotion.company_id):
        promotion.is_active = not promotion.is_active
        await session.commit()
    return _redirect("/promotions", msg="Holat o'zgartirildi")


# ---------------- Sales & returns ----------------
@router.get("/sales", response_class=HTMLResponse)
async def sales_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    page = _page(request)
    qp = request.query_params
    status_filter = qp.get("status", "")
    q = qp.get("q", "").strip()
    branch_id = qp.get("branch_id", "")
    date_from = _parse_date(qp.get("date_from"))
    date_to = _parse_date(qp.get("date_to"))

    query = _scope_sales(
        select(Sale).options(selectinload(Sale.items), selectinload(Sale.payments)),
        user,
    )
    if status_filter:
        query = query.where(Sale.status == status_filter)
    if q:
        query = query.where(Sale.external_id.ilike(f"%{q}%"))
    if branch_id:
        query = query.where(Sale.branch_id == int(branch_id))
    if date_from:
        query = query.where(Sale.created_at >= date_from)
    if date_to:
        query = query.where(Sale.created_at < date_to + timedelta(days=1))

    order, sort, direction = _sorting(request, {
        "id": Sale.id, "total": Sale.total_amount, "created": Sale.created_at,
    }, "id")

    # Joriy filtr bo'yicha agregat: soni va jami summa.
    # Holat tanlanmagan bo'lsa bekor qilingan sotuvlar summaga kirmaydi.
    agg_query = query if status_filter else query.where(Sale.status != SaleStatus.CANCELLED)
    agg_sub = agg_query.order_by(None).subquery()
    agg = (await session.execute(
        select(func.count(), func.coalesce(func.sum(agg_sub.c.total_amount), 0))
        .select_from(agg_sub)
    )).first()

    rows = (await session.execute(
        query.order_by(order).offset((page - 1) * PER_PAGE).limit(PER_PAGE + 1)
    )).scalars().all()

    if qp.get("format") == "csv":
        csv_rows = [[s.id, s.external_id,
                     s.sold_at.strftime("%Y-%m-%d %H:%M") if s.sold_at else "",
                     s.total_amount, s.discount_amount, s.status.value,
                     "ha" if s.synced_to_1c else "yo'q", s.onec_document_id or ""]
                    for s in (await session.execute(query.order_by(order).limit(10000))).scalars().all()]
        return _csv_response("sotuvlar.csv",
                             ["ID", "POS raqami", "Sana", "Summa", "Chegirma", "Holat", "1C", "1C hujjat"],
                             csv_rows)

    branches = await _branches_for(session, user)
    return _render(request, "sales.html", user,
                   sales=rows[:PER_PAGE], has_next=len(rows) > PER_PAGE,
                   page=page, status_filter=status_filter, q=q,
                   branch_id=branch_id, branches=branches,
                   date_from=qp.get("date_from", ""), date_to=qp.get("date_to", ""),
                   agg_count=agg[0] if agg else 0, agg_sum=agg[1] if agg else 0,
                   sort=sort, dir=direction, qs=_qs(request))


@router.get("/sales/{sale_id}", response_class=HTMLResponse)
async def sale_detail(
    sale_id: int,
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    allowed = (await session.execute(
        _scope_sales(select(Sale.id).where(Sale.id == sale_id), user)
    )).first()
    if not allowed:
        return _redirect("/sales", err="Sotuv topilmadi")
    sale = (await session.execute(
        select(Sale)
        .options(selectinload(Sale.items), selectinload(Sale.payments),
                 selectinload(Sale.returns).selectinload(SaleReturn.items))
        .where(Sale.id == sale_id)
    )).scalar_one_or_none()
    if not sale:
        return _redirect("/sales", err="Sotuv topilmadi")
    product_names = dict((await session.execute(
        select(Product.id, Product.name).where(
            Product.id.in_([i.product_id for i in sale.items] or [0])
        )
    )).all())
    customer = None
    if sale.customer_id:
        customer = (await session.execute(
            select(Customer).where(Customer.id == sale.customer_id)
        )).scalar_one_or_none()
    fiscal_receipts = (await session.execute(
        select(FiscalReceipt).where(FiscalReceipt.sale_id == sale_id)
    )).scalars().all()
    marking_codes = (await session.execute(
        select(MarkingCode).where(MarkingCode.sale_id == sale_id)
    )).scalars().all()
    revisions = (await session.execute(
        select(SaleRevision).where(SaleRevision.sale_id == sale_id).order_by(SaleRevision.revision.desc())
    )).scalars().all()
    return _render(request, "sale_detail.html", user,
                   s=sale, product_names=product_names, customer=customer,
                   fiscal_receipts=fiscal_receipts, marking_codes=marking_codes,
                   revisions=revisions)


@router.post("/sales/{sale_id}/cancel")
async def sale_cancel_apply(
    sale_id: int,
    reason: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Sotuvni bekor qilish (storno): o'chirilmaydi, status CANCELLED,
    tovar omborga qaytadi, mijoz qarzi yopiladi, 1C ga CANCEL boradi."""
    if not can_write(user):
        return _redirect(f"/sales/{sale_id}", err="Bekor qilish huquqi yo'q")
    allowed = (await session.execute(
        _scope_sales(select(Sale.id).where(Sale.id == sale_id), user)
    )).first()
    if not allowed:
        return _redirect("/sales", err="Sotuv topilmadi")
    sale = (await session.execute(select(Sale).where(Sale.id == sale_id))).scalar_one_or_none()
    if not sale:
        return _redirect("/sales", err="Sotuv topilmadi")
    company_id = _cid(user)
    if company_id is None and sale.branch_id is not None:
        company_id = await session.scalar(
            select(Branch.company_id).where(Branch.id == sale.branch_id))
    try:
        snap = await cancel_sale(
            session, sale,
            cancelled_by=user.username or f"user:{user.id}",
            reason=reason, company_id=company_id,
        )
        if snap["already_cancelled"]:
            await session.rollback()
            return _redirect(f"/sales/{sale_id}", msg="Sotuv allaqachon bekor qilingan")
        session.add(SyncLog(
            entity_type="SALE_CANCEL",
            entity_id=str(sale.id),
            direction=SyncDirection.TO_1C,
            status="DONE",
            message=f"{user.username} bekor qildi {sale.external_id}"
                    + (f": {reason.strip()}" if reason.strip() else ""),
            company_id=company_id,
        ))
        await session.commit()
    except SaleCancelError as e:
        await session.rollback()
        return _redirect(f"/sales/{sale_id}", err=f"Bekor qilib bo'lmadi: {e}")
    except Exception as e:  # noqa: BLE001 — hech narsa yarim holda qolmasin
        await session.rollback()
        return _redirect(f"/sales/{sale_id}", err=f"Bekor qilib bo'lmadi: {str(e)[:150]}")
    restored = len(snap["restored_stocks"])
    debt = snap["customer_debt_reversed"]
    return _redirect(
        f"/sales/{sale_id}",
        msg=(f"Sotuv bekor qilindi: {restored} tovar omborga qaytdi"
             + (f", mijoz qarzi {debt} ga kamaydi" if debt else "")
             + ". Kassalar yangi qoldiqni keyingi sinxronizatsiyada oladi."),
    )


@router.get("/returns", response_class=HTMLResponse)
async def returns_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    page = _page(request)
    qp = request.query_params
    q = qp.get("q", "").strip()
    branch_id = qp.get("branch_id", "")
    synced = qp.get("synced", "")
    date_from = _parse_date(qp.get("date_from"))
    date_to = _parse_date(qp.get("date_to"))

    query = select(SaleReturn).options(selectinload(SaleReturn.items))
    if _cid(user) is not None:
        query = query.where(SaleReturn.sale_id.in_(_scoped_sale_ids_subq(user)))
    if q:
        sale_match = select(Sale.id).where(Sale.external_id.ilike(f"%{q}%"))
        query = query.where(
            SaleReturn.external_id.ilike(f"%{q}%") | SaleReturn.sale_id.in_(sale_match)
        )
    if branch_id.isdigit():
        query = query.where(SaleReturn.sale_id.in_(
            select(Sale.id).where(Sale.branch_id == int(branch_id))
        ))
    if synced in ("1", "0"):
        query = query.where(SaleReturn.synced_to_1c.is_(synced == "1"))
    if date_from:
        query = query.where(SaleReturn.created_at >= date_from)
    if date_to:
        query = query.where(SaleReturn.created_at < date_to + timedelta(days=1))

    order, sort, direction = _sorting(request, {
        "id": SaleReturn.id, "total": SaleReturn.total_amount,
        "created": SaleReturn.created_at, "sale": SaleReturn.sale_id,
    }, "id")

    agg_sub = query.order_by(None).subquery()
    agg = (await session.execute(
        select(func.count(), func.coalesce(func.sum(agg_sub.c.total_amount), 0))
        .select_from(agg_sub)
    )).first()

    if qp.get("format") == "csv":
        all_rows = (await session.execute(query.order_by(order).limit(10000))).scalars().all()
        return _csv_response(
            "qaytarishlar.csv",
            ["ID", "Raqam", "Sotuv ID", "Summa", "Chegirma", "Sabab", "Pozitsiya", "1C", "Vaqt"],
            [[r.id, r.external_id, r.sale_id, r.total_amount, r.discount_amount,
              r.reason or "", len(r.items), "ha" if r.synced_to_1c else "yo'q",
              r.created_at.strftime("%Y-%m-%d %H:%M") if r.created_at else ""]
             for r in all_rows],
        )

    rows = (await session.execute(
        query.order_by(order).offset((page - 1) * PER_PAGE).limit(PER_PAGE + 1)
    )).scalars().all()
    branches = await _branches_for(session, user)
    return _render(request, "returns.html", user,
                   returns=rows[:PER_PAGE], has_next=len(rows) > PER_PAGE, page=page,
                   q=q, branch_id=branch_id, branches=branches, synced=synced,
                   date_from=qp.get("date_from", ""), date_to=qp.get("date_to", ""),
                   agg_count=agg[0] if agg else 0, agg_sum=agg[1] if agg else 0,
                   sort=sort, dir=direction, qs=_qs(request))


# ---------------- Cashboxes ----------------
@router.get("/cashboxes", response_class=HTMLResponse)
async def cashboxes_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    qp = request.query_params
    q = qp.get("q", "").strip()
    branch_filter = qp.get("branch", "")
    active_filter = qp.get("active", "")

    order_by, sort, direction = _sorting(request, {
        "id": Cashbox.id, "name": Cashbox.name,
        "external_id": Cashbox.external_id, "branch": Cashbox.branch_id,
        "active": Cashbox.is_active,
    }, "id", "asc")

    query = select(Cashbox).where(Cashbox.deleted_at.is_(None))
    if _cid(user) is not None:
        query = query.where(
            Cashbox.branch_id.in_(_company_branch_ids_subq(user))
            | Cashbox.branch_id.is_(None)
        )
    if branch_filter:
        if branch_filter == "none":
            query = query.where(Cashbox.branch_id.is_(None))
        elif branch_filter.isdigit():
            query = query.where(Cashbox.branch_id == int(branch_filter))
    if active_filter in ("1", "0"):
        query = query.where(Cashbox.is_active == (active_filter == "1"))
    if q:
        query = query.where(
            Cashbox.name.ilike(f"%{q}%") | Cashbox.external_id.ilike(f"%{q}%")
        )

    cashboxes = (await session.execute(query.order_by(order_by))).scalars().all()
    branches = await _branches_for(session, user)
    branch_names = dict((await session.execute(select(Branch.id, Branch.name))).all())

    if qp.get("format") == "csv":
        return _csv_response(
            "cashboxes.csv", ["ID", "Nomi", "1C kodi", "Filial", "Holat"],
            [[c.id, c.name, c.external_id or "", branch_names.get(c.branch_id, ""),
              "aktiv" if c.is_active else "noaktiv"] for c in cashboxes],
        )

    return _render(request, "cashboxes.html", user, cashboxes=cashboxes,
                   branches=branches, branch_names=branch_names,
                   q=q, branch_filter=branch_filter, active_filter=active_filter,
                   sort=sort, dir=direction, qs=_qs(request))


@router.post("/cashboxes/create")
async def cashbox_create(
    name: str = Form(...),
    branch_id: str = Form(""),
    external_id: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/cashboxes", err=READONLY_ERR)
    session.add(Cashbox(
        name=name.strip(),
        branch_id=int(branch_id) if branch_id else user.branch_id,
        external_id=external_id.strip() or None,
    ))
    await session.commit()
    return _redirect("/cashboxes", msg="Kassa qo'shildi")


@router.post("/cashboxes/{cashbox_id}/toggle")
async def cashbox_toggle(
    cashbox_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/cashboxes", err=READONLY_ERR)
    cashbox = (await session.execute(select(Cashbox).where(Cashbox.id == cashbox_id))).scalar_one_or_none()
    if cashbox:
        cashbox.is_active = not cashbox.is_active
        await session.commit()
    return _redirect("/cashboxes", msg="Holat o'zgartirildi")


# ---------------- Marking & fiscal ----------------
@router.get("/marking", response_class=HTMLResponse)
async def marking_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    page = _page(request)
    qp = request.query_params
    status_filter = qp.get("status", "")
    q = qp.get("q", "").strip()
    date_from = _parse_date(qp.get("date_from"))
    date_to = _parse_date(qp.get("date_to"))

    query = select(MarkingCode)
    if _cid(user) is not None:
        query = query.where(
            MarkingCode.sale_id.in_(_scoped_sale_ids_subq(user))
            | MarkingCode.sale_id.is_(None)
        )
    if status_filter:
        query = query.where(MarkingCode.status == status_filter)
    if q:
        query = query.where(MarkingCode.code.ilike(f"%{q}%") | MarkingCode.gtin.ilike(f"%{q}%"))
    if date_from:
        query = query.where(MarkingCode.created_at >= date_from)
    if date_to:
        query = query.where(MarkingCode.created_at < date_to + timedelta(days=1))

    order, sort, direction = _sorting(request, {
        "id": MarkingCode.id, "code": MarkingCode.code, "gtin": MarkingCode.gtin,
        "status": MarkingCode.status, "sold": MarkingCode.sold_at,
        "created": MarkingCode.created_at,
    }, "id")

    total = await _count_query(session, query)
    if qp.get("format") == "csv":
        all_rows = (await session.execute(query.order_by(order).limit(10000))).scalars().all()
        return _csv_response(
            "markirovka.csv", ["ID", "Kod", "GTIN", "Holat", "Sotuv", "Sotilgan", "ASL"],
            [[m.id, m.code, m.gtin or "", m.status.value, m.sale_id or "",
              m.sold_at.strftime("%Y-%m-%d %H:%M") if m.sold_at else "",
              "ha" if m.asl_synced else "yo'q"] for m in all_rows],
        )

    rows = (await session.execute(
        query.order_by(order).offset((page - 1) * PER_PAGE).limit(PER_PAGE + 1)
    )).scalars().all()
    counts = dict((await session.execute(
        select(MarkingCode.status, func.count(MarkingCode.id)).group_by(MarkingCode.status)
    )).all())
    return _render(request, "marking.html", user,
                   codes=rows[:PER_PAGE], has_next=len(rows) > PER_PAGE, page=page,
                   status_filter=status_filter, q=q, total=total,
                   date_from=qp.get("date_from", ""), date_to=qp.get("date_to", ""),
                   counts={k.value if hasattr(k, "value") else k: v for k, v in counts.items()},
                   statuses=[s.value for s in MarkingCodeStatus],
                   sort=sort, dir=direction, qs=_qs(request))


@router.get("/fiscal", response_class=HTMLResponse)
async def fiscal_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    page = _page(request)
    qp = request.query_params
    q = qp.get("q", "").strip()
    status_filter = qp.get("status", "")
    date_from = _parse_date(qp.get("date_from"))
    date_to = _parse_date(qp.get("date_to"))

    query = select(FiscalReceipt)
    if _cid(user) is not None:
        query = query.where(FiscalReceipt.sale_id.in_(_scoped_sale_ids_subq(user)))
    if status_filter:
        query = query.where(FiscalReceipt.status == status_filter)
    if q:
        sale_match = select(Sale.id).where(Sale.external_id.ilike(f"%{q}%"))
        query = query.where(
            FiscalReceipt.fiscal_number.ilike(f"%{q}%") | FiscalReceipt.sale_id.in_(sale_match)
        )
    if date_from:
        query = query.where(FiscalReceipt.created_at >= date_from)
    if date_to:
        query = query.where(FiscalReceipt.created_at < date_to + timedelta(days=1))

    order, sort, direction = _sorting(request, {
        "id": FiscalReceipt.id, "sale": FiscalReceipt.sale_id,
        "number": FiscalReceipt.fiscal_number, "status": FiscalReceipt.status,
        "attempts": FiscalReceipt.attempts, "created": FiscalReceipt.created_at,
    }, "id")

    total = await _count_query(session, query)
    if qp.get("format") == "csv":
        all_rows = (await session.execute(query.order_by(order).limit(10000))).scalars().all()
        return _csv_response(
            "fiskal.csv", ["ID", "Sotuv", "Fiskal raqam", "Holat", "Urinishlar", "Vaqt"],
            [[f.id, f.sale_id, f.fiscal_number or "", f.status.value, f.attempts,
              f.created_at.strftime("%Y-%m-%d %H:%M") if f.created_at else ""]
             for f in all_rows],
        )

    rows = (await session.execute(
        query.order_by(order).offset((page - 1) * PER_PAGE).limit(PER_PAGE + 1)
    )).scalars().all()
    return _render(request, "fiscal.html", user,
                   receipts=rows[:PER_PAGE], has_next=len(rows) > PER_PAGE, page=page,
                   q=q, status_filter=status_filter, total=total,
                   date_from=qp.get("date_from", ""), date_to=qp.get("date_to", ""),
                   statuses=[st.value for st in FiscalReceiptStatus],
                   sort=sort, dir=direction, qs=_qs(request))


# ---------------- Sync ----------------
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
    if request.query_params.get("format") == "csv":
        all_rows = (await session.execute(query.order_by(order).limit(10000))).scalars().all()
        return _csv_response(
            "sinxronizatsiya.csv",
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
    return _render(request, "sync.html", user,
                   queue=rows[:PER_PAGE], has_next=len(rows) > PER_PAGE, page=page,
                   status_filter=status_filter, entity_filter=entity_filter,
                   q=q, total=total,
                   entity_types=[e.value for e in SyncEntityType],
                   statuses=[st.value for st in SyncStatus],
                   counts={k.value if hasattr(k, "value") else k: v for k, v in counts.items()},
                   logs=logs, sort=sort, dir=direction, qs=_qs(request))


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


# ================= Hub'dan ko'chirilgan qo'shimcha bo'limlar =================
from apps.ai_query.routes import AIQueryRequest, ai_query as _run_ai_query  # noqa: E402
from apps.app_version.models import App, Version  # noqa: E402
from apps.company.models import SecurityKey  # noqa: E402
from apps.device.models import Device  # noqa: E402
from apps.location.models import Location  # noqa: E402
from apps.notification.models import Notification  # noqa: E402
from apps.system_monitor.routes import get_database_info, get_system_info  # noqa: E402
from apps.working_session_tracking.models import WorkingSession  # noqa: E402

ALL_ROLE_VALUES = [r.value for r in UserType]
ALL_STATUS_VALUES = [s.value for s in UserStatus]


async def _managers_for(session: AsyncSession, user: User, company_id: int | None = None):
    """Manager/Supervisor ro'yxati — user yaratish/tahrirlashda bog'lash uchun."""
    query = select(User).where(
        User.user_type.in_([UserType.MANAGER, UserType.SUPERVISOR])
    ).order_by(User.first_name, User.username)
    cid = company_id if company_id is not None else _cid(user)
    if cid is not None:
        query = query.where(User.company_id == cid)
    return (await session.execute(query)).scalars().all()


# ---------------- User detail / edit / manager bog'lash ----------------
@router.get("/users/{user_id}", response_class=HTMLResponse)
async def user_detail(
    user_id: int,
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    target = (await session.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not target or (_cid(user) is not None and target.company_id != _cid(user)):
        return _redirect("/users", err="Foydalanuvchi topilmadi")
    branches = await _branches_for(session, user)
    companies = []
    if is_superadmin(user):
        companies = (await session.execute(select(Company).order_by(Company.name))).scalars().all()
    company_names = dict((await session.execute(select(Company.id, Company.name))).all())
    managers = await _managers_for(session, user, target.company_id if is_superadmin(user) else None)
    locations = (await session.execute(
        select(Location).where(Location.user_id == user_id)
        .order_by(Location.id.desc()).limit(50)
    )).scalars().all()
    manager = None
    if target.manager_id:
        manager = (await session.execute(
            select(User).where(User.id == target.manager_id))).scalar_one_or_none()
    editable = can_write(user) and (
        is_superadmin(user)
        or target.id == user.id
        or (target.company_id == user.company_id
            and target.user_type.value in ADMIN_CREATABLE_ROLES)
    )
    roles = (ALL_ROLE_VALUES if is_superadmin(user)
             else sorted(set(ADMIN_CREATABLE_ROLES) | {target.user_type.value}))
    return _render(request, "user_detail.html", user,
                   t=target, branches=branches, companies=companies,
                   company_names=company_names, managers=managers,
                   manager=manager, locations=locations, editable=editable,
                   roles=roles, statuses=ALL_STATUS_VALUES)


@router.post("/users/{user_id}/update")
async def user_update(
    user_id: int,
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect(f"/users/{user_id}", err=READONLY_ERR)
    target = (await session.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not target or (_cid(user) is not None and target.company_id != _cid(user)):
        return _redirect("/users", err="Foydalanuvchi topilmadi")
    is_self = target.id == user.id
    if not is_superadmin(user) and not is_self and target.user_type.value not in ADMIN_CREATABLE_ROLES:
        return _redirect("/users", err="Bu foydalanuvchini tahrirlash huquqingiz yo'q")

    form = await request.form()

    def val(key: str) -> str:
        return str(form.get(key, "") or "").strip()

    target.first_name = val("first_name") or None
    target.last_name = val("last_name") or None
    if val("email"):
        target.email = val("email")
    target.phone_number = val("phone_number") or None
    target.user_1c_login = val("user_1c_login") or None
    target.user_1c_password = val("user_1c_password") or None
    target.user_1c_id = int(val("user_1c_id")) if val("user_1c_id").isdigit() else None
    target.branch_id = int(val("branch_id")) if val("branch_id") else None
    target.manager_id = int(val("manager_id")) if val("manager_id") else None

    if not is_self:
        new_role = val("user_type")
        allowed = ALL_ROLE_VALUES if is_superadmin(user) else ADMIN_CREATABLE_ROLES
        if new_role and new_role != target.user_type.value:
            if new_role not in allowed:
                return _redirect(f"/users/{user_id}", err=f"Bu rolni berish huquqingiz yo'q: {new_role}")
            target.user_type = UserType(new_role)
        new_status = val("user_status")
        if new_status in ALL_STATUS_VALUES:
            target.user_status = UserStatus(new_status)
    if is_superadmin(user) and val("company_id"):
        target.company_id = int(val("company_id"))

    new_password = str(form.get("password", "") or "")
    if new_password:
        if len(new_password) < 6:
            return _redirect(f"/users/{user_id}", err="Parol kamida 6 belgi bo'lsin")
        target.password = get_password_hash(new_password)

    try:
        await session.commit()
    except Exception as e:
        await session.rollback()
        return _redirect(f"/users/{user_id}", err=f"Xato: {str(e)[:120]}")
    await cache_delete(f"user:session:{target.id}",
                       f"user:login:{target.username.lower()}",
                       f"user:login:{(target.email or '').lower()}")
    return _redirect(f"/users/{user_id}", msg="Saqlandi")


# ---------------- Working sessions ----------------
@router.get("/sessions", response_class=HTMLResponse)
async def sessions_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    page = _page(request)
    qp = request.query_params
    user_filter = qp.get("user_id", "")
    app_filter = qp.get("app", "")
    q = qp.get("q", "").strip()
    date_from = _parse_date(qp.get("date_from"))
    date_to = _parse_date(qp.get("date_to"))

    query = select(WorkingSession, User.username).join(User, User.id == WorkingSession.user_id)
    if _cid(user) is not None:
        query = query.where(User.company_id == _cid(user))
    if user_filter:
        query = query.where(WorkingSession.user_id == int(user_filter))
    if app_filter:
        query = query.where(WorkingSession.app == app_filter)
    if q:
        query = query.where(WorkingSession.device_name.ilike(f"%{q}%"))
    if date_from:
        query = query.where(WorkingSession.session >= date_from)
    if date_to:
        query = query.where(WorkingSession.session < date_to + timedelta(days=1))

    order, sort, direction = _sorting(request, {
        "id": WorkingSession.id, "session": WorkingSession.session,
        "device": WorkingSession.device_name, "app": WorkingSession.app,
        "user": User.username,
    }, "id")

    total = await _count_query(session, query)
    if qp.get("format") == "csv":
        all_rows = (await session.execute(query.order_by(order).limit(10000))).all()
        return _csv_response(
            "sessiyalar.csv", ["ID", "Foydalanuvchi", "Qurilma", "Ilova", "Vaqt", "Test"],
            [[ws.id, uname or "", ws.device_name, ws.app or "",
              ws.session.strftime("%Y-%m-%d %H:%M") if ws.session else "",
              "ha" if ws.is_testing else ""] for ws, uname in all_rows],
        )

    rows = (await session.execute(
        query.order_by(order)
        .offset((page - 1) * PER_PAGE).limit(PER_PAGE + 1)
    )).all()

    users_query = select(User).where(User.id.in_(select(WorkingSession.user_id).scalar_subquery()))
    if _cid(user) is not None:
        users_query = users_query.where(User.company_id == _cid(user))
    session_users = (await session.execute(users_query.order_by(User.username))).scalars().all()
    apps_list = [r[0] for r in (await session.execute(
        select(WorkingSession.app).distinct().order_by(WorkingSession.app))).all() if r[0]]
    return _render(request, "sessions.html", user,
                   rows=rows[:PER_PAGE], has_next=len(rows) > PER_PAGE, page=page,
                   total=total, session_users=session_users, apps_list=apps_list,
                   user_filter=user_filter, app_filter=app_filter, q=q,
                   date_from=qp.get("date_from", ""), date_to=qp.get("date_to", ""),
                   sort=sort, dir=direction, qs=_qs(request))


# ---------------- Devices ----------------
@router.get("/devices", response_class=HTMLResponse)
async def devices_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    page = _page(request)
    qp = request.query_params
    q = qp.get("q", "").strip()
    platform_filter = qp.get("platform", "")
    active_filter = qp.get("active", "")

    query = select(Device, User.username).outerjoin(User, User.id == Device.user_id)
    if _cid(user) is not None:
        query = query.where(User.company_id == _cid(user))
    if q:
        query = query.where(
            Device.name.ilike(f"%{q}%")
            | Device.device_uuid.ilike(f"%{q}%")
            | Device.model.ilike(f"%{q}%")
            | User.username.ilike(f"%{q}%")
        )
    if platform_filter:
        query = query.where(Device.platform == platform_filter)
    if active_filter in ("1", "0"):
        query = query.where(Device.is_active.is_(active_filter == "1"))

    order, sort, direction = _sorting(request, {
        "id": Device.id, "name": Device.name, "platform": Device.platform,
        "model": Device.model, "app_version": Device.app_version,
        "last_seen": Device.last_seen, "user": User.username,
        "active": Device.is_active,
    }, "id")

    total = await _count_query(session, query)
    if qp.get("format") == "csv":
        all_rows = (await session.execute(query.order_by(order).limit(10000))).all()
        return _csv_response(
            "qurilmalar.csv",
            ["ID", "Nomi", "UUID", "Platforma", "Model", "OS", "Ilova versiyasi",
             "Foydalanuvchi", "Oxirgi faollik", "Holat"],
            [[d.id, d.name, d.device_uuid, d.platform or "", d.model or "",
              d.os_version or "", d.app_version or "", uname or "",
              d.last_seen.strftime("%Y-%m-%d %H:%M") if d.last_seen else "",
              "aktiv" if d.is_active else "noaktiv"] for d, uname in all_rows],
        )

    rows = (await session.execute(
        query.order_by(order).offset((page - 1) * PER_PAGE).limit(PER_PAGE + 1)
    )).all()
    platforms = [r[0] for r in (await session.execute(
        select(Device.platform).distinct().order_by(Device.platform))).all() if r[0]]
    return _render(request, "devices.html", user,
                   rows=rows[:PER_PAGE], has_next=len(rows) > PER_PAGE, page=page,
                   total=total, q=q, platforms=platforms,
                   platform_filter=platform_filter, active_filter=active_filter,
                   sort=sort, dir=direction, qs=_qs(request))


# ---------------- Notifications ----------------
@router.get("/notifications", response_class=HTMLResponse)
async def notifications_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    page = _page(request)
    qp = request.query_params
    q = qp.get("q", "").strip()
    company_filter = qp.get("company", "")
    role_filter = qp.get("role", "")

    query = _scope_by_company(select(Notification), Notification, user)
    if q:
        query = query.where(
            Notification.title.ilike(f"%{q}%")
            | Notification.message.ilike(f"%{q}%")
            | Notification.author.ilike(f"%{q}%")
        )
    if is_superadmin(user) and company_filter:
        if company_filter == "none":
            query = query.where(Notification.company_id.is_(None))
        elif company_filter.isdigit():
            query = query.where(Notification.company_id == int(company_filter))
    if role_filter:
        if role_filter == "all":
            query = query.where(Notification.user_type.is_(None))
        else:
            query = query.where(Notification.user_type == role_filter)

    order, sort, direction = _sorting(request, {
        "id": Notification.id, "title": Notification.title,
        "author": Notification.author, "created": Notification.created_at,
    }, "id")

    total = await _count_query(session, query)
    if qp.get("format") == "csv":
        cnames = dict((await session.execute(select(Company.id, Company.name))).all())
        all_rows = (await session.execute(query.order_by(order).limit(10000))).scalars().all()
        return _csv_response(
            "bildirishnomalar.csv",
            ["ID", "Sarlavha", "Matn", "Muallif", "Rol", "Kompaniya", "Sana"],
            [[n.id, n.title, (n.message or "")[:1000], n.author or "",
              n.user_type or "barchasi", cnames.get(n.company_id, ""), n.date or ""]
             for n in all_rows],
        )

    rows = (await session.execute(
        query.order_by(order).offset((page - 1) * PER_PAGE).limit(PER_PAGE + 1)
    )).scalars().all()
    companies = []
    if is_superadmin(user):
        companies = (await session.execute(select(Company).order_by(Company.name))).scalars().all()
    company_names = dict((await session.execute(select(Company.id, Company.name))).all())
    return _render(request, "notifications.html", user,
                   notifications=rows[:PER_PAGE], has_next=len(rows) > PER_PAGE,
                   page=page, total=total, q=q, companies=companies,
                   company_filter=company_filter, role_filter=role_filter,
                   company_names=company_names, roles=ALL_ROLE_VALUES,
                   sort=sort, dir=direction, qs=_qs(request))


@router.post("/notifications/create")
async def notification_create(
    title: str = Form(...),
    message: str = Form(""),
    author: str = Form(""),
    user_type: str = Form(""),
    company_id: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/notifications", err=READONLY_ERR)
    cid = int(company_id) if (is_superadmin(user) and company_id) else user.company_id
    session.add(Notification(
        title=title.strip(),
        message=message.strip() or None,
        author=author.strip() or user.username,
        user_type=user_type.strip() or None,
        company_id=cid,
        date=datetime.now().strftime("%d.%m.%Y"),
    ))
    await session.commit()
    return _redirect("/notifications", msg="Bildirishnoma yuborildi")


@router.post("/notifications/{notification_id}/delete")
async def notification_delete(
    notification_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/notifications", err=READONLY_ERR)
    notification = (await session.execute(
        select(Notification).where(Notification.id == notification_id))).scalar_one_or_none()
    if notification and _company_ok(user, notification.company_id):
        await session.delete(notification)
        await session.commit()
    return _redirect("/notifications", msg="O'chirildi")


# ---------------- API loglari (1500 halqa bufer + 3 kunlik xatolar) ----------------
def _fmt_bytes(size) -> str:
    if size is None or size == "":
        return "—"
    try:
        n = int(size)
    except (TypeError, ValueError):
        return str(size)
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n / (1024 * 1024):.2f} MB"


def _fmt_ts(ts) -> str:
    if not ts:
        return "—"
    try:
        return datetime.fromtimestamp(float(ts)).strftime("%d.%m.%Y %H:%M:%S")
    except Exception:
        return "—"


@router.get("/api-logs", response_class=HTMLResponse)
async def api_logs_page(
    request: Request,
    user: User = Depends(get_admin_user),
):
    """Barcha API so'rovlari (1500 tagacha) va alohida saqlanadigan xatolar (3 kun).

    Loglar bazada emas, Redis (yoki xotira) halqa buferida turadi —
    shuning uchun baza shishmaydi va so'rov tezligiga ta'sir qilmaydi.
    """
    if not is_superadmin(user):
        return _redirect("/", err="API loglari faqat SUPERADMIN uchun")

    qp = request.query_params
    tab = qp.get("tab", "all")
    if tab not in ("all", "errors"):
        tab = "all"
    direction = qp.get("direction", "")
    status_class = qp.get("status", "")
    q_text = qp.get("q", "").strip()
    method = qp.get("method", "")
    sort = qp.get("sort", "time")
    if sort not in ("time", "duration", "status", "path"):
        sort = "time"
    sort_dir = "asc" if qp.get("dir", "desc") == "asc" else "desc"

    if tab == "errors":
        raw_rows = await api_log.fetch_errors(limit=api_log.error_max_entries())
    else:
        raw_rows = await api_log.fetch(limit=api_log.max_entries())

    filtered = filter_api_logs(
        raw_rows,
        direction=direction,
        method=method,
        status_class=status_class,
        q=q_text,
        sort=sort,
        sort_dir=sort_dir,
    )

    per_page = 100
    filtered_total = len(filtered)
    total_pages = max(1, (filtered_total + per_page - 1) // per_page)
    page = min(_page(request), total_pages)
    start = (page - 1) * per_page
    page_rows = [dict(r) for r in filtered[start : start + per_page]]

    for r in page_rows:
        r["_time"] = _fmt_ts(r.get("ts"))
        r["_size"] = _fmt_bytes(r.get("response_size"))

    error_ttl_days = api_log.error_ttl_seconds() / 86400
    error_ttl_label = int(error_ttl_days) if error_ttl_days.is_integer() else round(error_ttl_days, 1)

    return _render(
        request, "api_logs.html", user,
        rows=page_rows,
        tab=tab,
        page=page,
        total_pages=total_pages,
        filtered_total=filtered_total,
        total=await api_log.count(),
        cap=api_log.max_entries(),
        error_total=await api_log.count_errors(),
        error_cap=api_log.error_max_entries(),
        error_ttl_days=error_ttl_label,
        ttl_hours=round(api_log.ttl_seconds() / 3600, 1),
        body_limit_kb=round(api_log.body_limit() / 1024),
        log_enabled=api_log.enabled(),
        storage=await api_log.storage_name(),
        direction=direction, status_class=status_class, q_text=q_text,
        method=method, sort=sort, dir=sort_dir, qs=_qs(request),
    )


@router.get("/api-logs/detail/{log_id}")
async def api_logs_detail(
    log_id: str,
    user: User = Depends(get_admin_user),
):
    """Bitta API log yozuvining to'liq ma'lumotlarini JSON ko'rinishida qaytaradi."""
    if not is_superadmin(user):
        return JSONResponse({"detail": "Faqat SUPERADMIN uchun"}, status_code=403)
    entry = await api_log.get_by_id(log_id)
    if entry is None:
        return JSONResponse({"detail": "Log topilmadi (eskirgan yoki tozalangan)"}, status_code=404)
    data = dict(entry)
    data["_time"] = _fmt_ts(data.get("ts"))
    data["_size"] = _fmt_bytes(data.get("response_size"))
    return JSONResponse(data)


@router.post("/api-logs/clear")
async def api_logs_clear(
    scope: str = Form("all"),
    tab: str = Form("all"),
    user: User = Depends(get_admin_user),
):
    if not is_superadmin(user):
        return _redirect("/api-logs", err="Faqat SUPERADMIN tozalay oladi")
    if scope not in ("all", "logs", "errors"):
        scope = "all"
    await api_log.clear(scope=scope)
    labels = {
        "all": "Barcha API loglari va xatolar tozalandi",
        "logs": "Umumiy API loglari tozalandi (xatolar saqlandi)",
        "errors": "Alohida xato loglari tozalandi",
    }
    target = "/api-logs?tab=errors" if tab == "errors" else "/api-logs"
    return _redirect(target, msg=labels[scope])


# ---------------- Desktop yangilanishlar (MinIO) ----------------
DESKTOP_UPDATES_PREFIX = "updates/"
DESKTOP_ARCHIVE_PREFIX = "updates/archive/"
@router.get("/desktop-updates", response_class=HTMLResponse)
async def desktop_updates_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    show_deleted = request.query_params.get("deleted") == "1"
    query = select(DesktopAppVersion).order_by(DesktopAppVersion.id.desc()).limit(200)
    if not show_deleted:
        query = query.where(DesktopAppVersion.deleted_at.is_(None))
    releases = (await session.execute(query)).scalars().all()
    active = [r for r in releases if r.deleted_at is None]
    latest = active[0] if active else None
    deleted_count = (await session.execute(
        select(func.count(DesktopAppVersion.id))
        .where(DesktopAppVersion.deleted_at.isnot(None))
    )).scalar() or 0
    return _render(
        request, "desktop_updates.html", user,
        releases=releases, latest=latest,
        show_deleted=show_deleted, deleted_count=deleted_count,
        url_mode=os.getenv("UPDATES_URL_MODE", "proxy"),
    )


@router.get("/desktop-updates/{release_id}/download")
async def desktop_update_download(
    release_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Relizning ZIP faylini panelдан yuklab olish (o'chirilganini ham)."""
    release = (await session.execute(
        select(DesktopAppVersion).where(DesktopAppVersion.id == release_id)
    )).scalar_one_or_none()
    if not release:
        return _redirect("/desktop-updates", err="Reliz topilmadi")
    try:
        data = minio_storage.get_object(release.object_key)
    except Exception as e:
        return _redirect("/desktop-updates", err=f"MinIO xatosi: {str(e)[:120]}")
    if data is None:
        return _redirect("/desktop-updates", err="Fayl omborda topilmadi")
    return StreamingResponse(
        data,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="app-{release.version}.zip"'
        },
    )


@router.post("/desktop-updates/{release_id}/delete")
async def desktop_update_delete(
    release_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Relizni ro'yxatdan olib qo'yish. Yumshoq o'chirish: yozuv saqlanadi,
    ZIP esa MinIO'da arxiv papkasiga ko'chiriladi — shunda o'sha versiyani
    qayta yuklash mumkin bo'ladi, eski fayl ham yo'qolmaydi."""
    if not is_superadmin(user):
        return _redirect("/desktop-updates", err="Faqat SUPERADMIN o'chira oladi")
    release = (await session.execute(
        select(DesktopAppVersion).where(DesktopAppVersion.id == release_id)
    )).scalar_one_or_none()
    if not release:
        return _redirect("/desktop-updates", err="Reliz topilmadi")
    if release.deleted_at is not None:
        return _redirect("/desktop-updates", err="Bu reliz allaqachon olib qo'yilgan")

    # Bir xil faylga ishora qiluvchi boshqa aktiv reliz bo'lsa (qayta joriy
    # qilingan nusxa) — faylni ko'chirmaymiz, aks holda o'sha reliz buziladi
    shared = (await session.execute(
        select(func.count(DesktopAppVersion.id)).where(
            DesktopAppVersion.object_key == release.object_key,
            DesktopAppVersion.id != release.id,
            DesktopAppVersion.deleted_at.is_(None),
        )
    )).scalar() or 0

    moved = False
    if not shared:
        archive_key = f"{DESKTOP_ARCHIVE_PREFIX}app-{release.version}-{release.id}.zip"
        try:
            moved = minio_storage.move_object(release.object_key, archive_key)
        except Exception as e:
            return _redirect("/desktop-updates", err=f"MinIO xatosi: {str(e)[:120]}")
        if moved:
            release.object_key = archive_key

    release.deleted_at = datetime.now()
    await session.commit()
    where = "arxivga ko'chirildi" if moved else "fayl o'z joyida qoldi"
    return _redirect(
        "/desktop-updates",
        msg=f"{release.version} ro'yxatdan olindi ({where})",
    )


@router.post("/desktop-updates/{release_id}/restore")
async def desktop_update_restore(
    release_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not is_superadmin(user):
        return _redirect("/desktop-updates", err="Faqat SUPERADMIN tiklay oladi")
    release = (await session.execute(
        select(DesktopAppVersion).where(DesktopAppVersion.id == release_id)
    )).scalar_one_or_none()
    if not release:
        return _redirect("/desktop-updates", err="Reliz topilmadi")
    if release.deleted_at is None:
        return _redirect("/desktop-updates", err="Bu reliz allaqachon aktiv")

    # O'shandan keyin xuddi shu raqam bilan yangi reliz yuklangan bo'lishi
    # mumkin — ikkitasi bir vaqtda aktiv bo'la olmaydi
    clash = (await session.execute(
        select(DesktopAppVersion).where(
            DesktopAppVersion.version == release.version,
            DesktopAppVersion.deleted_at.is_(None),
        )
    )).scalar_one_or_none()
    if clash is not None:
        return _redirect(
            "/desktop-updates",
            err=f"{release.version} versiyasi qayta yuklangan — avval uni olib qo'ying",
        )

    # Faylni arxivdan asosiy papkaga qaytaramiz
    if release.object_key.startswith(DESKTOP_ARCHIVE_PREFIX):
        active_key = f"{DESKTOP_UPDATES_PREFIX}app-{release.version}.zip"
        try:
            if minio_storage.move_object(release.object_key, active_key):
                release.object_key = active_key
        except Exception as e:
            return _redirect("/desktop-updates", err=f"MinIO xatosi: {str(e)[:120]}")

    release.deleted_at = None
    await session.commit()
    return _redirect("/desktop-updates", msg=f"{release.version} tiklandi")


@router.post("/desktop-updates/upload")
async def desktop_update_upload(
    version: str = Form(...),
    notes: str = Form(""),
    mandatory: str = Form(""),
    file: UploadFile = File(...),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not is_superadmin(user):
        return _redirect("/desktop-updates", err="Faqat SUPERADMIN reliz chiqara oladi")
    version = version.strip()
    if not version:
        return _redirect("/desktop-updates", err="Versiya kiritilmadi")
    # Faqat AKTIV relizlar orasida takrorlanmasin — olib qo'yilgan raqamni
    # qayta yuklash mumkin (eski yozuv tarixda qoladi)
    if (await session.execute(
            select(DesktopAppVersion).where(
                DesktopAppVersion.version == version,
                DesktopAppVersion.deleted_at.is_(None),
            )
    )).scalar_one_or_none():
        return _redirect("/desktop-updates", err=f"'{version}' versiyasi allaqachon mavjud")

    content = await file.read()
    if not content.startswith(b"PK\x03\x04"):
        return _redirect("/desktop-updates", err="Fayl ZIP arxiv emas")

    object_key = f"{DESKTOP_UPDATES_PREFIX}app-{version}.zip"
    try:
        minio_storage.upload_bytes(object_key, content, content_type="application/zip")
    except Exception as e:
        return _redirect("/desktop-updates", err=f"MinIO xatosi: {str(e)[:120]}")

    session.add(DesktopAppVersion(
        version=version,
        object_key=object_key,
        notes=notes.strip() or None,
        mandatory=bool(mandatory),
    ))
    await session.commit()
    size_mb = len(content) / 1024 / 1024
    return _redirect("/desktop-updates", msg=f"{version} yuklandi ({size_mb:.1f} MB)")


@router.post("/desktop-updates/{release_id}/update")
async def desktop_update_edit(
    release_id: int,
    notes: str = Form(""),
    mandatory: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not is_superadmin(user):
        return _redirect("/desktop-updates", err="Faqat SUPERADMIN o'zgartira oladi")
    release = (await session.execute(
        select(DesktopAppVersion).where(DesktopAppVersion.id == release_id)
    )).scalar_one_or_none()
    if not release:
        return _redirect("/desktop-updates", err="Reliz topilmadi")
    release.notes = notes.strip() or None
    release.mandatory = bool(mandatory)
    await session.commit()
    return _redirect("/desktop-updates", msg="Saqlandi")


@router.post("/desktop-updates/{release_id}/republish")
async def desktop_update_republish(
    release_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Eski relizni yana joriy qilish (rollback) — yozuv o'chirilmaydi,
    o'sha ZIP yangi reliz sifatida ro'yxat boshiga qo'yiladi."""
    if not is_superadmin(user):
        return _redirect("/desktop-updates", err="Faqat SUPERADMIN qayta chiqara oladi")
    release = (await session.execute(
        select(DesktopAppVersion).where(DesktopAppVersion.id == release_id)
    )).scalar_one_or_none()
    if not release:
        return _redirect("/desktop-updates", err="Reliz topilmadi")

    base = release.version.split("+re")[0]
    suffix = 1
    while (await session.execute(select(DesktopAppVersion).where(
            DesktopAppVersion.version == f"{base}+re{suffix}"))).scalar_one_or_none():
        suffix += 1
    session.add(DesktopAppVersion(
        version=f"{base}+re{suffix}",
        object_key=release.object_key,
        notes=release.notes,
        mandatory=release.mandatory,
    ))
    await session.commit()
    return _redirect("/desktop-updates", msg=f"{base} qayta joriy qilindi")


# ---------------- Mobile apps + versions ----------------
@router.get("/apps", response_class=HTMLResponse)
async def apps_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    qp = request.query_params
    q = qp.get("q", "").strip()

    order, sort, direction = _sorting(request, {
        "id": App.id, "name": App.name, "tag": App.tag, "created": App.created_at,
    }, "id", "asc")

    query = select(App).options(selectinload(App.versions))
    if q:
        query = query.where(App.name.ilike(f"%{q}%") | App.tag.ilike(f"%{q}%"))
    apps = (await session.execute(query.order_by(order))).scalars().all()

    if qp.get("format") == "csv":
        return _csv_response(
            "ilova_versiyalari.csv",
            ["Ilova", "Tag", "Versiya", "Build", "Majburiy", "Sarlavha", "URL", "Sana"],
            [[a.name, a.tag or "", v.version, v.build_number,
              "ha" if v.force_update else "yo'q", v.title or "", v.update_url or "",
              v.created_at.strftime("%Y-%m-%d") if v.created_at else ""]
             for a in apps
             for v in sorted(a.versions, key=lambda x: x.build_number, reverse=True)],
        )

    return _render(request, "apps.html", user, apps=apps, q=q,
                   sort=sort, dir=direction, qs=_qs(request))


@router.post("/apps/create")
async def app_create(
    name: str = Form(...),
    tag: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/apps", err=READONLY_ERR)
    session.add(App(name=name.strip(), tag=tag.strip() or None))
    await session.commit()
    return _redirect("/apps", msg="Ilova qo'shildi")


@router.post("/apps/{app_id}/versions/create")
async def app_version_create(
    app_id: int,
    version: str = Form(...),
    build_number: str = Form("1"),
    title: str = Form(""),
    update_url: str = Form(""),
    message: str = Form(""),
    force_update: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/apps", err=READONLY_ERR)
    app_row = (await session.execute(select(App).where(App.id == app_id))).scalar_one_or_none()
    if not app_row:
        return _redirect("/apps", err="Ilova topilmadi")
    session.add(Version(
        app_id=app_id,
        version=version.strip(),
        build_number=int(build_number) if build_number.isdigit() else 1,
        title=title.strip() or None,
        update_url=update_url.strip() or None,
        message=message.strip() or None,
        force_update=bool(force_update),
    ))
    await session.commit()
    return _redirect("/apps", msg="Versiya qo'shildi")


@router.post("/apps/versions/{version_id}/delete")
async def app_version_delete(
    version_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/apps", err=READONLY_ERR)
    row = (await session.execute(select(Version).where(Version.id == version_id))).scalar_one_or_none()
    if row:
        await session.delete(row)
        await session.commit()
    return _redirect("/apps", msg="Versiya o'chirildi")


@router.post("/apps/{app_id}/delete")
async def app_delete(
    app_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not is_superadmin(user):
        return _redirect("/apps", err="Faqat SUPERADMIN o'chira oladi")
    row = (await session.execute(
        select(App).options(selectinload(App.versions)).where(App.id == app_id)
    )).scalar_one_or_none()
    if row:
        for v in row.versions:
            await session.delete(v)
        await session.delete(row)
        await session.commit()
    return _redirect("/apps", msg="Ilova o'chirildi")


# ---------------- Security keys (kompaniya kalitlari) ----------------
@router.post("/companies/{company_id}/security-key")
async def security_key_create(
    company_id: int,
    key: str = Form(...),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not is_superadmin(user):
        return _redirect("/companies", err="Faqat SUPERADMIN")
    exists = (await session.execute(
        select(SecurityKey).where(SecurityKey.company_id == company_id))).scalar_one_or_none()
    if exists:
        exists.key = key.strip()
    else:
        session.add(SecurityKey(company_id=company_id, key=key.strip()))
    await session.commit()
    return _redirect("/companies", msg="Kalit saqlandi")


@router.post("/security-keys/{key_id}/delete")
async def security_key_delete(
    key_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not is_superadmin(user):
        return _redirect("/companies", err="Faqat SUPERADMIN")
    row = (await session.execute(select(SecurityKey).where(SecurityKey.id == key_id))).scalar_one_or_none()
    if row:
        await session.delete(row)
        await session.commit()
    return _redirect("/companies", msg="Kalit o'chirildi")


# ---------------- MX Agent (AI) ----------------
@router.get("/ai", response_class=HTMLResponse)
async def ai_page(
    request: Request,
    user: User = Depends(get_admin_user),
):
    return _render(request, "ai.html", user, question="", result=None, error=None)


@router.post("/ai", response_class=HTMLResponse)
async def ai_ask(
    request: Request,
    question: str = Form(...),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    result, error = None, None
    try:
        result = await _run_ai_query(AIQueryRequest(question=question), session, user)
    except Exception as e:
        detail = getattr(e, "detail", None)
        error = str(detail or e)[:300]
    return _render(request, "ai.html", user, question=question, result=result, error=error)


# ---------------- Tizim holati (monitoring + DB) ----------------
@router.get("/system", response_class=HTMLResponse)
async def system_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not is_superadmin(user):
        return _redirect("/", err="Tizim holati faqat SUPERADMIN uchun")
    sys_info, db_info, sys_err = None, None, None
    try:
        sys_info = await get_system_info()
    except Exception as e:
        sys_err = str(e)[:200]
    try:
        db_info = await get_database_info(session)
    except Exception as e:
        sys_err = (sys_err or "") + " | DB: " + str(e)[:200]
    return _render(request, "system.html", user,
                   sys=sys_info, db=db_info, sys_err=sys_err)


# ================= Tahrirlash (dialoglar uchun) update endpointlari =================
@router.post("/customers/{customer_id}/update")
async def customer_update(
    customer_id: int,
    name: str = Form(...),
    phone_number: str = Form(""),
    card_number: str = Form(""),
    external_id: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/customers", err=READONLY_ERR)
    customer = (await session.execute(
        select(Customer).where(Customer.id == customer_id))).scalar_one_or_none()
    if not customer or not _company_ok(user, customer.company_id):
        return _redirect("/customers", err="Mijoz topilmadi")
    customer.name = name.strip()
    customer.phone_number = phone_number.strip() or None
    customer.card_number = card_number.strip() or None
    customer.external_id = external_id.strip() or None
    try:
        await session.commit()
    except Exception as e:
        await session.rollback()
        return _redirect("/customers", err=f"Xato: {str(e)[:120]}")
    return _redirect("/customers", msg="Saqlandi")


@router.post("/warehouses/{warehouse_id}/update")
async def warehouse_update(
    warehouse_id: int,
    name: str = Form(...),
    branch_id: str = Form(""),
    external_id: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/warehouses", err=READONLY_ERR)
    warehouse = (await session.execute(
        select(Warehouse).where(Warehouse.id == warehouse_id))).scalar_one_or_none()
    if not warehouse or not _company_ok(user, warehouse.company_id):
        return _redirect("/warehouses", err="Ombor topilmadi")
    warehouse.name = name.strip()
    warehouse.branch_id = int(branch_id) if branch_id else None
    warehouse.external_id = external_id.strip() or None
    await session.commit()
    return _redirect("/warehouses", msg="Saqlandi")


@router.post("/promotions/{promotion_id}/update")
async def promotion_update(
    promotion_id: int,
    name: str = Form(...),
    discount_type: str = Form("PERCENT"),
    value: str = Form(...),
    start_date: str = Form(""),
    end_date: str = Form(""),
    branch_id: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/promotions", err=READONLY_ERR)
    promotion = (await session.execute(
        select(Promotion).where(Promotion.id == promotion_id))).scalar_one_or_none()
    if not promotion or not _company_ok(user, promotion.company_id):
        return _redirect("/promotions", err="Aksiya topilmadi")
    promotion.name = name.strip()
    promotion.discount_type = DiscountType(discount_type)
    promotion.value = _dec(value)
    promotion.start_date = _parse_date(start_date)
    promotion.end_date = _parse_date(end_date)
    promotion.branch_id = int(branch_id) if branch_id else None
    await session.commit()
    return _redirect("/promotions", msg="Saqlandi")


@router.post("/cashboxes/{cashbox_id}/update")
async def cashbox_update(
    cashbox_id: int,
    name: str = Form(...),
    branch_id: str = Form(""),
    external_id: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/cashboxes", err=READONLY_ERR)
    cashbox = (await session.execute(
        select(Cashbox).where(Cashbox.id == cashbox_id))).scalar_one_or_none()
    if not cashbox:
        return _redirect("/cashboxes", err="Kassa topilmadi")
    cashbox.name = name.strip()
    cashbox.branch_id = int(branch_id) if branch_id else None
    cashbox.external_id = external_id.strip() or None
    await session.commit()
    return _redirect("/cashboxes", msg="Saqlandi")


@router.post("/catalog/category/{category_id}/update")
async def category_update_panel(
    category_id: int,
    name: str = Form(...),
    external_id: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/catalog", err=READONLY_ERR)
    category = (await session.execute(
        select(Category).where(Category.id == category_id))).scalar_one_or_none()
    if not category or not _company_ok(user, category.company_id):
        return _redirect("/catalog", err="Kategoriya topilmadi")
    category.name = name.strip()
    category.external_id = external_id.strip() or None
    await session.commit()
    return _redirect("/catalog", msg="Saqlandi")


@router.post("/catalog/brand/{brand_id}/update")
async def brand_update_panel(
    brand_id: int,
    name: str = Form(...),
    external_id: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/catalog", err=READONLY_ERR)
    brand = (await session.execute(
        select(Brand).where(Brand.id == brand_id))).scalar_one_or_none()
    if not brand or not _company_ok(user, brand.company_id):
        return _redirect("/catalog", err="Brend topilmadi")
    brand.name = name.strip()
    brand.external_id = external_id.strip() or None
    await session.commit()
    return _redirect("/catalog", msg="Saqlandi")
