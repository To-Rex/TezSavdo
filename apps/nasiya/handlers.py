"""Nasiya savdo API umumiy handlerlari — bitta mantiq, ikki kirish nuqtasi.

`/trade/api/nasiya/...` (panel cookie) va `/api/v1/trade/nasiya/...` (mobil JWT) bir xil biznes
amallarni bajaradi. Ilgari har bir endpoint ikkala faylda deyarli bir xil yozilgan edi
(`routes.py` va `api_routes.py`) — endi barcha mantiq shu yerda. Route modullarida faqat
manzil, autentifikatsiya dependency'si va OpenAPI uchun yupqa o'ramlar qoladi; shu sabab
tuzatish bir joyda qilinadi, xatti-harakat esa 100% avvalgidek qoladi.

`ctx` ikki ko'rinishda keladi:
  * panel — `TradeCtx` (atributlar: `user`, `branch_id`, `biz`, `company`);
  * mobil — `dict` (`user`, `branch_id`, `tenant`, `company`, …).

`_user` / `_branch_for_*` yordamchilari ikkalasini ham bir xil o'qiydi. Auth va kompaniya turi
tekshiruvi (`_nasiya_ctx` / `nasiya_api_ctx`) route modullarida qoladi — ularning javoblari
(303/401/404) ataylab har xil (panel cookie va mobil JWT oqimi).
"""
from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from apps.nasiya import service, tags as tag_store
from apps.nasiya.schemas import (
    InstallmentCreate,
    InstallmentPayIn,
    InstallmentPreviewIn,
    TagGenerateIn,
    TagUpdateIn,
    TagUploadIn,
    TariffIn,
)


# ------------------------------------------------------------------ kontekst yordamchilari
def _user(ctx: Any):
    return ctx["user"] if isinstance(ctx, dict) else ctx.user


def _user_id(ctx: Any):
    return getattr(_user(ctx), "id", None)


def _branch_for_preview(ctx: Any):
    """Panel: filial yoki xodim filiali. Mobil: token tanlagan filial."""
    if isinstance(ctx, dict):
        return ctx["branch_id"]
    return ctx.branch_id or ctx.user.branch_id


def _branch_for_options(ctx: Any):
    """Panel «yangi shartnoma» formasi uchun filial (mobilda bu endpoint yo'q)."""
    if isinstance(ctx, dict):
        return ctx["branch_id"]
    return ctx.user.branch_id


def require_write(ctx: Any) -> None:
    if not service.can_write(_user(ctx)):
        raise HTTPException(status_code=403, detail="Nasiya bo'yicha yozish huquqi yo'q")


async def commit_or_400(session: AsyncSession) -> None:
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=400, detail=f"Saqlashda xato: {str(exc.orig)[:250]}")


# ------------------------------------------------------------------ tariflar
async def tariff_list(session: AsyncSession, *, include_inactive: bool = False) -> JSONResponse:
    rows = await service.list_tariffs(session, include_inactive=include_inactive)
    return JSONResponse({"tariffs": [service.tariff_out(t) for t in rows]})


async def tariff_create(session: AsyncSession, payload: TariffIn, ctx: Any) -> JSONResponse:
    require_write(ctx)
    tariff = await service.save_tariff(session, payload.model_dump())
    await commit_or_400(session)
    return JSONResponse({"tariff": service.tariff_out(tariff)})


async def tariff_update(session: AsyncSession, tariff_id: int, payload: TariffIn,
                        ctx: Any) -> JSONResponse:
    require_write(ctx)
    tariff = await service.save_tariff(session, payload.model_dump(), tariff_id=tariff_id)
    await commit_or_400(session)
    return JSONResponse({"tariff": service.tariff_out(tariff)})


async def tariff_delete(session: AsyncSession, tariff_id: int, ctx: Any) -> JSONResponse:
    require_write(ctx)
    await service.deactivate_tariff(session, tariff_id)
    await commit_or_400(session)
    return JSONResponse({"ok": True})


# ------------------------------------------------------------------ shartnomalar
async def contract_list(session: AsyncSession, *, status: str = "", q: str = "",
                        page: int = 1) -> JSONResponse:
    return JSONResponse(await service.list_contracts(session, status=status, q=q, page=page))


async def contract_get(session: AsyncSession, contract_id: int) -> JSONResponse:
    data = await service.contract_detail(session, contract_id)
    if data is None:
        raise HTTPException(status_code=404, detail="Shartnoma topilmadi")
    return JSONResponse(data)


async def contract_create(session: AsyncSession, payload: InstallmentCreate,
                          ctx: Any) -> JSONResponse:
    require_write(ctx)
    user = _user(ctx)
    contract, created = await service.create_contract(
        session, payload.model_dump(), user, company_id=user.company_id)
    await commit_or_400(session)
    detail = await service.contract_detail(session, contract.id)
    return JSONResponse({"created": created, **detail})


async def contract_pay(session: AsyncSession, contract_id: int, payload: InstallmentPayIn,
                       ctx: Any) -> JSONResponse:
    require_write(ctx)
    user = _user(ctx)
    payment, _contract, _ = await service.receive_payment(
        session, contract_id, payload.model_dump(), user, company_id=user.company_id)
    await commit_or_400(session)
    detail = await service.contract_detail(session, contract_id)
    return JSONResponse({"payment": service.payment_out(payment), **detail})


# ------------------------------------------------------------------ yordamchi endpointlar
async def preview(session: AsyncSession, payload: InstallmentPreviewIn, ctx: Any) -> JSONResponse:
    user = _user(ctx)
    return JSONResponse(await service.preview_contract(
        session, payload.model_dump(), company_id=user.company_id,
        branch_id=_branch_for_preview(ctx)))


async def options(session: AsyncSession, ctx: Any) -> JSONResponse:
    user = _user(ctx)
    return JSONResponse(await service.options(
        session, company_id=user.company_id, branch_id=_branch_for_options(ctx)))


async def summary(session: AsyncSession) -> JSONResponse:
    return JSONResponse(await service.dashboard_stats(session))


# ------------------------------------------------------------------ tovar tamg'alari
async def tag_products(session: AsyncSession, *, q: str = "", page: int = 1,
                       per: int = 30) -> JSONResponse:
    return JSONResponse(await tag_store.product_summaries(session, q=q, page=page, per=per))


async def product_tags(session: AsyncSession, product_id: int, *, q: str = "", doc: str = "",
                       page: int = 1, per: int = 50) -> JSONResponse:
    return JSONResponse(await tag_store.list_tags(
        session, product_id, q=q, doc=doc, page=page, per=per))


async def tags_generate(session: AsyncSession, product_id: int, payload: TagGenerateIn,
                        ctx: Any) -> JSONResponse:
    require_write(ctx)
    data = await tag_store.generate_tags(
        session, product_id, count=payload.count, doc_id=payload.doc_id, user_id=_user_id(ctx))
    await commit_or_400(session)
    return JSONResponse(data)


async def tags_upload(session: AsyncSession, product_id: int, payload: TagUploadIn,
                      ctx: Any) -> JSONResponse:
    require_write(ctx)
    entries, parse_errors = tag_store.parse_tag_entries(
        text=payload.text, tags=payload.tags, codes=payload.codes,
        default_doc_id=payload.doc_id, default_imei1=payload.imei1,
        default_imei2=payload.imei2, default_created_at=payload.created_at)
    data = await tag_store.upload_tags(
        session, product_id, entries=entries, parse_errors=parse_errors, user_id=_user_id(ctx))
    await commit_or_400(session)
    return JSONResponse(data)


async def tags_post(session: AsyncSession, product_id: int, payload: TagUploadIn,
                    ctx: Any) -> JSONResponse:
    """Birlashgan endpoint: `count` berilsa — generatsiya, aks holda yuklash."""
    require_write(ctx)
    if payload.count is not None and not payload.text and not payload.tags and not payload.codes:
        data = await tag_store.generate_tags(
            session, product_id, count=payload.count, doc_id=payload.doc_id, user_id=_user_id(ctx))
    else:
        entries, parse_errors = tag_store.parse_tag_entries(
            text=payload.text, tags=payload.tags, codes=payload.codes,
            default_doc_id=payload.doc_id, default_imei1=payload.imei1,
            default_imei2=payload.imei2, default_created_at=payload.created_at)
        data = await tag_store.upload_tags(
            session, product_id, entries=entries, parse_errors=parse_errors, user_id=_user_id(ctx))
    await commit_or_400(session)
    return JSONResponse(data)


async def tag_update(session: AsyncSession, tag_id: int, payload: TagUpdateIn,
                     ctx: Any) -> JSONResponse:
    require_write(ctx)
    fields = payload.model_fields_set
    if not (fields & {"doc_id", "imei1", "imei2", "created_at"}):
        raise HTTPException(status_code=400, detail={
            "code": "TAG_DOC_ID_REQUIRED",
            "message": "doc_id, imei1, imei2 yoki created_at maydoni kerak", "details": {}})
    kwargs = {key: getattr(payload, key) for key in ("doc_id", "imei1", "imei2", "created_at")
              if key in fields}
    tag = await tag_store.update_tag(session, tag_id, **kwargs)
    await commit_or_400(session)
    return JSONResponse({"tag": tag_store.tag_out(tag)})


async def tag_delete(session: AsyncSession, tag_id: int, ctx: Any) -> JSONResponse:
    require_write(ctx)
    tag = await tag_store.delete_tag(session, tag_id)
    await commit_or_400(session)
    return JSONResponse({"ok": True, "id": tag.id})
