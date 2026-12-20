"""Nasiya savdo paneli — `/trade/nasiya` va `/trade/api/nasiya/...` (Jinja + JSON).

Faqat NASIYASAVDA kompaniyalarida ochiladi; boshqa turda 404 (Distribution,
Retail va boshqa modullarga ta'sir yo'q). Panel cookie'si `trade_ctx` orqali.

JSON endpointlar — `apps/nasiya/handlers.py` dagi umumiy handlerlarning yupqa o'ramlari
(mobil API `api_routes.py` ham o'sha handlerlarni chaqiradi).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.ext.asyncio import AsyncSession

from apps.nasiya import handlers, service
from apps.nasiya.schemas import (
    InstallmentCreate,
    InstallmentPayIn,
    InstallmentPreviewIn,
    TagGenerateIn,
    TagUpdateIn,
    TagUploadIn,
    TariffIn,
)
from apps.trade.auth import TradeCtx, trade_ctx
from apps.trade.routes import _onec_ready, _render
from config.database import get_async_session

router = APIRouter(prefix="/trade", tags=["Nasiya savdo"])


def _nasiya_ctx(ctx: TradeCtx = Depends(trade_ctx)) -> TradeCtx:
    if not ctx.biz.get("is_nasiya"):
        raise HTTPException(status_code=404, detail="Bu kompaniyada «Nasiya savdo» moduli yoqilmagan")
    return ctx


def _require_write(ctx: TradeCtx) -> None:
    handlers.require_write(ctx)


async def _commit_or_400(session: AsyncSession) -> None:
    await handlers.commit_or_400(session)


@router.get("/nasiya", response_class=HTMLResponse)
async def nasiya_page(request: Request, ctx: TradeCtx = Depends(_nasiya_ctx),
                      session: AsyncSession = Depends(get_async_session)):
    stats = await service.dashboard_stats(session)
    return _render(
        request, "nasiya.html", ctx, active="nasiya", stats=stats,
        onec_ready=await _onec_ready(ctx.company), can_write=service.can_write(ctx.user),
    )


# ------------------------------------------------------------------ tariflar
@router.get("/api/nasiya/tariffs")
async def api_tariffs(include_inactive: bool = Query(False),
                      ctx: TradeCtx = Depends(_nasiya_ctx),
                      session: AsyncSession = Depends(get_async_session)):
    return await handlers.tariff_list(session, include_inactive=include_inactive)


@router.post("/api/nasiya/tariffs")
async def api_tariff_create(payload: TariffIn, ctx: TradeCtx = Depends(_nasiya_ctx),
                            session: AsyncSession = Depends(get_async_session)):
    return await handlers.tariff_create(session, payload, ctx)


@router.put("/api/nasiya/tariffs/{tariff_id}")
async def api_tariff_update(tariff_id: int, payload: TariffIn, ctx: TradeCtx = Depends(_nasiya_ctx),
                            session: AsyncSession = Depends(get_async_session)):
    return await handlers.tariff_update(session, tariff_id, payload, ctx)


@router.delete("/api/nasiya/tariffs/{tariff_id}")
async def api_tariff_delete(tariff_id: int, ctx: TradeCtx = Depends(_nasiya_ctx),
                            session: AsyncSession = Depends(get_async_session)):
    return await handlers.tariff_delete(session, tariff_id, ctx)


# ------------------------------------------------------------------ shartnomalar
@router.get("/api/nasiya/contracts")
async def api_contracts(status: str = "", q: str = "", page: int = Query(1, ge=1),
                        ctx: TradeCtx = Depends(_nasiya_ctx),
                        session: AsyncSession = Depends(get_async_session)):
    return await handlers.contract_list(session, status=status, q=q, page=page)


@router.get("/api/nasiya/contracts/{contract_id}")
async def api_contract_detail(contract_id: int, ctx: TradeCtx = Depends(_nasiya_ctx),
                              session: AsyncSession = Depends(get_async_session)):
    return await handlers.contract_get(session, contract_id)


@router.post("/api/nasiya/contracts")
async def api_contract_create(payload: InstallmentCreate, ctx: TradeCtx = Depends(_nasiya_ctx),
                              session: AsyncSession = Depends(get_async_session)):
    return await handlers.contract_create(session, payload, ctx)


@router.post("/api/nasiya/contracts/{contract_id}/pay")
async def api_contract_pay(contract_id: int, payload: InstallmentPayIn,
                           ctx: TradeCtx = Depends(_nasiya_ctx),
                           session: AsyncSession = Depends(get_async_session)):
    return await handlers.contract_pay(session, contract_id, payload, ctx)


# ------------------------------------------------------------------ yordamchi endpointlar
@router.post("/api/nasiya/preview")
async def api_preview(payload: InstallmentPreviewIn, ctx: TradeCtx = Depends(_nasiya_ctx),
                      session: AsyncSession = Depends(get_async_session)):
    return await handlers.preview(session, payload, ctx)


@router.get("/api/nasiya/options")
async def api_options(ctx: TradeCtx = Depends(_nasiya_ctx),
                      session: AsyncSession = Depends(get_async_session)):
    return await handlers.options(session, ctx)


# ------------------------------------------------------------------ tovar tamg'alari
@router.get("/api/nasiya/tags/products")
async def api_tag_products(q: str = "", page: int = Query(1, ge=1), per: int = Query(30, ge=1, le=100),
                           ctx: TradeCtx = Depends(_nasiya_ctx),
                           session: AsyncSession = Depends(get_async_session)):
    return await handlers.tag_products(session, q=q, page=page, per=per)


@router.get("/api/nasiya/products/{product_id}/tags")
async def api_product_tags(product_id: int, q: str = "", doc: str = "",
                           page: int = Query(1, ge=1), per: int = Query(50, ge=1, le=200),
                           ctx: TradeCtx = Depends(_nasiya_ctx),
                           session: AsyncSession = Depends(get_async_session)):
    return await handlers.product_tags(session, product_id, q=q, doc=doc, page=page, per=per)


@router.post("/api/nasiya/products/{product_id}/tags/generate")
async def api_product_tags_generate(product_id: int, payload: TagGenerateIn,
                                    ctx: TradeCtx = Depends(_nasiya_ctx),
                                    session: AsyncSession = Depends(get_async_session)):
    return await handlers.tags_generate(session, product_id, payload, ctx)


@router.post("/api/nasiya/products/{product_id}/tags/upload")
async def api_product_tags_upload(product_id: int, payload: TagUploadIn,
                                  ctx: TradeCtx = Depends(_nasiya_ctx),
                                  session: AsyncSession = Depends(get_async_session)):
    return await handlers.tags_upload(session, product_id, payload, ctx)


@router.post("/api/nasiya/products/{product_id}/tags")
async def api_product_tags_post(product_id: int, payload: TagUploadIn,
                                ctx: TradeCtx = Depends(_nasiya_ctx),
                                session: AsyncSession = Depends(get_async_session)):
    """Qulay birlashgan endpoint: `count` berilsa — generatsiya, aks holda yuklash."""
    return await handlers.tags_post(session, product_id, payload, ctx)


@router.patch("/api/nasiya/tags/{tag_id}")
@router.put("/api/nasiya/tags/{tag_id}")
async def api_tag_update(tag_id: int, payload: TagUpdateIn,
                         ctx: TradeCtx = Depends(_nasiya_ctx),
                         session: AsyncSession = Depends(get_async_session)):
    return await handlers.tag_update(session, tag_id, payload, ctx)


@router.delete("/api/nasiya/tags/{tag_id}")
async def api_tag_delete(tag_id: int, ctx: TradeCtx = Depends(_nasiya_ctx),
                         session: AsyncSession = Depends(get_async_session)):
    return await handlers.tag_delete(session, tag_id, ctx)


@router.get("/api/nasiya/summary")
async def api_summary(ctx: TradeCtx = Depends(_nasiya_ctx),
                      session: AsyncSession = Depends(get_async_session)):
    return await handlers.summary(session)
