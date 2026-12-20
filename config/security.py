import os
import secrets
import asyncio
from datetime import datetime, timedelta, timezone
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from dotenv import load_dotenv

load_dotenv()

pwd_hasher = PasswordHasher(time_cost=2, memory_cost=32768, parallelism=2)

JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", "mxsoft-distr-jwt-secret-key-2026")
JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_DAYS = 30
REFRESH_TOKEN_EXPIRE_DAYS = 30


def get_password_hash(plain_password) -> str:
    return pwd_hasher.hash(plain_password)


def verify_password(plain_password, hashed_password) -> bool:
    try:
        return pwd_hasher.verify(hashed_password, plain_password)
    except VerifyMismatchError:
        return False


async def verify_password_async(plain_password, hashed_password) -> bool:
    return await asyncio.to_thread(verify_password, plain_password, hashed_password)


async def get_password_hash_async(plain_password) -> str:
    return await asyncio.to_thread(get_password_hash, plain_password)


def needs_rehash(hashed_password: str) -> bool:
    return pwd_hasher.check_needs_rehash(hashed_password)


def rehash_password(plain_password: str) -> str:
    return pwd_hasher.hash(plain_password)


def get_expiration_date(duration_seconds: int = 86400 * 30) -> datetime:
    return (datetime.now(tz=timezone.utc) + timedelta(seconds=duration_seconds)).replace(tzinfo=None)


def generate_access_token() -> str:
    return secrets.token_urlsafe(64)
