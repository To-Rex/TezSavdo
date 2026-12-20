"""API loglari — halqa bufer (ring buffer).

Nega bazaga emas: log yozuvi so'rovni sekinlashtirmasligi va baza
shishmasligi kerak. Yozish O(1) va fon vazifasida bajariladi, bufer esa
belgilangan uzunlikda kesib turiladi.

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
import re
import time
import uuid
from collections import OrderedDict, deque

from config.redis import get_redis

LOG_KEY = "api:logs"

# Redis bo'lmasa — jarayon ichidagi halqa bufer. Log hech qachon yo'qolib
# ketmasligi kerak: Redis ixtiyoriy, u bor bo'lsa loglar barcha worker'lar
# uchun umumiy bo'ladi, bo'lmasa shu jarayonники ko'rinadi.
_MEMORY: deque = deque(maxlen=5000)
# «Ko'rish» oynasi uchun har yozuvning tafsiloti ALOHIDA saqlanadi (2026-12-05, egasining shikoyati: «ba'zan tana
# ko'rinmay qoladi, sahifani yangilash kerak»). Sabab: halqa bufer band serverda bir necha daqiqada aylanadi — sahifada
# turgan qatorning yozuvi buferdan chiqib ketgach `get_entry` uni topa olmasdi. Endi tafsilot o'z kalitida
# (`api:log:e:<id>`, `detail_ttl()` gacha) va xotirada (`_DETAILS`, Redis bo'lmasa) — bufer aylansa ham ochiladi.
DETAIL_PREFIX = "api:log:e:"
_DETAILS: "OrderedDict[str, dict]" = None  # type: ignore[assignment]
_DETAILS_CAP = 1500             # faqat Redis yo'q paytda (jarayon xotirasi)
_redis_ok: bool = True          # oxirgi urinish muvaffaqiyatlimi
_redis_retry_at: float = 0.0    # qachon qayta urinib ko'ramiz
REDIS_RETRY_SECONDS = 60.0

# Maxfiy ma'lumot logga tushmasin
_SECRET_HEADERS = {"authorization", "cookie", "set-cookie", "x-api-key"}
_SECRET_FIELDS = {"password", "user_1c_password", "access_token", "refresh_token",
                  "secret_key", "asl_belgi_token", "token", "bot_client_token",
                  "secret", "work_key"}          # yuz terminali ko'prigi: ro'yxatga olish siri va ish kaliti
_REDACTED = "***"


def enabled() -> bool:
    return os.getenv("API_LOG_ENABLED", "true").strip().lower() not in ("0", "false", "no")


def max_entries() -> int:
    try:
        return max(50, min(int(os.getenv("API_LOG_MAX", "500")), 5000))
    except ValueError:
        return 500


def ttl_seconds() -> int:
    try:
        return max(300, int(os.getenv("API_LOG_TTL", "86400")))
    except ValueError:
        return 86400


def detail_ttl() -> int:
    """Yozuv tafsiloti (tanalar) qancha saqlanadi, soniya — standart 30 daqiqa (ochiq turgan sahifa uchun yetadi).
    Uzoq qilma: har so'rov o'z kalitini oladi, Redis xotirasi «so'rovlar tezligi × muddat» ga teng o'sadi."""
    try:
        value = int(os.getenv("API_LOG_DETAIL_TTL", "1800"))
    except ValueError:
        value = 1800
    return max(300, min(value, ttl_seconds()))


def body_limit() -> int:
    """Bitta tananing logda saqlanadigan qismi (belgi). Standart 16 KB (2026-12-05: 4 KB katta javoblarda juda oz edi —
    «qisman ko'rish» uchun ko'proq qism saqlanadi); 500 yozuvda eng ko'pi ~16 MB, Redis uchun yengil."""
    try:
        return max(256, min(int(os.getenv("API_LOG_BODY_LIMIT", "16384")), 262144))
    except ValueError:
        return 16384


def redact_headers(headers) -> dict:
    out = {}
    for k, v in (headers or {}).items():
        out[k] = _REDACTED if k.lower() in _SECRET_HEADERS else v
    return out


# MCP ulanishi kaliti (docs/MCP.md) — matnning QAYERIDA bo'lmasin (yashirin manzil `/mcp/k/<kalit>`, sozlama namunasi
# ichidagi `Bearer …`) logga tushmaydi
_MCP_TOKEN_RE = re.compile(r"mxmcp_live_[A-Za-z0-9_\-]+")


def redact_tokens(text):
    if not isinstance(text, str) or "mxmcp_live_" not in text:
        return text
    return _MCP_TOKEN_RE.sub("mxmcp_live_" + _REDACTED, text)


def redact_path(path):
    """Log yozuvidagi manzil: yashirin MCP manzilidagi kalit yashiriladi."""
    return redact_tokens(path)


# Tana to'liq o'qilmaydigan (kesilgan, JSON emas, forma) holatlar uchun: maxfiy maydon qiymatini matnning o'zida yashiradi
_SECRET_JSON_RE = re.compile(
    r'("(?:%s)"\s*:\s*)("(?:[^"\\]|\\.)*"?|[^\s,}\]]+)' % "|".join(sorted(re.escape(f) for f in _SECRET_FIELDS)), re.I)
_SECRET_FORM_RE = re.compile(
    r'(^|[&\s])((?:%s)=)[^&\s]*' % "|".join(sorted(re.escape(f) for f in _SECRET_FIELDS)), re.I)
TRUNCATED_MARK = "qisqartirildi"


def redact_text(text: str) -> str:
    """JSON sifatida o'qib bo'lmaydigan matnda (kesilgan tana, forma) maxfiy maydonlar: `"password": "***"`, `password=***`."""
    text = _SECRET_JSON_RE.sub(lambda m: m.group(1) + '"' + _REDACTED + '"', text)
    return _SECRET_FORM_RE.sub(lambda m: m.group(1) + m.group(2) + _REDACTED, text)


def clip_body(raw, total: int | None = None) -> str | None:
    """Tanani matnga aylantiradi, maxfiy maydonlarni yashiradi va chegaragacha kesadi.

    Tana chegaradan katta bo'lsa tashlab yuborilmaydi — boshidagi sig'gan qismi qoladi va oxirida to'liq hajmi
    yoziladi. `total` — tananing to'liq hajmi (bayt), agar `raw` uning faqat boshi bo'lsa (middleware katta
    tanani to'liq o'qimaydi, oqib o'tayotganda boshini oladi)."""
    if raw is None:
        return None
    size = None
    if isinstance(raw, (bytes, bytearray)):
        size = len(raw)
        try:
            # kesilgan bo'lak ko'p baytli harfning o'rtasida tugashi mumkin — yarim harf tashlanadi
            text = bytes(raw).decode("utf-8", errors="ignore" if total and total > size else "replace")
        except Exception:
            return f"<binary {len(raw)} bayt>"
    elif isinstance(raw, str):
        text = raw
    else:
        try:
            text = json.dumps(raw, ensure_ascii=False)
        except Exception:
            text = str(raw)
    if size is None:
        size = len(text.encode("utf-8", errors="ignore"))
    partial = bool(total and total > size)
    if not text and not partial:
        return text

    # To'liq JSON bo'lsa maxfiy maydonlar tuzilma bo'yicha yashiriladi; o'qib bo'lmasa (kesilgan, forma) — matnda
    parsed = False
    stripped = text.lstrip()
    if not partial and stripped[:1] in ("{", "["):
        try:
            text = json.dumps(_redact(json.loads(text)), ensure_ascii=False)
            parsed = True
        except Exception:
            pass
    if not parsed:
        text = redact_text(text)
    text = redact_tokens(text)

    limit = body_limit()
    full = total if partial else size
    if len(text) > limit or partial:
        shown = text[:limit]
        return shown + f"... [jami {full} bayt, {TRUNCATED_MARK} — boshidagi qismi ko'rsatilgan]"
    return text


def human_size(value) -> str:
    """1536 → «1.5 KB»; noma'lum — bo'sh."""
    try:
        n = int(value)
    except (TypeError, ValueError):
        return ""
    if n < 1024:
        return f"{n} bayt"
    for unit in ("KB", "MB", "GB"):
        n /= 1024
        if n < 1024 or unit == "GB":
            return f"{n:.1f} {unit}".replace(".0 ", " ")
    return ""


_KINDS = (("spreadsheet", "Excel fayl"), ("excel", "Excel fayl"), ("zip", "ZIP arxiv"), ("pdf", "PDF fayl"),
          ("image/", "Rasm"), ("video/", "Video"), ("audio/", "Audio"), ("octet-stream", "Fayl (ikkilik)"),
          ("font", "Shrift"), ("multipart/form-data", "Fayl yuklash (multipart)"))


def body_note(entry: dict, which: str) -> str | None:
    """Tana logda yo'q bo'lsa — NIMA UCHUN (odam tilida): «-» o'rniga sahifada shu ko'rinadi. Tana bor — None.

    `which` — "request" yoki "response". Eski yozuvlarda tur / hajm yo'q — umumiy izoh."""
    body = entry.get(f"{which}_body")
    if body not in (None, ""):
        return None
    ctype = str(entry.get(f"{which}_type") or "").split(";")[0].strip().lower()
    size = entry.get(f"{which}_size")
    if size in (None, "") and which == "request":
        size = (entry.get("headers") or {}).get("content-length")
    sized = human_size(size)
    tail = f" · {sized}" if sized else ""
    if which == "request":
        method = str(entry.get("method") or "").upper()
        if method in ("GET", "HEAD", "OPTIONS") and not size:
            return f"{method} so'rovida tana bo'lmaydi — ma'lumot manzil va parametrlarda"
        if str(size) in ("0", "") and not ctype:
            return "Tana bo'sh (so'rov tanasiz yuborilgan)"
    else:
        if entry.get("error") and not entry.get(f"{which}_type"):
            return "Javob yaratilmadi — server xatosi (pastdagi «Xato» qatoriga qarang)"
        code = entry.get("status_code")
        if code in (204, 304):
            return f"Bo'sh javob ({code}) — tanasi bo'lmaydi"
        if "event-stream" in ctype:
            return "Jonli oqim (SSE) — uzluksiz bo'lgani uchun yozilmaydi"
        if "text/html" in ctype:
            return f"HTML sahifa{tail} — admin panel sahifasi, katta bo'lgani uchun yozilmaydi"
        if str(size) == "0":
            return "Javob tanasi bo'sh"
    for key, label in _KINDS:
        if key in ctype:
            return f"{label}{tail} — matn emas, logga yozilmaydi"
    if ctype:
        return f"{ctype}{tail} — matn emas, logga yozilmaydi"
    if entry.get(f"{which}_type") is None and "request_type" not in entry:
        return "Tana saqlanmagan (eski yozuv — tur va hajm yozilmagan)"
    return f"Tana yo'q{tail}"


def is_truncated(text) -> bool:
    return isinstance(text, str) and text.rstrip().endswith("]") and TRUNCATED_MARK in text[-120:]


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


def _remember_detail(entry: dict) -> None:
    global _DETAILS
    if _DETAILS is None:
        _DETAILS = OrderedDict()
    _DETAILS[entry["id"]] = entry
    while len(_DETAILS) > _DETAILS_CAP:
        _DETAILS.popitem(last=False)


def _remember(entry: dict) -> None:
    _MEMORY.appendleft(entry)
    cap = max_entries()
    while len(_MEMORY) > cap:
        _MEMORY.pop()


def summarize(status_code, response_body, error=None) -> str | None:
    """Bir qatorlik xulosa: nima bo'ldi. Ro'yxatda va tafsilotda ko'rinadi.

    - 4xx/5xx: javobdagi o'zbekcha `message`/`detail`;
    - 200, lekin `errors[]` bo'sh emas (from-1c): nechta va birinchisi;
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
        return _summarize_partial(status_code, body)   # kesilgan (katta) javob — boshidan topilgani
    if not isinstance(data, dict):
        return None
    if status_code is not None and status_code >= 400:
        msg = data.get("message") or data.get("detail")
        if isinstance(msg, dict):
            msg = msg.get("message") or json.dumps(msg, ensure_ascii=False)
        return str(msg)[:300] if msg else None
    errs = data.get("errors")
    if isinstance(errs, list) and errs:
        first = errs[0] if isinstance(errs[0], str) else json.dumps(errs[0], ensure_ascii=False)
        return f"{len(errs)} ta xato: {first[:220]}" + (" …" if len(errs) > 1 else "")
    bad = [x for x in (data.get("sales") or []) + (data.get("returns") or [])
           if isinstance(x, dict) and x.get("status") == "error"]
    if bad:
        return f"{len(bad)} ta element xato: {bad[0].get('external_id')}: {str(bad[0].get('error'))[:200]}"
    return None


_JSON_STR = r'"((?:[^"\\]|\\.)*)"'
_MSG_RE = re.compile(r'"(?:message|detail)"\s*:\s*' + _JSON_STR)
_ERRORS_RE = re.compile(r'"errors"\s*:\s*\[\s*' + _JSON_STR)


def _unescape(raw: str) -> str:
    try:
        return json.loads('"' + raw + '"')
    except Exception:  # noqa: BLE001
        return raw


def _summarize_partial(status_code, body: str) -> str | None:
    """Javob chegaradan katta bo'lib kesilgan (JSON to'liq o'qilmaydi): xato matni yoki birinchi xato boshidagi
    qismdan qidiriladi — katta javobda ham «nima bo'ldi» ko'rinsin."""
    if status_code is not None and status_code >= 400:
        m = _MSG_RE.search(body)
        return _unescape(m.group(1))[:300] if m else None
    m = _ERRORS_RE.search(body)
    if m:
        return f"xatolar bor: {_unescape(m.group(1))[:220]} …"
    return None


async def push(entry: dict) -> None:
    """Log yozuvini halqa buferga qo'shadi. Xatolar yutiladi."""
    if not enabled():
        return
    entry.setdefault("id", uuid.uuid4().hex[:12])
    entry.setdefault("ts", time.time())
    if not entry.get("summary"):
        try:
            entry["summary"] = summarize(entry.get("status_code"), entry.get("response_body"), entry.get("error"))
        except Exception:  # noqa: BLE001
            entry["summary"] = None

    if _redis_available():
        try:
            r = await get_redis()
            if r is not None:
                raw = json.dumps(entry, ensure_ascii=False)
                pipe = r.pipeline()
                pipe.lpush(LOG_KEY, raw)
                pipe.ltrim(LOG_KEY, 0, max_entries() - 1)
                pipe.expire(LOG_KEY, ttl_seconds())
                pipe.set(DETAIL_PREFIX + entry["id"], raw, ex=detail_ttl())     # «Ko'rish» — bufer aylansa ham
                await pipe.execute()
                _mark_redis(True)
                return
        except Exception:
            _mark_redis(False)

    # Redis yo'q/xato — xotiradagi buferga yozamiz
    _remember(entry)
    _remember_detail(entry)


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


async def get_entry(entry_id: str) -> dict | None:
    """Bitta yozuv (tanalari bilan) — sahifadagi «Ko'rish» oynasi uchun. Avval o'z kalitidan (O(1), bufer aylansa ham
    turadi), keyin shu jarayon xotirasidan, oxirida buferning o'zidan (eski yozuvlar)."""
    if not entry_id:
        return None
    if _redis_available():
        try:
            r = await get_redis()
            if r is not None:
                raw = await r.get(DETAIL_PREFIX + entry_id)
                _mark_redis(True)
                if raw:
                    return json.loads(raw)
        except Exception:
            _mark_redis(False)
    if _DETAILS is not None and entry_id in _DETAILS:
        return _DETAILS[entry_id]
    for row in await fetch(limit=max_entries()):
        if row.get("id") == entry_id:
            return row
    return None


async def clear() -> bool:
    _MEMORY.clear()
    if _DETAILS is not None:
        _DETAILS.clear()
    if _redis_available():
        try:
            r = await get_redis()
            if r is not None:
                await r.delete(LOG_KEY)
                # tafsilot kalitlari ham — «Tozalash» dan keyin eski tana ochilmasin
                batch = []
                async for key in r.scan_iter(match=DETAIL_PREFIX + "*", count=500):
                    batch.append(key)
                    if len(batch) >= 500:
                        await r.delete(*batch)
                        batch = []
                if batch:
                    await r.delete(*batch)
                _mark_redis(True)
        except Exception:
            _mark_redis(False)
    return True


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
    tenant_id: int | None = None,
) -> None:
    """Backend'dan TASHQARIGA ketgan so'rov (1C va boshqalar). `tenant_id` berilmasa joriy
    kompaniya (so'rov/worker konteksti) yoziladi — sahifada kompaniya bo'yicha ajratish uchun."""
    if tenant_id is None:
        try:
            from config import tenancy as _tenancy
            tenant_id = _tenancy.current_tenant_id()
        except Exception:  # noqa: BLE001
            tenant_id = None
    await push({
        "direction": "out",
        "tenant": tenant_id,
        "method": method.upper(),
        "path": url,
        "status_code": status_code,
        "duration_ms": round(duration_ms, 1),
        "request_body": clip_body(request_body),
        "response_body": clip_body(response_body),
        "error": error,
        "note": note,
    })
