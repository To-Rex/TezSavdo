"""Retail admin panel — umumiy qism: router, shablonlar, yordamchilar va modellar importi.

`apps/retail_admin/routes.py` 13 000 qatordan kichik router modullariga bo'lindi. Barcha modullar
`common.router` ga route qo'shadi; tashqi importlar (`from apps.retail_admin.routes import _render`,
`product_detail`, `templates` …) `routes.py` orqali avvalgidek ishlaydi.
"""
from __future__ import annotations

import io
import logging
import os
import json
import re
import time as time_module
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from typing import Optional
from urllib.parse import urlencode
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    RedirectResponse,
    Response,
    StreamingResponse,
)
from fastapi.templating import Jinja2Templates
from sqlalchemy import Integer, String, and_, case, cast, extract, func, literal_column, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from apps.analytics.service import SOLD_STATUSES, WEEKDAYS_UZ, _sales_filter, ts_col
from apps.api_log import service as api_log
from services import minio_storage
from apps.audit.models import ResetAudit
from apps.branch.models import Branch
from apps.company.models import Company
from apps.desktop_update.models import APP_KINDS, APP_POS, APP_TITLES, DesktopAppVersion
from apps.device.models import Device
from apps.device import service as device_service
from apps.company.business import BUSINESS_TYPES, business_context, normalize as normalize_business_type
from apps.company import logo as company_logo
from apps.customer.models import Customer, CustomerTransaction, CustomerTransactionType
from apps.customer.services import record_customer_transaction
from apps.customer.control_models import (
    CustomerAccount,
    CustomerCompanyLink,
    CustomerOrder,
    CustomerOrderItem,
    CustomerSupplier,
)
from apps.customer import mobile_service
from apps.customer.order_service import accept_order as accept_customer_order
from apps.customer import picking_service
from apps.apikey.control_models import ApiKey
from apps.apikey import service as apikey_service
from apps.fiscal.models import FiscalReceipt, FiscalReceiptStatus
from apps.mxik import fill as mxik_fill
from apps.retail_admin import api_docs as apidocs
from apps.retail_admin import diagnostics as diag
from apps.retail_admin.ai_models import AiAudit  # noqa: F401  (jadval metadata uchun)
from apps.mxik import service as mxik_service
from apps.mxik import suggest as mxik_suggest
from apps.mxik import learn as mxik_learn
from apps.marking.models import MarkingCode, MarkingCodeStatus
from apps.product.models import Brand, Category, Price, Product, ProductBarcode, ProductExpiry, ScaleSlot
from apps.retail_admin import cart_removal_export, product_export, promotion_export, sale_export, table_export
from apps.cart_removal.models import CartRemoval
from apps.cart_removal.routes import cashier_name as _removal_cashier_name
from apps.product.routes import barcode_cache_key
from apps.base.scoping import visible_product_ids, company_branch_ids
from apps.promotion import rules as promo_rules
from apps.promotion.models import (
    DiscountType, Promotion, PromotionCategory, PromotionProduct, PromotionTier,
)
from apps.retail_admin import product_history
from apps.retail_admin import supplier_ledger
from apps.product import bundles as product_bundles
from apps.retail_admin.di import (
    ALLOWED_ROLES,
    COOKIE_NAME,
    can_edit_mxik, can_view, can_write,
    get_admin_user,
    is_superadmin, SECTIONS, access_of, clean_overrides, role_access, tenant_business, till_home_for,
)
from apps.cashback.models import CUSTOMER_KIND_LABELS, CUSTOMER_KINDS, CashbackRule, CustomerBonusTransaction
from apps.station.models import PosStation
from apps.station import service as station_service
from apps.stock_analysis import service as stock_analysis
from apps.stock_analysis import trace as stock_trace
from apps.stock_analysis.models import StockAnalysis, StockAnalysisRow
from apps.customer.demographics import GENDER_LABELS, age_of, normalize_gender, resolve_birth_date
from apps.sale.models import (CASHBOX_TYPES, RETURN_STATUS_CANCELLED, Cashbox, FiscalStatus, Payment, ReturnPayment, Sale,
                              SaleItem, SaleReturn, SaleReturnItem,
                              SaleRevision, SaleStatus, normalize_cashbox_type)
from apps.sale.services import (ReturnCancelError, SaleCancelError, SaleDeleteError, cancel_return, cancel_sale,
                                delete_sale)
from apps.branch import reset as branch_reset
from apps.branch import restock as branch_restock
from apps.billing.models import TenantBilling, TenantBillingAudit, TenantPayment
from apps.billing.service import add_months, billing_state, next_due_after_payment, parse_money
from apps.branch.reset import preview_branch_reset, reset_branch
from apps.company import reset as company_reset
from apps.realtime.bus import publish as publish_realtime
from apps.sync.models import SyncDirection, SyncEntityType, SyncLog, SyncQueue, SyncStatus
from apps.sync.services import SCALE_PLU_MAX, UpsertResult, _norm_code, apply_scale_slots, apply_stock_transfer
from apps.user.authentication import authenticate, invalidate_user_caches
from apps.user.jwt_handler import create_access_token
from apps.user.routes import authenticate_any
from apps.base.tenant_middleware import ADMIN_TENANT_COOKIE
from contextlib import asynccontextmanager
from starlette.concurrency import run_in_threadpool
from config import tenancy
from apps.user.models import User, UserStatus, UserType, UserWarehouse
from apps.user.di import invalidate_branch_sessions, invalidate_tenant_sessions  # noqa: F401 — filial joylashuvi/sozlamasi o'zgarganda kassa keshi
from apps.low_stock import service as low_stock_service
from apps.warehouse.models import MovementType, Stock, StockMovement, Warehouse
from apps.warehouse.services import apply_stock_change
from config.database import get_async_session, get_control_session
from config.redis import cache_delete
from config.security import verify_password, get_password_hash
router = APIRouter(prefix="/retail-admin", tags=["Retail Admin"], include_in_schema=False)
templates = Jinja2Templates(directory="templates")
logger = logging.getLogger(__name__)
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
def _rate(value) -> str:
    """Valyuta kursi: ortiqcha nollarsiz («12850.5», «142»); bo'sh — «—»."""
    from apps.currency import money as currency_money
    try:
        return currency_money.trim(value)
    except Exception:  # noqa: BLE001
        return "—"
templates.env.filters["rate"] = _rate
def _local_time(value):
    """Vaqt zonali qiymat (timestamptz bazadan UTC bo'lib keladi) → server vaqti, boshqa ustunlar (`created_at`)
    bilan bir xil ko'rinishda. Zonasiz qiymat o'zgarmaydi."""
    if value is not None and getattr(value, "tzinfo", None) is not None:
        return value.astimezone().replace(tzinfo=None)
    return value
def _qty(value) -> str:
    """Miqdor: minglar bo'shliq bilan, keraksiz nollar (14,000 → 14; 2,500 → 2,5) yo'q."""
    if value is None:
        return "0"
    try:
        d = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return str(value)
    s = f"{d:,.3f}".replace(",", " ")
    s = s.rstrip("0").rstrip(".") if "." in s else s
    return s or "0"
templates.env.filters["qty"] = _qty
templates.env.globals["is_bad_mxik"] = mxik_fill.is_bad_mxik
templates.env.globals["has_any"] = lambda allowed, *keys: bool(set(keys) & set(allowed or ()))
templates.env.globals["bad_mxik_reason"] = mxik_fill.bad_mxik_reason
PER_PAGE = 25
LIST_MAX_SPAN = 40   # cheksiz ro'yxat: bitta so'rovda eng ko'pi shuncha qism (40 × 25 = 1000 qator)
READONLY_ERR = "Bu bo'limda sizda faqat ko'rish huquqi bor"
SCOPE_ERR = "Bu yozuv sizning kompaniyangizga tegishli emas"
ROLE_ORDER = ["ADMIN", "MANAGER", "CASHIER", "PICKER", "WAITER", "COOK", "WAREHOUSE", "SALESMAN", "SUPERVISOR", "MERCHANDISER", "AGENT",
              "VENDOR_AGENT", "EXTERNAL_SELLER", "DELIVERER", "FINANCIST", "HR", "MARKETING", "CEO", "DEALER",
              "FACTORY", "CLIENT", "USER", "SUPERADMIN"]
ROLE_ORDER += [r.value for r in UserType if r.value not in ROLE_ORDER]  # modelga yangi rol qo'shilsa ham ko'rinadi
ROLE_LABELS = {
    "ADMIN": "Administrator", "MANAGER": "Menejer", "CASHIER": "Kassir", "PICKER": "Yig'uvchi", "WAITER": "Ofitsiant", "COOK": "Oshpaz", "WAREHOUSE": "Omborchi",
    "SALESMAN": "Sotuvchi", "SUPERVISOR": "Supervayzer", "MERCHANDISER": "Merchandayzer", "AGENT": "Agent",
    "VENDOR_AGENT": "Yetkazib beruvchi agenti", "EXTERNAL_SELLER": "Tashqi sotuvchi", "DELIVERER": "Yetkazib beruvchi",
    "FINANCIST": "Moliyachi", "HR": "Kadrlar", "MARKETING": "Marketing", "CEO": "Rahbar", "DEALER": "Diler",
    "FACTORY": "Ishlab chiqaruvchi", "CLIENT": "Mijoz", "USER": "Foydalanuvchi", "SUPERADMIN": "Superadmin",
    "INTEGRATOR": "Integrator (1C dasturchisi)",
}
def role_order(values) -> list[str]:
    """Berilgan rollar ROLE_ORDER tartibida (tanlagich va filtr uchun)."""
    wanted = set(values)
    return [r for r in ROLE_ORDER if r in wanted]
ADMIN_CREATABLE_ROLES = [r for r in ROLE_ORDER if r != "SUPERADMIN"]
SUPERADMIN_CREATABLE_ROLES = list(ROLE_ORDER)
def _dec(value: str | None, default: str = "0") -> Decimal:
    raw = (value or default).replace(" ", "").replace(",", ".").strip() or default
    return Decimal(raw)
def _page(request: Request) -> int:
    try:
        return max(1, int(request.query_params.get("page", "1")))
    except ValueError:
        return 1
def _list_part(request: Request) -> tuple[bool, int]:
    """Cheksiz ro'yxat (infinite scroll, `_infinite.html`): `part=rows` — sahifa emas, faqat keyingi qism qatorlari
    (JSON); `span` — birdaniga nechta qism (orqaga qaytganda avval ko'rilgan joygacha bitta so'rovda tiklash).
    Filtr, saralash va `page` avvalgidek — oddiy `?page=N` havolasi ham ishlayveradi. Qaytaradi: (partial, span)."""
    qp = request.query_params
    partial = qp.get("part") == "rows"
    raw = qp.get("span", "")
    span = min(int(raw), LIST_MAX_SPAN) if partial and raw.isdigit() and int(raw) > 0 else 1
    return partial, span
def _list_part_response(resp, *, count: int, shown: int, has_next: bool, page: int, span: int, **extra):
    """Qism javobi: shu sahifa shablonining o'zi faqat qatorlarni chizgan (`partial`) — ko'rinish bitta manbadan."""
    return JSONResponse({
        "html": resp.body.decode(), "count": count, "shown": shown, "has_next": has_next,
        "next_page": page + span if has_next else None, **extra,
    }, headers={"Cache-Control": "no-store"})
def _qs(request: Request, defaults: dict | None = None):
    """Template'larda joriy filtrlashni saqlagan holda link qurish uchun.
    Sort/filtr o'zgarganda page qayta 1 ga tushadi (page aniq berilmasa).
    `defaults` — sahifa o'zi qo'llagan filtrlar (masalan sotuvlarda bugungi sana):
    so'rovda bo'lmasa linklarga qo'shiladi, saralash va sahifalash shu filtrda qoladi."""
    def build(**over):
        params = {k: v for k, v in request.query_params.items() if v != ""}
        for k, v in (defaults or {}).items():
            params.setdefault(k, v)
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
def _no_mxik():
    """Tovarda IKPU (MXIK) kodi yo'q: NULL yoki faqat bo'shliq. To'plam (sovg'a to'plami) kamchilik EMAS — fiskal
    chekka uning o'zi emas, ichidagi tovarlar kiradi (har biri o'z kodi bilan)."""
    return (func.coalesce(func.trim(Product.mxik_code), "") == "") & Product.is_bundle.is_(False)
async def _count_query(session: AsyncSession, query) -> int:
    return (await session.execute(
        select(func.count()).select_from(query.order_by(None).subquery())
    )).scalar() or 0
def _export_requested(qp) -> bool:
    """Ro'yxatni fayl qilib yuklash so'ralganmi. Eksport faqat Excel: `?format=xlsx`. Eski havolalardagi
    `?format=csv` ham shu Excel faylni beradi (CSV chiqarilmaydi)."""
    return (qp.get("format") or "").lower() in ("xlsx", "csv")
async def _xlsx_response(filename: str, header: list[str], rows: list[list], sheet: str = "") -> Response:
    """Ro'yxatning Excel (xlsx) fayli: bitta varaq — sarlavha va qatorlar (`table_export`). Kitob alohida
    oqimda yig'iladi — katta eksport boshqa so'rovlarni to'xtatib qo'ymaydi."""
    name = table_export.xlsx_name(filename)
    content = await run_in_threadpool(table_export.build_workbook, header, rows, sheet or name[:-5])
    return Response(
        content=content, media_type=table_export.XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": table_export.content_disposition(name)},
    )
def _nav_tenants(user: User | None) -> list:
    """Sahifa yuqorisidagi kompaniya menyusi ro'yxati (SUPERADMIN): faol tenantlar,
    nomi bo'yicha. Kesh startup'da va har tenant so'rovida to'ldiriladi."""
    if not (user and is_superadmin(user)):
        return []
    tenants = [t for t in tenancy.cached_tenants().values() if t.status == "active"]
    return sorted(tenants, key=lambda t: (t.name or "").lower())
COMPANY_MENU_LIMIT = 200
COMPANY_KIND_SHORT: dict[str, str] = {
    "RETAIL": "Magazin", "KITCHEN": "Oshxona", "FITNESS": "Fitnes", "CLOTHING": "Kiyim-kechak",
    "DISTRIBUTION": "Distribution 1C", "NASIYASAVDA": "Nasiya savdo",
}
def _company_kind_label(business_type: str | None) -> str:
    """Menyu uchun qisqa tur nomi; noma'lum/bo'sh — «Magazin» (boshqa joyda `normalize` ham shunday)."""
    from apps.company.business import normalize as _normalize_business

    return COMPANY_KIND_SHORT.get(_normalize_business(business_type), "Magazin")
def _company_menu_rows(tenants: list, *, query: str = "") -> list[dict]:
    """Menyu uchun qatorlar: nom, tur (magazin/oshxona/fitnes), baza, id, logotip belgisi.

    `query` — nom yoki id bo'yicha filtr (registrga befarq). Ro'yxat `_nav_tenants` dan keladi —
    ya'ni faol kompaniyalar, nomi bo'yicha tartiblangan.
    """
    q = (query or "").strip().lower()
    out = []
    for t in tenants:
        name = t.name or f"#{t.id}"
        if q and q not in name.lower() and q != str(t.id) and q not in (t.db_name or "").lower():
            continue
        out.append({
            "id": t.id,
            "name": name,
            "kind": _company_kind_label(getattr(t, "business_type", None)),
            "business_type": normalize_business_type(getattr(t, "business_type", None)),
            "db_name": getattr(t, "db_name", None) or "",
            "logo": getattr(t, "logo_updated_at", None) is not None,
            "initial": (name.strip()[:1] or "?").upper(),
        })
        if len(out) >= COMPANY_MENU_LIMIT:
            break
    return out
def _render(request: Request, name: str, user: User | None, **ctx):
    tid = tenancy.current_tenant_id()
    tenant = tenancy.cached_tenants().get(tid) if tid else None
    access = access_of(user) if user else {}
    # Faoliyat turi (magazin/oshxona): belgi, rang va atamalar — faqat ko'rinish
    biz = business_context(tenant)
    avatar_url = None
    if user is not None:
        try:
            from apps.user import avatar as user_avatar
            avatar_url = user_avatar.url_for_user(user)
        except Exception:  # noqa: BLE001 — profil surati sahifani buzmasin
            avatar_url = None
    ctx.update(
        avatar_url=avatar_url,
        biz=biz,
        business_types=BUSINESS_TYPES,
        request=request,
        user=user,
        is_sa=bool(user and is_superadmin(user)),
        writable=bool(user and can_write(user)),
        can_delete_customers=bool(
            user and (is_superadmin(user)
                      or getattr(user.user_type, "value", "") == "ADMIN")),
        mxik_writable=bool(user and can_edit_mxik(user)),   # IKPU (MXIK) maydonlari: omborchi ham yozadi
        allowed=set(access),                     # bo'limlar (navigatsiya, bosh sahifa kartalari)
        access=access,
        section_labels={**SECTIONS, **biz["sections"]},   # oshxonada bo'lim nomlari o'zgaradi
        role_label=ROLE_LABELS.get(str(getattr(user.user_type, "value", "")), "") if user else "",
        msg=request.query_params.get("msg"),
        err=request.query_params.get("err"),
        tenant=tenant,
        tenant_id=tid,
        nav_tenants=(nav_tenants := _nav_tenants(user)),
        # Menyu uchun tayyor qatorlar (nom, tur, baza) — shablonda qayta hisoblanmaydi
        company_menu=_company_menu_rows(nav_tenants),
    )
    return templates.TemplateResponse(request, f"retail_admin/{name}", ctx)
def _safe_next(path: str | None) -> str:
    """Kompaniya almashgach qaytish manzili: faqat admin panel ichidagi BO'LIM
    (`/retail-admin/<bo'lim>`). Tashqi manzil, `//host`, query — rad; yozuv
    sahifasi (`/sales/322`) boshqa kompaniyada bo'lmaydi — bo'lim ro'yxatiga."""
    raw = (path or "").strip().split("?", 1)[0].split("#", 1)[0]
    if not raw.startswith("/retail-admin") or raw.startswith("//") or "\\" in raw:
        return "/"
    rest = raw[len("/retail-admin"):].strip("/")
    section = rest.split("/", 1)[0] if rest else ""
    if not section or section in ("tenants", "login", "logout"):
        return "/"
    return f"/{section}"
def _redirect(path: str, msg: str | None = None, err: str | None = None):
    # Langar (`#bo'lim`) so'rov qismidan KEYIN turadi: aks holda `?msg=` langar ichida qolib, xabar ham ko'rinmaydi,
    # sahifa ham kerakli bo'limga surilmaydi.
    path, _, anchor = path.partition("#")
    url = f"/retail-admin{path}"
    # Xabar matni URL ga qo'yiladi — apostrof (`A'zo`), `%`, `&`, `#` manzilni buzadi
    # (avval `InvalidURL` bilan 500 bo'lardi). Matn HAR DOIM shu yerda kodlanadi — chaqiruvchi XOM matn beradi
    # (o'zi kodlab yubormasin). Avval «`%` bor bo'lsa — allaqachon kodlangan» deb taxmin qilinardi: «10% dan
    # oshmasin», «10%dan» kabi xabarlar buzilib chiqardi (2026-12-04); kodlab yuboradigan ikki modul
    # (`banner_pages`, `ai_memory_pages`) xom matnga o'tkazildi.
    # Testlar: `tests/test_fitness_member_delete.py`, `tests/test_customer_app_catalog.py`.
    from urllib.parse import quote

    def _keep(value) -> str:
        return quote(str(value), safe="")

    if msg:
        url += ("&" if "?" in url else "?") + "msg=" + _keep(msg)
    if err:
        url += ("&" if "?" in url else "?") + "err=" + _keep(err)
    if anchor:
        url += "#" + anchor
    return RedirectResponse(url=url, status_code=303)
def _cid(user: User) -> int | None:
    """Scoping uchun kompaniya: SUPERADMIN hech qachon cheklanmaydi."""
    return None if is_superadmin(user) else user.company_id
def _form_flag(value: str | None) -> bool:
    """HTML checkbox: belgilanmagan bo'lsa maydon kelmaydi (bo'sh) — False. Matn bo'lmagan qiymat (route funksiyasi
    to'g'ridan-to'g'ri chaqirilganda berilmagan `Form(...)` standarti) ham False."""
    return isinstance(value, str) and value.strip().lower() in ("1", "true", "on", "yes")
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
class _CompanyOption:
    """Dialoglardagi «Kompaniya» ro'yxati elementi (id, name)."""
    __slots__ = ("id", "name")

    def __init__(self, id: int, name: str):
        self.id = id
        self.name = name
async def _company_choices(session: AsyncSession, user: User) -> list[_CompanyOption]:
    """SUPERADMIN uchun HAMMA kompaniya: joriy bazadagi `companies` + markaziy
    tenantlar ro'yxati (har biri o'z bazasida). Oddiy admin uchun bo'sh —
    yozuv avtomatik o'z kompaniyasiga bog'lanadi."""
    if not is_superadmin(user):
        return []
    names = {c.id: c.name for c in (await session.execute(select(Company))).scalars().all()}
    try:
        for t in await tenancy.list_tenants():
            names.setdefault(t.id, t.name)
    except Exception:  # noqa: BLE001 — markaziy baza javob bermasa joriy baza kompaniyalari qoladi
        pass
    return sorted((_CompanyOption(i, n or f"#{i}") for i, n in names.items()),
                  key=lambda c: c.name.lower())
async def _company_target(session: AsyncSession, user: User, company_id: str):
    """Dialogda tanlangan kompaniya → (company_id, boshqa_tenant_id yoki None, xato).
    Joriy bazada bor kompaniya → shu bazaga; boshqa faol tenant → o'sha
    kompaniya bazasiga (SUPERADMIN uchun). Oddiy admin — o'z kompaniyasi."""
    raw = (company_id or "").strip()
    if not (is_superadmin(user) and raw):
        return user.company_id, None, None
    if not raw.isdigit():
        return None, None, "Kompaniya noto'g'ri tanlandi"
    cid = int(raw)
    if (await session.execute(select(Company.id).where(Company.id == cid))).scalar_one_or_none() is not None:
        return cid, None, None
    if cid == tenancy.current_tenant_id():
        return cid, None, None
    t = await tenancy.get_tenant(cid)
    if t is None or t.status != "active":
        return None, None, "Kompaniya topilmadi yoki faol emas"
    return cid, cid, None
def _redirect_to_tenant(path: str, tenant_id: int, msg: str | None = None, err: str | None = None):
    """Boshqa kompaniya bazasiga yozilgach SUPERADMIN o'sha kompaniyaga o'tadi
    (cookie), shunda yangi yozuv ro'yxatda darhol ko'rinadi."""
    response = _redirect(path, msg=msg, err=err)
    response.set_cookie(ADMIN_TENANT_COOKIE, str(tenant_id), httponly=True, samesite="lax",
                        max_age=60 * 60 * 24 * 30)
    return response
def _tenant_label(tenant_id: int) -> str:
    t = tenancy.cached_tenants().get(tenant_id)
    return (t.name if t else None) or f"#{tenant_id}"
def _company_branch_ids_subq(user: User):
    return select(Branch.id).where(Branch.company_id == _cid(user)).scalar_subquery()
def _company_user_ids_subq(user: User):
    return select(User.id).where(User.company_id == _cid(user)).scalar_subquery()
_SALE_TS = func.coalesce(Sale.sold_at, Sale.created_at)
_YEAR_FMT = literal_column("'YYYY'")
_MONTH_FMT = literal_column("'YYYY-MM'")
_DAY_FMT = literal_column("'YYYY-MM-DD'")
_WEEK_FMT = literal_column("'IYYY-IW'")
_ORIGIN_LABELS = {"POS": "Kassa", "1C": "1C import"}
def _scope_sales(query, user: User):
    if _cid(user) is not None:
        return query.where(
            Sale.branch_id.in_(_company_branch_ids_subq(user))
            | Sale.cashier_id.in_(_company_user_ids_subq(user))
        )
    return query
def _scoped_sale_ids_subq(user: User):
    return _scope_sales(select(Sale.id), user).scalar_subquery()
async def _sales_stats(session: AsyncSession, all_sub, money_sub) -> dict:
    """Sotuvlar sahifasining kengaytirilgan statistikasi — joriy filtr bo'yicha,
    sahifalashsiz. [all_sub] — filtrga tushgan hamma sotuv (holatlar kesimi),
    [money_sub] — pul hisoblari uchun sotuvlar (holat tanlanmagan bo'lsa bekor
    qilinganlarsiz, avvalgi «Jami summa» bilan bir xil to'plam).

    Foyda — tannarxi kiritilgan tovarlar bo'yicha: (sotilgan − chegirma) −
    tannarx × miqdor, qaytarilgan qatorlari ayirilgan; tannarx hech bir tovarda
    yo'q bo'lsa None. Qamrov — tannarxi ma'lum qatorlar tushumining ulushi.
    """
    ids = select(money_sub.c.id)
    by_status = {str(getattr(st, "value", st)): int(n) for st, n in (await session.execute(
        select(all_sub.c.status, func.count()).group_by(all_sub.c.status)
    )).all()}
    sales, gross, discount, promo, customers, cashiers_n, stations = (await session.execute(
        select(func.count(), func.coalesce(func.sum(money_sub.c.total_amount), 0),
               func.coalesce(func.sum(money_sub.c.discount_amount), 0),
               func.coalesce(func.sum(money_sub.c.promo_discount), 0),
               func.count(func.distinct(money_sub.c.customer_id)),
               func.count(func.distinct(money_sub.c.cashier_id)),
               func.count(func.distinct(money_sub.c.station_id)))
        .select_from(money_sub)
    )).one()
    net_line = SaleItem.amount - SaleItem.discount
    cost_known = Product.cost_price.isnot(None)
    products, units, revenue, rev_known, cost_sum, cost_products = (await session.execute(
        select(func.count(func.distinct(SaleItem.product_id)), func.coalesce(func.sum(SaleItem.quantity), 0),
               func.coalesce(func.sum(net_line), 0),
               func.coalesce(func.sum(case((cost_known, net_line), else_=0)), 0),
               func.coalesce(func.sum(case((cost_known, Product.cost_price * SaleItem.quantity), else_=0)), 0),
               func.count(func.distinct(case((cost_known, SaleItem.product_id)))))
        .select_from(SaleItem).join(Product, Product.id == SaleItem.product_id)
        .where(SaleItem.sale_id.in_(ids))
    )).one()
    returns_n, returned_sum = (await session.execute(
        select(func.count(SaleReturn.id), func.coalesce(func.sum(SaleReturn.total_amount), 0))
        .where(SaleReturn.sale_id.in_(ids), SaleReturn.deleted_at.is_(None), SaleReturn.status != RETURN_STATUS_CANCELLED)
    )).one()
    ret_net = SaleReturnItem.amount - SaleReturnItem.discount
    returned_units, ret_rev_known, ret_cost_sum = (await session.execute(
        select(func.coalesce(func.sum(SaleReturnItem.quantity), 0),
               func.coalesce(func.sum(case((cost_known, ret_net), else_=0)), 0),
               func.coalesce(func.sum(case((cost_known, Product.cost_price * SaleReturnItem.quantity), else_=0)), 0))
        .select_from(SaleReturnItem)
        .join(SaleReturn, SaleReturn.id == SaleReturnItem.return_id)
        .join(Product, Product.id == SaleReturnItem.product_id)
        .where(SaleReturn.sale_id.in_(ids), SaleReturn.deleted_at.is_(None), SaleReturn.status != RETURN_STATUS_CANCELLED)
    )).one()
    pays = (await session.execute(
        select(Payment.payment_type, func.coalesce(func.sum(Payment.amount), 0), func.count(Payment.id))
        .where(Payment.sale_id.in_(ids)).group_by(Payment.payment_type)
    )).all()
    top = (await session.execute(
        select(Product.id, Product.name, func.coalesce(func.sum(SaleItem.quantity), 0),
               func.coalesce(func.sum(net_line), 0), func.count(func.distinct(SaleItem.sale_id)))
        .select_from(SaleItem).join(Product, Product.id == SaleItem.product_id)
        .where(SaleItem.sale_id.in_(ids)).group_by(Product.id, Product.name)
        .order_by(func.sum(net_line).desc(), func.sum(SaleItem.quantity).desc(), Product.name).limit(10)
    )).all()
    cashiers = (await session.execute(
        select(User.id, User.first_name, User.last_name, User.username,
               func.count(money_sub.c.id), func.coalesce(func.sum(money_sub.c.total_amount), 0))
        .select_from(money_sub).join(User, User.id == money_sub.c.cashier_id)
        .group_by(User.id, User.first_name, User.last_name, User.username)
        .order_by(func.sum(money_sub.c.total_amount).desc(), User.username).limit(10)
    )).all()
    gross, returned_sum, revenue = Decimal(gross), Decimal(returned_sum), Decimal(revenue)
    profit, coverage = None, 0
    if cost_products:
        profit = (Decimal(rev_known) - Decimal(cost_sum)) - (Decimal(ret_rev_known) - Decimal(ret_cost_sum))
        coverage = int(round(Decimal(rev_known) / revenue * 100)) if revenue else 0
    by_pay = {str(getattr(t, "value", t)): Decimal(a) for t, a, _ in pays}
    return {
        "sales": int(sales),
        "completed": by_status.get("COMPLETED", 0), "partial": by_status.get("PARTIAL_RETURN", 0),
        "returned_count": by_status.get("RETURNED", 0), "cancelled": by_status.get("CANCELLED", 0),
        "gross": gross, "discount": Decimal(discount), "promo": Decimal(promo),
        "returns": int(returns_n), "returned_sum": returned_sum, "returned_units": Decimal(returned_units),
        "net": gross - returned_sum,
        "products": int(products), "units": Decimal(units),
        "avg_check": (gross / sales).quantize(Decimal("0.01")) if sales else Decimal(0),
        "customers": int(customers), "cashiers": int(cashiers_n), "stations": int(stations),
        "profit": profit, "cost_products": int(cost_products), "cost_coverage": coverage,
        "debt": by_pay.get("DEBT", Decimal(0)), "cash": by_pay.get("CASH", Decimal(0)), "card": by_pay.get("CARD", Decimal(0)),
        "payments": sorted([(str(getattr(t, "value", t)), Decimal(a), int(n)) for t, a, n in pays], key=lambda x: -x[1]),
        "top": [(pid, name, Decimal(q), Decimal(s), int(n)) for pid, name, q, s, n in top],
        "by_cashier": [(uid, " ".join(x for x in [fn, ln] if x) or un, int(n), Decimal(s)) for uid, fn, ln, un, n, s in cashiers],
    }
async def _branches_for(session: AsyncSession, user: User) -> list[Branch]:
    query = select(Branch).order_by(Branch.name)
    if _cid(user) is not None:
        query = query.where(Branch.company_id == _cid(user))
    return (await session.execute(query)).scalars().all()
async def _branch_names_for_prices(session: AsyncSession, products) -> dict[int, str]:
    """Sahifadagi tovarlarning filial narxlari qaysi filialga tegishli — id → nom."""
    ids = {pr.branch_id for p in products for pr in p.prices if pr.branch_id is not None}
    if not ids:
        return {}
    return dict((await session.execute(select(Branch.id, Branch.name).where(Branch.id.in_(ids)))).all())
def _price_texts(p, branch_names: dict[int, str]) -> tuple[str, str, object]:
    """Tovar narxi ro'yxat/eksport uchun: (ko'rinadigan matn, sichqoncha izohi, to'liq matn).

    Kompaniya narxi (filialsiz qator) bo'lsa — u. Bo'lmasa filial narxi:
    bitta filial — narxning o'zi (izohda filial nomi), bir nechta filial —
    ixcham oraliq (izohda «Filial: narx; …»). Narx yo'q — bo'sh (avvalgidek).
    """
    def cur_tip(pr) -> str:
        # Valyutadagi narx: so'mdagi qiymat ko'rinadi, asl narx — izohda
        bits = _price_cur_bits(pr)
        return f"{bits['cur_text']} dan o'girilgan ({bits['cur_rate']})" if bits["cur_text"] else ""

    base_row = next((pr for pr in p.prices if pr.branch_id is None), None)
    if base_row is not None:
        return _money(base_row.price), cur_tip(base_row), base_row.price
    branch = sorted((pr for pr in p.prices if pr.branch_id is not None), key=lambda pr: pr.branch_id)
    if not branch:
        return "", "", ""
    def name(pr):
        return branch_names.get(pr.branch_id) or f"#{pr.branch_id}"
    if len(branch) == 1:
        tip = f"Filial narxi: {name(branch[0])}"
        if cur_tip(branch[0]):
            tip += " · " + cur_tip(branch[0])
        return _money(branch[0].price), tip, branch[0].price
    full = "; ".join(f"{name(pr)}: {_money(pr.price)}" for pr in branch)
    values = [pr.price for pr in branch]
    low, high = min(values), max(values)
    compact = _money(low) if low == high else f"{_money(low)} – {_money(high)}"
    # Jadval/karta ustunida ixcham oraliq; to'liq filial kesimi — tooltip,
    # dialog va tovar kartasida. Uchinchi qiymat to'liqligicha qoladi.
    return compact, full, full
def _price_cur_bits(price_row) -> dict:
    """Valyutadagi narx (docs/MULTI_CURRENCY.md 11): asl narx va kurs — ko'rsatish uchun; so'mdagi narxda bo'sh."""
    if price_row is None or getattr(price_row, "price_currency", None) is None or price_row.price_cur is None:
        return {"cur_text": "", "cur_rate": ""}
    from apps.currency import money as currency_money, prices as price_currency
    rate = price_row.currency_rate
    return {"cur_text": price_currency.label(price_row.price_cur, price_row.price_currency),
            "cur_rate": (f"1 {price_row.price_currency} = {currency_money.trim(rate)} so'm" if rate is not None else "")}
def _price_branch_view(product, branches, branch_names: dict[int, str],
                       slot_by_price: dict[int, int] | None = None) -> dict:
    """Tovar narxlarini filial kesimida ko'rsatish uchun yagona ko'rinish.

    Natija dialog va tovar kartasi uchun bir xil: kompaniya narxi (agar bor
    bo'lsa), barcha filiallar — narxi kiritilmaganlari ham — va narxi bor,
    lekin filial ro'yxatida topilmagan eski qatorlar. `bar` — eng yuqori
    narxga nisbatan foiz (vizual chiziq uchun), `is_low`/`is_high` —
    qiymatlar har xil bo'lgandagina belgilanadi.
    """
    slot_by_price = slot_by_price or {}
    prices = list(getattr(product, "prices", None) or [])
    rows: list[dict] = []
    seen_branches: set[int] = set()

    # Kompaniya darajasidagi narxlar: oddiy adminda bitta, SUPERADMIN
    # ko'rinishida umumiy tovar uchun bir nechta kompaniyaniki bo'lishi mumkin.
    company_prices = sorted(
        (pr for pr in prices if pr.branch_id is None),
        key=lambda pr: (pr.company_id is None, pr.company_id or 0),
    )
    for price_row in company_prices:
        if len(company_prices) > 1:
            note = ("Umumiy (kompaniyasiz) narx" if price_row.company_id is None
                    else f"Kompaniya #{price_row.company_id} narxi")
        elif price_row.company_id is None:
            note = "Umumiy (kompaniyasiz) narx"
        else:
            note = "Filial narxi bo'lmasa ishlatiladi"
        rows.append({
            "branch_id": None,
            "name": "Kompaniya narxi",
            "external_id": "",
            "price": price_row.price,
            "price_text": _money(price_row.price),
            "slot": slot_by_price.get(price_row.id),
            **_price_cur_bits(price_row),
            "is_company": True,
            "missing": False,
            "note": note,
        })

    by_branch = {pr.branch_id: pr for pr in prices if pr.branch_id is not None}
    product_company_id = getattr(product, "company_id", None)
    view_branches = (
        [b for b in branches if b.company_id in (None, product_company_id)]
        if product_company_id is not None else branches
    )
    for branch in view_branches:
        seen_branches.add(branch.id)
        price_row = by_branch.get(branch.id)
        rows.append({
            "branch_id": branch.id,
            "name": branch.name,
            "external_id": branch.external_id or "",
            "price": price_row.price if price_row is not None else None,
            "price_text": _money(price_row.price) if price_row is not None else "",
            "slot": slot_by_price.get(price_row.id) if price_row is not None else None,
            **_price_cur_bits(price_row),
            "is_company": False,
            "missing": price_row is None,
            "note": f"1C: {branch.external_id}" if branch.external_id else "Filial",
        })

    # Narx qatori bor, lekin filial faol ro'yxatda yo'q (arxivlangan yoki
    # boshqa kompaniya) — ma'lumotni yashirmaymiz, oxirida ko'rsatamiz.
    extra = sorted(
        (pr for pr in prices if pr.branch_id is not None and pr.branch_id not in seen_branches),
        key=lambda pr: pr.branch_id,
    )
    for price_row in extra:
        rows.append({
            "branch_id": price_row.branch_id,
            "name": branch_names.get(price_row.branch_id) or f"#{price_row.branch_id}",
            "external_id": "",
            "price": price_row.price,
            "price_text": _money(price_row.price),
            "slot": slot_by_price.get(price_row.id),
            **_price_cur_bits(price_row),
            "is_company": False,
            "missing": False,
            "note": "Filial ro'yxatida topilmadi",
        })

    priced = [row for row in rows if row["price"] is not None]
    branch_rows = [row for row in rows if not row["is_company"]]
    priced_branches = [row for row in branch_rows if row["price"] is not None]
    min_price = min((row["price"] for row in priced), default=None)
    max_price = max((row["price"] for row in priced), default=None)
    differ = min_price is not None and max_price is not None and min_price != max_price
    for row in rows:
        value = row["price"]
        row["is_low"] = bool(differ and value == min_price)
        row["is_high"] = bool(differ and value == max_price)
        if value is not None and max_price:
            row["bar"] = max(0.0, min(100.0, round(float(value) / float(max_price) * 100, 1)))
        else:
            row["bar"] = 0.0

    def labels_for(value):
        names = []
        for row in priced:
            if row["price"] == value and row["name"] not in names:
                names.append(row["name"])
        return ", ".join(names)

    return {
        "rows": rows,
        "has_prices": bool(priced),
        "has_branch_prices": bool(priced_branches),
        "price_min": min_price,
        "price_max": max_price,
        "price_min_text": _money(min_price) if min_price is not None else "",
        "price_max_text": _money(max_price) if max_price is not None else "",
        "min_label": labels_for(min_price),
        "max_label": labels_for(max_price),
        "priced_branch_count": len(priced_branches),
        "branch_count": len(branch_rows),
        "price_count": len(priced),
    }
async def _warehouses_for_admin(session: AsyncSession, user: User) -> list[Warehouse]:
    """Biriktirish ro'yxati: faol omborlar (filiali bilan) — admin ko'radigan doirada."""
    query = select(Warehouse).where(Warehouse.deleted_at.is_(None)).order_by(Warehouse.branch_id, Warehouse.name)
    if _cid(user) is not None:
        query = query.where((Warehouse.company_id == _cid(user)) | Warehouse.company_id.is_(None))
    return (await session.execute(query)).scalars().all()
async def _user_warehouse_links(session: AsyncSession, user_ids) -> dict[int, list[UserWarehouse]]:
    """user_id → biriktirilgan omborlar (asosiysi birinchi)."""
    ids = [int(i) for i in user_ids]
    out: dict[int, list[UserWarehouse]] = {}
    if not ids:
        return out
    rows = (await session.execute(
        select(UserWarehouse).where(UserWarehouse.user_id.in_(ids))
        .order_by(UserWarehouse.is_default.desc(), UserWarehouse.id)
    )).scalars().all()
    for uw in rows:
        out.setdefault(uw.user_id, []).append(uw)
    return out
def _uw_view(links: dict[int, list[UserWarehouse]], warehouses) -> tuple[dict, dict, dict]:
    """Shablon uchun: user_id → "5,7", user_id → asosiy id, user_id → "A, B (asosiy: A)"."""
    names = {w.id: w.name for w in warehouses}
    ids_map, default_map, text_map = {}, {}, {}
    for uid, rows in links.items():
        ids_map[uid] = ",".join(str(r.warehouse_id) for r in rows)
        default = next((r.warehouse_id for r in rows if r.is_default), None)
        default_map[uid] = str(default or "")
        parts = [names.get(r.warehouse_id, f"#{r.warehouse_id}") + (" ★" if r.is_default else "") for r in rows]
        text_map[uid] = ", ".join(parts)
    return ids_map, default_map, text_map
async def _save_user_warehouses(session: AsyncSession, target: User, raw_ids, default_raw: str) -> str | None:
    """Foydalanuvchiga omborlarni biriktirish (to'liq ro'yxat almashadi).
    Faqat o'z filialidagi faol omborlar; xato bo'lsa matn qaytadi, hech narsa yozilmaydi.
    «Asosiy» ko'rsatilmasa — birinchisi. Chaqiruvchi commit qiladi."""
    ids: list[int] = []
    for x in raw_ids or []:
        if str(x).strip().isdigit() and int(x) not in ids:
            ids.append(int(x))
    existing = {uw.warehouse_id: uw for uw in (await session.execute(
        select(UserWarehouse).where(UserWarehouse.user_id == target.id))).scalars().all()}
    if not ids:
        for uw in existing.values():
            await session.delete(uw)
        return None
    if target.branch_id is None:
        return "Ombor biriktirish uchun avval foydalanuvchiga filial tanlang"
    rows = {r[0]: (r[1], r[2]) for r in (await session.execute(
        select(Warehouse.id, Warehouse.name, Warehouse.branch_id)
        .where(Warehouse.id.in_(ids), Warehouse.deleted_at.is_(None)))).all()}
    missing = [str(i) for i in ids if i not in rows]
    if missing:
        return "Ombor topilmadi yoki arxivlangan: " + ", ".join(missing)
    foreign = [rows[i][0] for i in ids if rows[i][1] != target.branch_id]
    if foreign:
        return "Ombor foydalanuvchi filialiga tegishli emas: " + ", ".join(foreign)
    default_id = int(default_raw) if str(default_raw or "").strip().isdigit() and int(default_raw) in ids else ids[0]
    for wid, uw in existing.items():
        if wid not in ids:
            await session.delete(uw)
    for wid in ids:
        uw = existing.get(wid)
        if uw is None:
            uw = UserWarehouse(user_id=target.id, warehouse_id=wid)
            session.add(uw)
        uw.is_default = wid == default_id
    return None
TILL_ROLES = frozenset({"CASHIER", "SALESMAN"})
TILL_PATH = "/retail-admin/kassa"
def landing_for(user, tenant_id: int | None) -> str | None:
    """Login'dan keyingi maxsus sahifa — kassir/sotuvchi o'z kassasiga tushadi (egasining talabi 2026-12-08:
    kassir boshqa admin sahifalariga o'ta olmaydi). Magazin — `/retail-admin/kassa`, fitnes — `/fitness/pos`,
    oshxona — `/kitchen`. Boshqa rollar va kompaniya aniqlanmagan holat — `None` (avvalgidek panel)."""
    if tenant_id is None:
        return None
    role = str(getattr(getattr(user, "user_type", None), "value", "") or "")
    # Tashqi savdo: adminlar hozirgi panelda qoladi, qolgan xodimlar alohida `/trade` paneliga.
    # Nasiya savdo: kassir/sotuvchi o'z kassasida qoladi, qolgan xodimlar `/trade` panelida ishlaydi.
    btype = tenant_business(tenant_id)
    if role not in ("SUPERADMIN", "ADMIN"):
        if btype == "DISTRIBUTION":
            return "/trade"
        if btype == "NASIYASAVDA" and role not in TILL_ROLES:
            return "/trade"
    return till_home_for(user, tenant_id)
def login_response(request: Request, found) -> RedirectResponse:
    """Muvaffaqiyatli kirish (parol yoki passkey) — sessiya cookie'si va qayerga yo'naltirish. Kirishning BITTA
    yo'li: yangi kirish usuli qo'shilsa ham shu funksiyadan o'tsin (kassir — veb-kassaga, SUPERADMIN — tanlangan
    kompaniyaga yoki «Kompaniyalar»ga)."""
    user = found.user
    # `iat` — sessiya qachon ochilgani: yaqinda kirgan foydalanuvchi parolni qayta kiritmasdan passkey qo'sha oladi
    # (`apps/passkey/service.session_is_fresh`); boshqa hech narsa unga qaramaydi
    claims = {"sub": str(user.id), "username": user.username, "user_type": user.user_type.value,
              "iat": int(time_module.time())}
    # SUPERADMIN kompaniyani `retail_admin_tenant` cookie'si (yuqoridagi menyu) bilan tanlaydi — JWT'da `tid`
    # BO'LMASIN, aks holda cookie e'tiborsiz qolib almashish ishlamaydi. `sa` claim esa `get_current_user`
    # uchun FAQAT markaziy `control_users` hisobiga qo'yiladi (u yerda `get_control_user_by_id` bo'yicha
    # qidiriladi). Tenant bazasidagi SUPERADMIN `tid` siz, lekin `sa` siz token oladi — panel uni `tid` siz
    # ko'rib joriy kompaniyada ishlatadi (mavjud xatti-harakat).
    is_platform_admin = bool(found.superadmin) or user.user_type == UserType.SUPERADMIN
    if is_platform_admin:
        claims["sa"] = True
    else:
        claims["tid"] = found.tenant_id
    token = create_access_token(claims)
    # SUPERADMIN: hali kompaniya tanlamagan bo'lsa — «Kompaniyalar» ro'yxatiga (kartadagi «Kirish» yoki yuqoridagi
    # tanlov bilan kiradi); cookie'da avvalgi tanlov bo'lsa — to'g'ri unga
    target = "/retail-admin/"
    if user.user_type == UserType.SUPERADMIN and not request.cookies.get(ADMIN_TENANT_COOKIE):
        target = "/retail-admin/companies"
    elif not is_platform_admin:
        target = landing_for(user, found.tenant_id) or target
    response = RedirectResponse(url=target, status_code=303)
    response.set_cookie(COOKIE_NAME, token, httponly=True, samesite="lax", max_age=60 * 60 * 12)
    return response
def _billing_snapshot(billing: TenantBilling | None) -> dict | None:
    if billing is None:
        return None
    return {
        "monthly_price": str(billing.monthly_price) if billing.monthly_price is not None else None,
        "next_due_date": billing.next_due_date.isoformat() if billing.next_due_date else None,
        "grace_days": int(billing.grace_days or 3),
        "last_paid_at": billing.last_paid_at.isoformat() if billing.last_paid_at else None,
    }
async def _load_billing_map(tenant_ids: list[int] | None = None) -> dict[int, TenantBilling]:
    async with tenancy.control_session() as cs:
        q = select(TenantBilling)
        if tenant_ids:
            q = q.where(TenantBilling.tenant_id.in_(tenant_ids))
        rows = (await cs.execute(q)).scalars().all()
    return {row.tenant_id: row for row in rows}
async def _save_company_billing(company_id: int, price_raw: str, due_raw: str,
                                actor: str) -> bool:
    """Narx/due date ni saqlaydi. Bo‘sh narx — billing o‘chiriladi.
    Qaytaradi: billing yoqilganmi."""
    price = parse_money(price_raw)
    due = _parse_date(due_raw)
    async with tenancy.control_session() as cs:
        billing = (await cs.execute(
            select(TenantBilling).where(TenantBilling.tenant_id == company_id)
        )).scalar_one_or_none()
        before = _billing_snapshot(billing)
        if price is not None:
            if billing is None:
                billing = TenantBilling(tenant_id=company_id)
                cs.add(billing)
            billing.monthly_price = price
            billing.grace_days = 3
            billing.next_due_date = due or billing.next_due_date or add_months(date.today(), 1)
            action = "billing_updated"
        elif billing is not None:
            billing.monthly_price = None
            billing.next_due_date = None
            action = "billing_disabled"
        else:
            return False
        after = _billing_snapshot(billing)
        if before != after:
            cs.add(TenantBillingAudit(
                tenant_id=company_id, action=action, actor=actor,
                details={"before": before, "after": after},
            ))
        await cs.commit()
    return price is not None
async def _unblock_billing_block(company_id: int, actor: str) -> bool:
    """Faqat billing sababli blokni ochadi; qo‘lda blokga tegmaydi."""
    async with tenancy.tenant_session(company_id) as ts:
        company = (await ts.execute(
            select(Company).where(Company.id == company_id)
        )).scalar_one_or_none()
        if company is None or not company.is_blocked or company.block_source != "billing":
            return False
        company.is_blocked = False
        company.block_source = None
        company.blocked_at = None
        company.blocked_by = None
        await ts.commit()
        await invalidate_tenant_sessions(ts, company_id)
    async with tenancy.control_session() as cs:
        cs.add(TenantBillingAudit(
            tenant_id=company_id, action="billing_unblocked", actor=actor,
            details={"reason": "billing disabled or payment recorded"},
        ))
        await cs.commit()
    return True
def _currency_state(company: Company) -> dict:
    """Kompaniya qatori uchun «Valyutada savdo» holati: tirik filiallar soni, yoqilganlari va dialog tugmasi.
    `checked` — kompaniya tanlovi YOKI hamma filial qo'lda yoqilgan (dialog shu holatdan farq qilsagina qo'llaydi)."""
    live = [b for b in (company.branches or []) if b.deleted_at is None]
    on = sum(1 for b in live if b.currency_sale_enabled)
    return {"total": len(live), "on": on,
            "checked": bool(company.currency_sale_enabled) or bool(live and on == len(live))}
async def _company_currency_on(ts: AsyncSession, company: Company) -> bool:
    """Tahrirlash dialogi ochilganda tugma qanday turgani (`_currency_state` dagi `checked` ning o'zi)."""
    flags = (await ts.execute(select(Branch.currency_sale_enabled).where(
        Branch.company_id == company.id, Branch.deleted_at.is_(None)))).scalars().all()
    return bool(company.currency_sale_enabled) or bool(flags and all(flags))
def _onec_choice(value: str, present: str, *, default: bool) -> bool:
    """Formadagi 1C tugmasi: tugma formada bo'lsa (`onec_present`) — belgilangani; bo'lmasa — `default` (o'zgarmaydi)."""
    value = value if isinstance(value, str) else ""          # funksiya to'g'ridan-to'g'ri chaqirilsa — Form() obyekti
    present = present if isinstance(present, str) else ""
    if present.strip():
        return (value or "").strip().lower() in ("on", "1", "true", "yes")
    if (value or "").strip():
        return value.strip().lower() in ("on", "1", "true", "yes")
    return default
ONEC_MODES = ("onec", "hybrid", "local")   # 1C boshqaradi / gibrid / dastur boshqaradi
def _onec_mode(mode: str, value: str, present: str, *, default: bool, hybrid: bool = False) -> tuple[bool, bool]:
    """Formadagi 1C rejimi → (`onec_enabled`, `onec_hybrid`).

    Rejim kelmasa (eski forma, MX Agent) — avvalgi tugma qoidasi (`_onec_choice`), gibrid belgisi O'ZGARMAYDI;
    1C o'chsa gibrid ham o'chadi (ayirboshlashsiz gibrid bo'lmaydi).
    """
    mode = mode.strip().lower() if isinstance(mode, str) else ""
    if mode in ONEC_MODES:
        return mode != "local", mode == "hybrid"
    enabled = _onec_choice(value, present, default=default)
    return enabled, bool(hybrid) and enabled
async def _mirror_onec_enabled(company_id: int, enabled: bool) -> None:
    """1C bayrog'ini markaziy `tenants` ga ko'chiradi — worker keshdan o'qiydi."""
    async with tenancy.control_session() as cs:
        row = (await cs.execute(select(tenancy.Tenant).where(tenancy.Tenant.id == company_id))).scalar_one_or_none()
        if row is not None and bool(getattr(row, "onec_enabled", True)) != bool(enabled):
            row.onec_enabled = bool(enabled)
            await cs.commit()
            await tenancy.refresh_tenants(force=True)
async def _mirror_business_type(company_id: int, business_type: str) -> None:
    """Faoliyat turini markaziy `tenants` ga ko'chiradi (admin panel/mobil shundan o'qiydi)."""
    async with tenancy.control_session() as cs:
        row = (await cs.execute(select(tenancy.Tenant).where(tenancy.Tenant.id == company_id))).scalar_one_or_none()
        if row is not None and getattr(row, "business_type", None) != business_type:
            row.business_type = business_type
            await cs.commit()
            await tenancy.refresh_tenants(force=True)
async def _superadmin_conflict(cs: AsyncSession, username: str, email: str | None,
                                exclude_id: int | None = None) -> str | None:
    """Control superadmin uchun login/email bandligi: markaziy control_users va
    tenantlarning global login indeksi ikkalasi ham tekshiriladi."""
    values = [v.casefold() for v in (username, email) if v]
    if not values:
        return None
    q = select(tenancy.ControlUser.id).where(or_(
        func.lower(tenancy.ControlUser.username).in_(values),
        func.lower(tenancy.ControlUser.email).in_(values),
    ))
    if exclude_id is not None:
        q = q.where(tenancy.ControlUser.id != exclude_id)
    if (await cs.execute(q.limit(1))).first():
        return "Bu username yoki email markaziy superadminlarda band"
    other = await tenancy.login_conflict(username, email)
    if other:
        return f"Bu {other[0]} boshqa kompaniya foydalanuvchisida band"
    return None
def _central_sa(user) -> bool:
    return is_superadmin(user) and user.company_id is None
async def _owner_only(user):
    """Faqat egasi bajaradigan amal — aks holda xabar bilan qaytish. Egasi bazadan (keshlangan foydalanuvchi
    obyektidan emas) — egalik hozirgina topshirilgan bo'lsa ham to'g'ri."""
    if not _central_sa(user):
        return _redirect("/", err="Bu amal faqat markaziy SUPERADMIN uchun")
    if await tenancy.owner_superadmin_id() != user.id:
        return _redirect("/superadmins", err="Superadminlarni faqat asosiy superadmin boshqaradi")
    return None
def _sa_summary(cu) -> dict:
    """Kartadagi ruxsatlar qisqacha: qaysi AI imkoniyatlari o'chiq, nechta bo'lim cheklangan."""
    from apps.superadmin import policy

    perms = cu.permissions if isinstance(cu.permissions, dict) else {}
    off = [name for key, name, _d in policy.KEYS if perms.get(key) is False]
    sections = perms.get("sections") if isinstance(perms.get("sections"), dict) else {}
    return {"off": off, "ai_on": perms.get("ai") is not False,
            "write_on": perms.get("ai") is not False and perms.get("ai_write") is not False,
            "sections_off": sum(1 for v in sections.values() if v == "off"),
            "sections_ro": sum(1 for v in sections.values() if v == "ro"),
            "restricted": bool(off or sections)}
async def _staff_faces(session: AsyncSession, user_ids: list[int]) -> dict:
    """Fitnes zalda: xodimlarning yuz terminali belgisi («Xodimlar» ro'yxati uchun). Boshqa turlarda — bo'sh.
    O'z savepoint'ida: jadval hali yo'q bo'lsa ham sahifa ochiladi."""
    tid = tenancy.current_tenant_id()
    tenant = tenancy.cached_tenants().get(tid) if tid else None
    if not user_ids or str(getattr(tenant, "business_type", "") or "").upper() != "FITNESS":
        return {}
    try:
        from apps.retail_admin.fitness_staff_pages import faces_for

        async with session.begin_nested():
            return await faces_for(session, user_ids)
    except Exception:  # noqa: BLE001 — belgi bo'lmasa ham ro'yxat chiqsin
        return {}
_TRANSLIT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo", "ж": "j", "з": "z", "и": "i", "й": "y",
    "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f",
    "х": "x", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sh", "ъ": "", "ы": "i", "ь": "", "э": "e", "ю": "yu", "я": "ya",
    "ў": "o", "қ": "q", "ғ": "g", "ҳ": "h",
}
def _login_slug(value: str) -> str:
    """Ism/familiyadan login bo'lagi: lotin, kichik harf, faqat [a-z0-9].
    Kirill (rus/o'zbek) harflari lotinga o'giriladi, o‘/g‘ dagi belgilar tushadi."""
    s = (value or "").strip().lower()
    s = re.sub(r"[‘’ʻʼ'`´]", "", s)
    s = "".join(_TRANSLIT.get(ch, ch) for ch in s)
    s = re.sub(r"[^a-z0-9]+", "", s)
    return s
def _username_candidates(first: str, last: str) -> list[str]:
    """Ism + familiya → login variantlari (bo'sh bo'lganlari tashlanadi, takror yo'q)."""
    f, l = _login_slug(first), _login_slug(last)
    if f and l:
        raw = [f"{f}.{l}", f"{f}{l}", f"{f[0]}.{l}", f"{f}_{l}", f"{l}.{f}", f"{f}.{l[0]}"]
    else:
        raw = [f or l]
    out: list[str] = []
    for c in raw:
        if c and c not in out:
            out.append(c)
    return out
async def _username_taken(session: AsyncSession, name: str) -> str | None:
    """Login band bo'lsa — qayerda (matn), bo'sh bo'lsa None. Avval shu kompaniya
    bazasi, keyin markaziy indeks (boshqa kompaniyalar; yaratilish yarmida qolgan
    band loginlar ham). Markaziy indeks o'qilmasa — faqat shu kompaniya bo'yicha."""
    if (await session.execute(select(User.id).where(func.lower(User.username) == name.lower()))).first():
        return "shu kompaniyada band"
    try:
        conflict = await tenancy.login_conflict(name, None)
    except Exception:  # noqa: BLE001 — markaziy baza javob bermasa, taklif baribir chiqsin
        conflict = None
    if conflict:
        t = tenancy.cached_tenants().get(conflict[1])
        return f"«{t.name if t else '#%s' % conflict[1]}» kompaniyasida band"
    return None
async def _username_suggestions(session: AsyncSession, first: str, last: str, limit: int = 3) -> list[str]:
    """Bo'sh loginlar: asosiy shakl (ism.familiya), band bo'lsa raqamli (ism.familiya2…),
    keyin boshqa shakllar — hammasi shu kompaniya va butun tizim bo'yicha tekshirilgan."""
    bases = _username_candidates(first, last)
    if not bases:
        return []
    free: list[str] = []
    primary = bases[0]
    if await _username_taken(session, primary) is None:
        free.append(primary)
    else:
        for n in range(2, 100):
            cand = f"{primary}{n}"
            if await _username_taken(session, cand) is None:
                free.append(cand)
                break
    for base in bases[1:]:
        if len(free) >= limit:
            break
        if base not in free and await _username_taken(session, base) is None:
            free.append(base)
    return free[:limit]
async def _login_available(session: AsyncSession, username: str, email: str, tenant_id: int | None) -> str | None:
    """Yangi foydalanuvchi uchun login/email: avval shu kompaniya bazasida, keyin butun tizim bo'yicha
    (markaziy indeks) tekshiriladi va band qilinadi. Band bo'lsa — foydalanuvchiga ko'rsatiladigan xabar."""
    u, e = username.strip(), email.strip()
    cond = func.lower(User.username) == u.lower()
    if e:
        cond = cond | (func.lower(User.email) == e.lower())
    if (await session.execute(select(User.id).where(cond))).first():
        return f"Login yoki email «{u}» shu kompaniyada allaqachon bor — yaratib bo'lmaydi"
    if tenant_id is not None:
        try:
            await tenancy.claim_login(u, e, tenant_id)
        except tenancy.LoginTaken as ex:
            return ex.message
    return None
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
def _stream_done(event: dict, imp) -> dict:
    """`done` hodisasini yuborishga tayyorlaydi: sanoqlar, jadval (varaq bo'yicha) va xato hisoboti (base64)."""
    result = event.get("result")
    if result is None:
        return event
    event["result"] = {
        "created": result.created, "updated": result.updated, "skipped": result.skipped,
        "failed": result.failed, "warnings": result.warnings,
        "sheets": result.sheets,
        "errors": [{"sheet": r.sheet, "line": r.line, "name": r.name, "error": r.error}
                   for r in result.errors[:200]],
    }
    if not event.get("report_b64") and (result.failed or result.warnings):
        import base64 as _b64
        event["report_b64"] = _b64.b64encode(imp.report_bytes(result)).decode("ascii")
    return event
def _import_summary(result, imp) -> str:
    """Yakuniy xabar — odam tilida: nima yozildi, nima tashlab ketildi."""
    parts = []
    if result.created:
        parts.append(f"{result.created} qo'shildi")
    if result.updated:
        parts.append(f"{result.updated} yangilandi")
    if result.skipped:
        parts.append(f"{result.skipped} o'tkazildi")
    body = ", ".join(parts) or "hech narsa o'zgarmadi"
    if result.failed:
        body += f" · {result.failed} qator xato (hisobotni yuklab oling)"
    if result.warnings:
        body += " · " + "; ".join(result.warnings)[:200]
    return "Import tugadi: " + body
async def _products_export_data(session: AsyncSession, user: User, products, filters: dict[str, str]) -> product_export.ExportData:
    """Excel eksporti uchun hamma narsani to'rt-besh so'rov bilan yig'adi: kategoriya / brend nomlari,
    narxlar (tovar bilan yuklangan), har ombordagi qoldiq, tarozi PLU, filial va ombor ro'yxati."""
    ids = [p.id for p in products]
    cat_ids = {p.category_id for p in products if p.category_id}
    brand_ids = {p.brand_id for p in products if p.brand_id}
    cats = dict((await session.execute(
        select(Category.id, func.concat(Category.name, "\x1f", func.coalesce(Category.code, "")))
        .where(Category.id.in_(cat_ids)))).all()) if cat_ids else {}
    brands = dict((await session.execute(select(Brand.id, Brand.name).where(Brand.id.in_(brand_ids)))).all()) if brand_ids else {}
    branch_names = await _branch_names_for_prices(session, products)
    warehouses = await _warehouses_for_admin(session, user)
    wh_ids = [w.id for w in warehouses]
    stocks: dict[int, dict[int, Decimal]] = {}
    plus: dict[int, int] = {}
    expiries: dict[int, date] = {}
    if ids:
        for i in range(0, len(ids), 5000):
            chunk = ids[i:i + 5000]
            if wh_ids:
                for pid, wid, qty in (await session.execute(
                    select(Stock.product_id, Stock.warehouse_id, Stock.quantity)
                    .where(Stock.product_id.in_(chunk), Stock.warehouse_id.in_(wh_ids)))).all():
                    stocks.setdefault(pid, {})[wid] = Decimal(qty)
            plu_q = select(ScaleSlot.product_id, ScaleSlot.scale_plu).where(
                ScaleSlot.product_id.in_(chunk), ScaleSlot.deleted_at.is_(None))
            if _cid(user) is not None:
                plu_q = plu_q.where(ScaleSlot.company_id == _cid(user))
            plus.update(dict((await session.execute(plu_q)).all()))
            # eng yaqin yaroqlilik tugash sanasi (ro'yxatdagi «Yaroqlilik» ustuni bilan bir xil qoida)
            expiries.update(dict((await session.execute(
                select(ProductExpiry.product_id, func.min(ProductExpiry.end_date))
                .where(ProductExpiry.product_id.in_(chunk), ProductExpiry.end_date.isnot(None))
                .group_by(ProductExpiry.product_id))).all()))
    rows = []
    for p in products:
        cat = (cats.get(p.category_id) or "\x1f").split("\x1f", 1)
        rows.append(product_export.ExportProduct(
            id=p.id, name=p.name, external_id=p.external_id or "", sku=p.sku or "",
            category=cat[0], category_code=cat[1] if len(cat) > 1 else "", brand=brands.get(p.brand_id, "") or "",
            unit=p.unit or "", vat_rate=p.vat_rate, cost_price=p.cost_price,
            company_price=next((pr.price for pr in p.prices if pr.branch_id is None), None),
            branch_prices={pr.branch_id: pr.price for pr in p.prices if pr.branch_id is not None},
            barcodes=[b.barcode for b in sorted(p.barcodes, key=lambda b: b.id)],
            gtin=p.gtin or "", mxik_code=(p.mxik_code or "").strip(), package_code=p.package_code or "",
            is_marked=bool(p.is_marked), is_weighted=bool(p.is_weighted), is_active=bool(p.is_active),
            allow_negative=bool(p.allow_negative),
            scale_plu=plus.get(p.id), stocks=stocks.get(p.id, {}), expiry_end=expiries.get(p.id),
            created_at=p.created_at, updated_at=p.updated_at,
        ))
    company = ""
    if _cid(user) is not None:
        company = (await session.execute(select(Company.name).where(Company.id == _cid(user)))).scalar() or ""
    return product_export.ExportData(
        products=rows,
        branches=sorted(branch_names.items(), key=lambda kv: kv[1]),
        warehouses=[(w.id, w.name, w.external_id or "") for w in warehouses],
        company=company, exported_at=datetime.now(),
        filters="; ".join(f"{k}: {v}" for k, v in filters.items() if v),
    )
async def _stock_suppliers(session: AsyncSession, user: User, limit: int = 300) -> list:
    """«Kirim» dialogidagi ta'minotchilar: `is_supplier` mijozlar, o'chirilmagan, nom bo'yicha.

    Ta'minotchi alohida jadval EMAS — oddiy mijoz (`customers.is_supplier`); qabulda ombor kirimi bilan
    birga unga qarz yoziladi (`supplier_ledger.receive_from_supplier`). Ro'yxat 300 ta bilan chegaralanadi —
    dialog uchun yetadi; ko'pi bo'lsa «Yangi ta'minotchi» orqali yaratiladi, qidiruv qo'shiladi.
    """
    q = select(Customer).where(Customer.deleted_at.is_(None), Customer.is_supplier.is_(True))
    if not is_superadmin(user):
        q = q.where(Customer.company_id == user.company_id)
    q = q.order_by(Customer.name).limit(limit)
    return (await session.execute(q)).scalars().all()
async def _manual_stock_allowed(session: AsyncSession, user: User) -> bool:
    """Qo'lda qoldiq kiritish («Kirim») — FAQAT 1C o'chiq kompaniyada.

    1C yoqiq bo'lsa qoldiq 1C dan keladi (`upsert_stocks` butun raqam bilan) — admin qo'lda kirim qilsa
    ikki marta hisoblanardi. GIBRID rejimda ham YO'Q (1C yoqiq): partiya hisobi u yerda ishlaydi
    (`lots.enabled()`), lekin kirim 1C dan keladi — dastur kirimi 1C ga yuborilmaydi.
    """
    from apps.sync import gate

    return not await gate.is_enabled(session, _cid(user))
async def _scoped_product(session: AsyncSession, user: User, product_id: int) -> Product | None:
    product = (await session.execute(
        select(Product)
        .options(selectinload(Product.barcodes), selectinload(Product.prices))
        .where(Product.id == product_id)
    )).scalar_one_or_none()
    if product and not _company_ok(user, product.company_id):
        return None
    return product
def _log_product_action(session: AsyncSession, user: User, product: Product, text: str) -> None:
    """Tovar bo'yicha admin amalini jurnalga yozadi — sahifadagi «Tovar yo'li» xronologiyasida
    «kim, qachon, nima qildi» ko'rinadi (PRODUCT_ADMIN yozuvi). Commit — chaqiruvchi tomonda,
    amal bilan bitta tranzaksiyada."""
    who = user.username or getattr(user, "email", None) or f"#{user.id}"
    session.add(SyncLog(
        entity_type="PRODUCT_ADMIN",
        entity_id=str(product.id),
        direction=SyncDirection.FROM_1C,
        status="DONE",
        message=f"{who} — {text}"[:500],
        company_id=user.company_id,
    ))
async def _price_currency_codes(session: AsyncSession, user: User) -> list[str]:
    """Narx formasidagi valyuta tanlovi — kursi yuklangan valyutalar (bo'lmasa forma avvalgidek faqat so'mda).
    Xato (jadval hali yo'q) sahifani buzmaydi."""
    try:
        from apps.currency import prices as price_currency
        async with session.begin_nested():
            return await price_currency.known_codes(session, _cid(user))
    except Exception:  # noqa: BLE001
        return []
def _product_image_target(product_id: int, back: str, next_qs: str) -> str:
    """Rasm yuklangach qayerga qaytish: tovar kartasi (standart) yoki ro'yxat (`back=list`) —
    o'sha filtr/sahifa bilan (`next` — ro'yxatning query string'i, faqat shu sayt ichida)."""
    if back == "list":
        qs = (next_qs or "").strip().lstrip("?").split("#", 1)[0]
        return "/products" + (f"?{qs}" if qs else "")
    return f"/products/{product_id}"
async def _remote_image(url: str, sig: str = "") -> tuple[bytes, str]:
    """Rasmni internetdan yuklab olish — yagona xavfsiz yo'l (SSRF himoyasi): Open Food Facts hostlari bevosita,
    qolganlari FAQAT server imzosi (`sig`) bilan. Qaytadi: (baytlar, manba nomi). Xato — ValueError."""
    from urllib.parse import urlparse

    from apps.product import image_lookup, image_search

    clean = (url or "").strip()
    if not clean.startswith("https://"):
        raise ValueError("Rasm manzili https bo‘lishi kerak")
    if image_lookup.allowed_image_url(clean) or not image_search.verify(clean, sig):
        return await image_lookup.download(clean), "Open Food Facts (CC BY-SA)"
    return await image_search.download_public(clean), f"{urlparse(clean).hostname} (internet)"
def _image_mime(data: bytes) -> str:
    """Baytlardan rasm turi (preview javobi uchun; ishonchsiz manbadan keladi — faqat ma'lum turlar)."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data[:3] == b"GIF":
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return "image/jpeg"
def _back_to_products(next_url: str) -> str:
    """Dialogdan qaytish manzili: faqat shu paneldagi tovarlar ro'yxati (filtrlar, sahifa saqlanadi), eski
    msg/err olib tashlanadi; boshqa manzil — oddiy ro'yxat."""
    raw = (next_url or "").strip()
    if not raw.startswith("/retail-admin/products") or raw.startswith("//"):
        return "/products"
    path, _, query = raw[len("/retail-admin"):].partition("?")
    if path != "/products":
        return "/products"
    keep = [kv for kv in query.split("&") if kv and kv.split("=", 1)[0] not in ("msg", "err")]
    return path + ("?" + "&".join(keep) if keep else "")
async def _form_upload(request: Request, name: str = "file"):
    """Formadagi ixtiyoriy fayl. `File(...)` parametr EMAS: unda MX Agent amallar katalogi (`actions.catalog`)
    yo'lni «fayl yuklaydigan» deb tashlab ketadi va kategoriya / brend qo'sha olmay qoladi."""
    value = (await request.form()).get(name)
    return value if hasattr(value, "read") else None
async def _warehouse_summary(session: AsyncSession, warehouse: Warehouse) -> dict:
    """Omborning umumiy hisobi — filtrlarga bog'liq emas, butun ombor bo'yicha.

    Tovarlar (qoldiq yozuvi bor nomenklatura: bor / tugagan / minus), umumiy
    hajm (kg, dona — farqsiz, hammasi qo'shiladi; tarozi/dona kesimi alohida),
    qoldiq qiymati (musbat qoldiq × narx; narx filial > kompaniya > umumiy),
    o'lchov birligi va kategoriya kesimi, harakatlar (jami, oxirgisi, bugungi
    kirim/chiqim/sotuv). Hammasi bir nechta agregat so'rov — sahifa og'irlashmaydi.
    """
    wid = warehouse.id
    pos_qty = case((Stock.quantity > 0, Stock.quantity), else_=0)
    totals = (await session.execute(
        select(
            func.count(Stock.id),
            func.count(case((Stock.quantity > 0, 1))),
            func.count(case((Stock.quantity == 0, 1))),
            func.count(case((Stock.quantity < 0, 1))),
            func.coalesce(func.sum(Stock.quantity), 0),
            func.coalesce(func.sum(pos_qty), 0),
            func.coalesce(func.sum(case((Stock.quantity < 0, Stock.quantity), else_=0)), 0),
            func.coalesce(func.sum(case((Product.is_weighted, Stock.quantity), else_=0)), 0),
            func.coalesce(func.sum(case((~Product.is_weighted, Stock.quantity), else_=0)), 0),
            func.count(case((Product.is_weighted, 1))),
        ).select_from(Stock).join(Product, Product.id == Stock.product_id)
        .where(Stock.warehouse_id == wid)
    )).one()
    (products, in_stock, out_of_stock, negative, qty_all, qty_pos, qty_neg,
     qty_weighted, qty_piece, weighted_products) = totals

    # Narx darajasi: filial > kompaniya > umumiy — har tovar uchun bittasi.
    price_scope = [Price.branch_id.is_(None)]
    if warehouse.branch_id is not None:
        price_scope.append(Price.branch_id == warehouse.branch_id)
    price_q = select(Price.product_id, Price.price, func.row_number().over(
        partition_by=Price.product_id,
        order_by=case((Price.branch_id.isnot(None), 0), (Price.company_id.isnot(None), 1), else_=2),
    ).label("rn")).where(or_(*price_scope))
    if warehouse.company_id is not None:
        price_q = price_q.where(or_(Price.company_id == warehouse.company_id, Price.company_id.is_(None)))
    price_sq = price_q.subquery()
    value_row = (await session.execute(
        select(
            func.coalesce(func.sum(pos_qty * price_sq.c.price), 0),
            func.count(case((and_(Stock.quantity > 0, price_sq.c.price.is_(None)), 1))),
        ).select_from(Stock)
        .outerjoin(price_sq, and_(price_sq.c.product_id == Stock.product_id, price_sq.c.rn == 1))
        .where(Stock.warehouse_id == wid)
    )).one()
    stock_value, unpriced = value_row

    units = (await session.execute(
        select(Product.unit, func.count(Stock.id), func.coalesce(func.sum(Stock.quantity), 0))
        .select_from(Stock).join(Product, Product.id == Stock.product_id)
        .where(Stock.warehouse_id == wid)
        .group_by(Product.unit).order_by(func.sum(Stock.quantity).desc())
    )).all()

    categories = (await session.execute(
        select(func.coalesce(Category.name, "— kategoriyasiz —"), func.count(Stock.id),
               func.coalesce(func.sum(Stock.quantity), 0),
               func.count(case((Stock.quantity > 0, 1))))
        .select_from(Stock).join(Product, Product.id == Stock.product_id)
        .outerjoin(Category, Category.id == Product.category_id)
        .where(Stock.warehouse_id == wid)
        .group_by(Category.name).order_by(func.count(Stock.id).desc(), Category.name)
        .limit(12)
    )).all()
    categories_total = (await session.execute(
        select(func.count(func.distinct(func.coalesce(Product.category_id, 0))))
        .select_from(Stock).join(Product, Product.id == Stock.product_id)
        .where(Stock.warehouse_id == wid)
    )).scalar() or 0

    today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    mv_today = StockMovement.created_at >= today
    mv = (await session.execute(
        select(
            func.count(StockMovement.id),
            func.max(StockMovement.created_at),
            func.count(case((mv_today, 1))),
            func.coalesce(func.sum(case((and_(mv_today, StockMovement.quantity > 0), StockMovement.quantity), else_=0)), 0),
            func.coalesce(func.sum(case((and_(mv_today, StockMovement.quantity < 0), -StockMovement.quantity), else_=0)), 0),
            func.count(case((and_(mv_today, StockMovement.movement_type == MovementType.SALE), 1))),
            func.coalesce(func.sum(case((and_(mv_today, StockMovement.movement_type == MovementType.SALE), -StockMovement.quantity), else_=0)), 0),
        ).where(StockMovement.warehouse_id == wid, StockMovement.deleted_at.is_(None))
    )).one()
    (mv_count, mv_last, mv_today_count, mv_today_in, mv_today_out, sales_today, sold_today_qty) = mv

    return {
        "products": products, "in_stock": in_stock, "out_of_stock": out_of_stock, "negative": negative,
        "qty_all": qty_all, "qty_pos": qty_pos, "qty_neg": qty_neg,
        "qty_weighted": qty_weighted, "qty_piece": qty_piece, "weighted_products": weighted_products,
        "stock_value": stock_value, "unpriced": unpriced,
        "units": units, "categories": categories, "categories_total": categories_total,
        "mv_count": mv_count, "mv_last": mv_last, "mv_today_count": mv_today_count,
        "mv_today_in": mv_today_in, "mv_today_out": mv_today_out,
        "sales_today": sales_today, "sold_today_qty": sold_today_qty,
    }
_WAREHOUSE_MOVEMENT_LABELS = {
    MovementType.INCOME: "Kirim",
    MovementType.SALE: "Sotuv",
    MovementType.RETURN: "Qaytarish",
    MovementType.TRANSFER_IN: "O‘tkazma (kirim)",
    MovementType.TRANSFER_OUT: "O‘tkazma (chiqim)",
    MovementType.ADJUSTMENT: "Tuzatish",
    MovementType.WRITE_OFF: "Hisobdan chiqarish",
    MovementType.SUPPLIER_RETURN: "Ta’minotchiga qaytarish",
    MovementType.SALE_CANCEL: "Sotuv bekor qilindi",
    MovementType.RETURN_CANCEL: "Qaytarish bekor qilindi",
    MovementType.SALE_EDIT: "Sotuv tahriri",
    MovementType.INVENTORY_AUDIT: "Reviziya",
    MovementType.BUNDLE_ASSEMBLE: "To‘plam soni (1C)",
    MovementType.BUNDLE_BREAK: "To‘plam sochildi",
}
def _lot_details(cost_price: str, expiry_date: str) -> tuple:
    """Admin kirimidagi tannarx / yaroqlilik sanasi — yangi partiyaga (`apply_stock_change(lot_cost=, lot_expiry=)`).
    Bo'sh yoki buzuq qiymat — None (tovar tannarxi / sanasiz): kirimni buzmaydi."""
    from datetime import date as _date

    cost = expiry = None
    if cost_price.strip():
        try:
            cost = _dec(cost_price)
            if cost < 0:
                cost = None
        except Exception:  # noqa: BLE001
            cost = None
    if expiry_date.strip():
        try:
            expiry = _date.fromisoformat(expiry_date.strip())
        except ValueError:
            expiry = None
    return cost, expiry
def _kind_can_edit(user: User) -> bool:
    """Ro'yxatda «Korporativga aylantirish» tezkor amali ko'rinadimi (apps/retail_admin/customer_kind.py)."""
    from apps.retail_admin.customer_kind import may_edit_kind
    return may_edit_kind(user)
async def _receipt_products(session: AsyncSession, user: User, limit: int = 300) -> list:
    """Ta'minotchidan qabul formasidagi tovar ro'yxati (nom bo'yicha, faol)."""
    q = _scope_by_company(select(Product).where(Product.deleted_at.is_(None), Product.is_active.is_(True)),
                          Product, user).order_by(Product.name).limit(limit)
    return (await session.execute(q)).scalars().all()
async def _receipt_warehouses(session: AsyncSession, user: User) -> list:
    q = select(Warehouse).where(Warehouse.deleted_at.is_(None))
    if _cid(user) is not None:
        q = q.where(Warehouse.company_id == _cid(user))
    return (await session.execute(q.order_by(Warehouse.is_main.desc(), Warehouse.name))).scalars().all()
async def _company_cashboxes(session: AsyncSession, user: User) -> list:
    """Kompaniya kassalari (faol, o'chirilmagan): filial kassalari + umumiy (filialsiz)."""
    q = select(Cashbox).where(Cashbox.deleted_at.is_(None), Cashbox.is_active.is_(True)).order_by(Cashbox.sort_order, Cashbox.name)
    if _cid(user) is not None:
        q = q.where(or_(Cashbox.branch_id.in_(_company_branch_ids_subq(user)), Cashbox.branch_id.is_(None)))
    return (await session.execute(q)).scalars().all()
CUSTOMER_ORDER_STATUSES = {
    "NEW": ("Yangi", "b-warn"),
    "PICKING": ("Yig'ilmoqda", "b-warn"),
    "PICKED": ("Yig'ildi", "b-info"),
    "ACCEPTED": ("Qabul qilindi", "b-info"),
    "READY": ("Tayyor", "b-info"),
    "COURIER": ("Kuryerda", "b-warn"),
    "DELIVERED": ("Yetkazildi", "b-ok"),
    "CANCELLED": ("Bekor qilindi", "b-bad"),
}
CUSTOMER_ACCOUNT_ROLES = ("CUSTOMER", "COURIER", "SUPPLIER")
CUSTOMER_ACCOUNT_KINDS = ("INDIVIDUAL", "CORPORATE")
async def _accounts_by_customer(
    control: AsyncSession, customers, tenant_id: Optional[int] = None
) -> dict[int, dict]:
    """Ro'yxatdagi mijozlar uchun global hisobni topadi.

    Avval joriy kompaniyadagi `customer_company_links` (aniq bog'lanish),
    keyin telefon bo'yicha zaxira (eski, link hali yozilmagan mijozlar).
    Natija `{customer_id: {id, role, kind, status, link_status}}`.
    """
    if not customers:
        return {}
    out: dict[int, dict] = {}
    customer_ids = [c.id for c in customers]

    from apps.user import avatar as user_avatar

    if tenant_id is not None:
        links = (await control.execute(
            select(CustomerCompanyLink).where(
                CustomerCompanyLink.tenant_id == tenant_id,
                CustomerCompanyLink.customer_id.in_(customer_ids),
            )
        )).scalars().all()
        link_by_customer: dict[int, CustomerCompanyLink] = {}
        for link in links:
            current = link_by_customer.get(link.customer_id)
            if (current is None
                    or (link.status == "ACTIVE" and current.status != "ACTIVE")
                    or (link.status == current.status and link.id > current.id)):
                link_by_customer[link.customer_id] = link
        account_ids = {l.account_id for l in link_by_customer.values()}
        accounts_by_id: dict[int, CustomerAccount] = {}
        if account_ids:
            accounts_by_id = {
                a.id: a for a in (await control.execute(
                    select(CustomerAccount).where(CustomerAccount.id.in_(list(account_ids)))
                )).scalars().all()
            }
        for customer_id, link in link_by_customer.items():
            a = accounts_by_id.get(link.account_id)
            if a is not None:
                out[customer_id] = {
                    "id": a.id, "role": a.role, "kind": a.kind,
                    "status": a.status, "link_status": link.status,
                    "link_role": link.role,
                    "gender": a.gender, "birth_date": a.birth_date, "age": a.age,
                    "avatar_url": user_avatar.customer_admin_url(a.id, getattr(a, "avatar_updated_at", None)),
                }

    # Telefon bo'yicha zaxira: bog'lanish hali yozilmagan eski mijozlar uchun.
    phone_to_customer: dict[str, list[int]] = {}
    for c in customers:
        if c.id in out or not c.phone_number:
            continue
        try:
            phone = mobile_service.normalize_phone(c.phone_number)
        except HTTPException:
            continue
        phone_to_customer.setdefault(phone, []).append(c.id)
    if phone_to_customer:
        accounts = (await control.execute(
            select(CustomerAccount).where(
                CustomerAccount.phone.in_(list(phone_to_customer))
            )
        )).scalars().all()
        for a in accounts:
            data = {"id": a.id, "role": a.role, "kind": a.kind,
                    "status": a.status, "link_status": None, "link_role": None,
                    "gender": a.gender, "birth_date": a.birth_date, "age": a.age}
            for customer_id in phone_to_customer.get(a.phone, ()):
                out[customer_id] = dict(data)
    return out
async def _customer_ids_by_account_filters(
    control: AsyncSession,
    tenant_id: Optional[int],
    role: str = "",
    kind: str = "",
    status: str = "",
) -> set[int]:
    """Joriy kompaniyada global hisob filtri (rol/tur/holat)ga mos mijoz ID'lari.

    Hisoblar markaziy bazada, mijozlar tenant bazasida — JOIN qilib bo'lmaydi,
    shuning uchun `customer_company_links` orqali mos `customer_id`lar olinadi.
    """
    if tenant_id is None:
        return set()
    query = (
        select(CustomerCompanyLink.customer_id)
        .join(CustomerAccount, CustomerAccount.id == CustomerCompanyLink.account_id)
        .where(CustomerCompanyLink.tenant_id == tenant_id,
               CustomerCompanyLink.status == "ACTIVE")
    )
    if role in CUSTOMER_ACCOUNT_ROLES:
        query = query.where(CustomerAccount.role == role)
    if kind in CUSTOMER_ACCOUNT_KINDS:
        query = query.where(CustomerAccount.kind == kind)
    if status in ("ACTIVE", "BLOCKED"):
        query = query.where(CustomerAccount.status == status)
    return set((await control.execute(query)).scalars().all())
async def _customer_onec_context(
    control: AsyncSession,
    session: AsyncSession,
    tenant_id: Optional[int],
    customer: Customer,
) -> tuple[str, str, Optional[int], Optional[str]]:
    """Mijozning 1C uchun turi/roli/ota-korporativi.

    Qaytaradi: `(kind, role, parent_customer_id, parent_external_id)`.
    `kind` — INDIVIDUAL/CORPORATE; `role` — link roli yoki global hisob roli.
    """
    kind, role = "INDIVIDUAL", "CUSTOMER"
    parent_id: Optional[int] = None
    parent_ext: Optional[str] = None
    if tenant_id is None:
        return kind, role, parent_id, parent_ext
    try:
        link = (await control.execute(
            select(CustomerCompanyLink)
            .where(CustomerCompanyLink.tenant_id == tenant_id,
                   CustomerCompanyLink.customer_id == customer.id)
            .order_by((CustomerCompanyLink.status == "ACTIVE").desc(),
                      CustomerCompanyLink.id.desc())
        )).scalars().first()
        if link is not None:
            role = link.role or role
            parent_id = link.parent_customer_id
            account = await control.get(CustomerAccount, link.account_id)
            if account is not None:
                kind = account.kind or kind
                role = link.role or account.role or role
            if parent_id:
                parent = await session.get(Customer, parent_id)
                if parent is not None:
                    parent_ext = parent.external_id
        elif customer.phone_number:
            phone = mobile_service.normalize_phone(customer.phone_number)
            account = (await control.execute(
                select(CustomerAccount).where(CustomerAccount.phone == phone)
            )).scalar_one_or_none()
            if account is not None:
                kind = account.kind or kind
                role = account.role or role
    except Exception:  # noqa: BLE001
        pass
    return kind, role, parent_id, parent_ext
def _cashback_num(raw: str, label: str) -> Decimal | None:
    """Bo'sh — None; son (vergul ham) — Decimal; noto'g'ri — ValueError."""
    text = (raw or "").replace(" ", "").replace(",", ".").strip()
    if not text:
        return None
    try:
        return Decimal(text)
    except Exception:
        raise ValueError(f"{label} son bo'lishi kerak") from None
def _cashback_dt(raw: str, end: bool = False) -> datetime | None:
    text = (raw or "").strip()
    if not text:
        return None
    try:
        day = date.fromisoformat(text)
    except ValueError:
        raise ValueError("Sana YYYY-MM-DD ko'rinishida bo'lishi kerak") from None
    return datetime.combine(day, time.max if end else time.min)
async def _cashback_rule_input(session: AsyncSession, *, name, scope, branch_id, category_id, product_external_id,
                               min_qty, min_amount, percent, fixed_amount, starts_at, ends_at, is_active, customer_kind,
                               ) -> dict | str:
    """Qoida formasini tekshiradi (yaratish va tahrirlash bir xil qoida). Natija — maydonlar lug'ati, xato — matn."""
    name = (name or "").strip()
    if not name:
        return "Qoida nomini kiriting"
    scope = (scope or "ALL").upper()
    if scope not in ("ALL", "CATEGORY", "PRODUCT"):
        return "Qamrov noto'g'ri"
    # Mijoz turi: ALL (hamma) | INDIVIDUAL (jismoniy) | CORPORATE (korporativ) — kashbek turga qarab farq qiladi
    customer_kind = (customer_kind or "ALL").strip().upper()
    if customer_kind not in CUSTOMER_KINDS:
        return "Mijoz turi noto'g'ri"
    try:
        pct = _cashback_num(percent, "Foiz")
        fixed = _cashback_num(fixed_amount, "Fiks summa")
        min_qty_v = _cashback_num(min_qty, "Min miqdor")
        min_amount_v = _cashback_num(min_amount, "Min summa")
    except ValueError as e:
        return str(e)
    if pct is None and (fixed is None or fixed <= 0):
        return "Foiz yoki fiks summani kiriting"
    if pct is not None and not (0 <= pct <= 100):
        return "Foiz 0–100 oralig'ida bo'lishi kerak"
    for value, label in ((fixed, "Fiks summa"), (min_qty_v, "Min miqdor"), (min_amount_v, "Min summa")):
        if value is not None and value < 0:
            return f"{label} manfiy bo'lmasligi kerak"
    pid = cid = None
    if scope == "PRODUCT":
        ext = (product_external_id or "").strip()
        if not ext:
            return "Tovar 1C kodini kiriting"
        pid = (await session.execute(
            select(Product.id).where(Product.external_id == ext, Product.deleted_at.is_(None))
        )).scalar_one_or_none()
        if pid is None:
            return f"Tovar topilmadi: {ext}"
    elif scope == "CATEGORY":
        if not (category_id or "").isdigit():
            return "Kategoriyani tanlang"
        cat = await session.get(Category, int(category_id))
        if cat is None or cat.deleted_at is not None:
            return "Kategoriya topilmadi"
        cid = cat.id
    b_id = None
    if (branch_id or "").isdigit():
        b_id = int(branch_id)
        branch = await session.get(Branch, b_id)
        if branch is None or branch.deleted_at is not None:
            return "Filial topilmadi"
    try:
        starts = _cashback_dt(starts_at)
        ends = _cashback_dt(ends_at, end=True)
    except ValueError as e:
        return str(e)
    if starts is not None and ends is not None and ends < starts:
        return "Tugash sanasi boshlanishdan oldin bo'lmasligi kerak"
    return dict(name=name, branch_id=b_id, scope=scope, category_id=cid, product_id=pid, min_qty=min_qty_v,
                min_amount=min_amount_v, percent=pct, fixed_amount=fixed, starts_at=starts, ends_at=ends,
                is_active=bool(is_active), customer_kind=customer_kind)
def _api_keys_scope(user: User) -> int | None:
    """Kalitlar qaysi kompaniya bo'yicha: ADMIN — o'z kompaniyasi; SUPERADMIN — yuqoridagi
    menyuda tanlangan kompaniya (`retail_admin_tenant` cookie). Tanlanmagan bo'lsa (global
    rejim) — None: hamma kompaniya kalitlari va yaratishda kompaniya tanlash (avvalgidek)."""
    if not is_superadmin(user):
        return user.company_id
    return tenancy.current_tenant_id()
async def _api_keys_context(control: AsyncSession, user: User) -> dict:
    """Kalitlar sahifasi uchun umumiy kontekst (GET va yaratishdan keyin).
    2026-10-29: SUPERADMIN uchun ro'yxat va yaratish yuqorida tanlangan kompaniya bo'yicha —
    boshqa kompaniyalar kalitlari ko'rinmaydi, formada kompaniya tanlash yo'q."""
    scope = _api_keys_scope(user)
    query = select(ApiKey).order_by(ApiKey.id.desc())
    if scope is not None:
        query = query.where(ApiKey.company_id == scope)
    keys = (await control.execute(query.limit(200))).scalars().all()
    tenant_names = {t.id: t.name for t in tenancy.cached_tenants().values()}
    # Kompaniya tanlash faqat global rejimdagi SUPERADMIN uchun (tanlangan kompaniya yo'q)
    companies = [(t.id, t.name) for t in tenancy.cached_tenants().values()
                 if t.status == "active"] if (is_superadmin(user) and scope is None) else []
    return {"keys": keys, "tenant_names": tenant_names, "companies": companies,
            "scope_id": scope, "scope_name": tenant_names.get(scope) if scope is not None else None}
async def _promotions_export_data(session: AsyncSession, user: User, promotions, branch_names: dict,
                                  filters: dict[str, str]) -> promotion_export.ExportData:
    """Excel eksporti uchun: tovar/kategoriya ma'lumotlari (kod, shtrix-kod, narx), kategoriyadagi tovarlar soni va
    foydalanish statistikasi (aksiya qo'llangan sotuv qatorlari, bekor qilingan cheklarsiz) — bir necha so'rov bilan."""
    from apps.sale.models import SaleStatus

    cid = _cid(user)
    pids = {x.product_id for p in promotions for x in p.products} | {p.gift_product_id for p in promotions if p.gift_product_id}
    cat_ids = {x.category_id for p in promotions for x in p.categories}
    products: dict[int, Product] = {}
    barcodes: dict[int, str] = {}
    prices: dict[int, dict] = {}
    pid_list = sorted(pids)
    for i in range(0, len(pid_list), 5000):
        chunk = pid_list[i:i + 5000]
        products.update({p.id: p for p in (await session.execute(select(Product).where(Product.id.in_(chunk)))).scalars().all()})
        for pid, code in (await session.execute(select(ProductBarcode.product_id, ProductBarcode.barcode)
                                                .where(ProductBarcode.product_id.in_(chunk)).order_by(ProductBarcode.id))).all():
            barcodes.setdefault(pid, code)
        pq = select(Price.product_id, Price.branch_id, Price.company_id, Price.price).where(Price.product_id.in_(chunk), Price.deleted_at.is_(None))
        if cid is not None:
            pq = pq.where((Price.company_id == cid) | Price.company_id.is_(None))
        for pid, bid, comp, price in (await session.execute(pq)).all():
            slot = prices.setdefault(pid, {})
            if bid is not None:
                slot.setdefault(("branch", bid), Decimal(price))
            elif comp is not None:
                slot["company"] = Decimal(price)
            else:
                slot.setdefault("global", Decimal(price))
    cat_all = {p.category_id for p in products.values() if p.category_id} | cat_ids
    cats = {c.id: c for c in (await session.execute(select(Category).where(Category.id.in_(cat_all)))).scalars().all()} if cat_all else {}
    cat_counts: dict[int, int] = {}
    if cat_ids:
        cq = select(Product.category_id, func.count(Product.id)).where(Product.category_id.in_(cat_ids), Product.deleted_at.is_(None))
        if cid is not None:
            cq = cq.where((Product.company_id == cid) | Product.company_id.is_(None))
        cat_counts = dict((await session.execute(cq.group_by(Product.category_id))).all())

    usage: dict[int, promotion_export.Usage] = {}
    by_branch: dict[int, dict[str, promotion_export.Usage]] = {}
    promo_ids = [p.id for p in promotions]
    if promo_ids:
        base = (select(SaleItem.promotion_id, Sale.branch_id, func.count(func.distinct(SaleItem.sale_id)),
                       func.coalesce(func.sum(SaleItem.quantity), 0), func.coalesce(func.sum(SaleItem.amount - SaleItem.discount), 0),
                       func.coalesce(func.sum(SaleItem.promo_discount), 0), func.min(Sale.created_at), func.max(Sale.created_at))
                .join(Sale, Sale.id == SaleItem.sale_id)
                .where(SaleItem.promotion_id.in_(promo_ids), Sale.deleted_at.is_(None), Sale.status != SaleStatus.CANCELLED)
                .group_by(SaleItem.promotion_id, Sale.branch_id))
        for promo_id, bid, receipts, qty, amount, disc, first, last in (await session.execute(base)).all():
            u = promotion_export.Usage(receipts=int(receipts), quantity=Decimal(qty), amount=Decimal(amount), discount=Decimal(disc),
                                       first=first, last=last)
            by_branch.setdefault(promo_id, {})[branch_names.get(bid, "Filialsiz") if bid else "Filialsiz"] = u
        # Cheklar soni filiallar yig'indisi emas (bir chek bitta filialda) — shuning uchun yig'indi to'g'ri
        for promo_id, rows in by_branch.items():
            tot = promotion_export.Usage()
            for u in rows.values():
                tot.receipts += u.receipts
                tot.quantity += u.quantity
                tot.amount += u.amount
                tot.discount += u.discount
                tot.first = min(filter(None, (tot.first, u.first)), default=None)
                tot.last = max(filter(None, (tot.last, u.last)), default=None)
            usage[promo_id] = tot

    def item(pid: int, promo_branch: Optional[int]) -> promotion_export.PromoProduct:
        p = products.get(pid)
        slot = prices.get(pid, {})
        price = slot.get(("branch", promo_branch)) if promo_branch else None
        price = price if price is not None else slot.get("company", slot.get("global"))
        cat = cats.get(p.category_id) if p and p.category_id else None
        return promotion_export.PromoProduct(id=pid, name=p.name if p else f"#{pid}", external_id=(p.external_id or "") if p else "",
                                             barcode=barcodes.get(pid, ""), category=cat.name if cat else "", price=price)

    rows = []
    for p in promotions:
        rows.append(promotion_export.ExportPromotion(
            id=p.id, name=p.name, external_id=p.external_id or "", kind=p.kind, scope=p.scope,
            discount_type=p.discount_type.value, value=p.value, buy_qty=p.buy_qty, get_qty=p.get_qty,
            get_discount_percent=p.get_discount_percent, min_qty=p.min_qty, min_amount=p.min_amount, max_discount=p.max_discount,
            max_uses=p.max_uses, gift_product=item(p.gift_product_id, p.branch_id) if p.gift_product_id else None, gift_qty=p.gift_qty,
            priority=p.priority, stackable=p.stackable, mix_and_match=p.mix_and_match, customer_only=p.customer_only,
            days_of_week=p.days_of_week, time_from=p.time_from, time_to=p.time_to, receipt_text=p.receipt_text,
            start_date=p.start_date, end_date=p.end_date, is_active=p.is_active, branch=branch_names.get(p.branch_id, "") if p.branch_id else "",
            rule_text=promo_rules.rule_text(
                kind=p.kind, discount_type=p.discount_type.value, value=p.value, buy_qty=p.buy_qty, get_qty=p.get_qty,
                get_discount_percent=p.get_discount_percent, min_qty=p.min_qty, min_amount=p.min_amount, max_discount=p.max_discount,
                gift_product_id=p.gift_product_id, gift_qty=p.gift_qty, max_uses=p.max_uses,
                gift_name=products[p.gift_product_id].name if p.gift_product_id in products else ""),
            schedule_text=p.schedule_text,
            products=sorted((item(x.product_id, p.branch_id) for x in p.products), key=lambda x: x.name.lower()),
            categories=sorted((promotion_export.PromoCategory(
                id=x.category_id, name=cats[x.category_id].name if x.category_id in cats else f"#{x.category_id}",
                external_id=(cats[x.category_id].external_id or "") if x.category_id in cats else "",
                code=(cats[x.category_id].code or "") if x.category_id in cats else "",
                product_count=int(cat_counts.get(x.category_id, 0))) for x in p.categories), key=lambda c: c.name.lower()),
            usage=usage.get(p.id, promotion_export.Usage()), usage_by_branch=by_branch.get(p.id, {}),
            created_at=p.created_at, updated_at=p.updated_at,
        ))
    company = ""
    if cid is not None:
        company = (await session.execute(select(Company.name).where(Company.id == cid))).scalar() or ""
    return promotion_export.ExportData(promotions=rows, company=company, exported_at=datetime.now(),
                                       filters="; ".join(f"{k}: {v}" for k, v in filters.items() if v))
def _promo_edit_json(promotion, product_names: dict) -> dict:
    """Bitta aksiyaning tahrirlash oynasi uchun to'liq holati (avval HTML `data-promo` ga solinardi)."""
    p = promotion
    return {
        "action": f"/retail-admin/promotions/{p.id}/update",
        "name": p.name, "external_id": p.external_id or "", "kind": p.kind, "scope": p.scope,
        "discount_type": p.discount_type.value, "value": str(p.value),
        "buy_qty": str(p.buy_qty), "get_qty": str(p.get_qty), "get_discount_percent": str(p.get_discount_percent),
        "min_qty": str(p.min_qty), "min_amount": str(p.min_amount), "max_discount": str(p.max_discount),
        "max_uses": p.max_uses, "gift_product_id": p.gift_product_id or "", "gift_qty": str(p.gift_qty),
        "priority": p.priority, "stackable": p.stackable, "mix_and_match": p.mix_and_match,
        "customer_only": p.customer_only, "days": [int(d) for d in p.days_of_week.split(",") if d],
        "time_from": p.time_from, "time_to": p.time_to, "receipt_text": p.receipt_text,
        "start_date": p.start_date.strftime("%Y-%m-%d") if p.start_date else "",
        "end_date": p.end_date.strftime("%Y-%m-%d") if p.end_date else "",
        "branch_id": p.branch_id or "",
        "product_ids": [x.product_id for x in p.products],
        "products": [{"id": x.product_id, "name": product_names.get(x.product_id, f"#{x.product_id}")}
                     for x in p.products],
        "gift_product_name": product_names.get(p.gift_product_id, "") if p.gift_product_id else "",
        "category_ids": [x.category_id for x in p.categories],
        # TIERED: pog'onalar kichikdan katta (tahrirlash oynasining jadvali)
        "tiers": [{"min_qty": str(t.min_qty), "price": str(t.price)} for t in p.tiers],
    }
def _promo_form_values(form) -> dict:
    """Aksiya formasi (yaratish va tahrirlash bir xil) → model maydonlari. Qoidaga mos kelmasa
    `error` kaliti bilan qaytadi, hech narsa yozilmaydi."""
    def text(key: str, default: str = "") -> str:
        return str(form.get(key, default) or "").strip()

    kind = promo_rules.normalize_kind(text("kind", "PRODUCT"))
    scope = promo_rules.normalize_scope(text("scope", "PRODUCTS"))
    discount_type = text("discount_type", "PERCENT").upper() or "PERCENT"
    if discount_type not in promo_rules.DISCOUNT_TYPES:
        discount_type = "PERCENT"
    gift_raw = text("gift_product_id")
    gift_product_id = int(gift_raw) if gift_raw.isdigit() and int(gift_raw) > 0 else None
    try:
        max_uses = int(float(text("max_uses", "0") or 0))
        priority = int(float(text("priority", "0") or 0))
    except ValueError:
        return {"error": "max_uses / priority butun son bo'lishi kerak"}
    values = {
        "kind": kind, "scope": scope, "discount_type": DiscountType(discount_type), "value": _dec(text("value", "0")),
        "buy_qty": _dec(text("buy_qty", "0")), "get_qty": _dec(text("get_qty", "0")),
        "get_discount_percent": _dec(text("get_discount_percent", "100"), "100"),
        "min_qty": _dec(text("min_qty", "0")), "min_amount": _dec(text("min_amount", "0")),
        "max_discount": _dec(text("max_discount", "0")), "max_uses": max_uses,
        "gift_product_id": gift_product_id, "gift_qty": _dec(text("gift_qty", "0")),
        "priority": priority,
        "stackable": form.get("stackable") in ("1", "on", "true"),
        "mix_and_match": form.get("mix_and_match") in ("1", "on", "true"),
        "customer_only": form.get("customer_only") in ("1", "on", "true"),
        "days_of_week": promo_rules.normalize_days([v for v in form.getlist("days") if str(v).isdigit()]),
        "time_from": promo_rules.normalize_time(text("time_from")),
        "time_to": promo_rules.normalize_time(text("time_to")),
        "receipt_text": text("receipt_text")[:200],
        "start_date": _parse_date(text("start_date")),
        "end_date": _parse_date(text("end_date")),
        "branch_id": int(text("branch_id")) if text("branch_id").isdigit() else None,
        "external_id": text("external_id") or None,
    }
    # TIERED pog'onalari: formada ikki parallel maydon (`tier_qty[]`, `tier_price[]`) — juftlik bo'yicha
    tiers = []
    if kind == "TIERED":
        qtys = form.getlist("tier_qty")
        prices = form.getlist("tier_price")
        for raw_qty, raw_price in zip(qtys, prices):
            qty_text_, price_text = str(raw_qty or "").strip(), str(raw_price or "").strip()
            if not qty_text_ and not price_text:
                continue                     # to'liq bo'sh qator — o'tkaziladi
            if not qty_text_ or not price_text:
                return {"error": "Pog'onada miqdor va narx ikkalasi ham kerak"}
            tiers.append((_dec(qty_text_), _dec(price_text)))
        tiers = promo_rules.normalize_tiers(tiers)
    values["tiers"] = tiers
    err = promo_rules.validate_rule(
        kind=kind, discount_type=discount_type, value=values["value"], buy_qty=values["buy_qty"],
        get_qty=values["get_qty"], get_discount_percent=values["get_discount_percent"], min_qty=values["min_qty"],
        min_amount=values["min_amount"], max_discount=values["max_discount"], max_uses=max_uses,
        gift_product_id=gift_product_id, gift_qty=values["gift_qty"], scope=scope, tiers=tiers,
    )
    if err:
        return {"error": err}
    values["product_ids"] = [int(v) for v in form.getlist("product_ids") if str(v).isdigit()]
    values["category_ids"] = [int(v) for v in form.getlist("category_ids") if str(v).isdigit()]
    return values
def _sales_periods(today) -> list[tuple[str, str, str, str]]:
    """Sotuvlar sahifasidagi tez davr tugmalari: (kalit, nomi, sanadan, sanagacha) — «Hammasi» sanasiz."""
    def d(x) -> str:
        return x.strftime("%Y-%m-%d")
    return [
        ("today", "Bugun", d(today), d(today)),
        ("yesterday", "Kecha", d(today - timedelta(days=1)), d(today - timedelta(days=1))),
        ("7d", "7 kun", d(today - timedelta(days=6)), d(today)),
        ("30d", "30 kun", d(today - timedelta(days=29)), d(today)),
        ("month", "Bu oy", d(today.replace(day=1)), d(today)),
        ("all", "Hammasi", "", ""),
    ]
def _person_name(u) -> str:
    return " ".join(x for x in [getattr(u, "first_name", None), getattr(u, "last_name", None)] if x) or (getattr(u, "username", "") or "")
async def _sales_export_data(session: AsyncSession, user: User, sales, filters: dict[str, str]) -> sale_export.ExportData:
    """Excel eksporti uchun hamma narsani bir nechta to'plam so'rov bilan yig'adi: nomlar (filial, ombor,
    nuqta, kassa qutisi, kassir, mijoz, tovar), fiskal cheklar, qaytarishlar (satr va to'lovlari bilan),
    markirovka kodlari. Sotuvlar satr va to'lovlari bilan yuklangan bo'lishi kerak."""
    ids = [s.id for s in sales]

    def chunks(seq, n=5000):
        seq = list(seq)
        for i in range(0, len(seq), n):
            yield seq[i:i + n]

    returns: dict[int, list[SaleReturn]] = {}
    fiscal: dict[int, FiscalReceipt] = {}
    marking: dict[int, list[MarkingCode]] = {}
    for chunk in chunks(ids):
        for r in (await session.execute(
            select(SaleReturn).options(selectinload(SaleReturn.items), selectinload(SaleReturn.payments))
            .where(SaleReturn.sale_id.in_(chunk)).order_by(SaleReturn.id))).scalars().all():
            returns.setdefault(r.sale_id, []).append(r)
        for fr in (await session.execute(
            select(FiscalReceipt).where(FiscalReceipt.sale_id.in_(chunk)).order_by(FiscalReceipt.id))).scalars().all():
            fiscal[fr.sale_id] = fr  # oxirgisi qoladi
        for m in (await session.execute(
            select(MarkingCode).where(MarkingCode.sale_id.in_(chunk)).order_by(MarkingCode.id))).scalars().all():
            marking.setdefault(m.sale_id, []).append(m)

    def ids_of(getter):
        return {v for v in (getter(x) for x in sales) if v}
    branch_ids = ids_of(lambda x: x.branch_id)
    wh_ids = ids_of(lambda x: x.warehouse_id)
    station_ids = ids_of(lambda x: x.station_id)
    cashbox_ids = ids_of(lambda x: x.cashbox_id) | {p.cashbox_id for x in sales for p in x.payments if p.cashbox_id}
    user_ids = ids_of(lambda x: x.cashier_id) | {r.cashier_id for rs in returns.values() for r in rs if r.cashier_id}
    customer_ids = ids_of(lambda x: x.customer_id)
    product_ids = ({i.product_id for x in sales for i in x.items}
                   | {i.product_id for rs in returns.values() for r in rs for i in r.items}
                   | {m.product_id for ms in marking.values() for m in ms if m.product_id})

    async def names(model, id_set, *cols):
        out = {}
        for chunk in chunks(id_set):
            for row in (await session.execute(select(model.id, *cols).where(model.id.in_(chunk)))).all():
                out[row[0]] = row[1:]
        return out
    branches = {k: v[0] for k, v in (await names(Branch, branch_ids, Branch.name)).items()}
    warehouses = {k: v[0] for k, v in (await names(Warehouse, wh_ids, Warehouse.name)).items()}
    stations = {k: v[0] for k, v in (await names(PosStation, station_ids, PosStation.name)).items()}
    cashboxes = {k: v[0] for k, v in (await names(Cashbox, cashbox_ids, Cashbox.name)).items()}
    people = {k: " ".join(x for x in v[:2] if x) or (v[2] or "")
              for k, v in (await names(User, user_ids, User.first_name, User.last_name, User.username)).items()}
    customers = await names(Customer, customer_ids, Customer.name, Customer.phone_number)
    products = await names(Product, product_ids, Product.name, Product.external_id)

    def item_of(i) -> sale_export.ExportItem:
        name, ext = products.get(i.product_id, ("", None))
        return sale_export.ExportItem(
            product_id=i.product_id, product_name=name or "", product_external_id=ext or "",
            quantity=i.quantity, price=i.price, discount=i.discount, amount=i.amount,
            promo_discount=getattr(i, "promo_discount", None), promotion_name=getattr(i, "promotion_name", None) or "",
        )

    def payment_of(p) -> sale_export.ExportPayment:
        return sale_export.ExportPayment(
            type=str(getattr(p.payment_type, "value", p.payment_type)), amount=p.amount,
            status=str(getattr(p.status, "value", p.status) or ""), cashbox=cashboxes.get(p.cashbox_id, "") if p.cashbox_id else "",
        )

    rows = []
    for s in sales:
        fr = fiscal.get(s.id)
        rows.append(sale_export.ExportSale(
            id=s.id, external_id=s.external_id, sold_at=s.sold_at, created_at=s.created_at,
            origin=s.origin,
            branch=branches.get(s.branch_id, ""), warehouse=warehouses.get(s.warehouse_id, ""),
            station=stations.get(s.station_id, ""), cashbox=cashboxes.get(s.cashbox_id, ""),
            cashier=people.get(s.cashier_id, ""), customer=(customers.get(s.customer_id) or ("", ""))[0] or "",
            customer_phone=(customers.get(s.customer_id) or ("", ""))[1] or "",
            status=str(getattr(s.status, "value", s.status)), fiscal_status=str(getattr(s.fiscal_status, "value", s.fiscal_status) or ""),
            total=s.total_amount, discount=s.discount_amount, promo_discount=s.promo_discount,
            cash_received=s.cash_received, change_amount=s.change_amount,
            items=[item_of(i) for i in sorted(s.items, key=lambda i: i.id)],
            payments=[payment_of(p) for p in sorted(s.payments, key=lambda p: p.id)],
            returns=[sale_export.ExportReturn(
                id=r.id, external_id=r.external_id, returned_at=r.returned_at, cashier=people.get(r.cashier_id, ""),
                total=r.total_amount, discount=r.discount_amount, reason=r.reason or "",
                fiscal_status=str(r.fiscal_status or ""), fiscal_number=r.fiscal_number or "",
                synced_to_1c=bool(r.synced_to_1c), onec_document_id=r.onec_document_id or "",
                items=[item_of(i) for i in sorted(r.items, key=lambda i: i.id)],
                payments=[payment_of(p) for p in sorted(r.payments, key=lambda p: p.id)],
            ) for r in returns.get(s.id, [])],
            fiscal=sale_export.ExportFiscal(
                status=str(getattr(fr.status, "value", fr.status) or ""), number=fr.fiscal_number or "", terminal=fr.terminal_id or "",
                seq=fr.receipt_seq or "", sign=fr.fiscal_sign or "", time=fr.fiscal_time or "", qr=fr.qr_code or "",
                response=fr.response or "", attempts=fr.attempts or 0,
            ) if fr else None,
            marking=[sale_export.ExportMarking(
                code=m.code, gtin=m.gtin or "", product_name=(products.get(m.product_id) or ("",))[0] or "",
                status=str(getattr(m.status, "value", m.status) or ""), sold_at=m.sold_at,
            ) for m in marking.get(s.id, [])],
            synced_to_1c=bool(s.synced_to_1c), onec_document_id=s.onec_document_id or "",
            cancelled_at=s.cancelled_at, cancelled_by=s.cancelled_by or "", cancel_reason=s.cancel_reason or "",
            removed_at=s.removed_at, removed_by=s.removed_by or "", remove_reason=s.remove_reason or "",
            revision=s.revision or 0, edited_at=s.edited_at, edited_by=s.edited_by or "",
        ))
    company = ""
    if _cid(user) is not None:
        company = (await session.execute(select(Company.name).where(Company.id == _cid(user)))).scalar() or ""
    return sale_export.ExportData(
        sales=rows, company=company, exported_at=datetime.now(),
        filters="; ".join(f"{k}: {v}" for k, v in filters.items() if v),
    )
async def _sale_place_data(session: AsyncSession, sale: Sale) -> dict:
    """Sotuvning filial/ombor/kassa/qurilma/xodim/mijoz bog'lanishlari.
    Detail va quick-dialog ikkalasi ham bir xil manbadan foydalanadi."""
    async def one(model, pk):
        return (await session.get(model, pk)) if pk else None

    branch = await one(Branch, sale.branch_id)
    warehouse = await one(Warehouse, sale.warehouse_id)
    cashbox = await one(Cashbox, sale.cashbox_id)
    station = await one(PosStation, sale.station_id)
    cashier = await one(User, sale.cashier_id)
    customer = await one(Customer, sale.customer_id)
    device = await one(Device, cashbox.device_id if cashbox and cashbox.device_id else None)
    payment_cashbox_ids = {p.cashbox_id for p in sale.payments if p.cashbox_id}
    payment_cashboxes = {
        c.id: c for c in (await session.execute(
            select(Cashbox).where(Cashbox.id.in_(payment_cashbox_ids or {0}))
        )).scalars().all()
    }
    return {
        "branch": branch, "warehouse": warehouse, "cashbox": cashbox,
        "station": station, "cashier": cashier, "customer": customer,
        "device": device, "payment_cashboxes": payment_cashboxes,
    }
def _may_delete_sale(user: User) -> bool:
    """Sotuvni o'chirish — faqat administrator (API dagi `SALE_DELETE_ROLES` bilan bir xil) va yozish huquqi bilan."""
    return user.user_type in (UserType.SUPERADMIN, UserType.ADMIN) and can_write(user)
def _scope_returns(query, user: User):
    """Kompaniya chegarasi — qaytarish ASL SOTUV bo'yicha cheklanadi (sotuvlar bilan bir qoida)."""
    if _cid(user) is not None:
        return query.where(SaleReturn.sale_id.in_(_scoped_sale_ids_subq(user)))
    return query
async def _return_extra_data(session: AsyncSession, ret: SaleReturn, sale: Optional[Sale]) -> dict:
    """Qaytarish kartasi/dialogi uchun qo'shimcha ma'lumot: tovarlar (surat bilan), to'lovlar, kassalar,
    qaytarishni rasmiylashtirgan kassir. `_sale_place_data` dan ajratilgan — sotuv bo'lmasa ham ishlaydi."""
    product_ids = {i.product_id for i in ret.items}
    products = (await session.execute(
        select(Product).where(Product.id.in_(product_ids or {0}))
    )).scalars().all()
    product_info = {p.id: p for p in products}
    cashier = (await session.get(User, ret.cashier_id)) if ret.cashier_id else None
    approve_by = (await session.get(User, ret.approved_by)) if ret.approved_by else None
    cashbox_ids = {p.cashbox_id for p in ret.payments if p.cashbox_id}
    if sale is not None and sale.cashbox_id:
        cashbox_ids.add(sale.cashbox_id)
    cashboxes = {
        c.id: c for c in (await session.execute(
            select(Cashbox).where(Cashbox.id.in_(cashbox_ids or {0}))
        )).scalars().all()
    }
    branch = await session.get(Branch, sale.branch_id) if sale is not None and sale.branch_id else None
    customer = await session.get(Customer, sale.customer_id) if sale is not None and sale.customer_id else None
    return {
        "product_info": product_info, "cashier": cashier, "approved_user": approve_by,
        "cashboxes": cashboxes, "branch": branch, "customer": customer,
        "items_gross": sum((i.amount for i in ret.items), Decimal("0")),
        "items_discount": sum((i.discount for i in ret.items), Decimal("0")),
        "items_qty": sum((i.quantity for i in ret.items), Decimal("0")),
        "payments_total": sum((p.amount for p in ret.payments), Decimal("0")),
    }
def _scope_removals(query, user: User):
    """Kompaniya chegarasi: kompaniya filiallaridagi yoki kompaniya xodimlari yozgan o'chirishlar."""
    if _cid(user) is not None:
        return query.where(
            CartRemoval.branch_id.in_(_company_branch_ids_subq(user))
            | CartRemoval.cashier_id.in_(_company_user_ids_subq(user))
        )
    return query
async def _branches_currency_ready(session: AsyncSession, branches) -> dict[int, bool]:
    """Filial → valyutada savdoni yoqsa bo'ladimi (kamida bitta kurs yuklangan). Faqat belgi va menyu uchun."""
    from apps.currency import service as currency_service
    return {b.id: bool(await currency_service.current_rates(session, b.id, company_id=b.company_id)) for b in branches}
def _cashboxes_in_scope(user: User):
    query = select(Cashbox).where(Cashbox.deleted_at.is_(None))
    if _cid(user) is not None:
        query = query.where(
            Cashbox.branch_id.in_(_company_branch_ids_subq(user))
            | Cashbox.branch_id.is_(None)
        )
    return query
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
SLOW_MS = 1000          # «sekin so'rov» chegarasi (sahifadagi tez filtr va statistika)
DESKTOP_UPDATES_PREFIX = "updates/"
DESKTOP_ARCHIVE_PREFIX = "updates/archive/"
DESKTOP_APP_TABS = [
    {"key": "pos", "title": "Kassa dasturi (Windows)", "api": "GET /api/v1/app/version",
     "hint": "ZIP — `flutter build windows` natijasi (ichida kassa .exe va DLL'lar). Kassa ishga tushganda tekshiradi va o'zi yangilanadi."},
    {"key": "godex", "title": "MXManager", "api": "GET /api/v1/app/version?app=godex",
     "hint": "ZIP — `scripts/build.*` tayyorlagan `dist/mxmanager-<versiya>-windows.zip` (ichida MXManager.exe, uning eski nomdagi "
             "nusxasi GoDexManager.exe va _internal; macOS: MXManager.app). Dasturning avvalgi nomi — GoDexManager: kanal kaliti "
             "`godex` shundan qolgan va o'zgarmaydi, eski nusxalar ZIP ichidagi GoDexManager.exe orqali yangilanadi. "
             "MXManager ishga tushganda va har 6 soatda tekshiradi, Sozlamalar → Yangilanish bo'limidan o'zi yangilanadi."},
    {"key": "food", "title": "MX Food (Windows)", "api": "GET /api/v1/app/version?app=food",
     "hint": "ZIP — `flutter build windows` natijasi (ichida MX Food .exe va DLL'lar), kassa dasturi bilan bir xil tartib. "
             "Oshxona / restoran uchun desktop dastur; relizlari kassa va MXManager'nikidan alohida yuritiladi."},
    {"key": "mxbridge", "title": "MXBridge (yuz terminali)", "api": "GET /api/v1/app/version?app=mxbridge",
     "hint": "ZIP — `pyinstaller mxbridge.spec` natijasi (ichida MXBridge.exe). Zaldagi kompyuterga o'rnatiladi, "
             "yuz terminali bilan TezSavdo backend orasidagi ko'prik (docs/FITNESS_FACE_TERMINAL.md). "
             "O'zi ishga tushganda va bir necha soatda bir marta tekshiradi; yangilanish navbat bo'sh paytda almashadi."},
]
def _desktop_app(value: str | None) -> str:
    v = (value or APP_POS).strip().lower()
    return v if v in APP_KINDS else APP_POS
def _desktop_key(app: str, version: str) -> str:
    return f"{DESKTOP_UPDATES_PREFIX}{'app' if app == APP_POS else app}-{version}.zip"
def _desktop_file(release: DesktopAppVersion) -> str:
    return f"{'app' if release.app == APP_POS else release.app}-{release.version}.zip"
def _desktop_back(app: str) -> str:
    return "/desktop-updates" if app == APP_POS else f"/desktop-updates?app={app}"
async def _verify_superadmin_password(user: User, password: str) -> bool:
    """O'chirish oldidan SUPERADMIN o'z parolini qayta kiritadi — markaziy hisob bo'yicha tekshiriladi."""
    if not password:
        return False
    try:
        async with tenancy.control_session() as cs:
            cu = (await cs.execute(select(tenancy.ControlUser).where(tenancy.ControlUser.username == user.username))).scalar_one_or_none()
        if cu is not None:
            return verify_password(password, cu.password)
    except Exception:  # noqa: BLE001 — markaziy baza javob bermasa quyidagi yo'l
        pass
    hashed = getattr(user, "password", None)
    return bool(hashed) and verify_password(password, hashed)
async def _company_delete_guard(company_id: int, user: User):
    """O'chirishga ruxsat: SUPERADMIN, mavjud va faol kompaniya, standart (ommaviy) tenant emas, oxirgi emas."""
    if not is_superadmin(user):
        return None, _redirect("/companies", err="Kompaniyani o'chirish faqat SUPERADMIN uchun")
    t = await tenancy.get_tenant(company_id)
    if t is None or t.status != "active":
        return None, _redirect("/companies", err="Kompaniya topilmadi yoki faol emas")
    if tenancy.DEFAULT_TENANT_ID and company_id == tenancy.DEFAULT_TENANT_ID:
        return None, _redirect("/companies", err="Bu kompaniya tizimning standart (ommaviy) tenanti — o'chirib bo'lmaydi")
    active = [x for x in await tenancy.list_tenants() if x.status == "active"]
    if len(active) <= 1:
        return None, _redirect("/companies", err="Oxirgi kompaniyani o'chirib bo'lmaydi")
    return t, None
@asynccontextmanager
async def _company_db(company_id: Optional[int], session: AsyncSession):
    """Kompaniyaning o'z bazasi sessiyasi (har kompaniya alohida bazada); kompaniya tenant ro'yxatida bo'lmasa —
    joriy (tanlangan) sessiya, avvalgidek."""
    t = tenancy.cached_tenants().get(company_id) if company_id else None
    if t is None or t.status != "active":
        yield session
        return
    async with tenancy.tenant_session(company_id) as s:
        yield s
def _stations_in_scope(user: User):
    query = select(PosStation).where(PosStation.deleted_at.is_(None))
    if _cid(user) is not None:
        query = query.where(
            PosStation.branch_id.in_(_company_branch_ids_subq(user))
            | PosStation.branch_id.is_(None)
        )
    return query
async def _shift_reports_for(session: AsyncSession, station_id: int):
    from apps.station import shift_reports as _sr
    return await _sr.list_for_station(session, station_id, 30)
async def _tenant_user_id(session: AsyncSession, user: User) -> Optional[int]:
    """opened_by/closed_by FK tenant `users` ga — panel foydalanuvchisi u yerda bo'lmasa (control DB) null."""
    try:
        return user.id if await session.get(User, user.id) is not None else None
    except Exception:
        return None
ANALYSIS_TEMPLATE = os.path.join("docs", "qoldiqshablon.xlsx")
ANALYSIS_PER_PAGE = 50
ANALYSIS_MAX_BYTES = 30_000_000
def _admin_display_name(user: User) -> str:
    return " ".join(x for x in [user.first_name, user.last_name] if x) or user.username
def _analysis_row_view(r: StockAnalysisRow) -> dict:
    try:
        issues = json.loads(r.issues or "[]")
    except ValueError:
        issues = []
    try:
        data = json.loads(r.data or "{}")
    except ValueError:
        data = {}
    return {"r": r, "issues": issues, "data": data,
            "issue_labels": [stock_analysis.ISSUE_LABELS.get(i, i) for i in issues]}


__all__ = [name for name in list(globals()) if not name.startswith("__")]
