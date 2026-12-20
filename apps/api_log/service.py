"""API loglari — halqa bufer (ring buffer) + alohida 3 kunlik xatolar ombori.

Nega bazaga emas: log yozuvi so'rovni sekinlashtirmasligi va baza
shishmasligi kerak. Yozish O(1) va fon vazifasida bajariladi, bufer esa
belgilangan uzunlikda kesib turiladi.

Ikki alohida oqim:
  * **Umumiy API loglari** (`api:logs`) — oxirgi 1500 tagacha so'rov (standart 24 soat TTL);
  * **Xatolar logi** (`api:error_logs`) — alohida saqlanadi, 3 kungacha (72 soat) turadi,
    oddiy so'rovlar ko'payib ketsa ham xatolar siqib chiqarilmaydi.

Ikki saqlash joyi:
  * **Redis** bor bo'lsa — `LPUSH` + `LTRIM` + TTL. Loglar barcha
    worker'lar uchun umumiy bo'ladi va qayta ishga tushirishdan omon qoladi;
  * Redis bo'lmasa — **jarayon xotirasidagi** halqa bufer. Shu tufayli
    panel Redis'siz muhitda ham ishlaydi (faqat shu jarayon loglari
    ko'rinadi va qayta ishga tushganda tozalanadi).

Redis xato bersa bir daqiqaga xotiraga o'tiladi va keyin yana uriniladi,
shuning uchun har so'rovda uzilgan Redis'ni kutib turmaymiz.
"""

import json
import os
import time
import uuid
from collections import deque
from urllib.parse import urlsplit

from config.redis import get_redis

LOG_KEY = "api:logs"
ERROR_LOG_KEY = "api:error_logs"

# Redis bo'lmasa — jarayon ichidagi halqa buferlar.
_MEMORY: deque = deque(maxlen=5000)
_ERROR_MEMORY: deque = deque(maxlen=5000)
_redis_ok: bool = True          # oxirgi urinish muvaffaqiyatlimi
_redis_retry_at: float = 0.0    # qachon qayta urinib ko'ramiz
_LAST_SEQ_ID: int = 0
_WRITTEN_COUNT: int = 0
REDIS_RETRY_SECONDS = 60.0

# Maxfiy ma'lumot logga tushmasin
_SECRET_HEADERS = {"authorization", "cookie", "set-cookie", "x-api-key"}
_SECRET_FIELDS = {
    "password", "user_1c_password", "access_token", "refresh_token",
    "secret_key", "asl_belgi_token", "token",
}
_REDACTED = "***"

DEFAULT_MAX_ENTRIES = 1500
DEFAULT_ERROR_MAX_ENTRIES = 1500
DEFAULT_TTL_SECONDS = 86400          # 24 soat
DEFAULT_ERROR_TTL_SECONDS = 259200   # 3 kun (72 soat)
DEFAULT_BODY_LIMIT = 32768           # 32 KB


def enabled() -> bool:
    return os.getenv("API_LOG_ENABLED", "true").strip().lower() not in ("0", "false", "no")


def max_entries() -> int:
    try:
        return max(50, min(int(os.getenv("API_LOG_MAX", str(DEFAULT_MAX_ENTRIES))), 5000))
    except ValueError:
        return DEFAULT_MAX_ENTRIES


def error_max_entries() -> int:
    try:
        return max(50, min(int(os.getenv("API_ERROR_LOG_MAX", str(DEFAULT_ERROR_MAX_ENTRIES))), 5000))
    except ValueError:
        return DEFAULT_ERROR_MAX_ENTRIES


def ttl_seconds() -> int:
    try:
        return max(300, int(os.getenv("API_LOG_TTL", str(DEFAULT_TTL_SECONDS))))
    except ValueError:
        return DEFAULT_TTL_SECONDS


def error_ttl_seconds() -> int:
    try:
        return max(3600, int(os.getenv("API_ERROR_LOG_TTL", str(DEFAULT_ERROR_TTL_SECONDS))))
    except ValueError:
        return DEFAULT_ERROR_TTL_SECONDS


def body_limit() -> int:
    try:
        return max(256, min(int(os.getenv("API_LOG_BODY_LIMIT", str(DEFAULT_BODY_LIMIT))), 262144))
    except ValueError:
        return DEFAULT_BODY_LIMIT


def redact_headers(headers) -> dict:
    out = {}
    for k, v in (headers or {}).items():
        out[k] = _REDACTED if k.lower() in _SECRET_HEADERS else v
    return out


def clip_body(raw) -> str | None:
    """Tanani matnga aylantiradi, maxfiy maydonlarni yashiradi va kesadi."""
    if raw is None:
        return None
    if isinstance(raw, (bytes, bytearray)):
        if len(raw) == 0:
            return None
        try:
            text = raw.decode("utf-8", errors="replace")
        except Exception:
            return f"<binary {len(raw)} bayt>"
    elif isinstance(raw, str):
        if raw == "":
            return None
        text = raw
    else:
        try:
            text = json.dumps(raw, ensure_ascii=False)
        except Exception:
            text = str(raw)

    # JSON bo'lsa maxfiy maydonlarni yashiramiz
    stripped = text.lstrip()
    if stripped[:1] in ("{", "["):
        try:
            text = json.dumps(_redact(json.loads(text)), ensure_ascii=False)
        except Exception:
            pass

    limit = body_limit()
    if len(text) > limit:
        return text[:limit] + f"... [{len(text)} bayt, qisqartirildi]"
    return text


def _redact(value):
    if isinstance(value, dict):
        return {
            k: (_REDACTED if k.lower() in _SECRET_FIELDS else _redact(v))
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_redact(v) for v in value]
    return value


def _redis_available() -> bool:
    """Redis yaqinda xato bergan bo'lsa bir muddat urinmaymiz (tez bo'lsin)."""
    return _redis_ok or time.time() >= _redis_retry_at


def _mark_redis(ok: bool) -> None:
    global _redis_ok, _redis_retry_at
    _redis_ok = ok
    if not ok:
        _redis_retry_at = time.time() + REDIS_RETRY_SECONDS


def is_error(entry: dict) -> bool:
    """Yozuv xato hisoblanadimi (4xx/5xx, tarmoq/istisno xatosi yoki status=None)."""
    if entry.get("error"):
        return True
    code = entry.get("status_code")
    if code is None:
        return True
    try:
        return int(code) >= 400
    except (TypeError, ValueError):
        return True


def _prune_error_memory(now: float | None = None) -> None:
    cutoff = (now if now is not None else time.time()) - error_ttl_seconds()
    while _ERROR_MEMORY and (_ERROR_MEMORY[-1].get("ts") or 0) < cutoff:
        _ERROR_MEMORY.pop()
    cap = error_max_entries()
    while len(_ERROR_MEMORY) > cap:
        _ERROR_MEMORY.pop()


def _remember(entry: dict) -> None:
    _MEMORY.appendleft(entry)
    cap = max_entries()
    while len(_MEMORY) > cap:
        _MEMORY.pop()


def _remember_error(entry: dict) -> None:
    _ERROR_MEMORY.appendleft(entry)
    _prune_error_memory(entry.get("ts"))


def extract_request_id(response_body, response_headers=None) -> str | None:
    """Javob sarlavhasi yoki yagona xato formatidan request_id ni ajratadi."""
    if response_headers:
        for k, v in response_headers.items():
            if k.lower() == "x-request-id" and v:
                return str(v)
    body = response_body
    if isinstance(body, (bytes, bytearray)):
        try:
            body = body.decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            return None
    if isinstance(body, str) and body.lstrip().startswith("{"):
        try:
            data = json.loads(body)
        except Exception:  # noqa: BLE001
            return None
        if isinstance(data, dict):
            err = data.get("error")
            if isinstance(err, dict) and err.get("request_id"):
                return str(err["request_id"])
            if data.get("request_id"):
                return str(data["request_id"])
    return None


def summarize(status_code, response_body, error=None) -> str | None:
    """Bir qatorlik xulosa: nima bo'ldi. Ro'yxatda va tafsilotda ko'rinadi.

    - 4xx/5xx: javobdagi o'zbekcha `message`/`detail`;
    - 200, lekin `errors[]` bo'sh emas (from-1c) yoki `success: false`;
    - /sync/pos: nechta element xato;
    - istisno: matni.
    """
    if error:
        return f"istisno: {str(error)[:200]}"
    body = response_body
    if isinstance(body, (bytes, bytearray)):
        try:
            body = body.decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            return None
    if not isinstance(body, str) or not body.lstrip().startswith("{"):
        return None
    try:
        data = json.loads(body)
    except Exception:  # noqa: BLE001
        return None
    if not isinstance(data, dict):
        return None
    if status_code is not None and status_code >= 400:
        msg = data.get("message") or data.get("detail")
        if isinstance(msg, dict):
            msg = msg.get("message") or json.dumps(msg, ensure_ascii=False)
        return str(msg)[:300] if msg else None
    if data.get("success") is False and data.get("error"):
        return f"1C xato: {str(data.get('error'))[:220]}"
    errs = data.get("errors")
    if isinstance(errs, list) and errs:
        first = errs[0] if isinstance(errs[0], str) else json.dumps(errs[0], ensure_ascii=False)
        return f"{len(errs)} ta xato: {first[:220]}" + (" …" if len(errs) > 1 else "")
    bad = [
        x for x in (data.get("sales") or []) + (data.get("returns") or [])
        if isinstance(x, dict) and x.get("status") == "error"
    ]
    if bad:
        return f"{len(bad)} ta element xato: {bad[0].get('external_id')}: {str(bad[0].get('error'))[:200]}"
    return None


async def _trim_expired_redis_errors(r) -> None:
    """Redis'dagi 3 kundan eski xatolarni oxiridan tozalaydi."""
    cutoff = time.time() - error_ttl_seconds()
    # Eng eski elementlardan bir nechtasini tekshirib, eskirgan bo'lsa olib tashlaymiz
    for _ in range(20):
        tail = await r.lindex(ERROR_LOG_KEY, -1)
        if not tail:
            break
        try:
            ts = json.loads(tail).get("ts") or 0
        except Exception:
            await r.rpop(ERROR_LOG_KEY)
            continue
        if ts < cutoff:
            await r.rpop(ERROR_LOG_KEY)
        else:
            break


def _next_seq_id(ts: float) -> int:
    """JS safe-integer (< 2^53) doirasida noyob o'suvchi butun ID."""
    global _LAST_SEQ_ID
    candidate = int(ts * 1000) * 1000
    if candidate <= _LAST_SEQ_ID:
        candidate = _LAST_SEQ_ID + 1
    _LAST_SEQ_ID = candidate
    return candidate


def written_count() -> int:
    return _WRITTEN_COUNT


async def push(entry: dict) -> None:
    """Log yozuvini umumiy buferga (1500 tagacha), xato bo'lsa alohida 3 kunlik
    xatolar omboriga ham qo'shadi. Xatolar yutiladi."""
    global _WRITTEN_COUNT
    if not enabled():
        return
    ts = entry.setdefault("ts", time.time())
    entry.setdefault("id", uuid.uuid4().hex[:12])
    entry.setdefault("seq_id", _next_seq_id(float(ts)))
    _WRITTEN_COUNT += 1
    if not entry.get("summary"):
        try:
            entry["summary"] = summarize(
                entry.get("status_code"),
                entry.get("response_body"),
                entry.get("error"),
            )
        except Exception:  # noqa: BLE001
            entry["summary"] = None
    if not entry.get("request_id"):
        try:
            entry["request_id"] = extract_request_id(
                entry.get("response_body"),
                entry.get("response_headers"),
            )
        except Exception:  # noqa: BLE001
            entry["request_id"] = None

    err_flag = is_error(entry)
    entry["is_error"] = err_flag

    if _redis_available():
        try:
            r = await get_redis()
            if r is not None:
                raw = json.dumps(entry, ensure_ascii=False)
                pipe = r.pipeline()
                pipe.lpush(LOG_KEY, raw)
                pipe.ltrim(LOG_KEY, 0, max_entries() - 1)
                pipe.expire(LOG_KEY, ttl_seconds())
                if err_flag:
                    pipe.lpush(ERROR_LOG_KEY, raw)
                    pipe.ltrim(ERROR_LOG_KEY, 0, error_max_entries() - 1)
                    pipe.expire(ERROR_LOG_KEY, error_ttl_seconds())
                await pipe.execute()
                if err_flag:
                    await _trim_expired_redis_errors(r)
                _mark_redis(True)
                return
        except Exception:
            _mark_redis(False)

    # Redis yo'q/xato — xotiradagi buferlarga yozamiz
    _remember(entry)
    if err_flag:
        _remember_error(entry)


async def storage_name() -> str:
    """Loglar qayerda turibdi — panelda ko'rsatish uchun."""
    return "Redis" if _redis_ok else "xotira (Redis yo'q)"


async def fetch(limit: int = 200) -> list[dict]:
    limit = max(1, limit)
    if _redis_available():
        try:
            r = await get_redis()
            if r is not None:
                rows = await r.lrange(LOG_KEY, 0, limit - 1)
                _mark_redis(True)
                out = []
                for row in rows:
                    try:
                        out.append(json.loads(row))
                    except Exception:
                        continue
                if out or not _MEMORY:
                    return out
        except Exception:
            _mark_redis(False)
    return list(_MEMORY)[:limit]


async def fetch_errors(limit: int | None = None) -> list[dict]:
    """Alohida saqlanayotgan oxirgi 3 kunlik xatolarni qaytaradi."""
    limit = max(1, limit if limit is not None else error_max_entries())
    cutoff = time.time() - error_ttl_seconds()
    if _redis_available():
        try:
            r = await get_redis()
            if r is not None:
                rows = await r.lrange(ERROR_LOG_KEY, 0, limit - 1)
                _mark_redis(True)
                out = []
                for row in rows:
                    try:
                        item = json.loads(row)
                    except Exception:
                        continue
                    if (item.get("ts") or 0) >= cutoff:
                        out.append(item)
                if out or not _ERROR_MEMORY:
                    return out
        except Exception:
            _mark_redis(False)
    _prune_error_memory()
    return [item for item in _ERROR_MEMORY if (item.get("ts") or 0) >= cutoff][:limit]


async def fetch_combined() -> list[dict]:
    """Umumiy 1500 ta log + alohida 3 kunlik xatolarni birlashtirib (takrorsiz) qaytaradi."""
    general = await fetch(limit=max_entries())
    errors = await fetch_errors(limit=error_max_entries())
    seen: set[str] = set()
    out: list[dict] = []
    for row in general + errors:
        key = str(row.get("id") or row.get("seq_id") or id(row))
        if key in seen:
            continue
        seen.add(key)
        out.append(row)
    out.sort(key=lambda r: r.get("ts") or 0, reverse=True)
    return out


async def get_by_id(log_id: str | int) -> dict | None:
    """Log yozuvini hex ID yoki raqamli seq_id bo'yicha topadi."""
    if log_id is None or str(log_id) == "":
        return None
    target = str(log_id)
    for row in await fetch(limit=max_entries()):
        if str(row.get("id")) == target or str(row.get("seq_id")) == target:
            return row
    for row in await fetch_errors(limit=error_max_entries()):
        if str(row.get("id")) == target or str(row.get("seq_id")) == target:
            return row
    return None


async def delete_matching(predicate, *, scope: str = "all") -> int:
    """Shartga mos loglarni xotira va Redis'dan o'chiradi, o'chirilganlar sonini qaytaradi."""
    scope = (scope or "all").lower()
    do_logs = scope in ("all", "logs")
    do_errs = scope in ("all", "errors")
    removed_ids: set[str] = set()

    if do_logs:
        kept = []
        for row in _MEMORY:
            if predicate(row):
                removed_ids.add(str(row.get("id") or row.get("seq_id")))
            else:
                kept.append(row)
        _MEMORY.clear()
        _MEMORY.extend(kept)

    if do_errs:
        kept_err = []
        for row in _ERROR_MEMORY:
            if predicate(row):
                removed_ids.add(str(row.get("id") or row.get("seq_id")))
            else:
                kept_err.append(row)
        _ERROR_MEMORY.clear()
        _ERROR_MEMORY.extend(kept_err)

    if _redis_available():
        try:
            r = await get_redis()
            if r is not None:
                for key, active, ttl in (
                    (LOG_KEY, do_logs, ttl_seconds()),
                    (ERROR_LOG_KEY, do_errs, error_ttl_seconds()),
                ):
                    if not active:
                        continue
                    raw_rows = await r.lrange(key, 0, -1)
                    if not raw_rows:
                        continue
                    kept_raw = []
                    for raw in raw_rows:
                        try:
                            item = json.loads(raw)
                        except Exception:
                            continue
                        if predicate(item):
                            removed_ids.add(str(item.get("id") or item.get("seq_id")))
                        else:
                            kept_raw.append(raw)
                    if len(kept_raw) != len(raw_rows):
                        pipe = r.pipeline()
                        pipe.delete(key)
                        if kept_raw:
                            pipe.rpush(key, *kept_raw)
                            pipe.expire(key, ttl)
                        await pipe.execute()
                _mark_redis(True)
        except Exception:
            _mark_redis(False)

    return len(removed_ids)


async def delete_by_id(log_id: str | int) -> int:
    target = str(log_id)
    return await delete_matching(
        lambda r: str(r.get("id")) == target or str(r.get("seq_id")) == target,
        scope="all",
    )


async def clear(scope: str = "all") -> bool:
    """Loglarni qo'lda tozalash: 'all' (hammasi), 'logs' (umumiy), 'errors' (xatolar)."""
    scope = (scope or "all").lower()
    clear_logs = scope in ("all", "logs")
    clear_errs = scope in ("all", "errors")

    if clear_logs:
        _MEMORY.clear()
    if clear_errs:
        _ERROR_MEMORY.clear()

    if _redis_available():
        try:
            r = await get_redis()
            if r is not None:
                keys = []
                if clear_logs:
                    keys.append(LOG_KEY)
                if clear_errs:
                    keys.append(ERROR_LOG_KEY)
                if keys:
                    await r.delete(*keys)
                _mark_redis(True)
        except Exception:
            _mark_redis(False)
    return True


async def clear_errors() -> bool:
    return await clear("errors")


async def count() -> int:
    if _redis_available():
        try:
            r = await get_redis()
            if r is not None:
                n = int(await r.llen(LOG_KEY))
                _mark_redis(True)
                if n or not _MEMORY:
                    return n
        except Exception:
            _mark_redis(False)
    return len(_MEMORY)


async def count_errors() -> int:
    return len(await fetch_errors(limit=error_max_entries()))


# So'rov kimdan kelgani — panelda "Yo'nalish" ustunida ko'rinadi. 1C ning
# HTTP mijozi o'zini "1C+Enterprise/8.3 ..." deb tanishtiradi; /sync/from-1c
# manzili esa boshqa hech kimga kerak emas. Kassa (Flutter/Dio) "Dart/..."
# bilan keladi, mobil ilova okhttp/CFNetwork bilan, brauzer Mozilla bilan.
SOURCE_1C = "1c"
SOURCE_DESKTOP = "desktop"
SOURCE_MOBILE = "mobile"
SOURCE_WEB = "web"
SOURCE_OTHER = "other"

ONEC_PATH_PREFIXES = ("/api/v1/sync/from-1c",)


def classify_source(path: str, headers) -> str:
    """Kiruvchi so'rov manbasi: '1c' | 'desktop' | 'mobile' | 'web' | 'other'.
    Faqat satr tekshiruvi — so'rov tezligiga ta'sir qilmaydi."""
    if path.startswith(ONEC_PATH_PREFIXES):
        return SOURCE_1C
    ua = (headers.get("user-agent") or "").lower()
    if "1c" in ua or "1с" in ua:          # lotin va kirill "с"
        return SOURCE_1C
    if ua.startswith("dart") or "flutter" in ua or "naqdsavdo" in ua:
        return SOURCE_DESKTOP
    if "okhttp" in ua or "cfnetwork" in ua or "android" in ua or "iphone" in ua:
        return SOURCE_MOBILE
    if "mozilla" in ua:
        return SOURCE_WEB
    return SOURCE_OTHER


async def log_outgoing(
    *,
    method: str,
    url: str,
    status_code: int | None,
    duration_ms: float,
    request_body=None,
    response_body=None,
    error: str | None = None,
    note: str | None = None,
    request_headers=None,
    response_headers=None,
    response_size: int | str | None = None,
    client: str | None = None,
) -> None:
    """Backend'dan TASHQARIGA ketgan so'rov (1C va boshqalar)."""
    parts = urlsplit(url or "")
    clean_url = f"{parts.scheme}://{parts.netloc}{parts.path}" if parts.scheme else (url or "")
    query = parts.query or None

    resp_headers = redact_headers(response_headers) if response_headers else None
    resp_ctype = None
    if resp_headers:
        for k, v in resp_headers.items():
            if k.lower() == "content-type":
                resp_ctype = v
                break

    if response_size is None and response_body is not None:
        if isinstance(response_body, (bytes, bytearray)):
            response_size = len(response_body)
        elif isinstance(response_body, str):
            response_size = len(response_body.encode("utf-8", errors="ignore"))

    await push({
        "direction": "out",
        "source": SOURCE_1C if (note in ("bridge", "1c", "sync") or "/hs/" in (url or "")) else SOURCE_OTHER,
        "method": method.upper(),
        "path": clean_url,
        "full_url": url,
        "query": query,
        "status_code": status_code,
        "duration_ms": round(duration_ms, 1),
        "client": client,
        "request_body": clip_body(request_body),
        "response_body": clip_body(response_body),
        "response_size": str(response_size) if response_size is not None else None,
        "response_content_type": resp_ctype,
        "headers": redact_headers(request_headers) if request_headers else None,
        "response_headers": resp_headers,
        "error": error,
        "note": note,
    })
