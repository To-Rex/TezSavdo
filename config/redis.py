import os
import json
from typing import Optional

from redis.asyncio import Redis
from dotenv import load_dotenv

load_dotenv()

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")

_redis: Optional[Redis] = None

# Sinov to'plami ishlayotgan bo'lsa (`MXS_TEST_POSTGRES_URL` — testlar shu belgi bilan ishga tushadi), masofadagi
# Redis'ga ULANMAYMIZ: ishlab chiquvchining `.env` ida ishlab chiqarish manzili turishi mumkin va sinov sessiya
# keshiga yozib, haqiqiy foydalanuvchilarga ta'sir qilardi. Sinovda kesh kerak bo'lsa — lokal Redis beriladi.
_TESTING = bool(os.getenv("MXS_TEST_POSTGRES_URL", "").strip())


def _is_local(url: str) -> bool:
    host = url.split("://", 1)[-1].split("@")[-1].split(":")[0].split("/")[0]
    return host in ("localhost", "127.0.0.1", "::1", "")


def redis_allowed() -> bool:
    """Sinov paytida masofadagi Redis — taqiqlanadi (lokal yoki bo'sh manzil — ruxsat)."""
    return not (_TESTING and not _is_local(REDIS_URL))


async def get_redis() -> Optional[Redis]:
    global _redis
    if _redis is not None:
        return _redis
    if not redis_allowed():
        return None
    try:
        _redis = Redis.from_url(REDIS_URL, decode_responses=True, socket_connect_timeout=1)
        return _redis
    except Exception:
        return None


async def close_redis():
    global _redis
    if _redis is not None:
        await _redis.aclose()
        _redis = None


async def cache_get(key: str) -> Optional[dict]:
    r = await get_redis()
    if r is None:
        return None
    try:
        data = await r.get(key)
        if data:
            return json.loads(data)
    except Exception:
        pass
    return None


async def cache_set(key: str, value: dict, ttl: int = 300) -> bool:
    r = await get_redis()
    if r is None:
        return False
    try:
        await r.set(key, json.dumps(value), ex=ttl)
        return True
    except Exception:
        return False


async def cache_set_multi(kv_pairs: dict[str, dict], ttl: int = 300) -> bool:
    r = await get_redis()
    if r is None:
        return False
    try:
        async with r.pipeline(transaction=False) as pipe:
            for k, v in kv_pairs.items():
                pipe.set(k, json.dumps(v), ex=ttl)
            await pipe.execute()
        return True
    except Exception:
        return False


async def cache_delete(*keys: str):
    r = await get_redis()
    if r is None:
        return
    try:
        await r.delete(*keys)
    except Exception:
        pass


async def rate_limit_check(key: str, max_requests: int, window_seconds: int) -> bool:
    r = await get_redis()
    if r is None:
        return True
    try:
        current = await r.get(key)
        if current is None:
            await r.set(key, 1, ex=window_seconds)
            return True
        count = int(current)
        if count >= max_requests:
            return False
        await r.incr(key)
        return True
    except Exception:
        return True
