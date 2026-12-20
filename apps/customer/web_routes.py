"""Mijoz veb-kabineti (mijoz tomonidagi sayt) — /mijoz.

Mijozlar telefon + OTP bilan kiradi (ro'yxatdan o'tish ham shu oqim — hisob
bo'lmasa avtomatik ochiladi). Kirish sessiyasi cookie'da saqlanadi
(`mijoz_token`, httpOnly). Sahifalar: kompaniyalar va katalog, buyurtma
berish, buyurtmalar tarixi, korporativ xodimlar/yetkazib beruvchilar,
kuryer yetkazib berishlari, profil.

Admin panel (/retail-admin) va API'ga tegmaydi; ma'lumotlar markaziy
mijoz bazasida — `users` jadvaliga tegmaydi.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Optional

import qrcode
import qrcode.image.svg
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from itsdangerous import URLSafeTimedSerializer
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.user.jwt_handler import verify_access_token
from config.security import JWT_SECRET_KEY
from apps.branch.models import Branch
from apps.cashback.models import CustomerBonusTransaction
from apps.cashback.service import active_rules as cashback_active_rules
from config import tenancy
from config.database import get_control_session
from config.security import ACCESS_TOKEN_EXPIRE_DAYS

from . import catalog_service, mobile_service, profile_photo
from apps.user import avatar as user_avatar
from .control_models import (
    CustomerAccount,
    CustomerAddress,
    CustomerCompanyLink,
    CustomerFavorite,
    CustomerOrder,
    CustomerOrderItem,
    CustomerSupplier,
)
from .models import Customer as TenantCustomer

router = APIRouter(prefix="/mijoz", tags=["Customer Web"], include_in_schema=False)

templates = Jinja2Templates(directory="templates")

CUSTOMER_COOKIE = "mijoz_token"

ORDER_STATUSES = {
    "NEW": ("Yangi", "st-new"),
    "ACCEPTED": ("Qabul qilindi", "st-acc"),
    "READY": ("Tayyor", "st-ready"),
    "COURIER": ("Kuryerda", "st-courier"),
    "DELIVERED": ("Yetkazildi", "st-done"),
    "CANCELLED": ("Bekor qilindi", "st-cancel"),
}
EMPLOYEE_ROLES = ("HEAD", "MANAGER", "STAFF")


def _money(value) -> str:
    if value is None:
        return "0"
    try:
        d = Decimal(str(value))
    except Exception:  # noqa: BLE001
        return str(value)
    s = f"{d:,.0f}".replace(",", " ")
    return s


templates.env.filters["money"] = _money


def _render(request: Request, name: str, account: Optional[CustomerAccount], **ctx):
    ctx.update(request=request, account=account, statuses=ORDER_STATUSES,
               account_avatar_url=profile_photo.web_url(account) if account else None)
    return templates.TemplateResponse(request, f"mijoz/{name}", ctx)


def _redir(path: str, msg: str | None = None, err: str | None = None):
    from urllib.parse import quote

    path, _, anchor = path.partition("#")
    url = f"/mijoz{path}"
    if msg:
        url += ("&" if "?" in url else "?") + "msg=" + quote(str(msg), safe="")
    if err:
        url += ("&" if "?" in url else "?") + "err=" + quote(str(err), safe="")
    if anchor:
        url += "#" + anchor
    return RedirectResponse(url=url, status_code=303)


async def _account(request: Request, control: AsyncSession) -> Optional[CustomerAccount]:
    token = request.cookies.get(CUSTOMER_COOKIE)
    if not token:
        return None
    payload = verify_access_token(token)
    account_id = (payload or {}).get("customer_account_id")
    if not account_id:
        return None
    account = await control.get(CustomerAccount, int(account_id))
    if account is None or account.status != "ACTIVE":
        return None
    return account


async def _require(request: Request, control: AsyncSession):
    account = await _account(request, control)
    if account is None:
        return None, _redir("/kirish")
    return account, None


async def _active_link(control: AsyncSession, account_id: int, tid: int) -> Optional[CustomerCompanyLink]:
    return (await control.execute(
        select(CustomerCompanyLink).where(
            CustomerCompanyLink.account_id == account_id,
            CustomerCompanyLink.tenant_id == tid,
            CustomerCompanyLink.status == "ACTIVE",
        )
    )).scalar_one_or_none()


async def _manager_tids(control: AsyncSession, account_id: int) -> set[int]:
    rows = (await control.execute(
        select(CustomerCompanyLink.tenant_id).where(
            CustomerCompanyLink.account_id == account_id,
            CustomerCompanyLink.status == "ACTIVE",
            CustomerCompanyLink.role.in_(("HEAD", "MANAGER")),
        )
    )).scalars().all()
    return set(rows)


def _tenant_names() -> dict[int, str]:
    return {t.id: t.name for t in tenancy.cached_tenants().values()}


async def _branch_names_for_orders(orders) -> dict[tuple[int, int], str]:
    """(tenant_id, branch_id) → filial nomi — buyurtmalar ro'yxati/detalida ko'rsatish uchun."""
    out: dict[tuple[int, int], str] = {}
    by_tid: dict[int, set[int]] = {}
    for o in orders:
        if getattr(o, "branch_id", None):
            by_tid.setdefault(o.tenant_id, set()).add(o.branch_id)
    for tid, ids in by_tid.items():
        try:
            async with tenancy.tenant_session(tid) as ts:
                for bid, name in (await ts.execute(
                        select(Branch.id, Branch.name).where(Branch.id.in_(ids)))).all():
                    out[(tid, bid)] = name
        except Exception:  # noqa: BLE001 — nom ko'rsatilmasa sahifa yiqilmasin
            continue
    return out


async def _balances(control: AsyncSession, account_id: int) -> dict[int, dict]:
    """Kompaniya kesimidagi mijoz hisobi (tenant_id → qator): UZS balans (qarz
    manfiy), multivalyuta, kashbek, ta'minotchi belgisi — mobil `/balance` bilan
    bir xil manba (`mobile_service.company_balances`)."""
    return {r["tenant_id"]: r for r in await mobile_service.company_balances(control, account_id)}


# Kassa skanerlashi uchun QR — mobil `/mobile/qr` bilan bir xil imzo va muddat
QR_TTL_SECONDS = 60
_qr_signer = URLSafeTimedSerializer(JWT_SECRET_KEY, salt="customer-qr")


# ---------- kirish ----------

@router.get("/kirish", response_class=HTMLResponse)
async def login_page(request: Request, control: AsyncSession = Depends(get_control_session)):
    account = await _account(request, control)
    if account is not None:
        return RedirectResponse("/mijoz", status_code=303)
    return _render(request, "kirish.html", None,
                   step="phone", phone="", dev_code=None,
                   msg=request.query_params.get("msg"),
                   err=request.query_params.get("err"))


@router.post("/kirish/kod")
async def login_request_code(
    request: Request,
    phone: str = Form(...),
    control: AsyncSession = Depends(get_control_session),
):
    try:
        phone_norm = mobile_service.normalize_phone(phone)
        result = await mobile_service.request_code(control, phone_norm)
    except HTTPException as e:
        return _render(request, "kirish.html", None,
                       step="phone", phone=phone, dev_code=None, err=e.detail)
    return _render(request, "kirish.html", None,
                   step="code", phone=phone_norm,
                   dev_code=result.get("dev_code"), msg="Tasdiqlash kodi yuborildi")


@router.post("/kirish")
async def login_verify(
    request: Request,
    phone: str = Form(...),
    code: str = Form(...),
    control: AsyncSession = Depends(get_control_session),
):
    try:
        account = await mobile_service.verify_code(control, phone, code)
    except HTTPException as e:
        return _render(request, "kirish.html", None,
                       step="code", phone=phone, dev_code=None, err=e.detail)
    tokens = mobile_service.account_tokens(account)
    response = RedirectResponse("/mijoz", status_code=303)
    response.set_cookie(
        CUSTOMER_COOKIE, tokens["access_token"],
        max_age=ACCESS_TOKEN_EXPIRE_DAYS * 86400,
        httponly=True, samesite="lax", path="/mijoz",
    )
    return response


@router.post("/chiqish")
async def logout():
    response = RedirectResponse("/", status_code=303)
    response.delete_cookie(CUSTOMER_COOKIE, path="/mijoz")
    return response


# ---------- bosh sahifa ----------

@router.get("", response_class=HTMLResponse)
async def home_page(request: Request, control: AsyncSession = Depends(get_control_session)):
    account, redirect = await _require(request, control)
    if account is None:
        return redirect
    links = await mobile_service.links_for(control, account.id)
    counts = dict((await control.execute(
        select(CustomerOrder.status, func.count())
        .where(CustomerOrder.account_id == account.id)
        .group_by(CustomerOrder.status)
    )).all())
    recent = (await control.execute(
        select(CustomerOrder)
        .where(CustomerOrder.account_id == account.id)
        .order_by(CustomerOrder.id.desc())
        .limit(5)
    )).scalars().all()
    balance_rows = await _balances(control, account.id)
    balances = {tid: r["balance"] for tid, r in balance_rows.items() if r["balance"] is not None}
    favorites = (await control.execute(
        select(CustomerFavorite).where(CustomerFavorite.account_id == account.id)
    )).scalars().all()
    addresses = (await control.execute(
        select(CustomerAddress).where(
            CustomerAddress.account_id == account.id, CustomerAddress.status == "ACTIVE"
        ).order_by(CustomerAddress.id.desc())
    )).scalars().all()
    return _render(request, "home.html", account,
                   links=links, counts=counts, recent=recent,
                   tenant_names=_tenant_names(),
                   manager_tids=await _manager_tids(control, account.id),
                   balances=balances, balance_rows=balance_rows,
                   fav_count=len(favorites), addresses=addresses)


# ---------- balans va QR ----------

@router.get("/balans")
async def balance_page():
    """Balans endi profil sahifasining bo'limi — eski havolalar ishlayveradi."""
    return RedirectResponse(url="/mijoz/profil#balans", status_code=303)


@router.get("/qr")
async def qr_page():
    """QR kodi profil sahifasida (`#qr`); rasm `/mijoz/qr.svg` dan."""
    return RedirectResponse(url="/mijoz/profil#qr", status_code=303)


@router.get("/qr.svg")
async def qr_image(request: Request, control: AsyncSession = Depends(get_control_session)):
    """Imzolangan QR payload (`{"a": account_id}`, mobil bilan bir xil) SVG rasm sifatida."""
    account = await _account(request, control)
    if account is None:
        raise HTTPException(status_code=401, detail="Kirish talab qilinadi")
    payload = _qr_signer.dumps({"a": account.id})
    img = qrcode.make(payload, image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=2)
    return Response(img.to_string(), media_type="image/svg+xml",
                    headers={"Cache-Control": "no-store"})


# ---------- kompaniya katalogi va buyurtma ----------

@router.get("/kompaniya/{tid}", response_class=HTMLResponse)
async def company_page(
    tid: int,
    request: Request,
    control: AsyncSession = Depends(get_control_session),
):
    account, redirect = await _require(request, control)
    if account is None:
        return redirect
    link = await _active_link(control, account.id, tid)
    if link is None:
        return _redir("", err="Bu kompaniya sizning hisobingizga bog'lanmagan")
    tenant = await control.get(tenancy.Tenant, tid)
    if tenant is None or tenant.status != "active":
        return _redir("", err="Kompaniya topilmadi yoki faol emas")
    search = request.query_params.get("q", "").strip()
    category_id = request.query_params.get("cat", "").strip()
    only_fav = request.query_params.get("fav") == "1"
    cookie_key = f"mijoz_branch_{tid}"
    branch_param = request.query_params.get("branch", "").strip()
    has_choice = bool(branch_param) or cookie_key in request.cookies
    raw_branch = branch_param or request.cookies.get(cookie_key, "")
    branch_id = int(raw_branch) if raw_branch.isdigit() and int(raw_branch) > 0 else None
    async with tenancy.tenant_session(tid) as ts:
        branches = (await ts.execute(
            select(Branch).where(Branch.deleted_at.is_(None)).order_by(Branch.id)
        )).scalars().all()
        branch_ids = {b.id for b in branches}
        if branch_id is not None and branch_id not in branch_ids:
            branch_id = None
        if not has_choice and branches:
            # Tanlov yo'q: oxirgi QR biriktirilgan filial, bo'lmasa birinchi filial —
            # faqat filial narxlari bo'lsa ham katalog bo'sh qolmasin
            preferred = link.last_branch_id if link.last_branch_id in branch_ids else None
            branch_id = preferred or branches[0].id
        # Narx mobil ilova bilan bir xil: aksiya bo'lsa — chegirmali (buyurtma shundan), eski narx chizib ko'rsatiladi
        products, offers, _labels, categories, _more = await catalog_service.catalog_offers_page(
            ts, tid, search=search or None,
            category_id=int(category_id) if category_id.isdigit() else None,
            branch_id=branch_id,
        )
        prices = {pid: o.price for pid, o in offers.items()}
        old_prices = {pid: o.old_price for pid, o in offers.items() if o.discounted}
        balance = (await ts.execute(
            select(TenantCustomer.balance).where(
                TenantCustomer.id == link.customer_id,
                TenantCustomer.deleted_at.is_(None),
            )
        )).scalar_one_or_none()
    favorites = (await control.execute(
        select(CustomerFavorite).where(
            CustomerFavorite.account_id == account.id,
            CustomerFavorite.tenant_id == tid,
        )
    )).scalars().all()
    fav_exts = {f.product_external_id for f in favorites}
    if only_fav:
        products = [p for p in products if p.external_id in fav_exts]
    addresses = (await control.execute(
        select(CustomerAddress).where(
            CustomerAddress.account_id == account.id, CustomerAddress.status == "ACTIVE"
        ).order_by(CustomerAddress.id.desc())
    )).scalars().all()
    resp = _render(request, "company.html", account,
                   tid=tid, tenant=tenant, link=link,
                   products=products, prices=prices, old_prices=old_prices, categories=categories,
                   search=search, category_id=category_id,
                   role=link.role, balance=balance,
                   fav_exts=fav_exts, addresses=addresses, fav=only_fav,
                   branches=branches, branch_id=branch_id)
    # Tanlangan filial keyingi kirishlarda eslab qolinadi (0 — kompaniya narxi)
    resp.set_cookie(cookie_key, str(branch_id or 0), max_age=15552000,
                    httponly=True, samesite="lax")
    return resp


@router.post("/kompaniya/{tid}/buyurtma")
async def company_order(
    tid: int,
    request: Request,
    ext_ids: str = Form(""),
    qtys: str = Form(""),
    note: str = Form(""),
    address: str = Form(""),
    saved_address_id: str = Form(""),
    label: str = Form(""),
    save_address: str = Form(""),
    branch_id: str = Form(""),
    control: AsyncSession = Depends(get_control_session),
):
    account, redirect = await _require(request, control)
    if account is None:
        return redirect
    link = await _active_link(control, account.id, tid)
    if link is None:
        return _redir("", err="Bu kompaniya sizning hisobingizga bog'lanmagan")
    tenant = await control.get(tenancy.Tenant, tid)
    if tenant is None or tenant.status != "active":
        return _redir(f"/kompaniya/{tid}", err="Kompaniya topilmadi yoki faol emas")
    ext_list = [x.strip() for x in ext_ids.split(",") if x.strip()]
    qty_list = [x.strip() for x in qtys.split(",")]
    if not ext_list or len(ext_list) != len(qty_list):
        return _redir(f"/kompaniya/{tid}", err="Savat noto'g'ri — sahifani yangilab qayta urinib ko'ring")
    try:
        async with tenancy.tenant_session(tid) as ts:
            b_id: Optional[int] = int(branch_id) if branch_id.isdigit() and int(branch_id) > 0 else None
            if b_id is not None:
                ok_branch = (await ts.execute(
                    select(Branch.id).where(Branch.id == b_id, Branch.deleted_at.is_(None))
                )).scalar_one_or_none()
                if ok_branch is None:
                    return _redir(f"/kompaniya/{tid}", err="Filial topilmadi")
            rows = await catalog_service.build_order_items(
                ts, tid,
                [{"product_external_id": e, "quantity": q} for e, q in zip(ext_list, qty_list)],
                branch_id=b_id,
            )
    except HTTPException as e:
        return _redir(f"/kompaniya/{tid}", err=f"{e.detail[:140]}")
    # Manzil: saqlangan tanlangan bo'lsa u, bo'lmasa kiritilgan matn; «saqlash» belgilansa — saqlanadi
    address = address.strip()
    if saved_address_id.isdigit():
        saved = await control.get(CustomerAddress, int(saved_address_id))
        if saved is not None and saved.account_id == account.id and saved.status == "ACTIVE":
            address = saved.address
    if save_address and address:
        dup = (await control.execute(
            select(CustomerAddress.id).where(
                CustomerAddress.account_id == account.id,
                CustomerAddress.address == address,
                CustomerAddress.status == "ACTIVE",
            )
        )).scalar_one_or_none()
        if dup is None:
            control.add(CustomerAddress(
                account_id=account.id,
                label=label.strip() or address[:30],
                address=address,
            ))
    total = sum((row["amount"] for row in rows), Decimal("0"))
    order = CustomerOrder(
        account_id=account.id,
        tenant_id=tid,
        customer_id=link.customer_id,
        branch_id=b_id,
        total_amount=total,
        note=note.strip() or None,
        address=address or None,
    )
    control.add(order)
    await control.flush()
    for row in rows:
        control.add(CustomerOrderItem(order_id=order.id, **row))
    await control.commit()
    return _redir("/buyurtmalar", msg=f"Buyurtma №{order.id} qabul qilindi — kompaniya tasdiqlagach sizga xabar beramiz")


@router.post("/kompaniya/{tid}/sevimli")
async def toggle_favorite(
    tid: int,
    request: Request,
    product_external_id: str = Form(...),
    control: AsyncSession = Depends(get_control_session),
):
    account, redirect = await _require(request, control)
    if account is None:
        return redirect
    link = await _active_link(control, account.id, tid)
    if link is None:
        return _redir("", err="Bu kompaniya sizning hisobingizga bog'lanmagan")
    ext = product_external_id.strip()
    fav = (await control.execute(
        select(CustomerFavorite).where(
            CustomerFavorite.account_id == account.id,
            CustomerFavorite.tenant_id == tid,
            CustomerFavorite.product_external_id == ext,
        )
    )).scalar_one_or_none()
    if fav is not None:
        await control.delete(fav)
        msg = "Sevimlilardan olib tashlandi"
    else:
        control.add(CustomerFavorite(account_id=account.id, tenant_id=tid, product_external_id=ext))
        msg = "Sevimlilarga qo'shildi"
    await control.commit()
    return _redir(f"/kompaniya/{tid}", msg=msg)


# ---------- kashbek ----------

@router.get("/kashbek")
async def cashback_page():
    """Kashbek endi profil sahifasining bo'limi — eski havolalar ishlayveradi."""
    return RedirectResponse(url="/mijoz/profil#kashbek", status_code=303)


async def _cashback_rows(control: AsyncSession, account: CustomerAccount) -> list[dict]:
    """Kompaniya kesimida kashbek: bonus, oxirgi 30 harakat, faol qoidalar —
    profil sahifasining «Kashbek» bo'limi uchun. Bitta kompaniya bazasi xato
    bersa o'sha kompaniya tushib qoladi, sahifa ishlayveradi."""
    links = (await control.execute(
        select(CustomerCompanyLink).where(
            CustomerCompanyLink.account_id == account.id,
            CustomerCompanyLink.status == "ACTIVE",
        ).order_by(CustomerCompanyLink.id)
    )).scalars().all()
    rows: list[dict] = []
    for link in links:
        tenant = tenancy.cached_tenants().get(link.tenant_id)
        try:
            async with tenancy.tenant_session(link.tenant_id) as ts:
                customer = await ts.get(TenantCustomer, link.customer_id)
                if customer is None or customer.deleted_at is not None:
                    continue
                txs = (await ts.execute(
                    select(CustomerBonusTransaction)
                    .where(CustomerBonusTransaction.customer_id == link.customer_id)
                    .order_by(CustomerBonusTransaction.id.desc()).limit(30)
                )).scalars().all()
                rules = await cashback_active_rules(ts)
                from apps.cashback import expiry as bonus_expiry
                bonus_now, burning, expiry_pol = await bonus_expiry.usable(ts, customer)
        except Exception:  # noqa: BLE001 — bitta kompaniya xatosi sahifani yiqitmasin
            continue
        rows.append({
            "tenant_id": link.tenant_id,
            "company_name": tenant.name if tenant else f"#{link.tenant_id}",
            "bonus": bonus_now,
            # Keshbek muddati: qoida matni (muddatsiz bo'lsa None) va yaqin kuyishlar (sana bo'yicha)
            "expiry_label": bonus_expiry.describe(expiry_pol) if expiry_pol.active else None,
            "burning": burning[:3],
            "transactions": txs,
            "rules": rules,
        })
    return rows


# ---------- buyurtmalar tarixi ----------

@router.get("/buyurtmalar", response_class=HTMLResponse)
async def orders_page(request: Request, control: AsyncSession = Depends(get_control_session)):
    account, redirect = await _require(request, control)
    if account is None:
        return redirect
    orders = (await control.execute(
        select(CustomerOrder)
        .where(CustomerOrder.account_id == account.id)
        .order_by(CustomerOrder.id.desc())
        .limit(100)
    )).scalars().all()
    items_by_order: dict[int, list] = {}
    if orders:
        ids = [o.id for o in orders]
        items = (await control.execute(
            select(CustomerOrderItem)
            .where(CustomerOrderItem.order_id.in_(ids))
            .order_by(CustomerOrderItem.id)
        )).scalars().all()
        for item in items:
            items_by_order.setdefault(item.order_id, []).append(item)
    return _render(request, "orders.html", account,
                   orders=orders, items_by_order=items_by_order,
                   tenant_names=_tenant_names(),
                   branch_names=await _branch_names_for_orders(orders),
                   msg=request.query_params.get("msg"),
                   err=request.query_params.get("err"))


@router.post("/buyurtmalar/{order_id}/bekor")
async def orders_cancel(
    order_id: int,
    request: Request,
    control: AsyncSession = Depends(get_control_session),
):
    account, redirect = await _require(request, control)
    if account is None:
        return redirect
    order = await control.get(CustomerOrder, order_id)
    if order is None or order.account_id != account.id:
        return _redir("/buyurtmalar", err="Buyurtma topilmadi")
    if order.status != "NEW":
        return _redir("/buyurtmalar", err="Bu buyurtmani endi bekor qilib bo'lmaydi")
    order.status = "CANCELLED"
    await control.commit()
    return _redir("/buyurtmalar", msg=f"Buyurtma №{order.id} bekor qilindi")


@router.get("/buyurtma/{order_id}", response_class=HTMLResponse)
async def order_detail(
    order_id: int,
    request: Request,
    control: AsyncSession = Depends(get_control_session),
):
    account, redirect = await _require(request, control)
    if account is None:
        return redirect
    order = await control.get(CustomerOrder, order_id)
    if order is None or order.account_id != account.id:
        return _redir("/buyurtmalar", err="Buyurtma topilmadi")
    items = (await control.execute(
        select(CustomerOrderItem)
        .where(CustomerOrderItem.order_id == order.id)
        .order_by(CustomerOrderItem.id)
    )).scalars().all()
    courier_phone = None
    if order.courier_id:
        courier = await control.get(CustomerAccount, order.courier_id)
        courier_phone = courier.phone if courier else None
    return _render(request, "order_detail.html", account,
                   o=order, items=items, courier_phone=courier_phone,
                   tenant_names=_tenant_names(),
                   branch_names=await _branch_names_for_orders([order]))


@router.post("/buyurtmalar/{order_id}/qayta")
async def orders_reorder(
    order_id: int,
    request: Request,
    control: AsyncSession = Depends(get_control_session),
):
    account, redirect = await _require(request, control)
    if account is None:
        return redirect
    order = await control.get(CustomerOrder, order_id)
    if order is None or order.account_id != account.id:
        return _redir("/buyurtmalar", err="Buyurtma topilmadi")
    items = (await control.execute(
        select(CustomerOrderItem).where(CustomerOrderItem.order_id == order.id)
    )).scalars().all()
    if not items:
        return _redir("/buyurtmalar", err="Buyurtmada tovar yo'q")
    tid = order.tenant_id
    tenant = await control.get(tenancy.Tenant, tid)
    if tenant is None or tenant.status != "active":
        return _redir("/buyurtmalar", err="Kompaniya faol emas")
    try:
        async with tenancy.tenant_session(tid) as ts:
            rows = await catalog_service.build_order_items(ts, tid, [
                {"product_external_id": it.product_external_id, "quantity": it.quantity}
                for it in items
            ], branch_id=order.branch_id)
    except HTTPException as e:
        return _redir("/buyurtmalar", err=f"{e.detail[:140]}")
    total = sum((row["amount"] for row in rows), Decimal("0"))
    new_order = CustomerOrder(
        account_id=account.id,
        tenant_id=tid,
        customer_id=order.customer_id,
        branch_id=order.branch_id,
        total_amount=total,
        note=(order.note or f"Qayta buyurtma: №{order.id}"),
        address=order.address,
    )
    control.add(new_order)
    await control.flush()
    for row in rows:
        control.add(CustomerOrderItem(order_id=new_order.id, **row))
    await control.commit()
    return _redir("/buyurtmalar", msg=f"Qayta buyurtma №{new_order.id} yaratildi")


# ---------- manzillar ----------

@router.get("/manzillar", response_class=HTMLResponse)
async def addresses_page(
    request: Request,
    control: AsyncSession = Depends(get_control_session),
):
    account, redirect = await _require(request, control)
    if account is None:
        return redirect
    addresses = (await control.execute(
        select(CustomerAddress).where(
            CustomerAddress.account_id == account.id, CustomerAddress.status == "ACTIVE"
        ).order_by(CustomerAddress.id.desc())
    )).scalars().all()
    return _render(request, "addresses.html", account, addresses=addresses,
                   msg=request.query_params.get("msg"),
                   err=request.query_params.get("err"))


@router.post("/manzillar/qoshish")
async def addresses_add(
    request: Request,
    label: str = Form(""),
    address: str = Form(...),
    control: AsyncSession = Depends(get_control_session),
):
    account, redirect = await _require(request, control)
    if account is None:
        return redirect
    address = address.strip()
    if not address:
        return _redir("/manzillar", err="Manzil matni majburiy")
    control.add(CustomerAddress(
        account_id=account.id,
        label=label.strip() or address[:30],
        address=address,
    ))
    await control.commit()
    return _redir("/manzillar", msg="Manzil saqlandi")


@router.post("/manzillar/ochirish")
async def addresses_remove(
    request: Request,
    address_id: int = Form(...),
    control: AsyncSession = Depends(get_control_session),
):
    account, redirect = await _require(request, control)
    if account is None:
        return redirect
    row = await control.get(CustomerAddress, address_id)
    if row is None or row.account_id != account.id:
        return _redir("/manzillar", err="Manzil topilmadi")
    row.status = "REMOVED"
    await control.commit()
    return _redir("/manzillar", msg="Manzil o'chirildi")


# ---------- kuryer ----------

@router.get("/kuryer", response_class=HTMLResponse)
async def courier_page(request: Request, control: AsyncSession = Depends(get_control_session)):
    account, redirect = await _require(request, control)
    if account is None:
        return redirect
    if account.role != "COURIER":
        return _redir("", err="Bu bo'lim faqat kuryerlar uchun — rolni administrator belgilaydi")
    orders = (await control.execute(
        select(CustomerOrder)
        .where(
            CustomerOrder.status.in_(["COURIER", "DELIVERED"]),
            (CustomerOrder.courier_id == account.id)
            | (CustomerOrder.courier_id.is_(None) & (CustomerOrder.status == "COURIER")),
        )
        .order_by(CustomerOrder.id.desc())
        .limit(100)
    )).scalars().all()
    account_ids = {o.account_id for o in orders}
    phones = {a.id: a.phone for a in (await control.execute(
        select(CustomerAccount).where(CustomerAccount.id.in_(account_ids))
    )).scalars().all()} if account_ids else {}
    return _render(request, "courier.html", account,
                   orders=orders, phones=phones,
                   tenant_names=_tenant_names())


@router.post("/kuryer/{order_id}/holat")
async def courier_status(
    order_id: int,
    request: Request,
    status: str = Form(...),
    control: AsyncSession = Depends(get_control_session),
):
    account, redirect = await _require(request, control)
    if account is None:
        return redirect
    if account.role != "COURIER":
        return _redir("/kuryer", err="Bu bo'lim faqat kuryerlar uchun")
    if status not in ("COURIER", "DELIVERED"):
        return _redir("/kuryer", err="Holat noto'g'ri")
    order = await control.get(CustomerOrder, order_id)
    if order is None:
        return _redir("/kuryer", err="Yetkazib berish topilmadi")
    if order.courier_id is not None and order.courier_id != account.id:
        return _redir("/kuryer", err="Bu buyurtma boshqa kuryerga biriktirilgan")
    if order.courier_id is None:
        order.courier_id = account.id
    order.status = status
    await control.commit()
    label = "olindi" if status == "COURIER" else "yetkazildi"
    return _redir("/kuryer", msg=f"Buyurtma №{order.id} {label}")


# ---------- korporativ: xodimlar ----------

@router.get("/xodimlar", response_class=HTMLResponse)
async def employees_page(
    request: Request,
    tid: int = 0,
    control: AsyncSession = Depends(get_control_session),
):
    account, redirect = await _require(request, control)
    if account is None:
        return redirect
    if tid not in await _manager_tids(control, account.id):
        return _redir("", err="Bu bo'lim faqat korporativ rahbar/menejer uchun")
    tenant = await control.get(tenancy.Tenant, tid)
    links = (await control.execute(
        select(CustomerCompanyLink).where(
            CustomerCompanyLink.tenant_id == tid,
            CustomerCompanyLink.role.isnot(None),
        ).order_by(CustomerCompanyLink.id)
    )).scalars().all()
    account_ids = {l.account_id for l in links}
    phones = {a.id: a.phone for a in (await control.execute(
        select(CustomerAccount).where(CustomerAccount.id.in_(account_ids))
    )).scalars().all()} if account_ids else {}
    return _render(request, "employees.html", account,
                   tid=tid, tenant=tenant, links=links, phones=phones,
                   roles=EMPLOYEE_ROLES,
                   msg=request.query_params.get("msg"),
                   err=request.query_params.get("err"))


@router.post("/xodimlar/qoshish")
async def employees_add(
    request: Request,
    tid: int = Form(...),
    phone: str = Form(...),
    name: str = Form(...),
    role: str = Form(...),
    control: AsyncSession = Depends(get_control_session),
):
    account, redirect = await _require(request, control)
    if account is None:
        return redirect
    if tid not in await _manager_tids(control, account.id):
        return _redir("", err="Bu bo'lim faqat korporativ rahbar/menejer uchun")
    if role not in EMPLOYEE_ROLES:
        return _redir(f"/xodimlar?tid={tid}", err="Rol noto'g'ri")
    link = await _active_link(control, account.id, tid)
    if link is None:
        return _redir(f"/xodimlar?tid={tid}", err="Kompaniya hisobga bog'lanmagan")
    try:
        result = await mobile_service.add_employee(
            phone, name, role, tid,
            parent_customer_id=link.parent_customer_id or link.customer_id)
    except HTTPException as e:
        return _redir(f"/xodimlar?tid={tid}", err=f"{e.detail[:140]}")
    return _redir(f"/xodimlar?tid={tid}", msg=f"Xodim qo'shildi: {result['phone']}")


@router.post("/xodimlar/ochirish")
async def employees_remove(
    request: Request,
    tid: int = Form(...),
    account_id: int = Form(...),
    control: AsyncSession = Depends(get_control_session),
):
    account, redirect = await _require(request, control)
    if account is None:
        return redirect
    if tid not in await _manager_tids(control, account.id):
        return _redir("", err="Bu bo'lim faqat korporativ rahbar/menejer uchun")
    link = (await control.execute(
        select(CustomerCompanyLink).where(
            CustomerCompanyLink.tenant_id == tid,
            CustomerCompanyLink.account_id == account_id,
            CustomerCompanyLink.role.isnot(None),
        )
    )).scalar_one_or_none()
    if link is None:
        return _redir(f"/xodimlar?tid={tid}", err="Xodim topilmadi")
    link.status = "REMOVED"
    await control.commit()
    return _redir(f"/xodimlar?tid={tid}", msg="Xodim ro'yxatdan o'chirildi")


# ---------- korporativ: yetkazib beruvchilar ----------

@router.get("/yetkazib", response_class=HTMLResponse)
async def suppliers_page(
    request: Request,
    tid: int = 0,
    control: AsyncSession = Depends(get_control_session),
):
    account, redirect = await _require(request, control)
    if account is None:
        return redirect
    if tid not in await _manager_tids(control, account.id):
        return _redir("", err="Bu bo'lim faqat korporativ rahbar/menejer uchun")
    tenant = await control.get(tenancy.Tenant, tid)
    suppliers = (await control.execute(
        select(CustomerSupplier).where(
            CustomerSupplier.account_id == account.id,
            CustomerSupplier.tenant_id == tid,
            CustomerSupplier.status == "ACTIVE",
        ).order_by(CustomerSupplier.id.desc())
    )).scalars().all()
    return _render(request, "suppliers.html", account,
                   tid=tid, tenant=tenant, suppliers=suppliers,
                   msg=request.query_params.get("msg"),
                   err=request.query_params.get("err"))


@router.post("/yetkazib/qoshish")
async def suppliers_add(
    request: Request,
    tid: int = Form(...),
    name: str = Form(...),
    phone: str = Form(""),
    inn: str = Form(""),
    note: str = Form(""),
    control: AsyncSession = Depends(get_control_session),
):
    account, redirect = await _require(request, control)
    if account is None:
        return redirect
    if tid not in await _manager_tids(control, account.id):
        return _redir("", err="Bu bo'lim faqat korporativ rahbar/menejer uchun")
    if not name.strip():
        return _redir(f"/yetkazib?tid={tid}", err="Nomi majburiy")
    phone_norm = None
    if phone.strip():
        try:
            phone_norm = mobile_service.normalize_phone(phone)
        except HTTPException:
            return _redir(f"/yetkazib?tid={tid}", err="Telefon raqam noto'g'ri")
    control.add(CustomerSupplier(
        account_id=account.id, tenant_id=tid, name=name.strip(),
        phone=phone_norm, inn=inn.strip() or None, note=note.strip() or None,
    ))
    await control.commit()
    return _redir(f"/yetkazib?tid={tid}", msg="Yetkazib beruvchi qo'shildi")


@router.post("/yetkazib/ochirish")
async def suppliers_remove(
    request: Request,
    tid: int = Form(...),
    supplier_id: int = Form(...),
    control: AsyncSession = Depends(get_control_session),
):
    account, redirect = await _require(request, control)
    if account is None:
        return redirect
    if tid not in await _manager_tids(control, account.id):
        return _redir("", err="Bu bo'lim faqat korporativ rahbar/menejer uchun")
    supplier = await control.get(CustomerSupplier, supplier_id)
    if supplier is None or supplier.account_id != account.id or supplier.tenant_id != tid:
        return _redir(f"/yetkazib?tid={tid}", err="Yetkazib beruvchi topilmadi")
    supplier.status = "REMOVED"
    await control.commit()
    return _redir(f"/yetkazib?tid={tid}", msg="Yetkazib beruvchi o'chirildi")


# ---------- profil ----------

@router.get("/profil", response_class=HTMLResponse)
async def profile_page(request: Request, control: AsyncSession = Depends(get_control_session)):
    """Profil — bitta sahifada: balans (kompaniya kesimida, mobil `/mobile/balance`
    bilan bir xil manba), kashbek, QR kodi (`/mijoz/qr.svg`, 60 s), ism tahriri, hisob."""
    account, redirect = await _require(request, control)
    if account is None:
        return redirect
    balance_rows = await mobile_service.company_balances(control, account.id)
    cashback_rows = await _cashback_rows(control, account)
    return _render(request, "profile.html", account,
                   balance_rows=balance_rows, cashback_rows=cashback_rows,
                   qr_ttl=QR_TTL_SECONDS,
                   msg=request.query_params.get("msg"),
                   err=request.query_params.get("err"))


@router.get("/profil/avatar")
async def profile_avatar_image(request: Request, control: AsyncSession = Depends(get_control_session)):
    """Mijozning profil surati — veb-kabinet cookie sessiyasi bilan (WEBP, ETag/304)."""
    account = await _account(request, control)
    if account is None:
        raise HTTPException(status_code=401, detail="Kirish talab qilinadi")
    return await profile_photo.image(request, account)


@router.post("/profil/avatar")
async def profile_avatar_upload(
    request: Request,
    photo: Optional[UploadFile] = File(None),
    control: AsyncSession = Depends(get_control_session),
):
    account, redirect = await _require(request, control)
    if account is None:
        return redirect
    if photo is None or not getattr(photo, "filename", None):
        return _redir("/profil#hisob", err="Rasm faylini tanlang")
    try:
        data = await photo.read(user_avatar.MAX_BYTES + 1)
        if len(data) > user_avatar.MAX_BYTES:
            return _redir("/profil#hisob",
                          err=f"Profil surati juda katta — chegara {user_avatar.MAX_BYTES // (1024 * 1024)} MB")
        await profile_photo.store(account, data)
        await control.commit()
    except HTTPException as exc:
        await control.rollback()
        return _redir("/profil#hisob", err=str(exc.detail))
    except Exception:  # noqa: BLE001
        await control.rollback()
        return _redir("/profil#hisob", err="Profil surati yuklanmadi. Qayta urinib ko'ring.")
    finally:
        try:
            await photo.close()
        except Exception:  # noqa: BLE001
            pass
    return _redir("/profil#hisob", msg="Profil surati yangilandi")


@router.post("/profil/avatar/delete")
async def profile_avatar_delete(
    request: Request,
    control: AsyncSession = Depends(get_control_session),
):
    account, redirect = await _require(request, control)
    if account is None:
        return redirect
    try:
        await profile_photo.remove(account)
        await control.commit()
    except Exception:  # noqa: BLE001
        await control.rollback()
        return _redir("/profil#hisob", err="Profil surati o'chirilmadi. Qayta urinib ko'ring.")
    return _redir("/profil#hisob", msg="Profil surati o'chirildi")


@router.post("/profil")
async def profile_update(
    request: Request,
    name: str = Form(...),
    control: AsyncSession = Depends(get_control_session),
):
    account, redirect = await _require(request, control)
    if account is None:
        return redirect
    # Ism global — hamma kompaniyadagi mijoz qatorlariga ham tarqaladi
    await mobile_service.set_account_name(control, account, name)
    await control.commit()
    return _redir("/profil", msg="Profil yangilandi")
