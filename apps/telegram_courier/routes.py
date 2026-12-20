"""Telegram kuryer boti — webhook. Telegram shu manzilga yangilanish yuboradi; `secret` va
`X-Telegram-Bot-Api-Secret-Token` sarlavhasi bot yozuvidagi sir bilan tekshiriladi."""
from __future__ import annotations

from fastapi import APIRouter, Header, HTTPException, Request
from sqlalchemy import select

from apps.telegram_courier import service
from apps.telegram_courier.control_models import TelegramBot
from config import tenancy

router = APIRouter(prefix="/telegram/courier", tags=["Telegram Courier"])


@router.post("/{tenant_id}/webhook/{secret}", include_in_schema=True, summary="Telegram webhook (bot yangilanishlari)")
async def webhook(
    tenant_id: int, secret: str, request: Request,
    x_secret: str | None = Header(None, alias="X-Telegram-Bot-Api-Secret-Token"),
):
    """Kompaniya boti uchun Telegram chaqiradigan manzil (`setWebhook` admin paneldan). Boshqa manba — 404."""
    async with tenancy.control_session() as control:
        bot = (await control.execute(select(TelegramBot).where(TelegramBot.tenant_id == tenant_id))).scalar_one_or_none()
        if bot is None or not bot.webhook_secret or bot.webhook_secret != secret or (x_secret is not None and x_secret != bot.webhook_secret):
            raise HTTPException(status_code=404, detail="Not found")
        if bot.status != "RUNNING":
            return {"ok": True, "ignored": "stopped"}
    try:
        upd = await request.json()
    except Exception:  # noqa: BLE001
        raise HTTPException(status_code=400, detail="JSON kutilgan")
    if isinstance(upd, dict):
        await service.handle_update(tenant_id, upd)
    return {"ok": True}
