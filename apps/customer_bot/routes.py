"""Telegram mijoz boti — API (`/api/v1/telegram/shop/...`).

* `POST /{tid}/webhook/{secret}` — Telegram yangilanishlari (sir yo'l va `X-Telegram-Bot-Api-Secret-Token` tekshiriladi).
* `POST /{bot_tid}/session` — do'kon ilovasi (Mini App) kirishi: Telegram `initData` imzosi tekshiriladi, foydalanuvchi
  shu bot orqali raqamini ulashgan bo'lsa mobil ilova bilan bir xil mijoz tokenlari beriladi. Ilova keyin oddiy
  `/api/v1/mobile/...` yo'llari bilan ishlaydi (katalog, savat, buyurtma, keshbek, profil — hammasi o'sha).
  Raqam ulashilgan, lekin kompaniya do'konda tasdiqlashni talab qiladi va kassa hali skanerlamagan — 403
  `CONFIRM_REQUIRED`: token berilmaydi, `error.details.qr_svg` da kassirga ko'rsatiladigan QR (60 soniya).
* `GET /qr.svg`, `GET /debts`, `GET /history` — mijoz tokeni bilan: kassa QR rasmi, ochiq qarzlar to'lash muddati
  bilan, xaridlar tarixi (kassadagi «Xaridlar tarixi» manbasidan).
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from apps.customer_bot import register, service, webapp
from apps.customer_bot.control_models import CustomerBot, CustomerBotLink
from config import tenancy

router = APIRouter(prefix="/telegram/shop", tags=["Telegram Shop"])


@router.post("/{tenant_id}/webhook/{secret}", summary="Telegram webhook (mijoz boti yangilanishlari)")
async def webhook(tenant_id: int, secret: str, request: Request,
                  x_secret: str | None = Header(None, alias="X-Telegram-Bot-Api-Secret-Token")):
    async with tenancy.control_session() as control:
        bot = (await control.execute(select(CustomerBot).where(CustomerBot.tenant_id == tenant_id))).scalar_one_or_none()
        if (not service.usable(bot) or not bot.webhook_secret or bot.webhook_secret != secret
                or (x_secret is not None and x_secret != bot.webhook_secret)):
            raise HTTPException(status_code=404, detail="Not found")
        if bot.status != "RUNNING":
            return {"ok": True, "ignored": "stopped"}
    try:
        upd = await request.json()
    except Exception:  # noqa: BLE001
        raise HTTPException(status_code=400, detail="JSON kutilgan")
    if isinstance(upd, dict):
        from apps.customer_bot.bot import handle_update
        await handle_update(tenant_id, upd)
    return {"ok": True}


class SessionRequest(BaseModel):
    init_data: str = Field(min_length=10, max_length=8192, description="`Telegram.WebApp.initData` — o'zgartirilmagan holda")
    tenant_id: Optional[int] = Field(None, description="Ishlatilmaydi (kompaniya — bot egasi); eski ilova nusxalari yuboradi")
    prompt: bool = Field(True, description="Raqam ulashilmagan bo'lsa chatga «Raqamni ulashish» tugmasi yuborilsinmi "
                                           "(ilova raqam ulashilgach natijani kutib qayta so'raganda — false)")


def _not_linked(bot: CustomerBot, msg: str = "Do'konga kirish uchun telefon raqamingizni ulashing", *,
                code: str = "NOT_LINKED") -> HTTPException:
    """Javobda (umumiy xato formati, `apps/base/errors.py`) kod `error.code` da, `error.details.bot` — bot nomi."""
    return HTTPException(status_code=403, detail={"code": code, "message": msg, "details": {"bot": bot.bot_username}})


async def _waiting_session(control, bot: CustomerBot, user: dict, waiting: CustomerBotLink) -> CustomerBotLink:
    """Ilovani do'konda tasdiq kutayotgan odam ochdi. Avval holat qayta tekshiriladi (kassa skanerlagan / kassir
    telefon bilan qo'shgan / qoida o'chirilgan bo'lsa chat shu yerda faollashadi va kirish davom etadi). Hali
    kutayotgan bo'lsa — 403 `CONFIRM_REQUIRED`: token YO'Q, `details.qr_svg` — kassa skanerlaydigan QR."""
    import qrcode
    import qrcode.image.svg

    from apps.customer import signup_confirm
    from apps.customer.mobile_routes import QR_TTL_SECONDS, _qr_signer
    from apps.customer_bot import bot as bot_module
    from apps.telegram_courier import api as tg

    ctx = bot_module.Ctx(control, service.api_of(bot), bot, int(user["id"]), user)
    try:
        joined = await bot_module.recheck_waiting(ctx, waiting)
    except tg.TelegramError as e:            # chat faollashdi, xush kelibsiz xabari ketmadi (bot bloklangan va h.k.)
        bot.last_error = e.description[:500]
        joined = None
    await control.commit()
    await control.refresh(waiting)
    if waiting.status == "ACTIVE":
        return waiting
    if joined is not None and joined.status == "BLOCKED":
        raise _not_linked(bot, "Hisobingiz faol emas — do'konga murojaat qiling", code="ACCOUNT_BLOCKED")
    if joined is not None and joined.status == "NOT_FOUND":      # ro'yxatdan o'tish yopildi — kutish tugadi
        waiting.status = "PENDING"
        await control.commit()
        raise _not_linked(bot, "Telefon raqamingiz mijozlar ro'yxatida yo'q — do'konga murojaat qiling")
    svg = qrcode.make(_qr_signer.dumps({"a": waiting.account_id}), image_factory=qrcode.image.svg.SvgPathImage,
                      box_size=10, border=2).to_string()
    raise HTTPException(status_code=403, detail={"code": signup_confirm.ERROR_CODE, "message": signup_confirm.MESSAGE, "details": {
        "bot": bot.bot_username, "company": await service.tenant_name(control, bot.tenant_id),
        "qr_svg": svg.decode("utf-8") if isinstance(svg, bytes) else str(svg), "expires_in": QR_TTL_SECONDS}})


async def _ask_contact(control, bot: CustomerBot, user: dict) -> None:
    """Raqam ulashilmagan: chatga «Raqamni ulashish» tugmasi (xatosi kirishni buzmaydi)."""
    try:
        from apps.customer_bot.bot import prompt_contact
        await prompt_contact(control, bot, user)
        await control.commit()
    except Exception as e:  # noqa: BLE001
        await control.rollback()
        print(f"[!] customer bot contact prompt (bot {bot.tenant_id}): {e}")


@router.post("/{bot_tid}/session", summary="Do'kon ilovasi (Mini App) kirishi — initData → mijoz tokenlari")
async def session(bot_tid: int, data: SessionRequest, request: Request):
    from apps.company.logo import public_base
    from apps.customer import mobile_service
    from apps.customer.control_models import CustomerAccount, CustomerCompanyLink
    from apps.customer.mobile_routes import _account_payload

    async with tenancy.control_session() as control:
        bot = await service.get_bot(control, bot_tid)
        if not service.usable(bot) or bot.status != "RUNNING":
            raise HTTPException(status_code=404, detail="Bot ishlamayapti")
        try:
            info = webapp.verify(data.init_data, service.token_of(bot))
        except webapp.InitDataError as e:
            raise HTTPException(status_code=401, detail={"code": "BAD_INIT_DATA", "message": str(e)})
        uid = int(info["user"]["id"])
        # Kompaniya — bot egasi; (kompaniya, chat) bo'yicha bitta bog'lanish
        link = (await control.execute(select(CustomerBotLink).where(
            CustomerBotLink.tenant_id == bot.tenant_id, CustomerBotLink.chat_id == uid,
            CustomerBotLink.status.in_(("ACTIVE", "BLOCKED")), CustomerBotLink.account_id.is_not(None)))).scalar_one_or_none()
        if link is None:
            waiting = (await control.execute(select(CustomerBotLink).where(
                CustomerBotLink.tenant_id == bot.tenant_id, CustomerBotLink.chat_id == uid, CustomerBotLink.status == "WAITING",
                CustomerBotLink.account_id.is_not(None), CustomerBotLink.phone.is_not(None)))).scalar_one_or_none()
            if waiting is not None:       # raqam ulashilgan, do'konda tasdiq kutilmoqda (yoki endi tasdiqlangan)
                link = await _waiting_session(control, bot, info["user"], waiting)
        if link is None:
            if data.prompt:               # `prompt: false` — ilova natijani kutyapti: faqat o'qish (bot kontaktni qayta ishlayotgan bo'lishi mumkin)
                await _ask_contact(control, bot, info["user"])
            raise _not_linked(bot)
        account = await control.get(CustomerAccount, link.account_id)
        if account is None or account.status != "ACTIVE":
            raise _not_linked(bot, "Hisobingiz faol emas — do'konga murojaat qiling", code="ACCOUNT_BLOCKED")
        company_link = (await control.execute(select(CustomerCompanyLink.id).where(
            CustomerCompanyLink.account_id == account.id, CustomerCompanyLink.tenant_id == link.tenant_id,
            CustomerCompanyLink.status == "ACTIVE").limit(1))).scalar_one_or_none()
        if company_link is None:
            if data.prompt:
                await _ask_contact(control, bot, info["user"])
            raise _not_linked(bot, "Do'kon bilan bog'lanish uzilgan — telefon raqamingizni qayta ulashing")
        link.last_seen_at = datetime.now()
        if link.status == "BLOCKED":
            link.status = "ACTIVE"
        await control.commit()
        base = public_base(request)
        companies = [c for c in await mobile_service.links_for(control, account.id, base) if c["tenant_id"] == bot.tenant_id]
        current = companies[0] if companies else None
        if current is None:
            raise _not_linked(bot, "Do'kon bilan bog'lanish uzilgan — telefon raqamingizni qayta ulashing")
        # Do'kon ko'rinishi: sukut do'kon bo'yicha (mini ilova keyin filial almashsa katalog javobidan yangilaydi)
        from apps.customer import catalog_service
        from apps.customer_bot import shop_views
        async with tenancy.tenant_session(bot.tenant_id) as ts:
            display_branch = await catalog_service.default_branch_id(ts, preferred=current.get("last_branch_id"))
            display = await shop_views.effective(ts, bot.tenant_id, display_branch)
        return {
            **mobile_service.account_tokens(account),
            "account": _account_payload(account),
            "company": current,
            "companies": companies,
            "bot": {"username": bot.bot_username},
            # Katalog kartasi / tovar sahifasida nima ko'rinadi (qo'shimcha; eski ilova o'qimaydi)
            "display": display,
            # Ism yaroqsiz (faqat raqam / emoji): Mini App ism kiritish sahifasini ko'rsatadi va
            # `PATCH /api/v1/mobile/profile` bilan to'g'rilaydi. `null` — ism joyida. Kirish TO'SILMAYDI.
            "name_problem": register.name_problem(account.name),
        }


async def _customer(authorization: Optional[str], tenant_id: int):
    """Mijoz tokeni + shu kompaniyaga faol bog'lanish → (hisob, bog'lanish)."""
    from apps.customer.mobile_routes import _linked
    async with tenancy.control_session() as control:
        account, link, _tenant = await _linked(control, authorization, tenant_id)
        return account, link


@router.get("/qr.svg", summary="Kassa uchun QR (rasm) — mijoz tokeni bilan")
async def qr_svg(authorization: Optional[str] = Header(default=None, alias="Authorization")):
    import qrcode
    import qrcode.image.svg

    from apps.customer.mobile_routes import QR_TTL_SECONDS, _qr_signer
    from apps.customer.mobile_service import account_by_token

    async with tenancy.control_session() as control:
        account = await account_by_token(control, authorization)
    img = qrcode.make(_qr_signer.dumps({"a": account.id}), image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=2)
    return Response(img.to_string(), media_type="image/svg+xml",
                    headers={"Cache-Control": "no-store", "X-QR-TTL": str(QR_TTL_SECONDS)})


@router.get("/debts", summary="Ochiq qarzlar (xarid kesimida) to'lash muddati bilan — mijoz tokeni")
async def debts(tenant_id: int, authorization: Optional[str] = Header(default=None, alias="Authorization")):
    from apps.customer import debt_due
    from apps.customer.models import Customer

    _account, link = await _customer(authorization, tenant_id)
    async with tenancy.tenant_session(tenant_id) as ts:
        customer = await ts.get(Customer, link.customer_id)
        if customer is None or customer.deleted_at is not None:
            raise HTTPException(status_code=404, detail="Mijoz topilmadi")
        rows = await debt_due.customer_debts(ts, customer)
        balance = float(customer.balance or 0)
    return {"tenant_id": tenant_id, "balance": balance, "debts": [{
        "sale_id": r.sale_id, "external_id": r.external_id, "sold_at": r.sold_at.isoformat() if r.sold_at else None,
        "issued": float(r.issued), "outstanding": float(r.outstanding), "due_date": r.due.isoformat() if r.due else None,
        "state": r.state, "label": r.label, "days_text": r.days_text, "comment": r.comment,
        "currency": r.currency} for r in rows]}                # qarz valyutasi (UZS — so'm): summalar shu valyutada


@router.get("/products", summary="Tovarlar 1C kodi bo'yicha (banner havolasi, qayta buyurtma) — katalog shaklida")
async def products_by_code(tenant_id: int, request: Request, codes: str = Query(..., max_length=4000),
                           branch_id: Optional[int] = None,
                           authorization: Optional[str] = Header(default=None, alias="Authorization")):
    """Katalogdagi bilan bir xil narx (filial kaskadi + aksiya) va shakl (`catalog_item`); narxi yo'q yoki nofaol tovar
    qaytmaydi. Kodlar vergul bilan, 100 tagacha."""
    from apps.company.logo import public_base
    from apps.customer import catalog_service, promo_pricing
    from apps.customer.mobile_routes import catalog_item
    from apps.product.models import Brand, Category, Product

    _account, link = await _customer(authorization, tenant_id)
    wanted = [c.strip() for c in codes.split(",") if c.strip()][:100]
    if not wanted:
        return {"products": []}
    async with tenancy.tenant_session(tenant_id) as ts:
        fallback = False
        if branch_id is None:
            branch_id = await catalog_service.default_branch_id(ts, preferred=link.last_branch_id)
            fallback = branch_id is None
        prods = (await ts.execute(select(Product).where(Product.external_id.in_(wanted), Product.deleted_at.is_(None),
                                                        Product.is_active == True,  # noqa: E712
                                                        Product.is_bundle.is_(False)))).scalars().all()
        detailed = await catalog_service.effective_prices_detailed(ts, tenant_id, branch_id, fallback_any_branch=fallback)
        offers, labels = await promo_pricing.offers_for(ts, tenant_id, branch_id, {p.id: detailed[p.id] for p in prods if p.id in detailed})
        cats = {c.id: c.name for c in (await ts.execute(select(Category).where(
            Category.id.in_({p.category_id for p in prods if p.category_id} or {-1})))).scalars().all()}
        from apps.product import gallery as product_gallery
        galleries = await product_gallery.safe_for_products(ts, [p.id for p in prods])
        from apps.customer_bot import shop_views
        display = await shop_views.effective(ts, tenant_id, branch_id)
        brand_ids = {p.brand_id for p in prods if p.brand_id}
        brand_rows = (await ts.execute(select(Brand).where(Brand.id.in_(brand_ids)))).scalars().all() if brand_ids else []
        brands = {b.id: b.name for b in brand_rows}
    base = public_base(request)
    from apps.product import brand_images as brand_img_mod
    brand_imgs = {
        b.id: brand_img_mod.image_url(tenant_id, b.id, getattr(b, "image_updated_at", None), base)
        for b in brand_rows if getattr(b, "image_updated_at", None)
    }
    order = {code: i for i, code in enumerate(wanted)}
    return {"branch_id": branch_id, "display": display,
            "products": [catalog_item(tenant_id, p, offers[p.id], labels.get(p.id, []), cats, base,
                                      galleries.get(p.id), brand_names=brands, brand_image_urls=brand_imgs,
                                      detailed=True)
                         for p in sorted(prods, key=lambda p: order.get(p.external_id, 10**6)) if p.id in offers]}


@router.get("/history", summary="Xaridlar tarixi (sotuv, qaytarish, qarz to'lovi) — mijoz tokeni")
async def history(tenant_id: int, skip: int = Query(0, ge=0, le=5000), limit: int = Query(20, ge=1, le=50),
                  authorization: Optional[str] = Header(default=None, alias="Authorization")):
    from apps.branch.models import Branch
    from apps.customer.history import KINDS, customer_history
    from apps.product.models import Product
    from apps.sale.models import Sale

    _account, link = await _customer(authorization, tenant_id)
    async with tenancy.tenant_session(tenant_id) as ts:
        entries = await customer_history(ts, link.customer_id, kinds=set(KINDS), skip=skip, limit=limit + 1)
        has_more = len(entries) > limit
        entries = entries[:limit]
        pids = {i.product_id for e in entries for i in e.items}
        names = dict((await ts.execute(select(Product.id, Product.name).where(Product.id.in_(pids)))).all()) if pids else {}
        sale_ids = {e.id for e in entries if e.kind == "SALE"}
        branch_of = dict((await ts.execute(select(Sale.id, Sale.branch_id).where(Sale.id.in_(sale_ids)))).all()) if sale_ids else {}
        bnames = dict((await ts.execute(select(Branch.id, Branch.name).where(Branch.id.in_(set(branch_of.values()) - {None}))))
                      .all()) if branch_of else {}
    out = []
    for e in entries:
        out.append({"kind": e.kind, "id": e.id, "external_id": e.external_id, "at": e.at.isoformat() if e.at else None,
                    "total_amount": float(e.total_amount), "debt_amount": float(e.debt_amount), "paid_amount": float(e.paid_amount),
                    "status": e.status, "note": e.note, "payment_type": e.payment_type,
                    "branch_name": bnames.get(branch_of.get(e.id)) if e.kind == "SALE" else None,
                    "items": [{"name": names.get(i.product_id) or (i.product_external_id or "Tovar"), "quantity": float(i.quantity),
                               "price": float(i.price), "amount": float(i.amount), "returned_quantity": float(i.returned_quantity or 0)}
                              for i in e.items]})
    return {"tenant_id": tenant_id, "entries": out, "has_more": has_more, "next_skip": skip + len(out)}
