"""API kalit xizmati: yaratish, tekshirish, shifrlangan saqlash.

Xom kalit server siri bilan shifrlanib saqlanadi (`key_enc`) — admin panelda
ro'yxatdan nusxalash uchun qayta ochish mumkin; kirishda tekshirish esa
hash (`key_hash`) bo'yicha — tez va qulay.
"""
from __future__ import annotations

import base64
import hashlib
from datetime import datetime
from typing import Optional

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from config.security import JWT_SECRET_KEY

from .control_models import ApiKey, PREFIX, generate_key, hash_key


def _fernet() -> Fernet:
    key = hashlib.sha256(JWT_SECRET_KEY.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt_key(raw: str) -> str:
    return _fernet().encrypt(raw.strip().encode()).decode()


def decrypt_key(enc: str) -> str:
    return _fernet().decrypt(enc.encode()).decode()


def reveal_key(key: ApiKey) -> Optional[str]:
    """Shifrlangan kalitni ochadi; eski yozuvda yo'q bo'lsa — None."""
    if not key.key_enc:
        return None
    try:
        return decrypt_key(key.key_enc)
    except (InvalidToken, ValueError):
        return None


async def authenticate(control: AsyncSession, raw: str) -> Optional[ApiKey]:
    """Xom kalitni tekshiradi: bor, faol, muddati o'tmagan — qaytaradi; aks holda None."""
    raw = (raw or "").strip()
    if not raw.startswith(PREFIX):
        return None
    key = (await control.execute(
        select(ApiKey).where(ApiKey.key_hash == hash_key(raw))
    )).scalar_one_or_none()
    if key is None or key.status != "ACTIVE":
        return None
    if key.expires_at is not None and key.expires_at < datetime.now():
        return None
    return key


SANDBOX_PREFIX = PREFIX + "test_"      # sinov kaliti: `mx1c_test_…` — `api_keys.prefix` (birinchi 10 belgi) aynan shu


def is_sandbox(key) -> bool:
    """Sinov kaliti: hech narsa yoza olmaydi (INTEGRATOR roli bilan ishlaydi; 1C so'rovlari — faqat sinov rejimida).
    Belgi kalitning o'zida (`mx1c_test_…`) — jadvalga ustun qo'shilmagan, mavjud kalitlar o'zgarmaydi."""
    return str(getattr(key, "prefix", "") or "").startswith(SANDBOX_PREFIX)


async def create_key(
    control: AsyncSession,
    *,
    name: str,
    company_id: int,
    expires_at: Optional[datetime] = None,
    created_by: Optional[str] = None,
    sandbox: bool = False,
) -> tuple[ApiKey, str]:
    """Yangi kalit. Xom kalit shifrlangan holda saqlanadi va qaytariladi. `sandbox` — sinov kaliti (`mx1c_test_…`)."""
    raw = generate_key()
    if sandbox:
        raw = SANDBOX_PREFIX + raw[len(PREFIX):]
    key = ApiKey(
        name=name.strip(),
        key_hash=hash_key(raw),
        key_enc=encrypt_key(raw),
        prefix=raw[:10],
        company_id=company_id,
        expires_at=expires_at,
        created_by=created_by,
    )
    control.add(key)
    await control.commit()
    await control.refresh(key)
    return key, raw
