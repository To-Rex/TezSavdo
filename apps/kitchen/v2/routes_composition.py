"""Kitchen v2 — tarkibi tanlanadigan taomlar (CR10, `docs/KITCHEN_V2.md` §6): konfiguratsiya va narxni oldindan hisoblash.

* `GET  /catalog/products/{id}/composition` — filial konfiguratsiyasi (guruhlar, variantlar, narxlar, reviziya);
* `PUT  /catalog/products/{id}/composition` — to'liq konfiguratsiyani yozish (`expected_version`, Idempotency-Key);
* `POST /menu/quote` — savat uchun (buyurtma ochmasdan) narx va tekshiruv; `POST /orders/{id}/quote-items` — buyurtma
  kontekstida xuddi shu. Quote HECH NARSA yozmaydi (buyurtma, qoldiq, ticket, chop, to'lov, sotuv).

Narx manbai bitta — mavjud katalog narxi (`effective_prices`: filial → kompaniya → umumiy); konfiguratsiyada faqat
FIXED variant narxi (masalan bepul sous). Menyu tarkibli taomni faqat `include_composite=true` bilan beradi — eski klient
uni oddiy taom deb noto'g'ri sotmasin.
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from apps.customer.catalog_service import effective_prices
from apps.kitchen.v2 import composition as C
from apps.kitchen.v2 import errors as E
from apps.kitchen.v2 import orders as O
from apps.kitchen.v2.routes_catalog import _product
from apps.kitchen.v2.schemas import CompositionPut, QuoteIn
from apps.kitchen.v2.transport import emit, idem_header_dep, idempotent, q3, resolve_ctx
from apps.user.di import get_current_user_by_token
from apps.user.models import User
from config.database import get_async_session

router = APIRouter(dependencies=[Depends(idem_header_dep)])


@router.get("/catalog/products/{product_id}/composition", summary="Tarkibli taom konfiguratsiyasi (CR10)")
async def get_composition(
    product_id: int,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """Konfiguratsiya yo'q — 404 COMPOSITION_NOT_FOUND (taom oddiy). Nofaol konfiguratsiya ham qaytadi (`is_active`)."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("catalog.read")
    await _product(session, ctx, product_id)
    cfg = await C.get_config(session, ctx.require_branch(), product_id)
    if cfg is None:
        raise E.not_found("Taomda tarkib konfiguratsiyasi yo'q", "COMPOSITION_NOT_FOUND")
    prices = await effective_prices(session, ctx.tenant_id, ctx.branch_id)
    return await C.config_out(session, cfg, prices)


@router.put("/catalog/products/{product_id}/composition", summary="Tarkibli taom konfiguratsiyasini yozish (CR10)")
async def put_composition(
    product_id: int, body: CompositionPut, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
):
    """To'liq konfiguratsiya: guruh / variant `id` bilan yangilanadi, yangisi qo'shiladi, ro'yxatda yo'q mavjudi nofaol
    bo'ladi (o'chirilmaydi). Yangi konfiguratsiya — `expected_version: 0`. Har yozuvda reviziya +1 — eski reviziya bilan
    yuborilgan buyurtma 409 CONFIGURATION_CHANGED oladi. Xatolar: 400 COMPOSITION_INVALID (`details.problems`),
    400/404 PRODUCT_NOT_FOUND, 409 VERSION_CONFLICT. Huquq `prices.manage` (narxga ta'sir qiladi)."""
    ctx = await resolve_ctx(session, user, body.branch_id)
    ctx.require("prices.manage")

    async def run(op):
        await _product(session, ctx, product_id)
        prices = await effective_prices(session, ctx.tenant_id, ctx.branch_id)
        cfg = await C.put_config(session, ctx, product_id, body, prices)
        emit(ctx, session, "catalog.changed", payload={"product_id": product_id, "composition": True,
                                                         "configuration_version": int(cfg.comp.version)})
        return 200, await C.config_out(session, cfg, prices)
    return await idempotent(request, session, ctx, body, run)


async def _quote(session: AsyncSession, ctx, body: QuoteIn) -> dict:
    branch_id = ctx.require_branch()
    await _product(session, ctx, body.product_id)
    cfg = await C.get_config(session, branch_id, body.product_id)
    if cfg is None or not cfg.comp.is_active:
        raise E.bad("COMPOSITION_NOT_FOUND", "Taom tarkibli emas — oddiy taom narxi menyuda", {"product_id": body.product_id})
    prices = await effective_prices(session, ctx.tenant_id, branch_id)
    qt = await C.quote(session, branch_id, cfg, q3(body.quantity), body.selections, prices)
    out = qt.out()
    if body.configuration_version is not None and int(body.configuration_version) != int(cfg.comp.version):
        out["errors"] = [{"code": "CONFIGURATION_CHANGED", "message": "Konfiguratsiya yangilangan — yangi reviziyani oling",
                          "configuration_version": int(cfg.comp.version)}, *out["errors"]]
        out["valid"] = False
    return out


@router.post("/menu/quote", summary="Tarkibli taom narxini oldindan hisoblash — savat (CR10)")
async def menu_quote(
    body: QuoteIn,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
):
    """Buyurtma ochmasdan (filial kontekstida). Javob: tarkiblar (nom, birlik, miqdor, birlik narxi, summa), asos narxi,
    porsiya va jami summa, reviziya, mavjudlik va `errors` (kod + muammoli guruh / variant). Hech narsa yozilmaydi —
    Idempotency-Key shart emas. Yuborishda narx va qoldiq qayta tekshiriladi."""
    ctx = await resolve_ctx(session, user, body.branch_id)
    ctx.require("catalog.read")
    return await _quote(session, ctx, body)


@router.post("/orders/{order_id}/quote-items", summary="Tarkibli taom narxini oldindan hisoblash — buyurtma (CR10)")
async def order_quote(
    order_id: int, body: QuoteIn,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """`/menu/quote` bilan bir xil, buyurtma filiali va ko'rinishi tekshiriladi. Buyurtmaga hech narsa yozilmaydi."""
    ctx = await resolve_ctx(session, user, branch_id if branch_id is not None else body.branch_id)
    ctx.require("orders.read")
    order = await O.get_order(session, ctx, order_id)
    O.assert_order_visible(ctx, order)
    return await _quote(session, ctx, body)
