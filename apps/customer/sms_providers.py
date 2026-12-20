"""SMS provayderlari — eski (`.env`) yo'l: `SMS_PROVIDER` = `xabarchi` (XABARCHI_API_KEY bilan) yoki `log` (test).

Asosiy yo'l endi `apps/sms/service.py` (admin paneldan boshqariladigan shlyuz: kompaniya kaliti yoki umumiy).
Bu modul zaxira: umumiy shlyuz sozlanmagan bo'lsa OTP shu orqali ketadi; startup'da env kalit umumiy shlyuzga
ko'chadi (`sms.service.bootstrap_from_env`). Kontrakt — Xabarchi hujjati: `POST /public/messages`, `X-API-Key`.
"""
from __future__ import annotations

import logging
import os
from abc import ABC, abstractmethod

log = logging.getLogger("customer.sms")

XABARCHI_API_KEY = os.getenv("XABARCHI_API_KEY", "").strip()
SMS_PROVIDER = os.getenv("SMS_PROVIDER", "xabarchi" if XABARCHI_API_KEY else "log").strip().lower()


class SmsProvider(ABC):
    """Bitta SMS yuborish kontrakti. Xato bo'lsa False — chaqiruvchi log yozadi."""
    @abstractmethod
    async def send(self, phone: str, text: str) -> bool: ...


class XabarchiProvider(SmsProvider):
    """https://xabarchiapp.uz/docs — `POST /public/messages`, `X-API-Key`, `to` — raqamlar massivi."""

    def __init__(self, api_key: str, base_url: str | None = None):
        self.api_key = api_key
        self.base_url = base_url

    async def send(self, phone: str, text: str) -> bool:
        from apps.sms import xabarchi

        try:
            await xabarchi.api_for(self.api_key, self.base_url).send([phone], text, priority="urgent")
        except xabarchi.XabarchiError as e:
            log.warning("Xabarchi SMS xatosi (%s): %s", e.code, e.message[:300])
            return False
        return True


class LogProvider(SmsProvider):
    """Provayder yo'q (test) — kodni faqat logga yozadi."""

    async def send(self, phone: str, text: str) -> bool:
        log.info("[SMS log] %s → %s", phone, text)
        return True


def get_provider() -> SmsProvider:
    if SMS_PROVIDER == "xabarchi" and XABARCHI_API_KEY:
        return XabarchiProvider(XABARCHI_API_KEY)
    return LogProvider()


def provider_configured() -> bool:
    return SMS_PROVIDER == "xabarchi" and bool(XABARCHI_API_KEY)
