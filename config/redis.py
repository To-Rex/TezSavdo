import os
import json
from typing import Optional

from redis.asyncio import Redis
from dotenv import load_dotenv

load_dotenv()

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")

_redis: Optional[Redis] = None


async def get_redis() -> Optional[Redis]:
    global _redis
    if _redis is not None:
        return _redis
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
