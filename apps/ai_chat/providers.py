"""AI provayderlar: bitta interfeys — uch xil protokol.

  * OpenAI formati (`POST {base}/chat/completions`, Bearer kalit): ChatGPT (OpenAI), DeepSeek, Deploy, Groq,
    OpenRouter, xAI, Mistral, Together va istalgan mos keluvchi manzil (`custom`);
  * Claude — Anthropic'ning rasmiy SDK'si (`anthropic.AsyncAnthropic`), Messages API;
  * Gemini — Google `generateContent`.

Agent (apps/ai_chat/agent.py) provayderni bilmaydi: `complete(cfg, system, messages, tools)` ga NEYTRAL xabarlar
beradi (user / assistant + tool_calls / tool) va `Completion` oladi. Provayderning o'z javobi `Completion.raw` da —
u bazada saqlanadi va O'SHA provayder davom ettirganda o'zgarmagan holda qaytariladi:
  - Claude: javob bloklari (fikrlash bloklari bilan). Tarix o'zgargan bo'lsa (system / vositalar boshqa, yoki tarix
    qisqartirilgan) fikrlash bloklari HAMMASI olib tashlanadi — Anthropic qoidasi: blok faqat o'zi yaratilgan,
    o'zgarmagan suhbatda yaroqli; hammasini olib tashlash esa ruxsat etilgan;
  - DeepSeek: vositali so'rovda `reasoning_content` keyingi so'rovlarda qaytarilishi SHART (aks holda 400);
  - Gemini: qismlar (`thoughtSignature` bilan).

Modellar ro'yxati eskirishi mumkin — sozlamada «Modellarni yuklash» provayderning o'zidan (`/models`) oladi va
model nomi qo'lda ham yoziladi.

Ikki kirish: `complete` — bitta so'rov, bitta to'liq javob (sinash, testlar); `stream` — javob matni kelishi bilan
bo'laklab beriladi (suhbat sahifasida so'zma-so'z chiqadi), oxirida o'sha `Completion`. Provayder oqimni
qo'llamasa (`stream` parametrini rad etsa yoki oddiy JSON qaytarsa) — o'zi oddiy so'rovga qaytadi.

Kesh (prompt caching) — takrorlanadigan qism (vositalar + system matni + suhbatning oldingi qismi) arzonroq:
  - Claude: system matnining oxirida aniq belgi (`cache_control`) + suhbat uchun avtomatik belgi (yuqori darajadagi
    `cache_control`; o'zgartirilgan manzilda — proksi rad etishi mumkin — faqat aniq belgi);
  - OpenAI formati (ChatGPT, DeepSeek…) va Gemini: provayderning o'zi avtomatik keshlaydi — bizdan faqat prefiks
    o'zgarmasligi talab qilinadi (system matni va vositalar barqaror, tarix faqat oxiriga qo'shiladi).
  Keshdan o'qilgan tokenlar `Completion.usage["cached"]` da (Claude'da keshga yozilganlari — `cache_write`).

Rasm: neytral user xabarida `images: [{mime, data(base64)}]` — har protokolning o'z ko'rinishida yuboriladi
(OpenAI `image_url` data-URL, Claude `image` bloki, Gemini `inline_data`). Model rasmni tushunmasa provayder
xatosi foydalanuvchiga ko'rsatiladi.
"""
from __future__ import annotations

import json
import re
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, AsyncIterator

import httpx

from apps.api_log import service as _api_log
from config.tasks import spawn

TIMEOUT = 180.0          # bitta provayder so'rovi (soniya)
MAX_TOKENS = 16000       # Claude uchun majburiy maydon; boshqalarda provayder standarti


@dataclass(frozen=True)
class Kind:
    key: str
    title: str
    family: str                 # openai | anthropic | gemini
    base_url: str
    models: tuple[str, ...]     # taklif (birinchisi — standart); haqiqiy ro'yxat «Modellarni yuklash»dan
    key_hint: str               # kalit qayerdan olinadi
    note: str = ""


# Tartib — sahifadagi tartib: asosiy provayderlar birinchi.
KINDS: dict[str, Kind] = {k.key: k for k in (
    Kind("deploy", "Deploy", "openai", "https://api.deploy.com/api/v1",
         ("deepseek-ai/deepseek-v4.1-flash-1214", "zai-org/glm-5.3-flash"),
         "portal.deploy.com → Service API Keys", "OpenAI formatidagi API; ochiq modellar (DeepSeek, GLM)"),
    Kind("openai", "ChatGPT (OpenAI)", "openai", "https://api.openai.com/v1",
         ("gpt-5", "gpt-5-mini", "gpt-4.1"),
         "platform.openai.com → API keys"),
    Kind("anthropic", "Claude (Anthropic)", "anthropic", "",
         ("claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5", "claude-fable-5-2"),
         "platform.claude.com → API keys"),
    Kind("deepseek", "DeepSeek", "openai", "https://api.deepseek.com",
         ("deepseek-flash", "deepseek-v4-pro"),
         "platform.deepseek.com → API keys"),
    Kind("gemini", "Gemini (Google)", "gemini", "https://generativelanguage.googleapis.com/v1beta",
         ("gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.5-flash-lite"),
         "aistudio.google.com → Get API key"),
    Kind("xai", "Grok (xAI)", "openai", "https://api.x.ai/v1", (), "console.x.ai → API keys"),
    Kind("mistral", "Mistral", "openai", "https://api.mistral.ai/v1",
         ("mistral-large-latest", "mistral-small-latest"), "console.mistral.ai → API keys"),
    Kind("groq", "Groq", "openai", "https://api.groq.com/openai/v1",
         ("llama-3.3-70b-versatile",), "console.groq.com → API keys"),
    Kind("openrouter", "OpenRouter", "openai", "https://openrouter.ai/api/v1", (),
         "openrouter.ai → Keys", "Ko'p provayder modellariga bitta kalit"),
    Kind("together", "Together AI", "openai", "https://api.together.xyz/v1", (), "api.together.ai → API keys"),
    Kind("custom", "Boshqa (OpenAI formati)", "openai", "", (),
         "provayderingiz bergan kalit", "Istalgan OpenAI formatidagi manzil — faqat SUPERADMIN qo'sha oladi"),
)}

# Claude: rad etishda (stop_reason = refusal) server o'zi boshqa modelga o'tkazadigan modellar
# (`fallbacks: "default"`, beta `server-side-fallback-2026-07-01`). Boshqa modellarga bu parametr yuborilmaydi.
CLAUDE_FALLBACK_MODELS = frozenset({"claude-fable-5-2", "claude-fable-5-1", "claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5"})
CLAUDE_FALLBACK_BETA = "server-side-fallback-2026-07-01"


@dataclass
class ProviderConfig:
    kind: str
    api_key: str
    model: str
    base_url: str = ""
    id: int = 0                 # ai_providers.id; 0 — muhit kaliti
    title: str = ""
    price_in: Any = None        # 1 mln token narxi, AQSh dollari (ixtiyoriy — `usage.price_of`)
    price_out: Any = None
    price_cache: Any = None     # keshdan o'qilgan kirish tokenlari narxi (ixtiyoriy; bo'sh — kirish narxida hisoblanadi)
    shared: bool = False        # umumiy (platforma) provayder — `ai_shared_providers` dan, kompaniya yoqqan

    @property
    def spec(self) -> Kind:
        return KINDS.get(self.kind) or KINDS["custom"]

    @property
    def family(self) -> str:
        return self.spec.family

    @property
    def url(self) -> str:
        return (self.base_url or self.spec.base_url).rstrip("/")


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict            # JSON Schema (object)


@dataclass
class ToolCall:
    id: str
    name: str
    args: dict


@dataclass
class Completion:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    raw: Any = None             # provayderning o'z assistant javobi (qayta yuborish uchun)
    usage: dict = field(default_factory=dict)   # input (jami kirish), output, cached (keshdan o'qilgan), cache_write
    stop: str = ""
    model: str = ""
    note: str = ""              # foydalanuvchiga ko'rsatiladigan izoh (rad etildi, javob kesildi…)


class ProviderError(Exception):
    """Foydalanuvchiga ko'rsatiladigan xato (o'zbekcha). `retry_plain` — oqimli so'rov rad etildi: oddiy so'rov bilan
    qayta urinib ko'rish mumkin (ba'zi OpenAI formatidagi provayderlar `stream` ni qo'llamaydi)."""
    retry_plain = False


# Oqimli so'rovga shu holatlar bilan javob bergan provayderda oqim qo'llanmasligi mumkin — oddiy so'rov sinab ko'riladi
PLAIN_RETRY_STATUS = (400, 405, 415, 422, 501)


# Testlar uchun: soxta transport (httpx — OpenAI/Gemini, httpx2 — Claude SDK). Ishlab turganda None.
TEST_TRANSPORT: dict[str, Any] = {"httpx": None, "httpx2": None}


def _http() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=TIMEOUT, transport=TEST_TRANSPORT["httpx"])


def _log(method: str, url: str, status: int | None, started: float, *, model: str, error: str | None = None,
         response_text: str = "") -> None:
    """Chiquvchi so'rov API loglariga (kalit va suhbat matnisiz — faqat model va javobning boshi)."""
    spawn(_api_log.log_outgoing(method=method, url=url, status_code=status,
                                duration_ms=(time.perf_counter() - started) * 1000,
                                request_body={"model": model}, response_body=response_text[:1500] or None,
                                error=error, note="AI chat"))


def _status_error(title: str, status: int, detail: str, model: str) -> ProviderError:
    detail = re.sub(r"\s+", " ", detail or "").strip()[:400]
    if status in (401, 403):
        return ProviderError(f"{title}: API kaliti noto'g'ri yoki ruxsat yo'q — Sozlamalarda kalitni tekshiring ({detail})")
    if status == 402:
        return ProviderError(f"{title}: hisobda mablag' yetarli emas ({detail})")
    if status == 404:
        return ProviderError(f"{title}: model «{model}» topilmadi — Sozlamalarda boshqa modelni tanlang ({detail})")
    if status == 429:
        return ProviderError(f"{title}: so'rovlar limiti tugadi (429) — biroz kutib qayta urinib ko'ring ({detail})")
    if status >= 500:
        return ProviderError(f"{title}: provayder serverida xato ({status}) — keyinroq qayta urinib ko'ring")
    return ProviderError(f"{title}: xato {status} — {detail}")


def _args(raw: Any) -> dict:
    """Vosita argumentlari: JSON satr yoki obyekt → dict (buzuq bo'lsa bo'sh)."""
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            out = json.loads(raw)
            return out if isinstance(out, dict) else {}
        except ValueError:
            return {}
    return {}


def _same_provider(msg: dict, cfg: ProviderConfig) -> bool:
    return msg.get("raw") is not None and msg.get("provider_kind") == cfg.kind and (msg.get("provider_id") or 0) == cfg.id


# --------------------------------------------------------------------------- OpenAI formati

def openai_messages(cfg: ProviderConfig, system: str, messages: list[dict]) -> list[dict]:
    out: list[dict] = [{"role": "system", "content": system}]
    for m in messages:
        role = m["role"]
        if role == "user":
            if m.get("images"):
                out.append({"role": "user", "content": [{"type": "text", "text": m.get("text") or ""}] + [
                    {"type": "image_url", "image_url": {"url": f"data:{i['mime']};base64,{i['data']}"}} for i in m["images"]]})
            else:
                out.append({"role": "user", "content": m.get("text") or ""})
        elif role == "assistant":
            if _same_provider(m, cfg) and isinstance(m["raw"], dict):
                out.append(m["raw"])      # reasoning_content bilan — DeepSeek talabi
                continue
            item: dict = {"role": "assistant", "content": m.get("text") or None}
            if m.get("tool_calls"):
                item["tool_calls"] = [{"id": c["id"], "type": "function",
                                       "function": {"name": c["name"], "arguments": json.dumps(c.get("args") or {}, ensure_ascii=False)}}
                                      for c in m["tool_calls"]]
            if item["content"] is None and "tool_calls" not in item:
                item["content"] = ""
            out.append(item)
        elif role == "tool":
            out.append({"role": "tool", "tool_call_id": m.get("tool_call_id") or "", "content": m.get("content") or ""})
    return out


def _openai_body(cfg: ProviderConfig, system: str, messages: list[dict], tools: list[ToolSpec]) -> dict:
    body: dict = {"model": cfg.model, "messages": openai_messages(cfg, system, messages)}
    if tools:
        body["tools"] = [{"type": "function", "function": {"name": t.name, "description": t.description, "parameters": t.parameters}}
                         for t in tools]
    return body


def _openai_detail(text: str) -> str:
    try:
        err = json.loads(text).get("error")
        return (err.get("message") if isinstance(err, dict) else str(err)) or text
    except Exception:  # noqa: BLE001
        return text


def _openai_done(cfg: ProviderConfig, msg: dict, usage: dict, stop: str, model: str) -> Completion:
    """Assistant xabari (to'liq yoki oqimdan yig'ilgan) → Completion."""
    calls = []
    for n, c in enumerate(msg.get("tool_calls") or []):
        fn = c.get("function") or {}
        if fn.get("name"):
            calls.append(ToolCall(id=str(c.get("id") or f"call_{n}"), name=str(fn["name"]), args=_args(fn.get("arguments"))))
    raw: dict = {"role": "assistant", "content": msg.get("content")}
    if msg.get("tool_calls"):
        raw["tool_calls"] = msg["tool_calls"]
    if msg.get("reasoning_content") is not None:
        raw["reasoning_content"] = msg["reasoning_content"]
    note = "Javob uzunlik chegarasida kesildi." if stop == "length" else (
        "Provayder javobni kontent filtri bilan to'xtatdi." if stop == "content_filter" else "")
    details = usage.get("prompt_tokens_details") if isinstance(usage.get("prompt_tokens_details"), dict) else {}
    cached = details.get("cached_tokens")           # OpenAI ko'rinishi; DeepSeek — prompt_cache_hit_tokens
    if cached is None:
        cached = usage.get("prompt_cache_hit_tokens")
    return Completion(text=(msg.get("content") or "").strip() if isinstance(msg.get("content"), str) else "",
                      tool_calls=calls, raw=raw,
                      usage={"input": usage.get("prompt_tokens"), "output": usage.get("completion_tokens"), "cached": cached or 0},
                      stop=stop, model=str(model or cfg.model), note=note)


def _openai_parse(cfg: ProviderConfig, text: str) -> Completion:
    try:
        data = json.loads(text)
        choice = (data.get("choices") or [])[0]
        msg = choice.get("message") or {}
    except Exception as e:  # noqa: BLE001
        raise ProviderError(f"{cfg.spec.title}: javob tushunarsiz ({text[:200]})") from e
    return _openai_done(cfg, msg, data.get("usage") or {}, str(choice.get("finish_reason") or ""), data.get("model") or cfg.model)


async def _openai_complete(cfg: ProviderConfig, system: str, messages: list[dict], tools: list[ToolSpec]) -> Completion:
    url = cfg.url + "/chat/completions"
    body = _openai_body(cfg, system, messages, tools)
    started = time.perf_counter()
    try:
        async with _http() as client:
            resp = await client.post(url, json=body, headers={"Authorization": f"Bearer {cfg.api_key}"})
    except Exception as e:  # noqa: BLE001 — tarmoq
        _log("POST", url, None, started, model=cfg.model, error=str(e)[:300])
        raise ProviderError(f"{cfg.spec.title} bilan aloqa yo'q: {str(e)[:200] or type(e).__name__}") from e
    _log("POST", url, resp.status_code, started, model=cfg.model, response_text=resp.text if resp.status_code != 200 else "")
    if resp.status_code != 200:
        raise _status_error(cfg.spec.title, resp.status_code, _openai_detail(resp.text), cfg.model)
    return _openai_parse(cfg, resp.text)


async def _openai_stream(cfg: ProviderConfig, system: str, messages: list[dict], tools: list[ToolSpec]) -> AsyncIterator[Any]:
    """Oqimli so'rov (SSE): matn bo'laklari (str), oxirida Completion. Vosita chaqiruvlari `index` bo'yicha yig'iladi."""
    url = cfg.url + "/chat/completions"
    body = _openai_body(cfg, system, messages, tools)
    body["stream"], body["stream_options"] = True, {"include_usage": True}
    started = time.perf_counter()
    text: list[str] = []
    reasoning: list[str] | None = None
    calls: dict[int, dict] = {}
    usage: dict = {}
    stop, model = "", cfg.model
    try:
        async with _http() as client:
            async with client.stream("POST", url, json=body, headers={"Authorization": f"Bearer {cfg.api_key}"}) as resp:
                if resp.status_code != 200:
                    raw = (await resp.aread()).decode("utf-8", "replace")
                    _log("POST", url, resp.status_code, started, model=cfg.model, response_text=raw)
                    err = _status_error(cfg.spec.title, resp.status_code, _openai_detail(raw), cfg.model)
                    err.retry_plain = resp.status_code in PLAIN_RETRY_STATUS
                    raise err
                if "text/event-stream" not in resp.headers.get("content-type", ""):
                    raw = (await resp.aread()).decode("utf-8", "replace")      # provayder oqimsiz, to'liq javob qaytardi
                    _log("POST", url, 200, started, model=cfg.model)
                    yield _openai_parse(cfg, raw)
                    return
                async for line in resp.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    payload = line[5:].strip()
                    if payload == "[DONE]":
                        break
                    try:
                        chunk = json.loads(payload)
                    except ValueError:
                        continue
                    if not isinstance(chunk, dict):
                        continue
                    if chunk.get("error"):
                        err = chunk["error"]
                        raise ProviderError(f"{cfg.spec.title}: {str(err.get('message') if isinstance(err, dict) else err)[:400]}")
                    if chunk.get("usage"):
                        usage = chunk["usage"]
                    if chunk.get("model"):
                        model = chunk["model"]
                    for choice in (chunk.get("choices") or [])[:1]:
                        delta = choice.get("delta") or {}
                        piece = delta.get("content")
                        if isinstance(piece, str) and piece:
                            text.append(piece)
                            yield piece
                        if isinstance(delta.get("reasoning_content"), str):
                            reasoning = (reasoning or []) + [delta["reasoning_content"]]
                        for tc in delta.get("tool_calls") or []:
                            index = tc.get("index")
                            slot = calls.setdefault(index if isinstance(index, int) else len(calls), {"id": "", "name": "", "arguments": ""})
                            fn = tc.get("function") or {}
                            slot["id"] = slot["id"] or str(tc.get("id") or "")
                            slot["name"] = slot["name"] or str(fn.get("name") or "")
                            slot["arguments"] += fn.get("arguments") or ""
                        if choice.get("finish_reason"):
                            stop = str(choice["finish_reason"])
    except ProviderError:
        raise
    except Exception as e:  # noqa: BLE001 — tarmoq / uzilgan oqim
        _log("POST", url, None, started, model=cfg.model, error=str(e)[:300])
        raise ProviderError(f"{cfg.spec.title} bilan aloqa yo'q: {str(e)[:200] or type(e).__name__}") from e
    _log("POST", url, 200, started, model=cfg.model)
    msg: dict = {"role": "assistant", "content": "".join(text) or None}
    if calls:
        msg["tool_calls"] = [{"id": c["id"] or f"call_{n}", "type": "function", "function": {"name": c["name"], "arguments": c["arguments"]}}
                             for n, (_, c) in enumerate(sorted(calls.items()))]
    if reasoning is not None:
        msg["reasoning_content"] = "".join(reasoning)
    yield _openai_done(cfg, msg, usage, stop, model)


async def _openai_models(cfg: ProviderConfig) -> list[str]:
    url = cfg.url + "/models"
    started = time.perf_counter()
    try:
        async with _http() as client:
            resp = await client.get(url, headers={"Authorization": f"Bearer {cfg.api_key}"})
    except Exception as e:  # noqa: BLE001
        raise ProviderError(f"{cfg.spec.title} bilan aloqa yo'q: {str(e)[:200]}") from e
    _log("GET", url, resp.status_code, started, model="", response_text=resp.text if resp.status_code != 200 else "")
    if resp.status_code != 200:
        raise _status_error(cfg.spec.title, resp.status_code, resp.text, "")
    data = resp.json()
    rows = data.get("data") if isinstance(data, dict) else data
    return sorted({str(r.get("id")) for r in rows or [] if isinstance(r, dict) and r.get("id")})


# --------------------------------------------------------------------------- Claude (Anthropic SDK)

_TOOL_ID_BAD = re.compile(r"[^a-zA-Z0-9_-]")
_THINKING_TYPES = ("thinking", "redacted_thinking")


def _claude_id(value: str) -> str:
    return _TOOL_ID_BAD.sub("_", value or "") or "call"


def claude_messages(cfg: ProviderConfig, messages: list[dict], *, keep_thinking: bool = True) -> list[dict]:
    """Neytral xabarlar → Messages API. Ketma-ket vosita natijalari bitta user xabariga yig'iladi."""
    out: list[dict] = []
    pending: list[dict] = []

    def flush():
        if pending:
            out.append({"role": "user", "content": list(pending)})
            pending.clear()

    for m in messages:
        role = m["role"]
        if role == "tool":
            pending.append({"type": "tool_result", "tool_use_id": _claude_id(m.get("tool_call_id") or ""),
                            "content": m.get("content") or ""})
            continue
        flush()
        if role == "user":
            if m.get("images"):
                out.append({"role": "user", "content": [
                    {"type": "image", "source": {"type": "base64", "media_type": i["mime"], "data": i["data"]}} for i in m["images"]
                ] + [{"type": "text", "text": m.get("text") or "Rasm"}]})
            else:
                out.append({"role": "user", "content": m.get("text") or ""})
        elif role == "assistant":
            if _same_provider(m, cfg) and isinstance(m["raw"], list) and m.get("model") == cfg.model:
                blocks = m["raw"] if keep_thinking else [b for b in m["raw"] if b.get("type") not in _THINKING_TYPES]
                if blocks:
                    out.append({"role": "assistant", "content": blocks})
                    continue
            blocks = []
            if m.get("text"):
                blocks.append({"type": "text", "text": m["text"]})
            for c in m.get("tool_calls") or []:
                blocks.append({"type": "tool_use", "id": _claude_id(c["id"]), "name": c["name"], "input": c.get("args") or {}})
            if blocks:
                out.append({"role": "assistant", "content": blocks})
    flush()
    return out


def _claude_client(cfg: ProviderConfig):
    import anthropic

    kwargs: dict = {"api_key": cfg.api_key, "timeout": TIMEOUT, "max_retries": 2}
    if cfg.base_url:
        kwargs["base_url"] = cfg.base_url
    if TEST_TRANSPORT["httpx2"] is not None:
        kwargs["http_client"] = anthropic.DefaultAsyncHttpxClient(transport=TEST_TRANSPORT["httpx2"])
        kwargs["max_retries"] = 0
    return anthropic.AsyncAnthropic(**kwargs)


def _claude_error(e: Exception, model: str) -> ProviderError:
    import anthropic

    title = KINDS["anthropic"].title
    if isinstance(e, anthropic.APIStatusError):
        message = getattr(e, "message", None) or str(e)
        return _status_error(title, e.status_code, message, model)
    if isinstance(e, anthropic.APIConnectionError):
        return ProviderError(f"{title} bilan aloqa yo'q — tarmoqni tekshiring")
    return ProviderError(f"{title}: {str(e)[:300]}")


def _claude_params(cfg: ProviderConfig, system: str, messages: list[dict], tools: list[ToolSpec], keep_thinking: bool) -> dict:
    params: dict = {
        "model": cfg.model, "max_tokens": MAX_TOKENS,
        # Kesh: vositalar + system matni (bilim xaritasi bilan) — o'zgarmas prefiks; belgi shu qismning oxirida
        "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        "messages": claude_messages(cfg, messages, keep_thinking=keep_thinking),
    }
    if not cfg.base_url:
        params["cache_control"] = {"type": "ephemeral"}      # suhbatning o'sib boradigan qismi — avtomatik belgi
    if tools:
        # `eager_input_streaming` ataylab yoqilmagan: vosita argumentlari kichik (SQL, forma), ular asosida yozadigan
        # amal taklif qilinadi — server tekshirgan to'liq argument kerak, kesilgan JSON emas.
        params["tools"] = [{"name": t.name, "description": t.description, "input_schema": t.parameters} for t in tools]
    return params


def _claude_url(cfg: ProviderConfig) -> str:
    return (cfg.base_url or "https://api.anthropic.com").rstrip("/") + "/v1/messages"


def _claude_has_raw(messages: list[dict]) -> bool:
    return any(isinstance(m.get("raw"), list) for m in messages if m["role"] == "assistant")


def _claude_done(cfg: ProviderConfig, response) -> Completion:
    raw = [b.to_dict(mode="json") for b in response.content]
    text = "".join(b.text for b in response.content if b.type == "text").strip()
    calls = [ToolCall(id=b.id, name=b.name, args=b.input if isinstance(b.input, dict) else _args(b.input))
             for b in response.content if b.type == "tool_use"]
    stop = str(response.stop_reason or "")
    note = ""
    if stop == "refusal":
        calls = []                       # rad etilgan javobdagi qisman natija ishlatilmaydi
        note = "Claude bu so'rovni xavfsizlik qoidalari bo'yicha rad etdi. Savolni boshqacha yozib ko'ring."
    elif stop == "max_tokens":
        calls = []                       # kesilgan vosita argumenti bajarilmaydi
        note = "Javob uzunlik chegarasida kesildi."
    if note and any(b.type == "tool_use" for b in response.content):
        raw = None                       # natijasiz qoladigan tool_use bloki tarixga qaytmasin (matn neytral ko'rinishda saqlanadi)
    usage = response.usage
    fresh = getattr(usage, "input_tokens", None)   # faqat keshlanmagan qoldiq; jami = fresh + yozilgan + o'qilgan
    written, read = getattr(usage, "cache_creation_input_tokens", None) or 0, getattr(usage, "cache_read_input_tokens", None) or 0
    return Completion(text=text, tool_calls=calls, raw=raw,
                      usage={"input": (fresh or 0) + written + read if fresh is not None else None,
                             "output": getattr(usage, "output_tokens", None), "cached": read, "cache_write": written},
                      stop=stop, model=str(response.model or cfg.model), note=note)


async def _claude_complete(cfg: ProviderConfig, system: str, messages: list[dict], tools: list[ToolSpec],
                           *, keep_thinking: bool = True) -> Completion:
    import anthropic

    params = _claude_params(cfg, system, messages, tools, keep_thinking)
    started = time.perf_counter()
    url = _claude_url(cfg)
    client = _claude_client(cfg)
    try:
        if cfg.model in CLAUDE_FALLBACK_MODELS:
            # Xavfsizlik tasniflagichi so'rovni rad etsa, server o'zi tavsiya etilgan modelda qayta bajaradi
            response = await client.beta.messages.create(betas=[CLAUDE_FALLBACK_BETA], fallbacks="default", **params)
        else:
            response = await client.messages.create(**params)
    except anthropic.BadRequestError as e:
        _log("POST", url, e.status_code, started, model=cfg.model, error=str(e)[:300])
        if keep_thinking and _claude_has_raw(messages):
            # Tarix o'zgargani sababli fikrlash bloklari yaroqsiz bo'lgan bo'lishi mumkin: ularsiz bir marta qayta
            await client.close()
            return await _claude_complete(cfg, system, messages, tools, keep_thinking=False)
        raise _claude_error(e, cfg.model) from e
    except anthropic.APIError as e:
        _log("POST", url, getattr(e, "status_code", None), started, model=cfg.model, error=str(e)[:300])
        raise _claude_error(e, cfg.model) from e
    finally:
        await client.close()
    _log("POST", url, 200, started, model=cfg.model)
    return _claude_done(cfg, response)


async def _claude_stream(cfg: ProviderConfig, system: str, messages: list[dict], tools: list[ToolSpec],
                         *, keep_thinking: bool = True) -> AsyncIterator[Any]:
    """Oqimli so'rov — SDK yordamchisi (`messages.stream`): matn bo'laklari, oxirida yig'ilgan to'liq xabar."""
    import anthropic

    params = _claude_params(cfg, system, messages, tools, keep_thinking)
    started = time.perf_counter()
    url = _claude_url(cfg)
    client = _claude_client(cfg)
    emitted, retry = False, False
    try:
        if cfg.model in CLAUDE_FALLBACK_MODELS:
            manager = client.beta.messages.stream(betas=[CLAUDE_FALLBACK_BETA], fallbacks="default", **params)
        else:
            manager = client.messages.stream(**params)
        async with manager as stream:
            async for piece in stream.text_stream:
                if piece:
                    emitted = True
                    yield piece
            response = await stream.get_final_message()
    except anthropic.BadRequestError as e:
        _log("POST", url, e.status_code, started, model=cfg.model, error=str(e)[:300])
        if emitted or not (keep_thinking and _claude_has_raw(messages)):
            raise _claude_error(e, cfg.model) from e
        retry = True          # fikrlash bloklari yaroqsiz bo'lgan bo'lishi mumkin: ularsiz bir marta qayta
    except anthropic.APIError as e:
        _log("POST", url, getattr(e, "status_code", None), started, model=cfg.model, error=str(e)[:300])
        raise _claude_error(e, cfg.model) from e
    finally:
        await client.close()
    if retry:
        async for part in _claude_stream(cfg, system, messages, tools, keep_thinking=False):
            yield part
        return
    _log("POST", url, 200, started, model=cfg.model)
    yield _claude_done(cfg, response)


async def _claude_models(cfg: ProviderConfig) -> list[str]:
    import anthropic

    client = _claude_client(cfg)
    try:
        return sorted([m.id async for m in client.models.list()])
    except anthropic.APIError as e:
        raise _claude_error(e, "") from e
    finally:
        await client.close()


# --------------------------------------------------------------------------- Gemini

_GEMINI_TYPES = {"object": "OBJECT", "string": "STRING", "integer": "INTEGER", "number": "NUMBER",
                 "boolean": "BOOLEAN", "array": "ARRAY"}


def gemini_schema(schema: dict) -> dict:
    """JSON Schema → Gemini ko'rinishi (tur nomlari katta harfda; qo'llab-quvvatlanmaydigan kalitlar tashlanadi)."""
    out: dict = {}
    t = schema.get("type")
    if isinstance(t, str):
        out["type"] = _GEMINI_TYPES.get(t.lower(), t.upper())
    for key in ("description", "enum", "required"):
        if key in schema:
            out[key] = schema[key]
    if isinstance(schema.get("properties"), dict):
        out["properties"] = {k: gemini_schema(v) for k, v in schema["properties"].items()}
    if isinstance(schema.get("items"), dict):
        out["items"] = gemini_schema(schema["items"])
    return out


def gemini_contents(cfg: ProviderConfig, messages: list[dict]) -> list[dict]:
    out: list[dict] = []
    pending: list[dict] = []

    def flush():
        if pending:
            out.append({"role": "user", "parts": list(pending)})
            pending.clear()

    for m in messages:
        role = m["role"]
        if role == "tool":
            try:
                payload = json.loads(m.get("content") or "null")
            except ValueError:
                payload = m.get("content")
            pending.append({"functionResponse": {"name": m.get("name") or "tool", "response": {"result": payload}}})
            continue
        flush()
        if role == "user":
            out.append({"role": "user", "parts": [{"inline_data": {"mime_type": i["mime"], "data": i["data"]}}
                                                  for i in m.get("images") or []] + [{"text": m.get("text") or ""}]})
        elif role == "assistant":
            if _same_provider(m, cfg) and isinstance(m["raw"], list) and m["raw"]:
                out.append({"role": "model", "parts": m["raw"]})
                continue
            parts: list[dict] = []
            if m.get("text"):
                parts.append({"text": m["text"]})
            for c in m.get("tool_calls") or []:
                parts.append({"functionCall": {"name": c["name"], "args": c.get("args") or {}}})
            if parts:
                out.append({"role": "model", "parts": parts})
    flush()
    return out


def _gemini_body(cfg: ProviderConfig, system: str, messages: list[dict], tools: list[ToolSpec]) -> dict:
    body: dict = {"system_instruction": {"parts": [{"text": system}]}, "contents": gemini_contents(cfg, messages)}
    if tools:
        body["tools"] = [{"function_declarations": [
            {"name": t.name, "description": t.description, "parameters": gemini_schema(t.parameters)}
            if t.parameters.get("properties") else {"name": t.name, "description": t.description} for t in tools]}]
    return body


def _gemini_error(cfg: ProviderConfig, status: int, text: str) -> ProviderError:
    detail = text
    try:
        detail = json.loads(text).get("error", {}).get("message", detail)
    except Exception:  # noqa: BLE001
        pass
    return _status_error(cfg.spec.title, 401 if status == 400 and "API key" in detail else status, detail, cfg.model)


def _gemini_done(cfg: ProviderConfig, data: dict) -> Completion:
    cands = data.get("candidates") or []
    if not cands:
        block = (data.get("promptFeedback") or {}).get("blockReason")
        return Completion(note=f"Gemini javob bermadi ({block or 'bo`sh javob'}).", stop="blocked", model=cfg.model)
    parts = (cands[0].get("content") or {}).get("parts") or []
    # Gemini chaqiruvga id bermaydi — suhbat ichida takrorlanmasligi uchun tasodifiy qo'shimcha bilan o'zimiz beramiz
    calls = [ToolCall(id=f"g{n}_{p['functionCall'].get('name')}_{uuid.uuid4().hex[:8]}", name=str(p["functionCall"].get("name")),
                      args=_args(p["functionCall"].get("args")))
             for n, p in enumerate(parts) if isinstance(p, dict) and p.get("functionCall")]
    text = "".join(p.get("text", "") for p in parts if isinstance(p, dict) and not p.get("thought")).strip()
    usage = data.get("usageMetadata") or {}
    out = usage.get("candidatesTokenCount")
    if out is not None or usage.get("thoughtsTokenCount") is not None:
        out = (out or 0) + (usage.get("thoughtsTokenCount") or 0)      # fikrlash tokenlari ham chiqish narxida
    return Completion(text=text, tool_calls=calls, raw=parts,
                      usage={"input": usage.get("promptTokenCount"), "output": out, "cached": usage.get("cachedContentTokenCount") or 0},
                      stop=str(cands[0].get("finishReason") or ""), model=cfg.model)


def _gemini_merge(parts: list[dict], new: list) -> str:
    """Oqim bo'lagidagi qismlarni yig'ilgan javobga qo'shadi (ketma-ket oddiy matn qismlari birlashadi; imzoli va
    funksiya qismlari o'zgarmaydi). Ko'rinadigan (fikrlash bo'lmagan) yangi matnni qaytaradi."""
    shown = ""
    for p in new:
        if not isinstance(p, dict):
            continue
        if isinstance(p.get("text"), str) and not p.get("thought"):
            shown += p["text"]
        last = parts[-1] if parts else None
        if (last is not None and isinstance(p.get("text"), str) and set(p) <= {"text", "thought"} and set(last) == set(p)
                and bool(last.get("thought")) == bool(p.get("thought"))):
            parts[-1] = {**last, "text": last["text"] + p["text"]}
        else:
            parts.append(dict(p))
    return shown


async def _gemini_complete(cfg: ProviderConfig, system: str, messages: list[dict], tools: list[ToolSpec]) -> Completion:
    url = f"{cfg.url}/models/{cfg.model}:generateContent"
    body = _gemini_body(cfg, system, messages, tools)
    started = time.perf_counter()
    try:
        async with _http() as client:
            resp = await client.post(url, json=body, headers={"x-goog-api-key": cfg.api_key})
    except Exception as e:  # noqa: BLE001
        _log("POST", url, None, started, model=cfg.model, error=str(e)[:300])
        raise ProviderError(f"Gemini bilan aloqa yo'q: {str(e)[:200] or type(e).__name__}") from e
    _log("POST", url, resp.status_code, started, model=cfg.model, response_text=resp.text if resp.status_code != 200 else "")
    if resp.status_code != 200:
        raise _gemini_error(cfg, resp.status_code, resp.text)
    return _gemini_done(cfg, resp.json())


async def _gemini_stream(cfg: ProviderConfig, system: str, messages: list[dict], tools: list[ToolSpec]) -> AsyncIterator[Any]:
    """Oqimli so'rov (`streamGenerateContent?alt=sse`): har bo'lak — to'liq javob ko'rinishidagi JSON, qismlari yig'iladi."""
    url = f"{cfg.url}/models/{cfg.model}:streamGenerateContent?alt=sse"
    body = _gemini_body(cfg, system, messages, tools)
    started = time.perf_counter()
    parts: list[dict] = []
    merged: dict = {}
    try:
        async with _http() as client:
            async with client.stream("POST", url, json=body, headers={"x-goog-api-key": cfg.api_key}) as resp:
                if resp.status_code != 200:
                    raw = (await resp.aread()).decode("utf-8", "replace")
                    _log("POST", url, resp.status_code, started, model=cfg.model, response_text=raw)
                    raise _gemini_error(cfg, resp.status_code, raw)
                if "text/event-stream" not in resp.headers.get("content-type", ""):
                    data = json.loads((await resp.aread()).decode("utf-8", "replace"))
                    chunks = data if isinstance(data, list) else [data]
                else:
                    chunks = None
                    async for line in resp.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        try:
                            chunk = json.loads(line[5:].strip())
                        except ValueError:
                            continue
                        piece = _gemini_take(merged, parts, chunk)
                        if piece:
                            yield piece
                for chunk in chunks or []:
                    piece = _gemini_take(merged, parts, chunk)
                    if piece and len(chunks) > 1:
                        yield piece
    except ProviderError:
        raise
    except Exception as e:  # noqa: BLE001
        _log("POST", url, None, started, model=cfg.model, error=str(e)[:300])
        raise ProviderError(f"Gemini bilan aloqa yo'q: {str(e)[:200] or type(e).__name__}") from e
    _log("POST", url, 200, started, model=cfg.model)
    if merged.get("candidates"):
        merged["candidates"][0]["content"] = {"parts": parts}
    yield _gemini_done(cfg, merged)


def _gemini_take(merged: dict, parts: list[dict], chunk: Any) -> str:
    """Bitta oqim bo'lagi: qismlar `parts` ga, qolgan maydonlar (usage, finishReason…) `merged` ga."""
    if not isinstance(chunk, dict):
        return ""
    if isinstance(chunk.get("error"), dict):
        raise ProviderError(f"Gemini: {str(chunk['error'].get('message') or chunk['error'])[:400]}")
    shown = ""
    for key in ("usageMetadata", "promptFeedback"):
        if chunk.get(key):
            merged[key] = chunk[key]
    cands = chunk.get("candidates") or []
    if cands and isinstance(cands[0], dict):
        shown = _gemini_merge(parts, (cands[0].get("content") or {}).get("parts") or [])
        mine = merged.setdefault("candidates", [{}])[0]
        if cands[0].get("finishReason"):
            mine["finishReason"] = cands[0]["finishReason"]
    return shown


async def _gemini_models(cfg: ProviderConfig) -> list[str]:
    url = f"{cfg.url}/models?pageSize=200"
    try:
        async with _http() as client:
            resp = await client.get(url, headers={"x-goog-api-key": cfg.api_key})
    except Exception as e:  # noqa: BLE001
        raise ProviderError(f"Gemini bilan aloqa yo'q: {str(e)[:200]}") from e
    if resp.status_code != 200:
        raise _status_error(cfg.spec.title, resp.status_code, resp.text, "")
    return sorted({str(m.get("name", "")).removeprefix("models/") for m in resp.json().get("models", [])
                   if "generateContent" in (m.get("supportedGenerationMethods") or [])})


# --------------------------------------------------------------------------- umumiy kirish nuqtalari

def _ready(cfg: ProviderConfig) -> None:
    if not cfg.api_key:
        raise ProviderError("AI provayder kaliti kiritilmagan — Sozlamalarda provayder qo'shing")
    if not cfg.model:
        raise ProviderError("Model tanlanmagan — Sozlamalarda modelni ko'rsating")
    if cfg.family == "openai" and not cfg.url:
        raise ProviderError("Provayder manzili (base URL) kiritilmagan")


async def complete(cfg: ProviderConfig, system: str, messages: list[dict], tools: list[ToolSpec], *,
                   keep_thinking: bool = True) -> Completion:
    """Bitta model chaqiruvi — to'liq javob. `messages` — neytral ko'rinish (modul izohiga qarang)."""
    _ready(cfg)
    if cfg.family == "anthropic":
        return await _claude_complete(cfg, system, messages, tools, keep_thinking=keep_thinking)
    if cfg.family == "gemini":
        return await _gemini_complete(cfg, system, messages, tools)
    return await _openai_complete(cfg, system, messages, tools)


async def stream(cfg: ProviderConfig, system: str, messages: list[dict], tools: list[ToolSpec], *,
                 keep_thinking: bool = True) -> AsyncIterator[Any]:
    """Bitta model chaqiruvi — oqim bilan: javob matni bo'laklari (`str`) kelishi bilan, eng oxirida `Completion`.
    Provayder oqimli so'rovni rad etsa (va hali hech narsa kelmagan bo'lsa) — oddiy so'rov bilan qayta uriniladi."""
    _ready(cfg)
    if cfg.family == "anthropic":
        inner = _claude_stream(cfg, system, messages, tools, keep_thinking=keep_thinking)
    elif cfg.family == "gemini":
        inner = _gemini_stream(cfg, system, messages, tools)
    else:
        inner = _openai_stream(cfg, system, messages, tools)
    emitted = False
    try:
        async for part in inner:
            emitted = emitted or isinstance(part, str)
            yield part
        return
    except ProviderError as e:
        if emitted or not e.retry_plain:
            raise
    yield await complete(cfg, system, messages, tools, keep_thinking=keep_thinking)


async def list_models(cfg: ProviderConfig) -> list[str]:
    """Provayderning o'zidan modellar ro'yxati."""
    if not cfg.api_key:
        raise ProviderError("Avval API kalitini kiriting")
    if cfg.family == "anthropic":
        return await _claude_models(cfg)
    if cfg.family == "gemini":
        return await _gemini_models(cfg)
    if not cfg.url:
        raise ProviderError("Provayder manzili (base URL) kiritilmagan")
    return await _openai_models(cfg)


async def test(cfg: ProviderConfig) -> dict:
    """Kalit va modelni sinash: bitta qisqa so'rov."""
    out = await complete(cfg, "Reply with the single word OK.", [{"role": "user", "text": "ping"}], [])
    return {"ok": True, "model": out.model or cfg.model, "reply": (out.text or out.note)[:120]}
