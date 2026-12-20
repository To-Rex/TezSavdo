"""Nasiya savdo mobil API — `/api/v1/trade/nasiya/...` (JWT, NASIYASAVDA).

Mavjud tashqi savdo mobil API (`/api/v1/trade/...`) qoidalari bilan bir xil:
JWT yoki API kalit, kompaniya turi NASIYASAVDA bo'lmasa 404.

JSON endpointlar — `apps/nasiya/handlers.py` dagi umumiy handlerlarning yupqa o'ramlari
(panel API `routes.py` ham o'sha handlerlarni chaqiradi).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from apps.company.business import NASIYASAVDA, normalize
from apps.nasiya import handlers
from apps.nasiya.schemas import (
    InstallmentCreate,
    InstallmentPayIn,
    InstallmentPreviewIn,
    TagGenerateIn,
    TagUpdateIn,
    TagUploadIn,
)
from apps.trade.api_routes import trade_api_ctx
from config.database import get_async_session

router = APIRouter(prefix="/trade/nasiya", tags=["Nasiya savdo (mobil)"])


def nasiya_api_ctx(ctx: dict = Depends(trade_api_ctx)) -> dict:
    tenant, company = ctx["tenant"], ctx["company"]
    if (normalize(getattr(tenant, "business_type", None)) != NASIYASAVDA
            and normalize(getattr(company, "business_type", None)) != NASIYASAVDA):
        raise HTTPException(status_code=404, detail="Bu kompaniyada «Nasiya savdo» API si yoqilmagan")
    return ctx


def _require_write(ctx: dict) -> None:
    handlers.require_write(ctx)


async def _commit_or_400(session: AsyncSession) -> None:
    await handlers.commit_or_400(session)


@router.get("/tariffs")
async def api_tariffs(ctx: dict = Depends(nasiya_api_ctx),
                      session: AsyncSession = Depends(get_async_session)):
    return await handlers.tariff_list(session)


@router.get("/summary")
async def api_summary(ctx: dict = Depends(nasiya_api_ctx),
                      session: AsyncSession = Depends(get_async_session)):
    return await handlers.summary(session)


@router.get("/contracts")
async def api_contracts(status: str = "", q: str = "", page: int = Query(1, ge=1),
                        ctx: dict = Depends(nasiya_api_ctx),
                        session: AsyncSession = Depends(get_async_session)):
    return await handlers.contract_list(session, status=status, q=q, page=page)


@router.get("/contracts/{contract_id}")
async def api_contract(contract_id: int, ctx: dict = Depends(nasiya_api_ctx),
                       session: AsyncSession = Depends(get_async_session)):
    return await handlers.contract_get(session, contract_id)


@router.post("/contracts")
async def api_contract_create(payload: InstallmentCreate, ctx: dict = Depends(nasiya_api_ctx),
                              session: AsyncSession = Depends(get_async_session)):
    return await handlers.contract_create(session, payload, ctx)


@router.post("/contracts/{contract_id}/pay")
async def api_contract_pay(contract_id: int, payload: InstallmentPayIn,
                           ctx: dict = Depends(nasiya_api_ctx),
                           session: AsyncSession = Depends(get_async_session)):
    return await handlers.contract_pay(session, contract_id, payload, ctx)


# ------------------------------------------------------------------ tovar tamg'alari
@router.get("/tags/products")
async def api_tag_products(q: str = "", page: int = Query(1, ge=1), per: int = Query(30, ge=1, le=100),
                           ctx: dict = Depends(nasiya_api_ctx),
                           session: AsyncSession = Depends(get_async_session)):
    return await handlers.tag_products(session, q=q, page=page, per=per)


@router.get("/products/{product_id}/tags")
async def api_product_tags(product_id: int, q: str = "", doc: str = "",
                           page: int = Query(1, ge=1), per: int = Query(50, ge=1, le=200),
                           ctx: dict = Depends(nasiya_api_ctx),
                           session: AsyncSession = Depends(get_async_session)):
    return await handlers.product_tags(session, product_id, q=q, doc=doc, page=page, per=per)


@router.post("/products/{product_id}/tags/generate")
async def api_product_tags_generate(product_id: int, payload: TagGenerateIn,
                                    ctx: dict = Depends(nasiya_api_ctx),
                                    session: AsyncSession = Depends(get_async_session)):
    return await handlers.tags_generate(session, product_id, payload, ctx)


@router.post("/products/{product_id}/tags/upload")
async def api_product_tags_upload(product_id: int, payload: TagUploadIn,
                                  ctx: dict = Depends(nasiya_api_ctx),
                                  session: AsyncSession = Depends(get_async_session)):
    return await handlers.tags_upload(session, product_id, payload, ctx)


@router.post("/products/{product_id}/tags")
async def api_product_tags_post(product_id: int, payload: TagUploadIn,
                                ctx: dict = Depends(nasiya_api_ctx),
                                session: AsyncSession = Depends(get_async_session)):
    """Qulay birlashgan endpoint: `count` berilsa — generatsiya, aks holda yuklash."""
    return await handlers.tags_post(session, product_id, payload, ctx)


@router.patch("/tags/{tag_id}")
@router.put("/tags/{tag_id}")
async def api_tag_update(tag_id: int, payload: TagUpdateIn,
                         ctx: dict = Depends(nasiya_api_ctx),
                         session: AsyncSession = Depends(get_async_session)):
    return await handlers.tag_update(session, tag_id, payload, ctx)


@router.delete("/tags/{tag_id}")
async def api_tag_delete(tag_id: int, ctx: dict = Depends(nasiya_api_ctx),
                         session: AsyncSession = Depends(get_async_session)):
    return await handlers.tag_delete(session, tag_id, ctx)


@router.post("/preview")
async def api_preview(payload: InstallmentPreviewIn, ctx: dict = Depends(nasiya_api_ctx),
                      session: AsyncSession = Depends(get_async_session)):
    return await handlers.preview(session, payload, ctx)
